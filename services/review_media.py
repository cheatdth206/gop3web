"""Review photo validation, magic-byte sniffing, EXIF stripping & direct upload signing (Item E)."""

from __future__ import annotations

import hashlib
import hmac
import io
import os
import re
import secrets
import time
from datetime import datetime, timezone
from typing import Any, Optional
from urllib.parse import quote, urlparse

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
    """Allow only HTTPS URLs hosted on Vercel Blob or configured S3/R2 media bucket."""
    raw = str(url or "").strip()
    if not raw or len(raw) > 512:
        return False
    parsed = urlparse(raw)
    if parsed.scheme != "https" or not parsed.netloc:
        return False
    host = (parsed.hostname or "").lower()
    if not host:
        return False
    allowed_blob_suffixes = (
        ".public.blob.vercel-storage.com",
        ".blob.vercel-storage.com",
    )
    if any(host.endswith(sfx) for sfx in allowed_blob_suffixes):
        return True
    s3_bucket = str(os.environ.get("REVIEW_S3_BUCKET") or "").strip().lower()
    if s3_bucket:
        s3_region = str(os.environ.get("REVIEW_S3_REGION") or "").strip().lower()
        if host == f"{s3_bucket}.s3.amazonaws.com":
            return True
        if s3_region and host == f"{s3_bucket}.s3.{s3_region}.amazonaws.com":
            return True
        if host.startswith(f"{s3_bucket}.s3.") and host.endswith(".amazonaws.com"):
            return True
    for env_url_key in ("REVIEW_S3_PUBLIC_BASE_URL", "REVIEW_S3_ENDPOINT"):
        env_url = str(os.environ.get(env_url_key) or "").strip()
        if env_url:
            ep = urlparse(env_url)
            ep_host = (ep.hostname or "").lower()
            if ep.scheme == "https" and ep_host and host == ep_host:
                return True
    extra = str(os.environ.get("REVIEW_MEDIA_ALLOWED_HOSTS") or "").strip()
    if extra:
        for h in extra.split(","):
            h_clean = h.strip().lower()
            if h_clean and (host == h_clean or host.endswith("." + h_clean)):
                return True
    return False


def _aws_sigv4_sign_key(secret_key: str, date_stamp: str, region: str, service: str = "s3") -> bytes:
    k_date = hmac.new(f"AWS4{secret_key}".encode("utf-8"), date_stamp.encode("utf-8"), hashlib.sha256).digest()
    k_region = hmac.new(k_date, region.encode("utf-8"), hashlib.sha256).digest()
    k_service = hmac.new(k_region, service.encode("utf-8"), hashlib.sha256).digest()
    return hmac.new(k_service, b"aws4_request", hashlib.sha256).digest()


