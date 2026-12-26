"""Routes for #139 Leads Popup, #140 Onboarding Drip, #141 Bestsellers, #142 Stock Slots, #144 Review Rewards."""

from __future__ import annotations

import hmac
from datetime import datetime, timezone

from flask import Blueprint, Response, jsonify, render_template, request

import models
from models_growth_security import (
    MarketingLead,
    ServiceOrderReview,
    ServiceStock,
    ensure_growth_security_tables,
)
from routes.admin import admin_required
from routes.orders import is_authorized_cron_request, order_status_caller_identity, order_status_caller_is_owner
from services.auth_session import get_current_user
from services.marketing_growth import (
    apply_reward_coupon,
    create_marketing_lead,
    default_next_midnight_vn,
    enqueue_onboarding_for_user,
    export_leads_csv,
    get_approved_service_reviews,
    get_monthly_bestsellers,
    get_onboarding_stats,
    get_service_stock_status,
    onboarding_opt_out_token,
    opt_out_onboarding,
    process_onboarding_queue,
    serialize_lead,
    submit_verified_order_review,
)
from validation import safe_int, safe_json_dict, safe_str

marketing_growth_bp = Blueprint("marketing_growth_bp", __name__)


def _client_ip() -> str:
    xff = str(request.headers.get("X-Forwarded-For") or "").strip()
    if xff:
        return xff.split(",")[0].strip()[:64]
    return str(request.remote_addr or "127.0.0.1")[:64]


def _resolve_user_id() -> str:
    try:
        u = get_current_user(request)
        if isinstance(u, dict) and u.get("id"):
            return str(u["id"])
    except Exception:
        pass
    return ""


# ---------------------------------------------------------------------------
# #139 — Marketing Leads API & Admin
# ---------------------------------------------------------------------------
@marketing_growth_bp.route("/api/leads", methods=["POST"])
def api_submit_lead():
    data = safe_json_dict(request)
    payload, status = create_marketing_lead(
        contact_type=safe_str(data.get("contact_type"), max_len=16),
        contact=safe_str(data.get("contact"), max_len=200),
        name=safe_str(data.get("name"), max_len=120),
        source_page=safe_str(data.get("source_page") or request.referrer or "/", max_len=240),
        utm=safe_str(data.get("utm"), max_len=240),
        honeypot=safe_str(data.get("website") or data.get("hp_field"), max_len=120),
        client_ip=_client_ip(),
    )
    return jsonify(payload), status


@marketing_growth_bp.route("/admin/leads", methods=["GET"])
@admin_required
def admin_leads_page():
    ensure_growth_security_tables()
    ctype = safe_str(request.args.get("contact_type"), max_len=16).strip().lower()
    source = safe_str(request.args.get("source"), max_len=120).strip()
    status_f = safe_str(request.args.get("status"), max_len=24).strip().lower()
    db = models.SessionLocal()
    try:
        q = db.query(MarketingLead)
        if ctype in ("zalo", "telegram", "email"):
            q = q.filter(MarketingLead.contact_type == ctype)
        if source:
            q = q.filter(MarketingLead.source_page.contains(source))
        if status_f in ("new", "contacted", "closed"):
            q = q.filter(MarketingLead.status == status_f)
        rows = [serialize_lead(r) for r in q.order_by(MarketingLead.created_at.desc(), MarketingLead.id.desc()).limit(300).all()]
    finally:
        db.close()
    return render_template("admin/leads.html", leads=rows, ctype=ctype, source=source, status_f=status_f)


@marketing_growth_bp.route("/api/admin/leads", methods=["GET"])
@admin_required
def api_admin_leads_list():
    ensure_growth_security_tables()
    ctype = safe_str(request.args.get("contact_type"), max_len=16).strip().lower()
    source = safe_str(request.args.get("source"), max_len=120).strip()
    date_from = safe_str(request.args.get("from"), max_len=10).strip()
    date_to = safe_str(request.args.get("to"), max_len=10).strip()
    db = models.SessionLocal()
    try:
        q = db.query(MarketingLead)
        if ctype in ("zalo", "telegram", "email"):
            q = q.filter(MarketingLead.contact_type == ctype)
        if source:
            q = q.filter(MarketingLead.source_page.contains(source))
        rows = [serialize_lead(r) for r in q.order_by(MarketingLead.created_at.desc(), MarketingLead.id.desc()).limit(500).all()]
        if date_from:
            rows = [r for r in rows if r["created_at"][:10] >= date_from]
        if date_to:
            rows = [r for r in rows if r["created_at"][:10] <= date_to]
        if request.args.get("format") == "csv":
            resp = Response(export_leads_csv(rows), status=200, mimetype="text/csv; charset=utf-8")
            resp.headers["Content-Disposition"] = 'attachment; filename="dthub-leads.csv"'
            return resp
        return jsonify({"ok": True, "leads": rows})
    finally:
        db.close()


