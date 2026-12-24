"""
Dynamic Bundle Builder & Fulfillment Engine (Phase 17A — Track 1B).

Provides:
- CRUD operations for `models.ServiceBundle` with slug normalization, item validation,
  provider/partner metadata scrubbing, and live savings calculation.
- Exact proportional promo-price allocation (`sum(child.amount) == promo_price`, 0đ drift).
- Unified Combo order creation (`create_bundle_order`) generating ONE `CartBatch` +
  ONE VietQR code (`CARTB...`, compatible with existing bank auto-reconciliation) +
  linked child `Order` and `BundleOrderMap` records.
- Strictly idempotent child dispatching (`dispatch_bundle_children`) using per-parent locks
  and atomic SQL `BundleOrderMap.status` transitions (`PENDING -> DISPATCHING -> DISPATCHED/COMPLETED`).
"""

from __future__ import annotations

import html
import importlib
import json
import logging
import re
import secrets
import sys
import threading
import unicodedata
import urllib.parse
from datetime import timedelta

from sqlalchemy import func
from sqlalchemy.exc import IntegrityError

from config_manager import config_manager, payment_default
import models
from utils import (
    clean_locket_username,
    clean_mxh_link,
    extract_invite_code,
    format_currency_vnd,
    now_gmt7,
)
from validation import (
    build_zalo_error_payload,
    safe_amount,
    safe_float,
    safe_int,
    safe_str,
    validate_required_vn_zalo,
)

logger = logging.getLogger("bundle_service")

SUPPORTED_SERVICE_TYPES = frozenset({"hotlike", "chungsuc", "locket", "mxh", "premium"})

_SERVICE_TYPE_ALIASES = {
    "hotlike": "hotlike",
    "hl": "hotlike",
    "hot": "hotlike",
    "tanghot": "hotlike",
    "chungsuc": "chungsuc",
    "cs": "chungsuc",
    "locket": "locket",
    "lk": "locket",
    "locket_gold": "locket",
    "mxh": "mxh",
    "tt": "mxh",
    "smm": "mxh",
    "social": "mxh",
    "premium": "premium",
    "pr": "premium",
}

_SERVICE_LABELS = {
    "hotlike": "Tăng Hot",
    "chungsuc": "Chung Sức LQ",
    "locket": "Locket Gold",
    "mxh": "Mạng Xã Hội",
    "premium": "Chợ Premium",
}

_DEFAULT_TARGET_REQUIREMENTS = {
    "hotlike": {
        "uid_required": True,
        "link_required": False,
        "username_required": False,
        "target_label": "UID Liên Quân",
        "target_placeholder": "Nhập UID Liên Quân (5–25 chữ số)",
    },
    "chungsuc": {
        "uid_required": True,
        "link_required": False,
        "username_required": False,
        "target_label": "Mã mời Chung Sức",
        "target_placeholder": "Nhập mã mời hoặc link sự kiện Chung Sức",
    },
    "locket": {
        "uid_required": False,
        "link_required": False,
        "username_required": True,
        "target_label": "Username Locket",
        "target_placeholder": "Nhập username Locket (VD: dth.vip)",
    },
    "mxh": {
        "uid_required": False,
        "link_required": True,
        "username_required": False,
        "target_label": "Link bài viết / Video MXH",
        "target_placeholder": "Dán link TikTok, Facebook, Instagram...",
    },
    "premium": {
        "uid_required": False,
        "link_required": False,
        "username_required": True,
        "target_label": "Email / Tài khoản nhận gói",
        "target_placeholder": "Nhập email hoặc tài khoản nâng cấp Premium",
    },
}

_HIDDEN_PROVIDER_KEYS = frozenset({
    "provider",
    "provider_id",
    "provider_service_id",
    "partner",
    "partner_id",
    "partner_service_id",
    "cost",
    "cost_amount",
    "cost_price",
    "api_key",
    "internal_note",
    "supplier",
    "supplier_id",
    "upstream",
    "upstream_id",
})

_HIDDEN_PROVIDER_PREFIXES = (
    "provider_",
    "partner_",
    "cost_",
    "internal_",
    "supplier_",
    "upstream_",
    "_",
)

_PROVIDER_BRAND_RE = re.compile(
    r"(?:autonhanh(?:\.com)?|autonanh(?:\.com)?|tangtim(?:\.vn)?|tikwm(?:\.com)?|hotlike\.vn)",
    re.IGNORECASE,
)

_DISPATCH_LOCKS_GUARD = threading.Lock()
_DISPATCH_LOCKS: dict[str, threading.Lock] = {}
_DISPATCH_LOCKS_MAX = 1024


def _get_parent_dispatch_lock(parent_order_code: str) -> threading.Lock:
    key = str(parent_order_code or "").strip().upper()
    with _DISPATCH_LOCKS_GUARD:
        lock = _DISPATCH_LOCKS.get(key)
        if lock is None:
            if len(_DISPATCH_LOCKS) >= _DISPATCH_LOCKS_MAX:
                removable = [k for k, lk in _DISPATCH_LOCKS.items() if not lk.locked()]
                for k in removable[: len(_DISPATCH_LOCKS) - _DISPATCH_LOCKS_MAX + 64]:
                    _DISPATCH_LOCKS.pop(k, None)
            lock = threading.Lock()
            _DISPATCH_LOCKS[key] = lock
        return lock


def _new_session():
    factory = getattr(models.SessionLocal, "session_factory", None)
    if callable(factory):
        return factory()
    return models.SessionLocal()


def _scrub_provider_terms(text: str) -> str:
    raw = str(text or "").strip()
    if not raw:
        return ""
    cleaned = _PROVIDER_BRAND_RE.sub("DTH", raw)
    return re.sub(r"\s{2,}", " ", cleaned).strip()


def normalize_service_type(raw_service_type) -> str:
    key = safe_str(raw_service_type, max_len=40).lower()
    key = re.sub(r"[^a-z0-9_]", "", key)
    return _SERVICE_TYPE_ALIASES.get(key, "")


def normalize_bundle_slug(raw_slug, fallback_title: str = "") -> str:
    """Normalize slug strictly to `[a-z0-9-]` (stripping Vietnamese accents)."""
    candidate = safe_str(raw_slug, max_len=160)
    if not candidate:
        candidate = safe_str(fallback_title, max_len=160)
    if not candidate:
        return ""
    candidate = candidate.replace("đ", "d").replace("Đ", "D")
    decomposed = unicodedata.normalize("NFKD", candidate)
    ascii_only = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    lowered = ascii_only.lower()
    slug = re.sub(r"[^a-z0-9]+", "-", lowered).strip("-")
    slug = re.sub(r"-{2,}", "-", slug)
    return slug[:80].strip("-")


def calculate_bundle_savings(original_price: int, promo_price: int) -> tuple[int, int]:
    """Return `(savings_amount, savings_pct)` as non-negative integers."""
    orig = max(0, int(original_price or 0))
    promo = max(0, int(promo_price or 0))
    savings = max(0, orig - promo)
    pct = int(round((savings * 100.0) / orig)) if orig > 0 and savings > 0 else 0
    pct = max(0, min(99, pct)) if promo > 0 else max(0, min(100, pct))
    return savings, pct


def _coerce_bool(val, default: bool = False) -> bool:
    if val is None:
        return default
    if isinstance(val, bool):
        return val
    if isinstance(val, (int, float)):
        return bool(val)
    if isinstance(val, str):
        low = val.strip().lower()
        if low in ("true", "1", "yes", "on"):
            return True
        if low in ("false", "0", "no", "off", ""):
            return False
    return default


def validate_and_normalize_bundle_items(raw_items) -> list[dict]:
    """
    Validate and normalize bundle items list.
    Each item carries `{ service_type, package_id, package_name, quantity, unit_price,
    link_required, uid_required, username_required }` with all provider fields stripped.
    """
    if isinstance(raw_items, str):
        try:
            raw_items = json.loads(raw_items)
        except Exception as exc:
            raise ValueError("Danh sách dịch vụ trong Combo không đúng định dạng JSON.") from exc

    if not isinstance(raw_items, list) or len(raw_items) == 0:
        raise ValueError("Combo phải chứa ít nhất 1 dịch vụ hợp lệ.")
    if len(raw_items) > 10:
        raise ValueError("Mỗi Combo chỉ hỗ trợ tối đa 10 dịch vụ con.")

    normalized: list[dict] = []
    for idx, raw in enumerate(raw_items, start=1):
        if not isinstance(raw, dict):
            raise ValueError(f"Món dịch vụ #{idx} trong Combo không hợp lệ.")

        stype = normalize_service_type(raw.get("service_type"))
        if stype not in SUPPORTED_SERVICE_TYPES:
            raise ValueError(
                f"Món #{idx}: Loại dịch vụ không hợp lệ (chỉ hỗ trợ hotlike, chungsuc, locket, mxh, premium)."
            )

        package_id = safe_str(
            raw.get("package_id") or raw.get("service_id") or raw.get("package_type"),
            max_len=80,
        )
        if not package_id:
            if stype == "hotlike":
                package_id = "fire"
            elif stype == "locket":
                package_id = "with_dns"
            elif stype == "chungsuc":
                package_id = "goi_340"
            else:
                raise ValueError(f"Món #{idx} ({_SERVICE_LABELS[stype]}): Vui lòng nhập mã gói (package_id).")

        package_type = safe_str(raw.get("package_type") or raw.get("platform"), max_len=64)
        if stype == "hotlike" and not package_type:
            package_type = "moment" if "moment" in package_id.lower() else "fire"
        elif stype == "locket" and not package_type:
            package_type = package_id
        elif stype == "premium" and not package_type:
            package_type = package_id.split("_")[0].lower() if "_" in package_id else "premium"

        raw_pkg_name = safe_str(raw.get("package_name") or raw.get("name"), max_len=160)
        package_name = _scrub_provider_terms(raw_pkg_name) or f"{_SERVICE_LABELS[stype]} ({package_id})"

        default_qty = 2000 if stype == "hotlike" else (1000 if stype == "mxh" else (340 if stype == "chungsuc" else 1))
        quantity = safe_int(raw.get("quantity"), default=default_qty, min_v=1, max_v=10_000_000)
        if quantity <= 0:
            raise ValueError(f"Món #{idx} ({package_name}): Số lượng phải lớn hơn 0.")

        unit_price = safe_amount(
            raw.get("unit_price") if raw.get("unit_price") is not None else raw.get("price"),
            min_v=0,
            max_v=500_000_000,
            default=0,
        )

        req_defaults = _DEFAULT_TARGET_REQUIREMENTS[stype]
        link_required = _coerce_bool(raw.get("link_required"), req_defaults["link_required"])
        uid_required = _coerce_bool(raw.get("uid_required"), req_defaults["uid_required"])
        username_required = _coerce_bool(raw.get("username_required"), req_defaults["username_required"])

        # Ensure at least one target mode is required for customer checkout clarity
        if not (link_required or uid_required or username_required):
            link_required = req_defaults["link_required"]
            uid_required = req_defaults["uid_required"]
            username_required = req_defaults["username_required"]

        target_label = _scrub_provider_terms(
            safe_str(raw.get("target_label"), max_len=80) or req_defaults["target_label"]
        )
        target_placeholder = _scrub_provider_terms(
            safe_str(raw.get("target_placeholder"), max_len=140) or req_defaults["target_placeholder"]
        )

        item_dict = {
            "service_type": stype,
            "package_id": _scrub_provider_terms(package_id),
            "package_type": _scrub_provider_terms(package_type),
            "package_name": package_name,
            "quantity": int(quantity),
            "unit_price": int(unit_price),
            "link_required": bool(link_required),
            "uid_required": bool(uid_required),
            "username_required": bool(username_required),
            "target_label": target_label,
            "target_placeholder": target_placeholder,
        }
        normalized.append(item_dict)

    return normalized


def _strip_provider_fields_from_item(item: dict) -> dict:
    if not isinstance(item, dict):
        return {}
    out = {}
    for k, v in item.items():
        k_low = str(k or "").strip().lower()
        if k_low in _HIDDEN_PROVIDER_KEYS or k_low.startswith(_HIDDEN_PROVIDER_PREFIXES):
            continue
        if isinstance(v, str):
            out[k] = _scrub_provider_terms(v)
        else:
            out[k] = v
    return out


