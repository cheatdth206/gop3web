# -*- coding: utf-8 -*-
"""
Cluster 5 — Executive Brief (`/report`) & Luxury 1080×1350 Visual KPI Card (`/kpi`).
  - `build_daily_executive_brief(db)`: Today's Revenue, Real Net Profit, VietQR Conversion Rate,
    Top 3 Services, Partner Wallet Balances, pending/open tickets/unmatched bank counts + Telegram HTML.
  - `render_luxury_kpi_card_png(db)`: Pillow (PIL) 1080×1350 Quiet Luxury Obsidian/Champagne Gold card
    with a live 7-day revenue bar chart.
  - `send_admin_executive_brief_telegram()` & `send_admin_kpi_card_telegram()` (multipart `sendPhoto`).
"""

from __future__ import annotations

import html
import io
import logging
import os
from datetime import timedelta

try:
    from PIL import Image, ImageDraw, ImageFont
except ImportError:
    Image = None
    ImageDraw = None
    ImageFont = None

import models
from config_manager import config_manager
from utils import format_currency_vnd, now_gmt7

logger = logging.getLogger("admin_executive_kpi")

_PAID_STATUSES = ("PAID", "PROCESSING", "COMPLETED", "DONE", "SUCCESS")
_SVC_LABELS = {
    "chungsuc": "Chung Sức LQ",
    "hotlike": "Tăng Hot LQ",
    "locket": "Locket Gold",
    "mxh": "Mạng Xã Hội",
    "premium": "Chợ Premium",
    "bundle": "Combo Ưu Đãi",
}


def _to_vn_date(dt_val):
    if dt_val is None:
        return None
    try:
        if dt_val.tzinfo is None:
            return dt_val.replace(tzinfo=models.VN_TZ).date()
        return dt_val.astimezone(models.VN_TZ).date()
    except Exception:
        return None


def _get_partner_balances_snapshot() -> dict:
    """Safely read cached/live partner wallet balances without ever crashing."""
    out = {"autonhanh": None, "tangtim": None}
    try:
        cfg = config_manager.load_config() or {}
        bal_cache = cfg.get("partner_balances") if isinstance(cfg.get("partner_balances"), dict) else {}
        if bal_cache.get("autonhanh") is not None:
            out["autonhanh"] = bal_cache.get("autonhanh")
        if bal_cache.get("tangtim") is not None:
            out["tangtim"] = bal_cache.get("tangtim")
    except Exception:
        pass
    return out


