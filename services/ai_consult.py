"""AI Package Consultant grounded strictly in DTHub's real live pricing catalog (Feature 70).

- Dynamically serializes live pricing from `services/catalog_registry.py` (never hand-typed)
- Enforces system prompt rules (<= 120 words, Vietnamese, xưng "mình", no invented prices/discounts)
- Structured output `{reply, suggestSlug}` validated against real catalog slugs
- Server-side rate limiting + SHA-256 input-hash cache + SSE streaming helper
"""

from __future__ import annotations

import json
import os
import re
from typing import Any, Callable, Iterator

from services.ai_common import (
    InMemoryHashCache,
    InMemoryRateLimiter,
    call_llm_structured_json,
    compute_input_hash,
    get_combo_ai_provider_config,
)
from services.catalog_registry import (
    _sanitize_public_obj,
    get_service_landing_configs,
    get_services_catalog,
)
from services.search_index import normalize_vi
from utils import format_currency_vnd

MAX_REPLY_WORDS = 120
MAX_HISTORY_MESSAGES = 20

CONSULT_RATE_LIMITER = InMemoryRateLimiter(max_requests=12, window_seconds=60.0)
CONSULT_CACHE = InMemoryHashCache(ttl_seconds=600.0, max_entries=256)

_GEMINI_CONSULT_SCHEMA: dict[str, Any] = {
    "type": "OBJECT",
    "properties": {
        "reply": {"type": "STRING"},
        "suggestSlug": {"type": "STRING", "nullable": True},
    },
    "required": ["reply", "suggestSlug"],
}

_EXTRA_SERVICE_SLUGS: dict[str, tuple[str, str, str]] = {
    "chungsuc": ("chung-suc-lien-quan", "Chung Sức Liên Quân", "Xem giá theo gói trực tiếp"),
    "premium": ("cho-premium", "Chợ Tài Khoản Premium", "Giá cập nhật trực tiếp theo gói"),
}

_SHORT_TITLES: dict[str, str] = {
    "tang-hot-lien-quan": "Tăng Hot Liên Quân",
    "locket-gold": "Nâng Cấp Locket Gold",
    "tang-view-tiktok": "Tăng View TikTok",
    "tang-follow-tiktok": "Tăng Follow TikTok",
    "tang-like-facebook": "Tăng Like Facebook",
    "chung-suc-lien-quan": "Chung Sức Liên Quân",
    "cho-premium": "Chợ Tài Khoản Premium",
}

_SERVICE_INTENT_KEYWORDS: dict[str, tuple[str, ...]] = {
    "tang-follow-tiktok": ("follow", "fl", "nguoi theo doi", "1k follow", "mo shop", "mo live", "bat live"),
    "tang-view-tiktok": ("view", "luot xem", "len xu huong", "fyp", "video tiktok"),
    "tang-hot-lien-quan": ("hot", "do hot", "lien quan", "lq", "aov", "uid", "tim khoanh khac"),
    "locket-gold": ("locket", "locket gold", "gold ios", "nang cap locket"),
    "tang-like-facebook": ("like facebook", "like fb", "facebook", "fb", "cam xuc", "reels"),
    "chung-suc-lien-quan": ("chung suc", "ruong ss", "su kien lien quan"),
    "cho-premium": ("premium", "netflix", "youtube", "spotify", "canva", "capcut", "tai khoan"),
}

_DOMAIN_WORDS = (
    "goi",
    "gia",
    "bao nhieu",
    "ngan sach",
    "dich vu",
    "dat don",
    "buff",
    "tang",
    "follow",
    "fl",
    "view",
    "like",
    "tim",
    "hot",
    "lien quan",
    "lq",
    "aov",
    "locket",
    "tiktok",
    "facebook",
    "fb",
    "mxh",
    "vip",
    "premium",
    "chung suc",
    "vietqr",
    "bao hanh",
    "shop",
    "kenh",
    "tu van",
    "dthub",
)

