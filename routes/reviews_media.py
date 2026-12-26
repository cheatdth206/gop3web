"""Verified Photo Reviews API + Direct Upload Token + Admin Moderation (Item E)."""

from __future__ import annotations

import base64
import hmac
import json
import secrets
import threading
import time
from typing import Optional

from flask import Blueprint, jsonify, render_template, request
from sqlalchemy import desc
from sqlalchemy.exc import IntegrityError

import models
from routes.admin import admin_required
from services.auth_session import get_current_user, normalize_vn_phone
from services.order_lookup_service import canonical_status_key, verify_lookup_session_cookie
from services.review_media import (
    MAX_COMMENT_LENGTH,
    MAX_PHOTO_BYTES,
    MAX_PHOTOS_PER_REVIEW,
    ReviewMediaError,
    detect_image_magic,
    get_review_upload_provider,
    is_allowed_review_photo_url,
    validate_and_strip_exif,
)
from validation import safe_json_dict

reviews_media_bp = Blueprint("reviews_media_bp", __name__)

_RL_LOCK = threading.Lock()
_RL_BUCKETS: dict[str, list[float]] = {}


def reset_review_rate_limits() -> None:
    with _RL_LOCK:
        _RL_BUCKETS.clear()


def _check_rate_limit(scope: str, limit: int = 10, window_sec: float = 60.0) -> bool:
    ip = (request.headers.get("X-Forwarded-For") or request.remote_addr or "127.0.0.1").split(",")[0].strip()
    key = f"{scope}:{ip}"
    now = time.monotonic()
    cutoff = now - window_sec
    with _RL_LOCK:
        if len(_RL_BUCKETS) > 2048:
            for k in [bk for bk, ts in _RL_BUCKETS.items() if not ts or ts[-1] <= cutoff]:
                _RL_BUCKETS.pop(k, None)
        hist = [t for t in _RL_BUCKETS.get(key, []) if t > cutoff]
        if len(hist) >= limit:
            _RL_BUCKETS[key] = hist
            return False
        hist.append(now)
        _RL_BUCKETS[key] = hist
        return True


def _verify_review_eligibility(
    db,
    *,
    order_id: str,
    phone: str,
    current_user: Optional[dict],
) -> tuple[Optional[models.Order], Optional[str]]:
    """E4 strict server-side gate: completed order + owner session OR verified D1 lookup match."""
    clean_oid = str(order_id or "").strip().lstrip("#").upper()
    if not clean_oid:
        return None, "Vui lòng nhập mã đơn hàng cần đánh giá."

    order = db.query(models.Order).filter(models.Order.order_id == clean_oid).first()
    order_uid = str(getattr(order, "user_id", "") or "").strip()
    if order is None:
        is_owner = False
    elif order_uid:
        # Path 1: Authenticated owner
        is_owner = bool(current_user) and str(current_user.get("id") or "") == order_uid
    else:
        # Path 2: Verified D1 lookup session cookie for this exact order
        cookie_oid, _ = verify_lookup_session_cookie(request, expected_order_id=clean_oid)
        is_owner = cookie_oid == clean_oid
        # Path 3: Inline D1 order_code + full normalized phone match
        provided_phone = normalize_vn_phone(phone)
        stored_phone = normalize_vn_phone(getattr(order, "zalo", "") or "")
        if not is_owner and provided_phone and stored_phone and len(provided_phone) >= 9:
            is_owner = hmac.compare_digest(provided_phone.encode("utf-8"), stored_phone.encode("utf-8"))

    # One answer for "no such order" and "not your order": it must not confirm that a code exists.
    if not is_owner:
        return None, (
            "Vui lòng đăng nhập tài khoản đã đặt đơn, hoặc nhập đúng mã đơn và số điện thoại đặt hàng "
            "trước khi đánh giá."
        )

    # Server MUST check completed status (never trust client)
    if canonical_status_key(order.status) != "completed":
        return None, "Chỉ đơn hàng ở trạng thái hoàn tất mới được gửi đánh giá."
    return order, None


@reviews_media_bp.route("/api/reviews/v2", methods=["GET"])
def api_reviews_v2_list():
    db = models.SessionLocal()
    try:
        rows = (
            db.query(models.OrderPhotoReview)
            .filter(models.OrderPhotoReview.moderation_status == "approved")
            .order_by(desc(models.OrderPhotoReview.created_at))
            .limit(40)
            .all()
        )
        return jsonify({"ok": True, "reviews": [r.to_public_dict() for r in rows]}), 200
    finally:
        db.close()


