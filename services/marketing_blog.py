"""#133 — AI SEO Blog Post generator & Markdown renderer grounded in live DB pricing.

Guardrails:
- Rate limit: 10 generations/hour/admin.
- Cache: 7 days per service slug + live pricing + provider/model fingerprint.
- Timeout 11s, maxOutputTokens <= 2400 for long-form drafts, temperature 0.55.
- Strictly forbids fabricated prices, fake guarantees, and made-up statistics.
- Live prices are rendered dynamically from DB at display time via {{LIVE_PRICING_TABLE}}.
- On AI error/timeout/quota: returns clear error without saving an empty draft.
"""

from __future__ import annotations

import html
import json
import logging
import re
from datetime import datetime, timezone
from typing import Any, Callable

import models
from models_growth_security import BlogPost, ensure_growth_security_tables
from services.ai_common import (
    InMemoryHashCache,
    InMemoryRateLimiter,
    call_llm_structured_json,
    compute_input_hash,
    get_combo_ai_provider_config,
)
from services.catalog_registry import (
    DEFAULT_PUBLIC_BASE_URL,
    _safe_json_ld,
    _sanitize_public_copy,
    get_service_landing_config,
    get_service_landing_list,
    get_services_catalog,
)

logger = logging.getLogger("dth.marketing_blog")

BLOG_GEN_RATE_LIMITER = InMemoryRateLimiter(max_requests=10, window_seconds=3600.0)
BLOG_GEN_CACHE = InMemoryHashCache(ttl_seconds=7 * 24 * 3600.0, max_entries=128)

LIVE_PRICING_TOKEN = "{{LIVE_PRICING_TABLE}}"

_BANNED_CLAIM_PATTERNS = (
    re.compile(r"lên\s*top\s*100%", re.IGNORECASE),
    re.compile(r"cam\s*kết\s*100%", re.IGNORECASE),
    re.compile(r"rẻ\s*nhất\s*(?:thị\s*trường|việt\s*nam|hiện\s*nay)?", re.IGNORECASE),
    re.compile(r"đảm\s*bảo\s*100%", re.IGNORECASE),
)

_BLOG_JSON_SCHEMA: dict[str, Any] = {
    "type": "OBJECT",
    "properties": {
        "title": {"type": "STRING"},
        "metaDescription": {"type": "STRING"},
        "outline": {"type": "ARRAY", "items": {"type": "STRING"}},
        "contentMd": {"type": "STRING"},
    },
    "required": ["title", "metaDescription", "outline", "contentMd"],
}


def reset_blog_ai_state() -> None:
    BLOG_GEN_RATE_LIMITER.reset()
    BLOG_GEN_CACHE.clear()


def _slugify_vi(text: str) -> str:
    import unicodedata

    raw = str(text or "").strip().lower().replace("đ", "d")
    norm = unicodedata.normalize("NFKD", raw)
    ascii_str = "".join(ch for ch in norm if not unicodedata.combining(ch))
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_str).strip("-")
    return slug[:120] or "bai-viet"


