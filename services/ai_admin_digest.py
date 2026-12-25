"""Feature 77: AI Daily Admin Order Digest (/api/admin/digest).

- Queries real metrics directly from DB matching Admin Dashboard formulas 100%:
  * new_orders, completed_orders, today_revenue (exact parity with routes/admin.py),
    top_5_services, late_orders (> 30m PAID/PROCESSING), open_tickets (SupportTicket OPEN)
- Saves up to 30 most recent daily snapshots in DB (`AppConfig` key `ai_daily_digest_history`) for trend comparison
- AI ONLY writes a 3–5 sentence Vietnamese insight from the exact code-computed numbers (never invents figures)
- Sends compact HTML message to Admin Telegram with inline button "Xem chi tiết" -> /admin
- Strict fallback: if AI errors/unavailable, STILL sends raw metrics cleanly
"""

from __future__ import annotations

import datetime
import html
import json
import os
from collections import Counter
from typing import Any, Callable

import models
from services.ai_caption import strip_markdown_artifacts
from services.ai_common import call_llm_structured_json, get_ai_provider_config
from utils import format_currency_vnd

HISTORY_CONFIG_KEY = "ai_daily_digest_history"
MAX_SAVED_DIGESTS = 30
DEFAULT_LATE_ORDER_MINUTES = 30

PAID_STATUSES = frozenset(models.PAID_STATUSES)
COMPLETED_STATUSES = frozenset({"COMPLETED", "DONE"})
LATE_CANDIDATE_STATUSES = frozenset({"PAID", "DISPATCHING", "PROCESSING"})

_SERVICE_LABELS: dict[str, str] = {
    "hotlike": "Tăng Hot Liên Quân",
    "locket": "Nâng Cấp Locket Gold",
    "mxh": "Dịch Vụ Mạng Xã Hội",
    "chungsuc": "Chung Sức Liên Quân",
    "premium": "Chợ Premium",
    "topup": "Nạp Tiền",
}

_GEMINI_INSIGHT_SCHEMA: dict[str, Any] = {
    "type": "OBJECT",
    "properties": {
        "insight": {"type": "STRING"},
    },
    "required": ["insight"],
}


def _to_vn_dt(dt_val: datetime.datetime | None) -> datetime.datetime | None:
    if dt_val is None:
        return None
    if dt_val.tzinfo is None:
        return dt_val.replace(tzinfo=models.VN_TZ)
    return dt_val.astimezone(models.VN_TZ)


