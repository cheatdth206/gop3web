"""Phase 17A — Track 1D: Public Storefront Conversion Boost endpoints.

Exposes strictly public, Edge-cacheable, zero-PII endpoints:
- GET /api/public/trending-packages : Top 5 most purchased packages in last 24h (auto-fallback 7d)
- GET /api/public/bundles           : Active ServiceBundle combos (sanitized, no partner/cost fields)
"""

from __future__ import annotations

import json
import re
import threading
import time
from typing import Any

from flask import Blueprint, jsonify, request

import models

storefront_boost_bp = Blueprint("storefront_boost", __name__)

_STOREFRONT_BOOST_TTL_SEC = 45.0
_STOREFRONT_BOOST_CACHE_LOCK = threading.Lock()
_STOREFRONT_BOOST_CACHE: dict[tuple, tuple[float, dict]] = {}


def invalidate_storefront_boost_cache() -> None:
    """Clear in-memory 45s TTL cache for trending packages and active bundles."""
    with _STOREFRONT_BOOST_CACHE_LOCK:
        _STOREFRONT_BOOST_CACHE.clear()


def _cache_key(slot: str) -> tuple:
    eng = getattr(models, "engine", None)
    return (slot, id(eng), str(getattr(eng, "url", "")))


def _is_fresh_bypass() -> bool:
    try:
        return str(request.args.get("fresh") or request.args.get("nocache") or "").strip().lower() in ("1", "true", "yes")
    except RuntimeError:
        return False


def _get_cached_payload(slot: str) -> dict | None:
    if _is_fresh_bypass():
        return None
    key = _cache_key(slot)
    now_mono = time.monotonic()
    with _STOREFRONT_BOOST_CACHE_LOCK:
        hit = _STOREFRONT_BOOST_CACHE.get(key)
        if hit and (now_mono - hit[0]) < _STOREFRONT_BOOST_TTL_SEC:
            return hit[1]
    return None


def _set_cached_payload(slot: str, payload: dict) -> None:
    key = _cache_key(slot)
    now_mono = time.monotonic()
    with _STOREFRONT_BOOST_CACHE_LOCK:
        if len(_STOREFRONT_BOOST_CACHE) > 32:
            expired = [k for k, (ts, _) in _STOREFRONT_BOOST_CACHE.items() if (now_mono - ts) >= _STOREFRONT_BOOST_TTL_SEC]
            for k in expired:
                _STOREFRONT_BOOST_CACHE.pop(k, None)
        _STOREFRONT_BOOST_CACHE[key] = (now_mono, payload)

_PAID_STATUSES = ("PAID", "PROCESSING", "COMPLETED", "DONE")

# Strip internal upstream provider/vendor identifiers & accidental phone numbers from public payloads
_PROVIDER_TOKEN_RE = re.compile(
    r"\b(?:autonhanh|auto\s*nhanh|tangtim|tang\s*tim|tikwm|followhot|thueapibank)\b",
    re.IGNORECASE,
)
_VN_PHONE_RE = re.compile(r"(?<!\d)(?:\+?84|0)[35789]\d{8}(?!\d)")
_MULTI_SPACE_RE = re.compile(r"\s+")
_NOISE_PKG_KEYWORDS = ("test", "nháp", "demo", "sample")


def _is_noise_or_draft_text(raw: Any) -> bool:
    low = str(raw or "").strip().lower()
    if not low:
        return False
    return any(kw in low for kw in _NOISE_PKG_KEYWORDS)


def _is_explicitly_false(val: Any) -> bool:
    if val is False:
        return True
    if isinstance(val, (int, float)) and not isinstance(val, bool) and val == 0:
        return True
    if isinstance(val, str) and val.strip().lower() in ("false", "0", "no", "off", "disabled", "inactive"):
        return True
    return False


def _is_item_marked_inactive(entry: dict) -> bool:
    for flag_key in ("is_active", "enabled", "active", "available"):
        if flag_key in entry and _is_explicitly_false(entry.get(flag_key)):
            return True
    return False


