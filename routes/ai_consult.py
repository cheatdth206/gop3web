"""AI Package Consultant streaming SSE route (/api/ai/consult)."""

from __future__ import annotations

from flask import Blueprint, Response, jsonify, request, stream_with_context

from config.features import is_feature_enabled
from services.ai_consult import consult_packages, iter_consult_sse_events
from services.auth_session import get_current_user
from validation import safe_json_dict

ai_consult_bp = Blueprint("ai_consult_bp", __name__)


def _resolve_rate_limit_key() -> str:
    ip = (request.headers.get("X-Forwarded-For") or request.remote_addr or "127.0.0.1").split(",")[0].strip()
    user = None
    try:
        user = get_current_user()
    except Exception:
        user = None
    uid = getattr(user, "id", None) if user else None
    if uid:
        return f"ai_consult:u:{uid}:{ip}"
    return f"ai_consult:ip:{ip}"


@ai_consult_bp.route("/api/ai/consult", methods=["POST"])
def api_ai_consult():
    if not is_feature_enabled("ai_package_consultant"):
        resp = jsonify({"ok": False, "error": "Tính năng Chat AI tư vấn đang tắt."})
        resp.headers["Cache-Control"] = "no-store"
        return resp, 404

    data = safe_json_dict(request)
    message = str(data.get("message") or "").strip()
    history = data.get("history") if isinstance(data.get("history"), list) else []

    result, status = consult_packages(
        message,
        history=history,
        client_key=_resolve_rate_limit_key(),
    )

    if status != 200:
        resp = jsonify(result)
        resp.headers["Cache-Control"] = "no-store"
        if status == 429 and result.get("retry_after"):
            resp.headers["Retry-After"] = str(result["retry_after"])
        return resp, status

    wants_json = (
        str(request.args.get("format") or "").strip().lower() == "json"
        or (
            "application/json" in (request.headers.get("Accept") or "").lower()
            and "text/event-stream" not in (request.headers.get("Accept") or "").lower()
        )
    )
    if wants_json:
        resp = jsonify(result)
        resp.headers["Cache-Control"] = "no-store"
        return resp, 200

    resp = Response(
        stream_with_context(iter_consult_sse_events(result)),
        status=200,
        mimetype="text/event-stream",
    )
    resp.headers["Cache-Control"] = "no-store, no-cache"
    resp.headers["X-Accel-Buffering"] = "no"
    return resp