class S3PresignedUploadProvider:
    """Pure-Python AWS SigV4 presigned PUT URL provider for AWS S3 / Cloudflare R2 (zero extra deps)."""

    provider_name = "s3_sigv4"

    def __init__(
        self,
        *,
        endpoint: Optional[str] = None,
        bucket: Optional[str] = None,
        region: Optional[str] = None,
        access_key_id: Optional[str] = None,
        secret_access_key: Optional[str] = None,
        public_base_url: Optional[str] = None,
    ) -> None:
        self._endpoint = (endpoint if endpoint is not None else os.environ.get("REVIEW_S3_ENDPOINT", "")).strip().rstrip("/")
        self._bucket = (bucket if bucket is not None else os.environ.get("REVIEW_S3_BUCKET", "")).strip()
        default_region = "auto" if self._endpoint else "ap-southeast-1"
        self._region = (region if region is not None else os.environ.get("REVIEW_S3_REGION", "")).strip() or default_region
        self._access_key_id = (
            access_key_id if access_key_id is not None else os.environ.get("REVIEW_S3_ACCESS_KEY_ID", "")
        ).strip()
        self._secret_access_key = (
            secret_access_key if secret_access_key is not None else os.environ.get("REVIEW_S3_SECRET_ACCESS_KEY", "")
        ).strip()
        self._public_base_url = (
            public_base_url if public_base_url is not None else os.environ.get("REVIEW_S3_PUBLIC_BASE_URL", "")
        ).strip().rstrip("/")

    @property
    def is_configured(self) -> bool:
        return bool(self._bucket and self._access_key_id and self._secret_access_key)

    def create_direct_upload_grant(
        self,
        *,
        order_id: str,
        filename: str,
        content_type: str,
        size_bytes: int,
        now_dt: Optional[datetime] = None,
    ) -> dict[str, Any]:
        if size_bytes <= 0 or size_bytes > MAX_PHOTO_BYTES:
            raise ReviewMediaError("file_too_large", "Kích thước ảnh phải từ 1 byte đến tối đa 5MB.", status_code=400)
        if content_type not in ALLOWED_MIMES:
            raise ReviewMediaError("invalid_mime", "Chỉ hỗ trợ định dạng ảnh JPG, PNG hoặc WebP.", status_code=400)
        if not self.is_configured:
            raise ReviewMediaError(
                "missing_s3_config",
                "Chưa cấu hình S3/R2 direct upload (thiếu REVIEW_S3_BUCKET / REVIEW_S3_ACCESS_KEY_ID / REVIEW_S3_SECRET_ACCESS_KEY).",
                status_code=503,
            )

        ext = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp"}[content_type]
        safe_oid = re.sub(r"[^A-Z0-9_-]", "", order_id.upper())[:24] or "ORD"
        pathname = f"reviews/{safe_oid}/{secrets.token_hex(8)}.{ext}"

        if self._endpoint:
            parsed_ep = urlparse(self._endpoint)
            if parsed_ep.scheme != "https" or not parsed_ep.hostname:
                raise ReviewMediaError("invalid_s3_endpoint", "REVIEW_S3_ENDPOINT phải là URL HTTPS hợp lệ.", status_code=503)
            ep_hostname = parsed_ep.hostname.lower()
            ep_port = parsed_ep.port
            # Omit default HTTPS port :443 so signed Host header matches browser/XHR requests
            host = f"{ep_hostname}:{ep_port}" if (ep_port and ep_port != 443) else ep_hostname
            base_path = parsed_ep.path.rstrip("/")
            canonical_uri = f"{base_path}/{quote(self._bucket, safe='')}/{quote(pathname, safe='/')}"
            origin = f"https://{host}"
        else:
            host = f"{self._bucket}.s3.{self._region}.amazonaws.com".lower()
            canonical_uri = f"/{quote(pathname, safe='/')}"
            origin = f"https://{host}"

        if now_dt is None:
            now = datetime.now(timezone.utc)
        elif now_dt.tzinfo is None:
            now = now_dt.replace(tzinfo=timezone.utc)
        else:
            now = now_dt.astimezone(timezone.utc)
        amz_date = now.strftime("%Y%m%dT%H%M%SZ")
        date_stamp = now.strftime("%Y%m%d")
        exp_ts = int(now.timestamp()) + UPLOAD_TOKEN_TTL_SECONDS
        credential_scope = f"{date_stamp}/{self._region}/s3/aws4_request"
        signed_headers = "content-type;host"

        # RFC 3986 sorted query parameters for AWS SigV4 presigned PUT
        query_items = [
            ("X-Amz-Algorithm", "AWS4-HMAC-SHA256"),
            ("X-Amz-Credential", f"{self._access_key_id}/{credential_scope}"),
            ("X-Amz-Date", amz_date),
            ("X-Amz-Expires", str(UPLOAD_TOKEN_TTL_SECONDS)),
            ("X-Amz-SignedHeaders", signed_headers),
        ]
        canonical_querystring = "&".join(
            f"{quote(k, safe='-_.~')}={quote(v, safe='-_.~')}" for k, v in sorted(query_items, key=lambda kv: kv[0])
        )
        canonical_headers = f"content-type:{content_type}\nhost:{host}\n"
        canonical_request = "\n".join(
            [
                "PUT",
                canonical_uri,
                canonical_querystring,
                canonical_headers,
                signed_headers,
                "UNSIGNED-PAYLOAD",
            ]
        )
        string_to_sign = "\n".join(
            [
                "AWS4-HMAC-SHA256",
                amz_date,
                credential_scope,
                hashlib.sha256(canonical_request.encode("utf-8")).hexdigest(),
            ]
        )
        signing_key = _aws_sigv4_sign_key(self._secret_access_key, date_stamp, self._region, "s3")
        signature = hmac.new(signing_key, string_to_sign.encode("utf-8"), hashlib.sha256).hexdigest()

        base_object_url = f"{origin}{canonical_uri}"
        presigned_url = f"{base_object_url}?{canonical_querystring}&X-Amz-Signature={signature}"
        public_url = f"{self._public_base_url}/{quote(pathname, safe='/')}" if self._public_base_url else base_object_url

        return {
            "provider": self.provider_name,
            "upload_url": presigned_url,
            "public_url": public_url,
            "method": "PUT",
            "headers": {"Content-Type": content_type},
            "pathname": pathname,
            "content_type": content_type,
            "max_size_bytes": MAX_PHOTO_BYTES,
            "expires_at": exp_ts,
        }


class DirectBlobUploadProvider:
    """Issues short-lived direct upload instructions for Vercel Blob (no file body through serverless)."""

    provider_name = "vercel_blob"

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
                "Chưa cấu hình lưu trữ ảnh trực tiếp (thiếu BLOB_READ_WRITE_TOKEN hoặc cấu hình S3/R2 REVIEW_S3_*).",
                status_code=503,
            )

        ext = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp"}[content_type]
        safe_oid = re.sub(r"[^A-Z0-9_-]", "", order_id.upper())[:24] or "ORD"
        pathname = f"reviews/{safe_oid}/{secrets.token_hex(8)}.{ext}"
        exp_ts = int(time.time()) + UPLOAD_TOKEN_TTL_SECONDS

        # Never expose raw BLOB_READ_WRITE_TOKEN to client; issue a single-object grant.
        sig = hmac.new(
            self._token.encode("utf-8"),
            f"{pathname}|{content_type}|{size_bytes}|{exp_ts}".encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()

        target_url = f"https://blob.vercel-storage.com/{pathname}"
        return {
            "provider": self.provider_name,
            "upload_url": target_url,
            "public_url": target_url,
            "method": "PUT",
            "headers": {"Content-Type": content_type},
            "pathname": pathname,
            "content_type": content_type,
            "max_size_bytes": MAX_PHOTO_BYTES,
            "expires_at": exp_ts,
            "grant_signature": sig,
        }


def get_review_upload_provider() -> S3PresignedUploadProvider | DirectBlobUploadProvider:
    """Prefer standard S3/R2 SigV4 presigned PUT when configured; otherwise use Vercel Blob provider."""
    s3_provider = S3PresignedUploadProvider()
    if s3_provider.is_configured:
        return s3_provider
    return DirectBlobUploadProvider()