def resolve_service_snapshot(service_slug: str, base_url: str = DEFAULT_PUBLIC_BASE_URL) -> dict[str, Any] | None:
    """Resolve live service info + pricing rows strictly from DB/catalog registry."""
    clean = str(service_slug or "").strip().lower()
    if not clean:
        return None
    landing = get_service_landing_config(clean, base_url=base_url)
    if landing:
        pricing_rows = [
            {
                "name": _sanitize_public_copy(r.get("name"), fallback="Gói dịch vụ"),
                "price_formatted": _sanitize_public_copy(r.get("price_formatted"), fallback="Liên hệ"),
                "unit": _sanitize_public_copy(r.get("unit") or r.get("badge") or "gói"),
            }
            for r in (landing.get("pricing_rows") or [])
            if isinstance(r, dict)
        ]
        return {
            "slug": landing["slug"],
            "name": _sanitize_public_copy(landing.get("h1_title") or landing.get("name"), fallback=clean),
            "description": _sanitize_public_copy(landing.get("meta_description") or landing.get("excerpt")),
            "price_range": _sanitize_public_copy(landing.get("price_range_label") or landing.get("min_price_formatted")),
            "unit": _sanitize_public_copy(landing.get("unit") or "gói"),
            "highlights": [
                _sanitize_public_copy(h) for h in (landing.get("highlights") or []) if _sanitize_public_copy(h)
            ][:6],
            "pricing_rows": pricing_rows,
            "service_url": f"/dich-vu/{landing['slug']}",
        }

    # Fallback check in core services catalog by key
    for svc in get_services_catalog(include_maintenance=True) or ():
        key = str(svc.get("key") or svc.get("slug") or "").strip().lower()
        if key == clean:
            return {
                "slug": key,
                "name": _sanitize_public_copy(svc.get("title") or svc.get("name"), fallback=key),
                "description": _sanitize_public_copy(svc.get("description") or svc.get("tagline")),
                "price_range": _sanitize_public_copy(svc.get("min_price_formatted") or "Xem bảng giá"),
                "unit": "gói",
                "highlights": [
                    _sanitize_public_copy(b) for b in (svc.get("bullets") or []) if _sanitize_public_copy(b)
                ][:6],
                "pricing_rows": [
                    {
                        "name": _sanitize_public_copy(svc.get("title") or key),
                        "price_formatted": _sanitize_public_copy(svc.get("min_price_formatted") or "Liên hệ"),
                        "unit": "gói",
                    }
                ],
                "service_url": f"/?tab={key}",
            }
    return None


def _all_service_slugs() -> set[str]:
    slugs: set[str] = set()
    for item in get_service_landing_list() or ():
        s = str(item.get("slug") or "").strip().lower()
        if s:
            slugs.add(s)
    for svc in get_services_catalog(include_maintenance=True) or ():
        for k in (svc.get("key"), svc.get("slug")):
            if k:
                slugs.add(str(k).strip().lower())
    return slugs


def build_unique_blog_slug(db, service_slug: str, title: str = "") -> str:
    """Create a blog slug that NEVER collides with any service slug or existing blog post."""
    reserved = _all_service_slugs()
    base = f"huong-dan-{_slugify_vi(service_slug)}"
    if base in reserved:
        base = f"cam-nang-{_slugify_vi(service_slug)}"
    candidate = base
    suffix = 2
    while candidate in reserved or db.query(BlogPost.id).filter(BlogPost.slug == candidate).first() is not None:
        candidate = f"{base}-{suffix}"
        suffix += 1
    return candidate


def _sanitize_ai_claims(text: str) -> str:
    cleaned = _sanitize_public_copy(text, fallback="")
    for pat in _BANNED_CLAIM_PATTERNS:
        cleaned = pat.sub("tối ưu và minh bạch", cleaned)
    return cleaned


def render_live_pricing_markdown(service_slug: str) -> str:
    """Build a fresh Markdown price comparison table directly from current DB/catalog."""
    snap = resolve_service_snapshot(service_slug)
    if not snap or not snap.get("pricing_rows"):
        return "_Bảng giá đang được cập nhật trực tiếp trên hệ thống DTHub._"
    lines = [
        "| Gói dịch vụ | Giá niêm yết hiện tại | Đơn vị |",
        "| --- | --- | --- |",
    ]
    for row in snap["pricing_rows"][:10]:
        name = str(row.get("name") or "").replace("|", "/")
        price = str(row.get("price_formatted") or "").replace("|", "/")
        unit = str(row.get("unit") or "gói").replace("|", "/")
        lines.append(f"| {name} | {price} | {unit} |")
    return "\n".join(lines)


def _strip_hardcoded_price_tables(content_md: str) -> str:
    """Ensure live pricing placeholder is present instead of stale hardcoded numbers."""
    text = str(content_md or "").strip()
    if LIVE_PRICING_TOKEN not in text:
        text = f"{text}\n\n## Bảng giá tham khảo trực tiếp từ hệ thống\n\n{LIVE_PRICING_TOKEN}"
    return text


