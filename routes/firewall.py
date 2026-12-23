# -*- coding: utf-8 -*-
"""
Admin Routes cho Tường Lửa Chống Spam (/admin/firewall, /api/admin/firewall/*)
và Trợ Lý Tối Ưu Giá Thông Minh (/api/admin/pricing-advisor).
"""

import math
import re
from flask import Blueprint, jsonify, make_response, request

from routes.admin import admin_required, _render_admin_subpage
from services.firewall_service import (
    add_firewall_rule,
    delete_firewall_rule,
    list_firewall_rules,
    toggle_firewall_rule,
)
from services.pricing_advisor import generate_pricing_advice
from validation import safe_json_dict, safe_str

firewall_bp = Blueprint("firewall", __name__)

_DURATION_HOURS_RE = re.compile(r"^(\d+(?:\.\d+)?)h$", re.IGNORECASE)
_DURATION_DAYS_RE = re.compile(r"^(\d+(?:\.\d+)?)d$", re.IGNORECASE)


def _no_store_json(payload: dict, status_code: int = 200):
    resp = make_response(jsonify(payload), status_code)
    resp.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    return resp


def _parse_duration_hours(data: dict) -> float | None:
    """
    Resolve duration_hours from either explicit `duration_hours` or `duration`
    ('24h' | '7d' | 'permanent' | '<N>h' | '<N>d').
    Returns None for permanent blocks, or positive float hours for timed blocks.
    """
    if "duration_hours" in data and data.get("duration_hours") is not None:
        raw_dh = str(data.get("duration_hours")).strip()
        if raw_dh != "":
            try:
                hrs = float(raw_dh)
            except (TypeError, ValueError) as exc:
                raise ValueError("Tham số duration_hours phải là số hợp lệ.") from exc
            if not math.isfinite(hrs):
                raise ValueError("Tham số duration_hours phải là số hữu hạn hợp lệ.")
            if hrs < 0:
                raise ValueError("Tham số duration_hours không được âm.")
            return None if hrs == 0 else min(hrs, 87600.0)

    raw_dur = str(data.get("duration") or "permanent").strip().lower()
    if raw_dur in ("", "permanent", "forever", "perm", "0", "none"):
        return None
    if raw_dur in ("24h", "24", "1d"):
        return 24.0
    m_h = _DURATION_HOURS_RE.match(raw_dur)
    if m_h:
        hrs = float(m_h.group(1))
        if not math.isfinite(hrs):
            raise ValueError("Thời hạn không hợp lệ.")
        return None if hrs <= 0 else min(hrs, 87600.0)
    m_d = _DURATION_DAYS_RE.match(raw_dur)
    if m_d:
        hrs = float(m_d.group(1)) * 24.0
        if not math.isfinite(hrs):
            raise ValueError("Thời hạn không hợp lệ.")
        return None if hrs <= 0 else min(hrs, 87600.0)
    raise ValueError("Thời hạn không hợp lệ (chấp nhận '24h', 'permanent' hoặc số giờ duration_hours).")


@firewall_bp.route("/admin/firewall", methods=["GET"])
def admin_firewall_page():
    return _render_admin_subpage("admin/firewall.html", "firewall")


@firewall_bp.route("/api/admin/firewall", methods=["GET"])
@admin_required
def api_admin_list_firewall():
    rule_type = safe_str(request.args.get("rule_type"), max_len=24)
    status = safe_str(request.args.get("status"), max_len=24) or "all"
    q = safe_str(request.args.get("q"), max_len=160)
    result = list_firewall_rules(rule_type=rule_type, status=status, q=q)
    # Legacy rules remain enforced by their original guard. Present them in the
    # same table with explicit source and their original authenticated removal route.
    import models
    db = models.SessionLocal()
    try:
        legacy = db.query(models.Blacklist).order_by(models.Blacklist.id.desc()).all()
        for row in legacy:
            rt = "target" if row.type == "uid" else str(row.type or "").lower()
            if rt not in ("ip", "phone", "target"):
                continue
            counts = result["counts"]
            counts["total"] += 1
            counts["active"] += 1
            counts["permanent"] += 1
            counts["by_type"][rt] = counts["by_type"].get(rt, 0) + 1
            if rule_type not in ("", "all", rt) or status not in ("", "all", "active"):
                continue
            if q.lower() not in f"{row.value} {row.reason or ''} {rt}".lower():
                continue
            result["rules"].append({
                "id": f"legacy:{row.id}", "rule_type": rt, "value": row.value,
                "reason": row.reason or "", "is_active": True, "is_expired": False,
                "is_permanent": True, "created_at": row.to_dict().get("created_at"),
                "source": "legacy_blacklist",
            })
    finally:
        db.close()
    return _no_store_json({
        "ok": True,
        "success": True,
        "rules": result["rules"],
        "counts": result["counts"],
    })