def _load_inactive_catalog_state(db) -> tuple[set[str], set[tuple[str, str]], set[str]]:
    """Collect disabled service keys and explicitly inactive package IDs/names from DB & config."""
    disabled_services: set[str] = set()
    inactive_pkg_keys: set[tuple[str, str]] = set()
    inactive_pkg_names: set[str] = set()

    try:
        for row in db.query(models.ServiceConfig).all():
            skey = _normalize_service_type(getattr(row, "service_key", ""))
            if skey and getattr(row, "is_active", True) is False:
                disabled_services.add(skey)
    except Exception:
        try:
            db.rollback()
        except Exception:
            pass

    cfg_data: dict = {}
    try:
        from config_manager import config_manager
        raw_cfg = config_manager.get_data()
        if isinstance(raw_cfg, dict):
            cfg_data = raw_cfg
    except Exception:
        cfg_data = {}

    svc_enabled = cfg_data.get("services_enabled")
    if isinstance(svc_enabled, dict):
        for k, v in svc_enabled.items():
            if _is_explicitly_false(v):
                disabled_services.add(_normalize_service_type(k))

    def _record_inactive_entry(stype: str, pkg_id: Any, entry: Any) -> None:
        if not isinstance(entry, dict) or not _is_item_marked_inactive(entry):
            return
        pid = _sanitize_public_text(pkg_id or entry.get("id") or entry.get("package_id") or "", "").strip().lower()
        pname = _sanitize_public_text(entry.get("name") or entry.get("package_name") or entry.get("title") or "", "").strip().lower()
        if pid:
            inactive_pkg_keys.add((stype, pid))
        if pname:
            inactive_pkg_keys.add((stype, pname))
            inactive_pkg_names.add(pname)

    for cfg_key, stype in (
        ("hotlike_services", "hotlike"),
        ("locket_packages", "locket"),
        ("chungsuc_packages", "chungsuc"),
        ("mxh_services", "mxh"),
    ):
        block = cfg_data.get(cfg_key)
        if isinstance(block, dict):
            for k, v in block.items():
                _record_inactive_entry(stype, k, v)
        elif isinstance(block, list):
            for item in block:
                if isinstance(item, dict):
                    _record_inactive_entry(stype, item.get("id") or item.get("service_id") or item.get("key"), item)

    prem_block = cfg_data.get("premium_services")
    if isinstance(prem_block, dict):
        platforms = prem_block.get("platforms") if isinstance(prem_block.get("platforms"), dict) else prem_block
        if isinstance(platforms, dict):
            for plat_key, plat_val in platforms.items():
                if not isinstance(plat_val, dict):
                    continue
                plat_inactive = _is_item_marked_inactive(plat_val)
                pkgs = plat_val.get("packages")
                if isinstance(pkgs, list):
                    for pkg in pkgs:
                        if isinstance(pkg, dict) and (plat_inactive or _is_item_marked_inactive(pkg)):
                            pid = _sanitize_public_text(pkg.get("id") or pkg.get("package_id") or plat_key, "").strip().lower()
                            pname = _sanitize_public_text(pkg.get("name") or pkg.get("title") or "", "").strip().lower()
                            if pid:
                                inactive_pkg_keys.add(("premium", pid))
                            if pname:
                                inactive_pkg_keys.add(("premium", pname))
                                inactive_pkg_names.add(pname)

    return disabled_services, inactive_pkg_keys, inactive_pkg_names


