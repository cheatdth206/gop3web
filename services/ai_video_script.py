"""Feature 73: AI 15-Second Short Video Script Generator (/kich-ban-video-15s & POST /api/ai/video-script-15s).

- Enforces strict 4-beat JSON timeline: 0–3s (Hook), 3–7s, 7–12s, 12–15s (CTA)
- Each beat contains all 4 required fields: visual, voiceover, on_screen_text, audio
- Computes reading duration at ~2.5 words/second and emits a clear warning if > 15s
- Rate-limited per IP/user + SHA-256 input-hash cached + server-side API keys only
"""

from __future__ import annotations

import os
import re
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

WORDS_PER_SECOND = 2.5
MAX_SECONDS = 15.0
MAX_RECOMMENDED_WORDS = 37  # 37 / 2.5 = 14.8s <= 15.0s
MIN_PRODUCT_CHARS = 5
MAX_PRODUCT_CHARS = 600

SCRIPT_RATE_LIMITER = InMemoryRateLimiter(max_requests=12, window_seconds=60.0)
SCRIPT_CACHE = InMemoryHashCache(ttl_seconds=600.0, max_entries=256)

PLATFORM_LABELS: dict[str, str] = {
    "tiktok": "TikTok",
    "reels": "Instagram Reels",
    "shorts": "YouTube Shorts",
    "facebook": "Facebook Reels",
}

PLATFORM_ALIASES: dict[str, str] = {
    "tiktok": "tiktok",
    "reels": "reels",
    "instagram": "reels",
    "ig": "reels",
    "shorts": "shorts",
    "youtube": "shorts",
    "yt": "shorts",
    "facebook": "facebook",
    "fb": "facebook",
}

STYLE_LABELS: dict[str, str] = {
    "review": "Review chân thật",
    "trend": "Bắt trend nhanh",
    "story": "Kể chuyện ngắn",
    "pov": "POV nhập vai",
}

STYLE_ALIASES: dict[str, str] = {
    "review": "review",
    "trend": "trend",
    "bat trend": "trend",
    "story": "story",
    "ke chuyen": "story",
    "pov": "pov",
}

TIMELINE_SLOTS: tuple[tuple[str, str], ...] = (
    ("0–3s", "Hook — Giữ chân 3 giây đầu"),
    ("3–7s", "Vấn đề & điểm chạm"),
    ("7–12s", "Chứng minh & lợi ích chính"),
    ("12–15s", "CTA — Kêu gọi hành động"),
)

_GEMINI_SCRIPT_SCHEMA: dict[str, Any] = {
    "type": "OBJECT",
    "properties": {
        "title": {"type": "STRING"},
        "beats": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "time_range": {"type": "STRING"},
                    "visual": {"type": "STRING"},
                    "voiceover": {"type": "STRING"},
                    "on_screen_text": {"type": "STRING"},
                    "audio": {"type": "STRING"},
                },
                "required": ["time_range", "visual", "voiceover", "on_screen_text", "audio"],
            },
        },
    },
    "required": ["title", "beats"],
}


def count_spoken_words(text: str) -> int:
    """Count spoken words in Vietnamese/Latin voiceover text."""
    cleaned = re.sub(r"[^\wÀ-ỹà-ỹ\s]", " ", str(text or ""))
    tokens = [tok for tok in cleaned.split() if tok.strip()]
    return len(tokens)


def compute_script_timing(beats: list[dict[str, Any]], *, has_voiceover: bool) -> dict[str, Any]:
    """Compute total spoken word count and reading time at 2.5 words/sec, flagging > 15s."""
    if not has_voiceover:
        return {
            "has_voiceover": False,
            "total_words": 0,
            "words_per_second": WORDS_PER_SECOND,
            "estimated_seconds": 0.0,
            "max_seconds": MAX_SECONDS,
            "exceeds_15s": False,
            "warning": None,
        }

    total_words = sum(count_spoken_words(str(b.get("voiceover") or "")) for b in beats)
    estimated_seconds = round(total_words / WORDS_PER_SECOND, 1)
    exceeds = estimated_seconds > MAX_SECONDS
    warning = (
        f"Cảnh báo: tổng lời thoại là {total_words} từ (~{estimated_seconds}s ở tốc độ 2.5 từ/giây), "
        f"vượt mốc 15 giây. Nên rút gọn xuống tối đa {MAX_RECOMMENDED_WORDS} từ để đọc thoải mái."
        if exceeds
        else None
    )
    return {
        "has_voiceover": True,
        "total_words": total_words,
        "words_per_second": WORDS_PER_SECOND,
        "estimated_seconds": estimated_seconds,
        "max_seconds": MAX_SECONDS,
        "exceeds_15s": exceeds,
        "warning": warning,
    }


