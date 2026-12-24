"""Feature 71: Budget Combo Builder (Step 1: Pure Knapsack/Combinatorial Code, Step 2: Optional AI Explainer).

Strict guarantees:
- Step 1 runs 100% in deterministic Python code with ZERO AI calls.
- Total price of EVERY returned combo is guaranteed <= user budget_vnd.
- Step 2 ONLY writes Vietnamese explanation + execution order (<= 100 words/combo).
- If AI errors, times out, or has no key configured, Step 1 combos are still returned intact.
"""

from __future__ import annotations

import json
import os
import re
from typing import Any, Callable

from services.ai_common import (
    InMemoryHashCache,
    InMemoryRateLimiter,
    call_llm_structured_json,
    compute_input_hash,
    get_combo_ai_provider_config,
)
from services.catalog_registry import _resolve_cfg, _sanitize_public_obj, get_service_landing_configs
from utils import format_currency_vnd

MIN_BUDGET_VND = 50_000
MAX_BUDGET_VND = 5_000_000
MAX_EXPLANATION_WORDS = 100

COMBO_RATE_LIMITER = InMemoryRateLimiter(max_requests=12, window_seconds=60.0)
COMBO_CACHE = InMemoryHashCache(ttl_seconds=600.0, max_entries=256)

PLATFORM_META: dict[str, dict[str, str]] = {
    "tiktok": {"label": "TikTok", "short": "TikTok"},
    "instagram": {"label": "Instagram", "short": "IG"},
    "youtube": {"label": "YouTube", "short": "YouTube"},
    "facebook": {"label": "Facebook", "short": "Facebook"},
}

PLATFORM_ALIASES: dict[str, str] = {
    "tiktok": "tiktok",
    "tt": "tiktok",
    "instagram": "instagram",
    "ig": "instagram",
    "insta": "instagram",
    "youtube": "youtube",
    "yt": "youtube",
    "facebook": "facebook",
    "fb": "facebook",
}

GOAL_META: dict[str, dict[str, str]] = {
    "follow": {"label": "Tăng Follow / Sub", "unit": "follow"},
    "like": {"label": "Tăng Like / Tim", "unit": "like"},
    "view": {"label": "Tăng View / Lượt xem", "unit": "view"},
    "comment": {"label": "Tăng Bình luận", "unit": "bình luận"},
}

GOAL_ALIASES: dict[str, str] = {
    "follow": "follow",
    "sub": "follow",
    "subscribe": "follow",
    "like": "like",
    "tim": "like",
    "view": "view",
    "luot xem": "view",
    "comment": "comment",
    "binh luan": "comment",
    "bình luận": "comment",
}

TIMEFRAME_META: dict[str, str] = {
    "fast": "Cấp tốc (trong 24 giờ)",
    "natural": "Tự nhiên (3–5 ngày)",
    "steady": "Đều đặn (7–14 ngày)",
}

