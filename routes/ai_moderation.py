"""Feature 78 routes: POST /api/ai/moderate & GET /api/admin/moderation/logs."""

from __future__ import annotations

import hmac
import os

from flask import Blueprint, jsonify, request

from config.features import is_feature_enabled
from routes.admin import is_admin_authenticated
from services.ai_common import InMemoryRateLimiter
from services.moderation import get_moderation_blocked_logs, moderate_text
from validation import safe_json_dict

ai_moderation_bp = Blueprint("ai_moderation_bp", __name__)

MOD_RATE_LIMITER = InMemoryRateLimiter(max_requests=30, window_seconds=60.0)


def _is_admin_or_cron_authorized() -> bool:
    if is_admin_authenticated():
        return True
    expected = str(os.environ.get("CRON_SECRET") or "").strip()
    if not expected:
        return False
    provided = str(request.headers.get("X-Cron-Secret") or "").strip()
    if not provided:
        auth = str(request.headers.get("Authorization") or "").strip()
        if auth.lower().startswith("bearer "):
            provided = auth[7:].strip()
    return bool(provided and hmac.compare_digest(provided.encode("utf-8"), expected.encode("utf-8")))


@ai_moderation_bp.route("/api/ai/moderate", methods=["POST"])
def api_ai_moderate():
    if not is_feature_enabled("ai_content_moderation"):
        resp = jsonify({"ok": False, "error": "Tính năng kiểm duyệt nội dung AI đang tắt."})
        resp.headers["Cache-Control"] = "no-store"
        return resp, 404

    ip = (request.headers.get("X-Forwarded-For") or request.remote_addr or "127.0.0.1").split(",")[0].strip()
    allowed, retry_after = MOD_RATE_LIMITER.check_and_consume(f"mod:{ip}")
    if not allowed:
        resp = jsonify({"ok": False, "error": f"Bạn gửi yêu cầu quá nhanh. Thử lại sau {retry_after} giây."})
        resp.headers["Retry-After"] = str(retry_after)
        resp.headers["Cache-Control"] = "no-store"
        return resp, 429

    data = safe_json_dict(request)
    text = str(data.get("text") or "").strip()
    context = str(data.get("context") or "api_moderate").strip()[:48]
    result = moderate_text(text, context=context, actor_key=ip)
    resp = jsonify(result)
    resp.headers["Cache-Control"] = "no-store"
    return resp, 200


@ai_moderation_bp.route("/api/admin/moderation/logs", methods=["GET"])
def api_admin_moderation_logs():
    if not _is_admin_or_cron_authorized():
        resp = jsonify({"ok": False, "error": "Unauthorized"})
        resp.headers["Cache-Control"] = "no-store"
        return resp, 401

    if not is_feature_enabled("ai_content_moderation"):
        resp = jsonify({"ok": False, "error": "Tính năng kiểm duyệt nội dung AI đang tắt."})
        resp.headers["Cache-Control"] = "no-store"
        return resp, 404

    limit = request.args.get("limit", 50, type=int) or 50
    logs = get_moderation_blocked_logs(limit=limit)
    resp = jsonify({"ok": True, "count": len(logs), "logs": logs})
    resp.headers["Cache-Control"] = "no-store"
    return resp, 200
