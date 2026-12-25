import os
import hmac
import hashlib
import json
import threading
import time
import logging
from datetime import timedelta
from flask import Blueprint, request, jsonify, make_response
from config_manager import config_manager
import models
from utils import format_currency_vnd, classify_order_service_type
from validation import safe_json_dict, safe_str
from services.bank import match_and_process_transactions, fetch_and_sync_zalopay_bank

payments_bp = Blueprint("payments_bp", __name__)


def _invalidate_leaderboard_cache_safe() -> None:
    """Safely clear leaderboard RAM caches immediately when payments confirm paid orders."""
    try:
        from routes.orders import invalidate_leaderboard_cache
        invalidate_leaderboard_cache()
    except Exception:
        pass


def _trigger_catalog_auto_sync_safe(max_age_seconds: int = 600, force: bool = False) -> dict:
    """Safely trigger live partner catalog auto-sync without ever breaking payment/cron flows."""
    try:
        from services.partners import auto_sync_partner_catalog_if_stale
        return auto_sync_partner_catalog_if_stale(max_age_seconds=max_age_seconds, force=force)
    except Exception as exc:
        return {"ok": False, "ran": False, "skipped": True, "reason": "error", "error": str(exc)[:180]}


def _is_authorized_cron_request() -> bool:
    expected_secret = str(
        os.environ.get("CRON_SECRET_KEY")
        or os.environ.get("CRON_SECRET")
        or config_manager.get_data().get("cron_secret_key")
        or ""
    ).strip()
    auth_header = str(request.headers.get("Authorization") or "").strip()
    bearer_secret = auth_header[7:].strip() if auth_header.lower().startswith("bearer ") else ""
    provided = str(
        request.headers.get("X-Cron-Secret")
        or bearer_secret
        or request.args.get("key")
        or request.args.get("secret")
        or ""
    ).strip()
    return bool(
        expected_secret
        and provided
        and hmac.compare_digest(provided.encode("utf-8"), expected_secret.encode("utf-8"))
    )


def _order_is_paid(order) -> bool:
    """True whenever customer payment matched (including FAILED partner dispatch awaiting retry)."""
    if not order:
        return False
    st = str(getattr(order, "status", "") or "").strip().upper()
    if st in ("PAID", "DISPATCHING", "PROCESSING", "COMPLETED", "DONE", "MANUAL_REVIEW"):
        return True
    if getattr(order, "paid_at", None) is not None or bool(getattr(order, "bank_trans_id", None)):
        return True
    try:
        if hasattr(order, "get_extra") and order.get_extra("paid_by_voucher"):
            return True
    except Exception:
        pass
    return False


_confirm_paid_rl_lock = threading.Lock()
_confirm_paid_rl_buckets: dict[str, list[float]] = {}
_CONFIRM_PAID_MAX_PER_MIN = 12


def reset_confirm_paid_rate_limit():
    with _confirm_paid_rl_lock:
        _confirm_paid_rl_buckets.clear()


def _check_confirm_paid_rate_limit(client_ip: str) -> bool:
    key = str(client_ip or "127.0.0.1").strip() or "127.0.0.1"
    now_ts = time.monotonic()
    cutoff = now_ts - 60.0
    with _confirm_paid_rl_lock:
        if len(_confirm_paid_rl_buckets) > 2048:
            stale = [k for k, vals in _confirm_paid_rl_buckets.items() if not vals or vals[-1] <= cutoff]
            for k in stale:
                _confirm_paid_rl_buckets.pop(k, None)
        hist = [t for t in _confirm_paid_rl_buckets.get(key, []) if t > cutoff]
        if len(hist) >= _CONFIRM_PAID_MAX_PER_MIN:
            _confirm_paid_rl_buckets[key] = hist
            return False
        hist.append(now_ts)
        _confirm_paid_rl_buckets[key] = hist
        return True


def _resolve_expected_webhook_secrets() -> list[str]:
    """Collect configured bank/payment webhook secrets across Env Vars and Settings (stripped)."""
    from services.partner_http import clean_secret_value

    candidates = []
    for env_key in (
        "BANK_WEBHOOK_SECRET",
        "WEBHOOK_SECRET",
        "SEPAY_WEBHOOK_SECRET",
        "SEPAY_API_KEY",
        "SEPAY_TOKEN",
        "SEPAY_SECRET",
        "CASSO_WEBHOOK_SECRET",
        "CASSO_SECURE_TOKEN",
        "CASSO_API_KEY",
        "CASSO_SECRET",
        "PAYOS_CHECKSUM_KEY",
        "PAYOS_WEBHOOK_SECRET",
        "THUEAPIBANK_WEBHOOK_SECRET",
    ):
        val = clean_secret_value(os.environ.get(env_key, ""))
        if val:
            candidates.append(val)

    try:
        cfg = config_manager.load_config() or {}
        pay_cfg = cfg.get("payment") if isinstance(cfg.get("payment"), dict) else {}
        tapi = pay_cfg.get("thueapibank") if isinstance(pay_cfg.get("thueapibank"), dict) else {}
        for cfg_val in (
            pay_cfg.get("webhook_secret"),
            pay_cfg.get("bank_webhook_secret"),
            pay_cfg.get("sepay_api_key"),
            pay_cfg.get("sepay_webhook_secret"),
            pay_cfg.get("sepay_token"),
            pay_cfg.get("casso_secure_token"),
            pay_cfg.get("casso_webhook_secret"),
            pay_cfg.get("payos_checksum_key"),
            pay_cfg.get("payos_webhook_secret"),
            tapi.get("webhook_secret"),
        ):
            val = clean_secret_value(cfg_val)
            if val and not (val.startswith("••••") or set(val) <= {"*"}):
                candidates.append(val)
    except Exception:
        pass

    deduped = []
    seen = set()
    for sec in candidates:
        if sec not in seen:
            seen.add(sec)
            deduped.append(sec)
    return deduped


