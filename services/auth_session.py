"""Single shared session layer for Zalo Login (C), Email Magic Link (C5), and TMA (F).

Guarantees:
- One cookie name (SESSION_COOKIE_NAME) and one DB table (auth_sessions).
- httpOnly, Secure (in HTTPS/prod), SameSite=Lax, 7-day TTL.
- Session ID rotation on login (revokes any prior session cookie to defeat fixation).
- Timing-safe HMAC verification and strict internal next-path whitelist.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import os
import re
import secrets
from datetime import datetime, timedelta, timezone
from typing import Optional

from flask import Request, Response, request as flask_request

import models
from services.auth_providers import AuthIdentity

SESSION_TTL_SECONDS = 7 * 24 * 3600
PKCE_COOKIE_NAME = "dth_zalo_pkce"
PKCE_TTL_SECONDS = 600


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _ensure_aware(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def get_session_cookie_name() -> str:
    raw = str(os.environ.get("SESSION_COOKIE_NAME") or "dth_session").strip()
    return raw if re.fullmatch(r"[A-Za-z0-9_.-]{3,64}", raw) else "dth_session"


def get_session_secret() -> bytes:
    secret = (
        os.environ.get("SESSION_SECRET")
        or os.environ.get("HMAC_SECRET_KEY")
        or os.environ.get("SECRET_KEY")
        or "dev-only-ephemeral-session-secret-change-in-env"
    )
    return str(secret).encode("utf-8")


def is_secure_request(req: Optional[Request] = None) -> bool:
    r = req or flask_request
    try:
        if r.is_secure:
            return True
        if str(r.headers.get("X-Forwarded-Proto") or "").lower() == "https":
            return True
    except RuntimeError:
        pass
    return bool(os.environ.get("VERCEL") or os.environ.get("VERCEL_ENV") == "production")


def sanitize_next_path(raw_next: Optional[str], default: str = "/tai-khoan") -> str:
    """Allow ONLY relative internal paths to prevent open redirects."""
    candidate = str(raw_next or "").strip()
    if not candidate:
        return default
    if not candidate.startswith("/") or candidate.startswith("//"):
        return default
    if "\\" in candidate or any(ord(ch) < 0x20 or ord(ch) == 0x7F for ch in candidate):
        return default
    path_only = candidate.split("?", 1)[0]
    if "@" in path_only or ":" in path_only:
        return default
    return candidate[:240]


def normalize_vn_phone(raw_phone: Optional[str]) -> str:
    cleaned = re.sub(r"[\s.\-()]+", "", str(raw_phone or "").strip())
    if cleaned.startswith("+84"):
        cleaned = "0" + cleaned[3:]
    elif cleaned.startswith("84") and len(cleaned) >= 10:
        cleaned = "0" + cleaned[2:]
    return cleaned


def _hash_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def _sign_value(value: str) -> str:
    sig = hmac.new(get_session_secret(), value.encode("utf-8"), hashlib.sha256).hexdigest()
    return f"{value}.{sig}"


def _verify_signed_value(signed: Optional[str]) -> Optional[str]:
    if not signed or "." not in signed:
        return None
    value, provided_sig = signed.rsplit(".", 1)
    if not value or not provided_sig:
        return None
    expected_sig = hmac.new(get_session_secret(), value.encode("utf-8"), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(provided_sig.encode("utf-8"), expected_sig.encode("utf-8")):
        return None
    return value


def get_cookie_values(req: Optional[Request], name: str) -> list[str]:
    """Return all values sent for a cookie name (handles Chromium/Opera CHIPS dual-jar collisions)."""
    r = req or flask_request
    cookies = getattr(r, "cookies", None)
    if cookies is None:
        return []
    if hasattr(cookies, "getlist"):
        return [v for v in cookies.getlist(name) if v]
    val = cookies.get(name)
    return [val] if val else []


def sign_pkce_cookie(state: str, code_verifier: str, next_path: str) -> str:
    payload = f"{state}|{code_verifier}|{sanitize_next_path(next_path)}"
    encoded = base64.urlsafe_b64encode(payload.encode("utf-8")).rstrip(b"=").decode("ascii")
    return _sign_value(f"b64:{encoded}")


def verify_pkce_cookie(cookie_val: Optional[str]) -> Optional[tuple[str, str, str]]:
    raw = _verify_signed_value(cookie_val)
    if not raw:
        return None
    if raw.startswith("b64:"):
        b64_part = raw[4:]
        pad = "=" * (-len(b64_part) % 4)
        try:
            raw = base64.urlsafe_b64decode((b64_part + pad).encode("ascii")).decode("utf-8")
        except Exception:
            return None
    parts = raw.split("|", 2)
    if len(parts) != 3:
        return None
    state, verifier, next_path = parts
    if not state or not verifier:
        return None
    return state, verifier, sanitize_next_path(next_path)


def upsert_auth_user(db, identity: AuthIdentity) -> models.AuthUser:
    """Upsert unified user record by provider + external_id / zalo_id / telegram_id / email."""
    now = _utc_now()
    user = None

    if identity.provider == "zalo":
        user = db.query(models.AuthUser).filter(models.AuthUser.zalo_id == identity.external_id).first()
    elif identity.provider == "telegram":
        user = db.query(models.AuthUser).filter(models.AuthUser.telegram_id == identity.external_id).first()
    elif identity.provider == "email" and identity.email:
        user = db.query(models.AuthUser).filter(models.AuthUser.email == identity.email.lower()).first()

    if user is None:
        user = (
            db.query(models.AuthUser)
            .filter(
                models.AuthUser.provider == identity.provider,
                models.AuthUser.external_id == identity.external_id,
            )
            .first()
        )

    created_new = False
    if user is None:
        created_new = True
        user = models.AuthUser(
            id=f"usr_{secrets.token_hex(12)}",
            provider=identity.provider,
            external_id=identity.external_id,
            zalo_id=identity.external_id if identity.provider == "zalo" else None,
            telegram_id=identity.external_id if identity.provider == "telegram" else None,
            email=identity.email.lower() if identity.email else None,
            display_name=(identity.display_name or "Khách hàng")[:160],
            avatar_url=identity.avatar_url or "",
            created_at=now,
            last_login_at=now,
        )
        db.add(user)
    else:
        # A linked account keeps the name of the identity it was created with.
        if identity.display_name and user.provider == identity.provider:
            user.display_name = identity.display_name[:160]
        if identity.avatar_url:
            user.avatar_url = identity.avatar_url
        user.last_login_at = now
        if identity.provider == "zalo" and not user.zalo_id:
            user.zalo_id = identity.external_id
        if identity.provider == "telegram" and not user.telegram_id:
            user.telegram_id = identity.external_id
        if identity.email and not user.email:
            user.email = identity.email.lower()

    db.flush()
    if created_new:
        _uid = str(user.id)
        _cid = str(user.telegram_id) if user.telegram_id else None
        try:
            from sqlalchemy import event as _sa_event

            def _after_user_commit(_sess):
                try:
                    from services.marketing_growth import enqueue_onboarding_for_user

                    enqueue_onboarding_for_user(user_id=_uid, chat_id=_cid)
                except Exception:
                    pass

            _sa_event.listen(db, "after_commit", _after_user_commit, once=True)
        except Exception:
            pass
    return user


def issue_session(
    db,
    response: Response,
    user: models.AuthUser,
    provider: str,
    req: Optional[Request] = None,
) -> str:
    """Create a fresh rotated session in auth_sessions and set the single shared httpOnly cookie."""
    r = req or flask_request
    cookie_name = get_session_cookie_name()
    now = _utc_now()

    # Anti-fixation: revoke any previous session(s) bound to this client cookie
    for old_cookie in get_cookie_values(r, cookie_name):
        old_raw = _verify_signed_value(old_cookie)
        if old_raw:
            old_row = db.get(models.AuthSession, _hash_token(old_raw))
            if old_row is not None and old_row.revoked_at is None:
                old_row.revoked_at = now

    raw_token = secrets.token_urlsafe(32)
    sess_hash = _hash_token(raw_token)
    client_ip = (r.headers.get("X-Forwarded-For") or r.remote_addr or "").split(",")[0].strip()[:64]
    ua = str(r.headers.get("User-Agent") or "")[:255]

    row = models.AuthSession(
        session_hash=sess_hash,
        user_id=user.id,
        provider=provider,
        ip_address=client_ip or None,
        user_agent=ua or None,
        created_at=now,
        expires_at=now + timedelta(seconds=SESSION_TTL_SECONDS),
        revoked_at=None,
    )
    db.add(row)
    db.flush()

    response.set_cookie(
        cookie_name,
        _sign_value(raw_token),
        max_age=SESSION_TTL_SECONDS,
        httponly=True,
        secure=is_secure_request(r),
        samesite="Lax",
        path="/",
    )
    _uid_s = str(user.id)
    _ip_s = client_ip or "127.0.0.1"
    _ua_s = ua
    _prov_s = str(provider or "password")
    try:
        from sqlalchemy import event as _sa_event

        def _after_login_commit(_sess):
            try:
                from services.security_auth import record_login_event

                record_login_event(
                    user_id=_uid_s,
                    ip=_ip_s,
                    user_agent=_ua_s,
                    method=_prov_s,
                    success=True,
                )
            except Exception:
                pass

        _sa_event.listen(db, "after_commit", _after_login_commit, once=True)
    except Exception:
        pass
    return sess_hash


def get_current_user(req: Optional[Request] = None) -> Optional[dict]:
    """Return authenticated user dict from the single shared session cookie, or None."""
    r = req or flask_request
    cookie_vals = get_cookie_values(r, get_session_cookie_name())
    valid_tokens: list[str] = []
    for cv in reversed(cookie_vals):
        tok = _verify_signed_value(cv)
        if tok:
            valid_tokens.append(tok)
    if not valid_tokens:
        return None

    db = models.SessionLocal()
    try:
        now = _utc_now()
        for raw_token in valid_tokens:
            sess = db.get(models.AuthSession, _hash_token(raw_token))
            if sess is None or sess.revoked_at is not None:
                continue
            exp = _ensure_aware(sess.expires_at)
            if exp is None or exp <= now:
                continue
            user = db.get(models.AuthUser, sess.user_id)
            if user is None:
                continue
            data = user.to_public_dict()
            data["session_provider"] = str(sess.provider or user.provider or "")
            return data
        return None
    except Exception:
        return None
    finally:
        db.close()


def clear_session(db, response: Response, req: Optional[Request] = None) -> None:
    """Revoke current session row(s) (if any) and delete the single shared session cookie."""
    r = req or flask_request
    cookie_name = get_session_cookie_name()
    now = _utc_now()
    flushed = False
    for cv in get_cookie_values(r, cookie_name):
        raw_token = _verify_signed_value(cv)
        if raw_token:
            row = db.get(models.AuthSession, _hash_token(raw_token))
            if row is not None and row.revoked_at is None:
                row.revoked_at = now
                flushed = True
    if flushed:
        db.flush()
    secure = is_secure_request(r)
    response.delete_cookie(cookie_name, path="/", samesite="Lax", secure=secure, httponly=True)
    if secure:
        response.headers.add(
            "Set-Cookie",
            f"{cookie_name}=; Expires=Thu, 01 Jan 1970 00:00:00 GMT; Max-Age=0; Path=/; Secure; HttpOnly; SameSite=None; Partitioned",
        )
