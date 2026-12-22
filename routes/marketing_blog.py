"""Routes for #133 — AI SEO Blog Posts (Admin generator/CRUD + Public /blog/<slug>)."""

from __future__ import annotations

from datetime import datetime, timezone

from flask import Blueprint, abort, jsonify, render_template, request

import models
from config.features import is_feature_enabled
from models_growth_security import BlogPost, ensure_growth_security_tables
from routes.admin import admin_required
from services.catalog_registry import DEFAULT_PUBLIC_BASE_URL, get_service_landing_list
from services.marketing_blog import (
    build_article_json_ld,
    generate_blog_draft_for_service,
    list_published_blog_posts,
    resolve_service_snapshot,
    serialize_blog_post,
)
from services.og_image import build_og_image_url
from validation import resolve_trusted_public_base_url, safe_json_dict, safe_str

marketing_blog_bp = Blueprint("marketing_blog_bp", __name__)


def _base_url() -> str:
    return (resolve_trusted_public_base_url() or DEFAULT_PUBLIC_BASE_URL).rstrip("/")


def _audit_safe(action: str, entity_id: str, before=None, after=None) -> None:
    try:
        from services.security_ops import log_admin_action

        log_admin_action(action=action, entity="blog_post", entity_id=entity_id, before=before, after=after)
    except Exception:
        pass


@marketing_blog_bp.route("/blog/<string:slug>", methods=["GET"])
def public_blog_post_detail(slug: str):
    """Render a published AI SEO blog post with live DB pricing, OG meta & Article JSON-LD."""
    clean_slug = str(slug or "").strip().lower()
    if not clean_slug or len(clean_slug) > 160:
        abort(404)

    ensure_growth_security_tables()
    db = models.SessionLocal()
    try:
        post = (
            db.query(BlogPost)
            .filter(BlogPost.slug == clean_slug, BlogPost.status == "published")
            .first()
        )
        if post is None:
            abort(404)
        post_dict = serialize_blog_post(post, include_rendered=True)
    finally:
        db.close()

    base = _base_url()
    service_snap = resolve_service_snapshot(post_dict["service_slug"], base_url=base)
    schema_json = build_article_json_ld(post_dict, base_url=base)
    og_image = build_og_image_url(
        base,
        title=post_dict["title"],
        subtitle=post_dict.get("meta_description") or "",
        price=(service_snap or {}).get("price_range") or "",
        og_type="service",
    )
    related_posts = [
        p for p in list_published_blog_posts(limit=6) if p["slug"] != post_dict["slug"]
    ][:4]
    return render_template(
        "blog_post_detail.html",
        post=post_dict,
        service_snap=service_snap,
        related_posts=related_posts,
        schema_json=schema_json,
        canonical_url=f"{base}/blog/{post_dict['slug']}",
        og_image_url=og_image,
        site_base_url=base,
    )


@marketing_blog_bp.route("/admin/blog", methods=["GET"])
@admin_required
def admin_blog_page():
    ensure_growth_security_tables()
    db = models.SessionLocal()
    try:
        posts = [
            serialize_blog_post(p)
            for p in db.query(BlogPost).order_by(BlogPost.updated_at.desc(), BlogPost.id.desc()).all()
        ]
    finally:
        db.close()
    return render_template(
        "admin/blog_posts.html",
        posts=posts,
        services=get_service_landing_list(),
        ai_enabled=is_feature_enabled("ai_seo_blog_generator"),
    )


@marketing_blog_bp.route("/api/admin/blog/generate", methods=["POST"])
@admin_required
def api_admin_blog_generate():
    if not is_feature_enabled("ai_seo_blog_generator"):
        return jsonify({
            "ok": False,
            "error": "Tính năng tạo bài blog AI hiện đang tắt (bật FEATURE_AI_SEO_BLOG_GENERATOR).",
        }), 503

    data = safe_json_dict(request)
    slug = safe_str(data.get("slug") or data.get("service_slug"), max_len=120).strip().lower()
    if not slug:
        return jsonify({"ok": False, "error": "Thiếu slug dịch vụ cần tạo bài viết."}), 400

    admin_key = safe_str(request.headers.get("X-Admin-User") or "admin", max_len=64) or "admin"
    payload, status = generate_blog_draft_for_service(slug, admin_key=admin_key)
    if payload.get("ok") and payload.get("post"):
        _audit_safe("create", str(payload["post"]["id"]), before=None, after=payload["post"])
    return jsonify(payload), status


