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
import time

from flask import Blueprint, jsonify, request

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
    received = time.perf_counter()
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
    from services.telegram_env_migration import accepted_secret
    if not accepted_secret("customer", provided_secret, expected_secret):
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

    callback = update.get("callback_query")
    if isinstance(callback, dict) and callback.get("id"):  # Before the receipt, so a repeated or stale press stops spinning too.
        logger.info("telegram_ack bot=customer ms=%.0f", (time.perf_counter() - received) * 1000)
        cust_bot_svc.ack_customer_callback(callback, cfg)

    from services.telegram_update_receipts import claim_update, finish_update, get_update_state
    update_id = update.get("update_id")
    if type(update_id) is not int or update_id < 0:
        return _no_store_json({"ok": False, "error": "invalid_update_id"}, 400)
    if not claim_update("customer", update_id):
        state = get_update_state("customer", update_id)
        if state != "DONE":
            logger.warning("Telegram receipt requires review: bot=customer update_id=%s state=%s", update_id, state)
        return _no_store_json({"ok": state == "DONE", "duplicate": True, "receipt_state": state}, 200)
    try:
        result = cust_bot_svc.process_customer_telegram_update(update)
        finish_update("customer", update_id, failed=bool((result or {}).get("error")))
    except Exception:
        finish_update("customer", update_id, failed=True)
        logger.exception("Customer Telegram update failed; review receipt before replay.")
        return _no_store_json({"ok": False, "error": "internal_error"}, 200)
    logger.info(
        "[customer_telegram_webhook] update_id=%s mode=sync handled=%s action=%s",
        update.get("update_id"),
        bool((result or {}).get("handled")) if isinstance(result, dict) else False,
        (result or {}).get("action") if isinstance(result, dict) else None,
    )
    return _no_store_json({
        "ok": not bool((result or {}).get("error")),
        "success": not bool((result or {}).get("error")),
        "result": result,
    }, 200)
