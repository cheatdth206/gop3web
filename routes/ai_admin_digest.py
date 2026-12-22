"""Feature 77 routes: GET/POST /api/admin/digest & GET /api/admin/digest/history (protected by CRON_SECRET)."""

from __future__ import annotations

import hmac
import os

from flask import Blueprint, jsonify, request

import models
from config.features import is_feature_enabled
from routes.admin import is_admin_authenticated
from services.ai_admin_digest import load_digest_history, run_admin_daily_digest

ai_admin_digest_bp = Blueprint("ai_admin_digest_bp", __name__)


def _is_authorized_cron_or_admin() -> tuple[bool, int, str]:
    if is_admin_authenticated():
        return True, 200, ""

    expected = str(os.environ.get("CRON_SECRET") or "").strip()
    if not expected:
        return False, 503, "CRON_SECRET chưa được cấu hình trên server."

    provided = str(request.headers.get("X-Cron-Secret") or "").strip()
    if not provided:
        auth = str(request.headers.get("Authorization") or "").strip()
        if auth.lower().startswith("bearer "):
            provided = auth[7:].strip()

    if not provided or not hmac.compare_digest(provided.encode("utf-8"), expected.encode("utf-8")):
        return False, 401, "Unauthorized: thiếu hoặc sai CRON_SECRET."
    return True, 200, ""


@ai_admin_digest_bp.route("/api/admin/digest", methods=["GET", "POST"])
def api_admin_daily_digest():
    if not is_feature_enabled("ai_admin_daily_digest"):
        resp = jsonify({"ok": False, "error": "Tính năng AI Daily Digest đang tắt."})
        resp.headers["Cache-Control"] = "no-store"
        return resp, 404

    ok_auth, err_code, err_msg = _is_authorized_cron_or_admin()
    if not ok_auth:
        resp = jsonify({"ok": False, "error": err_msg})
        resp.headers["Cache-Control"] = "no-store"
        return resp, err_code

    dry_run = str(request.args.get("dry_run") or "").strip().lower() in ("1", "true", "yes")
    result = run_admin_daily_digest(send_telegram=not dry_run)
    resp = jsonify(result)
    resp.headers["Cache-Control"] = "no-store"
    return resp, 200


@ai_admin_digest_bp.route("/api/admin/digest/history", methods=["GET"])
def api_admin_daily_digest_history():
    if not is_feature_enabled("ai_admin_daily_digest"):
        resp = jsonify({"ok": False, "error": "Tính năng AI Daily Digest đang tắt."})
        resp.headers["Cache-Control"] = "no-store"
        return resp, 404

    ok_auth, err_code, err_msg = _is_authorized_cron_or_admin()
    if not ok_auth:
        resp = jsonify({"ok": False, "error": err_msg})
        resp.headers["Cache-Control"] = "no-store"
        return resp, err_code

    db = models.SessionLocal()
    try:
        items = load_digest_history(db)
    finally:
        db.close()

    resp = jsonify({"ok": True, "count": len(items), "history": items})
    resp.headers["Cache-Control"] = "no-store"
    return resp, 200
