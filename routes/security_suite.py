"""Routes for Security & Anti-Fraud Group E (#145-#154)."""

from __future__ import annotations

import io
import hmac
import json
import time
from datetime import datetime, timezone

from flask import Blueprint, Response, abort, jsonify, render_template, request, send_file, session

import models
from models_growth_security import (
    AdminAuditLog,
    BackupRecord,
    OrderConfirmation,
    OrderSecurityMeta,
    ensure_growth_security_tables,
)
from routes.admin import admin_required, is_admin_authenticated, get_admin_password, extract_admin_token_from_request, verify_admin_auth_token
from routes.orders import (
    _consume_lookup_rate_limit,
    get_client_ip,
    is_authorized_cron_request,
    order_status_caller_is_owner,
)
from services.auth_session import get_current_user
from services.catalog_registry import DEFAULT_PUBLIC_BASE_URL
from services.security_auth import (
    cleanup_expired_attempt_limits,
    cleanup_old_login_logs,
    check_attempt_lockout,
    clear_attempt_limit,
    record_failed_attempt,
    start_admin_2fa_change,
    confirm_admin_2fa_change,
    cancel_admin_2fa_change,
    get_admin_2fa_status,
    get_user_recent_logins,
    issue_admin_otp,
    revoke_all_user_sessions,
    verify_admin_otp_or_backup,
)
from services.security_ops import (
    compute_audit_diff,
    confirm_order_by_token,
    create_database_backup,
    export_admin_entity_data,
    issue_invoice_signature,
    log_admin_action,
    read_backup_file,
    process_order_confirmations_cron,
    verify_invoice_by_code,
)
from services.share_card import make_qr_image
from validation import resolve_trusted_public_base_url, safe_int, safe_json_dict, safe_str

security_suite_bp = Blueprint("security_suite_bp", __name__)


def _base_url() -> str:
    return (resolve_trusted_public_base_url() or DEFAULT_PUBLIC_BASE_URL).rstrip("/")


def _current_uid() -> str | None:
    try:
        u = get_current_user(request)
        if isinstance(u, dict) and u.get("id"):
            return str(u["id"])
    except Exception:
        pass
    return None


# ---------------------------------------------------------------------------
# #145 — User Login Activity & Logout All Devices
# ---------------------------------------------------------------------------
@security_suite_bp.route("/api/account/security/activity", methods=["GET"])
def api_account_security_activity():
    uid = _current_uid()
    if not uid:
        return jsonify({"ok": False, "error": "Vui lòng đăng nhập."}), 401
    return jsonify({"ok": True, **get_user_recent_logins(uid, limit=10)})


@security_suite_bp.route("/api/account/security/logout-all", methods=["POST"])
def api_account_logout_all():
    uid = _current_uid()
    if not uid:
        return jsonify({"ok": False, "error": "Vui lòng đăng nhập."}), 401
    data = safe_json_dict(request)
    reason = "not_me_report" if data.get("not_me") else "user_logout_all"
    res = revoke_all_user_sessions(uid, reason=reason)
    return jsonify(res), (200 if res.get("ok") else 500)


# ---------------------------------------------------------------------------
# #146 — Admin 2FA Setup, Challenge & Recovery
# ---------------------------------------------------------------------------

def _private_2fa_response(payload, status=200):
    response = jsonify(payload)
    response.headers["Cache-Control"] = "private, no-store"
    return response, status


def _current_2fa_admin_context():
    """Use only the already authenticated modern session, cookie or bearer."""
    token = extract_admin_token_from_request()
    payload = verify_admin_auth_token(token, return_payload=True) if token else None
    cookie_sid = session.get("admin_sid") if (session.get("is_admin") or session.get("admin_logged_in")) else None
    if cookie_sid and payload and payload.get("sid") and payload["sid"] != cookie_sid:
        return None, None
    if cookie_sid:
        return cookie_sid, session.get("admin_tg_id")
    if payload and payload.get("sid"):
        return payload["sid"], payload.get("tg_id")
    return None, None


