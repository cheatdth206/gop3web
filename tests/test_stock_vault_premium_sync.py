"""Tests for 1:1 mirror sync between Web Chợ Premium (?tab=premium) and Bot Stock Vault (/kho)."""

from __future__ import annotations

import json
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

    with client.session_transaction() as sess:
        sess["is_admin"] = True
        sess["admin_expires_at"] = time.time() + 3600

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
