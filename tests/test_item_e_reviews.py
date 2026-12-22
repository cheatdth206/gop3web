"""Comprehensive tests for Item E (Verified Photo Reviews, Magic Bytes, EXIF strip, Direct Upload, Moderation)."""

from __future__ import annotations

import base64
import io
import re
import secrets
from pathlib import Path

from PIL import Image

import app as app_mod
import models
from routes.reviews_media import reset_review_rate_limits
from services.order_lookup_service import reset_lookup_rate_limits
from services.review_media import MAX_PHOTO_BYTES, ReviewMediaError, validate_and_strip_exif

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def _make_jpeg_with_exif() -> bytes:
    img = Image.new("RGB", (64, 64), color=(185, 59, 47))
    exif = Image.Exif()
    exif[0x010F] = "SecretPhoneMake"
    exif[0x0110] = "SecretModelGPS"
    buf = io.BytesIO()
    img.save(buf, format="JPEG", exif=exif)
    return buf.getvalue()


def _seed_order(order_id: str, phone: str, status: str):
    db = models.SessionLocal()
    try:
        old = db.get(models.Order, order_id)
        if old:
            db.delete(old)
            db.commit()
        db.add(
            models.Order(
                order_id=order_id,
                service_type="hotlike",
                package_name="Gói 2.000 Hot",
                amount=35000,
                status=status,
                zalo=phone,
                token=f"tok_{secrets.token_hex(10)}",
            )
        )
        db.commit()
    finally:
        db.close()


def test_review_photos_css_has_zero_hex():
    css = (PROJECT_ROOT / "static" / "css" / "review_photos.css").read_text(encoding="utf-8")
    clean = re.sub(r"/\*[\s\S]*?\*/", "", css)
    assert re.findall(r"#[0-9a-fA-F]{3,8}\b", clean) == []


def test_magic_bytes_rejection_size_limit_and_exif_stripping():
    # 1. Invalid magic bytes (pretending to be image) -> rejected
    try:
        validate_and_strip_exif(b"<html><script>alert(1)</script></html>")
        assert False, "Expected ReviewMediaError for invalid magic bytes"
    except ReviewMediaError as exc:
        assert exc.code == "invalid_magic_bytes"

    # 2. > 5MB file -> rejected
    try:
        validate_and_strip_exif(b"\xff\xd8\xff" + b"\x00" * MAX_PHOTO_BYTES)
        assert False, "Expected ReviewMediaError for >5MB file"
    except ReviewMediaError as exc:
        assert exc.code == "file_too_large"

    # 3. Valid JPEG with EXIF -> EXIF completely stripped
    raw_with_exif = _make_jpeg_with_exif()
    assert b"SecretPhoneMake" in raw_with_exif
    clean_bytes, info = validate_and_strip_exif(raw_with_exif)
    assert info["mime"] == "image/jpeg"
    assert info["exif_stripped"] is True
    assert b"SecretPhoneMake" not in clean_bytes
    reopened = Image.open(io.BytesIO(clean_bytes))
    assert len(reopened.getexif()) == 0


