import json
import secrets
import time
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

import pytest
from telegram_helpers import confirmed_admin_message
from admin_helpers import seed_admin_session

import app as app_mod
import models
from routes import orders as orders_mod


ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def client():
    models.init_db()
    app_mod.app.config["TESTING"] = True
    with app_mod.app.test_client() as c:
        yield c


def _login_admin(client):
    seed_admin_session(client)


def _cleanup_giftcodes(codes=None, order_ids=None, blacklist_vals=None):
    db = models.SessionLocal()
    try:
        if codes:
            gc_rows = (
                db.query(models.GiftCodeCampaign)
                .filter(models.GiftCodeCampaign.code.in_(list(codes)))
                .all()
            )
            gc_ids = [r.id for r in gc_rows]
            if gc_ids:
                db.query(models.GiftCodeRedemption).filter(
                    models.GiftCodeRedemption.gift_code_id.in_(gc_ids)
                ).delete(synchronize_session=False)
                db.query(models.GiftCodeCampaign).filter(
                    models.GiftCodeCampaign.id.in_(gc_ids)
                ).delete(synchronize_session=False)
        if order_ids:
            db.query(models.Order).filter(
                models.Order.order_id.in_(list(order_ids))
            ).delete(synchronize_session=False)
        if blacklist_vals:
            db.query(models.Blacklist).filter(
                models.Blacklist.value.in_(list(blacklist_vals))
            ).delete(synchronize_session=False)
        db.commit()
    finally:
        db.close()


# ==============================================================================
# 1. IP NORMALIZATION (IPv4, XFF, IPv4-mapped IPv6, IPv6 /64 prefix)
# ==============================================================================
def test_giftcode_ip_normalization():
    assert models.normalize_giftcode_ip("203.0.113.10") == "203.0.113.10"
    assert models.normalize_giftcode_ip("203.0.113.10, 10.0.0.1, 172.16.0.2") == "203.0.113.10"
    assert models.normalize_giftcode_ip("203.0.113.10:54321") == "203.0.113.10"
    assert models.normalize_giftcode_ip("::ffff:203.0.113.10") == "203.0.113.10"

    # Two distinct IPv6 privacy addresses on the same 4G/5G /64 prefix must match!
    ip6_a = models.normalize_giftcode_ip("2402:800:6105:abcd:1111:2222:3333:4444")
    ip6_b = models.normalize_giftcode_ip("2402:800:6105:abcd:aaaa:bbbb:cccc:dddd")
    ip6_other = models.normalize_giftcode_ip("2402:800:6105:9999:aaaa:bbbb:cccc:dddd")
    assert ip6_a == "2402:800:6105:abcd::/64"
    assert ip6_a == ip6_b
    assert ip6_a != ip6_other


# ==============================================================================
# 2. ADMIN AUTH GUARDS & PAGE RENDERING
# ==============================================================================
def test_admin_giftcodes_auth_and_page_render(client):
    r_unauth_api = client.get("/api/admin/giftcodes")
    assert r_unauth_api.status_code == 401

    r_unauth_page = client.get("/admin/giftcodes")
    assert r_unauth_page.status_code in (302, 401)

    _login_admin(client)
    r_page = client.get("/admin/giftcodes")
    assert r_page.status_code == 200
    html = r_page.get_data(as_text=True)
    for required_id in (
        "gcEditorForm",
        "gcBuilderRows",
        "gcBatchCreatedBox",
        "gcAdjustUsesForm",
        "gcRedemptionsModalBody",
        "gcStatActive",
        "gcStatRemaining",
        "gcStatUsed",
        "gcStatClosed",
    ):
        assert required_id in html, f"Missing DOM ID {required_id} in /admin/giftcodes"
    assert "no-store" in (r_page.headers.get("Cache-Control") or "").lower()


