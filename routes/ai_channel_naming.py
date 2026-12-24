"""Feature 74 routes: GET /dat-ten-kenh-ai & POST /api/ai/channel-naming."""

from __future__ import annotations

from flask import Blueprint, jsonify, make_response, render_template, request

from config.features import is_feature_enabled
from services.ai_channel_naming import (
    AGE_LABELS,
    GENDER_LABELS,
    STYLE_LABELS,
    generate_channel_naming,
)
from services.auth_session import get_current_user
from validation import safe_json_dict

ai_channel_naming_bp = Blueprint("ai_channel_naming_bp", __name__)


def _resolve_rate_limit_key() -> str:
    ip = (request.headers.get("X-Forwarded-For") or request.remote_addr or "127.0.0.1").split(",")[0].strip()
    user = None
    try:
        user = get_current_user()
    except Exception:
        user = None
    uid = getattr(user, "id", None) if user else None
    if uid:
        return f"ai_naming:u:{uid}:{ip}"
    return f"ai_naming:ip:{ip}"


@ai_channel_naming_bp.route("/dat-ten-kenh-ai", methods=["GET"])
def ai_channel_naming_page():
    if not is_feature_enabled("ai_channel_naming_tool"):
        resp = make_response(render_template("404.html", feature_unavailable="AI Đặt tên Kênh"), 404)
        resp.headers["Cache-Control"] = "no-store"
        return resp

    resp = make_response(
        render_template(
            "ai_channel_naming.html",
            styles=STYLE_LABELS,
            genders=GENDER_LABELS,
            ages=AGE_LABELS,
        )
    )
    resp.headers["Cache-Control"] = "no-store"
    return resp


@ai_channel_naming_bp.route("/api/ai/channel-naming", methods=["POST"])
def api_ai_channel_naming():
    if not is_feature_enabled("ai_channel_naming_tool"):
        resp = jsonify({"ok": False, "error": "Tính năng AI đặt tên kênh đang tắt."})
        resp.headers["Cache-Control"] = "no-store"
        return resp, 404

    data = safe_json_dict(request)
    payload, status = generate_channel_naming(
        data,
        client_key=_resolve_rate_limit_key(),
    )
    resp = jsonify(payload)
    resp.headers["Cache-Control"] = "no-store"
    if status == 429 and payload.get("retry_after"):
        resp.headers["Retry-After"] = str(payload["retry_after"])
    return resp, status
