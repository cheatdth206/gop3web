# -*- coding: utf-8 -*-
"""
Cluster 4 & 5 Admin Operations Blueprint (`admin_vip_ops_bp`):
  11. Unified Support Inbox (`/admin/inbox`, `/api/admin/inbox/*`) — Web + Customer Telegram Bot
  12. Neon PostgreSQL DB Health & Safe 90-Day Cleanup (`/admin/db-health`, `/api/admin/db-health/*`)
  13 & 14. Executive Brief & Luxury KPI Card APIs (`/api/admin/vip/send-report`, `/send-kpi-card`, `/kpi-card.png`)
  10. Anti-Abuse Signal Logs (`/api/admin/vip/abuse-logs`)
"""

from __future__ import annotations

import logging
from datetime import timedelta

from flask import Blueprint, Response, jsonify, redirect, render_template, request
from sqlalchemy import or_, text, func

import models
from routes.admin import admin_required
from utils import now_gmt7
from validation import safe_int, safe_json_dict, safe_str

logger = logging.getLogger("admin_vip_ops")
admin_vip_ops_bp = Blueprint("admin_vip_ops", __name__)

NEON_CAP_MB = 1024.0


def _is_admin() -> bool:
    try:
        import app as app_mod
        return bool(app_mod.is_admin_authenticated())
    except Exception:
        return False


def _require_admin_page():
    if not _is_admin():
        import urllib.parse
        next_param = urllib.parse.quote(request.path or "/admin", safe="/")
        return redirect(f"/admin/login?next={next_param}")
    return None


# ==============================================================================
# 11. UNIFIED SUPPORT INBOX (WEB + @HUONGLYAI_BOT)
# ==============================================================================


def _normalize_inbox_status(value):
    key = str(value or "").strip().upper()
    if key in ("ANSWERED", "REPLIED", "RESPONDED"):
        return "ANSWERED"
    if key in ("CLOSED", "RESOLVED", "DONE", "COMPLETED"):
        return "CLOSED"
    return "OPEN"


def _compute_ticket_needs_reply(status: str, last_message_sender: str) -> bool:
    """
    True when status == 'OPEN' OR (status != 'CLOSED' and last_message_sender == 'customer');
    False when status == 'CLOSED' or (status == 'ANSWERED' and last_message_sender == 'admin').
    """
    st = _normalize_inbox_status(status)
    sender = str(last_message_sender or "").strip().lower()
    if st == "CLOSED":
        return False
    if st == "OPEN":
        return True
    return sender == "customer"


def _load_ticket_messages_map(db, ticket_ids: list[int]) -> dict[int, list]:
    if not ticket_ids:
        return {}
    rows = (
        db.query(models.SupportMessage)
        .filter(models.SupportMessage.ticket_id.in_(ticket_ids))
        .order_by(models.SupportMessage.created_at.asc(), models.SupportMessage.id.asc())
        .all()
    )
    grouped: dict[int, list] = {}
    for m in rows:
        grouped.setdefault(m.ticket_id, []).append(m)
    return grouped


def _enrich_ticket_dict(ticket, messages: list) -> dict:
    d = ticket.to_dict()
    d["status"] = _normalize_inbox_status(d.get("status"))
    d["source"] = str(d.get("source") or "web").strip().lower()
    msgs = list(messages or [])
    last_msg = msgs[-1] if msgs else None
    last_body = str(last_msg.body or "") if last_msg is not None else str(ticket.subject or "")
    last_sender = str(last_msg.sender or "").strip().lower() if last_msg is not None else ""
    last_dt = (
        last_msg.created_at
        if (last_msg is not None and last_msg.created_at is not None)
        else ticket.updated_at
    )
    last_at = models.format_datetime_vn(last_dt) if last_dt else None
    last_at_iso = last_msg.to_dict().get("created_at_iso") if last_msg is not None else d.get("updated_at_iso")

    d["last_message_body"] = last_body
    d["last_message_sender"] = last_sender
    d["last_message_at"] = last_at
    d["last_message_at_iso"] = last_at_iso
    d["message_count"] = len(msgs)
    d["needs_reply"] = _compute_ticket_needs_reply(ticket.status, last_sender)
    return d


