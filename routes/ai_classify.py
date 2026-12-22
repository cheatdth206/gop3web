"""Feature 76 route: POST /api/ai/classify for natural Telegram feedback/complaint classification."""

from __future__ import annotations

from flask import Blueprint, jsonify, request

from config.features import is_feature_enabled
from services.ai_telegram_classifier import classify_customer_message
from validation import safe_json_dict

ai_classify_bp = Blueprint("ai_classify_bp", __name__)


@ai_classify_bp.route("/api/ai/classify", methods=["POST"])
def api_ai_classify():
    if not is_feature_enabled("ai_telegram_complaint_router"):
        resp = jsonify({"ok": False, "error": "Tính năng phân loại tin nhắn AI đang tắt."})
        resp.headers["Cache-Control"] = "no-store"
        return resp, 404

    data = safe_json_dict(request)
    text = str(data.get("text") or data.get("message") or "").strip()
    ip = (request.headers.get("X-Forwarded-For") or request.remote_addr or "127.0.0.1").split(",")[0].strip()

    payload, status = classify_customer_message(text, client_key=f"classify:{ip}")
    resp = jsonify(payload)
    resp.headers["Cache-Control"] = "no-store"
    if status == 429 and payload.get("retry_after"):
        resp.headers["Retry-After"] = str(payload["retry_after"])
    return resp, status
