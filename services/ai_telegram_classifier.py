"""Feature 76: AI Telegram Intent Classifier & Natural Complaint/Inquiry Router.

- Classifies free-text messages into {intent: khieu_nai | hoi_gia | hoi_don | khac, order_id, urgency: 1-3, summary}
- khieu_nai: creates/updates SupportTicket in DB, replies with ticket code, forwards to Admin w/ "Đã xử lý" button
- hoi_don: looks up Order by order_id or Zalo phone and replies directly
- hoi_gia: replies with real live pricing catalog + direct order link
- Enforces Vietnamese "mình/bạn", <= 80 words, and NEVER promises refunds
"""

from __future__ import annotations

import os
import re
import logging
from typing import Any, Callable

from services.ai_caption import strip_markdown_artifacts
from services.ai_common import (
    InMemoryHashCache,
    InMemoryRateLimiter,
    call_llm_structured_json,
    compute_input_hash,
    get_ai_provider_config,
    get_telegram_ai_provider_config,
    telegram_ai_source,
)
from services.ai_consult import build_live_pricing_catalog, local_catalog_consult
from services.search_index import normalize_vi

VALID_INTENTS = frozenset({"khieu_nai", "hoi_gia", "hoi_don", "khac"})
MAX_BOT_REPLY_WORDS = 80
logger = logging.getLogger(__name__)

CLASSIFY_RATE_LIMITER = InMemoryRateLimiter(max_requests=20, window_seconds=60.0)
CLASSIFY_CACHE = InMemoryHashCache(ttl_seconds=300.0, max_entries=256)
TELEGRAM_CLASSIFY_RATE_LIMITER = InMemoryRateLimiter(max_requests=20, window_seconds=60.0)
TELEGRAM_CLASSIFY_CACHE = InMemoryHashCache(ttl_seconds=300.0, max_entries=256)

_GEMINI_CLASSIFY_SCHEMA: dict[str, Any] = {
    "type": "OBJECT",
    "properties": {
        "intent": {"type": "STRING"},
        "order_id": {"type": "STRING", "nullable": True},
        "urgency": {"type": "INTEGER"},
        "summary": {"type": "STRING"},
    },
    "required": ["intent", "order_id", "urgency", "summary"],
}

_ORDER_ID_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"#?\b((?:DTH|TT|LQ|LG|MXH|CS|PR|ORD)[A-Z0-9_-]{3,20})\b", re.IGNORECASE),
    re.compile(r"(?:đơn|don|mã đơn|ma don|order)\s*(?:hàng|hang|số|so|#|:)?\s*#?([A-Za-z0-9_-]{3,20})\b", re.IGNORECASE),
)
_PHONE_RE = re.compile(r"\b(0[35789]\d{8})\b")

_COMPLAINT_KWS = (
    "chua len",
    "khong len",
    "khong thay len",
    "chua chay",
    "bi tut",
    "tut follow",
    "tut like",
    "tut view",
    "bi loi",
    "loi don",
    "khieu nai",
    "chuyen nham",
    "sai noi dung",
    "chua duyet",
    "chua nhan duoc",
    "mat tien",
    "hoan tien",
    "bao hanh",
    "tre qua",
    "lau qua",
    "khong vao",
    "that bai",
    "huy don",
)

_PRICE_KWS = (
    "gia",
    "bao nhieu",
    "bang gia",
    "nhieu tien",
    "may tien",
    "gia sao",
    "goi nao re",
    "chi phi",
)

_ORDER_CHECK_KWS = (
    "trang thai",
    "kiem tra don",
    "tra cuu",
    "toi dau",
    "xong chua",
    "hoan tat chua",
    "tien do",
    "xem don",
    "check don",
)

_REFUND_PROMISE_RE = re.compile(
    r"(?:chắc chắn|cam kết|sẽ|mình sẽ|shop sẽ)\s+hoàn tiền[^.!?]*[.!?]?",
    re.IGNORECASE,
)

_STATUS_VI_MAP: dict[str, str] = {
    "PENDING": "Chờ thanh toán",
    "PAID": "Đã thanh toán — đang xếp hàng chạy",
    "PROCESSING": "Đang xử lý",
    "COMPLETED": "Hoàn tất",
    "PARTIAL_PAID": "Thanh toán thiếu — cần hỗ trợ",
    "EXPIRED": "Đã hết hạn thanh toán",
    "CANCELLED": "Đã huỷ",
    "FAILED": "Cần kiểm tra hỗ trợ",
}


