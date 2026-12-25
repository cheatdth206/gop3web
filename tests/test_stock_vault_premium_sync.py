"""Tests for 1:1 mirror sync between Web Chợ Premium (?tab=premium) and Bot Stock Vault (/kho)."""

from __future__ import annotations

import json
from admin_helpers import seed_admin_session
import time

import app as app_mod
import models
from services.tg_shop_stock_service import (
    list_categories_with_counts,
    list_products_in_category,
    sync_premium_catalog_to_stock_vault,
)


def _sample_web_premium() -> dict:
    return {
        "canva": {
            "id": "canva",
            "name": "Canva",
            "active": True,
            "guide_note": "Bảo hành trọn gói Canva.",
            "packages": {
                "canva_1m": {
                    "id": "canva_1m",
                    "name": "Gói 3 Tháng",
                    "price": 80000,
                    "desc": "Sử dụng Canva 3 Tháng bản quyền.",
                    "active": True,
                }
            },
        },
        "netflix": {
            "id": "netflix",
            "name": "Netflix",
            "active": True,
            "packages": {
                "netflix_1m": {
                    "id": "netflix_1m",
                    "name": "Gói 1 Tháng",
                    "price": 75000,
                    "desc": "Sử dụng Netflix 1 Tháng bản quyền.",
                    "active": True,
                }
            },
        },
        "spotify": {
            "id": "spotify",
            "name": "Spotify",
            "active": True,
            "packages": {
                "spotify_1m": {
                    "id": "spotify_1m",
                    "name": "Gói 3 Tháng",
                    "price": 220000,
                    "desc": "Sử dụng Spotify 3 Tháng bản quyền.",
                    "active": True,
                }
            },
        },
        "youtube": {
            "id": "youtube",
            "name": "YouTube Premium",
            "active": True,
            "packages": {
                "youtube_1m": {
                    "id": "youtube_1m",
                    "name": "Gói 3 Tháng",
                    "price": 150000,
                    "desc": "Sử dụng YouTube Premium 3 Tháng bản quyền.",
                    "active": True,
                }
            },
        },
    }


def _use_isolated_db(monkeypatch, tmp_path):
    db_file = tmp_path / "sync_test.db"
    engine = models.create_engine(
        f"sqlite:///{db_file}",
        connect_args={"check_same_thread": False},
    )
    models.Base.metadata.create_all(engine)
    from sqlalchemy.orm import sessionmaker

    LocalSess = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    monkeypatch.setattr(models, "SessionLocal", LocalSess)
    return LocalSess