def normalize_script_inputs(raw: dict[str, Any]) -> tuple[dict[str, Any] | None, str | None]:
    product = re.sub(r"\s+", " ", str(raw.get("product") or "").strip())
    if len(product) < MIN_PRODUCT_CHARS:
        return None, f"Vui lòng nhập tên hoặc mô tả sản phẩm ít nhất {MIN_PRODUCT_CHARS} ký tự."
    if len(product) > MAX_PRODUCT_CHARS:
        return None, f"Mô tả sản phẩm tối đa {MAX_PRODUCT_CHARS} ký tự."

    plat_raw = normalize_vi(str(raw.get("platform") or "tiktok")).strip()
    platform = PLATFORM_ALIASES.get(plat_raw, "tiktok")

    style_raw = normalize_vi(str(raw.get("style") or "review")).strip()
    style = STYLE_ALIASES.get(style_raw, "review")

    raw_vo = raw.get("has_voiceover")
    if isinstance(raw_vo, bool):
        has_voiceover = raw_vo
    elif isinstance(raw_vo, str):
        has_voiceover = raw_vo.strip().lower() in ("1", "true", "yes", "on", "voice")
    else:
        has_voiceover = True

    return {
        "product": product,
        "platform": platform,
        "style": style,
        "has_voiceover": has_voiceover,
    }, None


def _short_name(product: str, max_len: int = 24, max_words: int = 4) -> str:
    clean = product.strip().rstrip(".!?")
    words = clean.split()
    if len(words) > max_words:
        clean = " ".join(words[:max_words])
    if len(clean) <= max_len:
        return clean
    return clean[:max_len].rsplit(" ", 1)[0].rstrip(",;:-")


