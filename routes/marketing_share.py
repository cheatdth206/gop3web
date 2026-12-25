"""Routes for #137 Share Card PNG, #138 Short Links + Printable A4 /in-ma, and #143 Share Event Logging."""

from __future__ import annotations

import io
import json
from datetime import datetime, timezone
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from flask import Blueprint, Response, abort, jsonify, make_response, redirect, render_template, request

import models
from models_growth_security import (
    CtvCode,
    ShareEvent,
    ShortLink,
    ShortLinkDailyStat,
    ensure_growth_security_tables,
)
from routes.admin import admin_required, is_admin_authenticated
from services.catalog_registry import DEFAULT_PUBLIC_BASE_URL, get_service_landing_list
from services.marketing_blog import resolve_service_snapshot
from services.share_card import (
    SHARE_CARD_CACHE_CONTROL,
    generate_a4_qr_cards_pdf,
    generate_share_card_png,
    generate_short_code,
    make_qr_image,
)
from utils import now_gmt7
from validation import resolve_trusted_public_base_url, safe_json_dict, safe_str

marketing_share_bp = Blueprint("marketing_share_bp", __name__)


def _base_url() -> str:
    return (resolve_trusted_public_base_url() or DEFAULT_PUBLIC_BASE_URL).rstrip("/")


def _client_ip() -> str:
    xff = str(request.headers.get("X-Forwarded-For") or "").strip()
    if xff:
        return xff.split(",")[0].strip()[:64]
    return str(request.remote_addr or "127.0.0.1")[:64]


def _merge_utm(target_path: str, utm_dict: dict) -> str:
    if not utm_dict:
        return target_path
    parts = urlsplit(target_path)
    qs = dict(parse_qsl(parts.query, keep_blank_values=False))
    for k, v in utm_dict.items():
        if v is not None and str(v).strip():
            qs[str(k)] = str(v).strip()
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(qs), parts.fragment))


# ---------------------------------------------------------------------------
# #137 — Share Card 1080x1080 PNG
# ---------------------------------------------------------------------------
@marketing_share_bp.route("/api/share-card/<string:slug>", methods=["GET"])
def api_share_card_png(slug: str):
    clean = str(slug or "").strip().lower()
    style = str(request.args.get("style") or "brand").strip().lower()
    png_bytes = generate_share_card_png(clean, style=style, base_url=_base_url())
    if png_bytes is None:
        return jsonify({"ok": False, "error": "Không tìm thấy dịch vụ."}), 404

    resp = Response(png_bytes, status=200, mimetype="image/png")
    resp.headers["Cache-Control"] = SHARE_CARD_CACHE_CONTROL
    if str(request.args.get("download") or "").strip() in ("1", "true"):
        resp.headers["Content-Disposition"] = f'attachment; filename="dthub-{clean}-card.png"'
    return resp


# ---------------------------------------------------------------------------
# #138 + #136 — Unified Short Link & CTV Redirect (/r/<code>)
# ---------------------------------------------------------------------------
@marketing_share_bp.route("/r/<string:code>", methods=["GET"])
def short_link_or_ctv_redirect(code: str):
    clean = str(code or "").strip().upper()
    if not clean or len(clean) > 24 or not clean.isalnum():
        abort(404)

    ensure_growth_security_tables()
    db = models.SessionLocal()
    try:
        link = db.query(ShortLink).filter(ShortLink.code == clean, ShortLink.active.is_(True)).first()
        if link is not None:
            today_str = now_gmt7().strftime("%Y-%m-%d")
            cookie_name = f"dth_sl_{clean}"
            already_counted = request.cookies.get(cookie_name) == today_str
            if not already_counted:
                link.clicks = int(link.clicks or 0) + 1
                daily = (
                    db.query(ShortLinkDailyStat)
                    .filter(ShortLinkDailyStat.short_link_id == link.id, ShortLinkDailyStat.stat_date == today_str)
                    .first()
                )
                if daily is None:
                    db.add(ShortLinkDailyStat(short_link_id=link.id, stat_date=today_str, count=1))
                else:
                    daily.count = int(daily.count or 0) + 1
                db.commit()

            try:
                utm_dict = json.loads(link.utm_json or "{}")
                if not isinstance(utm_dict, dict):
                    utm_dict = {}
            except Exception:
                utm_dict = {}
            target = _merge_utm(link.target_path or "/", utm_dict)
            resp = make_response(redirect(target, code=302))
            if not already_counted:
                resp.set_cookie(cookie_name, today_str, max_age=86400, httponly=True, samesite="Lax", path="/")
            return resp

        # Fallback: check CTV referral code (#136)
        ctv = db.query(CtvCode).filter(CtvCode.code == clean, CtvCode.active.is_(True)).first()
        if ctv is not None:
            from services.affiliate_v2 import record_ctv_click

            record_ctv_click(clean, client_ip=_client_ip())
            resp = make_response(redirect("/", code=302))
            # First-touch 30-day cookie: NEVER overwrite existing ref cookie
            if not request.cookies.get("dth_ref"):
                resp.set_cookie("dth_ref", clean, max_age=30 * 86400, httponly=False, samesite="Lax", path="/")
            return resp
    finally:
        db.close()

    abort(404)