def serialize_bundle(bundle: models.ServiceBundle, public: bool = False) -> dict:
    """Serialize ServiceBundle cleanly with both `savings`/`savings_amount` and `discount_pct`/`savings_pct`."""
    data = bundle.to_public_dict() if public else bundle.to_dict()
    orig = int(data.get("original_price") or 0)
    promo = int(data.get("promo_price") or 0)
    savings_amt, savings_pct = calculate_bundle_savings(orig, promo)

    raw_items = data.get("items") if isinstance(data.get("items"), list) else []
    cleaned_items = [_strip_provider_fields_from_item(it) for it in raw_items if isinstance(it, dict)]

    data["items"] = cleaned_items
    data["item_count"] = len(cleaned_items)
    data["title"] = _scrub_provider_terms(data.get("title") or "")
    data["description"] = _scrub_provider_terms(data.get("description") or "")
    data["savings"] = savings_amt
    data["savings_amount"] = savings_amt
    data["savings_formatted"] = format_currency_vnd(savings_amt)
    data["discount_pct"] = savings_pct
    data["savings_pct"] = savings_pct
    return data


def allocate_bundle_promo_price(items: list[dict], promo_price: int) -> list[int]:
    """
    Proportionally allocate `promo_price` across bundle child items using Hamilton's
    largest-remainder method so `sum(result) == promo_price` with ZERO rounding drift.
    """
    n = len(items)
    total_promo = max(0, int(promo_price or 0))
    if n == 0:
        return []
    if total_promo == 0:
        return [0] * n

    weights = [max(0, int(it.get("unit_price") or 0)) for it in items]
    total_weight = sum(weights)
    if total_weight <= 0:
        weights = [1] * n
        total_weight = n

    floors: list[int] = []
    remainders: list[tuple[int, int, int]] = []
    for idx, w in enumerate(weights):
        num = total_promo * w
        fl = num // total_weight
        rem = num % total_weight
        floors.append(fl)
        remainders.append((rem, w, -idx))

    diff = total_promo - sum(floors)
    if diff > 0:
        order = sorted(range(n), key=lambda i: remainders[i], reverse=True)
        for i in order[:diff]:
            floors[i] += 1

    # Guard: if promo_price >= n and any item ended up with 0đ because its weight was 0,
    # borrow 1đ from the largest item so every child order has a positive paid allocation.
    if total_promo >= n:
        for i in range(n):
            if floors[i] <= 0:
                donor = max(range(n), key=lambda j: floors[j])
                if floors[donor] > 1:
                    floors[donor] -= 1
                    floors[i] += 1

    return floors


# ==============================================================================
# CRUD OPERATIONS FOR ADMIN DYNAMIC BUNDLE BUILDER
# ==============================================================================


def list_bundles(active_only: bool = False, q: str = "", status_filter: str = "all", db=None) -> list[dict]:
    own_db = db is None
    sess = _new_session() if own_db else db
    try:
        query = sess.query(models.ServiceBundle)
        st = safe_str(status_filter, max_len=20).lower()
        if active_only or st == "active":
            query = query.filter(models.ServiceBundle.is_active == True)
        elif st == "inactive":
            query = query.filter(models.ServiceBundle.is_active == False)

        rows = query.order_by(
            models.ServiceBundle.sort_order.asc(),
            models.ServiceBundle.id.desc(),
        ).all()

        q_low = safe_str(q, max_len=120).lower()
        result = []
        for row in rows:
            serialized = serialize_bundle(row, public=active_only)
            if q_low:
                haystack = " ".join([
                    str(serialized.get("title") or ""),
                    str(serialized.get("slug") or ""),
                    str(serialized.get("description") or ""),
                    " ".join(str(it.get("package_name") or "") for it in serialized.get("items") or []),
                ]).lower()
                if q_low not in haystack:
                    continue
            result.append(serialized)
        return result
    except Exception:
        try:
            sess.rollback()
        except Exception:
            pass
        raise
    finally:
        if own_db:
            sess.close()


def get_bundle_stats(db=None) -> dict:
    own_db = db is None
    sess = _new_session() if own_db else db
    try:
        rows = sess.query(models.ServiceBundle).all()
        total = len(rows)
        active = sum(1 for r in rows if bool(r.is_active))
        inactive = total - active
        pcts = [
            calculate_bundle_savings(int(r.original_price or 0), int(r.promo_price or 0))[1]
            for r in rows
            if int(r.original_price or 0) > 0
        ]
        avg_discount = int(round(sum(pcts) / len(pcts))) if pcts else 0
        total_orders = (
            sess.query(func.count(func.distinct(models.BundleOrderMap.parent_order_code))).scalar()
            or 0
        )
        return {
            "total": total,
            "active": active,
            "inactive": inactive,
            "avg_discount_pct": avg_discount,
            "total_orders": int(total_orders),
        }
    except Exception:
        try:
            sess.rollback()
        except Exception:
            pass
        raise
    finally:
        if own_db:
            sess.close()


def get_bundle(slug_or_id, active_only: bool = False, db=None) -> models.ServiceBundle | None:
    own_db = db is None
    sess = _new_session() if own_db else db
    try:
        bundle = None
        if isinstance(slug_or_id, int) and not isinstance(slug_or_id, bool):
            bundle = sess.get(models.ServiceBundle, slug_or_id)
        else:
            raw_str = safe_str(slug_or_id, max_len=120)
            if not raw_str:
                return None
            if raw_str.isdigit():
                bundle = sess.get(models.ServiceBundle, int(raw_str))
            if bundle is None:
                norm_slug = normalize_bundle_slug(raw_str)
                if norm_slug:
                    bundle = (
                        sess.query(models.ServiceBundle)
                        .filter(func.lower(models.ServiceBundle.slug) == norm_slug)
                        .first()
                    )
        if bundle is None:
            return None
        if active_only and not bool(bundle.is_active):
            return None
        return bundle
    except Exception:
        try:
            sess.rollback()
        except Exception:
            pass
        raise
    finally:
        if own_db:
            sess.close()


def _parse_bundle_write_payload(payload: dict, partial: bool = False, existing: models.ServiceBundle | None = None) -> dict:
    if not isinstance(payload, dict):
        raise ValueError("Dữ liệu Combo không hợp lệ.")

    title = safe_str(payload.get("title"), max_len=160) if "title" in payload else (
        str(existing.title or "") if existing else ""
    )
    title = _scrub_provider_terms(title)
    if not title:
        raise ValueError("Vui lòng nhập tên gói Combo.")

    if "slug" in payload and safe_str(payload.get("slug"), max_len=120):
        slug = normalize_bundle_slug(payload.get("slug"))
    elif existing is not None and partial and "slug" not in payload:
        slug = str(existing.slug or "").strip()
    else:
        slug = normalize_bundle_slug(payload.get("slug"), fallback_title=title)

    if not slug or not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", slug):
        raise ValueError("Slug Combo không hợp lệ (chỉ dùng chữ thường a-z, số 0-9 và dấu gạch ngang).")

    description = (
        _scrub_provider_terms(safe_str(payload.get("description"), max_len=1000))
        if "description" in payload
        else (str(existing.description or "") if existing else "")
    )

    if "items" in payload or "items_json" in payload or existing is None:
        raw_items = payload.get("items") if "items" in payload else payload.get("items_json")
        items = validate_and_normalize_bundle_items(raw_items)
    else:
        items = existing.get_items()

    promo_raw = payload.get("promo_price") if "promo_price" in payload else (
        existing.promo_price if existing else None
    )
    promo_price = safe_amount(promo_raw, min_v=0, max_v=500_000_000, default=0)
    if promo_price <= 0:
        raise ValueError("Giá khuyến mãi Combo (promo_price) phải lớn hơn 0đ.")

    items_sum = sum(max(0, int(it.get("unit_price") or 0)) for it in items)
    if "original_price" in payload and payload.get("original_price") not in (None, ""):
        original_price = safe_amount(payload.get("original_price"), min_v=0, max_v=500_000_000, default=0)
        if original_price <= 0:
            original_price = items_sum or promo_price
    elif existing is not None and "items" not in payload and "items_json" not in payload:
        original_price = int(existing.original_price or 0) or items_sum or promo_price
    else:
        original_price = items_sum or promo_price

    is_active = (
        _coerce_bool(payload.get("is_active"), True)
        if "is_active" in payload
        else (bool(existing.is_active) if existing is not None else True)
    )
    sort_order = (
        safe_int(payload.get("sort_order"), default=0, min_v=-1000, max_v=100000)
        if "sort_order" in payload
        else (int(existing.sort_order or 0) if existing is not None else 0)
    )

    return {
        "slug": slug,
        "title": title,
        "description": description,
        "items": items,
        "items_json": json.dumps(items, ensure_ascii=False),
        "promo_price": int(promo_price),
        "original_price": int(original_price),
        "is_active": bool(is_active),
        "sort_order": int(sort_order),
    }


def seed_starter_drafts(db=None):
    """Create disabled draft combos from the real catalog only when no bundles exist."""
    sess = _new_session() if db is None else db
    try:
        if sess.query(models.ServiceBundle.id).first() is not None:
            return {"ok": True, "created": 0, "msg": "Đã có gói Combo, không tạo thêm."}, 200
        catalog = get_unified_bundle_catalog(db=sess)
        groups = catalog.get("categories") or {}
        names = [("locket", "premium", "locket-premium"), ("locket", "mxh", "locket-mxh"), ("premium", "mxh", "premium-mxh")]
        created = 0
        for left, right, slug in names:
            if not groups.get(left) or not groups.get(right):
                continue
            items = []
            for item in (groups[left][0], groups[right][0]):
                qty = int(item.get("default_qty") or 1)
                price = max(1, int(round(int(item.get("unit_price") or 0) * qty / max(1,int(item.get("price_per") or 1)))))
                items.append({"service_type":item["service_type"], "package_id":item["package_id"],
                    "package_type":item.get("package_type"), "package_name":item.get("name") or item.get("package_name"),
                    "quantity":qty, "unit_price":price, "input_type":item.get("default_input_type") or "text"})
            total = sum(i["unit_price"] for i in items)
            sess.add(models.ServiceBundle(slug="mau-"+slug, title="Combo mẫu "+left.title()+" + "+right.title(),
                description="Bản nháp từ danh mục hiện hành. Xác minh giá vốn trước khi bật bán.",
                items_json=json.dumps(items, ensure_ascii=False), promo_price=total, original_price=total, is_active=False))
            created += 1
        sess.commit()
        return {"ok": True,"created":created,"msg":f"Đã tạo {created} Combo nháp từ danh mục hoạt động."}, 201
    except Exception:
        sess.rollback()
        return {"ok":False,"msg":"Không thể tạo Combo mẫu."},500
    finally:
        if db is None:
            sess.close()


def create_bundle(payload: dict, db=None) -> tuple[dict, int]:
    try:
        cleaned = _parse_bundle_write_payload(payload, partial=False, existing=None)
    except ValueError as exc:
        msg = str(exc)
        return {"ok": False, "success": False, "msg": msg, "error": msg}, 400

    own_db = db is None
    sess = _new_session() if own_db else db
    try:
        existing_slug = (
            sess.query(models.ServiceBundle.id)
            .filter(func.lower(models.ServiceBundle.slug) == cleaned["slug"])
            .first()
        )
        if existing_slug is not None:
            msg = f"Slug '{cleaned['slug']}' đã tồn tại. Vui lòng chọn slug khác."
            return {"ok": False, "success": False, "code": "DUPLICATE_SLUG", "msg": msg, "error": msg}, 409

        now_dt = now_gmt7()
        bundle = models.ServiceBundle(
            slug=cleaned["slug"],
            title=cleaned["title"],
            description=cleaned["description"],
            items_json=cleaned["items_json"],
            promo_price=cleaned["promo_price"],
            original_price=cleaned["original_price"],
            is_active=cleaned["is_active"],
            sort_order=cleaned["sort_order"],
            created_at=now_dt,
            updated_at=now_dt,
        )
        sess.add(bundle)
        sess.commit()
        sess.refresh(bundle)
        return {
            "ok": True,
            "success": True,
            "msg": f"Đã tạo gói Combo '{bundle.title}' thành công!",
            "bundle": serialize_bundle(bundle, public=False),
        }, 201
    except IntegrityError:
        sess.rollback()
        msg = f"Slug '{cleaned['slug']}' đã tồn tại."
        return {"ok": False, "success": False, "code": "DUPLICATE_SLUG", "msg": msg, "error": msg}, 409
    except Exception as exc:
        sess.rollback()
        logger.error("[create_bundle error] %s", exc)
        return {"ok": False, "success": False, "msg": "Không thể tạo gói Combo lúc này.", "error": str(exc)}, 500
    finally:
        if own_db:
            sess.close()


