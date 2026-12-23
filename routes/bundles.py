"""
Dynamic Bundle Builder Blueprint (Phase 17A — Track 1B).

Exports `bundles_bp` registered by `app.py` via `_register_blueprint_if_available`.
- Admin page & CRUD APIs (protected by `@admin_required` + global CSRF on `/api/admin/*`):
    GET    /admin/bundles
    GET    /api/admin/bundles
    GET    /api/admin/bundles/catalog
    POST   /api/admin/bundles
    PUT    /api/admin/bundles/<int:bundle_id>
    DELETE /api/admin/bundles/<int:bundle_id>
    POST   /api/admin/bundles/<int:bundle_id>/toggle
- Public Combo checkout API:
    POST   /api/bundles/order
"""

from __future__ import annotations

import html
import logging
import urllib.parse

from flask import Blueprint, jsonify, redirect, render_template, request

import models
from routes.admin import _build_admin_page_ctx, admin_required, is_admin_authenticated
from routes.orders import (
    build_privacy_consent_error_payload,
    check_order_rate_limit,
    get_client_ip,
    is_privacy_consent_explicitly_rejected,
    verify_turnstile,
)
from services import bundle_service
from validation import safe_json_dict, safe_str

logger = logging.getLogger("routes.bundles")

bundles_bp = Blueprint("bundles_bp", __name__)


def _no_store_response(payload: dict, status_code: int = 200):
    resp = jsonify(payload)
    resp.headers["Cache-Control"] = "private, no-cache, no-store, must-revalidate, max-age=0"
    resp.headers["Pragma"] = "no-cache"
    resp.headers["Expires"] = "0"
    return resp, status_code


# ==============================================================================
# ADMIN PAGE & CRUD ENDPOINTS
# ==============================================================================


@bundles_bp.route("/admin/bundles", methods=["GET"])
def admin_bundles_page():
    """Render Admin Dynamic Bundle Builder page (redirects to /admin/login if unauthenticated)."""
    if not is_admin_authenticated():
        next_param = urllib.parse.quote(request.path or "/admin/bundles", safe="/")
        return redirect(f"/admin/login?next={next_param}")
    ctx = _build_admin_page_ctx("bundles")
    ctx["bundle_catalog"] = bundle_service.get_service_catalog_for_builder()
    return render_template("admin/bundles.html", **ctx)


@bundles_bp.route("/api/admin/bundles", methods=["GET"])
@admin_required
def api_admin_list_bundles():
    status_filter = safe_str(request.args.get("status") or "all", max_len=20).lower()
    q = safe_str(request.args.get("q"), max_len=120)
    bundles = bundle_service.list_bundles(active_only=False, q=q, status_filter=status_filter)
    stats = bundle_service.get_bundle_stats()
    catalog = bundle_service.get_service_catalog_for_builder()
    return _no_store_response({
        "ok": True,
        "success": True,
        "bundles": bundles,
        "stats": stats,
        "catalog": catalog,
    }, 200)


@bundles_bp.route("/api/admin/bundles/catalog", methods=["GET"])
@admin_required
def api_admin_bundles_catalog():
    """
    Unified 4-category active service catalog for Dynamic Bundle Builder:
    `categories: { hot, locket, premium, mxh }` (100% active MXH packages, zero limit,
    zero internal provider/partner leaks, strict `private, no-store`).
    """
    catalog = bundle_service.get_unified_bundle_catalog()
    return _no_store_response({
        "ok": True,
        "success": True,
        **catalog,
    }, 200)


@bundles_bp.route("/api/admin/bundles", methods=["POST"])
@admin_required
def api_admin_create_bundle():
    data = safe_json_dict(request)
    payload, status_code = bundle_service.create_bundle(data)
    if payload.get("ok"):
        payload["stats"] = bundle_service.get_bundle_stats()
    return _no_store_response(payload, status_code)


@bundles_bp.route("/api/admin/bundles/seed-drafts", methods=["POST"])
@admin_required
def api_admin_seed_bundle_drafts():
    payload, status = bundle_service.seed_starter_drafts()
    return _no_store_response(payload, status)


@bundles_bp.route("/api/admin/bundles/<int:bundle_id>", methods=["PUT"])
@admin_required
def api_admin_update_bundle(bundle_id: int):
    data = safe_json_dict(request)
    payload, status_code = bundle_service.update_bundle(bundle_id, data)
    if payload.get("ok"):
        payload["stats"] = bundle_service.get_bundle_stats()
    return _no_store_response(payload, status_code)


@bundles_bp.route("/api/admin/bundles/<int:bundle_id>", methods=["DELETE"])
@admin_required
def api_admin_delete_bundle(bundle_id: int):
    payload, status_code = bundle_service.delete_bundle(bundle_id)
    if payload.get("ok"):
        payload["stats"] = bundle_service.get_bundle_stats()
    return _no_store_response(payload, status_code)


