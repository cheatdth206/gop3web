"""
Web Admin Digital Stock Vault & Telegram Wallet Management Blueprint (`admin_stock_vault_bp`).

Routes:
- GET  /admin/stock-vault
- GET  /api/admin/stock-vault/overview
- CRUD /api/admin/stock-vault/categories, /products
- POST /api/admin/stock-vault/products/<id>/import  (JSON text or multipart .txt, skips duplicates, runs FIFO)
- GET  /api/admin/stock-vault/products/<id>/export  (download available stock .txt)
- GET  /api/admin/stock-vault/products/<id>/items
- DEL  /api/admin/stock-vault/items/<id>
- GET  /api/admin/stock-vault/users
- POST /api/admin/stock-vault/users/<chat_id>/wallet
- POST /api/admin/stock-vault/users/<chat_id>/partner
- POST /api/admin/stock-vault/users/<chat_id>/ban
- GET  /api/admin/stock-vault/preorders
- POST /api/admin/stock-vault/preorders/<preorder_code>/cancel
- GET  /api/admin/stock-vault/usdt-deposits
- POST /api/admin/stock-vault/usdt-deposits/<tx_code>/approve
- POST /api/admin/stock-vault/usdt-deposits/<tx_code>/reject
- POST /api/admin/stock-vault/settings
"""

from __future__ import annotations

import logging

from flask import Blueprint, Response, jsonify, redirect, render_template, request
from sqlalchemy import func, or_

import models
from routes.admin import admin_required
from services.cache_headers import set_no_store
from services.tg_shop_stock_service import (
    bulk_import_stock_items,
    cancel_digital_preorder,
    complete_telegram_order,
    ensure_categories_seeded,
    list_categories_with_counts,
    list_products_in_category,
    list_telegram_orders,
    refund_telegram_order,
    sync_premium_catalog_to_stock_vault,
)
from services.tg_shop_wallet_service import (
    admin_adjust_wallet,
    approve_usdt_deposit,
    get_binance_pay_id,
    get_exchange_rate_usdt,
    get_or_create_wallet_user,
    get_referral_percent,
    reject_usdt_deposit,
    set_binance_pay_id,
    set_exchange_rate_usdt,
    _write_app_config_value,
    SETTING_KEY_REFERRAL_PERCENT,
)
from validation import safe_float, safe_int, safe_json_dict, safe_str

logger = logging.getLogger("routes.admin_stock_vault")

admin_stock_vault_bp = Blueprint("admin_stock_vault_bp", __name__)


def _is_admin() -> bool:
    try:
        import app as app_mod

        return bool(app_mod.is_admin_authenticated())
    except Exception:
        return False


def _require_admin_page():
    if not _is_admin():
        import urllib.parse
        next_param = urllib.parse.quote(request.path or "/admin", safe="/")
        return redirect(f"/admin/login?next={next_param}")
    return None


@admin_stock_vault_bp.route("/admin/stock-vault", methods=["GET"])
def admin_stock_vault_page():
    redir = _require_admin_page()
    if redir is not None:
        return redir
    return render_template("admin/stock_vault.html", active_page="stock_vault", current_page="stock_vault")


