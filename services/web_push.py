"""Web Push VAPID subscription manager, batch sender, dead-endpoint cleaner & sample scenarios (Item G5-G6)."""

from __future__ import annotations

import hashlib
import json
import logging
import os
from datetime import datetime, timezone
from typing import Any, Callable, Optional
from urllib.parse import urlparse

import models

logger = logging.getLogger("dth.webpush")


def get_vapid_config() -> dict[str, str]:
    return {
        "public_key": str(os.environ.get("VAPID_PUBLIC_KEY") or "").strip(),
        "private_key": str(os.environ.get("VAPID_PRIVATE_KEY") or "").strip(),
        "subject": str(os.environ.get("VAPID_SUBJECT") or "mailto:support@dth206.vercel.app").strip(),
    }


def is_vapid_configured() -> bool:
    cfg = get_vapid_config()
    return bool(cfg["public_key"] and cfg["private_key"])


def hash_endpoint(endpoint: str) -> str:
    return hashlib.sha256(endpoint.encode("utf-8")).hexdigest()


def is_valid_push_endpoint(endpoint: str) -> bool:
    raw = str(endpoint or "").strip()
    if not raw or len(raw) > 2048:
        return False
    parsed = urlparse(raw)
    return parsed.scheme == "https" and bool(parsed.netloc)


def upsert_push_subscription(
    db,
    *,
    endpoint: str,
    p256dh: str,
    auth_key: str,
    user_id: Optional[str] = None,
    user_agent: str = "",
) -> models.PushSubscription:
    ep_hash = hash_endpoint(endpoint)
    now = datetime.now(timezone.utc)
    row = db.get(models.PushSubscription, ep_hash)
    if row is None:
        row = models.PushSubscription(
            endpoint_hash=ep_hash,
            endpoint=endpoint,
            p256dh=p256dh,
            auth_key=auth_key,
            user_id=user_id,
            user_agent=user_agent[:255],
            created_at=now,
            last_used_at=now,
        )
        db.add(row)
    else:
        row.p256dh = p256dh
        row.auth_key = auth_key
        if user_id:
            row.user_id = user_id
        if user_agent:
            row.user_agent = user_agent[:255]
        row.last_used_at = now
    db.flush()
    return row


def _default_transport(sub: models.PushSubscription, payload_json: str, vapid_cfg: dict[str, str]) -> int:
    """Deliver via optional pywebpush library if installed; returns HTTP status code."""
    try:
        from pywebpush import WebPushException, webpush  # type: ignore
    except ImportError:
        logger.info("webpush_transport_unavailable (pywebpush not installed)")
        return 501

    try:
        resp = webpush(
            subscription_info={
                "endpoint": sub.endpoint,
                "keys": {"p256dh": sub.p256dh, "auth": sub.auth_key},
            },
            data=payload_json,
            vapid_private_key=vapid_cfg["private_key"],
            vapid_claims={"sub": vapid_cfg["subject"]},
            timeout=8,
        )
        return int(getattr(resp, "status_code", 201) or 201)
    except WebPushException as exc:
        return int(getattr(getattr(exc, "response", None), "status_code", 500) or 500)
    except Exception:
        return 500


def send_push_batch(
    db,
    subscriptions: list[models.PushSubscription],
    payload: dict[str, Any],
    *,
    transport: Optional[Callable[[models.PushSubscription, str, dict[str, str]], int]] = None,
) -> dict[str, Any]:
    """Send Web Push payload in batch and automatically delete dead 404/410 endpoints."""
    vapid_cfg = get_vapid_config()
    if transport is None and not (vapid_cfg["public_key"] and vapid_cfg["private_key"]):
        return {
            "ok": False,
            "configured": False,
            "sent": 0,
            "failed": 0,
            "pruned_dead": 0,
            "missing_env": ["VAPID_PUBLIC_KEY", "VAPID_PRIVATE_KEY"],
        }

    sender = transport or _default_transport
    payload_json = json.dumps(payload, ensure_ascii=False)
    sent = 0
    failed = 0
    pruned = 0

    for sub in list(subscriptions):
        status_code = int(sender(sub, payload_json, vapid_cfg))
        if 200 <= status_code < 300:
            sent += 1
            sub.last_used_at = datetime.now(timezone.utc)
        elif status_code in (404, 410):
            # G5: Automatically remove expired / gone push endpoints
            db.delete(sub)
            pruned += 1
        else:
            failed += 1

    db.flush()
    return {
        "ok": True,
        "configured": True,
        "sent": sent,
        "failed": failed,
        "pruned_dead": pruned,
    }


def notify_order_status_changed(
    order_id: str,
    status_label_vi: str,
    *,
    user_id: Optional[str] = None,
    transport=None,
) -> dict[str, Any]:
    """G6 sample push scenario #1: order status changed."""
    db = models.SessionLocal()
    try:
        q = db.query(models.PushSubscription)
        if user_id:
            q = q.filter(models.PushSubscription.user_id == user_id)
        subs = q.limit(200).all()
        res = send_push_batch(
            db,
            subs,
            {
                "title": f"Cập nhật đơn hàng #{order_id}",
                "body": f"Đơn hàng của bạn đã chuyển sang trạng thái: {status_label_vi}.",
                "url": f"/tra-cuu?order={order_id}",
            },
            transport=transport,
        )
        db.commit()
        return res
    finally:
        db.close()


def notify_review_reply(
    order_id: str,
    *,
    user_id: Optional[str] = None,
    transport=None,
) -> dict[str, Any]:
    """G6 sample push scenario #2: admin replied to customer review."""
    db = models.SessionLocal()
    try:
        q = db.query(models.PushSubscription)
        if user_id:
            q = q.filter(models.PushSubscription.user_id == user_id)
        subs = q.limit(200).all()
        res = send_push_batch(
            db,
            subs,
            {
                "title": "DTHub đã phản hồi đánh giá của bạn",
                "body": f"Xem phản hồi mới nhất cho đánh giá đơn hàng #{order_id}.",
                "url": "/danh-gia",
            },
            transport=transport,
        )
        db.commit()
        return res
    finally:
        db.close()