def build_daily_executive_brief(db=None) -> dict:
    """Compute live KPI metrics + 7-day series + Telegram HTML executive summary."""
    own_db = db is None
    sess = models.SessionLocal() if own_db else db
    try:
        now_dt = now_gmt7()
        today = now_dt.date()
        start_7d = today - timedelta(days=6)
        day_buckets = {start_7d + timedelta(days=i): 0 for i in range(7)}

        # Scan recent orders (last 10 days) for today's KPIs + 7-day chart
        cutoff_dt = now_dt - timedelta(days=10)
        recent_orders = (
            sess.query(models.Order)
            .filter(models.Order.created_at >= cutoff_dt)
            .all()
        )

        created_today = 0
        paid_today = 0
        today_revenue = 0
        today_cost = 0
        svc_rev_today: dict[str, int] = {}
        svc_cnt_today: dict[str, int] = {}

        for o in recent_orders:
            odate = _to_vn_date(o.created_at)
            st = str(o.status or "").upper()
            amt = int(o.amount or 0)
            cost = int(getattr(o, "cost_amount", 0) or 0)
            is_paid = st in _PAID_STATUSES

            if odate == today:
                created_today += 1
                if is_paid:
                    paid_today += 1
                    today_revenue += amt
                    today_cost += cost
                    sk = str(o.service_type or "mxh").strip().lower()
                    svc_rev_today[sk] = svc_rev_today.get(sk, 0) + amt
                    svc_cnt_today[sk] = svc_cnt_today.get(sk, 0) + 1

            if is_paid and odate in day_buckets:
                day_buckets[odate] += amt

        today_profit = today_revenue - today_cost
        conv_rate = round((paid_today * 100.0 / created_today), 1) if created_today > 0 else 0.0

        top_services = sorted(
            [
                {
                    "service_type": k,
                    "label": _SVC_LABELS.get(k, k.title()),
                    "revenue": v,
                    "revenue_formatted": format_currency_vnd(v),
                    "count": svc_cnt_today.get(k, 0),
                }
                for k, v in svc_rev_today.items()
            ],
            key=lambda x: x["revenue"],
            reverse=True,
        )[:3]

        pending_orders = sess.query(models.Order).filter(models.Order.status == "PENDING").count()
        unmatched_bank = (
            sess.query(models.UnmatchedTransaction)
            .filter(models.UnmatchedTransaction.status == "PENDING")
            .count()
            if hasattr(models, "UnmatchedTransaction")
            else 0
        )
        open_tickets = (
            sess.query(models.SupportTicket)
            .filter(models.SupportTicket.status == "OPEN")
            .count()
            if hasattr(models, "SupportTicket")
            else 0
        )

        balances = _get_partner_balances_snapshot()
        series_7d = [
            {"date": d.strftime("%d/%m"), "iso": d.isoformat(), "revenue": day_buckets[d]}
            for d in sorted(day_buckets.keys())
        ]

        lines = [
            "📊 <b>BÁO CÁO ĐIỀU HÀNH NGÀY — DTHUB EXECUTIVE BRIEF</b>",
            f"🕒 <i>{html.escape(now_dt.strftime('%d/%m/%Y %H:%M'))} (GMT+7)</i>",
            "━━━━━━━━━━━━━━━━━━",
            f"💰 <b>Doanh thu hôm nay:</b> {html.escape(format_currency_vnd(today_revenue))}",
            f"📈 <b>Lãi ròng thực tế:</b> {html.escape(format_currency_vnd(today_profit))}",
            f"⚡ <b>Tỷ lệ chuyển đổi VietQR:</b> {conv_rate}% ({paid_today}/{created_today} đơn đã TT)",
            "━━━━━━━━━━━━━━━━━━",
            "🏆 <b>Top 3 dịch vụ hôm nay:</b>",
        ]
        if top_services:
            for idx, item in enumerate(top_services, start=1):
                lines.append(
                    f"  {idx}. {html.escape(item['label'])}: <b>{html.escape(item['revenue_formatted'])}</b> ({item['count']} đơn)"
                )
        else:
            lines.append("  • Chưa phát sinh đơn thanh toán mới trong ngày.")

        an_bal = format_currency_vnd(int(balances["autonhanh"])) if isinstance(balances.get("autonhanh"), (int, float)) else "Chưa đồng bộ"
        tt_bal = format_currency_vnd(int(balances["tangtim"])) if isinstance(balances.get("tangtim"), (int, float)) else "Chưa đồng bộ"
        lines.extend([
            "━━━━━━━━━━━━━━━━━━",
            f"💳 <b>Ví nguồn AutoNhanh:</b> {html.escape(str(an_bal))} | <b>TangTim:</b> {html.escape(str(tt_bal))}",
            f"⏳ <b>Đơn chờ TT:</b> {pending_orders} | 🎫 <b>Ticket mở:</b> {open_tickets} | ⚠️ <b>Bank lệch:</b> {unmatched_bank}",
        ])

        return {
            "ok": True,
            "generated_at": now_dt.strftime("%d/%m/%Y %H:%M"),
            "today_revenue": today_revenue,
            "today_revenue_formatted": format_currency_vnd(today_revenue),
            "today_cost": today_cost,
            "today_profit": today_profit,
            "today_profit_formatted": format_currency_vnd(today_profit),
            "created_today": created_today,
            "paid_today": paid_today,
            "conversion_rate_pct": conv_rate,
            "top_services": top_services,
            "partner_balances": balances,
            "pending_orders": pending_orders,
            "open_tickets": open_tickets,
            "unmatched_bank": unmatched_bank,
            "series_7d": series_7d,
            "html_text": "\n".join(lines),
        }
    except Exception:
        try:
            sess.rollback()
        except Exception:
            pass
        raise
    finally:
        if own_db:
            sess.close()


