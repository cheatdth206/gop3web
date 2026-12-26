"""Read-only DTHub Admin Telegram assistant.

The model may classify a question into a fixed set of read-only intents.
SQL queries and financial calculations always run in application code.
Customer phone numbers, order records, configuration and credentials are
never sent to the model, and model output is never executed or displayed.
"""
from __future__ import annotations

import datetime as dt
import html
import os
import re
import unicodedata

from services.ai_common import InMemoryRateLimiter

_MODEL_LIMITER = InMemoryRateLimiter(max_requests=6, window_seconds=60.0)
PAGE_SIZE = 8
LATE_MINUTES = 30
PAID_STATUSES = ("PAID", "DISPATCHING", "PROCESSING", "COMPLETED", "DONE", "SUCCESS")  # = models.PAID_STATUSES
STATUS_LABELS = {
    "PAID": "Đã thanh toán", "DISPATCHING": "Đang gửi đơn", "PROCESSING": "Đang xử lý",
    "COMPLETED": "Hoàn tất", "DONE": "Hoàn tất", "SUCCESS": "Hoàn tất",
    "FAILED": "Lỗi — cần kiểm tra", "REFUNDED": "Đã hoàn tiền",
    "CANCELLED": "Đã hủy", "EXPIRED": "Hết hạn",
    "PARTIAL_PAID": "Thanh toán thiếu", "PENDING": "Chờ thanh toán",
}
STATUS_ICONS = {
    "PAID": "💳", "DISPATCHING": "🟡", "PROCESSING": "🟡",
    "COMPLETED": "✅", "DONE": "✅", "SUCCESS": "✅",
    "FAILED": "🔴", "REFUNDED": "↩️", "CANCELLED": "🚫",
    "EXPIRED": "⌛", "PARTIAL_PAID": "⚠️", "PENDING": "⏳",
}
DIVIDER = "━━━━━━━━━━━━"
INTENTS = frozenset({"finance", "late", "overview", "unmatched", "unknown"})
PERIODS = frozenset({"today", "month", "all_time"})
_PHONE_PATTERN = re.compile(r"(?<![\w+])(?:\+?84|0)[ .-]*[35789](?:[ .-]*\d){8}(?!\w|[.-]\d)")
_HELP = (
    "🤖 <b>Trợ lý AI DTHub (chỉ đọc)</b>\n"
    f"{DIVIDER}\n\n"
    "<b>📊 Tài chính</b>\n"
    "• Hôm nay lợi nhuận bao nhiêu?\n"
    "• Doanh thu tháng này?\n\n"
    "<b>📦 Đơn hàng</b>\n"
    "• Đơn nào đang bị kẹt?\n"
    "• Tổng quan đơn hàng hôm nay\n"
    "• Giao dịch chưa khớp?\n\n"
    "<b>👤 Tra khách hàng</b>\n"
    "<code>/ai zalo SỐ_ĐIỆN_THOẠI</code>\n\n"
    "<i>Hỏi trực tiếp hoặc dùng /ai. Chỉ đọc dữ liệu trong chat riêng Admin.</i>"
)


def _fold(value: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", value.lower().replace("đ", "d"))
                   if not unicodedata.combining(c))


def _phones(question: str) -> list[str]:
    result = []
    for match in _PHONE_PATTERN.finditer(question):
        digits = re.sub(r"\D", "", match.group())
        if digits.startswith("84"):
            digits = "0" + digits[2:]
        if digits not in result:
            result.append(digits)
    return result


def _period(question: str) -> str:
    if (any(x in question for x in ("hom qua", "tuan", "thang truoc", "nam nay", "nam ngoai", "ngay mai"))
            or re.search(r"\b(?:ngay|thang|nam)\s+\d|\d{1,2}[/.-]\d{1,2}", question)):
        return "unsupported"
    if any(x in question for x in ("thang nay", "thang hien tai")):
        return "month"
    if any(x in question for x in ("luy ke", "toan thoi gian", "tu truoc den nay", "tat ca thoi gian")):
        return "all_time"
    return "today"


def _local_intent(question: str) -> str:
    q = _fold(question)
    if any(x in q for x in ("chua khop", "chua doi soat", "tien chua khop")):
        return "unmatched"
    if any(x in q for x in ("don ket", "bi ket", "don tre", "qua han xu ly", "xu ly lau", "don loi", "don cham", "dang bi loi", "don nao loi", "don dang loi")):
        return "late"
    if (re.search(r"\b(?:hom nay|bua nay|nay)\b", q)
            and re.search(r"\bban\s+(?:duoc|dich vu|gi|hang|bao nhieu)\b", q)):
        return "sales_today"
    if re.search(r"\b(lai|loi nhuan|doanh thu|gia von|thuc thu)\b", q):
        return "finance"
    if any(x in q for x in ("tong quan", "bao nhieu don", "tinh hinh don", "thong ke don")):
        return "overview"
    return "unknown"


