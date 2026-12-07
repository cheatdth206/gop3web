# -*- coding: utf-8 -*-
"""
Cluster 2 Public VIP APIs & Wave 4 Dynamic VIP Privilege Routes:
  - Smart URL Privacy Sanitizer (`sanitize_privacy_url`, exported for backend order creation too)
  - Public Dynamic VIP Tiers (`GET /api/public/vip-tiers`)
  - Quiet Luxury VIP Privileges Page (`GET /dac-quyen-vip` + `301` redirect `GET /moc-vip`)
  - Verified VietQR Buyer Reviews (`POST/GET /api/public/verified-reviews`)
  - Public Support Ticket Intake (`POST /api/public/support-tickets`, `GET /api/public/support-tickets/<ticket_code>`)
  - Reference USD Exchange Rate (`GET /api/public/exchange-rate`)
"""

from __future__ import annotations

import logging
import re
import secrets
import sys
import urllib.parse

from flask import Blueprint, g, jsonify, make_response, redirect, render_template, request
from sqlalchemy.exc import IntegrityError

import models
from config_manager import config_manager
from services.cache_headers import set_edge_cache, set_no_store
from utils import now_gmt7
from validation import safe_int, safe_json_dict, safe_str

logger = logging.getLogger("routes.vip_public")
vip_public_bp = Blueprint("vip_public", __name__)

_PARTNER_BRAND_RE = re.compile(
    r"\b(?:autonhanh|auto\s*nhanh|tangtim|tang\s*tim|tikwm|thueapibank)(?:\.[a-z0-9-]+)?\b",
    re.IGNORECASE,
)

_TRACKING_PARAMS_EXACT = frozenset({
    "_t",
    "_r",
    "is_from_webapp",
    "sender_device",
    "sender_web_id",
    "igsh",
    "igshid",
    "mibextid",
    "si",
    "share_app_id",
    "fbclid",
    "tt_from",
    "share_link_id",
    "checksum",
    "sec_uid",
    "u_code",
    "timestamp",
    "user_id",
})


def sanitize_privacy_url(raw_url: str) -> tuple[str, int]:
    """
    Strip tracking & referral parameters (`_t`, `_r`, `is_from_webapp`, `sender_device`,
    `igsh`, `igshid`, `mibextid`, `si`, `utm_*`, `share_app_id`, etc.) from any HTTP(S) URL.
    Preserves meaningful identifiers (e.g. YouTube `?v=`, Facebook `?story_fbid=`, `?id=`).
    Returns `(cleaned_url, removed_param_count)`.
    """
    raw = str(raw_url or "").strip()
    if not raw or not raw.lower().startswith(("http://", "https://")):
        return raw, 0
    try:
        parsed = urllib.parse.urlparse(raw)
        if not parsed.query:
            return raw, 0
        pairs = urllib.parse.parse_qsl(parsed.query, keep_blank_values=True)
        kept = []
        removed = 0
        for k, v in pairs:
            kl = str(k or "").strip().lower()
            if kl in _TRACKING_PARAMS_EXACT or kl.startswith("utm_"):
                removed += 1
                continue
            kept.append((k, v))
        if removed == 0:
            return raw, 0
        new_query = urllib.parse.urlencode(kept, doseq=True)
        cleaned = urllib.parse.urlunparse((
            parsed.scheme,
            parsed.netloc,
            parsed.path,
            parsed.params,
            new_query,
            parsed.fragment,
        ))
        return cleaned, removed
    except Exception:
        return raw, 0


def _mask_buyer_phone(phone: str) -> str:
    digits = re.sub(r"\D", "", str(phone or ""))
    if len(digits) >= 7:
        return f"{digits[:3]}****{digits[-3:]}"
    if len(digits) >= 4:
        return f"***{digits[-3:]}"
    return "Khách DTHub"


def _scrub_partner_brand(text: str, fallback: str = "Dịch vụ DTHub") -> str:
    cleaned = _PARTNER_BRAND_RE.sub("DTHub", str(text or "").strip())
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned or fallback


def _serialize_public_ticket(ticket) -> dict:
    """Serialize SupportTicket for public endpoints with strict PII masking (no raw phone / chat_id)."""
    d = ticket.to_dict()
    raw_phone = str(d.get("zalo_phone") or "")
    d["zalo_phone"] = _mask_buyer_phone(raw_phone) if raw_phone else ""
    d["telegram_chat_id"] = ""
    return d