def update_bundle(bundle_id: int, payload: dict, db=None) -> tuple[dict, int]:
    own_db = db is None
    sess = _new_session() if own_db else db
    try:
        bundle = sess.get(models.ServiceBundle, int(bundle_id))
        if bundle is None:
            msg = "Không tìm thấy gói Combo cần cập nhật."
            return {"ok": False, "success": False, "msg": msg, "error": msg}, 404

        try:
            cleaned = _parse_bundle_write_payload(payload, partial=True, existing=bundle)
        except ValueError as exc:
            msg = str(exc)
            return {"ok": False, "success": False, "msg": msg, "error": msg}, 400

        dup = (
            sess.query(models.ServiceBundle.id)
            .filter(
                func.lower(models.ServiceBundle.slug) == cleaned["slug"],
                models.ServiceBundle.id != bundle.id,
            )
            .first()
        )
        if dup is not None:
            msg = f"Slug '{cleaned['slug']}' đã được sử dụng bởi Combo khác."
            return {"ok": False, "success": False, "code": "DUPLICATE_SLUG", "msg": msg, "error": msg}, 409

        bundle.slug = cleaned["slug"]
        bundle.title = cleaned["title"]
        bundle.description = cleaned["description"]
        bundle.items_json = cleaned["items_json"]
        bundle.promo_price = cleaned["promo_price"]
        bundle.original_price = cleaned["original_price"]
        bundle.is_active = cleaned["is_active"]
        bundle.sort_order = cleaned["sort_order"]
        bundle.updated_at = now_gmt7()
        sess.commit()
        sess.refresh(bundle)
        return {
            "ok": True,
            "success": True,
            "msg": f"Đã cập nhật gói Combo '{bundle.title}' thành công!",
            "bundle": serialize_bundle(bundle, public=False),
        }, 200
    except IntegrityError:
        sess.rollback()
        msg = "Slug Combo bị trùng lặp."
        return {"ok": False, "success": False, "code": "DUPLICATE_SLUG", "msg": msg, "error": msg}, 409
    except Exception as exc:
        sess.rollback()
        logger.error("[update_bundle error] #%s: %s", bundle_id, exc)
        return {"ok": False, "success": False, "msg": "Không thể cập nhật gói Combo lúc này.", "error": str(exc)}, 500
    finally:
        if own_db:
            sess.close()


def toggle_bundle(bundle_id: int, is_active=None, db=None) -> tuple[dict, int]:
    own_db = db is None
    sess = _new_session() if own_db else db
    try:
        bundle = sess.get(models.ServiceBundle, int(bundle_id))
        if bundle is None:
            msg = "Không tìm thấy gói Combo."
            return {"ok": False, "success": False, "msg": msg, "error": msg}, 404

        next_state = (not bool(bundle.is_active)) if is_active is None else _coerce_bool(is_active, True)
        bundle.is_active = next_state
        bundle.updated_at = now_gmt7()
        sess.commit()
        sess.refresh(bundle)
        label = "đã mở bán" if next_state else "đã tạm ẩn"
        return {
            "ok": True,
            "success": True,
            "msg": f"Combo '{bundle.title}' {label}.",
            "bundle": serialize_bundle(bundle, public=False),
        }, 200
    except Exception as exc:
        sess.rollback()
        logger.error("[toggle_bundle error] #%s: %s", bundle_id, exc)
        return {"ok": False, "success": False, "msg": "Không thể đổi trạng thái Combo.", "error": str(exc)}, 500
    finally:
        if own_db:
            sess.close()


def delete_bundle(bundle_id: int, db=None) -> tuple[dict, int]:
    own_db = db is None
    sess = _new_session() if own_db else db
    try:
        bundle = sess.get(models.ServiceBundle, int(bundle_id))
        if bundle is None:
            msg = "Không tìm thấy gói Combo để xóa."
            return {"ok": False, "success": False, "msg": msg, "error": msg}, 404

        title = str(bundle.title or bundle.slug)
        sess.delete(bundle)
        sess.commit()
        return {
            "ok": True,
            "success": True,
            "deleted_id": int(bundle_id),
            "msg": f"Đã xóa gói Combo '{title}'.",
        }, 200
    except Exception as exc:
        sess.rollback()
        logger.error("[delete_bundle error] #%s: %s", bundle_id, exc)
        return {"ok": False, "success": False, "msg": "Không thể xóa gói Combo lúc này.", "error": str(exc)}, 500
    finally:
        if own_db:
            sess.close()


# ==============================================================================
# ADMIN CATALOG BUILDER HELPER (UNIFIED 4-CATEGORY, ZERO LIMIT, PROVIDER-FREE)
# ==============================================================================

_MXH_EMBEDDED_PRICE_PREFIX_RE = re.compile(
    r"^\s*\[\s*\d+(?:[.,]\d+)?\s*(?:đ|d|vnd|xu)?\s*(?:/\s*(?:lượt|luot|1k|1000|unit|cái|cai|sp|view|like|follow|sub)?)?\s*\]\s*",
    flags=re.IGNORECASE,
)
_MXH_EMBEDDED_PRICE_INLINE_RE = re.compile(
    r"\s*\[\s*\d+(?:[.,]\d+)?\s*(?:đ|d|vnd|xu)\s*/\s*(?:lượt|luot|1k|1000|unit)\s*\]\s*",
    flags=re.IGNORECASE,
)

_MXH_PLATFORM_LABELS = {
    "tiktok": "TikTok",
    "facebook": "Facebook",
    "instagram": "Instagram",
    "youtube": "YouTube",
    "threads": "Threads",
    "shopee": "Shopee",
    "telegram": "Telegram",
    "twitter": "Twitter / X",
    "other": "Khác",
}

_HOTLIKE_DEFAULT_NAMES = {
    "fire": "Hot Lửa Liên Quân",
    "moment": "Hot Like Khoảnh Khắc Liên Quân",
    "flower": "Tăng Hot Hoa Liên Quân",
    "hoa": "Tăng Hot Hoa Liên Quân",
    "chicken": "Tăng Hot Gà Liên Quân",
    "ga": "Tăng Hot Gà Liên Quân",
    "gold": "Tăng Hot Vàng Liên Quân",
    "vang": "Tăng Hot Vàng Liên Quân",
}


def _clean_mxh_catalog_name(raw_name) -> str:
    text = str(raw_name or "").strip()
    if not text:
        return ""
    while True:
        updated = _MXH_EMBEDDED_PRICE_PREFIX_RE.sub("", text).strip()
        if updated == text:
            break
        text = updated
    text = _MXH_EMBEDDED_PRICE_INLINE_RE.sub(" ", text)
    return _scrub_provider_terms(re.sub(r"\s{2,}", " ", text).strip())


def _is_catalog_entry_active(entry: dict) -> bool:
    if not isinstance(entry, dict):
        return False
    for key in ("active", "is_active", "enabled"):
        if key in entry and entry[key] is not None:
            if not _coerce_bool(entry[key], True):
                return False
    if "is_maintenance" in entry and _coerce_bool(entry.get("is_maintenance"), False):
        return False
    return True


def _classify_mxh_platform(raw_platform: str, raw_category: str, raw_name: str) -> tuple[str, str]:
    p_low = safe_str(raw_platform, max_len=60).lower()
    cat_l = safe_str(raw_category, max_len=160).lower()
    name_l = safe_str(raw_name, max_len=240).lower()

    def _match_text(txt: str) -> str:
        if not txt:
            return ""
        if "tiktok" in txt or "tik tok" in txt or "douyin" in txt:
            return "tiktok"
        if "facebook" in txt or "fanpage" in txt or re.search(r"\bfb\b", txt):
            return "facebook"
        if "instagram" in txt or re.search(r"\b(ig|insta)\b", txt):
            return "instagram"
        if "youtube" in txt or "shorts" in txt or re.search(r"\b(yt|ytb)\b", txt):
            return "youtube"
        if "threads" in txt:
            return "threads"
        if "shopee" in txt or "shoppe" in txt:
            return "shopee"
        if "telegram" in txt or re.search(r"\btele\b", txt):
            return "telegram"
        if "twitter" in txt or "x.com" in txt or txt == "x":
            return "twitter"
        return ""

    plat_key = _match_text(p_low) or _match_text(cat_l) or _match_text(name_l) or "other"
    return plat_key, _MXH_PLATFORM_LABELS.get(plat_key, "Khác")


def _resolve_mxh_category_label(raw_category: str, raw_action: str, raw_name: str, platform_label: str) -> str:
    cleaned_cat = _scrub_provider_terms(safe_str(raw_category, max_len=140))
    if cleaned_cat:
        # Strip redundant leading platform prefix (e.g. "Facebook - Cảm Xúc" -> "Cảm Xúc")
        plat_variants = [re.escape(platform_label)]
        if platform_label == "TikTok":
            plat_variants.append(r"tik\s*tok")
        elif platform_label == "Facebook":
            plat_variants.append(r"fb")
        elif platform_label == "Instagram":
            plat_variants.extend([r"ig", r"insta"])
        elif platform_label == "YouTube":
            plat_variants.extend([r"yt", r"ytb"])
        elif platform_label == "Twitter / X":
            plat_variants.extend([r"twitter", r"x"])
        stripped = re.sub(
            rf"^(?:{'|'.join(plat_variants)})\s*[-•:|/]*\s*",
            "",
            cleaned_cat,
            flags=re.IGNORECASE,
        ).strip()
        if stripped:
            return stripped
        return cleaned_cat

    hay = f"{safe_str(raw_action, max_len=40).lower()} {safe_str(raw_name, max_len=200).lower()}"
    if any(k in hay for k in ("comment", "bình luận", "binh luan", "cmt")):
        return "Tăng Comment"
    if any(k in hay for k in ("follow", "theo dõi", "theo doi", "sub", "đăng ký", "đăng kí")):
        return "Tăng Follow"
    if any(k in hay for k in ("view", "lượt xem", "luot xem", "story", "mắt live", "xem")):
        return "Tăng View"
    if any(k in hay for k in ("share", "chia sẻ", "chia se", "lưu", "save", "yêu thích")):
        return "Tăng Share"
    if any(k in hay for k in ("cảm xúc", "cam xuc", "reaction", "haha", "wow", "care", "buồn", "phẫn nộ")):
        return "Cảm Xúc"
    if any(k in hay for k in ("tim", "thả tim", "tha tim")):
        return "Tăng Tim"
    if any(k in hay for k in ("like",)):
        return "Tăng Tim" if platform_label in ("TikTok", "Instagram") else "Tăng Like"
    return "Tương Tác"


def _extract_mxh_price_per_1k(svc: dict, cfg: dict) -> int:
    """Compute clean integer VND price per 1,000 units without leaking cost fields."""
    explicit_1k = safe_float(svc.get("price_per_1k"), default=0.0, min_v=0.0, max_v=500_000_000.0)
    if explicit_1k > 0:
        return max(1, int(round(explicit_1k)))

    raw_unit = safe_float(
        svc.get("price_per_unit") if svc.get("price_per_unit") is not None else svc.get("unit_price"),
        default=0.0,
        min_v=0.0,
        max_v=10_000_000.0,
    )
    if raw_unit > 0:
        rounded_unit = round(raw_unit, 2)
        if rounded_unit <= 0:
            rounded_unit = 0.01
        return max(1, int(round(rounded_unit * 1000.0)))

    if svc.get("price") is not None:
        raw_price = safe_float(svc.get("price"), default=0.0, min_v=0.0, max_v=500_000_000.0)
        if raw_price > 0:
            qty = max(1, safe_int(svc.get("default_qty") or svc.get("quantity"), default=1000, min_v=1))
            return max(1, int(round((raw_price / qty) * 1000.0)))

    tt = cfg.get("tangtim") if isinstance(cfg.get("tangtim"), dict) else {}
    margin_pct = safe_float(tt.get("margin_percent", 50), default=50.0, min_v=0.0, max_v=1000.0)
    mult = 1.0 + (margin_pct / 100.0)

    base_p = safe_float(svc.get("base_price"), default=0.0, min_v=0.0, max_v=10_000_000.0)
    if base_p > 0:
        unit_v = round(base_p * mult, 2)
        return max(1, int(round((unit_v if unit_v > 0 else 0.01) * 1000.0)))

    rate_usd = safe_float(
        svc.get("rate_usd_per_1k") if svc.get("rate_usd_per_1k") is not None else svc.get("rate"),
        default=0.0,
        min_v=0.0,
        max_v=1_000_000.0,
    )
    if rate_usd > 0:
        usd_rate = safe_float(tt.get("usd_rate", 25500), default=25500.0, min_v=1000.0, max_v=100_000.0)
        unit_v = round((rate_usd * usd_rate / 1000.0) * mult, 2)
        return max(1, int(round((unit_v if unit_v > 0 else 0.01) * 1000.0)))

    return 10000