def _get_flagship_backfill_candidates(db, disabled_services: set[str]) -> list[dict]:
    """Return active, sanitized flagship packages currently sold on DTHub for smart top-up to 5."""
    candidates: list[dict] = []
    try:
        from services import bundle_service
        catalog = bundle_service.get_unified_bundle_catalog(db=db)
    except Exception:
        catalog = {}

    if isinstance(catalog, dict):
        # Diversify first across core storefronts, then remaining active items
        buckets_order = ("hotlike", "locket", "mxh", "chungsuc", "premium")
        bucket_lists: list[list[dict]] = []
        for bkey in buckets_order:
            stype_norm = _normalize_service_type(bkey)
            if stype_norm in disabled_services:
                continue
            raw_list = catalog.get(bkey)
            if isinstance(raw_list, list) and raw_list:
                bucket_lists.append(raw_list)

        max_len = max((len(lst) for lst in bucket_lists), default=0)
        interleaved: list[dict] = []
        for idx in range(min(max_len, 12)):
            for lst in bucket_lists:
                if idx < len(lst) and isinstance(lst[idx], dict):
                    interleaved.append(lst[idx])

        for item in interleaved:
            stype = _normalize_service_type(item.get("service_type"))
            if stype in disabled_services:
                continue
            raw_id = str(item.get("package_id") or item.get("package_type") or "").strip()
            raw_name = str(item.get("package_name") or item.get("name") or "").strip()
            if _is_noise_or_draft_text(raw_id) or _is_noise_or_draft_text(raw_name):
                continue
            safe_id = _sanitize_public_text(raw_id, "")
            safe_name = _sanitize_public_text(raw_name, fallback=_default_package_label(stype))
            if _is_noise_or_draft_text(safe_id) or _is_noise_or_draft_text(safe_name):
                continue
            price = int(item.get("default_line_price") or item.get("unit_price") or 0)
            if price <= 0:
                continue
            pkg_key = (safe_id or safe_name or stype).strip().lower()
            plat = _detect_platform(stype, safe_name, {"platform": item.get("platform_key") or item.get("platform") or ""})
            candidates.append(
                {
                    "service_type": stype,
                    "package_id": safe_id or pkg_key,
                    "package_name": safe_name,
                    "pkg_key": pkg_key,
                    "order_count": 0,
                    "sample_price": price,
                    "sample_price_formatted": models.format_currency_vnd(price),
                    "target_tab": _service_to_target_tab(stype),
                    "platform": plat,
                }
            )

    # Static clean fallback definitions if runtime catalog has fewer than 5 active items
    static_defaults = (
        ("hotlike", "fire", "Hot Lửa Liên Quân", 20000, "lienquan"),
        ("locket", "locket_gold_vip", "Nâng Cấp Locket Gold Vĩnh Viễn", 30000, "locket"),
        ("mxh", "tiktok_tim_vip", "Tăng Tim Video TikTok Nhanh", 15000, "tiktok"),
        ("chungsuc", "chungsuc_10", "Chung Sức Liên Quân Siêu Tốc", 15000, "lienquan"),
        ("mxh", "fb_like_post", "Tăng Like Bài Viết Facebook", 15000, "facebook"),
        ("premium", "youtube_premium_1m", "YouTube Premium Chính Chủ", 45000, "premium"),
    )
    for stype, pid, pname, price, plat in static_defaults:
        if stype in disabled_services:
            continue
        candidates.append(
            {
                "service_type": stype,
                "package_id": pid,
                "package_name": pname,
                "pkg_key": pid.lower(),
                "order_count": 0,
                "sample_price": price,
                "sample_price_formatted": models.format_currency_vnd(price),
                "target_tab": _service_to_target_tab(stype),
                "platform": plat,
            }
        )

    return candidates

_PLATFORM_KEYWORDS = (
    ("tiktok", ("tiktok", "tik tok", "douyin")),
    ("facebook", ("facebook", "fb ", " fb", "fanpage", "reels fb")),
    ("instagram", ("instagram", "insta", " ig ", "ig ")),
    ("youtube", ("youtube", "ytb", "shorts")),
    ("threads", ("threads",)),
    ("twitter", ("twitter", "x.com")),
    ("telegram", ("telegram", "tele ")),
    ("shopee", ("shopee",)),
)