def _fallback_15s_script(params: dict[str, Any]) -> dict[str, Any]:
    """Deterministic 4-beat Vietnamese 15s video script (<= 35 spoken words -> <= 14s)."""
    prod = _short_name(params["product"], 24, max_words=4)
    plat = params["platform"]
    style = params["style"]
    has_vo = params["has_voiceover"]

    cta_text = {
        "tiktok": "Bấm giỏ hàng ngay!",
        "reels": "Nhắn DM hoặc bấm bio!",
        "shorts": "Xem link ghim bình luận!",
        "facebook": "Bình luận nhận giá ngay!",
    }[plat]

    style_templates: dict[str, list[dict[str, str]]] = {
        "review": [
            {
                "visual": f"Quay cận cảnh cầm {prod} trên tay dưới ánh sáng tự nhiên, lia nhanh góc đẹp nhất.",
                "voiceover": f"Test nhanh {prod} xem đáng tiền không!",
                "on_screen_text": f"TEST THẬT {prod.upper()}!",
                "audio": "Tiếng 'whoosh' mở đầu + nhạc nền nhịp nhanh nhẹ.",
            },
            {
                "visual": "Chuyển góc quay rõ chi tiết chất liệu/tính năng khi vừa mở hộp hoặc sử dụng thử.",
                "voiceover": "Thiết kế gọn đẹp, thao tác cực mượt.",
                "on_screen_text": "Nhỏ gọn • Dùng cực mượt",
                "audio": "Âm thanh thao tác thật (ASMR nhẹ) giữ nhạc nền 20%.",
            },
            {
                "visual": "Quay cảnh so sánh trước và sau khi dùng thực tế, kèm nét mặt hài lòng.",
                "voiceover": "Dùng một lần thấy rõ khác biệt.",
                "on_screen_text": "Khác biệt thấy rõ ngay!",
                "audio": "Nhạc nền đẩy cao trào nhẹ + SFX 'ding' xác nhận.",
            },
            {
                "visual": f"Giơ {prod} về phía camera, chỉ tay xuống góc giỏ hàng/nút CTA.",
                "voiceover": f"Cần dùng thử? {cta_text}",
                "on_screen_text": cta_text,
                "audio": "SFX 'pop' nổi bật khi chữ CTA xuất hiện.",
            },
        ],
        "trend": [
            {
                "visual": f"Nhảy cắt cảnh (jump-cut) theo nhịp trống, phóng to bất ngờ vào {prod}.",
                "voiceover": f"Chưa biết {prod} là tiếc lắm nhé!",
                "on_screen_text": f"KHÔNG THỂ BỎ QUA {prod.upper()}!",
                "audio": "Nhạc trend beat mạnh 125 BPM, đánh tiếng bass ở giây thứ 1.",
            },
            {
                "visual": "3 cú cắt nhanh 1 giây/góc khoe màu sắc, độ tiện lợi và điểm ăn tiền.",
                "voiceover": "Vừa đẹp, vừa tiện, đúng gu năm nay.",
                "on_screen_text": "Xinh • Tiện • Đúng gu 2026",
                "audio": "SFX 'camera shutter' khớp từng nhịp cắt cảnh.",
            },
            {
                "visual": "Quay cảnh sử dụng ngay trong bối cảnh đi học/đi làm cực bắt mắt.",
                "voiceover": "Lên hình cực sang, giá siêu mềm.",
                "on_screen_text": "Giá mềm • Lên hình cực sang",
                "audio": "Đoạn drop nhạc trend cuốn hút.",
            },
            {
                "visual": "Zoom nhẹ vào sản phẩm kèm hiệu ứng mũi tên trỏ nút đặt hàng.",
                "voiceover": f"Chốt ngay hôm nay! {cta_text}",
                "on_screen_text": cta_text,
                "audio": "Nhạc kết dứt khoát + tiếng 'ting'.",
            },
        ],
        "story": [
            {
                "visual": "Cảnh mở đầu biểu cảm hơi bối rối trước vấn đề cũ thường gặp mỗi ngày.",
                "voiceover": f"Trước mình tốn khối thời gian vì thiếu {prod}.",
                "on_screen_text": "ƯỚC GÌ BIẾT SỚM HƠN!",
                "audio": "Nhạc piano/lo-fi trầm nhẹ tạo cảm giác đồng cảm.",
            },
            {
                "visual": f"Cảnh chuyển sáng ấm áp khi người quay bắt đầu thử {prod}.",
                "voiceover": "Từ hôm dùng thử, mọi việc nhẹ hẳn.",
                "on_screen_text": "Đổi một bước • Nhẹ hẳn cả ngày",
                "audio": "Chuyển sang nhạc tươi sáng ấm áp hơn.",
            },
            {
                "visual": "Cận cảnh kết quả gọn gàng, đẹp mắt sau vài thao tác đơn giản.",
                "voiceover": "Nhanh gọn, bền đẹp, dùng hoài vẫn thích.",
                "on_screen_text": "Nhanh gọn • Bền đẹp mỗi ngày",
                "audio": "Giữ nhạc nền du dương kết hợp SFX 'sparkle'.",
            },
            {
                "visual": "Cười tươi đưa sản phẩm ra trước khung hình kết thúc.",
                "voiceover": f"Thử ngay nhé! {cta_text}",
                "on_screen_text": cta_text,
                "audio": "Nhạc fade-out êm kèm SFX nhấn CTA.",
            },
        ],
        "pov": [
            {
                "visual": f"Góc quay thứ nhất (POV) tay bạn mở {prod} ngay trước mắt người xem.",
                "voiceover": f"POV: Tìm thấy {prod} chân ái.",
                "on_screen_text": f"POV: TÌM THẤY {prod.upper()} CHÂN ÁI",
                "audio": "Tiếng mở hộp chân thật + nhạc nền chill bắt tai.",
            },
            {
                "visual": "Góc POV tay thao tác trực tiếp, lấy nét mượt vào chi tiết nổi bật nhất.",
                "voiceover": "Chạm vào thấy ngay độ chỉn chu.",
                "on_screen_text": "Chỉn chu từng chi tiết nhỏ",
                "audio": "SFX chạm/bấm giòn tai + nhạc giữ nhịp ổn định.",
            },
            {
                "visual": "Góc POV quay thành quả hoàn hảo khiến bạn bè xung quanh hỏi mua.",
                "voiceover": "Đi đâu ai cũng hỏi mua chỗ nào.",
                "on_screen_text": "Ai nhìn cũng hỏi chỗ mua!",
                "audio": "SFX 'chime' nhẹ tạo cảm giác bất ngờ.",
            },
            {
                "visual": "Góc POV đặt sản phẩm gọn lên bàn, hiện khung CTA nổi bật giữa màn hình.",
                "voiceover": f"Để sẵn đây nha! {cta_text}",
                "on_screen_text": cta_text,
                "audio": "Nhạc kết gọn + SFX 'pop'.",
            },
        ],
    }

    raw_beats = style_templates[style]
    beats: list[dict[str, str]] = []
    for idx, (t_range, slot_label) in enumerate(TIMELINE_SLOTS):
        src = raw_beats[idx]
        vo = src["voiceover"] if has_vo else "Không dùng lời thoại (chỉ chữ trên màn hình + nhạc nền)."
        beats.append(
            {
                "time_range": t_range,
                "slot_label": slot_label,
                "visual": src["visual"],
                "voiceover": vo,
                "on_screen_text": src["on_screen_text"],
                "audio": src["audio"],
            }
        )

    return {
        "title": f"Kịch bản 15s ({STYLE_LABELS[style]}) — {prod}",
        "beats": beats,
    }


