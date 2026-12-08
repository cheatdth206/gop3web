"""
Partner Reseller REST API v1 Blueprint (`partner_api_v1_bp`).

Endpoints:
- GET  /api/v1/balance  : Authenticated partner wallet balance (VNĐ + USDT), rate, discount %
- GET  /api/v1/products : Active categories & products with list price, wholesale partner price & live stock
- POST /api/v1/orders   : Atomic wallet-debited stock purchase with immediate item delivery in JSON

Security:
- Authenticated strictly via `X-API-Key` header hashed with SHA-256 against `TelegramWalletUser.api_key_hash`.
- Rejects missing/invalid keys with HTTP 401 and banned accounts with HTTP 403.
- Every response enforces `Cache-Control: private, no-store, no-cache, must-revalidate, max-age=0`.
"""

from __future__ import annotations

import logging

from flask import Blueprint, jsonify, request

from services.cache_headers import set_no_store
from services.tg_shop_i18n import normalize_lang
from services.tg_shop_stock_service import (
    list_categories_with_counts,
    list_products_in_category,
    purchase_digital_stock,
)
from services.tg_shop_wallet_service import (
    authenticate_partner_api_key,
    get_exchange_rate_usdt,
)
from validation import safe_int, safe_json_dict, safe_str

logger = logging.getLogger("routes.partner_api_v1")

partner_api_v1_bp = Blueprint("partner_api_v1_bp", __name__)


def _api_json(payload: dict, status_code: int = 200):
    resp = jsonify(payload)
    set_no_store(resp)
    return resp, status_code


def _extract_api_key_header() -> str:
    raw = str(request.headers.get("X-API-Key") or "").strip()
    if raw:
        return raw
    auth_hdr = str(request.headers.get("Authorization") or "").strip()
    if auth_hdr.lower().startswith("bearer "):
        return auth_hdr[7:].strip()
    return ""


def _authenticate_request():
    raw_key = _extract_api_key_header()
    user, reason = authenticate_partner_api_key(raw_key)
    if reason == "banned":
        return None, _api_json(
            {
                "ok": False,
                "success": False,
                "code": "ACCOUNT_BANNED",
                "error": "Tài khoản đại lý đã bị khóa.",
            },
            403,
        )
    if user is None or reason != "ok":
        return None, _api_json(
            {
                "ok": False,
                "success": False,
                "code": "UNAUTHORIZED",
                "error": "Thiếu hoặc sai X-API-Key.",
            },
            401,
        )
    return user, None


@partner_api_v1_bp.route("/api/v1/balance", methods=["GET"])
def api_v1_balance():
    user, err_resp = _authenticate_request()
    if err_resp is not None:
        return err_resp

    rate = get_exchange_rate_usdt()
    bal_vnd = int(user.balance_vnd or 0)
    bal_usdt = round(bal_vnd / rate, 4) if rate > 0 else 0.0
    return _api_json(
        {
            "ok": True,
            "success": True,
            "chat_id": str(user.chat_id),
            "balance_vnd": bal_vnd,
            "balance_usdt": bal_usdt,
            "exchange_rate_usdt": rate,
            "is_partner": bool(user.is_partner),
            "partner_discount_pct": float(user.partner_discount_pct or 0.0),
            "api_key_prefix": user.api_key_prefix,
        },
        200,
    )