@admin_stock_vault_bp.route("/api/admin/stock-vault/overview", methods=["GET"])
@admin_required
def api_stock_vault_overview():
    db = models.SessionLocal()
    try:
        ensure_categories_seeded(db=db)
        sync_premium_catalog_to_stock_vault(db=db, force=False)
        db.commit()
        rate = get_exchange_rate_usdt(db=db)
        pay_id = get_binance_pay_id(db=db)
        ref_pct = get_referral_percent(db=db)

        categories = list_categories_with_counts(lang="vi", active_only=False, db=db)
        products = list_products_in_category(category_id=None, lang="vi", active_only=False, exchange_rate_usdt=rate, db=db)

        avail_total = int(
            db.query(func.count(models.DigitalStockItem.id))
            .filter(models.DigitalStockItem.status == "available")
            .scalar()
            or 0
        )
        sold_total = int(
            db.query(func.count(models.DigitalStockItem.id))
            .filter(models.DigitalStockItem.status == "sold")
            .scalar()
            or 0
        )
        pending_preorders = int(
            db.query(func.count(models.DigitalPreOrder.id))
            .filter(models.DigitalPreOrder.status == "preorder_pending")
            .scalar()
            or 0
        )
        pending_usdt = int(
            db.query(func.count(models.TelegramWalletTx.id))
            .filter(
                models.TelegramWalletTx.tx_type == "deposit_usdt",
                models.TelegramWalletTx.status == "pending",
            )
            .scalar()
            or 0
        )
        users_count = int(db.query(func.count(models.TelegramWalletUser.id)).scalar() or 0)
        partners_count = int(
            db.query(func.count(models.TelegramWalletUser.id))
            .filter(models.TelegramWalletUser.is_partner == True)  # noqa: E712
            .scalar()
            or 0
        )
        total_wallet_vnd = int(
            db.query(func.coalesce(func.sum(models.TelegramWalletUser.balance_vnd), 0)).scalar() or 0
        )

        return jsonify({
            "ok": True,
            "success": True,
            "stats": {
                "categories_count": len(categories),
                "products_count": len(products),
                "available_stock_count": avail_total,
                "sold_stock_count": sold_total,
                "pending_preorders_count": pending_preorders,
                "pending_usdt_count": pending_usdt,
                "wallet_users_count": users_count,
                "partners_count": partners_count,
                "total_wallet_balance_vnd": total_wallet_vnd,
            },
            "settings": {
                "exchange_rate_usdt": rate,
                "binance_pay_id": pay_id,
                "referral_percent": ref_pct,
            },
            "categories": categories,
            "products": products,
        })
    except Exception as exc:
        db.rollback()
        logger.error("[api_stock_vault_overview error] %s", exc)
        logger.exception("Internal error in stock_vault route: %s", exc)
        return jsonify({"ok": False, "error": "Lỗi hệ thống nội bộ, vui lòng thử lại sau."}), 500
    finally:
        db.close()


# ==============================================================================
# CATEGORIES CRUD
# ==============================================================================


@admin_stock_vault_bp.route("/api/admin/stock-vault/telegram-orders", methods=["GET"])
@admin_required
def api_stock_vault_list_tg_orders():
    status_filter = safe_str(request.args.get("status"), max_len=24)
    search = safe_str(request.args.get("q"), max_len=80)
    limit = safe_int(request.args.get("limit"), default=100, min_v=1, max_v=300)
    res = list_telegram_orders(status_filter=status_filter, search=search, limit=limit)
    return jsonify(res), (200 if res.get("ok") else 500)


@admin_stock_vault_bp.route("/api/admin/stock-vault/telegram-orders/<string:order_code>/complete", methods=["POST"])
@admin_required
def api_stock_vault_complete_tg_order(order_code: str):
    data = safe_json_dict(request)
    note = safe_str(data.get("delivery_info") or data.get("note"), max_len=2000)
    res = complete_telegram_order(order_code, delivery_note=note, admin_actor="web_admin")
    return jsonify(res), (200 if res.get("ok") else 400)


@admin_stock_vault_bp.route("/api/admin/stock-vault/telegram-orders/<string:order_code>/refund", methods=["POST"])
@admin_required
def api_stock_vault_refund_tg_order(order_code: str):
    data = safe_json_dict(request)
    reason = safe_str(data.get("reason"), max_len=200) or "Admin hoàn tiền từ Web Admin"
    res = refund_telegram_order(order_code, reason=reason, admin_actor="web_admin")
    return jsonify(res), (200 if res.get("ok") else 400)


@admin_stock_vault_bp.route("/api/admin/stock-vault/sync-premium", methods=["POST"])
@admin_required
def api_stock_vault_sync_premium():
    """Force 1:1 mirror sync of live Web Chợ Premium (?tab=premium) into Bot Stock Vault."""
    db = models.SessionLocal()
    try:
        res = sync_premium_catalog_to_stock_vault(db=db, force=True)
        if not res.get("ok"):
            db.rollback()
            return jsonify({"ok": False, "success": False, "error": res.get("error") or "Đồng bộ thất bại."}), 500
        db.commit()
        if res.get("reason") == "no_premium_config":
            return jsonify({
                "ok": True,
                "success": True,
                **res,
                "msg": "Chưa có dữ liệu Chợ Premium trong DB để đồng bộ.",
            })
        return jsonify({
            "ok": True,
            "success": True,
            **res,
            "msg": (
                f"Đã đồng bộ 1:1 từ Chợ Premium: {res.get('services_count', 0)} dịch vụ • "
                f"{res.get('products_count', 0)} gói (Tạo mới {res.get('created', 0)}, "
                f"Cập nhật {res.get('updated', 0)}, Tạm ẩn {res.get('deactivated', 0)})."
            ),
        })
    except Exception as exc:
        db.rollback()
        logger.exception("Internal error in api_stock_vault_sync_premium: %s", exc)
        return jsonify({"ok": False, "success": False, "error": "Lỗi hệ thống nội bộ khi đồng bộ Chợ Premium."}), 500
    finally:
        db.close()