def _has_vip_nocache_query() -> bool:
    if "t" in request.args or "phone" in request.args or "zalo" in request.args:
        return True
    for key in ("fresh", "nocache"):
        val = str(request.args.get(key) or "").strip().lower()
        if val in ("1", "true", "yes"):
            return True
    return False


def _resolve_public_vip_site_context() -> tuple[str, str]:
    app_mod = sys.modules.get("app")
    site_url = ""
    if app_mod is not None:
        base_fn = getattr(app_mod, "_get_seo_public_base_url", None)
        if callable(base_fn):
            try:
                site_url = str(base_fn() or "").strip().rstrip("/")
            except Exception:
                site_url = ""
    if not site_url:
        try:
            from services.seo_pages import PUBLIC_BASE_URL
            site_url = str(PUBLIC_BASE_URL or "").strip().rstrip("/")
        except Exception:
            site_url = ""
    site_url = site_url or "https://dth206.vercel.app"
    asset_v = str(getattr(app_mod, "ASSET_VER", "") or "20261205_v5") if app_mod is not None else "20261205_v5"
    return site_url, asset_v


@vip_public_bp.route("/api/public/vip-tiers", methods=["GET"])
def api_public_vip_tiers():
    """Public Edge-Cached dynamic VIP tiers catalog (zero session, zero Set-Cookie, zero Vary)."""
    payload = models.get_public_vip_tiers_payload()
    resp = make_response(jsonify(payload), 200)
    if _has_vip_nocache_query():
        set_no_store(resp)
    else:
        set_edge_cache(resp, s_maxage=120, swr=600, max_age=30)
    return resp


@vip_public_bp.route("/dac-quyen-vip", methods=["GET"])
def public_vip_privileges_page():
    """Standalone Quiet Luxury VIP Privileges page with SSR dynamic tier matrix & Edge caching."""
    nocache = _has_vip_nocache_query()
    if not nocache:
        g._seo_edge_cacheable = True
    vip_tiers_payload = models.get_public_vip_tiers_payload()
    site_url, asset_v = _resolve_public_vip_site_context()
    max_pct = int(vip_tiers_payload.get("max_discount_pct") or 0)
    pct_suffix = f" (Giảm đến {max_pct}%)" if max_pct > 0 else ""
    page_title = f"Đặc Quyền VIP DTHub{pct_suffix} — Tích Lũy Trọn Đời Theo SĐT Zalo"
    page_description = (
        f"Bảng mốc đặc quyền hạng VIP DTHub: tích lũy trọn đời theo SĐT Zalo không reset, "
        f"tự động giảm trực tiếp đến {max_pct}% khi tạo đơn VietQR & Giỏ hàng, cộng gộp Voucher hoàn tiền."
        if max_pct > 0
        else "Khám phá hệ thống đặc quyền thành viên VIP DTHub: tích lũy trọn đời theo SĐT Zalo, tự động áp dụng khi đặt đơn VietQR & Giỏ hàng."
    )
    canonical_url = f"{site_url}/dac-quyen-vip"
    seo_meta = {
        "title": page_title,
        "description": page_description,
        "canonical_url": canonical_url,
        "og_title": page_title,
        "og_description": page_description,
        "og_url": canonical_url,
        "og_type": "website",
        "site_name": "DTHub",
    }
    html_body = render_template(
        "vip_privileges.html",
        vip_tiers_payload=vip_tiers_payload,
        site_url=site_url,
        seo_meta=seo_meta,
        asset_v=asset_v,
        canonical_url=canonical_url,
        canonical_path="/dac-quyen-vip",
        page_title=page_title,
        page_description=page_description,
    )
    resp = make_response(html_body, 200)
    if nocache:
        set_no_store(resp)
    else:
        set_edge_cache(resp, s_maxage=120, swr=600, max_age=30)
    return resp


@vip_public_bp.route("/moc-vip", methods=["GET"])
def redirect_moc_vip_to_dac_quyen_vip():
    """Permanent 301 redirect from /moc-vip to canonical /dac-quyen-vip (edge cacheable, zero Set-Cookie)."""
    g._seo_redirect_edge_cacheable = True
    resp = redirect("/dac-quyen-vip", code=301)
    resp.headers["Cache-Control"] = "public, s-maxage=86400"
    resp.headers.pop("Vary", None)
    resp.headers.pop("Set-Cookie", None)
    resp.headers.pop("Pragma", None)
    resp.headers.pop("Expires", None)
    return resp


