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
import unicodedata
from functools import lru_cache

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
    "nhieu gia dich vu lam sao nhu nao the nao nao kieu loai vay dang bang cach thi het luon nua biet dua phai lay xem nhan may bay yeu ten thich nhat moi vua tung ra".split())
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
        from services.lumi import guide, settings as lumi_settings
        with lumi_settings.new_session() as db:
            conf = lumi_settings.load(db)
        return [_fact(title, text, "/lumi", keywords, "LUMI") for title, text, keywords in guide.facts(conf)]
    except Exception:
        return []


def _from_prices() -> list[dict]:
    from services.web_prices import rows
    return [_fact(title, text, url, keywords, "Bảng giá") for title, text, url, keywords in rows()]


def _from_overview() -> list[dict]:
    """One answer to "what does the shop sell": every service with its price, then how to pay."""
    from services.catalog_registry import get_free_tools_catalog
    from services.web_prices import services
    tools = len(get_free_tools_catalog(active_only=True))
    text = ("DTHub là shop dịch vụ số tự động 24/7, có: " + "; ".join(services()) + ". "
            + (f"Có {tools} công cụ miễn phí. " if tools else "")
            + "Đặt đơn chỉ cần UID hoặc link công khai, không cần mật khẩu; thanh toán bằng cách quét VietQR.")
    return [_fact("DTHub bán những gì", text, "/", OVERVIEW_WORDS, OVERVIEW)]


OVERVIEW = "Tổng quan"
OVERVIEW_WORDS = "dthub shop web ban nhung gi co dich vu nao san pham mat hang danh sach"
_ASKS_OVERVIEW = re.compile(
    r"\b(?:ban|co|lam|cung cap|kinh doanh) (?:nhung |cac |duoc )*(?:gi|mat hang gi|san pham gi|dich vu (?:gi|nao))\b(?! (?:do|the|ma) )"
    r"|\b(?:nhung|cac|danh sach|tat ca) (?:dich vu|san pham|mat hang)\b|\bdich vu (?:gi|nao)\b|\bbang gia\b"
    r"|\b(?:dthub|shop|web(?:site)?|trang) (?:nay |minh |cua (?:ban|minh|cau) )?la (?:gi|shop gi|web gi)\b")
_SHOP = re.compile(r"\b(?:dthub|shop|web(?:site)?|trang|ben (?:ban|minh|cau))\b")


def asks_overview(question: str) -> bool:
    """The question is about the whole shop, not about one of its services."""
    plain = normalize_vi(question)
    if not _ASKS_OVERVIEW.search(plain):
        return False
    return bool(_SHOP.search(plain) or re.search(r"\bdich vu\b|\bban (?:nhung |cac )*gi\b|\bbang gia\b", plain))


def overview() -> dict | None:
    return next((fact for fact in all_facts() if fact["group"] == OVERVIEW), None)


_SOURCES = (_from_overview, _from_prices, _from_index, _from_service_faqs, _from_handbook, _from_vip, _from_lumi)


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
    for fact in facts:
        fact["topic"] = _EXTRA_KEYWORDS.get(fact["url"], "")
    with _LOCK:
        _CACHE.update(at=now, facts=facts)
    return facts


# Words people use for a page that its own text does not hold.
_EXTRA_KEYWORDS = {
    "/so-tay/quet-vietqr": "thanh toan chuyen khoan tra tien nap tien ngan hang momo zalopay quet ma",
    "/so-tay/ho-tro": "lien he zalo hotline telegram admin chu shop nhan vien tu van ho tro so dien thoai",
    "/refund-policy": "bao hanh hoan tien doi tra bu tut voucher",
    "/so-tay/dat-don": "dat don mua hang cach dat mua the nao",
    "/tai-khoan": "dang ky dang nhap tao tai khoan",
    "/danh-gia": "uy tin lua dao tin tuong danh gia phan hoi",
    "/so-tay/tra-cuu-don": "tra cuu kiem tra don hang trang thai tien do",
}
# Shorthand of a question -> the words the site uses. Read after the accents are gone.
_SHORTHAND = {
    "acc": "tai khoan", "tk": "tai khoan", "nick": "tai khoan", "fb": "facebook", "ig": "instagram", "insta": "instagram",
    "yt": "youtube", "ytb": "youtube", "tt": "tiktok", "tik": "tiktok", "tok": "tiktok", "lq": "lien quan", "aov": "lien quan",
    "tele": "telegram", "tym": "tim", "fl": "follow", "flow": "follow", "sub": "follow", "followers": "follow",
    "follower": "follow", "likes": "like", "views": "view", "cmt": "comment", "pet": "lumi thu cung", "ck": "chuyen khoan", "bh": "bao hanh",
    "sdt": "hotline", "ship": "giao", "uytin": "uy tin",
}
_PRICE_ASKED = re.compile(r"\b(?:gia (?:ca|sao|bao nhieu|the nao|ra sao|re nhat)|bao nhieu (?:tien|1 thang|mot thang)|het bao nhieu|"
                          r"may tien|nhieu tien|bao tien|bang gia|bao gia|chi phi)\b")


