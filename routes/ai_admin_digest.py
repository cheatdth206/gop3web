"""Feature 77 routes: POST /api/admin/digest & GET /api/admin/digest/history (protected by CRON_SECRET)."""

from __future__ import annotations

import hmac
import os

from flask import Blueprint, jsonify, request

import models
from config.features import is_feature_enabled
from routes.admin import is_admin_authenticated
from services.ai_admin_digest import load_digest_history, run_admin_daily_digest

ai_admin_digest_bp = Blueprint("ai_admin_digest_bp", __name__)


def _is_authorized_cron_or_admin() -> bool:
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

    return bool(provided) and hmac.compare_digest(provided.encode("utf-8"), expected.encode("utf-8"))


@ai_admin_digest_bp.route("/api/admin/digest", methods=["POST"])
def api_admin_daily_digest():
    if not _is_authorized_cron_or_admin():
        resp = jsonify({"ok": False, "error": "Unauthorized"})
        resp.headers["Cache-Control"] = "no-store"
        return resp, 401

    if not is_feature_enabled("ai_admin_daily_digest"):
        resp = jsonify({"ok": False, "error": "Tính năng AI Daily Digest đang tắt."})
        resp.headers["Cache-Control"] = "no-store"
        return resp, 404

    dry_run = str(request.args.get("dry_run") or "").strip().lower() in ("1", "true", "yes")
    result = run_admin_daily_digest(send_telegram=not dry_run)
    resp = jsonify(result)
    resp.headers["Cache-Control"] = "no-store"
    return resp, 200


@ai_admin_digest_bp.route("/api/admin/digest/history", methods=["GET"])
def api_admin_daily_digest_history():
    if not _is_authorized_cron_or_admin():
        resp = jsonify({"ok": False, "error": "Unauthorized"})
        resp.headers["Cache-Control"] = "no-store"
        return resp, 401

    if not is_feature_enabled("ai_admin_daily_digest"):
        resp = jsonify({"ok": False, "error": "Tính năng AI Daily Digest đang tắt."})
        resp.headers["Cache-Control"] = "no-store"
        return resp, 404

    db = models.SessionLocal()
    try:
        items = load_digest_history(db)
    finally:
        db.close()

    resp = jsonify({"ok": True, "count": len(items), "history": items})
    resp.headers["Cache-Control"] = "no-store"
    return resp, 200