_BUDGET_RE = re.compile(r"(\d+(?:[.,]\d+)?)\s*(tr|trieu|k|nghin|ngan|d|vnd)\b", re.IGNORECASE)
_QTY_RE = re.compile(r"(\d+(?:[.,]\d+)?)\s*(k)?\s*(follow|fl|view|like|hot|tim)\b", re.IGNORECASE)


def build_live_pricing_catalog(cfg: dict[str, Any] | None = None, *, strict_live: bool = False) -> dict[str, Any]:
    """Generate the full live pricing JSON dynamically from catalog_registry (never hand-typed)."""
    services: list[dict[str, Any]] = []
    seen_slugs: set[str] = set()

    landings = get_service_landing_configs(cfg=cfg)
    if isinstance(landings, dict):
        for slug, landing in landings.items():
            clean_slug = str(slug or "").strip().lower()
            if not clean_slug or clean_slug in seen_slugs:
                continue
            seen_slugs.add(clean_slug)
            packages: list[dict[str, Any]] = []
            for row in landing.get("pricing_rows") or []:
                if not isinstance(row, dict) or (strict_live and row.get("is_fallback")):
                    continue
                sample_total = int(row.get("sample_total") or 0)
                sample_qty = int(row.get("sample_qty") or 0)
                packages.append(
                    {
                        "name": str(row.get("name") or "").strip(),
                        "sample_qty": sample_qty,
                        "sample_total_vnd": sample_total,
                        "price_display": str(
                            row.get("sample_total_formatted")
                            or (format_currency_vnd(sample_total) if sample_total > 0 else "")
                        ).strip(),
                        "unit_price_display": str(row.get("unit_price_formatted") or row.get("price_per_unit") or "").strip(),
                        "note": str(row.get("note") or row.get("badge") or "").strip(),
                    }
                )
            services.append(
                {
                    "slug": clean_slug,
                    "name": _SHORT_TITLES.get(clean_slug) or str(landing.get("h1_title") or clean_slug).strip(),
                    "category": str(landing.get("category_label") or landing.get("badge") or "Dịch vụ số").strip(),
                    "order_url": f"/dat-hang/{clean_slug}",
                    "landing_url": f"/dich-vu/{clean_slug}",
                    "min_price_vnd": int(landing.get("min_price") or 0),
                    "max_price_vnd": int(landing.get("max_price") or 0),
                    "price_range": ("Xem giá trực tiếp trên DTHub" if strict_live else str(landing.get("price_range_label") or "").strip()),
                    "unit": str(landing.get("pricing_unit_label") or "").strip(),
                    "enabled": bool(landing.get("enabled", True)),
                    "is_maintenance": bool(landing.get("is_maintenance", False) or (strict_live and not landing.get("enabled", True))),
                    "packages": packages,
                }
            )

    for svc in get_services_catalog(cfg=cfg, include_maintenance=True):
        key = str(svc.get("key") or "").strip().lower()
        if key not in _EXTRA_SERVICE_SLUGS:
            continue
        extra_slug, extra_name, extra_price = _EXTRA_SERVICE_SLUGS[key]
        if extra_slug in seen_slugs:
            continue
        seen_slugs.add(extra_slug)
        services.append(
            {
                "slug": extra_slug,
                "name": extra_name,
                "category": "Dịch vụ bổ sung",
                "order_url": f"/dat-hang/{extra_slug}",
                "landing_url": f"/dat-hang/{extra_slug}",
                "min_price_vnd": 0,
                "max_price_vnd": 0,
                "price_range": extra_price,
                "unit": "theo gói",
                "enabled": bool(svc.get("enabled", True)),
                "is_maintenance": bool(svc.get("is_maintenance", False)),
                "packages": [],
            }
        )

    sanitized = _sanitize_public_obj({"currency": "VND", "services": services})
    sanitized["catalog_hash"] = compute_input_hash("dthub_pricing", sanitized["services"])[:12]
    return sanitized