@marketing_growth_bp.route("/api/admin/leads/<int:lead_id>", methods=["PATCH", "PUT"])
@admin_required
def api_admin_lead_update(lead_id: int):
    ensure_growth_security_tables()
    data = safe_json_dict(request)
    db = models.SessionLocal()
    try:
        row = db.query(MarketingLead).filter(MarketingLead.id == lead_id).first()
        if row is None:
            return jsonify({"ok": False, "error": "Không tìm thấy liên hệ."}), 404
        if data.get("status") in ("new", "contacted", "closed"):
            row.status = str(data["status"])
        if "note" in data:
            row.note = safe_str(data.get("note"), max_len=500)
        db.commit()
        return jsonify({"ok": True, "lead": serialize_lead(row)})
    finally:
        db.close()


# ---------------------------------------------------------------------------
# #140 — Onboarding Welcome Drip Queue
# ---------------------------------------------------------------------------
@marketing_growth_bp.route("/api/cron/onboarding", methods=["GET", "POST"])
def api_cron_onboarding():
    if not is_authorized_cron_request():
        return jsonify({"ok": False, "error": "Unauthorized"}), 401
    result = process_onboarding_queue()
    return jsonify({"ok": True, **result})


@marketing_growth_bp.route("/api/onboarding/opt-out", methods=["POST"])
def api_onboarding_opt_out():
    data = safe_json_dict(request)
    recipient = safe_str(data.get("recipient_key"), max_len=120).strip()
    signed_in = _resolve_user_id()
    if not recipient:
        recipient = signed_in
    if not recipient:
        return jsonify({"ok": False, "error": "Thiếu thông tin người nhận."}), 400
    # Only the account itself, or the holder of the signed link sent to it, may stop its messages.
    token = safe_str(data.get("token"), max_len=128).strip()
    signed_link_ok = bool(token) and hmac.compare_digest(
        token.encode("utf-8"), onboarding_opt_out_token(recipient).encode("utf-8")
    )
    if recipient != signed_in and not signed_link_ok:
        return jsonify({"ok": False, "error": "Liên kết dừng nhận tin không hợp lệ. Vui lòng đăng nhập rồi thử lại."}), 403
    skipped = opt_out_onboarding(recipient)
    return jsonify({"ok": True, "skipped": skipped, "msg": "Bạn đã dừng nhận tin chào mừng tự động."})


@marketing_growth_bp.route("/api/admin/onboarding/stats", methods=["GET"])
@admin_required
def api_admin_onboarding_stats():
    return jsonify({"ok": True, **get_onboarding_stats()})


@marketing_growth_bp.route("/api/admin/onboarding/enqueue", methods=["POST"])
@admin_required
def api_admin_onboarding_enqueue():
    data = safe_json_dict(request)
    ids = enqueue_onboarding_for_user(
        user_id=safe_str(data.get("user_id"), max_len=80).strip() or None,
        chat_id=safe_str(data.get("chat_id"), max_len=64).strip() or None,
    )
    return jsonify({"ok": True, "queued_ids": ids}), 201


# ---------------------------------------------------------------------------
# #141 — Monthly Bestsellers Leaderboard
# ---------------------------------------------------------------------------
@marketing_growth_bp.route("/bang-xep-hang", methods=["GET"])
def public_bestsellers_page():
    tab = safe_str(request.args.get("tab"), max_len=16).strip().lower()
    if tab not in ("current", "previous"):
        tab = "current"
    current_data = get_monthly_bestsellers(month_offset=0)
    prev_data = get_monthly_bestsellers(month_offset=-1)
    return render_template(
        "bestsellers.html",
        active_tab=tab,
        current_data=current_data,
        prev_data=prev_data,
    )


@marketing_growth_bp.route("/api/public/bestsellers", methods=["GET"])
def api_public_bestsellers():
    offset = -1 if str(request.args.get("month") or "").strip().lower() == "previous" else 0
    return jsonify({"ok": True, **get_monthly_bestsellers(month_offset=offset)})


# ---------------------------------------------------------------------------
# #142 — Service Stock Slots + Countdown
# ---------------------------------------------------------------------------
@marketing_growth_bp.route("/api/public/service-stock/<string:slug>", methods=["GET"])
def api_public_service_stock(slug: str):
    data = get_service_stock_status(slug)
    return jsonify({"ok": True, "configured": data is not None, "stock": data})


