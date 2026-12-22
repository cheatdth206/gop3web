"""Feature 72: AI Sales Caption Generator (/viet-caption-ai & POST /api/ai/caption).

- Generates 3 distinctly different Vietnamese sales captions (distinct hooks & CTAs) + 1 separate hashtag set
- Enforces clean plain text (zero leftover Markdown), emoji on/off, and short <= 100 chars limit
- Validates description >= 10 chars
- Daily quota: 10/day for free users, unlimited for VIP users (read from models.get_vip_discount)
- SHA-256 input-hash cache + server-side API keys (gemini-2.0-flash / gpt-4o-mini)
"""

from __future__ import annotations

import datetime
import json
import re
import threading
from typing import Any, Callable

from services.ai_common import (
    InMemoryHashCache,
    call_llm_structured_json,
    compute_input_hash,
    get_ai_provider_config,
)
from services.search_index import normalize_vi

FREE_DAILY_LIMIT = 10
MIN_DESCRIPTION_CHARS = 10
MAX_DESCRIPTION_CHARS = 1000
SHORT_MAX_CHARS = 100

CAPTION_CACHE = InMemoryHashCache(ttl_seconds=600.0, max_entries=256)

PLATFORM_LABELS: dict[str, str] = {
    "tiktok": "TikTok",
    "shopee": "Shopee",
    "facebook": "Facebook",
    "instagram": "Instagram",
}

PLATFORM_ALIASES: dict[str, str] = {
    "tiktok": "tiktok",
    "shopee": "shopee",
    "facebook": "facebook",
    "fb": "facebook",
    "instagram": "instagram",
    "ig": "instagram",
}

TONE_LABELS: dict[str, str] = {
    "funny": "Vui tếu",
    "professional": "Chuyên nghiệp",
    "hype": "Cháy / Năng lượng",
    "gentle": "Nhẹ nhàng",
}

TONE_ALIASES: dict[str, str] = {
    "funny": "funny",
    "vui teu": "funny",
    "vui": "funny",
    "professional": "professional",
    "chuyen nghiep": "professional",
    "hype": "hype",
    "chay": "hype",
    "gentle": "gentle",
    "nhe nhang": "gentle",
}

LENGTH_LABELS: dict[str, str] = {
    "short": "Ngắn (≤ 100 ký tự)",
    "medium": "Vừa (140–240 ký tự)",
    "long": "Dài (kể chuyện chi tiết)",
}

LENGTH_ALIASES: dict[str, str] = {
    "short": "short",
    "ngan": "short",
    "medium": "medium",
    "vua": "medium",
    "long": "long",
    "dai": "long",
}

_GEMINI_CAPTION_SCHEMA: dict[str, Any] = {
    "type": "OBJECT",
    "properties": {
        "captions": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "angle": {"type": "STRING"},
                    "text": {"type": "STRING"},
                },
                "required": ["angle", "text"],
            },
        },
        "hashtags": {"type": "STRING"},
    },
    "required": ["captions", "hashtags"],
}

_MD_LINK_RE = re.compile(r"\[([^\]]+)\]\([^)]+\)")
_MD_BOLD_RE = re.compile(r"\*\*([^*]+)\*\*|__([^_]+)__")
_MD_ITALIC_RE = re.compile(r"(?<!\w)\*([^*\n]+)\*(?!\w)|(?<!\w)_([^_\n]+)_(?!\w)")
_MD_CODE_RE = re.compile(r"`([^`]+)`")
_MD_HEADING_RE = re.compile(r"(?m)^\s{0,3}#{1,6}\s+")
_MD_BULLET_RE = re.compile(r"(?m)^\s*(?:[-*•]|\d+[.)])\s+")
_EMOJI_RE = re.compile(
    "["
    "\U0001F300-\U0001FAFF"
    "\U00002600-\U000027BF"
    "\U0000FE0F"
    "]+",
    flags=re.UNICODE,
)