@admin_stock_vault_bp.route("/api/admin/stock-vault/categories", methods=["GET"])
@admin_required
def api_stock_vault_list_categories():
    cats = list_categories_with_counts(lang="vi", active_only=False)
    return jsonify({"ok": True, "categories": cats})


@admin_stock_vault_bp.route("/api/admin/stock-vault/categories", methods=["POST"])
@admin_required
def api_stock_vault_create_category():
    data = safe_json_dict(request)
    name_vi = safe_str(data.get("name_vi"), max_len=120)
    if not name_vi:
        return jsonify({"ok": False, "error": "Tên danh mục (VI) không được để trống."}), 400
    name_en = safe_str(data.get("name_en"), max_len=120) or name_vi
    name_zh = safe_str(data.get("name_zh"), max_len=120) or name_vi
    sort_order = safe_int(data.get("sort_order"), default=10, min_v=0, max_v=9999)
    is_active = bool(data.get("is_active", True))

    db = models.SessionLocal()
    try:
        cat = models.DigitalStockCategory(
            name_vi=name_vi,
            name_en=name_en,
            name_zh=name_zh,
            sort_order=sort_order,
            is_active=is_active,
        )
        db.add(cat)
        db.commit()
        db.refresh(cat)
        return jsonify({"ok": True, "category": cat.to_dict()}), 201
    except Exception as exc:
        db.rollback()
        logger.exception("Internal error in stock_vault route: %s", exc)
        return jsonify({"ok": False, "error": "Lỗi hệ thống nội bộ, vui lòng thử lại sau."}), 500
    finally:
        db.close()


@admin_stock_vault_bp.route("/api/admin/stock-vault/categories/<int:cat_id>", methods=["PUT", "PATCH"])
@admin_required
def api_stock_vault_update_category(cat_id: int):
    data = safe_json_dict(request)
    db = models.SessionLocal()
    try:
        cat = db.get(models.DigitalStockCategory, cat_id)
        if cat is None:
            return jsonify({"ok": False, "error": "Không tìm thấy danh mục."}), 404
        if "name_vi" in data:
            val = safe_str(data.get("name_vi"), max_len=120)
            if not val:
                return jsonify({"ok": False, "error": "Tên danh mục (VI) không được trống."}), 400
            cat.name_vi = val
        if "name_en" in data:
            cat.name_en = safe_str(data.get("name_en"), max_len=120) or cat.name_vi
        if "name_zh" in data:
            cat.name_zh = safe_str(data.get("name_zh"), max_len=120) or cat.name_vi
        if "sort_order" in data:
            cat.sort_order = safe_int(data.get("sort_order"), default=cat.sort_order, min_v=0, max_v=9999)
        if "is_active" in data:
            cat.is_active = bool(data.get("is_active"))
        db.commit()
        db.refresh(cat)
        return jsonify({"ok": True, "category": cat.to_dict()})
    except Exception as exc:
        db.rollback()
        logger.exception("Internal error in stock_vault route: %s", exc)
        return jsonify({"ok": False, "error": "Lỗi hệ thống nội bộ, vui lòng thử lại sau."}), 500
    finally:
        db.close()


@admin_stock_vault_bp.route("/api/admin/stock-vault/categories/<int:cat_id>", methods=["DELETE"])
@admin_required
def api_stock_vault_delete_category(cat_id: int):
    db = models.SessionLocal()
    try:
        cat = db.get(models.DigitalStockCategory, cat_id)
        if cat is None:
            return jsonify({"ok": False, "error": "Không tìm thấy danh mục."}), 404
        prod_cnt = db.query(models.DigitalStockProduct).filter(models.DigitalStockProduct.category_id == cat_id).count()
        if prod_cnt > 0:
            return jsonify({"ok": False, "error": f"Không thể xóa danh mục đang chứa {prod_cnt} sản phẩm. Hãy chuyển hoặc xóa sản phẩm trước."}), 409
        db.delete(cat)
        db.commit()
        return jsonify({"ok": True, "deleted_id": cat_id})
    except Exception as exc:
        db.rollback()
        logger.exception("Internal error in stock_vault route: %s", exc)
        return jsonify({"ok": False, "error": "Lỗi hệ thống nội bộ, vui lòng thử lại sau."}), 500
    finally:
        db.close()


