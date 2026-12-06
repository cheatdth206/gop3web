# -*- coding: utf-8 -*-
"""
Smart Pricing Advisor — Phân tích dữ liệu đơn hàng & lưu lượng 7 ngày gần nhất
để đề xuất tối ưu giá:
  1. lower_hook: Gói có lượt xem / đơn khởi tạo cao nhưng tỷ lệ chốt thấp -> gợi ý hạ giá mồi 5%–10%.
  2. raise_margin: Gói chốt mạnh & biên lãi còn dư địa -> gợi ý nhích giá nhẹ 5%–8% kèm ước tính tăng lãi ròng.
Ẩn hoàn toàn tên đối tác nội bộ trên mọi đầu ra.
"""

import json
import re
from datetime import timedelta

import models
from utils import format_currency_vnd, format_datetime_vn

PAID_ORDER_STATUSES = frozenset({"PAID", "PROCESSING", "COMPLETED", "DONE", "SUCCESS"})

_SERVICE_LABELS = {
    "chungsuc": "Chung Sức Liên Quân",
    "hotlike": "Tăng Độ Hot Liên Quân",
    "locket": "Locket Gold iOS",
    "mxh": "Dịch Vụ Mạng Xã Hội",
    "premium": "Chợ Premium",
    "bundle": "Gói Combo Ưu Đãi",
}

_INTERNAL_PARTNER_RE = re.compile(
    r"\b(?:autonhanh(?:\.com)?|tangtim(?:\.vn)?|tikwm(?:\.com)?|hotlike\.vn)\b",
    re.IGNORECASE,
)


def _sanitize_label(raw_text: str, fallback: str = "Gói dịch vụ") -> str:
    """Strip any internal partner brand names from package labels or advice text."""
    cleaned = _INTERNAL_PARTNER_RE.sub("", str(raw_text or ""))
    cleaned = re.sub(r"\s{2,}", " ", cleaned).strip(" -|:/")
    return cleaned or fallback


def _round_vnd_thousand(value: float, minimum: int = 1000) -> int:
    rounded = int(round(float(value) / 1000.0) * 1000)
    return max(minimum, rounded)


def _collect_tab_traffic(sess, cutoff_date_str: str) -> tuple[dict[str, int], int, int]:
    """
    Collect tab-level pageview counts from DailyTrafficStat (and PageVisit if available).
    Gracefully falls back to empty counters when traffic tables have no rows.
    """
    tab_views: dict[str, int] = {}
    total_pageviews = 0
    total_unique_visitors = 0

    try:
        rows = (
            sess.query(models.DailyTrafficStat)
            .filter(models.DailyTrafficStat.stat_date >= cutoff_date_str)
            .all()
        )
        for row in rows:
            total_pageviews += int(row.total_pageviews or 0)
            total_unique_visitors += int(row.unique_visitors or 0)
            try:
                tabs_map = json.loads(row.tabs_json or "{}")
            except Exception:
                tabs_map = {}
            if isinstance(tabs_map, dict):
                for tab_key, count_val in tabs_map.items():
                    tk = str(tab_key or "").strip().lower()
                    if not tk:
                        continue
                    try:
                        c_int = max(0, int(count_val or 0))
                    except (TypeError, ValueError):
                        c_int = 0
                    if c_int > 0:
                        tab_views[tk] = tab_views.get(tk, 0) + c_int
    except Exception:
        try:
            sess.rollback()
        except Exception:
            pass

    # Optional future PageVisit table support (silent fallback if model not present)
    page_visit_model = getattr(models, "PageVisit", None)
    if page_visit_model is not None:
        try:
            cutoff_dt = models.now_gmt7() - timedelta(days=7)
            pv_rows = sess.query(page_visit_model).all()
            for pv in pv_rows:
                dt_val = models._parse_dt_vn(getattr(pv, "created_at", None))
                if dt_val is not None and dt_val < cutoff_dt:
                    continue
                tab_name = str(
                    getattr(pv, "tab", None)
                    or getattr(pv, "service_type", None)
                    or ""
                ).strip().lower()
                if tab_name:
                    tab_views[tab_name] = tab_views.get(tab_name, 0) + 1
                total_pageviews += 1
        except Exception:
            try:
                sess.rollback()
            except Exception:
                pass

    return tab_views, total_pageviews, total_unique_visitors


