"""What the website says, as short facts a Telegram bot can answer from.

Both bots use this: the customer bot to answer anything about the site (services, tools, VIP, LUMI,
payment, warranty, support), the staff bot for the same questions about the shop it runs.

Facts are built from the pages the site itself serves (search index, service FAQs, customer handbook,
VIP tiers, LUMI economy), never from customer or order data. The model, when one is configured,
only rewrites those facts in a friendly way; numbers and links in its answer must come from the facts.
"""
from __future__ import annotations

import html
import logging
import os
import re
import threading
import time

from services.ai_common import InMemoryRateLimiter
from services.search_index import normalize_vi

logger = logging.getLogger(__name__)

_TTL = 600
_LIMIT = InMemoryRateLimiter(max_requests=20, window_seconds=60)
_LOCK = threading.Lock()
_CACHE: dict = {"at": 0.0, "facts": []}
MAX_FACTS = 4
MIN_SCORE = 8.0
_STOP = frozenset(
    "la va cua cho toi minh ban co khong duoc nhu the nao gi nay do cac mot nhung de voi thi ma o tai tren "
    "hay cung nua roi se da dang vay a oi nhe nha ha ah ko k hoi cho biet hoac nen can muon giup xin chao "
    "nhieu gia dich vu lam sao nhu nao the nao nao".split())
_SENSITIVE = re.compile(r"\b(?:token|password|secret|api\s*key|apikey|otp|cookie|bearer|private key)\b", re.I)


def _site_base() -> str:
    return (os.environ.get("APP_BASE_URL") or "https://dth206.vercel.app").rstrip("/")


def _fact(title, text, url="", keywords="", group="") -> dict:
    return {"title": str(title).strip(), "text": re.sub(r"\s+", " ", str(text or "")).strip(),
            "url": str(url or "").strip(), "keywords": str(keywords or ""), "group": group}


def _from_index() -> list[dict]:
    from services.search_index import build_static_search_index
    out = []
    for item in build_static_search_index():
        text = item.get("desc") or ""
        if item.get("price"):
            text = f"{text} Giá: {item['price']}.".strip()
        out.append(_fact(item.get("title"), text, item.get("url"), item.get("keywords"), item.get("group") or ""))
    return out


def _from_service_faqs() -> list[dict]:
    from services.search_index import get_service_landing_configs
    out = []
    landings = get_service_landing_configs()
    for slug, cfg in (landings.items() if isinstance(landings, dict) else []):
        for faq in cfg.get("faqs") or []:
            q = str(faq.get("q") or faq.get("question") or "").strip()
            a = str(faq.get("a") or faq.get("answer") or "").strip()
            if q and a:
                out.append(_fact(q, a, f"/dich-vu/{slug}", slug.replace("-", " "), "FAQ"))
    return out


def _from_handbook() -> list[dict]:
    from services.customer_handbook import load_customer_handbook
    out = []
    for sec in load_customer_handbook().get("sections") or []:
        slug = sec.get("slug") or ""
        url = f"/so-tay/{slug}"
        for faq in sec.get("faqs") or []:
            out.append(_fact(faq.get("q"), faq.get("a"), url, sec.get("title", ""), "Sổ tay"))
        steps = " ".join(f"{i}. {s.get('title', '')}: {s.get('detail', '')}" for i, s in enumerate(sec.get("steps") or [], 1))
        contacts = " ".join(f"{c.get('label')}: {c.get('value')}." for c in sec.get("contacts") or [])
        body = " ".join(x for x in (sec.get("summary"), steps, contacts) if x)
        if body:
            out.append(_fact(sec.get("title"), body, url, sec.get("badge", ""), "Sổ tay"))
    return out


def _from_vip() -> list[dict]:
    try:
        import models
        payload = models.get_public_vip_tiers_payload()
    except Exception:
        return []
    if not isinstance(payload, dict) or not payload.get("vip_enabled", True):
        return []
    tiers = payload.get("tiers") or []
    parts = []
    for tier in tiers:
        if isinstance(tier, dict):
            name = tier.get("name") or tier.get("label") or ""
            pct = tier.get("discount_pct") if tier.get("discount_pct") is not None else tier.get("discount")
            floor = tier.get("min_spend") if tier.get("min_spend") is not None else tier.get("threshold")
            if name:
                parts.append(f"{name}" + (f" giảm {pct}%" if pct not in (None, "") else "") + (f" từ {floor}đ chi tiêu" if floor not in (None, "") else ""))
    text = "Hạng VIP giảm giá tự động theo tổng chi tiêu theo số điện thoại đã liên kết." + (" " + "; ".join(parts) + "." if parts else "")
    return [_fact("Đặc quyền VIP và bảng hạng", text, "/dac-quyen-vip", "vip hang giam gia chiet khau uu dai thanh vien", "VIP")]