def test_review_lifecycle_gates_duplicate_block_and_moderation(monkeypatch):
    reset_review_rate_limits()
    reset_lookup_rate_limits()

    oid_pending = f"EPEND{secrets.token_hex(3).upper()}"
    oid_done = f"EDONE{secrets.token_hex(3).upper()}"
    _seed_order(oid_pending, "0912345678", "PROCESSING")
    _seed_order(oid_done, "0912345678", "COMPLETED")

    client = app_mod.app.test_client()

    # 1. Non-completed order MUST be rejected (403)
    r_pend = client.post(
        "/api/reviews/v2",
        json={"order_id": oid_pending, "phone": "0912345678", "rating": 5, "comment": "Chưa xong"},
    )
    assert r_pend.status_code == 403

    # 2. Direct upload token without BLOB_READ_WRITE_TOKEN -> 503 naming missing ENV
    monkeypatch.delenv("BLOB_READ_WRITE_TOKEN", raising=False)
    r_notok = client.post(
        "/api/reviews/upload-token",
        json={
            "order_id": oid_done,
            "phone": "0912345678",
            "filename": "proof.jpg",
            "content_type": "image/jpeg",
            "size_bytes": 12000,
        },
    )
    assert r_notok.status_code == 503
    assert "BLOB_READ_WRITE_TOKEN" in r_notok.get_json()["error"]

    # 3. Direct upload token with invalid magic prefix -> 400
    monkeypatch.setenv("BLOB_READ_WRITE_TOKEN", "vercel_blob_rw_test_token")
    r_bad_magic = client.post(
        "/api/reviews/upload-token",
        json={
            "order_id": oid_done,
            "phone": "0912345678",
            "filename": "fake.jpg",
            "content_type": "image/jpeg",
            "size_bytes": 1024,
            "magic_prefix_b64": base64.b64encode(b"NOT_AN_IMAGE_123").decode("ascii"),
        },
    )
    assert r_bad_magic.status_code == 400

    # 4. Direct upload token with valid JPEG magic prefix -> 200 signed grant
    jpg_bytes = _make_jpeg_with_exif()
    r_grant = client.post(
        "/api/reviews/upload-token",
        json={
            "order_id": oid_done,
            "phone": "0912345678",
            "filename": "proof.jpg",
            "content_type": "image/jpeg",
            "size_bytes": len(jpg_bytes),
            "magic_prefix_b64": base64.b64encode(jpg_bytes[:16]).decode("ascii"),
        },
    )
    assert r_grant.status_code == 200
    assert r_grant.get_json()["grant"]["upload_url"].startswith("https://blob.vercel-storage.com/")

    # 5. Submitting review with photo > 5MB -> 400
    r_big = client.post(
        "/api/reviews/v2",
        json={
            "order_id": oid_done,
            "phone": "0912345678",
            "rating": 5,
            "photos": [{"url": "https://abc.public.blob.vercel-storage.com/p.jpg", "size_bytes": MAX_PHOTO_BYTES + 1}],
        },
    )
    assert r_big.status_code == 400

    # 6. Verify via D1 lookup session cookie first, then submit valid review with photo -> 201
    r_d1 = client.post("/api/tra-cuu", json={"order_code": oid_done, "phone": "0912345678"})
    assert r_d1.status_code == 200

    r_ok = client.post(
        "/api/reviews/v2",
        json={
            "order_id": oid_done,
            "rating": 5,
            "comment": "Xử lý rất nhanh, ảnh chụp rõ ràng!",
            "photos": [
                {
                    "url": "https://demo.public.blob.vercel-storage.com/reviews/demo.jpg",
                    "size_bytes": len(jpg_bytes),
                    "verify_bytes_b64": base64.b64encode(jpg_bytes).decode("ascii"),
                }
            ],
        },
    )
    assert r_ok.status_code == 201
    rev_id = r_ok.get_json()["review"]["id"]

    # 7. Submitting a 2nd review for SAME order -> 409 blocked
    r_dup = client.post(
        "/api/reviews/v2",
        json={"order_id": oid_done, "rating": 4, "comment": "Thử gửi lần 2"},
    )
    assert r_dup.status_code == 409

    # 8. Admin moderation: hide -> disappears from public list; approve -> reappears
    with client.session_transaction() as sess:
        sess["admin_logged_in"] = True
        sess["admin_expires_at"] = 9999999999
    r_hide = client.post(f"/api/admin/reviews/v2/{rev_id}/moderate", json={"action": "hide"})
    assert r_hide.status_code == 200
    pub_after_hide = [x["id"] for x in client.get("/api/reviews/v2").get_json()["reviews"]]
    assert rev_id not in pub_after_hide

    r_show = client.post(f"/api/admin/reviews/v2/{rev_id}/moderate", json={"action": "approve"})
    assert r_show.status_code == 200
    pub_after_show = [x["id"] for x in client.get("/api/reviews/v2").get_json()["reviews"]]
    assert rev_id in pub_after_show

    # Teardown synthetic test rows so local SQLite DB stays spotless
    db_clean = models.SessionLocal()
    try:
        db_clean.query(models.OrderPhotoReview).filter(models.OrderPhotoReview.id == rev_id).delete(synchronize_session=False)
        db_clean.query(models.Order).filter(models.Order.order_id.in_([oid_pending, oid_done])).delete(synchronize_session=False)
        db_clean.commit()
    finally:
        db_clean.close()


def test_reviews_v2_hardened_validation_and_admin_moderation_ui(monkeypatch):
    reset_review_rate_limits()
    oid_done = f"EHARD{secrets.token_hex(3).upper()}"
    _seed_order(oid_done, "0900112233", "COMPLETED")
    try:
        client = app_mod.app.test_client()

        # Non-integer size_bytes must return 400 (never 500)
        r_str_sz = client.post(
            "/api/reviews/v2",
            json={
                "order_id": oid_done,
                "phone": "0900112233",
                "rating": 5,
                "photos": [{"url": "https://a.public.blob.vercel-storage.com/x.jpg", "size_bytes": "not_an_int"}],
            },
        )
        assert r_str_sz.status_code == 400

        # Negative size_bytes must return 400
        r_neg_sz = client.post(
            "/api/reviews/v2",
            json={
                "order_id": oid_done,
                "phone": "0900112233",
                "rating": 5,
                "photos": [{"url": "https://a.public.blob.vercel-storage.com/x.jpg", "size_bytes": -10}],
            },
        )
        assert r_neg_sz.status_code == 400

        # Boolean rating must return 400
        r_bool_rating = client.post(
            "/api/reviews/v2",
            json={"order_id": oid_done, "phone": "0900112233", "rating": True},
        )
        assert r_bool_rating.status_code == 400

        # Missing magic_prefix_b64 when BLOB_READ_WRITE_TOKEN is configured must return 400
        monkeypatch.setenv("BLOB_READ_WRITE_TOKEN", "vercel_blob_rw_test_token")
        r_nomagic = client.post(
            "/api/reviews/upload-token",
            json={
                "order_id": oid_done,
                "phone": "0900112233",
                "filename": "shell.php",
                "content_type": "image/jpeg",
                "size_bytes": 500,
            },
        )
        assert r_nomagic.status_code == 400

        # E5 Admin moderation UI page renders approve/hide moderation controls
        with client.session_transaction() as sess:
            sess["admin_logged_in"] = True
            sess["admin_expires_at"] = 9999999999
        r_admin = client.get("/admin/reviews")
        assert r_admin.status_code == 200
        admin_html = r_admin.get_data(as_text=True)
        assert "/api/admin/reviews/v2" in admin_html
        assert "Duyệt hiển thị" in admin_html
        assert "Ẩn đánh giá" in admin_html
    finally:
        db_clean = models.SessionLocal()
        try:
            db_clean.query(models.Order).filter(models.Order.order_id == oid_done).delete(synchronize_session=False)
            db_clean.commit()
        finally:
            db_clean.close()