def _handle_add_firewall_rule():
    data = safe_json_dict(request)
    rule_type = safe_str(data.get("rule_type"), max_len=24).lower()
    value = safe_str(data.get("value"), max_len=255)
    reason = safe_str(data.get("reason"), max_len=500)

    try:
        duration_hours = _parse_duration_hours(data)
        rule_dict = add_firewall_rule(
            rule_type=rule_type,
            value=value,
            reason=reason,
            duration_hours=duration_hours,
        )
    except ValueError as exc:
        return _no_store_json(
            {"ok": False, "success": False, "error": str(exc), "msg": str(exc)},
            400,
        )

    dur_label = "vĩnh viễn" if rule_dict.get("is_permanent") else f"hết hạn lúc {rule_dict.get('expires_at')}"
    return _no_store_json({
        "ok": True,
        "success": True,
        "rule": rule_dict,
        "msg": f"Đã thêm quy tắc chặn {rule_dict['rule_type'].upper()} ({dur_label}).",
    })


@firewall_bp.route("/api/admin/firewall", methods=["POST"])
@admin_required
def api_admin_add_firewall():
    return _handle_add_firewall_rule()


@firewall_bp.route("/api/admin/firewall/quick-block", methods=["POST"])
@admin_required
def api_admin_quick_block_firewall():
    return _handle_add_firewall_rule()


@firewall_bp.route("/api/admin/firewall/<int:rule_id>/toggle", methods=["POST"])
@admin_required
def api_admin_toggle_firewall(rule_id: int):
    updated = toggle_firewall_rule(rule_id)
    if updated is None:
        return _no_store_json(
            {"ok": False, "success": False, "error": "Không tìm thấy quy tắc tường lửa.", "msg": "Không tìm thấy quy tắc tường lửa."},
            404,
        )
    state_msg = "Đã bật quy tắc chặn." if updated.get("is_active") else "Đã tạm tắt quy tắc chặn."
    return _no_store_json({
        "ok": True,
        "success": True,
        "rule": updated,
        "msg": state_msg,
    })


@firewall_bp.route("/api/admin/firewall/<int:rule_id>", methods=["DELETE"])
@admin_required
def api_admin_delete_firewall(rule_id: int):
    deleted = delete_firewall_rule(rule_id)
    if not deleted:
        return _no_store_json(
            {"ok": False, "success": False, "error": "Không tìm thấy quy tắc tường lửa.", "msg": "Không tìm thấy quy tắc tường lửa."},
            404,
        )
    return _no_store_json({
        "ok": True,
        "success": True,
        "deleted_id": rule_id,
        "msg": "Đã xóa quy tắc khỏi tường lửa.",
    })


@firewall_bp.route("/api/admin/pricing-advisor", methods=["GET"])
@admin_required
def api_admin_pricing_advisor():
    raw_days = request.args.get("days", "7")
    try:
        days = int(raw_days)
    except (TypeError, ValueError):
        days = 7
    days = max(1, min(90, days))
    # Cache RAM ngắn: dashboard admin gọi endpoint này mỗi lần mở/tải lại.
    # Tính lại toàn bộ lịch sử đơn mỗi lần là lãng phí Fluid CPU trên Vercel.
    cache_key = f"pricing_advisor:{days}"
    advice = None
    try:
        from app import ram_cache_get, ram_cache_set

        advice = ram_cache_get(cache_key)
        if advice is None:
            advice = generate_pricing_advice(days=days)
            ram_cache_set(cache_key, advice, ttl=120.0)
    except Exception:
        advice = advice if advice is not None else generate_pricing_advice(days=days)
    return _no_store_json({
        "ok": True,
        "success": True,
        **advice,
    })