def _reauth_2fa_password(password):
    lock_key = "admin-2fa-password"
    allowed, retry_after, msg = check_attempt_lockout(lock_key)
    if not allowed:
        return False, {"ok": False, "error": msg, "retry_after": retry_after}, 429
    if not isinstance(password, str) or not password.strip() or len(password) > 4096:
        return False, {"ok": False, "error": "Nhập mật khẩu quản trị để xác nhận."}, 400
    correct = get_admin_password()
    if not correct:
        return False, {"ok": False, "error": "Chưa cấu hình mật khẩu quản trị."}, 503
    try:
        if correct.startswith(("pbkdf2:", "scrypt:")):
            from werkzeug.security import check_password_hash
            ok = check_password_hash(correct, password.strip())
        else:
            ok = hmac.compare_digest(correct.encode("utf-8"), password.strip().encode("utf-8"))
    except (ValueError, UnicodeError, TypeError):
        ok = False
    if not ok:
        failed = record_failed_attempt(lock_key)
        return False, {"ok": False, "error": "Mật khẩu quản trị không đúng."}, 429 if failed.get("locked") else 403
    clear_attempt_limit(lock_key)
    return True, {}, 200


@security_suite_bp.route("/api/admin/2fa/status", methods=["GET"])
@admin_required
def api_admin_2fa_status():
    return _private_2fa_response({"ok": True, **get_admin_2fa_status("admin")})


def _begin_2fa_change(data, action):
    sid, _ = _current_2fa_admin_context()
    if not sid:
        return _private_2fa_response({"ok": False, "error": "Vui lòng đăng nhập lại để thay đổi bảo mật."}, 409)
    if action == "disable":
        from services.admin_password_policy import is_admin_2fa_required
        if is_admin_2fa_required():
            return _private_2fa_response({"ok": False, "error": "Hệ thống đang bắt buộc 2FA (ADMIN_REQUIRE_2FA) nên không thể tắt."}, 409)
    ok, error, status = _reauth_2fa_password(data.get("password"))
    if not ok:
        return _private_2fa_response(error, status)
    payload, status = start_admin_2fa_change(
        session_id=sid, action=action,
        target_chat_id=safe_str(data.get("chat_id"), max_len=64).strip(),
    )
    return _private_2fa_response(payload, status)


@security_suite_bp.route("/api/admin/2fa/setup/start", methods=["POST"])
@admin_required
def api_admin_2fa_setup_start():
    data = safe_json_dict(request)
    return _begin_2fa_change(data, safe_str(data.get("action") or "setup", max_len=24).strip())


@security_suite_bp.route("/api/admin/2fa/setup/confirm", methods=["POST"])
@admin_required
def api_admin_2fa_setup_confirm():
    data = safe_json_dict(request)
    sid, tg_id = _current_2fa_admin_context()
    if not sid:
        return _private_2fa_response({"ok": False, "error": "Vui lòng đăng nhập lại để thay đổi bảo mật."}, 409)
    payload, status = confirm_admin_2fa_change(
        session_id=sid, challenge_id=safe_str(data.get("challenge_id"), max_len=60).strip(),
        current_code=safe_str(data.get("current_code"), max_len=12).strip(),
        target_code=safe_str(data.get("target_code"), max_len=12).strip(),
    )
    if payload.get("ok"):
        # Security policy changes revoke all old credentials atomically. Issue
        # a fresh session to the owner who just confirmed the change.
        from routes.admin import _establish_admin_session, issue_admin_auth_token
        enabled = bool(payload["enabled"])
        try:
            _establish_admin_session(tg_id=tg_id, two_factor_passed=enabled)
            payload["admin_token"] = issue_admin_auth_token(tg_id=tg_id, two_factor_passed=enabled, session_id=session.get("admin_sid"))
        except Exception:
            # The factor change already committed. Preserve response containing
            # private backup codes even if session renewal is temporarily unavailable.
            session.clear()
            payload["reauth_required"] = True
        try:
            log_admin_action(action="update", entity="admin_2fa", entity_id="admin", after={"enabled": enabled})
        except Exception:
            from flask import current_app
            current_app.logger.warning("Admin 2FA change audit could not be recorded")
    return _private_2fa_response(payload, status)


@security_suite_bp.route("/api/admin/2fa/setup/cancel", methods=["POST"])
@admin_required
def api_admin_2fa_setup_cancel():
    sid, _ = _current_2fa_admin_context()
    if not sid:
        return _private_2fa_response({"ok": False, "error": "Vui lòng đăng nhập lại."}, 409)
    payload, status = cancel_admin_2fa_change(
        session_id=sid, challenge_id=safe_str(safe_json_dict(request).get("challenge_id"), max_len=60).strip(),
    )
    return _private_2fa_response(payload, status)


