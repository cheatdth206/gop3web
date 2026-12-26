"""What LUMI knows about the shop: the site's own facts, picked for each message.

The facts come from ``services.web_knowledge``, the source both bots answer from. A price, link, phone number or
name that is not in them never reaches the customer: such an answer is dropped and the facts are told instead.
"""
from __future__ import annotations

import logging
import re

from services import web_knowledge
from services.lumi.lines import ORDER_WORDS, Line, plain

logger = logging.getLogger("dth.lumi.shop")

MAX_TEXT = 720  # with the greeting and the link still inside the 1,000 characters a stored reply may have
# About LUMI and its owner. The pet answers these from its own state, not from a page of the site.
OWN = re.compile(ORDER_WORDS + r"|\bdiem cua (?:minh|toi|to|em|anh|chi)\b|\b(?:minh|toi|em|to|anh|chi) (?:dang |con )?co (?:bao nhieu|may) diem\b"
                 r"|\b(?:con|duoc|dang co) (?:bao nhieu|may) diem\b")
SHOPPING = re.compile(r"\bgia (?:bao|ca|sao|the|re)\b|\bbao nhieu tien\b|\bmua\b|\bdat (?:don|hang|mua)\b|\bco ban\b|\bban (?:gi|nhung)\b"
                      r"|\bdthub\b|\bshop\b|\bdich vu\b|\bbao hanh\b|\bthanh toan\b|\bhoan tien\b|\bchuyen khoan\b")
FOLLOW_UP = re.compile(r"\b(?:gia|bao nhieu|bao lau|mua|dat|o dau|the con|con|link|cach|sao|nua|loai nao|goi nao|re nhat|do|no|vay)\b")
MONEY = re.compile(r"(\d[\d.,]*)\s*(?:đ\b|đồng|vnd|vnđ|k\b|ngàn|nghìn|triệu|tr\b|%)", re.I)
CONTACT = re.compile(r"https?://\S+|\b[\w-]+\.(?:com|vn|net|app|me|shop|io)\b\S*|(?<!\w)@\w{4,}|\+?\d(?:[\s.\-]?\d){8,}", re.I)


def about(text: str, earlier: list[str]) -> list[dict]:
    """Facts for this message. A short "giá bao nhiêu?" is read together with what was said just before."""
    if OWN.search(plain(text)):
        return []
    try:
        found = web_knowledge.retrieve(text)
        words = plain(text).split()
        if not found and earlier and len(words) <= 7 and FOLLOW_UP.search(" ".join(words)):
            found = web_knowledge.retrieve(f"{earlier[-1]} {text}")
        if not found and SHOPPING.search(plain(text)):
            whole = web_knowledge.overview()
            found = [whole] if whole else []
        return found
    except Exception as exc:  # The shop page has a bad day; LUMI still talks.
        logger.warning("LUMI shop facts unavailable (%s)", type(exc).__name__)
        return []


def _overview() -> dict | None:
    try:
        return web_knowledge.overview()
    except Exception:
        return None


def briefing(found: list[dict]) -> str:
    """The part of the prompt that holds the shop. The overview is always there, so LUMI knows where it lives."""
    whole = _overview()
    facts = [*found, *([whole] if whole and whole not in found else [])]
    return "\n".join(f"- {fact['title']}: {fact['text'][:600]}" for fact in facts)


def link(found: list[dict]) -> str:
    return web_knowledge.link_of(found[0]) if found else ""


def with_link(text: str, found: list[dict]) -> str:
    """The page of the best fact on its own last line. Written here, never by the model."""
    url = link(found)
    return f"{text}\n{url}" if url and url not in text else text


def _squeeze(text: str) -> str:
    return re.sub(r"[.,\s]", "", text.lower())


PROMISE = re.compile(r"(?:giảm|bớt|sale|tặng|hoàn|chiết khấu)[^.!?\d]{0,16}\d|ưu đãi|khuyến mãi|tỷ lệ|tỉ lệ|\bvip\b", re.I)


def honest(reply: str, found: list[dict], staff: str = "", said: str = "") -> bool:
    """False when the reply holds a price, discount, link, phone number or account that the shop did not give.

    ``staff`` is what /admin wrote into the persona. ``said`` is what the customer wrote: LUMI may repeat its numbers
    in small talk, but "giảm 70% đúng không?" must not become a promise once the talk is about the shop.
    """
    whole = _overview()
    known = " ".join([staff, "" if found else said, *(f"{fact['title']} {fact['text']}" for fact in [*found, *([whole] if whole else [])])])
    numbers = web_knowledge.numbers(known)
    for amount in MONEY.finditer(reply):
        value = re.sub(r"[.,]", "", amount.group(1))
        unit = amount.group(0)[len(amount.group(1)):].strip().lower()
        if unit == "%" and not PROMISE.search(reply):
            continue  # "Yêu cậu 1000%" and "mình no 70%" promise nothing.
        same = {value, f"{value}000"} if unit in ("k", "ngàn", "nghìn") else {value, f"{value}000000"} if unit in ("tr", "triệu") else {value}
        if not same & numbers:
            return False
    squeezed = _squeeze(known) + " ".join(link([fact]).lower() for fact in found)
    return all(_squeeze(contact.group(0)) in squeezed or contact.group(0).lower().rstrip(".,)") in squeezed
               for contact in CONTACT.finditer(reply))


def tell(found: list[dict], state: dict, text: str) -> Line:
    """The fact in LUMI's own voice, used without the AI. Always free."""
    fact = found[0]
    body = fact["text"]
    if len(body) > MAX_TEXT:
        cut = body[:MAX_TEXT]
        body = cut[:max(cut.rfind(". ") + 1, cut.rfind("; "), 200)].rstrip(" ;") + ("" if cut.rfind(". ") > 200 else "…")
    name = state["nickname"]
    asked_other = fact["group"] == web_knowledge.OVERVIEW and not web_knowledge.asks_overview(text) and "dthub" not in plain(text)
    if state["mood"] == "asleep":
        opening = f"Zzz… mình nói mớ cho {name} nghe nè…"
    elif asked_other:
        opening = f"Món đó mình chưa thấy trên web {name} ơi. Đây là những gì shop đang có:"
    else:
        opening = f"Cái này mình biết nè {name}!"
    return Line(with_link(f"{opening} {body}", found), "sleepy" if state["mood"] == "asleep" else "proud")