def extract_order_id_from_text(text: str) -> str | None:
    raw = str(text or "").strip()
    # A Telegram @handle or email beginning with PR/TT is not an order code.
    # Genuine IDs supplied as plain text or after "mã đơn" still use the original patterns.
    raw = re.sub(r"https?://[^\s]+|[\w.+-]+@[\w.-]+\.[a-zA-Z]{2,}|(?<!\w)@[\w.-]+", " ", raw)
    for pat in _ORDER_ID_PATTERNS:
        m = pat.search(raw)
        if m:
            val = m.group(1).strip().lstrip("#").upper()
            # Avoid accidentally matching common Vietnamese words after "đơn"
            if val.lower() not in ("hang", "nay", "cua", "minh", "toi", "chua", "bi", "loi", "gia"):
                return val
    return None


def extract_phone_from_text(text: str) -> str | None:
    m = _PHONE_RE.search(re.sub(r"[\s.-]+", "", str(text or "")))
    return m.group(1) if m else None


def enforce_bot_reply_rules(text: str, *, max_words: int = MAX_BOT_REPLY_WORDS) -> str:
    """Ensure reply is clean Vietnamese <= 80 words, no Markdown, and NEVER promises refunds."""
    clean = strip_markdown_artifacts(text, allow_emoji=False)
    clean = _REFUND_PROMISE_RE.sub("Kỹ thuật viên sẽ kiểm tra và phản hồi phương án xử lý theo chính sách.", clean)
    clean = re.sub(r"\s+", " ", clean).strip()
    words = clean.split(" ")
    if len(words) > max_words:
        clean = " ".join(words[:max_words]).rstrip(",;:")
        if not clean.endswith((".", "!", "?")):
            clean += "."
    try:
        from services.moderation import enforce_moderation_if_enabled

        ok_mod, _err, _meta = enforce_moderation_if_enabled(
            clean, context="ai_telegram_reply", allow_links=True, allow_phones=False
        )
        if not ok_mod:
            return "Mình đã ghi nhận tin nhắn của bạn. Đội hỗ trợ DTHub sẽ kiểm tra và phản hồi sớm nhất nhé!"
    except Exception:
        pass
    return clean


def _rule_based_classify(text: str) -> dict[str, Any]:
    norm = normalize_vi(text)
    order_id = extract_order_id_from_text(text)

    if any(kw in norm for kw in _COMPLAINT_KWS):
        urgency = 3 if (order_id or any(u in norm for u in ("mat tien", "chuyen nham", "sai noi dung", "chua duyet", "chua len"))) else 2
        return {
            "intent": "khieu_nai",
            "order_id": order_id,
            "urgency": urgency,
            "summary": text.strip()[:120],
        }

    if any(kw in norm for kw in _PRICE_KWS):
        return {
            "intent": "hoi_gia",
            "order_id": None,
            "urgency": 1,
            "summary": text.strip()[:120],
        }

    if order_id or any(kw in norm for kw in _ORDER_CHECK_KWS) or extract_phone_from_text(text):
        return {
            "intent": "hoi_don",
            "order_id": order_id,
            "urgency": 2,
            "summary": text.strip()[:120],
        }

    return {
        "intent": "khac",
        "order_id": None,
        "urgency": 1,
        "summary": text.strip()[:120],
    }