@security_suite_bp.route("/api/admin/2fa/disable", methods=["POST"])
@admin_required
def api_admin_2fa_disable():
    # Old endpoint can only start the safe password+current OTP flow.
    return _begin_2fa_change(safe_json_dict(request), "disable")


@security_suite_bp.route("/api/admin/2fa/verify", methods=["POST"])
def api_admin_2fa_verify_login():
    """Step 2 of Admin login when 2FA is enabled (requires pending password step in session)."""
    pending_until = session.get("admin_2fa_pending")
    if type(pending_until) not in (int, float) or pending_until <= time.time():
        session.pop("admin_2fa_pending", None)
        session.pop("admin_2fa_tg_id", None)
        return jsonify({"ok": False, "error": "Vui lòng đăng nhập mật khẩu trước."}), 401
    data = safe_json_dict(request)
    code = safe_str(data.get("code"), max_len=32).strip()
    recovery = safe_str(data.get("recovery_secret"), max_len=128).strip()
    payload, status = verify_admin_otp_or_backup(code=code, admin_id="admin", purpose="login", recovery_secret=recovery)
    if payload.get("ok"):
        from routes.admin import _establish_admin_session, issue_admin_auth_token

        session.pop("admin_2fa_pending", None)
        tg_id = session.pop("admin_2fa_tg_id", None)
        expires_at = _establish_admin_session(tg_id=tg_id, two_factor_passed=True)
        token = issue_admin_auth_token(tg_id=tg_id, two_factor_passed=True, session_id=session.get("admin_sid"))
        log_admin_action(action="login", entity="admin_session", entity_id="admin", after={"2fa": payload.get("method")})
        return _private_2fa_response({
            "ok": True,
            "success": True,
            "admin_token": token,
            "expires_at": expires_at,
            "method": payload.get("method"),
            "msg": "Xác thực 2FA thành công!",
        }, 200)
    return _private_2fa_response(payload, status)


# ---------------------------------------------------------------------------
# #147 & #150 — Admin Flagged Order Review Queue
# ---------------------------------------------------------------------------
@security_suite_bp.route("/api/admin/order-queue/flagged", methods=["GET"])
@admin_required
def api_admin_flagged_orders():
    ensure_growth_security_tables()
    db = models.SessionLocal()
    try:
        rows = (
            db.query(OrderSecurityMeta)
            .filter(OrderSecurityMeta.review_status == "pending_review")
            .order_by(OrderSecurityMeta.created_at.desc())
            .limit(200)
            .all()
        )
        return jsonify({
            "ok": True,
            "items": [
                {
                    "order_id": r.order_id,
                    "risk_score": r.risk_score,
                    "review_reason": r.review_reason,
                    "review_status": r.review_status,
                    "source_tag": r.source_tag,
                    "created_at": r.created_at.isoformat() if r.created_at else "",
                }
                for r in rows
            ],
        })
    finally:
        db.close()


@security_suite_bp.route("/api/admin/order-queue/<string:order_id>/decision", methods=["POST"])
@admin_required
def api_admin_flagged_order_decision(order_id: str):
    ensure_growth_security_tables()
    data = safe_json_dict(request)
    decision = safe_str(data.get("decision"), max_len=24).strip().lower()
    if decision not in ("approve", "cancel"):
        return jsonify({"ok": False, "error": "Quyết định phải là approve hoặc cancel."}), 400
    db = models.SessionLocal()
    try:
        meta = db.query(OrderSecurityMeta).filter(OrderSecurityMeta.order_id == order_id).first()
        order = db.query(models.Order).filter(models.Order.order_id == order_id).first()
        if meta is None and order is None:
            return jsonify({"ok": False, "error": "Không tìm thấy đơn hàng."}), 404
        before = {"order_status": order.status if order else None, "review_status": meta.review_status if meta else None}
        if meta is not None:
            meta.review_status = "approved" if decision == "approve" else "cancelled"
        if order is not None:
            order.status = "PENDING" if decision == "approve" else "CANCELLED"
        db.commit()
        after = {"order_status": order.status if order else None, "review_status": meta.review_status if meta else None}
        log_admin_action(action="approve" if decision == "approve" else "update", entity="order", entity_id=order_id, before=before, after=after)
        return jsonify({"ok": True, "order_id": order_id, **after})
    finally:
        db.close()