@marketing_growth_bp.route("/api/admin/service-stock", methods=["GET", "POST"])
@admin_required
def api_admin_service_stock():
    ensure_growth_security_tables()
    if request.method == "GET":
        db = models.SessionLocal()
        try:
            rows = db.query(ServiceStock).order_by(ServiceStock.slug.asc()).all()
            return jsonify({
                "ok": True,
                "items": [get_service_stock_status(r.slug) or {"slug": r.slug, "total_slots": r.total_slots} for r in rows],
            })
        finally:
            db.close()

    data = safe_json_dict(request)
    slug = safe_str(data.get("slug"), max_len=120).strip().lower()
    if not slug:
        return jsonify({"ok": False, "error": "Thiếu slug dịch vụ."}), 400
    total_slots = max(0, safe_int(data.get("total_slots"), default=0))
    sold_slots = max(0, safe_int(data.get("sold_slots"), default=0))
    auto_from_orders = bool(data.get("auto_from_orders", True))
    reset_raw = safe_str(data.get("reset_at"), max_len=40).strip()
    reset_dt = default_next_midnight_vn()
    if reset_raw:
        try:
            reset_dt = datetime.fromisoformat(reset_raw.replace("Z", "+00:00"))
        except Exception:
            pass

    db = models.SessionLocal()
    try:
        row = db.query(ServiceStock).filter(ServiceStock.slug == slug).first()
        if row is None:
            row = ServiceStock(
                slug=slug,
                total_slots=total_slots,
                sold_slots=sold_slots,
                reset_at=reset_dt,
                auto_from_orders=auto_from_orders,
                updated_at=datetime.now(timezone.utc),
            )
            db.add(row)
        else:
            row.total_slots = total_slots
            row.sold_slots = sold_slots
            row.reset_at = reset_dt
            row.auto_from_orders = auto_from_orders
            row.updated_at = datetime.now(timezone.utc)
        db.commit()
        return jsonify({"ok": True, "stock": get_service_stock_status(slug)})
    except Exception:
        db.rollback()
        return jsonify({"ok": False, "error": "Không thể cập nhật số suất."}), 500
    finally:
        db.close()


# ---------------------------------------------------------------------------
# #144 — Verified Order Reviews + Reward Coupons
# ---------------------------------------------------------------------------
@marketing_growth_bp.route("/api/reviews/reward-submit", methods=["POST"])
def api_submit_reward_review():
    data = safe_json_dict(request)
    # The account comes from the login session only; a `user_id` in the body proves nothing.
    uid = _resolve_user_id()
    order_status_caller_identity()
    payload, status = submit_verified_order_review(
        order_id=safe_str(data.get("order_id"), max_len=64),
        user_id=uid,
        owns_order=order_status_caller_is_owner,
        rating=safe_int(data.get("rating"), default=0),
        content=safe_str(data.get("content"), max_len=600),
    )
    return jsonify(payload), status


@marketing_growth_bp.route("/api/coupons/apply", methods=["POST"])
def api_apply_reward_coupon():
    data = safe_json_dict(request)
    payload, status = apply_reward_coupon(
        code=safe_str(data.get("code"), max_len=40),
        order_amount=safe_int(data.get("order_amount"), default=0),
        consume=bool(data.get("consume", False)),
    )
    return jsonify(payload), status


@marketing_growth_bp.route("/api/public/service-reviews/<string:slug>", methods=["GET"])
def api_public_service_reviews(slug: str):
    return jsonify({"ok": True, **get_approved_service_reviews(slug)})


@marketing_growth_bp.route("/api/admin/service-reviews", methods=["GET"])
@admin_required
def api_admin_service_reviews_list():
    ensure_growth_security_tables()
    status_f = safe_str(request.args.get("status"), max_len=24).strip().lower()
    db = models.SessionLocal()
    try:
        q = db.query(ServiceOrderReview)
        if status_f in ("pending", "approved", "hidden"):
            q = q.filter(ServiceOrderReview.status == status_f)
        rows = q.order_by(ServiceOrderReview.created_at.desc(), ServiceOrderReview.id.desc()).limit(200).all()
        return jsonify({
            "ok": True,
            "reviews": [
                {
                    "id": r.id,
                    "order_id": r.order_id,
                    "user_id": r.user_id,
                    "service_slug": r.service_slug,
                    "rating": r.rating,
                    "content": r.content,
                    "status": r.status,
                    "coupon_code": r.coupon_code,
                    "created_at": r.created_at.isoformat() if r.created_at else "",
                }
                for r in rows
            ],
        })
    finally:
        db.close()


@marketing_growth_bp.route("/api/admin/service-reviews/<int:review_id>", methods=["PATCH", "DELETE"])
@admin_required
def api_admin_service_review_moderate(review_id: int):
    ensure_growth_security_tables()
    db = models.SessionLocal()
    try:
        row = db.query(ServiceOrderReview).filter(ServiceOrderReview.id == review_id).first()
        if row is None:
            return jsonify({"ok": False, "error": "Không tìm thấy đánh giá."}), 404
        before = {"status": row.status, "rating": row.rating}
        if request.method == "DELETE":
            db.delete(row)
            db.commit()
            try:
                from services.security_ops import log_admin_action
                log_admin_action(action="delete", entity="service_review", entity_id=str(review_id), before=before, after=None)
            except Exception:
                pass
            return jsonify({"ok": True, "deleted_id": review_id})

        data = safe_json_dict(request)
        new_status = safe_str(data.get("status"), max_len=24).strip().lower()
        if new_status not in ("approved", "hidden", "pending"):
            return jsonify({"ok": False, "error": "Trạng thái duyệt không hợp lệ."}), 400
        row.status = new_status
        db.commit()
        try:
            from services.security_ops import log_admin_action
            log_admin_action(action="approve" if new_status == "approved" else "update", entity="service_review", entity_id=str(review_id), before=before, after={"status": new_status})
        except Exception:
            pass
        return jsonify({"ok": True, "id": row.id, "status": row.status})
    finally:
        db.close()