def test_sync_mirrors_web_premium_100pct_and_preserves_stock(monkeypatch, tmp_path):
    LocalSess = _use_isolated_db(monkeypatch, tmp_path)
    db = LocalSess()
    try:
        # Seed default 5 placeholder categories (includes ChatGPT & AI, Claude & Coding, VPN & Security)
        models.seed_default_digital_stock_categories(db=db)
        prem = _sample_web_premium()
        db.add(models.AppConfig(key="premium_services", value=json.dumps(prem, ensure_ascii=False)))
        db.commit()

        # 1. First sync creates exact 4 products linked by {svc_id}:{pkg_id}
        r1 = sync_premium_catalog_to_stock_vault(db=db, force=False)
        db.commit()
        assert r1["ok"] is True and r1["synced"] is True
        assert r1["created"] == 4
        assert r1["services_count"] == 4
        assert r1["products_count"] == 4

        # 2. Customer bot view (active_only=True) hides empty placeholder categories & shows exact 4 web services
        cust_cats = list_categories_with_counts(lang="vi", active_only=True, db=db)
        assert [c["name"] for c in cust_cats] == ["Canva", "Netflix", "Spotify", "YouTube Premium"]

        # Admin view (active_only=False) still sees all categories
        admin_cats = list_categories_with_counts(lang="vi", active_only=False, db=db)
        assert len(admin_cats) >= 6

        prods = list_products_in_category(category_id=None, lang="vi", active_only=True, db=db)
        by_key = {p["premium_service_key"]: p for p in prods}
        assert by_key["canva:canva_1m"]["name"] == "Canva — Gói 3 Tháng"
        assert by_key["canva:canva_1m"]["price_vnd"] == 80000
        assert by_key["netflix:netflix_1m"]["price_vnd"] == 75000
        assert by_key["spotify:spotify_1m"]["price_vnd"] == 220000
        assert by_key["youtube:youtube_1m"]["price_vnd"] == 150000

        # Attach 1 real stock item to Canva product to confirm updates preserve ID & stock
        canva_id = by_key["canva:canva_1m"]["id"]
        db.add(
            models.DigitalStockItem(
                product_id=canva_id,
                secret_payload="canva-vip@example.com|secret123",
                payload_hash=models.compute_stock_payload_hash("canva-vip@example.com|secret123"),
                status="available",
            )
        )
        db.commit()

        # 3. Unchanged catalog skips write cleanly (hash guard)
        r_noop = sync_premium_catalog_to_stock_vault(db=db, force=False)
        assert r_noop["ok"] is True and r_noop["synced"] is False and r_noop["reason"] == "up_to_date"

        # 4. Update price of Canva + remove Spotify package on web -> sync updates price & hides Spotify (no delete!)
        prem["canva"]["packages"]["canva_1m"]["price"] = 99000
        prem["canva"]["packages"]["canva_1m"]["name"] = "Gói 6 Tháng"
        del prem["spotify"]["packages"]["spotify_1m"]
        db.query(models.AppConfig).filter_by(key="premium_services").first().value = json.dumps(prem, ensure_ascii=False)
        db.commit()

        r2 = sync_premium_catalog_to_stock_vault(db=db, force=False)
        db.commit()
        assert r2["ok"] is True and r2["synced"] is True
        assert r2["updated"] >= 1
        assert r2["deactivated"] == 1

        prods_after = list_products_in_category(category_id=None, lang="vi", active_only=True, db=db)
        by_key_after = {p["premium_service_key"]: p for p in prods_after}
        assert "spotify:spotify_1m" not in by_key_after
        assert by_key_after["canva:canva_1m"]["id"] == canva_id
        assert by_key_after["canva:canva_1m"]["price_vnd"] == 99000
        assert by_key_after["canva:canva_1m"]["name"] == "Canva — Gói 6 Tháng"
        assert by_key_after["canva:canva_1m"]["stock"] == 1
    finally:
        db.close()


def test_admin_sync_premium_endpoint(monkeypatch, tmp_path):
    LocalSess = _use_isolated_db(monkeypatch, tmp_path)
    db = LocalSess()
    db.add(models.AppConfig(key="premium_services", value=json.dumps(_sample_web_premium(), ensure_ascii=False)))
    db.commit()
    db.close()

    client = app_mod.app.test_client()
    # Unauthenticated rejected
    assert client.post("/api/admin/stock-vault/sync-premium").status_code in (401, 403)

    seed_admin_session(client)

    resp = client.post("/api/admin/stock-vault/sync-premium", headers={"X-Requested-With": "XMLHttpRequest"})
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["ok"] is True
    assert data["created"] == 4
    assert data["products_count"] == 4