def _from_lumi() -> list[dict]:
    try:
        from services.lumi import settings as lumi_settings
        with lumi_settings.new_session() as db:
            conf = lumi_settings.load(db)
        eco = conf["economy"]
        text = (f"LUMI-DTH là thú cưng 4D của khách DTHub. Mỗi ngày có {eco['free_turns']} lượt chat AI miễn phí; "
                f"từ lượt thứ {eco['free_turns'] + 1} mỗi lượt tốn {eco['turn_fee']} điểm. "
                f"Tối đa {eco['per_day']} tin mỗi ngày. Điểm LUMI kiếm được khi chăm thú và mua hàng, dùng cho các lượt chat thêm. "
                "Mở LUMI bằng nút LUMI cạnh ô nhập tin của bot khách hoặc trang /lumi sau khi xác minh Telegram.")
    except Exception:
        return []
    return [_fact("LUMI-DTH: lượt chat và điểm", text, "/lumi", "lumi thu cung diem chat ai luot nhan nhan tin free mien phi mot ngay moi ngay", "LUMI")]


_SOURCES = (_from_index, _from_service_faqs, _from_handbook, _from_vip, _from_lumi)


def all_facts(*, refresh: bool = False) -> list[dict]:
    now = time.time()
    with _LOCK:
        if not refresh and _CACHE["facts"] and now - _CACHE["at"] < _TTL:
            return _CACHE["facts"]
    facts: list[dict] = []
    for source in _SOURCES:
        try:
            facts.extend(source())
        except Exception as exc:  # one broken source must not silence the rest
            logger.warning("Web knowledge source %s unavailable (%s)", source.__name__, type(exc).__name__)
    with _LOCK:
        _CACHE.update(at=now, facts=facts)
    return facts


def _words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]+", normalize_vi(text)) if len(w) > 1 and w not in _STOP}


def _idf(facts: list[dict]) -> dict[str, float]:
    import math
    df: dict[str, int] = {}
    for fact in facts:
        for w in _words(fact["title"] + " " + fact["keywords"] + " " + fact["text"]):
            df[w] = df.get(w, 0) + 1
    n = len(facts) or 1
    return {w: math.log((n + 1) / (c + 1)) + 0.5 for w, c in df.items()}


MIN_COVERAGE = 0.6
RARE_IDF = 3.0


def retrieve(question: str, *, limit: int = MAX_FACTS, facts: list[dict] | None = None) -> list[dict]:
    """The facts that best match the question; empty when nothing matches well enough.

    A word that appears in many facts counts little, and words the site never mentions count against
    the match, so everyday chat ("gợi ý việc làm cuối tuần") does not get answered with an unrelated page.
    """
    q = _words(question)
    pool = facts if facts is not None else all_facts()
    if not q or not pool:
        return []
    idf = _idf(pool)
    unknown = max(idf.values(), default=1.0)
    weight = {w: idf.get(w, unknown) for w in q}
    total = sum(weight.values())
    scored = []
    for fact in pool:
        title, kw, body = _words(fact["title"]), _words(fact["keywords"]), _words(fact["text"])
        matched = q & (title | kw | body)
        if not matched:
            continue
        coverage = sum(weight[w] for w in matched) / total
        score = sum(weight[w] * (3.0 if w in title else 2.5 if w in kw else 1.0) for w in matched)
        rare = any(idf.get(w, 0) >= RARE_IDF for w in matched)
        if coverage >= MIN_COVERAGE and score >= MIN_SCORE and (len(matched) >= 2 or rare):
            scored.append((score, fact))
    scored.sort(key=lambda pair: -pair[0])
    seen, unique = set(), []
    for pair in scored:
        key = (pair[1]["title"], pair[1]["url"])
        if key not in seen:
            seen.add(key)
            unique.append(pair)
    if not unique:
        return []
    top = unique[0][0]
    return [fact for score, fact in unique[:limit] if score >= top * 0.5]


def _link(fact: dict) -> str:
    url = fact.get("url") or ""
    return url if url.startswith("http") else (_site_base() + url if url else "")