def classify_customer_message(
    text: str,
    *,
    client_key: str = "127.0.0.1",
    http_post: Callable[[str, dict[str, str], dict[str, Any], float], dict[str, Any]] | None = None,
    rate_limiter: InMemoryRateLimiter | None = None,
    cache: InMemoryHashCache | None = None,
    telegram: bool = False,
) -> tuple[dict[str, Any], int]:
    """Classify free-form customer message into {intent, order_id, urgency, summary}."""
    clean_text = re.sub(r"\s+", " ", str(text or "").strip())
    if not clean_text:
        return {"ok": False, "error": "Nội dung tin nhắn không được để trống."}, 400
    if len(clean_text) > 1000:
        clean_text = clean_text[:1000]

    limiter = rate_limiter or (TELEGRAM_CLASSIFY_RATE_LIMITER if telegram else CLASSIFY_RATE_LIMITER)
    limit_per_min = int(os.environ.get("AI_RATE_LIMIT_PER_MIN") or 20)
    allowed, retry_after = limiter.check_and_consume(client_key, limit=limit_per_min)
    if not allowed:
        return {
            "ok": False,
            "error": f"Hệ thống đang nhận quá nhiều yêu cầu phân loại. Thử lại sau {retry_after} giây.",
            "retry_after": retry_after,
        }, 429

    provider_cfg = get_telegram_ai_provider_config() if telegram else get_ai_provider_config()
    cache_store = cache or (TELEGRAM_CLASSIFY_CACHE if telegram else CLASSIFY_CACHE)
    cache_key = compute_input_hash(
        "ai_tg_classify_v1",
        {"text": normalize_vi(clean_text), "provider": provider_cfg["provider"], "model": provider_cfg["model"],
         "source": "telegram:" + telegram_ai_source() if telegram else "api:env"},
    )
    cached_val = cache_store.get(cache_key)
    if isinstance(cached_val, dict):
        return {**cached_val, "cached": True}, 200

    parsed: dict[str, Any] | None = None
    used_model = provider_cfg["model"]

    if provider_cfg["provider"] in ("gemini", "openai") and provider_cfg["api_key"]:
        system_prompt = (
            "Bạn là bộ phân loại ý định tin nhắn khách hàng cho bot Telegram DTHub.\n"
            "Phân loại tin nhắn vào đúng 1 trong 4 intent:\n"
            "- khieu_nai: phản ánh đơn chưa lên, bị tụt, lỗi, chuyển nhầm tiền, bảo hành, bức xúc.\n"
            "- hoi_gia: hỏi bảng giá, chi phí dịch vụ, gói buff nào rẻ/tốt.\n"
            "- hoi_don: tra cứu trạng thái/tiến độ đơn hàng theo mã đơn hoặc SĐT.\n"
            "- khac: chào hỏi hoặc nội dung khác.\n"
            "Trả về DUY NHẤT JSON: {\"intent\": string, \"order_id\": string|null, \"urgency\": 1|2|3, \"summary\": string (tiếng Việt <= 20 từ)}."
        )
        try:
            parsed = call_llm_structured_json(
                provider=provider_cfg["provider"],
                api_key=provider_cfg["api_key"],
                model=provider_cfg["model"],
                system_prompt=system_prompt,
                messages=[{"role": "user", "content": clean_text}],
                json_schema=_GEMINI_CLASSIFY_SCHEMA,
                timeout=4.0,
                http_post=http_post,
            )
        except Exception:
            parsed = None
            used_model = "classify-rules-fallback"

    fallback = _rule_based_classify(clean_text)
    if isinstance(parsed, dict):
        intent = str(parsed.get("intent") or "").strip().lower()
        if intent not in VALID_INTENTS:
            intent = fallback["intent"]
        raw_oid = parsed.get("order_id")
        order_id = str(raw_oid).strip().lstrip("#").upper() if isinstance(raw_oid, str) and raw_oid.strip() else fallback["order_id"]
        try:
            urgency = max(1, min(3, int(parsed.get("urgency") or fallback["urgency"])))
        except (TypeError, ValueError):
            urgency = fallback["urgency"]
        summary = strip_markdown_artifacts(str(parsed.get("summary") or fallback["summary"]), allow_emoji=False)[:140]
    else:
        intent = fallback["intent"]
        order_id = fallback["order_id"]
        urgency = fallback["urgency"]
        summary = fallback["summary"]

    result = {
        "ok": True,
        "intent": intent,
        "order_id": order_id,
        "urgency": urgency,
        "summary": summary or clean_text[:120],
        "model": used_model,
        "cached": False,
    }
    cache_store.set(cache_key, result)
    return result, 200


def _lookup_order_for_reply(db, *, chat_id: str = "", order_id: str | None = None, phone: str | None = None):
    import models
    from sqlalchemy import func

    if not hasattr(models, "Order") or db is None:
        return None

    from services.telegram_order_access import owned_orders_query
    owned = owned_orders_query(db, chat_id)
    clean_oid = str(order_id or "").strip().lstrip("#").upper()
    if clean_oid:
        exact = owned.filter(func.upper(models.Order.order_id) == clean_oid).first()
        if exact is not None:
            return exact
        # Suffix match (e.g. user typed "đơn 1234" matching "DTH1234" or "TT1234")
        if len(clean_oid) >= 4:
            suffix = (
                owned
                .filter(func.upper(models.Order.order_id).endswith(clean_oid, autoescape=True))
                .order_by(models.Order.created_at.desc())
                .first()
            )
            if suffix is not None:
                return suffix

    clean_phone = re.sub(r"\D+", "", str(phone or ""))
    if len(clean_phone) >= 9:
        return (
            owned
            .filter(models.Order.zalo == clean_phone)
            .order_by(models.Order.created_at.desc())
            .first()
        )
    return None


