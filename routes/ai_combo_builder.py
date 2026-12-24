"""Feature 71 routes: /goi-y-combo page & POST /api/ai/combo-builder endpoint."""

from __future__ import annotations

from flask import Blueprint, jsonify, make_response, render_template, request

from config.features import is_feature_enabled
from services.ai_combo_builder import (
    GOAL_META,
    MAX_BUDGET_VND,
    MIN_BUDGET_VND,
    PLATFORM_META,
    TIMEFRAME_META,
    build_combo_recommendations,
)
from services.auth_session import get_current_user
from validation import safe_json_dict

ai_combo_bp = Blueprint("ai_combo_bp", __name__)


def _resolve_rate_limit_key() -> str:
    ip = (request.headers.get("X-Forwarded-For") or request.remote_addr or "127.0.0.1").split(",")[0].strip()
    user = None
    try:
        user = get_current_user()
    except Exception:
        user = None
    uid = getattr(user, "id", None) if user else None
    if uid:
        return f"ai_combo:u:{uid}:{ip}"
    return f"ai_combo:ip:{ip}"


@ai_combo_bp.route("/goi-y-combo", methods=["GET"])
def combo_builder_page():
    if not is_feature_enabled("ai_budget_combo_builder"):
        resp = make_response(render_template("404.html", feature_unavailable="AI Gợi ý Combo"), 404)
        resp.headers["Cache-Control"] = "no-store"
        return resp

    resp = make_response(
        render_template(
            "combo_builder.html",
            min_budget=MIN_BUDGET_VND,
            max_budget=MAX_BUDGET_VND,
            platforms=PLATFORM_META,
            goals=GOAL_META,
            timeframes=TIMEFRAME_META,
        )
    )
    resp.headers["Cache-Control"] = "no-store"
    return resp


@ai_combo_bp.route("/api/ai/combo-builder", methods=["POST"])
def api_ai_combo_builder():
    if not is_feature_enabled("ai_budget_combo_builder"):
        resp = jsonify({"ok": False, "error": "Tính năng AI gợi ý combo đang tắt."})
        resp.headers["Cache-Control"] = "no-store"
        return resp, 404

    data = safe_json_dict(request)
    payload, status = build_combo_recommendations(
        data,
        client_key=_resolve_rate_limit_key(),
    )
    resp = jsonify(payload)
    resp.headers["Cache-Control"] = "no-store"
    if status == 429 and payload.get("retry_after"):
        resp.headers["Retry-After"] = str(payload["retry_after"])
    return resp, status