# ==============================================================================
# PRODUCTS CRUD
# ==============================================================================


@admin_stock_vault_bp.route("/api/admin/stock-vault/products", methods=["GET"])
@admin_required
def api_stock_vault_list_products():
    raw_cat = request.args.get("category_id")
    cat_id = safe_int(raw_cat, default=0, min_v=0) if raw_cat not in (None, "") else None
    if cat_id == 0:
        cat_id = None
    prods = list_products_in_category(category_id=cat_id, lang="vi", active_only=False)
    return jsonify({"ok": True, "products": prods})


@admin_stock_vault_bp.route("/api/admin/stock-vault/products", methods=["POST"])
@admin_required
def api_stock_vault_create_product():
    data = safe_json_dict(request)
    category_id = safe_int(data.get("category_id"), default=0, min_v=0)
    name_vi = safe_str(data.get("name_vi"), max_len=160)
    price_vnd = safe_int(data.get("price_vnd"), default=-1, min_v=-1)
    if category_id <= 0 or not name_vi or price_vnd < 0:
        return jsonify({"ok": False, "error": "Vui lòng nhập đầy đủ danh mục, tên sản phẩm và giá VNĐ >= 0."}), 400

    name_en = safe_str(data.get("name_en"), max_len=160) or name_vi
    name_zh = safe_str(data.get("name_zh"), max_len=160) or name_vi
    warranty_desc = safe_str(data.get("warranty_desc"), max_len=1000) or "Bảo hành theo quy định DTHub"
    sort_order = safe_int(data.get("sort_order"), default=10, min_v=0, max_v=9999)
    is_active = bool(data.get("is_active", True))
    prem_key = safe_str(data.get("premium_service_key"), max_len=64) or None

    db = models.SessionLocal()
    try:
        if db.get(models.DigitalStockCategory, category_id) is None:
            return jsonify({"ok": False, "error": f"Không tìm thấy danh mục #{category_id}."}), 404
        prod = models.DigitalStockProduct(
            category_id=category_id,
            name_vi=name_vi,
            name_en=name_en,
            name_zh=name_zh,
            price_vnd=price_vnd,
            warranty_desc=warranty_desc,
            sort_order=sort_order,
            is_active=is_active,
            premium_service_key=prem_key,
        )
        db.add(prod)
        db.commit()
        db.refresh(prod)
        bc_info = {}
        if bool(prod.is_active):
            try:
                from services.telegram_customer_service import broadcast_new_stock_to_customers

                bc_info = broadcast_new_stock_to_customers(int(prod.id), event_type="new_item", added_count=0, db=db)
            except Exception as bc_exc:
                logger.warning("[create_product broadcast warning] prod=%s: %s", prod.id, bc_exc)
        d = prod.to_dict()
        d["stock"] = 0
        d["available_stock"] = 0
        d["sold_count"] = 0
        return jsonify({"ok": True, "product": d, "broadcast": bc_info}), 201
    except Exception as exc:
        db.rollback()
        logger.exception("Internal error in stock_vault route: %s", exc)
        return jsonify({"ok": False, "error": "Lỗi hệ thống nội bộ, vui lòng thử lại sau."}), 500
    finally:
        db.close()