# Reference real-market DTHub MXH package units (used when live DB has no MXH rows for a platform/action)
_REFERENCE_PACKAGES: dict[str, list[dict[str, Any]]] = {
    "tiktok": [
        {"service_id": "tt_fl_std", "name": "Follow TikTok Phổ Thông", "goal": "follow", "base_qty": 500, "unit_pack_vnd": 23_000, "tier": "fast", "warranty": "Tỷ lệ tụt thấp", "slug": "tang-follow-tiktok"},
        {"service_id": "tt_fl_bh", "name": "Follow TikTok Bảo Hành 30 Ngày", "goal": "follow", "base_qty": 500, "unit_pack_vnd": 38_000, "tier": "stable", "warranty": "Bảo hành 30 ngày", "slug": "tang-follow-tiktok"},
        {"service_id": "tt_view_fast", "name": "View TikTok Đẩy Đề Xuất", "goal": "view", "base_qty": 5000, "unit_pack_vnd": 10_000, "tier": "fast", "warranty": "Ổn định", "slug": "tang-view-tiktok"},
        {"service_id": "tt_like_std", "name": "Tim Video TikTok Tự Nhiên", "goal": "like", "base_qty": 500, "unit_pack_vnd": 15_000, "tier": "stable", "warranty": "Lên đều", "slug": "tang-view-tiktok"},
        {"service_id": "tt_cmt_vi", "name": "Bình Luận TikTok Việt Nam", "goal": "comment", "base_qty": 20, "unit_pack_vnd": 18_000, "tier": "stable", "warranty": "Nội dung tự soạn", "slug": "tang-view-tiktok"},
    ],
    "instagram": [
        {"service_id": "ig_fl_std", "name": "Follow Instagram Phổ Thông", "goal": "follow", "base_qty": 500, "unit_pack_vnd": 28_000, "tier": "fast", "warranty": "Tỷ lệ tụt thấp", "slug": "tang-follow-tiktok"},
        {"service_id": "ig_fl_bh", "name": "Follow Instagram Bảo Hành 30 Ngày", "goal": "follow", "base_qty": 500, "unit_pack_vnd": 45_000, "tier": "stable", "warranty": "Bảo hành 30 ngày", "slug": "tang-follow-tiktok"},
        {"service_id": "ig_like_std", "name": "Like Bài Viết / Reels Instagram", "goal": "like", "base_qty": 500, "unit_pack_vnd": 16_000, "tier": "fast", "warranty": "Ổn định", "slug": "tang-like-facebook"},
        {"service_id": "ig_view_reels", "name": "View Reels Instagram Tự Nhiên", "goal": "view", "base_qty": 3000, "unit_pack_vnd": 14_000, "tier": "fast", "warranty": "Ổn định", "slug": "tang-view-tiktok"},
        {"service_id": "ig_cmt_vi", "name": "Bình Luận Instagram Seeding", "goal": "comment", "base_qty": 20, "unit_pack_vnd": 22_000, "tier": "stable", "warranty": "Nội dung tự soạn", "slug": "tang-like-facebook"},
    ],
    "youtube": [
        {"service_id": "yt_sub_bh", "name": "Sub Kênh YouTube Bảo Hành", "goal": "follow", "base_qty": 100, "unit_pack_vnd": 42_000, "tier": "stable", "warranty": "Bảo hành 30 ngày", "slug": "tang-view-tiktok"},
        {"service_id": "yt_view_std", "name": "View Video / Shorts YouTube", "goal": "view", "base_qty": 1000, "unit_pack_vnd": 32_000, "tier": "stable", "warranty": "An toàn bật kiếm tiền", "slug": "tang-view-tiktok"},
        {"service_id": "yt_like_std", "name": "Like Video YouTube Ổn Định", "goal": "like", "base_qty": 300, "unit_pack_vnd": 18_000, "tier": "fast", "warranty": "Ổn định", "slug": "tang-view-tiktok"},
        {"service_id": "yt_cmt_vi", "name": "Bình Luận Video YouTube", "goal": "comment", "base_qty": 15, "unit_pack_vnd": 24_000, "tier": "stable", "warranty": "Nội dung tự soạn", "slug": "tang-view-tiktok"},
    ],
    "facebook": [
        {"service_id": "fb_fl_std", "name": "Follow Trang Cá Nhân / Fanpage FB", "goal": "follow", "base_qty": 500, "unit_pack_vnd": 28_000, "tier": "fast", "warranty": "Tỷ lệ tụt thấp", "slug": "tang-like-facebook"},
        {"service_id": "fb_fl_bh", "name": "Follow Fanpage FB Bảo Hành 30 Ngày", "goal": "follow", "base_qty": 500, "unit_pack_vnd": 42_000, "tier": "stable", "warranty": "Bảo hành 30 ngày", "slug": "tang-like-facebook"},
        {"service_id": "fb_like_post", "name": "Like Bài Viết / Cảm Xúc Facebook", "goal": "like", "base_qty": 500, "unit_pack_vnd": 14_000, "tier": "fast", "warranty": "Lên nhanh", "slug": "tang-like-facebook"},
        {"service_id": "fb_view_reels", "name": "View Video / Reels Facebook", "goal": "view", "base_qty": 5000, "unit_pack_vnd": 16_000, "tier": "fast", "warranty": "Ổn định", "slug": "tang-like-facebook"},
        {"service_id": "fb_cmt_seeding", "name": "Bình Luận Seeding Bài Viết FB", "goal": "comment", "base_qty": 20, "unit_pack_vnd": 20_000, "tier": "stable", "warranty": "Nội dung tự soạn", "slug": "tang-like-facebook"},
    ],
}

_GEMINI_COMBO_EXPLAIN_SCHEMA: dict[str, Any] = {
    "type": "OBJECT",
    "properties": {
        "explanations": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "comboId": {"type": "STRING"},
                    "explanation": {"type": "STRING"},
                    "runOrder": {"type": "STRING"},
                },
                "required": ["comboId", "explanation", "runOrder"],
            },
        }
    },
    "required": ["explanations"],
}


