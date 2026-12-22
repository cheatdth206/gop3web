"""Feature 74: AI Channel Naming + Bio + Avatar Concept Generator (/dat-ten-kenh-ai & POST /api/ai/channel-naming).

- Outputs strictly:
  * 10 unique channel handles (<= 20 chars, no spaces/diacritics, easy to type, optional username availability check else "Cần kiểm tra")
  * 5 concise Vietnamese bios (<= 80 chars, each with clear CTA)
  * 3 text-based avatar concepts
- Accepts `exclude_names` so "Tạo lại 10 cái khác" never repeats previously shown names
- Server-side API keys, per-IP/user rate limit, SHA-256 input-hash cache
"""

from __future__ import annotations

import json
import os
import re
import urllib.request
from typing import Any, Callable

from services.ai_caption import strip_markdown_artifacts
from services.ai_common import (
    InMemoryHashCache,
    InMemoryRateLimiter,
    call_llm_structured_json,
    compute_input_hash,
    get_ai_provider_config,
)
from services.search_index import normalize_vi

MAX_NAME_CHARS = 20
MAX_BIO_CHARS = 80
TARGET_NAME_COUNT = 10
TARGET_BIO_COUNT = 5
TARGET_AVATAR_COUNT = 3
MAX_EXCLUDE_NAMES = 120

NAMING_RATE_LIMITER = InMemoryRateLimiter(max_requests=12, window_seconds=60.0)
NAMING_CACHE = InMemoryHashCache(ttl_seconds=600.0, max_entries=256)

STYLE_LABELS: dict[str, str] = {
    "catchy": "Bắt tai / Gen Z",
    "minimal": "Tối giản / Sang trọng",
    "funny": "Hài hước / Đời thường",
    "pro": "Chuyên gia / Uy tín",
}

GENDER_LABELS: dict[str, str] = {
    "all": "Mọi giới tính",
    "female": "Khán giả nữ",
    "male": "Khán giả nam",
}

AGE_LABELS: dict[str, str] = {
    "13-17": "13–17 tuổi (Học sinh)",
    "18-24": "18–24 tuổi (Sinh viên / Gen Z)",
    "25-34": "25–34 tuổi (Đi làm trẻ)",
    "35+": "35+ tuổi (Trưởng thành)",
}

_GEMINI_NAMING_SCHEMA: dict[str, Any] = {
    "type": "OBJECT",
    "properties": {
        "names": {"type": "ARRAY", "items": {"type": "STRING"}},
        "bios": {"type": "ARRAY", "items": {"type": "STRING"}},
        "avatar_concepts": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "title": {"type": "STRING"},
                    "description": {"type": "STRING"},
                },
                "required": ["title", "description"],
            },
        },
    },
    "required": ["names", "bios", "avatar_concepts"],
}

_STYLE_PREFIXES: dict[str, tuple[str, ...]] = {
    "catchy": ("hey", "go", "vibe", "chill", "hot", "top", "me", "zo", "nha", "team", "real", "genz", "plus", "max"),
    "minimal": ("by", "the", "my", "atelier", "studio", "pure", "minimal", "calm", "mono", "note", "casa", "lab", "co", "arc"),
    "funny": ("hoi", "tram", "tiem", "xom", "bua", "vui", "cười", "meo", "ga", "be", "ong", "ba", "cu", "lầy"),
    "pro": ("pro", "hub", "lab", "expert", "vn", "smart", "master", "guide", "daily", "focus", "prime", "core", "insight", "rank"),
}

_STYLE_SUFFIXES: dict[str, tuple[str, ...]] = {
    "catchy": ("vn", "hub", "tv", "go", "daily", "vibe", "now", "life", "zone", "club", "official", "24h", "play", "box", "wave", "pop", "ix", "on"),
    "minimal": ("co", "lab", "vn", "note", "room", "edit", "form", "line", "space", "craft", "way", "dot", "hq", "pure", "base", "arc"),
    "funny": ("ne", "nha", "oi", "day", "ne24", "vui", "chill", "nho", "xinh", "keo", "pro", "vn", "tv", "club", "team", "go"),
    "pro": ("vn", "pro", "hub", "lab", "hq", "guide", "tips", "daily", "focus", "plus", "core", "tech", "biz", "box", "io", "one"),
}


