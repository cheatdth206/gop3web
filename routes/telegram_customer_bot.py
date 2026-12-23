"""
Customer Telegram Order Bot Blueprint (Phase 17B — Track 2D).

Exports `telegram_customer_bot_bp` registered by `app.py` via `_register_blueprint_if_available`.
STRICT ISOLATION:
- Uses ONLY `CUSTOMER_TELEGRAM_BOT_TOKEN` & `CUSTOMER_TELEGRAM_WEBHOOK_SECRET` (never Admin Bot credentials).
- `GET  /api/telegram/customer-webhook`: returns safe readiness status (0 token/secret leakage).
- `POST /api/telegram/customer-webhook`: enforces constant-time `X-Telegram-Bot-Api-Secret-Token`
  verification via `hmac.compare_digest` (403 on missing/invalid secret, 503 when unconfigured).
"""

from __future__ import annotations

import hmac
import logging
import os
import threading

from flask import Blueprint, current_app, jsonify, request

from config.features import is_feature_enabled
from services import telegram_customer_service as cust_bot_svc
from validation import safe_json_dict

logger = logging.getLogger("routes.telegram_customer_bot")

telegram_customer_bot_bp = Blueprint("telegram_customer_bot_bp", __name__)


def _no_store_json(payload: dict, status_code: int = 200):
    resp = jsonify(payload)
    resp.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    return resp, status_code


@telegram_customer_bot_bp.route("/api/telegram/customer-webhook", methods=["GET"])
def customer_telegram_webhook_status():
    """Return safe readiness status for the Customer Telegram Bot (never leaks token/secret)."""
    status = cust_bot_svc.get_customer_bot_status()
    return _no_store_json({
        "ok": True,
        "success": True,
        **status,
    }, 200)


@telegram_customer_bot_bp.route("/api/telegram/customer-webhook", methods=["POST"])
def customer_telegram_webhook_receive():
    """Receive and authenticate Telegram updates for the Customer Order Bot."""
    cfg = cust_bot_svc.get_customer_bot_config()
    if not cfg["has_token"]:
        return _no_store_json({
            "ok": False,
            "success": False,
            "error": "missing_token",
            "code": "CUSTOMER_BOT_TOKEN_MISSING",
            "msg": "CUSTOMER_TELEGRAM_BOT_TOKEN chưa được cấu hình.",
        }, 503)

    expected_secret = str(cfg.get("webhook_secret") or "").strip()
    if not expected_secret:
        return _no_store_json({
            "ok": False,
            "success": False,
            "error": "missing_webhook_secret",
            "code": "CUSTOMER_WEBHOOK_SECRET_MISSING",
            "msg": "CUSTOMER_TELEGRAM_WEBHOOK_SECRET chưa được cấu hình.",
        }, 503)

    provided_secret = str(request.headers.get("X-Telegram-Bot-Api-Secret-Token") or "").strip()
    if not provided_secret or not hmac.compare_digest(
        provided_secret.encode("utf-8"),
        expected_secret.encode("utf-8"),
    ):
        logger.warning(
            "[customer_telegram_webhook 403] secret mismatch (has_header=%s secret_source=%s)",
            bool(provided_secret),
            cfg.get("secret_source") or "none",
        )
        return _no_store_json({
            "ok": False,
            "success": False,
            "error": "invalid_webhook_secret",
            "code": "INVALID_WEBHOOK_SECRET",
            "msg": "Forbidden: invalid Telegram webhook secret token.",
        }, 403)

    update = safe_json_dict(request)
    if not update:
        return _no_store_json({
            "ok": False,
            "success": False,
            "msg": "Invalid Telegram update payload.",
        }, 400)

    is_serverless = bool(os.environ.get("VERCEL") or os.environ.get("AWS_LAMBDA_FUNCTION_NAME"))
    msg_obj = update.get("message") if isinstance(update.get("message"), dict) else {}
    msg_text = str(msg_obj.get("text") or "").strip()
    is_fast_interactive = bool(isinstance(update.get("callback_query"), dict) or msg_text.startswith("/"))

    # CRITICAL: Never spawn a daemon thread on Vercel/AWS Lambda serverless — returning HTTP 200
    # freezes the execution container immediately and kills the thread before the bot replies!
    # Also execute slash commands (/start, /menu, ...) & callback queries synchronously.
    if (
        not is_serverless
        and not is_fast_interactive
        and is_feature_enabled("ai_telegram_complaint_router")
        and str(request.args.get("sync") or "").strip() != "1"
    ):
        # Persistent server only: return HTTP 200 immediately while AI classifies free-text async
        app_obj = current_app._get_current_object()

        def _bg_worker(upd: dict) -> None:
            try:
                with app_obj.app_context():
                    cust_bot_svc.process_customer_telegram_update(upd)
            except Exception as exc:
                logger.warning("[customer_telegram_webhook async error] %s", exc)

        t = threading.Thread(target=_bg_worker, args=(dict(update),), daemon=True, name="tg-ai-webhook")
        t.start()
        return _no_store_json({
            "ok": True,
            "success": True,
            "queued": True,
        }, 200)

    result = cust_bot_svc.process_customer_telegram_update(update)
    logger.info(
        "[customer_telegram_webhook] update_id=%s mode=sync handled=%s action=%s",
        update.get("update_id"),
        bool((result or {}).get("handled")) if isinstance(result, dict) else False,
        (result or {}).get("action") if isinstance(result, dict) else None,
    )
    return _no_store_json({
        "ok": True,
        "success": True,
        "result": result,
    }, 200)