def _sanitize_public_text(raw: Any, fallback: str = "") -> str:
    text = str(raw or "").strip()
    if not text:
        return fallback
    text = _PROVIDER_TOKEN_RE.sub("", text)
    text = _VN_PHONE_RE.sub("", text)
    # Clean dangling separators left behind after stripping tokens
    text = re.sub(r"\(\s*\)|\[\s*\]", "", text)
    text = re.sub(r"\s*[-|/·]+\s*$", "", text)
    text = re.sub(r"^\s*[-|/·]+\s*", "", text)
    text = _MULTI_SPACE_RE.sub(" ", text).strip()
    return text or fallback


def _parse_extra_dict(raw_extra: Any) -> dict:
    if isinstance(raw_extra, dict):
        return raw_extra
    if not raw_extra:
        return {}
    try:
        parsed = json.loads(raw_extra)
        return parsed if isinstance(parsed, dict) else {}
    except Exception:
        return {}


def _is_giftcode_or_free_order(order_id: Any, amount: Any, extra: dict) -> bool:
    oid_upper = str(order_id or "").strip().upper()
    if oid_upper.startswith("GC"):
        return True
    try:
        amt = int(amount or 0)
    except Exception:
        amt = 0
    if amt <= 0:
        return True
    if extra.get("is_giftcode") or extra.get("gift_code_id") or extra.get("giftcode_code"):
        return True
    if str(extra.get("order_source") or "").strip().lower() == "giftcode":
        return True
    return False


def _normalize_service_type(raw_service: Any) -> str:
    s = str(raw_service or "").strip().lower()
    if s in ("hotlike", "tanghot", "hot_like", "tang_hot"):
        return "hotlike"
    if s in ("chungsuc", "chung_suc"):
        return "chungsuc"
    if s in ("locket", "locket_gold"):
        return "locket"
    if s in ("premium", "market", "cho_premium"):
        return "premium"
    if s in ("mxh", "smm", "social", "tangtim"):
        return "mxh"
    return s or "mxh"


def _service_to_target_tab(service_type: str) -> str:
    if service_type in ("hotlike", "chungsuc", "locket", "mxh", "premium"):
        return service_type
    return "mxh"


def _default_package_label(service_type: str) -> str:
    labels = {
        "hotlike": "Tăng Độ Hot Liên Quân",
        "chungsuc": "Chung Sức Liên Quân",
        "locket": "Nâng Cấp Locket Gold",
        "mxh": "Tăng Tương Tác MXH",
        "premium": "Tài Khoản Premium",
    }
    return labels.get(service_type, "Dịch Vụ DTH")


_FRIENDLY_PKG_ID_LABELS: dict[tuple[str, str], str] = {
    ("hotlike", "fire"): "Hot Lửa Liên Quân",
    ("hotlike", "moment"): "Hot Khoảnh Khắc Liên Quân",
    ("hotlike", "flower"): "Hot Hoa Liên Quân",
    ("hotlike", "hoa"): "Hot Hoa Liên Quân",
    ("hotlike", "chicken"): "Hot Gà Liên Quân",
    ("hotlike", "ga"): "Hot Gà Liên Quân",
    ("hotlike", "gold"): "Hot Vàng Liên Quân",
    ("hotlike", "vang"): "Hot Vàng Liên Quân",
    ("locket", "with_dns"): "Locket Gold + Chặn Thu Hồi",
    ("locket", "no_dns"): "Nâng Cấp Locket Gold",
    ("locket", "standard"): "Nâng Cấp Locket Gold",
    ("locket", "vip"): "Locket Gold Vĩnh Viễn",
}


def _resolve_friendly_pkg_name(stype: str, raw_pkg_name: str, safe_pkg_id: str) -> str:
    clean_name = _sanitize_public_text(raw_pkg_name, "")
    if clean_name and clean_name.lower() not in {k[1] for k in _FRIENDLY_PKG_ID_LABELS}:
        return clean_name
    lookup_key = (stype, (clean_name or safe_pkg_id).strip().lower())
    if lookup_key in _FRIENDLY_PKG_ID_LABELS:
        return _FRIENDLY_PKG_ID_LABELS[lookup_key]
    return clean_name or _sanitize_public_text(safe_pkg_id, "") or _default_package_label(stype)


