"""#135 Two-Tier Affiliate Engine & #136 CTV Referral Codes + Anti-Fraud Analytics."""

from __future__ import annotations

import csv
import io
import re
import secrets
from datetime import datetime, timezone
from typing import Any

from sqlalchemy.exc import IntegrityError

import models
from models_growth_security import (
    CommissionRecord,
    CommissionRule,
    CtvClickLog,
    CtvCode,
    CtvOrderAttribution,
    ReferralTree,
    ensure_growth_security_tables,
)
from services.data_crypto import hmac_lookup_hash, normalize_phone_canonical
from utils import now_gmt7
from validation import sanitize_csv_cell

COMPLETED_ORDER_STATUSES = frozenset({"hoan_thanh", "completed", "success", "done", "paid"})
CANCELLED_ORDER_STATUSES = frozenset({"cancelled", "canceled", "huy", "da_huy", "refunded", "hoan_tien"})
_CTV_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _gen_ref_code(length: int = 7) -> str:
    return "".join(secrets.choice(_CTV_ALPHABET) for _ in range(length))


def get_or_create_referral_node(
    db,
    user_id: str,
    *,
    phone: str = "",
    ip_hash: str = "",
) -> ReferralTree:
    uid = str(user_id).strip()
    node = db.query(ReferralTree).filter(ReferralTree.user_id == uid).first()
    if node is not None:
        if phone and not node.phone_normalized:
            node.phone_normalized = normalize_phone_canonical(phone)
        if ip_hash and not node.device_ip_hash:
            node.device_ip_hash = ip_hash[:64]
        return node

    code = _gen_ref_code(7)
    while db.query(ReferralTree.id).filter(ReferralTree.ref_code == code).first() is not None:
        code = _gen_ref_code(7)
    node = ReferralTree(
        user_id=uid,
        ref_code=code,
        parent_user_id=None,
        level=1,
        phone_normalized=normalize_phone_canonical(phone),
        device_ip_hash=str(ip_hash or "")[:64],
        created_at=_utc_now(),
    )
    db.add(node)
    db.flush()
    return node


def bind_referral_parent(
    user_id: str,
    parent_ref_code_or_user_id: str,
    *,
    phone: str = "",
    client_ip: str = "",
) -> tuple[dict[str, Any], int]:
    """Bind a user to at most 1 referrer; blocks self-referral and any cycle (A->B->A)."""
    ensure_growth_security_tables()
    uid = str(user_id or "").strip()
    target = str(parent_ref_code_or_user_id or "").strip()
    if not uid or not target:
        return {"ok": False, "error": "Thiếu thông tin người giới thiệu."}, 400

    ip_hash = hmac_lookup_hash(client_ip, normalizer="raw") if client_ip else ""
    db = models.SessionLocal()
    try:
        child = get_or_create_referral_node(db, uid, phone=phone, ip_hash=ip_hash)
        if child.parent_user_id:
            return {"ok": False, "error": "Tài khoản đã có người giới thiệu trước đó."}, 409

        parent = (
            db.query(ReferralTree)
            .filter((ReferralTree.ref_code == target.upper()) | (ReferralTree.user_id == target))
            .first()
        )
        if parent is None:
            return {"ok": False, "error": "Mã giới thiệu không tồn tại."}, 404

        # Block self-referral
        if parent.user_id == child.user_id:
            return {"ok": False, "error": "Không thể tự giới thiệu chính mình."}, 400

        # Block cycle (walk ancestors up to 20 hops)
        cursor_uid = parent.parent_user_id
        visited = {parent.user_id}
        hops = 0
        while cursor_uid and hops < 20:
            if cursor_uid == child.user_id:
                return {"ok": False, "error": "Phát hiện vòng lặp giới thiệu không hợp lệ."}, 400
            if cursor_uid in visited:
                break
            visited.add(cursor_uid)
            anc = db.query(ReferralTree).filter(ReferralTree.user_id == cursor_uid).first()
            cursor_uid = anc.parent_user_id if anc else None
            hops += 1

        child.parent_user_id = parent.user_id
        child.level = min(2, int(parent.level or 1) + 1)
        db.commit()
        return {
            "ok": True,
            "user_id": child.user_id,
            "parent_user_id": child.parent_user_id,
            "ref_code": child.ref_code,
        }, 200
    except Exception:
        db.rollback()
        return {"ok": False, "error": "Không thể gắn mã giới thiệu."}, 500
    finally:
        db.close()