class DailyQuotaTracker:
    """Thread-safe per-user/IP calendar-day (UTC+7) quota tracker."""

    def __init__(self, *, free_limit: int = FREE_DAILY_LIMIT):
        self.free_limit = max(1, int(free_limit))
        self._lock = threading.Lock()
        self._counts: dict[str, int] = {}

    @staticmethod
    def _today_vn(now_dt: datetime.datetime | None = None) -> str:
        tz = datetime.timezone(datetime.timedelta(hours=7))
        dt = now_dt.astimezone(tz) if now_dt else datetime.datetime.now(tz)
        return dt.strftime("%Y-%m-%d")

    def get_usage(self, user_key: str, *, now_dt: datetime.datetime | None = None) -> int:
        day = self._today_vn(now_dt)
        k = f"{day}:{user_key}"
        with self._lock:
            return int(self._counts.get(k, 0))

    def consume(
        self,
        user_key: str,
        *,
        is_vip: bool = False,
        now_dt: datetime.datetime | None = None,
    ) -> tuple[bool, int, int | None]:
        """Return (allowed, used_today, remaining_or_none_if_unlimited)."""
        if is_vip:
            return True, self.get_usage(user_key, now_dt=now_dt), None

        day = self._today_vn(now_dt)
        k = f"{day}:{user_key}"
        with self._lock:
            # Prune previous days occasionally
            if len(self._counts) > 4096:
                prefix = f"{day}:"
                for old_k in [ek for ek in self._counts if not ek.startswith(prefix)]:
                    self._counts.pop(old_k, None)

            used = int(self._counts.get(k, 0))
            if used >= self.free_limit:
                return False, used, 0
            used += 1
            self._counts[k] = used
            return True, used, max(0, self.free_limit - used)

    def reset(self) -> None:
        with self._lock:
            self._counts.clear()


CAPTION_DAILY_QUOTA = DailyQuotaTracker(free_limit=FREE_DAILY_LIMIT)


def resolve_user_vip_status(user: Any) -> dict[str, Any]:
    """Read live VIP status from authenticated user via existing models.get_vip_discount."""
    if not user:
        return {"is_vip": False, "tier_name": "Miễn phí", "discount_pct": 0}

    # Check partner/VIP flags directly if present on user object
    if bool(getattr(user, "is_partner", False)) or float(getattr(user, "partner_discount_pct", 0) or 0) > 0:
        return {"is_vip": True, "tier_name": "VIP Đại lý", "discount_pct": int(float(getattr(user, "partner_discount_pct", 0) or 0))}

    phone = str(getattr(user, "phone", "") or "").strip()
    if not phone:
        return {"is_vip": False, "tier_name": "Thành viên", "discount_pct": 0}

    try:
        import models

        if hasattr(models, "get_vip_discount"):
            info = models.get_vip_discount(phone=phone) or {}
            pct = int(info.get("discount_pct") or info.get("current_discount_pct") or 0)
            tier_name = str(info.get("current_tier_name") or info.get("tier_label") or "Thành viên").strip()
            return {"is_vip": pct > 0, "tier_name": tier_name, "discount_pct": pct}
    except Exception:
        pass
    return {"is_vip": False, "tier_name": "Thành viên", "discount_pct": 0}


def strip_markdown_artifacts(text: str, *, allow_emoji: bool = True) -> str:
    """Remove all markdown formatting tokens so copied output is clean plain text."""
    s = str(text or "").replace("```", "").strip()
    s = _MD_LINK_RE.sub(r"\1", s)
    s = _MD_BOLD_RE.sub(lambda m: m.group(1) or m.group(2) or "", s)
    s = _MD_ITALIC_RE.sub(lambda m: m.group(1) or m.group(2) or "", s)
    s = _MD_CODE_RE.sub(r"\1", s)
    s = _MD_HEADING_RE.sub("", s)
    s = _MD_BULLET_RE.sub("", s)
    s = s.replace("**", "").replace("__", "").replace("##", "").replace("`", "")
    if not allow_emoji:
        s = _EMOJI_RE.sub("", s)
    lines = [re.sub(r"[ \t]{2,}", " ", ln).strip() for ln in s.splitlines()]
    cleaned = "\n".join(ln for ln in lines if ln).strip()
    return cleaned


