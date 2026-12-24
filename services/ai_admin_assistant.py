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
PAID_STATUSES = ("PAID", "PROCESSING", "COMPLETED", "DONE", "SUCCESS")
STATUS_LABELS = {
    "PAID": "Đã thanh toán", "PROCESSING": "Đang xử lý",
    "COMPLETED": "Hoàn tất", "DONE": "Hoàn tất", "SUCCESS": "Hoàn tất",
    "FAILED": "Lỗi — cần kiểm tra", "REFUNDED": "Đã hoàn tiền",
    "CANCELLED": "Đã hủy", "EXPIRED": "Hết hạn",
    "PARTIAL_PAID": "Thanh toán thiếu", "PENDING": "Chờ thanh toán",
}
INTENTS = frozenset({"finance", "late", "overview", "unmatched", "unknown"})
PERIODS = frozenset({"today", "month", "all_time"})
_PHONE_PATTERN = re.compile(r"(?<![\w+])(?:\+?84|0)[ .-]*[35789](?:[ .-]*\d){8}(?!\w|[.-]\d)")
_HELP = (
    "🤖 <b>Trợ lý AI DTHub (chỉ đọc)</b>\n"
    "Bạn có thể hỏi trực tiếp hoặc dùng <code>/ai</code>:\n"
    "• Hôm nay lợi nhuận bao nhiêu?\n"
    "• Doanh thu tháng này?\n"
    "• Đơn nào đang bị kẹt?\n"
    "• Tổng quan đơn hàng hôm nay\n"
    "• Giao dịch chưa khớp?\n"
    "• <code>/ai zalo SỐ_ĐIỆN_THOẠI</code> — lịch sử mua hàng\n"
    "Chỉ hoạt động trong chat riêng của Admin. Không sửa đơn hay xác nhận tiền."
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
        from services.ai_common import get_ai_provider_config, call_llm_structured_json
        cfg = get_ai_provider_config()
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
    return when.strftime("%d/%m/%Y %H:%M")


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
    lines = [f"🛍 <b>Lịch sử mua hàng Zalo {masked}</b>",
             f"Tìm thấy <b>{count}</b> đơn đã mua/đã ghi nhận thanh toán (trang {page}/{pages}).",
             "Giá trị hiển thị là giá trị đơn, không nhất thiết là tiền thực thu."]
    for oid, name, service, amount, status, paid_at, created_at in rows:
        product = _esc(str(name or service or "Dịch vụ")[:140])
        label = _esc(STATUS_LABELS.get(str(status or "").upper(), str(status or "Không rõ")[:32]))
        lines.append(f"• <b>{product}</b> — {_money(amount)}\n  {_date(paid_at or created_at, models.VN_TZ)} | {label} | <code>{_esc(oid)}</code>")
    if page < pages:
        lines.append(f"Trang tiếp theo: <code>/ai zalo SỐ_ĐIỆN_THOẠI trang {page + 1}</code>")
    return "\n".join(lines)


def _finance(db, models, period: str, cfg: dict) -> str:
    summary = models.get_profit_summary(db, cfg=cfg)
    b = summary[period]
    label = {"today": "Hôm nay", "month": "Tháng này", "all_time": "Toàn thời gian"}[period]
    lines = [
        f"📊 <b>Tài chính DTHub — {label} (GMT+7)</b>",
        f"• Thực thu: <b>{_money(b['cash_revenue'])}</b>",
        f"• Giá trị voucher: {_money(b['voucher_revenue'])}",
        f"• Giá vốn đã ghi: {_money(b['cost'])}",
        f"• Lợi nhuận theo giá vốn đã ghi: <b>{_money(b['profit'])}</b>",
        f"• Đơn thanh toán: {int(b['paid_orders'])}",
    ]
    unknown = int(b.get("unknown_cost_orders") or 0)
    if unknown:
        lines.append(f"⚠️ Còn {unknown} đơn chưa xác minh giá vốn; lợi nhuận chưa phải số cuối cùng.")
    else:
        lines.append("Lợi nhuận theo công thức đang dùng trong Admin, không phải báo cáo kế toán đã kiểm toán.")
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
    lines = [f"⏳ <b>Đơn cần kiểm tra</b>",
             f"• Đã thanh toán/đang xử lý quá {LATE_MINUTES} phút: <b>{late.count()}</b>",
             f"• Đang ở trạng thái lỗi: <b>{failed.count()}</b>"]
    for title, query in (("Đơn chậm nhất", late.order_by(reference.asc())), ("Đơn lỗi gần đây", failed.order_by(o.created_at.desc()))):
        rows = query.limit(5).all()
        if rows:
            lines.append(f"\n<b>{title}:</b>")
            for oid, name, service, status, paid_at, created_at in rows:
                lines.append(f"• <code>{_esc(oid)}</code> — {_esc(str(name or service)[:100])} | {_date(paid_at or created_at, models.VN_TZ)}")
    lines.append("Xem chi tiết trong Admin. Trợ lý không tự xử lý lại đơn.")
    return "\n".join(lines)


def _overview(db, models) -> str:
    from sqlalchemy import func
    o = models.Order
    now = models.now_gmt7()
    start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    rows = (db.query(o.status, func.count(o.order_id))
            .filter(o.created_at >= start, o.created_at < start + dt.timedelta(days=1))
            .group_by(o.status).all())
    lines = ["📦 <b>Đơn tạo hôm nay (GMT+7)</b>", f"Tổng: <b>{sum(int(n) for _, n in rows)}</b>"]
    for status, n in sorted(rows, key=lambda row: str(row[0])):
        lines.append(f"• {_esc(STATUS_LABELS.get(status, str(status or 'Không rõ')[:32]))}: {int(n)}")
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
    if intent == "unknown" and explicit:
        intent = _intent_from_model(question)
    if intent == "unknown":
        return _HELP
    period = _period(q)
    if intent == "finance" and period not in PERIODS:
        return "Hiện hỗ trợ lợi nhuận hôm nay, tháng này hoặc toàn thời gian."
    if intent == "overview" and period != "today":
        return "Hiện hỗ trợ tổng quan đơn tạo hôm nay."
    db = models.SessionLocal()
    try:
        if intent == "customer":
            m = re.search(r"\btrang\s+(\d{1,6})\b", q)
            page = max(1, int(m.group(1))) if m else 1
            return _customer_history(db, models, phones[0], page)
        if intent == "finance":
            return _finance(db, models, period, cfg)
        if intent == "late":
            return _late_orders(db, models)
        if intent == "unmatched":
            count = db.query(models.UnmatchedTransaction.id).filter(models.UnmatchedTransaction.status == "PENDING").count()
            return f"⚠️ Có <b>{count}</b> giao dịch chưa khớp. Dùng <code>/unmatched</code> để xem trong menu quản trị."
        return _overview(db, models)
    except Exception:
        # Avoid sending DB exception text, credentials, or customer data to Telegram.
        return "⚠️ Chưa thể đọc dữ liệu DTHub. Hãy thử lại sau hoặc mở Admin."
    finally:
        db.close()


def handle_admin_ai_message(message: dict, cfg: dict, *, is_admin, send_message):
    """Return None for messages belonging to existing commands; otherwise handle safely."""
    text = str(message.get("text") or "").strip()
    if not text:
        return None
    parts = text.split(None, 1)
    cmd = parts[0].lower().split("@", 1)[0]
    explicit = cmd in ("/ai", "/troly")
    question = (parts[1].strip() if len(parts) > 1 else "") if explicit else text
    if not explicit:
        if text.startswith("/") or not (_phones(text) or _local_intent(text) != "unknown"
                or re.search(r"\b(zalo|so dien thoai)\b|khach.*mua", _fold(text))):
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
        reply = answer_admin_question(question, cfg, explicit=explicit)
    except Exception:
        reply = "⚠️ Chưa thể đọc dữ liệu DTHub. Hãy thử lại sau."
    sent = send_message(chat_id, reply)
    return {"ok": bool(isinstance(sent, dict) and sent.get("ok")), "handled": True, "is_admin": True}