def _resolve_payos_checksum_keys(fallback_secrets: list[str] | None = None) -> list[str]:
    from services.partner_http import clean_secret_value

    keys = []
    for env_key in ("PAYOS_CHECKSUM_KEY", "PAYOS_WEBHOOK_SECRET"):
        v = clean_secret_value(os.environ.get(env_key, ""))
        if v:
            keys.append(v)
    try:
        cfg = config_manager.load_config() or {}
        pay_cfg = cfg.get("payment") if isinstance(cfg.get("payment"), dict) else {}
        for k in ("payos_checksum_key", "payos_webhook_secret"):
            v = clean_secret_value(pay_cfg.get(k, ""))
            if v and not (v.startswith("••••") or set(v) <= {"*"}):
                keys.append(v)
    except Exception:
        pass
    for sec in (fallback_secrets or []):
        if sec:
            keys.append(sec)
    out = []
    seen = set()
    for k in keys:
        if k not in seen:
            seen.add(k)
            out.append(k)
    return out


def _strip_auth_scheme(raw_val: str) -> str:
    from services.partner_http import clean_secret_value

    cleaned = clean_secret_value(raw_val)
    if not cleaned:
        return ""
    low = cleaned.lower()
    for prefix in ("bearer ", "apikey ", "api-key ", "token ", "key ", "secret "):
        if low.startswith(prefix):
            return clean_secret_value(cleaned[len(prefix):])
    return cleaned


def _extract_provided_webhook_secret(payload=None) -> str:
    """Extract webhook token across ThueAPIBank, SePay (Apikey), Casso (secure-token), Query, and Authorization."""
    for hdr in (
        "X-Bank-Webhook-Secret",
        "X-Webhook-Secret",
        "X-Webhook-Token",
        "secure-token",
        "X-Secure-Token",
        "X-Api-Key",
        "X-SePay-Signature",
        "X-Sepay-Token",
        "X-Signature",
        "X-Casso-Token",
        "X-Casso-Secret",
    ):
        raw_h = _strip_auth_scheme(request.headers.get(hdr, ""))
        if raw_h and "v1=" not in raw_h.lower():
            return raw_h

    authorization = request.headers.get("Authorization", "")
    if authorization:
        tok = _strip_auth_scheme(authorization)
        if tok:
            return tok

    for arg_k in ("secret", "token", "webhook_secret", "secure_token", "apikey"):
        arg_v = _strip_auth_scheme(request.args.get(arg_k, ""))
        if arg_v:
            return arg_v

    if isinstance(payload, dict):
        for body_k in ("secret", "token", "secure_token", "webhook_secret", "apikey"):
            body_v = _strip_auth_scheme(payload.get(body_k, ""))
            if body_v:
                return body_v
    return ""


def _sort_obj_deep(val):
    if isinstance(val, dict):
        return {k: _sort_obj_deep(val[k]) for k in sorted(val.keys())}
    if isinstance(val, list):
        return [_sort_obj_deep(x) for x in val]
    return val


def _verify_casso_v2_signature(raw_body_bytes: bytes, payload, secrets_list: list[str]) -> bool:
    """Verify Casso Webhook v2 `X-Casso-Signature: t=<ts>,v1=<hex_hmac_sha512>` header."""
    sig_hdr = str(
        request.headers.get("X-Casso-Signature")
        or request.headers.get("x-casso-signature")
        or ""
    ).strip()
    if not sig_hdr:
        return False

    parts = {}
    for seg in sig_hdr.split(","):
        if "=" in seg:
            k, v = seg.split("=", 1)
            parts[k.strip().lower()] = v.strip()

    ts_val = parts.get("t", "")
    v1_sig = parts.get("v1", "").lower()
    if not v1_sig:
        return False

    raw_text = raw_body_bytes.decode("utf-8", errors="replace") if raw_body_bytes else ""
    msg_candidates = []
    if raw_text:
        if ts_val:
            msg_candidates.append(f"{ts_val}.{raw_text}".encode("utf-8"))
        msg_candidates.append(raw_text.encode("utf-8"))
    if isinstance(payload, (dict, list)):
        try:
            sorted_json = json.dumps(_sort_obj_deep(payload), separators=(",", ":"), ensure_ascii=False)
            if ts_val:
                msg_candidates.append(f"{ts_val}.{sorted_json}".encode("utf-8"))
            msg_candidates.append(sorted_json.encode("utf-8"))
        except Exception:
            pass

    for sec in secrets_list:
        sec_b = sec.encode("utf-8")
        for msg_b in msg_candidates:
            for alg in (hashlib.sha512, hashlib.sha256):
                digest = hmac.new(sec_b, msg_b, alg).hexdigest().lower()
                if hmac.compare_digest(digest.encode("ascii"), v1_sig.encode("ascii")):
                    return True
    return False


