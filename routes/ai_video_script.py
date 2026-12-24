"""Feature 73 routes: GET /kich-ban-video-15s & POST /api/ai/video-script-15s."""

from __future__ import annotations

from flask import Blueprint, jsonify, make_response, render_template, request

from config.features import is_feature_enabled
from services.ai_video_script import (
    PLATFORM_LABELS,
    STYLE_LABELS,
    generate_video_script_15s,
)
from services.auth_session import get_current_user
from validation import safe_json_dict

ai_video_script_bp = Blueprint("ai_video_script_bp", __name__)


def _resolve_rate_limit_key() -> str:
    ip = (request.headers.get("X-Forwarded-For") or request.remote_addr or "127.0.0.1").split(",")[0].strip()
    user = None
    try:
        user = get_current_user()
    except Exception:
        user = None
    uid = getattr(user, "id", None) if user else None
    if uid:
        return f"ai_vs15:u:{uid}:{ip}"
    return f"ai_vs15:ip:{ip}"


@ai_video_script_bp.route("/kich-ban-video-15s", methods=["GET"])
def ai_video_script_page():
    if not is_feature_enabled("ai_video_script_15s"):
        resp = make_response(render_template("404.html", feature_unavailable="AI Viết Kịch bản 15 giây"), 404)
        resp.headers["Cache-Control"] = "no-store"
        return resp

    resp = make_response(
        render_template(
            "ai_video_script.html",
            platforms=PLATFORM_LABELS,
            styles=STYLE_LABELS,
        )
    )
    resp.headers["Cache-Control"] = "no-store"
    return resp


@ai_video_script_bp.route("/api/ai/video-script-15s", methods=["POST"])
def api_ai_video_script_15s():
    if not is_feature_enabled("ai_video_script_15s"):
        resp = jsonify({"ok": False, "error": "Tính năng AI viết kịch bản video 15s đang tắt."})
        resp.headers["Cache-Control"] = "no-store"
        return resp, 404

    data = safe_json_dict(request)
    payload, status = generate_video_script_15s(
        data,
        client_key=_resolve_rate_limit_key(),
    )
    resp = jsonify(payload)
    resp.headers["Cache-Control"] = "no-store"
    if status == 429 and payload.get("retry_after"):
        resp.headers["Retry-After"] = str(payload["retry_after"])
    return resp, status
