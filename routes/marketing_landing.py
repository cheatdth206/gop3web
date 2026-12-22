"""Routes for #134 — Campaign Landing Pages (/lp/<slug>, Admin CRUD, duplicate, A/B stats)."""

from __future__ import annotations

import json
from datetime import datetime, timezone

from flask import Blueprint, abort, jsonify, make_response, render_template, request

import models
from models_growth_security import LandingPage, ensure_growth_security_tables
from routes.admin import admin_required
from services.catalog_registry import DEFAULT_PUBLIC_BASE_URL, get_service_landing_list
from services.marketing_blog import resolve_service_snapshot
from services.marketing_landing import (
    create_quick_landing_order,
    get_landing_stats,
    log_landing_event,
    pick_ab_variant,
    sanitize_landing_slug,
    serialize_landing_page,
)
from validation import resolve_trusted_public_base_url, safe_json_dict, safe_str

marketing_landing_bp = Blueprint("marketing_landing_bp", __name__)


def _client_ip() -> str:
    xff = str(request.headers.get("X-Forwarded-For") or "").strip()
    if xff:
        return xff.split(",")[0].strip()[:64]
    return str(request.remote_addr or "127.0.0.1")[:64]


def _audit_safe(action: str, entity_id: str, before=None, after=None) -> None:
    try:
        from services.security_ops import log_admin_action

        log_admin_action(action=action, entity="landing_page", entity_id=entity_id, before=before, after=after)
    except Exception:
        pass


@marketing_landing_bp.route("/lp/<string:slug>", methods=["GET"])
def public_landing_page(slug: str):
    clean = sanitize_landing_slug(slug)
    if not clean:
        abort(404)

    ensure_growth_security_tables()
    db = models.SessionLocal()
    try:
        lp = db.query(LandingPage).filter(LandingPage.slug == clean, LandingPage.status == "active").first()
        if lp is None:
            abort(404)
        lp_dict = serialize_landing_page(lp)
    finally:
        db.close()

    cookie_name = f"dth_lp_var_{clean[:40]}"
    existing_var = request.cookies.get(cookie_name)
    variant_key, active_headline = pick_ab_variant(lp_dict, cookie_variant=existing_var)
    utm_source = safe_str(request.args.get("utm_source") or lp_dict.get("utm_default"), max_len=120)
    log_landing_event(clean, "view", variant_key=variant_key, utm_source=utm_source)

    base = (resolve_trusted_public_base_url() or DEFAULT_PUBLIC_BASE_URL).rstrip("/")
    service_snap = resolve_service_snapshot(lp_dict["service_slug"], base_url=base)
    canonical_url = f"{base}/dich-vu/{lp_dict['service_slug']}" if service_snap else f"{base}/"

    html_body = render_template(
        "campaign_landing.html",
        lp=lp_dict,
        active_headline=active_headline,
        variant_key=variant_key,
        service_snap=service_snap,
        canonical_url=canonical_url,
        utm_query=request.query_string.decode("utf-8", errors="ignore")[:240] or lp_dict.get("utm_default", ""),
    )
    resp = make_response(html_body, 200)
    resp.headers["X-Robots-Tag"] = "noindex, nofollow"
    if existing_var not in ("A", "B"):
        resp.set_cookie(cookie_name, variant_key, max_age=30 * 86400, httponly=False, samesite="Lax", path="/")
    return resp


@marketing_landing_bp.route("/api/lp/<string:slug>/click", methods=["POST"])
def api_landing_cta_click(slug: str):
    clean = sanitize_landing_slug(slug)
    data = safe_json_dict(request)
    variant_key = "B" if str(data.get("variant") or "").upper() == "B" else "A"
    utm_source = safe_str(data.get("utm_source"), max_len=120)
    log_landing_event(clean, "cta_click", variant_key=variant_key, utm_source=utm_source)
    return jsonify({"ok": True})


