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


def _aggregate_trending(rows: list, cutoff_ms: int) -> list[dict]:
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
    )[:5]

    out: list[dict] = []
    for idx, item in enumerate(ranked, start=1):
        price = int(item["sample_price"] or 0)
        out.append(
            {
                "rank": idx,
                "service_type": item["service_type"],
                "package_id": item["package_id"],
                "package_name": item["package_name"],
                "order_count": int(item["order_count"]),
                "sample_price": price,
                "sample_price_formatted": models.format_currency_vnd(price),
                "target_tab": item["target_tab"],
                "platform": item["platform"],
            }
        )
    return out


@storefront_boost_bp.route("/api/public/trending-packages", methods=["GET"])
def public_trending_packages():
    """Return Top 5 real purchased packages in the last 24h (auto-fallback to 7d if < 3 items)."""
    cached = _get_cached_payload("trending_packages")
    if cached is not None:
        return jsonify(cached)

    now_ms = models.now_utc_ms()
    cutoff_24h_ms = now_ms - 24 * 60 * 60 * 1000
    cutoff_7d_ms = now_ms - 7 * 24 * 60 * 60 * 1000

    db = models.SessionLocal()
    try:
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

            ts_dt = r.paid_at or r.created_at
            if ts_dt is None:
                continue
            ts_ms = models.to_unix_ms(ts_dt, assume_vn_if_naive=True)
            if not ts_ms or ts_ms < cutoff_7d_ms:
                continue

            stype = _normalize_service_type(r.service_type)
            raw_pkg_id = str(r.package_id or r.package_type or "").strip()
            safe_pkg_id = _sanitize_public_text(raw_pkg_id, "")
            safe_pkg_name = _sanitize_public_text(
                r.package_name or safe_pkg_id,
                fallback=_default_package_label(stype),
            )
            pkg_key = (safe_pkg_id or safe_pkg_name or stype).strip().lower()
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

        items_24h = _aggregate_trending(normalized_rows, cutoff_24h_ms)
        if len(items_24h) >= 3:
            window = "24h"
            items = items_24h
        else:
            window = "7d"
            items = _aggregate_trending(normalized_rows, cutoff_7d_ms)

        payload = {
            "ok": True,
            "success": True,
            "window": window,
            "items": items,
        }
        _set_cached_payload("trending_packages", payload)
        return jsonify(payload)
    finally:
        db.close()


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


@storefront_boost_bp.route("/api/public/bundles", methods=["GET"])
def public_bundles():
    """Return active ServiceBundle combos sorted by sort_order asc, id desc (zero provider info)."""
    cached = _get_cached_payload("public_bundles")
    if cached is not None:
        return jsonify(cached)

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
        _set_cached_payload("public_bundles", payload)
        return jsonify(payload)
    finally:
        db.close()