def normalize_combo_inputs(raw: dict[str, Any]) -> tuple[dict[str, Any] | None, str | None]:
    """Validate and normalize form inputs for the budget combo builder."""
    try:
        budget = int(float(str(raw.get("budget") or raw.get("budget_vnd") or 0).replace(".", "").replace(",", "").strip()))
    except (TypeError, ValueError):
        return None, "Ngân sách không hợp lệ."

    if budget < MIN_BUDGET_VND or budget > MAX_BUDGET_VND:
        return None, f"Ngân sách phải nằm trong khoảng {format_currency_vnd(MIN_BUDGET_VND)} – {format_currency_vnd(MAX_BUDGET_VND)}."

    raw_plat = str(raw.get("platform") or "tiktok").strip().lower()
    platform = PLATFORM_ALIASES.get(raw_plat)
    if not platform:
        return None, "Nền tảng chưa hỗ trợ. Vui lòng chọn TikTok, Instagram, YouTube hoặc Facebook."

    raw_goal = str(raw.get("goal") or "follow").strip().lower()
    goal = GOAL_ALIASES.get(raw_goal)
    if not goal:
        return None, "Mục tiêu chưa hỗ trợ. Vui lòng chọn Follow, Like, View hoặc Bình luận."

    raw_tf = str(raw.get("timeframe") or "natural").strip().lower()
    timeframe = raw_tf if raw_tf in TIMEFRAME_META else "natural"

    return {
        "budget_vnd": budget,
        "platform": platform,
        "goal": goal,
        "timeframe": timeframe,
    }, None