def handle_classified_telegram_message(
    db,
    sess_row,
    chat_id: str,
    text: str,
    *,
    username: str = "",
    first_name: str = "",
    site_base_url: str | None = None,
    send_fn: Callable[..., Any] | None = None,
    upsert_ticket_fn: Callable[..., dict] | None = None,
    http_post: Callable[[str, dict[str, str], dict[str, Any], float], dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Classify free-text Telegram message and execute the right workflow (ticket / order lookup / live pricing)."""
    base_url = (site_base_url or os.environ.get("APP_BASE_URL") or "https://dth206.vercel.app").rstrip("/")
    from services.telegram_price_consult import (parse_price_request, consult_mxh_price, get_context, save_context, safe_intent_text,
                                                 is_locket_price_question, consult_locket_price)
    if send_fn is None:
        from services.telegram_customer_service import send_customer_message
        send_fn = send_customer_message

    def send_live_price(request):
        try:
            result = consult_mxh_price(request, base_url=base_url)
        except Exception as exc:
            logger.warning("Telegram live price consultation unavailable (%s)", type(exc).__name__)
            result = {"reply": "Mình chưa đọc được bảng giá hiện tại. Giá không được đoán; bạn vui lòng thử lại hoặc xem trên DTHub.", "status": "unavailable", "suggestSlug": None, "order_url": None}
        save_context(db, sess_row, request)
        send_fn(chat_id, result["reply"])
        return {"action": "ai_price_reply", "intent": "hoi_gia", **result}

    local_intent = _rule_based_classify(text)
    from services.telegram_conversation import customer_concern_reply
    context = get_context(sess_row)
    # A prospective worry is not itself proof of an order problem; explicit identifiers retain priority.
    concern = customer_concern_reply(text, context)
    if concern and not extract_order_id_from_text(text) and not extract_phone_from_text(text) and local_intent["intent"] != "hoi_don":
        send_fn(chat_id, concern)
        return {"action": "ai_other_reply", "intent": "khac", "reply": concern}
    if is_locket_price_question(text) and local_intent["intent"] not in ("hoi_don", "khieu_nai"):
        if not extract_order_id_from_text(text) and not extract_phone_from_text(text):
            result = consult_locket_price(base_url=base_url)
            send_fn(chat_id, result["reply"])
            return {"action": "ai_price_reply", "intent": "hoi_gia", **result}
        # An explicit order or phone identifier retains the ownership-checked lookup path.
        local_intent = {**local_intent, "intent": "hoi_don", "order_id": extract_order_id_from_text(text)}
    price_request = parse_price_request(text, context)
    live_price = (price_request is not None and (price_request.get("platform") or price_request.get("action"))
                  and local_intent["intent"] not in ("hoi_don", "khieu_nai"))
    if live_price:
        return send_live_price(price_request)
    # Anything else the website answers (tools, VIP, LUMI, payment, warranty, support, how-tos) comes from
    # the site's own content, so a question that only looks like a price question is not turned into one.
    if local_intent["intent"] not in ("hoi_don", "khieu_nai"):
        from services import web_knowledge
        try:
            known = web_knowledge.answer(text, audience="customer", http_post=http_post)
        except Exception as exc:
            logger.warning("Telegram site knowledge unavailable (%s)", type(exc).__name__)
            known = None
        if known:
            send_fn(chat_id, known["reply"])
            return {"action": "ai_site_answer", "intent": "khac", "reply": known["reply"], "source": known["source"]}
    if price_request is not None and local_intent["intent"] not in ("hoi_don", "khieu_nai"):
        return send_live_price(price_request)

    # Exact customer complaints / order lookups stay on-device and preserve ownership checks.
    # The external AI classifier receives only allowlisted service/intent words, no raw customer message.
    classification = local_intent
    if local_intent["intent"] == "khac":
        signal = safe_intent_text(text, context)
        if signal:
            ai_result, status = classify_customer_message(signal, client_key=f"tg:{chat_id}", http_post=http_post, telegram=True)
            if status == 200:
                classification = {**ai_result, "order_id": None, "summary": str(text or "")[:120]}
                if classification["intent"] in ("khieu_nai", "hoi_don"):
                    classification = local_intent
                if classification["intent"] == "hoi_gia":
                    price_request = parse_price_request(signal, get_context(sess_row))
                    if price_request is not None:
                        return send_live_price(price_request)

    intent = classification["intent"]
    order_id = classification.get("order_id")
    urgency = int(classification.get("urgency") or 1)
    summary = str(classification.get("summary") or text[:120])

    if send_fn is None:
        from services.telegram_customer_service import send_customer_message
        send_fn = send_customer_message

    # 1. COMPLAINT -> create/update SupportTicket in DB + forward to admin w/ "Đã xử lý" button + reply with ticket code
    if intent == "khieu_nai":
        if order_id and _lookup_order_for_reply(db, chat_id=chat_id, order_id=order_id) is None:
            order_id = None
        if upsert_ticket_fn is None:
            from services.telegram_customer_service import upsert_customer_support_message
            upsert_ticket_fn = upsert_customer_support_message

        urgency_tag = {3: "[KHẨN]", 2: "[ƯU TIÊN]", 1: "[HỖ TRỢ]"}.get(urgency, "[HỖ TRỢ]")
        subject = f"{urgency_tag} {summary}"[:180]
        tk_res = upsert_ticket_fn(
            db,
            source="telegram",
            body=text,
            telegram_chat_id=str(chat_id),
            zalo_phone=str(getattr(sess_row, "zalo_phone", "") or ""),
            order_code=str(order_id or ""),
            subject=subject,
            username=username,
            first_name=first_name,
            reuse_window_hours=24,
            notify_admin=True,
        )
        tcode = str(tk_res.get("ticket_code") or "TK-NEW").upper()
        ord_part = f" cho đơn #{order_id}" if order_id else ""
        reply = enforce_bot_reply_rules(
            f"Mình đã ghi nhận phản hồi của bạn{ord_part} và tạo phiếu hỗ trợ #{tcode}. "
            f"Đội kỹ thuật đã nhận thông báo và sẽ kiểm tra xử lý sớm nhất cho bạn nhé. "
            f"Bạn có thể gửi thêm ảnh biên lai hoặc chi tiết ngay tại đây."
        )
        send_fn(chat_id, reply)
        return {
            "action": "ai_complaint_ticket",
            "intent": intent,
            "ticket_code": tcode,
            "order_id": order_id,
            "urgency": urgency,
            "reply": reply,
            "admin_notified": bool(tk_res.get("admin_notified")),
        }

    # 2. ORDER INQUIRY -> auto-lookup Order by order_id or Zalo phone and reply immediately
    if intent == "hoi_don":
        phone_cand = extract_phone_from_text(text) or str(getattr(sess_row, "zalo_phone", "") or "")
        order = _lookup_order_for_reply(db, chat_id=chat_id, order_id=order_id, phone=phone_cand)
        if order is not None:
            oid_disp = str(getattr(order, "order_id", "") or order_id or "").upper()
            st_raw = str(getattr(order, "status", "PENDING") or "PENDING").upper()
            st_vi = _STATUS_VI_MAP.get(st_raw, st_raw)
            pkg_disp = str(getattr(order, "package_name", "") or getattr(order, "service_type", "") or "Dịch vụ DTHub")
            reply = enforce_bot_reply_rules(
                f"Mình vừa tra cứu đơn #{oid_disp} ({pkg_disp}): trạng thái hiện tại là {st_vi}. "
                f"Bạn có thể theo dõi chi tiết tại {base_url}/tra-cuu. Cần kiểm tra thêm bạn cứ nhắn mình nhé!"
            )
            send_fn(chat_id, reply)
            return {"action": "ai_order_lookup_found", "intent": intent, "order_id": oid_disp, "reply": reply}

        missing_hint = f"đơn #{order_id}" if order_id else "đơn hàng của bạn"
        reply = enforce_bot_reply_rules(
            f"Mình chưa tìm thấy {missing_hint} trên hệ thống. "
            f"Bạn gửi đúng mã đơn thuộc tài khoản đã liên kết, hoặc đăng nhập DTHub và tra nhanh tại {base_url}/tra-cuu nhé!"
        )
        send_fn(chat_id, reply)
        return {"action": "ai_order_lookup_missing", "intent": intent, "order_id": order_id, "reply": reply}

    # 3. PRICE INQUIRY -> reply using real live pricing catalog + direct order link
    if intent == "hoi_gia":
        catalog = build_live_pricing_catalog(strict_live=True)
        consult_out = local_catalog_consult(text, [], catalog)
        slug = consult_out.get("suggestSlug")
        order_link = f"{base_url}/dat-hang/{slug}" if slug else f"{base_url}/#dthServicePicker"
        raw_reply = f"{consult_out['reply']} Đặt nhanh tại: {order_link}"
        reply = enforce_bot_reply_rules(raw_reply)
        send_fn(chat_id, reply)
        return {
            "action": "ai_price_reply",
            "intent": intent,
            "suggestSlug": slug,
            "order_url": order_link,
            "reply": reply,
        }

    # General conversation is bounded to DTHub; no data access or mutation.
    from services.telegram_conversation import customer_chat
    reply = customer_chat(text, get_context(sess_row), chat_id, http_post=http_post)
    send_fn(chat_id, reply)
    return {"action": "ai_other_reply", "intent": intent, "reply": reply}