def asks_price(question: str) -> bool:
    plain = normalize_vi(question)
    return bool(_PRICE_ASKED.search(plain) or re.search(r"\bgia\b.*\bbao nhieu\b", plain)
                or re.search(r"\bgiá\b", unicodedata.normalize("NFC", str(question or "").lower())))


# Whole phrases that mean a page the words themselves do not point at.
_PHRASES = ((re.compile(r"\b(?:bi lua|lua dao|scam)\b"), " uy tin "), (re.compile(r"\b(?:cong tac vien|ctv)\b"), " hoa hong gioi thieu "),
            (re.compile(r"\bma giam(?: gia)?\b|\bvoucher\b"), " giam gia uu dai "),
            (re.compile(r"\bvu khi\b"), " vukhi "), (re.compile(r"\bti le\b"), " ty le "))


def _split(text: str) -> list[str]:
    return re.findall(r"[^\W_]+", unicodedata.normalize("NFC", str(text or "").lower()))


@lru_cache(maxsize=4096)
def _forms(text: str) -> tuple[frozenset, frozenset]:
    """The words of a text without accents, and as they are written."""
    written = _split(text)
    return frozenset(w for w in map(normalize_vi, written) if len(w) > 1 and w not in _STOP), frozenset(written)


def _asked(question: str) -> dict[str, str]:
    """``{word: how it was written}`` of the question in the words of the site, without the ones that only ask "how much".

    "Lừa" and "lửa" are the same word without accents, so what the customer wrote is kept beside it.
    """
    written = {normalize_vi(word): word for word in _split(question)}
    plain = re.sub(r"\bbao nhieu\b", " ", _PRICE_ASKED.sub(" ", normalize_vi(question)))
    for phrase, means in _PHRASES:
        plain = phrase.sub(means, plain)
    words = " ".join(_SHORTHAND.get(word, word) for word in plain.split())
    return {w: written.get(w, w) for w in re.findall(r"[a-z0-9]+", words) if len(w) > 1 and w not in _STOP}


def _idf(facts: list[dict]) -> dict[str, float]:
    import math
    df: dict[str, int] = {}
    for fact in facts:
        for w in _forms(" ".join((fact["title"], fact["keywords"], fact["text"], fact.get("topic", ""))))[0]:
            df[w] = df.get(w, 0) + 1
    n = len(facts) or 1
    return {w: math.log((n + 1) / (c + 1)) + 0.5 for w, c in df.items()}


_PET = {"lumi", "thu", "cung"}
# Names of what the shop is about. A long question that holds one is matched by the name, not by its filler words.
_NAMES = frozenset("locket gold tiktok facebook instagram youtube netflix spotify canva capcut premium vietqr shadowban hashtag "
                   "uid bio follow view like voucher vip hot ctv affiliate".split())
_ASKING = re.compile(r"\?|\b(?:khong|ko|gi|nao|sao|bao|muon|can|dau|cach|giup|mua|dat|gia|ban|hoi|duoc|chua|bi|loi|dung)\b")
MIN_COVERAGE = 0.6
RARE_IDF = 3.0


def retrieve(question: str, *, limit: int = MAX_FACTS, facts: list[dict] | None = None) -> list[dict]:
    """The facts that best match the question; empty when nothing matches well enough.

    A word that appears in many facts counts little, and words the site never mentions count against
    the match, so everyday chat ("gợi ý việc làm cuối tuần") does not get answered with an unrelated page.
    """
    pool = facts if facts is not None else all_facts()
    asked = _asked(question)
    if pool and asks_overview(question):
        whole = [fact for fact in pool if fact["group"] == OVERVIEW]
        if whole:  # "Shop có dịch vụ nào cho TikTok" is about TikTok, "shop bán gì" about everything.
            about = {word: written for word, written in asked.items() if word not in OVERVIEW_WORDS.split()}
            offers = [fact for fact in pool if fact["group"] in ("Dịch vụ", "Bảng giá", "Công cụ")]
            return _ranked(about, offers, limit, True, min_score=0.0) or whole
    if asked and asked.keys() <= _PET and not re.search(r"\bla (?:gi|ai|con gi)\b|gioi thieu", normalize_vi(question)):
        return []  # Its name alone is a call, not a question.
    found = _ranked(asked, pool, limit, asks_price(question))
    names = _NAMES & asked.keys()
    if not found and names and _ASKING.search(normalize_vi(question) + ("?" if "?" in str(question) else "")):
        found = _ranked(asked, pool, limit, asks_price(question), must=names)
    if not found and "dthub" in asked:  # "Kể mình nghe về DTHub", or DTHub with something it does not sell
        return [fact for fact in pool if fact["group"] == OVERVIEW]
    return found