# ==============================================================================
# 3. ADMIN CRUD, BATCH CREATION, ADJUST USES, TOGGLE, WHITELIST & BATCH DELETE
# ==============================================================================
def test_admin_giftcode_full_lifecycle_and_batch(client):
    _login_admin(client)
    tag = secrets.token_hex(3).upper()
    single_code = f"EVT{tag}"
    batch_prefix = f"B{tag}-"
    created_codes = {single_code}

    try:
        # GET list + live catalog
        r_list = client.get("/api/admin/giftcodes")
        assert r_list.status_code == 200
        d_list = r_list.get_json()
        assert d_list["ok"] is True
        assert "summary" in d_list
        assert set(d_list["catalog"].keys()) >= {"hotlike", "chungsuc", "locket", "mxh", "premium"}
        assert len(d_list["catalog"]["hotlike"]) >= 2
        assert len(d_list["catalog"]["locket"]) >= 2

        # POST single multi-service GiftCode
        r_create = client.post(
            "/api/admin/giftcodes",
            json={
                "mode": "single",
                "code": single_code,
                "title": "Sự Kiện Test Tri Ân",
                "reward_mode": "CHOOSE_ONE",
                "max_uses": 5,
                "one_per_ip": True,
                "one_per_target": True,
                "auto_fulfill": True,
                "allowed_targets": ["0912345678"],
                "note": "Internal secret admin note",
                "rewards": [
                    {
                        "service_type": "hotlike",
                        "package_id": "fire",
                        "package_name": "Hot Lửa 2000",
                        "quantity": 2000,
                        "custom_label": "Tặng 2,000 Hot Lửa",
                    },
                    {
                        "service_type": "locket",
                        "package_id": "with_dns",
                        "package_name": "Locket Gold VIP",
                        "quantity": 1,
                        "custom_label": "Locket Gold Vĩnh Viễn",
                    },
                ],
            },
        )
        assert r_create.status_code == 201
        d_create = r_create.get_json()
        assert d_create["ok"] is True
        gc_id = d_create["giftcode"]["id"]
        assert d_create["giftcode"]["code"] == single_code
        assert d_create["giftcode"]["max_uses"] == 5
        assert d_create["giftcode"]["remaining_uses"] == 5
        assert len(d_create["giftcode"]["rewards"]) == 2

        # Duplicate single code -> 409
        r_dup = client.post(
            "/api/admin/giftcodes",
            json={
                "mode": "single",
                "code": single_code,
                "max_uses": 3,
                "rewards": [{"service_type": "hotlike", "package_id": "fire", "quantity": 2000}],
            },
        )
        assert r_dup.status_code == 409

        # PUT update
        r_upd = client.put(
            f"/api/admin/giftcodes/{gc_id}",
            json={"title": "Sự Kiện Đã Cập Nhật", "reward_mode": "ALL_SERVICES"},
        )
        assert r_upd.status_code == 200
        assert r_upd.get_json()["giftcode"]["title"] == "Sự Kiện Đã Cập Nhật"
        assert r_upd.get_json()["giftcode"]["reward_mode"] == "ALL_SERVICES"

        # POST adjust-uses (+10, -4, close_remaining)
        r_plus = client.post(f"/api/admin/giftcodes/{gc_id}/adjust-uses", json={"delta": 10})
        assert r_plus.status_code == 200
        assert r_plus.get_json()["giftcode"]["max_uses"] == 15

        r_minus = client.post(f"/api/admin/giftcodes/{gc_id}/adjust-uses", json={"delta": -4})
        assert r_minus.status_code == 200
        assert r_minus.get_json()["giftcode"]["max_uses"] == 11

        r_close = client.post(f"/api/admin/giftcodes/{gc_id}/adjust-uses", json={"close_remaining": True})
        assert r_close.status_code == 200
        assert r_close.get_json()["giftcode"]["remaining_uses"] == 0
        assert r_close.get_json()["giftcode"]["status_code"] == "EXHAUSTED"

        # Restore uses via set_max_uses
        r_set = client.post(f"/api/admin/giftcodes/{gc_id}/adjust-uses", json={"set_max_uses": 8})
        assert r_set.status_code == 200
        assert r_set.get_json()["giftcode"]["remaining_uses"] == 8

        # POST append allowed targets
        r_wl = client.post(
            f"/api/admin/giftcodes/{gc_id}/allowed-targets",
            json={"mode": "append", "targets": "0912345678\n+84988777666\n@LocketUser1"},
        )
        assert r_wl.status_code == 200
        wl_list = r_wl.get_json()["giftcode"]["allowed_targets"]
        assert "0912345678" in wl_list
        assert "0988777666" in wl_list
        assert "locketuser1" in wl_list
        assert len(wl_list) == 3

        # POST toggle pause/resume
        r_t1 = client.post(f"/api/admin/giftcodes/{gc_id}/toggle")
        assert r_t1.status_code == 200
        assert r_t1.get_json()["giftcode"]["is_active"] is False
        assert r_t1.get_json()["giftcode"]["status_code"] == "PAUSED"

        r_t2 = client.post(f"/api/admin/giftcodes/{gc_id}/toggle")
        assert r_t2.status_code == 200
        assert r_t2.get_json()["giftcode"]["is_active"] is True

        # POST batch creation (4 codes)
        r_batch = client.post(
            "/api/admin/giftcodes",
            json={
                "mode": "batch",
                "prefix": batch_prefix,
                "batch_count": 4,
                "title": "Batch Event Codes",
                "reward_mode": "CHOOSE_ONE",
                "max_uses": 2,
                "rewards": [{"service_type": "hotlike", "package_id": "fire", "quantity": 2000}],
            },
        )
        assert r_batch.status_code == 201
        d_batch = r_batch.get_json()
        assert d_batch["created_count"] == 4
        batch_ids = [g["id"] for g in d_batch["giftcodes"]]
        for bc in d_batch["created_codes"]:
            assert bc.startswith(batch_prefix)
            created_codes.add(bc)

        # Single delete + batch delete
        r_del1 = client.delete(f"/api/admin/giftcodes/{gc_id}")
        assert r_del1.status_code == 200

        r_bdel = client.post("/api/admin/giftcodes/batch-delete", json={"ids": batch_ids})
        assert r_bdel.status_code == 200
        assert r_bdel.get_json()["deleted_count"] == 4
    finally:
        _cleanup_giftcodes(codes=created_codes)


