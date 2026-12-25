"""#134 — Campaign Landing Pages service (CRUD, A/B 50/50 headline split, quick order creation, analytics)."""

from __future__ import annotations

import json
import re
import secrets
from datetime import datetime, timezone
from typing import Any

import models
from models_growth_security import LandingEvent, LandingPage, OrderSecurityMeta, ensure_growth_security_tables
from services.data_crypto import encrypt, hmac_lookup_hash, is_encryption_enabled, normalize_phone_canonical
from services.marketing_blog import resolve_service_snapshot
from utils import format_currency_vnd, now_gmt7


def sanitize_landing_slug(raw: str) -> str:
    clean = re.sub(r"[^a-z0-9-]+", "-", str(raw or "").strip().lower()).strip("-")
    return clean[:100]


def serialize_landing_page(lp: LandingPage) -> dict[str, Any]:
    def _load_list(raw: str | None) -> list[Any]:
        try:
            v = json.loads(raw or "[]")
            return v if isinstance(v, list) else []
        except Exception:
            return []

    return {
        "id": lp.id,
        "slug": lp.slug,
        "service_slug": lp.service_slug,
        "headline": lp.headline,
        "subheadline": lp.subheadline,
        "bullets": _load_list(lp.bullets_json),
        "faq": _load_list(lp.faq_json),
        "cta_text": lp.cta_text,
        "theme": lp.theme,
        "status": lp.status,
        "utm_default": lp.utm_default,
        "variants": _load_list(lp.variants_json)[:2],
        "url": f"/lp/{lp.slug}",
        "created_at": lp.created_at.isoformat() if lp.created_at else "",
        "updated_at": lp.updated_at.isoformat() if lp.updated_at else "",
    }


def pick_ab_variant(lp_dict: dict[str, Any], cookie_variant: str | None = None) -> tuple[str, str]:
    """Return (variant_key 'A'|'B', active_headline) with 50/50 split when 2 variants exist."""
    variants = [str(v).strip() for v in (lp_dict.get("variants") or []) if str(v).strip()][:2]
    if len(variants) < 2:
        headline = variants[0] if variants else lp_dict.get("headline") or ""
        return "A", headline

    if cookie_variant in ("A", "B"):
        chosen = cookie_variant
    else:
        chosen = "A" if secrets.randbelow(2) == 0 else "B"
    return chosen, variants[0] if chosen == "A" else variants[1]


def log_landing_event(
    landing_slug: str,
    event_type: str,
    *,
    variant_key: str = "A",
    order_id: str | None = None,
    utm_source: str = "",
) -> None:
    ensure_growth_security_tables()
    db = models.SessionLocal()
    try:
        db.add(
            LandingEvent(
                landing_slug=str(landing_slug)[:120],
                event_type=str(event_type)[:24],
                variant_key="B" if variant_key == "B" else "A",
                order_id=order_id,
                utm_source=str(utm_source or "")[:120],
                created_at=datetime.now(timezone.utc),
            )
        )
        db.commit()
    except Exception:
        db.rollback()
    finally:
        db.close()


def get_landing_stats(landing_slug: str) -> dict[str, Any]:
    ensure_growth_security_tables()
    db = models.SessionLocal()
    try:
        rows = db.query(LandingEvent).filter(LandingEvent.landing_slug == landing_slug).all()
        summary: dict[str, Any] = {
            "views": 0,
            "cta_clicks": 0,
            "orders": 0,
            "variants": {
                "A": {"views": 0, "cta_clicks": 0, "orders": 0},
                "B": {"views": 0, "cta_clicks": 0, "orders": 0},
            },
        }
        for r in rows:
            vk = "B" if r.variant_key == "B" else "A"
            if r.event_type == "view":
                summary["views"] += 1
                summary["variants"][vk]["views"] += 1
            elif r.event_type == "cta_click":
                summary["cta_clicks"] += 1
                summary["variants"][vk]["cta_clicks"] += 1
            elif r.event_type == "order":
                summary["orders"] += 1
                summary["variants"][vk]["orders"] += 1
        return summary
    finally:
        db.close()