@partner_api_v1_bp.route("/api/v1/products", methods=["GET"])
def api_v1_products():
    user, err_resp = _authenticate_request()
    if err_resp is not None:
        return err_resp

    lang = normalize_lang(request.args.get("lang") or user.lang or "vi")
    raw_cat = request.args.get("category_id")
    category_id = safe_int(raw_cat, default=0, min_v=0) if raw_cat not in (None, "") else None
    if category_id == 0:
        category_id = None

    rate = get_exchange_rate_usdt()
    is_partner = bool(user.is_partner)
    disc_pct = float(user.partner_discount_pct or 0.0) if is_partner else 0.0

    categories = list_categories_with_counts(lang=lang, active_only=True)
    products = list_products_in_category(
        category_id=category_id,
        lang=lang,
        active_only=True,
        partner_discount_pct=disc_pct,
        exchange_rate_usdt=rate,
    )

    public_products = [
        {
            "id": p["id"],
            "category_id": p["category_id"],
            "name": p["name"],
            "name_vi": p["name_vi"],
            "name_en": p["name_en"],
            "name_zh": p["name_zh"],
            "price_vnd": p["price_vnd"],
            "partner_price_vnd": p["partner_price_vnd"],
            "price_usdt": p["price_usdt"],
            "partner_price_usdt": p["partner_price_usdt"],
            "stock": p["stock"],
            "in_stock": p["in_stock"],
            "warranty_desc": p["warranty_desc"],
        }
        for p in products
    ]

    return _api_json(
        {
            "ok": True,
            "success": True,
            "lang": lang,
            "exchange_rate_usdt": rate,
            "is_partner": is_partner,
            "partner_discount_pct": disc_pct,
            "categories": categories,
            "products": public_products,
        },
        200,
    )


@partner_api_v1_bp.route("/api/v1/orders", methods=["POST"])
def api_v1_create_order():
    user, err_resp = _authenticate_request()
    if err_resp is not None:
        return err_resp

    data = safe_json_dict(request)
    product_id = safe_int(data.get("product_id"), default=0, min_v=0)
    raw_qty = data.get("quantity")
    if "quantity" not in data or raw_qty is None:
        quantity = 1
    else:
        quantity = safe_int(raw_qty, default=-1, min_v=-1, max_v=10_000_000)
    coupon_code = safe_str(data.get("coupon_code") or data.get("voucher_code"), max_len=40).upper()

    if product_id <= 0:
        return _api_json(
            {"ok": False, "success": False, "code": "INVALID_PRODUCT_ID", "error": "product_id không hợp lệ."},
            400,
        )
    if quantity < 1 or quantity > 500:
        return _api_json(
            {"ok": False, "success": False, "code": "INVALID_QUANTITY", "error": "quantity phải từ 1 đến 500."},
            400,
        )

    res = purchase_digital_stock(
        chat_id=user.chat_id,
        product_id=product_id,
        quantity=quantity,
        coupon_code=coupon_code,
        apply_partner_discount=True,
        source="partner_api_v1",
    )
    if not res.get("ok"):
        ec = str(res.get("error_code") or "purchase_failed")
        status_map = {
            "product_not_found": 404,
            "banned": 403,
            "insufficient_balance": 402,
            "out_of_stock": 409,
            "invalid_coupon": 400,
            "invalid_quantity": 400,
            "db_busy": 503,
        }
        return _api_json(
            {
                "ok": False,
                "success": False,
                "code": ec.upper(),
                "error": str(res.get("error") or "Không thể tạo đơn hàng."),
                **{k: v for k, v in res.items() if k in ("available_stock", "needed_vnd", "balance_vnd", "shortfall_vnd")},
            },
            status_map.get(ec, 400),
        )

    return _api_json(
        {
            "ok": True,
            "success": True,
            "order_code": res["order_code"],
            "product_id": res["product_id"],
            "product_name": res["product_name"],
            "quantity": res["quantity"],
            "list_unit_price_vnd": res["list_unit_price_vnd"],
            "unit_price_vnd": res["unit_price_vnd"],
            "partner_discount_pct": res["partner_discount_pct"],
            "subtotal_vnd": res["subtotal_vnd"],
            "coupon_code": res["coupon_code"],
            "coupon_discount_vnd": res["coupon_discount_vnd"],
            "total_paid_vnd": res["total_paid_vnd"],
            "total_paid_usdt": res["total_paid_usdt"],
            "balance_after_vnd": res["balance_after_vnd"],
            "items": res["items"],
            "warranty_desc": res["warranty_desc"],
        },
        200,
    )