# ---------------------------------------------------------------------------
# #148 — Signed Invoices, Printable A4 /don/<id>/in & /verify
# ---------------------------------------------------------------------------
_VERIFY_RATE_LIMITED = {
    "ok": False, "valid": False, "status": "rate_limited",
    "message": "Bạn kiểm tra quá nhanh, vui lòng thử lại sau 1 phút.",
}


@security_suite_bp.route("/verify", methods=["GET"])
def public_verify_invoice_page():
    code = safe_str(request.args.get("code"), max_len=64).strip()
    if code and not _consume_lookup_rate_limit(get_client_ip()):
        result = dict(_VERIFY_RATE_LIMITED)
        return render_template("verify_invoice.html", code=code, result=result), 429
    result = verify_invoice_by_code(code) if code else None
    return render_template("verify_invoice.html", code=code, result=result)


@security_suite_bp.route("/api/verify", methods=["GET"])
def api_verify_invoice():
    code = safe_str(request.args.get("code"), max_len=64).strip()
    if code and not _consume_lookup_rate_limit(get_client_ip()):
        return jsonify(_VERIFY_RATE_LIMITED), 429
    res = verify_invoice_by_code(code)
    return jsonify(res), (200 if res.get("ok") else 404 if res.get("status") == "not_found" else 400)


@security_suite_bp.route("/don/<string:order_id>/in", methods=["GET"])
def printable_signed_invoice(order_id: str):
    ensure_growth_security_tables()
    db = models.SessionLocal()
    try:
        order = db.query(models.Order).filter(models.Order.order_id == order_id).first()
        # Same 404 for a stranger as for an unknown code, so the page cannot confirm that an order exists.
        if order is None or not order_status_caller_is_owner(order):
            abort(404)
        if not models._is_order_paid_status(order.status, order.paid_at):
            return Response("Hoá đơn chỉ có sau khi đơn đã thanh toán.", status=409, mimetype="text/plain")
        sig_info = issue_invoice_signature(order.order_id)
        if sig_info is None:
            abort(404)
        order_data = {
            "order_id": order.order_id,
            "package_name": order.package_name or order.service_type,
            "service_type": order.service_type,
            "amount": int(order.amount or 0),
            "amount_formatted": order.amount_formatted or f"{int(order.amount or 0):,}đ",
            "status": order.status,
            "created_at": order.created_at.strftime("%d/%m/%Y %H:%M") if order.created_at else "",
        }
    finally:
        db.close()
    verify_url = f"{_base_url()}/verify?code={sig_info['public_code']}"
    return render_template(
        "invoice_print.html",
        order=order_data,
        sig=sig_info,
        verify_url=verify_url,
        qr_url=f"/api/invoice/{sig_info['public_code']}/qr.png",
    )


@security_suite_bp.route("/api/invoice/<string:public_code>/qr.png", methods=["GET"])
def api_invoice_qr_png(public_code: str):
    import io

    url = f"{_base_url()}/verify?code={safe_str(public_code, max_len=40).strip().upper()}"
    qr = make_qr_image(url, box_size=8, border=2)
    buf = io.BytesIO()
    qr.save(buf, format="PNG")
    return Response(buf.getvalue(), status=200, mimetype="image/png")


# ---------------------------------------------------------------------------
# #149 — Order Confirmation Gate (No-Login Token + Cron + Admin Unconfirmed Tab)
# ---------------------------------------------------------------------------
@security_suite_bp.route("/xac-nhan-don/<string:token>", methods=["GET", "POST"])
def public_confirm_order_page(token: str):
    payload, status = confirm_order_by_token(token)
    if request.args.get("format") == "json" or request.method == "POST":
        return jsonify(payload), status
    return render_template("confirm_order.html", result=payload), status


@security_suite_bp.route("/api/cron/order-confirmations", methods=["GET", "POST"])
def api_cron_order_confirmations():
    if not is_authorized_cron_request():
        return jsonify({"ok": False, "error": "Unauthorized"}), 401
    res = process_order_confirmations_cron()
    return jsonify({"ok": True, **res})


