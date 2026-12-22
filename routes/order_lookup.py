"""Hardened SSR Order Lookup page (/tra-cuu) & whitelisted API (/api/tra-cuu) — Item D."""

from __future__ import annotations

import os

from flask import Blueprint, jsonify, make_response, render_template, request

import models
from config_manager import config_manager
from services.auth_session import get_current_user
from services.trust_stats import get_trust_stats
from services.order_lookup_service import (
    LOOKUP_COOKIE_NAME,
    LOOKUP_SESSION_TTL_SECONDS,
    UNIFIED_NOT_FOUND_MSG,
    authorize_order_lookup,
    check_lookup_rate_limit,
    clear_lookup_failures,
    record_lookup_failure,
    serialize_order_whitelisted,
    set_lookup_session_cookie,
    verify_lookup_session_cookie,
)
from validation import safe_json_dict

order_lookup_bp = Blueprint("order_lookup_bp", __name__)


def _client_ip() -> str:
    return (request.headers.get("X-Forwarded-For") or request.remote_addr or "127.0.0.1").split(",")[0].strip()


def _canonical_origin() -> str:
    return str(os.environ.get("APP_BASE_URL") or "https://dth206.vercel.app").strip().rstrip("/")


@order_lookup_bp.route("/tra-cuu", methods=["GET"])
@order_lookup_bp.route("/don-hang/<order_id>", methods=["GET"])
def order_lookup_page(order_id: str | None = None):
    """D2: SSR Order Lookup supporting ?order=XXXX and /don-hang/<id> deep links + dynamic SEO metadata."""
    deep_order = str(order_id or request.args.get("order") or request.args.get("code") or "").strip().lstrip("#").upper()
    current_user = get_current_user()
    order_data = None
    ui_state = "empty"
    noindex = False

    if deep_order:
        cookie_oid, was_expired = verify_lookup_session_cookie(request, expected_order_id=deep_order)
        if was_expired and not current_user:
            ui_state = "expired"
            noindex = True
        else:
            db = models.SessionLocal()
            try:
                # SSR auto-display ONLY if user owns order (Mode a) OR holds a valid 15-min lookup cookie (Mode b)
                order_obj = db.query(models.Order).filter(models.Order.order_id == deep_order).first()
                if order_obj is not None:
                    order_uid = str(getattr(order_obj, "user_id", "") or "").strip()
                    if current_user and order_uid and str(current_user.get("id")) == order_uid:
                        order_data = serialize_order_whitelisted(order_obj)
                        ui_state = "found"
                    elif cookie_oid == deep_order and not order_uid:
                        order_data = serialize_order_whitelisted(order_obj)
                        ui_state = "found"
                if order_data is None:
                    # Security (Item D1/D2): NEVER distinguish non-existent vs unverified orders in SSR (no existence oracle)
                    ui_state = "need_verify"
                    noindex = True
            finally:
                db.close()

    origin = _canonical_origin()
    if order_data:
        page_title = f"Đơn hàng #{order_data['order_id']} • Tra cứu đơn DTHub"
        page_desc = f"Trạng thái đơn hàng #{order_data['order_id']} ({order_data['package_name']}) tại DTHub."
        canonical_url = f"{origin}/tra-cuu?order={order_data['order_id']}"
    else:
        page_title = "Tra Cứu Đơn Hàng • DTHub"
        page_desc = "Tra cứu tiến độ đơn hàng DTHub an toàn bằng đăng nhập Email hoặc mã đơn kết hợp số điện thoại đặt hàng."
        canonical_url = f"{origin}/tra-cuu"

    try:
        cfg = config_manager.load_config()
    except Exception:
        cfg = {}
    support_url = str((get_trust_stats(cfg) or {}).get("support_url") or "/track").strip() or "/track"

    resp = make_response(
        render_template(
            "order_lookup.html",
            deep_order=deep_order,
            current_user=current_user,
            order_data=order_data,
            ui_state=ui_state,
            page_title=page_title,
            page_desc=page_desc,
            canonical_url=canonical_url,
            noindex=noindex,
            session_ttl_minutes=LOOKUP_SESSION_TTL_SECONDS // 60,
            support_url=support_url,
        )
    )
    resp.headers["Cache-Control"] = "private, no-store, max-age=0"
    return resp


@order_lookup_bp.route("/api/tra-cuu", methods=["POST", "GET"])
def api_order_lookup_strict():
    """D1 + D5: Strictly verified 2-mode lookup API with rate limit, 5-fail lockout, and field whitelist."""
    ip = _client_ip()
    allowed, retry_after = check_lookup_rate_limit(ip)
    if not allowed:
        resp = jsonify(
            {
                "ok": False,
                "error": "Bạn tra cứu quá nhiều lần. Vui lòng thử lại sau ít phút.",
                "retry_after": retry_after,
            }
        )
        resp.headers["Retry-After"] = str(retry_after)
        resp.headers["Cache-Control"] = "no-store"
        return resp, 429

    if request.method == "POST":
        data = safe_json_dict(request)
        order_code = str(data.get("order_code") or data.get("order") or "").strip()
        phone = str(data.get("phone") or "").strip()
    else:
        order_code = str(request.args.get("order_code") or request.args.get("order") or "").strip()
        phone = str(request.args.get("phone") or "").strip()

    current_user = get_current_user()
    if not order_code:
        record_lookup_failure(ip)
        resp = jsonify({"ok": False, "error": UNIFIED_NOT_FOUND_MSG})
        resp.headers["Cache-Control"] = "no-store"
        return resp, 404

    db = models.SessionLocal()
    try:
        order = authorize_order_lookup(
            db,
            order_code=order_code,
            phone=phone,
            current_user=current_user,
        )
        if order is None:
            locked = record_lookup_failure(ip)
            status = 429 if locked else 404
            msg = "Bạn đã nhập sai quá 5 lần. Vui lòng thử lại sau 15 phút." if locked else UNIFIED_NOT_FOUND_MSG
            resp = jsonify({"ok": False, "error": msg})
            resp.headers["Cache-Control"] = "no-store"
            return resp, status

        clear_lookup_failures(ip)
        safe_order = serialize_order_whitelisted(order)
        resp = jsonify(
            {
                "ok": True,
                "order": safe_order,
                "expires_in_seconds": LOOKUP_SESSION_TTL_SECONDS,
            }
        )
        set_lookup_session_cookie(resp, safe_order["order_id"], request)
        resp.headers["Cache-Control"] = "private, no-store, max-age=0"
        return resp, 200
    finally:
        db.close()


@order_lookup_bp.route("/api/tra-cuu/clear", methods=["POST"])
def api_order_lookup_clear():
    resp = jsonify({"ok": True})
    resp.delete_cookie(LOOKUP_COOKIE_NAME, path="/", samesite="Lax")
    resp.headers["Cache-Control"] = "no-store"
    return resp, 200
