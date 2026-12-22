"""PWA manifest, offline fallback route, and Web Push subscription/send endpoints."""

from __future__ import annotations

import hmac
import os
import threading
import time

from flask import Blueprint, current_app, jsonify, make_response, render_template, request, send_from_directory

import models
from routes.admin import admin_required
from services.auth_session import get_current_user
from services.web_push import (
    delete_push_subscription,
    get_vapid_config,
    is_valid_push_endpoint,
    is_vapid_configured,
    normalize_order_id,
    notify_order_completed,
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


def _extract_internal_secret() -> str:
    header_secret = str(request.headers.get("X-Push-Secret") or "").strip()
    if header_secret:
        return header_secret
    auth_hdr = str(request.headers.get("Authorization") or "").strip()
    if auth_hdr.lower().startswith("bearer "):
        return auth_hdr[7:].strip()
    return ""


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


@pwa_push_bp.route("/api/push/subscribe", methods=["POST", "DELETE"])
def api_push_subscribe():
    if request.method == "DELETE":
        if not _check_rate_limit("push_unsub", 15):
            return jsonify({"ok": False, "error": "Bạn thao tác quá nhanh, vui lòng thử lại sau."}), 429
        data = safe_json_dict(request)
        endpoint = str(data.get("endpoint") or request.args.get("endpoint") or "").strip()
        if not is_valid_push_endpoint(endpoint):
            return jsonify({"ok": False, "error": "Endpoint không hợp lệ."}), 400
        db = models.SessionLocal()
        try:
            removed = delete_push_subscription(db, endpoint)
            db.commit()
            resp = jsonify({"ok": True, "unsubscribed": True, "removed": removed})
            resp.headers["Cache-Control"] = "no-store"
            return resp, 200
        finally:
            db.close()

    if not _check_rate_limit("push_sub", 15):
        return jsonify({"ok": False, "error": "Bạn thao tác quá nhanh, vui lòng thử lại sau."}), 429

    data = safe_json_dict(request)
    endpoint = str(data.get("endpoint") or "").strip()
    keys = data.get("keys") if isinstance(data.get("keys"), dict) else {}
    p256dh = str(keys.get("p256dh") or data.get("p256dh") or "").strip()
    auth_key = str(keys.get("auth") or data.get("auth") or "").strip()

    if not is_valid_push_endpoint(endpoint) or len(p256dh) < 16 or len(auth_key) < 8:
        return jsonify({"ok": False, "error": "Thông tin đăng ký Web Push không hợp lệ."}), 400

    user = get_current_user()
    order_id = normalize_order_id(data.get("order_id"))
    raw_contact = data.get("order_contact") or data.get("contact") or (user.get("phone") if user else None)
    order_contact = str(raw_contact or "").strip() or None

    db = models.SessionLocal()
    try:
        row = upsert_push_subscription(
            db,
            endpoint=endpoint,
            p256dh=p256dh,
            auth_key=auth_key,
            user_id=user["id"] if user else None,
            order_contact=order_contact,
            order_id=order_id,
            user_agent=str(request.headers.get("User-Agent") or ""),
        )
        db.commit()
        resp = jsonify(
            {
                "ok": True,
                "subscribed": True,
                "id": row.endpoint_hash,
                "order_id": row.order_id,
            }
        )
        resp.headers["Cache-Control"] = "no-store"
        return resp, 200
    except Exception:
        db.rollback()
        return jsonify({"ok": False, "error": "Không thể lưu đăng ký thông báo lúc này."}), 503
    finally:
        db.close()


@pwa_push_bp.route("/api/push/unsubscribe", methods=["POST"])
def api_push_unsubscribe():
    if not _check_rate_limit("push_unsub", 15):
        return jsonify({"ok": False, "error": "Bạn thao tác quá nhanh, vui lòng thử lại sau."}), 429

    data = safe_json_dict(request)
    endpoint = str(data.get("endpoint") or "").strip()
    if not is_valid_push_endpoint(endpoint):
        return jsonify({"ok": False, "error": "Endpoint không hợp lệ."}), 400

    db = models.SessionLocal()
    try:
        delete_push_subscription(db, endpoint)
        db.commit()
        resp = jsonify({"ok": True, "unsubscribed": True})
        resp.headers["Cache-Control"] = "no-store"
        return resp, 200
    finally:
        db.close()


@pwa_push_bp.route("/api/push/send", methods=["POST"])
def api_push_send_internal():
    """Internal-only Web Push trigger guarded by PUSH_INTERNAL_SECRET header."""
    expected = str(os.environ.get("PUSH_INTERNAL_SECRET") or "").strip()
    if not expected:
        resp = jsonify({"ok": False, "error": "PUSH_INTERNAL_SECRET chưa được cấu hình."})
        resp.headers["Cache-Control"] = "no-store"
        return resp, 503

    provided = _extract_internal_secret()
    if not provided or not hmac.compare_digest(provided, expected):
        resp = jsonify({"ok": False, "error": "Không có quyền gọi API nội bộ."})
        resp.headers["Cache-Control"] = "no-store"
        return resp, 401

    data = safe_json_dict(request)
    order_id = normalize_order_id(data.get("order_id"))
    if not order_id:
        resp = jsonify({"ok": False, "error": "Thiếu mã đơn hàng order_id."})
        resp.headers["Cache-Control"] = "no-store"
        return resp, 400

    user_id = str(data.get("user_id") or "").strip() or None
    order_contact = str(data.get("order_contact") or data.get("contact") or "").strip() or None
    package_name = str(data.get("package_name") or "").strip()[:120]
    title = str(data.get("title") or "").strip()[:120] or None
    body = str(data.get("body") or "").strip()[:240] or None
    url = str(data.get("url") or "").strip()[:240] or None

    res = notify_order_completed(
        order_id,
        user_id=user_id,
        order_contact=order_contact,
        package_name=package_name,
        title=title,
        body=body,
        url=url,
    )
    status_code = 200 if res.get("ok") else 503
    resp = jsonify(res)
    resp.headers["Cache-Control"] = "no-store"
    return resp, status_code


@pwa_push_bp.route("/api/admin/push/test", methods=["POST"])
@admin_required
def api_admin_push_test():
    """Admin-only test trigger for order status Web Push notification."""
    data = safe_json_dict(request)
    order_id = str(data.get("order_id") or "TEST001").strip().upper()[:32]
    status_label = str(data.get("status_label") or "Hoàn tất").strip()[:64]
    res = notify_order_status_changed(order_id, status_label)
    status_code = 200 if res.get("ok") else 503
    return jsonify(res), status_code
