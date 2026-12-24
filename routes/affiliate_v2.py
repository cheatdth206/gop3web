"""Routes for #135 Two-Tier Affiliate & #136 CTV Codes (Public dashboards + Admin CRUD/CSV)."""

from __future__ import annotations

import io
import re
from datetime import datetime, timezone

from flask import Blueprint, Response, jsonify, render_template, request, make_response

import models
from models_growth_security import (
    CommissionRecord,
    CommissionRule,
    CtvCode,
    ensure_growth_security_tables,
)
from routes.admin import admin_required
from services.affiliate_v2 import (
    _serialize_commission,
    bind_referral_parent,
    export_commissions_csv,
    export_ctv_csv,
    get_active_commission_rule,
    get_affiliate_dashboard_data,
    get_ctv_stats_summary,
)
from services.auth_session import get_current_user
from services.catalog_registry import DEFAULT_PUBLIC_BASE_URL
from services.data_crypto import hmac_lookup_hash
from services.share_card import generate_short_code, make_qr_image
from validation import resolve_trusted_public_base_url, safe_float, safe_int, safe_json_dict, safe_str

affiliate_v2_bp = Blueprint("affiliate_v2_bp", __name__)


def _base_url() -> str:
    return (resolve_trusted_public_base_url() or DEFAULT_PUBLIC_BASE_URL).rstrip("/")


def _client_ip() -> str:
    from routes.orders import get_client_ip
    return models.normalize_giftcode_ip(get_client_ip())


def _resolve_user_id() -> str | None:
    try:
        u = get_current_user(request)
        if isinstance(u, dict) and u.get("id"):
            return str(u["id"])
    except Exception:
        pass
    return None


# ---------------------------------------------------------------------------
# Public Affiliate & CTV Dashboards (#135, #136)
# ---------------------------------------------------------------------------
@affiliate_v2_bp.route("/affiliate", methods=["GET"])
def public_affiliate_dashboard():
    uid = _resolve_user_id()
    data = get_affiliate_dashboard_data(uid) if uid else None
    resp = make_response(render_template(
        "affiliate_dashboard.html",
        logged_in=bool(uid),
        aff=data,
        site_base_url=_base_url(),
    ))
    resp.headers["Cache-Control"] = "private, no-store"
    return resp


@affiliate_v2_bp.route("/api/affiliate/summary", methods=["GET"])
def api_affiliate_summary():
    uid = _resolve_user_id()
    if not uid:
        return jsonify({"ok": False, "error": "Vui lòng đăng nhập để xem hoa hồng."}), 401
    resp = jsonify({"ok": True, **get_affiliate_dashboard_data(uid)})
    resp.headers["Cache-Control"] = "private, no-store"
    return resp


@affiliate_v2_bp.route("/api/affiliate/bind", methods=["POST"])
def api_affiliate_bind():
    data = safe_json_dict(request)
    uid = _resolve_user_id()
    if not uid:
        return jsonify({"ok": False, "error": "Vui lòng đăng nhập để gắn mã giới thiệu."}), 401
    parent_code = safe_str(data.get("ref_code") or data.get("parent_user_id"), max_len=80).strip()
    phone = safe_str(data.get("phone"), max_len=32).strip()
    payload, status = bind_referral_parent(uid, parent_code, phone=phone, client_ip=_client_ip())
    return jsonify(payload), status


@affiliate_v2_bp.route("/affiliate/ma-cua-toi", methods=["GET"])
def public_ctv_my_code():
    uid = _resolve_user_id()
    code_param = safe_str(request.args.get("code"), max_len=16).strip().upper()
    date_from = safe_str(request.args.get("from"), max_len=10).strip()
    date_to = safe_str(request.args.get("to"), max_len=10).strip()
    stats = (
        get_ctv_stats_summary(
            code=code_param or None,
            owner_user_id=uid,
            date_from=date_from,
            date_to=date_to,
        )
        if uid
        else {"codes": [], "daily_series": []}
    )
    resp = make_response(render_template(
        "affiliate_my_code.html",
        logged_in=bool(uid),
        codes=stats["codes"],
        daily_series=stats["daily_series"],
        date_from=date_from,
        date_to=date_to,
        site_base_url=_base_url(),
    ))
    resp.headers["Cache-Control"] = "private, no-store"
    return resp


@affiliate_v2_bp.route("/api/ctv/<string:code>/qr.png", methods=["GET"])
def api_ctv_qr_png(code: str):
    clean = str(code or "").strip().upper()
    ensure_growth_security_tables()
    db = models.SessionLocal()
    try:
        ctv = db.query(CtvCode).filter(CtvCode.code == clean).first()
        if ctv is None:
            return jsonify({"ok": False, "error": "Mã CTV không tồn tại."}), 404
    finally:
        db.close()
    qr = make_qr_image(f"{_base_url()}/r/{clean}", box_size=8, border=2)
    buf = io.BytesIO()
    qr.save(buf, format="PNG")
    return Response(buf.getvalue(), status=200, mimetype="image/png")