def sanitize_handle(raw: str, *, max_len: int = MAX_NAME_CHARS) -> str:
    """Convert any candidate channel name into a clean, easy-to-type handle (<= 20 chars, no spaces)."""
    folded = normalize_vi(str(raw or "")).lstrip("@").strip()
    # Replace whitespace/hyphens with dot or compact, keep only a-z 0-9 . _
    folded = re.sub(r"[\s\-]+", ".", folded)
    folded = re.sub(r"[^a-z0-9._]", "", folded)
    folded = re.sub(r"[._]{2,}", ".", folded).strip("._")
    if len(folded) > max_len:
        folded = folded[:max_len].strip("._")
    return folded


def _enforce_bio_limit(text: str, max_chars: int = MAX_BIO_CHARS) -> str:
    clean = strip_markdown_artifacts(text, allow_emoji=True)
    flat = re.sub(r"\s+", " ", clean).strip()
    if len(flat) <= max_chars:
        return flat
    cut = flat[: max_chars - 1].rsplit(" ", 1)[0].rstrip(",;:-")
    if not cut:
        cut = flat[: max_chars - 1]
    return cut + ("!" if not cut.endswith((".", "!", "?")) else "")


def normalize_naming_inputs(raw: dict[str, Any]) -> tuple[dict[str, Any] | None, str | None]:
    niche = re.sub(r"\s+", " ", str(raw.get("niche") or "").strip())
    if len(niche) < 2:
        return None, "Vui lòng nhập lĩnh vực / chủ đề kênh (tối thiểu 2 ký tự)."
    if len(niche) > 160:
        return None, "Lĩnh vực kênh tối đa 160 ký tự."

    style_raw = normalize_vi(str(raw.get("style") or "catchy")).strip()
    style = style_raw if style_raw in STYLE_LABELS else "catchy"

    req_kw_raw = str(raw.get("required_keyword") or "").strip()
    req_kw = sanitize_handle(req_kw_raw, max_len=14) if req_kw_raw else ""

    gender_raw = normalize_vi(str(raw.get("audience_gender") or "all")).strip()
    gender = gender_raw if gender_raw in GENDER_LABELS else "all"

    age_raw = str(raw.get("audience_age") or "18-24").strip()
    age = age_raw if age_raw in AGE_LABELS else "18-24"

    raw_excl = raw.get("exclude_names")
    exclude_set: list[str] = []
    seen_ex: set[str] = set()
    if isinstance(raw_excl, list):
        for item in raw_excl[-MAX_EXCLUDE_NAMES:]:
            h = sanitize_handle(str(item or ""))
            if h and h not in seen_ex:
                seen_ex.add(h)
                exclude_set.append(h)

    return {
        "niche": niche,
        "style": style,
        "required_keyword": req_kw,
        "required_keyword_raw": req_kw_raw[:20],
        "audience_gender": gender,
        "audience_age": age,
        "exclude_names": exclude_set,
    }, None


def _extract_niche_tokens(niche: str, req_kw: str) -> list[str]:
    stop = {"ve", "cho", "cua", "va", "tai", "kenh", "ban", "hang", "do", "cac", "nhung", "voi"}
    words = [w for w in re.findall(r"[a-z0-9]{2,}", normalize_vi(niche)) if w not in stop]
    if not words:
        words = ["kenh", "hub"]
    tokens: list[str] = []
    if req_kw:
        tokens.append(req_kw)
    for w in words[:4]:
        if w not in tokens:
            tokens.append(w)
    if len(words) >= 2:
        joined = (words[0] + words[1])[:12]
        if joined not in tokens:
            tokens.append(joined)
    return tokens


