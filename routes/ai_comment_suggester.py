"""Feature 79 routes: GET /goi-y-comment, GET /api/ai/comment-suggestions/seed & POST /api/ai/comment-suggestions."""

from __future__ import annotations

from flask import Blueprint, jsonify, make_response, render_template, request

from config.features import is_feature_enabled
from services.ai_comment_suggester import (
    PLATFORM_LABELS,
    TONE_LABELS,
    generate_trending_comment_suggestions,
    get_seed_categories_meta,
    get_seed_comments,
)
from services.auth_session import get_current_user
from validation import safe_json_dict

ai_comment_suggester_bp = Blueprint("ai_comment_suggester_bp", __name__)

MAX_CSV_UPLOAD_BYTES = 512 * 1024  # 512 KB cap for uploaded comment CSV


def _resolve_rate_limit_key() -> str:
    ip = (request.headers.get("X-Forwarded-For") or request.remote_addr or "127.0.0.1").split(",")[0].strip()
    user = None
    try:
        user = get_current_user()
    except Exception:
        user = None
    uid = getattr(user, "id", None) if user else None
    if uid:
        return f"ai_comment_sug:u:{uid}:{ip}"
    return f"ai_comment_sug:ip:{ip}"


@ai_comment_suggester_bp.route("/goi-y-comment", methods=["GET"])
def ai_comment_suggester_page():
    if not is_feature_enabled("ai_trending_comment_suggester"):
        resp = make_response(render_template("404.html", feature_unavailable="AI Gợi ý Comment"), 404)
        resp.headers["Cache-Control"] = "no-store"
        return resp

    resp = make_response(
        render_template(
            "ai_comment_suggester.html",
            tones=TONE_LABELS,
            platforms=PLATFORM_LABELS,
            seed_categories=get_seed_categories_meta(),
        )
    )
    resp.headers["Cache-Control"] = "no-store"
    return resp


@ai_comment_suggester_bp.route("/api/ai/comment-suggestions/seed", methods=["GET"])
def api_ai_comment_suggestions_seed():
    if not is_feature_enabled("ai_trending_comment_suggester"):
        resp = jsonify({"ok": False, "error": "Tính năng gợi ý comment theo xu hướng đang tắt."})
        resp.headers["Cache-Control"] = "no-store"
        return resp, 404

    category = str(request.args.get("category") or "all").strip().lower()
    comments = get_seed_comments(category)
    resp = jsonify(
        {
            "ok": True,
            "category": category,
            "categories": get_seed_categories_meta(),
            "comments": comments,
        }
    )
    resp.headers["Cache-Control"] = "no-store"
    return resp, 200


@ai_comment_suggester_bp.route("/api/ai/comment-suggestions", methods=["POST"])
def api_ai_comment_suggestions():
    if not is_feature_enabled("ai_trending_comment_suggester"):
        resp = jsonify({"ok": False, "error": "Tính năng gợi ý comment theo xu hướng đang tắt."})
        resp.headers["Cache-Control"] = "no-store"
        return resp, 404

    if request.files and "csv_file" in request.files:
        f = request.files["csv_file"]
        raw_bytes = f.read(MAX_CSV_UPLOAD_BYTES + 1)
        if len(raw_bytes) > MAX_CSV_UPLOAD_BYTES:
            resp = jsonify({"ok": False, "error": "File CSV vượt quá dung lượng tối đa 512KB."})
            resp.headers["Cache-Control"] = "no-store"
            return resp, 400
        csv_text = raw_bytes.decode("utf-8", errors="replace")
        data = {
            "csv_text": csv_text,
            "comments_text": str(request.form.get("comments_text") or ""),
            "tone": str(request.form.get("tone") or "engage"),
            "platform": str(request.form.get("platform") or "tiktok"),
            "use_seed": str(request.form.get("use_seed") or "").lower() in ("1", "true", "yes"),
            "seed_category": str(request.form.get("seed_category") or "all"),
            "variation_seed": int(request.form.get("variation_seed") or 0),
        }
    else:
        data = safe_json_dict(request)

    payload, status = generate_trending_comment_suggestions(
        data,
        client_key=_resolve_rate_limit_key(),
    )
    resp = jsonify(payload)
    resp.headers["Cache-Control"] = "no-store"
    if status == 429 and payload.get("retry_after"):
        resp.headers["Retry-After"] = str(payload["retry_after"])
    return resp, status