def _detect_platform(service_type: str, package_name: str, extra: dict) -> str:
    if service_type == "locket":
        return "locket"
    if service_type in ("hotlike", "chungsuc"):
        return "lienquan"
    if service_type == "premium":
        return "premium"
    raw_plat = str(
        extra.get("platform")
        or extra.get("mxh_platform")
        or extra.get("social_platform")
        or ""
    ).strip().lower()
    if raw_plat:
        for plat_key, keywords in _PLATFORM_KEYWORDS:
            if raw_plat == plat_key or any(k.strip() in raw_plat for k in keywords):
                return plat_key
    hay = f" {package_name.lower()} "
    for plat_key, keywords in _PLATFORM_KEYWORDS:
        if any(k in hay for k in keywords):
            return plat_key
    return ""


def _aggregate_trending(rows: list, cutoff_ms: int, limit: int | None = 5) -> list[dict]:
    buckets: dict[tuple[str, str], dict] = {}
    for row in rows:
        ts_ms = row["ts_ms"]
        if ts_ms < cutoff_ms:
            continue
        key = (row["service_type"], row["pkg_key"])
        entry = buckets.get(key)
        if entry is None:
            buckets[key] = {
                "service_type": row["service_type"],
                "package_id": row["package_id"],
                "package_name": row["package_name"],
                "pkg_key": row["pkg_key"],
                "order_count": 1,
                "sample_price": row["amount"],
                "target_tab": row["target_tab"],
                "platform": row["platform"],
                "_latest_ts_ms": ts_ms,
            }
        else:
            entry["order_count"] += 1
            if ts_ms >= entry["_latest_ts_ms"]:
                entry["_latest_ts_ms"] = ts_ms
                if row["amount"] > 0:
                    entry["sample_price"] = row["amount"]
                if row["package_name"]:
                    entry["package_name"] = row["package_name"]
                if row["platform"] and not entry["platform"]:
                    entry["platform"] = row["platform"]

    ranked = sorted(
        buckets.values(),
        key=lambda item: (-item["order_count"], -item["_latest_ts_ms"], item["package_name"]),
    )
    if limit is not None:
        ranked = ranked[:limit]

    out: list[dict] = []
    for idx, item in enumerate(ranked, start=1):
        price = int(item["sample_price"] or 0)
        out.append(
            {
                "rank": idx,
                "service_type": item["service_type"],
                "package_id": item["package_id"],
                "package_name": item["package_name"],
                "pkg_key": item["pkg_key"],
                "order_count": int(item["order_count"]),
                "sample_price": price,
                "sample_price_formatted": models.format_currency_vnd(price),
                "target_tab": item["target_tab"],
                "platform": item["platform"],
            }
        )
    return out