def create_quick_landing_order(
    *,
    landing: LandingPage,
    customer_name: str,
    phone: str,
    note: str = "",
    utm: str = "",
    variant_key: str = "A",
    client_ip: str = "",
) -> tuple[dict[str, Any], int]:
    """Create a pending-confirmation quick order directly from /lp/<slug> without login."""
    ensure_growth_security_tables()
    clean_name = str(customer_name or "").strip()[:120]
    norm_phone = normalize_phone_canonical(phone)
    if not clean_name or len(clean_name) < 2:
        return {"ok": False, "error": "Vui lòng nhập họ tên hợp lệ."}, 400
    if not norm_phone or not re.fullmatch(r"0[0-9]{8,10}", norm_phone):
        return {"ok": False, "error": "Vui lòng nhập số điện thoại Việt Nam hợp lệ."}, 400

    snap = resolve_service_snapshot(landing.service_slug)
    pkg_name = (snap or {}).get("name") or landing.service_slug
    amount = 0
    if snap and snap.get("pricing_rows"):
        digits = re.sub(r"[^\d]", "", str(snap["pricing_rows"][0].get("price_formatted") or ""))
        if digits:
            amount = int(digits)

    order_id = f"LP{now_gmt7().strftime('%y%m%d%H%M%S')}{secrets.token_hex(2).upper()}"
    source_tag = f"lp:{landing.slug}" + (f"|{utm}" if utm else "")
    stored_phone = encrypt(norm_phone, with_prefix=True) if is_encryption_enabled() else norm_phone
    stored_note = f"[LP:{landing.slug}|var:{variant_key}] {clean_name}" + (f" - {note[:240]}" if note else "")

    db = models.SessionLocal()
    try:
        order = models.Order(
            order_id=order_id,
            service_type=landing.service_slug[:40],
            package_id=landing.slug[:60],
            package_type="landing_quick",
            package_name=f"{pkg_name} (Landing: {landing.slug})"[:200],
            amount=amount,
            amount_formatted=format_currency_vnd(amount) if amount > 0 else "Chờ xác nhận",
            status="cho_xac_nhan",
            zalo=stored_phone[:64],
            username=clean_name[:120],
            code=order_id,
            token=secrets.token_hex(16),
            link=source_tag[:255],
            target=clean_name[:120],
            created_at=now_gmt7(),
            updated_at=now_gmt7(),
        )
        db.add(order)
        db.add(
            OrderSecurityMeta(
                order_id=order_id,
                phone_hash=hmac_lookup_hash(norm_phone, normalizer="phone"),
                ip_hash=hmac_lookup_hash(client_ip, normalizer="raw") if client_ip else "",
                risk_score=0,
                review_reason="",
                review_status="clear",
                source_tag=source_tag[:160],
                utm_json=json.dumps({"utm": utm or landing.utm_default, "variant": variant_key}, ensure_ascii=False),
                signals_json=json.dumps({"note": stored_note}, ensure_ascii=False),
                created_at=datetime.now(timezone.utc),
            )
        )
        db.add(
            LandingEvent(
                landing_slug=landing.slug,
                event_type="order",
                variant_key="B" if variant_key == "B" else "A",
                order_id=order_id,
                utm_source=utm[:120],
                created_at=datetime.now(timezone.utc),
            )
        )
        db.commit()
        return {
            "ok": True,
            "order_id": order_id,
            "status": "cho_xac_nhan",
            "source": source_tag,
            "variant": variant_key,
            "msg": "Đã tiếp nhận yêu cầu đặt hàng! Chúng tôi sẽ liên hệ xác nhận ngay.",
        }, 201
    except Exception:
        db.rollback()
        return {"ok": False, "error": "Không thể tạo đơn lúc này, vui lòng thử lại."}, 500
    finally:
        db.close()
