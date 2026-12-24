"""
Digital Stock Vault, Race-Safe Atomic Purchase, Bulk Delivery (.txt >= 10),
Bulk Import (Duplicate-Skipping), and FIFO Pre-Order Auto-Fulfill Service.

Concurrency & DB Guardrails:
- Works identically on PostgreSQL (`pg8000`) and SQLite WAL mode:
  * PostgreSQL: `SELECT ... FOR UPDATE SKIP LOCKED` + conditional `UPDATE ... WHERE status='available'`.
  * SQLite WAL: `BEGIN IMMEDIATE` serialization (when owning tx) + conditional `UPDATE ... WHERE status='available'`
    + safe retry loop on `OperationalError` / overlapping candidate IDs.
- Conditional atomic wallet debit (`WHERE balance_vnd >= :cost`) inside the SAME transaction as stock claim:
  if `claimed_rows < quantity`, immediately `rollback()` so wallet is NEVER charged and stock is NEVER oversold.
- NEVER uses `func.coalesce`/`func.upper` with literal args inside `.group_by(...)`.
- Always calls `session.rollback()` in `except`.
"""

from __future__ import annotations

from config_manager import config_manager
import hashlib
import html
import json
import logging
import random
import secrets
import time
import urllib.parse
from typing import Any

from sqlalchemy import func
from sqlalchemy.exc import IntegrityError, OperationalError

import models
from services.tg_shop_i18n import SHOP_NAME, fmt_usdt, fmt_vnd, normalize_lang, t
from services.tg_shop_wallet_service import (
    atomic_credit_wallet,
    atomic_debit_wallet,
    award_tg_referral_bonus,
    get_exchange_rate_usdt,
    get_or_create_wallet_user,
    notify_referral_bonus_safe,
)
from utils import format_currency_vnd, now_gmt7

logger = logging.getLogger("tg_shop_stock_service")


def _new_session():
    factory = getattr(models.SessionLocal, "session_factory", None)
    if callable(factory):
        return factory()
    return models.SessionLocal()


def _is_postgres_session(sess) -> bool:
    try:
        bind = sess.get_bind()
        name = str(getattr(getattr(bind, "dialect", None), "name", "") or "").lower()
        return name in ("postgresql", "postgres")
    except Exception:
        return False


def _is_sqlite_session(sess) -> bool:
    try:
        bind = sess.get_bind()
        name = str(getattr(getattr(bind, "dialect", None), "name", "") or "").lower()
        return name == "sqlite"
    except Exception:
        return False


def _is_sqlite_busy_error(exc: Exception) -> bool:
    msg = str(exc or "").lower()
    return any(tok in msg for tok in ("database is locked", "database table is locked", "locked", "busy"))


# ==============================================================================
# 1. CATALOG QUERIES (CATEGORIES, PRODUCTS, LIVE STOCK COUNTS)
# ==============================================================================


STOCK_VAULT_PREMIUM_SYNC_HASH_KEY = "stock_vault_premium_sync_hash"
STOCK_VAULT_UNLIMITED_MODE_KEY = "stock_vault_unlimited_mode"


def is_stock_vault_unlimited(db=None) -> bool:
    """Global unlimited-stock toggle stored in `app_config` (None -> default True for synced Premium products only)."""
    own_db = db is None
    sess = _new_session() if own_db else db
    try:
        row = sess.query(models.AppConfig).filter_by(key=STOCK_VAULT_UNLIMITED_MODE_KEY).first()
        if row and str(row.value or "").strip() != "":
            return str(row.value).strip().lower() in ("1", "true", "yes", "on")
        return False
    except Exception:
        return False
    finally:
        if own_db:
            sess.close()


def _get_unlimited_mode_raw(sess) -> str:
    try:
        row = sess.query(models.AppConfig).filter_by(key=STOCK_VAULT_UNLIMITED_MODE_KEY).first()
        if row and row.value is not None:
            return str(row.value).strip().lower()
    except Exception:
        pass
    return ""


def is_product_stock_unlimited(prod, db=None) -> bool:
    """
    Return True when a product allows unlimited purchases (accepting PAID backorders when finite stock == 0):
    - If admin explicitly set `stock_vault_unlimited_mode = "1"` -> ALL products unlimited.
    - If admin explicitly set `stock_vault_unlimited_mode = "0"` -> ALL products finite.
    - Unset (default): synced Chợ Premium products (`:` in `premium_service_key`) are unlimited by default,
      while custom finite vault products remain strictly finite (preserving race-safety semantics).
    """
    if prod is None:
        return False
    own_db = db is None
    sess = _new_session() if own_db else db
    try:
        raw = _get_unlimited_mode_raw(sess)
        if raw in ("1", "true", "yes", "on"):
            return True
        if raw in ("0", "false", "no", "off"):
            return False
        return ":" in str(getattr(prod, "premium_service_key", "") or "")
    finally:
        if own_db:
            sess.close()


def set_stock_vault_unlimited(enabled: bool, db=None) -> bool:
    own_db = db is None
    sess = _new_session() if own_db else db
    try:
        val = "1" if enabled else "0"
        row = sess.query(models.AppConfig).filter_by(key=STOCK_VAULT_UNLIMITED_MODE_KEY).first()
        if row is None:
            sess.add(models.AppConfig(key=STOCK_VAULT_UNLIMITED_MODE_KEY, value=val))
        else:
            row.value = val
        if own_db:
            sess.commit()
        else:
            sess.flush()
        return bool(enabled)
    except Exception:
        if own_db:
            try:
                sess.rollback()
            except Exception:
                pass
        raise
    finally:
        if own_db:
            sess.close()

_PREMIUM_CAT_ALIASES: dict[str, tuple[str, ...]] = {
    "canva": ("canva", "thiết kế"),
    "youtube": ("youtube", "giải trí"),
    "netflix": ("netflix",),
    "spotify": ("spotify",),
    "chatgpt": ("chatgpt", "openai", "ai"),
    "claude": ("claude", "coding"),
    "vpn": ("vpn", "bảo mật"),
}


def _iter_premium_packages(svc_dict: dict[str, Any]) -> list[tuple[str, dict[str, Any]]]:
    raw_pkgs = svc_dict.get("packages") or svc_dict.get("plans") or svc_dict.get("tiers") or {}
    out: list[tuple[str, dict[str, Any]]] = []
    if isinstance(raw_pkgs, dict):
        for pid in sorted(raw_pkgs.keys()):
            pdata = raw_pkgs.get(pid)
            if isinstance(pdata, dict):
                clean_pid = str(pdata.get("id") or pid).strip().lower()
                if clean_pid:
                    out.append((clean_pid, pdata))
    elif isinstance(raw_pkgs, list):
        for idx, pdata in enumerate(raw_pkgs):
            if isinstance(pdata, dict):
                clean_pid = str(pdata.get("id") or f"pkg_{idx + 1}").strip().lower()
                if clean_pid:
                    out.append((clean_pid, pdata))
    return out


def _read_live_premium_state(sess) -> tuple[dict[str, Any] | None, bool]:
    """Read live (premium_services, market_enabled) from DB `app_config` / `service_configs`."""
    prem_map: dict[str, Any] | None = None
    market_enabled = True
    try:
        cfg_row = sess.query(models.AppConfig).filter_by(key="premium_services").first()
        if cfg_row and cfg_row.value:
            parsed = json.loads(cfg_row.value)
            if isinstance(parsed, dict) and parsed:
                prem_map = parsed
    except Exception as exc:
        logger.warning("[sync_premium_catalog] read app_config warning: %s", exc)
    try:
        svc_row = sess.query(models.ServiceConfig).filter_by(service_key="premium").first()
        if svc_row is not None:
            st_upper = str(getattr(svc_row, "status_state", "") or "").strip().upper()
            market_enabled = bool(svc_row.is_active) and st_upper != "MAINTENANCE"
    except Exception:
        pass
    return prem_map, market_enabled