def test_bot_loaders_and_service_hub_match_web_100pct(monkeypatch, tmp_path):
    from services import telegram_customer_service as cust_svc

    LocalSess = _use_isolated_db(monkeypatch, tmp_path)
    db = LocalSess()
    db.add(models.ServiceConfig(service_key="chungsuc", is_active=False, status_state="MAINTENANCE"))
    db.add(models.ServiceConfig(service_key="hotlike", is_active=False, status_state="MAINTENANCE"))
    db.add(models.ServiceConfig(service_key="locket", is_active=True, status_state="OPERATIONAL"))
    db.add(models.ServiceConfig(service_key="mxh", is_active=True, status_state="OPERATIONAL"))
    db.add(models.ServiceConfig(service_key="premium", is_active=True, status_state="OPERATIONAL"))
    db.commit()

    monkeypatch.setattr(
        cust_svc.config_manager,
        "load_config",
        lambda: {
            "premium_services": _sample_web_premium(),
            "locket_price_no_dns": 10000,
            "locket_price_with_dns": 30000,
            # The bot lists only packages the web config really sells (no implicit fallback).
            "locket_packages": {
                "no_dns": {"name": "Locket Gold Cơ Bản", "price": 10000},
                "with_dns": {"name": "Locket Gold Giữ Vĩnh Viễn", "price": 30000},
            },
            "services_enabled": {"chungsuc": False, "hotlike": False, "locket": True, "mxh": True, "premium": True},
        },
    )

    prem_pkgs = cust_svc._load_premium_packages_for_bot()
    assert len(prem_pkgs) == 4
    assert {p["package_id"]: p["amount"] for p in prem_pkgs} == {
        "canva:canva_1m": 80000,
        "netflix:netflix_1m": 75000,
        "spotify:spotify_1m": 220000,
        "youtube:youtube_1m": 150000,
    }

    lk_pkgs = cust_svc._load_locket_packages_for_bot()
    assert len(lk_pkgs) == 2
    assert sorted(p["amount"] for p in lk_pkgs) == [10000, 30000]

    hub_txt, hub_kb = cust_svc._build_live_service_hub_summary(db=db)
    btns = [b for row in hub_kb["inline_keyboard"] for b in row]
    cb_set = {b["callback_data"] for b in btns if "callback_data" in b}
    assert "shop:cats:1" in cb_set
    assert "menu:locket" in cb_set
    assert "menu:premium" in cb_set
    assert "menu:mxh" in cb_set
    assert "menu:chungsuc" not in cb_set  # Hidden when disabled on web
    assert "menu:bundles" not in cb_set   # Hidden when 0 active bundles
    assert "10.000đ" in hub_txt
    assert "75.000đ" in hub_txt
    assert "Tạm bảo trì" in hub_txt
    db.close()