def build_consult_system_prompt(catalog: dict[str, Any]) -> str:
    """Build strict Vietnamese system prompt embedding the full live pricing catalog as JSON."""
    pricing_json = json.dumps(catalog.get("services") or [], ensure_ascii=False, separators=(",", ":"))
    return (
        "Bạn là trợ lý tư vấn dịch vụ chính thức của DTHub.\n"
        "QUY TẮC BẮT BUỘC:\n"
        "1. CHỈ tư vấn các dịch vụ và gói có thật trong BẢNG GIÁ JSON bên dưới.\n"
        "2. KHÔNG bịa giá, KHÔNG tự tạo gói không tồn tại, KHÔNG hứa giảm giá hay ưu đãi riêng.\n"
        "3. Nếu yêu cầu thiếu thông tin hoặc bạn chưa chắc chắn, hãy hỏi lại ngắn gọn để làm rõ.\n"
        "4. Nếu câu hỏi ngoài phạm vi dịch vụ DTHub, hãy từ chối lịch sự và gợi ý các nhóm dịch vụ có sẵn.\n"
        "5. Trả lời tối đa 120 từ, bằng tiếng Việt có dấu tự nhiên, xưng \"mình\" và gọi khách là \"bạn\".\n"
        "6. Trả về DUY NHẤT JSON hợp lệ theo mẫu {\"reply\": string, \"suggestSlug\": string | null}. "
        "Chỉ điền suggestSlug bằng đúng slug có trong bảng giá khi bạn gợi ý một dịch vụ cụ thể, ngược lại để null.\n"
        f"BẢNG GIÁ HIỆN TẠI (JSON):\n{pricing_json}"
    )


def _trim_to_max_words(text: str, max_words: int = MAX_REPLY_WORDS) -> str:
    cleaned = re.sub(r"\s+", " ", str(text or "")).strip()
    if not cleaned:
        return ""
    words = cleaned.split(" ")
    if len(words) <= max_words:
        return cleaned
    trimmed = " ".join(words[:max_words]).rstrip(",;:")
    if not trimmed.endswith((".", "!", "?")):
        trimmed += "."
    return trimmed


def validate_consult_output(raw: dict[str, Any], catalog: dict[str, Any]) -> dict[str, Any]:
    """Validate structured AI output against live catalog slugs and 120-word rule."""
    services = catalog.get("services") or []
    by_slug = {str(s.get("slug") or "").lower(): s for s in services if isinstance(s, dict) and s.get("slug")}

    reply = _trim_to_max_words(str(raw.get("reply") or ""), MAX_REPLY_WORDS)
    if not reply:
        reply = "Mình chưa rõ nhu cầu cụ thể của bạn. Bạn đang muốn xem gói dịch vụ nào và ngân sách dự kiến khoảng bao nhiêu ạ?"

    raw_slug = raw.get("suggestSlug")
    clean_slug = str(raw_slug).strip().lower() if isinstance(raw_slug, str) and raw_slug.strip() else None
    if clean_slug not in by_slug:
        clean_slug = None

    suggest_service = None
    if clean_slug:
        svc = by_slug[clean_slug]
        suggest_service = {
            "slug": clean_slug,
            "name": svc.get("name") or clean_slug,
            "price_range": svc.get("price_range") or "",
            "order_url": svc.get("order_url") or f"/dat-hang/{clean_slug}",
            "landing_url": svc.get("landing_url") or f"/dich-vu/{clean_slug}",
        }

    return {
        "reply": reply,
        "suggestSlug": clean_slug,
        "suggestService": suggest_service,
    }


def _parse_budget_vnd(norm_text: str) -> int | None:
    m = _BUDGET_RE.search(norm_text)
    if not m:
        return None
    raw_num = m.group(1).replace(",", ".")
    unit = m.group(2).lower()
    try:
        val = float(raw_num)
    except ValueError:
        return None
    if unit in ("tr", "trieu"):
        return int(round(val * 1_000_000))
    if unit in ("k", "nghin", "ngan"):
        return int(round(val * 1_000))
    return int(round(val))