@admin_stock_vault_bp.route("/api/admin/stock-vault/products/<int:prod_id>", methods=["PUT", "PATCH"])
@admin_required
def api_stock_vault_update_product(prod_id: int):
    data = safe_json_dict(request)
    db = models.SessionLocal()
    try:
        prod = db.get(models.DigitalStockProduct, prod_id)
        if prod is None:
            return jsonify({"ok": False, "error": "Không tìm thấy sản phẩm."}), 404
        if "category_id" in data:
            cid = safe_int(data.get("category_id"), default=0, min_v=0)
            if cid <= 0 or db.get(models.DigitalStockCategory, cid) is None:
                return jsonify({"ok": False, "error": "Danh mục không hợp lệ."}), 400
            prod.category_id = cid
        if "name_vi" in data:
            nv = safe_str(data.get("name_vi"), max_len=160)
            if not nv:
                return jsonify({"ok": False, "error": "Tên sản phẩm không được trống."}), 400
            prod.name_vi = nv
        if "name_en" in data:
            prod.name_en = safe_str(data.get("name_en"), max_len=160) or prod.name_vi
        if "name_zh" in data:
            prod.name_zh = safe_str(data.get("name_zh"), max_len=160) or prod.name_vi
        if "price_vnd" in data:
            p_val = safe_int(data.get("price_vnd"), default=-1, min_v=-1)
            if p_val < 0:
                return jsonify({"ok": False, "error": "Giá VNĐ phải >= 0."}), 400
            prod.price_vnd = p_val
        if "warranty_desc" in data:
            prod.warranty_desc = safe_str(data.get("warranty_desc"), max_len=1000)
        if "sort_order" in data:
            prod.sort_order = safe_int(data.get("sort_order"), default=prod.sort_order, min_v=0, max_v=9999)
        if "is_active" in data:
            prod.is_active = bool(data.get("is_active"))
        if "premium_service_key" in data:
            prod.premium_service_key = safe_str(data.get("premium_service_key"), max_len=64) or None
        db.commit()
        db.refresh(prod)
        return jsonify({"ok": True, "product": prod.to_dict()})
    except Exception as exc:
        db.rollback()
        logger.exception("Internal error in stock_vault route: %s", exc)
        return jsonify({"ok": False, "error": "Lỗi hệ thống nội bộ, vui lòng thử lại sau."}), 500
    finally:
        db.close()


@admin_stock_vault_bp.route("/api/admin/stock-vault/products/<int:prod_id>", methods=["DELETE"])
@admin_required
def api_stock_vault_delete_product(prod_id: int):
    db = models.SessionLocal()
    try:
        prod = db.get(models.DigitalStockProduct, prod_id)
        if prod is None:
            return jsonify({"ok": False, "error": "Không tìm thấy sản phẩm."}), 404
        pending_po = (
            db.query(models.DigitalPreOrder)
            .filter(
                models.DigitalPreOrder.product_id == prod_id,
                models.DigitalPreOrder.status == "preorder_pending",
            )
            .count()
        )
        if pending_po > 0:
            return jsonify({"ok": False, "error": f"Sản phẩm còn {pending_po} đơn đặt trước đang chờ. Hãy hủy/giao hết trước khi xóa."}), 409
        db.query(models.DigitalStockItem).filter(
            models.DigitalStockItem.product_id == prod_id,
            models.DigitalStockItem.status == "available",
        ).delete(synchronize_session=False)
        sold_cnt = db.query(models.DigitalStockItem).filter(models.DigitalStockItem.product_id == prod_id).count()
        po_cnt = db.query(models.DigitalPreOrder).filter(models.DigitalPreOrder.product_id == prod_id).count()
        if sold_cnt > 0 or po_cnt > 0:
            prod.is_active = False
            db.commit()
            return jsonify({"ok": True, "soft_disabled": True, "product_id": prod_id, "msg": "Sản phẩm có lịch sử giao dịch nên đã được chuyển sang Tạm ẩn."})
        db.delete(prod)
        db.commit()
        return jsonify({"ok": True, "deleted_id": prod_id})
    except Exception as exc:
        db.rollback()
        logger.exception("Internal error in stock_vault route: %s", exc)
        return jsonify({"ok": False, "error": "Lỗi hệ thống nội bộ, vui lòng thử lại sau."}), 500
    finally:
        db.close()


# ==============================================================================
# BULK STOCK IMPORT, VIEW & EXPORT (.TXT)
# ==============================================================================


