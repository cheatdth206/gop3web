# -*- coding: utf-8 -*-
"""
Cluster 5 — Executive Brief (`/report`) & Luxury 1080×1350 Visual KPI Card (`/kpi`).
  - `build_daily_executive_brief(db)`: Today's Revenue, Real Net Profit, VietQR Conversion Rate,
    Top 3 Services, Partner Wallet Balances, pending/open tickets/unmatched bank counts + Telegram HTML.
  - `render_luxury_kpi_card_png(db)`: Pillow (PIL) 1080×1350 Quiet Luxury Obsidian/Champagne Gold card
    with bundled Vietnamese-capable fonts (`private_assets/fonts/`) and a pure-Python (`zlib` + `struct`)
    1080×1350 PNG fallback if Pillow is unavailable or fails.
  - `send_admin_executive_brief_telegram()` & `send_admin_kpi_card_telegram()` (multipart `sendPhoto`
    with Telegram HTML brief fallback).
"""

from __future__ import annotations

import html
import io
import logging
import os
import re
import struct
import unicodedata
import zlib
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

_BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_BUNDLED_FONTS_DIR = os.path.join(_BASE_DIR, "private_assets", "fonts")

_PAID_STATUSES = models.PAID_STATUSES
_SVC_LABELS = {
    "chungsuc": "Chung Sức LQ",
    "hotlike": "Tăng Hot LQ",
    "locket": "Locket Gold",
    "mxh": "Mạng Xã Hội",
    "premium": "Chợ Premium",
    "bundle": "Combo Ưu Đãi",
    "digital_stock": "Kho Số",
}


def _profit_text(bucket: dict) -> str:
    """Profit label that never presents an incomplete figure as the final one."""
    unknown = int(bucket.get("unknown_cost_orders") or 0)
    if unknown:
        return f"Chưa đủ giá vốn (thiếu {unknown} đơn)"
    return format_currency_vnd(int(bucket.get("real_net_profit") or 0))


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
            .filter((models.Order.created_at >= cutoff_dt) | (models.Order.paid_at >= cutoff_dt))
            .all()
        )

        created_today = 0
        paid_today = 0

        from config_manager import config_manager
        cost_cfg = config_manager.load_config() or {}
        for o in recent_orders:
            odate = _to_vn_date(o.created_at)
            st = str(o.status or "").upper()
            is_paid = st in _PAID_STATUSES

            if odate == today:
                created_today += 1
                if is_paid:
                    paid_today += 1  # of the orders created today, for the conversion rate

            paid_date = _to_vn_date(o.paid_at or o.created_at)
            if is_paid and paid_date in day_buckets:
                day_buckets[paid_date] += models.extract_order_financials(o, cfg=cost_cfg)["cash_paid_amount"]

        canonical = models.get_profit_summary(sess, cfg=cost_cfg)["today"]
        today_revenue = int(canonical["cash_revenue"])
        today_cost = int(canonical["cost"])
        today_profit = canonical["real_net_profit"]
        today_profit_text = _profit_text(canonical)
        svc_rev_today = {name: int(item["cash_revenue"]) for name, item in canonical["by_service"].items() if item["orders"]}
        svc_cnt_today = {name: int(item["orders"]) for name, item in canonical["by_service"].items() if item["orders"]}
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
            f"📈 <b>Lãi ròng thực tế:</b> {html.escape(today_profit_text)}",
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
            "today_profit_formatted": today_profit_text,
            "known_cost_net_profit": canonical["known_cost_net_profit"],
            "unknown_cost_orders": canonical["unknown_cost_orders"],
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


def _ascii_vi(text: str) -> str:
    """Fold Vietnamese diacritics cleanly to ASCII when TrueType fonts are unavailable."""
    raw = str(text or "").replace("đ", "d").replace("Đ", "D").replace("₫", "d").replace("—", "-")
    norm = unicodedata.normalize("NFKD", raw)
    return "".join(ch for ch in norm if not unicodedata.combining(ch))