def _count_needs_reply_tickets(db) -> int:
    active_rows = (
        db.query(models.SupportTicket.id, models.SupportTicket.status)
        .filter(models.SupportTicket.status != "CLOSED")
        .all()
    )
    open_ids = []
    check_ids = []
    for tid, st in active_rows:
        st_up = _normalize_inbox_status(st)
        if st_up == "OPEN":
            open_ids.append(tid)
        elif st_up != "CLOSED":
            check_ids.append(tid)
    total = len(open_ids)
    if check_ids:
        msgs_map = _load_ticket_messages_map(db, check_ids)
        for tid in check_ids:
            m_list = msgs_map.get(tid) or []
            last_sender = str(m_list[-1].sender or "").strip().lower() if m_list else ""
            if last_sender == "customer":
                total += 1
    return total


@admin_vip_ops_bp.route("/admin/inbox", methods=["GET"])
def admin_inbox_page():
    redir = _require_admin_page()
    if redir is not None:
        return redir
    return render_template("admin/inbox.html", current_page="inbox")


@admin_vip_ops_bp.route("/api/admin/inbox/tickets", methods=["GET"])
@admin_required
def api_admin_inbox_list():
    status_filter = safe_str(request.args.get("status"), max_len=24).upper()
    source_filter = safe_str(request.args.get("source"), max_len=24).lower()
    q_text = safe_str(request.args.get("q"), max_len=80)
    limit = safe_int(request.args.get("limit"), default=60, min_v=1, max_v=200)
    page = safe_int(request.args.get("page"), default=1, min_v=1, max_v=100000)

    db = models.SessionLocal()
    try:
        q = db.query(models.SupportTicket)
        status_expr = func.upper(func.trim(func.coalesce(models.SupportTicket.status, "")))
        answered = ("ANSWERED", "REPLIED", "RESPONDED")
        closed = ("CLOSED", "RESOLVED", "DONE", "COMPLETED")
        if status_filter == "OPEN":
            q = q.filter(status_expr.notin_(answered + closed))
        elif status_filter == "ANSWERED":
            q = q.filter(status_expr.in_(answered))
        elif status_filter == "CLOSED":
            q = q.filter(status_expr.in_(closed))
        if source_filter in ("web", "telegram"):
            q = q.filter(func.lower(func.trim(models.SupportTicket.source)) == source_filter)
        if q_text:
            like_q = f"%{q_text}%"
            q = q.filter(
                or_(
                    models.SupportTicket.ticket_code.ilike(like_q),
                    models.SupportTicket.zalo_phone.ilike(like_q),
                    models.SupportTicket.telegram_chat_id.ilike(like_q),
                    models.SupportTicket.order_code.ilike(like_q),
                    models.SupportTicket.subject.ilike(like_q),
                )
            )
        total = q.count()
        rows = q.order_by(models.SupportTicket.updated_at.desc(), models.SupportTicket.id.desc()).offset((page - 1) * limit).limit(limit).all()
        msgs_map = _load_ticket_messages_map(db, [r.id for r in rows])
        enriched = [_enrich_ticket_dict(r, msgs_map.get(r.id, [])) for r in rows]
        open_cnt = db.query(models.SupportTicket).filter(status_expr.notin_(answered + closed)).count()
        needs_reply_cnt = _count_needs_reply_tickets(db)
        return jsonify({
            "ok": True,
            "open_count": open_cnt,
            "needs_reply_count": needs_reply_cnt,
            "tickets": enriched,
            "total": total,
            "page": page,
            "limit": limit,
            "has_more": page * limit < total,
        })
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


