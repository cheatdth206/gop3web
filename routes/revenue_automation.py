# -*- coding: utf-8 -*-
"""
Revenue & Automation Suite HTTP Routes (`revenue_automation_bp`):
  - POST /api/public/payment-self-claim          (Feature 2: Customer Self-Claim for Unmatched Bank Transfers)
  - POST /api/public/restock-alert               (Feature 3: Reopen / Stock=0 Restock Alert via Telegram + Email)
  - GET  /api/public/stock-availability          (Feature 3 & 4: Public Stock Vault availability for Chợ Premium)
  - POST /api/public/orders/warranty-claim       (Feature 4: Instant Premium Warranty Replacement / Ticket Fallback)
  - GET  /api/admin/self-claims                  (Feature 2: Admin paired Self-Claim queue)
  - POST /api/admin/self-claims/<id>/approve     (Feature 2: 1-touch Admin reconcile & fulfill)
  - POST /api/admin/self-claims/<id>/reject      (Feature 2: Reject invalid Self-Claim)
  - POST /api/admin/premium-renewals/run         (Feature 5: Manual/Cron trigger for 3-day Renewal + Auto Voucher)
"""

from __future__ import annotations

import base64
import hmac
import os

from flask import Blueprint, jsonify, request

import config_manager
import models
from routes.admin import admin_required, is_admin_authenticated
from services.auth_session import get_current_user
from services.order_lookup_service import verify_lookup_session_cookie
from services.revenue_automation import (
    approve_payment_self_claim,
    claim_premium_order_warranty,
    get_public_stock_availability,
    list_payment_self_claims,
    normalize_restock_alert_key,
    reject_payment_self_claim,
    run_premium_renewal_reminders,
    submit_payment_self_claim,
    subscribe_restock_or_reopen_alert,
)
from validation import safe_int, safe_json_dict, safe_str

revenue_automation_bp = Blueprint("revenue_automation_bp", __name__)

MAX_RECEIPT_UPLOAD_BYTES = 240 * 1024


def _client_ip() -> str:
    return (request.headers.get("X-Forwarded-For") or request.remote_addr or "127.0.0.1").split(",")[0].strip()[:64]


def _no_store(resp):
    resp.headers["Cache-Control"] = "private, no-store, no-cache, must-revalidate, max-age=0"
    return resp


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


@revenue_automation_bp.route("/api/public/payment-self-claim", methods=["POST"])
def api_public_payment_self_claim():
    """Feature 2: Customer submits forgotten-order-code bank transfer self-claim."""
    if request.files and "receipt_file" in request.files:
        f = request.files["receipt_file"]
        raw_bytes = f.read(MAX_RECEIPT_UPLOAD_BYTES + 1)
        if len(raw_bytes) > MAX_RECEIPT_UPLOAD_BYTES:
            return _no_store(jsonify({"ok": False, "error": "Ảnh biên lai tải lên tối đa 240KB. Vui lòng chọn ảnh nhỏ hơn."})), 400
        mime = str(f.mimetype or "image/jpeg").lower()
        if mime not in ("image/jpeg", "image/jpg", "image/png", "image/webp"):
            return _no_store(jsonify({"ok": False, "error": "Chỉ chấp nhận ảnh biên lai PNG, JPG hoặc WEBP."})), 400
        b64_uri = f"data:{mime};base64," + base64.b64encode(raw_bytes).decode("ascii") if raw_bytes else ""
        payload = {
            "order_code": request.form.get("order_code") or "",
            "zalo_phone": request.form.get("zalo_phone") or request.form.get("phone") or "",
            "amount": request.form.get("amount") or "",
            "bank_ft_code": request.form.get("bank_ft_code") or request.form.get("ft_code") or "",
            "bank_name": request.form.get("bank_name") or "",
            "transfer_note": request.form.get("transfer_note") or "",
            "receipt_image_data": b64_uri,
        }
    else:
        payload = safe_json_dict(request)

    body, status = submit_payment_self_claim(
        payload,
        client_ip=_client_ip(),
        current_user=get_current_user(),
    )
    resp = _no_store(jsonify(body))
    if status == 429 and body.get("retry_after"):
        resp.headers["Retry-After"] = str(body["retry_after"])
    return resp, status