@vip_public_bp.route("/api/public/exchange-rate", methods=["GET"])
def api_public_exchange_rate():
    cfg = config_manager.load_config() or {}
    usd_rate = safe_int((cfg.get("tangtim") or {}).get("usd_rate"), default=25500, min_v=15000, max_v=50000)
    return jsonify({
        "ok": True,
        "vnd_per_usd": usd_rate,
        "base": "VND",
        "quote": "USD",
    })


@vip_public_bp.route("/api/public/verified-reviews", methods=["GET"])
def api_list_verified_reviews():
    limit = safe_int(request.args.get("limit"), default=40, min_v=1, max_v=100)
    db = models.SessionLocal()
    try:
        rows = (
            db.query(models.VerifiedReview)
            .filter(models.VerifiedReview.is_approved == True)  # noqa: E712
            .order_by(models.VerifiedReview.created_at.desc(), models.VerifiedReview.id.desc())
            .limit(limit)
            .all()
        )
        items = [r.to_dict() for r in rows]
        total = (
            db.query(models.VerifiedReview)
            .filter(models.VerifiedReview.is_approved == True)  # noqa: E712
            .count()
        )
        avg_rating = round(sum(x["rating"] for x in items) / len(items), 2) if items else 5.0
        return jsonify({
            "ok": True,
            "success": True,
            "total": total,
            "avg_rating": avg_rating,
            "reviews": items,
        })
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


@vip_public_bp.route("/api/public/verified-reviews", methods=["POST"])
def api_create_verified_review():
    data = safe_json_dict(request)
    order_code = safe_str(data.get("order_code") or data.get("order_id"), max_len=64).lstrip("#").upper()
    zalo_last4 = re.sub(r"\D", "", safe_str(data.get("zalo_last4") or data.get("phone_last4"), max_len=16))
    rating = safe_int(data.get("rating"), default=0, min_v=0, max_v=10)
    comment = safe_str(data.get("comment") or data.get("content"), max_len=600)

    if not order_code:
        return jsonify({"ok": False, "error": "Vui lòng nhập mã đơn hàng đã hoàn tất."}), 400
    if len(zalo_last4) != 4:
        return jsonify({"ok": False, "error": "Vui lòng nhập đúng 4 chữ số cuối SĐT Zalo đặt đơn."}), 400
    if rating < 1 or rating > 5:
        return jsonify({"ok": False, "error": "Số sao đánh giá phải từ 1 đến 5."}), 400
    if len(comment) < 5:
        return jsonify({"ok": False, "error": "Nội dung nhận xét cần tối thiểu 5 ký tự."}), 400

    db = models.SessionLocal()
    try:
        order = db.get(models.Order, order_code)
        if order is None:
            return jsonify({"ok": False, "error": f"Không tìm thấy đơn hàng #{order_code}."}), 404

        if str(order.status or "").strip().upper() != "COMPLETED":
            return jsonify({
                "ok": False,
                "error": "Chỉ đơn hàng đã HOÀN TẤT (COMPLETED) mới đủ điều kiện gửi đánh giá xác thực hệ thống.",
            }), 400

        order_zalo_digits = re.sub(r"\D", "", str(order.zalo or ""))
        if len(order_zalo_digits) < 4 or order_zalo_digits[-4:] != zalo_last4:
            return jsonify({
                "ok": False,
                "error": "4 chữ số cuối SĐT Zalo không khớp với đơn hàng này.",
            }), 403

        existing = db.query(models.VerifiedReview).filter_by(order_code=order_code).first()
        if existing is not None:
            return jsonify({
                "ok": False,
                "error": f"Đơn hàng #{order_code} đã được đánh giá xác thực trước đó (tối đa 1 đánh giá/đơn).",
            }), 409

        svc_name = _scrub_partner_brand(
            str(order.package_name or order.service_type or "Dịch vụ DTHub").strip(),
            fallback="Dịch vụ DTHub",
        )[:200]
        row = models.VerifiedReview(
            order_code=order_code,
            service_name=svc_name,
            rating=rating,
            comment=comment,
            masked_buyer=_mask_buyer_phone(order_zalo_digits),
            is_approved=True,
            created_at=now_gmt7(),
        )
        db.add(row)
        order.rating = rating
        order.review_comment = comment
        db.commit()
        db.refresh(row)

        return jsonify({
            "ok": True,
            "success": True,
            "review": row.to_dict(),
            "msg": "Cảm ơn bạn! Đánh giá đã được gắn huy hiệu Xác thực hệ thống.",
        }), 201
    except IntegrityError:
        db.rollback()
        return jsonify({
            "ok": False,
            "error": f"Đơn hàng #{order_code} đã được đánh giá xác thực trước đó (tối đa 1 đánh giá/đơn).",
        }), 409
    except Exception as exc:
        db.rollback()
        logger.warning("api_create_verified_review failed: %s", type(exc).__name__)
        return jsonify({"ok": False, "error": "Không thể lưu đánh giá lúc này. Vui lòng thử lại sau."}), 500
    finally:
        db.close()