def _intent_from_model(question: str) -> str:
    """Only classify free-form explicit /ai questions that have no private identifiers."""
    # Never send phone, email, links, long opaque identifiers, or credentials.
    if (re.search(r"\d|@|https?://|\b(?:token|password|secret|apikey|otp|mat khau|api key)\b", _fold(question))
            or len(question) > 180
            or re.search(r"[A-Za-z0-9_-]{20,}", question)):
        return "unknown"
    # Keep only a fixed operational vocabulary. Names and free-form content
    # from a chat are not transmitted to the provider.
    safe_words = set(("hom nay qua thang nam tuan hien tai toan thoi gian luy ke "
                      "lai loi nhuan doanh thu thuc nhap chi gia von tien mat tong "
                      "bao nhieu duoc bo tui shop ban hang don dat moi dem thong ke "
                      "quan tinh hinh dang xu ly tre cham ket cho thanh toan loi "
                      "giao dich chua khop doi soat kiem tra co nao bi gi the "
                      "dich vu ket qua").split())
    safe_question = " ".join(w for w in re.findall(r"[a-z]+", _fold(question)) if w in safe_words)
    if not safe_question:
        return "unknown"
    try:
        from services.ai_common import get_telegram_ai_provider_config, call_llm_structured_json
        cfg = get_telegram_ai_provider_config()
        if not cfg.get("api_key") or cfg.get("provider") not in ("openai", "gemini"):
            return "unknown"
        allowed, _ = _MODEL_LIMITER.check_and_consume("admin-ai-router")
        if not allowed:
            return "unknown"
        res = call_llm_structured_json(
            provider=cfg["provider"], api_key=cfg["api_key"], model=cfg["model"],
            system_prompt=(
                "Phân loại câu hỏi quản trị tiếng Việt. Chỉ chọn finance (doanh thu/lãi), "
                "late (đơn chậm/lỗi), overview (tổng quan), unmatched (giao dịch chưa khớp), "
                "unknown (mọi yêu cầu khác, kể cả sửa/xóa/duyệt đơn). "
                "Không thực hiện hành động, không trả lời câu hỏi, không tiết lộ dữ liệu."
            ),
            messages=[{"role": "user", "content": safe_question}],
            json_schema={"type": "OBJECT", "properties": {"intent": {"type": "STRING"}},
                         "required": ["intent"]},
            timeout=3.0, temperature=0.0, max_output_tokens=64,
        )
        intent = res.get("intent")
        return intent if isinstance(intent, str) and intent in INTENTS else "unknown"
    except Exception:
        return "unknown"


def _esc(value) -> str:
    return html.escape(str(value or ""), quote=False)


def _money(value) -> str:
    return f"{int(value or 0):,}".replace(",", ".") + "đ"


def _date(value, tz) -> str:
    if value is None:
        return "Không rõ ngày"
    when = value.astimezone(tz) if value.tzinfo is not None else value.replace(tzinfo=tz)
    return when.strftime("%d/%m/%Y · %H:%M")


def _compact_package_title(name, service, limit: int = 90) -> tuple[str, bool]:
    """Keep the recognizable package name; omit long marketing annotations."""
    raw = " ".join(str(name or service or "Dịch vụ").split()) or "Dịch vụ"
    title = raw.split(" ~ ", 1)[0].strip() or raw
    clipped = len(title) > limit
    if clipped:
        title = title[:limit - 1].rstrip() + "…"
    return title, clipped or title != raw


def _status_display(status) -> tuple[str, str]:
    key = str(status or "").strip().upper()
    return STATUS_ICONS.get(key, "ℹ️"), _esc(STATUS_LABELS.get(key, str(status or "Không rõ")[:32]))