def sync_premium_catalog_to_stock_vault(
    premium_services: dict[str, Any] | None = None,
    market_enabled: bool | None = None,
    db=None,
    force: bool = False,
) -> dict[str, Any]:
    """
    Mirror 1:1 every service & package from Web Chợ Premium (`?tab=premium`) into
    `DigitalStockCategory` + `DigitalStockProduct` using canonical `premium_service_key = "{svc_id}:{pkg_id}"`.

    Guarantees:
    - Idempotent: preserves product IDs, attached `DigitalStockItem` rows, and `DigitalPreOrder` rows.
    - Zero drift: names, prices (VNĐ), warranty descriptions, and active flags match web 100%.
    - Never deletes historical products/stock; removed packages are marked `is_active = False`.
    - Hash-guarded on `force=False` so routine `/kho` calls incur negligible overhead.
    """
    own_db = db is None
    sess = _new_session() if own_db else db
    try:
        live_map, live_market = _read_live_premium_state(sess)
        prem_map = premium_services if isinstance(premium_services, dict) else live_map
        if not isinstance(prem_map, dict) or not prem_map:
            return {"ok": True, "synced": False, "reason": "no_premium_config"}

        effective_market = bool(live_market) if market_enabled is None else bool(market_enabled)
        normalized_services: list[tuple[str, dict[str, Any], list[tuple[str, dict[str, Any]]]]] = []
        for raw_sid in sorted(prem_map.keys()):
            svc = prem_map.get(raw_sid)
            if not isinstance(svc, dict):
                continue
            sid = str(svc.get("id") or raw_sid).strip().lower()[:32]
            if not sid:
                continue
            pkgs = _iter_premium_packages(svc)
            normalized_services.append((sid, svc, pkgs))

        sig_payload = {
            "v": 2,
            "market_enabled": effective_market,
            "services": [
                {
                    "id": sid,
                    "name": str(svc.get("name") or sid).strip(),
                    "active": bool(svc.get("active", True) is not False and svc.get("is_active", True) is not False),
                    "guide_note": str(svc.get("guide_note") or "").strip(),
                    "packages": [
                        {
                            "id": pid,
                            "name": str(p.get("name") or p.get("duration") or pid).strip(),
                            "price": max(0, int(round(float(p.get("price") or p.get("amount") or 0)))),
                            "desc": str(p.get("desc") or "").strip(),
                            "active": bool(p.get("active", True) is not False),
                        }
                        for pid, p in pkgs
                    ],
                }
                for sid, svc, pkgs in normalized_services
            ],
        }
        digest = hashlib.sha256(
            json.dumps(sig_payload, sort_keys=True, ensure_ascii=False).encode("utf-8")
        ).hexdigest()[:24]

        if not force:
            try:
                hrow = sess.query(models.AppConfig).filter_by(key=STOCK_VAULT_PREMIUM_SYNC_HASH_KEY).first()
                if hrow and str(hrow.value or "").strip() == digest:
                    has_synced_q = sess.query(models.DigitalStockProduct.id).filter(
                        models.DigitalStockProduct.premium_service_key.like("%:%")
                    )
                    if effective_market:
                        has_synced_q = has_synced_q.filter(models.DigitalStockProduct.is_active == True)  # noqa: E712
                    if has_synced_q.first() is not None:
                        return {
                            "ok": True,
                            "synced": False,
                            "reason": "up_to_date",
                            "hash": digest,
                            "services_count": len(normalized_services),
                        }
            except Exception:
                pass

        existing_cats = (
            sess.query(models.DigitalStockCategory)
            .order_by(models.DigitalStockCategory.sort_order.asc(), models.DigitalStockCategory.id.asc())
            .all()
        )
        existing_prods = sess.query(models.DigitalStockProduct).all()

        prod_by_key: dict[str, models.DigitalStockProduct] = {}
        cat_id_by_svc: dict[str, int] = {}
        for p in existing_prods:
            pk = str(p.premium_service_key or "").strip().lower()
            if pk:
                prod_by_key[pk] = p
                if ":" in pk:
                    prefix = pk.split(":", 1)[0]
                    cat_id_by_svc.setdefault(prefix, int(p.category_id))
                else:
                    cat_id_by_svc.setdefault(pk, int(p.category_id))

        cat_by_id = {int(c.id): c for c in existing_cats}

        def _find_or_create_category(svc_id: str, svc_name: str, svc_active: bool, order_idx: int) -> models.DigitalStockCategory:
            mapped_cid = cat_id_by_svc.get(svc_id)
            if mapped_cid and mapped_cid in cat_by_id:
                cat_obj = cat_by_id[mapped_cid]
            else:
                cat_obj = None
                low_name = svc_name.lower()
                for c in existing_cats:
                    c_low = str(c.name_vi or "").strip().lower()
                    if c_low == low_name or c_low == svc_id:
                        cat_obj = c
                        break
                if cat_obj is None:
                    aliases = _PREMIUM_CAT_ALIASES.get(svc_id, ())
                    for c in existing_cats:
                        c_low = str(c.name_vi or "").strip().lower()
                        if any(al in c_low for al in aliases):
                            cat_obj = c
                            break
            if cat_obj is None:
                cat_obj = models.DigitalStockCategory(
                    name_vi=svc_name[:120],
                    name_en=svc_name[:120],
                    name_zh=svc_name[:120],
                    sort_order=order_idx,
                    is_active=bool(effective_market and svc_active),
                )
                sess.add(cat_obj)
                sess.flush()
                existing_cats.append(cat_obj)
                cat_by_id[int(cat_obj.id)] = cat_obj
            else:
                cat_obj.name_vi = svc_name[:120]
                cat_obj.name_en = svc_name[:120]
                cat_obj.name_zh = svc_name[:120]
                cat_obj.sort_order = order_idx
                cat_obj.is_active = bool(effective_market and svc_active)
            cat_id_by_svc[svc_id] = int(cat_obj.id)
            return cat_obj

        created_cnt = 0
        created_product_ids: list[int] = []
        updated_cnt = 0
        deactivated_cnt = 0
        active_keys_seen: set[str] = set()
        sort_counter = 1

        for svc_idx, (sid, svc, pkgs) in enumerate(normalized_services, start=1):
            svc_name = str(svc.get("name") or sid).strip()
            svc_active = bool(svc.get("active", True) is not False and svc.get("is_active", True) is not False)
            svc_guide = str(svc.get("guide_note") or "").strip()
            cat_obj = _find_or_create_category(sid, svc_name, svc_active, svc_idx)

            for pid, p in pkgs:
                pkg_name = str(p.get("name") or p.get("duration") or pid).strip()
                try:
                    price_vnd = max(0, int(round(float(p.get("price") or p.get("amount") or 0))))
                except (TypeError, ValueError):
                    price_vnd = 0
                pkg_active = bool(p.get("active", True) is not False)
                warranty = str(p.get("desc") or svc_guide or "").strip()[:1000]
                full_name = f"{svc_name} — {pkg_name}"[:160] if pkg_name and pkg_name.lower() != svc_name.lower() else svc_name[:160]
                canon_key = f"{sid}:{pid}"[:64]
                active_keys_seen.add(canon_key)
                target_active = bool(effective_market and svc_active and pkg_active)

                existing = prod_by_key.get(canon_key)
                if existing is None:
                    new_prod = models.DigitalStockProduct(
                        category_id=int(cat_obj.id),
                        name_vi=full_name,
                        name_en=full_name,
                        name_zh=full_name,
                        price_vnd=price_vnd,
                        warranty_desc=warranty,
                        is_active=target_active,
                        sort_order=sort_counter,
                        premium_service_key=canon_key,
                    )
                    sess.add(new_prod)
                    sess.flush()
                    prod_by_key[canon_key] = new_prod
                    created_cnt += 1
                    if target_active:
                        created_product_ids.append(int(new_prod.id))
                else:
                    changed = (
                        int(existing.category_id) != int(cat_obj.id)
                        or str(existing.name_vi or "") != full_name
                        or str(existing.name_en or "") != full_name
                        or str(existing.name_zh or "") != full_name
                        or int(existing.price_vnd or 0) != price_vnd
                        or str(existing.warranty_desc or "") != warranty
                        or bool(existing.is_active) != target_active
                        or int(existing.sort_order or 0) != sort_counter
                    )
                    existing.category_id = int(cat_obj.id)
                    existing.name_vi = full_name
                    existing.name_en = full_name
                    existing.name_zh = full_name
                    existing.price_vnd = price_vnd
                    existing.warranty_desc = warranty
                    existing.is_active = target_active
                    existing.sort_order = sort_counter
                    if changed:
                        updated_cnt += 1
                sort_counter += 1

        # Deactivate (never delete) removed synced Premium products
        for pk, p in prod_by_key.items():
            if ":" in pk and pk not in active_keys_seen and bool(p.is_active):
                p.is_active = False
                deactivated_cnt += 1

        hrow = sess.query(models.AppConfig).filter_by(key=STOCK_VAULT_PREMIUM_SYNC_HASH_KEY).first()
        if hrow is None:
            sess.add(models.AppConfig(key=STOCK_VAULT_PREMIUM_SYNC_HASH_KEY, value=digest))
        else:
            hrow.value = digest

        sess.flush()
        if own_db:
            sess.commit()

        logger.info(
            "[sync_premium_catalog] synced=True effective_market=%s created=%s updated=%s deactivated=%s services=%s products=%s",
            effective_market,
            created_cnt,
            updated_cnt,
            deactivated_cnt,
            len(normalized_services),
            len(active_keys_seen),
        )

        # Auto-notify all Telegram-linked customers when brand-new items arrive from Web Chợ Premium
        for new_pid in created_product_ids:
            try:
                from services.telegram_customer_service import broadcast_new_stock_to_customers

                broadcast_new_stock_to_customers(new_pid, event_type="new_item", added_count=0, db=None if own_db else sess)
            except Exception as bc_exc:
                logger.warning("[sync_premium broadcast warning] prod=%s: %s", new_pid, bc_exc)

        return {
            "ok": True,
            "synced": True,
            "hash": digest,
            "created": created_cnt,
            "created_product_ids": created_product_ids,
            "updated": updated_cnt,
            "deactivated": deactivated_cnt,
            "services_count": len(normalized_services),
            "products_count": len(active_keys_seen),
        }
    except Exception as exc:
        logger.warning("[sync_premium_catalog_to_stock_vault error] %s", exc)
        if own_db:
            try:
                sess.rollback()
            except Exception:
                pass
        return {"ok": False, "synced": False, "error": str(exc)}
    finally:
        if own_db:
            sess.close()


def ensure_categories_seeded(db=None) -> int:
    """Idempotently seed default 5 categories if table is empty."""
    try:
        if hasattr(models, "seed_default_digital_stock_categories"):
            return int(models.seed_default_digital_stock_categories(db=db) or 0)
        if hasattr(models, "_seed_default_digital_stock_categories"):
            return int(models._seed_default_digital_stock_categories(session=db) or 0)
    except Exception as exc:
        logger.warning("[ensure_categories_seeded warning] %s", exc)
    return 0


def _get_available_stock_map(sess, product_ids: list[int] | None = None) -> dict[int, int]:
    """Return `{product_id: available_count}` using plain column GROUP BY (PG pg8000 safe)."""
    q = sess.query(
        models.DigitalStockItem.product_id,
        func.count(models.DigitalStockItem.id),
    ).filter(models.DigitalStockItem.status == "available")
    if product_ids is not None:
        if not product_ids:
            return {}
        q = q.filter(models.DigitalStockItem.product_id.in_(list(product_ids)))
    rows = q.group_by(models.DigitalStockItem.product_id).all()
    return {int(pid): int(cnt or 0) for pid, cnt in rows}


def _get_sold_stock_map(sess, product_ids: list[int] | None = None) -> dict[int, int]:
    """Return `{product_id: sold_count}` using plain column GROUP BY."""
    q = sess.query(
        models.DigitalStockItem.product_id,
        func.count(models.DigitalStockItem.id),
    ).filter(models.DigitalStockItem.status == "sold")
    if product_ids is not None:
        if not product_ids:
            return {}
        q = q.filter(models.DigitalStockItem.product_id.in_(list(product_ids)))
    rows = q.group_by(models.DigitalStockItem.product_id).all()
    return {int(pid): int(cnt or 0) for pid, cnt in rows}


def list_categories_with_counts(
    lang: str = "vi",
    active_only: bool = True,
    db=None,
) -> list[dict[str, Any]]:
    """List categories with active product count and total live available stock."""
    code = normalize_lang(lang)
    own_db = db is None
    sess = _new_session() if own_db else db
    try:
        if sess.query(models.DigitalStockCategory.id).first() is None:
            ensure_categories_seeded(db=sess)
            if own_db:
                sess.commit()

        q = sess.query(models.DigitalStockCategory)
        if active_only:
            q = q.filter(models.DigitalStockCategory.is_active == True)  # noqa: E712
        cats = q.order_by(
            models.DigitalStockCategory.sort_order.asc(),
            models.DigitalStockCategory.id.asc(),
        ).all()

        pq = sess.query(models.DigitalStockProduct)
        if active_only:
            pq = pq.filter(models.DigitalStockProduct.is_active == True)  # noqa: E712
        prods = pq.all()
        prod_ids = [int(p.id) for p in prods]
        stock_map = _get_available_stock_map(sess, prod_ids)

        cat_prod_count: dict[int, int] = {}
        cat_stock_sum: dict[int, int] = {}
        cat_has_unlimited: dict[int, bool] = {}
        has_synced_premium = False
        if active_only:
            has_synced_premium = (
                sess.query(models.DigitalStockProduct.id)
                .filter(models.DigitalStockProduct.premium_service_key.like("%:%"))
                .first()
                is not None
            )
        raw_unlim = _get_unlimited_mode_raw(sess)
        for p in prods:
            cid = int(p.category_id)
            cat_prod_count[cid] = cat_prod_count.get(cid, 0) + 1
            cat_stock_sum[cid] = cat_stock_sum.get(cid, 0) + stock_map.get(int(p.id), 0)
            is_prem_prod = ":" in str(getattr(p, "premium_service_key", "") or "")
            if is_prem_prod:
                has_synced_premium = True
            if raw_unlim in ("1", "true", "yes", "on") or (raw_unlim == "" and is_prem_prod):
                cat_has_unlimited[cid] = True

        out = []
        for c in cats:
            cid = int(c.id)
            pcnt = cat_prod_count.get(cid, 0)
            # When live Premium products are synced, hide empty placeholder categories from customer bot
            if active_only and has_synced_premium and pcnt == 0:
                continue
            d = c.to_dict()
            d["name"] = c.get_name(code)
            d["product_count"] = pcnt
            d["total_stock"] = cat_stock_sum.get(cid, 0)
            d["has_unlimited"] = bool(cat_has_unlimited.get(cid, False))
            d["in_stock"] = (d["total_stock"] > 0) or d["has_unlimited"]
            out.append(d)
        return out
    except Exception:
        try:
            sess.rollback()
        except Exception:
            pass
        raise
    finally:
        if own_db:
            sess.close()