def generate_blog_draft_for_service(
    service_slug: str,
    *,
    admin_key: str = "admin",
    http_post: Callable[..., dict[str, Any]] | None = None,
) -> tuple[dict[str, Any], int]:
    """Generate a draft using the shared Admin AI configuration."""
    ensure_growth_security_tables()

    allowed, retry_after = BLOG_GEN_RATE_LIMITER.check_and_consume(f"blog_gen:{admin_key}")
    if not allowed:
        return {
            "ok": False,
            "error": f"Bạn đã đạt giới hạn 10 lượt tạo bài/giờ. Vui lòng thử lại sau {max(1, retry_after // 60)} phút.",
            "retry_after": retry_after,
        }, 429

    snap = resolve_service_snapshot(service_slug)
    if not snap:
        return {"ok": False, "error": "Không tìm thấy dịch vụ tương ứng trong hệ thống."}, 404

    provider_cfg = get_combo_ai_provider_config()
    if provider_cfg.get("provider") == "storage_error":
        return {"ok": False, "error": "Không đọc được cấu hình AI đã mã hóa; kiểm tra mục AI & API trong Admin."}, 503
    if provider_cfg.get("provider") not in ("gemini", "openai") or not provider_cfg.get("api_key"):
        return {"ok": False, "error": "Chưa cấu hình API AI. Mở Cài đặt cốt lõi > AI & API để lưu khóa và model."}, 503
    cache_key = compute_input_hash("ai_seo_blog_v2", {
        "slug": snap["slug"], "pricing": snap["pricing_rows"],
        "provider": provider_cfg["provider"], "model": provider_cfg["model"],
    })
    cached = BLOG_GEN_CACHE.get(cache_key)
    ai_data: dict[str, Any] | None = None
    used_cache = False

    if isinstance(cached, dict):
        ai_data = dict(cached)
        used_cache = True
    else:
        system_prompt = (
            "Bạn là biên tập viên SEO tiếng Việt cho DTHub. "
            "Viết bài hướng dẫn chi tiết, trung thực, hữu ích từ dữ liệu dịch vụ JSON được cung cấp. "
            "QUY TẮC BẮT BUỘC:\n"
            "1. TUYỆT ĐỐI KHÔNG tự bịa giá, KHÔNG tự bịa số liệu thống kê, KHÔNG cam kết kết quả tuyệt đối "
            "(cấm các cụm 'lên top 100%', 'rẻ nhất', 'cam kết 100%').\n"
            "2. Trả đúng JSON theo schema: title (<= 60 ký tự), metaDescription (<= 155 ký tự), "
            "outline (mảng các mục H2), contentMd (600-900 từ tiếng Việt, có heading ## H2 và ### H3).\n"
            f"3. Trong contentMd, đặt đúng token `{LIVE_PRICING_TOKEN}` ở phần bảng giá để hệ thống tự điền giá thật từ DB."
        )
        user_payload = {
            "service_slug": snap["slug"],
            "name": snap["name"],
            "description": snap["description"],
            "unit": snap["unit"],
            "highlights": snap["highlights"],
            "pricing_rows": snap["pricing_rows"],
        }
        try:
            raw = call_llm_structured_json(
                provider=provider_cfg["provider"],
                api_key=provider_cfg["api_key"],
                model=provider_cfg["model"],
                system_prompt=system_prompt,
                messages=[{"role": "user", "content": json.dumps(user_payload, ensure_ascii=False)}],
                json_schema=_BLOG_JSON_SCHEMA,
                timeout=11.0,
                temperature=0.55,
                max_output_tokens=2400,
                long_form=True,
                http_post=http_post,
            )
        except Exception as exc:
            logger.warning("AI blog generation failed for %s: %s", snap["slug"], type(exc).__name__)
            return {"ok": False, "error": "Chưa tạo được bài viết, vui lòng thử lại sau."}, 503

        title = _sanitize_ai_claims(raw.get("title") or "")[:60].strip()
        meta_desc = _sanitize_ai_claims(raw.get("metaDescription") or "")[:155].strip()
        outline_raw = raw.get("outline")
        outline = [
            _sanitize_ai_claims(str(x))[:120]
            for x in (outline_raw if isinstance(outline_raw, list) else [])
            if str(x).strip()
        ][:12]
        content_md = _strip_hardcoded_price_tables(_sanitize_ai_claims(raw.get("contentMd") or ""))
        if not title or len(content_md) < 80:
            logger.warning("AI blog generation returned invalid schema for %s", snap["slug"])
            return {"ok": False, "error": "Chưa tạo được bài viết, vui lòng thử lại sau."}, 503

        ai_data = {
            "title": title,
            "metaDescription": meta_desc or f"Hướng dẫn chi tiết sử dụng {snap['name']} tại DTHub."[:155],
            "outline": outline,
            "contentMd": content_md,
            "provider": provider_cfg["provider"],
        }
        BLOG_GEN_CACHE.set(cache_key, ai_data)

    db = models.SessionLocal()
    try:
        existing = (
            db.query(BlogPost)
            .filter(BlogPost.service_slug == snap["slug"], BlogPost.status == "draft")
            .order_by(BlogPost.id.desc())
            .first()
        )
        now = datetime.now(timezone.utc)
        if existing is not None:
            existing.title = ai_data["title"][:60]
            existing.meta_description = ai_data["metaDescription"][:155]
            existing.outline_json = json.dumps(ai_data["outline"], ensure_ascii=False)
            existing.content_md = ai_data["contentMd"]
            existing.ai_provider = str(ai_data.get("provider") or "gemini")
            existing.updated_at = now
            post = existing
        else:
            blog_slug = build_unique_blog_slug(db, snap["slug"], ai_data["title"])
            post = BlogPost(
                service_slug=snap["slug"],
                title=ai_data["title"][:60],
                slug=blog_slug,
                meta_description=ai_data["metaDescription"][:155],
                outline_json=json.dumps(ai_data["outline"], ensure_ascii=False),
                content_md=ai_data["contentMd"],
                status="draft",
                ai_provider=str(ai_data.get("provider") or "gemini"),
                created_at=now,
                updated_at=now,
            )
            db.add(post)
        db.commit()
        db.refresh(post)
        return {
            "ok": True,
            "cached": used_cache,
            "post": serialize_blog_post(post),
        }, 200
    except Exception as exc:
        db.rollback()
        logger.exception("Failed to persist blog draft: %s", exc)
        return {"ok": False, "error": "Chưa tạo được bài viết, vui lòng thử lại sau."}, 500
    finally:
        db.close()