def _customer_history(db, models, phone: str, page: int) -> str:
    """Exact, indexed phone lookup. Fetch only the columns needed for purchase history."""
    from sqlalchemy import func, or_
    o = models.Order
    variants = [phone, "84" + phone[1:], "+84" + phone[1:]]
    paid = or_(o.status.in_(PAID_STATUSES), o.paid_at.isnot(None))
    cond = (o.zalo.in_(variants), paid, o.service_type != "topup")
    count = db.query(o.order_id).filter(*cond).count()
    masked = phone[:3] + "****" + phone[-3:]
    if not count:
        return f"🔎 Không tìm thấy đơn đã mua với Zalo <code>{masked}</code> trong DTHub."
    pages = (count + PAGE_SIZE - 1) // PAGE_SIZE
    if page > pages:
        return f"Chỉ có {pages} trang lịch sử mua. Hãy chọn lại số trang."
    rows = (db.query(o.order_id, o.package_name, o.service_type, o.amount, o.status,
                     o.paid_at, o.created_at)
            .filter(*cond)
            .order_by(func.coalesce(o.paid_at, o.created_at).desc(), o.order_id.desc())
            .offset((page - 1) * PAGE_SIZE).limit(PAGE_SIZE).all())
    lines = [
        "🛍 <b>LỊCH SỬ MUA HÀNG</b>",
        f"Zalo: <code>{masked}</code>",
        f"Tìm thấy <b>{count}</b> đơn • trang {page}/{pages}",
    ]
    shortened = False
    for index, (oid, name, service, amount, status, paid_at, created_at) in enumerate(
            rows, start=(page - 1) * PAGE_SIZE + 1):
        title, trimmed = _compact_package_title(name, service)
        shortened = shortened or trimmed
        icon, label = _status_display(status)
        lines.append(
            f"\n<b>{index:02d}. {_esc(title)}</b>\n"
            f"<blockquote>💰 Giá trị: <b>{_money(amount)}</b>\n"
            f"{icon} {label}\n"
            f"🕒 {_date(paid_at or created_at, models.VN_TZ)}</blockquote>\n"
            f"Mã đơn: <code>{_esc(oid)}</code>"
        )
    lines.append("\n<i>Giá trị đơn, không nhất thiết là tiền thực thu.</i>")
    if shortened:
        lines.append("<i>Tên gói dài được rút gọn. Xem chi tiết bằng /tim MÃ_ĐƠN.</i>")
    if page < pages:
        lines.append(f"\n➡️ Trang tiếp: <code>/ai zalo SỐ_ĐIỆN_THOẠI trang {page + 1}</code>")
    return "\n".join(lines)



def _finance(db, models, period: str, cfg: dict) -> str:
    summary = models.get_profit_summary(db, cfg=cfg)
    b = summary[period]
    label = {"today": "Hôm nay", "month": "Tháng này", "all_time": "Toàn thời gian"}[period]
    lines = [
        "📊 <b>Tài chính DTHub</b>",
        f"{label} • GMT+7",
        f"\n💰 <b>Lợi nhuận: {_money(b['profit'])}</b>",
        "<i>Theo giá vốn đã ghi</i>",
        f"<blockquote>Thực thu: <b>{_money(b['cash_revenue'])}</b>\n"
        f"Giá vốn: {_money(b['cost'])}\n"
        f"Voucher: {_money(b['voucher_revenue'])}\n"
        f"Đơn thanh toán: <b>{int(b['paid_orders'])}</b></blockquote>",
    ]
    unknown = int(b.get("unknown_cost_orders") or 0)
    if unknown:
        lines.append(f"\n⚠️ Còn {unknown} đơn chưa xác minh giá vốn; lợi nhuận trên chưa tính các đơn này nên chưa phải số cuối cùng.")
    else:
        lines.append("\n<i>Lợi nhuận theo công thức Admin, không phải báo cáo kế toán đã kiểm toán.</i>")
    return "\n".join(lines)


def _late_orders(db, models) -> str:
    from sqlalchemy import func
    o = models.Order
    now = models.now_gmt7()
    reference = func.coalesce(o.paid_at, o.created_at)
    q = db.query(o.order_id, o.package_name, o.service_type, o.status, o.paid_at, o.created_at)
    late = q.filter(o.status.in_(("PAID", "PROCESSING")),
                    reference <= now - dt.timedelta(minutes=LATE_MINUTES))
    failed = q.filter(o.status == "FAILED")
    lines = ["📦 <b>Đơn cần kiểm tra</b>\n",
             f"<blockquote>🟡 Chậm quá {LATE_MINUTES} phút: <b>{late.count()}</b>\n"
             f"🔴 Đơn lỗi: <b>{failed.count()}</b></blockquote>"]
    for title, query in (("Đơn chậm nhất", late.order_by(reference.asc())), ("Đơn lỗi gần đây", failed.order_by(o.created_at.desc()))):
        rows = query.limit(5).all()
        if rows:
            lines.append(f"\n<b>{title}:</b>")
            for oid, name, service, status, paid_at, created_at in rows:
                product, _ = _compact_package_title(name, service, limit=82)
                lines.append(f"\n<b>{_esc(product)}</b>\n"
                             f"🕒 {_date(paid_at or created_at, models.VN_TZ)}\n"
                             f"Mã đơn: <code>{_esc(oid)}</code>")
    lines.append("\n<i>Xem chi tiết bằng /tim MÃ_ĐƠN; trợ lý không tự xử lý lại đơn.</i>")
    return "\n".join(lines)