def facts_reply(found: list[dict]) -> str:
    """Plain, deterministic answer used when no model is configured or the model's answer is rejected."""
    best = found[0]
    text = best["text"]
    if len(text) > 420:
        text = text[:420].rsplit(" ", 1)[0] + "…"
    lines = [f"<b>{html.escape(best['title'])}</b>", html.escape(text)]
    link = _link(best)
    if link:
        lines.append("Xem thêm: " + html.escape(link))
    others = [f["title"] for f in found[1:3]]
    if others:
        lines.append("Có thể bạn cũng muốn xem: " + "; ".join(html.escape(t) for t in others))
    return "\n".join(lines)


def _numbers(text: str) -> set[str]:
    return {re.sub(r"[.,\s]", "", n) for n in re.findall(r"\d[\d.,]*\d|\d", str(text or ""))}


def grounded(answer: str, found: list[dict], question: str) -> bool:
    """Reject an answer that brings numbers or links the facts and the question do not contain."""
    if not answer or _SENSITIVE.search(normalize_vi(answer)):
        return False
    allowed_numbers = _numbers(" ".join(f["text"] + " " + f["title"] for f in found) + " " + question)
    if any(n not in allowed_numbers for n in _numbers(answer) if len(n) > 1):
        return False
    allowed_links = {f.get("url") for f in found} | {_link(f) for f in found}
    allowed_text = " ".join(f["text"] for f in found)
    for link in re.findall(r"https?://[^\s<>\"']+|(?<![\w/])/[a-z0-9][\w\-/?=&#]*", answer):
        link = link.rstrip(".,)")
        if link not in allowed_links and link not in allowed_text and not any(link.startswith(a) for a in allowed_links if a):
            return False
    return True


_PROMPTS = {
    "customer": ("Bạn là trợ lý AI của DTHub, trả lời khách trên Telegram. Xưng mình/bạn, thân thiện, tự nhiên như nhân viên tư vấn thật. "
                 "Chỉ dùng các THÔNG TIN bên dưới để trả lời; không bịa giá, số liệu, chính sách. "
                 "Nếu thông tin không đủ, nói thẳng là chưa chắc và gợi ý hỏi Zalo/Telegram hỗ trợ. "
                 "Không hứa hoàn tiền, không đặt đơn hộ, không xin mật khẩu/OTP."),
    "admin": ("Bạn là trợ lý của chủ shop DTHub, nói chuyện như một nhân viên thân thiết, thẳng thắn và biết việc. "
              "Chỉ dùng THÔNG TIN bên dưới cho số liệu và quy định của website; không bịa."),
}


def answer(question: str, *, audience: str = "customer", history: list[dict] | None = None, http_post=None) -> dict | None:
    """A reply grounded in the website's own content, or None when the site has nothing on the subject."""
    from services.telegram_conversation import safe_general_text
    # Matching runs locally on the whole question. Only identifier-free text may reach a model.
    local = re.sub(r"https?://\S+|[\w.+-]+@[\w.-]+\.[a-zA-Z]{2,}|(?:\+?\d[ .-]?){7,}", " ", str(question or ""))[:600]
    found = retrieve(local)
    if not found:
        return None
    safe = safe_general_text(question)
    reply = ""
    source = "facts"
    try:
        from services.ai_common import call_llm_structured_json, get_telegram_ai_provider_config
        cfg = get_telegram_ai_provider_config()
        if safe and cfg.get("api_key") and cfg.get("provider") in ("gemini", "openai") and _LIMIT.check_and_consume("web-knowledge:" + audience)[0]:
            block = "\n".join(f"- {f['title']}: {f['text'][:600]} ({_link(f)})" for f in found)
            obj = call_llm_structured_json(
                provider=cfg["provider"], api_key=cfg["api_key"], model=cfg["model"],
                system_prompt=_PROMPTS.get(audience, _PROMPTS["customer"]) + "\nTHÔNG TIN:\n" + block +
                "\nTrả lời tối đa 120 từ, đoạn ngắn, không Markdown, kèm link liên quan nếu có trong THÔNG TIN. JSON {reply:string}.",
                messages=_turns(history, safe),
                json_schema={"type": "OBJECT", "properties": {"reply": {"type": "STRING"}}, "required": ["reply"]},
                timeout=5.0, max_output_tokens=360, temperature=0.35, http_post=http_post)
            candidate = str((obj or {}).get("reply") or "").strip()[:900]
            if grounded(candidate, found, safe):
                reply, source = html.escape(candidate), "ai"
    except Exception as exc:
        logger.warning("Web knowledge model unavailable (%s)", type(exc).__name__)
    if not reply:
        reply = facts_reply(found)
    return {"reply": reply, "source": source, "facts": [f["title"] for f in found]}


def _turns(history, text):
    from services.telegram_conversation import _provider_turns
    return _provider_turns(history or [], text)