@admin_vip_ops_bp.route("/api/admin/inbox/tickets/<int:ticket_id>", methods=["GET"])
@admin_required
def api_admin_inbox_detail(ticket_id: int):
    db = models.SessionLocal()
    try:
        ticket = db.get(models.SupportTicket, ticket_id)
        if ticket is None:
            return jsonify({"ok": False, "error": "Không tìm thấy phiếu hỗ trợ."}), 404

        messages = (
            db.query(models.SupportMessage)
            .filter_by(ticket_id=ticket.id)
            .order_by(models.SupportMessage.created_at.asc(), models.SupportMessage.id.asc())
            .all()
        )

        # Build Right-Column Customer Profile (Orders + Bank Transactions)
        orders = []
        order_filters = []
        if ticket.zalo_phone:
            order_filters.append(models.Order.zalo == ticket.zalo_phone)
        if ticket.order_code:
            order_filters.append(models.Order.order_id == ticket.order_code)
        if ticket.telegram_chat_id:
            order_filters.append(models.Order.telegram_chat_id == ticket.telegram_chat_id)
        if order_filters:
            ord_rows = (
                db.query(models.Order)
                .filter(or_(*order_filters))
                .order_by(models.Order.created_at.desc())
                .limit(12)
                .all()
            )
            orders = [
                {
                    "order_id": o.order_id,
                    "service_type": o.service_type,
                    "package_name": o.package_name or o.service_type,
                    "amount": int(o.amount or 0),
                    "amount_formatted": o.amount_formatted or f"{int(o.amount or 0):,}đ",
                    "status": o.status,
                    "bank_trans_id": o.bank_trans_id or "",
                    "created_at": models.format_datetime_vn(o.created_at) if o.created_at else "",
                }
                for o in ord_rows
            ]

        bank_txs = []
        ord_ids = [o["order_id"] for o in orders]
        if ord_ids:
            pt_rows = (
                db.query(models.ProcessedTransaction)
                .filter(models.ProcessedTransaction.matched_order_id.in_(ord_ids))
                .order_by(models.ProcessedTransaction.processed_at.desc())
                .limit(10)
                .all()
            )
            for pt in pt_rows:
                bank_txs.append({
                    "trans_id": pt.transaction_id,
                    "amount": int(pt.amount or 0),
                    "matched_order_id": pt.matched_order_id or "",
                    "description": str(pt.description or "")[:120],
                })

        return jsonify({
            "ok": True,
            "ticket": _enrich_ticket_dict(ticket, messages),
            "messages": [m.to_dict() for m in messages],
            "customer_profile": {
                "zalo_phone": ticket.zalo_phone,
                "telegram_chat_id": ticket.telegram_chat_id,
                "orders": orders,
                "bank_transactions": bank_txs,
            },
        })
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