def test_unlimited_stock_purchase_and_new_stock_broadcast(monkeypatch, tmp_path):
    from services import telegram_customer_service as cust_svc
    from services.tg_shop_stock_service import (
        bulk_import_stock_items,
        purchase_digital_stock,
        set_stock_vault_unlimited,
    )
    from services.tg_shop_wallet_service import atomic_credit_wallet

    LocalSess = _use_isolated_db(monkeypatch, tmp_path)
    db = LocalSess()
    db.add(models.AppConfig(key="premium_services", value=json.dumps(_sample_web_premium(), ensure_ascii=False)))
    db.commit()

    sync_premium_catalog_to_stock_vault(db=db, force=True)
    db.commit()

    prods = list_products_in_category(category_id=None, lang="vi", active_only=True, db=db)
    canva = next(p for p in prods if p["premium_service_key"] == "canva:canva_1m")
    assert canva["stock"] == 0
    assert canva["unlimited_stock"] is True
    assert canva["in_stock"] is True

    # Fund wallet and buy Canva even when finite stock == 0 (unlimited mode!)
    atomic_credit_wallet(
        db=db,
        chat_id="900001",
        amount_vnd=100000,
        tx_type="deposit_vietqr",
        tx_code="DEPUNLIM1",
        note="test fund",
    )
    admin_alerts = []
    monkeypatch.setattr("services.telegram_bot.send_telegram_msg", lambda txt, **kw: admin_alerts.append(txt) or True)

    buy_res = purchase_digital_stock(chat_id="900001", product_id=canva["id"], quantity=1, db=db)
    db.commit()
    assert buy_res["ok"] is True
    assert buy_res["unlimited_backorder"] is True
    assert buy_res["manual_admin_dm"] is True
    assert buy_res["items"] == []
    assert buy_res["balance_after_vnd"] == 20000
    assert len(admin_alerts) == 1
    assert "@dth260106" in admin_alerts[0]

    # Verify deliver_items_to_customer sends manual DM instruction with @dth260106 pre-filled button
    from services.tg_shop_stock_service import deliver_items_to_customer

    dm_msgs = []
    monkeypatch.setattr(
        cust_svc,
        "send_customer_message",
        lambda cid, txt, reply_markup=None, **kw: (dm_msgs.append((str(cid), txt, reply_markup)) or (True, "ok")),
    )
    deliv_res = deliver_items_to_customer(
        chat_id="900001",
        order_code=buy_res["order_code"],
        product_name=buy_res["product_name"],
        items=[],
        total_paid_vnd=buy_res["total_paid_vnd"],
        balance_after_vnd=buy_res["balance_after_vnd"],
        warranty_desc=buy_res["warranty_desc"],
        manual_admin_dm=True,
        quantity=1,
    )
    assert deliv_res["message_sent"] is True
    assert deliv_res["document_sent"] is False
    assert "@dth260106" in dm_msgs[0][1]
    assert "<pre>" not in dm_msgs[0][1]
    dm_url = dm_msgs[0][2]["inline_keyboard"][0][0]["url"]
    assert dm_url.startswith("https://t.me/dth260106?text=")

    # Global toggle works cleanly
    set_stock_vault_unlimited(True, db=db)
    db.commit()

    # Broadcast notifies ALL active subscribed + non-banned wallet users (deduplicated) and skips muted/banned
    db.add(models.TelegramSubscriber(chat_id="900001", is_subscribed=True, is_blocked=False))
    db.add(models.TelegramSubscriber(chat_id="900002", is_subscribed=True, is_blocked=False))
    db.add(models.TelegramSubscriber(chat_id="900003", is_subscribed=False, is_blocked=False))  # muted
    db.add(models.TelegramSubscriber(chat_id="900004", is_subscribed=True, is_blocked=True))    # blocked
    db.commit()

    sent_msgs = []
    monkeypatch.setattr(cust_svc, "_get_customer_bot_token", lambda db=None: "123456:FAKE_TOKEN")
    monkeypatch.setattr(
        cust_svc,
        "send_customer_message",
        lambda cid, txt, reply_markup=None, **kw: (sent_msgs.append((str(cid), txt, reply_markup)) or (True, "ok")),
    )

    bc_res = cust_svc.broadcast_new_stock_to_customers(canva["id"], event_type="new_item", db=db)
    assert bc_res["ok"] is True
    assert bc_res["sent"] == 2
    assert {cid for cid, _, _ in sent_msgs} == {"900001", "900002"}
    assert "MẶT HÀNG MỚI VỀ KHO" in sent_msgs[0][1]
    assert "Canva — Gói 3 Tháng" in sent_msgs[0][1]
    assert "Không giới hạn" in sent_msgs[0][1]

    # bulk_import_stock_items auto-triggers broadcast when new stock lines are added
    sent_msgs.clear()
    imp_res = bulk_import_stock_items(canva["id"], ["canva1@mail.com|pass1"], db=db)
    assert imp_res["ok"] is True and imp_res["added"] == 1
    assert imp_res["restock_alerts"]["broadcast_sent"] == 2
    assert len(sent_msgs) == 2
    assert "BỔ SUNG HÀNG MỚI" in sent_msgs[0][1]
    db.close()


