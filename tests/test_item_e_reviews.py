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

    # 2. Missing magic_prefix_b64 MUST return 400 even when BLOB_READ_WRITE_TOKEN & S3 vars are unset
    monkeypatch.delenv("BLOB_READ_WRITE_TOKEN", raising=False)
    for k in ("REVIEW_S3_ENDPOINT", "REVIEW_S3_BUCKET", "REVIEW_S3_ACCESS_KEY_ID", "REVIEW_S3_SECRET_ACCESS_KEY"):
        monkeypatch.delenv(k, raising=False)
    r_missing_magic_unconfigured = client.post(
        "/api/reviews/upload-token",
        json={
            "order_id": oid_done,
            "phone": "0912345678",
            "filename": "proof.jpg",
            "content_type": "image/jpeg",
            "size_bytes": 12000,
        },
    )
    assert r_missing_magic_unconfigured.status_code == 400

    # 2b. Direct upload token with valid JPEG magic bytes but unset credentials -> 503 naming missing ENV
    jpg_bytes = _make_jpeg_with_exif()
    r_notok = client.post(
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


def test_s3_sigv4_presigned_put_provider_and_route_integration(monkeypatch):
    import hashlib
    import hmac
    from datetime import datetime, timezone
    from urllib.parse import parse_qs, quote, urlparse

    from services.review_media import S3PresignedUploadProvider, is_allowed_review_photo_url

    secret_val = "SENTINEL_S3_SECRET_KEY_NEVER_LEAK"
    provider = S3PresignedUploadProvider(
        endpoint="https://acct123.r2.cloudflarestorage.com",
        bucket="dth-reviews",
        region="auto",
        access_key_id="AKIA_TEST_KEY_123",
        secret_access_key=secret_val,
        public_base_url="https://media.dth206.vercel.app",
    )
    assert provider.is_configured is True

    fixed_dt = datetime(2026, 12, 22, 10, 0, 0, tzinfo=timezone.utc)
    grant = provider.create_direct_upload_grant(
        order_id="HL261222SIG4",
        filename="proof.webp",
        content_type="image/webp",
        size_bytes=4096,
        now_dt=fixed_dt,
    )
    assert grant["provider"] == "s3_sigv4"
    assert grant["method"] == "PUT"
    assert grant["headers"] == {"Content-Type": "image/webp"}
    assert secret_val not in str(grant)
    assert grant["public_url"].startswith("https://media.dth206.vercel.app/reviews/HL261222SIG4/")
    assert "?" not in grant["public_url"]

    parsed = urlparse(grant["upload_url"])
    assert parsed.scheme == "https"
    assert parsed.netloc == "acct123.r2.cloudflarestorage.com"
    assert parsed.path == f"/dth-reviews/{grant['pathname']}"
    qs = parse_qs(parsed.query)
    assert qs["X-Amz-Algorithm"] == ["AWS4-HMAC-SHA256"]
    assert qs["X-Amz-Credential"] == ["AKIA_TEST_KEY_123/20261222/auto/s3/aws4_request"]
    assert qs["X-Amz-Date"] == ["20261222T100000Z"]
    assert qs["X-Amz-Expires"] == ["300"]
    assert qs["X-Amz-SignedHeaders"] == ["content-type;host"]
    sig = qs["X-Amz-Signature"][0]
    assert re.fullmatch(r"[0-9a-f]{64}", sig)

    # Independently recompute canonical AWS SigV4 signature and confirm exact cryptographic match
    canonical_qs = "&".join(
        f"{quote(k, safe='-_.~')}={quote(v, safe='-_.~')}"
        for k, v in sorted(
            [
                ("X-Amz-Algorithm", "AWS4-HMAC-SHA256"),
                ("X-Amz-Credential", "AKIA_TEST_KEY_123/20261222/auto/s3/aws4_request"),
                ("X-Amz-Date", "20261222T100000Z"),
                ("X-Amz-Expires", "300"),
                ("X-Amz-SignedHeaders", "content-type;host"),
            ]
        )
    )
    canonical_req = "\n".join(
        [
            "PUT",
            parsed.path,
            canonical_qs,
            "content-type:image/webp\nhost:acct123.r2.cloudflarestorage.com\n",
            "content-type;host",
            "UNSIGNED-PAYLOAD",
        ]
    )
    sts = "\n".join(
        [
            "AWS4-HMAC-SHA256",
            "20261222T100000Z",
            "20261222/auto/s3/aws4_request",
            hashlib.sha256(canonical_req.encode("utf-8")).hexdigest(),
        ]
    )
    kd = hmac.new(f"AWS4{secret_val}".encode("utf-8"), b"20261222", hashlib.sha256).digest()
    kr = hmac.new(kd, b"auto", hashlib.sha256).digest()
    ks = hmac.new(kr, b"s3", hashlib.sha256).digest()
    kk = hmac.new(ks, b"aws4_request", hashlib.sha256).digest()
    expected_sig = hmac.new(kk, sts.encode("utf-8"), hashlib.sha256).hexdigest()
    assert sig == expected_sig

    # Route /api/reviews/upload-token selects S3PresignedUploadProvider when REVIEW_S3_* is configured
    reset_review_rate_limits()
    oid_s3 = f"ES3V4{secrets.token_hex(3).upper()}"
    _seed_order(oid_s3, "0988776655", "COMPLETED")
    try:
        monkeypatch.setenv("REVIEW_S3_ENDPOINT", "https://acct123.r2.cloudflarestorage.com")
        monkeypatch.setenv("REVIEW_S3_BUCKET", "dth-reviews")
        monkeypatch.setenv("REVIEW_S3_REGION", "auto")
        monkeypatch.setenv("REVIEW_S3_ACCESS_KEY_ID", "AKIA_TEST_KEY_123")
        monkeypatch.setenv("REVIEW_S3_SECRET_ACCESS_KEY", secret_val)
        monkeypatch.setenv("REVIEW_S3_PUBLIC_BASE_URL", "https://media.dth206.vercel.app")
        monkeypatch.delenv("BLOB_READ_WRITE_TOKEN", raising=False)

        assert is_allowed_review_photo_url(grant["public_url"]) is True
        jpg_bytes = _make_jpeg_with_exif()
        client = app_mod.app.test_client()
        r = client.post(
            "/api/reviews/upload-token",
            json={
                "order_id": oid_s3,
                "phone": "0988776655",
                "filename": "proof.jpg",
                "content_type": "image/jpeg",
                "size_bytes": len(jpg_bytes),
                "magic_prefix_b64": base64.b64encode(jpg_bytes[:16]).decode("ascii"),
            },
        )
        assert r.status_code == 200
        body = r.get_json()
        assert body["ok"] is True
        assert body["grant"]["provider"] == "s3_sigv4"
        assert "X-Amz-Signature=" in body["grant"]["upload_url"]
        assert secret_val not in r.get_data(as_text=True)

        # Verify reviews.html routes full-phone, >500-char, photo, and logged-in reviews to /api/reviews/v2
        rev_html = (PROJECT_ROOT / "templates" / "reviews.html").read_text(encoding="utf-8")
        assert "isFullPhone" in rev_html and "isLongComment" in rev_html
        assert "checkLoggedInForReview" in rev_html
        assert 'role="img" aria-label="Số sao trung bình"' in rev_html

        # Verify S3 SigV4 handles naive UTC datetime without local TZ shift and strips default :443 port
        prov_443 = S3PresignedUploadProvider(
            endpoint="https://acct123.r2.cloudflarestorage.com:443",
            bucket="dth-reviews",
            region="auto",
            access_key_id="AKIA_TEST_KEY_123",
            secret_access_key=secret_val,
        )
        g_naive = prov_443.create_direct_upload_grant(
            order_id="HL261222NAIVE",
            filename="p.jpg",
            content_type="image/jpeg",
            size_bytes=1024,
            now_dt=datetime(2026, 12, 22, 10, 0, 0),
        )
        assert ":443" not in g_naive["upload_url"]
        assert "X-Amz-Date=20261222T100000Z" in g_naive["upload_url"]

        # Verify arbitrary attacker S3 buckets are rejected by is_allowed_review_photo_url
        assert is_allowed_review_photo_url("https://evil-attacker.s3.us-east-1.amazonaws.com/x.jpg") is False
        assert is_allowed_review_photo_url("https://dth-reviews.s3.ap-southeast-1.amazonaws.com/reviews/a.jpg") is True
    finally:
        db_clean = models.SessionLocal()
        try:
            db_clean.query(models.Order).filter(models.Order.order_id == oid_s3).delete(synchronize_session=False)
            db_clean.commit()
        finally:
            db_clean.close()