def _resolve_hotlike_sale_per_1k(key: str, svc: dict) -> int:
    sale_per_k = safe_int(svc.get("sale_price_per_thousand"), default=0, min_v=0, max_v=500_000_000)
    if sale_per_k > 0:
        return sale_per_k

    markup = safe_int(svc.get("markup_percent"), default=200, min_v=0, max_v=1000)
    mother_price = safe_int(svc.get("mother_price_per_thousand"), default=0, min_v=0, max_v=500_000_000)
    if mother_price <= 0 and isinstance(svc.get("price_tiers"), list):
        valid_tiers = []
        for tier in svc["price_tiers"]:
            if not isinstance(tier, dict):
                continue
            q = safe_int(tier.get("quantity"), default=0, min_v=0)
            c = safe_int(tier.get("provider_cost"), default=0, min_v=0)
            if q > 0 and c > 0:
                valid_tiers.append((q, c))
        if valid_tiers:
            qty_min, cost_min = min(valid_tiers, key=lambda t: t[0])
            mother_price = (cost_min * 1000 + qty_min - 1) // qty_min

    if mother_price > 0:
        computed = (mother_price * markup + 99) // 100
        if computed > 0:
            return computed

    direct_price = safe_amount(
        svc.get("unit_price") if svc.get("unit_price") is not None else svc.get("price"),
        min_v=0,
        max_v=500_000_000,
        default=0,
    )
    if direct_price > 0:
        return direct_price

    return 5000 if key == "moment" else 10000


def _load_catalog_source_config(db=None) -> tuple[dict, dict, dict[str, bool]]:
    """
    Load live configuration + DB `premium_services` + DB `ServiceConfig` flags.
    Respects monkeypatches on either `app.load_config` or `config_manager.load_config`.
    """
    app_mod = sys.modules.get("app")
    app_load_fn = getattr(app_mod, "load_config", None) if app_mod is not None else None
    app_orig_load = getattr(app_mod, "_ORIGINAL_LOAD_CONFIG", None) if app_mod is not None else None
    app_load_patched = callable(app_load_fn) and app_orig_load is not None and (app_load_fn is not app_orig_load)

    cm_raw = config_manager.load_config()
    cm_cfg = dict(cm_raw) if isinstance(cm_raw, dict) else {}
    cm_load_patched = (
        getattr(getattr(config_manager, "load_config", None), "__func__", None)
        is not getattr(type(config_manager), "load_config", None)
    )

    if app_load_patched:
        app_raw = app_load_fn()
        cfg = dict(cm_cfg)
        if isinstance(app_raw, dict):
            cfg.update(app_raw)
    elif cm_load_patched:
        cfg = dict(cm_cfg)
    else:
        cfg = dict(cm_cfg)
        if callable(app_load_fn):
            try:
                app_raw = app_load_fn()
                if isinstance(app_raw, dict):
                    for k, v in app_raw.items():
                        if k not in cfg or cfg.get(k) in (None, "", [], {}):
                            cfg[k] = v
            except Exception:
                pass

    db_premium: dict = {}
    db_service_flags: dict[str, bool] = {}

    own_db = db is None
    sess = None
    try:
        sess = _new_session() if own_db else db
        if not app_load_patched:
            try:
                row = sess.query(models.AppConfig).filter_by(key="premium_services").first()
                if row and row.value:
                    parsed = json.loads(row.value)
                    if isinstance(parsed, dict):
                        db_premium = parsed
            except Exception as exc:
                try:
                    sess.rollback()
                except Exception:
                    pass
                logger.debug("[catalog db premium_services skipped] %s", exc)
        try:
            svc_rows = sess.query(models.ServiceConfig).all()
            for r in svc_rows:
                skey = str(getattr(r, "service_key", "") or "").strip().lower()
                if skey:
                    db_service_flags[skey] = bool(getattr(r, "is_active", True))
        except Exception as exc:
            try:
                sess.rollback()
            except Exception:
                pass
            logger.debug("[catalog db services_config skipped] %s", exc)
    except Exception as exc:
        if sess is not None:
            try:
                sess.rollback()
            except Exception:
                pass
        logger.debug("[catalog db session skipped] %s", exc)
    finally:
        if own_db and sess is not None:
            try:
                sess.close()
            except Exception:
                pass

    cfg_premium = cfg.get("premium_services") if isinstance(cfg.get("premium_services"), dict) else {}
    effective_premium = db_premium if db_premium else cfg_premium
    return cfg, effective_premium, db_service_flags


def _build_catalog_item(
    *,
    service_type: str,
    category_group: str,
    package_id: str,
    package_type: str,
    name: str,
    platform: str,
    platform_key: str,
    category: str,
    unit_price: int,
    price_per: int,
    min_qty: int,
    max_qty: int,
    default_qty: int,
    default_input_type: str,
    full_label: str,
) -> dict:
    clean_name = _scrub_provider_terms(name) or f"Gói #{package_id}"
    clean_pkg_id = _scrub_provider_terms(package_id)
    clean_pkg_type = _scrub_provider_terms(package_type)
    clean_platform = _scrub_provider_terms(platform)
    clean_category = _scrub_provider_terms(category)
    clean_full_label = _scrub_provider_terms(full_label)

    p_per = 1000 if int(price_per or 1) >= 1000 else 1
    u_price = max(0, int(unit_price or 0))
    mn = max(1, int(min_qty or 1))
    mx = max(mn, int(max_qty or mn))
    dq = max(mn, min(mx, int(default_qty or mn)))
    line_price = max(0, int(round((u_price * dq) / p_per))) if p_per >= 1000 else max(0, int(u_price * dq))

    inp = default_input_type if default_input_type in ("uid", "link", "username") else "uid"
    price_fmt = f"{format_currency_vnd(u_price)} / 1.000" if p_per >= 1000 else format_currency_vnd(u_price)

    return {
        "service_type": service_type,
        "category_group": category_group,
        "platform": clean_platform,
        "platform_key": platform_key,
        "category": clean_category,
        "package_id": clean_pkg_id,
        "package_type": clean_pkg_type,
        "name": clean_name,
        "package_name": clean_name,
        "full_label": clean_full_label,
        "unit_price": u_price,
        "price_per": p_per,
        "price_formatted": price_fmt,
        "min_qty": mn,
        "max_qty": mx,
        "default_qty": dq,
        "quantity": dq,
        "default_line_price": line_price,
        "default_input_type": inp,
        "uid_required": inp == "uid",
        "link_required": inp == "link",
        "username_required": inp == "username",
    }