def get_active_commission_rule(db=None) -> dict[str, Any]:
    ensure_growth_security_tables()
    own_db = db is None
    sess = models.SessionLocal() if own_db else db
    try:
        now = _utc_now()
        rule = (
            sess.query(CommissionRule)
            .filter(CommissionRule.effective_from <= now)
            .order_by(CommissionRule.effective_from.desc(), CommissionRule.id.desc())
            .first()
        )
        if rule is None:
            return {"id": None, "level1_pct": 10.0, "level2_pct": 3.0, "max_per_order": 500000}
        return {
            "id": rule.id,
            "level1_pct": float(rule.level1_pct),
            "level2_pct": float(rule.level2_pct),
            "max_per_order": int(rule.max_per_order),
            "effective_from": rule.effective_from.isoformat() if rule.effective_from else "",
            "note": rule.note or "",
        }
    finally:
        if own_db:
            sess.close()


def _detect_self_fraud(
    buyer_node: ReferralTree | None,
    referrer_node: ReferralTree | None,
    buyer_phone_norm: str,
    buyer_ip_hash: str,
) -> tuple[bool, str]:
    if referrer_node is None:
        return False, ""
    if buyer_phone_norm and referrer_node.phone_normalized and buyer_phone_norm == referrer_node.phone_normalized:
        return True, "Trùng số điện thoại giữa người mua và người giới thiệu"
    if buyer_ip_hash and referrer_node.device_ip_hash and buyer_ip_hash == referrer_node.device_ip_hash:
        return True, "Trùng IP/thiết bị giữa người mua và người giới thiệu"
    if buyer_node and referrer_node.user_id == buyer_node.user_id:
        return True, "Tự giới thiệu đơn của chính mình"
    return False, ""