def _format_payos_value(val) -> str:
    if val in (None, "null", "undefined"):
        return ""
    if isinstance(val, list):
        sorted_items = [
            _sort_obj_deep(item) if isinstance(item, dict) else item
            for item in val
        ]
        return json.dumps(sorted_items, separators=(",", ":"), ensure_ascii=False)
    if isinstance(val, dict):
        return json.dumps(_sort_obj_deep(val), separators=(",", ":"), ensure_ascii=False)
    if isinstance(val, bool):
        return "true" if val else "false"
    return str(val)


def _verify_payos_signature(payload, checksum_keys: list[str]) -> bool:
    """Verify PayOS webhook JSON body HMAC-SHA256 `signature` over sorted `data` key=value string."""
    if not isinstance(payload, dict):
        return False
    provided_sig = str(payload.get("signature") or "").strip().lower()
    data = payload.get("data")
    if not provided_sig or not isinstance(data, dict):
        return False

    query_str = "&".join(
        f"{k}={_format_payos_value(data[k])}"
        for k in sorted(data.keys())
    )
    msg_bytes = query_str.encode("utf-8")
    for key in checksum_keys:
        digest = hmac.new(key.encode("utf-8"), msg_bytes, hashlib.sha256).hexdigest().lower()
        if hmac.compare_digest(digest.encode("ascii"), provided_sig.encode("ascii")):
            return True
    return False


def _extract_webhook_transactions(payload) -> list[dict]:
    """Normalize ThueAPIBank, SePay, Casso, PayOS webhook payloads into a list of transaction dicts."""
    if isinstance(payload, list):
        return [t for t in payload if isinstance(t, dict)]
    if not isinstance(payload, dict):
        return []

    for key in ("transactions", "records", "data"):
        inner = payload.get(key)
        if isinstance(inner, list):
            return [t for t in inner if isinstance(t, dict)]
        if isinstance(inner, dict):
            merged = dict(inner)
            if "trans_id" not in merged and "id" not in merged and "reference" not in merged:
                for id_k in ("reference", "orderCode", "id"):
                    if payload.get(id_k):
                        merged[id_k] = payload[id_k]
                        break
            return [merged]

    if payload:
        return [payload]
    return []


@payments_bp.route("/api/webhook/bank", methods=["POST"])
@payments_bp.route("/api/webhook/zalopay", methods=["POST"])
@payments_bp.route("/api/webhook/thueapibank", methods=["POST"])
@payments_bp.route("/api/webhook/casso", methods=["POST"])
@payments_bp.route("/api/webhook/sepay", methods=["POST"])
@payments_bp.route("/api/webhook/payos", methods=["POST"])
@payments_bp.route("/api/webhook/bank-transfer", methods=["POST"])
def webhook_bank_receiver():
    """
    Webhook thời gian thực nhận biến động số dư từ ThueApiBank / SePay / Casso / PayOS / Ngân hàng.
    Đọc ghi thống nhất qua models.SessionLocal() (Database Single Source of Truth).
    """
    req_deadline = time.monotonic() + 12.5
    raw_body_bytes = request.get_data(cache=True) or b""

    payload = request.get_json(silent=True)
    if payload is None:
        raw_body = raw_body_bytes.decode("utf-8", errors="replace")
        if raw_body.strip().startswith(("{", "[")):
            try:
                payload = json.loads(raw_body)
            except Exception:
                payload = None
    if payload is None and request.form:
        payload = request.form.to_dict()

    expected_secrets = _resolve_expected_webhook_secrets()
    if not expected_secrets:
        return jsonify({"success": False, "msg": "Bank webhook authentication is not configured."}), 503

    provided_secret = _extract_provided_webhook_secret(payload)
    secret_ok = bool(
        provided_secret
        and any(
            hmac.compare_digest(provided_secret.encode("utf-8"), exp_sec.encode("utf-8"))
            for exp_sec in expected_secrets
        )
    )
    casso_ok = (not secret_ok) and _verify_casso_v2_signature(raw_body_bytes, payload, expected_secrets)
    payos_ok = (not secret_ok and not casso_ok) and _verify_payos_signature(
        payload, _resolve_payos_checksum_keys(expected_secrets)
    )
    if not (secret_ok or casso_ok or payos_ok):
        return jsonify({"success": False, "msg": "Unauthorized bank webhook."}), 403

    if payload is None or not isinstance(payload, (dict, list)):
        return jsonify({"success": False, "msg": "Webhook payload must be valid JSON or form data."}), 400

    trans_list = _extract_webhook_transactions(payload)
    if not trans_list:
        return jsonify({
            "success": True,
            "status": "ok",
            "matched": [],
            "matched_orders": [],
            "count": 0,
            "received": 0,
        }), 200

    from services.bank import extract_transaction_details
    valid_trans = []
    for t in trans_list:
        if not isinstance(t, dict):
            continue
        t_id, _, _ = extract_transaction_details(t)
        if t_id and models.is_transaction_processed(t_id):
            continue
        valid_trans.append(t)

    if not valid_trans:
        return jsonify({"status": "already_processed", "success": True, "count": 0}), 200

    match_stats = {}
    matched_ids = match_and_process_transactions(valid_trans, deadline_ts=req_deadline, stats_out=match_stats)
    if matched_ids:
        _invalidate_leaderboard_cache_safe()
    if int(match_stats.get("failed_count") or 0):
        # A failed settlement has not claimed the transaction permanently.
        # The sender can retry this batch; successful transactions deduplicate.
        return jsonify({
            "success": False, "status": "retry_required",
            "matched": matched_ids, "count": len(matched_ids),
            "failed_count": int(match_stats["failed_count"]),
        }), 503

    return jsonify({
        "success": True,
        "status": "ok",
        "matched": matched_ids,
        "matched_orders": matched_ids,
        "count": len(matched_ids),
        "received": len(valid_trans),
    })