def _empty_brief() -> dict:
    """Safe zeroed executive brief used when live DB metrics cannot be loaded."""
    now_dt = now_gmt7()
    today = now_dt.date()
    series_7d = [
        {"date": (today - timedelta(days=6 - i)).strftime("%d/%m"), "iso": (today - timedelta(days=6 - i)).isoformat(), "revenue": 0}
        for i in range(7)
    ]
    ts = now_dt.strftime("%d/%m/%Y %H:%M")
    html_text = "\n".join([
        "📊 <b>BÁO CÁO ĐIỀU HÀNH NGÀY — DTHUB EXECUTIVE BRIEF</b>",
        f"🕒 <i>{html.escape(ts)} (GMT+7)</i>",
        "━━━━━━━━━━━━━━━━━━",
        "💰 <b>Doanh thu hôm nay:</b> 0đ",
        "📈 <b>Lãi ròng thực tế:</b> 0đ",
        "⚡ <b>Tỷ lệ chuyển đổi VietQR:</b> 0.0% (0/0 đơn đã TT)",
        "⏳ <b>Đơn chờ TT:</b> 0 | 🎫 <b>Ticket mở:</b> 0 | ⚠️ <b>Bank lệch:</b> 0",
    ])
    return {
        "ok": True,
        "generated_at": ts,
        "today_revenue": 0,
        "today_revenue_formatted": "0đ",
        "today_cost": 0,
        "today_profit": 0,
        "today_profit_formatted": "0đ",
        "known_cost_net_profit": 0,
        "unknown_cost_orders": 0,
        "created_today": 0,
        "paid_today": 0,
        "conversion_rate_pct": 0.0,
        "top_services": [],
        "partner_balances": {"autonhanh": None, "tangtim": None},
        "pending_orders": 0,
        "open_tickets": 0,
        "unmatched_bank": 0,
        "series_7d": series_7d,
        "html_text": html_text,
    }


def _ensure_brief(db=None, brief: dict | None = None) -> dict:
    base = _empty_brief()
    if brief is None:
        try:
            brief = build_daily_executive_brief(db=db)
        except Exception as exc:
            logger.warning("[_ensure_brief fallback] %s", exc)
            return base
    if isinstance(brief, dict):
        merged = dict(base)
        merged.update({k: v for k, v in brief.items() if v is not None})
        if not isinstance(merged.get("series_7d"), list) or not merged["series_7d"]:
            merged["series_7d"] = base["series_7d"]
        return merged
    return base


def build_kpi_fallback_text(brief: dict) -> str:
    """Convert Telegram HTML brief into clean plain text for API fallback responses."""
    raw = str((brief or {}).get("html_text") or "")
    if not raw:
        b = _ensure_brief(brief=brief)
        return (
            f"DTHUB EXECUTIVE KPI ({b['generated_at']} GMT+7)\n"
            f"Doanh thu hom nay: {b['today_revenue_formatted']}\n"
            f"Lai rong thuc te: {b['today_profit_formatted']}\n"
            f"Chuyen doi VietQR: {b['conversion_rate_pct']}% ({b['paid_today']}/{b['created_today']})\n"
            f"Cho TT: {b['pending_orders']} | Ticket Mo: {b['open_tickets']} | Bank Lech: {b['unmatched_bank']}"
        )
    plain = re.sub(r"<[^>]+>", "", raw)
    return html.unescape(plain).strip()