@admin_stock_vault_bp.route("/api/admin/stock-vault/products/<int:prod_id>/import", methods=["POST"])
@admin_required
def api_stock_vault_bulk_import(prod_id: int):
    parts: list[str] = []
    if request.files and "file" in request.files:
        f = request.files["file"]
        raw_bytes = f.read() or b""
        if raw_bytes:
            parts.append(raw_bytes.decode("utf-8", errors="replace"))
    if request.form and request.form.get("items_text"):
        parts.append(str(request.form.get("items_text") or ""))
    if request.is_json:
        data = safe_json_dict(request)
        if isinstance(data.get("lines"), list):
            parts.append("\n".join(str(x) for x in data["lines"]))
        elif data.get("items_text") or data.get("content") or data.get("items"):
            parts.append(str(data.get("items_text") or data.get("content") or data.get("items") or ""))

    combined_text = "\n".join(p for p in parts if p)
    if not combined_text.strip():
        return jsonify({"ok": False, "error": "Không có dữ liệu nào để nạp kho."}), 400

    raw_cost = (data.get("acquisition_cost_vnd") if request.is_json else request.form.get("acquisition_cost_vnd"))
    acquisition_cost = None
    if raw_cost is not None and str(raw_cost).strip() != "":
        cost_str = str(raw_cost).strip()
        if not cost_str.isascii() or not cost_str.isdigit() or len(cost_str) > 9 or int(cost_str) > 500_000_000:
            return jsonify({"ok": False, "error": "Giá vốn mỗi tài khoản phải là số nguyên VNĐ từ 0 đến 500.000.000đ."}), 400
        acquisition_cost = int(cost_str)
    res = bulk_import_stock_items(prod_id, combined_text, trigger_fifo=True, acquisition_cost_vnd=acquisition_cost)
    if not res.get("ok"):
        return jsonify(res), 400
    try:
        import app as _app_mod
        if hasattr(_app_mod, "invalidate_runtime_caches"):
            _app_mod.invalidate_runtime_caches()
    except Exception:
        pass
    return jsonify(res), 200


@admin_stock_vault_bp.route("/api/admin/stock-vault/products/<int:prod_id>/export", methods=["GET"])
@admin_required
def api_stock_vault_export_txt(prod_id: int):
    db = models.SessionLocal()
    try:
        prod = db.get(models.DigitalStockProduct, prod_id)
        if prod is None:
            return jsonify({"ok": False, "error": "Không tìm thấy sản phẩm."}), 404
        items = (
            db.query(models.DigitalStockItem)
            .filter(
                models.DigitalStockItem.product_id == prod_id,
                models.DigitalStockItem.status == "available",
            )
            .order_by(models.DigitalStockItem.id.asc())
            .all()
        )
        body = "\n".join(str(it.secret_payload or "") for it in items)
        if body:
            body += "\n"
        resp = Response(body, mimetype="text/plain")
        resp.headers["Content-Disposition"] = f'attachment; filename="stock_product_{prod_id}.txt"'
        set_no_store(resp)
        return resp
    except Exception as exc:
        db.rollback()
        logger.exception("Internal error in stock_vault route: %s", exc)
        return jsonify({"ok": False, "error": "Lỗi hệ thống nội bộ, vui lòng thử lại sau."}), 500
    finally:
        db.close()


@admin_stock_vault_bp.route("/api/admin/stock-vault/products/<int:prod_id>/items", methods=["GET"])
@admin_required
def api_stock_vault_list_items(prod_id: int):
    status_filter = safe_str(request.args.get("status"), max_len=24).lower()
    limit = safe_int(request.args.get("limit"), default=100, min_v=1, max_v=500)
    db = models.SessionLocal()
    try:
        q = db.query(models.DigitalStockItem).filter(models.DigitalStockItem.product_id == prod_id)
        if status_filter in ("available", "sold"):
            q = q.filter(models.DigitalStockItem.status == status_filter)
        rows = q.order_by(models.DigitalStockItem.id.desc()).limit(limit).all()
        return jsonify({"ok": True, "items": [r.to_dict(include_secret=True) for r in rows]})
    except Exception as exc:
        db.rollback()
        logger.exception("Internal error in stock_vault route: %s", exc)
        return jsonify({"ok": False, "error": "Lỗi hệ thống nội bộ, vui lòng thử lại sau."}), 500
    finally:
        db.close()


@admin_stock_vault_bp.route("/api/admin/stock-vault/items/<int:item_id>", methods=["DELETE"])
@admin_required
def api_stock_vault_delete_item(item_id: int):
    db = models.SessionLocal()
    try:
        it = db.get(models.DigitalStockItem, item_id)
        if it is None:
            return jsonify({"ok": False, "error": "Không tìm thấy item."}), 404
        if str(it.status or "").lower() != "available":
            return jsonify({"ok": False, "error": "Không thể xóa item đã bán."}), 409
        db.delete(it)
        db.commit()
        return jsonify({"ok": True, "deleted_id": item_id})
    except Exception as exc:
        db.rollback()
        logger.exception("Internal error in stock_vault route: %s", exc)
        return jsonify({"ok": False, "error": "Lỗi hệ thống nội bộ, vui lòng thử lại sau."}), 500
    finally:
        db.close()


# ==============================================================================
# WALLET USERS, PARTNER DISCOUNT & BAN/UNBAN
# ==============================================================================