def get_unified_bundle_catalog(db=None) -> dict:
    """
    Build the complete Unified 4-Category Catalog for Admin Dynamic Bundle Builder:
    - `categories`: `{ hot, locket, premium, mxh }`
    - `counts`: `{ hot, hotlike, chungsuc, locket, premium, mxh, total }`
    - Backward-compatible top-level keys: `hot`, `hotlike`, `chungsuc`, `locket`, `premium`, `mxh`
    - Zero MXH truncation (100% active MXH services), zero internal partner/cost leakage.
    """
    cfg, effective_premium, db_service_flags = _load_catalog_source_config(db=db)
    services_enabled = cfg.get("services_enabled") if isinstance(cfg.get("services_enabled"), dict) else {}

    def _is_global_enabled(svc_key: str) -> bool:
        if svc_key in db_service_flags and db_service_flags[svc_key] is False:
            return False
        if svc_key in services_enabled and services_enabled[svc_key] is not None:
            return _coerce_bool(services_enabled[svc_key], True)
        return True

    hotlike_items: list[dict] = []
    chungsuc_items: list[dict] = []
    locket_items: list[dict] = []
    premium_items: list[dict] = []
    mxh_items: list[dict] = []

    # ------------------------------------------------------------------
    # 1. HOT: Tăng Hot Liên Quân (Lửa, Khoảnh Khắc, Hoa, Gà, Vàng...) + Chung Sức nếu đang bật
    # ------------------------------------------------------------------
    seen_hot_ids: set[str] = set()
    hl_cfg = cfg.get("hotlike_services") if isinstance(cfg.get("hotlike_services"), dict) else {}

    ordered_hl_keys: list[str] = []
    for k in ("fire", "moment", "flower", "hoa", "chicken", "ga", "gold", "vang"):
        if k in hl_cfg and isinstance(hl_cfg.get(k), dict):
            ordered_hl_keys.append(k)
    for k, v in hl_cfg.items():
        if isinstance(v, dict) and not str(k).startswith("_") and k not in ordered_hl_keys:
            ordered_hl_keys.append(str(k))

    if not ordered_hl_keys:
        # Clean defaults when hotlike_services dict is absent
        for k, dname, dprice in (
            ("fire", "Hot Lửa Liên Quân", 10000),
            ("moment", "Hot Like Khoảnh Khắc Liên Quân", 5000),
        ):
            seen_hot_ids.add(k)
            hotlike_items.append(_build_catalog_item(
                service_type="hotlike",
                category_group="hot",
                package_id=k,
                package_type=k,
                name=dname,
                platform="Liên Quân",
                platform_key="lienquan",
                category="Tăng Hot",
                unit_price=dprice,
                price_per=1000,
                min_qty=2000,
                max_qty=1_000_000,
                default_qty=2000,
                default_input_type="uid",
                full_label=f"[Liên Quân • Tăng Hot #{k}] {dname} — {format_currency_vnd(dprice)} / 1.000",
            ))
    else:
        for key in ordered_hl_keys:
            svc = hl_cfg.get(key)
            if not isinstance(svc, dict) or not _is_catalog_entry_active(svc):
                continue
            sid = safe_str(svc.get("id") or svc.get("package_id") or key, max_len=64)
            if not sid or sid in seen_hot_ids:
                continue
            seen_hot_ids.add(sid)

            dname = _scrub_provider_terms(
                safe_str(svc.get("name"), max_len=160)
                or _HOTLIKE_DEFAULT_NAMES.get(key.lower(), f"Tăng Hot Liên Quân ({key})")
            )
            min_qty = safe_int(
                svc.get("min_quantity") if svc.get("min_quantity") is not None else svc.get("min_qty"),
                default=2000,
                min_v=1,
                max_v=10_000_000,
            )
            max_qty = safe_int(
                svc.get("max_quantity") if svc.get("max_quantity") is not None else svc.get("max_qty"),
                default=max(min_qty, 1_000_000),
                min_v=min_qty,
                max_v=10_000_000,
            )
            price_per = 1000
            if svc.get("price_per") in (1, "1"):
                price_per = 1
                unit_price = safe_amount(
                    svc.get("unit_price") if svc.get("unit_price") is not None else svc.get("price"),
                    min_v=0,
                    default=10000,
                ) or 10000
                default_qty = safe_int(svc.get("default_qty") or svc.get("quantity"), default=min_qty, min_v=min_qty, max_v=max_qty)
                label_price = format_currency_vnd(unit_price)
            else:
                unit_price = _resolve_hotlike_sale_per_1k(key.lower(), svc)
                default_qty = safe_int(svc.get("default_qty") or svc.get("quantity"), default=min_qty, min_v=min_qty, max_v=max_qty)
                label_price = f"{format_currency_vnd(unit_price)} / 1.000"

            hotlike_items.append(_build_catalog_item(
                service_type="hotlike",
                category_group="hot",
                package_id=sid,
                package_type=key,
                name=dname,
                platform="Liên Quân",
                platform_key="lienquan",
                category=_scrub_provider_terms(safe_str(svc.get("category"), max_len=60) or "Tăng Hot"),
                unit_price=unit_price,
                price_per=price_per,
                min_qty=min_qty,
                max_qty=max_qty,
                default_qty=default_qty,
                default_input_type="uid",
                full_label=f"[Liên Quân • Tăng Hot #{sid}] {dname} — {label_price}",
            ))

    # Optional extra hotlike_packages list/dict (e.g. Hoa, Gà, Vàng packs if stored separately)
    raw_hl_pkgs = cfg.get("hotlike_packages")
    hl_pkg_entries: list[tuple[str, dict]] = []
    if isinstance(raw_hl_pkgs, dict):
        hl_pkg_entries = [(str(k), v) for k, v in raw_hl_pkgs.items() if isinstance(v, dict)]
    elif isinstance(raw_hl_pkgs, list):
        hl_pkg_entries = [
            (str(p.get("package_id") or p.get("id") or f"hl_{i}"), p)
            for i, p in enumerate(raw_hl_pkgs, start=1)
            if isinstance(p, dict)
        ]
    for pid, pkg in hl_pkg_entries:
        if not _is_catalog_entry_active(pkg) or pid in seen_hot_ids:
            continue
        seen_hot_ids.add(pid)
        dname = _scrub_provider_terms(safe_str(pkg.get("name"), max_len=160) or f"Tăng Hot ({pid})")
        is_per_1k = bool(pkg.get("sale_price_per_thousand") or safe_int(pkg.get("price_per"), default=1) >= 1000)
        if is_per_1k:
            unit_p = _resolve_hotlike_sale_per_1k(pid.lower(), pkg)
            p_per = 1000
            mn = safe_int(pkg.get("min_qty") or pkg.get("min_quantity"), default=1000, min_v=1)
            mx = safe_int(pkg.get("max_qty") or pkg.get("max_quantity"), default=max(mn, 1_000_000), min_v=mn)
            dq = safe_int(pkg.get("default_qty") or pkg.get("quantity"), default=mn, min_v=mn, max_v=mx)
            lbl_price = f"{format_currency_vnd(unit_p)} / 1.000"
        else:
            unit_p = safe_amount(pkg.get("price") or pkg.get("unit_price"), min_v=0, default=10000) or 10000
            p_per = 1
            mn = safe_int(pkg.get("min_qty") or pkg.get("min_quantity"), default=1, min_v=1)
            mx = safe_int(pkg.get("max_qty") or pkg.get("max_quantity"), default=max(mn, 100), min_v=mn)
            dq = safe_int(pkg.get("default_qty") or pkg.get("quantity"), default=mn, min_v=mn, max_v=mx)
            lbl_price = format_currency_vnd(unit_p)
        hotlike_items.append(_build_catalog_item(
            service_type="hotlike",
            category_group="hot",
            package_id=pid,
            package_type=safe_str(pkg.get("package_type") or pid, max_len=64),
            name=dname,
            platform="Liên Quân",
            platform_key="lienquan",
            category=_scrub_provider_terms(safe_str(pkg.get("category"), max_len=60) or "Tăng Hot"),
            unit_price=unit_p,
            price_per=p_per,
            min_qty=mn,
            max_qty=mx,
            default_qty=dq,
            default_input_type="uid",
            full_label=f"[Liên Quân • Tăng Hot #{pid}] {dname} — {lbl_price}",
        ))

    # Chung Sức Liên Quân (included in `hot` only when `chungsuc` is active/enabled)
    chungsuc_enabled = _is_global_enabled("chungsuc")
    if chungsuc_enabled:
        cs_pkgs = cfg.get("chungsuc_packages") if isinstance(cfg.get("chungsuc_packages"), dict) else {}
        if not cs_pkgs and isinstance(cfg.get("packages"), dict):
            cs_pkgs = cfg.get("packages") or {}
        for pid, pkg in cs_pkgs.items():
            if not isinstance(pkg, dict) or not _is_catalog_entry_active(pkg):
                continue
            price = safe_amount(
                pkg.get("price") if pkg.get("price") is not None else pkg.get("price_per_pack"),
                min_v=0,
                default=20000,
            ) or 20000
            dname = _scrub_provider_terms(safe_str(pkg.get("name"), max_len=160) or f"Gói Chung Sức {pid}")
            max_q = safe_int(pkg.get("max_packs") or pkg.get("max_qty"), default=100, min_v=1, max_v=10_000)
            chungsuc_items.append(_build_catalog_item(
                service_type="chungsuc",
                category_group="hot",
                package_id=str(pid),
                package_type=str(pid),
                name=dname,
                platform="Liên Quân",
                platform_key="lienquan",
                category="Chung Sức",
                unit_price=price,
                price_per=1,
                min_qty=1,
                max_qty=max_q,
                default_qty=1,
                default_input_type="uid",
                full_label=f"[Liên Quân • Chung Sức #{pid}] {dname} — {format_currency_vnd(price)}",
            ))
        if not chungsuc_items:
            chungsuc_items.append(_build_catalog_item(
                service_type="chungsuc",
                category_group="hot",
                package_id="goi_340",
                package_type="goi_340",
                name="Gói 340 Lượt Chung Sức",
                platform="Liên Quân",
                platform_key="lienquan",
                category="Chung Sức",
                unit_price=20000,
                price_per=1,
                min_qty=1,
                max_qty=100,
                default_qty=1,
                default_input_type="uid",
                full_label="[Liên Quân • Chung Sức #goi_340] Gói 340 Lượt Chung Sức — 20.000đ",
            ))

    hot_items = [*hotlike_items, *chungsuc_items]

    # ------------------------------------------------------------------
    # 2. LOCKET: Toàn bộ gói Locket Gold đang bán
    # ------------------------------------------------------------------
    pay_cfg = cfg.get("payment") if isinstance(cfg.get("payment"), dict) else {}
    lk_pkgs = (
        cfg.get("locket_packages")
        or cfg.get("locket_pricing")
        or pay_cfg.get("locket_packages")
        or pay_cfg.get("packages")
        or {}
    )
    if isinstance(lk_pkgs, dict):
        for pid, pkg in lk_pkgs.items():
            if not isinstance(pkg, dict) or not _is_catalog_entry_active(pkg):
                continue
            price = safe_amount(pkg.get("price"), min_v=0, default=30000) or 30000
            dname = _scrub_provider_terms(safe_str(pkg.get("name"), max_len=160) or f"Locket Gold ({pid})")
            sub_cat = "Vĩnh Viễn (Có DNS)" if (pkg.get("has_dns") or "with_dns" in str(pid).lower()) else "Cơ Bản"
            locket_items.append(_build_catalog_item(
                service_type="locket",
                category_group="locket",
                package_id=str(pid),
                package_type=str(pid),
                name=dname,
                platform="Locket Gold",
                platform_key="locket",
                category=sub_cat,
                unit_price=price,
                price_per=1,
                min_qty=1,
                max_qty=10,
                default_qty=1,
                default_input_type="username",
                full_label=f"[Locket Gold • {sub_cat} #{pid}] {dname} — {format_currency_vnd(price)}",
            ))
    if not locket_items:
        p_with = safe_amount(cfg.get("locket_price_with_dns"), min_v=0, default=30000) or 30000
        p_no = safe_amount(cfg.get("locket_price_no_dns"), min_v=0, default=15000) or 15000
        locket_items.extend([
            _build_catalog_item(
                service_type="locket",
                category_group="locket",
                package_id="with_dns",
                package_type="with_dns",
                name="Locket Gold VIP (Có DNS chống tụt)",
                platform="Locket Gold",
                platform_key="locket",
                category="Vĩnh Viễn (Có DNS)",
                unit_price=p_with,
                price_per=1,
                min_qty=1,
                max_qty=10,
                default_qty=1,
                default_input_type="username",
                full_label=f"[Locket Gold • Vĩnh Viễn (Có DNS) #with_dns] Locket Gold VIP (Có DNS chống tụt) — {format_currency_vnd(p_with)}",
            ),
            _build_catalog_item(
                service_type="locket",
                category_group="locket",
                package_id="no_dns",
                package_type="no_dns",
                name="Locket Gold Cơ Bản (Không DNS)",
                platform="Locket Gold",
                platform_key="locket",
                category="Cơ Bản",
                unit_price=p_no,
                price_per=1,
                min_qty=1,
                max_qty=10,
                default_qty=1,
                default_input_type="username",
                full_label=f"[Locket Gold • Cơ Bản #no_dns] Locket Gold Cơ Bản (Không DNS) — {format_currency_vnd(p_no)}",
            ),
        ])

    # ------------------------------------------------------------------
    # 3. PREMIUM: Toàn bộ gói Tài khoản Premium đang mở bán
    # ------------------------------------------------------------------
    if isinstance(effective_premium, dict):
        for plat_key, plat_data in effective_premium.items():
            if not isinstance(plat_data, dict) or not _is_catalog_entry_active(plat_data):
                continue
            plat_name = _scrub_provider_terms(
                safe_str(plat_data.get("name"), max_len=120) or str(plat_key).replace("_", " ").title()
            )
            plat_slug = normalize_bundle_slug(plat_key) or safe_str(plat_key, max_len=40).lower()
            pkgs = plat_data.get("packages") or {}
            pkg_iter = pkgs.items() if isinstance(pkgs, dict) else [
                (str(p.get("id") or p.get("package_id") or i), p)
                for i, p in enumerate(pkgs, start=1)
                if isinstance(p, dict)
            ]
            for pid, pkg in pkg_iter:
                if not isinstance(pkg, dict) or not _is_catalog_entry_active(pkg):
                    continue
                price = safe_amount(pkg.get("price"), min_v=0, default=25000) or 25000
                raw_pkg_name = _scrub_provider_terms(safe_str(pkg.get("name"), max_len=140) or str(pid))
                display_name = (
                    raw_pkg_name
                    if plat_name.lower() in raw_pkg_name.lower()
                    else f"{plat_name} - {raw_pkg_name}"
                )
                premium_items.append(_build_catalog_item(
                    service_type="premium",
                    category_group="premium",
                    package_id=str(pid),
                    package_type=str(plat_key),
                    name=display_name,
                    platform=plat_name,
                    platform_key=plat_slug,
                    category="Tài khoản Premium",
                    unit_price=price,
                    price_per=1,
                    min_qty=1,
                    max_qty=20,
                    default_qty=1,
                    default_input_type="username",
                    full_label=f"[{plat_name} • Tài khoản Premium #{pid}] {raw_pkg_name} — {format_currency_vnd(price)}",
                ))

    # ------------------------------------------------------------------
    # 4. MXH: 100% gói Mạng Xã Hội đang bật (TUYỆT ĐỐI KHÔNG CẮT LIMIT!)
    # ------------------------------------------------------------------
    seen_mxh: set[str] = set()
    mxh_sources: list[dict] = []
    if isinstance(cfg.get("services"), list):
        mxh_sources.extend(cfg.get("services"))
    if isinstance(cfg.get("featured_packages"), list):
        mxh_sources.extend(cfg.get("featured_packages"))

    from services.tangtim_client import is_mxh_test_service
    for svc in mxh_sources:
        if not isinstance(svc, dict) or is_mxh_test_service(svc, cfg=cfg) or not _is_catalog_entry_active(svc):
            continue
        sid = safe_str(svc.get("service_id") or svc.get("service") or svc.get("id") or svc.get("package_id"), max_len=64)
        if not sid or sid in seen_mxh:
            continue
        seen_mxh.add(sid)

        raw_name = svc.get("custom_name") or svc.get("name") or f"Dịch vụ MXH #{sid}"
        clean_name = _clean_mxh_catalog_name(raw_name) or f"Dịch vụ MXH #{sid}"

        plat_key, plat_label = _classify_mxh_platform(
            svc.get("platform") or "",
            svc.get("category") or "",
            clean_name,
        )
        cat_label = _resolve_mxh_category_label(
            svc.get("category") or "",
            svc.get("action") or "",
            clean_name,
            plat_label,
        )

        price_per_1k = _extract_mxh_price_per_1k(svc, cfg)
        min_qty = safe_int(
            svc.get("min") if svc.get("min") is not None else (svc.get("min_qty") or svc.get("min_quantity")),
            default=100,
            min_v=1,
            max_v=10_000_000,
        )
        max_qty = safe_int(
            svc.get("max") if svc.get("max") is not None else (svc.get("max_qty") or svc.get("max_quantity")),
            default=max(min_qty, 1_000_000),
            min_v=min_qty,
            max_v=100_000_000,
        )
        if svc.get("default_qty") is not None:
            default_qty = safe_int(svc.get("default_qty"), default=min(max_qty, max(min_qty, 1000)), min_v=min_qty, max_v=max_qty)
        else:
            default_qty = min(max_qty, max(min_qty, 1000))

        mxh_items.append(_build_catalog_item(
            service_type="mxh",
            category_group="mxh",
            package_id=sid,
            package_type=plat_key,
            name=clean_name,
            platform=plat_label,
            platform_key=plat_key,
            category=cat_label,
            unit_price=price_per_1k,
            price_per=1000,
            min_qty=min_qty,
            max_qty=max_qty,
            default_qty=default_qty,
            default_input_type="link",
            full_label=f"[{plat_label} • {cat_label} #{sid}] {clean_name} — {format_currency_vnd(price_per_1k)} / 1.000",
        ))

    categories = {
        "hot": hot_items,
        "locket": locket_items,
        "premium": premium_items,
        "mxh": mxh_items,
    }
    counts = {
        "hot": len(hot_items),
        "hotlike": len(hotlike_items),
        "chungsuc": len(chungsuc_items),
        "locket": len(locket_items),
        "premium": len(premium_items),
        "mxh": len(mxh_items),
        "total": len(hot_items) + len(locket_items) + len(premium_items) + len(mxh_items),
    }
    return {
        "categories": categories,
        "counts": counts,
        # Backward-compatible keys
        "hot": hot_items,
        "hotlike": hotlike_items,
        "chungsuc": chungsuc_items,
        "locket": locket_items,
        "premium": premium_items,
        "mxh": mxh_items,
    }