def _stock_partner_rate(sess, user, legacy_pct):
    from services.partner_tiers import enabled, get_partner_profile
    if not enabled(config_manager.load_config() or {}):
        return legacy_pct
    try:
        rates = get_partner_profile(sess, chat_id=user.chat_id)["discounts"]
        return max(float(legacy_pct or 0), rates["premium"]) if bool(user.is_partner) else rates["premium"]
    except Exception:
        return 0


def _guard_stock_price(sess, product_id, retail, pct):
    from services.partner_tiers import enabled, protect_price
    if not enabled(config_manager.load_config() or {}):
        return _compute_discounted_unit_price(retail, pct)
    costs = sess.query(models.DigitalStockItem.acquisition_cost_vnd).filter(
        models.DigitalStockItem.product_id == int(product_id), models.DigitalStockItem.status == "available"
    ).all()
    cost = max(int(r[0]) for r in costs) if costs and all(r[0] is not None for r in costs) else None
    return protect_price(retail, pct, cost)["amount"]


def _compute_discounted_unit_price(base_price_vnd: int, partner_discount_pct: float = 0.0) -> int:
    base = max(0, int(base_price_vnd or 0))
    pct = max(0.0, min(90.0, float(partner_discount_pct or 0.0)))
    if pct <= 0.0 or base <= 0:
        return base
    return max(0, int(round(base * (100.0 - pct) / 100.0)))


def list_products_in_category(
    category_id: int | None = None,
    lang: str = "vi",
    active_only: bool = True,
    partner_discount_pct: float = 0.0,
    exchange_rate_usdt: float | None = None,
    db=None,
) -> list[dict[str, Any]]:
    """List products (for one category or all) with live stock, VNĐ/USDT prices & partner price."""
    code = normalize_lang(lang)
    own_db = db is None
    sess = _new_session() if own_db else db
    try:
        rate = float(exchange_rate_usdt) if exchange_rate_usdt else get_exchange_rate_usdt(db=sess)
        q = sess.query(models.DigitalStockProduct)
        if category_id is not None:
            q = q.filter(models.DigitalStockProduct.category_id == int(category_id))
        if active_only:
            q = q.filter(models.DigitalStockProduct.is_active == True)  # noqa: E712
        prods = q.order_by(
            models.DigitalStockProduct.sort_order.asc(),
            models.DigitalStockProduct.id.asc(),
        ).all()

        pids = [int(p.id) for p in prods]
        avail_map = _get_available_stock_map(sess, pids)
        sold_map = _get_sold_stock_map(sess, pids)

        out = []
        raw_unlim = _get_unlimited_mode_raw(sess)
        for p in prods:
            d = p.to_dict()
            pid = int(p.id)
            list_p = int(p.price_vnd or 0)
            partner_p = _guard_stock_price(sess, pid, list_p, partner_discount_pct)
            avail = avail_map.get(pid, 0)
            is_prem_prod = ":" in str(getattr(p, "premium_service_key", "") or "")
            unlim = raw_unlim in ("1", "true", "yes", "on") or (raw_unlim == "" and is_prem_prod)
            d["name"] = p.get_name(code)
            d["stock"] = avail
            d["available_stock"] = avail
            d["sold_count"] = sold_map.get(pid, 0)
            d["unlimited_stock"] = unlim
            d["in_stock"] = (avail > 0) or unlim
            d["price_usdt"] = round(list_p / rate, 4) if rate > 0 else 0.0
            d["partner_price_vnd"] = partner_p
            d["partner_price_vnd_formatted"] = fmt_vnd(partner_p)
            d["partner_price_usdt"] = round(partner_p / rate, 4) if rate > 0 else 0.0
            out.append(d)
        return out
    except Exception:
        try:
            sess.rollback()
        except Exception:
            pass
        raise
    finally:
        if own_db:
            sess.close()


def get_product_detail(
    product_id: int,
    lang: str = "vi",
    partner_discount_pct: float = 0.0,
    exchange_rate_usdt: float | None = None,
    db=None,
) -> dict[str, Any] | None:
    code = normalize_lang(lang)
    own_db = db is None
    sess = _new_session() if own_db else db
    try:
        prod = sess.get(models.DigitalStockProduct, int(product_id))
        if prod is None:
            return None
        cat = sess.get(models.DigitalStockCategory, int(prod.category_id))
        rate = float(exchange_rate_usdt) if exchange_rate_usdt else get_exchange_rate_usdt(db=sess)
        avail = (
            sess.query(func.count(models.DigitalStockItem.id))
            .filter(
                models.DigitalStockItem.product_id == prod.id,
                models.DigitalStockItem.status == "available",
            )
            .scalar()
            or 0
        )
        list_p = int(prod.price_vnd or 0)
        partner_p = _guard_stock_price(sess, prod.id, list_p, partner_discount_pct)
        raw_unlim = _get_unlimited_mode_raw(sess)
        is_prem_prod = ":" in str(getattr(prod, "premium_service_key", "") or "")
        unlim = raw_unlim in ("1", "true", "yes", "on") or (raw_unlim == "" and is_prem_prod)
        d = prod.to_dict()
        d["name"] = prod.get_name(code)
        d["category_name"] = cat.get_name(code) if cat is not None else ""
        d["stock"] = int(avail)
        d["available_stock"] = int(avail)
        d["unlimited_stock"] = unlim
        d["in_stock"] = (int(avail) > 0) or unlim
        d["price_usdt"] = round(list_p / rate, 4) if rate > 0 else 0.0
        d["partner_price_vnd"] = partner_p
        d["partner_price_vnd_formatted"] = fmt_vnd(partner_p)
        d["partner_price_usdt"] = round(partner_p / rate, 4) if rate > 0 else 0.0
        return d
    except Exception:
        try:
            sess.rollback()
        except Exception:
            pass
        return None
    finally:
        if own_db:
            sess.close()


# ==============================================================================
# 2. ATOMIC RACE-CONDITION-SAFE STOCK PURCHASE (PG + SQLITE WAL)
# ==============================================================================


def _claim_available_stock_items_in_tx(
    sess,
    product_id: int,
    quantity: int,
    order_code: str,
    buyer_chat_id: str,
    now_dt,
) -> tuple[bool, list[str], int]:
    """
    Atomically claim `quantity` available `DigitalStockItem` rows inside the current transaction.
    - PostgreSQL: uses `FOR UPDATE SKIP LOCKED` to skip rows locked by concurrent transactions.
    - SQLite WAL: uses conditional `UPDATE ... WHERE id IN (...) AND status = 'available'`.
    Returns `(claimed_ok, secret_payloads, live_available_count)`.
    """
    is_pg = _is_postgres_session(sess)
    q = (
        sess.query(models.DigitalStockItem)
        .filter(
            models.DigitalStockItem.product_id == int(product_id),
            models.DigitalStockItem.status == "available",
        )
        .order_by(models.DigitalStockItem.id.asc())
        .limit(int(quantity))
    )
    if is_pg:
        q = q.with_for_update(skip_locked=True)

    candidates = q.all()
    if len(candidates) < quantity:
        avail_cnt = int(
            sess.query(func.count(models.DigitalStockItem.id))
            .filter(
                models.DigitalStockItem.product_id == int(product_id),
                models.DigitalStockItem.status == "available",
            )
            .scalar()
            or 0
        )
        return False, [], avail_cnt

    cand_ids = [int(it.id) for it in candidates]
    payload_by_id = {int(it.id): str(it.secret_payload or "") for it in candidates}

    updated = (
        sess.query(models.DigitalStockItem)
        .filter(
            models.DigitalStockItem.id.in_(cand_ids),
            models.DigitalStockItem.status == "available",
        )
        .update(
            {
                "status": "sold",
                "order_code": str(order_code)[:64],
                "buyer_chat_id": str(buyer_chat_id)[:64],
                "sold_at": now_dt,
            },
            synchronize_session=False,
        )
    )
    if int(updated or 0) != quantity:
        avail_cnt = int(
            sess.query(func.count(models.DigitalStockItem.id))
            .filter(
                models.DigitalStockItem.product_id == int(product_id),
                models.DigitalStockItem.status == "available",
            )
            .scalar()
            or 0
        )
        return False, [], avail_cnt

    items = [payload_by_id[i] for i in cand_ids]
    return True, items, 0


def read_claimed_stock_cost(sess, order_code: str, quantity: int) -> int | None:
    """Return acquisition cost of the exact FIFO items claimed for an order, if all are known."""
    costs = sess.query(models.DigitalStockItem.acquisition_cost_vnd).filter(
        models.DigitalStockItem.order_code == str(order_code)[:64],
        models.DigitalStockItem.status == "sold",
    ).all()
    if len(costs) != int(quantity) or any(row[0] is None or int(row[0]) < 0 for row in costs):
        return None
    return sum(int(row[0]) for row in costs)


def _sync_digital_order_record(
    sess,
    order_code: str,
    product: models.DigitalStockProduct,
    quantity: int,
    total_paid_vnd: int,
    chat_id: str,
    zalo_phone: str = "",
    source: str = "telegram_bot",
    coupon_code: str = "",
    coupon_discount_vnd: int = 0,
    now_dt=None,
) -> None:
    """Create a synced `models.Order` row inside the active DB transaction."""
    ts = now_dt or now_gmt7()
    stock_cost = read_claimed_stock_cost(sess, order_code, quantity)
    extra = {
        "source": source,
        "product_id": int(product.id),
        "category_id": int(product.category_id),
        "telegram_chat_id": str(chat_id),
        "customer_tg_chat_id": str(chat_id),
        "voucher_code": coupon_code or None,
        "voucher_discount": int(coupon_discount_vnd or 0),
        "digital_stock_auto": True,
        "stock_cost_verified": stock_cost is not None,
        "partner_cost_amount": stock_cost,
    }
    order = models.Order(
        order_id=str(order_code)[:32],
        service_type="digital_stock",
        package_id=str(product.id),
        package_type="digital_stock",
        package_name=f"{product.name_vi} x{quantity}",
        amount=int(total_paid_vnd),
        amount_formatted=format_currency_vnd(int(total_paid_vnd)),
        status="COMPLETED",
        partner_status="DELIVERED",
        zalo=str(zalo_phone or "")[:32],
        target=f"tg:{chat_id}",
        token=secrets.token_hex(16),
        quantity=int(quantity),
        delivered=int(quantity),
        remains=0,
        cost_amount=stock_cost or 0,
        discount_pct=0,
        telegram_chat_id=str(chat_id)[:64],
        extra_data=json.dumps(extra, ensure_ascii=False),
        created_at=ts,
        paid_at=ts,
        completed_at=ts,
        updated_at=ts,
    )
    sess.add(order)
    sess.flush()


