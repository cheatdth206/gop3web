import concurrent.futures
import json
import shutil
import subprocess
import sys
import time
import uuid
from pathlib import Path

import pytest
from telegram_helpers import confirmed_admin_callback, confirmed_admin_message
from admin_helpers import seed_admin_session
from sqlalchemy import create_engine, event
from sqlalchemy.orm import scoped_session, sessionmaker

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import app as app_mod
import models
import routes.orders as orders_routes
import services.bundle_service as bundle_service
import services.fulfillment as fulfillment_mod
import services.telegram_admin_bot as tg_admin
import services.telegram_bot as tg_bot
import services.telegram_customer_service as tg_cust


ADMIN_TG_ID = "999000111"


def _assert_all_callbacks_within_64_bytes(kb: dict):
    assert isinstance(kb, dict) and "inline_keyboard" in kb
    for row in kb["inline_keyboard"]:
        for btn in row:
            cb = btn.get("callback_data")
            if cb is not None:
                raw_bytes = str(cb).encode("utf-8")
                assert 0 < len(raw_bytes) <= 64, f"callback_data > 64B ({len(raw_bytes)}B): {cb!r}"


def _collect_callbacks(kb: dict) -> list[str]:
    out = []
    for row in (kb or {}).get("inline_keyboard", []):
        for btn in row:
            if btn.get("callback_data") is not None:
                out.append(str(btn["callback_data"]))
    return out


def _test_cfg() -> dict:
    return {
        "services_enabled": {
            "chungsuc": True,
            "hotlike": True,
            "locket": True,
            "mxh": True,
            "premium": True,
        },
        "locket_packages": {
            "with_dns": {"name": "Giữ Gold (Vĩnh Viễn)", "price": 30000, "enabled": True},
            "no_dns": {"name": "Không Giữ Gold", "price": 10000, "enabled": True},
        },
        "hotlike_services": {
            "balance_alert_threshold": 2000,
            "fire": {"enabled": True, "min_quantity": 2000, "markup_percent": 200},
            "moment": {"enabled": True, "min_quantity": 2000, "markup_percent": 200},
        },
        "payment": {
            "bank_id": "970454",
            "bank_name": "BVBank",
            "account_number": "99ZP123456",
            "account_name": "DTH TEST",
        },
        "telegram": {
            "chat_id": ADMIN_TG_ID,
            "bot_token": "123456:WAVE1_TEST_BOT_TOKEN",
        },
    }


@pytest.fixture()
def isolated_env(tmp_path, monkeypatch, mock_verified_locket_profiles):
    """Isolated per-test SQLite DB + stubbed outbound QR/Telegram HTTP calls (zero pollution of dth_services.db)."""
    db_file = tmp_path / f"wave1_cart_tg_{uuid.uuid4().hex[:8]}.db"
    temp_engine = create_engine(
        f"sqlite:///{db_file.as_posix()}",
        connect_args={"check_same_thread": False, "timeout": 15},
        future=True,
    )

    @event.listens_for(temp_engine, "connect")
    def _pragmas(dbapi_conn, _rec):
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA journal_mode=WAL")
        cur.execute("PRAGMA busy_timeout=15000")
        cur.close()

    temp_session = scoped_session(sessionmaker(autocommit=False, autoflush=False, bind=temp_engine))
    monkeypatch.setattr(models, "engine", temp_engine)
    monkeypatch.setattr(models, "SessionLocal", temp_session)
    if hasattr(models, "_use_local_json_mirror"):
        monkeypatch.setattr(models, "_use_local_json_mirror", lambda: False)
    if hasattr(models, "_writable_data_dir"):
        monkeypatch.setattr(models, "_writable_data_dir", lambda: str(tmp_path))
    models.Base.metadata.create_all(bind=temp_engine)

    cfg = _test_cfg()
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123456:WAVE1_TEST_BOT_TOKEN")
    monkeypatch.setenv("ADMIN_TELEGRAM_IDS", ADMIN_TG_ID)
    monkeypatch.setenv("TELEGRAM_ADMIN_CHAT_ID", ADMIN_TG_ID)
    monkeypatch.delenv("CF_TURNSTILE_SECRET_KEY", raising=False)

    monkeypatch.setattr(app_mod, "load_config", lambda: cfg)
    monkeypatch.setattr(orders_routes.config_manager, "load_config", lambda: cfg)
    monkeypatch.setattr(orders_routes, "_get_resolved_services_enabled", lambda _c: cfg["services_enabled"])
    monkeypatch.setattr(
        orders_routes,
        "create_zalopay_qr",
        lambda amount, order_id: {
            "qr_url": f"https://img.vietqr.io/test/{order_id}?amount={amount}",
            "bank_name": "BVBank",
            "bank_number": "99ZP123456",
            "bank_holder_name": "DTH TEST",
        },
    )

    sent_alerts = []
    tg_api_calls = []
    customer_notifs = []

    def _capture_alert(text, reply_markup=None, chat_id=None, **kw):
        sent_alerts.append({"text": text, "reply_markup": reply_markup, "chat_id": chat_id})
        return True

    monkeypatch.setattr(tg_bot, "send_telegram_msg", _capture_alert)
    if hasattr(tg_bot, "send_telegram_message"):
        monkeypatch.setattr(tg_bot, "send_telegram_message", _capture_alert)
    monkeypatch.setattr(
        tg_admin,
        "tg_api_call",
        lambda method, payload=None, files=None, timeout=8: tg_api_calls.append(
            {"method": method, "payload": payload or {}, "files": files}
        )
        or {"ok": True, "result": {"message_id": 777}},
    )
    monkeypatch.setattr(
        tg_cust,
        "notify_customer_order_status",
        lambda order_info, event_type="PAID", **kw: customer_notifs.append(
            {"order_info": order_info, "event_type": event_type}
        )
        or True,
    )

    app_mod.app.config["TESTING"] = True
    client = app_mod.app.test_client()

    yield {
        "client": client,
        "cfg": cfg,
        "sent_alerts": sent_alerts,
        "tg_api_calls": tg_api_calls,
        "customer_notifs": customer_notifs,
        "session_factory": temp_session,
    }

    temp_session.remove()
    temp_engine.dispose()