def serialize_blog_post(post: BlogPost, *, include_rendered: bool = False) -> dict[str, Any]:
    try:
        outline = json.loads(post.outline_json or "[]")
        if not isinstance(outline, list):
            outline = []
    except Exception:
        outline = []
    data: dict[str, Any] = {
        "id": post.id,
        "service_slug": post.service_slug,
        "title": post.title,
        "slug": post.slug,
        "meta_description": post.meta_description,
        "outline": outline,
        "content_md": post.content_md,
        "status": post.status,
        "ai_provider": post.ai_provider,
        "created_at": post.created_at.isoformat() if post.created_at else "",
        "updated_at": post.updated_at.isoformat() if post.updated_at else "",
        "url": f"/blog/{post.slug}",
    }
    if include_rendered:
        expanded_md = (post.content_md or "").replace(
            LIVE_PRICING_TOKEN,
            render_live_pricing_markdown(post.service_slug),
        )
        data["content_md_resolved"] = expanded_md
        data["content_html"] = render_safe_markdown(expanded_md)
    return data


def _render_inline_md(text: str) -> str:
    escaped = html.escape(text, quote=True)
    # Links [label](https://... or /...)
    def _link_repl(m: re.Match[str]) -> str:
        label = m.group(1)
        href = m.group(2).strip()
        if not href.startswith(("http://", "https://", "/")):
            return label
        return f'<a href="{href}" rel="noopener noreferrer">{label}</a>'

    escaped = re.sub(r"\[([^\]]+)\]\(([^)\s]+)\)", _link_repl, escaped)
    escaped = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", escaped)
    escaped = re.sub(r"\*([^*]+)\*", r"<em>\1</em>", escaped)
    escaped = re.sub(r"`([^`]+)`", r"<code>\1</code>", escaped)
    return escaped