@revenue_automation_bp.route("/api/public/checkout-payment-claim", methods=["POST"])
def api_checkout_payment_claim():
    """Queue verified single-order checkout after 60 seconds; no client-supplied amount."""
    import hmac
    from datetime import timezone, datetime
    from utils import normalize_phone_vn
    data = safe_json_dict(request)
    order_code = safe_str(data.get("order_code"), max_len=32).upper()
    token = safe_str(data.get("token"), max_len=160)
    phone = normalize_phone_vn(data.get("zalo_phone") or "")
    user = get_current_user()
    db = models.SessionLocal()
    try:
        order = db.query(models.Order).filter_by(order_id=order_code).first()
        if not order or not (
            (token and order.token and hmac.compare_digest(token, str(order.token)))
            or (phone and phone == normalize_phone_vn(order.zalo or ""))
            or (user and order.user_id and str(user.get("id")) == str(order.user_id))
        ):
            return _no_store(jsonify({"ok": False, "error": "Không xác minh được đơn hàng."})), 404
        if str(order.status or "").upper() not in ("PENDING", "PARTIAL_PAID"):
            return _no_store(jsonify({"ok": False, "error": "Đơn không còn chờ thanh toán."})), 409
        created = order.created_at
        if not created:
            return _no_store(jsonify({"ok": False, "error": "Không xác định được thời gian tạo đơn."})), 409
        created = created if created.tzinfo else created.replace(tzinfo=models.VN_TZ)
        if (datetime.now(timezone.utc) - created).total_seconds() < 60:
            return _no_store(jsonify({"ok": False, "error": "Vui lòng đợi đủ 60 giây để ngân hàng đối soát."})), 409
        payload = {"order_code": order.order_id, "zalo_phone": order.zalo, "amount": order.amount,
                   "bank_ft_code": data.get("bank_ft_code"), "transfer_note": "Khách yêu cầu kiểm tra ưu tiên từ VietQR"}
    finally:
        db.close()
    body, status = submit_payment_self_claim(payload, client_ip=_client_ip(), current_user=user, checkout_claim=True)
    return _no_store(jsonify(body)), status


@revenue_automation_bp.route("/api/public/restock-alert", methods=["POST"])
def api_public_restock_alert():
    """Feature 3: Subscribe Email & Telegram (@huonglyai_bot) for service reopen or stock-0 restock."""
    data = safe_json_dict(request)
    raw_key = safe_str(data.get("service_key") or data.get("service") or "", max_len=64)
    product_id = safe_int(data.get("product_id"), default=0, min_v=0)
    platform = safe_str(data.get("platform"), max_len=32)
    package_id = safe_str(data.get("package_id"), max_len=32)

    alert_key = normalize_restock_alert_key(
        raw_key,
        product_id=product_id if product_id > 0 else None,
        platform=platform,
        package_id=package_id,
    )
    if not alert_key:
        return _no_store(jsonify({"ok": False, "error": "Vui lòng chọn dịch vụ hoặc sản phẩm cần nhận thông báo mở lại."})), 400

    # Validate service key through existing allowlist
    from routes.vip_public import _build_bot_deeplink, _validate_and_normalize_maintenance_service_key

    cfg = config_manager.load_config() or {}
    valid_key = _validate_and_normalize_maintenance_service_key(alert_key, cfg)
    if not valid_key:
        return _no_store(jsonify({"ok": False, "error": "Mã dịch vụ / sản phẩm không hợp lệ."})), 400

    db = models.SessionLocal()
    try:
        res = subscribe_restock_or_reopen_alert(
            db,
            service_key=valid_key,
            email=safe_str(data.get("email"), max_len=254),
            telegram_chat_id=safe_str(data.get("telegram_chat_id") or data.get("chat_id"), max_len=64),
            telegram_username=safe_str(data.get("telegram_username") or data.get("username"), max_len=64),
            zalo_phone=safe_str(data.get("zalo_phone") or data.get("phone") or data.get("zalo"), max_len=24),
        )
        if not res.get("ok"):
            return _no_store(jsonify({"ok": False, "error": res.get("error") or "Không thể đăng ký thông báo."})), 400
        db.commit()

        deep_param = f"maint_{valid_key.replace(':', '_')}"[:60]
        bot_link = _build_bot_deeplink(deep_param, db=db)
        created = bool(res.get("created"))
        msg = (
            "Đã đăng ký thành công! Ngay khi mở lại / có hàng trong kho, hệ thống sẽ báo ngay qua Email & Bot @huonglyai_bot."
            if created
            else "Thông tin của bạn đã có trong danh sách chờ thông báo ưu tiên rồi!"
        )
        return _no_store(
            jsonify(
                {
                    "ok": True,
                    "created": created,
                    "service_key": valid_key,
                    "bot_link": bot_link,
                    "msg": msg,
                }
            )
        ), (201 if created else 200)
    finally:
        db.close()


@revenue_automation_bp.route("/api/public/stock-availability", methods=["GET"])
def api_public_stock_availability():
    """Feature 3 & 4: Live available stock counts for Chợ Premium / Stock Vault items (zero secrets)."""
    return _no_store(jsonify(get_public_stock_availability())), 200