def _locket_item(username: str, pkg: str = "with_dns", is_gift: bool = False, uid: str = "") -> dict:
    item = {
        "id": f"lk_{uuid.uuid4().hex[:6]}",
        "service_type": "locket",
        "username": username,
        "target": username,
        "package_type": pkg,
        "package_id": pkg,
        "quantity": 1,
        "amount": 30000 if pkg == "with_dns" else 10000,
        "is_gift": is_gift,
    }
    if uid:
        item["uid"] = uid
    return item


def _hotlike_item(uid: str = "4300808049198193") -> dict:
    return {
        "id": f"hl_{uuid.uuid4().hex[:6]}",
        "service_type": "hotlike",
        "title": "Hot lửa (2.000 like)",
        "target": uid,
        "uid": uid,
        "service_key": "fire",
        "quantity": 2000,
        "amount": 4000,
        "is_gift": False,
    }


def _checkout(client, items: list[dict], *, zalo="0901234567", ip="10.20.30.1", voucher_code=""):
    payload = {
        "zalo": zalo,
        "items": items,
        "idempotency_key": uuid.uuid4().hex,
        "privacy_consent": True,
    }
    if voucher_code:
        payload["voucher_code"] = voucher_code
    return client.post(
        "/api/cart/checkout",
        json=payload,
        environ_base={"REMOTE_ADDR": ip},
    )


# ==============================================================================
# 1. DUPLICATE NON-GIFT LOCKET TARGETS BLOCKED (HTTP 400 + 0 DB ROWS)
# ==============================================================================


@pytest.mark.parametrize(
    "dup_items",
    [
        [_locket_item("@dth207", "with_dns"), _locket_item("@DTH207", "with_dns")],
        [_locket_item("@dth207", "with_dns"), _locket_item("https://locket.cam/dth207", "with_dns")],
        [_locket_item("@DTH207", "no_dns"), _locket_item("https://www.locket.com/u/dth207/?utm_source=ig#top", "with_dns")],
        [
            _locket_item("@dth207", "with_dns"),
            _locket_item("@DTH207", "no_dns"),
            _locket_item("https://locket.cam/dth207/", "with_dns"),
        ],
        [
            _locket_item("@alpha_u", "with_dns", uid="UID_SAME_999"),
            _locket_item("@beta_u", "no_dns", uid="uid_same_999"),
        ],
    ],
)
def test_cart_checkout_blocks_duplicate_non_gift_locket_targets_zero_db_rows(isolated_env, dup_items):
    client = isolated_env["client"]
    resp = _checkout(client, dup_items, ip="10.20.31.1")
    assert resp.status_code == 400, resp.get_data(as_text=True)
    body = resp.get_json()
    assert body["ok"] is False
    assert body.get("code") == "DUPLICATE_LOCKET_TARGET"
    assert "trùng" in (body.get("msg") or "").lower()

    db = models.SessionLocal()
    try:
        assert db.query(models.CartBatch).count() == 0
        assert db.query(models.Order).count() == 0
    finally:
        db.close()
    assert len(isolated_env["sent_alerts"]) == 0