def _validate_and_normalize_script(parsed: dict[str, Any], params: dict[str, Any]) -> dict[str, Any] | None:
    if not isinstance(parsed, dict):
        return None
    raw_beats = parsed.get("beats")
    if not isinstance(raw_beats, list) or len(raw_beats) < 4:
        return None

    has_vo = params["has_voiceover"]
    beats: list[dict[str, str]] = []
    for idx, (t_range, slot_label) in enumerate(TIMELINE_SLOTS):
        item = raw_beats[idx]
        if not isinstance(item, dict):
            return None
        visual = strip_markdown_artifacts(str(item.get("visual") or ""), allow_emoji=False)
        on_screen = strip_markdown_artifacts(str(item.get("on_screen_text") or ""), allow_emoji=True)
        audio = strip_markdown_artifacts(str(item.get("audio") or ""), allow_emoji=False)
        vo_raw = strip_markdown_artifacts(str(item.get("voiceover") or ""), allow_emoji=False)
        vo = vo_raw if has_vo else "Không dùng lời thoại (chỉ chữ trên màn hình + nhạc nền)."
        if not visual or not on_screen or not audio or (has_vo and not vo):
            return None
        beats.append(
            {
                "time_range": t_range,
                "slot_label": slot_label,
                "visual": visual,
                "voiceover": vo,
                "on_screen_text": on_screen,
                "audio": audio,
            }
        )

    title = strip_markdown_artifacts(str(parsed.get("title") or ""), allow_emoji=False)
    if not title:
        title = f"Kịch bản 15s ({STYLE_LABELS[params['style']]}) — {_short_name(params['product'])}"
    return {"title": title, "beats": beats}