@security_suite_bp.route("/api/admin/orders/unconfirmed", methods=["GET"])
@admin_required
def api_admin_unconfirmed_orders():
    ensure_growth_security_tables()
    db = models.SessionLocal()
    try:
        rows = (
            db.query(OrderConfirmation)
            .filter(OrderConfirmation.confirmed_at.is_(None), OrderConfirmation.cancelled_at.is_(None))
            .order_by(OrderConfirmation.created_at.desc())
            .limit(200)
            .all()
        )
        return jsonify({
            "ok": True,
            "items": [
                {
                    "order_id": r.order_id,
                    "expires_at": r.expires_at.isoformat() if r.expires_at else "",
                    "reminded_at": r.reminded_at.isoformat() if r.reminded_at else None,
                    "created_at": r.created_at.isoformat() if r.created_at else "",
                }
                for r in rows
            ],
        })
    finally:
        db.close()


# ---------------------------------------------------------------------------
# #145 + #151 Cleanup Cron
# ---------------------------------------------------------------------------
@security_suite_bp.route("/api/cron/security-cleanup", methods=["GET", "POST"])
def api_cron_security_cleanup():
    if not is_authorized_cron_request():
        return jsonify({"ok": False, "error": "Unauthorized"}), 401
    cleaned_logins = cleanup_old_login_logs(90)
    cleaned_limits = cleanup_expired_attempt_limits()
    return jsonify({"ok": True, "cleaned_login_logs": cleaned_logins, "cleaned_attempt_limits": cleaned_limits})


# ---------------------------------------------------------------------------
# #152 — Admin Auto-Backup & 1-Click Export
# ---------------------------------------------------------------------------
@security_suite_bp.route("/admin/backup", methods=["GET"])
@admin_required
def admin_backup_page():
    ensure_growth_security_tables()
    db = models.SessionLocal()
    try:
        rows = db.query(BackupRecord).order_by(BackupRecord.created_at.desc(), BackupRecord.id.desc()).limit(50).all()
        items = [
            {
                "id": r.id,
                "filename": r.filename,
                "tier": r.tier,
                "size_bytes": r.size_bytes,
                "status": r.status,
                "created_at": r.created_at.isoformat() if r.created_at else "",
            }
            for r in rows
        ]
    finally:
        db.close()
    return render_template("admin/backup.html", backups=items)


@security_suite_bp.route("/api/admin/backup", methods=["GET", "POST"])
@admin_required
def api_admin_backup():
    ensure_growth_security_tables()
    if request.method == "GET":
        db = models.SessionLocal()
        try:
            rows = db.query(BackupRecord).order_by(BackupRecord.created_at.desc(), BackupRecord.id.desc()).limit(50).all()
            return jsonify({
                "ok": True,
                "backups": [
                    {
                        "id": r.id,
                        "filename": r.filename,
                        "tier": r.tier,
                        "size_bytes": r.size_bytes,
                        "status": r.status,
                        "created_at": r.created_at.isoformat() if r.created_at else "",
                    }
                    for r in rows
                ],
            })
        finally:
            db.close()

    data = safe_json_dict(request)
    tier = safe_str(data.get("tier") or "manual", max_len=16).strip().lower()
    res = create_database_backup(tier=tier)
    log_admin_action(action="backup", entity="database", entity_id=str(res.get("filename") or ""), after=res)
    return jsonify(res), (201 if res.get("ok") else 500)


@security_suite_bp.route("/api/admin/backup/<int:backup_id>/download", methods=["GET"])
@admin_required
def api_admin_backup_download(backup_id: int):
    ensure_growth_security_tables()
    db = models.SessionLocal()
    try:
        rec = db.query(BackupRecord).filter(BackupRecord.id == backup_id).first()
        if rec is None:
            abort(404)
        raw = read_backup_file(db, rec)
        fname = rec.filename
    finally:
        db.close()
    if raw is None:
        return jsonify({"ok": False, "error": "Bản sao lưu đã hết hạn, mất dữ liệu hoặc không đạt kiểm tra toàn vẹn."}), 404
    log_admin_action(action="export", entity="backup", entity_id=str(backup_id), after={"filename": fname})
    resp = send_file(io.BytesIO(raw), as_attachment=True, download_name=fname, mimetype="application/gzip")
    resp.headers["Cache-Control"] = "private, no-store"
    resp.headers["X-Content-Type-Options"] = "nosniff"
    return resp