def quote_digital_stock(db, chat_id, product_id, quantity, coupon_code="", apply_partner_discount=True):
    """Read-only stock quote using the same guarded unit price and voucher validation as checkout."""
    qty = int(quantity)
    prod = db.get(models.DigitalStockProduct, int(product_id))
    if prod is None or not bool(prod.is_active) or not 1 <= qty <= 500:
        return {"ok": False, "error": "Sản phẩm hoặc số lượng không hợp lệ."}
    user, _ = get_or_create_wallet_user(chat_id, db=db)
    if user.is_banned:
        return {"ok": False, "error": "Tài khoản đang bị khóa."}
    pct = float(user.partner_discount_pct or 0) if apply_partner_discount and bool(user.is_partner) else 0
    pct = _stock_partner_rate(db, user, pct) if apply_partner_discount else 0
    total = _guard_stock_price(db, prod.id, int(prod.price_vnd or 0), pct) * qty
    if coupon_code:
        voucher = models.validate_refund_voucher(db, code=coupon_code, order_amount=total, candidates=[user.zalo_phone, str(chat_id)])
        if not voucher.get("ok"):
            return voucher
        total = int(voucher["final_amount"])
    return {"ok": True, "product_name": str(prod.name_vi or ""), "total": total}


def purchase_digital_stock(
    chat_id: str | int,
    product_id: int,
    quantity: int = 1,
    coupon_code: str = "",
    apply_partner_discount: bool = True,
    source: str = "telegram_bot",
    db=None,
    request_nonce: str = "",
    expected_total: int | None = None,
) -> dict[str, Any]:
    """
    Execute an atomic, race-condition-safe purchase from the Digital Stock Vault:
      1. Validate product, quantity, user ban status & pricing (partner discount + optional DTHub RefundVoucher).
      2. Conditional atomic wallet debit (`balance_vnd >= final_cost`, `rowcount == 1`).
      3. Atomic stock item claim (`status='available' -> 'sold'`, `rowcount == quantity`).
         If `< quantity`, immediately `rollback()` wallet debit & voucher!
      4. Sync `Order` row + credit `referrer_chat_id` bonus atomically in same commit.
    """
    cid = str(chat_id or "").strip()[:64]
    qty = int(quantity or 0)
    if not cid:
        return {"ok": False, "error_code": "invalid_user", "error": "Thiếu chat_id."}
    if qty < 1 or qty > 500:
        return {"ok": False, "error_code": "invalid_quantity", "error": "Số lượng phải từ 1 đến 500."}

    clean_coupon = str(coupon_code or "").strip().upper()
    if request_nonce:
        import hashlib
        stable_order_code = "BUY" + hashlib.sha256(f"tg-stock:{cid}:{request_nonce}".encode()).hexdigest()[:20].upper()
    else:
        stable_order_code = ""
    own_db = db is None
    max_attempts = 20

    for attempt in range(max_attempts):
        sess = _new_session() if own_db else db
        try:
            if stable_order_code and sess.get(models.Order, stable_order_code) is not None:
                return {"ok": False, "error_code": "already_processed", "order_code": stable_order_code,
                        "error": "Giao dịch đã được ghi nhận. Kiểm tra Đơn của tôi trước khi mua lại."}
            prod = sess.get(models.DigitalStockProduct, int(product_id))
            if prod is None or not bool(prod.is_active):
                if own_db:
                    sess.rollback()
                return {"ok": False, "error_code": "product_not_found", "error": "Sản phẩm không tồn tại hoặc đang ngừng bán."}

            user, _ = get_or_create_wallet_user(cid, db=sess)
            if bool(user.is_banned):
                if own_db:
                    sess.rollback()
                return {"ok": False, "error_code": "banned", "error": "Tài khoản đang bị tạm khóa."}

            # Pre-check available stock before touching voucher/wallet
            allow_unlimited = is_product_stock_unlimited(prod, db=sess)
            use_manual_dm = allow_unlimited
            avail_now = int(
                sess.query(func.count(models.DigitalStockItem.id))
                .filter(
                    models.DigitalStockItem.product_id == prod.id,
                    models.DigitalStockItem.status == "available",
                )
                .scalar()
                or 0
            )
            use_unlimited_backorder = use_manual_dm
            if not use_manual_dm and avail_now < qty:
                if own_db:
                    sess.rollback()
                return {
                    "ok": False,
                    "error_code": "out_of_stock",
                    "available_stock": avail_now,
                    "error": f"Kho không đủ hàng (còn {avail_now}, cần {qty}).",
                }

            disc_pct = (
                float(user.partner_discount_pct or 0.0)
                if (apply_partner_discount and bool(user.is_partner) and float(user.partner_discount_pct or 0.0) > 0)
                else 0.0
            )
            list_unit_price = int(prod.price_vnd or 0)
            disc_pct = _stock_partner_rate(sess, user, disc_pct) if apply_partner_discount else 0
            unit_price = _guard_stock_price(sess, prod.id, list_unit_price, disc_pct)
            subtotal_vnd = unit_price * qty

            order_code = stable_order_code or f"BUY{secrets.token_hex(4).upper()}"
            coupon_discount_vnd = 0
            applied_coupon = ""

            if clean_coupon and subtotal_vnd > 0:
                v_cands = [x for x in (user.zalo_phone, cid) if str(x or "").strip()]
                v_res = models.consume_refund_voucher(
                    sess,
                    code=clean_coupon,
                    order_id=order_code,
                    order_amount=subtotal_vnd,
                    candidates=v_cands,
                )
                if not v_res.get("ok"):
                    if own_db:
                        sess.rollback()
                    return {
                        "ok": False,
                        "error_code": "invalid_coupon",
                        "error": str(v_res.get("error") or "Mã giảm giá không hợp lệ."),
                    }
                coupon_discount_vnd = max(0, int(v_res.get("discount_amount") or 0))
                applied_coupon = str(v_res.get("code") or clean_coupon).upper()

            final_cost_vnd = max(0, subtotal_vnd - coupon_discount_vnd)
            if expected_total is not None and int(expected_total) != final_cost_vnd:
                sess.rollback()
                return {"ok": False, "error_code": "price_changed", "error": "Giá đã thay đổi. Vui lòng xem lại giá và xác nhận mới."}
            rate = get_exchange_rate_usdt(db=sess)
            cost_usdt = round(final_cost_vnd / rate, 4) if rate > 0 else 0.0

            # Step 1: Conditional atomic wallet debit
            deb_ok, bal_after, deb_reason = atomic_debit_wallet(
                db=sess,
                chat_id=cid,
                amount_vnd=final_cost_vnd,
                tx_type="purchase",
                tx_code=order_code,
                note=f"Mua {prod.name_vi} x{qty}" + (f" (Voucher {applied_coupon} -{coupon_discount_vnd}đ)" if applied_coupon else ""),
                amount_usdt=cost_usdt,
                auto_commit=False,
            )
            if not deb_ok:
                sess.rollback()
                return {
                    "ok": False,
                    "error_code": deb_reason,
                    "needed_vnd": final_cost_vnd,
                    "balance_vnd": bal_after,
                    "shortfall_vnd": max(0, final_cost_vnd - bal_after),
                    "error": "Số dư ví không đủ để thanh toán.",
                }

            # Step 2: Atomic stock item claim (strict rowcount == qty) for finite auto-deliver products,
            # or skip auto-delivery entirely for manual admin DM handoff (@dth260106).
            now_dt = now_gmt7()
            items: list[str] = []
            if not use_unlimited_backorder:
                claimed_ok, items, live_avail = _claim_available_stock_items_in_tx(
                    sess=sess,
                    product_id=prod.id,
                    quantity=qty,
                    order_code=order_code,
                    buyer_chat_id=cid,
                    now_dt=now_dt,
                )
                if not claimed_ok:
                    sess.rollback()
                    if live_avail >= qty and attempt < max_attempts - 1:
                        time.sleep(random.uniform(0.005, 0.025))
                        continue
                    return {
                        "ok": False,
                        "error_code": "out_of_stock",
                        "available_stock": live_avail,
                        "error": f"Kho không đủ hàng (còn {live_avail}, cần {qty}).",
                    }

            # Step 3: Sync Order table + Referral bonus
            _sync_digital_order_record(
                sess=sess,
                order_code=order_code,
                product=prod,
                quantity=qty,
                total_paid_vnd=final_cost_vnd,
                chat_id=cid,
                zalo_phone=str(user.zalo_phone or ""),
                source=source,
                coupon_code=applied_coupon,
                coupon_discount_vnd=coupon_discount_vnd,
                now_dt=now_dt,
            )

            bonus_info = award_tg_referral_bonus(
                db=sess,
                buyer_chat_id=cid,
                purchase_amount_vnd=final_cost_vnd,
                order_code=order_code,
            )

            user_lang = str(user.lang or "vi")
            prod_name_local = prod.get_name(user_lang)
            warranty_desc = str(prod.warranty_desc or "").strip() or "Bảo hành theo quy định DTHub"

            if use_unlimited_backorder:
                try:
                    ord_row = sess.get(models.Order, order_code)
                    if ord_row is not None:
                        ord_row.status = "PAID"
                        if hasattr(ord_row, "set_extra"):
                            ord_row.set_extra("fulfillment_mode", "manual_admin_dm")
                            ord_row.set_extra("tg_chat_id", cid)
                            ord_row.set_extra("stock_product_id", int(prod.id))
                except Exception:
                    pass

            if own_db:
                sess.commit()
            else:
                sess.flush()

            notify_referral_bonus_safe(bonus_info)
            if use_unlimited_backorder:
                try:
                    from services.telegram_bot import send_telegram_msg

                    alert_kb = {
                        "inline_keyboard": [
                            [
                                {"text": "✅ Đã giao cho khách", "callback_data": f"sh:odone:{order_code}"[:64]},
                                {"text": "📋 Chi tiết", "callback_data": f"o:v:{order_code}"[:64]},
                            ],
                            [
                                {"text": "↩️ Hoàn 100% về ví", "callback_data": f"sh:oref:{order_code}"[:64]},
                                {"text": "🤖 DS Đơn Tele", "callback_data": "sh:ord:R:1"},
                            ],
                        ]
                    }
                    send_telegram_msg(
                        f"🛍 <b>ĐƠN HÀNG MỚI — CHỜ KHÁCH NHẮN @dth260106 #{html.escape(order_code)}</b>\n"
                        "<blockquote>"
                        f"• Sản phẩm: <b>{html.escape(str(prod.name_vi or ''))}</b> × <b>{qty}</b>\n"
                        f"• Khách Tele: <code>{html.escape(cid)}</code>\n"
                        f"• Đã trừ ví: <b>{fmt_vnd(final_cost_vnd)}</b>\n"
                        "• Trạng thái: <b>ĐÃ THANH TOÁN — GIAO THỦ CÔNG QUA @dth260106</b>"
                        "</blockquote>",
                        reply_markup=alert_kb,
                    )
                except Exception:
                    pass

            return {
                "ok": True,
                "order_code": order_code,
                "unlimited_backorder": use_unlimited_backorder,
                "manual_admin_dm": use_unlimited_backorder,
                "product_id": int(prod.id),
                "category_id": int(prod.category_id),
                "product_name": prod_name_local,
                "product_name_vi": str(prod.name_vi or ""),
                "quantity": qty,
                "list_unit_price_vnd": list_unit_price,
                "unit_price_vnd": unit_price,
                "partner_discount_pct": disc_pct,
                "subtotal_vnd": subtotal_vnd,
                "coupon_code": applied_coupon,
                "coupon_discount_vnd": coupon_discount_vnd,
                "total_paid_vnd": final_cost_vnd,
                "total_paid_usdt": cost_usdt,
                "exchange_rate_usdt": rate,
                "balance_after_vnd": bal_after,
                "items": items,
                "warranty_desc": warranty_desc,
                "referral_bonus_vnd": int(bonus_info.get("bonus_vnd") or 0),
                "lang": user_lang,
            }
        except OperationalError as op_exc:
            try:
                sess.rollback()
            except Exception:
                pass
            if _is_sqlite_busy_error(op_exc) and attempt < max_attempts - 1:
                time.sleep(random.uniform(0.01, 0.05))
                continue
            logger.error("[purchase_digital_stock OperationalError] %s", op_exc)
            return {"ok": False, "error_code": "db_busy", "error": "Hệ thống đang bận, vui lòng thử lại sau giây lát."}
        except Exception as exc:
            try:
                sess.rollback()
            except Exception:
                pass
            logger.error("[purchase_digital_stock error] chat=%s prod=%s: %s", cid, product_id, exc)
            return {"ok": False, "error_code": "internal_error", "error": str(exc)}
        finally:
            if own_db:
                sess.close()

    return {"ok": False, "error_code": "concurrency_retry_exhausted", "error": "Vui lòng thử lại sau giây lát."}