@admin_vip_ops_bp.route("/api/admin/inbox/tickets/<int:ticket_id>/reply", methods=["POST"])
@admin_required
def api_admin_inbox_reply(ticket_id: int):
    data = safe_json_dict(request)
    body = safe_str(data.get("body") or data.get("message"), max_len=2000)
    if len(body) < 1:
        return jsonify({"ok": False, "error": "Nội dung phản hồi không được để trống."}), 400

    db = models.SessionLocal()
    try:
        ticket = db.get(models.SupportTicket, ticket_id)
        if ticket is None:
            return jsonify({"ok": False, "error": "Không tìm thấy phiếu hỗ trợ."}), 404

        now_dt = now_gmt7()
        msg = models.SupportMessage(
            ticket_id=ticket.id,
            sender="admin",
            body=body,
            created_at=now_dt,
        )
        db.add(msg)
        ticket.status = "ANSWERED"
        ticket.updated_at = now_dt
        db.commit()
        db.refresh(msg)
        db.refresh(ticket)

        all_messages = (
            db.query(models.SupportMessage)
            .filter_by(ticket_id=ticket.id)
            .order_by(models.SupportMessage.created_at.asc(), models.SupportMessage.id.asc())
            .all()
        )
        enriched_ticket = _enrich_ticket_dict(ticket, all_messages)
        enriched_ticket["needs_reply"] = False

        telegram_pushed = False
        telegram_err = ""
        if ticket.telegram_chat_id:
            try:
                from services.telegram_customer_service import send_customer_message
                import html as _html
                tg_txt = (
                    f"💬 <b>Phản hồi từ Admin DTHub (Phiếu #{_html.escape(ticket.ticket_code)})</b>\n"
                    f"{_html.escape(body)}"
                )
                support_end_kb = {
                    "inline_keyboard": [
                        [{"text": "✅ Kết thúc hỗ trợ / Về Menu", "callback_data": "support:end"}],
                    ]
                }
                try:
                    telegram_pushed, telegram_err = send_customer_message(
                        ticket.telegram_chat_id,
                        tg_txt,
                        reply_markup=support_end_kb,
                    )
                except TypeError:
                    telegram_pushed, telegram_err = send_customer_message(ticket.telegram_chat_id, tg_txt)
            except Exception as exc:
                telegram_err = str(exc)

        return jsonify({
            "ok": True,
            "ticket": enriched_ticket,
            "message": msg.to_dict(),
            "telegram_pushed": telegram_pushed,
            "telegram_error": telegram_err,
        })
    except Exception as exc:
        db.rollback()
        return jsonify({"ok": False, "error": f"Không thể gửi phản hồi: {exc}"}), 500
    finally:
        db.close()


@admin_vip_ops_bp.route("/api/admin/inbox/tickets/<int:ticket_id>/status", methods=["POST"])
@admin_required
def api_admin_inbox_status(ticket_id: int):
    data = safe_json_dict(request)
    new_status = safe_str(data.get("status"), max_len=24).upper()
    if new_status not in ("OPEN", "ANSWERED", "CLOSED"):
        return jsonify({"ok": False, "error": "Trạng thái phải là OPEN, ANSWERED hoặc CLOSED."}), 400

    db = models.SessionLocal()
    try:
        ticket = db.get(models.SupportTicket, ticket_id)
        if ticket is None:
            return jsonify({"ok": False, "error": "Không tìm thấy phiếu hỗ trợ."}), 404
        ticket.status = new_status
        ticket.updated_at = now_gmt7()
        db.commit()
        db.refresh(ticket)
        all_messages = (
            db.query(models.SupportMessage)
            .filter_by(ticket_id=ticket.id)
            .order_by(models.SupportMessage.created_at.asc(), models.SupportMessage.id.asc())
            .all()
        )
        return jsonify({"ok": True, "ticket": _enrich_ticket_dict(ticket, all_messages)})
    except Exception as exc:
        db.rollback()
        return jsonify({"ok": False, "error": f"Không thể cập nhật trạng thái: {exc}"}), 500
    finally:
        db.close()


# ==============================================================================
# 12. NEON POSTGRESQL DB HEALTH & SAFE 90-DAY CLEANUP
# ==============================================================================