@bundles_bp.route("/api/admin/bundles/<int:bundle_id>/toggle", methods=["POST"])
@admin_required
def api_admin_toggle_bundle(bundle_id: int):
    data = safe_json_dict(request)
    is_active = data.get("is_active") if "is_active" in data else None
    payload, status_code = bundle_service.toggle_bundle(bundle_id, is_active=is_active)
    if payload.get("ok"):
        payload["stats"] = bundle_service.get_bundle_stats()
    return _no_store_response(payload, status_code)


# ==============================================================================
# PUBLIC COMBO CHECKOUT ENDPOINT
# ==============================================================================


@bundles_bp.route("/api/public/bundle-offers", methods=["GET"])
def api_public_bundle_offers():
    rows = bundle_service.list_bundles(active_only=True)
    return _no_store_response({"ok": True, "bundles": [{
        "id": r.get("id"), "slug": r.get("slug"), "title": r.get("title"), "promo_price": r.get("promo_price"), "original_price": r.get("original_price"),
        "items": [{"service_type": i.get("service_type"), "package_name": i.get("package_name"),
                    "package_id": i.get("package_id"), "package_type": i.get("package_type"),
                    "quantity": i.get("quantity"), "input_type": i.get("input_type")}
                  for i in (r.get("items") or [])]
    } for r in rows[:3]]}, 200)


@bundles_bp.route("/api/bundles/order", methods=["POST"])
def api_public_create_bundle_order():
    """
    Create a unified Combo order (1 parent code + 1 VietQR + N child orders).
    Applies privacy consent, IP rate-limiting, Turnstile (when configured),
    blacklist, and optional Firewall check (when `services.firewall_service` exists).
    """
    data = safe_json_dict(request)
    client_ip = get_client_ip()

    if is_privacy_consent_explicitly_rejected(data):
        return _no_store_response(build_privacy_consent_error_payload(), 400)

    if not check_order_rate_limit(client_ip):
        msg = "Bạn đang tạo đơn quá nhanh (tối đa 5 đơn/phút). Vui lòng đợi trong giây lát!"
        return _no_store_response({"ok": False, "success": False, "msg": msg, "error": msg}, 429)

    turnstile_token = data.get("cf-turnstile-response") or data.get("turnstile_token")
    if not verify_turnstile(turnstile_token, client_ip):
        msg = "Xác thực bảo mật Turnstile thất bại."
        return _no_store_response({"ok": False, "success": False, "msg": msg, "error": msg}, 400)

    bundle_key = (
        data.get("bundle_slug")
        if data.get("bundle_slug") not in (None, "")
        else (
            data.get("slug")
            if data.get("slug") not in (None, "")
            else (
                data.get("bundle_id")
                if data.get("bundle_id") not in (None, "")
                else data.get("id")
            )
        )
    )
    if bundle_key in (None, ""):
        msg = "Vui lòng chọn gói Combo cần đặt."
        return _no_store_response({"ok": False, "success": False, "msg": msg, "error": msg}, 400)

    raw_zalo = (
        data.get("zalo")
        if data.get("zalo") is not None
        else (data.get("phone") if data.get("phone") is not None else data.get("customer_zalo"))
    )

    if "targets_map" in data:
        targets_map = data.get("targets_map")
    elif "targets" in data:
        targets_map = data.get("targets")
    elif "items_targets" in data:
        targets_map = data.get("items_targets")
    else:
        targets_map = {}

    raw_ref = data.get("ref_code") or data.get("ref") or request.args.get("ref") or request.args.get("ref_code")
    ref_code = (
        models.normalize_affiliate_ref_code(raw_ref)
        if hasattr(models, "normalize_affiliate_ref_code")
        else safe_str(raw_ref, max_len=16).upper()
    )

    payload, status_code = bundle_service.create_bundle_order(
        bundle_slug_or_id=bundle_key,
        zalo=raw_zalo,
        targets_map=targets_map,
        client_ip=client_ip,
        ref_code=ref_code,
    )

    if status_code == 200 and payload.get("ok"):
        try:
            from services.telegram_bot import send_telegram_msg

            b_title = str((payload.get("bundle") or {}).get("title") or "Combo Ưu Đãi")
            p_code = str(payload.get("order_id") or "")
            amt_fmt = str(payload.get("amount_formatted") or "")
            n_children = len(payload.get("children") or [])
            zalo_safe = safe_str(raw_zalo, max_len=24)
            send_telegram_msg(
                f"🎁 <b>[ĐƠN COMBO MỚI: #{html.escape(p_code)}]</b>\n"
                f"• Gói: <b>{html.escape(b_title)}</b> ({n_children} dịch vụ)\n"
                f"• Tổng thanh toán: <b>{html.escape(amt_fmt)}</b>\n"
                f"• Zalo: <code>{html.escape(zalo_safe)}</code>\n"
                f"⏳ <i>Đang chờ khách quét mã VietQR...</i>"
            )
        except Exception as tg_err:
            logger.warning("[api_public_create_bundle_order telegram warning] %s", tg_err)

    return _no_store_response(payload, status_code)