def _parse_requested_qty(norm_text: str) -> int | None:
    m = _QTY_RE.search(norm_text)
    if not m:
        return None
    try:
        val = float(m.group(1).replace(",", "."))
    except ValueError:
        return None
    if m.group(2):
        return int(round(val * 1_000))
    return int(round(val))


def _has_phrase(text: str, phrase: str) -> bool:
    return bool(re.search(rf"(?<![a-z0-9]){re.escape(phrase)}(?![a-z0-9])", text))


def local_catalog_consult(
    message: str,
    history: list[dict[str, str]],
    catalog: dict[str, Any],
) -> dict[str, Any]:
    """Deterministic catalog-grounded responder when no external LLM API key is configured."""
    norm = normalize_vi(message)
    combined_norm = norm
    if len(norm.split()) <= 5 and history:
        prev_user = [normalize_vi(m.get("content", "")) for m in history[-4:] if m.get("role") == "user"]
        combined_norm = " ".join(prev_user + [norm]).strip()

    services = catalog.get("services") or []
    by_slug = {str(s.get("slug") or "").lower(): s for s in services if isinstance(s, dict) and s.get("slug")}

    # Score candidate services from real catalog using word-boundary matching
    best_slug: str | None = None
    best_score = 0
    for slug, keywords in _SERVICE_INTENT_KEYWORDS.items():
        if slug not in by_slug:
            continue
        score = 0
        for kw in keywords:
            if _has_phrase(combined_norm, kw):
                score += 3 if " " in kw else 2
        if slug == "tang-follow-tiktok" and _has_phrase(combined_norm, "tiktok") and (
            _has_phrase(combined_norm, "follow") or _has_phrase(combined_norm, "fl")
        ):
            score += 4
        if slug == "tang-view-tiktok" and _has_phrase(combined_norm, "tiktok") and _has_phrase(combined_norm, "view"):
            score += 4
        if score > best_score:
            best_score = score
            best_slug = slug

    # Out-of-scope polite refusal
    has_domain_signal = best_score > 0 or any(_has_phrase(combined_norm, w) for w in _DOMAIN_WORDS)
    if not has_domain_signal:
        return {
            "reply": (
                "Xin lỗi bạn, câu hỏi này nằm ngoài phạm vi dịch vụ của DTHub nên mình chưa hỗ trợ được. "
                "Mình có thể tư vấn theo bảng giá thật các gói Tăng Follow/View TikTok, Tăng Hot Liên Quân, "
                "Nâng cấp Locket Gold và Tăng Like Facebook. Bạn đang quan tâm dịch vụ nào để mình gợi ý nhé?"
            ),
            "suggestSlug": None,
        }

    # In-domain but vague request -> ask clarifying question
    if not best_slug:
        return {
            "reply": (
                "Mình sẵn sàng tư vấn theo bảng giá thật của DTHub! "
                "Bạn cho mình biết rõ nền tảng bạn cần (TikTok, Liên Quân, Locket Gold hay Facebook), "
                "mục tiêu số lượng và ngân sách dự kiến để mình chọn đúng gói phù hợp nhé."
            ),
            "suggestSlug": None,
        }

    svc = by_slug[best_slug]
    if svc.get("is_maintenance"):
        return {
            "reply": (
                f"Hiện dịch vụ {svc['name']} đang tạm bảo trì trên hệ thống nên mình chưa khuyến nghị đặt lúc này. "
                "Bạn có thể xem trạng thái cập nhật hoặc cho mình biết nếu bạn muốn tham khảo dịch vụ khác trong bảng giá nhé."
            ),
            "suggestSlug": best_slug,
        }

    budget = _parse_budget_vnd(norm)
    req_qty = _parse_requested_qty(norm)
    packages = [p for p in (svc.get("packages") or []) if isinstance(p, dict) and p.get("name")]

    chosen = None
    if packages:
        if budget is not None:
            affordable = [p for p in packages if 0 < int(p.get("sample_total_vnd") or 0) <= budget]
            chosen = affordable[0] if affordable else min(packages, key=lambda p: int(p.get("sample_total_vnd") or 10**9))
        else:
            chosen = packages[0]

    parts: list[str] = []
    if chosen:
        pkg_name = chosen["name"]
        pkg_price = chosen.get("price_display") or svc.get("price_range") or "theo bảng giá trực tiếp"
        sample_qty = int(chosen.get("sample_qty") or 0)
        qty_note = f" (mốc tham khảo {sample_qty:,} {svc.get('unit') or ''})".replace(",", ".") if sample_qty > 1 else ""
        if budget is not None:
            total_vnd = int(chosen.get("sample_total_vnd") or 0)
            if total_vnd > 0 and total_vnd <= budget:
                parts.append(
                    f"Với ngân sách {format_currency_vnd(budget)}, mình gợi ý dịch vụ {svc['name']} — gói \"{pkg_name}\" giá hiện tại {pkg_price}{qty_note}, rất vừa tầm chi phí của bạn."
                )
            elif total_vnd > budget:
                parts.append(
                    f"Theo bảng giá hiện tại, dịch vụ {svc['name']} có gói thấp nhất \"{pkg_name}\" giá {pkg_price}{qty_note}, hơi cao hơn ngân sách {format_currency_vnd(budget)} một chút."
                )
            else:
                parts.append(
                    f"Với ngân sách {format_currency_vnd(budget)}, bạn có thể xem dịch vụ {svc['name']} (giá niêm yết {svc.get('price_range') or pkg_price})."
                )
        else:
            parts.append(
                f"Theo bảng giá hiện tại của DTHub, mình gợi ý dịch vụ {svc['name']} với gói \"{pkg_name}\" giá {pkg_price}{qty_note} (khung giá {svc.get('price_range') or pkg_price})."
            )
    else:
        parts.append(
            f"Bạn có thể tham khảo dịch vụ {svc['name']} ({svc.get('price_range') or 'xem giá trực tiếp trên trang đặt hàng'})."
        )

    if req_qty and best_slug == "tang-follow-tiktok":
        parts.append(f"Bạn chỉ cần nhập link kênh công khai, chọn số lượng {req_qty:,} follow là hệ thống tính giá tự động, không cần mật khẩu.".replace(",", "."))
    else:
        parts.append("Đặt đơn không cần mật khẩu và thanh toán VietQR tự động 24/7. Bạn bấm nút Đặt gói này bên dưới để xem chi tiết nhé!")

    return {
        "reply": " ".join(parts),
        "suggestSlug": best_slug,
    }