def compute_db_health_stats(db=None) -> dict:
    own_db = db is None
    sess = models.SessionLocal() if own_db else db
    try:
        bind = sess.get_bind()
        is_pg = bind.dialect.name == "postgresql"
        tables_info: list[dict] = []
        total_bytes = 0

        if is_pg:
            rows = sess.execute(
                text(
                    "SELECT relname AS table_name, "
                    "pg_total_relation_size(relid) AS total_bytes, "
                    "n_live_tup AS row_est "
                    "FROM pg_stat_user_tables ORDER BY total_bytes DESC"
                )
            ).fetchall()
            for r in rows:
                tb = int(r[1] or 0)
                total_bytes += tb
                tables_info.append({
                    "table": str(r[0]),
                    "rows": int(r[2] or 0),
                    "bytes": tb,
                    "size_mb": round(tb / (1024.0 * 1024.0), 3),
                })
        else:
            # SQLite introspection + accurate row counts & estimated footprint
            tbl_rows = sess.execute(
                text("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")
            ).fetchall()
            for (tname,) in tbl_rows:
                try:
                    cnt = int(sess.execute(text(f'SELECT COUNT(*) FROM "{tname}"')).scalar() or 0)
                except Exception:
                    sess.rollback()
                    cnt = 0
                est_bytes = max(4096, cnt * 512)
                total_bytes += est_bytes
                tables_info.append({
                    "table": str(tname),
                    "rows": cnt,
                    "bytes": est_bytes,
                    "size_mb": round(est_bytes / (1024.0 * 1024.0), 3),
                })
            tables_info.sort(key=lambda x: x["bytes"], reverse=True)

        cutoff_90d = now_gmt7() - timedelta(days=90)
        cutoff_date_str = cutoff_90d.strftime("%Y-%m-%d")

        stale_bot_sessions = (
            sess.query(models.TelegramCustomerSession)
            .filter(
                models.TelegramCustomerSession.state == "IDLE",
                models.TelegramCustomerSession.updated_at < cutoff_90d,
            )
            .count()
            if hasattr(models, "TelegramCustomerSession")
            else 0
        )
        stale_pay_links = (
            sess.query(models.PayForMeLink)
            .filter(
                or_(
                    models.PayForMeLink.expires_at < now_gmt7(),
                    models.PayForMeLink.created_at < cutoff_90d,
                )
            )
            .count()
            if hasattr(models, "PayForMeLink")
            else 0
        )
        stale_abuse_logs = (
            sess.query(models.AbuseSignalLog)
            .filter(models.AbuseSignalLog.created_at < cutoff_90d)
            .count()
            if hasattr(models, "AbuseSignalLog")
            else 0
        )
        stale_traffic_rows = (
            sess.query(models.DailyTrafficStat)
            .filter(models.DailyTrafficStat.stat_date < cutoff_date_str)
            .count()
            if hasattr(models, "DailyTrafficStat")
            else 0
        )
        stale_visitor_dedup = (
            sess.query(models.MonthlyVisitorDedup)
            .filter(models.MonthlyVisitorDedup.last_visit_date < cutoff_date_str)
            .count()
            if hasattr(models, "MonthlyVisitorDedup")
            else 0
        )

        total_mb = round(total_bytes / (1024.0 * 1024.0), 2)
        usage_pct = min(100.0, round((total_mb / NEON_CAP_MB) * 100.0, 2))
        status_level = "critical" if usage_pct >= 80 else ("warning" if usage_pct >= 60 else "healthy")

        return {
            "ok": True,
            "dialect": bind.dialect.name,
            "cap_mb": NEON_CAP_MB,
            "total_mb": total_mb,
            "usage_pct": usage_pct,
            "status_level": status_level,
            "tables": tables_info,
            "cleanable": {
                "stale_bot_sessions": stale_bot_sessions,
                "stale_pay_for_me_links": stale_pay_links,
                "stale_abuse_logs": stale_abuse_logs,
                "stale_traffic_stats": stale_traffic_rows,
                "stale_visitor_dedup": stale_visitor_dedup,
                "total_cleanable_rows": (
                    stale_bot_sessions + stale_pay_links + stale_abuse_logs + stale_traffic_rows + stale_visitor_dedup
                ),
            },
        }
    except Exception:
        sess.rollback()
        raise
    finally:
        if own_db:
            sess.close()