def _load_font(size: int, bold: bool = False):
    candidates = (
        [
            "C:/Windows/Fonts/segoeuib.ttf",
            "C:/Windows/Fonts/arialbd.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        ]
        if bold
        else [
            "C:/Windows/Fonts/segoeui.ttf",
            "C:/Windows/Fonts/arial.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
        ]
    )
    for path in candidates:
        if os.path.exists(path):
            try:
                return ImageFont.truetype(path, size=size)
            except Exception:
                continue
    return ImageFont.load_default()


def render_luxury_kpi_card_png(db=None, brief: dict | None = None) -> bytes:
    """
    Render a 1080×1350 Quiet Luxury KPI Card PNG:
      - Obsidian background (#0B0B0B), Elevated Frame (#141414), Champagne Gold (#C5A059 / #D8B979)
      - Today's Revenue, Net Profit, VietQR Conversion Rate, Operations Health, and 7-day bar chart.
    """
    if Image is None or ImageDraw is None or ImageFont is None:
        raise RuntimeError("Pillow (PIL) không khả dụng trong môi trường serverless gọn nhẹ.")
    if brief is None:
        brief = build_daily_executive_brief(db=db)
    W, H = 1080, 1350
    bg = (11, 11, 11)
    card_bg = (20, 20, 22)
    cell_bg = (28, 28, 31)
    gold = (197, 160, 89)
    gold_hi = (216, 185, 121)
    ink = (250, 249, 246)
    muted = (161, 161, 170)
    green = (52, 211, 153)
    border = (62, 54, 38)

    img = Image.new("RGB", (W, H), bg)
    draw = ImageDraw.Draw(img)

    # Outer double metallic Quiet Luxury frame
    draw.rounded_rectangle([42, 42, W - 42, H - 42], radius=44, fill=card_bg, outline=gold, width=3)
    draw.rounded_rectangle([54, 54, W - 54, H - 54], radius=36, outline=border, width=1)

    f_eyebrow = _load_font(24, bold=True)
    f_title = _load_font(52, bold=True)
    f_sub = _load_font(26, bold=False)
    f_hero_lbl = _load_font(24, bold=True)
    f_hero_num = _load_font(86, bold=True)
    f_kpi_lbl = _load_font(22, bold=False)
    f_kpi_val = _load_font(40, bold=True)
    f_small = _load_font(22, bold=False)
    f_small_b = _load_font(24, bold=True)

    # Header badge & timestamp
    draw.rounded_rectangle([92, 96, 452, 148], radius=26, fill=(36, 30, 19), outline=gold, width=2)
    draw.text((120, 108), "DTHUB EXECUTIVE KPI", fill=gold_hi, font=f_eyebrow)
    draw.text((W - 92, 108), f"{brief['generated_at']} GMT+7", fill=muted, font=f_small, anchor="ra")

    draw.text((92, 182), "Daily Revenue & Profit", fill=ink, font=f_title)
    draw.text((92, 250), "Bao cao dieu hanh tu dong — Quiet Luxury Snapshot", fill=muted, font=f_sub)

    # Hero Revenue Vault
    draw.rounded_rectangle([92, 316, W - 92, 540], radius=28, fill=cell_bg, outline=gold, width=2)
    draw.text((130, 348), "DOANH THU HOM NAY (VIETQR + VOUCHER)", fill=gold_hi, font=f_hero_lbl)
    draw.text((130, 396), brief["today_revenue_formatted"], fill=ink, font=f_hero_num)

    # 3 KPI Tiles Row
    tile_y1, tile_y2 = 576, 742
    tile_w = (W - 184 - 36) // 3
    tiles = [
        ("LAI RONG THUC TE", brief["today_profit_formatted"], green),
        ("CHUYEN DOI VIETQR", f"{brief['conversion_rate_pct']}%", gold_hi),
        ("DON DA THANH TOAN", f"{brief['paid_today']} / {brief['created_today']}", ink),
    ]
    for i, (lbl, val, col) in enumerate(tiles):
        tx1 = 92 + i * (tile_w + 18)
        tx2 = tx1 + tile_w
        draw.rounded_rectangle([tx1, tile_y1, tx2, tile_y2], radius=22, fill=cell_bg, outline=border, width=2)
        draw.text((tx1 + 22, tile_y1 + 26), lbl, fill=muted, font=f_kpi_lbl)
        draw.text((tx1 + 22, tile_y1 + 78), val, fill=col, font=f_kpi_val)

    # 7-Day Revenue Bar Chart Container
    ch_x1, ch_y1, ch_x2, ch_y2 = 92, 778, W - 92, 1136
    draw.rounded_rectangle([ch_x1, ch_y1, ch_x2, ch_y2], radius=26, fill=cell_bg, outline=border, width=2)
    draw.text((ch_x1 + 28, ch_y1 + 24), "BIEU DO DOANH THU 7 NGAY GAN NHAT", fill=gold_hi, font=f_small_b)

    series = brief["series_7d"]
    max_rev = max([s["revenue"] for s in series] + [10000])
    plot_left = ch_x1 + 42
    plot_right = ch_x2 - 42
    plot_top = ch_y1 + 88
    plot_bottom = ch_y2 - 64
    plot_h = max(40, plot_bottom - plot_top)
    slot_w = (plot_right - plot_left) / max(1, len(series))
    bar_w = int(slot_w * 0.56)

    # Baseline hairline
    draw.line([(plot_left, plot_bottom), (plot_right, plot_bottom)], fill=(65, 65, 72), width=2)

    for idx, pt in enumerate(series):
        cx = int(plot_left + idx * slot_w + slot_w / 2)
        rev = int(pt["revenue"] or 0)
        bh = int((rev / float(max_rev)) * (plot_h - 18)) if rev > 0 else 8
        bh = max(8, bh)
        bx1 = cx - bar_w // 2
        bx2 = cx + bar_w // 2
        by1 = plot_bottom - bh
        is_today = idx == len(series) - 1
        bar_col = gold_hi if is_today else (105, 86, 52)
        draw.rounded_rectangle([bx1, by1, bx2, plot_bottom], radius=10, fill=bar_col)
        draw.text((cx, plot_bottom + 14), pt["date"], fill=ink if is_today else muted, font=f_small, anchor="ma")
        if rev > 0:
            short_k = f"{int(round(rev / 1000))}k" if rev >= 1000 else str(rev)
            draw.text((cx, by1 - 8), short_k, fill=gold_hi if is_today else muted, font=f_small, anchor="md")

    # Bottom Operations Strip
    foot_y1, foot_y2 = 1170, 1268
    draw.rounded_rectangle([92, foot_y1, W - 92, foot_y2], radius=22, fill=(24, 24, 27), outline=border, width=1)
    ops_line = (
        f"Cho TT: {brief['pending_orders']}   |   "
        f"Ticket Mo: {brief['open_tickets']}   |   "
        f"Bank Lech: {brief['unmatched_bank']}"
    )
    draw.text((W // 2, (foot_y1 + foot_y2) // 2), ops_line, fill=ink, font=f_small_b, anchor="mm")

    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    return buf.getvalue()


def send_admin_executive_brief_telegram(chat_id: str | None = None, db=None) -> dict:
    """Send `/report` executive HTML summary to Admin Telegram Bot."""
    brief = build_daily_executive_brief(db=db)
    try:
        if chat_id:
            from services.telegram_admin_bot import tg_send_message
            res = tg_send_message(chat_id, brief["html_text"])
            sent_ok = bool(res.get("ok"))
        else:
            from services.telegram_bot import send_telegram_msg
            sent_ok = bool(send_telegram_msg(brief["html_text"]))
        return {"ok": sent_ok, "sent": sent_ok, "brief": brief}
    except Exception as exc:
        logger.warning("[send_admin_executive_brief_telegram error] %s", exc)
        return {"ok": False, "sent": False, "error": str(exc), "brief": brief}


def send_admin_kpi_card_telegram(chat_id: str | None = None, db=None) -> dict:
    """Render 1080×1350 KPI PNG and upload to Admin Telegram Bot via multipart `sendPhoto`."""
    brief = build_daily_executive_brief(db=db)
    png_bytes = render_luxury_kpi_card_png(db=db, brief=brief)
    caption = (
        f"📸 <b>DTHUB EXECUTIVE KPI CARD</b> ({html.escape(str(brief.get('generated_at', '')))})\n"
        f"• Doanh thu hôm nay: <b>{html.escape(str(brief.get('today_revenue_formatted', '0đ')))}</b>\n"
        f"• Lãi ròng thực tế: <b>{html.escape(str(brief.get('today_profit_formatted', '0đ')))}</b>\n"
        f"• Chuyển đổi VietQR: <b>{html.escape(str(brief.get('conversion_rate_pct', 0)))}%</b>"
    )
    try:
        from services.telegram_admin_bot import tg_api_call
        from services.telegram_bot import get_telegram_config

        target_chat = str(chat_id or "").strip()
        if not target_chat:
            _tok, default_cid = get_telegram_config()
            target_chat = str(default_cid or "").strip()
        if not target_chat:
            return {"ok": False, "sent": False, "error": "Chưa cấu hình TELEGRAM_CHAT_ID.", "png_size": len(png_bytes)}

        res = tg_api_call(
            "sendPhoto",
            payload={"chat_id": target_chat, "caption": caption[:1020], "parse_mode": "HTML"},
            files={"photo": ("dthub_kpi_card.png", png_bytes, "image/png")},
            timeout=15,
        )
        ok = bool(res.get("ok"))
        return {"ok": ok, "sent": ok, "png_size": len(png_bytes), "error": "" if ok else str(res.get("description") or "sendPhoto failed")}
    except Exception as exc:
        logger.warning("[send_admin_kpi_card_telegram error] %s", exc)
        return {"ok": False, "sent": False, "error": str(exc), "png_size": len(png_bytes)}