def _serialize_short_link(link: ShortLink, base: str) -> dict:
    try:
        utm = json.loads(link.utm_json or "{}")
    except Exception:
        utm = {}
    return {
        "id": link.id,
        "code": link.code,
        "service_slug": link.service_slug,
        "target_path": link.target_path,
        "utm": utm,
        "clicks": int(link.clicks or 0),
        "active": bool(link.active),
        "short_url": f"{base}/r/{link.code}",
        "qr_url": f"/api/admin/short-links/{link.code}/qr.png",
        "created_at": link.created_at.isoformat() if link.created_at else "",
    }


@marketing_share_bp.route("/admin/short-links", methods=["GET"])
@admin_required
def admin_short_links_page():
    ensure_growth_security_tables()
    base = _base_url()
    db = models.SessionLocal()
    try:
        links = [
            _serialize_short_link(r, base)
            for r in db.query(ShortLink).order_by(ShortLink.id.desc()).all()
        ]
    finally:
        db.close()
    return render_template("admin/short_links.html", links=links, services=get_service_landing_list())


@marketing_share_bp.route("/api/admin/short-links", methods=["GET", "POST"])
@admin_required
def api_admin_short_links():
    ensure_growth_security_tables()
    base = _base_url()
    if request.method == "GET":
        db = models.SessionLocal()
        try:
            rows = db.query(ShortLink).order_by(ShortLink.id.desc()).all()
            return jsonify({"ok": True, "links": [_serialize_short_link(r, base) for r in rows]})
        finally:
            db.close()

    data = safe_json_dict(request)
    service_slug = safe_str(data.get("service_slug"), max_len=120).strip().lower()
    target_path = safe_str(data.get("target_path"), max_len=360).strip()
    if not target_path and service_slug:
        target_path = f"/dich-vu/{service_slug}"
    if not target_path or not target_path.startswith("/"):
        return jsonify({"ok": False, "error": "target_path phải là đường dẫn nội bộ bắt đầu bằng /."}), 400

    utm = data.get("utm") if isinstance(data.get("utm"), dict) else {
        "utm_source": "qr",
        "utm_medium": "print",
        "utm_campaign": service_slug or "dthub",
    }

    db = models.SessionLocal()
    try:
        def _exists(c: str) -> bool:
            return (
                db.query(ShortLink.id).filter(ShortLink.code == c).first() is not None
                or db.query(CtvCode.id).filter(CtvCode.code == c).first() is not None
            )

        requested_code = safe_str(data.get("code"), max_len=16).strip().upper()
        if requested_code:
            if not requested_code.isalnum() or len(requested_code) < 4 or _exists(requested_code):
                return jsonify({"ok": False, "error": "Mã link không hợp lệ hoặc đã tồn tại."}), 409
            code = requested_code
        else:
            code = generate_short_code(6, existing_checker=_exists)

        row = ShortLink(
            code=code,
            service_slug=service_slug,
            target_path=target_path,
            utm_json=json.dumps(utm, ensure_ascii=False),
            clicks=0,
            active=True,
            created_at=datetime.now(timezone.utc),
        )
        db.add(row)
        db.commit()
        db.refresh(row)
        return jsonify({"ok": True, "link": _serialize_short_link(row, base)}), 201
    except Exception:
        db.rollback()
        return jsonify({"ok": False, "error": "Không thể tạo link rút gọn."}), 500
    finally:
        db.close()


@marketing_share_bp.route("/api/admin/short-links/<int:link_id>", methods=["DELETE"])
@admin_required
def api_admin_short_link_delete(link_id: int):
    ensure_growth_security_tables()
    db = models.SessionLocal()
    try:
        row = db.query(ShortLink).filter(ShortLink.id == link_id).first()
        if row is None:
            return jsonify({"ok": False, "error": "Không tìm thấy link."}), 404
        db.delete(row)
        db.commit()
        return jsonify({"ok": True, "deleted_id": link_id})
    finally:
        db.close()