def execute_unified_cron(force_bank=False):
    """
    Unified Cron 24/7 đối soát ngân hàng và đồng bộ hệ thống:
    Đọc ghi thống nhất qua models.SessionLocal() (Database Single Source of Truth).
    """
    req_deadline = time.monotonic() + 12.5
    try:
        bank_res = fetch_and_sync_zalopay_bank(force=force_bank, deadline_ts=req_deadline)
    except TypeError:
        bank_res = fetch_and_sync_zalopay_bank(force=force_bank)
    if isinstance(bank_res, dict) and (
        bank_res.get("matched")
        or bank_res.get("matched_orders")
        or int(bank_res.get("matched_count") or bank_res.get("count") or 0) > 0
    ):
        _invalidate_leaderboard_cache_safe()

    catalog_sync = (
        _trigger_catalog_auto_sync_safe(max_age_seconds=600, force=False)
        if (req_deadline - time.monotonic()) >= 3.5
        else {"ok": True, "skipped": True, "reason": "deadline_budget"}
    )

    pushed = []
    db = models.SessionLocal()
    try:
        from services.partners import autonhanh_process_order, tangtim_process_order, LOCKET_SHADOW_MODULE_URL
        from utils import clean_locket_username

        from services.fulfillment import fulfill_single_order, order_needs_rescue, sync_cart_batch_status

        eligible_orders = db.query(models.Order).filter(
            models.Order.status.in_(["PAID", "PROCESSING", "DISPATCHING"])
        ).all()

        touched_batches = set()
        for order in eligible_orders:
            try:
                models.mark_gift_ready_by_order(db, order.order_id)
                if models.is_gift_order(db, order):
                    if str(order.partner_status or "").upper() != "GIFT_READY":
                        order.partner_status = "GIFT_READY"
                        db.commit()
                    continue
                if order_needs_rescue(order, db=db):
                    if (req_deadline - time.monotonic()) < 1.5:
                        break
                    try:
                        f_res = fulfill_single_order(
                            order.order_id,
                            force=False,
                            resolve_uid_remote=True,
                            autonhanh_fn=autonhanh_process_order,
                            tangtim_fn=tangtim_process_order,
                            overall_deadline_ts=req_deadline,
                        )
                    except TypeError:
                        f_res = fulfill_single_order(
                            order.order_id,
                            force=False,
                            resolve_uid_remote=True,
                            autonhanh_fn=autonhanh_process_order,
                            tangtim_fn=tangtim_process_order,
                        )
                    if f_res.get("ok") and not f_res.get("skipped"):
                        pushed.append(order.order_id)
                    bcode = getattr(order, "batch_code", None) or order.get_extra("batch_code")
                    if bcode:
                        touched_batches.add(bcode)
            except Exception as ord_err:
                db.rollback()
                print(f"[execute_unified_cron order warning] {getattr(order, 'order_id', '?')}: {ord_err}")
        for bcode in touched_batches:
            try:
                sync_cart_batch_status(db, bcode)
            except Exception as batch_err:
                db.rollback()
                print(f"[execute_unified_cron batch sync warning] {bcode}: {batch_err}")

        total = db.query(models.Order).count()
        completed = db.query(models.Order).filter_by(status="COMPLETED").count()
        processing = db.query(models.Order).filter_by(status="PROCESSING").count()
        pending = db.query(models.Order).filter_by(status="PENDING").count()
        paid = db.query(models.Order).filter_by(status="PAID").count()
    except Exception as e:
        db.rollback()
        print(f"[execute_unified_cron Error] {e}")
        total = completed = processing = pending = paid = 0
    finally:
        db.close()

    if pushed:
        _invalidate_leaderboard_cache_safe()

    # Use the existing authenticated cron instead of a background thread.
    notification_retry = {"skipped": True, "reason": "deadline_budget"}
    if (req_deadline - time.monotonic()) >= 4.5:
        try:
            from services.telegram_order_notifications import retry_customer_notifications
            notification_retry = retry_customer_notifications(limit=1, deadline_ts=req_deadline)
        except ModuleNotFoundError as exc:
            # Safe rollout order: payment fix can be deployed before the bot
            # notification migration. An actual missing dependency is an error.
            if exc.name == "services.telegram_order_notifications":
                notification_retry = {"skipped": True, "reason": "notification_module_not_installed"}
            else:
                logging.getLogger(__name__).warning("Telegram notification retry failed: %s", type(exc).__name__)
                notification_retry = {"ok": False, "error": "notification_retry_failed"}
        except Exception as exc:
            logging.getLogger(__name__).warning("Telegram notification retry failed: %s", type(exc).__name__)
            notification_retry = {"ok": False, "error": "notification_retry_failed"}

    return {
        "success": True,
        "message": "Unified Cron executed successfully",
        "timestamp": models.now_gmt7().strftime("%Y-%m-%d %H:%M:%S"),
        "bank_scan": bank_res,
        "catalog_sync": catalog_sync,
        "telegram_notification_retry": notification_retry,
        "auto_pushed": pushed,
        "stats": {
            "total_orders": total,
            "completed": completed,
            "processing": processing,
            "pending": pending,
            "paid": paid,
        },
    }