def test_sync_self_heals_inactive_synced_products_and_hides_empty_placeholders(monkeypatch, tmp_path):
    LocalSess = _use_isolated_db(monkeypatch, tmp_path)
    db = LocalSess()
    models.seed_default_digital_stock_categories(db=db)
    db.add(models.AppConfig(key="premium_services", value=json.dumps(_sample_web_premium(), ensure_ascii=False)))
    db.commit()

    # Initial sync
    sync_premium_catalog_to_stock_vault(db=db, force=False)
    db.commit()

    # Simulate the exact production symptom: all 4 synced products stuck is_active=False while hash already matches
    for p in db.query(models.DigitalStockProduct).all():
        p.is_active = False
    db.commit()

    # Even while inactive, empty default placeholders (ChatGPT/Claude/VPN) must NOT leak into customer view
    assert list_categories_with_counts(lang="vi", active_only=True, db=db) == []

    # Next routine call (force=False) MUST detect 0 active synced products and self-heal all 4 back to is_active=True
    heal = sync_premium_catalog_to_stock_vault(db=db, force=False)
    db.commit()
    assert heal["ok"] is True and heal["synced"] is True
    assert heal["updated"] == 4

    cats = list_categories_with_counts(lang="vi", active_only=True, db=db)
    assert [(c["name"], c["product_count"], c["in_stock"], c["has_unlimited"]) for c in cats] == [
        ("Canva", 1, True, True),
        ("Netflix", 1, True, True),
        ("Spotify", 1, True, True),
        ("YouTube Premium", 1, True, True),
    ]
    db.close()


