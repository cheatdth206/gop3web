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

import json
import logging
import re
import secrets
import sys
import urllib.parse

from flask import Blueprint, g, jsonify, make_response, redirect, render_template, request, session
from sqlalchemy.exc import IntegrityError

import models
from config_manager import config_manager
from routes.orders import order_status_caller_identity, order_status_caller_is_owner
from services.cache_headers import set_edge_cache, set_no_store
from services.catalog_registry import (
    _classify_mxh_item,
    _clean_mxh_name,
    _extract_warranty_label,
    _is_mxh_item_active,
    _sanitize_public_copy,
    _sanitize_public_obj,
    get_service_landing_configs,
    get_services_catalog,
    get_services_catalog_map,
)
from utils import (
    extract_mxh_raw_unit_price,
    format_currency_vnd,
    format_datetime_vn,
    is_sale_campaign_active,
    now_gmt7,
    resolve_locket_package_pricing,
)
from validation import safe_int, safe_json_dict, safe_str

logger = logging.getLogger("routes.vip_public")
vip_public_bp = Blueprint("vip_public", __name__)

_PARTNER_BRAND_RE = re.compile(
    r"\b(?:autonhanh|auto\s*nhanh|tangtim|tang\s*tim|tikwm|thueapibank|followhot|hotlike\.vn|postlike)"
    r"(?:\.[a-z0-9-]+)?\b",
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
    cleaned = re.sub(r"\bDTHub(?:\s+DTHub)+\b", "DTHub", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return _sanitize_public_copy(cleaned, fallback=fallback) if cleaned else fallback


def _fold_vi_lower(text: str) -> str:
    import unicodedata

    raw = str(text or "").replace("đ", "d").replace("Đ", "d")
    norm = unicodedata.normalize("NFD", raw)
    return "".join(ch for ch in norm if unicodedata.category(ch) != "Mn").lower().strip()


def _resolve_customer_bot_username(db=None) -> str:
    try:
        from services.telegram_customer_service import get_customer_bot_username

        raw = str(get_customer_bot_username(db=db) or "").strip()
        cleaned = re.sub(r"[^A-Za-z0-9_]", "", raw.lstrip("@"))
        if cleaned:
            return cleaned
    except Exception:
        pass
    return "huonglyai_bot"


def _build_bot_deeplink(start_param: str = "web", db=None) -> str:
    bot_user = _resolve_customer_bot_username(db=db)
    param = re.sub(r"[^A-Za-z0-9_-]", "", str(start_param or "web").strip()) or "web"
    return f"https://t.me/{bot_user}?start={param[:64]}"


def _serialize_public_ticket(ticket) -> dict:
    """Serialize SupportTicket for public endpoints with strict PII masking (no raw phone / chat_id)."""
    d = ticket.to_dict()
    raw_phone = str(d.get("zalo_phone") or "")
    d["zalo_phone"] = _mask_buyer_phone(raw_phone) if raw_phone else ""
    d["telegram_chat_id"] = ""
    return d


def _ticket_opened_by_this_browser(ticket_code: str) -> bool:
    return ticket_code in (session.get("support_tickets") or [])


def _remember_ticket_opened_by_this_browser(ticket_code: str) -> None:
    session["support_tickets"] = ([c for c in (session.get("support_tickets") or []) if c != ticket_code] + [ticket_code])[-10:]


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

        badges_data: dict = {}
        try:
            from services.growth_rewards import compute_community_badges

            badges_data = compute_community_badges(db, orders_or_reviews=rows) or {}
        except Exception as exc_badge:
            try:
                db.rollback()
            except Exception:
                pass
            logger.debug("api_list_verified_reviews badges fallback: %s", type(exc_badge).__name__)
            badges_data = {}

        by_order_id = badges_data.get("by_order_id") if isinstance(badges_data, dict) else {}
        by_review_id = badges_data.get("by_review_id") if isinstance(badges_data, dict) else {}
        by_masked_phone = badges_data.get("by_masked_phone") if isinstance(badges_data, dict) else {}
        for item in items:
            oid_k = str(item.get("order_code") or "").strip().upper()
            rid = item.get("id")
            masked_b = str(item.get("masked_buyer") or "").strip()
            resolved_badges = (
                (by_order_id or {}).get(oid_k)
                or ((by_review_id or {}).get(rid) if rid is not None else None)
                or (by_masked_phone or {}).get(masked_b)
                or []
            )
            item["badges"] = [dict(b) for b in resolved_badges]

        raw_summary = dict((badges_data or {}).get("summary") or {})
        badge_summary = {
            "total_reviews": int(raw_summary.get("total_reviews", total) or 0),
            "pioneer_count": int(raw_summary.get("pioneer_count", 0) or 0),
            "reviewer_expert_count": int(raw_summary.get("reviewer_expert_count", 0) or 0),
            "referral_ambassador_count": int(raw_summary.get("referral_ambassador_count", 0) or 0),
            "badge_defs": dict((badges_data or {}).get("badge_defs") or {}),
        }

        return jsonify({
            "ok": True,
            "success": True,
            "total": total,
            "avg_rating": avg_rating,
            "badge_summary": badge_summary,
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
        # Ownership first, with one answer for "no such order" and "not your order".
        order_zalo_digits = re.sub(r"\D", "", str(order.zalo or "")) if order is not None else ""
        if len(order_zalo_digits) < 4 or order_zalo_digits[-4:] != zalo_last4:
            return jsonify({
                "ok": False,
                "error": "Mã đơn hoặc 4 chữ số cuối SĐT Zalo không khớp.",
            }), 403

        if str(order.status or "").strip().upper() != "COMPLETED":
            return jsonify({
                "ok": False,
                "error": "Chỉ đơn hàng đã HOÀN TẤT (COMPLETED) mới đủ điều kiện gửi đánh giá xác thực hệ thống.",
            }), 400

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
        review_dict = row.to_dict()

        reward_res = None
        try:
            from services.growth_rewards import issue_review_reward_voucher

            reward_res = issue_review_reward_voucher(db, order, rating)
        except Exception as exc_rvw:
            try:
                db.rollback()
            except Exception:
                pass
            logger.warning("issue_review_reward_voucher failed: %s", type(exc_rvw).__name__)
            reward_res = None

        msg_text = "Cảm ơn bạn! Đánh giá đã được gắn huy hiệu Xác thực hệ thống."
        if isinstance(reward_res, dict) and reward_res.get("code"):
            amt_fmt = format_currency_vnd(int(reward_res.get("amount") or 0))
            msg_text = (
                f"Cảm ơn bạn! Đánh giá đã được gắn huy hiệu Xác thực hệ thống và "
                f"tặng Voucher {reward_res['code']} ({amt_fmt} • {reward_res.get('pct', 5)}%) cho đơn tiếp theo."
            )

        return jsonify({
            "ok": True,
            "success": True,
            "review": review_dict,
            "reward_voucher": reward_res,
            "msg": msg_text,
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
        if created_new:
            _remember_ticket_opened_by_this_browser(ticket_code)
        ticket_view = _serialize_public_ticket(ticket)
        if not _ticket_opened_by_this_browser(ticket_code):
            # The message joined a conversation opened elsewhere with the same phone or order code.
            # Typing a phone number is no proof of being that customer: show nothing of theirs.
            ticket_view = {k: ticket_view.get(k) for k in ("id", "ticket_code", "status")}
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
            "ticket": ticket_view,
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

    # The conversation is private: only the browser that opened the ticket (or an admin) may read it.
    may_read = _ticket_opened_by_this_browser(code) or order_status_caller_identity()[0]
    db = models.SessionLocal()
    try:
        ticket = db.query(models.SupportTicket).filter_by(ticket_code=code).first() if may_read else None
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


# ==============================================================================
# GROWTH & ASSISTANT PUBLIC APIs (24/7 Assistant, Maintenance Alert, Bell Notif)
# ==============================================================================

_ORDER_CODE_HASH_RE = re.compile(r"#([A-Za-z]{2,6}[A-Za-z0-9]{4,20})\b")
_ORDER_CODE_UPPER_RE = re.compile(r"\b([A-Z]{2,6}[A-Z0-9]{4,20})\b")
_ORDER_CODE_LOWER_DIGIT_RE = re.compile(r"\b([A-Za-z]{2,6}(?=[A-Za-z0-9]*\d)[A-Za-z0-9]{4,20})\b")
_NON_ORDER_UPPER_WORDS = frozenset({
    "VIETQR", "SHADOWROCKET", "LOCKET", "TIKTOK", "FACEBOOK", "INSTAGRAM",
    "YOUTUBE", "TELEGRAM", "THREADS", "TWITTER", "SHOPEE", "HOTLIKE",
    "CHUNGSUC", "PREMIUM", "VOUCHER", "GIFTCODE", "COMPLETED", "PROCESSING",
    "PENDING", "FAILED", "CANCELLED", "EXPIRED", "OPERATIONAL", "MAINTENANCE",
    "SUPPORT", "ADMIN", "STATUS", "REFUND", "MOBILECONFIG", "SGMODULE",
    "IPHONE", "ANDROID", "GOOGLE", "GITHUB", "VERCEL", "NEONDB", "POSTGRES",
    "VIETNAM",
})
_NON_ORDER_LOWER_PREFIXES = ("iphone", "locket", "tiktok", "shadow", "android", "vietqr", "ios")

_MAINTENANCE_KEY_ALIASES = {
    "hotlike_fire": "fire",
    "hot_fire": "fire",
    "hotlike_moment": "moment",
    "hot_moment": "moment",
    "locket_gold": "locket",
    "chung_suc": "chungsuc",
    "cho_premium": "premium",
}

_ASSISTANT_DEFAULT_CHIPS = [
    "Bảng giá Locket Gold",
    "Giá Tăng Hot Liên Quân",
    "Bảng giá MXH TikTok/FB",
    "Cách cài DNS / Shadowrocket",
    "Chính sách bảo hành",
    "Thanh toán VietQR bao lâu?",
]

_STATUS_LABEL_VI = {
    "PENDING": "Chờ thanh toán VietQR",
    "UNPAID": "Chờ thanh toán VietQR",
    "WAITING_PAYMENT": "Chờ thanh toán VietQR",
    "PARTIAL_PAID": "Thanh toán một phần",
    "PAID": "Đã thanh toán — Chờ xử lý",
    "WAITING_GIFT_CLAIM": "Đã thanh toán — Chờ người nhận mở quà",
    "PROCESSING": "Đang chạy hệ thống",
    "IN_PROGRESS": "Đang chạy hệ thống",
    "RUNNING": "Đang chạy hệ thống",
    "PARTIAL": "Hoàn thành một phần",
    "COORDINATING": models.PUBLIC_DISPATCHING_STATUS_TEXT,
    "PAID_PENDING": models.PUBLIC_DISPATCHING_STATUS_TEXT,
    "DISPATCHING": models.PUBLIC_DISPATCHING_STATUS_TEXT,
    "MANUAL_REVIEW": models.PUBLIC_DISPATCHING_STATUS_TEXT,
    "COMPLETED": "Hoàn thành",
    "DONE": "Hoàn thành",
    "SUCCESS": "Hoàn thành",
    "EXPIRED": "Đã hết hạn thanh toán",
    "CANCELLED": "Đã hủy",
    "CANCELED": "Đã hủy",
    "REFUNDED": "Đã hoàn tiền",
    "FAILED": "Thất bại",
}


def _extract_order_code_from_input(raw_order_code: str, message: str) -> str:
    explicit = re.sub(r"[^A-Za-z0-9_-]", "", str(raw_order_code or "").strip().lstrip("#")).upper()
    if 4 <= len(explicit) <= 32 and explicit not in _NON_ORDER_UPPER_WORDS:
        return explicit

    msg = str(message or "")
    for m in _ORDER_CODE_HASH_RE.finditer(msg):
        cand = m.group(1).upper()
        if cand not in _NON_ORDER_UPPER_WORDS or re.search(r"\d", cand):
            return cand

    for m in _ORDER_CODE_UPPER_RE.finditer(msg):
        cand = m.group(1)
        if cand not in _NON_ORDER_UPPER_WORDS:
            return cand

    for m in _ORDER_CODE_LOWER_DIGIT_RE.finditer(msg):
        cand_raw = m.group(1)
        cand_low = cand_raw.lower()
        cand_up = cand_raw.upper()
        if cand_up in _NON_ORDER_UPPER_WORDS:
            continue
        if cand_low.startswith(_NON_ORDER_LOWER_PREFIXES):
            continue
        return cand_up

    return ""


def _build_locket_pricing_rows(cfg: dict) -> list[dict]:
    pay_cfg = cfg.get("payment") if isinstance(cfg.get("payment"), dict) else {}
    raw_pkgs = (
        cfg.get("locket_packages")
        or cfg.get("locket_pricing")
        or pay_cfg.get("locket_packages")
        or pay_cfg.get("packages")
    )
    has_real = isinstance(raw_pkgs, dict) and len(raw_pkgs) > 0
    pkg_keys = list(raw_pkgs.keys()) if has_real else ["with_dns", "no_dns"]
    ordered_keys = []
    for preferred in ("with_dns", "no_dns"):
        if preferred in pkg_keys:
            ordered_keys.append(preferred)
    for k in pkg_keys:
        if k not in ordered_keys:
            ordered_keys.append(k)

    rows: list[dict] = []
    for pkg_id in ordered_keys:
        resolved = resolve_locket_package_pricing(cfg, pkg_id, vip_pct=0)
        pkg_meta = resolved.get("pkg") if isinstance(resolved.get("pkg"), dict) else {}
        amt = int(resolved.get("amount") or (30000 if pkg_id == "with_dns" else 10000))
        pkg_name = _scrub_partner_brand(
            resolved.get("package_name") or "",
            fallback=("Giữ Gold (Vĩnh Viễn)" if pkg_id == "with_dns" else "Locket Gold Cơ Bản"),
        )
        badge = _scrub_partner_brand(
            pkg_meta.get("badge") or ("Khuyên Dùng" if pkg_id == "with_dns" else "Tiết Kiệm"),
            fallback="iOS Ready",
        )
        desc = _scrub_partner_brand(
            pkg_meta.get("desc")
            or (
                "Kèm cấu hình DNS + Module Shadowrocket giữ Gold trọn đời trên iOS, 0 cần mật khẩu iCloud."
                if pkg_id == "with_dns"
                else "Kích hoạt Locket Gold 1 lần trên iOS, 0 cần mật khẩu iCloud."
            ),
            fallback="",
        )
        rows.append({
            "id": str(pkg_id),
            "name": pkg_name,
            "price": amt,
            "price_formatted": format_currency_vnd(amt),
            "warranty": "Bảo hành cài lại iOS" if pkg_id == "with_dns" else "Kích hoạt 1 lần",
            "badge": badge,
            "desc": desc,
            "cta_url": f"/?tab=locket&pkg={pkg_id}",
        })
    return rows


def _build_hotlike_pricing_rows(cfg: dict, svc_status: dict) -> list[dict]:
    hl_cfg = cfg.get("hotlike_services") if isinstance(cfg.get("hotlike_services"), dict) else {}
    hl_state: dict = {}
    try:
        fn = getattr(models, "get_hotlike_maintenance_state", None)
        if callable(fn):
            hl_state = fn() or {}
    except Exception:
        hl_state = {}

    defaults = {
        "fire": {
            "name": "Hot Lửa Liên Quân (Trang cá nhân)",
            "mother_price_per_thousand": 1000,
            "markup_percent": 200,
            "min_quantity": 2000,
            "description": "Tăng Độ Hot lửa bền vững theo UID, không tụt chỉ số.",
        },
        "moment": {
            "name": "Hot Like Khoảnh Khắc (Moment)",
            "mother_price_per_thousand": 800,
            "markup_percent": 200,
            "min_quantity": 2000,
            "description": "Thả tim bài đăng Khoảnh Khắc công khai theo UID.",
        },
    }
    svc_enabled = bool(svc_status.get("enabled", True))
    svc_all_maint = bool(svc_status.get("is_maintenance", False))

    rows: list[dict] = []
    for svc_id, meta in defaults.items():
        s_cfg = hl_cfg.get(svc_id) if isinstance(hl_cfg.get(svc_id), dict) else {}
        min_qty = max(2000, safe_int(s_cfg.get("min_quantity"), default=meta["min_quantity"], min_v=2000))
        markup = safe_int(s_cfg.get("markup_percent"), default=meta["markup_percent"], min_v=0, max_v=1000)
        mother = safe_int(s_cfg.get("mother_price_per_thousand"), default=0, min_v=0)
        if mother <= 0:
            tiers = s_cfg.get("price_tiers")
            if isinstance(tiers, list):
                pairs = []
                for t in tiers:
                    if isinstance(t, dict):
                        q = safe_int(t.get("quantity"), default=0)
                        c = safe_int(t.get("provider_cost"), default=0)
                        if q > 0 and c > 0:
                            pairs.append((q, c))
                if pairs:
                    q0, c0 = min(pairs, key=lambda p: p[0])
                    mother = (c0 * 1000 + q0 - 1) // q0
        if mother <= 0:
            mother = meta["mother_price_per_thousand"]
        sale_per_1k = max(500, (mother * markup + 99) // 100)
        min_total = max(1000, (min_qty * sale_per_1k + 999) // 1000)

        flag_key = "fire_maintenance" if svc_id == "fire" else "moment_maintenance"
        pkg_enabled = s_cfg.get("enabled", True) is not False
        is_maint = (not svc_enabled) or svc_all_maint or (not pkg_enabled) or bool(hl_state.get(flag_key))
        rows.append({
            "id": svc_id,
            "name": meta["name"],
            "description": meta["description"],
            "min_quantity": min_qty,
            "price_per_1k": sale_per_1k,
            "price_per_1k_formatted": format_currency_vnd(sale_per_1k),
            "min_total": min_total,
            "min_total_formatted": format_currency_vnd(min_total),
            "available": not is_maint,
            "is_maintenance": is_maint,
            "maintenance_reason": _scrub_partner_brand(svc_status.get("maintenance_reason") or "", fallback="") if is_maint else "",
            "cta_url": f"/?tab=hotlike&service={svc_id}",
        })
    return rows


def _build_mxh_pricing_summary(cfg: dict) -> tuple[list[dict], list[dict]]:
    is_sale, sale_pct = is_sale_campaign_active(cfg)
    raw_services = cfg.get("services") or []
    rows: list[dict] = []
    for s in raw_services:
        if not _is_mxh_item_active(s):
            continue
        if s.get("admin_disabled") is True or s.get("upstream_available") is False:
            continue
        raw_unit = extract_mxh_raw_unit_price(s, cfg=cfg)
        if raw_unit <= 0:
            continue
        eff_unit = raw_unit * (1.0 - float(sale_pct) / 100.0) if (is_sale and 0 < sale_pct < 100) else raw_unit
        eff_unit = round(max(0.01, eff_unit), 2)
        price_per_1k = max(1, int(round(eff_unit * 1000)))
        plat, act = _classify_mxh_item(s)
        min_q = max(1, safe_int(s.get("min"), default=100, min_v=1, max_v=10_000_000))
        max_q = max(min_q, safe_int(s.get("max"), default=100_000, min_v=min_q, max_v=100_000_000))
        sid = str(s.get("service_id") or s.get("service") or s.get("id") or "").strip()
        rows.append({
            "id": sid,
            "name": _scrub_partner_brand(_clean_mxh_name(s.get("custom_name") or s.get("name")), fallback="Gói MXH DTHub"),
            "platform": plat,
            "action": act,
            "unit_price": eff_unit,
            "price_per_1k": price_per_1k,
            "price_per_1k_formatted": format_currency_vnd(price_per_1k),
            "min_qty": min_q,
            "max_qty": max_q,
            "is_fixed_qty": min_q == max_q,
            "warranty": _extract_warranty_label(s),
            "is_fallback": False,
        })

    if not rows:
        landings = get_service_landing_configs(cfg=cfg)
        for slug in ("tang-view-tiktok", "tang-follow-tiktok", "tang-like-facebook"):
            ld = landings.get(slug) or {}
            for r in (ld.get("pricing_rows") or [])[:2]:
                rows.append({
                    "id": str(r.get("id") or ""),
                    "name": _scrub_partner_brand(r.get("name") or "", fallback="Gói MXH DTHub"),
                    "platform": str(ld.get("platform") or "tiktok"),
                    "action": str(ld.get("action") or "view"),
                    "unit_price": float(r.get("unit_price") or 0),
                    "price_per_1k": int(r.get("price_per_1k") or 0),
                    "price_per_1k_formatted": format_currency_vnd(int(r.get("price_per_1k") or 0)),
                    "min_qty": int(r.get("min_qty") or 100),
                    "max_qty": int(r.get("max_qty") or 100000),
                    "is_fixed_qty": False,
                    "warranty": str(r.get("warranty") or "Theo mô tả máy chủ"),
                    "is_fallback": True,
                })

    rows.sort(key=lambda x: (x["price_per_1k"], x["min_qty"]))
    platform_cheapest: dict[str, dict] = {}
    for item in rows:
        p = item["platform"]
        if p not in platform_cheapest:
            platform_cheapest[p] = {
                "platform": p,
                "from_price_per_1k": item["price_per_1k"],
                "from_price_formatted": item["price_per_1k_formatted"],
                "sample_name": item["name"],
                "cta_url": f"/?tab=mxh&platform={p}",
            }
    return rows[:12], list(platform_cheapest.values())


def _build_live_pricing_summary(cfg: dict, services_catalog_map: dict, db=None) -> dict:
    is_sale, sale_pct = is_sale_campaign_active(cfg)
    locket_rows = _build_locket_pricing_rows(cfg)
    hotlike_rows = _build_hotlike_pricing_rows(cfg, services_catalog_map.get("hotlike") or {})
    mxh_rows, mxh_platforms = _build_mxh_pricing_summary(cfg)

    chungsuc_rows: list[dict] = []
    if (services_catalog_map.get("chungsuc") or {}).get("enabled", True):
        cs_pkgs = cfg.get("chungsuc_packages") if isinstance(cfg.get("chungsuc_packages"), dict) else {}
        for k, v in cs_pkgs.items():
            if not isinstance(v, dict):
                continue
            amt = safe_int(v.get("price"), default=0, min_v=0)
            if amt > 0:
                chungsuc_rows.append({
                    "id": str(k),
                    "name": _scrub_partner_brand(v.get("name") or k, fallback=f"Gói Chung Sức {k}"),
                    "price": amt,
                    "price_formatted": format_currency_vnd(amt),
                })

    premium_rows: list[dict] = []
    if (services_catalog_map.get("premium") or {}).get("enabled", True):
        prem_dict = cfg.get("premium_services") if isinstance(cfg.get("premium_services"), dict) else {}
        own_sess = db is None
        sess = models.SessionLocal() if own_sess else db
        try:
            cfg_row = sess.query(models.AppConfig).filter_by(key="premium_services").first()
            if cfg_row and cfg_row.value:
                parsed = json.loads(cfg_row.value)
                if isinstance(parsed, dict) and parsed:
                    prem_dict = parsed
        except Exception:
            try:
                sess.rollback()
            except Exception:
                pass
        finally:
            if own_sess:
                sess.close()

        for p_key, p_val in (prem_dict or {}).items():
            if not isinstance(p_val, dict) or p_val.get("active", True) is False:
                continue
            p_name = _scrub_partner_brand(p_val.get("name") or p_key, fallback="Gói Premium")
            pkgs = p_val.get("packages") if isinstance(p_val.get("packages"), dict) else {}
            prices = [safe_int(pv.get("price"), default=0, min_v=0) for pv in pkgs.values() if isinstance(pv, dict)]
            prices = [x for x in prices if x > 0]
            min_p = min(prices) if prices else safe_int(p_val.get("price"), default=0, min_v=0)
            if min_p > 0:
                premium_rows.append({
                    "id": str(p_key),
                    "name": p_name,
                    "price": min_p,
                    "price_formatted": format_currency_vnd(min_p),
                })

    vip_payload = models.get_public_vip_tiers_payload()
    return _sanitize_public_obj({
        "locket": locket_rows,
        "hotlike": hotlike_rows,
        "mxh": mxh_rows,
        "mxh_platforms": mxh_platforms,
        "chungsuc": chungsuc_rows,
        "premium": premium_rows,
        "sale_campaign": {
            "active": bool(is_sale and sale_pct > 0),
            "discount_percent": float(sale_pct if is_sale else 0.0),
        },
        "vip_tiers": vip_payload.get("tiers") or [],
    })


def _build_assistant_faq_payload(cfg: dict | None = None, db=None) -> dict:
    resolved_cfg = cfg if isinstance(cfg, dict) else (config_manager.load_config() or {})
    services_catalog = get_services_catalog(cfg=resolved_cfg, include_maintenance=True)
    services_map = {item["key"]: item for item in services_catalog}
    pricing_summary = _build_live_pricing_summary(resolved_cfg, services_map, db=db)

    locket_txt = " • ".join(f"{r['name']}: {r['price_formatted']}" for r in pricing_summary.get("locket") or [])
    hotlike_txt = " • ".join(
        f"{r['name']}: {r['price_per_1k_formatted']}/1K (tối thiểu {r['min_quantity']:,})".replace(",", ".")
        for r in pricing_summary.get("hotlike") or []
    )
    mxh_txt = " • ".join(
        f"{p['platform'].capitalize()} từ {p['from_price_formatted']}/1K"
        for p in (pricing_summary.get("mxh_platforms") or [])[:4]
    ) or "Xem bảng giá LIVE ngay trong tab Mạng Xã Hội."

    faqs = [
        {
            "id": "locket_gold",
            "category": "locket",
            "q": "Giá nâng cấp Locket Gold iOS và cách cài DNS / Shadowrocket?",
            "a": (
                f"Bảng giá LIVE hiện tại: {locket_txt}. Không cần mật khẩu iCloud/Apple ID. "
                "Sau khi thanh toán VietQR, mở trang đơn hàng (/track/<mã_đơn>) để tải hồ sơ DNS (.mobileconfig) "
                "hoặc cài Module Shadowrocket VIP theo hướng dẫn chi tiết tại mục Hướng Dẫn (/?tab=guide)."
            ),
            "chip": "Bảng giá Locket Gold",
            "action_url": "/?tab=locket",
        },
        {
            "id": "hotlike",
            "category": "hotlike",
            "q": "Giá Tăng Hot Liên Quân (Hot Lửa & Khoảnh Khắc) bao nhiêu?",
            "a": (
                f"Giá LIVE theo 1.000 lượt: {hotlike_txt}. Chỉ cần nhập UID và bấm Check UID để xác nhận đúng tên nhân vật, 0 mật khẩu Garena."
            ),
            "chip": "Giá Tăng Hot Liên Quân",
            "action_url": "/?tab=hotlike",
        },
        {
            "id": "mxh",
            "category": "mxh",
            "q": "Bảng giá Tăng Tương Tác MXH (TikTok, Facebook, IG, YouTube)?",
            "a": (
                f"Giá tham khảo LIVE: {mxh_txt}. Lưu ý đặt bài viết/tài khoản ở chế độ Công khai (Quả địa cầu) và không đặt chồng nhiều đơn trên cùng 1 link."
            ),
            "chip": "Bảng giá MXH TikTok/FB",
            "action_url": "/?tab=mxh",
        },
        {
            "id": "payment_vietqr",
            "category": "payment",
            "q": "Thanh toán VietQR bao lâu thì hệ thống xác nhận và chạy đơn?",
            "a": (
                "Hệ thống đối soát chuyển khoản VietQR hoàn toàn tự động 24/7 trong 5–15 giây sau khi chuyển đúng số tiền và đúng nội dung mã đơn hàng. "
                "Mã QR có hiệu lực trong 15 phút."
            ),
            "chip": "Thanh toán VietQR bao lâu?",
            "action_url": "/?tab=lookup",
        },
        {
            "id": "warranty_refund",
            "category": "policy",
            "q": "Chính sách bảo hành & hoàn tiền Voucher của DTHub như thế nào?",
            "a": (
                "Nếu đơn hàng không thể xử lý, hệ thống tự động hoàn 100% giá trị vào Voucher hoàn tiền (RF...) để dùng ngay cho đơn mới hoặc trừ trực tiếp tại Giỏ hàng. "
                "Chi tiết quy định xem tại /refund-policy."
            ),
            "chip": "Chính sách bảo hành",
            "action_url": "/refund-policy",
        },
        {
            "id": "review_reward",
            "category": "rewards",
            "q": "Đánh giá đơn hoàn tất có được nhận quà hay Voucher không?",
            "a": (
                "Có! Đơn trạng thái COMPLETED khi gửi đánh giá xác thực tại /danh-gia sẽ nhận ngay Voucher thưởng 3%–5% "
                "(từ 2.000đ đến 10.000đ, tối đa 1 lần/đơn) cho đơn tiếp theo."
            ),
            "chip": "Đánh giá nhận Voucher 3%–5%",
            "action_url": "/danh-gia",
        },
    ]

    services_status = [
        {
            "key": s["key"],
            "label": s["label"],
            "short_label": s["short_label"],
            "enabled": bool(s["enabled"]),
            "is_maintenance": bool(s["is_maintenance"]),
            "partial_maintenance": bool(s.get("partial_maintenance")),
            "status_state": s["status_state"],
            "status_label": s["status_label"],
            "maintenance_reason": _scrub_partner_brand(s.get("maintenance_reason") or "", fallback="") if s.get("maintenance_reason") else "",
            "tab_url": s["tab_url"],
            "landing_url": s["landing_url"],
        }
        for s in services_catalog
    ]

    return _sanitize_public_obj({
        "ok": True,
        "success": True,
        "faqs": faqs,
        "quick_chips": list(_ASSISTANT_DEFAULT_CHIPS),
        "services_status": services_status,
        "pricing_summary": pricing_summary,
        "bot_link": _build_bot_deeplink("web", db=db),
        "links": {
            "guide": "/?tab=guide",
            "refund_policy": "/refund-policy",
            "reviews": "/danh-gia",
            "status": "/status",
            "vip": "/dac-quyen-vip",
        },
    })


def _build_safe_order_summary(order, db=None) -> dict:
    oid = str(getattr(order, "order_id", "") or "").strip().upper()
    raw_status = str(getattr(order, "status", "PENDING") or "PENDING").strip().upper()
    public_status = "DISPATCHING" if raw_status in ("FAILED", "MANUAL_REVIEW") else raw_status
    status_text = _STATUS_LABEL_VI.get(raw_status, raw_status)
    pkg_name = _scrub_partner_brand(
        str(getattr(order, "package_name", None) or getattr(order, "service_type", None) or "Dịch vụ DTHub"),
        fallback="Dịch vụ DTHub",
    )
    qty = int(getattr(order, "quantity", 0) or 0)
    delivered = int(getattr(order, "delivered", 0) or 0)
    rem_raw = getattr(order, "remains", None)
    remains = int(rem_raw) if rem_raw is not None else max(0, qty - delivered)
    sc_raw = getattr(order, "start_count", None)
    if sc_raw is None and hasattr(order, "get_extra"):
        sc_raw = order.get_extra("start_count")
    start_count = int(sc_raw) if sc_raw is not None else None
    progress = 100 if raw_status in ("COMPLETED", "DONE", "SUCCESS") else (
        min(100, max(0, int(round(delivered * 100 / qty)))) if qty > 0 else 0
    )

    is_gift = False
    try:
        is_gift = bool(order.get_extra("is_gift")) or bool(models.is_gift_order(db, order))
    except Exception:
        is_gift = False
    masked_zalo = "" if is_gift else (_mask_buyer_phone(getattr(order, "zalo", "") or "") if getattr(order, "zalo", None) else "")

    amt = int(getattr(order, "amount", 0) or 0)
    is_completed = raw_status in ("COMPLETED", "DONE", "SUCCESS")
    return _sanitize_public_obj({
        "order_code": oid,
        "service_type": str(getattr(order, "service_type", "") or "").lower(),
        "package_name": pkg_name,
        "status": public_status,
        "status_text": status_text,
        "amount": amt,
        "amount_formatted": format_currency_vnd(amt),
        "quantity": qty,
        "delivered": delivered,
        "remains": remains,
        "start_count": start_count,
        "progress": progress,
        "masked_zalo": masked_zalo,
        "created_at": format_datetime_vn(getattr(order, "created_at", None)),
        "paid_at": format_datetime_vn(getattr(order, "paid_at", None)),
        "completed_at": format_datetime_vn(getattr(order, "completed_at", None)),
        "track_url": f"/track/{oid}",
        "can_review": is_completed,
        "review_url": f"/danh-gia?order={oid}" if is_completed else None,
    })


def _format_order_assistant_reply(summary: dict) -> tuple[str, list[dict], list[str]]:
    oid = summary["order_code"]
    pkg = summary["package_name"]
    st_text = summary["status_text"]
    status = summary["status"]
    lines = [
        f"Đơn hàng #{oid} ({pkg}):",
        f"• Trạng thái: {st_text} • Giá trị: {summary['amount_formatted']}",
    ]
    if summary.get("quantity", 0) > 0:
        prog_line = f"• Tiến độ: {summary['delivered']:,}/{summary['quantity']:,} ({summary['progress']}%)".replace(",", ".")
        if summary.get("start_count") is not None:
            prog_line += f" • Start count: {int(summary['start_count']):,}".replace(",", ".")
        lines.append(prog_line)
    elif summary.get("start_count") is not None:
        lines.append(f"• Start count ghi nhận: {int(summary['start_count']):,}".replace(",", "."))

    if summary.get("masked_zalo"):
        lines.append(f"• SĐT Zalo: {summary['masked_zalo']}")

    actions = [{"label": f"Xem chi tiết #{oid}", "url": summary["track_url"]}]
    chips = ["Thanh toán VietQR bao lâu?", "Chính sách bảo hành"]
    if summary.get("can_review") and summary.get("review_url"):
        lines.append(f"• Đơn đã hoàn tất! Bạn có thể đánh giá tại {summary['review_url']} để nhận Voucher thưởng 3%–5% (2.000đ–10.000đ).")
        actions.append({"label": "Đánh giá nhận Voucher 3%–5%", "url": summary["review_url"]})
        chips.insert(0, "Đánh giá nhận Voucher 3%–5%")
    elif status in ("PENDING", "WAITING_PAYMENT", "PARTIAL_PAID"):
        lines.append(f"• Vui lòng quét VietQR tại {summary['track_url']} đúng nội dung {oid} (hệ thống xác nhận tự động sau 5–15 giây).")
    elif status in ("PAID", "PROCESSING", "DISPATCHING"):
        lines.append("• Hệ thống đang xử lý tự động. Nếu cần Admin kiểm tra gấp, hãy bấm nút Gửi Ticket Hỗ Trợ bên dưới.")

    return "\n".join(lines), actions, chips


def _build_assistant_reply(message: str, explicit_order_code: str, db) -> dict:
    cfg = config_manager.load_config() or {}
    faq_bundle = _build_assistant_faq_payload(cfg=cfg, db=db)
    pricing = faq_bundle["pricing_summary"]
    services_status = faq_bundle["services_status"]
    services_by_key = {s["key"]: s for s in services_status}
    bot_link = faq_bundle["bot_link"]

    detected_code = _extract_order_code_from_input(explicit_order_code, message)
    folded = _fold_vi_lower(message)

    # 1. Order Lookup Flow (Strict PII & Partner Masking). Only the buyer gets an answer about the
    # order: everyone else reads the same text whether or not the code exists.
    if detected_code:
        order = db.get(models.Order, detected_code)
        if order is not None and order_status_caller_is_owner(order):
            summary = _build_safe_order_summary(order, db=db)
            reply_txt, actions, chips = _format_order_assistant_reply(summary)
            return {
                "ok": True,
                "success": True,
                "intent": "order_status",
                "reply": _scrub_partner_brand(reply_txt),
                "quick_chips": chips,
                "actions": actions,
                "order_summary": summary,
                "can_escalate_ticket": True,
                "ticket_prefill": {
                    "subject": f"Hỗ trợ đơn #{summary['order_code']}",
                    "order_code": summary["order_code"],
                },
                "bot_link": bot_link,
            }

        # Check CartBatch if CART...
        if detected_code.startswith("CART"):
            children = (
                db.query(models.Order)
                .filter(models.Order.batch_code == detected_code)
                .order_by(models.Order.created_at.asc())
                .all()
            )
            if children and all(order_status_caller_is_owner(c) for c in children):
                total_amt = sum(int(getattr(c, "amount", 0) or 0) for c in children)
                statuses = [str(getattr(c, "status", "PENDING") or "PENDING").upper() for c in children]
                done_cnt = sum(1 for st in statuses if st in ("COMPLETED", "DONE", "SUCCESS"))
                reply_txt = (
                    f"Đơn Giỏ hàng gộp #{detected_code} gồm {len(children)} món ({format_currency_vnd(total_amt)}):\n"
                    f"• Tiến độ hoàn tất: {done_cnt}/{len(children)} đơn con.\n"
                    f"• Xem chi tiết từng món tại /?tab=lookup&q={detected_code}."
                )
                return {
                    "ok": True,
                    "success": True,
                    "intent": "cart_batch_status",
                    "reply": _scrub_partner_brand(reply_txt),
                    "quick_chips": ["Chính sách bảo hành", "Thanh toán VietQR bao lâu?"],
                    "actions": [{"label": "Tra cứu giỏ hàng", "url": f"/?tab=lookup&q={detected_code}"}],
                    "order_summary": None,
                    "can_escalate_ticket": True,
                    "ticket_prefill": {
                        "subject": f"Hỗ trợ giỏ hàng #{detected_code}",
                        "order_code": detected_code,
                    },
                    "bot_link": bot_link,
                }

        return {
            "ok": True,
            "success": True,
            "intent": "order_verify_required",
            "reply": (
                f"Để xem đơn #{detected_code}, bạn vui lòng mở trang Tra cứu và nhập mã đơn cùng số điện thoại đã đặt. "
                "DTHub chỉ gửi thông tin đơn cho chủ đơn. Nếu vẫn không thấy đơn, hãy kiểm tra lại mã "
                "(VD: HL..., TT..., LK..., CS..., PR...) hoặc bấm Gửi Ticket Hỗ Trợ bên dưới."
            ),
            "quick_chips": ["Thanh toán VietQR bao lâu?", "Chính sách bảo hành", "Bảng giá dịch vụ"],
            "actions": [{"label": "Mở trang Tra cứu", "url": "/tra-cuu"}],
            "order_summary": None,
            "can_escalate_ticket": True,
            "ticket_prefill": {
                "subject": f"Kiểm tra đơn #{detected_code}",
                "order_code": detected_code,
            },
            "bot_link": bot_link,
        }

    # 2. Locket Gold & DNS / Shadowrocket Guide
    if any(kw in folded for kw in ("locket", "gold", "dns", "shadowrocket", "mobileconfig", "sgmodule", "icloud", "giu gold")):
        lk_svc = services_by_key.get("locket") or {}
        lk_rows = pricing.get("locket") or []
        price_lines = [f"• {r['name']}: {r['price_formatted']} ({r['warranty']})" for r in lk_rows]
        status_note = ""
        if lk_svc.get("is_maintenance"):
            status_note = f"\n⚠️ Lưu ý: Locket Gold hiện đang {lk_svc.get('status_label', 'Bảo trì')}. {lk_svc.get('maintenance_reason', '')}".strip()
        reply_txt = (
            "Bảng giá & Hướng dẫn Locket Gold iOS (0 mật khẩu iCloud, giữ nguyên ảnh & bạn bè):\n"
            + "\n".join(price_lines)
            + "\n\nCách cài DNS / Shadowrocket sau thanh toán:\n"
            "1. Mở trang đơn hàng (/track/<mã_đơn>) hoặc mục Hướng Dẫn (/?tab=guide • /huong-dan).\n"
            "2. Với gói Giữ Gold Vĩnh Viễn: tải hồ sơ DNS (.mobileconfig) cài đặt trong Cài đặt iPhone → Cài đặt chung → VPN & Quản lý thiết bị, hoặc cài Module Shadowrocket VIP theo Video hướng dẫn.\n"
            "3. Nếu đổi máy hoặc cập nhật iOS làm mất Gold, bạn được hỗ trợ cài lại miễn phí."
            + status_note
        )
        return {
            "ok": True,
            "success": True,
            "intent": "locket_gold",
            "reply": _scrub_partner_brand(reply_txt),
            "quick_chips": ["Thanh toán VietQR bao lâu?", "Chính sách bảo hành", "Bảng giá Tăng Hot Liên Quân"],
            "actions": [
                {"label": "Đặt Locket Gold", "url": "/?tab=locket"},
                {"label": "Xem Hướng Dẫn Cài Đặt", "url": "/?tab=guide"},
            ],
            "order_summary": None,
            "can_escalate_ticket": True,
            "ticket_prefill": {"subject": "Hỗ trợ cài đặt Locket Gold / DNS", "order_code": ""},
            "bot_link": bot_link,
        }

    # 3. Warranty / Refund Policy
    if any(kw in folded for kw in ("bao hanh", "hoan tien", "refund", "tut", "doi tra", "chinh sach")):
        reply_txt = (
            "Chính sách Bảo hành & Hoàn tiền minh bạch tại DTHub (/refund-policy):\n"
            "• Nếu đơn hàng không thể thực hiện, 100% giá trị được hoàn tự động thành Voucher hoàn tiền (RF...) — dùng được ngay cho đơn mới hoặc trừ trực tiếp trong Giỏ hàng.\n"
            "• Các gói MXH ghi rõ thời gian bảo hành ngay trên thẻ máy chủ; gói Locket Gold Giữ Vĩnh Viễn được bảo hành cài lại DNS/Shadowrocket.\n"
            "• Nếu đơn đã hoàn tất hoặc bị tụt trong hạn bảo hành, hãy bấm Gửi Ticket Hỗ Trợ đính kèm mã đơn để Admin xử lý ngay."
        )
        return {
            "ok": True,
            "success": True,
            "intent": "warranty_refund",
            "reply": _scrub_partner_brand(reply_txt),
            "quick_chips": ["Bảng giá Locket Gold", "Thanh toán VietQR bao lâu?", "Đánh giá nhận Voucher 3%–5%"],
            "actions": [{"label": "Xem Chính Sách Hoàn Tiền", "url": "/refund-policy"}],
            "order_summary": None,
            "can_escalate_ticket": True,
            "ticket_prefill": {"subject": "Yêu cầu bảo hành / kiểm tra hoàn tiền", "order_code": ""},
            "bot_link": bot_link,
        }

    # 4. VietQR Payment & Processing Time
    if any(kw in folded for kw in ("vietqr", "thanh toan", "chuyen khoan", "quet qr", "bao lau", "het han", "nap tien")):
        reply_txt = (
            "Hướng dẫn thanh toán VietQR tự động 24/7:\n"
            "• Sau khi tạo đơn hoặc Giỏ hàng, quét mã VietQR (giữ nguyên số tiền và nội dung chuyển khoản là mã đơn hàng).\n"
            "• Hệ thống đối soát tự động sau 5–15 giây và kích hoạt đơn ngay.\n"
            "• Mã QR có hiệu lực trong 15 phút. Nếu bạn đã chuyển khoản nhưng chưa thấy đơn cập nhật sau 2 phút, hãy bấm Gửi Ticket Hỗ Trợ đính kèm mã đơn."
        )
        return {
            "ok": True,
            "success": True,
            "intent": "payment_vietqr",
            "reply": _scrub_partner_brand(reply_txt),
            "quick_chips": ["Chính sách bảo hành", "Bảng giá Locket Gold", "Bảng giá Tăng Hot Liên Quân"],
            "actions": [{"label": "Tra cứu đơn hàng", "url": "/?tab=lookup"}],
            "order_summary": None,
            "can_escalate_ticket": True,
            "ticket_prefill": {"subject": "Kiểm tra giao dịch VietQR", "order_code": ""},
            "bot_link": bot_link,
        }

    # 5. Hotlike Liên Quân Pricing
    if any(kw in folded for kw in ("hotlike", "do hot", "hot lua", "khoanh khac", "lien quan", "uid")):
        hl_svc = services_by_key.get("hotlike") or {}
        hl_rows = pricing.get("hotlike") or []
        hl_lines = [
            f"• {r['name']}: {r['price_per_1k_formatted']}/1.000 like (Tối thiểu {r['min_quantity']:,} = {r['min_total_formatted']}) — {'Đang mở' if r['available'] else 'Tạm bảo trì'}".replace(",", ".")
            for r in hl_rows
        ]
        if hl_svc.get("maintenance_reason"):
            hl_lines.append(f"⚠️ Trạng thái: {hl_svc['maintenance_reason']}")
        reply_txt = (
            "Bảng giá Tăng Hot Liên Quân LIVE (0 mật khẩu Garena, chỉ cần UID):\n"
            + "\n".join(hl_lines)
            + "\n• Bấm Check UID ngay trên tab Tăng Hot để xác nhận đúng tên nhân vật trước khi thanh toán."
        )
        return {
            "ok": True,
            "success": True,
            "intent": "hotlike_pricing",
            "reply": _scrub_partner_brand(reply_txt),
            "quick_chips": ["Bảng giá MXH TikTok/FB", "Bảng giá Locket Gold", "Thanh toán VietQR bao lâu?"],
            "actions": [
                {"label": "Đặt Tăng Hot Liên Quân", "url": "/?tab=hotlike"},
                {"label": "Check UID Liên Quân", "url": "/kiem-tra-do-hot-lien-quan"},
            ],
            "order_summary": None,
            "can_escalate_ticket": True,
            "ticket_prefill": {"subject": "Tư vấn Tăng Hot Liên Quân", "order_code": ""},
            "bot_link": bot_link,
        }

    # 6. MXH Pricing (TikTok / Facebook / IG / YouTube...)
    if any(kw in folded for kw in ("mxh", "tiktok", "facebook", "instagram", "youtube", "threads", "telegram", "shopee", "view", "follow", "tim", "like", "sub", "comment")):
        sale_info = pricing.get("sale_campaign") or {}
        mxh_plats = pricing.get("mxh_platforms") or []
        mxh_rows = pricing.get("mxh") or []
        plat_lines = [
            f"• {p['platform'].capitalize()}: từ {p['from_price_formatted']}/1.000 ({p['sample_name']})"
            for p in mxh_plats[:6]
        ]
        sample_lines = [
            f"  - {r['name']}: {r['price_per_1k_formatted']}/1K ({r['warranty']})"
            for r in mxh_rows[:4]
        ]
        sale_note = (
            f"\n🔥 Flash Sale đang giảm {int(round(sale_info['discount_percent']))}% tự động vào giá MXH!"
            if sale_info.get("active")
            else ""
        )
        reply_txt = (
            "Bảng giá Tăng Tương Tác MXH LIVE tại DTHub:\n"
            + ("\n".join(plat_lines) if plat_lines else "\n".join(sample_lines))
            + (("\n\nGói tiêu biểu:\n" + "\n".join(sample_lines)) if plat_lines and sample_lines else "")
            + sale_note
            + "\n• Nhớ mở Công khai bài viết/kênh (biểu tượng Quả địa cầu) trước khi đặt đơn."
        )
        return {
            "ok": True,
            "success": True,
            "intent": "mxh_pricing",
            "reply": _scrub_partner_brand(reply_txt),
            "quick_chips": ["Giá Tăng Hot Liên Quân", "Bảng giá Locket Gold", "Chính sách bảo hành"],
            "actions": [
                {"label": "Mở tab Mạng Xã Hội", "url": "/?tab=mxh"},
                {"label": "Check Link Công Khai", "url": "/kiem-tra-link-cong-khai"},
            ],
            "order_summary": None,
            "can_escalate_ticket": True,
            "ticket_prefill": {"subject": "Tư vấn dịch vụ MXH", "order_code": ""},
            "bot_link": bot_link,
        }

    # 7. Maintenance / System Status
    if any(kw in folded for kw in ("bao tri", "trang thai", "status", "mo lai", "hoat dong")):
        lines = [
            f"• {s['label']}: {s['status_label']}" + (f" ({s['maintenance_reason']})" if s.get("maintenance_reason") else "")
            for s in services_status
        ]
        reply_txt = (
            "Trạng thái dịch vụ LIVE hiện tại:\n"
            + "\n".join(lines)
            + "\n• Nếu dịch vụ bạn cần đang bảo trì, bạn có thể bấm nút Nhận thông báo khi mở lại qua Telegram/Zalo ngay trên thẻ bảo trì!"
        )
        return {
            "ok": True,
            "success": True,
            "intent": "system_status",
            "reply": _scrub_partner_brand(reply_txt),
            "quick_chips": ["Bảng giá Locket Gold", "Giá Tăng Hot Liên Quân", "Chính sách bảo hành"],
            "actions": [{"label": "Xem trang Trạng thái", "url": "/status"}],
            "order_summary": None,
            "can_escalate_ticket": True,
            "ticket_prefill": {"subject": "Hỏi trạng thái bảo trì dịch vụ", "order_code": ""},
            "bot_link": bot_link,
        }

    # 8. VIP Tiers / Reviews / General Pricing
    if any(kw in folded for kw in ("gia", "bang gia", "bao nhieu", "price", "vip", "danh gia", "review", "voucher", "uu dai", "chung suc", "premium")):
        lk_str = " | ".join(f"{r['name']}: {r['price_formatted']}" for r in pricing.get("locket") or [])
        hl_str = " | ".join(f"{r['name']}: {r['price_per_1k_formatted']}/1K" for r in pricing.get("hotlike") or [])
        mxh_str = " | ".join(f"{p['platform'].capitalize()} từ {p['from_price_formatted']}/1K" for p in (pricing.get("mxh_platforms") or [])[:4])
        vip_tiers = pricing.get("vip_tiers") or []
        vip_str = " • ".join(f"{t['name']} (-{t['discount_pct']}%)" for t in vip_tiers[:4]) if vip_tiers else "Giảm giá VIP trọn đời theo SĐT Zalo"
        sale_info = pricing.get("sale_campaign") or {}
        sale_line = (
            f"\n• Flash Sale: Đang giảm {int(round(sale_info['discount_percent']))}% cho các gói MXH!"
            if sale_info.get("active")
            else ""
        )
        reply_txt = (
            "Tóm tắt Bảng Giá LIVE tại DTHub:\n"
            f"• Locket Gold iOS: {lk_str}\n"
            f"• Tăng Hot Liên Quân: {hl_str}\n"
            f"• Mạng Xã Hội (MXH): {mxh_str or 'Đặt trực tiếp tại tab MXH'}\n"
            f"• Đặc quyền VIP: {vip_str} (xem tại /dac-quyen-vip)\n"
            "• Đánh giá đơn COMPLETED tại /danh-gia nhận ngay Voucher thưởng 3%–5% (2.000đ–10.000đ)."
            + sale_line
        )
        return {
            "ok": True,
            "success": True,
            "intent": "pricing_overview",
            "reply": _scrub_partner_brand(reply_txt),
            "quick_chips": ["Bảng giá Locket Gold", "Cách cài DNS / Shadowrocket", "Chính sách bảo hành"],
            "actions": [
                {"label": "Xem Đặc quyền VIP", "url": "/dac-quyen-vip"},
                {"label": "Đánh giá nhận Voucher", "url": "/danh-gia"},
            ],
            "order_summary": None,
            "can_escalate_ticket": True,
            "ticket_prefill": {"subject": "Tư vấn bảng giá dịch vụ DTHub", "order_code": ""},
            "bot_link": bot_link,
        }

    # 9. Default Friendly Greeting & Capabilities
    reply_txt = (
        "Xin chào! Mình là Trợ lý Dịch Vụ DTHub 24/7.\n"
        "Bạn có thể gửi trực tiếp:\n"
        "• Mã đơn hàng (VD: #HL123456 hoặc #TT123456) để kiểm tra trạng thái & tiến độ tức thì.\n"
        "• Câu hỏi về bảng giá LIVE (Locket Gold, Tăng Hot Liên Quân, MXH), hướng dẫn cài DNS/Shadowrocket, thanh toán VietQR hoặc bảo hành (/refund-policy).\n"
        "• Hoặc bấm Gửi Ticket Hỗ Trợ bên dưới để kết nối trực tiếp Admin!"
    )
    return {
        "ok": True,
        "success": True,
        "intent": "greeting",
        "reply": reply_txt,
        "quick_chips": list(_ASSISTANT_DEFAULT_CHIPS),
        "actions": [
            {"label": "Hướng dẫn chi tiết", "url": "/?tab=guide"},
            {"label": "Chính sách hoàn tiền", "url": "/refund-policy"},
        ],
        "order_summary": None,
        "can_escalate_ticket": True,
        "ticket_prefill": {"subject": "Hỗ trợ dịch vụ DTHub", "order_code": ""},
        "bot_link": bot_link,
    }


@vip_public_bp.route("/api/public/assistant/faq", methods=["GET"])
def api_public_assistant_faq():
    """Live FAQ & pricing summary for the 24/7 service assistant (0 outbound HTTP, partner-scrubbed)."""
    app_mod = sys.modules.get("app")
    cache_get = getattr(app_mod, "ram_cache_get", None)
    cache_set = getattr(app_mod, "ram_cache_set", None)
    force_fresh = str(request.args.get("fresh") or request.args.get("nocache") or "").strip().lower() in ("1", "true", "yes")
    if callable(cache_get) and not force_fresh:
        cached = cache_get("public:assistant_faq")
        if isinstance(cached, dict):
            return make_response(jsonify(cached), 200)

    db = models.SessionLocal()
    try:
        cfg = config_manager.load_config() or {}
        payload = _build_assistant_faq_payload(cfg=cfg, db=db)
        if callable(cache_set):
            cache_set("public:assistant_faq", payload, ttl=30.0)
        resp = make_response(jsonify(payload), 200)
        return resp
    except Exception as exc:
        db.rollback()
        logger.warning("api_public_assistant_faq failed: %s", type(exc).__name__)
        return jsonify({"ok": False, "error": "Không thể tải FAQ trợ lý lúc này."}), 500
    finally:
        db.close()


@vip_public_bp.route("/api/public/assistant", methods=["POST"])
def api_public_assistant():
    """24/7 Service Assistant API: safe order lookup + live DB pricing/guide/policy Q&A + ticket escalation."""
    data = safe_json_dict(request)
    message = safe_str(data.get("message") or data.get("q") or data.get("text"), max_len=1000)
    explicit_order_code = safe_str(data.get("order_code") or data.get("order_id"), max_len=64)

    order_status_caller_identity()
    db = models.SessionLocal()
    try:
        payload = _build_assistant_reply(message, explicit_order_code, db)
        resp = make_response(jsonify(_sanitize_public_obj(payload)), 200)
        set_no_store(resp)
        return resp
    except Exception as exc:
        db.rollback()
        logger.warning("api_public_assistant failed: %s", type(exc).__name__)
        return jsonify({
            "ok": True,
            "success": True,
            "intent": "fallback",
            "reply": "Hệ thống trợ lý tạm bận trong giây lát. Bạn vui lòng bấm Gửi Ticket Hỗ Trợ để Admin kiểm tra trực tiếp cho bạn nhé!",
            "quick_chips": list(_ASSISTANT_DEFAULT_CHIPS[:4]),
            "actions": [{"label": "Mở hướng dẫn", "url": "/?tab=guide"}],
            "order_summary": None,
            "can_escalate_ticket": True,
            "ticket_prefill": {
                "subject": "Cần hỗ trợ dịch vụ DTHub",
                "order_code": explicit_order_code.lstrip("#").upper(),
            },
            "bot_link": _build_bot_deeplink("web"),
        }), 200
    finally:
        db.close()


def _validate_and_normalize_maintenance_service_key(raw_key: str, cfg: dict) -> str:
    clean = str(raw_key or "").strip().lower()[:64]
    if not clean:
        return ""
    canonical = _MAINTENANCE_KEY_ALIASES.get(clean, clean)

    allowed_catalog = {item["key"] for item in get_services_catalog(cfg=cfg, include_maintenance=False)}
    allowed_keys = allowed_catalog | {"fire", "moment"}
    if canonical in allowed_keys:
        return canonical

    # Also allow active/configured MXH service_id if explicitly toggled per server
    for s in (cfg.get("services") or []):
        if isinstance(s, dict):
            sid = str(s.get("service_id") or s.get("service") or s.get("id") or "").strip().lower()
            if sid and sid == canonical:
                return canonical

    # Allow Stock Vault product restock keys (stock_product:<id>) & Premium package restock keys (premium:<key>)
    if re.fullmatch(r"stock_product:\d{1,9}", canonical):
        return canonical
    if re.fullmatch(r"premium:[a-z0-9_:\-]{2,52}", canonical):
        return canonical

    return ""


@vip_public_bp.route("/api/public/maintenance-alert", methods=["POST"])
def api_subscribe_maintenance_alert():
    """Subscribe to Telegram/Zalo reopen notification when a service is in maintenance."""
    data = safe_json_dict(request)
    raw_service_key = safe_str(data.get("service_key") or data.get("service") or data.get("tab"), max_len=64)
    raw_chat_id = safe_str(data.get("telegram_chat_id") or data.get("chat_id"), max_len=64)
    raw_zalo = safe_str(data.get("zalo_phone") or data.get("zalo") or data.get("phone"), max_len=24)
    raw_tg_user = safe_str(data.get("telegram_username") or data.get("username"), max_len=64).lstrip("@")
    raw_email = safe_str(data.get("email"), max_len=254).strip().lower()
    raw_product_id = data.get("product_id")
    if not raw_service_key and raw_product_id:
        try:
            pid_int = int(raw_product_id)
            if pid_int > 0:
                raw_service_key = f"stock_product:{pid_int}"
        except (TypeError, ValueError):
            pass

    cfg = config_manager.load_config() or {}
    service_key = _validate_and_normalize_maintenance_service_key(raw_service_key, cfg)
    if not service_key:
        return jsonify({
            "ok": False,
            "error": "Mã dịch vụ (service_key) không hợp lệ.",
        }), 400

    clean_chat_id = re.sub(r"[^0-9-]", "", raw_chat_id).strip()
    zalo_digits = re.sub(r"\D", "", raw_zalo)
    if zalo_digits.startswith("84") and 10 <= len(zalo_digits) <= 12:
        zalo_digits = "0" + zalo_digits[2:]
    clean_zalo = zalo_digits if len(zalo_digits) >= 9 else ""
    clean_tg_user = re.sub(r"[^A-Za-z0-9_]", "", raw_tg_user)
    if raw_email:
        from services.revenue_automation import is_valid_email
        if not is_valid_email(raw_email):
            return jsonify({"ok": False, "error": "Địa chỉ Email không đúng định dạng."}), 400

    if raw_zalo and not clean_zalo and not clean_chat_id and not clean_tg_user and not raw_email:
        return jsonify({
            "ok": False,
            "error": "SĐT Zalo không hợp lệ (cần tối thiểu 9 chữ số).",
        }), 400

    if not clean_chat_id and not clean_zalo and not clean_tg_user and not raw_email:
        return jsonify({
            "ok": False,
            "error": "Vui lòng cung cấp Email, SĐT Zalo, Telegram Chat ID hoặc Telegram username để nhận thông báo.",
        }), 400

    db = models.SessionLocal()
    try:
        from services.growth_rewards import subscribe_maintenance_alert

        res = subscribe_maintenance_alert(
            db,
            service_key=service_key,
            telegram_chat_id=clean_chat_id,
            zalo_phone=clean_zalo,
            telegram_username=clean_tg_user,
            email=raw_email,
        )
        if not res.get("ok"):
            return jsonify({
                "ok": False,
                "error": str(res.get("error") or "Không thể đăng ký thông báo bảo trì lúc này."),
            }), 400

        bot_link = _build_bot_deeplink(f"maint_{service_key}", db=db)
        raw_alert = dict(res.get("alert") or {})
        masked_alert = {
            "id": raw_alert.get("id") or res.get("id"),
            "service_key": service_key,
            "target_channel": raw_alert.get("target_channel") or ("telegram" if (clean_chat_id or clean_tg_user) else "zalo"),
            "zalo_masked": _mask_buyer_phone(clean_zalo) if clean_zalo else "",
            "telegram_username": clean_tg_user or "",
            "status": str(res.get("status") or "PENDING"),
            "created_at": raw_alert.get("created_at"),
        }
        created = bool(res.get("created"))
        msg_text = (
            "Đã đăng ký nhận thông báo ngay khi dịch vụ mở lại!"
            if created
            else "Bạn đã đăng ký nhận thông báo cho dịch vụ này trước đó rồi."
        )
        resp = make_response(jsonify({
            "ok": True,
            "success": True,
            "id": res.get("id"),
            "service_key": service_key,
            "status": str(res.get("status") or "PENDING"),
            "created": created,
            "already_subscribed": bool(res.get("already_subscribed")),
            "msg": msg_text,
            "bot_link": bot_link,
            "alert": masked_alert,
        }), 201 if created else 200)
        set_no_store(resp)
        return resp
    except Exception as exc:
        db.rollback()
        logger.warning("api_subscribe_maintenance_alert failed: %s", type(exc).__name__)
        return jsonify({
            "ok": False,
            "error": "Không thể đăng ký thông báo bảo trì lúc này.",
        }), 500
    finally:
        db.close()


@vip_public_bp.route("/api/public/notifications", methods=["GET"])
def api_public_notifications():
    """In-App Notification Bell Dropdown feed: Admin announcement, Flash Sale, maintenance & masked order updates."""
    raw_orders = safe_str(request.args.get("orders"), max_len=600)
    order_ids: list[str] = []
    seen_oids: set[str] = set()
    if raw_orders:
        for tok in raw_orders.split(","):
            oid = re.sub(r"[^A-Za-z0-9_-]", "", tok.strip().lstrip("#")).upper()
            if 4 <= len(oid) <= 32 and oid not in seen_oids:
                seen_oids.add(oid)
                order_ids.append(oid)
            if len(order_ids) >= 20:
                break

    if order_ids:
        order_status_caller_identity()
    db = models.SessionLocal()
    try:
        items: list[dict] = []
        order_updates: list[dict] = []

        # 1. Admin announcement (DB-backed)
        ann = models.get_popup_announcement(db=db) or {}
        if ann.get("enabled") and (ann.get("title") or ann.get("content")):
            ann_title = _scrub_partner_brand(ann.get("title") or "Thông báo hệ thống", fallback="Thông báo hệ thống")
            ann_desc = _scrub_partner_brand(ann.get("content") or "", fallback="")
            items.append({
                "id": f"ann:{ann.get('updated_at') or 'current'}",
                "type": "announcement",
                "level": "info",
                "title": ann_title,
                "desc": ann_desc,
                "time": str(ann.get("updated_at") or ""),
                "url": "/",
            })

        # 2. Active Flash Sale campaign
        cfg = config_manager.load_config() or {}
        is_sale, sale_pct = is_sale_campaign_active(cfg)
        if is_sale and sale_pct > 0:
            pct_label = str(int(sale_pct)) if float(sale_pct).is_integer() else str(round(float(sale_pct), 1))
            items.append({
                "id": f"sale:{pct_label}",
                "type": "flash_sale",
                "level": "sale",
                "title": f"Flash Sale Đang Giảm {pct_label}% Dịch Vụ MXH",
                "desc": "Ưu đãi tự động áp dụng trực tiếp vào các gói Tăng Tương Tác MXH ngay hôm nay.",
                "time": "Đang diễn ra",
                "url": "/?tab=mxh",
                "discount_percent": float(sale_pct),
            })

        # 3. Services currently in maintenance from catalog_registry
        for svc in get_services_catalog(cfg=cfg, include_maintenance=True):
            if svc.get("is_maintenance") or svc.get("partial_maintenance"):
                reason = _scrub_partner_brand(
                    svc.get("maintenance_reason") or f"{svc['label']} đang tạm bảo trì.",
                    fallback=f"{svc['label']} đang tạm bảo trì.",
                )
                items.append({
                    "id": f"maint:{svc['key']}:{svc['status_state']}",
                    "type": "maintenance",
                    "level": "warning",
                    "service_key": svc["key"],
                    "status_state": svc["status_state"],
                    "title": f"{svc['label']} — {svc['status_label']}",
                    "desc": reason,
                    "time": "Cập nhật hệ thống",
                    "url": svc.get("tab_url") or "/status",
                    "can_subscribe_alert": True,
                })

        # 4. Safe masked order updates from ?orders=ORD1,ORD2
        if order_ids:
            matched_orders = (
                db.query(models.Order)
                .filter(models.Order.order_id.in_(order_ids))
                .all()
            )
            by_oid = {str(o.order_id or "").upper(): o for o in matched_orders}
            for oid in order_ids:
                o = by_oid.get(oid)
                if o is None or not order_status_caller_is_owner(o):
                    continue
                summary = _build_safe_order_summary(o, db=db)
                st = summary["status"]
                pkg = summary["package_name"]
                is_done = bool(summary.get("can_review"))
                if is_done:
                    o_title = f"Đơn #{oid} đã hoàn thành"
                    o_desc = f"{pkg} đã hoàn tất. Đánh giá ngay để nhận Voucher thưởng 3%–5%!"
                    o_url = summary["review_url"]
                    o_level = "success"
                elif st in ("PROCESSING", "PAID"):
                    prog_txt = (
                        f" ({summary['delivered']:,}/{summary['quantity']:,})".replace(",", ".")
                        if summary.get("quantity", 0) > 0
                        else ""
                    )
                    o_title = f"Đơn #{oid} — {summary['status_text']}"
                    o_desc = f"{pkg}{prog_txt}"
                    o_url = summary["track_url"]
                    o_level = "info"
                else:
                    o_title = f"Đơn #{oid} — {summary['status_text']}"
                    o_desc = pkg
                    o_url = summary["track_url"]
                    o_level = "warning" if st in ("EXPIRED", "CANCELLED", "DISPATCHING") else "info"

                notif_entry = {
                    "id": f"order:{oid}:{st}",
                    "type": "order",
                    "level": o_level,
                    "order_code": oid,
                    "order_id": oid,
                    "status": st,
                    "status_text": summary["status_text"],
                    "package_name": pkg,
                    "masked_zalo": summary["masked_zalo"],
                    "start_count": summary.get("start_count"),
                    "progress": summary.get("progress", 0),
                    "can_review": is_done,
                    "review_url": summary.get("review_url"),
                    "track_url": summary["track_url"],
                    "title": o_title,
                    "desc": o_desc,
                    "time": summary.get("completed_at") or summary.get("paid_at") or summary.get("created_at") or "",
                    "url": o_url,
                }
                items.append(notif_entry)
                order_updates.append(notif_entry)

        now_iso = models._dt_to_iso(now_gmt7()) if hasattr(models, "_dt_to_iso") else now_gmt7().isoformat()
        payload = _sanitize_public_obj({
            "ok": True,
            "success": True,
            "count": len(items),
            "unread_count": len(items),
            "items": items,
            "order_updates": order_updates,
            "sale_campaign": {
                "active": bool(is_sale and sale_pct > 0),
                "discount_percent": float(sale_pct if is_sale else 0.0),
            },
            "updated_at": now_iso,
        })
        resp = make_response(jsonify(payload), 200)
        if order_ids:
            set_no_store(resp)
        else:
            resp.headers["Cache-Control"] = "public, max-age=15, s-maxage=30, stale-while-revalidate=60"
            resp.headers.pop("Vary", None)
            resp.headers.pop("Set-Cookie", None)
            resp.headers.pop("Pragma", None)
            resp.headers.pop("Expires", None)
        return resp
    except Exception as exc:
        db.rollback()
        logger.warning("api_public_notifications failed: %s", type(exc).__name__)
        return jsonify({
            "ok": False,
            "error": "Không thể tải thông báo lúc này.",
            "items": [],
        }), 500
    finally:
        db.close()