def _generate_unique_handle_candidates(params: dict[str, Any], exclude: set[str], count: int = TARGET_NAME_COUNT) -> list[str]:
    """Deterministic generator producing clean unique <= 20-char handles avoiding all excluded names."""
    style = params["style"]
    req_kw = params["required_keyword"]
    tokens = _extract_niche_tokens(params["niche"], req_kw)
    prefixes = [sanitize_handle(p, max_len=8) for p in _STYLE_PREFIXES.get(style, _STYLE_PREFIXES["catchy"])]
    suffixes = [sanitize_handle(s, max_len=8) for s in _STYLE_SUFFIXES.get(style, _STYLE_SUFFIXES["catchy"])]

    raw_pool: list[str] = []
    core_list = [req_kw] if req_kw else tokens[:3]
    secondary = [t for t in tokens if t != req_kw][:3] or ["vn", "hub", "tv"]

    # Round 1: core + suffix (no dot & with dot)
    for core in core_list:
        for suf in suffixes:
            raw_pool.append(f"{core}{suf}")
            raw_pool.append(f"{core}.{suf}")
    # Round 2: prefix + core
    for pre in prefixes:
        for core in core_list:
            raw_pool.append(f"{pre}{core}")
            raw_pool.append(f"{pre}.{core}")
    # Round 3: core + secondary + suffix
    for core in core_list:
        for sec in secondary:
            raw_pool.append(f"{core}{sec}")
            raw_pool.append(f"{core}_{sec}")
            for suf in suffixes[:6]:
                raw_pool.append(f"{core}{sec[:4]}{suf[:3]}")
    # Round 4: numeric memorable endings if user regenerated many times
    for num in ("24", "79", "88", "99", "01", "07", "26", "365", "101", "2026", "86", "68", "9x", "2k"):
        for core in core_list:
            raw_pool.append(f"{core}{num}")
            for suf in suffixes[:4]:
                raw_pool.append(f"{core}.{suf}{num}")

    picked: list[str] = []
    seen = set(exclude)
    for cand in raw_pool:
        h = sanitize_handle(cand, max_len=MAX_NAME_CHARS)
        if len(h) < 3:
            continue
        if req_kw and req_kw not in h:
            continue
        if h in seen:
            continue
        seen.add(h)
        picked.append(h)
        if len(picked) >= count:
            break

    # Safety numeric loop if exclude list is huge
    idx = 1
    base_seed = req_kw or (tokens[0] if tokens else "dthub")
    while len(picked) < count and idx < 9999:
        cand = sanitize_handle(f"{base_seed[:15]}{idx}", max_len=MAX_NAME_CHARS)
        idx += 1
        if len(cand) >= 3 and cand not in seen:
            seen.add(cand)
            picked.append(cand)

    return picked[:count]


def check_username_availability(
    handle: str,
    *,
    checker: Callable[[str], str] | None = None,
) -> dict[str, str]:
    """Check username availability if a checker/API is configured, otherwise mark 'Cần kiểm tra'."""
    if checker is not None:
        try:
            st = str(checker(handle) or "needs_check").strip().lower()
            if st == "available":
                return {"status": "available", "label": "Có thể dùng"}
            if st == "taken":
                return {"status": "taken", "label": "Đã có người dùng"}
        except Exception:
            pass
        return {"status": "needs_check", "label": "Cần kiểm tra"}

    api_tpl = str(os.environ.get("USERNAME_CHECK_API_URL") or "").strip()
    if api_tpl and "{username}" in api_tpl and api_tpl.startswith("https://"):
        try:
            url = api_tpl.replace("{username}", handle)
            req = urllib.request.Request(url, headers={"User-Agent": "DTHub-NamingTool/1.0"}, method="GET")
            with urllib.request.urlopen(req, timeout=2.5) as resp:
                data = json.loads(resp.read().decode("utf-8", errors="replace"))
                if isinstance(data, dict) and "available" in data:
                    if data["available"] is True:
                        return {"status": "available", "label": "Có thể dùng"}
                    if data["available"] is False:
                        return {"status": "taken", "label": "Đã có người dùng"}
        except Exception:
            pass

    return {"status": "needs_check", "label": "Cần kiểm tra"}


def _fallback_bios(params: dict[str, Any]) -> list[str]:
    niche_short = params["niche"][:26].strip().rstrip(".!?")
    raw_bios = [
        f"Chia sẻ {niche_short} thực chiến mỗi ngày. Bấm link bên dưới xem ngay!",
        f"Góc review {niche_short} có tâm, nói thật. Follow để không bỏ lỡ mẹo hay!",
        f"Tất tần tật về {niche_short} cho người mới. Inbox ngay để được tư vấn!",
        f"Cập nhật {niche_short} nhanh gọn, dễ áp dụng. Chốt deal tại link bio!",
        f"Kênh {niche_short} chuẩn gu mỗi ngày. Nhấn theo dõi & lưu bài ngay nhé!",
    ]
    return [_enforce_bio_limit(b, MAX_BIO_CHARS) for b in raw_bios[:TARGET_BIO_COUNT]]


def _fallback_avatar_concepts(params: dict[str, Any]) -> list[dict[str, str]]:
    niche = params["niche"]
    style_label = STYLE_LABELS[params["style"]]
    return [
        {
            "title": "Concept 1 — Biểu tượng chữ tối giản (Monogram)",
            "description": f"Nền màu tím than hoặc kem giấy nổi bật, đặt 1–2 chữ cái đầu của tên kênh in đậm phong cách {style_label.lower()} ở chính giữa, kèm 1 icon nhỏ đại diện cho {niche} dễ nhận diện kể cả khi thu nhỏ trên điện thoại.",
        },
        {
            "title": "Concept 2 — Chân dung thật + viền màu nhận diện",
            "description": f"Ảnh chân dung nửa người tươi sáng, cầm vật dụng đặc trưng của {niche}, nền làm mờ nhẹ và bao quanh bằng viền màu tương phản cao giúp tăng độ tin cậy với khán giả {AGE_LABELS[params['audience_age']]}.",
        },
        {
            "title": "Concept 3 — Nhân vật minh họa (Mascot / Chibi)",
            "description": f"Nhân vật minh họa nét vẽ gọn, biểu cảm gần gũi gắn với chủ đề {niche}, bảng màu tối đa 3 tông sắc nét để dễ đồng bộ banner, khung video và bộ nhận diện kênh.",
        },
    ]