@payments_bp.route("/api/cron/sync-bank", methods=["GET", "POST"])
@payments_bp.route("/api/cron/sync", methods=["GET", "POST"])
@payments_bp.route("/api/cron", methods=["GET", "POST"])
@payments_bp.route("/cron", methods=["GET", "POST"])
@payments_bp.route("/cron.php", methods=["GET", "POST"])
@payments_bp.route("/api/cron.php", methods=["GET", "POST"])
@payments_bp.route("/api/cron/bank", methods=["GET", "POST"])
@payments_bp.route("/cron/bank", methods=["GET", "POST"])
def cron_bank_sync():
    """
    Cron đối soát ngân hàng ngầm có Cooldown an toàn.
    Bắt buộc xác thực bằng CRON_SECRET (header X-Cron-Secret, Bearer hoặc ?key=/?secret=).
    """
    if not _is_authorized_cron_request():
        return jsonify({"success": False, "msg": "Unauthorized cron access."}), 403

    result = execute_unified_cron(force_bank=True)
    return jsonify(result)


@payments_bp.route("/api/cron/sync-catalog", methods=["GET", "POST"])
def cron_sync_catalog():
    """
    Cron đồng bộ danh mục đối tác (TangTim MXH + AutoNhanh fire/moment/chung_suc) an toàn serverless.
    Bắt buộc xác thực bằng CRON_SECRET (header X-Cron-Secret, Bearer hoặc ?key=/?secret=).
    """
    if not _is_authorized_cron_request():
        return jsonify({"success": False, "msg": "Unauthorized cron access."}), 403

    force_arg = str(request.args.get("force") or "").strip().lower() in ("1", "true", "yes")
    if not force_arg and request.method == "POST":
        body = safe_json_dict(request)
        force_arg = bool(body.get("force"))
    sync_res = _trigger_catalog_auto_sync_safe(max_age_seconds=600, force=force_arg)
    return jsonify({
        "success": bool(sync_res.get("ok", False)),
        "timestamp": models.now_gmt7().strftime("%Y-%m-%d %H:%M:%S"),
        "catalog_version": sync_res.get("catalog_version"),
        "catalog_sync": sync_res,
    })