# ==============================================================================
# 4. PUBLIC INSPECT, PRIVACY LEAK CHECK, BRUTE-FORCE RATE LIMIT & BLACKLIST
# ==============================================================================
def test_public_inspect_privacy_rate_limit_and_blacklist(client):
    _login_admin(client)
    tag = secrets.token_hex(3).upper()
    code = f"PRIV{tag}"
    test_ip = "198.51.100.42"
    bl_ip = "198.51.100.99"
    orders_mod._clear_giftcode_rate_limit(test_ip)
    orders_mod._clear_giftcode_rate_limit(bl_ip)

    try:
        r_c = client.post(
            "/api/admin/giftcodes",
            json={
                "mode": "single",
                "code": code,
                "title": "Quà Riêng VIP",
                "max_uses": 5,
                "allowed_targets": ["0901112222", "vip_secret_uid"],
                "note": "SECRET_INTERNAL_ADMIN_NOTE_XYZ",
                "rewards": [{"service_type": "hotlike", "package_id": "fire", "quantity": 2000}],
            },
        )
        assert r_c.status_code == 201

        # Public inspect must NEVER expose allowed_targets or internal note
        r_ins = client.post(
            "/api/giftcode/inspect",
            json={"code": code.lower()},
            environ_base={"REMOTE_ADDR": test_ip},
        )
        assert r_ins.status_code == 200
        raw_txt = r_ins.get_data(as_text=True)
        d_ins = r_ins.get_json()
        assert d_ins["ok"] is True
        assert d_ins["can_redeem"] is True
        assert d_ins["already_used_by_ip"] is False
        assert d_ins["giftcode"]["is_restricted"] is True
        assert d_ins["giftcode"]["requires_zalo"] is True
        assert "allowed_targets" not in d_ins["giftcode"]
        assert "0901112222" not in raw_txt
        assert "vip_secret_uid" not in raw_txt
        assert "SECRET_INTERNAL_ADMIN_NOTE_XYZ" not in raw_txt

        # Blacklisted IP -> 403 (using trusted REMOTE_ADDR, never spoofable X-Forwarded-For)
        models.add_to_blacklist("ip", bl_ip, "Spam test IP")
        r_bl = client.post(
            "/api/giftcode/inspect",
            json={"code": code},
            environ_base={"REMOTE_ADDR": bl_ip},
        )
        assert r_bl.status_code == 403

        # Brute-force rate limit: 10 failed tries -> 11th returns 429
        bf_ip = "198.51.100.77"
        orders_mod._clear_giftcode_rate_limit(bf_ip)
        for i in range(10):
            r_miss = client.post(
                "/api/giftcode/inspect",
                json={"code": f"NOPE{tag}{i}"},
                environ_base={"REMOTE_ADDR": bf_ip},
            )
            assert r_miss.status_code == 404
        r_blocked = client.post(
            "/api/giftcode/inspect",
            json={"code": code},
            environ_base={"REMOTE_ADDR": bf_ip},
        )
        assert r_blocked.status_code == 429
        orders_mod._clear_giftcode_rate_limit(bf_ip)
    finally:
        orders_mod._clear_giftcode_rate_limit(test_ip)
        orders_mod._clear_giftcode_rate_limit(bl_ip)
        _cleanup_giftcodes(codes=[code], blacklist_vals=[bl_ip])