def calculate_order_commissions(
    *,
    order_id: str,
    buyer_user_id: str,
    order_amount: int,
    order_status: str = "completed",
    buyer_phone: str = "",
    buyer_ip: str = "",
    ctv_code: str = "",
) -> dict[str, Any]:
    """Compute idempotent 2-tier commissions when an order completes; flags anti-fraud anomalies."""
    ensure_growth_security_tables()
    status_low = str(order_status or "").strip().lower()
    if status_low not in COMPLETED_ORDER_STATUSES:
        return {"ok": False, "skipped": True, "reason": "order_not_completed", "records": []}

    amount_int = max(0, int(order_amount or 0))
    if amount_int <= 0:
        return {"ok": False, "skipped": True, "reason": "zero_amount", "records": []}

    buyer_phone_norm = normalize_phone_canonical(buyer_phone)
    buyer_ip_hash = hmac_lookup_hash(buyer_ip, normalizer="raw") if buyer_ip else ""
    clean_ctv = str(ctv_code or "").strip().upper()

    db = models.SessionLocal()
    try:
        rule = get_active_commission_rule(db)
        buyer_node = db.query(ReferralTree).filter(ReferralTree.user_id == str(buyer_user_id)).first()

        tier_targets: list[tuple[int, str, ReferralTree | None, float]] = []
        l1_user_id = buyer_node.parent_user_id if buyer_node and buyer_node.parent_user_id else None

        # If no referral tree parent, attribute Level 1 to CTV code owner if linked
        if not l1_user_id and clean_ctv:
            ctv = db.query(CtvCode).filter(CtvCode.code == clean_ctv, CtvCode.active.is_(True)).first()
            if ctv and ctv.owner_user_id and ctv.owner_user_id != str(buyer_user_id):
                l1_user_id = ctv.owner_user_id

        if l1_user_id:
            l1_node = db.query(ReferralTree).filter(ReferralTree.user_id == l1_user_id).first()
            tier_targets.append((1, l1_user_id, l1_node, float(rule["level1_pct"])))
            if l1_node and l1_node.parent_user_id and l1_node.parent_user_id != str(buyer_user_id):
                l2_uid = l1_node.parent_user_id
                l2_node = db.query(ReferralTree).filter(ReferralTree.user_id == l2_uid).first()
                tier_targets.append((2, l2_uid, l2_node, float(rule["level2_pct"])))

        created: list[dict[str, Any]] = []
        total_comm_for_ctv = 0
        cap = max(0, int(rule["max_per_order"]))

        for level, target_uid, ref_node, rate_pct in tier_targets:
            if rate_pct <= 0:
                continue
            existing = (
                db.query(CommissionRecord)
                .filter(
                    CommissionRecord.order_id == order_id,
                    CommissionRecord.user_id == target_uid,
                    CommissionRecord.level == level,
                )
                .first()
            )
            if existing is not None:
                created.append(_serialize_commission(existing))
                continue

            is_fraud, fraud_reason = _detect_self_fraud(buyer_node, ref_node, buyer_phone_norm, buyer_ip_hash)
            raw_comm = int(round(amount_int * rate_pct / 100.0))
            final_comm = 0 if is_fraud else (min(raw_comm, cap) if cap > 0 else raw_comm)

            rec = CommissionRecord(
                order_id=order_id,
                user_id=target_uid,
                level=level,
                rate=rate_pct,
                order_amount=amount_int,
                amount=final_comm,
                status="suspect" if is_fraud else "pending",
                fraud_flag=is_fraud,
                fraud_reason=fraud_reason,
                ctv_code=clean_ctv,
                created_at=_utc_now(),
            )
            db.add(rec)
            db.flush()
            if not is_fraud and level == 1:
                total_comm_for_ctv += final_comm
            created.append(_serialize_commission(rec))

        # Record CTV order attribution (#136)
        if clean_ctv:
            ctv = db.query(CtvCode).filter(CtvCode.code == clean_ctv).first()
            if ctv is not None:
                attr_exists = (
                    db.query(CtvOrderAttribution.id)
                    .filter(CtvOrderAttribution.order_id == order_id)
                    .first()
                )
                if attr_exists is None:
                    db.add(
                        CtvOrderAttribution(
                            order_id=order_id,
                            code=clean_ctv,
                            order_amount=amount_int,
                            commission_amount=total_comm_for_ctv
                            or min(int(round(amount_int * float(rule["level1_pct"]) / 100.0)), cap or amount_int),
                            order_date=now_gmt7().strftime("%Y-%m-%d"),
                            created_at=_utc_now(),
                        )
                    )

        db.commit()
        return {"ok": True, "records": created}
    except IntegrityError:
        db.rollback()
        return {"ok": True, "deduplicated": True, "records": []}
    except Exception:
        db.rollback()
        return {"ok": False, "error": "Không thể tính hoa hồng.", "records": []}
    finally:
        db.close()


def cancel_order_commissions(order_id: str) -> int:
    """Mark all commissions for a cancelled/refunded order as cancelled."""
    ensure_growth_security_tables()
    db = models.SessionLocal()
    try:
        rows = db.query(CommissionRecord).filter(CommissionRecord.order_id == str(order_id)).all()
        updated = 0
        for r in rows:
            if r.status != "cancelled":
                r.status = "cancelled"
                updated += 1
        db.commit()
        return updated
    except Exception:
        db.rollback()
        return 0
    finally:
        db.close()


def _serialize_commission(r: CommissionRecord) -> dict[str, Any]:
    return {
        "id": r.id,
        "order_id": r.order_id,
        "user_id": r.user_id,
        "level": r.level,
        "rate": r.rate,
        "order_amount": r.order_amount,
        "amount": r.amount,
        "status": r.status,
        "fraud_flag": bool(r.fraud_flag),
        "fraud_reason": r.fraud_reason or "",
        "ctv_code": r.ctv_code or "",
        "created_at": r.created_at.isoformat() if r.created_at else "",
        "paid_at": r.paid_at.isoformat() if r.paid_at else None,
    }