def load_platform_packages(platform: str, cfg: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """Build sanitized package pool for the chosen platform from live catalog + reference fallback."""
    resolved_cfg = _resolve_cfg(cfg)
    pool: list[dict[str, Any]] = []
    covered_goals: set[str] = set()

    # 1. Pull live pricing rows from catalog_registry landings matching this platform
    landings = get_service_landing_configs(cfg=resolved_cfg)
    if isinstance(landings, dict):
        for slug, landing in landings.items():
            if str(landing.get("platform") or "").strip().lower() != platform:
                continue
            action = str(landing.get("action") or "").strip().lower()
            mapped_goal = GOAL_ALIASES.get(action)
            if not mapped_goal:
                continue
            for idx, row in enumerate(landing.get("pricing_rows") or []):
                if not isinstance(row, dict):
                    continue
                total = int(row.get("sample_total") or 0)
                qty = int(row.get("sample_qty") or 0)
                if total < 1000 or qty <= 0:
                    continue
                # Normalize base chunk so even 50k budgets have granular choices
                base_qty = qty
                unit_pack_vnd = total
                if unit_pack_vnd > 45_000 and base_qty >= 1000:
                    base_qty = max(100, base_qty // 2)
                    unit_pack_vnd = max(1000, int(round(unit_pack_vnd / 2 / 1000) * 1000))
                warranty_txt = str(row.get("warranty") or row.get("badge") or "Ổn định").strip()
                is_stable = ("bảo hành" in warranty_txt.lower()) or ("khuyên" in warranty_txt.lower())
                pool.append(
                    {
                        "service_id": str(row.get("id") or f"{platform}_{mapped_goal}_{idx}"),
                        "name": str(row.get("name") or f"{GOAL_META[mapped_goal]['label']} {PLATFORM_META[platform]['label']}").strip(),
                        "goal": mapped_goal,
                        "base_qty": base_qty,
                        "unit_pack_vnd": unit_pack_vnd,
                        "tier": "stable" if is_stable else "fast",
                        "warranty": warranty_txt,
                        "slug": str(slug),
                    }
                )
                covered_goals.add(mapped_goal)

    # 2. Fill remaining goals for this platform from structured DTHub MXH reference tiers
    for ref in _REFERENCE_PACKAGES.get(platform, []):
        if ref["goal"] not in covered_goals or len([p for p in pool if p["goal"] == ref["goal"]]) == 0:
            pool.append(dict(ref))

    return _sanitize_public_obj(pool)


def _expand_variants(packages: list[dict[str, Any]], budget_vnd: int, target_goal: str, timeframe: str) -> list[dict[str, Any]]:
    """Expand packages into discrete quantity choices strictly <= budget_vnd with deterministic utility scores."""
    multipliers = (1, 2, 3, 5, 8, 10, 15, 20, 30, 50)
    variants: list[dict[str, Any]] = []

    for pkg in packages:
        unit_pack_vnd = int(pkg.get("unit_pack_vnd") or 0)
        base_qty = int(pkg.get("base_qty") or 0)
        if unit_pack_vnd < 1000 or base_qty <= 0 or unit_pack_vnd > budget_vnd:
            continue

        is_primary = pkg["goal"] == target_goal
        goal_weight = 3.2 if is_primary else 1.25
        tf_bonus = 0.35 if (
            (timeframe == "fast" and pkg.get("tier") == "fast")
            or (timeframe in ("natural", "steady") and pkg.get("tier") == "stable")
        ) else 0.0

        for mult in multipliers:
            total = unit_pack_vnd * mult
            if total > budget_vnd:
                break
            qty = base_qty * mult
            # Concave utility curve favors primary goal while rewarding balanced supporting packs
            cost_k = total / 1000.0
            score = round((goal_weight + tf_bonus) * (cost_k ** 0.92), 4)
            variants.append(
                {
                    "group": pkg["goal"],
                    "service_id": pkg["service_id"],
                    "name": pkg["name"],
                    "goal": pkg["goal"],
                    "goal_label": GOAL_META[pkg["goal"]]["label"],
                    "unit": GOAL_META[pkg["goal"]]["unit"],
                    "qty": qty,
                    "total_vnd": total,
                    "price_formatted": format_currency_vnd(total),
                    "warranty": pkg.get("warranty") or "",
                    "tier": pkg.get("tier") or "fast",
                    "slug": pkg.get("slug") or "tang-view-tiktok",
                    "score": score,
                    "is_primary": is_primary,
                }
            )
    return variants


def _knapsack_pick(
    variants: list[dict[str, Any]],
    cap_vnd: int,
    *,
    allowed_groups: set[str] | None = None,
    prefer_primary_only: bool = False,
    max_items: int = 4,
) -> list[dict[str, Any]]:
    """Multiple-choice 0/1 Knapsack DP choosing at most 1 variant per goal group with total <= cap_vnd."""
    if cap_vnd < 1000:
        return []

    by_group: dict[str, list[dict[str, Any]]] = {}
    for v in variants:
        if v["total_vnd"] > cap_vnd:
            continue
        if allowed_groups is not None and v["group"] not in allowed_groups:
            continue
        if prefer_primary_only and not v["is_primary"]:
            continue
        by_group.setdefault(v["group"], []).append(v)

    if not by_group:
        return []

    # Sort groups so primary goal comes first, then trim per-group candidates to keep DP instant (<2ms)
    groups = sorted(by_group.keys(), key=lambda g: (0 if any(v["is_primary"] for v in by_group[g]) else 1, g))
    cap_k = cap_vnd // 1000

    # DP state: cost_k -> (best_score, chosen_items_tuple)
    dp: dict[int, tuple[float, tuple[dict[str, Any], ...]]] = {0: (0.0, ())}
    for g in groups:
        # Keep top 14 distinct price points per group
        best_by_price: dict[int, dict[str, Any]] = {}
        for item in by_group[g]:
            ck = item["total_vnd"] // 1000
            if ck <= 0 or ck > cap_k:
                continue
            prev = best_by_price.get(ck)
            if prev is None or item["score"] > prev["score"]:
                best_by_price[ck] = item
        choices = sorted(best_by_price.values(), key=lambda x: x["total_vnd"])
        if len(choices) > 14:
            step = max(1, len(choices) // 14)
            choices = choices[::step] + [choices[-1]]

        next_dp = dict(dp)
        for cur_cost, (cur_score, cur_items) in dp.items():
            if len(cur_items) >= max_items:
                continue
            for cand in choices:
                ck = cand["total_vnd"] // 1000
                nc = cur_cost + ck
                if nc > cap_k:
                    continue
                ns = cur_score + cand["score"]
                prev_best = next_dp.get(nc)
                if prev_best is None or ns > prev_best[0]:
                    next_dp[nc] = (ns, cur_items + (cand,))
        dp = next_dp

    # Prefer states containing at least one primary goal item if available
    candidates = [
        (score, items)
        for cost_k, (score, items) in dp.items()
        if items and cost_k * 1000 <= cap_vnd
    ]
    if not candidates:
        return []

    primary_candidates = [(s, its) for s, its in candidates if any(i["is_primary"] for i in its)]
    best_pool = primary_candidates if primary_candidates else candidates
    best_items = list(max(best_pool, key=lambda x: (x[0], sum(i["total_vnd"] for i in x[1])))[1])
    # Order primary goal first, then by price desc
    best_items.sort(key=lambda i: (0 if i["is_primary"] else 1, -i["total_vnd"]))
    return best_items


def solve_budget_combos(
    *,
    budget_vnd: int,
    platform: str,
    goal: str,
    timeframe: str,
    cfg: dict[str, Any] | None = None,
) -> tuple[list[dict[str, Any]], str]:
    """Step 1 (Pure Code, ZERO AI): Build 2–3 optimal combos strictly <= budget_vnd."""
    packages = load_platform_packages(platform, cfg=cfg)
    pool_hash = compute_input_hash("combo_pool", packages)[:12]
    variants = _expand_variants(packages, budget_vnd, goal, timeframe)

    all_goals = {v["group"] for v in variants}
    support_order = [g for g in ("view", "like", "follow", "comment") if g != goal and g in all_goals]

    specs = [
        (
            "combo_saving",
            "Combo Tiết Kiệm",
            "Tập trung mục tiêu chính",
            max(10_000, int((budget_vnd * 0.65) // 1000 * 1000)),
            {goal},
            True,
            2,
        ),
        (
            "combo_balanced",
            "Combo Cân Bằng",
            "Khuyên dùng • Tự nhiên",
            max(10_000, int((budget_vnd * 0.90) // 1000 * 1000)),
            {goal, *support_order[:2]},
            False,
            3,
        ),
        (
            "combo_max",
            "Combo Đẩy Mạnh",
            "Tối ưu trọn ngân sách",
            budget_vnd,
            all_goals,
            False,
            4,
        ),
    ]

    combos: list[dict[str, Any]] = []
    seen_sigs: set[tuple[tuple[str, int], ...]] = set()

    for cid, title, badge, cap, grp_set, prim_only, max_it in specs:
        eff_cap = min(cap, budget_vnd)
        picked = _knapsack_pick(
            variants,
            eff_cap,
            allowed_groups=grp_set,
            prefer_primary_only=prim_only,
            max_items=max_it,
        )
        if not picked:
            picked = _knapsack_pick(variants, budget_vnd, allowed_groups=all_goals, max_items=max_it)
        if not picked:
            continue

        total_vnd = sum(int(i["total_vnd"]) for i in picked)
        # Hard mathematical invariant: NEVER exceed user budget
        if total_vnd > budget_vnd:
            continue

        sig = tuple(sorted((str(i["service_id"]), int(i["qty"])) for i in picked))
        if sig in seen_sigs:
            continue
        seen_sigs.add(sig)

        combos.append(
            {
                "id": cid,
                "title": title,
                "badge": badge,
                "platform": platform,
                "platform_label": PLATFORM_META[platform]["label"],
                "goal": goal,
                "goal_label": GOAL_META[goal]["label"],
                "timeframe": timeframe,
                "timeframe_label": TIMEFRAME_META[timeframe],
                "total_vnd": total_vnd,
                "total_formatted": format_currency_vnd(total_vnd),
                "remaining_vnd": budget_vnd - total_vnd,
                "remaining_formatted": format_currency_vnd(budget_vnd - total_vnd),
                "items": [
                    {
                        "service_id": i["service_id"],
                        "name": i["name"],
                        "goal": i["goal"],
                        "goal_label": i["goal_label"],
                        "qty": i["qty"],
                        "unit": i["unit"],
                        "total_vnd": i["total_vnd"],
                        "price_formatted": i["price_formatted"],
                        "warranty": i["warranty"],
                        "slug": i["slug"],
                    }
                    for i in picked
                ],
                "ai_explanation": None,
                "ai_run_order": None,
            }
        )

    # Guarantee at least 2 distinct combos when budget allows multiple single-item options
    if len(combos) < 2 and len(variants) >= 2:
        for alt in sorted(variants, key=lambda v: (0 if v["is_primary"] else 1, -v["total_vnd"])):
            if alt["total_vnd"] > budget_vnd:
                continue
            sig = ((str(alt["service_id"]), int(alt["qty"])),)
            if sig in seen_sigs:
                continue
            seen_sigs.add(sig)
            combos.append(
                {
                    "id": f"combo_alt_{len(combos) + 1}",
                    "title": "Combo Bổ Sung",
                    "badge": "Gọn nhẹ",
                    "platform": platform,
                    "platform_label": PLATFORM_META[platform]["label"],
                    "goal": goal,
                    "goal_label": GOAL_META[goal]["label"],
                    "timeframe": timeframe,
                    "timeframe_label": TIMEFRAME_META[timeframe],
                    "total_vnd": alt["total_vnd"],
                    "total_formatted": format_currency_vnd(alt["total_vnd"]),
                    "remaining_vnd": budget_vnd - alt["total_vnd"],
                    "remaining_formatted": format_currency_vnd(budget_vnd - alt["total_vnd"]),
                    "items": [
                        {
                            "service_id": alt["service_id"],
                            "name": alt["name"],
                            "goal": alt["goal"],
                            "goal_label": alt["goal_label"],
                            "qty": alt["qty"],
                            "unit": alt["unit"],
                            "total_vnd": alt["total_vnd"],
                            "price_formatted": alt["price_formatted"],
                            "warranty": alt["warranty"],
                            "slug": alt["slug"],
                        }
                    ],
                    "ai_explanation": None,
                    "ai_run_order": None,
                }
            )
            if len(combos) >= 3:
                break

    combos.sort(key=lambda c: c["total_vnd"])
    return combos[:3], pool_hash


def _trim_words(text: str, max_words: int) -> str:
    cleaned = re.sub(r"\s+", " ", str(text or "")).strip()
    if not cleaned:
        return ""
    words = cleaned.split(" ")
    if len(words) <= max_words:
        return cleaned
    out = " ".join(words[:max_words]).rstrip(",;:")
    return out if out.endswith((".", "!", "?")) else out + "."


def enrich_combos_with_ai(
    combos: list[dict[str, Any]],
    *,
    budget_vnd: int,
    platform: str,
    goal: str,
    timeframe: str,
    http_post: Callable[[str, dict[str, str], dict[str, Any], float], dict[str, Any]] | None = None,
) -> tuple[list[dict[str, Any]], str, str]:
    """Step 2 (AI ONLY for explanation + run order <= 100 words/combo). Graceful fallback on ANY error."""
    provider_cfg = get_combo_ai_provider_config()
    if provider_cfg["provider"] == "storage_error":
        return combos, "error", provider_cfg["model"]
    if provider_cfg["provider"] not in ("gemini", "openai") or not provider_cfg["api_key"]:
        return combos, "unconfigured", provider_cfg["model"]

    compact_combos = [
        {
            "comboId": c["id"],
            "title": c["title"],
            "total": c["total_formatted"],
            "items": [f"{it['name']} x{it['qty']} ({it['price_formatted']})" for it in c["items"]],
        }
        for c in combos
    ]

    system_prompt = (
        "Bạn là chuyên gia tối ưu tăng trưởng MXH tại DTHub.\n"
        "NHIỆM VỤ: Chỉ viết lời giải thích ngắn và thứ tự chạy (làm gì trước, làm gì sau) cho từng combo đã chốt sẵn.\n"
        "QUY TẮC BẮT BUỘC:\n"
        "1. KHÔNG đổi giá, KHÔNG thêm/bớt gói, KHÔNG hứa giảm giá.\n"
        "2. Với MỖI combo, tổng số từ của explanation + runOrder KHÔNG vượt quá 100 từ.\n"
        "3. Viết bằng tiếng Việt có dấu tự nhiên, xưng \"mình\", gọi khách là \"bạn\".\n"
        "4. Trả về DUY NHẤT JSON: {\"explanations\": [{\"comboId\": string, \"explanation\": string, \"runOrder\": string}]}."
    )
    user_payload = json.dumps(
        {
            "budget": format_currency_vnd(budget_vnd),
            "platform": PLATFORM_META[platform]["label"],
            "goal": GOAL_META[goal]["label"],
            "timeframe": TIMEFRAME_META[timeframe],
            "combos": compact_combos,
        },
        ensure_ascii=False,
    )

    try:
        parsed = call_llm_structured_json(
            provider=provider_cfg["provider"],
            api_key=provider_cfg["api_key"],
            model=provider_cfg["model"],
            system_prompt=system_prompt,
            messages=[{"role": "user", "content": user_payload}],
            json_schema=_GEMINI_COMBO_EXPLAIN_SCHEMA,
            http_post=http_post,
        )
    except Exception:
        # Strict acceptance guarantee: AI error still returns full combos (only missing explanation)
        return combos, "error", provider_cfg["model"]

    raw_list = parsed.get("explanations") if isinstance(parsed, dict) else None
    if not isinstance(raw_list, list):
        return combos, "error", provider_cfg["model"]

    by_id: dict[str, dict[str, Any]] = {}
    for entry in raw_list:
        if isinstance(entry, dict) and entry.get("comboId"):
            by_id[str(entry["comboId"])] = entry

    matched_any = False
    for combo in combos:
        info = by_id.get(combo["id"])
        if not info:
            continue
        exp = _trim_words(str(info.get("explanation") or ""), 60)
        order = _trim_words(str(info.get("runOrder") or ""), 40)
        # Enforce combined <= 100 words strictly
        combined_words = len((exp + " " + order).split())
        if combined_words > MAX_EXPLANATION_WORDS:
            rem = max(15, MAX_EXPLANATION_WORDS - len(exp.split()))
            order = _trim_words(order, rem)
        if exp or order:
            combo["ai_explanation"] = exp or None
            combo["ai_run_order"] = order or None
            matched_any = True

    return combos, ("ok" if matched_any else "error"), provider_cfg["model"]


def build_combo_recommendations(
    raw_inputs: dict[str, Any],
    *,
    client_key: str = "127.0.0.1",
    cfg: dict[str, Any] | None = None,
    http_post: Callable[[str, dict[str, str], dict[str, Any], float], dict[str, Any]] | None = None,
    rate_limiter: InMemoryRateLimiter | None = None,
    cache: InMemoryHashCache | None = None,
) -> tuple[dict[str, Any], int]:
    """Full pipeline: Validate -> Rate Limit -> Hash Cache -> Step 1 Knapsack -> Step 2 AI Explainer."""
    params, err = normalize_combo_inputs(raw_inputs)
    if err or not params:
        return {"ok": False, "error": err or "Dữ liệu không hợp lệ."}, 400

    limiter = rate_limiter or COMBO_RATE_LIMITER
    limit_per_min = int(os.environ.get("AI_RATE_LIMIT_PER_MIN") or 12)
    allowed, retry_after = limiter.check_and_consume(client_key, limit=limit_per_min)
    if not allowed:
        return {
            "ok": False,
            "error": f"Bạn đang tạo combo quá nhanh. Vui lòng thử lại sau {retry_after} giây.",
            "retry_after": retry_after,
        }, 429

    # Step 1: Deterministic Knapsack (pure code, zero AI)
    combos, pool_hash = solve_budget_combos(
        budget_vnd=params["budget_vnd"],
        platform=params["platform"],
        goal=params["goal"],
        timeframe=params["timeframe"],
        cfg=cfg,
    )

    provider_cfg = get_combo_ai_provider_config()
    cache_store = cache or COMBO_CACHE
    cache_key = compute_input_hash(
        "ai_combo_v1",
        {
            **params,
            "pool_hash": pool_hash,
            "provider": provider_cfg["provider"],
            "model": provider_cfg["model"],
            "config_fingerprint": compute_input_hash("ai-provider-cache", provider_cfg["api_key"]),
        },
    )
    cached_val = cache_store.get(cache_key)
    if isinstance(cached_val, dict):
        return {**cached_val, "cached": True}, 200

    # Step 2: Optional AI explanation + execution order (never fails the combo list)
    combos, ai_status, used_model = enrich_combos_with_ai(
        combos,
        budget_vnd=params["budget_vnd"],
        platform=params["platform"],
        goal=params["goal"],
        timeframe=params["timeframe"],
        http_post=http_post,
    )

    payload = {
        "ok": True,
        "inputs": {
            **params,
            "budget_formatted": format_currency_vnd(params["budget_vnd"]),
            "platform_label": PLATFORM_META[params["platform"]]["label"],
            "goal_label": GOAL_META[params["goal"]]["label"],
            "timeframe_label": TIMEFRAME_META[params["timeframe"]],
        },
        "combos": combos,
        "ai_status": ai_status,
        "model": used_model,
        "cached": False,
    }
    # Cache successful results (and don't lock transient AI errors into cache for 10 min)
    if ai_status != "error":
        cache_store.set(cache_key, payload)
    return payload, 200