def _enforce_short_limit(text: str, max_chars: int = SHORT_MAX_CHARS) -> str:
    flat = re.sub(r"\s+", " ", text).strip()
    if len(flat) <= max_chars:
        return flat
    cut = flat[: max_chars - 1].rsplit(" ", 1)[0].rstrip(",;:-")
    if not cut:
        cut = flat[: max_chars - 1]
    return cut + ("." if not cut.endswith((".", "!", "?")) else "")


def _normalize_hashtags(raw: str, description: str, platform: str) -> str:
    tokens = re.findall(r"#[A-Za-z0-9_À-ỹà-ỹ]+", str(raw or ""))
    clean_tags: list[str] = []
    seen: set[str] = set()
    for t in tokens:
        folded = "#" + re.sub(r"[^a-z0-9]", "", normalize_vi(t[1:]))
        if len(folded) >= 3 and folded not in seen:
            seen.add(folded)
            clean_tags.append(folded)

    if len(clean_tags) < 4:
        defaults = {
            "tiktok": ["#tiktokshop", "#xuhuong", "#reviewthat", "#chotdon", "#dthub"],
            "shopee": ["#shopeevn", "#sanvoucher", "#hangchinhhang", "#dealhot", "#dthub"],
            "facebook": ["#banhangonline", "#uudai", "#sanphamtot", "#inboxngay", "#dthub"],
            "instagram": ["#instashopvn", "#musthave", "#shoppingvn", "#newarrival", "#dthub"],
        }
        words = [w for w in re.findall(r"[a-z0-9]{3,}", normalize_vi(description)) if w not in ("cho", "voi", "cua", "nhung", "duoc", "khong", "ban", "san", "pham")][:3]
        for w in words:
            tag = f"#{w}"
            if tag not in seen:
                seen.add(tag)
                clean_tags.append(tag)
        for tag in defaults.get(platform, defaults["tiktok"]):
            if tag not in seen:
                seen.add(tag)
                clean_tags.append(tag)

    return " ".join(clean_tags[:7])


def normalize_caption_inputs(raw: dict[str, Any]) -> tuple[dict[str, Any] | None, str | None]:
    """Validate and normalize caption tool inputs (blocks empty or < 10 char description)."""
    desc = re.sub(r"\s+", " ", str(raw.get("description") or "").strip())
    if len(desc) < MIN_DESCRIPTION_CHARS:
        return None, f"Vui lòng nhập mô tả sản phẩm/dịch vụ ít nhất {MIN_DESCRIPTION_CHARS} ký tự."
    if len(desc) > MAX_DESCRIPTION_CHARS:
        return None, f"Mô tả quá dài (tối đa {MAX_DESCRIPTION_CHARS} ký tự)."

    plat_raw = normalize_vi(str(raw.get("platform") or "tiktok")).strip()
    platform = PLATFORM_ALIASES.get(plat_raw)
    if not platform:
        return None, "Nền tảng chưa hỗ trợ. Vui lòng chọn TikTok, Shopee, Facebook hoặc Instagram."

    tone_raw = normalize_vi(str(raw.get("tone") or "friendly")).strip()
    tone = TONE_ALIASES.get(tone_raw, "professional")

    len_raw = normalize_vi(str(raw.get("length") or "medium")).strip()
    length = LENGTH_ALIASES.get(len_raw, "medium")

    raw_emoji = raw.get("use_emoji")
    if isinstance(raw_emoji, bool):
        use_emoji = raw_emoji
    elif isinstance(raw_emoji, str):
        use_emoji = raw_emoji.strip().lower() in ("1", "true", "yes", "on")
    else:
        use_emoji = True

    try:
        regen = max(0, min(50, int(raw.get("regenerate") or 0)))
    except (TypeError, ValueError):
        regen = 0

    return {
        "description": desc,
        "platform": platform,
        "tone": tone,
        "use_emoji": use_emoji,
        "length": length,
        "regenerate": regen,
    }, None