def _font_candidates(bold: bool = False) -> list[str]:
    if bold:
        return [
            os.path.join(_BUNDLED_FONTS_DIR, "DejaVuSans-Bold.ttf"),
            os.path.join(_BUNDLED_FONTS_DIR, "DejaVuSans.ttf"),
            "C:/Windows/Fonts/segoeuib.ttf",
            "C:/Windows/Fonts/arialbd.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        ]
    return [
        os.path.join(_BUNDLED_FONTS_DIR, "DejaVuSans.ttf"),
        os.path.join(_BUNDLED_FONTS_DIR, "DejaVuSans-Bold.ttf"),
        "C:/Windows/Fonts/segoeui.ttf",
        "C:/Windows/Fonts/arial.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    ]


def _load_font_with_flag(size: int, bold: bool = False) -> tuple[object | None, bool]:
    """Load TrueType font (bundled private_assets/fonts first), returning `(font, has_ttf)`."""
    if ImageFont is None:
        return None, False
    for path in _font_candidates(bold=bold):
        if os.path.exists(path):
            try:
                return ImageFont.truetype(path, size=size), True
            except Exception:
                continue
    try:
        return ImageFont.load_default(size=size), False
    except TypeError:
        return ImageFont.load_default(), False


def _load_font(size: int, bold: bool = False):
    font, _has_ttf = _load_font_with_flag(size, bold=bold)
    return font


def _fit_font(draw, text: str, max_width: int, base_size: int, bold: bool, has_ttf: bool, min_size: int = 14):
    """Scale TrueType font down cleanly if a long label or VND amount would exceed its box."""
    if not has_ttf:
        font, _ = _load_font_with_flag(base_size, bold=bold)
        return font
    sz = int(base_size)
    while sz >= min_size:
        font, _ = _load_font_with_flag(sz, bold=bold)
        try:
            w = draw.textlength(text, font=font)
        except Exception:
            break
        if w <= max_width:
            return font
        sz -= 2
    font, _ = _load_font_with_flag(min_size, bold=bold)
    return font


# Minimal crisp 5x7 bitmap glyphs (MSB=left 0x10 .. LSB=right 0x01) for pure-Python PNG fallback
_BITMAP_FONT_5X7: dict[str, tuple[int, ...]] = {
    " ": (0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00),
    ".": (0x00, 0x00, 0x00, 0x00, 0x00, 0x0C, 0x0C),
    ",": (0x00, 0x00, 0x00, 0x00, 0x04, 0x04, 0x08),
    ":": (0x00, 0x0C, 0x0C, 0x00, 0x0C, 0x0C, 0x00),
    ";": (0x00, 0x04, 0x04, 0x00, 0x04, 0x04, 0x08),
    "/": (0x01, 0x01, 0x02, 0x04, 0x08, 0x10, 0x10),
    "-": (0x00, 0x00, 0x00, 0x1F, 0x00, 0x00, 0x00),
    "+": (0x00, 0x04, 0x04, 0x1F, 0x04, 0x04, 0x00),
    "(": (0x02, 0x04, 0x08, 0x08, 0x08, 0x04, 0x02),
    ")": (0x08, 0x04, 0x02, 0x02, 0x02, 0x04, 0x08),
    "%": (0x18, 0x19, 0x02, 0x04, 0x08, 0x13, 0x03),
    "|": (0x04, 0x04, 0x04, 0x04, 0x04, 0x04, 0x04),
    "_": (0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x1F),
    "!": (0x04, 0x04, 0x04, 0x04, 0x04, 0x00, 0x04),
    "?": (0x0E, 0x11, 0x01, 0x02, 0x04, 0x00, 0x04),
    "&": (0x0C, 0x12, 0x14, 0x08, 0x15, 0x12, 0x0D),
    "=": (0x00, 0x00, 0x1F, 0x00, 0x1F, 0x00, 0x00),
    "0": (0x0E, 0x11, 0x13, 0x15, 0x19, 0x11, 0x0E),
    "1": (0x04, 0x0C, 0x04, 0x04, 0x04, 0x04, 0x0E),
    "2": (0x0E, 0x11, 0x01, 0x02, 0x04, 0x08, 0x1F),
    "3": (0x1F, 0x02, 0x04, 0x02, 0x01, 0x11, 0x0E),
    "4": (0x02, 0x06, 0x0A, 0x12, 0x1F, 0x02, 0x02),
    "5": (0x1F, 0x10, 0x1E, 0x01, 0x01, 0x11, 0x0E),
    "6": (0x06, 0x08, 0x10, 0x1E, 0x11, 0x11, 0x0E),
    "7": (0x1F, 0x01, 0x02, 0x04, 0x08, 0x08, 0x08),
    "8": (0x0E, 0x11, 0x11, 0x0E, 0x11, 0x11, 0x0E),
    "9": (0x0E, 0x11, 0x11, 0x0F, 0x01, 0x02, 0x0C),
    "A": (0x0E, 0x11, 0x11, 0x1F, 0x11, 0x11, 0x11),
    "B": (0x1E, 0x11, 0x11, 0x1E, 0x11, 0x11, 0x1E),
    "C": (0x0E, 0x11, 0x10, 0x10, 0x10, 0x11, 0x0E),
    "D": (0x1C, 0x12, 0x11, 0x11, 0x11, 0x12, 0x1C),
    "E": (0x1F, 0x10, 0x10, 0x1E, 0x10, 0x10, 0x1F),
    "F": (0x1F, 0x10, 0x10, 0x1E, 0x10, 0x10, 0x10),
    "G": (0x0E, 0x11, 0x10, 0x17, 0x11, 0x11, 0x0F),
    "H": (0x11, 0x11, 0x11, 0x1F, 0x11, 0x11, 0x11),
    "I": (0x0E, 0x04, 0x04, 0x04, 0x04, 0x04, 0x0E),
    "J": (0x07, 0x02, 0x02, 0x02, 0x02, 0x12, 0x0C),
    "K": (0x11, 0x12, 0x14, 0x18, 0x14, 0x12, 0x11),
    "L": (0x10, 0x10, 0x10, 0x10, 0x10, 0x10, 0x1F),
    "M": (0x11, 0x1B, 0x15, 0x15, 0x11, 0x11, 0x11),
    "N": (0x11, 0x19, 0x15, 0x13, 0x11, 0x11, 0x11),
    "O": (0x0E, 0x11, 0x11, 0x11, 0x11, 0x11, 0x0E),
    "P": (0x1E, 0x11, 0x11, 0x1E, 0x10, 0x10, 0x10),
    "Q": (0x0E, 0x11, 0x11, 0x11, 0x15, 0x12, 0x0D),
    "R": (0x1E, 0x11, 0x11, 0x1E, 0x14, 0x12, 0x11),
    "S": (0x0F, 0x10, 0x10, 0x0E, 0x01, 0x01, 0x1E),
    "T": (0x1F, 0x04, 0x04, 0x04, 0x04, 0x04, 0x04),
    "U": (0x11, 0x11, 0x11, 0x11, 0x11, 0x11, 0x0E),
    "V": (0x11, 0x11, 0x11, 0x11, 0x11, 0x0A, 0x04),
    "W": (0x11, 0x11, 0x11, 0x15, 0x15, 0x1B, 0x11),
    "X": (0x11, 0x11, 0x0A, 0x04, 0x0A, 0x11, 0x11),
    "Y": (0x11, 0x11, 0x0A, 0x04, 0x04, 0x04, 0x04),
    "Z": (0x1F, 0x01, 0x02, 0x04, 0x08, 0x10, 0x1F),
}


def _png_chunk(chunk_type: bytes, data: bytes) -> bytes:
    crc = zlib.crc32(chunk_type + data) & 0xFFFFFFFF
    return struct.pack(">I", len(data)) + chunk_type + data + struct.pack(">I", crc)


def _render_luxury_kpi_card_png_pure(brief: dict) -> bytes:
    """
    Zero-dependency pure-Python (`zlib` + `struct`) 1080×1350 RGB PNG renderer.
    Produces a valid Quiet Luxury Obsidian & Champagne Gold KPI card when Pillow is absent or errors.
    """
    W, H = 1080, 1350
    stride = 1 + W * 3
    bg = (11, 11, 11)
    card_bg = (20, 20, 22)
    cell_bg = (28, 28, 31)
    gold = (197, 160, 89)
    gold_hi = (216, 185, 121)
    ink = (250, 249, 246)
    muted = (161, 161, 170)
    green = (52, 211, 153)
    border = (62, 54, 38)

    raw = bytearray((b"\x00" + bytes(bg) * W) * H)

    def fill_rect(x1: int, y1: int, x2: int, y2: int, color: tuple[int, int, int]) -> None:
        cx1 = max(0, min(W, int(x1)))
        cx2 = max(0, min(W, int(x2)))
        cy1 = max(0, min(H, int(y1)))
        cy2 = max(0, min(H, int(y2)))
        if cx2 <= cx1 or cy2 <= cy1:
            return
        seg = bytes(color) * (cx2 - cx1)
        seg_len = len(seg)
        base_x = 1 + cx1 * 3
        for y in range(cy1, cy2):
            off = y * stride + base_x
            raw[off : off + seg_len] = seg

    def draw_rounded_box(
        x1: int,
        y1: int,
        x2: int,
        y2: int,
        radius: int,
        fill: tuple[int, int, int] | None = None,
        outline: tuple[int, int, int] | None = None,
        width: int = 1,
    ) -> None:
        r = max(0, min(radius, (x2 - x1) // 2, (y2 - y1) // 2))
        if fill is not None:
            fill_rect(x1 + r, y1, x2 - r, y2, fill)
            fill_rect(x1, y1 + r, x1 + r, y2 - r, fill)
            fill_rect(x2 - r, y1 + r, x2, y2 - r, fill)
            for dy in range(r):
                # Distance from corner circle center along y is (r - dy)
                dx = int((r * r - (r - dy) * (r - dy)) ** 0.5)
                inset = r - dx
                fill_rect(x1 + inset, y1 + dy, x2 - inset, y1 + dy + 1, fill)
                fill_rect(x1 + inset, y2 - 1 - dy, x2 - inset, y2 - dy, fill)
        if outline is not None and width > 0:
            bw = max(1, int(width))
            fill_rect(x1 + r, y1, x2 - r, y1 + bw, outline)
            fill_rect(x1 + r, y2 - bw, x2 - r, y2, outline)
            fill_rect(x1, y1 + r, x1 + bw, y2 - r, outline)
            fill_rect(x2 - bw, y1 + r, x2, y2 - r, outline)
            for dy in range(r):
                outer_dx = int((r * r - (r - dy) * (r - dy)) ** 0.5)
                inner_r = max(0, r - bw)
                inner_dy = max(0, r - dy)
                inner_dx = int((inner_r * inner_r - inner_dy * inner_dy) ** 0.5) if inner_dy < inner_r else 0
                out_in = r - outer_dx
                in_in = r - inner_dx
                fill_rect(x1 + out_in, y1 + dy, x1 + in_in + 1, y1 + dy + 1, outline)
                fill_rect(x2 - in_in - 1, y1 + dy, x2 - out_in, y1 + dy + 1, outline)
                fill_rect(x1 + out_in, y2 - 1 - dy, x1 + in_in + 1, y2 - dy, outline)
                fill_rect(x2 - in_in - 1, y2 - 1 - dy, x2 - out_in, y2 - dy, outline)

    def draw_text(
        x: int,
        y: int,
        text: str,
        color: tuple[int, int, int],
        scale: int = 3,
        max_width: int = 0,
        align: str = "left",
    ) -> None:
        clean = _ascii_vi(text).upper()
        if not clean:
            return
        sc = max(1, int(scale))
        if max_width > 0:
            while sc > 1 and (len(clean) * 6 - 1) * sc > max_width:
                sc -= 1
        total_w = (len(clean) * 6 - 1) * sc
        start_x = x
        if align == "right":
            start_x = x - total_w
        elif align == "center":
            start_x = x - total_w // 2
        for idx, ch in enumerate(clean):
            glyph = _BITMAP_FONT_5X7.get(ch)
            if glyph is None:
                continue
            gx = start_x + idx * 6 * sc
            for row_idx, bits in enumerate(glyph):
                if not bits:
                    continue
                py = y + row_idx * sc
                for col_idx in range(5):
                    if bits & (1 << (4 - col_idx)):
                        px = gx + col_idx * sc
                        fill_rect(px, py, px + sc, py + sc, color)

    # Outer double metallic Quiet Luxury frame
    draw_rounded_box(42, 42, W - 42, H - 42, 44, fill=card_bg, outline=gold, width=3)
    draw_rounded_box(54, 54, W - 54, H - 54, 36, outline=border, width=1)

    # Header badge & timestamp
    draw_rounded_box(92, 96, 480, 148, 26, fill=(36, 30, 19), outline=gold, width=2)
    draw_text(118, 112, "DTHUB EXECUTIVE KPI", gold_hi, scale=3, max_width=340)
    draw_text(W - 92, 112, f"{brief['generated_at']} GMT+7", muted, scale=3, max_width=460, align="right")

    draw_text(92, 186, "DAILY REVENUE & PROFIT", ink, scale=6, max_width=896)
    draw_text(92, 252, "BAO CAO DIEU HANH TU DONG - QUIET LUXURY", muted, scale=3, max_width=896)

    # Hero Revenue Vault
    draw_rounded_box(92, 316, W - 92, 540, 28, fill=cell_bg, outline=gold, width=2)
    draw_text(130, 350, "DOANH THU HOM NAY (VIETQR + VOUCHER)", gold_hi, scale=3, max_width=820)
    draw_text(130, 408, str(brief["today_revenue_formatted"]), ink, scale=10, max_width=820)

    # 3 KPI Tiles Row
    tile_y1, tile_y2 = 576, 742
    tile_w = (W - 184 - 36) // 3
    tiles = [
        ("LAI RONG THUC TE", str(brief["today_profit_formatted"]), green),
        ("CHUYEN DOI VIETQR", f"{brief['conversion_rate_pct']}%", gold_hi),
        ("DON DA THANH TOAN", f"{brief['paid_today']} / {brief['created_today']}", ink),
    ]
    for i, (lbl, val, col) in enumerate(tiles):
        tx1 = 92 + i * (tile_w + 18)
        tx2 = tx1 + tile_w
        draw_rounded_box(tx1, tile_y1, tx2, tile_y2, 22, fill=cell_bg, outline=border, width=2)
        draw_text(tx1 + 22, tile_y1 + 28, lbl, muted, scale=2, max_width=tile_w - 44)
        draw_text(tx1 + 22, tile_y1 + 82, val, col, scale=5, max_width=tile_w - 44)

    # 7-Day Revenue Bar Chart Container
    ch_x1, ch_y1, ch_x2, ch_y2 = 92, 778, W - 92, 1136
    draw_rounded_box(ch_x1, ch_y1, ch_x2, ch_y2, 26, fill=cell_bg, outline=border, width=2)
    draw_text(ch_x1 + 28, ch_y1 + 26, "BIEU DO DOANH THU 7 NGAY GAN NHAT", gold_hi, scale=3, max_width=820)

    series = brief["series_7d"]
    max_rev = max([int(s.get("revenue") or 0) for s in series] + [10000])
    plot_left = ch_x1 + 42
    plot_right = ch_x2 - 42
    plot_top = ch_y1 + 88
    plot_bottom = ch_y2 - 64
    plot_h = max(40, plot_bottom - plot_top)
    slot_w = (plot_right - plot_left) / max(1, len(series))
    bar_w = int(slot_w * 0.56)

    fill_rect(plot_left, plot_bottom, plot_right, plot_bottom + 2, (65, 65, 72))

    for idx, pt in enumerate(series):
        cx = int(plot_left + idx * slot_w + slot_w / 2)
        rev = int(pt.get("revenue") or 0)
        bh = int((rev / float(max_rev)) * (plot_h - 18)) if rev > 0 else 8
        bh = max(8, bh)
        bx1 = cx - bar_w // 2
        bx2 = cx + bar_w // 2
        by1 = plot_bottom - bh
        is_today = idx == len(series) - 1
        bar_col = gold_hi if is_today else (105, 86, 52)
        draw_rounded_box(bx1, by1, bx2, plot_bottom, 10, fill=bar_col)
        draw_text(cx, plot_bottom + 16, str(pt.get("date") or ""), ink if is_today else muted, scale=3, align="center")
        if rev > 0:
            short_k = f"{int(round(rev / 1000))}K" if rev >= 1000 else str(rev)
            draw_text(cx, max(plot_top - 4, by1 - 26), short_k, gold_hi if is_today else muted, scale=3, align="center")

    # Bottom Operations Strip
    foot_y1, foot_y2 = 1170, 1268
    draw_rounded_box(92, foot_y1, W - 92, foot_y2, 22, fill=(24, 24, 27), outline=border, width=1)
    ops_line = (
        f"CHO TT: {brief['pending_orders']}  |  "
        f"TICKET MO: {brief['open_tickets']}  |  "
        f"BANK LECH: {brief['unmatched_bank']}"
    )
    draw_text(W // 2, (foot_y1 + foot_y2) // 2 - 10, ops_line, ink, scale=3, max_width=860, align="center")

    ihdr = struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0)
    idat = zlib.compress(bytes(raw), level=6)
    return b"\x89PNG\r\n\x1a\n" + _png_chunk(b"IHDR", ihdr) + _png_chunk(b"IDAT", idat) + _png_chunk(b"IEND", b"")


def _render_luxury_kpi_card_png_pil(brief: dict) -> bytes:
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

    f_eyebrow, has_ttf = _load_font_with_flag(24, bold=True)
    f_title, _ = _load_font_with_flag(52, bold=True)
    f_small, _ = _load_font_with_flag(22, bold=False)

    def txt(val: str) -> str:
        return val if has_ttf else _ascii_vi(val)

    # Header badge & timestamp
    draw.rounded_rectangle([92, 96, 472, 148], radius=26, fill=(36, 30, 19), outline=gold, width=2)
    draw.text((282, 122), txt("DTHUB EXECUTIVE KPI"), fill=gold_hi, font=f_eyebrow, anchor="mm")
    draw.text((W - 92, 110), txt(f"{brief['generated_at']} GMT+7"), fill=muted, font=f_small, anchor="ra")

    draw.text((92, 182), txt("Daily Revenue & Profit"), fill=ink, font=f_title)
    sub_txt = txt("Báo cáo điều hành tự động — Quiet Luxury Snapshot")
    draw.text((92, 250), sub_txt, fill=muted, font=_fit_font(draw, sub_txt, 896, 26, False, has_ttf))

    # Hero Revenue Vault
    draw.rounded_rectangle([92, 316, W - 92, 540], radius=28, fill=cell_bg, outline=gold, width=2)
    hero_lbl = txt("DOANH THU HÔM NAY (VIETQR + VOUCHER)")
    draw.text((130, 348), hero_lbl, fill=gold_hi, font=_fit_font(draw, hero_lbl, 820, 24, True, has_ttf))
    hero_val = txt(str(brief["today_revenue_formatted"]))
    draw.text((130, 396), hero_val, fill=ink, font=_fit_font(draw, hero_val, 820, 86, True, has_ttf, min_size=36))

    # 3 KPI Tiles Row
    tile_y1, tile_y2 = 576, 742
    tile_w = (W - 184 - 36) // 3
    tiles = [
        ("LÃI RÒNG THỰC TẾ", str(brief["today_profit_formatted"]), green),
        ("CHUYỂN ĐỔI VIETQR", f"{brief['conversion_rate_pct']}%", gold_hi),
        ("ĐƠN ĐÃ THANH TOÁN", f"{brief['paid_today']} / {brief['created_today']}", ink),
    ]
    for i, (lbl, val, col) in enumerate(tiles):
        tx1 = 92 + i * (tile_w + 18)
        tx2 = tx1 + tile_w
        draw.rounded_rectangle([tx1, tile_y1, tx2, tile_y2], radius=22, fill=cell_bg, outline=border, width=2)
        lbl_txt = txt(lbl)
        val_txt = txt(val)
        draw.text((tx1 + 22, tile_y1 + 26), lbl_txt, fill=muted, font=_fit_font(draw, lbl_txt, tile_w - 44, 21, False, has_ttf, min_size=14))
        draw.text((tx1 + 22, tile_y1 + 78), val_txt, fill=col, font=_fit_font(draw, val_txt, tile_w - 44, 40, True, has_ttf, min_size=20))

    # 7-Day Revenue Bar Chart Container
    ch_x1, ch_y1, ch_x2, ch_y2 = 92, 778, W - 92, 1136
    draw.rounded_rectangle([ch_x1, ch_y1, ch_x2, ch_y2], radius=26, fill=cell_bg, outline=border, width=2)
    chart_hdr = txt("BIỂU ĐỒ DOANH THU 7 NGÀY GẦN NHẤT")
    draw.text((ch_x1 + 28, ch_y1 + 24), chart_hdr, fill=gold_hi, font=_fit_font(draw, chart_hdr, 840, 24, True, has_ttf))

    series = brief["series_7d"]
    max_rev = max([int(s.get("revenue") or 0) for s in series] + [10000])
    plot_left = ch_x1 + 42
    plot_right = ch_x2 - 42
    plot_top = ch_y1 + 88
    plot_bottom = ch_y2 - 64
    plot_h = max(40, plot_bottom - plot_top)
    slot_w = (plot_right - plot_left) / max(1, len(series))
    bar_w = int(slot_w * 0.56)

    draw.line([(plot_left, plot_bottom), (plot_right, plot_bottom)], fill=(65, 65, 72), width=2)

    for idx, pt in enumerate(series):
        cx = int(plot_left + idx * slot_w + slot_w / 2)
        rev = int(pt.get("revenue") or 0)
        bh = int((rev / float(max_rev)) * (plot_h - 18)) if rev > 0 else 8
        bh = max(8, bh)
        bx1 = cx - bar_w // 2
        bx2 = cx + bar_w // 2
        by1 = plot_bottom - bh
        is_today = idx == len(series) - 1
        bar_col = gold_hi if is_today else (105, 86, 52)
        draw.rounded_rectangle([bx1, by1, bx2, plot_bottom], radius=10, fill=bar_col)
        draw.text((cx, plot_bottom + 14), txt(str(pt.get("date") or "")), fill=ink if is_today else muted, font=f_small, anchor="ma")
        if rev > 0:
            short_k = f"{int(round(rev / 1000))}k" if rev >= 1000 else str(rev)
            draw.text((cx, by1 - 8), short_k, fill=gold_hi if is_today else muted, font=f_small, anchor="md")

    # Bottom Operations Strip
    foot_y1, foot_y2 = 1170, 1268
    draw.rounded_rectangle([92, foot_y1, W - 92, foot_y2], radius=22, fill=(24, 24, 27), outline=border, width=1)
    ops_line = txt(
        f"Chờ TT: {brief['pending_orders']}   |   "
        f"Ticket Mở: {brief['open_tickets']}   |   "
        f"Bank Lệch: {brief['unmatched_bank']}"
    )
    draw.text((W // 2, (foot_y1 + foot_y2) // 2), ops_line, fill=ink, font=_fit_font(draw, ops_line, 860, 24, True, has_ttf), anchor="mm")

    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    return buf.getvalue()


def render_luxury_kpi_card_png(db=None, brief: dict | None = None) -> bytes:
    """
    Render a 1080×1350 Quiet Luxury KPI Card PNG:
      - Prioritizes Pillow + bundled `private_assets/fonts/DejaVuSans*.ttf`
      - Falls back seamlessly to pure-Python (`zlib` + `struct`) PNG encoder if PIL is missing or fails.
    """
    safe_brief = _ensure_brief(db=db, brief=brief)
    if Image is not None and ImageDraw is not None and ImageFont is not None:
        try:
            return _render_luxury_kpi_card_png_pil(safe_brief)
        except Exception as exc:
            logger.warning("[render_luxury_kpi_card_png PIL fallback] %s", exc)
    return _render_luxury_kpi_card_png_pure(safe_brief)


def send_admin_executive_brief_telegram(chat_id: str | None = None, db=None) -> dict:
    """Send `/report` executive HTML summary to Admin Telegram Bot."""
    brief = _ensure_brief(db=db)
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
    """Render 1080×1350 KPI PNG and upload via `sendPhoto`, falling back to HTML brief if needed."""
    brief = _ensure_brief(db=db)
    png_bytes = render_luxury_kpi_card_png(db=db, brief=brief)
    html_text = str(brief.get("html_text") or "")
    text_fallback = build_kpi_fallback_text(brief)
    caption = (
        f"📸 <b>DTHUB EXECUTIVE KPI CARD</b> ({html.escape(str(brief.get('generated_at', '')))})\n"
        f"• Doanh thu hôm nay: <b>{html.escape(str(brief.get('today_revenue_formatted', '0đ')))}</b>\n"
        f"• Lãi ròng thực tế: <b>{html.escape(str(brief.get('today_profit_formatted', '0đ')))}</b>\n"
        f"• Chuyển đổi VietQR: <b>{html.escape(str(brief.get('conversion_rate_pct', 0)))}%</b>"
    )
    photo_err = ""
    try:
        from services.telegram_admin_bot import tg_api_call, tg_send_message
        from services.telegram_bot import get_telegram_config

        target_chat = str(chat_id or "").strip()
        if not target_chat:
            _tok, default_cid = get_telegram_config()
            target_chat = str(default_cid or "").strip()
        if not target_chat:
            return {
                "ok": False,
                "sent": False,
                "mode": "html_fallback",
                "error": "Chưa cấu hình TELEGRAM_CHAT_ID.",
                "png_size": len(png_bytes),
                "html_text": html_text,
                "text_fallback": text_fallback,
                "brief": brief,
            }

        res = tg_api_call(
            "sendPhoto",
            payload={"chat_id": target_chat, "caption": caption[:1020], "parse_mode": "HTML"},
            files={"photo": ("dthub_kpi_card.png", png_bytes, "image/png")},
            timeout=15,
        )
        if bool(res.get("ok")):
            return {
                "ok": True,
                "sent": True,
                "mode": "photo",
                "png_size": len(png_bytes),
                "error": "",
                "msg": "Đã xuất & gửi Thẻ Ảnh KPI 1080×1350 qua Telegram Admin!",
            }
        photo_err = str(res.get("description") or "sendPhoto failed")

        # Fallback: try sending the executive HTML report message instead of failing hard
        if html_text:
            fb_res = tg_send_message(target_chat, html_text)
            if bool(fb_res.get("ok")):
                return {
                    "ok": True,
                    "sent": True,
                    "mode": "html_fallback",
                    "fallback": "html",
                    "png_size": len(png_bytes),
                    "photo_error": photo_err,
                    "html_text": html_text,
                    "text_fallback": text_fallback,
                    "msg": "Gửi ảnh KPI thất bại, đã gửi Báo cáo điều hành HTML thay thế qua Telegram Admin!",
                }
        return {
            "ok": False,
            "sent": False,
            "mode": "html_fallback",
            "png_size": len(png_bytes),
            "error": photo_err,
            "html_text": html_text,
            "text_fallback": text_fallback,
            "brief": brief,
        }
    except Exception as exc:
        logger.warning("[send_admin_kpi_card_telegram error] %s", exc)
        return {
            "ok": False,
            "sent": False,
            "mode": "html_fallback",
            "png_size": len(png_bytes),
            "error": photo_err or str(exc),
            "html_text": html_text,
            "text_fallback": text_fallback,
            "brief": brief,
        }
