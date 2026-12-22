"""Tests for Feature 81: Web Push when order transitions to COMPLETED."""

from __future__ import annotations

import json
import secrets
from pathlib import Path

import app as app_mod
import models
from config.features import DEFAULT_FEATURES, is_feature_enabled
from services import order_push_hook, web_push
from services.web_push import hash_endpoint, normalize_order_contact

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def test_web_push_feature_flag_defaults_false(monkeypatch):
    assert DEFAULT_FEATURES["web_push_order_completed"] is False
    monkeypatch.delenv("FEATURE_WEB_PUSH_ORDER_COMPLETED", raising=False)
    assert is_feature_enabled("web_push_order_completed") is False

    monkeypatch.setenv("FEATURE_WEB_PUSH_ORDER_COMPLETED", "true")
    assert is_feature_enabled("web_push_order_completed") is True


def test_subscribe_post_and_delete_with_contact_and_order_id():
    models.init_db(force=True)
    client = app_mod.app.test_client()
    ep = f"https://updates.push.services.mozilla.com/wpush/v2/{secrets.token_hex(8)}"
    oid = f"WP{secrets.token_hex(4).upper()}"

    r_post = client.post(
        "/api/push/subscribe",
        json={
            "endpoint": ep,
            "keys": {"p256dh": "P256DH_KEY_" + "B" * 24, "auth": "AUTH_KEY_987654"},
            "order_id": f"#{oid.lower()}",
            "order_contact": "+84 912 345 678",
        },
    )
    assert r_post.status_code == 200
    body = r_post.get_json()
    assert body["ok"] is True
    assert body["subscribed"] is True
    assert body["order_id"] == oid

    db = models.SessionLocal()
    try:
        row = db.get(models.PushSubscription, hash_endpoint(ep))
        assert row is not None
        assert row.id == row.endpoint_hash
        assert row.auth == "AUTH_KEY_987654"
        assert row.order_id == oid
        assert row.order_contact == "0912345678"
        assert row.last_seen is not None
    finally:
        db.close()

    r_del = client.delete("/api/push/subscribe", json={"endpoint": ep})
    assert r_del.status_code == 200
    assert r_del.get_json()["removed"] is True

    db = models.SessionLocal()
    try:
        assert db.get(models.PushSubscription, hash_endpoint(ep)) is None
    finally:
        db.close()


def test_internal_push_send_auth_targeting_and_404_410_pruning(monkeypatch):
    models.init_db(force=True)
    client = app_mod.app.test_client()

    # 503 when PUSH_INTERNAL_SECRET is unset
    monkeypatch.delenv("PUSH_INTERNAL_SECRET", raising=False)
    r_503 = client.post("/api/push/send", json={"order_id": "ORD999"})
    assert r_503.status_code == 503

    # 401 when secret header missing or wrong
    monkeypatch.setenv("PUSH_INTERNAL_SECRET", "super-secret-internal-key")
    assert client.post("/api/push/send", json={"order_id": "ORD999"}).status_code == 401
    assert client.post("/api/push/send", headers={"X-Push-Secret": "wrong"}, json={"order_id": "ORD999"}).status_code == 401

    oid = f"ORD{secrets.token_hex(4).upper()}"
    ep_ok = f"https://web.push.apple.com/live_{secrets.token_hex(8)}"
    ep_404 = f"https://web.push.apple.com/dead404_{secrets.token_hex(8)}"
    ep_410 = f"https://web.push.apple.com/dead410_{secrets.token_hex(8)}"
    ep_other = f"https://web.push.apple.com/other_{secrets.token_hex(8)}"

    db = models.SessionLocal()
    try:
        web_push.upsert_push_subscription(db, endpoint=ep_ok, p256dh="P" * 32, auth_key="A" * 16, order_id=oid)
        web_push.upsert_push_subscription(db, endpoint=ep_404, p256dh="P" * 32, auth_key="A" * 16, order_contact="0988777666")
        web_push.upsert_push_subscription(db, endpoint=ep_410, p256dh="P" * 32, auth_key="A" * 16, user_id="usr_push_1")
        web_push.upsert_push_subscription(db, endpoint=ep_other, p256dh="P" * 32, auth_key="A" * 16, order_id="OTHER999", user_id="usr_other")
        db.commit()
    finally:
        db.close()

    delivered_payloads: list[tuple[str, dict]] = []

    def fake_transport(sub, payload_json, vapid_cfg):
        delivered_payloads.append((sub.endpoint, json.loads(payload_json)))
        if sub.endpoint == ep_404:
            return 404
        if sub.endpoint == ep_410:
            return 410
        return 201

    monkeypatch.setenv("VAPID_PUBLIC_KEY", "TEST_PUB")
    monkeypatch.setenv("VAPID_PRIVATE_KEY", "TEST_PRIV")
    monkeypatch.setattr(web_push, "_default_transport", fake_transport)

    r_ok = client.post(
        "/api/push/send",
        headers={"X-Push-Secret": "super-secret-internal-key"},
        json={
            "order_id": oid,
            "user_id": "usr_push_1",
            "order_contact": "0988777666",
            "package_name": "Gói 5.000 Hot LQ",
        },
    )
    assert r_ok.status_code == 200
    data = r_ok.get_json()
    assert data["ok"] is True
    assert data["sent"] == 1
    assert data["pruned_dead"] == 2
    assert data["url"] == f"/don-hang/{oid}"

    # Verify unrelated user NEVER received push and payload opens /don-hang/[id]
    sent_endpoints = {ep for ep, _ in delivered_payloads}
    assert ep_other not in sent_endpoints
    assert {ep_ok, ep_404, ep_410} == sent_endpoints
    for _, payload in delivered_payloads:
        assert payload["url"] == f"/don-hang/{oid}"
        assert payload["data"]["url"] == f"/don-hang/{oid}"
        assert payload["icon"] == "/static/icons/icon-192.png"
        assert payload["badge"] == "/static/icons/icon-192.png"

    # Verify 404 and 410 pruned, while live and unrelated remain
    db = models.SessionLocal()
    try:
        assert db.get(models.PushSubscription, hash_endpoint(ep_404)) is None
        assert db.get(models.PushSubscription, hash_endpoint(ep_410)) is None
        assert db.get(models.PushSubscription, hash_endpoint(ep_ok)) is not None
        assert db.get(models.PushSubscription, hash_endpoint(ep_other)) is not None
        for ep in (ep_ok, ep_other):
            web_push.delete_push_subscription(db, ep)
        db.commit()
    finally:
        db.close()