def _short_product_snippet(description: str, max_len: int = 44) -> str:
    clean = description.strip().rstrip(".!?")
    if len(clean) <= max_len:
        return clean
    return clean[:max_len].rsplit(" ", 1)[0].rstrip(",;:-")


def _fallback_three_captions(params: dict[str, Any]) -> dict[str, Any]:
    """Generate 3 distinctly different Vietnamese captions (distinct hooks + CTAs) with zero markdown."""
    desc = params["description"]
    short_prod = _short_product_snippet(desc, 36 if params["length"] == "short" else 68)
    plat = params["platform"]
    tone = params["tone"]
    em = params["use_emoji"]
    length = params["length"]
    regen = params["regenerate"] % 2

    e1, e2, e3 = ("🔥 ", "✨ ", "⚡ ") if em else ("", "", "")
    cta_map = {
        "tiktok": (
            "Bấm giỏ hàng góc trái chốt ngay kẻo lỡ!",
            "Lưu video lại hoặc bình luận để mình gửi chi tiết nhé!",
            "Nhắn tin ngay hôm nay để nhận tư vấn chọn đúng mẫu!",
        ),
        "shopee": (
            "Thêm vào giỏ Shopee ngay kẻo hết suất ưu đãi!",
            "Bấm Mua Ngay để áp mã freeship và giao nhanh tận tay!",
            "Chat với shop ngay nếu bạn cần tư vấn chọn phân loại chuẩn!",
        ),
        "facebook": (
            "Bình luận Quan Tâm bên dưới để mình báo giá nhanh nhé!",
            "Nhắn tin trực tiếp cho fanpage để được tư vấn 1-1 ngay!",
            "Chia sẻ hoặc lưu bài viết này lại và inbox đặt hàng liền tay!",
        ),
        "instagram": (
            "Nhấn link trên bio để đặt hàng chỉ trong 30 giây!",
            "DM ngay cho mình để xem thêm ảnh thật và tư vấn nhanh!",
            "Lưu bài viết này lại và tag bạn thân cùng sắm ngay hôm nay!",
        ),
    }
    cta1, cta2, cta3 = cta_map[plat]

    tone_hooks = {
        "funny": (
            f"{e1}Ví tiền đang yên ổn bỗng rung lắc vì {short_prod}" if regen == 0 else f"{e1}Đừng xem tiếp nếu bạn chưa sẵn sàng mê {short_prod}",
            f"{e2}Thú thật là thử {short_prod} xong chỉ muốn khen không ngớt",
            f"{e3}Bí kíp vừa gọn vừa đỉnh dành cho hội thích {short_prod}",
        ),
        "professional": (
            f"{e1}Giải pháp tối ưu cho nhu cầu {short_prod} chuẩn chất lượng" if regen == 0 else f"{e1}Nâng tầm trải nghiệm với {short_prod} rõ ràng từng tiêu chí",
            f"{e2}Vì sao nhiều khách hàng ưu tiên chọn {short_prod} ngay từ lần đầu?",
            f"{e3}3 điểm sáng khiến {short_prod} luôn nổi bật trong phân khúc",
        ),
        "hype": (
            f"{e1}Chốt kèo cực cháy hôm nay cùng {short_prod}!" if regen == 0 else f"{e1}Lên đơn thần tốc cho siêu phẩm {short_prod} đang gây sốt!",
            f"{e2}Ai đang săn {short_prod} thì dừng lại 5 giây xem ngay!",
            f"{e3}Đỉnh cao hiệu quả cho team cần {short_prod} siêu nhanh gọn!",
        ),
        "gentle": (
            f"{e1}Một lựa chọn tinh tế dành riêng cho bạn: {short_prod}" if regen == 0 else f"{e1}Dành chút thời gian khám phá {short_prod} thật nhẹ nhàng nhé",
            f"{e2}Điều khiến nhiều người gắn bó với {short_prod} chính là sự chỉn chu",
            f"{e3}Gợi ý nhỏ giúp mỗi ngày của bạn dễ chịu hơn nhờ {short_prod}",
        ),
    }
    h1, h2, h3 = tone_hooks[tone]

    if length == "short":
        raw_caps = [
            {"angle": "Hook trực diện", "text": _enforce_short_limit(f"{h1}. {cta1}")},
            {"angle": "Trải nghiệm thật", "text": _enforce_short_limit(f"{h2}. {cta2}")},
            {"angle": "Lợi ích & hành động", "text": _enforce_short_limit(f"{h3}. {cta3}")},
        ]
    elif length == "long":
        raw_caps = [
            {
                "angle": "Hook trực diện — Giải quyết nỗi đau",
                "text": (
                    f"{h1}.\n"
                    f"Nếu bạn đang tìm kiếm {desc} nhưng ngại mất thời gian chọn nhầm loại kém chất lượng, đây chính là lựa chọn đáng cân nhắc.\n"
                    f"Thông tin minh bạch, dễ sử dụng và hỗ trợ tận tình từ lúc tư vấn đến sau khi nhận hàng.\n"
                    f"{cta1}"
                ),
            },
            {
                "angle": "Kể chuyện — Trải nghiệm thực tế",
                "text": (
                    f"{h2}.\n"
                    f"Ban đầu nhiều khách cũng phân vân trước khi thử {desc}, nhưng điểm ghi điểm lớn nhất là chất lượng đúng như mô tả và cực kỳ tiện lợi.\n"
                    f"Dùng một lần là thấy rõ sự khác biệt về độ chỉn chu và giá trị nhận lại so với mức giá.\n"
                    f"{cta2}"
                ),
            },
            {
                "angle": "Điểm mạnh nổi bật — Kêu gọi chốt đơn",
                "text": (
                    f"{h3}.\n"
                    f"Điểm cộng rõ rệt khi chọn {desc}: thiết kế tối ưu cho nhu cầu thực tế, thao tác đặt đơn nhanh gọn và luôn có đội ngũ đồng hành khi bạn cần.\n"
                    f"Đừng chờ tới lúc hết suất đẹp mới tìm lại bài viết này nhé.\n"
                    f"{cta3}"
                ),
            },
        ]
    else:
        raw_caps = [
            {
                "angle": "Hook trực diện",
                "text": f"{h1}.\nBạn đang cần {desc}? Tối ưu chất lượng, rõ ràng từng chi tiết để bạn yên tâm sử dụng ngay.\n{cta1}",
            },
            {
                "angle": "Trải nghiệm & đánh giá",
                "text": f"{h2}.\nĐiểm ăn tiền của {desc} nằm ở sự tiện lợi, dễ dùng và đúng chuẩn mong đợi của khách hàng.\n{cta2}",
            },
            {
                "angle": "Lợi ích & chốt nhanh",
                "text": f"{h3}.\nChọn {desc} ngay hôm nay để tiết kiệm thời gian mà vẫn đạt hiệu quả như ý muốn.\n{cta3}",
            },
        ]

    captions = [
        {
            "id": f"cap_{idx + 1}",
            "angle": item["angle"],
            "text": strip_markdown_artifacts(item["text"], allow_emoji=em),
        }
        for idx, item in enumerate(raw_caps)
    ]
    if length == "short":
        for cap in captions:
            cap["text"] = _enforce_short_limit(cap["text"], SHORT_MAX_CHARS)

    for cap in captions:
        cap["char_count"] = len(cap["text"])

    return {
        "captions": captions,
        "hashtags": _normalize_hashtags("", desc, plat),
    }