def run_safe_90day_cleanup(db=None) -> dict:
    """
    Safely purge ONLY stale drafts, expired pay-for-me links, >90d traffic/visit logs & >90d abuse logs.
    GUARANTEE: NEVER deletes any Order, ProcessedTransaction, UnmatchedTransaction, Voucher, GiftCode, or Customer!
    """
    own_db = db is None
    sess = models.SessionLocal() if own_db else db
    try:
        now_dt = now_gmt7()
        cutoff_90d = now_dt - timedelta(days=90)
        cutoff_date_str = cutoff_90d.strftime("%Y-%m-%d")
        deleted: dict[str, int] = {}

        if hasattr(models, "TelegramCustomerSession"):
            deleted["telegram_customer_sessions"] = (
                sess.query(models.TelegramCustomerSession)
                .filter(
                    models.TelegramCustomerSession.state == "IDLE",
                    models.TelegramCustomerSession.updated_at < cutoff_90d,
                )
                .delete(synchronize_session=False)
            )
        if hasattr(models, "PayForMeLink"):
            deleted["pay_for_me_links"] = (
                sess.query(models.PayForMeLink)
                .filter(
                    or_(
                        models.PayForMeLink.expires_at < now_dt,
                        models.PayForMeLink.created_at < cutoff_90d,
                    )
                )
                .delete(synchronize_session=False)
            )
        if hasattr(models, "AbuseSignalLog"):
            deleted["abuse_signal_logs"] = (
                sess.query(models.AbuseSignalLog)
                .filter(models.AbuseSignalLog.created_at < cutoff_90d)
                .delete(synchronize_session=False)
            )
        if hasattr(models, "DailyTrafficStat"):
            deleted["daily_traffic_stats"] = (
                sess.query(models.DailyTrafficStat)
                .filter(models.DailyTrafficStat.stat_date < cutoff_date_str)
                .delete(synchronize_session=False)
            )
        if hasattr(models, "MonthlyVisitorDedup"):
            deleted["monthly_visitor_dedup"] = (
                sess.query(models.MonthlyVisitorDedup)
                .filter(models.MonthlyVisitorDedup.last_visit_date < cutoff_date_str)
                .delete(synchronize_session=False)
            )
        if hasattr(models, "VisitorPresence"):
            deleted["visitor_presences"] = (
                sess.query(models.VisitorPresence)
                .filter(models.VisitorPresence.last_seen_at < cutoff_90d)
                .delete(synchronize_session=False)
            )

        # Also clean optional `page_visits` table inside a SAVEPOINT so PG never hits 25P02
        try:
            from sqlalchemy import inspect as sa_inspect
            if sa_inspect(sess.get_bind()).has_table("page_visits"):
                with sess.begin_nested():
                    res_pv = sess.execute(
                        text("DELETE FROM page_visits WHERE created_at < :cut"),
                        {"cut": cutoff_90d},
                    )
                    deleted["page_visits"] = int(res_pv.rowcount or 0)
        except Exception:
            pass

        sess.commit()
        total_purged = sum(int(v or 0) for v in deleted.values())
        return {
            "ok": True,
            "total_deleted": total_purged,
            "deleted_breakdown": deleted,
            "protected_tables": [
                "orders",
                "processed_transactions",
                "unmatched_transactions",
                "refund_vouchers",
                "gift_codes",
                "customer_notes_vip",
                "pool_pots",
                "verified_reviews",
            ],
            "msg": f"Đã dọn an toàn {total_purged} bản ghi nháp & log cũ > 90 ngày (100% đơn hàng & giao dịch được bảo toàn).",
        }
    except Exception as exc:
        sess.rollback()
        return {"ok": False, "error": f"Lỗi khi dọn dẹp dữ liệu cũ: {exc}"}
    finally:
        if own_db:
            sess.close()


@admin_vip_ops_bp.route("/admin/db-health", methods=["GET"])
def admin_db_health_page():
    redir = _require_admin_page()
    if redir is not None:
        return redir
    return render_template("admin/db_health.html", current_page="db_health")


@admin_vip_ops_bp.route("/api/admin/db-health/stats", methods=["GET"])
@admin_required
def api_admin_db_health_stats():
    return jsonify(compute_db_health_stats())