# ==============================================================================
# 2. DISTINCT LOCKET TARGETS & is_gift=True ALLOWED
# ==============================================================================


def test_cart_checkout_allows_distinct_locket_targets_and_gift_items(isolated_env):
    client = isolated_env["client"]

    # 2A: 2 distinct non-gift Locket targets -> 200 OK
    r1 = _checkout(
        client,
        [_locket_item("@dth207", "with_dns"), _locket_item("https://locket.cam/dth208", "no_dns")],
        ip="10.20.32.1",
    )
    assert r1.status_code == 200, r1.get_data(as_text=True)
    d1 = r1.get_json()
    assert d1["ok"] is True
    assert d1["batch_code"].startswith("CART")
    assert len(d1["orders"]) == 2

    # 2B: is_gift=True Locket items allowed (even multiple gifts + 1 non-gift targeting same username)
    r2 = _checkout(
        client,
        [
            _locket_item("@dth207", "with_dns", is_gift=False),
            _locket_item("@dth207", "with_dns", is_gift=True),
            _locket_item("@DTH207", "no_dns", is_gift=True),
            _locket_item("", "with_dns", is_gift=True),
        ],
        ip="10.20.32.2",
    )
    assert r2.status_code == 200, r2.get_data(as_text=True)
    d2 = r2.get_json()
    assert d2["ok"] is True
    assert len(d2["orders"]) == 4

    db = models.SessionLocal()
    try:
        assert db.query(models.CartBatch).count() == 2
        assert db.query(models.Order).count() == 6
        assert db.query(models.GiftLink).count() == 3
    finally:
        db.close()


# ==============================================================================
# 3. CART ADMIN TELEGRAM NOTIFICATION + 2x2 INLINE BUTTONS (<= 64 BYTES)
# ==============================================================================


def test_cart_admin_telegram_alert_has_2x2_buttons_within_64_bytes(isolated_env):
    client = isolated_env["client"]

    v_code = "RFW1" + uuid.uuid4().hex[:6].upper()
    models.create_refund_voucher_manual(None, amount=5000, code=v_code)

    resp = _checkout(
        client,
        [_locket_item("@dth207", "with_dns"), _hotlike_item("4300808049198193")],
        ip="10.20.33.1",
        voucher_code=v_code,
    )
    assert resp.status_code == 200, resp.get_data(as_text=True)
    bcode = resp.get_json()["batch_code"]

    assert len(isolated_env["sent_alerts"]) == 1
    alert = isolated_env["sent_alerts"][0]
    text = alert["text"]
    kb = alert["reply_markup"]

    assert f"[GIỎ HÀNG MỚI: #{bcode}]" in text
    assert "@dth207" in text
    assert "4300808049198193" in text
    assert "Giá gốc:" in text and "Thực thu:" in text

    _assert_all_callbacks_within_64_bytes(kb)
    cbs = set(_collect_callbacks(kb))
    for prefix in ("adm:approve", "adm:cancel", "adm:cart", "adm:ban"):
        assert f"{prefix}:{bcode}" in cbs, f"Missing {prefix}:{bcode} in {cbs}"

    # Verify strict <= 64 UTF-8 bytes even with an abnormally long batch code
    long_code = "CART" + ("X" * 80)
    _assert_all_callbacks_within_64_bytes(orders_routes.build_admin_cart_inline_keyboard(long_code))
    _assert_all_callbacks_within_64_bytes(bundle_service.build_bundle_admin_inline_keyboard(long_code))


# ==============================================================================
# 4. adm:approve:<batch_code> ATOMIC ONCE-ONLY (NO DOUBLE FULFILLMENT)
# ==============================================================================