# ==============================================================================
# 5. ATOMIC REDEEM: IPv6 /64 LOCK, TARGET LOCK, ADMIN UNBLOCK, FINTECH ACCOUNTING
# ==============================================================================
def test_redeem_choose_one_anti_abuse_admin_unblock_and_accounting(client):
    _login_admin(client)
    tag = secrets.token_hex(3).upper()
    code = f"FREE{tag}"
    created_order_ids = []
    ip6_1 = "2402:800:6199:cafe:1000:2000:3000:4001"
    ip6_2_same_subnet = "2402:800:6199:cafe:9999:8888:7777:6666"
    ip_other = "203.0.113.55"
    uid_1 = "8888777766"
    uid_2 = "8888777799"
    zalo_1 = "0939111222"

    try:
        r_c = client.post(
            "/api/admin/giftcodes",
            json={
                "mode": "single",
                "code": code,
                "title": "Tặng Hot Lửa 0đ",
                "reward_mode": "CHOOSE_ONE",
                "max_uses": 3,
                "one_per_ip": True,
                "one_per_target": True,
                "auto_fulfill": True,
                "rewards": [
                    {
                        "item_id": "rw_hot",
                        "service_type": "hotlike",
                        "package_id": "fire",
                        "package_name": "Hot Lửa 2000",
                        "quantity": 2000,
                        "custom_label": "2,000 Hot Lửa",
                    },
                    {
                        "item_id": "rw_lk",
                        "service_type": "locket",
                        "package_id": "with_dns",
                        "package_name": "Locket Gold VIP",
                        "quantity": 1,
                        "custom_label": "Locket Gold VIP",
                    },
                ],
            },
        )
        assert r_c.status_code == 201
        gc_id = r_c.get_json()["giftcode"]["id"]

        with patch("services.fulfillment.fulfill_single_order", return_value={"ok": True}) as mock_fulfill, \
             patch("services.telegram_bot.send_telegram_msg", return_value=True):
            # 1) First redeem succeeds on IPv6 address #1
            r_red1 = client.post(
                "/api/giftcode/redeem",
                json={
                    "code": code,
                    "selected_item_ids": ["rw_hot"],
                    "targets": {"rw_hot": uid_1},
                    "zalo": zalo_1,
                    "device_vid": "vid-test-001",
                },
                environ_base={"REMOTE_ADDR": ip6_1},
            )
            assert r_red1.status_code == 200
            d1 = r_red1.get_json()
            assert d1["ok"] is True
            assert len(d1["order_ids"]) == 1
            oid1 = d1["order_ids"][0]
            created_order_ids.append(oid1)
            assert oid1.startswith("GC")
            assert d1["remaining_uses"] == 2
            assert mock_fulfill.call_count == 1

            # Verify honest FinTech accounting: cash=0, voucher=0, gross=0, is_giftcode=True, partner_cost >= 0
            db = models.SessionLocal()
            try:
                ord_row = db.get(models.Order, oid1)
                assert ord_row is not None
                assert ord_row.amount == 0
                assert ord_row.service_type == "hotlike"
                fin = models.extract_order_financials(ord_row)
                assert fin["is_giftcode"] is True
                assert fin["cash_paid_amount"] == 0
                assert fin["voucher_used_amount"] == 0
                assert fin["gross_amount"] == 0
                assert fin["partner_cost_amount"] >= 0
                assert fin["real_net_profit"] == -fin["partner_cost_amount"]
            finally:
                db.close()

            # Verify GiftCode order is excluded from Top Đại Gia leaderboard
            r_lb = client.get("/api/public/leaderboard?nocache=1")
            assert r_lb.status_code == 200
            assert zalo_1 not in r_lb.get_data(as_text=True)

            # 2) Same IPv6 /64 privacy subnet trying again -> blocked 409!
            r_dup_ip = client.post(
                "/api/giftcode/redeem",
                json={
                    "code": code,
                    "selected_item_ids": ["rw_hot"],
                    "targets": {"rw_hot": uid_2},
                    "zalo": "0901234567",
                },
                environ_base={"REMOTE_ADDR": ip6_2_same_subnet},
            )
            assert r_dup_ip.status_code == 409
            assert r_dup_ip.get_json()["already_used_by_ip"] is True

            # Inspect from same IPv6 /64 subnet shows already_used_by_ip & previous_order_ids
            r_ins_used = client.post(
                "/api/giftcode/inspect",
                json={"code": code},
                environ_base={"REMOTE_ADDR": ip6_2_same_subnet},
            )
            assert r_ins_used.status_code == 200
            diu = r_ins_used.get_json()
            assert diu["already_used_by_ip"] is True
            assert diu["can_redeem"] is False
            assert oid1 in diu["previous_order_ids"]

            # 3) Different IP reusing the same UID (one_per_target=True) -> blocked 409!
            r_dup_target = client.post(
                "/api/giftcode/redeem",
                json={
                    "code": code,
                    "selected_item_ids": ["rw_hot"],
                    "targets": {"rw_hot": uid_1},
                    "zalo": "0901234567",
                },
                environ_base={"REMOTE_ADDR": ip_other},
            )
            assert r_dup_target.status_code == 409

            # 4) Admin inspects redemptions & deletes the IP redemption to unblock customer
            r_reds = client.get(f"/api/admin/giftcodes/{gc_id}/redemptions")
            assert r_reds.status_code == 200
            reds = r_reds.get_json()["redemptions"]
            assert len(reds) == 1
            rid = reds[0]["id"]
            assert reds[0]["client_ip"] == "2402:800:6199:cafe::/64"

            r_unblock = client.delete(f"/api/admin/giftcodes/{gc_id}/redemptions/{rid}")
            assert r_unblock.status_code == 200
            assert r_unblock.get_json()["giftcode"]["used_count"] == 0
            assert r_unblock.get_json()["giftcode"]["remaining_uses"] == 3

            # 5) Same IP can now redeem again cleanly!
            r_red2 = client.post(
                "/api/giftcode/redeem",
                json={
                    "code": code,
                    "selected_item_ids": ["rw_hot"],
                    "targets": {"rw_hot": uid_2},
                    "zalo": "0901234567",
                },
                environ_base={"REMOTE_ADDR": ip6_1},
            )
            assert r_red2.status_code == 200
            oid2 = r_red2.get_json()["order_ids"][0]
            created_order_ids.append(oid2)
            assert r_red2.get_json()["remaining_uses"] == 2
    finally:
        _cleanup_giftcodes(codes=[code], order_ids=created_order_ids)