# ---------------------------------------------------------------------------
# Admin Affiliate Rules & Payouts (#135)
# ---------------------------------------------------------------------------
@affiliate_v2_bp.route("/admin/affiliate", methods=["GET"])
@admin_required
def admin_affiliate_page():
    ensure_growth_security_tables()
    db = models.SessionLocal()
    try:
        rule = get_active_commission_rule(db)
        rows = [
            _serialize_commission(r)
            for r in db.query(CommissionRecord).order_by(CommissionRecord.created_at.desc(), CommissionRecord.id.desc()).limit(200).all()
        ]
    finally:
        db.close()
    return render_template("admin/affiliate.html", rule=rule, commissions=rows)


@affiliate_v2_bp.route("/api/admin/affiliate/rules", methods=["GET", "POST"])
@admin_required
def api_admin_affiliate_rules():
    ensure_growth_security_tables()
    if request.method == "GET":
        return jsonify({"ok": True, "rule": get_active_commission_rule()})

    data = safe_json_dict(request)
    l1 = max(0.0, min(50.0, safe_float(data.get("level1_pct"), default=10.0)))
    l2 = max(0.0, min(30.0, safe_float(data.get("level2_pct"), default=3.0)))
    cap = max(0, safe_int(data.get("max_per_order"), default=500000))
    note = safe_str(data.get("note"), max_len=240)
    eff_raw = safe_str(data.get("effective_from"), max_len=40)
    eff_dt = datetime.now(timezone.utc)
    if eff_raw:
        try:
            eff_dt = datetime.fromisoformat(eff_raw.replace("Z", "+00:00"))
        except Exception:
            pass

    db = models.SessionLocal()
    try:
        before = get_active_commission_rule(db)
        rule = CommissionRule(
            level1_pct=l1,
            level2_pct=l2,
            max_per_order=cap,
            effective_from=eff_dt,
            note=note,
            created_at=datetime.now(timezone.utc),
        )
        db.add(rule)
        db.commit()
        after = get_active_commission_rule(db)
        try:
            from services.security_ops import log_admin_action
            log_admin_action(action="update", entity="commission_rule", entity_id=str(rule.id), before=before, after=after)
        except Exception:
            pass
        return jsonify({"ok": True, "rule": after}), 201
    except Exception:
        db.rollback()
        return jsonify({"ok": False, "error": "Không thể lưu cấu hình hoa hồng."}), 500
    finally:
        db.close()


@affiliate_v2_bp.route("/api/admin/affiliate/commissions", methods=["GET"])
@admin_required
def api_admin_affiliate_commissions():
    ensure_growth_security_tables()
    status_filter = safe_str(request.args.get("status"), max_len=24).strip().lower()
    db = models.SessionLocal()
    try:
        q = db.query(CommissionRecord)
        if status_filter:
            q = q.filter(CommissionRecord.status == status_filter)
        rows = [_serialize_commission(r) for r in q.order_by(CommissionRecord.id.desc()).limit(500).all()]
        if request.args.get("format") == "csv":
            csv_bytes = export_commissions_csv(rows)
            resp = Response(csv_bytes, status=200, mimetype="text/csv; charset=utf-8")
            resp.headers["Content-Disposition"] = 'attachment; filename="dthub-commissions.csv"'
            return resp
        return jsonify({"ok": True, "commissions": rows})
    finally:
        db.close()


@affiliate_v2_bp.route("/api/admin/affiliate/commissions/<int:comm_id>/status", methods=["POST"])
@admin_required
def api_admin_affiliate_commission_status(comm_id: int):
    ensure_growth_security_tables()
    data = safe_json_dict(request)
    new_status = safe_str(data.get("status"), max_len=24).strip().lower()
    if new_status not in ("approved", "paid", "cancelled"):
        return jsonify({"ok": False, "error": "Trạng thái không hợp lệ."}), 400
    db = models.SessionLocal()
    try:
        rec = db.query(CommissionRecord).filter(CommissionRecord.id == comm_id).first()
        if rec is None:
            return jsonify({"ok": False, "error": "Không tìm thấy dòng hoa hồng."}), 404
        before = _serialize_commission(rec)
        rec.status = new_status
        if new_status == "paid":
            rec.paid_at = datetime.now(timezone.utc)
        db.commit()
        after = _serialize_commission(rec)
        try:
            from services.security_ops import log_admin_action
            log_admin_action(action="approve" if new_status != "cancelled" else "update", entity="commission", entity_id=str(comm_id), before=before, after=after)
        except Exception:
            pass
        return jsonify({"ok": True, "commission": after})
    except Exception:
        db.rollback()
        return jsonify({"ok": False, "error": "Không thể cập nhật trạng thái."}), 500
    finally:
        db.close()