@admin_stock_vault_bp.route("/api/admin/stock-vault/users", methods=["GET"])
@admin_required
def api_stock_vault_list_users():
    q_text = safe_str(request.args.get("q"), max_len=80)
    limit = safe_int(request.args.get("limit"), default=80, min_v=1, max_v=200)
    db = models.SessionLocal()
    try:
        q = db.query(models.TelegramWalletUser)
        if q_text:
            like_q = f"%{q_text}%"
            q = q.filter(
                or_(
                    models.TelegramWalletUser.chat_id.ilike(like_q),
                    models.TelegramWalletUser.username.ilike(like_q),
                    models.TelegramWalletUser.full_name.ilike(like_q),
                    models.TelegramWalletUser.zalo_phone.ilike(like_q),
                )
            )
        rows = q.order_by(models.TelegramWalletUser.balance_vnd.desc(), models.TelegramWalletUser.id.desc()).limit(limit).all()
        return jsonify({"ok": True, "users": [u.to_dict() for u in rows]})
    except Exception as exc:
        db.rollback()
        logger.exception("Internal error in stock_vault route: %s", exc)
        return jsonify({"ok": False, "error": "Lỗi hệ thống nội bộ, vui lòng thử lại sau."}), 500
    finally:
        db.close()


@admin_stock_vault_bp.route("/api/admin/stock-vault/users/<string:chat_id>/wallet", methods=["POST"])
@admin_required
def api_stock_vault_adjust_wallet(chat_id: str):
    data = safe_json_dict(request)
    try:
        delta_vnd = int(data.get("delta_vnd"))
    except (TypeError, ValueError):
        return jsonify({"ok": False, "error": "delta_vnd phải là số nguyên khác 0."}), 400
    reason = safe_str(data.get("reason") or data.get("note"), max_len=300) or "Admin Web điều chỉnh ví"
    res = admin_adjust_wallet(chat_id, delta_vnd, reason=reason)
    if not res.get("ok"):
        return jsonify(res), 400
    return jsonify(res), 200


@admin_stock_vault_bp.route("/api/admin/stock-vault/users/<string:chat_id>/partner", methods=["POST"])
@admin_required
def api_stock_vault_set_partner(chat_id: str):
    data = safe_json_dict(request)
    is_partner = bool(data.get("is_partner", False))
    disc_pct = safe_float(data.get("partner_discount_pct"), default=0.0, min_v=0.0, max_v=90.0)
    db = models.SessionLocal()
    try:
        u, _ = get_or_create_wallet_user(chat_id, db=db)
        u.is_partner = is_partner
        u.partner_discount_pct = round(disc_pct, 2)
        db.commit()
        db.refresh(u)
        return jsonify({"ok": True, "user": u.to_dict()})
    except Exception as exc:
        db.rollback()
        logger.exception("Internal error in stock_vault route: %s", exc)
        return jsonify({"ok": False, "error": "Lỗi hệ thống nội bộ, vui lòng thử lại sau."}), 500
    finally:
        db.close()


@admin_stock_vault_bp.route("/api/admin/stock-vault/users/<string:chat_id>/ban", methods=["POST"])
@admin_required
def api_stock_vault_set_ban(chat_id: str):
    data = safe_json_dict(request)
    is_banned = bool(data.get("is_banned", True))
    db = models.SessionLocal()
    try:
        u, _ = get_or_create_wallet_user(chat_id, db=db)
        u.is_banned = is_banned
        db.commit()
        db.refresh(u)
        return jsonify({"ok": True, "user": u.to_dict()})
    except Exception as exc:
        db.rollback()
        logger.exception("Internal error in stock_vault route: %s", exc)
        return jsonify({"ok": False, "error": "Lỗi hệ thống nội bộ, vui lòng thử lại sau."}), 500
    finally:
        db.close()


# ==============================================================================
# PRE-ORDERS, BINANCE USDT DEPOSITS & QUICK SETTINGS
# ==============================================================================