def generate_channel_naming(
    raw_inputs: dict[str, Any],
    *,
    client_key: str = "127.0.0.1",
    http_post: Callable[[str, dict[str, str], dict[str, Any], float], dict[str, Any]] | None = None,
    availability_checker: Callable[[str], str] | None = None,
    rate_limiter: InMemoryRateLimiter | None = None,
    cache: InMemoryHashCache | None = None,
) -> tuple[dict[str, Any], int]:
    """Generate 10 unique handles (<=20 chars), 5 bios (<=80 chars w/ CTA), and 3 avatar concepts."""
    params, err = normalize_naming_inputs(raw_inputs)
    if err or not params:
        return {"ok": False, "error": err or "Dữ liệu không hợp lệ."}, 400

    from services.moderation import enforce_moderation_if_enabled

    mod_ok, mod_err, mod_meta = enforce_moderation_if_enabled(
        f"{params['niche']} {params['required_keyword_raw']}",
        context="ai_channel_naming_input",
        actor_key=client_key,
    )
    if not mod_ok:
        return {"ok": False, "error": mod_err, "moderation": mod_meta}, 400

    limiter = rate_limiter or NAMING_RATE_LIMITER
    limit_per_min = int(os.environ.get("AI_RATE_LIMIT_PER_MIN") or 12)
    allowed, retry_after = limiter.check_and_consume(client_key, limit=limit_per_min)
    if not allowed:
        return {
            "ok": False,
            "error": f"Bạn đang tạo tên kênh quá nhanh. Vui lòng thử lại sau {retry_after} giây.",
            "retry_after": retry_after,
        }, 429

    provider_cfg = get_ai_provider_config()
    cache_store = cache or NAMING_CACHE
    cache_key = compute_input_hash(
        "ai_naming_v1",
        {
            **params,
            "provider": provider_cfg["provider"],
            "model": provider_cfg["model"],
        },
    )
    cached_val = cache_store.get(cache_key)
    if isinstance(cached_val, dict):
        return {**cached_val, "cached": True}, 200

    exclude_set = set(params["exclude_names"])
    req_kw = params["required_keyword"]

    llm_names: list[str] = []
    llm_bios: list[str] = []
    llm_avatars: list[dict[str, str]] = []
    used_model = provider_cfg["model"]

    if provider_cfg["provider"] in ("gemini", "openai") and provider_cfg["api_key"]:
        kw_rule = (
            f"Mỗi tên kênh BẮT BUỘC chứa từ khóa không dấu '{req_kw}'."
            if req_kw
            else "Tên kênh gợi nhớ rõ lĩnh vực."
        )
        excl_text = (
            f"TUYỆT ĐỐI KHÔNG lặp lại bất kỳ tên nào trong danh sách đã tạo trước đó: {', '.join(params['exclude_names'][-40:])}."
            if params["exclude_names"]
            else "Không để 2 tên nào trùng nhau."
        )
        system_prompt = (
            "Bạn là chuyên gia xây dựng thương hiệu kênh TikTok/Instagram/YouTube tại Việt Nam.\n"
            "TRẢ VỀ DUY NHẤT JSON theo schema gồm:\n"
            "1. names: ĐÚNG 10 tên kênh (handle) ngắn <= 20 ký tự, chỉ dùng chữ thường a-z, số 0-9 và tối đa dấu chấm/gạch dưới, KHÔNG dấu cách, KHÔNG dấu tiếng Việt. "
            f"{kw_rule} {excl_text}\n"
            "2. bios: ĐÚNG 5 dòng tiểu sử (bio) tiếng Việt có dấu, MỖI dòng <= 80 ký tự và BẮT BUỘC có lời kêu gọi hành động (CTA).\n"
            "3. avatar_concepts: ĐÚNG 3 gợi ý ý tưởng ảnh đại diện bằng chữ (title + description ngắn gọn, rõ bố cục & màu sắc).\n"
            "KHÔNG dùng Markdown (**, ##, ```)."
        )
        user_msg = (
            f"Lĩnh vực: {params['niche']}\n"
            f"Phong cách: {STYLE_LABELS[params['style']]}\n"
            f"Từ khóa bắt buộc: {params['required_keyword_raw'] or 'Không có'}\n"
            f"Khán giả mục tiêu: {GENDER_LABELS[params['audience_gender']]}, {AGE_LABELS[params['audience_age']]}"
        )
        try:
            parsed = call_llm_structured_json(
                provider=provider_cfg["provider"],
                api_key=provider_cfg["api_key"],
                model=provider_cfg["model"],
                system_prompt=system_prompt,
                messages=[{"role": "user", "content": user_msg}],
                json_schema=_GEMINI_NAMING_SCHEMA,
                http_post=http_post,
            )
            if isinstance(parsed, dict):
                seen_local = set(exclude_set)
                for raw_n in parsed.get("names") or []:
                    h = sanitize_handle(str(raw_n), max_len=MAX_NAME_CHARS)
                    if len(h) < 3 or h in seen_local:
                        continue
                    if req_kw and req_kw not in h:
                        continue
                    seen_local.add(h)
                    llm_names.append(h)
                    if len(llm_names) >= TARGET_NAME_COUNT:
                        break

                for raw_b in parsed.get("bios") or []:
                    b = _enforce_bio_limit(str(raw_b), MAX_BIO_CHARS)
                    if b and b not in llm_bios:
                        llm_bios.append(b)
                    if len(llm_bios) >= TARGET_BIO_COUNT:
                        break

                for raw_a in parsed.get("avatar_concepts") or []:
                    if not isinstance(raw_a, dict):
                        continue
                    t = strip_markdown_artifacts(str(raw_a.get("title") or ""), allow_emoji=False)
                    d = strip_markdown_artifacts(str(raw_a.get("description") or ""), allow_emoji=False)
                    if t and d:
                        llm_avatars.append({"title": t, "description": d})
                    if len(llm_avatars) >= TARGET_AVATAR_COUNT:
                        break
        except Exception:
            used_model = "naming-template-fallback"

    # Guarantee EXACTLY 10 unique names (never overlapping exclude_names)
    final_handles = list(llm_names)
    if len(final_handles) < TARGET_NAME_COUNT:
        need = TARGET_NAME_COUNT - len(final_handles)
        backfill = _generate_unique_handle_candidates(params, exclude_set | set(final_handles), count=need)
        final_handles.extend(backfill)
    final_handles = final_handles[:TARGET_NAME_COUNT]

    name_entries = []
    for h in final_handles:
        avail = check_username_availability(h, checker=availability_checker)
        name_entries.append(
            {
                "handle": h,
                "display": f"@{h}",
                "char_count": len(h),
                "status": avail["status"],
                "status_label": avail["label"],
            }
        )

    # Guarantee EXACTLY 5 bios <= 80 chars
    final_bios = list(llm_bios)
    if len(final_bios) < TARGET_BIO_COUNT:
        for fb in _fallback_bios(params):
            if fb not in final_bios:
                final_bios.append(fb)
            if len(final_bios) >= TARGET_BIO_COUNT:
                break
    bio_entries = [{"text": b, "char_count": len(b)} for b in final_bios[:TARGET_BIO_COUNT]]

    out_ok, out_err, out_meta = enforce_moderation_if_enabled(
        " ".join(b["text"] for b in bio_entries), context="ai_channel_naming_output", actor_key=client_key
    )
    if not out_ok:
        return {"ok": False, "error": out_err, "moderation": out_meta}, 400

    # Guarantee EXACTLY 3 avatar concepts
    final_avatars = list(llm_avatars)
    if len(final_avatars) < TARGET_AVATAR_COUNT:
        for av in _fallback_avatar_concepts(params):
            final_avatars.append(av)
            if len(final_avatars) >= TARGET_AVATAR_COUNT:
                break
    final_avatars = final_avatars[:TARGET_AVATAR_COUNT]

    payload = {
        "ok": True,
        "names": name_entries,
        "bios": bio_entries,
        "avatar_concepts": final_avatars,
        "inputs": {
            "niche": params["niche"],
            "style": params["style"],
            "style_label": STYLE_LABELS[params["style"]],
            "required_keyword": params["required_keyword"],
            "audience_gender": params["audience_gender"],
            "audience_age": params["audience_age"],
        },
        "model": used_model,
        "cached": False,
    }
    cache_store.set(cache_key, payload)
    return payload, 200