# ==============================================================================
# 3. DELIVERY HELPER (INLINE + .TXT DOCUMENT WHEN QUANTITY >= 10)
# ==============================================================================


def _safe_escaped_preview(lines: list[str], max_len: int = 2400) -> str:
    """Escape plain-text lines to HTML and truncate cleanly without splitting HTML entities like &amp;."""
    escaped = html.escape("\n".join(str(x) for x in lines))
    if len(escaped) <= max_len:
        return escaped
    cut = escaped[:max_len]
    amp_idx = cut.rfind("&")
    if amp_idx != -1 and ";" not in cut[amp_idx:]:
        cut = cut[:amp_idx]
    return cut + "..."


def deliver_items_to_customer(
    chat_id: str | int,
    order_code: str,
    product_name: str,
    items: list[str],
    total_paid_vnd: int,
    balance_after_vnd: int | None = None,
    warranty_desc: str = "",
    lang: str = "vi",
    exchange_rate_usdt: float = 25500.0,
    coupon_code: str = "",
    coupon_discount_vnd: int = 0,
    is_preorder: bool = False,
    manual_admin_dm: bool = False,
    quantity: int | None = None,
) -> dict[str, Any]:
    """
    Deliver purchased/pre-ordered items to customer via `@huonglyai_bot`.
    - When `manual_admin_dm=True`: never auto-deliver raw credentials; direct customer to DM `@dth260106`.
    - Otherwise, if `len(items) >= 10`, ALSO sends a `.txt` document attachment via `send_customer_document`.
    """
    from services.telegram_customer_service import send_customer_document, send_customer_message
    from services.tg_shop_i18n import SUPPORT_TELEGRAM
    from services.tg_shop_keyboards import build_back_home_keyboard

    code = normalize_lang(lang)
    cid = str(chat_id)
    safe_prod_name = str(product_name or "")[:150]
    safe_warranty = str(warranty_desc or "DTHub")[:250]

    if manual_admin_dm:
        qty_disp = int(quantity or len(items) or 1)
        admin_handle = str(SUPPORT_TELEGRAM or "@dth260106").strip()
        admin_user = admin_handle.lstrip("@")
        prefill_txt = urllib.parse.quote(f"Xin chào Admin, mình gửi mã đơn #{order_code} ({safe_prod_name} x{qty_disp}) để nhận hàng ạ!")
        admin_url = f"https://t.me/{admin_user}?text={prefill_txt}"
        coupon_line = ""
        if coupon_code and coupon_discount_vnd > 0:
            coupon_line = t(
                "stock_coupon_line",
                code,
                coupon_code=html.escape(coupon_code),
                coupon_discount_vnd=fmt_vnd(coupon_discount_vnd),
            )
        if code == "en":
            msg = (
                "✅ <b>PAYMENT CONFIRMED — CONTACT ADMIN TO RECEIVE ORDER</b>\n"
                "<blockquote>"
                f"• Order ID: <code>#{html.escape(str(order_code))}</code>\n"
                f"• Product: <b>{html.escape(safe_prod_name)}</b> × <b>{qty_disp}</b>\n"
                f"• Paid: <b>{fmt_vnd(total_paid_vnd)}</b> (≈ <b>{fmt_usdt(total_paid_vnd, exchange_rate_usdt)} USDT</b>)\n"
                f"{coupon_line}"
                f"• Wallet balance: <b>{fmt_vnd(balance_after_vnd or 0)}</b>\n"
                f"• Warranty: {html.escape(safe_warranty)}"
                "</blockquote>\n"
                f"📩 Please message Admin directly on Telegram <b>{html.escape(admin_handle)}</b> with order code <code>#{html.escape(str(order_code))}</code> to receive your account!"
            )
            btn_lbl = f"📩 Message Admin {admin_handle}"
        elif code == "zh":
            msg = (
                "✅ <b>支付成功 — 请私信管理员领取商品</b>\n"
                "<blockquote>"
                f"• 订单号：<code>#{html.escape(str(order_code))}</code>\n"
                f"• 商品：<b>{html.escape(safe_prod_name)}</b> × <b>{qty_disp}</b>\n"
                f"• 实付：<b>{fmt_vnd(total_paid_vnd)}</b> (≈ <b>{fmt_usdt(total_paid_vnd, exchange_rate_usdt)} USDT</b>)\n"
                f"{coupon_line}"
                f"• 剩余余额：<b>{fmt_vnd(balance_after_vnd or 0)}</b>\n"
                f"• 质保：{html.escape(safe_warranty)}"
                "</blockquote>\n"
                f"📩 请私信管理员 Telegram <b>{html.escape(admin_handle)}</b> 并发送订单号 <code>#{html.escape(str(order_code))}</code> 领取账号！"
            )
            btn_lbl = f"📩 私信管理员 {admin_handle}"
        else:
            msg = (
                "✅ <b>THANH TOÁN THÀNH CÔNG — NHẮN ADMIN ĐỂ NHẬN HÀNG</b>\n"
                "<blockquote>"
                f"• Mã đơn: <code>#{html.escape(str(order_code))}</code>\n"
                f"• Sản phẩm: <b>{html.escape(safe_prod_name)}</b> × <b>{qty_disp}</b>\n"
                f"• Đã thanh toán: <b>{fmt_vnd(total_paid_vnd)}</b> (≈ <b>{fmt_usdt(total_paid_vnd, exchange_rate_usdt)} USDT</b>)\n"
                f"{coupon_line}"
                f"• Số dư ví còn lại: <b>{fmt_vnd(balance_after_vnd or 0)}</b>\n"
                f"• Bảo hành: {html.escape(safe_warranty)}"
                "</blockquote>\n"
                f"📩 <b>Vui lòng nhắn riêng cho Admin qua Telegram {html.escape(admin_handle)}</b> kèm mã đơn <code>#{html.escape(str(order_code))}</code> để được kích hoạt &amp; bàn giao!"
            )
            btn_lbl = f"📩 Nhắn Admin {admin_handle}"
        kb = {
            "inline_keyboard": [
                [{"text": btn_lbl, "url": admin_url}],
                [{"text": t("btn_back_main", code), "callback_data": "shop:home"}],
            ]
        }
        msg_ok, msg_err = send_customer_message(cid, msg, reply_markup=kb)
        return {
            "message_sent": bool(msg_ok),
            "message_error": msg_err,
            "document_sent": False,
            "document_error": "",
            "manual_admin_dm": True,
        }

    qty = len(items)
    if qty >= 10:
        preview_lines = items[:5] + [f"... (+{qty - 5} items in attached .txt file)"]
    else:
        preview_lines = items
    preview_txt = _safe_escaped_preview(preview_lines, max_len=2400)

    if is_preorder:
        msg = t(
            "preorder_fulfilled_body",
            code,
            preorder_code=html.escape(str(order_code)),
            product_name=html.escape(safe_prod_name),
            quantity=qty,
            total_paid_vnd=fmt_vnd(total_paid_vnd),
            items_preview=preview_txt,
        )
    else:
        coupon_line = ""
        if coupon_code and coupon_discount_vnd > 0:
            coupon_line = t(
                "stock_coupon_line",
                code,
                coupon_code=html.escape(coupon_code),
                coupon_discount_vnd=fmt_vnd(coupon_discount_vnd),
            )
        header = t("buy_success_header", code)
        body = t(
            "buy_success_body",
            code,
            order_code=html.escape(str(order_code)),
            product_name=html.escape(safe_prod_name),
            quantity=qty,
            total_paid_vnd=fmt_vnd(total_paid_vnd),
            total_paid_usdt=fmt_usdt(total_paid_vnd, exchange_rate_usdt),
            coupon_used_line=coupon_line,
            balance_after_vnd=fmt_vnd(balance_after_vnd or 0),
            warranty_desc=html.escape(safe_warranty),
            items_preview=preview_txt,
        )
        msg = f"{header}\n{body}"

    msg_ok, msg_err = send_customer_message(cid, msg, reply_markup=build_back_home_keyboard(code))

    doc_sent = False
    doc_err = ""
    if qty >= 10:
        filename = f"{order_code}_{qty}items.txt"
        file_bytes = ("\n".join(str(x) for x in items) + "\n").encode("utf-8")
        caption = t(
            "buy_bulk_doc_caption",
            code,
            order_code=html.escape(str(order_code)),
            product_name=html.escape(safe_prod_name),
            quantity=qty,
            shop_name=SHOP_NAME,
        )
        doc_sent, doc_err = send_customer_document(cid, filename, file_bytes, caption=caption)

    return {
        "message_sent": bool(msg_ok),
        "message_error": msg_err,
        "document_sent": bool(doc_sent),
        "document_error": doc_err,
    }


# ==============================================================================
# 4. PRE-ORDER CREATE, ATOMIC CANCEL & FIFO AUTO-FULFILL
# ==============================================================================