def get_affiliate_dashboard_data(user_id: str) -> dict[str, Any]:
    """Return user's referral code, totals (pending/approved/paid), monthly chart & line items."""
    ensure_growth_security_tables()
    db = models.SessionLocal()
    try:
        node = get_or_create_referral_node(db, user_id)
        db.commit()
        rows = (
            db.query(CommissionRecord)
            .filter(CommissionRecord.user_id == str(user_id))
            .order_by(CommissionRecord.created_at.desc(), CommissionRecord.id.desc())
            .all()
        )
        total = 0
        pending = 0
        approved = 0
        paid = 0
        by_month: dict[str, int] = {}
        items = []
        for r in rows:
            items.append(_serialize_commission(r))
            if r.status == "cancelled" or r.fraud_flag:
                continue
            total += int(r.amount or 0)
            if r.status == "pending":
                pending += int(r.amount or 0)
            elif r.status == "approved":
                approved += int(r.amount or 0)
            elif r.status == "paid":
                paid += int(r.amount or 0)
            ym = (r.created_at.strftime("%Y-%m") if r.created_at else now_gmt7().strftime("%Y-%m"))
            by_month[ym] = by_month.get(ym, 0) + int(r.amount or 0)

        downline_count = db.query(ReferralTree.id).filter(ReferralTree.parent_user_id == str(user_id)).count()
        rule = get_active_commission_rule(db)
        return {
            "user_id": node.user_id,
            "ref_code": node.ref_code,
            "parent_user_id": node.parent_user_id,
            "downline_count": downline_count,
            "rule": rule,
            "summary": {
                "total": total,
                "pending": pending,
                "approved": approved,
                "paid": paid,
            },
            "by_month": [{"month": m, "amount": amt} for m, amt in sorted(by_month.items(), reverse=True)[:12]],
            "items": items,
        }
    finally:
        db.close()


# ---------------------------------------------------------------------------
# #136 — CTV Codes & Anti-Self-Click Daily Tracking
# ---------------------------------------------------------------------------
def record_ctv_click(code: str, *, client_ip: str = "", viewer_user_id: str | None = None) -> bool:
    """Count at most 1 click per IP/code/day and ignore clicks from the CTV owner."""
    ensure_growth_security_tables()
    clean = str(code or "").strip().upper()
    if not clean:
        return False
    ip_hash = hmac_lookup_hash(client_ip or "127.0.0.1", normalizer="raw")
    today = now_gmt7().strftime("%Y-%m-%d")

    db = models.SessionLocal()
    try:
        ctv = db.query(CtvCode).filter(CtvCode.code == clean, CtvCode.active.is_(True)).first()
        if ctv is None:
            return False
        if viewer_user_id and ctv.owner_user_id and str(viewer_user_id) == str(ctv.owner_user_id):
            return False
        if ctv.owner_ip_hash and ctv.owner_ip_hash == ip_hash:
            return False

        exists = (
            db.query(CtvClickLog.id)
            .filter(
                CtvClickLog.code == clean,
                CtvClickLog.ip_hash == ip_hash,
                CtvClickLog.click_date == today,
            )
            .first()
        )
        if exists is not None:
            return False

        db.add(CtvClickLog(code=clean, ip_hash=ip_hash, click_date=today, created_at=_utc_now()))
        ctv.clicks_count = int(ctv.clicks_count or 0) + 1
        db.commit()
        return True
    except IntegrityError:
        db.rollback()
        return False
    except Exception:
        db.rollback()
        return False
    finally:
        db.close()