def generate_video_script_15s(
    raw_inputs: dict[str, Any],
    *,
    client_key: str = "127.0.0.1",
    http_post: Callable[[str, dict[str, str], dict[str, Any], float], dict[str, Any]] | None = None,
    rate_limiter: InMemoryRateLimiter | None = None,
    cache: InMemoryHashCache | None = None,
) -> tuple[dict[str, Any], int]:
    """Generate structured 4-beat 15s video script with rate limit, hash cache, and reading-time check."""
    params, err = normalize_script_inputs(raw_inputs)
    if err or not params:
        return {"ok": False, "error": err or "Dữ liệu không hợp lệ."}, 400

    from services.moderation import enforce_moderation_if_enabled

    mod_ok, mod_err, mod_meta = enforce_moderation_if_enabled(
        params["product"], context="ai_video_script_input", actor_key=client_key
    )
    if not mod_ok:
        return {"ok": False, "error": mod_err, "moderation": mod_meta}, 400

    limiter = rate_limiter or SCRIPT_RATE_LIMITER
    limit_per_min = int(os.environ.get("AI_RATE_LIMIT_PER_MIN") or 12)
    allowed, retry_after = limiter.check_and_consume(client_key, limit=limit_per_min)
    if not allowed:
        return {
            "ok": False,
            "error": f"Bạn đang tạo kịch bản quá nhanh. Vui lòng thử lại sau {retry_after} giây.",
            "retry_after": retry_after,
        }, 429

    provider_cfg = get_ai_provider_config()
    cache_store = cache or SCRIPT_CACHE
    cache_key = compute_input_hash(
        "ai_video_script_15s_v1",
        {
            **params,
            "provider": provider_cfg["provider"],
            "model": provider_cfg["model"],
        },
    )
    cached_val = cache_store.get(cache_key)
    if isinstance(cached_val, dict):
        return {**cached_val, "cached": True}, 200

    script_data: dict[str, Any] | None = None
    used_model = provider_cfg["model"]

    if provider_cfg["provider"] in ("gemini", "openai") and provider_cfg["api_key"]:
        vo_rule = (
            "Tổng số từ của TẤT CẢ 4 phần voiceover cộng lại BẮT BUỘC <= 36 từ (~14.4 giây ở tốc độ 2.5 từ/giây)."
            if params["has_voiceover"]
            else "Video CHỈ DÙNG CHỮ (không giọng nói): trường voiceover ghi ngắn gọn 'Không dùng lời thoại', tập trung chữ to rõ ở on_screen_text."
        )
        system_prompt = (
            "Bạn là đạo diễn kịch bản video ngắn 15 giây (TikTok/Reels/Shorts) tiếng Việt.\n"
            "BẮT BUỘC trả về JSON đúng 4 mốc thời gian: 0–3s (Hook), 3–7s, 7–12s, 12–15s (CTA).\n"
            "Mỗi mốc PHẢI đủ 4 trường: visual (hình ảnh gợi ý), voiceover (lời thoại), on_screen_text (chữ hiện trên màn hình — mốc 0–3s là chữ to giữ chân), audio (âm thanh/SFX).\n"
            f"QUY TẮC: {vo_rule}\n"
            "KHÔNG dùng Markdown (**, ##, ```). Chỉ trả JSON thuần theo schema."
        )
        user_msg = (
            f"Sản phẩm/dịch vụ: {params['product']}\n"
            f"Nền tảng: {PLATFORM_LABELS[params['platform']]}\n"
            f"Phong cách: {STYLE_LABELS[params['style']]}\n"
            f"Chế độ giọng nói: {'Có giọng nói' if params['has_voiceover'] else 'Chỉ chữ, không giọng nói'}"
        )
        try:
            parsed = call_llm_structured_json(
                provider=provider_cfg["provider"],
                api_key=provider_cfg["api_key"],
                model=provider_cfg["model"],
                system_prompt=system_prompt,
                messages=[{"role": "user", "content": user_msg}],
                json_schema=_GEMINI_SCRIPT_SCHEMA,
                http_post=http_post,
            )
            script_data = _validate_and_normalize_script(parsed, params)
        except Exception:
            script_data = None
            used_model = "video-script-fallback"

    if script_data is None:
        script_data = _fallback_15s_script(params)

    combined_out = " ".join(
        f"{b.get('voiceover', '')} {b.get('on_screen_text', '')}" for b in script_data["beats"]
    )
    out_ok, out_err, out_meta = enforce_moderation_if_enabled(
        combined_out, context="ai_video_script_output", actor_key=client_key
    )
    if not out_ok:
        return {"ok": False, "error": out_err, "moderation": out_meta}, 400

    timing = compute_script_timing(script_data["beats"], has_voiceover=params["has_voiceover"])
    payload = {
        "ok": True,
        "title": script_data["title"],
        "beats": script_data["beats"],
        "timing": timing,
        "inputs": {
            **params,
            "platform_label": PLATFORM_LABELS[params["platform"]],
            "style_label": STYLE_LABELS[params["style"]],
        },
        "model": used_model,
        "cached": False,
    }
    cache_store.set(cache_key, payload)
    return payload, 200