def create_digital_preorder(
    chat_id: str | int,
    product_id: int,
    quantity: int = 1,
    db=None,
    request_nonce: str = "",
    expected_total: int | None = None,
) -> dict[str, Any]:
    """Create a FIFO pre-order by atomically holding wallet balance (`tx_type='preorder_hold'`)."""
    cid = str(chat_id or "").strip()[:64]
    qty = int(quantity or 0)
    if not cid or qty < 1 or qty > 100:
        return {"ok": False, "error_code": "invalid_quantity", "error": "Số lượng đặt trước phải từ 1 đến 100."}

    if request_nonce:
        import hashlib
        fixed_code = "PRE" + hashlib.sha256(f"tg-preorder:{cid}:{request_nonce}".encode()).hexdigest()[:20].upper()
    else:
        fixed_code = ""
    own_db = db is None
    sess = _new_session() if own_db else db
    try:
        if fixed_code and sess.query(models.DigitalPreOrder).filter_by(preorder_code=fixed_code).first():
            return {"ok": False, "error_code": "already_processed", "error": "Đã có đơn đặt trước này. Kiểm tra lịch sử trước khi đặt lại."}
        prod = sess.get(models.DigitalStockProduct, int(product_id))
        if prod is None or not bool(prod.is_active):
            if own_db:
                sess.rollback()
            return {"ok": False, "error_code": "product_not_found", "error": "Sản phẩm không tồn tại."}

        user, _ = get_or_create_wallet_user(cid, db=sess)
        if bool(user.is_banned):
            if own_db:
                sess.rollback()
            return {"ok": False, "error_code": "banned", "error": "Tài khoản đang bị khóa."}

        disc_pct = float(user.partner_discount_pct or 0.0) if bool(user.is_partner) else 0.0
        disc_pct = _stock_partner_rate(sess, user, disc_pct)
        unit_price = _guard_stock_price(sess, prod.id, int(prod.price_vnd or 0), disc_pct)
        total_paid = unit_price * qty
        if expected_total is not None and int(expected_total) != total_paid:
            sess.rollback()
            return {"ok": False, "error_code": "price_changed", "error": "Giá đã thay đổi, vui lòng xác nhận lại."}
        preorder_code = fixed_code or f"PRE{secrets.token_hex(4).upper()}"
        rate = get_exchange_rate_usdt(db=sess)

        deb_ok, bal_after, deb_reason = atomic_debit_wallet(
            db=sess,
            chat_id=cid,
            amount_vnd=total_paid,
            tx_type="preorder_hold",
            tx_code=preorder_code,
            note=f"Tạm giữ đặt trước {prod.name_vi} x{qty}",
            amount_usdt=round(total_paid / rate, 4) if rate > 0 else 0.0,
            auto_commit=False,
        )
        if not deb_ok:
            if own_db:
                sess.rollback()
            return {
                "ok": False,
                "error_code": deb_reason,
                "needed_vnd": total_paid,
                "balance_vnd": bal_after,
                "shortfall_vnd": max(0, total_paid - bal_after),
                "error": "Số dư ví không đủ để đặt trước.",
            }

        po = models.DigitalPreOrder(
            preorder_code=preorder_code,
            chat_id=cid,
            product_id=int(prod.id),
            quantity=qty,
            unit_price_vnd=unit_price,
            total_paid_vnd=total_paid,
            status="preorder_pending",
            created_at=now_gmt7(),
            fulfilled_at=None,
        )
        sess.add(po)
        if own_db:
            sess.commit()
        else:
            sess.flush()

        user_lang = str(user.lang or "vi")
        return {
            "ok": True,
            "preorder_code": preorder_code,
            "product_id": int(prod.id),
            "product_name": prod.get_name(user_lang),
            "quantity": qty,
            "unit_price_vnd": unit_price,
            "total_paid_vnd": total_paid,
            "balance_after_vnd": bal_after,
            "status": "preorder_pending",
            "lang": user_lang,
        }
    except Exception as exc:
        if own_db:
            sess.rollback()
        logger.error("[create_digital_preorder error] chat=%s prod=%s: %s", cid, product_id, exc)
        return {"ok": False, "error_code": "internal_error", "error": str(exc)}
    finally:
        if own_db:
            sess.close()


def cancel_digital_preorder(
    chat_id: str | int | None,
    preorder_code: str,
    allow_admin: bool = False,
    db=None,
) -> dict[str, Any]:
    """
    Atomically cancel a `preorder_pending` pre-order and refund 100% to wallet (`preorder_refund`).
    Strict CAS `WHERE preorder_code=:code AND status='preorder_pending'` guarantees double-cancel
    can NEVER double-refund.
    """
    pcode = str(preorder_code or "").strip().upper()
    cid = str(chat_id or "").strip()[:64] if chat_id is not None else ""
    if not pcode:
        return {"ok": False, "error": "Thiếu mã đặt trước."}

    own_db = db is None
    max_attempts = 10
    for attempt in range(max_attempts):
        sess = _new_session() if own_db else db
        try:
            q = sess.query(models.DigitalPreOrder).filter(models.DigitalPreOrder.preorder_code == pcode)
            if not allow_admin:
                q = q.filter(models.DigitalPreOrder.chat_id == cid)
            po = q.first()
            if po is None:
                if own_db:
                    sess.rollback()
                return {"ok": False, "error": "Không tìm thấy đơn đặt trước."}
            if str(po.status or "").lower() != "preorder_pending":
                if own_db:
                    sess.rollback()
                return {
                    "ok": False,
                    "already_processed": True,
                    "status": po.status,
                    "error": f"Đơn đặt trước {pcode} không thể hủy (trạng thái: {po.status}).",
                }

            upd_q = sess.query(models.DigitalPreOrder).filter(
                models.DigitalPreOrder.id == po.id,
                models.DigitalPreOrder.status == "preorder_pending",
            )
            if not allow_admin:
                upd_q = upd_q.filter(models.DigitalPreOrder.chat_id == cid)
            updated = upd_q.update({"status": "cancelled"}, synchronize_session=False)
            if int(updated or 0) != 1:
                if own_db:
                    sess.rollback()
                return {
                    "ok": False,
                    "already_processed": True,
                    "error": f"Đơn đặt trước {pcode} đã được xử lý trước đó.",
                }

            refund_vnd = max(0, int(po.total_paid_vnd or 0))
            owner_cid = str(po.chat_id)
            bal_after = 0
            if refund_vnd > 0:
                ok_ref, bal_after, err_ref = atomic_credit_wallet(
                    db=sess,
                    chat_id=owner_cid,
                    amount_vnd=refund_vnd,
                    tx_type="preorder_refund",
                    tx_code=f"PRERF_{pcode}"[:64],
                    note=f"Hoàn tiền 100% hủy đặt trước {pcode}",
                    auto_commit=False,
                )
                if not ok_ref:
                    if own_db:
                        sess.rollback()
                    return {"ok": False, "error": f"Lỗi hoàn tiền: {err_ref}"}
            else:
                bal_after = int(
                    (
                        sess.query(models.TelegramWalletUser.balance_vnd)
                        .filter(models.TelegramWalletUser.chat_id == owner_cid)
                        .scalar()
                    )
                    or 0
                )

            if own_db:
                sess.commit()
            else:
                sess.flush()

            return {
                "ok": True,
                "preorder_code": pcode,
                "chat_id": owner_cid,
                "refund_vnd": refund_vnd,
                "balance_after_vnd": bal_after,
                "status": "cancelled",
            }
        except OperationalError as op_exc:
            if own_db:
                try:
                    sess.rollback()
                except Exception:
                    pass
            if _is_sqlite_busy_error(op_exc) and attempt < max_attempts - 1:
                time.sleep(random.uniform(0.01, 0.04))
                continue
            logger.error("[cancel_digital_preorder busy] %s: %s", pcode, op_exc)
            return {"ok": False, "error": "Hệ thống đang bận, vui lòng thử lại."}
        except Exception as exc:
            if own_db:
                sess.rollback()
            logger.error("[cancel_digital_preorder error] %s: %s", pcode, exc)
            return {"ok": False, "error": str(exc)}
        finally:
            if own_db:
                sess.close()
    return {"ok": False, "error": "Không thể hủy đơn đặt trước lúc này."}


def list_user_preorders(
    chat_id: str | int,
    lang: str = "vi",
    limit: int = 15,
    db=None,
) -> list[dict[str, Any]]:
    cid = str(chat_id or "").strip()[:64]
    code = normalize_lang(lang)
    own_db = db is None
    sess = _new_session() if own_db else db
    try:
        rows = (
            sess.query(models.DigitalPreOrder)
            .filter(models.DigitalPreOrder.chat_id == cid)
            .order_by(models.DigitalPreOrder.created_at.desc(), models.DigitalPreOrder.id.desc())
            .limit(limit)
            .all()
        )
        pids = list({int(r.product_id) for r in rows})
        prod_map = {}
        if pids:
            for p in sess.query(models.DigitalStockProduct).filter(models.DigitalStockProduct.id.in_(pids)).all():
                prod_map[int(p.id)] = p.get_name(code)
        out = []
        for r in rows:
            d = r.to_dict()
            d["product_name"] = prod_map.get(int(r.product_id), f"#{r.product_id}")
            out.append(d)
        return out
    except Exception:
        try:
            sess.rollback()
        except Exception:
            pass
        return []
    finally:
        if own_db:
            sess.close()