def test_order_completed_sqlalchemy_hook_respects_flag_and_commits(monkeypatch):
    models.init_db(force=True)
    oid = f"HK{secrets.token_hex(4).upper()}"
    ep = f"https://fcm.googleapis.com/fcm/send/hook_{secrets.token_hex(8)}"
    calls: list[dict] = []

    def fake_notify(order_id, **kwargs):
        calls.append({"order_id": order_id, **kwargs})
        return {"ok": True, "sent": 1, "failed": 0, "pruned_dead": 0}

    monkeypatch.setattr(web_push, "notify_order_completed", fake_notify)

    db = models.SessionLocal()
    try:
        order = models.Order(
            order_id=oid,
            service_type="hotlike",
            package_name="Gói 2.000 Hot",
            amount=20000,
            status="PROCESSING",
            zalo="0977111222",
            token=secrets.token_hex(16),
        )
        db.add(order)
        web_push.upsert_push_subscription(db, endpoint=ep, p256dh="P" * 32, auth_key="A" * 16, order_id=oid)
        db.commit()

        # Flag False -> transition does NOT fire Web Push
        monkeypatch.delenv("FEATURE_WEB_PUSH_ORDER_COMPLETED", raising=False)
        order.status = "COMPLETED"
        db.commit()
        assert len(calls) == 0

        # Reset back to PROCESSING, enable flag, test rollback -> must NOT fire
        order.status = "PROCESSING"
        db.commit()
        monkeypatch.setenv("FEATURE_WEB_PUSH_ORDER_COMPLETED", "true")
        order.status = "COMPLETED"
        db.flush()
        db.rollback()
        assert len(calls) == 0

        # Commit transition PROCESSING -> COMPLETED with flag True -> fires once!
        order = db.get(models.Order, oid)
        order.status = "COMPLETED"
        db.commit()
        assert len(calls) == 1
        assert calls[0]["order_id"] == oid
        assert calls[0]["order_contact"] == "0977111222"

        # Cleanup
        db.delete(order)
        web_push.delete_push_subscription(db, ep)
        db.commit()
    finally:
        db.close()


def test_don_hang_route_and_ui_button_feature_flag_gating(monkeypatch):
    client = app_mod.app.test_client()

    # Flag False -> /don-hang/<id> still works cleanly, button hidden
    monkeypatch.delenv("FEATURE_WEB_PUSH_ORDER_COMPLETED", raising=False)
    r_off = client.get("/don-hang/HL260101TEST")
    assert r_off.status_code == 200
    assert "no-store" in (r_off.headers.get("Cache-Control") or "")
    html_off = r_off.get_data(as_text=True)
    assert "HL260101TEST" in html_off
    assert "js/pwa_push.js" not in html_off

    # Flag True -> pwa_push.js and button contract enabled
    monkeypatch.setenv("FEATURE_WEB_PUSH_ORDER_COMPLETED", "true")
    r_on = client.get("/don-hang/HL260101TEST")
    assert r_on.status_code == 200
    html_on = r_on.get_data(as_text=True)
    assert "js/pwa_push.js" in html_on
    assert "Bật thông báo khi đơn xong" in html_on


def test_sw_push_and_notificationclick_support_don_hang_url():
    sw = (PROJECT_ROOT / "static" / "sw.js").read_text(encoding="utf-8")
    assert "'/don-hang'" in sw
    assert "self.addEventListener('push'" in sw
    assert "showNotification" in sw
    assert "self.addEventListener('notificationclick'" in sw
    assert "openWindow" in sw
    assert normalize_order_contact("+84901234567") == "0901234567"
    assert normalize_order_contact("User@Example.COM") == "user@example.com"
    assert normalize_order_contact("tg:123456789") == "tg:123456789"