def get_service_catalog_for_builder(db=None) -> dict:
    """Backward-compatible wrapper returning unified 4-category catalog + legacy keys."""
    return get_unified_bundle_catalog(db=db)


# ==============================================================================
# BUNDLE ORDER CREATION (1 PARENT CODE + 1 VIETQR + N CHILD ORDERS)
# ==============================================================================


def _check_optional_firewall(ip: str = "", phone: str = "", target: str = "", db=None) -> tuple[bool, str]:
    """Safely invoke `services.firewall_service.check_firewall_block` if Track 1A module is installed."""
    fw_mod = sys.modules.get("services.firewall_service")
    if fw_mod is None:
        try:
            fw_mod = importlib.import_module("services.firewall_service")
        except Exception:
            fw_mod = None
    check_fn = getattr(fw_mod, "check_firewall_block", None) if fw_mod is not None else None

    if callable(check_fn):
        try:
            blocked, reason, _matched = check_fn(ip=ip, phone=phone, target=target, db=db)
            if blocked:
                return True, str(reason or "Yêu cầu bị chặn bởi tường lửa hệ thống.")
        except Exception as exc:
            logger.warning("[bundle firewall check warning] %s", exc)
    return False, ""


def _extract_item_target_input(targets_map, idx: int, item: dict) -> dict:
    """
    Flexibly resolve target input for bundle item `idx` from `targets_map` (dict or list).
    Supports keys: str(idx), int(idx), f"{stype}:{pkg_id}", pkg_id, stype.
    """
    raw_val = None
    if isinstance(targets_map, list):
        if idx < len(targets_map):
            raw_val = targets_map[idx]
    elif isinstance(targets_map, dict):
        stype = str(item.get("service_type") or "").strip().lower()
        pkg_id = str(item.get("package_id") or "").strip()
        candidate_keys = [
            str(idx),
            idx,
            f"item_{idx}",
            f"{stype}:{pkg_id}" if pkg_id else "",
            pkg_id,
            stype,
        ]
        for key in candidate_keys:
            if key != "" and key in targets_map and targets_map[key] not in (None, ""):
                raw_val = targets_map[key]
                break

    if isinstance(raw_val, dict):
        return raw_val
    if raw_val is None:
        return {}
    return {"target": safe_str(raw_val, max_len=500)}


def _validate_and_resolve_child_target(item: dict, idx: int, raw_target_dict: dict) -> dict:
    """Validate target for one bundle item and return populated Order target columns."""
    stype = str(item.get("service_type") or "").strip().lower()
    pkg_name = str(item.get("package_name") or _SERVICE_LABELS.get(stype, stype.upper()))
    num = idx + 1

    raw_any = safe_str(
        raw_target_dict.get("target")
        or raw_target_dict.get("uid")
        or raw_target_dict.get("username")
        or raw_target_dict.get("link")
        or raw_target_dict.get("code")
        or raw_target_dict.get("email")
        or raw_target_dict.get("account"),
        max_len=500,
    )

    uid_val = None
    username_val = None
    link_val = None
    code_val = None
    raw_code_val = None
    target_val = None

    if stype == "hotlike":
        raw_uid = safe_str(raw_target_dict.get("uid") or raw_any, max_len=64)
        cleaned_uid = re.sub(r"\s+", "", raw_uid)
        if not re.fullmatch(r"\d{5,25}", cleaned_uid):
            raise ValueError(f"Món #{num} ({pkg_name}): Vui lòng nhập UID Liên Quân hợp lệ (5–25 chữ số).")
        uid_val = cleaned_uid
        code_val = cleaned_uid
        raw_code_val = cleaned_uid
        target_val = cleaned_uid

    elif stype == "chungsuc":
        raw_cs = safe_str(raw_target_dict.get("code") or raw_target_dict.get("uid") or raw_any, max_len=300)
        extracted = extract_invite_code(raw_cs) if raw_cs else ""
        cleaned_cs = extracted or re.sub(r"\s+", "", raw_cs)
        if not cleaned_cs or len(cleaned_cs) < 4:
            raise ValueError(f"Món #{num} ({pkg_name}): Vui lòng nhập mã mời hoặc link Chung Sức hợp lệ.")
        code_val = cleaned_cs[:120]
        raw_code_val = raw_cs[:250]
        target_val = code_val

    elif stype == "locket":
        raw_u = safe_str(raw_target_dict.get("username") or raw_any, max_len=120)
        cleaned_u = clean_locket_username(raw_u) if raw_u else ""
        if not cleaned_u:
            raise ValueError(f"Món #{num} ({pkg_name}): Vui lòng nhập Username Locket hợp lệ.")
        username_val = cleaned_u
        target_val = cleaned_u
        opt_uid = safe_str(raw_target_dict.get("uid"), max_len=120)
        if opt_uid:
            uid_val = opt_uid

    elif stype == "mxh":
        raw_link = safe_str(raw_target_dict.get("link") or raw_any, max_len=500)
        cleaned_link = clean_mxh_link(raw_link) if raw_link else ""
        if not cleaned_link:
            raise ValueError(f"Món #{num} ({pkg_name}): Vui lòng nhập Link hoặc Username MXH hợp lệ.")
        link_val = cleaned_link
        target_val = cleaned_link

    elif stype == "premium":
        raw_acc = safe_str(
            raw_target_dict.get("email") or raw_target_dict.get("account") or raw_target_dict.get("username") or raw_any,
            max_len=200,
        )
        if not raw_acc or len(raw_acc) < 3:
            raise ValueError(f"Món #{num} ({pkg_name}): Vui lòng nhập Email hoặc Tài khoản nhận gói Premium.")
        target_val = raw_acc

    else:
        raise ValueError(f"Món #{num}: Loại dịch vụ '{stype}' không được hỗ trợ trong Combo.")

    # Secondary check against explicit required flags
    if item.get("link_required") and not (link_val or target_val):
        raise ValueError(f"Món #{num} ({pkg_name}): Thiếu Link mục tiêu bắt buộc.")
    if item.get("uid_required") and not (uid_val or code_val or target_val):
        raise ValueError(f"Món #{num} ({pkg_name}): Thiếu UID/Mã mục tiêu bắt buộc.")
    if item.get("username_required") and not (username_val or target_val):
        raise ValueError(f"Món #{num} ({pkg_name}): Thiếu Username/Tài khoản mục tiêu bắt buộc.")

    return {
        "uid": uid_val,
        "username": username_val,
        "link": link_val,
        "code": code_val,
        "raw_code": raw_code_val,
        "target": target_val,
        "comments": raw_target_dict.get("comments"),
    }


def _create_bundle_qr_details(amount: int, parent_code: str) -> dict:
    """Call `services.bank.create_zalopay_qr(amount, parent_code)` with VietQR fallback."""
    cfg = config_manager.load_config() or {}
    pay_cfg = cfg.get("payment") if isinstance(cfg.get("payment"), dict) else {}
    bank_id = str(pay_cfg.get("bank_id") or "").strip() or "970454"
    bank_name = str(pay_cfg.get("bank_name") or "").strip() or "Ngân Hàng Bản Việt (BVBank - ZaloPay)"
    acc_no = str(pay_cfg.get("account_number") or "").strip() or payment_default("account_number")
    acc_name = str(pay_cfg.get("account_name") or "").strip() or payment_default("account_name")

    qr_charge_amount = max(2000, int(amount)) if 0 < int(amount) < 2000 else int(amount)
    details = None
    try:
        import services.bank as bank_mod
        details = bank_mod.create_zalopay_qr(qr_charge_amount, parent_code)
    except Exception as exc:
        logger.warning("[bundle QR fallback] %s: %s", parent_code, exc)
        params = urllib.parse.urlencode({
            "amount": qr_charge_amount,
            "addInfo": parent_code,
            "accountName": acc_name,
        })
        details = {
            "qr_url": f"https://img.vietqr.io/image/{bank_id}-{acc_no}-compact2.png?{params}",
            "bank_name": "",
            "bank_number": "",
            "bank_holder_name": "",
        }

    if not isinstance(details, dict):
        details = {}
    resolved_bank_name = str(details.get("bank_name") or "").strip() or bank_name
    resolved_acc_no = str(details.get("bank_number") or details.get("account_number") or "").strip() or acc_no
    resolved_acc_name = str(details.get("bank_holder_name") or details.get("account_name") or "").strip() or acc_name
    qr_url = str(details.get("qr_url") or "").strip()
    if not qr_url:
        params = urllib.parse.urlencode({
            "amount": qr_charge_amount,
            "addInfo": parent_code,
            "accountName": resolved_acc_name,
        })
        qr_url = f"https://img.vietqr.io/image/{bank_id}-{resolved_acc_no}-compact2.png?{params}"

    return {
        "qr_url": qr_url,
        "bank_id": bank_id,
        "bank_name": resolved_bank_name,
        "account_number": resolved_acc_no,
        "bank_number": resolved_acc_no,
        "account_name": resolved_acc_name,
        "bank_holder_name": resolved_acc_name,
        "content": parent_code,
        "amount": int(amount),
    }


def _generate_unique_bundle_parent_code(sess) -> str:
    """Generate unique `CARTBxxxxxx` code matching `CART[A-Z0-9]{4,10}` in bank auto-reconciliation."""
    for _ in range(8):
        code = f"CARTB{secrets.token_hex(3).upper()}"
        exists_cb = sess.get(models.CartBatch, code) if hasattr(models, "CartBatch") else None
        if exists_cb is None:
            exists_map = (
                sess.query(models.BundleOrderMap.id)
                .filter(models.BundleOrderMap.parent_order_code == code)
                .first()
            )
            if exists_map is None:
                return code
    return f"CARTB{secrets.token_hex(4).upper()[:7]}"


def build_bundle_admin_inline_keyboard(batch_code: str) -> dict:
    """Build 2x2 Admin Telegram Inline Keyboard for new CARTB... bundle cart batches (<= 64 bytes/button)."""
    bcode = str(batch_code or "").strip().upper()

    def _cb(prefix: str) -> str:
        raw = f"{prefix}:{bcode}"
        encoded = raw.encode("utf-8")
        if len(encoded) <= 64:
            return raw
        return encoded[:64].decode("utf-8", errors="ignore")

    return {
        "inline_keyboard": [
            [
                {"text": "✅ Duyệt Cả Giỏ", "callback_data": _cb("adm:approve")},
                {"text": "❌ Hủy Giỏ", "callback_data": _cb("adm:cancel")},
            ],
            [
                {"text": "📋 Xem Đơn Con", "callback_data": _cb("adm:cart")},
                {"text": "🚫 Chặn SĐT/IP", "callback_data": _cb("adm:ban")},
            ],
        ]
    }