def auto_fulfill_preorders_for_product(product_id: int, db=None) -> list[dict[str, Any]]:
    """
    FIFO Auto-Fulfill:
    Scan oldest `DigitalPreOrder(status='preorder_pending')` for `product_id` (ordered by
    `created_at ASC, id ASC`). Whenever available stock >= `preorder.quantity`, atomically
    claim stock items + transition `preorder_pending -> fulfilled`, sync `Order`, award referral
    bonus, and push items (or `.txt` when `>= 10`) to customer via `@huonglyai_bot`.
    """
    pid = int(product_id)
    own_db = db is None
    fulfilled_results: list[dict[str, Any]] = []

    sess_scan = _new_session() if own_db else db
    try:
        pending_ids = [
            int(row[0])
            for row in sess_scan.query(models.DigitalPreOrder.id)
            .filter(
                models.DigitalPreOrder.product_id == pid,
                models.DigitalPreOrder.status == "preorder_pending",
            )
            .order_by(models.DigitalPreOrder.created_at.asc(), models.DigitalPreOrder.id.asc())
            .all()
        ]
    except Exception:
        try:
            sess_scan.rollback()
        except Exception:
            pass
        pending_ids = []
    finally:
        if own_db:
            sess_scan.close()

    for po_id in pending_ids:
        sess = _new_session() if own_db else db
        try:
            po = sess.get(models.DigitalPreOrder, po_id)
            if po is None or str(po.status or "").lower() != "preorder_pending":
                if own_db:
                    sess.rollback()
                continue

            prod = sess.get(models.DigitalStockProduct, pid)
            if prod is None:
                if own_db:
                    sess.rollback()
                break

            qty = max(1, int(po.quantity or 1))
            avail_cnt = int(
                sess.query(func.count(models.DigitalStockItem.id))
                .filter(
                    models.DigitalStockItem.product_id == pid,
                    models.DigitalStockItem.status == "available",
                )
                .scalar()
                or 0
            )
            if avail_cnt < qty:
                if own_db:
                    sess.rollback()
                continue

            now_dt = now_gmt7()
            claimed_ok, items, _ = _claim_available_stock_items_in_tx(
                sess=sess,
                product_id=pid,
                quantity=qty,
                order_code=po.preorder_code,
                buyer_chat_id=po.chat_id,
                now_dt=now_dt,
            )
            if not claimed_ok:
                sess.rollback()
                continue

            po_upd = (
                sess.query(models.DigitalPreOrder)
                .filter(
                    models.DigitalPreOrder.id == po.id,
                    models.DigitalPreOrder.status == "preorder_pending",
                )
                .update(
                    {"status": "fulfilled", "fulfilled_at": now_dt},
                    synchronize_session=False,
                )
            )
            if int(po_upd or 0) != 1:
                sess.rollback()
                continue

            buyer = (
                sess.query(models.TelegramWalletUser)
                .filter(models.TelegramWalletUser.chat_id == po.chat_id)
                .first()
            )
            buyer_lang = str(getattr(buyer, "lang", "vi") or "vi")
            buyer_zalo = str(getattr(buyer, "zalo_phone", "") or "")
            buyer_bal = int(getattr(buyer, "balance_vnd", 0) or 0)
            prod_name_local = prod.get_name(buyer_lang)

            _sync_digital_order_record(
                sess=sess,
                order_code=po.preorder_code,
                product=prod,
                quantity=qty,
                total_paid_vnd=int(po.total_paid_vnd or 0),
                chat_id=po.chat_id,
                zalo_phone=buyer_zalo,
                source="telegram_preorder_fifo",
                now_dt=now_dt,
            )

            bonus_info = award_tg_referral_bonus(
                db=sess,
                buyer_chat_id=po.chat_id,
                purchase_amount_vnd=int(po.total_paid_vnd or 0),
                order_code=po.preorder_code,
            )
            rate = get_exchange_rate_usdt(db=sess)

            if own_db:
                sess.commit()
            else:
                sess.flush()

            notify_referral_bonus_safe(bonus_info)

            delivery_res = deliver_items_to_customer(
                chat_id=po.chat_id,
                order_code=po.preorder_code,
                product_name=prod_name_local,
                items=items,
                total_paid_vnd=int(po.total_paid_vnd or 0),
                balance_after_vnd=buyer_bal,
                warranty_desc=str(prod.warranty_desc or ""),
                lang=buyer_lang,
                exchange_rate_usdt=rate,
                is_preorder=True,
            )

            fulfilled_results.append({
                "preorder_code": po.preorder_code,
                "chat_id": po.chat_id,
                "product_id": pid,
                "quantity": qty,
                "items_count": len(items),
                "delivery": delivery_res,
            })
        except Exception as exc:
            try:
                sess.rollback()
            except Exception:
                pass
            logger.error("[auto_fulfill_preorders_for_product error] po_id=%s: %s", po_id, exc)
        finally:
            if own_db:
                sess.close()

    return fulfilled_results


# ==============================================================================
# 5. BULK STOCK IMPORT (DUPLICATE-SKIPPING + AUTO FIFO TRIGGER)
# ==============================================================================


# ==============================================================================
# 6. TELEGRAM-PURCHASED ORDERS MANAGEMENT (SHARED BY WEB ADMIN & ADMIN BOT)
# ==============================================================================


def _is_telegram_order_row(order_obj) -> bool:
    oid = str(getattr(order_obj, "order_id", "") or "").strip().upper()
    if oid.startswith("BUY"):
        return True
    raw_extra = str(getattr(order_obj, "extra_data", "") or "")
    if not raw_extra:
        return False
    low = raw_extra.lower()
    return (
        '"telegram_bot"' in low
        or '"customer_tg_chat_id"' in low
        or '"telegram_chat_id"' in low
        or '"manual_admin_dm"' in low
    )


def list_telegram_orders(
    status_filter: str = "",
    search: str = "",
    limit: int = 100,
    db=None,
) -> dict[str, Any]:
    """List orders purchased through `@huonglyai_bot` with KPI summary."""
    from sqlalchemy import or_

    st_f = str(status_filter or "").strip().upper()
    q_str = str(search or "").strip().lower().lstrip("#")
    lim = max(1, min(int(limit or 100), 300))

    own_db = db is None
    sess = _new_session() if own_db else db
    try:
        rows = (
            sess.query(models.Order)
            .filter(
                or_(
                    models.Order.order_id.like("BUY%"),
                    models.Order.extra_data.like("%telegram_bot%"),
                    models.Order.extra_data.like("%customer_tg_chat_id%"),
                    models.Order.extra_data.like("%telegram_chat_id%"),
                    models.Order.extra_data.like("%manual_admin_dm%"),
                )
            )
            .order_by(models.Order.created_at.desc())
            .limit(400)
            .all()
        )
        all_items: list[dict[str, Any]] = []
        counts = {"total": 0, "paid_waiting": 0, "completed": 0, "pending": 0, "cancelled": 0, "revenue_vnd": 0}
        for o in rows:
            if not _is_telegram_order_row(o):
                continue
            st = str(o.status or "PENDING").upper()
            amt = int(o.amount or 0)
            counts["total"] += 1
            if st in ("PAID", "PROCESSING"):
                counts["paid_waiting"] += 1
                counts["revenue_vnd"] += amt
            elif st in ("COMPLETED", "DONE", "SUCCESS"):
                counts["completed"] += 1
                counts["revenue_vnd"] += amt
            elif st in ("PENDING", "WAITING_PAYMENT", "PARTIAL_PAID"):
                counts["pending"] += 1
            elif st in ("CANCELLED", "EXPIRED", "FAILED"):
                counts["cancelled"] += 1

            tg_chat_id = ""
            fulfillment_mode = ""
            delivery_info = ""
            tg_refunded = False
            if hasattr(o, "get_extra"):
                tg_chat_id = str(
                    o.get_extra("tg_chat_id")
                    or o.get_extra("customer_tg_chat_id")
                    or o.get_extra("telegram_chat_id")
                    or ""
                ).strip()
                fulfillment_mode = str(o.get_extra("fulfillment_mode") or "").strip()
                delivery_info = str(o.get_extra("delivery_info") or "").strip()
                tg_refunded = bool(o.get_extra("tg_refunded"))

            item = {
                "order_id": str(o.order_id or ""),
                "service_type": str(o.service_type or ""),
                "package_name": str(o.package_name or o.service_type or ""),
                "quantity": int(getattr(o, "quantity", 1) or 1),
                "amount": amt,
                "amount_formatted": fmt_vnd(amt),
                "status": st,
                "tg_chat_id": tg_chat_id,
                "zalo": str(getattr(o, "zalo", "") or ""),
                "fulfillment_mode": fulfillment_mode or ("manual_admin_dm" if st == "PAID" else "auto"),
                "delivery_info": delivery_info,
                "tg_refunded": tg_refunded,
                "created_at": models.format_datetime_vn(o.created_at) if o.created_at else "",
                "completed_at": models.format_datetime_vn(o.completed_at) if getattr(o, "completed_at", None) else "",
            }
            all_items.append(item)

        filtered = all_items
        if st_f and st_f not in ("ALL", "A"):
            if st_f in ("WAITING", "PAID", "R"):
                filtered = [x for x in filtered if x["status"] in ("PAID", "PROCESSING")]
            elif st_f in ("COMPLETED", "DONE", "C"):
                filtered = [x for x in filtered if x["status"] in ("COMPLETED", "DONE", "SUCCESS")]
            elif st_f in ("PENDING", "P"):
                filtered = [x for x in filtered if x["status"] in ("PENDING", "WAITING_PAYMENT", "PARTIAL_PAID")]
            elif st_f in ("CANCELLED", "FAILED", "F"):
                filtered = [x for x in filtered if x["status"] in ("CANCELLED", "EXPIRED", "FAILED")]
            else:
                filtered = [x for x in filtered if x["status"] == st_f]

        if q_str:
            filtered = [
                x
                for x in filtered
                if q_str in x["order_id"].lower()
                or q_str in x["tg_chat_id"].lower()
                or q_str in x["package_name"].lower()
                or q_str in x["zalo"].lower()
            ]

        return {"ok": True, "stats": counts, "orders": filtered[:lim]}
    except Exception as exc:
        logger.warning("[list_telegram_orders error] %s", exc)
        return {"ok": False, "error": str(exc), "stats": {}, "orders": []}
    finally:
        if own_db:
            sess.close()


def complete_telegram_order(
    order_code: str,
    delivery_note: str = "",
    admin_actor: str = "admin",
    db=None,
) -> dict[str, Any]:
    """Mark a Telegram order COMPLETED, save optional delivery note, and notify the customer on Telegram."""
    oid = str(order_code or "").strip().lstrip("#").upper()
    if not oid:
        return {"ok": False, "error": "Thiếu mã đơn hàng."}

    own_db = db is None
    sess = _new_session() if own_db else db
    try:
        o = sess.query(models.Order).filter(models.Order.order_id == oid).with_for_update().first()
        if o is None:
            return {"ok": False, "error": f"Không tìm thấy đơn #{oid}."}
        if not _is_telegram_order_row(o) or not o.paid_at:
            return {"ok": False, "error": "Đơn Telegram chưa thanh toán hoặc không hợp lệ."}
        cur_st = str(o.status or "").upper()
        if cur_st in ("COMPLETED", "DONE", "SUCCESS"):
            return {"ok": True, "status": cur_st, "msg": f"Đơn #{oid} đã hoàn tất."}
        if cur_st not in ("PAID", "PROCESSING"):
            return {"ok": False, "error": f"Không thể hoàn tất đơn ở trạng thái {cur_st}."}
        o.status = "COMPLETED"
        o.completed_at = now_gmt7()
        clean_note = str(delivery_note or "").strip()[:2000]
        if hasattr(o, "set_extra"):
            if clean_note:
                o.set_extra("delivery_info", clean_note)
            o.set_extra("completed_by", str(admin_actor or "admin")[:64])
        tg_chat_id = ""
        if hasattr(o, "get_extra"):
            tg_chat_id = str(
                o.get_extra("tg_chat_id")
                or o.get_extra("customer_tg_chat_id")
                or o.get_extra("telegram_chat_id")
                or ""
            ).strip()
        pkg_name = str(o.package_name or o.service_type or "Dịch vụ DTHub")
        qty = int(getattr(o, "quantity", 1) or 1)
        if own_db:
            sess.commit()
        else:
            sess.flush()

        notified = False
        if tg_chat_id:
            try:
                from services.telegram_customer_service import send_customer_message

                note_block = f"\n<blockquote>{html.escape(clean_note)}</blockquote>" if clean_note else ""
                ok_msg, _ = send_customer_message(
                    tg_chat_id,
                    f"🎉 <b>ĐƠN HÀNG <code>#{html.escape(oid)}</code> ĐÃ HOÀN TẤT!</b>\n"
                    f"• Sản phẩm: <b>{html.escape(pkg_name)}</b> × <b>{qty}</b>\n"
                    f"• Trạng thái: <b>✅ Đã bàn giao thành công</b>{note_block}\n\n"
                    "Cảm ơn bạn đã tin tưởng DTHub! Nếu cần bảo hành hoặc hỗ trợ thêm, nhắn Admin <b>@dth260106</b>.",
                    reply_markup={
                        "inline_keyboard": [
                            [{"text": "📩 Nhắn Admin @dth260106", "url": "https://t.me/dth260106"}],
                            [{"text": "🏠 Menu chính", "callback_data": "shop:home"}],
                        ]
                    },
                )
                notified = bool(ok_msg)
            except Exception as exc:
                logger.warning("[complete_telegram_order notify warning] %s: %s", oid, exc)
        return {
            "ok": True,
            "order_id": oid,
            "status": "COMPLETED",
            "tg_chat_id": tg_chat_id,
            "customer_notified": notified,
            "msg": f"Đã đánh dấu hoàn tất đơn #{oid}" + (" & đã báo khách qua Telegram!" if notified else "."),
        }
    except Exception as exc:
        if own_db:
            sess.rollback()
        logger.warning("[complete_telegram_order error] %s: %s", oid, exc)
        return {"ok": False, "error": str(exc)}
    finally:
        if own_db:
            sess.close()