def test_telegram_orders_management_service_api_and_admin_bot(monkeypatch, tmp_path):
    from services import telegram_admin_bot as admin_bot
    from services import telegram_customer_service as cust_svc
    from services.tg_shop_stock_service import (
        complete_telegram_order,
        list_telegram_orders,
        purchase_digital_stock,
        refund_telegram_order,
    )
    from services.tg_shop_wallet_service import atomic_credit_wallet

    LocalSess = _use_isolated_db(monkeypatch, tmp_path)
    db = LocalSess()
    db.add(models.AppConfig(key="premium_services", value=json.dumps(_sample_web_premium(), ensure_ascii=False)))
    db.commit()
    sync_premium_catalog_to_stock_vault(db=db, force=True)
    db.commit()

    prods = list_products_in_category(category_id=None, lang="vi", active_only=True, db=db)
    canva = next(p for p in prods if p["premium_service_key"] == "canva:canva_1m")
    netflix = next(p for p in prods if p["premium_service_key"] == "netflix:netflix_1m")

    # Seed wallet and create 2 Telegram-purchased orders
    atomic_credit_wallet(db=db, chat_id="777001", amount_vnd=500000, tx_type="deposit_vietqr", tx_code="DEPTG1")
    atomic_credit_wallet(db=db, chat_id="777002", amount_vnd=150000, tx_type="deposit_vietqr", tx_code="DEPTG2")
    db.commit()

    # Non-Telegram web order must NOT appear in Telegram order list
    web_order = models.Order(
        order_id="WEB99999",
        service_type="locket",
        package_name="Locket Web Only",
        amount=30000,
        status="PAID",
        token="tok_web_99999",
    )
    db.add(web_order)
    db.commit()

    admin_alerts = []
    monkeypatch.setattr(
        "services.telegram_bot.send_telegram_msg",
        lambda txt, reply_markup=None, **kw: (admin_alerts.append((txt, reply_markup)) or (True, "ok")),
    )

    o1 = purchase_digital_stock(chat_id="777001", product_id=canva["id"], quantity=1, db=db)
    o2 = purchase_digital_stock(chat_id="777002", product_id=netflix["id"], quantity=1, db=db)
    db.commit()
    assert o1["ok"] is True and o2["ok"] is True
    oid1 = o1["order_code"]
    oid2 = o2["order_code"]

    # New-order admin alert includes inline action buttons (<= 64 bytes each)
    assert len(admin_alerts) == 2
    alert_kb = admin_alerts[0][1]["inline_keyboard"]
    alert_cbs = [b["callback_data"] for row in alert_kb for b in row if "callback_data" in b]
    assert f"sh:odone:{oid1}" in alert_cbs
    assert f"sh:oref:{oid1}" in alert_cbs
    assert "sh:ord:R:1" in alert_cbs
    assert all(len(cb.encode("utf-8")) <= 64 for cb in alert_cbs)

    # list_telegram_orders stats + filters + search
    lst_all = list_telegram_orders(status_filter="ALL", db=db)
    assert lst_all["ok"] is True
    assert lst_all["stats"]["total"] == 2
    assert lst_all["stats"]["paid_waiting"] == 2
    assert lst_all["stats"]["completed"] == 0
    assert lst_all["stats"]["revenue_vnd"] == 155000
    assert {x["order_id"] for x in lst_all["orders"]} == {oid1, oid2}
    assert "WEB99999" not in {x["order_id"] for x in lst_all["orders"]}

    lst_q = list_telegram_orders(status_filter="R", search=oid2.lower(), db=db)
    assert [x["order_id"] for x in lst_q["orders"]] == [oid2]

    # Complete o1 -> notifies buyer with @dth260106 and persists delivery_info
    cust_msgs = []
    monkeypatch.setattr(
        cust_svc,
        "send_customer_message",
        lambda cid, txt, reply_markup=None, **kw: (cust_msgs.append((str(cid), txt, reply_markup)) or (True, "ok")),
    )
    comp = complete_telegram_order(oid1, delivery_note="canva@example.com|pass", admin_actor="tester", db=db)
    db.commit()
    assert comp["ok"] is True and comp["status"] == "COMPLETED" and comp["customer_notified"] is True
    assert "@dth260106" in cust_msgs[-1][1]
    assert "canva@example.com|pass" in cust_msgs[-1][1]
    lst_done = list_telegram_orders(status_filter="C", db=db)
    assert [x["order_id"] for x in lst_done["orders"]] == [oid1]
    assert lst_done["orders"][0]["delivery_info"] == "canva@example.com|pass"

    # Refund o2 -> credits 100% back, marks CANCELLED, rejects double-refund
    def _bal(cid: str) -> int:
        db.expire_all()
        u = db.query(models.TelegramWalletUser).filter_by(chat_id=cid).first()
        return int(u.balance_vnd or 0) if u else 0

    bal_before = _bal("777002")
    ref1 = refund_telegram_order(oid2, reason="Hết suất", admin_actor="tester", db=db)
    db.commit()
    assert ref1["ok"] is True and ref1["status"] == "CANCELLED" and ref1["refund_vnd"] == 75000
    assert _bal("777002") == bal_before + 75000
    assert ref1["customer_notified"] is True

    ref2 = refund_telegram_order(oid2, reason="Trùng", admin_actor="tester", db=db)
    assert ref2["ok"] is False
    assert _bal("777002") == bal_before + 75000

    # Admin API endpoints: auth guard + 200 GET/POST + 400 double-refund
    client = app_mod.app.test_client()
    assert client.get("/api/admin/stock-vault/telegram-orders").status_code in (401, 403)
    assert client.post(f"/api/admin/stock-vault/telegram-orders/{oid1}/complete").status_code in (401, 403)
    assert client.post(f"/api/admin/stock-vault/telegram-orders/{oid2}/refund").status_code in (401, 403)

    seed_admin_session(client)

    api_list = client.get("/api/admin/stock-vault/telegram-orders?status=ALL")
    assert api_list.status_code == 200
    assert api_list.get_json()["stats"]["completed"] == 1
    assert api_list.get_json()["stats"]["cancelled"] == 1

    api_ref_dup = client.post(
        f"/api/admin/stock-vault/telegram-orders/{oid2}/refund",
        json={"reason": "double"},
        headers={"X-Requested-With": "XMLHttpRequest"},
    )
    assert api_ref_dup.status_code == 400

    # Create a 3rd order to verify Web Admin complete endpoint & Admin Bot callbacks/commands
    o3 = purchase_digital_stock(chat_id="777001", product_id=canva["id"], quantity=1, db=db)
    o4 = purchase_digital_stock(chat_id="777001", product_id=netflix["id"], quantity=1, db=db)
    db.commit()
    oid3, oid4 = o3["order_code"], o4["order_code"]

    api_comp = client.post(
        f"/api/admin/stock-vault/telegram-orders/{oid3}/complete",
        json={"delivery_info": "delivered-via-web"},
        headers={"X-Requested-With": "XMLHttpRequest"},
    )
    assert api_comp.status_code == 200 and api_comp.get_json()["status"] == "COMPLETED"

    # Admin Bot screen, callbacks, orders hub & /tgorders command
    hub_txt, hub_kb = admin_bot._render_orders_hub()
    hub_cbs = [b["callback_data"] for row in hub_kb["inline_keyboard"] for b in row if "callback_data" in b]
    assert "sh:ord:A:1" in hub_cbs
    assert "Tele:" in hub_txt

    scr_txt, scr_kb = admin_bot._render_tg_orders_screen(st_code="R", page=1)
    assert oid4 in scr_txt
    scr_cbs = [b["callback_data"] for row in scr_kb["inline_keyboard"] for b in row if "callback_data" in b]
    assert f"sh:odone:{oid4}" in scr_cbs
    assert f"sh:oref:{oid4}" in scr_cbs
    assert all(len(cb.encode("utf-8")) <= 64 for cb in scr_cbs)

    sent_bot, edited_bot, answered_cb = [], [], []
    monkeypatch.setattr(admin_bot, "tg_send_message", lambda cid, txt, reply_markup=None, **kw: sent_bot.append((txt, reply_markup)) or True)
    monkeypatch.setattr(admin_bot, "tg_edit_message", lambda cid, mid, txt, reply_markup=None, **kw: edited_bot.append((txt, reply_markup)) or True)
    monkeypatch.setattr(admin_bot, "tg_answer_callback", lambda cbid, text="", show_alert=False, **kw: answered_cb.append((text, show_alert)) or True)

    cb_list = admin_bot._handle_shopadmin_callback("cb1", "sh:ord:R:1", "999", 1, "999")
    assert cb_list["ok"] is True and edited_bot

    cb_done = admin_bot._handle_shopadmin_callback("cb2", f"sh:odone:{oid4}", "999", 1, "999")
    assert cb_done["ok"] is True and cb_done["status"] == "COMPLETED"

    # Verify /tgorders command handler (mock admin check)
    monkeypatch.setattr(admin_bot, "_is_admin", lambda *a, **kw: True)
    res_cmd = admin_bot.process_telegram_message(
        {"chat": {"id": 999, "type": "private"}, "from": {"id": 999}, "text": "/tgorders"},
        cfg={},
    )
    assert res_cmd["ok"] is True and res_cmd["handled"] is True
    assert any("QUẢN LÝ ĐƠN MUA QUA TELEGRAM" in t for t, _ in sent_bot)
    db.close()


def test_public_stock_availability_distinguishes_finite_and_unlimited(monkeypatch, tmp_path):
    from services.revenue_automation import get_public_stock_availability
    from services.tg_shop_stock_service import STOCK_VAULT_UNLIMITED_MODE_KEY

    LocalSess = _use_isolated_db(monkeypatch, tmp_path)
    db = LocalSess()
    try:
        db.add(models.AppConfig(key="premium_services", value=json.dumps(_sample_web_premium())))
        db.commit()
        assert sync_premium_catalog_to_stock_vault(db=db)["ok"]
        db.commit()
        key = "canva:canva_1m"
        entry = get_public_stock_availability(db=db)["by_premium_key"][key]
        assert entry["available_stock"] == 0
        assert entry["unlimited"] is True  # synced Premium default accepts manual delivery
        db.add(models.AppConfig(key=STOCK_VAULT_UNLIMITED_MODE_KEY, value="0"))
        db.commit()
        entry = get_public_stock_availability(db=db)["by_premium_key"][key]
        assert entry["available_stock"] == 0
        assert entry["unlimited"] is False
    finally:
        db.close()