def _validate_llm_captions(parsed: dict[str, Any], params: dict[str, Any]) -> dict[str, Any] | None:
    raw_caps = parsed.get("captions") if isinstance(parsed, dict) else None
    if not isinstance(raw_caps, list) or len(raw_caps) < 3:
        return None

    em = params["use_emoji"]
    length = params["length"]
    cleaned_caps: list[dict[str, Any]] = []
    seen_openings: set[str] = set()

    for idx, item in enumerate(raw_caps[:3]):
        if not isinstance(item, dict):
            return None
        txt = strip_markdown_artifacts(str(item.get("text") or ""), allow_emoji=em)
        if not txt:
            return None
        if length == "short":
            txt = _enforce_short_limit(txt, SHORT_MAX_CHARS)
        opening_sig = normalize_vi(" ".join(txt.split()[:4]))
        if opening_sig in seen_openings:
            # Reject near-duplicate openings so fallback or distinct angles guarantee variety
            return None
        seen_openings.add(opening_sig)
        angle = strip_markdown_artifacts(str(item.get("angle") or f"Phương án {idx + 1}"), allow_emoji=False)
        cleaned_caps.append(
            {
                "id": f"cap_{idx + 1}",
                "angle": angle or f"Phương án {idx + 1}",
                "text": txt,
                "char_count": len(txt),
            }
        )

    hashtags = _normalize_hashtags(str(parsed.get("hashtags") or ""), params["description"], params["platform"])
    return {"captions": cleaned_caps, "hashtags": hashtags}