@revenue_automation_bp.route("/api/public/orders/support-ticket", methods=["POST"])
def api_public_verified_order_support():
    data = safe_json_dict(request)
    order_code = safe_str(data.get("order_code"), max_len=32).upper()
    reason = safe_str(data.get("reason"), max_len=500)
    if len(reason) < 4:
        return _no_store(jsonify({"ok": False, "error": "Vui lòng mô tả yêu cầu hỗ trợ."})), 400
    cookie_oid, _ = verify_lookup_session_cookie(request, expected_order_id=order_code)
    from services.order_lookup_service import authorize_order_lookup
    db = models.SessionLocal()
    try:
        order = db.query(models.Order).filter_by(order_id=order_code).first() if cookie_oid else authorize_order_lookup(
            db, order_code=order_code, phone="", current_user=get_current_user())
        if not order:
            return _no_store(jsonify({"ok": False, "error": "Vui lòng xác minh lại đơn hàng."})), 404
        if str(order.status or "").upper() not in ("COMPLETED", "DONE", "SUCCESS", "PROCESSING", "PAID"):
            return _no_store(jsonify({"ok": False, "error": "Đơn chưa đủ điều kiện yêu cầu hỗ trợ."})), 409
        from services.telegram_customer_service import upsert_customer_support_message
        result = upsert_customer_support_message(db, source="web", body=reason, subject="Hỗ trợ đơn hàng đã xác minh",
            zalo_phone=order.zalo or "", order_code=order.order_id, reuse_window_hours=24, notify_admin=True)
        if not result.get("ok"):
            return _no_store(jsonify({"ok": False, "error": "Không thể gửi phiếu hỗ trợ."})), 500
        return _no_store(jsonify({"ok": True, "ticket_code": result.get("ticket_code"), "msg": "Đã gửi yêu cầu đến Hộp thư hỗ trợ."})), 201
    finally:
        db.close()


@revenue_automation_bp.route("/api/public/orders/warranty-claim", methods=["POST"])
def api_public_order_warranty_claim():
    """Feature 4: Customer clicks 'Báo lỗi đăng nhập / Đổi bảo hành' on their Premium order."""
    data = safe_json_dict(request)
    order_code = safe_str(data.get("order_code") or data.get("order_id"), max_len=40).upper()
    reason = safe_str(data.get("reason"), max_len=500)
    phone = safe_str(data.get("phone") or data.get("zalo"), max_len=24)
    share_token = safe_str(data.get("token") or data.get("share_token"), max_len=128)

    cookie_oid, _ = verify_lookup_session_cookie(request, expected_order_id=order_code if order_code else None)
    body, status = claim_premium_order_warranty(
        order_code=order_code,
        reason=reason,
        phone=phone,
        share_token=share_token,
        lookup_cookie_order_id=cookie_oid,
        current_user=get_current_user(),
    )
    return _no_store(jsonify(body)), status


# ==============================================================================
# ADMIN & CRON OPERATIONS
# ==============================================================================


@revenue_automation_bp.route("/api/admin/self-claims", methods=["GET"])
@admin_required
def api_admin_list_self_claims():
    status_filter = safe_str(request.args.get("status"), max_len=24)
    include_receipt = str(request.args.get("include_receipt") or "").lower() in ("1", "true", "yes")
    limit = safe_int(request.args.get("limit"), default=60, min_v=1, max_v=200)
    items = list_payment_self_claims(status_filter=status_filter, include_receipt=include_receipt, limit=limit)
    pending_cnt = sum(1 for x in items if x.get("status") == "PENDING_REVIEW")
    return _no_store(jsonify({"ok": True, "pending_count": pending_cnt, "claims": items})), 200


@revenue_automation_bp.route("/api/admin/self-claims/<int:claim_id>/approve", methods=["POST"])
@admin_required
def api_admin_approve_self_claim(claim_id: int):
    data = safe_json_dict(request)
    body, status = approve_payment_self_claim(
        claim_id,
        trans_id_override=safe_str(data.get("trans_id"), max_len=128),
        order_code_override=safe_str(data.get("order_code"), max_len=40),
        force_override=bool(data.get("force_override")),
        admin_note=safe_str(data.get("admin_note"), max_len=400),
    )
    return _no_store(jsonify(body)), status


@revenue_automation_bp.route("/api/admin/self-claims/<int:claim_id>/reject", methods=["POST"])
@admin_required
def api_admin_reject_self_claim(claim_id: int):
    data = safe_json_dict(request)
    body, status = reject_payment_self_claim(
        claim_id,
        admin_note=safe_str(data.get("admin_note"), max_len=400),
    )
    return _no_store(jsonify(body)), status


@revenue_automation_bp.route("/api/admin/premium-renewals/run", methods=["POST"])
def api_admin_run_premium_renewals():
    if not _is_admin_or_cron_authorized():
        return _no_store(jsonify({"ok": False, "error": "Unauthorized"})), 401
    data = safe_json_dict(request)
    days_before = safe_int(data.get("days_before"), default=3, min_v=1, max_v=14)
    discount_pct = safe_int(data.get("discount_pct"), default=10, min_v=1, max_v=40)
    res = run_premium_renewal_reminders(days_before=days_before, discount_pct=discount_pct)
    return _no_store(jsonify(res)), (200 if res.get("ok") else 500)
