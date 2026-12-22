"""Review photo validation, magic-byte sniffing, EXIF stripping & direct upload signing (Item E)."""

from __future__ import annotations

import hashlib
import hmac
import io
import os
import re
import secrets
import time
from typing import Any, Optional
from urllib.parse import urlparse

from PIL import Image, ImageOps

MAX_PHOTO_BYTES = 5 * 1024 * 1024  # 5 MB
MAX_PHOTOS_PER_REVIEW = 5
MAX_COMMENT_LENGTH = 1000
MAX_IMAGE_EDGE = 1600
ALLOWED_MIMES = {"image/jpeg", "image/png", "image/webp"}
UPLOAD_TOKEN_TTL_SECONDS = 300


class ReviewMediaError(Exception):
    def __init__(self, code: str, message: str, *, status_code: int = 400) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


def detect_image_magic(raw: bytes) -> Optional[str]:
    """Identify image format strictly by magic bytes (never trusts client MIME or extension)."""
    if not raw or len(raw) < 12:
        return None
    if raw[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if raw[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        return "image/webp"
    return None


def validate_and_strip_exif(raw: bytes) -> tuple[bytes, dict[str, Any]]:
    """Validate size <= 5MB, verify magic bytes, decode with Pillow, and strip ALL EXIF metadata."""
    if not raw:
        raise ReviewMediaError("empty_file", "Tệp ảnh rỗng, vui lòng chọn ảnh khác.", status_code=400)
    if len(raw) > MAX_PHOTO_BYTES:
        raise ReviewMediaError("file_too_large", "Ảnh vượt quá giới hạn tối đa 5MB.", status_code=400)

    detected_mime = detect_image_magic(raw)
    if detected_mime not in ALLOWED_MIMES:
        raise ReviewMediaError(
            "invalid_magic_bytes",
            "Định dạng ảnh không hợp lệ. Chỉ chấp nhận JPG, PNG hoặc WebP thật.",
            status_code=400,
        )

    try:
        probe = Image.open(io.BytesIO(raw))
        probe.verify()
    except Exception:
        raise ReviewMediaError("corrupt_image", "Tệp ảnh bị lỗi hoặc không thể giải mã.", status_code=400)

    try:
        img = Image.open(io.BytesIO(raw))
        img = ImageOps.exif_transpose(img)
        if max(img.size) > MAX_IMAGE_EDGE:
            img.thumbnail((MAX_IMAGE_EDGE, MAX_IMAGE_EDGE), Image.Resampling.LANCZOS)

        # Re-create pixel canvas without copying EXIF / ICC / XMP metadata chunks
        clean_mode = "RGBA" if (detected_mime == "image/png" and "A" in img.getbands()) else "RGB"
        converted = img.convert(clean_mode)
        clean_img = Image.frombytes(clean_mode, converted.size, converted.tobytes())

        buf = io.BytesIO()
        if detected_mime == "image/png":
            clean_img.save(buf, format="PNG", optimize=True)
        elif detected_mime == "image/webp":
            clean_img.save(buf, format="WEBP", quality=82, method=4)
        else:
            clean_img.save(buf, format="JPEG", quality=82, optimize=True)
        clean_bytes = buf.getvalue()
        width, height = clean_img.size
    except ReviewMediaError:
        raise
    except Exception:
        raise ReviewMediaError("reencode_failed", "Không thể xử lý ảnh tải lên.", status_code=400)

    if len(clean_bytes) > MAX_PHOTO_BYTES:
        raise ReviewMediaError("file_too_large", "Ảnh sau nén vẫn vượt quá 5MB.", status_code=400)

    return clean_bytes, {
        "mime": detected_mime,
        "width": int(width),
        "height": int(height),
        "size_bytes": len(clean_bytes),
        "exif_stripped": True,
    }


def is_allowed_review_photo_url(url: str) -> bool:
    """Allow only HTTPS URLs hosted on Vercel Blob or configured S3/media bucket."""
    raw = str(url or "").strip()
    if not raw or len(raw) > 512:
        return False
    parsed = urlparse(raw)
    if parsed.scheme != "https" or not parsed.netloc:
        return False
    host = parsed.netloc.lower().split(":", 1)[0]
    allowed_suffixes = (
        ".public.blob.vercel-storage.com",
        ".blob.vercel-storage.com",
        ".s3.amazonaws.com",
        ".r2.cloudflarestorage.com",
    )
    if any(host.endswith(sfx) for sfx in allowed_suffixes):
        return True
    extra = str(os.environ.get("REVIEW_MEDIA_ALLOWED_HOSTS") or "").strip()
    if extra:
        for h in extra.split(","):
            h_clean = h.strip().lower()
            if h_clean and (host == h_clean or host.endswith("." + h_clean)):
                return True
    return False


class DirectBlobUploadProvider:
    """Issues short-lived direct upload instructions for Vercel Blob / S3 (no file body through serverless)."""

    def __init__(self, *, token: Optional[str] = None) -> None:
        self._token = (token if token is not None else os.environ.get("BLOB_READ_WRITE_TOKEN", "")).strip()

    @property
    def is_configured(self) -> bool:
        return bool(self._token)

    def create_direct_upload_grant(
        self,
        *,
        order_id: str,
        filename: str,
        content_type: str,
        size_bytes: int,
    ) -> dict[str, Any]:
        if size_bytes <= 0 or size_bytes > MAX_PHOTO_BYTES:
            raise ReviewMediaError("file_too_large", "Kích thước ảnh phải từ 1 byte đến tối đa 5MB.", status_code=400)
        if content_type not in ALLOWED_MIMES:
            raise ReviewMediaError("invalid_mime", "Chỉ hỗ trợ định dạng ảnh JPG, PNG hoặc WebP.", status_code=400)
        if not self.is_configured:
            raise ReviewMediaError(
                "missing_blob_token",
                "Chưa cấu hình lưu trữ ảnh trực tiếp (thiếu biến môi trường BLOB_READ_WRITE_TOKEN).",
                status_code=503,
            )

        ext = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp"}[content_type]
        safe_oid = re.sub(r"[^A-Z0-9_-]", "", order_id.upper())[:24] or "ORD"
        pathname = f"reviews/{safe_oid}/{secrets.token_hex(8)}.{ext}"
        exp_ts = int(time.time()) + UPLOAD_TOKEN_TTL_SECONDS

        # Vercel Blob direct client upload URL (client uploads directly to blob.vercel-storage.com)
        # Never expose raw BLOB_READ_WRITE_TOKEN to client; issue a signed single-object grant.
        sig = hmac.new(
            self._token.encode("utf-8"),
            f"{pathname}|{content_type}|{size_bytes}|{exp_ts}".encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()

        return {
            "upload_url": f"https://blob.vercel-storage.com/{pathname}",
            "method": "PUT",
            "headers": {"Content-Type": content_type},
            "pathname": pathname,
            "content_type": content_type,
            "max_size_bytes": MAX_PHOTO_BYTES,
            "expires_at": exp_ts,
            "grant_signature": sig,
        }
