"""Feature 75 routes: GET /phan-tich-link & POST /api/ai/analyze-link."""

from __future__ import annotations

from flask import Blueprint, jsonify, make_response, render_template, request

from config.features import is_feature_enabled
from services.ai_link_analyzer import analyze_public_link
from services.auth_session import get_current_user
from validation import safe_json_dict

ai_link_analyzer_bp = Blueprint("ai_link_analyzer_bp", __name__)


def _resolve_rate_limit_key() -> str:
    ip = (request.headers.get("X-Forwarded-For") or request.remote_addr or "127.0.0.1").split(",")[0].strip()
    user = None
    try:
        user = get_current_user()
    except Exception:
        user = None
    uid = getattr(user, "id", None) if user else None
    if uid:
        return f"ai_link:u:{uid}:{ip}"
    return f"ai_link:ip:{ip}"


@ai_link_analyzer_bp.route("/phan-tich-link", methods=["GET"])
def ai_link_analyzer_page():
    if not is_feature_enabled("ai_link_buff_analyzer"):
        resp = make_response(render_template("404.html", feature_unavailable="AI Phân tích Link"), 404)
        resp.headers["Cache-Control"] = "no-store"
        return resp

    resp = make_response(render_template("ai_link_analyzer.html"))
    resp.headers["Cache-Control"] = "no-store"
    return resp


@ai_link_analyzer_bp.route("/api/ai/analyze-link", methods=["POST"])
def api_ai_analyze_link():
    if not is_feature_enabled("ai_link_buff_analyzer"):
        resp = jsonify({"ok": False, "error": "Tính năng phân tích link AI đang tắt."})
        resp.headers["Cache-Control"] = "no-store"
        return resp, 404

    data = safe_json_dict(request)
    raw_url = str(data.get("url") or "").strip()
    payload, status = analyze_public_link(
        raw_url,
        client_key=_resolve_rate_limit_key(),
    )
    resp = jsonify(payload)
    resp.headers["Cache-Control"] = "no-store"
    if status == 429 and payload.get("retry_after"):
        resp.headers["Retry-After"] = str(payload["retry_after"])
    return resp, status
