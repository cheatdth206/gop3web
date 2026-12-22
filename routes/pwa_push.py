"""PWA manifest, offline fallback route, and Web Push subscription endpoints (Item G)."""

from __future__ import annotations

import os
import threading
import time

from flask import Blueprint, current_app, jsonify, make_response, render_template, request, send_from_directory

import models
from routes.admin import admin_required
from services.auth_session import get_current_user
from services.web_push import (
    get_vapid_config,
    hash_endpoint,
    is_valid_push_endpoint,
    is_vapid_configured,
    notify_order_status_changed,
    upsert_push_subscription,
)
from validation import safe_json_dict

pwa_push_bp = Blueprint("pwa_push_bp", __name__)

_RL_LOCK = threading.Lock()
_RL_BUCKETS: dict[str, list[float]] = {}


def _check_rate_limit(scope: str, limit: int = 10, window_sec: float = 60.0) -> bool:
    ip = (request.headers.get("X-Forwarded-For") or request.remote_addr or "127.0.0.1").split(",")[0].strip()
    key = f"{scope}:{ip}"
    now = time.monotonic()
    cutoff = now - window_sec
    with _RL_LOCK:
        if len(_RL_BUCKETS) > 2048:
            for k in [bk for bk, ts in _RL_BUCKETS.items() if not ts or ts[-1] <= cutoff]:
                _RL_BUCKETS.pop(k, None)
        hist = [t for t in _RL_BUCKETS.get(key, []) if t > cutoff]
        if len(hist) >= limit:
            _RL_BUCKETS[key] = hist
            return False
        hist.append(now)
        _RL_BUCKETS[key] = hist
        return True


@pwa_push_bp.route("/offline", methods=["GET"])
def offline_page():
    resp = make_response(render_template("offline.html"))
    resp.headers["Cache-Control"] = "public, max-age=3600"
    return resp


@pwa_push_bp.route("/manifest.webmanifest", methods=["GET"])
def web_app_manifest():
    static_dir = os.path.join(current_app.root_path, "static")
    resp = make_response(send_from_directory(static_dir, "manifest.webmanifest", mimetype="application/manifest+json"))
    resp.headers["Cache-Control"] = "public, max-age=3600"
    return resp


@pwa_push_bp.route("/api/push/vapid-key", methods=["GET"])
def api_push_vapid_key():
    cfg = get_vapid_config()
    resp = jsonify(
        {
            "ok": True,
            "configured": is_vapid_configured(),
            "public_key": cfg["public_key"] if cfg["public_key"] else None,
        }
    )
    resp.headers["Cache-Control"] = "no-store"
    return resp, 200


@pwa_push_bp.route("/api/push/subscribe", methods=["POST"])
def api_push_subscribe():
    if not _check_rate_limit("push_sub", 10):
        return jsonify({"ok": False, "error": "Bạn thao tác quá nhanh, vui lòng thử lại sau."}), 429

    data = safe_json_dict(request)
    endpoint = str(data.get("endpoint") or "").strip()
    keys = data.get("keys") if isinstance(data.get("keys"), dict) else {}
    p256dh = str(keys.get("p256dh") or "").strip()
    auth_key = str(keys.get("auth") or "").strip()

    if not is_valid_push_endpoint(endpoint) or len(p256dh) < 16 or len(auth_key) < 8:
        return jsonify({"ok": False, "error": "Thông tin đăng ký Web Push không hợp lệ."}), 400

    user = get_current_user()
    db = models.SessionLocal()
    try:
        upsert_push_subscription(
            db,
            endpoint=endpoint,
            p256dh=p256dh,
            auth_key=auth_key,
            user_id=user["id"] if user else None,
            user_agent=str(request.headers.get("User-Agent") or ""),
        )
        db.commit()
        resp = jsonify({"ok": True, "subscribed": True})
        resp.headers["Cache-Control"] = "no-store"
        return resp, 200
    except Exception:
        db.rollback()
        return jsonify({"ok": False, "error": "Không thể lưu đăng ký thông báo lúc này."}), 503
    finally:
        db.close()


@pwa_push_bp.route("/api/push/unsubscribe", methods=["POST"])
def api_push_unsubscribe():
    if not _check_rate_limit("push_unsub", 10):
        return jsonify({"ok": False, "error": "Bạn thao tác quá nhanh, vui lòng thử lại sau."}), 429

    data = safe_json_dict(request)
    endpoint = str(data.get("endpoint") or "").strip()
    if not is_valid_push_endpoint(endpoint):
        return jsonify({"ok": False, "error": "Endpoint không hợp lệ."}), 400

    db = models.SessionLocal()
    try:
        row = db.get(models.PushSubscription, hash_endpoint(endpoint))
        if row is not None:
            db.delete(row)
            db.commit()
        resp = jsonify({"ok": True, "unsubscribed": True})
        resp.headers["Cache-Control"] = "no-store"
        return resp, 200
    finally:
        db.close()


@pwa_push_bp.route("/api/admin/push/test", methods=["POST"])
@admin_required
def api_admin_push_test():
    """G6: Admin-only test trigger for order status Web Push notification."""
    data = safe_json_dict(request)
    order_id = str(data.get("order_id") or "TEST001").strip().upper()[:32]
    status_label = str(data.get("status_label") or "Hoàn tất").strip()[:64]
    res = notify_order_status_changed(order_id, status_label)
    status_code = 200 if res.get("ok") else 503
    return jsonify(res), status_code