@admin_vip_ops_bp.route("/api/admin/db-health/cleanup", methods=["POST"])
@admin_required
def api_admin_db_health_cleanup():
    res = run_safe_90day_cleanup()
    if not res.get("ok"):
        return jsonify(res), 500
    res["stats_after"] = compute_db_health_stats()
    return jsonify(res)


# ==============================================================================
# 10, 13 & 14. ABUSE LOGS, EXECUTIVE BRIEF & LUXURY KPI CARD APIS
# ==============================================================================


@admin_vip_ops_bp.route("/api/admin/vip/abuse-logs", methods=["GET"])
@admin_required
def api_admin_abuse_logs():
    limit = safe_int(request.args.get("limit"), default=50, min_v=1, max_v=200)
    db = models.SessionLocal()
    try:
        rows = (
            db.query(models.AbuseSignalLog)
            .order_by(models.AbuseSignalLog.created_at.desc(), models.AbuseSignalLog.id.desc())
            .limit(limit)
            .all()
        )
        return jsonify({"ok": True, "logs": [r.to_dict() for r in rows]})
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


@admin_vip_ops_bp.route("/api/admin/vip/send-report", methods=["POST"])
@admin_required
def api_admin_send_executive_report():
    from services.admin_executive_kpi import send_admin_executive_brief_telegram
    res = send_admin_executive_brief_telegram()
    return jsonify(res), (200 if res.get("ok") else 502)


@admin_vip_ops_bp.route("/api/admin/vip/send-kpi-card", methods=["POST"])
@admin_required
def api_admin_send_kpi_card():
    from services.admin_executive_kpi import (
        _ensure_brief,
        build_kpi_fallback_text,
        send_admin_kpi_card_telegram,
    )

    try:
        res = send_admin_kpi_card_telegram()
    except Exception as exc:
        logger.warning("[api_admin_send_kpi_card fallback] %s", exc)
        res = {"ok": False, "sent": False, "error": str(exc)}

    if res.get("ok"):
        payload = dict(res)
        payload.setdefault("telegram_sent", bool(res.get("sent", True)))
        return jsonify(payload), 200

    # Never raise 500 or return 502: return 200 OK with HTML/text executive brief fallback
    brief = res.get("brief") if isinstance(res.get("brief"), dict) else _ensure_brief()
    html_text = str(res.get("html_text") or brief.get("html_text") or "")
    text_fallback = str(res.get("text_fallback") or build_kpi_fallback_text(brief))
    warn_msg = str(res.get("error") or "Không thể gửi qua Telegram")
    return jsonify({
        "ok": True,
        "sent": False,
        "telegram_sent": False,
        "fallback": True,
        "mode": "html_fallback",
        "png_size": int(res.get("png_size") or 0),
        "warning": warn_msg,
        "html_text": html_text,
        "text_fallback": text_fallback,
        "brief": brief,
        "msg": f"Đã tạo Thẻ KPI & báo cáo HTML dự phòng ({warn_msg}).",
    }), 200


@admin_vip_ops_bp.route("/api/admin/vip/kpi-card.png", methods=["GET"])
@admin_required
def api_admin_download_kpi_card_png():
    from services.admin_executive_kpi import (
        _empty_brief,
        _render_luxury_kpi_card_png_pure,
        render_luxury_kpi_card_png,
    )

    try:
        png_bytes = render_luxury_kpi_card_png()
    except Exception as exc:
        logger.warning("[api_admin_download_kpi_card_png fallback] %s", exc)
        png_bytes = _render_luxury_kpi_card_png_pure(_empty_brief())
    resp = Response(png_bytes, status=200, mimetype="image/png")
    resp.headers["Content-Disposition"] = 'inline; filename="dthub_kpi_card.png"'
    resp.headers["Cache-Control"] = "private, no-cache, no-store, must-revalidate, max-age=0"
    return resp