def generate_sales_captions(
    raw_inputs: dict[str, Any],
    *,
    user_key: str = "127.0.0.1",
    user: Any = None,
    vip_override: dict[str, Any] | None = None,
    http_post: Callable[[str, dict[str, str], dict[str, Any], float], dict[str, Any]] | None = None,
    quota_tracker: DailyQuotaTracker | None = None,
    cache: InMemoryHashCache | None = None,
) -> tuple[dict[str, Any], int]:
    """Validate input, enforce 10/day free vs unlimited VIP quota, cache by hash, and return 3 distinct captions."""
    params, err = normalize_caption_inputs(raw_inputs)
    if err or not params:
        return {"ok": False, "error": err or "Dữ liệu không hợp lệ."}, 400

    from services.moderation import enforce_moderation_if_enabled

    mod_ok, mod_err, mod_meta = enforce_moderation_if_enabled(
        params["description"], context="ai_caption_input", actor_key=user_key
    )
    if not mod_ok:
        return {"ok": False, "error": mod_err, "moderation": mod_meta}, 400

    vip_info = vip_override if isinstance(vip_override, dict) else resolve_user_vip_status(user)
    is_vip = bool(vip_info.get("is_vip"))

    tracker = quota_tracker or CAPTION_DAILY_QUOTA
    allowed, used_today, remaining = tracker.consume(user_key, is_vip=is_vip)
    if not allowed:
        return {
            "ok": False,
            "error": f"Bạn đã dùng hết {tracker.free_limit}/{tracker.free_limit} lượt tạo caption miễn phí hôm nay. Nâng hạng VIP để dùng không giới hạn nhé!",
            "quota": {
                "is_vip": False,
                "tier_name": vip_info.get("tier_name") or "Miễn phí",
                "limit_per_day": tracker.free_limit,
                "used_today": used_today,
                "remaining_today": 0,
            },
        }, 429

    provider_cfg = get_ai_provider_config()
    cache_store = cache or CAPTION_CACHE
    cache_key = compute_input_hash(
        "ai_caption_v1",
        {
            **params,
            "provider": provider_cfg["provider"],
            "model": provider_cfg["model"],
        },
    )
    cached_val = cache_store.get(cache_key)
    quota_obj = {
        "is_vip": is_vip,
        "tier_name": vip_info.get("tier_name") or ("VIP" if is_vip else "Miễn phí"),
        "limit_per_day": None if is_vip else tracker.free_limit,
        "used_today": used_today,
        "remaining_today": remaining,
    }
    if isinstance(cached_val, dict):
        return {**cached_val, "quota": quota_obj, "cached": True}, 200

    result_data: dict[str, Any] | None = None
    used_model = provider_cfg["model"]

    if provider_cfg["provider"] in ("gemini", "openai") and provider_cfg["api_key"]:
        length_rule = {
            "short": "Mỗi caption bắt buộc NGẮN gọn tối đa 100 ký tự (tính cả khoảng trắng).",
            "medium": "Mỗi caption dài vừa phải khoảng 140–240 ký tự.",
            "long": "Mỗi caption dài chi tiết 260–450 ký tự, chia 2–3 đoạn rõ ràng.",
        }[params["length"]]
        emoji_rule = "Dùng emoji tự nhiên vừa đủ (2–4 emoji/caption)." if params["use_emoji"] else "TUYỆT ĐỐI KHÔNG dùng bất kỳ emoji hay biểu tượng cảm xúc nào."

        system_prompt = (
            "Bạn là copywriter bán hàng chuyên nghiệp tiếng Việt.\n"
            "NHIỆM VỤ: Viết ĐÚNG 3 phương án caption bán hàng KHÁC NHAU RÕ RỆT về cách mở bài, góc tiếp cận và lời kêu gọi hành động (CTA), KHÔNG được viết na ná nhau.\n"
            "QUY TẮC BẮT BUỘC:\n"
            f"1. Nền tảng: {PLATFORM_LABELS[params['platform']]}. Giọng điệu: {TONE_LABELS[params['tone']]}.\n"
            f"2. {length_rule}\n"
            f"3. {emoji_rule}\n"
            "4. KHÔNG dùng ký tự Markdown (không **, không ##, không dấu gạch đầu dòng -, không ```).\n"
            "5. Tách riêng 1 dòng hashtag (5–7 hashtag liên quan) vào trường hashtags, KHÔNG nhét hashtag vào cuối caption.\n"
            "6. Trả về DUY NHẤT JSON: {\"captions\": [{\"angle\": string, \"text\": string} x3], \"hashtags\": string}."
        )
        user_msg = (
            f"Mô tả sản phẩm/dịch vụ: {params['description']}\n"
            f"Lần tạo số: {params['regenerate'] + 1} (hãy sáng tạo góc nhìn mới nếu > 1)."
        )
        try:
            parsed = call_llm_structured_json(
                provider=provider_cfg["provider"],
                api_key=provider_cfg["api_key"],
                model=provider_cfg["model"],
                system_prompt=system_prompt,
                messages=[{"role": "user", "content": user_msg}],
                json_schema=_GEMINI_CAPTION_SCHEMA,
                http_post=http_post,
            )
            result_data = _validate_llm_captions(parsed, params)
        except Exception:
            result_data = None
            used_model = "caption-template-fallback"

    if result_data is None:
        result_data = _fallback_three_captions(params)

    # Moderate every AI-generated caption before returning publicly
    for cap in result_data["captions"]:
        out_ok, out_err, out_meta = enforce_moderation_if_enabled(
            cap.get("text", ""), context="ai_caption_output", actor_key=user_key
        )
        if not out_ok:
            return {"ok": False, "error": out_err, "moderation": out_meta}, 400

    payload = {
        "ok": True,
        "captions": result_data["captions"],
        "hashtags": result_data["hashtags"],
        "inputs": {
            "platform": params["platform"],
            "platform_label": PLATFORM_LABELS[params["platform"]],
            "tone": params["tone"],
            "tone_label": TONE_LABELS[params["tone"]],
            "use_emoji": params["use_emoji"],
            "length": params["length"],
            "length_label": LENGTH_LABELS[params["length"]],
        },
        "model": used_model,
        "quota": quota_obj,
        "cached": False,
    }
    cache_store.set(cache_key, payload)
    return payload, 200