# ==============================================================================
# 6. ALL_SERVICES COMBO + LOCKET GOLD VIP SIGNED CONFIG LINKS + ALLOWED TARGETS
# ==============================================================================
def test_redeem_all_services_locket_vip_and_restricted_whitelist(client):
    _login_admin(client)
    tag = secrets.token_hex(3).upper()
    code = f"COMBO{tag}"
    created_order_ids = []
    ip_a = "203.0.113.81"
    ip_b = "203.0.113.82"

    try:
        r_c = client.post(
            "/api/admin/giftcodes",
            json={
                "mode": "single",
                "code": code,
                "title": "Combo VIP HotLike + Locket Gold",
                "reward_mode": "ALL_SERVICES",
                "max_uses": 2,
                "one_per_ip": True,
                "one_per_target": True,
                "auto_fulfill": True,
                "allowed_targets": ["0977888999"],
                "rewards": [
                    {
                        "item_id": "combo_hot",
                        "service_type": "hotlike",
                        "package_id": "fire",
                        "package_name": "Hot Lửa 2000",
                        "quantity": 2000,
                        "custom_label": "2,000 Hot Lửa",
                    },
                    {
                        "item_id": "combo_lk",
                        "service_type": "locket",
                        "package_id": "with_dns",
                        "package_name": "Locket Gold Vĩnh Viễn",
                        "quantity": 1,
                        "custom_label": "Locket Gold VIP (DNS)",
                    },
                ],
            },
        )
        assert r_c.status_code == 201

        with patch("services.fulfillment.fulfill_single_order", return_value={"ok": True}) as mock_fulfill, \
             patch("services.telegram_bot.send_telegram_msg", return_value=True):
            # Unauthorized user blocked 403
            r_deny = client.post(
                "/api/giftcode/redeem",
                json={
                    "code": code,
                    "targets": {"combo_hot": "123456789", "combo_lk": "locketvipdemo"},
                    "zalo": "0900000000",
                },
                environ_base={"REMOTE_ADDR": ip_a},
            )
            assert r_deny.status_code == 403

            # Whitelisted user succeeds and gets BOTH orders + Locket VIP signed config links!
            r_ok = client.post(
                "/api/giftcode/redeem",
                json={
                    "code": code,
                    "targets": {"combo_hot": "123456789", "combo_lk": "@locketvipdemo"},
                    "zalo": "+84977888999",
                },
                environ_base={"REMOTE_ADDR": ip_b},
            )
            assert r_ok.status_code == 200
            d_ok = r_ok.get_json()
            assert d_ok["ok"] is True
            assert len(d_ok["order_ids"]) == 2
            created_order_ids.extend(d_ok["order_ids"])
            assert mock_fulfill.call_count == 2

            locket_orders = [o for o in d_ok["orders"] if o.get("service_type") == "locket"]
            assert len(locket_orders) == 1
            lk_o = locket_orders[0]
            assert lk_o.get("show_locket_vip_config") is True
            assert lk_o.get("dns_link")
            assert lk_o.get("shadowrocket_install_url")
    finally:
        _cleanup_giftcodes(codes=[code], order_ids=created_order_ids)