def _reconcile_test_cart(bcode):
    db = models.SessionLocal()
    try:
        batch = db.get(models.CartBatch, bcode)
        batch.status = "PAID"
        batch.paid_at = models.now_gmt7()
        for order in db.query(models.Order).filter_by(batch_code=bcode).all():
            order.status = "PAID"
            order.paid_at = batch.paid_at
        db.commit()
    finally:
        db.close()


def test_adm_approve_cart_batch_atomic_once_only_and_auth_guard(isolated_env, monkeypatch):
    client = isolated_env["client"]
    cfg = isolated_env["cfg"]

    r = _checkout(
        client,
        [_locket_item("@dth207", "with_dns"), _locket_item("@dth208", "no_dns")],
        ip="10.20.34.1",
    )
    assert r.status_code == 200
    bcode = r.get_json()["batch_code"]

    fulfill_calls = []
    lb_invalidations = []

    def _fake_fulfill(batch_code, **kw):
        fulfill_calls.append(batch_code)
        db_f = models.SessionLocal()
        try:
            rows = db_f.query(models.Order).filter(models.Order.batch_code == batch_code).all()
            for row in rows:
                row.status = "COMPLETED"
                row.partner_status = "SUCCESS"
            db_f.commit()
        finally:
            db_f.close()
        return {"ok": True, "batch_code": batch_code, "status": "COMPLETED"}

    monkeypatch.setattr(fulfillment_mod, "fulfill_cart_batch", _fake_fulfill)
    orig_inv = orders_routes.invalidate_leaderboard_cache
    monkeypatch.setattr(
        orders_routes,
        "invalidate_leaderboard_cache",
        lambda: lb_invalidations.append(1) or orig_inv(),
    )

    # Unauthorized non-admin click -> rejected, 0 fulfillments
    unauth_res = tg_admin.process_telegram_callback(
        {
            "id": "cb_unauth",
            "from": {"id": 555666777},
            "message": {"chat": {"id": int(ADMIN_TG_ID), "type": "private"}, "message_id": 10},
            "data": f"adm:approve:{bcode}",
        },
        cfg=cfg,
    )
    assert unauth_res["ok"] is False
    assert unauth_res.get("forbidden") is True
    assert len(fulfill_calls) == 0

    # Unpaid cart may not be approved directly, then simulate bank reconciliation.
    assert not tg_admin.action_cart_batch_approve(bcode)["ok"]
    assert not fulfill_calls
    _reconcile_test_cart(bcode)
    # 1st authorized click -> approves & fulfills ONCE
    isolated_env["tg_api_calls"].clear()
    res1 = confirmed_admin_callback(
        {
            "id": "cb_ap_1",
            "from": {"id": int(ADMIN_TG_ID)},
            "message": {"chat": {"id": int(ADMIN_TG_ID), "type": "private"}, "message_id": 11},
            "data": f"adm:approve:{bcode}",
        },
        cfg=cfg,
    )
    assert res1["ok"] is True
    assert len(fulfill_calls) == 1
    assert fulfill_calls[0] == bcode
    assert len(isolated_env["customer_notifs"]) == 1
    assert len(lb_invalidations) >= 1

    edits = [c["payload"] for c in isolated_env["tg_api_calls"] if c["method"] == "editMessageText"]
    # The question and its result replace each other on the same card.
    assert len(edits) == 2 and "ĐÃ DUYỆT" not in edits[0]["text"]
    assert f"ĐÃ DUYỆT GIỎ HÀNG #{bcode}" in edits[1]["text"]

    db = models.SessionLocal()
    try:
        batch_row = db.query(models.CartBatch).filter_by(batch_code=bcode).first()
        assert batch_row is not None
        assert batch_row.status in ("PAID", "COMPLETED", "DONE")
        children = db.query(models.Order).filter_by(batch_code=bcode).all()
        assert len(children) == 2
        assert all(c.status == "COMPLETED" for c in children)
    finally:
        db.close()

    # 2nd click -> reports already approved and does NOT re-run fulfillment or re-notify customer
    isolated_env["tg_api_calls"].clear()
    res2 = confirmed_admin_callback(
        {
            "id": "cb_ap_2",
            "from": {"id": int(ADMIN_TG_ID)},
            "message": {"chat": {"id": int(ADMIN_TG_ID), "type": "private"}, "message_id": 11},
            "data": f"adm:approve:{bcode}",
        },
        cfg=cfg,
    )
    assert res2["ok"] is False
    assert res2.get("already_processed") is True
    assert "đã được duyệt trước đó" in (res2.get("text") or "").lower()
    assert len(fulfill_calls) == 1
    assert len(isolated_env["customer_notifs"]) == 1

    # Concurrent 2-thread race on a second batch -> strictly 1 succeeds, strictly 1 fulfillment
    r_race = _checkout(client, [_locket_item("@race_user", "with_dns")], ip="10.20.34.2")
    assert r_race.status_code == 200
    bcode_race = r_race.get_json()["batch_code"]
    _reconcile_test_cart(bcode_race)
    fulfill_calls.clear()

    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        futs = [pool.submit(tg_admin.action_cart_batch_approve, bcode_race) for _ in range(2)]
        race_results = [f.result() for f in futs]

    ok_count = sum(1 for x in race_results if x.get("ok"))
    already_count = sum(1 for x in race_results if x.get("already_processed"))
    assert ok_count == 1
    assert already_count == 1
    assert fulfill_calls == [bcode_race]


