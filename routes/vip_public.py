# -*- coding: utf-8 -*-
"""
Cluster 2 Public VIP APIs:
  - Smart URL Privacy Sanitizer (`sanitize_privacy_url`, exported for backend order creation too)
  - Verified VietQR Buyer Reviews (`POST/GET /api/public/verified-reviews`)
  - Public Support Ticket Intake (`POST /api/public/support-tickets`, `GET /api/public/support-tickets/<ticket_code>`)
  - Reference USD Exchange Rate (`GET /api/public/exchange-rate`)
"""

from __future__ import annotations

import logging
import re
import secrets
import urllib.parse

from flask import Blueprint, jsonify, request
from sqlalchemy.exc import IntegrityError

import models
from config_manager import config_manager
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
    zalo_phone = re.sub(r"\D", "", safe_str(data.get("zalo_phone") or data.get("zalo"), max_len=20))
    order_code = safe_str(data.get("order_code") or data.get("order_id"), max_len=64).lstrip("#").upper()
    subject = safe_str(data.get("subject"), max_len=180)
    body = safe_str(data.get("body") or data.get("message"), max_len=1500)

    if len(body) < 4:
        return jsonify({"ok": False, "error": "Vui lòng nhập nội dung cần hỗ trợ (tối thiểu 4 ký tự)."}), 400
    if not zalo_phone and not order_code:
        return jsonify({"ok": False, "error": "Vui lòng nhập SĐT Zalo hoặc Mã đơn hàng để Admin tiện đối chiếu."}), 400

    db = models.SessionLocal()
    try:
        now_dt = now_gmt7()
        ticket_code = f"TK{secrets.token_hex(3).upper()}"
        ticket = models.SupportTicket(
            ticket_code=ticket_code,
            source="web",
            telegram_chat_id="",
            zalo_phone=zalo_phone,
            order_code=order_code,
            subject=subject or body[:100],
            status="OPEN",
            created_at=now_dt,
            updated_at=now_dt,
        )
        db.add(ticket)
        db.flush()

        msg = models.SupportMessage(
            ticket_id=ticket.id,
            sender="customer",
            body=body,
            created_at=now_dt,
        )
        db.add(msg)
        db.commit()
        db.refresh(ticket)
        db.refresh(msg)

        return jsonify({
            "ok": True,
            "success": True,
            "ticket": _serialize_public_ticket(ticket),
            "message": msg.to_dict(),
            "msg": f"Đã tạo phiếu hỗ trợ #{ticket_code}. Admin sẽ phản hồi sớm nhất!",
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