def query_daily_digest_metrics(
    db,
    *,
    now_dt: datetime.datetime | None = None,
    late_minutes: int | None = None,
) -> dict[str, Any]:
    """Query exact daily metrics from DB matching routes/admin.py dashboard revenue & ticket logic 100%."""
    now_vn = _to_vn_dt(now_dt) or models.now_gmt7()
    target_date = now_vn.date()
    late_threshold_min = max(5, int(late_minutes if late_minutes is not None else (os.environ.get("DIGEST_LATE_ORDER_MINUTES") or DEFAULT_LATE_ORDER_MINUTES)))
    late_cutoff = now_vn - datetime.timedelta(minutes=late_threshold_min)

    rows = db.query(
        models.Order.order_id,
        models.Order.service_type,
        models.Order.package_name,
        models.Order.status,
        models.Order.amount,
        models.Order.created_at,
        models.Order.paid_at,
        models.Order.completed_at,
        models.Order.extra_data,
    ).all()

    new_orders = 0
    completed_orders = 0
    today_revenue = 0
    service_counts: Counter[str] = Counter()
    service_revenue: Counter[str] = Counter()
    late_orders: list[dict[str, Any]] = []

    for o in rows:
        oid_up = str(o.order_id or "").strip().upper()
        stype = str(o.service_type or "").strip().lower() or "other"
        pkg_name = str(o.package_name or "").strip()
        st = str(o.status or "PENDING").strip().upper()
        amt = int(o.amount or 0)
        ex = models._parse_order_extra_safe(o)
        is_gc_order = oid_up.startswith("GC") or bool(ex.get("is_giftcode"))

        created_vn = _to_vn_dt(o.created_at)
        paid_vn = _to_vn_dt(o.paid_at)
        completed_vn = _to_vn_dt(o.completed_at)

        is_created_today = created_vn is not None and created_vn.date() == target_date
        is_completed_today = (
            st in COMPLETED_STATUSES
            and (
                (completed_vn is not None and completed_vn.date() == target_date)
                or (completed_vn is None and is_created_today)
            )
        )

        if is_created_today:
            new_orders += 1
            label = pkg_name or _SERVICE_LABELS.get(stype, stype.upper())
            service_counts[label] += 1

        if is_completed_today:
            completed_orders += 1

        # Exact parity with routes/admin.py: paid_statuses, non-giftcode, paid today (VN_TZ)
        revenue_dt = paid_vn or created_vn
        is_paid_today = revenue_dt is not None and revenue_dt.date() == target_date
        if st in PAID_STATUSES and not is_gc_order and is_paid_today:
            today_revenue += amt
            label = pkg_name or _SERVICE_LABELS.get(stype, stype.upper())
            service_revenue[label] += amt

        # Late orders: PAID or PROCESSING older than late_threshold_min
        if st in LATE_CANDIDATE_STATUSES:
            ref_dt = paid_vn or created_vn
            if ref_dt is not None and ref_dt <= late_cutoff:
                mins_late = int((now_vn - ref_dt).total_seconds() // 60)
                late_orders.append(
                    {
                        "order_id": oid_up,
                        "service": pkg_name or _SERVICE_LABELS.get(stype, stype),
                        "status": st,
                        "minutes_waiting": mins_late,
                        "is_today": bool(ref_dt.date() == target_date),
                    }
                )

    # Prioritize today's late orders first, then longest waiting
    late_orders.sort(key=lambda x: (0 if x.get("is_today") else 1, -int(x.get("minutes_waiting") or 0)))

    top_5_services = [
        {
            "name": name,
            "orders": int(cnt),
            "revenue": int(service_revenue.get(name, 0)),
            "revenue_formatted": format_currency_vnd(int(service_revenue.get(name, 0))),
        }
        for name, cnt in service_counts.most_common(5)
    ]

    open_tickets = 0
    if hasattr(models, "SupportTicket"):
        try:
            open_tickets = int(
                db.query(models.SupportTicket)
                .filter(models.SupportTicket.status == "OPEN")
                .count()
                or 0
            )
        except Exception:
            open_tickets = 0

    return {
        "date": target_date.isoformat(),
        "generated_at": now_vn.isoformat(),
        "new_orders": new_orders,
        "completed_orders": completed_orders,
        "today_revenue": today_revenue,
        "today_revenue_formatted": format_currency_vnd(today_revenue),
        "top_5_services": top_5_services,
        "late_orders_count": len(late_orders),
        "late_orders_sample": late_orders[:5],
        "open_tickets": open_tickets,
        "late_threshold_minutes": late_threshold_min,
    }


def load_digest_history(db) -> list[dict[str, Any]]:
    """Read up to 30 saved daily digest snapshots from AppConfig."""
    try:
        row = db.query(models.AppConfig).filter_by(key=HISTORY_CONFIG_KEY).first()
        if row and row.value:
            parsed = json.loads(row.value)
            if isinstance(parsed, list):
                return [item for item in parsed if isinstance(item, dict)][-MAX_SAVED_DIGESTS:]
    except Exception:
        pass
    return []


def save_digest_snapshot(db, snapshot: dict[str, Any]) -> list[dict[str, Any]]:
    """Upsert today's snapshot and retain strictly the 30 most recent daily digests."""
    history = load_digest_history(db)
    snap_date = str(snapshot.get("date") or "")
    filtered = [h for h in history if str(h.get("date") or "") != snap_date]
    filtered.append(snapshot)
    filtered.sort(key=lambda h: str(h.get("date") or ""))
    clipped = filtered[-MAX_SAVED_DIGESTS:]

    serialized = json.dumps(clipped, ensure_ascii=False)
    row = db.query(models.AppConfig).filter_by(key=HISTORY_CONFIG_KEY).first()
    if row is None:
        row = models.AppConfig(key=HISTORY_CONFIG_KEY, value=serialized)
        db.add(row)
    else:
        row.value = serialized
    db.commit()
    return clipped


def compute_trend_deltas(metrics: dict[str, Any], history: list[dict[str, Any]]) -> dict[str, Any]:
    """Compare today's numbers against the most recent prior day in saved history (pure code)."""
    today_str = str(metrics.get("date") or "")
    prior = [h for h in history if str(h.get("date") or "") < today_str]
    if not prior:
        return {"has_previous": False, "previous_date": None, "revenue_delta_pct": None, "orders_delta_pct": None}

    prev = prior[-1]
    prev_rev = int(prev.get("today_revenue") or 0)
    prev_ord = int(prev.get("new_orders") or 0)
    cur_rev = int(metrics.get("today_revenue") or 0)
    cur_ord = int(metrics.get("new_orders") or 0)

    rev_pct = round(((cur_rev - prev_rev) / prev_rev) * 100, 1) if prev_rev > 0 else None
    ord_pct = round(((cur_ord - prev_ord) / prev_ord) * 100, 1) if prev_ord > 0 else None
    return {
        "has_previous": True,
        "previous_date": prev.get("date"),
        "previous_revenue": prev_rev,
        "previous_orders": prev_ord,
        "revenue_delta_pct": rev_pct,
        "orders_delta_pct": ord_pct,
    }


def generate_ai_digest_insight(
    metrics: dict[str, Any],
    trends: dict[str, Any],
    *,
    http_post: Callable[[str, dict[str, str], dict[str, Any], float], dict[str, Any]] | None = None,
) -> tuple[str | None, str, str]:
    """Use AI ONLY to write a 3–5 sentence Vietnamese insight grounded strictly in code metrics."""
    provider_cfg = get_ai_provider_config()
    if provider_cfg["provider"] not in ("gemini", "openai") or not provider_cfg["api_key"]:
        return None, "unconfigured", provider_cfg["model"]

    system_prompt = (
        "Bạn là trợ lý vận hành báo cáo cuối ngày cho admin DTHub.\n"
        "NHIỆM VỤ: Chỉ viết nhận định ngắn 3–5 câu tiếng Việt có dấu dựa trên ĐÚNG số liệu JSON được cung cấp.\n"
        "QUY TẮC TUYỆT ĐỐI:\n"
        "1. KHÔNG tự bịa hay suy đoán bất kỳ con số nào không có trong JSON.\n"
        "2. Nhắc rõ điểm nổi bật (dịch vụ chạy mạnh nhất, biến động so với hôm trước nếu có) và việc cần xử lý ngay (đơn trễ hẹn, ticket chưa xử lý).\n"
        "3. Không dùng Markdown (**, ##, ```). Trả về DUY NHẤT JSON {\"insight\": string}."
    )
    user_payload = json.dumps({"metrics": metrics, "trends": trends}, ensure_ascii=False)

    try:
        parsed = call_llm_structured_json(
            provider=provider_cfg["provider"],
            api_key=provider_cfg["api_key"],
            model=provider_cfg["model"],
            system_prompt=system_prompt,
            messages=[{"role": "user", "content": user_payload}],
            json_schema=_GEMINI_INSIGHT_SCHEMA,
            http_post=http_post,
        )
        insight = strip_markdown_artifacts(str((parsed or {}).get("insight") or ""), allow_emoji=False)
        if not insight:
            return None, "error", provider_cfg["model"]
        return insight[:600], "ok", provider_cfg["model"]
    except Exception:
        return None, "error", provider_cfg["model"]


def format_admin_digest_telegram_message(
    metrics: dict[str, Any],
    trends: dict[str, Any],
    ai_insight: str | None,
    *,
    admin_url: str,
) -> tuple[str, dict[str, Any]]:
    """Format compact HTML digest message + inline button 'Xem chi tiết' -> /admin."""
    esc = html.escape
    lines = [
        f"📊 <b>BÁO CÁO ĐƠN TRONG NGÀY ({esc(str(metrics['date']))})</b>",
        "━━━━━━━━━━━━━━━━━━",
        f"• Đơn mới: <b>{metrics['new_orders']}</b> | Hoàn tất: <b>{metrics['completed_orders']}</b>",
        f"• Doanh thu hôm nay: <b>{esc(str(metrics['today_revenue_formatted']))}</b>",
    ]

    if trends.get("has_previous") and trends.get("revenue_delta_pct") is not None:
        sign = "+" if trends["revenue_delta_pct"] >= 0 else ""
        lines.append(f"• So với {esc(str(trends['previous_date']))}: <b>{sign}{trends['revenue_delta_pct']}%</b> doanh thu")

    lines.append(
        f"• Đơn trễ hẹn (&gt;{metrics['late_threshold_minutes']}p): <b>{metrics['late_orders_count']}</b> | Ticket chưa xử lý: <b>{metrics['open_tickets']}</b>"
    )

    top_svcs = metrics.get("top_5_services") or []
    if top_svcs:
        lines.append("\n<b>Top dịch vụ hôm nay:</b>")
        for idx, svc in enumerate(top_svcs[:5], start=1):
            lines.append(f"{idx}. {esc(str(svc['name']))}: <b>{svc['orders']}</b> đơn ({esc(str(svc['revenue_formatted']))})")

    late_sample = metrics.get("late_orders_sample") or []
    if late_sample:
        codes = ", ".join(f"#{esc(str(x['order_id']))} ({x['minutes_waiting']}p)" for x in late_sample)
        lines.append(f"\n⚠️ <b>Đơn trễ cần kiểm tra:</b> {codes}")

    if ai_insight:
        lines.append(f"\n🤖 <b>Nhận định AI:</b>\n{esc(ai_insight)}")

    reply_markup = {
        "inline_keyboard": [
            [{"text": "🔎 Xem chi tiết", "url": admin_url}],
        ]
    }
    return "\n".join(lines), reply_markup


def run_admin_daily_digest(
    *,
    db=None,
    now_dt: datetime.datetime | None = None,
    send_telegram: bool = True,
    http_post: Callable[[str, dict[str, str], dict[str, Any], float], dict[str, Any]] | None = None,
    telegram_sender: Callable[..., tuple[bool, str]] | None = None,
) -> dict[str, Any]:
    """Execute full daily digest: Query DB -> Save 30-day history -> Optional AI insight -> Send Admin Telegram."""
    own_db = db is None
    sess = models.SessionLocal() if own_db else db
    try:
        metrics = query_daily_digest_metrics(sess, now_dt=now_dt)
        prior_history = load_digest_history(sess)
        trends = compute_trend_deltas(metrics, prior_history)

        ai_insight, ai_status, used_model = generate_ai_digest_insight(metrics, trends, http_post=http_post)

        snapshot = {
            **metrics,
            "trends": trends,
            "ai_insight": ai_insight,
            "ai_status": ai_status,
        }
        saved_history = save_digest_snapshot(sess, snapshot)

        base_url = str(os.environ.get("APP_BASE_URL") or "https://dth206.vercel.app").strip().rstrip("/")
        admin_url = f"{base_url}/admin"
        msg_html, reply_markup = format_admin_digest_telegram_message(metrics, trends, ai_insight, admin_url=admin_url)

        tg_sent = False
        tg_detail = "skipped"
        if send_telegram:
            sender = telegram_sender
            if sender is None:
                from services.telegram_bot import send_telegram_msg
                sender = send_telegram_msg
            try:
                ok_flag, detail = sender(msg_html, reply_markup=reply_markup)
                tg_sent = bool(ok_flag)
                tg_detail = str(detail or "")
            except Exception as exc:
                tg_sent = False
                tg_detail = str(exc)

        return {
            "ok": True,
            "metrics": metrics,
            "trends": trends,
            "ai_insight": ai_insight,
            "ai_status": ai_status,
            "model": used_model,
            "history_count": len(saved_history),
            "telegram_sent": tg_sent,
            "telegram_detail": tg_detail,
            "message_preview": msg_html,
            "admin_url": admin_url,
        }
    finally:
        if own_db:
            sess.close()