def _send_bundle_admin_cart_alert(
    parent_code: str,
    bundle_title: str,
    batch_items_summary: list[dict],
    *,
    original_price: int,
    promo_price: int,
    savings_pct: int,
    zalo: str,
    client_ip: str = "",
) -> None:
    """Send rich Admin Telegram alert for newly created CARTB... combo batch with 2x2 Inline Keyboard."""
    bcode = str(parent_code or "").strip().upper()
    lines = [
        f"🛒 <b>[GIỎ HÀNG MỚI: #{html.escape(bcode)}]</b>",
        f"• Combo: <b>{html.escape(str(bundle_title or 'Combo Ưu Đãi'))}</b> ({len(batch_items_summary or [])} món)",
    ]
    for idx, it in enumerate((batch_items_summary or [])[:10], start=1):
        stype = str(it.get("service_type") or "").strip().lower()
        svc_label = _SERVICE_LABELS.get(stype, stype.upper() or "Dịch vụ")
        tgt = str(it.get("target") or "").strip()
        if stype == "locket" and tgt:
            tgt_disp = f"@{tgt.lstrip('@')}"
        elif stype == "hotlike" and tgt:
            qty_v = int(it.get("quantity") or 0)
            tgt_disp = f"UID {tgt}" + (f" x{qty_v:,}" if qty_v > 0 else "")
        elif stype == "mxh":
            pkg_n = str(it.get("package_name") or "").strip()
            if pkg_n:
                svc_label = pkg_n[:38]
            short_t = re.sub(r"^https?://(?:www\.)?", "", tgt, flags=re.IGNORECASE)
            tgt_disp = (short_t[:30] + "...") if len(short_t) > 33 else (short_t or "MXH")
        else:
            tgt_disp = (tgt[:30] + "...") if len(tgt) > 33 else (tgt or svc_label)
        item_amt_fmt = format_currency_vnd(int(it.get("amount") or it.get("item_amount") or 0))
        lines.append(
            f"{idx}. {html.escape(svc_label)} (<code>{html.escape(tgt_disp)}</code>) — <b>{html.escape(item_amt_fmt)}</b>"
        )

    orig_int = max(0, int(original_price or 0))
    promo_int = max(0, int(promo_price or 0))
    if orig_int > promo_int:
        pct_tag = f" (Combo -{int(savings_pct)}%)" if int(savings_pct or 0) > 0 else " (Combo)"
        lines.append(
            f"• Giá gốc: <s>{html.escape(format_currency_vnd(orig_int))}</s> → "
            f"Thực thu: <b>{html.escape(format_currency_vnd(promo_int))}</b>{pct_tag}"
        )
    else:
        lines.append(f"• Tổng tiền: <b>{html.escape(format_currency_vnd(promo_int))}</b>")

    contact_parts = [f"Zalo: <code>{html.escape(str(zalo or 'N/A'))}</code>"]
    if client_ip:
        contact_parts.append(f"IP: <code>{html.escape(str(client_ip))}</code>")
    lines.append("• " + " | ".join(contact_parts))
    lines.append("⏳ <i>Đang chờ khách thanh toán VietQR...</i>")

    msg_text = "\n".join(lines)
    kb = build_bundle_admin_inline_keyboard(bcode)
    try:
        import services.telegram_bot as _tg_bot

        msg_fn = getattr(_tg_bot, "send_telegram_msg", None)
        message_fn = getattr(_tg_bot, "send_telegram_message", None)
        msg_fn_patched = callable(msg_fn) and getattr(msg_fn, "__module__", "") != "services.telegram_bot"
        message_fn_patched = callable(message_fn) and getattr(message_fn, "__module__", "") != "services.telegram_bot"
        if message_fn_patched:
            sender = message_fn
        elif msg_fn_patched:
            sender = msg_fn
        elif callable(message_fn):
            sender = message_fn
        else:
            sender = msg_fn

        if callable(sender):
            try:
                sender(msg_text, reply_markup=kb)
            except TypeError:
                sender(msg_text)
    except Exception as tg_err:
        logger.warning("[create_bundle_order admin telegram warning] %s", tg_err)


def create_bundle_order(
    bundle_slug_or_id,
    zalo,
    targets_map,
    client_ip: str = "",
    ref_code: str = "",
    db=None,
) -> tuple[dict, int]:
    """
    Create a unified Combo order:
    - Validates Vietnamese Zalo phone (`^0[35789]\\d{8}$`).
    - Checks firewall & blacklist.
    - Verifies active `ServiceBundle` and validates every item's required target.
    - Creates 1 `CartBatch` (`CARTB...`), N child `Order`s with exact proportional promo allocation
      (`sum(child.amount) == promo_price`), N `BundleOrderMap` entries, and 1 VietQR code.
    """
    cleaned_zalo, zalo_err = validate_required_vn_zalo(zalo)
    if zalo_err:
        return build_zalo_error_payload(zalo_err), 400

    cleaned_ip = safe_str(client_ip, max_len=64)
    cleaned_ref = (
        models.normalize_affiliate_ref_code(ref_code)
        if hasattr(models, "normalize_affiliate_ref_code")
        else safe_str(ref_code, max_len=16).upper()
    )

    own_db = db is None
    sess = _new_session() if own_db else db
    try:
        # 1. Blacklist & optional Firewall check (IP + phone)
        is_bl, bl_reason = models.is_blacklisted(ip=cleaned_ip, phone=cleaned_zalo)
        if is_bl:
            msg = f"Truy cập bị từ chối: {bl_reason}"
            return {"ok": False, "success": False, "code": "BLACKLISTED", "msg": msg, "error": msg}, 403

        fw_blocked, fw_reason = _check_optional_firewall(ip=cleaned_ip, phone=cleaned_zalo, db=sess)
        if fw_blocked:
            return {"ok": False, "success": False, "code": "FIREWALL_BLOCKED", "msg": fw_reason, "error": fw_reason}, 403

        # 2. Load & verify active ServiceBundle
        bundle = get_bundle(bundle_slug_or_id, active_only=False, db=sess)
        if bundle is None:
            msg = "Không tìm thấy gói Combo ưu đãi này."
            return {"ok": False, "success": False, "msg": msg, "error": msg}, 404
        if not bool(bundle.is_active):
            msg = "Gói Combo này hiện đang tạm ngưng mở bán."
            return {"ok": False, "success": False, "msg": msg, "error": msg}, 400

        items = bundle.get_items()
        if not items:
            msg = "Gói Combo chưa có dịch vụ hợp lệ."
            return {"ok": False, "success": False, "msg": msg, "error": msg}, 400

        promo_price = int(bundle.promo_price or 0)
        original_price = int(bundle.original_price or 0) or sum(
            max(0, int(it.get("unit_price") or 0)) for it in items
        )
        if promo_price <= 0:
            msg = "Giá khuyến mãi của gói Combo không hợp lệ."
            return {"ok": False, "success": False, "msg": msg, "error": msg}, 400

        # 3. Validate targets for every item in the Combo + check firewall per target
        resolved_targets: list[dict] = []
        for idx, item in enumerate(items):
            raw_target_dict = _extract_item_target_input(targets_map, idx, item)
            try:
                resolved = _validate_and_resolve_child_target(item, idx, raw_target_dict)
            except ValueError as exc:
                msg = str(exc)
                return {
                    "ok": False,
                    "success": False,
                    "msg": msg,
                    "error": msg,
                    "invalid_item_index": idx,
                }, 400

            tgt_val = str(resolved.get("target") or "").strip()
            if tgt_val:
                fw_t_blocked, fw_t_reason = _check_optional_firewall(
                    ip=cleaned_ip, phone=cleaned_zalo, target=tgt_val, db=sess
                )
                if fw_t_blocked:
                    return {
                        "ok": False,
                        "success": False,
                        "code": "FIREWALL_BLOCKED",
                        "msg": fw_t_reason,
                        "error": fw_t_reason,
                    }, 403
            resolved_targets.append(resolved)

        # 4. Allocate promo_price exactly across children (0đ rounding drift)
        child_amounts = allocate_bundle_promo_price(items, promo_price)
        from services.partner_tiers import enabled, protect_price
        from types import SimpleNamespace
        cfg = config_manager.load_config() or {}
        child_costs = []
        for item, child_amt in zip(items, child_amounts):
            sample = SimpleNamespace(service_type=item.get("service_type"), package_id=item.get("package_id"),
                package_type=item.get("package_type"), quantity=item.get("quantity"), cost_amount=0, amount=0,
                extra_data={"platform":item.get("package_type"), "service_id":item.get("package_id")})
            cost = models.estimate_order_partner_cost(sample, cfg=cfg)
            child_costs.append(cost)
            if enabled(cfg) and cost > 0 and child_amt < protect_price(child_amt, 0, cost)["floor"]:
                return {"ok":False,"success":False,"msg":"Giá Combo dưới ngưỡng giá vốn +15%. Vui lòng liên hệ Admin.","code":"BUNDLE_MARGIN_FLOOR"},400
        parent_code = _generate_unique_bundle_parent_code(sess)
        qr_details = _create_bundle_qr_details(promo_price, parent_code)
        qr_url = qr_details["qr_url"]

        created_dt = now_gmt7()
        expires_dt = created_dt + timedelta(minutes=15)
        server_ms = models.now_utc_ms()
        exp_ms = min(models.to_unix_ms(expires_dt, assume_vn_if_naive=True), server_ms + 900_000)

        created_orders: list[models.Order] = []
        created_maps: list[models.BundleOrderMap] = []
        batch_items_summary: list[dict] = []

        for idx, (item, target_info, child_amt) in enumerate(zip(items, resolved_targets, child_amounts), start=1):
            stype = str(item.get("service_type") or "").strip().lower()
            pkg_id = str(item.get("package_id") or "").strip()
            pkg_type = str(item.get("package_type") or "").strip() or None
            pkg_name = _scrub_provider_terms(item.get("package_name") or _SERVICE_LABELS.get(stype, stype.upper()))
            qty = max(1, int(item.get("quantity") or 1))
            orig_item_amt = max(0, int(item.get("unit_price") or 0)) or child_amt
            child_oid = f"{parent_code}-{idx}"

            extra_obj = {
                "ip": cleaned_ip,
                "batch_code": parent_code,
                "parent_order_code": parent_code,
                "is_bundle_child": True,
                "bundle_id": bundle.id,
                "bundle_slug": bundle.slug,
                "bundle_title": _scrub_provider_terms(bundle.title or ""),
                "item_amount": orig_item_amt,
                "item_amount_formatted": format_currency_vnd(orig_item_amt),
                "gross_amount": child_amt,
                "cash_paid_amount": child_amt,
                "voucher_used_amount": 0,
                "pkg_type": pkg_type or pkg_id,
                "service_id": pkg_id,
            }
            if cleaned_ref:
                extra_obj["ref_code"] = cleaned_ref
            if stype == "hotlike":
                extra_obj["hotlike_type"] = pkg_type or ("moment" if "moment" in pkg_id.lower() else "fire")
            elif stype == "locket":
                extra_obj["show_locket_vip_config"] = str(pkg_type or pkg_id).lower() != "no_dns"
            elif stype == "premium":
                extra_obj["platform"] = pkg_type or pkg_id
            elif stype == "mxh" and target_info.get("comments"):
                extra_obj["comments"] = target_info.get("comments")

            order_kwargs = dict(
                order_id=child_oid,
                service_type=stype,
                package_id=pkg_id,
                package_type=pkg_type,
                package_name=pkg_name,
                amount=int(child_amt),
                amount_formatted=format_currency_vnd(int(child_amt)),
                status="PENDING",
                partner_status="WAITING",
                zalo=cleaned_zalo,
                username=target_info["username"],
                uid=target_info["uid"],
                code=target_info["code"],
                raw_code=target_info["raw_code"],
                link=target_info["link"],
                target=target_info["target"],
                token=secrets.token_hex(16),
                qr_url=qr_url,
                quantity=qty,
                remains=qty if stype in ("hotlike", "mxh") else 0,
                cost_amount=child_costs[idx-1],
                discount_pct=0,
                extra_data=json.dumps(extra_obj, ensure_ascii=False),
                created_at=created_dt,
                expires_at=expires_dt,
            )
            if hasattr(models.Order, "batch_code"):
                order_kwargs["batch_code"] = parent_code
            if hasattr(models.Order, "ip_address"):
                order_kwargs["ip_address"] = cleaned_ip

            child_order = models.Order(**order_kwargs)
            sess.add(child_order)
            created_orders.append(child_order)

            bmap = models.BundleOrderMap(
                bundle_id=bundle.id,
                bundle_slug=bundle.slug,
                parent_order_code=parent_code,
                child_order_code=child_oid,
                service_type=stype,
                status="PENDING",
                created_at=created_dt,
            )
            sess.add(bmap)
            created_maps.append(bmap)

            batch_items_summary.append({
                "order_id": child_oid,
                "service_type": stype,
                "package_id": pkg_id,
                "package_type": pkg_type,
                "package_name": pkg_name,
                "quantity": qty,
                "item_amount": orig_item_amt,
                "amount": int(child_amt),
                "amount_formatted": format_currency_vnd(int(child_amt)),
                "status": "PENDING",
                "target": target_info["target"] or "",
                "bundle_slug": bundle.slug,
            })

        if hasattr(models, "CartBatch"):
            sess.add(models.CartBatch(
                batch_code=parent_code,
                zalo=cleaned_zalo,
                total_amount=int(promo_price),
                amount_formatted=format_currency_vnd(int(promo_price)),
                status="PENDING",
                qr_url=qr_url,
                bank_name=qr_details["bank_name"],
                account_number=qr_details["account_number"],
                account_name=qr_details["account_name"],
                voucher_code=None,
                voucher_discount=0,
                voucher_initial_amount=0,
                voucher_remaining_after=None,
                item_count=len(created_orders),
                items_json=json.dumps(batch_items_summary, ensure_ascii=False),
                expires_at=expires_dt,
                created_at=created_dt,
            ))

        sess.commit()

        try:
            import app as _app_mod
            if hasattr(_app_mod, "invalidate_runtime_caches"):
                _app_mod.invalidate_runtime_caches()
        except Exception:
            pass

        # Sanitize children for client (mask phone, strip provider/internal fields)
        serialized_children = []
        for ch in created_orders:
            cd = ch.sanitize_for_client(exact_match=False, token_match=False)
            cd["batch_code"] = parent_code
            cd["parent_order_code"] = parent_code
            cd["expires_at_ms"] = exp_ms
            cd["server_time_ms"] = server_ms
            serialized_children.append(cd)

        savings_amt, savings_pct = calculate_bundle_savings(original_price, promo_price)
        bundle_pub = serialize_bundle(bundle, public=True)

        _send_bundle_admin_cart_alert(
            parent_code=parent_code,
            bundle_title=_scrub_provider_terms(bundle.title or "Combo Ưu Đãi"),
            batch_items_summary=batch_items_summary,
            original_price=original_price,
            promo_price=promo_price,
            savings_pct=savings_pct,
            zalo=cleaned_zalo,
            client_ip=cleaned_ip,
        )
        bank_info = {
            "bank_id": qr_details["bank_id"],
            "bank_name": qr_details["bank_name"],
            "account_number": qr_details["account_number"],
            "bank_number": qr_details["account_number"],
            "account_name": qr_details["account_name"],
            "bank_holder_name": qr_details["account_name"],
            "content": parent_code,
            "amount": int(promo_price),
        }

        return {
            "ok": True,
            "success": True,
            "order_id": parent_code,
            "order_code": parent_code,
            "batch_code": parent_code,
            "content": parent_code,
            "is_bundle": True,
            "bundle": bundle_pub,
            "status": "PENDING",
            "amount": int(promo_price),
            "total_amount": int(promo_price),
            "amount_formatted": format_currency_vnd(int(promo_price)),
            "original_price": int(original_price),
            "original_price_formatted": format_currency_vnd(int(original_price)),
            "savings_amount": savings_amt,
            "savings_pct": savings_pct,
            "qr_url": qr_url,
            "bank_info": bank_info,
            "bank_name": qr_details["bank_name"],
            "account_number": qr_details["account_number"],
            "bank_number": qr_details["account_number"],
            "account_name": qr_details["account_name"],
            "bank_holder_name": qr_details["account_name"],
            "expires_at": exp_ms,
            "expires_at_ms": exp_ms,
            "server_time": server_ms,
            "server_time_ms": server_ms,
            "children": serialized_children,
            "orders": serialized_children,
        }, 200
    except Exception as exc:
        sess.rollback()
        logger.error("[create_bundle_order error] %s", exc)
        return {
            "ok": False,
            "success": False,
            "msg": "Không thể khởi tạo đơn Combo lúc này. Vui lòng thử lại sau!",
            "error": "Không thể khởi tạo đơn Combo lúc này.",
        }, 500
    finally:
        if own_db:
            sess.close()