@admin_stock_vault_bp.route("/api/admin/stock-vault/preorders", methods=["GET"])
@admin_required
def api_stock_vault_list_preorders():
    status_filter = safe_str(request.args.get("status"), max_len=24).lower()
    limit = safe_int(request.args.get("limit"), default=80, min_v=1, max_v=200)
    db = models.SessionLocal()
    try:
        q = db.query(models.DigitalPreOrder)
        if status_filter in ("preorder_pending", "fulfilled", "cancelled"):
            q = q.filter(models.DigitalPreOrder.status == status_filter)
        rows = q.order_by(models.DigitalPreOrder.created_at.asc(), models.DigitalPreOrder.id.asc()).limit(limit).all()
        pids = list({int(r.product_id) for r in rows})
        pmap = {}
        if pids:
            for p in db.query(models.DigitalStockProduct).filter(models.DigitalStockProduct.id.in_(pids)).all():
                pmap[int(p.id)] = str(p.name_vi or "")
        out = []
        for r in rows:
            d = r.to_dict()
            d["product_name"] = pmap.get(int(r.product_id), f"#{r.product_id}")
            out.append(d)
        return jsonify({"ok": True, "preorders": out})
    except Exception as exc:
        db.rollback()
        logger.exception("Internal error in stock_vault route: %s", exc)
        return jsonify({"ok": False, "error": "Lỗi hệ thống nội bộ, vui lòng thử lại sau."}), 500
    finally:
        db.close()


@admin_stock_vault_bp.route("/api/admin/stock-vault/preorders/<string:preorder_code>/cancel", methods=["POST"])
@admin_required
def api_stock_vault_cancel_preorder(preorder_code: str):
    res = cancel_digital_preorder(chat_id=None, preorder_code=preorder_code, allow_admin=True)
    if not res.get("ok"):
        return jsonify(res), 400
    return jsonify(res), 200


@admin_stock_vault_bp.route("/api/admin/stock-vault/usdt-deposits", methods=["GET"])
@admin_required
def api_stock_vault_list_usdt_deposits():
    status_filter = safe_str(request.args.get("status"), max_len=24).lower()
    limit = safe_int(request.args.get("limit"), default=60, min_v=1, max_v=200)
    db = models.SessionLocal()
    try:
        q = db.query(models.TelegramWalletTx).filter(models.TelegramWalletTx.tx_type == "deposit_usdt")
        if status_filter in ("pending", "completed", "rejected"):
            q = q.filter(models.TelegramWalletTx.status == status_filter)
        rows = q.order_by(models.TelegramWalletTx.created_at.desc(), models.TelegramWalletTx.id.desc()).limit(limit).all()
        return jsonify({"ok": True, "deposits": [r.to_dict() for r in rows]})
    except Exception as exc:
        db.rollback()
        logger.exception("Internal error in stock_vault route: %s", exc)
        return jsonify({"ok": False, "error": "Lỗi hệ thống nội bộ, vui lòng thử lại sau."}), 500
    finally:
        db.close()


@admin_stock_vault_bp.route("/api/admin/stock-vault/usdt-deposits/<string:tx_code>/approve", methods=["POST"])
@admin_required
def api_stock_vault_approve_usdt(tx_code: str):
    res = approve_usdt_deposit(tx_code, admin_actor="web_admin")
    if not res.get("ok"):
        return jsonify(res), 400
    return jsonify(res), 200


@admin_stock_vault_bp.route("/api/admin/stock-vault/usdt-deposits/<string:tx_code>/reject", methods=["POST"])
@admin_required
def api_stock_vault_reject_usdt(tx_code: str):
    data = safe_json_dict(request)
    reason = safe_str(data.get("reason"), max_len=240) or "Từ chối từ Web Admin"
    res = reject_usdt_deposit(tx_code, reason=reason, admin_actor="web_admin")
    if not res.get("ok"):
        return jsonify(res), 400
    return jsonify(res), 200


@admin_stock_vault_bp.route("/api/admin/stock-vault/settings", methods=["POST"])
@admin_required
def api_stock_vault_save_settings():
    data = safe_json_dict(request)
    try:
        if "exchange_rate_usdt" in data:
            set_exchange_rate_usdt(float(data.get("exchange_rate_usdt")))
        if "binance_pay_id" in data:
            set_binance_pay_id(str(data.get("binance_pay_id") or ""))
        if "referral_percent" in data:
            rp = safe_float(data.get("referral_percent"), default=5.0, min_v=0.0, max_v=50.0)
            _write_app_config_value(SETTING_KEY_REFERRAL_PERCENT, f"{rp:g}")
        return jsonify({
            "ok": True,
            "settings": {
                "exchange_rate_usdt": get_exchange_rate_usdt(),
                "binance_pay_id": get_binance_pay_id(),
                "referral_percent": get_referral_percent(),
            },
        })
    except Exception as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400