def sanitize_history(raw_history: Any) -> list[dict[str, str]]:
    """Validate client-sent sessionStorage conversation history (max 20 messages, never persisted)."""
    if not isinstance(raw_history, list):
        return []
    cleaned: list[dict[str, str]] = []
    for item in raw_history[-MAX_HISTORY_MESSAGES:]:
        if not isinstance(item, dict):
            continue
        role = str(item.get("role") or "").strip().lower()
        if role not in ("user", "assistant"):
            continue
        content = str(item.get("content") or "").strip()
        if not content:
            continue
        cleaned.append({"role": role, "content": content[:600]})
    return cleaned[-MAX_HISTORY_MESSAGES:]


def consult_packages(
    message: str,
    history: Any = None,
    *,
    client_key: str = "127.0.0.1",
    cfg: dict[str, Any] | None = None,
    http_post: Callable[[str, dict[str, str], dict[str, Any], float], dict[str, Any]] | None = None,
    rate_limiter: InMemoryRateLimiter | None = None,
    cache: InMemoryHashCache | None = None,
) -> tuple[dict[str, Any], int]:
    """Execute rate-limited, hash-cached package consultation grounded in live pricing."""
    clean_msg = str(message or "").strip()
    if not clean_msg:
        return {"ok": False, "error": "Bạn vui lòng nhập câu hỏi cần tư vấn."}, 400
    if len(clean_msg) > 500:
        return {"ok": False, "error": "Câu hỏi quá dài (tối đa 500 ký tự)."}, 400

    limiter = rate_limiter or CONSULT_RATE_LIMITER
    limit_per_min = int(os.environ.get("AI_RATE_LIMIT_PER_MIN") or 12)
    allowed, retry_after = limiter.check_and_consume(client_key, limit=limit_per_min)
    if not allowed:
        return {
            "ok": False,
            "error": f"Bạn đang gửi quá nhiều câu hỏi. Vui lòng thử lại sau {retry_after} giây.",
            "retry_after": retry_after,
        }, 429

    clean_history = sanitize_history(history)
    catalog = build_live_pricing_catalog(cfg=cfg)
    provider_cfg = get_combo_ai_provider_config()

    cache_store = cache or CONSULT_CACHE
    cache_key = compute_input_hash(
        "ai_consult_v1",
        {
            "catalog_hash": catalog["catalog_hash"],
            "provider": provider_cfg["provider"],
            "model": provider_cfg["model"],
            "config_fingerprint": compute_input_hash("consult-provider-cache", provider_cfg["api_key"]),
            "msg": normalize_vi(clean_msg),
            "history": [
                {"r": m["role"], "c": normalize_vi(m["content"])}
                for m in clean_history[-6:]
            ],
        },
    )
    cached_val = cache_store.get(cache_key)
    if isinstance(cached_val, dict):
        return {**cached_val, "cached": True}, 200

    raw_output: dict[str, Any] | None = None
    used_model = "catalog-grounding-fallback"
    ai_status = "error" if provider_cfg["provider"] == "storage_error" else "unconfigured"

    if provider_cfg["provider"] in ("gemini", "openai") and provider_cfg["api_key"]:
        system_prompt = build_consult_system_prompt(catalog)
        llm_messages = [*clean_history[-8:], {"role": "user", "content": clean_msg}]
        try:
            raw_output = call_llm_structured_json(
                provider=provider_cfg["provider"],
                api_key=provider_cfg["api_key"],
                model=provider_cfg["model"],
                system_prompt=system_prompt,
                messages=llm_messages,
                json_schema=_GEMINI_CONSULT_SCHEMA,
                timeout=10.0,
                http_post=http_post,
            )
            used_model = provider_cfg["model"]
            ai_status = "ok"
        except Exception:
            # Graceful fallback grounded in live catalog if upstream times out or errors
            raw_output = local_catalog_consult(clean_msg, clean_history, catalog)
            used_model = "catalog-grounding-fallback"
            ai_status = "error"
    else:
        raw_output = local_catalog_consult(clean_msg, clean_history, catalog)

    validated = validate_consult_output(raw_output, catalog)
    result = {
        "ok": True,
        "reply": validated["reply"],
        "suggestSlug": validated["suggestSlug"],
        "suggestService": validated["suggestService"],
        "model": used_model,
        "ai_status": ai_status,
        "catalog_hash": catalog["catalog_hash"],
        "cached": False,
    }
    if ai_status != "error":
        cache_store.set(cache_key, result)
    return result, 200


def iter_consult_sse_events(result: dict[str, Any]) -> Iterator[str]:
    """Yield pure Server-Sent Events (delta chunks -> final structured meta -> done)."""
    reply = str(result.get("reply") or "")
    words = reply.split(" ")
    chunk_size = 4
    for idx in range(0, len(words), chunk_size):
        piece = " ".join(words[idx : idx + chunk_size])
        if idx > 0:
            piece = " " + piece
        payload = json.dumps({"delta": piece}, ensure_ascii=False)
        yield f"event: delta\ndata: {payload}\n\n"

    meta_payload = json.dumps(
        {
            "ok": True,
            "reply": reply,
            "suggestSlug": result.get("suggestSlug"),
            "suggestService": result.get("suggestService"),
            "cached": bool(result.get("cached", False)),
            "model": result.get("model") or "",
            "ai_status": result.get("ai_status") or "unconfigured",
        },
        ensure_ascii=False,
    )
    yield f"event: meta\ndata: {meta_payload}\n\n"
    yield "event: done\ndata: {}\n\n"
