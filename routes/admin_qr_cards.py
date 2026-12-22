"""Admin printable A6 QR catalog cards routes (/admin/qr-cards & /api/admin/qr-cards/generate)."""

from __future__ import annotations

from flask import Blueprint, abort, jsonify, make_response, redirect, render_template, request

from config.features import is_feature_enabled
from routes.admin import admin_required, is_admin_authenticated
from services.qr_catalog_cards import build_selected_qr_cards, get_qr_catalog_services
from validation import safe_json_dict

admin_qr_cards_bp = Blueprint("admin_qr_cards_bp", __name__)


@admin_qr_cards_bp.route("/admin/qr-cards", methods=["GET"])
def admin_qr_cards_page():
    if not is_admin_authenticated():
        return redirect("/admin/login")
    if not is_feature_enabled("admin_qr_cards"):
        abort(404)
    services = get_qr_catalog_services(include_qr=True)
    resp = make_response(
        render_template(
            "admin/qr_cards.html",
            active_page="qr_cards",
            qr_services=services,
        )
    )
    resp.headers["Cache-Control"] = "private, no-store, max-age=0"
    return resp


@admin_qr_cards_bp.route("/api/admin/qr-cards/generate", methods=["POST"])
@admin_required
def api_admin_qr_cards_generate():
    if not is_feature_enabled("admin_qr_cards"):
        resp = jsonify({"ok": False, "error": "Tính năng thẻ QR catalog đang tắt."})
        resp.headers["Cache-Control"] = "no-store"
        return resp, 404

    data = safe_json_dict(request)
    raw_slugs = data.get("slugs")
    if raw_slugs is not None and not isinstance(raw_slugs, list):
        return jsonify({"ok": False, "error": "Danh sách dịch vụ không hợp lệ."}), 400

    cards = build_selected_qr_cards(raw_slugs)
    resp = jsonify({"ok": True, "count": len(cards), "cards": cards})
    resp.headers["Cache-Control"] = "no-store"
    return resp, 200