def _overview(db, models) -> str:
    from sqlalchemy import func
    o = models.Order
    now = models.now_gmt7()
    start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    rows = (db.query(o.status, func.count(o.order_id))
            .filter(o.created_at >= start, o.created_at < start + dt.timedelta(days=1))
            .group_by(o.status).all())
    lines = ["📦 <b>Đơn tạo hôm nay</b>", "GMT+7\n",
             f"Tổng: <b>{sum(int(n) for _, n in rows)}</b>\n"]
    for status, n in sorted(rows, key=lambda row: str(row[0])):
        icon, label = _status_display(status)
        lines.append(f"{icon} {label}: <b>{int(n)}</b>")
    return "\n".join(lines)


def _sales_today(db, models, cfg):
    """Today's sales use the web's canonical financial decomposition, not model output."""
    from sqlalchemy import func
    o = models.Order
    now = models.now_gmt7()
    start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    end = start + dt.timedelta(days=1)
    reference = func.coalesce(o.paid_at, o.created_at)
    # Same paid_at / created_at fallback as get_profit_summary; only today's rows.
    rows = db.query(o).filter(reference >= start, reference < end).all()
    sales = models.get_profit_summary(db, orders=rows, cfg=cfg)["today"]
    waiting = dict(db.query(o.status, func.count(o.order_id))
                   .filter(o.created_at >= start, o.created_at < end,
                           o.status.in_(("PENDING", "PARTIAL_PAID")))
                   .group_by(o.status).all())
    lines = [f"📊 <b>Bán hàng hôm nay · {now:%d/%m/%Y}</b>",
             "GMT+7", "",
             f"Đơn đã thanh toán: <b>{int(sales['paid_orders'])}</b>",
             f"Thực thu: <b>{_money(sales['cash_revenue'])}</b>",
             f"Voucher: {_money(sales['voucher_revenue'])}",
             "",
             f"Đơn tạo hôm nay chờ tiền: <b>{int(waiting.get('PENDING', 0))}</b>",
             f"Thanh toán thiếu: <b>{int(waiting.get('PARTIAL_PAID', 0))}</b>"]
    labels = {"chungsuc": "Chung Sức", "hotlike": "HotLike", "locket": "Locket",
              "mxh": "Mạng xã hội", "premium": "Premium"}
    categories = [(key, int(row["orders"]), int(row["cash_revenue"]))
                  for key, row in sales["by_service"].items() if int(row["orders"]) > 0]
    categories.sort(key=lambda row: (-row[1], -row[2], row[0]))
    other_count = int(sales["paid_orders"]) - sum(n for _, n, _ in categories)
    if categories or other_count > 0:
        lines.extend(["", "<b>Dịch vụ đã bán (theo số đơn)</b>"])
        for key, count, _ in categories:
            lines.append(f"• {labels.get(key, 'Dịch vụ khác')}: {count} đơn")
        if other_count > 0:
            lines.append(f"• Dịch vụ khác: {other_count} đơn")
    else:
        lines.extend(["", "Chưa ghi nhận đơn đã thanh toán trong ngày."])
    return "\n".join(lines)