@reviews_media_bp.route("/api/reviews/upload-token", methods=["POST"])
def api_reviews_upload_token():
    """E3: Issue direct signed upload grant (Vercel Blob/S3) — never streams files through Flask."""
    if not _check_rate_limit("rev_upload_token", 10):
        return jsonify({"ok": False, "error": "Bạn gửi yêu cầu quá nhanh, vui lòng thử lại sau 1 phút."}), 429

    data = safe_json_dict(request)
    order_id = str(data.get("order_id") or "").strip().upper()
    phone = str(data.get("phone") or "").strip()
    filename = str(data.get("filename") or "photo.jpg").strip()
    content_type = str(data.get("content_type") or "").strip().lower()
    try:
        raw_size = data.get("size_bytes")
        size_bytes = 0 if isinstance(raw_size, bool) or raw_size is None else int(raw_size)
    except (TypeError, ValueError):
        size_bytes = 0

    # Server-side magic-byte validation is ALWAYS mandatory before provider credential checks (Item E4)
    magic_b64 = str(data.get("magic_prefix_b64") or "").strip()
    if not magic_b64:
        return jsonify({"ok": False, "error": "Thiếu dữ liệu kiểm định magic bytes cho ảnh tải lên."}), 400
    try:
        prefix = base64.b64decode(magic_b64, validate=True)
    except Exception:
        return jsonify({"ok": False, "error": "Dữ liệu kiểm tra định dạng ảnh không hợp lệ."}), 400

    detected = detect_image_magic(prefix)
    if not detected:
        return jsonify({"ok": False, "error": "Định dạng ảnh không hợp lệ (magic bytes không khớp JPG/PNG/WebP)."}), 400
    content_type = detected

    provider = get_review_upload_provider()

    db = models.SessionLocal()
    try:
        order, err = _verify_review_eligibility(
            db, order_id=order_id, phone=phone, current_user=get_current_user()
        )
        if err or order is None:
            return jsonify({"ok": False, "error": err or "Không đủ điều kiện gửi ảnh đánh giá."}), 403
    finally:
        db.close()

    try:
        grant = provider.create_direct_upload_grant(
            order_id=order_id,
            filename=filename,
            content_type=content_type,
            size_bytes=size_bytes,
        )
    except ReviewMediaError as exc:
        return jsonify({"ok": False, "error": exc.message, "code": exc.code}), exc.status_code

    return jsonify({"ok": True, "grant": grant}), 200