def refund_telegram_order(
    order_code: str,
    reason: str = "",
    admin_actor: str = "admin",
    db=None,
) -> dict[str, Any]:
    """Idempotently cancel a Telegram order and refund 100% back to the buyer's Telegram Wallet."""
    oid = str(order_code or "").strip().lstrip("#").upper()
    if not oid:
        return {"ok": False, "error": "Thiếu mã đơn hàng."}

    own_db = db is None
    sess = _new_session() if own_db else db
    try:
        o = sess.query(models.Order).filter(models.Order.order_id == oid).with_for_update().first()
        if o is None:
            return {"ok": False, "error": f"Không tìm thấy đơn #{oid}."}
        if hasattr(o, "get_extra") and bool(o.get_extra("tg_refunded")):
            return {"ok": False, "error": f"Đơn #{oid} đã được hoàn tiền trước đó."}
        cur_st = str(o.status or "").upper()
        if not _is_telegram_order_row(o) or not o.paid_at or cur_st not in ("PAID", "PROCESSING", "FAILED", "COMPLETED", "DONE", "SUCCESS"):
            return {"ok": False, "error": f"Đơn #{oid} đang ở trạng thái {cur_st}, không thể hoàn."}
        tg_chat_id = ""
        if hasattr(o, "get_extra"):
            tg_chat_id = str(
                o.get_extra("tg_chat_id")
                or o.get_extra("customer_tg_chat_id")
                or o.get_extra("telegram_chat_id")
                or ""
            ).strip()
        if not tg_chat_id:
            return {"ok": False, "error": f"Đơn #{oid} không có Telegram chat_id để hoàn ví."}
        refund_amt = max(0, int(o.amount or 0))
        if refund_amt <= 0:
            return {"ok": False, "error": f"Số tiền đơn #{oid} không hợp lệ."}

        # A web order linked to Telegram is not proof that its wallet was debited.
        debit = sess.query(models.TelegramWalletTx).filter(
            models.TelegramWalletTx.tx_code == oid,
            models.TelegramWalletTx.chat_id == tg_chat_id,
            models.TelegramWalletTx.tx_type.in_(("purchase", "preorder_hold")),
            models.TelegramWalletTx.status == "completed",
        ).first()
        if not debit or int(debit.amount_vnd or 0) != -refund_amt:
            return {"ok": False, "error": "Không tìm thấy giao dịch trừ ví tương ứng; hãy đối soát trước khi hoàn."}
        clean_reason = str(reason or "Admin hoàn tiền đơn Telegram").strip()[:200]
        cred_ok, bal_after, cred_msg = atomic_credit_wallet(
            db=sess,
            chat_id=tg_chat_id,
            amount_vnd=refund_amt,
            tx_type="refund",
            tx_code=f"RFD{oid}"[:40],
            note=f"Hoàn đơn #{oid}: {clean_reason}",
            auto_commit=False,
        )
        if not cred_ok:
            if own_db:
                sess.rollback()
            return {"ok": False, "error": f"Không thể hoàn ví: {cred_msg}"}

        o.status = "CANCELLED"
        if hasattr(o, "set_extra"):
            o.set_extra("tg_refunded", True)
            o.set_extra("tg_refund_reason", clean_reason)
            o.set_extra("tg_refund_by", str(admin_actor or "admin")[:64])
        if own_db:
            sess.commit()
        else:
            sess.flush()

        notified = False
        try:
            from services.telegram_customer_service import send_customer_message

            ok_msg, _ = send_customer_message(
                tg_chat_id,
                f"↩️ <b>ĐÃ HOÀN TIỀN ĐƠN <code>#{html.escape(oid)}</code></b>\n"
                "<blockquote>"
                f"• Số tiền hoàn: <b>+{fmt_vnd(refund_amt)}</b>\n"
                f"• Số dư ví mới: <b>{fmt_vnd(bal_after)}</b>\n"
                f"• Lý do: {html.escape(clean_reason)}"
                "</blockquote>",
                reply_markup={"inline_keyboard": [[{"text": "💳 Xem Số Dư Ví", "callback_data": "wallet:bal"}]]},
            )
            notified = bool(ok_msg)
        except Exception:
            pass
        return {
            "ok": True,
            "order_id": oid,
            "status": "CANCELLED",
            "refund_vnd": refund_amt,
            "balance_after_vnd": bal_after,
            "tg_chat_id": tg_chat_id,
            "customer_notified": notified,
            "msg": f"Đã hoàn +{fmt_vnd(refund_amt)} về ví khách {tg_chat_id} cho đơn #{oid}!",
        }
    except Exception as exc:
        if own_db:
            sess.rollback()
        logger.warning("[refund_telegram_order error] %s: %s", oid, exc)
        return {"ok": False, "error": str(exc)}
    finally:
        if own_db:
            sess.close()


def bulk_import_stock_items(
    product_id: int,
    raw_text: str,
    trigger_fifo: bool = True,
    db=None,
    acquisition_cost_vnd: int | None = None,
) -> dict[str, Any]:
    """
    Bulk import digital stock items (1 line = 1 item, e.g. `email|pass|2fa`).
    - Strips whitespace, skips blank lines.
    - Deduplicates within batch and skips existing `(product_id, payload_hash)` rows cleanly (0 HTTP 500).
    - Automatically triggers FIFO Pre-Order fulfillment after commit!
    """
    pid = int(product_id)
    if acquisition_cost_vnd is not None and (
        isinstance(acquisition_cost_vnd, bool) or not isinstance(acquisition_cost_vnd, int) or not 0 <= acquisition_cost_vnd <= 500_000_000
    ):
        return {"ok": False, "error": "Giá vốn mỗi tài khoản phải là số nguyên VNĐ không âm."}
    lines = [ln.strip() for ln in str(raw_text or "").replace("\r\n", "\n").splitlines() if ln.strip()]
    if not lines:
        return {"ok": False, "error": "Danh sách nạp kho trống.", "added": 0, "skipped_duplicates": 0}

    own_db = db is None
    sess = _new_session() if own_db else db
    added = 0
    skipped = 0
    try:
        prod = sess.get(models.DigitalStockProduct, pid)
        if prod is None:
            return {"ok": False, "error": f"Không tìm thấy sản phẩm #{pid}.", "added": 0, "skipped_duplicates": 0}

        # Deduplicate in-memory first while preserving insertion order
        seen_hashes: set[str] = set()
        unique_pairs: list[tuple[str, str]] = []
        for payload in lines:
            ph = models.compute_stock_payload_hash(payload)
            if ph in seen_hashes:
                skipped += 1
                continue
            seen_hashes.add(ph)
            unique_pairs.append((payload, ph))

        # Query already-existing AVAILABLE hashes for this product in batches of 500
        # (matching partial unique index WHERE status = 'available' so sold items never block renewed stock)
        existing_hashes: set[str] = set()
        all_hashes = [ph for _, ph in unique_pairs]
        for i in range(0, len(all_hashes), 500):
            chunk = all_hashes[i : i + 500]
            rows = (
                sess.query(models.DigitalStockItem.payload_hash)
                .filter(
                    models.DigitalStockItem.product_id == pid,
                    models.DigitalStockItem.status == "available",
                    models.DigitalStockItem.payload_hash.in_(chunk),
                )
                .all()
            )
            for (eh,) in rows:
                existing_hashes.add(str(eh))

        now_dt = now_gmt7()
        for payload, ph in unique_pairs:
            if ph in existing_hashes:
                skipped += 1
                continue
            try:
                with sess.begin_nested():
                    sess.add(
                        models.DigitalStockItem(
                            product_id=pid,
                            secret_payload=payload,
                            acquisition_cost_vnd=acquisition_cost_vnd,
                            payload_hash=ph,
                            status="available",
                            created_at=now_dt,
                        )
                    )
                    sess.flush()
                added += 1
                existing_hashes.add(ph)
            except IntegrityError:
                skipped += 1

        if own_db:
            sess.commit()
        else:
            sess.flush()

        fifo_fulfilled: list[dict[str, Any]] = []
        restock_alerts: dict[str, Any] = {"telegram_sent": 0, "email_sent": 0}
        if trigger_fifo and added > 0:
            fifo_fulfilled = auto_fulfill_preorders_for_product(pid, db=None if own_db else sess)

        avail_after = int(
            sess.query(func.count(models.DigitalStockItem.id))
            .filter(
                models.DigitalStockItem.product_id == pid,
                models.DigitalStockItem.status == "available",
            )
            .scalar()
            or 0
        )
        if added > 0 and avail_after > 0:
            try:
                from services.revenue_automation import notify_stock_product_restocked
                restock_alerts = notify_stock_product_restocked(pid, db=None if own_db else sess)
            except Exception as restock_exc:
                logger.warning("[bulk_import restock notify warning] prod=%s: %s", pid, restock_exc)
            try:
                from services.telegram_customer_service import broadcast_new_stock_to_customers

                bc_res = broadcast_new_stock_to_customers(
                    pid,
                    event_type="restock",
                    added_count=added,
                    db=None if own_db else sess,
                )
                restock_alerts["broadcast_sent"] = int(bc_res.get("sent") or 0)
            except Exception as bc_exc:
                logger.warning("[bulk_import broadcast notify warning] prod=%s: %s", pid, bc_exc)
        return {
            "ok": True,
            "product_id": pid,
            "product_name": str(prod.name_vi or ""),
            "total_lines": len(lines),
            "added": added,
            "skipped_duplicates": skipped,
            "available_stock": avail_after,
            "fifo_fulfilled": fifo_fulfilled,
            "fifo_fulfilled_count": len(fifo_fulfilled),
            "restock_alerts": restock_alerts,
        }
    except Exception as exc:
        if own_db:
            sess.rollback()
        logger.error("[bulk_import_stock_items error] prod=%s: %s", pid, exc)
        return {"ok": False, "error": str(exc), "added": added, "skipped_duplicates": skipped}
    finally:
        if own_db:
            sess.close()