# ---------------------------------------------------------------------------
# Admin CTV Codes Management (#136)
# ---------------------------------------------------------------------------
@affiliate_v2_bp.route("/admin/ctv", methods=["GET"])
@admin_required
def admin_ctv_page():
    date_from = safe_str(request.args.get("from"), max_len=10).strip()
    date_to = safe_str(request.args.get("to"), max_len=10).strip()
    stats = get_ctv_stats_summary(date_from=date_from, date_to=date_to)
    return render_template(
        "admin/ctv_codes.html",
        codes=stats["codes"],
        daily_series=stats["daily_series"],
        date_from=date_from,
        date_to=date_to,
        site_base_url=_base_url(),
    )


@affiliate_v2_bp.route("/api/admin/ctv", methods=["GET", "POST"])
@admin_required
def api_admin_ctv():
    ensure_growth_security_tables()
    if request.method == "GET":
        date_from = safe_str(request.args.get("from"), max_len=10).strip()
        date_to = safe_str(request.args.get("to"), max_len=10).strip()
        stats = get_ctv_stats_summary(date_from=date_from, date_to=date_to)
        if request.args.get("format") == "csv":
            resp = Response(export_ctv_csv(stats["codes"]), status=200, mimetype="text/csv; charset=utf-8")
            resp.headers["Content-Disposition"] = 'attachment; filename="dthub-ctv-codes.csv"'
            return resp
        return jsonify({"ok": True, **stats})

    data = safe_json_dict(request)
    owner_name = safe_str(data.get("owner_name"), max_len=120).strip()
    if not owner_name:
        return jsonify({"ok": False, "error": "Cần nhập tên cộng tác viên."}), 400
    owner_user_id = safe_str(data.get("owner_user_id"), max_len=80).strip() or None
    note = safe_str(data.get("note"), max_len=240).strip()
    raw_code = safe_str(data.get("code"), max_len=16).strip().upper()

    db = models.SessionLocal()
    try:
        if raw_code:
            if not re.fullmatch(r"[A-Z0-9]{6,8}", raw_code):
                return jsonify({"ok": False, "error": "Mã CTV phải dài 6–8 ký tự chữ và số."}), 400
            if db.query(CtvCode.id).filter(CtvCode.code == raw_code).first() is not None:
                return jsonify({"ok": False, "error": "Mã CTV đã tồn tại."}), 409
            code = raw_code
        else:
            code = generate_short_code(
                6,
                existing_checker=lambda c: db.query(CtvCode.id).filter(CtvCode.code == c).first() is not None,
            )

        owner_ip = safe_str(data.get("owner_ip"), max_len=64).strip()
        row = CtvCode(
            code=code,
            owner_name=owner_name,
            owner_user_id=owner_user_id,
            owner_ip_hash=hmac_lookup_hash(owner_ip, normalizer="raw") if owner_ip else "",
            note=note,
            active=True,
            clicks_count=0,
            created_at=datetime.now(timezone.utc),
        )
        db.add(row)
        db.commit()
        db.refresh(row)
        result = {
            "id": row.id,
            "code": row.code,
            "owner_name": row.owner_name,
            "owner_user_id": row.owner_user_id,
            "note": row.note,
            "active": bool(row.active),
            "link": f"{_base_url()}/r/{row.code}",
        }
        try:
            from services.security_ops import log_admin_action
            log_admin_action(action="create", entity="ctv_code", entity_id=str(row.id), before=None, after=result)
        except Exception:
            pass
        return jsonify({"ok": True, "ctv": result}), 201
    except Exception:
        db.rollback()
        return jsonify({"ok": False, "error": "Không thể tạo mã CTV."}), 500
    finally:
        db.close()


@affiliate_v2_bp.route("/api/admin/ctv/<int:ctv_id>/toggle", methods=["POST"])
@admin_required
def api_admin_ctv_toggle(ctv_id: int):
    ensure_growth_security_tables()
    db = models.SessionLocal()
    try:
        row = db.query(CtvCode).filter(CtvCode.id == ctv_id).first()
        if row is None:
            return jsonify({"ok": False, "error": "Không tìm thấy mã CTV."}), 404
        before = {"active": bool(row.active)}
        row.active = not bool(row.active)
        db.commit()
        try:
            from services.security_ops import log_admin_action
            log_admin_action(action="update", entity="ctv_code", entity_id=str(ctv_id), before=before, after={"active": bool(row.active)})
        except Exception:
            pass
        return jsonify({"ok": True, "id": row.id, "code": row.code, "active": bool(row.active)})
    finally:
        db.close()