@marketing_share_bp.route("/r/<string:code>/qr.png", methods=["GET"])  # what public pages link to
@marketing_share_bp.route("/api/admin/short-links/<string:code>/qr.png", methods=["GET"])
def api_short_link_qr_png(code: str):
    clean = str(code or "").strip().upper()
    ensure_growth_security_tables()
    db = models.SessionLocal()
    try:
        row = db.query(ShortLink).filter(ShortLink.code == clean).first()
        if row is None:
            abort(404)
    finally:
        db.close()
    url = f"{_base_url()}/r/{clean}"
    qr_img = make_qr_image(url, box_size=10, border=2)
    buf = io.BytesIO()
    qr_img.save(buf, format="PNG")
    resp = Response(buf.getvalue(), status=200, mimetype="image/png")
    resp.headers["Cache-Control"] = "public, max-age=3600"
    return resp


def _collect_print_cards(base: str) -> list[dict]:
    ensure_growth_security_tables()
    db = models.SessionLocal()
    try:
        rows = db.query(ShortLink).filter(ShortLink.active.is_(True)).order_by(ShortLink.id.desc()).limit(24).all()
    finally:
        db.close()
    cards = []
    for r in rows:
        snap = resolve_service_snapshot(r.service_slug, base_url=base) if r.service_slug else None
        cards.append({
            "code": r.code,
            "title": (snap or {}).get("name") or r.service_slug or f"Dịch vụ DTHub ({r.code})",
            "price": (snap or {}).get("price_range") or "Xem giá trực tiếp",
            "short_url": f"{base}/r/{r.code}",
            "qr_url": f"/r/{r.code}/qr.png",
        })
    return cards


@marketing_share_bp.route("/in-ma", methods=["GET"])
def printable_qr_cards_page():
    """#138 Printable A4 page dividing 4 QR service cards per sheet with cut lines."""
    base = _base_url()
    cards = _collect_print_cards(base)
    return render_template(
        "print_qr_cards.html", cards=cards, site_base_url=base, is_admin_viewer=is_admin_authenticated(),
    )


@marketing_share_bp.route("/api/admin/short-links/print.pdf", methods=["GET"])
@admin_required
def api_admin_short_links_pdf():
    base = _base_url()
    cards = _collect_print_cards(base)
    if not cards:
        cards = [{
            "code": "DTHUB",
            "title": "DTHub — Dịch Vụ Số Tự Động",
            "price": "Truy cập bảng giá",
            "short_url": base,
        }]
    pdf_bytes = generate_a4_qr_cards_pdf(cards)
    resp = Response(pdf_bytes, status=200, mimetype="application/pdf")
    resp.headers["Content-Disposition"] = 'attachment; filename="dthub-qr-cards-a4.pdf"'
    return resp


# ---------------------------------------------------------------------------
# #143 — Social Share Click Logging
# ---------------------------------------------------------------------------
@marketing_share_bp.route("/api/share-events", methods=["POST"])
def api_log_share_event():
    ensure_growth_security_tables()
    data = safe_json_dict(request)
    slug = safe_str(data.get("slug"), max_len=140).strip().lower() or "home"
    channel = safe_str(data.get("channel"), max_len=32).strip().lower()
    if channel not in ("facebook", "zalo", "telegram", "copy", "native"):
        return jsonify({"ok": False, "error": "Kênh chia sẻ không hợp lệ."}), 400
    db = models.SessionLocal()
    try:
        db.add(ShareEvent(slug=slug, channel=channel, created_at=datetime.now(timezone.utc)))
        db.commit()
        return jsonify({"ok": True})
    except Exception:
        db.rollback()
        return jsonify({"ok": False}), 500
    finally:
        db.close()


@marketing_share_bp.route("/api/admin/share-events/stats", methods=["GET"])
@admin_required
def api_admin_share_stats():
    ensure_growth_security_tables()
    db = models.SessionLocal()
    try:
        rows = db.query(ShareEvent).all()
        by_channel: dict[str, int] = {}
        by_slug: dict[str, int] = {}
        for r in rows:
            by_channel[r.channel] = by_channel.get(r.channel, 0) + 1
            by_slug[r.slug] = by_slug.get(r.slug, 0) + 1
        return jsonify({"ok": True, "total": len(rows), "by_channel": by_channel, "by_slug": by_slug})
    finally:
        db.close()
