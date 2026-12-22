"""Web Push VAPID subscription manager, targeted order-completed sender, and 404/410 dead-endpoint cleaner."""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
from datetime import datetime, timezone
from typing import Any, Callable, Iterable, Optional
from urllib.parse import urlparse

from sqlalchemy import or_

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


def normalize_order_contact(raw: Optional[str]) -> Optional[str]:
    """Normalize phone / email / telegram_id contact identifier for subscription matching."""
    val = str(raw or "").strip()
    if not val:
        return None
    if "@" in val and "." in val:
        return val.lower()[:128]
    if val.lower().startswith("tg:"):
        digits = re.sub(r"\D+", "", val[3:])
        return f"tg:{digits}" if digits else None
    digits = re.sub(r"\D+", "", val)
    if digits.startswith("84") and len(digits) == 11:
        digits = "0" + digits[2:]
    if re.fullmatch(r"0[35789]\d{8}", digits):
        return digits
    if digits and len(digits) >= 5 and val == digits:
        return digits[:64]
    return val[:128]


def normalize_order_id(raw: Optional[str]) -> Optional[str]:
    val = str(raw or "").strip().lstrip("#").upper()
    if not val:
        return None
    cleaned = re.sub(r"[^A-Z0-9_-]", "", val)
    return cleaned[:32] if cleaned else None


def upsert_push_subscription(
    db,
    *,
    endpoint: str,
    p256dh: str,
    auth_key: str,
    user_id: Optional[str] = None,
    order_contact: Optional[str] = None,
    order_id: Optional[str] = None,
    user_agent: str = "",
) -> models.PushSubscription:
    ep_hash = hash_endpoint(endpoint)
    now = datetime.now(timezone.utc)
    norm_contact = normalize_order_contact(order_contact)
    norm_order = normalize_order_id(order_id)
    row = db.get(models.PushSubscription, ep_hash)
    if row is None:
        row = models.PushSubscription(
            endpoint_hash=ep_hash,
            endpoint=endpoint,
            p256dh=p256dh,
            auth_key=auth_key,
            user_id=user_id,
            order_contact=norm_contact,
            order_id=norm_order,
            user_agent=user_agent[:255],
            created_at=now,
            last_used_at=now,
            last_seen=now,
        )
        db.add(row)
    else:
        row.p256dh = p256dh
        row.auth_key = auth_key
        if user_id:
            row.user_id = user_id
        if norm_contact:
            row.order_contact = norm_contact
        if norm_order:
            row.order_id = norm_order
        if user_agent:
            row.user_agent = user_agent[:255]
        row.last_used_at = now
        row.last_seen = now
    db.flush()
    return row


def delete_push_subscription(db, endpoint: str) -> bool:
    """Remove a push subscription by endpoint. Returns True if a row existed and was deleted."""
    row = db.get(models.PushSubscription, hash_endpoint(endpoint))
    if row is None:
        return False
    db.delete(row)
    db.flush()
    return True


def _default_transport(sub: models.PushSubscription, payload_json: str, vapid_cfg: dict[str, str]) -> int:
    """Deliver via VAPID using optional pywebpush; returns HTTP status code."""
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
            timeout=5,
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
    now = datetime.now(timezone.utc)

    for sub in list(subscriptions):
        status_code = int(sender(sub, payload_json, vapid_cfg))
        if 200 <= status_code < 300:
            sent += 1
            sub.last_used_at = now
            sub.last_seen = now
        elif status_code in (404, 410):
            # Automatically remove expired / gone push endpoints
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