# ==============================================================================
# 7. EXPIRED / PAUSED / DISABLED IP-LOCK EDGE CASES
# ==============================================================================
def test_expired_and_no_ip_lock_modes(client):
    _login_admin(client)
    tag = secrets.token_hex(3).upper()
    exp_code = f"EXP{tag}"
    open_code = f"OPEN{tag}"
    created_order_ids = []
    same_ip = "203.0.113.120"

    try:
        # 1) Expired campaign (past expires_at) -> inspect can_redeem=False, redeem -> 400
        past_str = (models.now_gmt7() - timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M")
        r_exp = client.post(
            "/api/admin/giftcodes",
            json={
                "mode": "single",
                "code": exp_code,
                "max_uses": 5,
                "expires_at": past_str,
                "rewards": [{"service_type": "hotlike", "package_id": "fire", "quantity": 2000}],
            },
        )
        assert r_exp.status_code == 201
        r_ins_exp = client.post("/api/giftcode/inspect", json={"code": exp_code}, environ_base={"REMOTE_ADDR": same_ip})
        assert r_ins_exp.status_code == 200
        assert r_ins_exp.get_json()["can_redeem"] is False
        assert r_ins_exp.get_json()["giftcode"]["is_expired"] is True

        r_red_exp = client.post(
            "/api/giftcode/redeem",
            json={"code": exp_code, "target": "123456789", "zalo": "0901234567"},
            environ_base={"REMOTE_ADDR": same_ip},
        )
        assert r_red_exp.status_code == 400

        # 2) one_per_ip=False, one_per_target=False, max_uses=2 -> same IP can redeem twice, 3rd gets 409
        r_open = client.post(
            "/api/admin/giftcodes",
            json={
                "mode": "single",
                "code": open_code,
                "max_uses": 2,
                "one_per_ip": False,
                "one_per_target": False,
                "auto_fulfill": False,
                "rewards": [{"service_type": "premium", "package_id": "canva", "package_name": "Canva Pro"}],
            },
        )
        assert r_open.status_code == 201

        with patch("services.telegram_bot.send_telegram_msg", return_value=True):
            for idx in range(2):
                r_r = client.post(
                    "/api/giftcode/redeem",
                    json={"code": open_code, "target": f"user{idx}@example.com", "zalo": "0901234567"},
                    environ_base={"REMOTE_ADDR": same_ip},
                )
                assert r_r.status_code == 200
                created_order_ids.extend(r_r.get_json()["order_ids"])

            r_third = client.post(
                "/api/giftcode/redeem",
                json={"code": open_code, "target": "user3@example.com", "zalo": "0901234567"},
                environ_base={"REMOTE_ADDR": same_ip},
            )
            assert r_third.status_code == 409
    finally:
        _cleanup_giftcodes(codes=[exp_code, open_code], order_ids=created_order_ids)


# ==============================================================================
# 8. TELEGRAM ADMIN BOT /giftcode COMMAND (+N / -N / 0 / INSPECT)
# ==============================================================================
def test_telegram_admin_bot_giftcode_command(client):
    _login_admin(client)
    from services import telegram_admin_bot as tg_bot

    tag = secrets.token_hex(3).upper()
    code = f"TGGC{tag}"
    sent = []

    try:
        r_c = client.post(
            "/api/admin/giftcodes",
            json={
                "mode": "single",
                "code": code,
                "max_uses": 10,
                "rewards": [{"service_type": "hotlike", "package_id": "fire", "quantity": 2000}],
            },
        )
        assert r_c.status_code == 201

        fake_cfg = {"telegram": {"chat_id": "999000111"}}

        def _fake_send(chat_id, text, **kwargs):
            sent.append(text)
            return {"ok": True}

        with patch.object(tg_bot, "tg_send_message", side_effect=_fake_send):
            # Inspect
            res0 = tg_bot.process_telegram_message(
                {"from": {"id": 999000111}, "chat": {"id": 999000111, "type": "private"}, "text": f"/giftcode {code}"},
                cfg=fake_cfg,
            )
            assert res0["ok"] is True
            assert code in sent[-1]

            # +5 -> 15
            res1 = confirmed_admin_message(
                {"from": {"id": 999000111}, "chat": {"id": 999000111, "type": "private"}, "text": f"/giftcode {code} +5"},
                cfg=fake_cfg,
            )
            assert res1["ok"] is True
            assert "10 → 15" in sent[-2] and "Đã thực hiện" in sent[-1]

            # -3 -> 12
            res2 = confirmed_admin_message(
                {"from": {"id": 999000111}, "chat": {"id": 999000111, "type": "private"}, "text": f"/gc {code} -3"},
                cfg=fake_cfg,
            )
            assert res2["ok"] is True
            assert "15 → 12" in sent[-2] and "Đã thực hiện" in sent[-1]

            # 0 -> close remaining (0)
            res3 = confirmed_admin_message(
                {"from": {"id": 999000111}, "chat": {"id": 999000111, "type": "private"}, "text": f"/giftcode {code} 0"},
                cfg=fake_cfg,
            )
            assert res3["ok"] is True
            assert "còn lại 0 suất" in sent[-2] and "Đã thực hiện" in sent[-1]
    finally:
        _cleanup_giftcodes(codes=[code])


# ==============================================================================
# 9. FRONTEND WIRING & ZERO-POLLING VERIFICATION
# ==============================================================================
def test_frontend_giftcode_wiring_and_zero_polling():
    index_html = (ROOT / "templates" / "index.html").read_text(encoding="utf-8")
    for token in ("tab-giftcode", "mobile-tab-giftcode", "panel-giftcode", "giftCodeInput", "giftcode"):
        assert token in index_html

    app_js = (ROOT / "static" / "js" / "app.js").read_text(encoding="utf-8")
    assert "const GiftCodePortal =" in app_js
    assert 'params.get("giftcode")' in app_js
    assert "/api/giftcode/inspect" in app_js
    assert "/api/giftcode/redeem" in app_js

    admin_base = (ROOT / "templates" / "admin" / "base.html").read_text(encoding="utf-8")
    assert "/admin/giftcodes" in admin_base

    admin_core = (ROOT / "static" / "js" / "admin_core.js").read_text(encoding="utf-8")
    assert '"giftcodes"' in admin_core
    # Ensure giftcodes is inside NON_REALTIME_ADMIN_PAGES (0 overnight polling!)
    pos_non_rt = admin_core.find("NON_REALTIME_ADMIN_PAGES")
    assert pos_non_rt != -1
    assert '"giftcodes"' in admin_core[pos_non_rt : pos_non_rt + 220]