def get_ctv_stats_summary(
    *,
    code: str | None = None,
    owner_user_id: str | None = None,
    date_from: str = "",
    date_to: str = "",
) -> dict[str, Any]:
    ensure_growth_security_tables()
    db = models.SessionLocal()
    try:
        q = db.query(CtvCode)
        if code:
            q = q.filter(CtvCode.code == str(code).strip().upper())
        if owner_user_id:
            q = q.filter(CtvCode.owner_user_id == str(owner_user_id).strip())
        codes = q.order_by(CtvCode.created_at.desc(), CtvCode.id.desc()).all()

        code_names = [c.code for c in codes]
        clicks_q = db.query(CtvClickLog).filter(CtvClickLog.code.in_(code_names)) if code_names else None
        orders_q = db.query(CtvOrderAttribution).filter(CtvOrderAttribution.code.in_(code_names)) if code_names else None

        if clicks_q is not None:
            if date_from:
                clicks_q = clicks_q.filter(CtvClickLog.click_date >= date_from)
            if date_to:
                clicks_q = clicks_q.filter(CtvClickLog.click_date <= date_to)
            click_rows = clicks_q.all()
        else:
            click_rows = []

        if orders_q is not None:
            if date_from:
                orders_q = orders_q.filter(CtvOrderAttribution.order_date >= date_from)
            if date_to:
                orders_q = orders_q.filter(CtvOrderAttribution.order_date <= date_to)
            order_rows = orders_q.all()
        else:
            order_rows = []

        clicks_by_code: dict[str, int] = {}
        daily_clicks: dict[str, int] = {}
        for cl in click_rows:
            clicks_by_code[cl.code] = clicks_by_code.get(cl.code, 0) + 1
            daily_clicks[cl.click_date] = daily_clicks.get(cl.click_date, 0) + 1

        orders_by_code: dict[str, int] = {}
        rev_by_code: dict[str, int] = {}
        comm_by_code: dict[str, int] = {}
        daily_orders: dict[str, int] = {}
        for od in order_rows:
            orders_by_code[od.code] = orders_by_code.get(od.code, 0) + 1
            rev_by_code[od.code] = rev_by_code.get(od.code, 0) + int(od.order_amount or 0)
            comm_by_code[od.code] = comm_by_code.get(od.code, 0) + int(od.commission_amount or 0)
            daily_orders[od.order_date] = daily_orders.get(od.order_date, 0) + 1

        rows_out = []
        for c in codes:
            rows_out.append({
                "id": c.id,
                "code": c.code,
                "owner_name": c.owner_name,
                "owner_user_id": c.owner_user_id,
                "note": c.note,
                "active": bool(c.active),
                "clicks": clicks_by_code.get(c.code, 0) if (date_from or date_to) else max(int(c.clicks_count or 0), clicks_by_code.get(c.code, 0)),
                "orders": orders_by_code.get(c.code, 0),
                "revenue": rev_by_code.get(c.code, 0),
                "commission": comm_by_code.get(c.code, 0),
                "created_at": c.created_at.isoformat() if c.created_at else "",
            })

        all_dates = sorted(set(daily_clicks.keys()) | set(daily_orders.keys()))[-14:]
        daily_series = [
            {"date": d, "clicks": daily_clicks.get(d, 0), "orders": daily_orders.get(d, 0)}
            for d in all_dates
        ]
        return {"codes": rows_out, "daily_series": daily_series}
    finally:
        db.close()


def export_commissions_csv(rows: list[dict[str, Any]]) -> bytes:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["ID", "Ma don", "User ID", "Cap", "Ty le (%)", "Gia tri don", "Hoa hong", "Trang thai", "Ma CTV", "Nghi van", "Ngay tao", "Ngay tra"])
    for r in rows:
        writer.writerow([
            sanitize_csv_cell(r.get("id")),
            sanitize_csv_cell(r.get("order_id")),
            sanitize_csv_cell(r.get("user_id")),
            sanitize_csv_cell(r.get("level")),
            sanitize_csv_cell(r.get("rate")),
            sanitize_csv_cell(r.get("order_amount")),
            sanitize_csv_cell(r.get("amount")),
            sanitize_csv_cell(r.get("status")),
            sanitize_csv_cell(r.get("ctv_code")),
            sanitize_csv_cell(r.get("fraud_reason") if r.get("fraud_flag") else ""),
            sanitize_csv_cell(r.get("created_at")),
            sanitize_csv_cell(r.get("paid_at") or ""),
        ])
    return ("\ufeff" + buf.getvalue()).encode("utf-8")


def export_ctv_csv(rows: list[dict[str, Any]]) -> bytes:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["Ma CTV", "Ten CTV", "User ID", "Trang thai", "Click", "So don", "Doanh thu", "Hoa hong", "Ghi chu"])
    for r in rows:
        writer.writerow([
            sanitize_csv_cell(r.get("code")),
            sanitize_csv_cell(r.get("owner_name")),
            sanitize_csv_cell(r.get("owner_user_id") or ""),
            sanitize_csv_cell("Active" if r.get("active") else "Off"),
            sanitize_csv_cell(r.get("clicks")),
            sanitize_csv_cell(r.get("orders")),
            sanitize_csv_cell(r.get("revenue")),
            sanitize_csv_cell(r.get("commission")),
            sanitize_csv_cell(r.get("note")),
        ])
    return ("\ufeff" + buf.getvalue()).encode("utf-8")
