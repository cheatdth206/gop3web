"""Feature 72 routes: GET /viet-caption-ai & POST /api/ai/caption."""

from __future__ import annotations

from flask import Blueprint, jsonify, make_response, render_template, request

from config.features import is_feature_enabled
from services.ai_caption import (
    CAPTION_DAILY_QUOTA,
    FREE_DAILY_LIMIT,
    LENGTH_LABELS,
    PLATFORM_LABELS,
    TONE_LABELS,
    generate_sales_captions,
    resolve_user_vip_status,
)
from services.auth_session import get_current_user
from validation import safe_json_dict

ai_caption_bp = Blueprint("ai_caption_bp", __name__)


def _resolve_user_and_key():
    ip = (request.headers.get("X-Forwarded-For") or request.remote_addr or "127.0.0.1").split(",")[0].strip()
    user = None
    try:
        user = get_current_user()
    except Exception:
        user = None
    uid = getattr(user, "id", None) if user else None
    key = f"u:{uid}" if uid else f"ip:{ip}"
    return user, key


@ai_caption_bp.route("/viet-caption-ai", methods=["GET"])
def ai_caption_page():
    if not is_feature_enabled("ai_sales_caption_tool"):
        resp = make_response(render_template("404.html", feature_unavailable="AI Viết Caption"), 404)
        resp.headers["Cache-Control"] = "no-store"
        return resp

    user, user_key = _resolve_user_and_key()
    vip_info = resolve_user_vip_status(user)
    used_today = CAPTION_DAILY_QUOTA.get_usage(user_key)
    quota = {
        "is_vip": bool(vip_info["is_vip"]),
        "tier_name": vip_info["tier_name"],
        "limit_per_day": None if vip_info["is_vip"] else FREE_DAILY_LIMIT,
        "used_today": used_today,
        "remaining_today": None if vip_info["is_vip"] else max(0, FREE_DAILY_LIMIT - used_today),
    }

    resp = make_response(
        render_template(
            "ai_caption.html",
            platforms=PLATFORM_LABELS,
            tones=TONE_LABELS,
            lengths=LENGTH_LABELS,
            quota=quota,
        )
    )
    resp.headers["Cache-Control"] = "no-store"
    return resp


@ai_caption_bp.route("/api/ai/caption", methods=["POST"])
def api_ai_caption():
    if not is_feature_enabled("ai_sales_caption_tool"):
        resp = jsonify({"ok": False, "error": "Tính năng AI viết caption đang tắt."})
        resp.headers["Cache-Control"] = "no-store"
        return resp, 404

    user, user_key = _resolve_user_and_key()
    data = safe_json_dict(request)
    payload, status = generate_sales_captions(
        data,
        user_key=user_key,
        user=user,
    )
    resp = jsonify(payload)
    resp.headers["Cache-Control"] = "no-store"
    return resp, status
