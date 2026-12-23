"""Hardened SSR Order Lookup page (/tra-cuu) & whitelisted API (/api/tra-cuu) — Item D."""

from __future__ import annotations

import os

from flask import Blueprint, jsonify, make_response, render_template, request

import models
from config.bank_deeplinks import IOS_FALLBACK_TIMEOUT_MS, get_bank_deeplinks
from config.features import is_feature_enabled
from config_manager import config_manager
from services.auth_session import get_current_user
from services.trust_stats import get_trust_stats
from services.order_lookup_service import (
    LOOKUP_COOKIE_NAME,
    LOOKUP_SESSION_TTL_SECONDS,
    UNIFIED_NOT_FOUND_MSG,
    authorize_order_lookup,
    build_order_share_url,
    check_lookup_rate_limit,
    clear_lookup_failures,
    record_lookup_failure,
    resolve_order_vietqr_url,
    serialize_order_whitelisted,
    set_lookup_session_cookie,
    verify_lookup_session_cookie,
    verify_order_share_token,
)
from validation import safe_json_dict

order_lookup_bp = Blueprint("order_lookup_bp", __name__)


def _client_ip() -> str:
    return (request.headers.get("X-Forwarded-For") or request.remote_addr or "127.0.0.1").split(",")[0].strip()


def _canonical_origin() -> str:
    return str(os.environ.get("APP_BASE_URL") or "https://dth206.vercel.app").strip().rstrip("/")


def _can_cancel_verified_order(order, db) -> bool:
    """UI eligibility is advisory; the cancel route verifies it again under a row lock."""
    from routes.orders import order_owned_by_current_browser

    if str(order.status or "").upper() not in {"PENDING", "WAITING_PAYMENT"}:
        return False
    if (order.paid_at or order.bank_trans_id or order.partner_order_id or order.is_notified
            or order.batch_code or order.get_extra("batch_code")
            or order.get_extra("partial_paid_total") or order.get_extra("paid_by_voucher")):
        return False
    if not order_owned_by_current_browser(order):
        return False
    return db.query(models.ProcessedTransaction.transaction_id).filter(
        models.ProcessedTransaction.matched_order_id == order.order_id
    ).first() is None


@order_lookup_bp.route("/tra-cuu", methods=["GET"])
@order_lookup_bp.route("/don-hang/<order_id>", methods=["GET"])
def order_lookup_page(order_id: str | None = None):
    """D2: SSR Order Lookup supporting ?order=XXXX and /don-hang/<id> deep links + dynamic SEO metadata."""
    deep_order = str(order_id or request.args.get("order") or request.args.get("code") or "").strip().lstrip("#").upper()
    share_token = str(request.args.get("token") or "").strip()
    deeplinks_enabled = is_feature_enabled("bank_and_order_deeplinks")
    current_user = get_current_user()
    order_data = None
    verified_order_obj = None
    ui_state = "empty"
    noindex = False
    can_cancel_order = False

    if deep_order:
        cookie_oid, was_expired = verify_lookup_session_cookie(request, expected_order_id=deep_order)
        if was_expired and not current_user and not (deeplinks_enabled and share_token):
            ui_state = "expired"
            noindex = True
        else:
            db = models.SessionLocal()
            try:
                # SSR auto-display if owner (Mode a), valid lookup cookie (Mode b), OR valid share ?token=xxx (Feature 84)
                order_obj = db.query(models.Order).filter(models.Order.order_id == deep_order).first()
                if order_obj is not None:
                    order_uid = str(getattr(order_obj, "user_id", "") or "").strip()
                    if current_user and order_uid and str(current_user.get("id")) == order_uid:
                        order_data = serialize_order_whitelisted(order_obj)
                        verified_order_obj = order_obj
                        ui_state = "found"
                    elif cookie_oid == deep_order and not order_uid:
                        order_data = serialize_order_whitelisted(order_obj)
                        verified_order_obj = order_obj
                        ui_state = "found"
                    elif deeplinks_enabled and share_token and verify_order_share_token(order_obj, share_token):
                        order_data = serialize_order_whitelisted(order_obj)
                        verified_order_obj = order_obj
                        ui_state = "found"
                        noindex = True
                if verified_order_obj is not None and cookie_oid == deep_order:
                    can_cancel_order = _can_cancel_verified_order(verified_order_obj, db)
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
    support_url = str((get_trust_stats(cfg) or {}).get("support_url") or "/tra-cuu").strip() or "/tra-cuu"
    order_qr_url = resolve_order_vietqr_url(verified_order_obj, cfg=cfg) if (deeplinks_enabled and verified_order_obj is not None) else ""
    order_share_url = build_order_share_url(verified_order_obj, origin) if (deeplinks_enabled and verified_order_obj is not None) else ""
    premium_delivery = None
    if verified_order_obj is not None:
        try:
            from services.revenue_automation import get_order_premium_delivery_view
            premium_delivery = get_order_premium_delivery_view(verified_order_obj)
        except Exception:
            premium_delivery = None

    resp = make_response(
        render_template(
            "order_lookup.html",
            deep_order=deep_order,
            current_user=current_user,
            order_data=order_data,
            can_cancel_order=can_cancel_order,
            premium_delivery=premium_delivery,
            share_token=share_token,
            ui_state=ui_state,
            page_title=page_title,
            page_desc=page_desc,
            canonical_url=canonical_url,
            noindex=noindex,
            session_ttl_minutes=LOOKUP_SESSION_TTL_SECONDS // 60,
            support_url=support_url,
            order_qr_url=order_qr_url,
            order_share_url=order_share_url,
            bank_deeplinks=get_bank_deeplinks() if deeplinks_enabled else [],
            ios_fallback_timeout_ms=IOS_FALLBACK_TIMEOUT_MS,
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
        resp_body = {
            "ok": True,
            "order": safe_order,
            "can_cancel": _can_cancel_verified_order(order, db) if request.method == "POST" else False,
            "expires_in_seconds": LOOKUP_SESSION_TTL_SECONDS,
        }
        if is_feature_enabled("bank_and_order_deeplinks"):
            try:
                cfg_for_qr = config_manager.load_config()
            except Exception:
                cfg_for_qr = {}
            resp_body["qr_url"] = resolve_order_vietqr_url(order, cfg=cfg_for_qr)
            resp_body["share_url"] = build_order_share_url(order, _canonical_origin())
        try:
            from services.revenue_automation import get_order_premium_delivery_view
            prem_view = get_order_premium_delivery_view(order)
            if prem_view is not None:
                resp_body["premium_delivery"] = prem_view
        except Exception:
            pass
        resp = jsonify(resp_body)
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