@reviews_media_bp.route("/api/reviews/v2", methods=["POST"])
def api_reviews_v2_create():
    """E1 + E4: Create verified star rating (1..5), optional <=1000 char comment, up to 5 photos."""
    if not _check_rate_limit("rev_create", 10):
        return jsonify({"ok": False, "error": "Bạn gửi đánh giá quá nhanh, vui lòng thử lại sau 1 phút."}), 429

    # Reject raw multipart binary uploads through serverless route (enforce direct upload per E3)
    if request.files:
        return (
            jsonify(
                {
                    "ok": False,
                    "error": "Không tải tệp trực tiếp qua route API. Vui lòng dùng URL upload trực tiếp.",
                }
            ),
            400,
        )

    data = safe_json_dict(request)
    order_id = str(data.get("order_id") or "").strip().lstrip("#").upper()
    phone = str(data.get("phone") or "").strip()

    raw_rating = data.get("rating")
    if isinstance(raw_rating, bool) or raw_rating is None:
        return jsonify({"ok": False, "error": "Vui lòng chọn số sao đánh giá từ 1 đến 5."}), 400
    try:
        rating = int(raw_rating)
    except (TypeError, ValueError):
        return jsonify({"ok": False, "error": "Vui lòng chọn số sao đánh giá từ 1 đến 5."}), 400
    if rating < 1 or rating > 5:
        return jsonify({"ok": False, "error": "Số sao đánh giá phải nằm trong khoảng từ 1 đến 5."}), 400

    comment = str(data.get("comment") or "").strip()
    if len(comment) > MAX_COMMENT_LENGTH:
        return jsonify({"ok": False, "error": f"Nội dung đánh giá tối đa {MAX_COMMENT_LENGTH} ký tự."}), 400

    if comment:
        from services.moderation import enforce_moderation_if_enabled

        mod_ok, mod_err, mod_meta = enforce_moderation_if_enabled(
            comment,
            context="review_v2_submit",
            actor_key=str(request.remote_addr or ""),
        )
        if not mod_ok:
            return jsonify({"ok": False, "error": mod_err, "reasons": mod_meta.get("reasons", [])}), 400

    raw_photos = data.get("photos")
    if raw_photos is None:
        raw_photos = []
    if not isinstance(raw_photos, list):
        return jsonify({"ok": False, "error": "Danh sách ảnh không hợp lệ."}), 400
    if len(raw_photos) > MAX_PHOTOS_PER_REVIEW:
        return jsonify({"ok": False, "error": f"Tối đa {MAX_PHOTOS_PER_REVIEW} ảnh cho mỗi đánh giá."}), 400

    clean_photos = []
    for item in raw_photos:
        if not isinstance(item, dict):
            return jsonify({"ok": False, "error": "Thông tin ảnh không hợp lệ."}), 400
        url = str(item.get("url") or "").strip()
        raw_sz = item.get("size_bytes")
        if isinstance(raw_sz, bool):
            return jsonify({"ok": False, "error": "Kích thước ảnh không hợp lệ."}), 400
        try:
            size_bytes = int(raw_sz if raw_sz is not None else 0)
        except (TypeError, ValueError):
            return jsonify({"ok": False, "error": "Kích thước ảnh không hợp lệ."}), 400
        if size_bytes <= 0 or size_bytes > MAX_PHOTO_BYTES:
            return jsonify({"ok": False, "error": "Mỗi ảnh phải có kích thước hợp lệ và không vượt quá 5MB."}), 400
        if not is_allowed_review_photo_url(url):
            return jsonify({"ok": False, "error": "URL ảnh tải lên không thuộc kho lưu trữ hợp lệ."}), 400

        # If caller provides sample/probe bytes for validation check (e.g. direct verification), run magic+EXIF validator
        sample_b64 = item.get("verify_bytes_b64")
        meta = {"url": url, "size_bytes": size_bytes}
        if isinstance(sample_b64, str) and sample_b64.strip():
            try:
                raw_bytes = base64.b64decode(sample_b64, validate=True)
            except Exception:
                return jsonify({"ok": False, "error": "Dữ liệu ảnh kiểm định không hợp lệ."}), 400
            try:
                _, info = validate_and_strip_exif(raw_bytes)
                meta.update(info)
            except ReviewMediaError as exc:
                return jsonify({"ok": False, "error": exc.message, "code": exc.code}), exc.status_code
        clean_photos.append(meta)

    current_user = get_current_user()
    db = models.SessionLocal()
    try:
        order, err = _verify_review_eligibility(db, order_id=order_id, phone=phone, current_user=current_user)
        if err or order is None:
            return jsonify({"ok": False, "error": err or "Không đủ điều kiện gửi đánh giá."}), 403

        # 1 review per order check
        existing = db.query(models.OrderPhotoReview).filter(models.OrderPhotoReview.order_id == order.order_id).first()
        if existing is not None:
            return jsonify({"ok": False, "error": "Đơn hàng này đã được đánh giá trước đó (mỗi đơn chỉ đánh giá 1 lần)."}), 409

        reviewer_label = "Khách hàng DTHub"
        if current_user and current_user.get("display_name"):
            reviewer_label = str(current_user["display_name"])[:80]
        elif order.zalo and len(str(order.zalo)) >= 4:
            reviewer_label = f"Khách ***{str(order.zalo)[-4:]}"

        review = models.OrderPhotoReview(
            id=f"rev_{secrets.token_hex(10)}",
            order_id=order.order_id,
            user_id=str(current_user["id"]) if current_user else None,
            reviewer_label=reviewer_label,
            service_type=str(order.service_type or ""),
            rating=rating,
            comment=comment,
            photos_json=json.dumps(clean_photos),
            moderation_status="approved",
        )
        db.add(review)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            return jsonify({"ok": False, "error": "Đơn hàng này đã được đánh giá trước đó."}), 409

        reward = None
        if clean_photos:
            try:
                from services.growth_rewards import issue_review_reward_voucher
                reward = issue_review_reward_voucher(db, order, 3) # same reward regardless of score
            except Exception:
                db.rollback()
        return jsonify({"ok": True, "review": review.to_public_dict(), "reward_voucher": reward}), 201
    finally:
        db.close()


@reviews_media_bp.route("/admin/reviews", methods=["GET"])
@admin_required
def admin_reviews_v2_page():
    """E5: Admin moderation page with approve/hide buttons for photo reviews."""
    return render_template("admin/reviews.html", active_page="reviews")


@reviews_media_bp.route("/api/admin/reviews/v2", methods=["GET"])
@admin_required
def api_admin_reviews_v2_list():
    """E5: Admin list all photo reviews for moderation."""
    db = models.SessionLocal()
    try:
        rows = (
            db.query(models.OrderPhotoReview)
            .order_by(desc(models.OrderPhotoReview.created_at))
            .limit(100)
            .all()
        )
        return jsonify({"ok": True, "reviews": [r.to_public_dict() for r in rows]}), 200
    finally:
        db.close()


@reviews_media_bp.route("/api/admin/reviews/v2/<review_id>/moderate", methods=["POST"])
@admin_required
def api_admin_reviews_v2_moderate(review_id: str):
    """E5: Admin approve or hide a customer photo review."""
    data = safe_json_dict(request)
    action = str(data.get("action") or "").strip().lower()
    if action not in ("approve", "hide"):
        return jsonify({"ok": False, "error": "Hành động duyệt chỉ chấp nhận 'approve' hoặc 'hide'."}), 400

    db = models.SessionLocal()
    try:
        row = db.get(models.OrderPhotoReview, str(review_id or "").strip())
        if row is None:
            return jsonify({"ok": False, "error": "Không tìm thấy đánh giá."}), 404
        row.moderation_status = "approved" if action == "approve" else "hidden"
        db.commit()
        return jsonify({"ok": True, "review": row.to_public_dict()}), 200
    finally:
        db.close()