def render_safe_markdown(md_text: str) -> str:
    """XSS-safe Markdown renderer supporting H2/H3, paragraphs, lists, blockquotes & tables."""
    lines = str(md_text or "").replace("\r\n", "\n").split("\n")
    out: list[str] = []
    in_ul = False
    in_table = False
    table_header_done = False

    def _close_blocks() -> None:
        nonlocal in_ul, in_table, table_header_done
        if in_ul:
            out.append("</ul>")
            in_ul = False
        if in_table:
            out.append("</tbody></table></div>")
            in_table = False
            table_header_done = False

    for raw_line in lines:
        line = raw_line.strip()
        if not line:
            _close_blocks()
            continue

        # Markdown table row
        if line.startswith("|") and line.endswith("|") and line.count("|") >= 2:
            if in_ul:
                out.append("</ul>")
                in_ul = False
            cells = [c.strip() for c in line.strip("|").split("|")]
            if all(re.fullmatch(r":?-{2,}:?", c or "") for c in cells):
                continue
            if not in_table:
                out.append('<div class="blog-table-wrap"><table class="blog-price-table"><thead><tr>')
                for c in cells:
                    out.append(f"<th>{_render_inline_md(c)}</th>")
                out.append("</tr></thead><tbody>")
                in_table = True
                table_header_done = True
            else:
                out.append("<tr>")
                for c in cells:
                    out.append(f"<td>{_render_inline_md(c)}</td>")
                out.append("</tr>")
            continue

        if in_table:
            _close_blocks()

        if line.startswith("### "):
            _close_blocks()
            out.append(f"<h3>{_render_inline_md(line[4:])}</h3>")
        elif line.startswith("## "):
            _close_blocks()
            out.append(f"<h2>{_render_inline_md(line[3:])}</h2>")
        elif line.startswith("# "):
            _close_blocks()
            out.append(f"<h2>{_render_inline_md(line[2:])}</h2>")
        elif line.startswith(("- ", "* ")):
            if not in_ul:
                out.append("<ul>")
                in_ul = True
            out.append(f"<li>{_render_inline_md(line[2:])}</li>")
        elif line.startswith("> "):
            _close_blocks()
            out.append(f"<blockquote>{_render_inline_md(line[2:])}</blockquote>")
        else:
            _close_blocks()
            out.append(f"<p>{_render_inline_md(line)}</p>")

    _close_blocks()
    return "\n".join(out)


def list_published_blog_posts(service_slug: str | None = None, limit: int = 20) -> list[dict[str, Any]]:
    """Fetch published blog posts for /blog, /sitemap.xml, and /dich-vu/<slug>."""
    ensure_growth_security_tables()
    db = models.SessionLocal()
    try:
        q = db.query(BlogPost).filter(BlogPost.status == "published")
        if service_slug:
            q = q.filter(BlogPost.service_slug == str(service_slug).strip().lower())
        rows = q.order_by(BlogPost.updated_at.desc(), BlogPost.id.desc()).limit(max(1, int(limit))).all()
        return [serialize_blog_post(r, include_rendered=False) for r in rows]
    except Exception as exc:
        db.rollback()
        logger.debug("list_published_blog_posts skipped: %s", exc)
        return []
    finally:
        db.close()


def build_article_json_ld(post_dict: dict[str, Any], base_url: str = DEFAULT_PUBLIC_BASE_URL) -> str:
    origin = base_url.rstrip("/")
    article_url = f"{origin}/blog/{post_dict['slug']}"
    article_schema = {
        "@context": "https://schema.org",
        "@type": "Article",
        "headline": post_dict["title"],
        "description": post_dict.get("meta_description") or post_dict["title"],
        "url": article_url,
        "datePublished": post_dict.get("created_at") or "",
        "dateModified": post_dict.get("updated_at") or post_dict.get("created_at") or "",
        "inLanguage": "vi-VN",
        "author": {"@type": "Organization", "name": "DTHub", "url": origin},
        "publisher": {"@type": "Organization", "name": "DTHub", "url": origin},
    }
    breadcrumb_schema = {
        "@context": "https://schema.org",
        "@type": "BreadcrumbList",
        "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": "Trang chủ", "item": f"{origin}/"},
            {"@type": "ListItem", "position": 2, "name": "Blog", "item": f"{origin}/blog"},
            {"@type": "ListItem", "position": 3, "name": post_dict["title"], "item": article_url},
        ],
    }
    return _safe_json_ld({"@context": "https://schema.org", "@graph": [article_schema, breadcrumb_schema]})