def generate_pricing_advice(days: int = 7, db=None) -> dict:
    """
    Analyze orders & tab traffic over the last `days` days (default 7) and produce
    actionable pricing recommendations split into:
      - 'lower_hook': high interest/initiations + low conversion -> suggest 5%-10% hook cut
      - 'raise_margin': strong conversion + healthy margin headroom -> suggest 5%-8% bump
    """
    try:
        window_days = int(days or 7)
    except (TypeError, ValueError):
        window_days = 7
    window_days = max(1, min(90, window_days))

    now_dt = models.now_gmt7()
    cutoff_dt = now_dt - timedelta(days=window_days)
    cutoff_date_str = cutoff_dt.strftime("%Y-%m-%d")

    own_db = db is None
    sess = models.SessionLocal() if own_db else db
    try:
        all_orders = sess.query(models.Order).all()
        tab_views_map, total_pageviews, total_unique_visitors = _collect_tab_traffic(
            sess, cutoff_date_str
        )
    except Exception:
        try:
            sess.rollback()
        except Exception:
            pass
        raise
    finally:
        if own_db:
            sess.close()

    packages: dict[tuple[str, str], dict] = {}
    total_initiated = 0
    total_paid = 0
    total_revenue = 0
    total_cost = 0

    for order in all_orders:
        created_dt = models._parse_dt_vn(order.created_at)
        if created_dt is not None and created_dt < cutoff_dt:
            continue

        amount = int(order.amount or 0)
        oid_upper = str(order.order_id or "").strip().upper()
        # Skip 0đ free giftcode orders so pricing conversion & margins reflect paid demand
        if amount <= 0 or oid_upper.startswith("GC"):
            continue

        svc = str(order.service_type or "other").strip().lower() or "other"
        pkg_id = str(order.package_id or order.package_type or svc).strip()[:80]
        raw_name = str(order.package_name or pkg_id or _SERVICE_LABELS.get(svc, svc)).strip()
        pkg_name = _sanitize_label(raw_name, fallback=_SERVICE_LABELS.get(svc, "Gói dịch vụ"))

        status_up = str(order.status or "PENDING").strip().upper()
        is_paid = status_up in PAID_ORDER_STATUSES
        cost_val = max(0, int(order.cost_amount or 0))

        key = (svc, pkg_id.lower())
        bucket = packages.get(key)
        if bucket is None:
            bucket = {
                "service_type": svc,
                "service_label": _SERVICE_LABELS.get(svc, svc.upper()),
                "package_id": pkg_id,
                "package_name": pkg_name,
                "initiated_orders": 0,
                "paid_orders": 0,
                "sum_all_amount": 0,
                "paid_revenue": 0,
                "paid_cost": 0,
            }
            packages[key] = bucket

        bucket["initiated_orders"] += 1
        bucket["sum_all_amount"] += amount
        total_initiated += 1

        if is_paid:
            bucket["paid_orders"] += 1
            bucket["paid_revenue"] += amount
            bucket["paid_cost"] += cost_val
            total_paid += 1
            total_revenue += amount
            total_cost += cost_val

    recommendations: list[dict] = []
    services_with_recs: set[str] = set()

    for bucket in packages.values():
        svc = bucket["service_type"]
        init_cnt = bucket["initiated_orders"]
        paid_cnt = bucket["paid_orders"]
        unpaid_cnt = max(0, init_cnt - paid_cnt)
        conv_rate = round((paid_cnt / init_cnt) * 100.0, 1) if init_cnt > 0 else 0.0
        paid_rev = bucket["paid_revenue"]
        paid_cost = bucket["paid_cost"]

        avg_price = (
            int(round(paid_rev / paid_cnt))
            if paid_cnt > 0
            else int(round(bucket["sum_all_amount"] / init_cnt))
        )
        avg_cost = int(round(paid_cost / paid_cnt)) if paid_cnt > 0 else 0
        margin_pct = (
            round(((paid_rev - paid_cost) / paid_rev) * 100.0, 1)
            if paid_rev > 0
            else None
        )
        tab_views = int(tab_views_map.get(svc, 0))

        # Group 1: lower_hook — High initiations/views but poor checkout conversion
        is_lower_hook = (
            (init_cnt >= 3 and conv_rate < 40.0)
            or (tab_views >= 50 and init_cnt >= 2 and paid_cnt <= 1 and conv_rate < 45.0)
        )
        if is_lower_hook:
            if conv_rate < 20.0:
                change_pct = -10
            elif conv_rate < 30.0:
                change_pct = -8
            else:
                change_pct = -5

            suggested_price = _round_vnd_thousand(avg_price * (1.0 + change_pct / 100.0))
            if avg_price >= 2000 and suggested_price >= avg_price:
                suggested_price = max(1000, avg_price - 1000)

            est_recovered = max(1, int(round(unpaid_cnt * 0.30)))
            est_unit_profit = max(1000, suggested_price - avg_cost) if avg_cost > 0 else int(round(suggested_price * 0.35))
            est_profit_delta = est_recovered * est_unit_profit
            priority = "high" if (init_cnt >= 6 or conv_rate < 20.0) else "medium"

            recommendations.append({
                "action_type": "lower_hook",
                "action_label": "Hạ giá mồi kích chốt",
                "priority": priority,
                "service_type": svc,
                "service_label": bucket["service_label"],
                "package_id": bucket["package_id"],
                "package_name": bucket["package_name"],
                "current_avg_price": avg_price,
                "current_avg_price_formatted": format_currency_vnd(avg_price),
                "suggested_price": suggested_price,
                "suggested_price_formatted": format_currency_vnd(suggested_price),
                "suggested_change_pct": change_pct,
                "initiated_orders": init_cnt,
                "paid_orders": paid_cnt,
                "conversion_rate": conv_rate,
                "margin_pct": margin_pct,
                "tab_views": tab_views,
                "paid_revenue": paid_rev,
                "estimated_profit_delta": est_profit_delta,
                "estimated_profit_delta_formatted": f"+{format_currency_vnd(est_profit_delta)}",
                "headline": (
                    f"Hạ giá mồi {abs(change_pct)}% cho {bucket['package_name']} "
                    f"(chốt {paid_cnt}/{init_cnt} đơn — {conv_rate}%)"
                ),
                "reason": (
                    f"Trong {window_days} ngày qua có {init_cnt} đơn khởi tạo"
                    + (f" và {tab_views} lượt xem tab" if tab_views > 0 else "")
                    + f" nhưng chỉ chốt {paid_cnt} đơn ({conv_rate}%). "
                    f"Giảm nhẹ về {format_currency_vnd(suggested_price)} hoặc mở thêm gói khởi điểm nhỏ sẽ kéo tỷ lệ chuyển đổi."
                ),
                "action_hint": (
                    f"Thử giảm {abs(change_pct)}% ({format_currency_vnd(avg_price)} -> "
                    f"{format_currency_vnd(suggested_price)}) hoặc bổ sung gói dùng thử giá thấp."
                ),
            })
            services_with_recs.add(svc)
            continue

        # Group 2: raise_margin — Strong conversion & room to grow net margin
        is_raise_margin = (
            paid_cnt >= 3
            and conv_rate >= 65.0
            and (margin_pct is None or margin_pct < 75.0)
        )
        if is_raise_margin:
            if conv_rate >= 80.0 and (margin_pct is None or margin_pct < 45.0):
                change_pct = 8
            elif conv_rate >= 75.0:
                change_pct = 6
            else:
                change_pct = 5

            suggested_price = _round_vnd_thousand(avg_price * (1.0 + change_pct / 100.0))
            if suggested_price <= avg_price:
                suggested_price = avg_price + 1000

            # Conservative 90% retention estimate on small 5%-8% price lift
            est_profit_delta = max(
                1000,
                int(round(paid_cnt * (suggested_price - avg_price) * 0.90)),
            )
            priority = "high" if (paid_cnt >= 8 or paid_rev >= 500000) else "medium"
            margin_text = f"{margin_pct}%" if margin_pct is not None else "chưa ghi nhận giá vốn"

            recommendations.append({
                "action_type": "raise_margin",
                "action_label": "Nhích giá tối ưu biên lãi",
                "priority": priority,
                "service_type": svc,
                "service_label": bucket["service_label"],
                "package_id": bucket["package_id"],
                "package_name": bucket["package_name"],
                "current_avg_price": avg_price,
                "current_avg_price_formatted": format_currency_vnd(avg_price),
                "suggested_price": suggested_price,
                "suggested_price_formatted": format_currency_vnd(suggested_price),
                "suggested_change_pct": change_pct,
                "initiated_orders": init_cnt,
                "paid_orders": paid_cnt,
                "conversion_rate": conv_rate,
                "margin_pct": margin_pct,
                "tab_views": tab_views,
                "paid_revenue": paid_rev,
                "estimated_profit_delta": est_profit_delta,
                "estimated_profit_delta_formatted": f"+{format_currency_vnd(est_profit_delta)}",
                "headline": (
                    f"Nhích giá +{change_pct}% cho {bucket['package_name']} "
                    f"(tỷ lệ chốt {conv_rate}%, ước tính +{format_currency_vnd(est_profit_delta)}/{window_days} ngày)"
                ),
                "reason": (
                    f"Gói đang chốt mạnh {paid_cnt}/{init_cnt} đơn ({conv_rate}%), "
                    f"biên lãi hiện tại {margin_text}. Nhích nhẹ {change_pct}% lên "
                    f"{format_currency_vnd(suggested_price)} giúp tăng thêm khoảng "
                    f"{format_currency_vnd(est_profit_delta)} lãi ròng mỗi {window_days} ngày."
                ),
                "action_hint": (
                    f"Điều chỉnh giá {format_currency_vnd(avg_price)} -> "
                    f"{format_currency_vnd(suggested_price)} (+{change_pct}%) và theo dõi tỷ lệ chốt 3 ngày."
                ),
            })
            services_with_recs.add(svc)

    # Traffic-only fallback: high tab views in DailyTrafficStat but zero orders in window
    for svc_key, views_cnt in sorted(tab_views_map.items(), key=lambda kv: kv[1], reverse=True):
        if views_cnt < 80 or svc_key in services_with_recs:
            continue
        if svc_key not in _SERVICE_LABELS:
            continue
        has_paid_in_svc = any(
            b["service_type"] == svc_key and b["paid_orders"] > 0 for b in packages.values()
        )
        if has_paid_in_svc:
            continue
        svc_label = _SERVICE_LABELS[svc_key]
        recommendations.append({
            "action_type": "lower_hook",
            "action_label": "Tạo gói mồi giá thấp",
            "priority": "medium",
            "service_type": svc_key,
            "service_label": svc_label,
            "package_id": f"{svc_key}_starter",
            "package_name": svc_label,
            "current_avg_price": 0,
            "current_avg_price_formatted": "—",
            "suggested_price": 0,
            "suggested_price_formatted": "Giảm 5%–10% / gói khởi điểm",
            "suggested_change_pct": -10,
            "initiated_orders": 0,
            "paid_orders": 0,
            "conversion_rate": 0.0,
            "margin_pct": None,
            "tab_views": views_cnt,
            "paid_revenue": 0,
            "estimated_profit_delta": 0,
            "estimated_profit_delta_formatted": "Tăng đơn mới",
            "headline": f"Tab {svc_label} có {views_cnt} lượt xem nhưng chưa phát sinh đơn chốt",
            "reason": (
                f"Trong {window_days} ngày qua tab {svc_label} thu hút {views_cnt} lượt xem "
                "nhưng chưa có đơn thanh toán. Nên hạ giá mồi 5%–10% hoặc mở gói trải nghiệm khởi điểm thấp."
            ),
            "action_hint": "Tạo gói mồi giá thấp hoặc ưu đãi combo để chuyển đổi lượt xem thành đơn đầu tiên.",
        })

    priority_rank = {"high": 0, "medium": 1, "low": 2}
    recommendations.sort(
        key=lambda r: (
            priority_rank.get(r.get("priority", "medium"), 1),
            -int(r.get("estimated_profit_delta") or 0),
            -int(r.get("initiated_orders") or 0),
        )
    )

    overall_conv = round((total_paid / total_initiated) * 100.0, 1) if total_initiated > 0 else 0.0
    overall_margin = (
        round(((total_revenue - total_cost) / total_revenue) * 100.0, 1)
        if total_revenue > 0
        else 0.0
    )
    lower_hook_count = sum(1 for r in recommendations if r["action_type"] == "lower_hook")
    raise_margin_count = sum(1 for r in recommendations if r["action_type"] == "raise_margin")
    est_total_uplift = sum(int(r.get("estimated_profit_delta") or 0) for r in recommendations)

    return {
        "window_days": window_days,
        "analyzed_packages": len(packages),
        "summary_metrics": {
            "total_orders_initiated": total_initiated,
            "total_orders_paid": total_paid,
            "overall_conversion_rate": overall_conv,
            "total_revenue": total_revenue,
            "total_revenue_formatted": format_currency_vnd(total_revenue),
            "total_cost": total_cost,
            "total_profit": total_revenue - total_cost,
            "total_profit_formatted": format_currency_vnd(total_revenue - total_cost),
            "overall_margin_pct": overall_margin,
            "total_pageviews": total_pageviews,
            "total_unique_visitors": total_unique_visitors,
            "lower_hook_count": lower_hook_count,
            "raise_margin_count": raise_margin_count,
            "estimated_profit_uplift": est_total_uplift,
            "estimated_profit_uplift_formatted": format_currency_vnd(est_total_uplift),
        },
        "recommendations": recommendations,
        "generated_at": format_datetime_vn(now_dt),
        "generated_at_iso": models._dt_to_iso(now_dt),
    }