# ==============================================================================
# IDEMPOTENT BUNDLE CHILD DISPATCHER
# ==============================================================================


def dispatch_bundle_children(
    parent_order_code: str,
    db=None,
    force: bool = False,
) -> dict:
    """
    Strictly idempotent Combo child dispatcher.

    - Uses per-parent lock + atomic SQL `BundleOrderMap.status` claim
      (`PENDING -> DISPATCHING -> DISPATCHED/COMPLETED`).
    - Calling a second time with `force=False` NEVER re-dispatches children to partners.
    - Promotes child orders to `PAID` (if still `PENDING`/`PARTIAL_PAID`/`EXPIRED`) and
      invokes `services.fulfillment.fulfill_single_order` for each claimed child.
    - Syncs `CartBatch` aggregate status and sends ONE consolidated Telegram summary.
    """
    parent_code = safe_str(parent_order_code, max_len=64).upper()
    if not parent_code:
        return {
            "ok": False,
            "success": False,
            "parent_order_code": "",
            "status": "INVALID",
            "total_children": 0,
            "dispatched_count": 0,
            "skipped_count": 0,
            "failed_count": 0,
            "results": [],
            "error": "Thiếu mã đơn Combo.",
        }

    lock = _get_parent_dispatch_lock(parent_code)
    with lock:
        own_db = db is None
        sess = _new_session() if own_db else db
        try:
            maps = (
                sess.query(models.BundleOrderMap)
                .filter(models.BundleOrderMap.parent_order_code == parent_code)
                .order_by(models.BundleOrderMap.id.asc())
                .all()
            )
            if not maps:
                return {
                    "ok": False,
                    "success": False,
                    "parent_order_code": parent_code,
                    "status": "NOT_FOUND",
                    "total_children": 0,
                    "dispatched_count": 0,
                    "skipped_count": 0,
                    "failed_count": 0,
                    "results": [],
                    "error": f"Không tìm thấy ánh xạ đơn Combo #{parent_code}.",
                }

            map_specs = [
                (m.id, str(m.child_order_code or "").strip().upper(), str(m.service_type or "").strip().lower(), str(m.bundle_slug or ""))
                for m in maps
            ]
            bundle_slug_label = next((s for _, _, _, s in map_specs if s), "")

            import services.fulfillment as fulfillment_mod

            claimable_statuses = ("PENDING", "FAILED") if force else ("PENDING",)
            results: list[dict] = []
            dispatched_count = 0
            skipped_count = 0
            failed_count = 0
            shared_uid_cache: dict[str, str] = {}

            for map_id, child_oid, stype, _slug in map_specs:
                # Atomic SQL transition: PENDING -> DISPATCHING
                claimed = (
                    sess.query(models.BundleOrderMap)
                    .filter(
                        models.BundleOrderMap.id == map_id,
                        models.BundleOrderMap.status.in_(claimable_statuses),
                    )
                    .update({"status": "DISPATCHING"}, synchronize_session=False)
                )
                sess.commit()

                if claimed != 1:
                    sess.expire_all()
                    cur_map = sess.get(models.BundleOrderMap, map_id)
                    skipped_count += 1
                    results.append({
                        "child_order_code": child_oid,
                        "service_type": stype,
                        "ok": True,
                        "skipped": True,
                        "map_status": str(cur_map.status or "DISPATCHED") if cur_map else "DISPATCHED",
                    })
                    continue

                child_order = sess.get(models.Order, child_oid)
                if child_order is None:
                    sess.query(models.BundleOrderMap).filter(models.BundleOrderMap.id == map_id).update(
                        {"status": "FAILED"}, synchronize_session=False
                    )
                    sess.commit()
                    failed_count += 1
                    results.append({
                        "child_order_code": child_oid,
                        "service_type": stype,
                        "ok": False,
                        "skipped": False,
                        "map_status": "FAILED",
                        "error": "Không tìm thấy đơn con trong DB.",
                    })
                    continue

                now_dt = now_gmt7()
                cur_child_status = str(child_order.status or "").strip().upper()
                if cur_child_status in ("PENDING", "WAITING_PAYMENT", "PARTIAL_PAID", "EXPIRED"):
                    child_order.status = "PAID"
                    child_order.paid_at = child_order.paid_at or now_dt
                    child_order.updated_at = now_dt
                    sess.commit()

                try:
                    fulfill_res = fulfillment_mod.fulfill_single_order(
                        child_oid,
                        force=force,
                        resolve_uid_remote=True,
                        uid_cache=shared_uid_cache,
                        notify_fail=True,
                    )
                except Exception as exc:
                    logger.error("[dispatch_bundle_children fulfill error] %s: %s", child_oid, exc)
                    fulfill_res = {"ok": False, "order_id": child_oid, "status": "FAILED", "error": str(exc)}

                ok_flag = bool(isinstance(fulfill_res, dict) and fulfill_res.get("ok"))
                final_child_status = str(
                    (fulfill_res.get("status") if isinstance(fulfill_res, dict) else "") or ""
                ).strip().upper()

                if ok_flag:
                    final_map_status = "COMPLETED" if final_child_status in ("COMPLETED", "DONE") else "DISPATCHED"
                    dispatched_count += 1
                else:
                    final_map_status = "FAILED"
                    failed_count += 1

                sess.query(models.BundleOrderMap).filter(models.BundleOrderMap.id == map_id).update(
                    {"status": final_map_status}, synchronize_session=False
                )
                sess.commit()

                results.append({
                    "child_order_code": child_oid,
                    "service_type": stype,
                    "ok": ok_flag,
                    "skipped": False,
                    "map_status": final_map_status,
                    "order_status": final_child_status or ("PROCESSING" if ok_flag else "FAILED"),
                    "error": None if ok_flag else _scrub_provider_terms(
                        str((fulfill_res.get("error") if isinstance(fulfill_res, dict) else "") or "Lỗi xử lý đơn con.")
                    ),
                })

            # Sync CartBatch aggregate status
            agg_status = "COMPLETED" if (failed_count == 0 and all(
                r.get("map_status") == "COMPLETED" for r in results
            )) else ("FAILED" if failed_count == len(results) else "PROCESSING")
            try:
                agg_status = fulfillment_mod.sync_cart_batch_status(sess, parent_code) or agg_status
            except Exception as sync_err:
                try:
                    sess.rollback()
                except Exception:
                    pass
                logger.warning("[dispatch_bundle_children sync_cart_batch_status warning] %s: %s", parent_code, sync_err)

            # Consolidated Telegram notification (ONLY when at least 1 child was newly dispatched)
            if dispatched_count > 0 or failed_count > 0:
                try:
                    from services.telegram_bot import send_telegram_msg

                    lines = [
                        f"📦 <b>[XỬ LÝ COMBO #{html.escape(parent_code)}]</b>",
                    ]
                    if bundle_slug_label:
                        lines.append(f"• Gói Combo: <code>{html.escape(bundle_slug_label)}</code>")
                    lines.append(
                        f"• Kết quả: <b>{dispatched_count}</b> đã đẩy / <b>{skipped_count}</b> bỏ qua / <b>{failed_count}</b> lỗi"
                    )
                    for r in results:
                        if r.get("skipped"):
                            continue
                        icon = "✅" if r.get("ok") else "❌"
                        lines.append(
                            f"  {icon} <code>{html.escape(str(r.get('child_order_code') or ''))}</code> "
                            f"({html.escape(str(r.get('service_type') or '').upper())}) → {html.escape(str(r.get('map_status') or ''))}"
                        )
                    send_telegram_msg("\n".join(lines))
                except Exception as tg_err:
                    logger.warning("[dispatch_bundle_children telegram warning] %s: %s", parent_code, tg_err)

            return {
                "ok": failed_count == 0,
                "success": failed_count == 0,
                "parent_order_code": parent_code,
                "status": agg_status,
                "total_children": len(map_specs),
                "dispatched_count": dispatched_count,
                "skipped_count": skipped_count,
                "failed_count": failed_count,
                "results": results,
            }
        except Exception:
            try:
                sess.rollback()
            except Exception:
                pass
            raise
        finally:
            if own_db:
                sess.close()