def _ranked(asked: dict[str, str], pool: list[dict], limit: int, priced: bool, min_score: float = MIN_SCORE,
            must: frozenset | set = frozenset()) -> list[dict]:
    """``must``: only these words have to be in the fact; the others may add to its score."""
    if not asked or not pool:
        return []
    idf = _idf(pool)
    unknown = max(idf.values(), default=1.0)
    weight = {w: idf.get(w, unknown) for w in asked if w in idf or not w.isdigit()}  # "1000" says how many, not what.
    total = sum(value for w, value in weight.items() if not must or w in must)
    scored = []
    for fact in pool:
        if fact["group"] == OVERVIEW:
            continue
        curated = _forms(fact["keywords"])[0], _forms(fact.get("topic", ""))[0]
        named, body = _forms(fact["title"]), _forms(fact["text"])
        score = covered = 0.0
        matched, sure, named_only = 0, False, not asked.keys() <= _PET
        for word, value in weight.items():
            written = asked[word]
            exact = written == word or written in named[1] or written in body[1]
            factor = (3.5 if word in curated[1] else 3.0 if word in named[0] and exact else 2.5 if word in curated[0]
                      else 1.0 if word in body[0] and exact and fact["group"] != "LUMI" else 0.0)
            if factor:
                matched += 1
                named_only = named_only and word in _PET  # "LUMI ơi…" calls it; the other words say what about.
                covered += value if not must or word in must else 0
                score += value * factor
                sure = sure or value >= RARE_IDF and (word in curated[0] or word in curated[1] or written in named[1] or written in body[1])
        if matched and not named_only and covered / total >= MIN_COVERAGE and score >= min_score and (matched >= 2 or sure or not min_score):
            # Asked for a price: a fact that holds one comes first, the price list before the page about it.
            if priced and "Giá:" in fact["text"]:
                score *= 1.8 if fact["group"] == "Bảng giá" else 1.5
            scored.append((score, fact))
    scored.sort(key=lambda pair: -pair[0])
    seen, unique = set(), []
    for pair in scored:
        key = pair[1]["title"]
        if key not in seen:
            seen.add(key)
            unique.append(pair)
    if not unique:
        return []
    top = unique[0][0]
    return [fact for score, fact in unique[:limit] if score >= top * 0.5]


def link_of(fact: dict) -> str:
    url = fact.get("url") or ""
    return url if url.startswith("http") else (_site_base() + url if url else "")


def facts_reply(found: list[dict]) -> str:
    """Plain, deterministic answer used when no model is configured or the model's answer is rejected."""
    best = found[0]
    text = best["text"]
    if len(text) > 420:
        text = text[:420].rsplit(" ", 1)[0] + "…"
    lines = [f"<b>{html.escape(best['title'])}</b>", html.escape(text)]
    link = link_of(best)
    if link:
        lines.append("Xem thêm: " + html.escape(link))
    others = [f["title"] for f in found[1:3]]
    if others:
        lines.append("Có thể bạn cũng muốn xem: " + "; ".join(html.escape(t) for t in others))
    return "\n".join(lines)


def numbers(text: str) -> set[str]:
    return {re.sub(r"[.,\s]", "", n) for n in re.findall(r"\d[\d.,]*\d|\d", str(text or ""))}


def grounded(answer: str, found: list[dict], question: str) -> bool:
    """Reject an answer that brings numbers or links the facts and the question do not contain."""
    if not answer or _SENSITIVE.search(normalize_vi(answer)):
        return False
    allowed_numbers = numbers(" ".join(f["text"] + " " + f["title"] for f in found) + " " + question)
    if any(n not in allowed_numbers for n in numbers(answer) if len(n) > 1):
        return False
    allowed_links = {f.get("url") for f in found} | {link_of(f) for f in found}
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
            block = "\n".join(f"- {f['title']}: {f['text'][:600]} ({link_of(f)})" for f in found)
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