@marketing_landing_bp.route("/api/lp/<string:slug>/order", methods=["POST"])
def api_landing_quick_order(slug: str):
    clean = sanitize_landing_slug(slug)
    ensure_growth_security_tables()
    db = models.SessionLocal()
    try:
        lp = db.query(LandingPage).filter(LandingPage.slug == clean, LandingPage.status == "active").first()
        if lp is None:
            return jsonify({"ok": False, "error": "Trang chiến dịch không tồn tại."}), 404
        db.expunge(lp)
    finally:
        db.close()

    data = safe_json_dict(request)
    cookie_name = f"dth_lp_var_{clean[:40]}"
    variant_key = str(data.get("variant") or request.cookies.get(cookie_name) or "A").upper()
    if variant_key not in ("A", "B"):
        variant_key = "A"

    payload, status = create_quick_landing_order(
        landing=lp,
        customer_name=safe_str(data.get("name"), max_len=120),
        phone=safe_str(data.get("phone"), max_len=32),
        note=safe_str(data.get("note"), max_len=300),
        utm=safe_str(data.get("utm") or lp.utm_default, max_len=240),
        variant_key=variant_key,
        client_ip=_client_ip(),
    )
    return jsonify(payload), status


@marketing_landing_bp.route("/admin/landing-pages", methods=["GET"])
@admin_required
def admin_landing_pages_view():
    ensure_growth_security_tables()
    db = models.SessionLocal()
    try:
        items = []
        for lp in db.query(LandingPage).order_by(LandingPage.updated_at.desc(), LandingPage.id.desc()).all():
            d = serialize_landing_page(lp)
            d["stats"] = get_landing_stats(lp.slug)
            items.append(d)
    finally:
        db.close()
    return render_template("admin/landing_pages.html", landings=items, services=get_service_landing_list())


@marketing_landing_bp.route("/api/admin/landing-pages", methods=["GET", "POST"])
@admin_required
def api_admin_landing_pages():
    ensure_growth_security_tables()
    if request.method == "GET":
        db = models.SessionLocal()
        try:
            rows = db.query(LandingPage).order_by(LandingPage.updated_at.desc(), LandingPage.id.desc()).all()
            out = []
            for r in rows:
                d = serialize_landing_page(r)
                d["stats"] = get_landing_stats(r.slug)
                out.append(d)
            return jsonify({"ok": True, "landings": out})
        finally:
            db.close()

    data = safe_json_dict(request)
    slug = sanitize_landing_slug(data.get("slug") or "")
    service_slug = safe_str(data.get("service_slug"), max_len=120).strip().lower()
    headline = safe_str(data.get("headline"), max_len=220).strip()
    if not slug or not service_slug or not headline:
        return jsonify({"ok": False, "error": "Cần nhập slug, service_slug và headline."}), 400

    bullets = data.get("bullets") if isinstance(data.get("bullets"), list) else []
    faq = data.get("faq") if isinstance(data.get("faq"), list) else []
    variants = (data.get("variants") if isinstance(data.get("variants"), list) else [])[:2]

    db = models.SessionLocal()
    try:
        if db.query(LandingPage.id).filter(LandingPage.slug == slug).first() is not None:
            return jsonify({"ok": False, "error": "Slug landing page đã tồn tại."}), 409
        now = datetime.now(timezone.utc)
        lp = LandingPage(
            slug=slug,
            service_slug=service_slug,
            headline=headline,
            subheadline=safe_str(data.get("subheadline"), max_len=360),
            bullets_json=json.dumps(bullets, ensure_ascii=False),
            faq_json=json.dumps(faq, ensure_ascii=False),
            cta_text=safe_str(data.get("cta_text") or "Đặt ngay", max_len=120),
            theme=safe_str(data.get("theme") or "brand", max_len=32),
            status=safe_str(data.get("status") or "active", max_len=24),
            utm_default=safe_str(data.get("utm_default"), max_len=240),
            variants_json=json.dumps(variants, ensure_ascii=False),
            created_at=now,
            updated_at=now,
        )
        db.add(lp)
        db.commit()
        db.refresh(lp)
        after = serialize_landing_page(lp)
        _audit_safe("create", str(lp.id), before=None, after=after)
        return jsonify({"ok": True, "landing": after}), 201
    except Exception:
        db.rollback()
        return jsonify({"ok": False, "error": "Không thể tạo landing page."}), 500
    finally:
        db.close()