# ==============================================================================
# 5. adm:cancel & adm:reject CANCEL BATCH + CHILDREN & IDEMPOTENT VOUCHER REFUND
# ==============================================================================


@pytest.mark.parametrize("cancel_action", ["cancel", "reject"])
def test_adm_cancel_and_reject_cancels_batch_children_and_idempotently_refunds_voucher(isolated_env, cancel_action):
    client = isolated_env["client"]
    cfg = isolated_env["cfg"]

    v_code = f"RF{cancel_action[:2].upper()}" + uuid.uuid4().hex[:5].upper()
    v_amt = 10000
    models.create_refund_voucher_manual(None, amount=v_amt, code=v_code)

    r = _checkout(
        client,
        [_locket_item("@cancel_u1", "with_dns"), _locket_item("@cancel_u2", "no_dns")],
        ip="10.20.35.1",
        voucher_code=v_code,
    )
    assert r.status_code == 200, r.get_data(as_text=True)
    d = r.get_json()
    bcode = d["batch_code"]
    assert d["voucher_discount"] == v_amt
    assert d["amount"] == 30000

    # Verify voucher is consumed before cancel
    db = models.SessionLocal()
    try:
        v_before = db.query(models.RefundVoucher).filter_by(code=v_code).first()
        assert v_before is not None
        assert v_before.status == "USED"
        assert int(v_before.remaining_amount or 0) == 0
    finally:
        db.close()

    # 1st click adm:cancel / adm:reject -> cancels batch + children + restores voucher to ACTIVE
    isolated_env["tg_api_calls"].clear()
    res1 = confirmed_admin_callback(
        {
            "id": f"cb_{cancel_action}_1",
            "from": {"id": int(ADMIN_TG_ID)},
            "message": {"chat": {"id": int(ADMIN_TG_ID), "type": "private"}, "message_id": 22},
            "data": f"adm:{cancel_action}:{bcode}",
        },
        cfg=cfg,
    )
    assert res1["ok"] is True
    assert res1.get("voucher_released") is True

    edits = [c["payload"] for c in isolated_env["tg_api_calls"] if c["method"] == "editMessageText"]
    # The question and its result replace each other on the same card.
    assert len(edits) == 2 and "ĐÃ HỦY" not in edits[0]["text"]
    assert f"ĐÃ HỦY GIỎ HÀNG #{bcode}" in edits[1]["text"]

    db = models.SessionLocal()
    try:
        b_after = db.query(models.CartBatch).filter_by(batch_code=bcode).first()
        assert b_after.status == "CANCELLED"
        children = db.query(models.Order).filter_by(batch_code=bcode).all()
        assert len(children) == 2
        assert all(c.status == "CANCELLED" for c in children)
        v_after = db.query(models.RefundVoucher).filter_by(code=v_code).first()
        assert v_after.status == "ACTIVE"
        assert int(v_after.remaining_amount or 0) == v_amt
    finally:
        db.close()

    # 2nd click -> already_processed=True, voucher balance strictly unchanged (idempotent)
    res2 = confirmed_admin_callback(
        {
            "id": f"cb_{cancel_action}_2",
            "from": {"id": int(ADMIN_TG_ID)},
            "message": {"chat": {"id": int(ADMIN_TG_ID), "type": "private"}, "message_id": 22},
            "data": f"adm:{cancel_action}:{bcode}",
        },
        cfg=cfg,
    )
    assert res2["ok"] is False
    assert res2.get("already_processed") is True

    db = models.SessionLocal()
    try:
        v_twice = db.query(models.RefundVoucher).filter_by(code=v_code).first()
        assert v_twice.status == "ACTIVE"
        assert int(v_twice.remaining_amount or 0) == v_amt
    finally:
        db.close()