def get_trending_packages_payload(force_fresh: bool = False) -> dict:
    """Build Top 5 real purchased packages in the last 24h (auto-fallback to 7d + smart active backfill)."""
    if not force_fresh:
        cached = _get_cached_payload("trending_packages")
        if cached is not None:
            return cached

    now_ms = models.now_utc_ms()
    cutoff_24h_ms = now_ms - 24 * 60 * 60 * 1000
    cutoff_7d_ms = now_ms - 7 * 24 * 60 * 60 * 1000

    db = models.SessionLocal()
    try:
        disabled_services, inactive_pkg_keys, inactive_pkg_names = _load_inactive_catalog_state(db)

        raw_rows = (
            db.query(
                models.Order.order_id,
                models.Order.service_type,
                models.Order.package_id,
                models.Order.package_type,
                models.Order.package_name,
                models.Order.amount,
                models.Order.paid_at,
                models.Order.created_at,
                models.Order.extra_data,
            )
            .filter(models.Order.status.in_(_PAID_STATUSES))
            .filter(models.Order.amount > 0)
            .order_by(models.Order.created_at.desc())
            .limit(2500)
            .all()
        )

        normalized_rows: list[dict] = []
        for r in raw_rows:
            extra = _parse_extra_dict(r.extra_data)
            if _is_giftcode_or_free_order(r.order_id, r.amount, extra):
                continue
            if _is_item_marked_inactive(extra) or extra.get("is_test") or extra.get("is_draft"):
                continue

            ts_dt = r.paid_at or r.created_at
            if ts_dt is None:
                continue
            ts_ms = models.to_unix_ms(ts_dt, assume_vn_if_naive=True)
            if not ts_ms or ts_ms < cutoff_7d_ms:
                continue

            stype = _normalize_service_type(r.service_type)
            if stype in disabled_services:
                continue

            raw_pkg_id = str(r.package_id or r.package_type or "").strip()
            raw_pkg_name = str(r.package_name or "").strip()
            if (
                _is_noise_or_draft_text(raw_pkg_id)
                or _is_noise_or_draft_text(raw_pkg_name)
                or _is_noise_or_draft_text(r.package_type)
            ):
                continue

            safe_pkg_id = _sanitize_public_text(raw_pkg_id, "")
            safe_pkg_name = _resolve_friendly_pkg_name(stype, raw_pkg_name, safe_pkg_id)
            if _is_noise_or_draft_text(safe_pkg_id) or _is_noise_or_draft_text(safe_pkg_name):
                continue

            pkg_key = (safe_pkg_id or safe_pkg_name or stype).strip().lower()
            name_low = safe_pkg_name.strip().lower()
            if (
                (stype, pkg_key) in inactive_pkg_keys
                or (safe_pkg_id and (stype, safe_pkg_id.lower()) in inactive_pkg_keys)
                or name_low in inactive_pkg_names
            ):
                continue

            platform = _detect_platform(stype, safe_pkg_name, extra)

            normalized_rows.append(
                {
                    "service_type": stype,
                    "package_id": safe_pkg_id or pkg_key,
                    "package_name": safe_pkg_name,
                    "pkg_key": pkg_key,
                    "amount": int(r.amount or 0),
                    "target_tab": _service_to_target_tab(stype),
                    "platform": platform,
                    "ts_ms": int(ts_ms),
                }
            )

        all_24h = _aggregate_trending(normalized_rows, cutoff_24h_ms, limit=None)
        all_7d = _aggregate_trending(normalized_rows, cutoff_7d_ms, limit=None)

        if len(all_24h) >= 3:
            window = "24h"
            selected = list(all_24h[:5])
        else:
            window = "7d"
            selected = list(all_7d[:5])

        seen_keys: set[tuple[str, str]] = set()
        seen_names: set[tuple[str, str]] = set()
        for it in selected:
            seen_keys.add((it["service_type"], str(it.get("pkg_key") or it["package_id"]).strip().lower()))
            seen_names.add((it["service_type"], str(it["package_name"]).strip().lower()))

        def _try_append_backfill(pool: list[dict]) -> None:
            for cand in pool:
                if len(selected) >= 5:
                    break
                c_stype = cand["service_type"]
                c_key = str(cand.get("pkg_key") or cand.get("package_id") or "").strip().lower()
                c_name = str(cand.get("package_name") or "").strip().lower()
                if not c_name or _is_noise_or_draft_text(c_key) or _is_noise_or_draft_text(c_name):
                    continue
                if (c_stype, c_key) in seen_keys or (c_stype, c_name) in seen_names:
                    continue
                seen_keys.add((c_stype, c_key))
                seen_names.add((c_stype, c_name))
                selected.append(dict(cand))

        if len(selected) < 5 and window == "24h":
            _try_append_backfill(all_7d)
        if len(selected) < 5:
            _try_append_backfill(_get_flagship_backfill_candidates(db, disabled_services))

        items: list[dict] = []
        for idx, it in enumerate(selected[:5], start=1):
            clean_item = {k: v for k, v in it.items() if k != "pkg_key"}
            clean_item["rank"] = idx
            items.append(clean_item)

        payload = {
            "ok": True,
            "success": True,
            "window": window,
            "items": items,
        }
        if not force_fresh:
            _set_cached_payload("trending_packages", payload)
        return payload
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