@marketing_landing_bp.route("/api/admin/landing-pages/<int:lp_id>", methods=["PUT", "PATCH", "DELETE"])
@admin_required
def api_admin_landing_page_item(lp_id: int):
    ensure_growth_security_tables()
    db = models.SessionLocal()
    try:
        lp = db.query(LandingPage).filter(LandingPage.id == lp_id).first()
        if lp is None:
            return jsonify({"ok": False, "error": "Không tìm thấy landing page."}), 404
        before = serialize_landing_page(lp)

        if request.method == "DELETE":
            db.delete(lp)
            db.commit()
            _audit_safe("delete", str(lp_id), before=before, after=None)
            return jsonify({"ok": True, "deleted_id": lp_id})

        data = safe_json_dict(request)
        if "headline" in data:
            lp.headline = safe_str(data.get("headline"), max_len=220) or lp.headline
        if "subheadline" in data:
            lp.subheadline = safe_str(data.get("subheadline"), max_len=360)
        if "bullets" in data and isinstance(data.get("bullets"), list):
            lp.bullets_json = json.dumps(data["bullets"], ensure_ascii=False)
        if "faq" in data and isinstance(data.get("faq"), list):
            lp.faq_json = json.dumps(data["faq"], ensure_ascii=False)
        if "variants" in data and isinstance(data.get("variants"), list):
            lp.variants_json = json.dumps(data["variants"][:2], ensure_ascii=False)
        if "cta_text" in data:
            lp.cta_text = safe_str(data.get("cta_text"), max_len=120) or lp.cta_text
        if "theme" in data:
            lp.theme = safe_str(data.get("theme"), max_len=32) or lp.theme
        if "status" in data and data.get("status") in ("active", "draft", "archived"):
            lp.status = str(data["status"])
        if "utm_default" in data:
            lp.utm_default = safe_str(data.get("utm_default"), max_len=240)
        lp.updated_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(lp)
        after = serialize_landing_page(lp)
        _audit_safe("update", str(lp.id), before=before, after=after)
        return jsonify({"ok": True, "landing": after})
    except Exception:
        db.rollback()
        return jsonify({"ok": False, "error": "Không thể xử lý landing page."}), 500
    finally:
        db.close()


@marketing_landing_bp.route("/api/admin/landing-pages/<int:lp_id>/duplicate", methods=["POST"])
@admin_required
def api_admin_landing_duplicate(lp_id: int):
    ensure_growth_security_tables()
    db = models.SessionLocal()
    try:
        src = db.query(LandingPage).filter(LandingPage.id == lp_id).first()
        if src is None:
            return jsonify({"ok": False, "error": "Không tìm thấy landing page."}), 404
        base_slug = f"{src.slug}-copy"
        candidate = base_slug
        n = 2
        while db.query(LandingPage.id).filter(LandingPage.slug == candidate).first() is not None:
            candidate = f"{base_slug}-{n}"
            n += 1
        now = datetime.now(timezone.utc)
        dup = LandingPage(
            slug=candidate,
            service_slug=src.service_slug,
            headline=src.headline,
            subheadline=src.subheadline,
            bullets_json=src.bullets_json,
            faq_json=src.faq_json,
            cta_text=src.cta_text,
            theme=src.theme,
            status="draft",
            utm_default=src.utm_default,
            variants_json=src.variants_json,
            created_at=now,
            updated_at=now,
        )
        db.add(dup)
        db.commit()
        db.refresh(dup)
        after = serialize_landing_page(dup)
        _audit_safe("create", str(dup.id), before=None, after=after)
        return jsonify({"ok": True, "landing": after}), 201
    except Exception:
        db.rollback()
        return jsonify({"ok": False, "error": "Không thể nhân bản landing page."}), 500
    finally:
        db.close()


@marketing_landing_bp.route("/api/admin/landing-pages/<int:lp_id>/stats", methods=["GET"])
@admin_required
def api_admin_landing_stats(lp_id: int):
    ensure_growth_security_tables()
    db = models.SessionLocal()
    try:
        lp = db.query(LandingPage).filter(LandingPage.id == lp_id).first()
        if lp is None:
            return jsonify({"ok": False, "error": "Không tìm thấy landing page."}), 404
        slug = lp.slug
    finally:
        db.close()
    return jsonify({"ok": True, "slug": slug, "stats": get_landing_stats(slug)})