# ==============================================================================
# 6. BONUS: adm:cart, adm:ban, /duyet, /tim, AND WEB /api/admin/orders + approve
# ==============================================================================


def test_adm_cart_detail_ban_slash_duyet_tim_and_web_admin_batch_support(isolated_env, monkeypatch):
    client = isolated_env["client"]
    cfg = isolated_env["cfg"]

    banned_phone = "0988776655"
    banned_ip = "10.20.36.99"

    r1 = _checkout(
        client,
        [_locket_item("@detail_u1", "with_dns"), _hotlike_item("4300808049198193")],
        zalo=banned_phone,
        ip=banned_ip,
    )
    assert r1.status_code == 200
    bcode1 = r1.get_json()["batch_code"]
    child_ids_1 = [o["order_id"] for o in r1.get_json()["orders"]]

    # 6A. adm:cart:<batch_code> -> child detail card + valid <= 64B buttons
    isolated_env["tg_api_calls"].clear()
    res_cart = tg_admin.process_telegram_callback(
        {
            "id": "cb_cart_detail",
            "from": {"id": int(ADMIN_TG_ID)},
            "message": {"chat": {"id": int(ADMIN_TG_ID), "type": "private"}, "message_id": 31},
            "data": f"adm:cart:{bcode1}",
        },
        cfg=cfg,
    )
    assert res_cart["ok"] is True
    for cid in child_ids_1:
        assert cid in res_cart["html_text"]
    _assert_all_callbacks_within_64_bytes(res_cart["reply_markup"])

    # 6B. /tim #<batch_code> finds the cart batch
    isolated_env["tg_api_calls"].clear()
    res_tim = tg_admin.process_telegram_message(
        {
            "from": {"id": int(ADMIN_TG_ID)},
            "chat": {"id": int(ADMIN_TG_ID), "type": "private"},
            "text": f"/tim #{bcode1}",
        },
        cfg=cfg,
    )
    assert res_tim["ok"] is True
    sent_tim = [c["payload"] for c in isolated_env["tg_api_calls"] if c["method"] == "sendMessage"]
    assert len(sent_tim) == 1
    assert bcode1 in sent_tim[0]["text"]

    # 6C. /duyet <batch_code> approves reconciled batch atomically once
    _reconcile_test_cart(bcode1)
    fulfill_calls = []
    monkeypatch.setattr(
        fulfillment_mod,
        "fulfill_cart_batch",
        lambda bc, **kw: fulfill_calls.append(bc) or {"ok": True, "batch_code": bc},
    )
    isolated_env["tg_api_calls"].clear()
    res_duyet_1 = confirmed_admin_message(
        {
            "from": {"id": int(ADMIN_TG_ID)},
            "chat": {"id": int(ADMIN_TG_ID), "type": "private"},
            "text": f"/duyet {bcode1}",
        },
        cfg=cfg,
    )
    assert res_duyet_1["ok"] is True
    assert fulfill_calls == [bcode1]
    sent_duyet = [c["payload"] for c in isolated_env["tg_api_calls"] if c["method"] == "sendMessage"]
    assert any(f"ĐÃ DUYỆT GIỎ HÀNG #{bcode1}" in m["text"] for m in sent_duyet)

    # 2nd /duyet <batch_code> -> does NOT re-run fulfillment
    res_duyet_2 = confirmed_admin_message(
        {
            "from": {"id": int(ADMIN_TG_ID)},
            "chat": {"id": int(ADMIN_TG_ID), "type": "private"},
            "text": f"/duyet {bcode1}",
        },
        cfg=cfg,
    )
    assert res_duyet_2["ok"] is False
    assert fulfill_calls == [bcode1]

    # 6D. adm:ban:<batch_code> -> bans customer Zalo phone & IP in FirewallRule + Blacklist -> blocks next checkout
    res_ban = confirmed_admin_callback(
        {
            "id": "cb_ban_1",
            "from": {"id": int(ADMIN_TG_ID)},
            "message": {"chat": {"id": int(ADMIN_TG_ID), "type": "private"}, "message_id": 32},
            "data": f"adm:ban:{bcode1}",
        },
        cfg=cfg,
    )
    assert res_ban["ok"] is True
    assert any(banned_phone in b for b in res_ban.get("banned", []))
    assert any(banned_ip in b for b in res_ban.get("banned", []))

    db = models.SessionLocal()
    try:
        fw_rules = db.query(models.FirewallRule).all()
        fw_vals = {(r.rule_type, r.value) for r in fw_rules}
        assert ("phone", banned_phone) in fw_vals
        assert ("ip", banned_ip) in fw_vals
        bl_rows = db.query(models.Blacklist).all()
        bl_vals = {(b.type, b.value) for b in bl_rows}
        assert ("phone", banned_phone) in bl_vals
        assert ("ip", banned_ip) in bl_vals
    finally:
        db.close()

    # Subsequent checkout from banned phone/IP must be rejected with 403
    r_blocked = _checkout(client, [_locket_item("@after_ban", "with_dns")], zalo=banned_phone, ip=banned_ip)
    assert r_blocked.status_code == 403

    # 6E. Web /api/admin/orders search & /api/admin/order/<batch_code>/approve
    r2 = _checkout(client, [_locket_item("@web_admin_u", "with_dns")], zalo="0912345678", ip="10.20.37.5")
    assert r2.status_code == 200
    bcode2 = r2.get_json()["batch_code"]

    seed_admin_session(client)

    r_search = client.get(f"/api/admin/orders?q={bcode2}")
    assert r_search.status_code == 200
    orders_found = r_search.get_json().get("orders") or []
    assert len(orders_found) == 1
    assert orders_found[0].get("batch_code") == bcode2

    hdr = {"Origin": "http://localhost", "X-Requested-With": "XMLHttpRequest"}
    r_web_ap1 = client.post(f"/api/admin/order/{bcode2}/approve", headers=hdr)
    assert r_web_ap1.status_code == 409
    assert r_web_ap1.get_json()["ok"] is False
    assert fulfill_calls == [bcode1]