@security_suite_bp.route("/api/admin/export/<string:entity>", methods=["GET"])
@admin_required
def api_admin_export_entity(entity: str):
    fmt = safe_str(request.args.get("format") or "csv", max_len=10).strip().lower()
    if fmt not in ("csv", "json"):
        fmt = "csv"
    try:
        raw, mime, fname, row_count = export_admin_entity_data(entity, fmt=fmt, limit=50000)
    except ValueError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400
    log_admin_action(action="export", entity=entity, entity_id=fmt, after={"rows": row_count, "filename": fname})
    resp = Response(raw, status=200, mimetype=mime)
    resp.headers["Content-Disposition"] = f'attachment; filename="{fname}"'
    return resp


# ---------------------------------------------------------------------------
# #153 — Append-Only Admin Audit Logs Viewer (strict admin only, zero delete/update)
# ---------------------------------------------------------------------------
@security_suite_bp.route("/admin/audit", methods=["GET"])
@admin_required
def admin_audit_page():
    ensure_growth_security_tables()
    db = models.SessionLocal()
    try:
        rows = db.query(AdminAuditLog).order_by(AdminAuditLog.created_at.desc(), AdminAuditLog.id.desc()).limit(100).all()
        items = []
        for r in rows:
            b = json.loads(r.before_json) if r.before_json else None
            a = json.loads(r.after_json) if r.after_json else None
            items.append({
                "id": r.id,
                "admin_id": r.admin_id,
                "admin_name": r.admin_name,
                "action": r.action,
                "entity": r.entity,
                "entity_id": r.entity_id,
                "diff": compute_audit_diff(b, a),
                "before": b,
                "after": a,
                "ip": r.ip,
                "created_at": r.created_at.isoformat() if r.created_at else "",
            })
    finally:
        db.close()
    return render_template("admin/audit_logs.html", logs=items)


@security_suite_bp.route("/api/admin/audit", methods=["GET"])
def api_admin_audit_list():
    if not is_admin_authenticated():
        return jsonify({"ok": False, "error": "Không có quyền truy cập."}), 403
    ensure_growth_security_tables()
    admin_f = safe_str(request.args.get("admin_id"), max_len=64).strip()
    action_f = safe_str(request.args.get("action"), max_len=32).strip().lower()
    entity_f = safe_str(request.args.get("entity"), max_len=64).strip().lower()
    date_from = safe_str(request.args.get("from"), max_len=10).strip()
    date_to = safe_str(request.args.get("to"), max_len=10).strip()
    page = max(1, safe_int(request.args.get("page"), default=1))
    per_page = max(1, min(100, safe_int(request.args.get("per_page"), default=25)))

    db = models.SessionLocal()
    try:
        q = db.query(AdminAuditLog)
        if admin_f:
            q = q.filter(AdminAuditLog.admin_id == admin_f)
        if action_f:
            q = q.filter(AdminAuditLog.action == action_f)
        if entity_f:
            q = q.filter(AdminAuditLog.entity == entity_f)
        all_rows = q.order_by(AdminAuditLog.created_at.desc(), AdminAuditLog.id.desc()).all()
        filtered = []
        for r in all_rows:
            dstr = r.created_at.strftime("%Y-%m-%d") if r.created_at else ""
            if date_from and dstr < date_from:
                continue
            if date_to and dstr > date_to:
                continue
            filtered.append(r)

        total = len(filtered)
        start = (page - 1) * per_page
        page_rows = filtered[start : start + per_page]
        items = []
        for r in page_rows:
            b = json.loads(r.before_json) if r.before_json else None
            a = json.loads(r.after_json) if r.after_json else None
            items.append({
                "id": r.id,
                "admin_id": r.admin_id,
                "admin_name": r.admin_name,
                "action": r.action,
                "entity": r.entity,
                "entity_id": r.entity_id,
                "before": b,
                "after": a,
                "diff": compute_audit_diff(b, a),
                "ip": r.ip,
                "created_at": r.created_at.isoformat() if r.created_at else "",
            })
        return jsonify({"ok": True, "total": total, "page": page, "per_page": per_page, "logs": items})
    finally:
        db.close()