@payments_bp.route("/api/order/confirm-paid", methods=["POST"])
@payments_bp.route("/api/payment/confirm", methods=["POST"])
def client_confirm_paid():
    """
    Nút 'Tôi đã chuyển khoản - Kiểm tra ngay' (có cooldown từ client).
    Đọc ghi thống nhất qua models.SessionLocal() (Database Single Source of Truth).
    """
    from routes.orders import (
        _mask_order_status_for_non_owner,
        enrich_order_with_signed_links,
        get_client_ip,
        order_status_caller_identity,
        order_status_caller_is_owner,
    )

    req_deadline = time.monotonic() + 12.5
    data = safe_json_dict(request)
    order_id = safe_str(data.get("order_id") or data.get("batch_code"), max_len=64).upper()
    if not order_id:
        return jsonify({"success": False, "is_paid": False, "msg": "Thiếu mã đơn hàng."}), 400
    client_ip = get_client_ip()
    if not _check_confirm_paid_rate_limit(client_ip):
        return jsonify({
            "ok": False,
            "success": False,
            "code": "RATE_LIMITED",
            "msg": "Bạn thao tác quá nhanh. Vui lòng đợi ít giây rồi thử lại.",
        }), 429

    try:
        models.init_db()
    except Exception:
        pass

    order_status_caller_identity()
    db = models.SessionLocal()
    try:
        def _is_gift_pending(ord_obj):
            return models.is_gift_order(db, ord_obj)

        def _dispatch_autonhanh_atomic(target_oid: str):
            """Atomically transition PAID -> DISPATCHING under bounded 5.5s timeout without erasing PAID on error."""
            rem = req_deadline - time.monotonic()
            if rem < 1.5:
                return
            if not models.claim_order_for_dispatch(target_oid, stale_seconds=180, allowed_statuses=("PAID",)):
                return
            snap_db = models.SessionLocal()
            try:
                snap_ord = snap_db.query(models.Order).filter_by(order_id=target_oid).populate_existing().first()
                if not snap_ord:
                    return
                order_snapshot = snap_ord.to_dict()
            finally:
                snap_db.close()

            ok_partner = False
            timed_out = False
            res_or_err = None
            try:
                from services.partners import autonhanh_process_order
                from services.fulfillment import _call_partner_bounded, _send_fulfillment_failure_alert
                timed_out, ok_partner, res_or_err = _call_partner_bounded(
                    autonhanh_process_order,
                    order_snapshot,
                    force=False,
                    accept_force=False,
                    timeout_sec=min(5.5, max(0.5, rem - 0.5)),
                )
            except Exception as auto_err:
                res_or_err = str(auto_err)

            post_db = models.SessionLocal()
            try:
                post_ord = post_db.query(models.Order).filter_by(order_id=target_oid).populate_existing().first()
                if post_ord and str(post_ord.status or "").upper() == "DISPATCHING":
                    if ok_partner or post_ord.partner_order_id or str(post_ord.partner_status or "").upper() in ("PROCESSING", "RUNNING", "QUEUED", "SUCCESS", "COMPLETED"):
                        post_ord.status = "PAID"
                    else:
                        err_txt = str(res_or_err or "Đối tác AutoNhanh báo lỗi kết nối.")[:500]
                        post_ord.status = "PAID"
                        post_ord.partner_status = "DISPATCHING" if timed_out else "FAILED"
                        post_ord.cancel_reason = err_txt
                        post_ord.set_extra("error_msg", None if timed_out else err_txt)
                        post_ord.set_extra("partner_push_error", err_txt)
                        if timed_out or "timeout" in err_txt.lower() or "timed out" in err_txt.lower():
                            post_ord.set_extra("needs_sync_verify", True)
                        try:
                            from services.fulfillment import _send_fulfillment_failure_alert
                            _send_fulfillment_failure_alert(post_ord, err_txt)
                        except Exception:
                            pass
                    post_ord.updated_at = models.now_gmt7()
                    post_db.commit()
            except Exception as post_err:
                post_db.rollback()
            finally:
                post_db.close()

        if (order_id.startswith("CART") or order_id.startswith("BATCH")) and "-" not in order_id:
            from sqlalchemy import or_
            from services.fulfillment import compute_batch_aggregate_status

            def _fetch_batch():
                if hasattr(models.Order, "batch_code"):
                    q = db.query(models.Order).filter(
                        or_(
                            models.Order.batch_code == order_id,
                            models.Order.order_id.like(f"{order_id}-%"),
                        )
                    )
                else:
                    q = db.query(models.Order).filter(models.Order.order_id.like(f"{order_id}-%"))
                return q.populate_existing().order_by(models.Order.order_id.asc()).all()

            batch_orders = _fetch_batch()
            # Knowing only the cart code proves nothing: a stranger gets the same answer as for an
            # unknown code, before any bank scan, expiry or dispatch runs.
            if not batch_orders or not any(order_status_caller_is_owner(o) for o in batch_orders):
                return jsonify({"ok": False, "success": False, "is_paid": False, "msg": "Không tìm thấy mã giỏ hàng."}), 404

            had_unpaid_batch = any(
                str(o.status or "").strip().upper() in ("PENDING", "PARTIAL_PAID", "WAITING_PAYMENT")
                for o in batch_orders
            )
            if had_unpaid_batch:
                try:
                    try:
                        fetch_and_sync_zalopay_bank(force=True, deadline_ts=req_deadline)
                    except TypeError:
                        fetch_and_sync_zalopay_bank(force=True)
                except Exception as sync_err:
                    print(f"[confirm-paid batch sync warning] {sync_err}")
                batch_orders = _fetch_batch()
                if not batch_orders:
                    return jsonify({"ok": False, "success": False, "is_paid": False, "msg": "Không tìm thấy mã giỏ hàng."}), 404
                if any(_order_is_paid(o) for o in batch_orders):
                    _invalidate_leaderboard_cache_safe()

            first = batch_orders[0]
            exp_dt = first.expires_at or (first.created_at + timedelta(minutes=15) if first.created_at else None)
            exp_ms = models.to_unix_ms(exp_dt, assume_vn_if_naive=True) if exp_dt else None
            server_ms = models.now_utc_ms()

            if any(str(o.status or "").strip().upper() in ("PENDING", "WAITING_PAYMENT") for o in batch_orders) and exp_ms and server_ms >= exp_ms:
                expired_any = False
                now_exp = models.now_gmt7()
                for o in batch_orders:
                    if str(o.status or "").strip().upper() in ("PENDING", "WAITING_PAYMENT"):
                        upd_cnt = (
                            db.query(models.Order)
                            .filter(models.Order.order_id == o.order_id, models.Order.status.in_(("PENDING", "WAITING_PAYMENT")))
                            .update({"status": "EXPIRED", "updated_at": now_exp}, synchronize_session=False)
                        )
                        if upd_cnt:
                            models.release_refund_voucher_for_order(db, o.order_id)
                            expired_any = True
                if expired_any:
                    models.release_refund_voucher_for_order(db, order_id)
                db.commit()
                batch_orders = _fetch_batch()

            for o in list(batch_orders):
                if _order_is_paid(o):
                    models.mark_gift_ready_by_order(db, o.order_id)
                    if _is_gift_pending(o) and str(o.partner_status or "").upper() != "GIFT_READY":
                        o.partner_status = "GIFT_READY"
                        db.commit()
                if o.status in ("PAID", "DISPATCHING") and not _is_gift_pending(o):
                    if (req_deadline - time.monotonic()) < 1.5:
                        break
                    pstat = str(o.partner_status or "").upper()
                    if (
                        classify_order_service_type(o) in ("chungsuc", "hotlike")
                        and not o.partner_order_id
                        and pstat not in ("PROCESSING", "RUNNING", "SUCCESS", "COMPLETED", "FAILED", "ERROR", "GIFT_READY")
                    ):
                        _dispatch_autonhanh_atomic(o.order_id)
            batch_orders = _fetch_batch()

            agg_status = compute_batch_aggregate_status(batch_orders)
            is_paid = any(_order_is_paid(o) for o in batch_orders) or agg_status in ("PAID", "PROCESSING", "COMPLETED", "DONE")

            child_list = []
            gift_urls = []
            gift_by_oid = {}
            b_oids_p = [o.order_id for o in batch_orders if o.order_id]
            if b_oids_p:
                for g_item in db.query(models.GiftLink).filter(models.GiftLink.order_code.in_(b_oids_p)).all():
                    if g_item.order_code and g_item.order_code not in gift_by_oid:
                        gift_by_oid[g_item.order_code] = g_item
            for o in batch_orders:
                item_d = enrich_order_with_signed_links(o, client_ip, db=db)
                if not order_status_caller_is_owner(o):
                    item_d = _mask_order_status_for_non_owner(item_d, o)
                item_d["batch_code"] = order_id
                item_d["expires_at_ms"] = exp_ms
                item_d["server_time_ms"] = server_ms
                g_row = gift_by_oid.get(o.order_id)
                if item_d.get("is_masked_non_owner") or not _order_is_paid(o):
                    # The gift link is the gift itself: only the buyer sees it, and only once paid.
                    item_d.pop("gift_token", None)
                    item_d.pop("gift_url", None)
                elif g_row and g_row.gift_token:
                    g_url = f"/gift/{g_row.gift_token}"
                    item_d["is_gift"] = True
                    item_d["gift_token"] = g_row.gift_token
                    item_d["gift_url"] = g_url
                    if g_url not in gift_urls:
                        gift_urls.append(g_url)
                elif item_d.get("gift_url") and item_d["gift_url"] not in gift_urls:
                    gift_urls.append(item_d["gift_url"])
                child_list.append(item_d)

            total_amount = sum(int(o.amount or 0) for o in batch_orders)
            amount_formatted = format_currency_vnd(total_amount)
            any_child_cust_upd = any(bool(it.get("needs_customer_update")) for it in child_list)
            agg_st_up = str(agg_status or "").strip().upper()
            batch_dispatching = bool(
                agg_st_up in ("DISPATCHING", "COORDINATING", "PAID_PENDING", "MANUAL_REVIEW")
                and not any_child_cust_upd
            )
            display_status = "DISPATCHING" if batch_dispatching else agg_status
            status_text = (
                models.PUBLIC_DISPATCHING_STATUS_TEXT
                if batch_dispatching
                else ("Thất bại" if agg_st_up == "FAILED" else None)
            )
            note_text = models.PUBLIC_DISPATCHING_NOTE if batch_dispatching else None
            summary_order = {
                "order_id": order_id,
                "order_code": order_id,
                "batch_code": order_id,
                "content": order_id,
                "is_cart_batch": True,
                "service_type": "cart",
                "status": agg_status,
                "display_status": display_status,
                "is_system_dispatching": batch_dispatching,
                "status_text": status_text,
                "note": note_text,
                "is_paid": is_paid,
                "total_amount": total_amount,
                "amount": total_amount,
                "amount_formatted": amount_formatted,
                "qr_url": first.qr_url,
                "items": child_list,
                "orders": child_list,
                "gift_urls": gift_urls,
                "expires_at": exp_ms,
                "expires_at_ms": exp_ms,
                "server_time": server_ms,
                "server_time_ms": server_ms,
            }
            resp_batch = make_response(jsonify({
                "ok": True,
                "success": True,
                "is_paid": is_paid,
                "batch_code": order_id,
                "order_id": order_id,
                "order_code": order_id,
                "content": order_id,
                "status": agg_status,
                "display_status": display_status,
                "is_system_dispatching": batch_dispatching,
                "status_text": status_text,
                "note": note_text,
                "total_amount": total_amount,
                "amount": total_amount,
                "amount_formatted": amount_formatted,
                "expires_at": exp_ms,
                "expires_at_ms": exp_ms,
                "server_time": server_ms,
                "server_time_ms": server_ms,
                "orders": child_list,
                "items": child_list,
                "gift_urls": gift_urls,
                "order": summary_order,
            }), 200)
            resp_batch.headers["Cache-Control"] = "private, no-store, no-cache, must-revalidate, max-age=0"
            return resp_batch

        order = db.query(models.Order).filter_by(order_id=order_id).first()
        if not order or not order_status_caller_is_owner(order):
            return jsonify({"success": False, "msg": "Không tìm thấy mã đơn hàng."}), 404

        if order.status in ("PAID", "PROCESSING", "COMPLETED", "DONE"):
            models.mark_gift_ready_by_order(db, order.order_id)
            if _is_gift_pending(order) and str(order.partner_status or "").upper() != "GIFT_READY":
                order.partner_status = "GIFT_READY"
                db.commit()
            return jsonify({
                "success": True,
                "is_paid": True,
                "status": order.status,
                "order": enrich_order_with_signed_links(order, client_ip, db=db),
            })

        was_unpaid_order = not _order_is_paid(order)
        if was_unpaid_order:
            try:
                try:
                    fetch_and_sync_zalopay_bank(force=True, deadline_ts=req_deadline)
                except TypeError:
                    fetch_and_sync_zalopay_bank(force=True)
            except Exception as sync_err:
                print(f"[confirm-paid sync warning] {sync_err}")
            order = (
                db.query(models.Order)
                .filter_by(order_id=order_id)
                .populate_existing()
                .first()
            )
            if not order:
                return jsonify({"success": False, "msg": "Không tìm thấy mã đơn hàng."}), 404

        is_paid = _order_is_paid(order)
        if was_unpaid_order and is_paid:
            _invalidate_leaderboard_cache_safe()
        if is_paid:
            models.mark_gift_ready_by_order(db, order.order_id)
            if _is_gift_pending(order) and str(order.partner_status or "").upper() != "GIFT_READY":
                order.partner_status = "GIFT_READY"
                db.commit()
        svc_kind = classify_order_service_type(order)
        if (
            is_paid
            and order.status in ("PAID", "DISPATCHING")
            and not _is_gift_pending(order)
            and not order.partner_order_id
            and str(order.partner_status or "").upper() not in ("PROCESSING", "RUNNING", "SUCCESS", "COMPLETED", "FAILED", "ERROR", "GIFT_READY")
        ):
            if svc_kind in ("chungsuc", "hotlike"):
                _dispatch_autonhanh_atomic(order.order_id)
            elif svc_kind in ("mxh", "locket") and (req_deadline - time.monotonic()) >= 1.5:
                try:
                    from services.fulfillment import fulfill_single_order
                    try:
                        fulfill_single_order(
                            order.order_id,
                            force=False,
                            resolve_uid_remote=True,
                            notify_fail=True,
                            overall_deadline_ts=req_deadline,
                        )
                    except TypeError:
                        fulfill_single_order(
                            order.order_id,
                            force=False,
                            resolve_uid_remote=True,
                            notify_fail=True,
                        )
                except Exception as fulfill_err:
                    print(f"[confirm-paid synchronous fulfill warning] {fulfill_err}")
            order = (
                db.query(models.Order)
                .filter_by(order_id=order_id)
                .populate_existing()
                .first()
            )
            if not order:
                return jsonify({"success": False, "msg": "Không tìm thấy mã đơn hàng."}), 404
            is_paid = _order_is_paid(order)

        exp_dt = order.expires_at or (
            order.created_at + timedelta(minutes=15) if order.created_at else None
        )
        exp_ms = models.to_unix_ms(exp_dt, assume_vn_if_naive=True) if exp_dt else None
        server_ms = models.now_utc_ms()
        if order.status == "PENDING" and exp_ms and server_ms >= exp_ms:
            upd_cnt = (
                db.query(models.Order)
                .filter(models.Order.order_id == order.order_id, models.Order.status == "PENDING")
                .update({"status": "EXPIRED", "updated_at": models.now_gmt7()}, synchronize_session=False)
            )
            if upd_cnt:
                models.release_refund_voucher_for_order(db, order.order_id)
                bcode = getattr(order, "batch_code", None) or order.get_extra("batch_code")
                if bcode:
                    models.release_refund_voucher_for_order(db, bcode)
            db.commit()
            order = (
                db.query(models.Order)
                .filter_by(order_id=order_id)
                .populate_existing()
                .first()
            ) or order
            is_paid = _order_is_paid(order)

        return jsonify({
            "success": True,
            "is_paid": is_paid,
            "order_code": order.order_id,
            "status": order.status,
            "expires_at": exp_ms,
            "expires_at_ms": exp_ms,
            "server_time": server_ms,
            "server_time_ms": server_ms,
            "order": enrich_order_with_signed_links(order, client_ip, db=db),
        })
    except Exception as e:
        db.rollback()
        print(f"[confirm-paid error] {e}")
        return jsonify({"success": False, "is_paid": False, "msg": "Không thể kiểm tra thanh toán lúc này, vui lòng thử lại."}), 500
    finally:
        db.close()