def _query_matching_order_subscriptions(
    db,
    *,
    order_id: Optional[str] = None,
    user_id: Optional[str] = None,
    order_contact: Optional[str] = None,
    extra_contacts: Optional[Iterable[Optional[str]]] = None,
    limit: int = 100,
) -> list[models.PushSubscription]:
    conditions = []
    norm_oid = normalize_order_id(order_id)
    if norm_oid:
        conditions.append(models.PushSubscription.order_id == norm_oid)

    clean_uid = str(user_id or "").strip()
    if clean_uid:
        conditions.append(models.PushSubscription.user_id == clean_uid)

    contact_set: set[str] = set()
    for raw_c in [order_contact, *(list(extra_contacts) if extra_contacts else [])]:
        nc = normalize_order_contact(raw_c)
        if nc:
            contact_set.add(nc)
            if nc.startswith("tg:"):
                contact_set.add(nc[3:])
            elif nc.isdigit() and not nc.startswith("0"):
                contact_set.add(f"tg:{nc}")
    if contact_set:
        conditions.append(models.PushSubscription.order_contact.in_(sorted(contact_set)))

    if not conditions:
        return []

    return (
        db.query(models.PushSubscription)
        .filter(or_(*conditions))
        .limit(limit)
        .all()
    )


def notify_order_completed(
    order_id: str,
    *,
    user_id: Optional[str] = None,
    order_contact: Optional[str] = None,
    extra_contacts: Optional[Iterable[Optional[str]]] = None,
    package_name: str = "",
    title: Optional[str] = None,
    body: Optional[str] = None,
    url: Optional[str] = None,
    transport=None,
) -> dict[str, Any]:
    """Send Web Push notification when an order transitions to COMPLETED."""
    norm_oid = normalize_order_id(order_id) or str(order_id or "").strip().upper()
    target_url = str(url or f"/don-hang/{norm_oid}").strip()
    if not target_url.startswith("/"):
        target_url = f"/don-hang/{norm_oid}"

    pkg_suffix = f" ({package_name.strip()})" if str(package_name or "").strip() else ""
    payload = {
        "title": str(title or f"Đơn hàng #{norm_oid} đã hoàn tất!"),
        "body": str(body or f"Đơn hàng #{norm_oid}{pkg_suffix} đã xử lý xong. Bấm để xem chi tiết."),
        "icon": "/static/icons/icon-192.png",
        "badge": "/static/icons/icon-192.png",
        "tag": f"dthub-order-{norm_oid}",
        "url": target_url,
        "data": {"url": target_url, "order_id": norm_oid},
    }

    db = models.SessionLocal()
    try:
        subs = _query_matching_order_subscriptions(
            db,
            order_id=norm_oid,
            user_id=user_id,
            order_contact=order_contact,
            extra_contacts=extra_contacts,
        )
        if not subs:
            return {
                "ok": True,
                "configured": is_vapid_configured() or transport is not None,
                "matched": 0,
                "sent": 0,
                "failed": 0,
                "pruned_dead": 0,
                "url": target_url,
            }
        res = send_push_batch(db, subs, payload, transport=transport)
        db.commit()
        res["matched"] = len(subs)
        res["url"] = target_url
        return res
    finally:
        db.close()


def notify_order_status_changed(
    order_id: str,
    status_label_vi: str,
    *,
    user_id: Optional[str] = None,
    transport=None,
) -> dict[str, Any]:
    """G6 sample push scenario #1: order status changed."""
    norm_oid = normalize_order_id(order_id) or str(order_id or "").strip().upper()
    target_url = f"/don-hang/{norm_oid}"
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
                "title": f"Cập nhật đơn hàng #{norm_oid}",
                "body": f"Đơn hàng của bạn đã chuyển sang trạng thái: {status_label_vi}.",
                "icon": "/static/icons/icon-192.png",
                "badge": "/static/icons/icon-192.png",
                "url": target_url,
                "data": {"url": target_url, "order_id": norm_oid},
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
                "icon": "/static/icons/icon-192.png",
                "badge": "/static/icons/icon-192.png",
                "url": "/danh-gia",
                "data": {"url": "/danh-gia", "order_id": str(order_id)},
            },
            transport=transport,
        )
        db.commit()
        return res
    finally:
        db.close()