# ==============================================================================
# 7. FRONTEND static/js/app.js CONTRACT & NORMALIZATION SANITY CHECK
# ==============================================================================


def test_frontend_app_js_locket_dedup_contracts_and_node_normalization():
    js_path = ROOT_DIR / "static" / "js" / "app.js"
    js_text = js_path.read_text(encoding="utf-8")

    for required_token in (
        "function normalizeLocketTarget(",
        "function findDuplicateLocketCartGroups(",
        "function dedupeLocketCartItems(",
        "function mergeDuplicateLocketCartItems(",
        "function highlightCartItemRow(",
        "mỗi tài khoản Locket chỉ cần mua 1 gói nâng cấp!",
        "🧹 Tự Động Gộp Bỏ Mục Locket Trùng",
        "btnAutoDedupeLocketCart",
        "cartDupCheckoutHint",
    ):
        assert required_token in js_text, f"Missing frontend token in static/js/app.js: {required_token}"

    node_bin = shutil.which("node")
    if node_bin:
        # Extract & execute normalizeLocketTarget in Node to verify URL/case/@ edge cases
        start = js_text.index("function normalizeLocketTarget(")
        end = js_text.index("window.normalizeLocketTarget = normalizeLocketTarget;", start)
        fn_src = js_text[start:end]
        probe = (
            fn_src
            + """
const assert = require('assert');
assert.strictEqual(normalizeLocketTarget('@dth207'), 'dth207');
assert.strictEqual(normalizeLocketTarget('  @DTH207  '), 'dth207');
assert.strictEqual(normalizeLocketTarget('https://locket.cam/dth207'), 'dth207');
assert.strictEqual(normalizeLocketTarget('https://www.locket.com/u/DTH207/?utm=1#top'), 'dth207');
assert.strictEqual(normalizeLocketTarget('locket.cam/%40DTH207/'), 'dth207');
assert.strictEqual(normalizeLocketTarget('https://locket.cam/'), '');
assert.strictEqual(normalizeLocketTarget('https://locket.com/u/'), '');
console.log('NODE_NORM_OK');
"""
        )
        proc = subprocess.run([node_bin, "-e", probe], capture_output=True, text=True, check=False)
        assert proc.returncode == 0, f"Node check failed: {proc.stderr}"
        assert "NODE_NORM_OK" in proc.stdout