@vip_public_bp.route("/api/public/support-tickets", methods=["POST"])
def api_create_public_support_ticket():
    data = safe_json_dict(request)
    raw_phone = safe_str(data.get("zalo_phone") or data.get("zalo") or data.get("phone"), max_len=20)
    zalo_phone = re.sub(r"\D", "", raw_phone)
    if zalo_phone.startswith("84") and len(zalo_phone) == 11:
        zalo_phone = "0" + zalo_phone[2:]
    order_code = safe_str(data.get("order_code") or data.get("order_id"), max_len=64).lstrip("#").upper()
    subject = safe_str(data.get("subject"), max_len=180)
    body = safe_str(data.get("body") or data.get("message"), max_len=1500)

    if len(body) < 4:
        return jsonify({"ok": False, "error": "Vui lòng nhập nội dung cần hỗ trợ (tối thiểu 4 ký tự)."}), 400
    if not zalo_phone and not order_code:
        return jsonify({"ok": False, "error": "Vui lòng nhập SĐT Zalo hoặc Mã đơn hàng để Admin tiện đối chiếu."}), 400

    db = models.SessionLocal()
    try:
        from services.telegram_customer_service import upsert_customer_support_message

        res = upsert_customer_support_message(
            db,
            source="web",
            body=body,
            zalo_phone=zalo_phone,
            order_code=order_code,
            subject=subject,
            reuse_window_hours=24,
            notify_admin=True,
        )
        if not res.get("ok"):
            return jsonify({"ok": False, "error": "Không thể gửi yêu cầu hỗ trợ lúc này. Vui lòng thử lại sau."}), 500

        ticket = res["ticket"]
        msg = res["message"]
        ticket_code = str(res.get("ticket_code") or ticket.ticket_code or "")
        created_new = bool(res.get("created_new", True))
        msg_text = (
            f"Đã tạo phiếu hỗ trợ #{ticket_code}. Admin sẽ phản hồi sớm nhất!"
            if created_new
            else f"Đã gửi tiếp tin nhắn vào phiếu hỗ trợ #{ticket_code}. Admin sẽ phản hồi sớm nhất!"
        )
        return jsonify({
            "ok": True,
            "success": True,
            "created_new": created_new,
            "admin_notified": bool(res.get("admin_notified")),
            "ticket": _serialize_public_ticket(ticket),
            "message": msg.to_dict(),
            "msg": msg_text,
        }), 201
    except Exception as exc:
        db.rollback()
        logger.warning("api_create_public_support_ticket failed: %s", type(exc).__name__)
        return jsonify({"ok": False, "error": "Không thể gửi yêu cầu hỗ trợ lúc này. Vui lòng thử lại sau."}), 500
    finally:
        db.close()


@vip_public_bp.route("/api/public/support-tickets/<ticket_code>", methods=["GET"])
def api_get_public_support_ticket(ticket_code: str):
    code = safe_str(ticket_code, max_len=32).lstrip("#").upper()
    if not code:
        return jsonify({"ok": False, "error": "Thiếu mã phiếu hỗ trợ."}), 400

    db = models.SessionLocal()
    try:
        ticket = db.query(models.SupportTicket).filter_by(ticket_code=code).first()
        if ticket is None:
            return jsonify({"ok": False, "error": f"Không tìm thấy phiếu #{code}."}), 404
        messages = (
            db.query(models.SupportMessage)
            .filter_by(ticket_id=ticket.id)
            .order_by(models.SupportMessage.created_at.asc(), models.SupportMessage.id.asc())
            .all()
        )
        return jsonify({
            "ok": True,
            "ticket": _serialize_public_ticket(ticket),
            "messages": [m.to_dict() for m in messages],
        })
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