@storefront_boost_bp.route("/api/public/trending-packages", methods=["GET"])
def public_trending_packages():
    """Return Top 5 real purchased packages in the last 24h (auto-fallback to 7d + smart active backfill)."""
    return jsonify(get_trending_packages_payload(force_fresh=_is_fresh_bypass()))


def _sanitize_public_bundle(raw_bundle: dict) -> dict:
    """Deep-sanitize a public ServiceBundle dict so no internal vendor/cost/PII strings can leak."""
    clean = dict(raw_bundle or {})
    clean["title"] = _sanitize_public_text(clean.get("title"), fallback="Combo Ưu Đãi DTH")
    clean["description"] = _sanitize_public_text(clean.get("description"), fallback="")

    # Provide consistent aliases alongside ServiceBundle.to_public_dict() fields
    savings = int(clean.get("savings") or clean.get("savings_amount") or 0)
    discount_pct = int(clean.get("discount_pct") or clean.get("savings_pct") or 0)
    clean["savings"] = savings
    clean["savings_amount"] = savings
    clean["discount_pct"] = discount_pct
    clean["savings_pct"] = discount_pct

    hidden_keys = {
        "provider",
        "partner",
        "partner_id",
        "partner_name",
        "partner_service_id",
        "partner_cost",
        "cost",
        "cost_amount",
        "cost_price",
        "cost_per_1k",
        "rate",
        "api_url",
        "api_key",
        "upstream",
        "source_provider",
    }
    hidden_prefixes = ("partner_", "provider_", "cost_", "upstream_", "internal_")

    safe_items: list[dict] = []
    for raw_item in clean.get("items") or []:
        if not isinstance(raw_item, dict):
            continue
        item_out: dict[str, Any] = {}
        for k, v in raw_item.items():
            kl = str(k or "").strip().lower()
            if kl in hidden_keys or kl.startswith(hidden_prefixes):
                continue
            if isinstance(v, str):
                item_out[k] = _sanitize_public_text(v, "")
            else:
                item_out[k] = v
        stype = _normalize_service_type(item_out.get("service_type"))
        item_out["service_type"] = stype
        if not item_out.get("package_name"):
            item_out["package_name"] = _default_package_label(stype)
        safe_items.append(item_out)

    clean["items"] = safe_items
    return clean


def get_public_bundles_payload(force_fresh: bool = False) -> dict:
    """Build active ServiceBundle combos sorted by sort_order asc, id desc (zero provider info)."""
    if not force_fresh:
        cached = _get_cached_payload("public_bundles")
        if cached is not None:
            return cached

    db = models.SessionLocal()
    try:
        rows = (
            db.query(models.ServiceBundle)
            .filter(models.ServiceBundle.is_active == True)  # noqa: E712
            .order_by(models.ServiceBundle.sort_order.asc(), models.ServiceBundle.id.desc())
            .all()
        )
        bundles = [_sanitize_public_bundle(row.to_public_dict()) for row in rows]
        payload = {
            "ok": True,
            "success": True,
            "count": len(bundles),
            "bundles": bundles,
            "items": bundles,
        }
        if not force_fresh:
            _set_cached_payload("public_bundles", payload)
        return payload
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


@storefront_boost_bp.route("/api/public/bundles", methods=["GET"])
def public_bundles():
    """Return active ServiceBundle combos sorted by sort_order asc, id desc (zero provider info)."""
    return jsonify(get_public_bundles_payload(force_fresh=_is_fresh_bypass()))