def answer_admin_question(question: str, cfg: dict | None = None, *, explicit: bool = True) -> str:
    """Read-only answer. Authorization must be established by the Telegram handler."""
    import models
    question = str(question or "").strip()
    if not question:
        return _HELP
    if len(question) > 512:
        return "Câu hỏi quá dài. Hãy hỏi một nội dung cụ thể."
    phones = _phones(question)
    q = _fold(question)
    if re.search(r"\b(xoa|huy|duyet|hoan tien|sua|nap tien|chuyen tien|thay doi)\b", q):
        return "Trợ lý chỉ đọc dữ liệu, không thực hiện thao tác thay đổi đơn hoặc tiền."
    if len(phones) > 1:
        return "Vui lòng tra cứu từng số Zalo một lần."
    if not phones and re.search(r"\b(zalo|so dien thoai|khach hang)\b|khach.*mua", q):
        return "Hãy nhập một số Zalo đầy đủ theo dạng <code>/ai zalo SỐ_ĐIỆN_THOẠI</code>."
    intent = "customer" if phones else _local_intent(question)
    if intent == "unknown":
        from services.telegram_price_consult import is_locket_price_question, consult_locket_price
        if is_locket_price_question(question):
            return consult_locket_price()["reply"]
    if intent == "unknown" and explicit:
        intent = _intent_from_model(question)
    if intent == "unknown":
        return _HELP
    period = _period(q)
    if intent == "finance" and period not in PERIODS:
        return "Hiện hỗ trợ lợi nhuận hôm nay, tháng này hoặc toàn thời gian."
    if intent in ("overview", "sales_today") and period != "today":
        return "Hiện hỗ trợ tổng quan đơn tạo hôm nay."
    db = models.SessionLocal()
    try:
        if intent == "customer":
            m = re.search(r"\btrang\s+(\d{1,6})\b", q)
            page = max(1, int(m.group(1))) if m else 1
            return _customer_history(db, models, phones[0], page)
        if intent == "finance":
            return _finance(db, models, period, cfg)
        if intent == "sales_today":
            return _sales_today(db, models, cfg)
        if intent == "late":
            return _late_orders(db, models)
        if intent == "unmatched":
            count = db.query(models.UnmatchedTransaction.id).filter(models.UnmatchedTransaction.status == "PENDING").count()
            return (f"⚠️ <b>Giao dịch chưa khớp</b>\n{DIVIDER}\n\n"
                    f"Có <b>{count}</b> giao dịch chưa khớp.\n\n"
                    "➡️ Xem chi tiết: <code>/unmatched</code>")
        return _overview(db, models)
    except Exception:
        # Avoid sending DB exception text, credentials, or customer data to Telegram.
        return "⚠️ Chưa thể đọc dữ liệu DTHub. Hãy thử lại sau hoặc mở Admin."
    finally:
        db.close()


def handle_admin_ai_message(message: dict, cfg: dict, *, is_admin, send_message, run_command=None):
    """Return None for messages belonging to existing commands; otherwise handle safely."""
    text = str(message.get("text") or "").strip()
    if not text:
        return None
    parts = text.split(None, 1)
    cmd = parts[0].lower().split("@", 1)[0]
    explicit = cmd in ("/ai", "/troly")
    question = (parts[1].strip() if len(parts) > 1 else "") if explicit else text
    if not explicit:
        if text.startswith("/") or re.fullmatch(r"#?(?:CARTB?|HL|CS|LK|TT|PR|BUY|PRE)[A-Z0-9-]{4,24}", text, re.I):
            return None
    sender = str((message.get("from") or {}).get("id") or "")
    chat = message.get("chat") or {}
    chat_id = chat.get("id")
    if (chat.get("type") != "private" or not sender or str(chat_id) != sender
            or not is_admin(sender, cfg) or not is_admin(chat_id, cfg)):
        # No private data and no DB access for any unauthorized/group request.
        return {"ok": True, "handled": True, "is_admin": False}
    if str(os.environ.get("DTH_ADMIN_AI_ENABLED", "true")).lower().strip() in ("0", "false", "off", "no"):
        if not explicit:
            return None
        sent = send_message(chat_id, "Trợ lý AI Admin đang tắt.")
        return {"ok": bool(isinstance(sent, dict) and sent.get("ok")), "handled": True, "is_admin": True}
    try:
        from services import telegram_admin_agent as agent
        history = lambda: __import__("services.telegram_conversation", fromlist=["_admin_history"])._admin_history(chat_id)  # noqa: E731
        if question and agent.is_action_request(question):
            # A request to change something: the real command runs and asks for confirmation itself.
            handled = agent.handle(message, question, send_message=send_message, run_command=run_command, history_fn=history)
            if handled is not None:
                return handled
        reply = answer_admin_question(question, cfg, explicit=explicit)
        if question and reply == _HELP:
            handled = agent.handle(message, question, send_message=send_message, run_command=run_command, history_fn=history)
            if handled is not None:
                return handled
            from services.telegram_conversation import admin_chat
            reply = admin_chat(question, chat_id)
    except Exception:
        reply = "⚠️ Chưa thể đọc dữ liệu DTHub. Hãy thử lại sau."
    sent = send_message(chat_id, reply)
    return {"ok": bool(isinstance(sent, dict) and sent.get("ok")), "handled": True, "is_admin": True}