@marketing_blog_bp.route("/api/admin/blog/posts", methods=["GET"])
@admin_required
def api_admin_blog_list():
    ensure_growth_security_tables()
    status_filter = safe_str(request.args.get("status"), max_len=24).strip().lower()
    db = models.SessionLocal()
    try:
        q = db.query(BlogPost)
        if status_filter in ("draft", "published"):
            q = q.filter(BlogPost.status == status_filter)
        rows = q.order_by(BlogPost.updated_at.desc(), BlogPost.id.desc()).all()
        return jsonify({"ok": True, "posts": [serialize_blog_post(r) for r in rows]})
    finally:
        db.close()


@marketing_blog_bp.route("/api/admin/blog/posts/<int:post_id>", methods=["PATCH", "PUT"])
@admin_required
def api_admin_blog_update(post_id: int):
    ensure_growth_security_tables()
    data = safe_json_dict(request)
    db = models.SessionLocal()
    try:
        post = db.query(BlogPost).filter(BlogPost.id == post_id).first()
        if post is None:
            return jsonify({"ok": False, "error": "Không tìm thấy bài viết."}), 404
        before = serialize_blog_post(post)
        if "title" in data:
            post.title = safe_str(data.get("title"), max_len=160).strip() or post.title
        if "meta_description" in data:
            post.meta_description = safe_str(data.get("meta_description"), max_len=240).strip()
        if "content_md" in data:
            post.content_md = str(data.get("content_md") or "")
        if "status" in data:
            new_st = str(data.get("status") or "").strip().lower()
            if new_st in ("draft", "published"):
                post.status = new_st
        post.updated_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(post)
        after = serialize_blog_post(post)
        _audit_safe("update", str(post.id), before=before, after=after)
        return jsonify({"ok": True, "post": after})
    except Exception:
        db.rollback()
        return jsonify({"ok": False, "error": "Không thể cập nhật bài viết."}), 500
    finally:
        db.close()


@marketing_blog_bp.route("/api/admin/blog/posts/<int:post_id>/publish", methods=["POST"])
@admin_required
def api_admin_blog_publish(post_id: int):
    ensure_growth_security_tables()
    db = models.SessionLocal()
    try:
        post = db.query(BlogPost).filter(BlogPost.id == post_id).first()
        if post is None:
            return jsonify({"ok": False, "error": "Không tìm thấy bài viết."}), 404
        before = serialize_blog_post(post)
        post.status = "published"
        post.updated_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(post)
        after = serialize_blog_post(post)
        _audit_safe("approve", str(post.id), before=before, after=after)
        return jsonify({"ok": True, "post": after})
    except Exception:
        db.rollback()
        return jsonify({"ok": False, "error": "Không thể duyệt bài viết."}), 500
    finally:
        db.close()


@marketing_blog_bp.route("/api/admin/blog/posts/<int:post_id>", methods=["DELETE"])
@admin_required
def api_admin_blog_delete(post_id: int):
    ensure_growth_security_tables()
    db = models.SessionLocal()
    try:
        post = db.query(BlogPost).filter(BlogPost.id == post_id).first()
        if post is None:
            return jsonify({"ok": False, "error": "Không tìm thấy bài viết."}), 404
        before = serialize_blog_post(post)
        db.delete(post)
        db.commit()
        _audit_safe("delete", str(post_id), before=before, after=None)
        return jsonify({"ok": True, "deleted_id": post_id})
    except Exception:
        db.rollback()
        return jsonify({"ok": False, "error": "Không thể xoá bài viết."}), 500
    finally:
        db.close()
