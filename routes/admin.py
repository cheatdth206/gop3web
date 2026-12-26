import os
import base64
import hashlib
import hmac
import io
import csv
import json
import math
import re
import secrets
import threading
import time
import urllib.parse
from copy import deepcopy
from datetime import datetime, timedelta

from functools import wraps

from flask import Blueprint, current_app, request, jsonify, session, Response, render_template, redirect

from config_manager import config_manager

import models

from utils import now_gmt7, format_currency_vnd, format_datetime_vn
from validation import (
    safe_json_dict,
    safe_str,
    safe_int,
    parse_strict_int_bounded,
    safe_float,
    sanitize_csv_cell,
    mask_config_secrets,
    resolve_trusted_public_base_url,
)

admin_bp = Blueprint("admin_bp", __name__)

# Rate limiter for /api/admin/login (max 5 failed attempts / 15 min / IP).
# Persisted in AppConfig (adm_lf_<ip-hash>) so it survives Vercel cold starts,
# with an in-memory tracker as fallback when the DB is unavailable.
_ADMIN_LOGIN_FAIL_LOCK = threading.Lock()
_ADMIN_LOGIN_FAIL_TRACKER = {}
_ADMIN_LOGIN_MAX_FAILS = 5
_ADMIN_LOGIN_WINDOW_SEC = 900.0
_BATCH_TIME_BUDGET_SEC = 11.0

_EPHEMERAL_ADMIN_TOKEN_FALLBACK_SECRET = secrets.token_hex(32)
_ADMIN_LOGOUT_REVOKED_AT_KEY = "admin_logout_revoked_at"
_ADMIN_TOKEN_VERSION_KEY = "admin_token_version"
_ADMIN_LOGIN_FAIL_DB_PREFIX = "adm_lf_"
_ADMIN_SESSION_REVOCATION_PREFIX = "adm_sr_"


ADMIN_SESSION_TTL = 8 * 60 * 60
ADMIN_TOKEN_MAX_TTL = 8 * 60 * 60
TELEGRAM_INITDATA_MAX_AGE = 24 * 60 * 60


def _ensure_app_config_ready_safe() -> None:
    try:
        if hasattr(models, "ensure_app_config_table"):
            models.ensure_app_config_table()
    except Exception:
        pass


def _run_app_config_tx(fn, default_ret):
    """Run an AppConfig DB callback with missing-table auto-heal, rollback on error, and close."""
    setting_cls = getattr(models, "Setting", None) or getattr(models, "AppConfig", None)
    if setting_cls is None:
        return default_ret
    for attempt in range(2):
        db = models.SessionLocal()
        try:
            return fn(db, setting_cls)
        except Exception as exc:
            _safe_rollback(db)
            is_missing = getattr(models, "_is_missing_table_error", None)
            if attempt == 0 and callable(is_missing) and is_missing(exc):
                _ensure_app_config_ready_safe()
                continue
            return default_ret
        finally:
            db.close()
    return default_ret


def _parse_active_login_fails(raw_val: str | None, now_wall: float) -> list[float]:
    if not raw_val or not str(raw_val).strip():
        return []
    try:
        raw_list = json.loads(raw_val)
    except Exception:
        return []
    if not isinstance(raw_list, list):
        return []
    active = []
    for item in raw_list:
        try:
            ts = float(item)
        except (TypeError, ValueError):
            continue
        if (now_wall - ts) < _ADMIN_LOGIN_WINDOW_SEC:
            active.append(ts)
    return active


def _get_admin_revocation_state() -> tuple[float | None, int]:
    """Read (admin_logout_revoked_at, admin_token_version) from AppConfig safely."""
    def _op(db, setting_cls):
        rows = (
            db.query(setting_cls)
            .filter(setting_cls.key.in_((_ADMIN_LOGOUT_REVOKED_AT_KEY, _ADMIN_TOKEN_VERSION_KEY)))
            .all()
        )
        vals = {str(r.key): str(r.value or "").strip() for r in rows}
        revoked_raw = vals.get(_ADMIN_LOGOUT_REVOKED_AT_KEY, "")
        tv_raw = vals.get(_ADMIN_TOKEN_VERSION_KEY, "")
        revoked_at = None
        if revoked_raw:
            try:
                revoked_at = float(revoked_raw)
            except (TypeError, ValueError):
                revoked_at = None
        try:
            tv_val = max(0, int(tv_raw)) if tv_raw else 0
        except (TypeError, ValueError):
            tv_val = 0
        return revoked_at, tv_val

    return _run_app_config_tx(_op, (None, 0))


def _bump_admin_revocation_state_in_tx(db, setting_cls, revoked_at_ts: float) -> tuple[float, int]:
    """Stage global revocation in the caller's transaction; never commit here."""
    rows = {
        str(r.key): r
        for r in db.query(setting_cls)
        .filter(setting_cls.key.in_((_ADMIN_LOGOUT_REVOKED_AT_KEY, _ADMIN_TOKEN_VERSION_KEY)))
        .with_for_update()
        .all()
    }
    prev_revoked = None
    rev_row = rows.get(_ADMIN_LOGOUT_REVOKED_AT_KEY)
    if rev_row is not None and str(rev_row.value or "").strip():
        try:
            prev_revoked = float(str(rev_row.value).strip())
        except (TypeError, ValueError):
            prev_revoked = None

    prev_tv = 0
    tv_row = rows.get(_ADMIN_TOKEN_VERSION_KEY)
    if tv_row is not None and str(tv_row.value or "").strip():
        try:
            prev_tv = max(0, int(str(tv_row.value).strip()))
        except (TypeError, ValueError):
            prev_tv = 0

    new_revoked = max(float(revoked_at_ts), prev_revoked) if prev_revoked is not None else float(revoked_at_ts)
    new_tv = prev_tv + 1
    now_dt = now_gmt7()

    for k, v in (
        (_ADMIN_LOGOUT_REVOKED_AT_KEY, f"{new_revoked:.6f}"),
        (_ADMIN_TOKEN_VERSION_KEY, str(new_tv)),
    ):
        row = rows.get(k)
        if row is None:
            db.add(setting_cls(key=k, value=v, updated_at=now_dt))
        else:
            row.value = v
            row.updated_at = now_dt
    return new_revoked, new_tv


def _bump_admin_revocation_state(revoked_at_ts: float) -> tuple[float, int]:
    """Persist admin_logout_revoked_at and increment admin_token_version atomically in AppConfig."""
    def _op(db, setting_cls):
        result = _bump_admin_revocation_state_in_tx(db, setting_cls, revoked_at_ts)
        db.commit()
        return result

    return _run_app_config_tx(_op, (float(revoked_at_ts), 1))


def _admin_revocation_key(identity: str) -> str:
    # AppConfig has a 64-character primary key; retain a 224-bit digest.
    return _ADMIN_SESSION_REVOCATION_PREFIX + hashlib.sha256(identity.encode("utf-8")).hexdigest()[:56]


def _admin_session_revoked(identity: str) -> bool:
    """Fail closed on a revocation-store outage, rather than accepting a stale session."""
    if not identity:
        return True
    key = _admin_revocation_key(identity)
    def _op(db, setting_cls):
        return db.query(setting_cls.key).filter(setting_cls.key == key).first() is not None
    try:
        result = _run_app_config_tx(_op, None)
        return True if result is None else bool(result)
    except Exception:
        return True


def _record_admin_session_revocations(identities: set[str]) -> bool:
    """Persist revocation atomically and idempotently across serverless instances."""
    keys = sorted({_admin_revocation_key(v) for v in identities if v})
    if not keys:
        return False
    def _op(db, setting_cls):
        rows = {row.key for row in db.query(setting_cls.key).filter(setting_cls.key.in_(keys)).all()}
        now = now_gmt7()
        for key in keys:
            if key not in rows:
                db.add(setting_cls(key=key, value="revoked", updated_at=now))
        # Markers cannot be needed after the longest valid credential lifetime.
        db.query(setting_cls).filter(
            setting_cls.key.startswith(_ADMIN_SESSION_REVOCATION_PREFIX, autoescape=True),
            setting_cls.updated_at < now - timedelta(seconds=ADMIN_TOKEN_MAX_TTL + 120),
        ).delete(synchronize_session=False)
        db.commit()
        return True
    # Concurrent revocations may insert the same primary key. Retry the whole
    # transaction; a completed prior insert is then read as already revoked.
    for _ in range(2):
        try:
            if _run_app_config_tx(_op, False):
                return True
        except Exception:
            pass
    current_app.logger.warning("Admin session revocation could not be persisted")
    return False


def _admin_cookie_identity() -> str:
    sid = session.get("admin_sid")
    if isinstance(sid, str) and re.fullmatch(r"[0-9a-f]{32}", sid):
        return "sid:" + sid
    if sid is not None:
        return ""
    # Old signed browser sessions can still be read until their original TTL.
    # They have no common identifier with old bearer tokens.
    return "legacy-cookie:" + json.dumps({
        "iat": session.get("admin_iat"),
        "exp": session.get("admin_expires_at"),
        "tv": session.get("admin_tv"),
        "tg": session.get("admin_tg_id"),
    }, sort_keys=True, separators=(",", ":"))


def _admin_bearer_identity(payload: dict, token: str) -> str:
    sid = payload.get("sid")
    if isinstance(sid, str) and re.fullmatch(r"[0-9a-f]{32}", sid):
        return "sid:" + sid
    if sid is not None:
        return ""
    return "legacy-bearer:" + str(token).strip()


def _admin_login_ip_key(client_ip: str) -> str:
    ip_hash = hashlib.sha256(f"admin_login_ip:{client_ip}".encode("utf-8")).hexdigest()[:32]
    return f"{_ADMIN_LOGIN_FAIL_DB_PREFIX}{ip_hash}"


def _get_admin_login_fails_db(ip_key: str, now_wall: float) -> list[float]:
    def _op(db, setting_cls):
        row = db.query(setting_cls).filter(setting_cls.key == ip_key).first()
        return _parse_active_login_fails(row.value if row is not None else None, now_wall)

    return _run_app_config_tx(_op, [])


def _record_admin_login_fail_db(ip_key: str, now_wall: float) -> list[float]:
    def _op(db, setting_cls):
        row = db.query(setting_cls).filter(setting_cls.key == ip_key).first()
        active = _parse_active_login_fails(row.value if row is not None else None, now_wall)
        active.append(float(now_wall))
        max_keep = max(_ADMIN_LOGIN_MAX_FAILS * 2, 32)
        if len(active) > max_keep:
            active = active[-max_keep:]
        val_str = json.dumps(active)
        now_dt = now_gmt7()
        if row is None:
            db.add(setting_cls(key=ip_key, value=val_str, updated_at=now_dt))
        else:
            row.value = val_str
            row.updated_at = now_dt
        db.commit()
        return active

    return _run_app_config_tx(_op, [])


def _clear_admin_login_fail_db(ip_key: str) -> None:
    def _op(db, setting_cls):
        db.query(setting_cls).filter(setting_cls.key == ip_key).delete(synchronize_session=False)
        db.commit()
        return None

    _run_app_config_tx(_op, None)


def _b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _b64url_decode(val: str) -> bytes:
    padding = "=" * (-len(val) % 4)
    return base64.urlsafe_b64decode((val + padding).encode("ascii"))


# With ADMIN_REQUIRE_2FA on but no factor enrolled yet, a password-only session
# may reach these endpoints and nothing else.
_ADMIN_2FA_ENROLL_PATHS = frozenset({
    "/admin/2fa-setup",
    "/api/admin/check-auth",
    "/api/admin/logout",
    "/api/admin/2fa/status",
    "/api/admin/2fa/setup/start",
    "/api/admin/2fa/setup/confirm",
    "/api/admin/2fa/setup/cancel",
})
_ADMIN_2FA_ENROLL_TTL = 900


def _admin_session_key_fingerprint() -> str:
    """Bind admin cookies to SESSION_SECRET too, so rotating it signs every admin out."""
    raw = str(os.getenv("SESSION_SECRET") or "").strip()
    return hashlib.sha256(b"dth_admin_session_key_v1:" + raw.encode("utf-8")).hexdigest()[:16] if raw else ""


def admin_2fa_enrollment_pending() -> bool:
    """True for a password-only session that must still enroll 2FA."""
    from services.admin_password_policy import is_admin_2fa_required
    from services.security_auth import is_admin_2fa_enabled
    return bool(
        (session.get("is_admin") or session.get("admin_logged_in"))
        and not session.get("admin_2fa_passed")
        and is_admin_2fa_required()
        and not is_admin_2fa_enabled("admin")
    )


def _admin_2fa_satisfied(passed: bool) -> bool:
    from services.admin_password_policy import is_admin_2fa_required
    from services.security_auth import is_admin_2fa_enabled
    return bool(passed) or not (is_admin_2fa_required() or is_admin_2fa_enabled("admin"))


def _get_admin_token_secret() -> bytes:
    """Derive HMAC signing key strictly from app.secret_key / persistent DB secret (consistent across Vercel containers)."""
    secret_str = ""
    try:
        secret_str = str(current_app.secret_key or "").strip()
    except RuntimeError:
        secret_str = ""
    if not secret_str:
        secret_str = (os.getenv("SECRET_KEY") or os.getenv("FLASK_SECRET_KEY") or "").strip()
    if not secret_str:
        import sys as _sys
        app_mod = _sys.modules.get("app")
        if app_mod is not None:
            secret_str = str(getattr(getattr(app_mod, "app", None), "secret_key", "") or "").strip()
    if not secret_str:
        try:
            secret_str = models.get_or_create_persistent_secret_key()
        except Exception:
            secret_str = ""
    if not secret_str:
        seed = (
            os.getenv("TELEGRAM_BOT_TOKEN")
            or os.getenv("DATABASE_URL")
            or os.getenv("ADMIN_PASSWORD")
            or _EPHEMERAL_ADMIN_TOKEN_FALLBACK_SECRET
        )
        secret_str = hashlib.sha256(f"dth_session_v1:{seed}".encode("utf-8")).hexdigest()
    label = b"dth_admin_token_v1" + _admin_session_key_fingerprint().encode("ascii")
    return hmac.new(secret_str.encode("utf-8"), label, hashlib.sha256).digest()


def issue_admin_auth_token(ttl: int = ADMIN_SESSION_TTL, tg_id=None, *, two_factor_passed: bool = False, session_id: str | None = None) -> str:
    """Issue a signed HMAC-SHA256 admin session token valid for up to 8 hours (28800s)."""
    try:
        effective_ttl = int(ttl)
    except (TypeError, ValueError):
        effective_ttl = ADMIN_SESSION_TTL
    effective_ttl = max(1, min(effective_ttl, ADMIN_TOKEN_MAX_TTL))

    revoked_at, current_tv = _get_admin_revocation_state()
    now_ts = time.time()
    iat_val = (revoked_at + 0.001) if (revoked_at is not None and now_ts <= revoked_at) else now_ts
    payload = {
        "v": 1,
        "sub": "admin",
        "iat": iat_val,
        "exp": iat_val + effective_ttl,
        "tv": int(current_tv),
        "2fa": bool(two_factor_passed),
        "nonce": secrets.token_hex(8),
        "sid": session_id if session_id else secrets.token_hex(16),
    }
    if tg_id is not None and str(tg_id).strip():
        payload["tg_id"] = str(tg_id).strip()

    payload_bytes = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    payload_b64 = _b64url_encode(payload_bytes)
    sig_bytes = hmac.new(_get_admin_token_secret(), payload_b64.encode("ascii"), hashlib.sha256).digest()
    sig_b64 = _b64url_encode(sig_bytes)
    return f"{payload_b64}.{sig_b64}"


def verify_admin_auth_token(token, return_payload: bool = False):
    """Verify HMAC-SHA256 signature via hmac.compare_digest and enforce strict <= 8h lifetime."""
    invalid_ret = None if return_payload else False
    if not isinstance(token, str):
        return invalid_ret
    raw = token.strip()
    if not raw or len(raw) > 1024 or "." not in raw:
        return invalid_ret
    parts = raw.split(".")
    if len(parts) != 2:
        return invalid_ret
    payload_b64, sig_b64 = parts
    if not payload_b64 or not sig_b64:
        return invalid_ret

    try:
        expected_sig_bytes = hmac.new(
            _get_admin_token_secret(),
            payload_b64.encode("ascii"),
            hashlib.sha256,
        ).digest()
        expected_sig_b64 = _b64url_encode(expected_sig_bytes)
        if not hmac.compare_digest(expected_sig_b64.encode("ascii"), sig_b64.encode("ascii")):
            return invalid_ret

        payload = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
    except Exception:
        return invalid_ret

    if not isinstance(payload, dict):
        return invalid_ret
    if payload.get("v") != 1 or payload.get("sub") != "admin":
        return invalid_ret

    iat = payload.get("iat")
    exp = payload.get("exp")
    if not isinstance(iat, (int, float)) or not isinstance(exp, (int, float)):
        return invalid_ret

    now_ts = time.time()
    if now_ts >= exp:
        return invalid_ret
    if iat > now_ts + 60:
        return invalid_ret
    lifetime = exp - iat
    if lifetime <= 0 or lifetime > ADMIN_TOKEN_MAX_TTL + 1e-4:
        return invalid_ret

    revoked_at, current_tv = _get_admin_revocation_state()
    if revoked_at is not None and float(iat) <= float(revoked_at):
        return invalid_ret
    try:
        token_tv = int(payload.get("tv", 0) or 0)
    except (TypeError, ValueError):
        return invalid_ret
    if token_tv < int(current_tv):
        return invalid_ret

    try:
        if not _admin_2fa_satisfied(payload.get("2fa") is True):
            return invalid_ret
    except Exception:
        return invalid_ret
    if _admin_session_revoked(_admin_bearer_identity(payload, raw)):
        return invalid_ret
    return payload if return_payload else True


def get_admin_cookie_csrf_token() -> str:
    """Authenticated cookie-specific CSRF token; never a login/bearer credential."""
    if not (session.get("is_admin") or session.get("admin_logged_in")):
        return ""
    if not is_admin_authenticated() or not (session.get("is_admin") or session.get("admin_logged_in")):
        return ""
    expires_at = session.get("admin_expires_at")
    if not isinstance(expires_at, (int, float)) or expires_at <= time.time():
        return ""
    # Stable for the lifetime of this signed session, including an existing
    # browser session created before the CSRF hardening. No extra DB writes.
    context = json.dumps({
        "expires": expires_at,
        "iat": session.get("admin_iat"),
        "tv": session.get("admin_tv"),
        "sid": session.get("admin_sid"),
        "tg": session.get("admin_tg_id"),
    }, sort_keys=True, separators=(",", ":"))
    return hmac.new(
        _get_admin_token_secret(),
        ("dth_admin_cookie_csrf_v1:" + context).encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()

def verify_admin_cookie_csrf_token(supplied: str) -> bool:
    if not isinstance(supplied, str) or not re.fullmatch(r"[0-9a-f]{64}", supplied):
        return False
    expected = get_admin_cookie_csrf_token()
    return bool(expected and hmac.compare_digest(supplied, expected))


def extract_admin_token_from_request() -> str:
    """Extract admin token from X-Admin-Token header or Authorization: Bearer header."""
    try:
        hdr_tok = (request.headers.get("X-Admin-Token") or "").strip()
        if hdr_tok:
            return hdr_tok
        auth_hdr = (request.headers.get("Authorization") or "").strip()
        if auth_hdr.lower().startswith("bearer "):
            bearer_tok = auth_hdr[7:].strip()
            if bearer_tok:
                return bearer_tok
    except RuntimeError:
        return ""
    return ""


def _establish_admin_session(tg_id=None, *, two_factor_passed: bool = False) -> float:
    """Establish Flask session cookie flags for Admin (8-hour TTL)."""
    revoked_at, current_tv = _get_admin_revocation_state()
    now_ts = time.time()
    iat_val = (revoked_at + 0.001) if (revoked_at is not None and now_ts <= revoked_at) else now_ts
    expires_at = now_ts + ADMIN_SESSION_TTL
    session.clear()
    session.permanent = True
    session["is_admin"] = True
    session["admin_logged_in"] = True
    session["admin_expires_at"] = expires_at
    session["admin_iat"] = iat_val
    session["admin_tv"] = int(current_tv)
    session["admin_2fa_passed"] = bool(two_factor_passed)
    session["admin_sid"] = secrets.token_hex(16)
    session["admin_skf"] = _admin_session_key_fingerprint()
    if tg_id is not None and str(tg_id).strip():
        session["admin_tg_id"] = str(tg_id).strip()
    return expires_at


def is_admin_authenticated():
    """Accept valid Admin Flask session OR valid HMAC-SHA256 signed admin_token."""
    now_ts = time.time()
    has_session_flag = bool(session.get("is_admin") or session.get("admin_logged_in"))
    if has_session_flag:
        expires_at = session.get("admin_expires_at")
        if isinstance(expires_at, (int, float)) and now_ts < expires_at:
            # #146 Enforce the 2FA session flag when 2FA is enrolled or required by ADMIN_REQUIRE_2FA
            try:
                if not _admin_2fa_satisfied(bool(session.get("admin_2fa_passed"))) and not (
                    request.path in _ADMIN_2FA_ENROLL_PATHS and admin_2fa_enrollment_pending()
                ):
                    return False
            except Exception:
                return False
            if session.get("admin_skf", _admin_session_key_fingerprint()) != _admin_session_key_fingerprint():
                session.clear()
                return False
            has_rev_meta = ("admin_tv" in session) or ("admin_iat" in session)
            if not has_rev_meta and not _admin_session_revoked(_admin_cookie_identity()):
                return True
            revoked_at, current_tv = _get_admin_revocation_state()
            sess_iat = session.get("admin_iat")
            sess_tv = session.get("admin_tv", 0)
            revoked_by_ts = (
                revoked_at is not None
                and isinstance(sess_iat, (int, float))
                and float(sess_iat) <= float(revoked_at)
            )
            try:
                revoked_by_tv = int(sess_tv or 0) < int(current_tv)
            except (TypeError, ValueError):
                revoked_by_tv = True
            if not revoked_by_ts and not revoked_by_tv and not _admin_session_revoked(_admin_cookie_identity()):
                return True
        session.clear()

    token = extract_admin_token_from_request()
    if token and verify_admin_auth_token(token):
        return True
    return False


def verify_telegram_webapp_init_data(
    init_data: str,
    bot_token: str,
    max_age_sec: int = TELEGRAM_INITDATA_MAX_AGE,
):
    """Validate Telegram Mini App WebApp initData per official Telegram HMAC-SHA256 spec.

    Returns (ok: bool, data: dict | None, error_msg: str).
    """
    raw_init = str(init_data or "").strip()
    token = str(bot_token or "").strip()
    if not raw_init:
        return False, None, "Thiếu dữ liệu initData từ Telegram Mini App."
    if not token:
        return False, None, "Chưa cấu hình TELEGRAM_BOT_TOKEN."

    try:
        pairs = urllib.parse.parse_qsl(raw_init, keep_blank_values=True, strict_parsing=False)
    except Exception:
        return False, None, "Định dạng initData không hợp lệ."

    if not pairs:
        return False, None, "Dữ liệu initData rỗng."

    provided_hash = ""
    check_pairs = []
    parsed_map = {}
    for k, v in pairs:
        if k == "hash":
            provided_hash = str(v or "").strip()
        else:
            check_pairs.append((k, v))
            parsed_map[k] = v

    if not provided_hash or len(provided_hash) != 64:
        return False, None, "Thiếu hoặc sai định dạng chữ ký Telegram hash."

    check_pairs.sort(key=lambda item: item[0])
    data_check_string = "\n".join(f"{k}={v}" for k, v in check_pairs)

    secret_key = hmac.new(b"WebAppData", token.encode("utf-8"), hashlib.sha256).digest()
    calc_hash = hmac.new(secret_key, data_check_string.encode("utf-8"), hashlib.sha256).hexdigest()

    if not hmac.compare_digest(calc_hash.lower(), provided_hash.lower()):
        return False, None, "Chữ ký Telegram Mini App không hợp lệ."

    raw_auth_date = parsed_map.get("auth_date")
    try:
        auth_date = int(str(raw_auth_date or "").strip())
    except (TypeError, ValueError):
        return False, None, "Thiếu hoặc sai trường auth_date."

    try:
        effective_max_age = int(max_age_sec)
    except (TypeError, ValueError):
        effective_max_age = TELEGRAM_INITDATA_MAX_AGE
    effective_max_age = max(1, min(effective_max_age, TELEGRAM_INITDATA_MAX_AGE))

    now_ts = time.time()
    if auth_date <= 0 or (now_ts - auth_date) > effective_max_age or auth_date > (now_ts + 300):
        return False, None, "Phiên xác thực Telegram Mini App đã hết hạn, vui lòng mở lại Mini App."

    raw_user = parsed_map.get("user")
    if not raw_user:
        return False, None, "Thiếu thông tin người dùng Telegram."
    try:
        user_obj = json.loads(raw_user)
    except Exception:
        return False, None, "Dữ liệu người dùng Telegram không hợp lệ."

    if not isinstance(user_obj, dict) or user_obj.get("id") in (None, ""):
        return False, None, "Không xác định được Telegram User ID."

    user_id = str(user_obj.get("id")).strip()
    if not user_id:
        return False, None, "Không xác định được Telegram User ID."

    return True, {"user": user_obj, "user_id": user_id, "auth_date": auth_date}, ""

def get_admin_password():
    env_password = os.environ.get("ADMIN_PASSWORD")
    if env_password:
        return env_password
    password = config_manager.get_data().get("admin_password")
    return password if isinstance(password, str) and password else None

def _json_safe(val):
    """Convert datetime/date/SQLAlchemy Row into JSON-serializable primitives."""
    from datetime import date, datetime
    if isinstance(val, (datetime, date)):
        return val.isoformat()
    if hasattr(val, "_mapping"):
        return {k: _json_safe(v) for k, v in dict(val._mapping).items()}
    if isinstance(val, dict):
        return {k: _json_safe(v) for k, v in val.items()}
    if isinstance(val, (list, tuple)):
        return [_json_safe(v) for v in val]
    return val


def _safe_rollback(db) -> None:
    """Safely rollback a SQLAlchemy session (tolerates broken sockets & test stubs without .rollback)."""
    try:
        if db is not None and hasattr(db, "rollback"):
            db.rollback()
    except Exception:
        pass


def admin_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if not is_admin_authenticated():
            if request.method in ("GET", "HEAD") and (
                request.path == "/admin" or request.path.startswith("/admin/")
            ):
                next_path = request.full_path.rstrip("?")
                next_param = urllib.parse.quote(next_path, safe="/")
                return redirect(f"/admin/login?next={next_param}", code=302)
            return jsonify({
                "ok": False,
                "success": False,
                "error": "Phiên đăng nhập hết hạn, vui lòng đăng nhập lại.",
                "msg": "Phiên đăng nhập hết hạn, vui lòng đăng nhập lại.",
                "need_login": True,
            }), 401
        return f(*args, **kwargs)
    return decorated



def check_owner_password(password) -> tuple[str, int] | None:
    """Re-check the owner password for a sensitive change. None means it is right."""
    if not isinstance(password, str) or not password.strip() or len(password) > 4096:
        return "Nhập mật khẩu quản trị để xác nhận.", 400

    from routes.orders import get_client_ip
    ip_key = _admin_login_ip_key(get_client_ip())
    now_wall = time.time()
    if len(_get_admin_login_fails_db(ip_key, now_wall)) >= _ADMIN_LOGIN_MAX_FAILS:
        return "Quá nhiều lần thử mật khẩu. Vui lòng thử lại sau.", 429
    correct_pwd = get_admin_password()
    if not correct_pwd:
        return "Chưa cấu hình mật khẩu quản trị.", 503
    try:
        if correct_pwd.startswith(("pbkdf2:", "scrypt:")):
            from werkzeug.security import check_password_hash
            pwd_ok = check_password_hash(correct_pwd, password.strip())
        else:
            pwd_ok = hmac.compare_digest(password.strip().encode("utf-8"), correct_pwd.encode("utf-8"))
    except Exception:
        pwd_ok = False
    if not pwd_ok:
        _record_admin_login_fail_db(ip_key, now_wall)
        return "Mật khẩu quản trị không đúng.", 403
    _clear_admin_login_fail_db(ip_key)
    return None


@admin_bp.route("/api/admin/ai-provider", methods=["GET", "POST"])
@admin_required
def admin_ai_provider():
    from services.ai_common import get_env_ai_provider_config
    from services.ai_provider_settings import AISettingsError, public_status, update_override, probe_provider_connection

    def respond(data, status=200):
        response = jsonify(data)
        response.headers["Cache-Control"] = "private, no-store"
        return response, status

    env_config = get_env_ai_provider_config()
    if request.method == "GET":
        return respond({"ok": True, **public_status(env_config)})

    # Existing admin session + owner password reauthentication. CSRF is enforced
    # centrally by app.py for /api/admin/*, including this route.
    data = safe_json_dict(request)
    refused = check_owner_password(data.get("password"))
    if refused:
        return respond({"ok": False, "msg": refused[0]}, refused[1])
    if data.get("action") == "test":
        source = data.get("source")
        if source not in ("env", "current"):
            return respond({"ok": False, "msg": "Chọn cấu hình ENV hoặc cấu hình đang dùng."}, 400)
        # Same authenticated route, CSRF protection and reauthentication as save.
        # The request intentionally ignores draft API key/model and user-supplied prompts.
        return respond({"ok": True, **probe_provider_connection(source, env_config)})
    provider = data.get("provider")
    if provider == "env" and data.get("confirm_reset") is not True:
        return respond({"ok": False, "msg": "Xác nhận xoá cấu hình Admin và dùng biến môi trường."}, 400)
    try:
        update_override(provider, data.get("model"), data.get("api_key"), env_config)
    except AISettingsError as exc:
        return respond({"ok": False, "msg": str(exc)}, 400)
    except Exception:
        return respond({"ok": False, "msg": "Không cập nhật được cấu hình AI."}, 503)
    return respond({"ok": True, "msg": "Đã lưu cấu hình AI. Chưa kiểm tra kết nối API.", **public_status(env_config)})


@admin_bp.route("/api/admin/binance-read", methods=["GET", "POST"])
@admin_required
def admin_binance_read():
    from services import binance_read_monitor as monitor

    def respond(data, status=200):
        response = jsonify(data)
        response.headers["Cache-Control"] = "private, no-store"
        return response, status

    if request.method == "GET":
        return respond({"ok": True, **monitor.status()})
    data = safe_json_dict(request)
    password = data.get("password")
    if not isinstance(password, str) or not password.strip() or len(password) > 4096:
        return respond({"ok": False, "msg": "Nhập mật khẩu quản trị để xác nhận."}, 400)
    from routes.orders import get_client_ip
    ip_key = _admin_login_ip_key(get_client_ip())
    now_wall = time.time()
    if len(_get_admin_login_fails_db(ip_key, now_wall)) >= _ADMIN_LOGIN_MAX_FAILS:
        return respond({"ok": False, "msg": "Quá nhiều lần thử mật khẩu. Vui lòng thử sau."}, 429)
    correct_pwd = get_admin_password()
    if not correct_pwd:
        return respond({"ok": False, "msg": "Chưa cấu hình mật khẩu quản trị."}, 503)
    try:
        if correct_pwd.startswith(("pbkdf2:", "scrypt:")):
            from werkzeug.security import check_password_hash
            pwd_ok = check_password_hash(correct_pwd, password.strip())
        else:
            pwd_ok = hmac.compare_digest(password.strip().encode("utf-8"), correct_pwd.encode("utf-8"))
    except Exception:
        pwd_ok = False
    if not pwd_ok:
        _record_admin_login_fail_db(ip_key, now_wall)
        return respond({"ok": False, "msg": "Mật khẩu quản trị không đúng."}, 403)
    _clear_admin_login_fail_db(ip_key)
    remove = data.get("remove") is True
    if remove and data.get("confirm_remove") is not True:
        return respond({"ok": False, "msg": "Xác nhận xóa khóa Binance."}, 400)
    try:
        result = monitor.save_config(data.get("api_key"), data.get("secret_key"),
                                     data.get("notify") is True, remove=remove)
    except monitor.MonitorError as exc:
        return respond({"ok": False, "msg": str(exc)}, 400)
    except Exception:
        return respond({"ok": False, "msg": "Không lưu được cấu hình Binance."}, 503)
    return respond({"ok": True, "msg": "Đã xóa khóa." if remove else "Đã lưu khóa chỉ đọc.", **result})


@admin_bp.route("/api/admin/binance-read/check", methods=["POST"])
@admin_required
def admin_binance_read_check():
    from services import binance_read_monitor as monitor
    try:
        result = monitor.scan(automatic=False)
    except monitor.MonitorError as exc:
        result = {"ok": False, "error": str(exc)}
    except Exception:
        result = {"ok": False, "error": "Không hoàn thành được kiểm tra Binance."}
    data = {"result": result, **monitor.status(), "ok": True}
    response = jsonify(data)
    response.headers["Cache-Control"] = "private, no-store"
    return response


@admin_bp.route("/api/cron/binance-read", methods=["GET", "POST"])
def cron_binance_read():
    # Dedicated task; only current server cron secret accepted in a header.
    from services import binance_read_monitor as monitor
    expected = str(os.environ.get("CRON_SECRET") or os.environ.get("CRON_SECRET_KEY") or "").strip()
    auth = str(request.headers.get("Authorization") or "")
    supplied = str(request.headers.get("X-Cron-Secret") or (auth[7:] if auth.lower().startswith("bearer ") else "")).strip()
    if not expected or not supplied or not hmac.compare_digest(expected.encode(), supplied.encode()):
        return jsonify({"ok": False}), 401
    try:
        result = monitor.scan(automatic=True)
    except Exception:
        result = {"ok": False}
    # No balance, IDs, or secrets returned to the scheduler.
    response = jsonify({k: result[k] for k in ("ok", "skipped", "reason", "new_count") if k in result})
    response.headers["Cache-Control"] = "private, no-store"
    return response


@admin_bp.route("/api/admin/login", methods=["POST"])
def admin_login():
    data = safe_json_dict(request)
    password = data.get("password")
    if not isinstance(password, str) or not password.strip() or len(password) > 4096:
        return jsonify({"ok": False, "success": False, "msg": "Vui lòng nhập mật khẩu quản trị hợp lệ."}), 400
    try:
        pwd = password.strip()
        pwd.encode("utf-8")
    except UnicodeError:
        return jsonify({"ok": False, "success": False, "msg": "Mật khẩu không hợp lệ."}), 400

    from routes.orders import get_client_ip
    client_ip = get_client_ip()
    ip_key = _admin_login_ip_key(client_ip)
    now_t = time.monotonic()
    now_wall = time.time()
    db_fails = _get_admin_login_fails_db(ip_key, now_wall)
    with _ADMIN_LOGIN_FAIL_LOCK:
        if len(_ADMIN_LOGIN_FAIL_TRACKER) > 2048:
            stale_ips = [
                k for k, v in _ADMIN_LOGIN_FAIL_TRACKER.items()
                if not v or (now_t - v[-1]) >= _ADMIN_LOGIN_WINDOW_SEC
            ]
            for k in stale_ips:
                _ADMIN_LOGIN_FAIL_TRACKER.pop(k, None)
        fails = [ts for ts in _ADMIN_LOGIN_FAIL_TRACKER.get(client_ip, []) if now_t - ts < _ADMIN_LOGIN_WINDOW_SEC]
        if fails:
            _ADMIN_LOGIN_FAIL_TRACKER[client_ip] = fails
        else:
            _ADMIN_LOGIN_FAIL_TRACKER.pop(client_ip, None)
        if max(len(fails), len(db_fails)) >= _ADMIN_LOGIN_MAX_FAILS:
            oldest_mono = (now_t - min(fails)) if fails else 0.0
            oldest_wall = (now_wall - min(db_fails)) if db_fails else 0.0
            elapsed = max(oldest_mono, oldest_wall)
            retry_after = max(1, int(math.ceil(_ADMIN_LOGIN_WINDOW_SEC - elapsed)))
            retry_min = max(1, int(math.ceil(retry_after / 60.0)))
            resp = jsonify({
                "ok": False,
                "success": False,
                "locked": True,
                "retry_after": retry_after,
                "msg": (
                    f"Bạn đã nhập sai mật khẩu {_ADMIN_LOGIN_MAX_FAILS} lần. "
                    f"Đăng nhập tạm khoá, vui lòng thử lại sau khoảng {retry_min} phút."
                ),
            })
            resp.headers["Retry-After"] = str(retry_after)
            return resp, 429

    correct_pwd = get_admin_password()
    if correct_pwd is None:
        return jsonify({"ok": False, "success": False, "msg": "Chưa cấu hình ADMIN_PASSWORD."}), 503

    pwd_ok = False
    if correct_pwd.startswith(("pbkdf2:", "scrypt:")):
        try:
            from werkzeug.security import check_password_hash
            pwd_ok = bool(check_password_hash(correct_pwd, pwd))
        except Exception:
            pwd_ok = False
    else:
        pwd_ok = hmac.compare_digest(pwd.encode("utf-8"), correct_pwd.encode("utf-8"))

    if pwd_ok:
        with _ADMIN_LOGIN_FAIL_LOCK:
            _ADMIN_LOGIN_FAIL_TRACKER.pop(client_ip, None)
        _clear_admin_login_fail_db(ip_key)
        # Authentication must never succeed if checking or issuing a required OTP fails.
        session.clear()
        # A password alone does not grant cross-site cookie access. Verify the
        # Telegram assertion and admin allowlist before opting in to CHIPS.
        tg_id = None
        init_data = safe_str(data.get("initData"), max_len=4096)
        if init_data:
            from services.telegram_bot import is_telegram_admin_user
            cfg = config_manager.load_config() or {}
            tg_cfg = cfg.get("telegram") if isinstance(cfg.get("telegram"), dict) else {}
            bot_token = str(os.getenv("TELEGRAM_BOT_TOKEN") or tg_cfg.get("bot_token") or "").strip()
            ok, verified, _ = verify_telegram_webapp_init_data(init_data, bot_token)
            if ok and verified and is_telegram_admin_user(verified["user_id"], cfg):
                tg_id = verified["user_id"]
        try:
            from services.security_auth import is_admin_2fa_enabled, issue_admin_otp
            if is_admin_2fa_enabled("admin"):
                otp_result, otp_status = issue_admin_otp(admin_id="admin", purpose="login")
                if otp_status == 429:
                    return jsonify({"ok": False, "success": False, "msg": otp_result.get("error") or "Tạm khóa xác thực. Vui lòng thử lại sau."}), 429
                delivered = bool(otp_status == 200 and otp_result.get("ok") and otp_result.get("delivered"))
                # Password alone never authorizes the session. If Telegram is
                # unavailable, allow the pending step to accept a saved backup code.
                session["admin_2fa_pending"] = time.time() + 300
                if tg_id:
                    session["admin_2fa_tg_id"] = tg_id
                return jsonify({
                    "ok": False, "success": False, "requires_2fa": True,
                    "msg": "Đã gửi mã OTP qua Telegram. Nhập mã để hoàn tất đăng nhập." if delivered else "Không gửi được OTP. Hãy nhập mã dự phòng đã lưu để hoàn tất đăng nhập.",
                }), 202
        except Exception:
            current_app.logger.exception("Admin 2FA check failed")
            return jsonify({"ok": False, "success": False, "msg": "Không thể xác minh bảo mật đăng nhập."}), 503
        try:
            from services.security_auth import record_login_event
            from services.security_ops import log_admin_action
            ua = str(request.headers.get("User-Agent") or "")[:280]
            record_login_event(user_id="admin", ip=client_ip, user_agent=ua, method="password", success=True)
            log_admin_action(action="login", entity="admin_session", entity_id="admin", after={"success": True})
        except Exception:
            current_app.logger.exception("Admin login audit log failed")
        expires_at = _establish_admin_session(tg_id=tg_id)
        from services.admin_password_policy import is_admin_2fa_required
        if is_admin_2fa_required():
            # No factor is enrolled yet: grant a short session for the setup page only, no bearer token.
            expires_at = session["admin_expires_at"] = time.time() + _ADMIN_2FA_ENROLL_TTL
            return jsonify({
                "ok": True,
                "success": True,
                "requires_2fa_enrollment": True,
                "redirect": "/admin/2fa-setup",
                "expires_at": expires_at,
                "msg": "Hệ thống yêu cầu bật xác thực 2 bước trước khi vào quản trị.",
            })
        admin_token = issue_admin_auth_token(tg_id=tg_id, session_id=session.get("admin_sid"))
        return jsonify({
            "ok": True,
            "success": True,
            "msg": "Đăng nhập thành công!",
            "admin_token": admin_token,
            "expires_at": expires_at,
        })

    with _ADMIN_LOGIN_FAIL_LOCK:
        if len(_ADMIN_LOGIN_FAIL_TRACKER) > 2048:
            stale_ips = [
                k for k, v in _ADMIN_LOGIN_FAIL_TRACKER.items()
                if not v or (now_t - v[-1]) >= _ADMIN_LOGIN_WINDOW_SEC
            ]
            for k in stale_ips:
                _ADMIN_LOGIN_FAIL_TRACKER.pop(k, None)
        fails = [ts for ts in _ADMIN_LOGIN_FAIL_TRACKER.get(client_ip, []) if now_t - ts < _ADMIN_LOGIN_WINDOW_SEC]
        fails.append(now_t)
        _ADMIN_LOGIN_FAIL_TRACKER[client_ip] = fails
    db_fails_after = _record_admin_login_fail_db(ip_key, time.time())
    try:
        from services.security_auth import record_login_event
        from services.security_ops import log_admin_action

        record_login_event(
            user_id="admin",
            ip=client_ip,
            user_agent=str(request.headers.get("User-Agent") or "")[:280],
            method="password",
            success=False,
        )
        log_admin_action(action="login", entity="admin_session", entity_id="admin", after={"success": False})
    except Exception:
        pass
    db_fail_count = len(db_fails_after) if db_fails_after else (len(db_fails) + 1)
    remaining = max(0, _ADMIN_LOGIN_MAX_FAILS - max(len(fails), db_fail_count))
    msg = "Mật khẩu quản trị viên không chính xác."
    if remaining > 0:
        msg += f" Còn {remaining} lần thử trước khi bị khoá tạm 15 phút."
    else:
        msg += " Đăng nhập đã bị khoá tạm 15 phút."
    return jsonify({"ok": False, "success": False, "remaining_attempts": remaining, "msg": msg}), 401


@admin_bp.route("/api/admin/telegram/webapp-login", methods=["POST"])
def admin_telegram_webapp_login():
    """Zero-touch auto-login for official Telegram Admin opening the Mini App."""
    from services.telegram_bot import is_telegram_admin_user

    data = safe_json_dict(request)
    init_data = safe_str(data.get("initData") or data.get("init_data"), max_len=4096)
    if not init_data:
        return jsonify({
            "ok": False,
            "success": False,
            "msg": "Thiếu dữ liệu initData từ Telegram Mini App.",
        }), 400

    cfg = config_manager.load_config() or {}
    tg_cfg = cfg.get("telegram") if isinstance(cfg.get("telegram"), dict) else {}
    bot_token = str(os.getenv("TELEGRAM_BOT_TOKEN") or tg_cfg.get("bot_token") or "").strip()
    if not bot_token:
        return jsonify({
            "ok": False,
            "success": False,
            "msg": "Chưa cấu hình TELEGRAM_BOT_TOKEN.",
        }), 503

    ok, verified, err_msg = verify_telegram_webapp_init_data(
        init_data,
        bot_token,
        max_age_sec=TELEGRAM_INITDATA_MAX_AGE,
    )
    if not ok or not verified:
        return jsonify({
            "ok": False,
            "success": False,
            "msg": err_msg or "Xác thực Telegram Mini App thất bại.",
        }), 401

    user_id = verified["user_id"]
    if not is_telegram_admin_user(user_id, cfg):
        return jsonify({
            "ok": False,
            "success": False,
            "msg": "Tài khoản Telegram này không có quyền quản trị.",
        }), 403

    try:
        if not _admin_2fa_satisfied(False):
            return jsonify({"ok": False, "success": False, "msg": "Vui lòng đăng nhập bằng mật khẩu và 2FA."}), 403
    except Exception:
        return jsonify({"ok": False, "success": False, "msg": "Không thể xác minh bảo mật đăng nhập."}), 503
    expires_at = _establish_admin_session(tg_id=user_id)
    admin_token = issue_admin_auth_token(tg_id=user_id, session_id=session.get("admin_sid"))
    return jsonify({
        "ok": True,
        "success": True,
        "msg": "Đăng nhập tự động qua Telegram Mini App thành công!",
        "admin_token": admin_token,
        "expires_at": expires_at,
        "user_id": user_id,
    })


@admin_bp.route("/api/admin/logout", methods=["POST"])
def admin_logout():
    identities = set()
    # Authentication already ran, but verify each presented credential before
    # selecting its identity. Do not touch the global revoke-all state.
    if session.get("is_admin") or session.get("admin_logged_in"):
        if is_admin_authenticated() and (session.get("is_admin") or session.get("admin_logged_in")):
            identities.add(_admin_cookie_identity())
    supplied_token = extract_admin_token_from_request()
    payload = verify_admin_auth_token(supplied_token, return_payload=True) if supplied_token else None
    if payload:
        identities.add(_admin_bearer_identity(payload, supplied_token))
    modern_ids = {v for v in identities if v.startswith("sid:")}
    if len(modern_ids) > 1:
        return jsonify({"ok": False, "success": False,
                        "msg": "Hai phiên đăng nhập khác nhau. Hãy mở lại trang quản trị và đăng xuất phiên hiện tại."}), 409
    if not identities or not _record_admin_session_revocations(identities):
        return jsonify({"ok": False, "success": False,
                        "msg": "Chưa thể hủy phiên đăng nhập. Vui lòng thử lại."}), 503
    try:
        # The after_request audit hook sees no admin session any more, so log here.
        from services.security_ops import log_admin_action
        log_admin_action(action="logout", entity="admin_session", entity_id="admin", after={"success": True})
    except Exception:
        pass
    session.clear()
    return jsonify({"ok": True, "success": True, "msg": "Đã đăng xuất thiết bị này."})


@admin_bp.route("/api/admin/logout-all", methods=["POST"])
@admin_required
def admin_logout_all_sessions():
    """Revoke every admin cookie and bearer token issued so far, on every device."""
    def _op(db, setting_cls):
        result = _bump_admin_revocation_state_in_tx(db, setting_cls, time.time())
        db.commit()
        return result
    try:
        revoked = _run_app_config_tx(_op, None)
    except Exception:
        revoked = None
    if not revoked:
        current_app.logger.warning("Admin revoke-all could not be persisted")
        return jsonify({"ok": False, "success": False,
                        "msg": "Chưa thể đăng xuất mọi phiên. Vui lòng thử lại."}), 503
    try:
        from services.security_ops import log_admin_action
        log_admin_action(action="logout_all", entity="admin_session", entity_id="admin", after={"success": True})
    except Exception:
        current_app.logger.exception("Admin logout-all audit log failed")
    session.clear()
    return jsonify({"ok": True, "success": True, "msg": "Đã đăng xuất mọi phiên quản trị. Hãy đăng nhập lại."})


_DEFAULT_OPERATIONAL_MSG = "Hoạt động bình thường"
_DEFAULT_MAINTENANCE_MSG = "Dịch vụ đang bảo trì tạm thời, vui lòng quay lại sau."
_OPERATIONAL_PLACEHOLDER_MSGS = frozenset({
    "",
    "hoạt động bình thường",
    "dịch vụ đã tự động mở lại theo lịch hẹn.",
    "sự kiện chung sức hoạt động 24/7",
    "hệ thống tăng hot liên quân hoạt động 24/7",
    "kích hoạt locket gold giữ vĩnh viễn",
    "hệ thống tăng tương tác mxh tự động",
    "ok",
    "operational",
})


def _is_operational_placeholder_msg(raw_msg: str) -> bool:
    low = str(raw_msg or "").strip().lower()
    if low in _OPERATIONAL_PLACEHOLDER_MSGS:
        return True
    return ("hoạt động 24/7" in low) or ("hoạt động bình thường" in low)


def _resolve_health_service_payload(is_active: bool, status_state: str, maintenance_msg: str, reopen_at=None) -> dict:
    active_flag = bool(is_active)
    state_up = str(status_state or ("OPERATIONAL" if active_flag else "MAINTENANCE")).strip().upper()
    is_maint = (not active_flag) or (state_up == "MAINTENANCE")
    raw_msg = str(maintenance_msg or "").strip()
    if is_maint:
        if state_up in ("", "OPERATIONAL"):
            state_up = "MAINTENANCE"
        active_flag = False
        msg_out = _DEFAULT_MAINTENANCE_MSG if _is_operational_placeholder_msg(raw_msg) else raw_msg
    else:
        msg_out = raw_msg or _DEFAULT_OPERATIONAL_MSG
    return {
        "active": active_flag,
        "state": state_up or "OPERATIONAL",
        "msg": msg_out,
        "reopen_at": format_datetime_vn(reopen_at) if reopen_at else None,
    }


@admin_bp.route("/api/system/health", methods=["GET"])
def system_health_status():
    """
    Huy hiệu Trạng thái Hệ thống Real-time (System Health Badge):
    🟢 Server Chung Sức: Ổn định | 🟢 Locket API: Hoạt động | 🟢 Tự động duyệt đơn: 2s
    """
    db = models.SessionLocal()
    try:
        services = db.query(models.ServiceConfig).all()
        s_map = {}
        for s in services:
            s_map[s.service_key] = _resolve_health_service_payload(
                s.is_active,
                s.status_state,
                s.maintenance_msg,
                s.reopen_at,
            )

        # Ensure default keys
        for key in ["chungsuc", "hotlike", "locket", "mxh", "premium"]:
            if key not in s_map:
                s_map[key] = {
                    "active": True,
                    "state": "OPERATIONAL",
                    "msg": _DEFAULT_OPERATIONAL_MSG,
                    "reopen_at": None,
                }

        cfg = config_manager.load_config() or {}
        pay_cfg = cfg.get("payment") if isinstance(cfg.get("payment"), dict) else {}
        thueapi_cfg = (
            pay_cfg.get("thueapibank")
            if isinstance(pay_cfg.get("thueapibank"), dict)
            else (cfg.get("thueapibank") if isinstance(cfg.get("thueapibank"), dict) else {})
        )
        if thueapi_cfg.get("enabled", True) is False:
            bank_gateway = "MAINTENANCE"
        else:
            from services import bank as bank_service
            if getattr(bank_service, "_rate_limit_until", 0) > time.time():
                bank_gateway = "DEGRADED"
            else:
                bank_gateway = "OPERATIONAL"

        one_hour_ago = now_gmt7() - timedelta(hours=1)
        recent_done = (
            db.query(models.Order.created_at, models.Order.paid_at, models.Order.completed_at)
            .filter(
                models.Order.status.in_(["COMPLETED", "DONE"]),
                models.Order.completed_at.isnot(None),
                models.Order.completed_at >= one_hour_ago,
            )
            .limit(200)
            .all()
        )
        durations = []
        for c_at, p_at, done_at in recent_done:
            start_dt = p_at or c_at
            if not start_dt or not done_at:
                continue
            if start_dt.tzinfo is None:
                start_dt = start_dt.replace(tzinfo=models.VN_TZ)
            if done_at.tzinfo is None:
                done_at = done_at.replace(tzinfo=models.VN_TZ)
            durations.append(max(0.0, (done_at - start_dt).total_seconds()))
        avg_processing_time = f"{round(sum(durations) / len(durations))}s" if durations else None

        return jsonify({
            "success": True,
            "services": s_map,
            "bank_gateway": bank_gateway,
            "avg_processing_time": avg_processing_time,
        })
    except Exception as exc:
        _safe_rollback(db)
        current_app.logger.exception("Internal error in admin route: %s", exc)
        return jsonify({"success": False, "error": "Lỗi hệ thống nội bộ, vui lòng thử lại sau."}), 500
    finally:
        db.close()



# ========================================================

# FEATURE FLAGS & MAINTENANCE WITH AUTO REOPEN SCHEDULE

# ========================================================

@admin_bp.route("/api/admin/announcement", methods=["GET", "POST"])
@admin_required
def admin_popup_announcement_bp():
    if request.method == "GET":
        ann = models.get_popup_announcement()
        return jsonify({
            "ok": True,
            "success": True,
            "data": ann,
            "announcement": ann,
            "enabled": ann.get("enabled", False),
            "title": ann.get("title", ""),
            "content": ann.get("content", ""),
            "updated_at": ann.get("updated_at", ""),
        })
    data = safe_json_dict(request)
    action = (safe_str(data.get("action") or "save", max_len=32) or "save").lower()
    enabled = data.get("enabled")
    title = data.get("title")
    content = data.get("content")
    want_enabled = str(enabled).strip().lower() in ("1", "true", "yes", "on") if enabled is not None else False
    if action == "save" and want_enabled and not str(content or "").strip():
        err_msg = "Không thể bật Popup thông báo toàn website khi nội dung đang trống (0 ký tự)."
        return jsonify({
            "ok": False,
            "success": False,
            "error": err_msg,
            "msg": err_msg,
        }), 400
    updated = models.save_popup_announcement(
        enabled=enabled,
        title=title,
        content=content,
        action=action,
    )
    _invalidate_catalog_cache_safe()
    msg = (
        "Đã xóa sạch nội dung popup thông báo!"
        if action == "clear"
        else "Cập nhật popup thông báo thành công!"
    )
    return jsonify({
        "ok": True,
        "success": True,
        "msg": msg,
        "data": updated,
        "announcement": updated,
        "enabled": updated.get("enabled", False),
        "title": updated.get("title", ""),
        "content": updated.get("content", ""),
        "updated_at": updated.get("updated_at", ""),
    })


_SERVICE_DISPLAY_LABELS = {
    "chungsuc": "Chung Sức Liên Quân",
    "hotlike": "Tăng Hot Liên Quân",
    "locket": "Nâng Cấp Locket Gold",
    "mxh": "Mạng Xã Hội (MXH)",
    "premium": "Chợ Premium",
    "top": "Top Đại Gia",
}


def _is_service_row_maintenance(cfg_row, fallback_enabled: bool = True) -> bool:
    if cfg_row is None:
        return not bool(fallback_enabled)
    return (not bool(getattr(cfg_row, "is_active", True))) or (
        str(getattr(cfg_row, "status_state", "") or "").strip().upper() == "MAINTENANCE"
    )


def _parse_toggle_bool(raw_val, default: bool = True) -> bool:
    if isinstance(raw_val, bool):
        return raw_val
    if isinstance(raw_val, str):
        low = raw_val.strip().lower()
        if low in ("0", "false", "no", "off", "disabled", "inactive", "maintenance", "baotri"):
            return False
        if low in ("1", "true", "yes", "on", "enabled", "active", "operational"):
            return True
    if raw_val is None:
        return default
    return bool(raw_val)


def _notify_maintenance_reopen_safe(service_keys: list[str], db=None) -> None:
    """Safely notify Telegram MaintenanceAlert subscribers when services reopen from maintenance."""
    if not service_keys:
        return
    try:
        from services.telegram_customer_service import notify_maintenance_reopen_for_service
    except Exception:
        return
    seen: set[str] = set()
    for raw_key in service_keys:
        sk = normalize_service_key(raw_key)
        if not sk or sk in seen:
            continue
        seen.add(sk)
        label = _SERVICE_DISPLAY_LABELS.get(sk, sk.upper())
        try:
            notify_maintenance_reopen_for_service(sk, label)
        except Exception as exc:
            if db is not None:
                _safe_rollback(db)
            print(f"[admin maintenance reopen notify warning] {sk}: {exc}")


def _build_feature_flags_dict() -> dict:
    """Load feature flags and auto-reopen expired maintenance windows."""
    db = models.SessionLocal()
    auto_reopened: list[str] = []
    try:
        now = models.now_gmt7()
        services = db.query(models.ServiceConfig).all()
        flags = {}
        dirty = False
        for s in services:
            if not s.is_active and s.reopen_at and now >= s.reopen_at:
                s.is_active = True
                s.status_state = "OPERATIONAL"
                s.reopen_at = None
                s.maintenance_msg = "Dịch vụ đã tự động mở lại theo lịch hẹn."
                dirty = True
                auto_reopened.append(str(s.service_key or ""))
            flags[s.service_key] = s.to_dict()
        if dirty:
            db.commit()
            _notify_maintenance_reopen_safe(auto_reopened, db=db)

        for key in ["chungsuc", "hotlike", "locket", "mxh", "premium", "top"]:
            if key not in flags:
                flags[key] = {
                    "service_key": key,
                    "is_active": True,
                    "status_state": "OPERATIONAL",
                    "maintenance_msg": "Hoạt động bình thường",
                    "reopen_at": None,
                    "reopen_at_ts": None,
                }
        return flags
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


@admin_bp.route("/api/public/feature-flags", methods=["GET"])

@admin_bp.route("/api/admin/feature-flags", methods=["GET"])

def get_feature_flags():

    """

    Trả về cờ tính năng và trạng thái bảo trì/hẹn giờ mở lại của từng dịch vụ:

    chungsuc, locket, mxh, premium.

    """

    return jsonify({

        "success": True,

        "flags": _build_feature_flags_dict()

    })



def normalize_service_key(key_raw: str) -> str:

    k = str(key_raw or "").strip().lower()

    mapping = {

        "chungsuc": "chungsuc",

        "chung_suc": "chungsuc",

        "cs": "chungsuc",

        "lienquan": "chungsuc",

        "hotlike": "hotlike",

        "hot_like": "hotlike",

        "hl": "hotlike",

        "tanghot": "hotlike",

        "tang_hot": "hotlike",

        "followhot": "hotlike",

        "locket": "locket",

        "locket_gold": "locket",

        "lk": "locket",

        "gold": "locket",

        "mxh": "mxh",

        "smm": "mxh",

        "tangtim": "mxh",

        "tt": "mxh",

        "mangxahoi": "mxh",

        "premium": "premium",

        "market": "premium",

        "cho_premium": "premium",

        "prem": "premium",

        "top": "top",

        "leaderboard": "top",

        "top_dai_gia": "top",

        "topdaigia": "top",

        "bxh": "top",

    }

    return mapping.get(k, k)



ALL_TOGGLEABLE_SERVICES = ("chungsuc", "hotlike", "locket", "mxh", "premium", "top")


DEFAULT_SERVICES_ORDER = ("chungsuc", "hotlike", "locket", "mxh", "premium", "top")


def normalize_services_order(raw_order) -> list[str]:
    ordered: list[str] = []
    if isinstance(raw_order, (list, tuple)):
        for item in raw_order:
            nk = normalize_service_key(str(item or ""))
            if nk in ALL_TOGGLEABLE_SERVICES and nk not in ordered:
                ordered.append(nk)
    for default_key in DEFAULT_SERVICES_ORDER:
        if default_key in ALL_TOGGLEABLE_SERVICES and default_key not in ordered:
            ordered.append(default_key)
    for extra_key in ALL_TOGGLEABLE_SERVICES:
        if extra_key not in ordered:
            ordered.append(extra_key)
    return ordered


def get_services_enabled(config_fallback=None):
    fallback = config_fallback if isinstance(config_fallback, dict) else {}
    enabled = {
        key: bool(fallback.get(key, True))
        for key in ALL_TOGGLEABLE_SERVICES
    }

    db = models.SessionLocal()
    try:
        for service in db.query(models.ServiceConfig).all():
            if service.service_key in enabled:
                enabled[service.service_key] = bool(service.is_active)
        return enabled
    finally:
        db.close()


def toggle_service_flag_core(service_key: str, enabled: bool) -> dict:
    """Shared DRY helper to toggle a service flag in DB, config, and status cache."""
    key = normalize_service_key(service_key)
    if key not in ALL_TOGGLEABLE_SERVICES:
        return {"ok": False, "error": f"Dịch vụ không hợp lệ: {service_key}"}

    flag = bool(enabled)
    cfg = _load_admin_cfg()
    se_map = cfg.get("services_enabled")
    if not isinstance(se_map, dict):
        se_map = {}

    was_maintenance = False
    db = models.SessionLocal()
    try:
        cfg_row = db.query(models.ServiceConfig).filter_by(service_key=key).first()
        was_maintenance = _is_service_row_maintenance(cfg_row, fallback_enabled=se_map.get(key, True))
        if not cfg_row:
            cfg_row = models.ServiceConfig(service_key=key)
            db.add(cfg_row)
        cfg_row.is_active = flag
        cfg_row.status_state = "OPERATIONAL" if flag else "MAINTENANCE"
        cfg_row.reopen_at = None
        if flag:
            cfg_row.maintenance_msg = _DEFAULT_OPERATIONAL_MSG
        elif _is_operational_placeholder_msg(cfg_row.maintenance_msg):
            cfg_row.maintenance_msg = _DEFAULT_MAINTENANCE_MSG
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()

    se_map[key] = flag
    cfg["services_enabled"] = se_map

    if key == "premium":
        cfg["market_enabled"] = flag
        try:
            import app as app_module
            persist_prem = getattr(app_module, "_persist_premium_state_to_db", None)
            if callable(persist_prem):
                persist_prem(market_enabled=flag)
        except Exception:
            pass
    _save_admin_cfg(cfg)
    _invalidate_catalog_cache_safe()
    if was_maintenance and flag:
        _notify_maintenance_reopen_safe([key])

    return {
        "ok": True,
        "service_key": key,
        "enabled": flag,
        "services_enabled": get_services_enabled(cfg.get("services_enabled")),
    }


@admin_bp.route("/api/admin/feature-flags", methods=["POST"])
@admin_required
def update_feature_flags():
    """

    Cập nhật cờ tính năng bảo trì và hẹn giờ reopen_at.

    """

    data = safe_json_dict(request)



    # Nếu payload gửi dạng batch/services_enabled thì delegate sang admin_services_toggle_bp

    if "services" in data or "services_enabled" in data:

        return admin_services_toggle_bp()



    has_direct_keys = any(normalize_service_key(k) in ALL_TOGGLEABLE_SERVICES for k in data.keys() if k not in ("service", "key", "service_key", "id"))

    if has_direct_keys and not (data.get("reopen_at") or data.get("maintenance_msg") or data.get("status_state")):

        return admin_services_toggle_bp()



    key = normalize_service_key(data.get("service") or data.get("key") or data.get("service_key") or data.get("id") or "")

    if key not in ALL_TOGGLEABLE_SERVICES:

        return jsonify({"success": False, "msg": "Dịch vụ không hợp lệ."}), 400



    db = models.SessionLocal()

    try:

        cfg = db.query(models.ServiceConfig).filter_by(service_key=key).first()
        was_maintenance = _is_service_row_maintenance(cfg, fallback_enabled=True)

        if not cfg:

            cfg = models.ServiceConfig(service_key=key, is_active=True, status_state="OPERATIONAL")

            db.add(cfg)



        has_manual_status = any(field in data for field in ("is_active", "active", "enabled"))
        if has_manual_status:
            val = data.get("is_active") if "is_active" in data else (data.get("active") if "active" in data else data.get("enabled"))
            cfg.is_active = _parse_toggle_bool(val, default=True)
            if "reopen_at" not in data:
                cfg.reopen_at = None
        if "status_state" in data or "state" in data:

            cfg.status_state = str(data.get("status_state") or data.get("state") or "OPERATIONAL")

        if "maintenance_msg" in data or "message" in data:

            msg = data.get("maintenance_msg") if "maintenance_msg" in data else data.get("message")

            cfg.maintenance_msg = str(msg).strip() if msg is not None else ""
        else:
            is_maint_now = (not bool(cfg.is_active)) or str(cfg.status_state or "").strip().upper() == "MAINTENANCE"
            if is_maint_now and _is_operational_placeholder_msg(cfg.maintenance_msg):
                cfg.maintenance_msg = _DEFAULT_MAINTENANCE_MSG
            elif not is_maint_now and not str(cfg.maintenance_msg or "").strip():
                cfg.maintenance_msg = _DEFAULT_OPERATIONAL_MSG

        if "reopen_at" in data:

            r_val = data.get("reopen_at")

            if r_val:

                try:

                    if isinstance(r_val, (int, float)):

                        cfg.reopen_at = datetime.fromtimestamp(float(r_val), tz=models.VN_TZ)

                    else:

                        cfg.reopen_at = datetime.fromisoformat(str(r_val).replace("Z", "+00:00")).astimezone(models.VN_TZ)

                except Exception as ex:

                    print(f"[parse reopen_at error] {ex}")

            else:

                cfg.reopen_at = None



        is_maint_after = (not bool(cfg.is_active)) or str(cfg.status_state or "").strip().upper() == "MAINTENANCE"
        db.commit()
        _invalidate_catalog_cache_safe()
        if was_maintenance and not is_maint_after:
            _notify_maintenance_reopen_safe([key], db=db)

        return jsonify({
            "success": True,
            "msg": f"Đã cập nhật trạng thái {key.upper()}.",
            "service": cfg.to_dict(),
            "services_enabled": get_services_enabled()
        })
    except Exception:
        db.rollback()
        raise
    finally:

        db.close()



@admin_bp.route("/api/admin/services-toggle", methods=["GET", "POST"])

@admin_bp.route("/api/admin/service/toggle", methods=["POST"])

@admin_bp.route("/api/admin/services/save", methods=["POST"])

@admin_required

def admin_services_toggle_bp():

    full_cfg = config_manager.load_config()

    se = get_services_enabled(full_cfg.get("services_enabled"))


    if request.method == "POST":

        data = safe_json_dict(request)

        updated = {}



        # 1. Hỗ trợ dạng nested { "services": { ... } } hoặc { "services_enabled": { ... } }

        nested = data.get("services") or data.get("services_enabled")
        if isinstance(nested, dict):
            for rk, rv in nested.items():
                nk = normalize_service_key(rk)
                if nk in ALL_TOGGLEABLE_SERVICES:
                    updated[nk] = _parse_toggle_bool(rv, default=True)


        # 2. Hỗ trợ dạng phẳng direct keys { "chungsuc": false, "hotlike": true, "locket": true, ... }

        raw_order_in = data.get("services_order") if "services_order" in data else None
        has_order_update = isinstance(raw_order_in, list)

        for k_candidate, v_candidate in data.items():

            if k_candidate in ("services", "services_enabled", "services_order", "service", "key", "service_key", "id", "enabled", "active", "is_active", "status", "is_maintenance", "maintenance"):

                continue

            nk = normalize_service_key(k_candidate)
            if nk in ALL_TOGGLEABLE_SERVICES:
                updated[nk] = _parse_toggle_bool(v_candidate, default=True)


        # 3. Hỗ trợ dạng single service { "service": "chungsuc", "enabled": false }

        single_key_raw = data.get("service") or data.get("key") or data.get("service_key") or data.get("id")

        if single_key_raw:

            nk = normalize_service_key(single_key_raw)

            if nk in ALL_TOGGLEABLE_SERVICES:

                val = True
                found_flag = False
                for val_field in ("enabled", "active", "is_active", "status"):
                    if val_field in data:
                        val = _parse_toggle_bool(data[val_field], default=True)
                        found_flag = True
                        break
                if not found_flag and ("is_maintenance" in data or "maintenance" in data):
                    maint_raw = data.get("is_maintenance") if "is_maintenance" in data else data.get("maintenance")
                    val = not _parse_toggle_bool(maint_raw, default=False)
                updated[nk] = val
            elif not updated:

                return jsonify({"success": False, "msg": "Dịch vụ không hợp lệ."}), 400



        if not updated and not has_order_update and not isinstance(nested, dict) and not any(k in data for k in ALL_TOGGLEABLE_SERVICES):

            return jsonify({"success": False, "msg": "Dữ liệu dịch vụ không hợp lệ hoặc thiếu tên dịch vụ."}), 400



        reopened_keys: list[str] = []
        db = models.SessionLocal()
        try:
            for sk, s_active in updated.items():
                cfg_row = db.query(models.ServiceConfig).filter_by(service_key=sk).first()
                was_maintenance = _is_service_row_maintenance(cfg_row, fallback_enabled=se.get(sk, True))
                if not cfg_row:
                    cfg_row = models.ServiceConfig(service_key=sk)
                    db.add(cfg_row)
                cfg_row.is_active = bool(s_active)
                cfg_row.status_state = "OPERATIONAL" if s_active else "MAINTENANCE"
                cfg_row.reopen_at = None
                if s_active:
                    cfg_row.maintenance_msg = _DEFAULT_OPERATIONAL_MSG
                elif _is_operational_placeholder_msg(cfg_row.maintenance_msg):
                    cfg_row.maintenance_msg = _DEFAULT_MAINTENANCE_MSG
                if was_maintenance and bool(s_active):
                    reopened_keys.append(sk)
            db.commit()
            _invalidate_catalog_cache_safe()
            _notify_maintenance_reopen_safe(reopened_keys, db=db)
            se.update(updated)
            se = get_services_enabled(se)
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

        services_order = normalize_services_order(
            raw_order_in if has_order_update else full_cfg.get("services_order")
        )
        full_cfg["services_enabled"] = dict(se)
        full_cfg["services_order"] = services_order
        if "premium" in updated:
            full_cfg["market_enabled"] = bool(se.get("premium", True))
        _save_admin_cfg(full_cfg)

        return jsonify({
            "success": True,
            "services_enabled": se,
            "services_order": services_order,
            "msg": "✅ Đã lưu bố cục & trạng thái hiển thị dịch vụ thành công!"
        })



    return jsonify({
        "success": True,
        "services_enabled": se,
        "services_order": normalize_services_order(full_cfg.get("services_order")),
    })



def admin_toggle_service():

    return admin_services_toggle_bp()



def _admin_is_gift_order(order, gift_order_codes, extra):
    # Legacy gift markers and even malformed extra_data must agree with the full dashboard.
    return (
        str(order.order_id or "").strip().upper() in gift_order_codes
        or str(order.partner_status or "").strip().upper() == "GIFT_READY"
        or any(
            str(getattr(order, attr, "") or "").strip().upper() == "GIFT_PENDING"
            for attr in ("target", "username", "uid", "code", "link")
        )
        or bool(extra.get("is_gift"))
    )


def _admin_badge_counts(db, total_orders, svc_counts, gift_count):
    inbox_open_count = 0
    if hasattr(models, "SupportTicket"):
        try:
            with db.begin_nested():
                inbox_open_count = int(
                    db.query(models.SupportTicket)
                    .filter(models.SupportTicket.status == "OPEN")
                    .count()
                    or 0
                )
        except Exception:
            inbox_open_count = 0
    return {
        "all": total_orders,
        **svc_counts,
        "gifts": gift_count,
        "gift": gift_count,
        "inbox_open": inbox_open_count,
        "support_open": inbox_open_count,
    }


@admin_bp.route("/api/admin/stats", methods=["GET"])
@admin_required
def admin_get_stats():
    db = models.SessionLocal()
    try:
        # === TỐI ƯU TÀI NGUYÊN (Vercel Fluid CPU / RAM 512MB) ===
        # Trước đây: db.query(models.Order).all() -> hydrate toàn bộ entity (40+ cột, kèm Text lớn)
        # cho MỌI đơn, mỗi lần mở dashboard. Với vài chục nghìn đơn là timeout 15s / OOM.
        # Bây giờ: đếm bằng GROUP BY ở DB + chỉ SELECT đúng các cột cần dùng (không nạp entity).
        from sqlalchemy import func as sa_func

        service_keys = ("chungsuc", "hotlike", "locket", "mxh", "premium")
        status_keys = ("PENDING", "PAID", "PROCESSING", "COMPLETED", "FAILED")
        svc_counts = {service: 0 for service in service_keys}
        status_counts = {status: 0 for status in status_keys}
        total_orders = 0
        for svc_raw, st_raw, cnt_raw in (
            db.query(models.Order.service_type, models.Order.status, sa_func.count())
            .group_by(models.Order.service_type, models.Order.status)
            .all()
        ):
            cnt = int(cnt_raw or 0)
            total_orders += cnt
            stype = str(svc_raw or "").strip().lower()
            st = str(st_raw or "PENDING").strip().upper()
            if stype in svc_counts:
                svc_counts[stype] += cnt
            if st in status_counts:
                status_counts[st] += cnt

        gift_order_codes = {
            str(r[0] or "").strip().upper()
            for r in db.query(models.GiftLink.order_code).all()
            if r and r[0]
        }

        if request.args.get("view") == "badges":
            # Count legacy gift markers exactly without hydrating finance/traffic fields.
            # Stream small batches instead of materializing all historical orders.
            gift_count = 0
            gift_rows = db.query(
                models.Order.order_id,
                models.Order.partner_status,
                models.Order.target,
                models.Order.username,
                models.Order.uid,
                models.Order.code,
                models.Order.link,
                models.Order.extra_data,
            ).yield_per(200)
            for order in gift_rows:
                if _admin_is_gift_order(order, gift_order_codes, models._parse_order_extra_safe(order)):
                    gift_count += 1
            return jsonify({
                "ok": True,
                "success": True,
                "view": "badges",
                "counts": _admin_badge_counts(db, total_orders, svc_counts, gift_count),
                "status_counts": status_counts,
            })

        paid_statuses = set(models.PAID_STATUSES)
        paid_orders_count = 0
        total_revenue = 0
        today_revenue = 0
        gift_count = 0
        rev_by_type = {service: 0 for service in service_keys}
        by_service = {service: 0 for service in service_keys}
        now_vn = now_gmt7()
        paid_rows = []

        # Chỉ các cột cần cho: đếm quà tặng, doanh thu, và tính lãi/traffic ở dưới.
        order_rows = db.query(
            models.Order.order_id,
            models.Order.service_type,
            models.Order.status,
            models.Order.amount,
            models.Order.created_at,
            models.Order.paid_at,
            models.Order.partner_status,
            models.Order.target,
            models.Order.username,
            models.Order.uid,
            models.Order.code,
            models.Order.link,
            models.Order.cost_amount,
            models.Order.package_id,
            models.Order.package_type,
            models.Order.quantity,
            models.Order.extra_data,
        ).all()

        for o in order_rows:
            oid_up = str(o.order_id or "").strip().upper()
            stype = str(o.service_type or "").strip().lower()
            st = str(o.status or "PENDING").strip().upper()
            amt = int(o.amount or 0)
            ex = models._parse_order_extra_safe(o)
            is_gc_order = oid_up.startswith("GC") or bool(ex.get("is_giftcode"))

            if _admin_is_gift_order(o, gift_order_codes, ex):
                gift_count += 1

            if st not in paid_statuses:
                continue
            paid_rows.append(o)
            if is_gc_order:
                continue
            paid_orders_count += 1
            total_revenue += amt
            if stype in rev_by_type:
                rev_by_type[stype] += amt
                by_service[stype] += 1
            # Same time axis as profit_summary: the day the money arrived.
            if "today" in models._order_profit_periods(o, now_vn):
                today_revenue += amt

        counts = _admin_badge_counts(db, total_orders, svc_counts, gift_count)

        cfg = config_manager.load_config() or {}
        profit_summary = models.get_profit_summary(db, orders=paid_rows, cfg=cfg)
        traffic_month = str(request.args.get("traffic_month") or "").strip() or None
        traffic_summary = models.get_traffic_analytics_summary(
            db,
            orders=paid_rows,
            traffic_month=traffic_month,
        )
        an_cfg = cfg.get("autonhanh") if isinstance(cfg.get("autonhanh"), dict) else {}
        hl_cfg = cfg.get("hotlike_services") if isinstance(cfg.get("hotlike_services"), dict) else {}
        tt_cfg = cfg.get("tangtim") if isinstance(cfg.get("tangtim"), dict) else {}
        mother_threshold = int(hl_cfg.get("balance_alert_threshold") or cfg.get("min_mother_balance") or 2000)
        tangtim_threshold = int(tt_cfg.get("balance_alert_threshold") or cfg.get("min_tangtim_balance") or 50000)
        an_bal = an_cfg.get("last_balance")
        tt_bal = tt_cfg.get("last_balance_vnd")
        an_low = bool(an_bal is not None and int(an_bal) < mother_threshold)
        tt_low = bool(tt_bal is not None and int(tt_bal) < tangtim_threshold)

        return jsonify({
            "ok": True,
            "success": True,
            "total_orders": total_orders,
            "paid_orders_count": paid_orders_count,
            "total_revenue": total_revenue,
            "total_revenue_formatted": format_currency_vnd(total_revenue),
            "today_revenue": today_revenue,
            "today_revenue_formatted": format_currency_vnd(today_revenue),
            "profit_summary": profit_summary,
            "traffic": traffic_summary,
            "low_balance_alert_enabled": cfg.get("low_balance_alert_enabled", True) is not False,
            "mother_balance": {
                "balance": an_bal,
                "threshold": mother_threshold,
                "low_balance": an_low,
                "last_check_time": an_cfg.get("last_check_time"),
            },
            "tangtim_balance": {
                "balance": tt_bal,
                "threshold": tangtim_threshold,
                "low_balance": tt_low,
                "last_check_time": tt_cfg.get("last_check_time"),
            },
            "counts": counts,
            "status_counts": status_counts,
            "rev_by_type": rev_by_type,
            "by_service": by_service,
        })
    except Exception as e:
        _safe_rollback(db)
        current_app.logger.exception("Internal error in admin route: %s", e)
        return jsonify({"ok": False, "success": False, "error": "Lỗi hệ thống nội bộ, vui lòng thử lại sau.", "msg": "Lỗi hệ thống nội bộ, vui lòng thử lại sau."}), 500
    finally:
        db.close()



@admin_bp.route("/api/admin/mother-balance/refresh", methods=["POST"])
@admin_required
def admin_refresh_mother_balance():
    data = safe_json_dict(request)
    partner = safe_str(data.get("partner") or "autonhanh", max_len=32).lower() or "autonhanh"
    cfg = config_manager.load_config() or {}
    cfg_changed = False

    if "min_mother_balance" in data or "balance_alert_threshold" in data:
        raw_t = data.get("min_mother_balance") if "min_mother_balance" in data else data.get("balance_alert_threshold")
        ok_t, new_threshold, err_t = parse_strict_int_bounded(raw_t, min_v=0, max_v=500_000_000, label="Ngưỡng cảnh báo AutoNhanh")
        if not ok_t:
            return jsonify({"ok": False, "success": False, "error": err_t}), 400
        cfg["min_mother_balance"] = new_threshold
        cfg.setdefault("hotlike_services", {})["balance_alert_threshold"] = new_threshold
        cfg_changed = True

    if "min_tangtim_balance" in data or "tangtim_balance_threshold" in data:
        raw_tt = data.get("min_tangtim_balance") if "min_tangtim_balance" in data else data.get("tangtim_balance_threshold")
        ok_tt, new_tt_thresh, err_tt = parse_strict_int_bounded(raw_tt, min_v=0, max_v=500_000_000, label="Ngưỡng cảnh báo TangTim")
        if not ok_tt:
            return jsonify({"ok": False, "success": False, "error": err_tt}), 400
        cfg["min_tangtim_balance"] = new_tt_thresh
        cfg.setdefault("tangtim", {})["balance_alert_threshold"] = new_tt_thresh
        cfg_changed = True

    if "low_balance_alert_enabled" in data:
        cfg["low_balance_alert_enabled"] = bool(data.get("low_balance_alert_enabled"))
        cfg_changed = True

    if cfg_changed:
        config_manager.save_config(cfg)
        _invalidate_catalog_cache_safe()

    if partner == "tangtim":
        from services.partners import fetch_tangtim_balance_and_alert
        res = fetch_tangtim_balance_and_alert(force=True)
    else:
        from services.partners import fetch_mother_balance_and_alert
        res = fetch_mother_balance_and_alert(force=True)
    status_code = 200 if res.get("ok") else 502
    return jsonify({
        "ok": res.get("ok", False),
        "success": res.get("ok", False),
        "min_mother_balance": int(cfg.get("min_mother_balance") or 50000),
        "min_tangtim_balance": int(cfg.get("min_tangtim_balance") or (cfg.get("tangtim") or {}).get("balance_alert_threshold") or 50000),
        "low_balance_alert_enabled": cfg.get("low_balance_alert_enabled", True) is not False,
        **res,
    }), status_code


def _load_admin_cfg():
    cfg = None
    try:
        import app as app_module
        loader = getattr(app_module, "load_config", None)
        if callable(loader):
            cfg = loader()
    except Exception:
        cfg = None
    if not isinstance(cfg, dict):
        try:
            cfg = config_manager.load_config()
        except Exception:
            cfg = None
    return deepcopy(cfg) if isinstance(cfg, dict) else {}


def _save_admin_cfg(cfg):
    res = None
    try:
        import app as app_module
        saver = getattr(app_module, "save_config", None)
        if callable(saver):
            res = saver(cfg)
        else:
            res = config_manager.save_config(cfg)
    except Exception:
        res = config_manager.save_config(cfg)
    _invalidate_catalog_cache_safe()
    return res


def _build_margin_guard_payload(cfg: dict) -> dict:
    defaults = {
        "enabled": True,
        "min_margin_pct": 20,
        "action_mode": "auto_raise",
        "round_step": 500,
    }
    cur_mg = cfg.get("margin_guard") if isinstance(cfg.get("margin_guard"), dict) else {}
    return {**defaults, **cur_mg}


@admin_bp.route("/api/admin/margin-guard", methods=["GET", "POST"])
@admin_bp.route("/api/admin/config/margin-guard", methods=["GET", "POST"])
@admin_required
def admin_margin_guard_config():
    defaults = {
        "enabled": True,
        "min_margin_pct": 20,
        "action_mode": "auto_raise",
        "round_step": 500,
    }
    cfg = _load_admin_cfg()
    cur_mg = cfg.get("margin_guard") if isinstance(cfg.get("margin_guard"), dict) else {}

    if request.method == "GET":
        # Đọc thuần cấu hình từ DB/cache (< 50ms), tuyệt đối không gọi autonhanh.com khi GET.
        # Kết nối sang AutoNhanh chỉ chạy khi Admin bấm POST /api/admin/margin-guard/run.
        mg = _build_margin_guard_payload(cfg)
        res_mg = jsonify({
            "ok": True,
            "success": True,
            "margin_guard": mg,
            "config": mg,
            **mg,
        })
        res_mg.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        return res_mg

    data = safe_json_dict(request)
    src = data.get("margin_guard") if isinstance(data.get("margin_guard"), dict) else data

    if "enabled" in src:
        raw_enabled = src.get("enabled")
        if isinstance(raw_enabled, str):
            enabled = raw_enabled.strip().lower() not in ("false", "0", "no", "off", "")
        else:
            enabled = bool(raw_enabled)
    else:
        enabled = bool(cur_mg.get("enabled", defaults["enabled"]))

    raw_pct = src.get("min_margin_pct", cur_mg.get("min_margin_pct", defaults["min_margin_pct"]))
    if isinstance(raw_pct, bool):
        return jsonify({"ok": False, "success": False, "error": "Tỷ lệ lãi tối thiểu không hợp lệ."}), 400
    try:
        min_margin_pct = float(raw_pct)
        if not math.isfinite(min_margin_pct) or min_margin_pct < 0 or min_margin_pct > 500:
            raise ValueError("out of range")
        if min_margin_pct.is_integer():
            min_margin_pct = int(min_margin_pct)
    except (TypeError, ValueError):
        return jsonify({"ok": False, "success": False, "error": "Tỷ lệ lãi tối thiểu phải nằm trong khoảng [0, 500]."}), 400

    raw_mode = str(src.get("action_mode", cur_mg.get("action_mode", defaults["action_mode"])) or "").strip().lower()
    if raw_mode not in ("auto_raise", "auto_pause"):
        return jsonify({"ok": False, "success": False, "error": "Chế độ xử lý không hợp lệ."}), 400

    raw_step = src.get("round_step", cur_mg.get("round_step", defaults["round_step"]))
    ok_step, round_step, step_err = parse_strict_int_bounded(raw_step, min_v=100, max_v=1_000_000, label="Bước làm tròn")
    if not ok_step:
        return jsonify({"ok": False, "success": False, "error": "Bước làm tròn phải là số nguyên từ 100 đến 1.000.000."}), 400

    new_mg = {
        "enabled": enabled,
        "min_margin_pct": min_margin_pct,
        "action_mode": raw_mode,
        "round_step": round_step,
    }
    cfg["margin_guard"] = new_mg
    _save_admin_cfg(cfg)
    return jsonify({
        "ok": True,
        "success": True,
        "msg": "Đã lưu cấu hình Chống lỗ ngược thành công!",
        "margin_guard": new_mg,
        "config": new_mg,
        **new_mg,
    })


@admin_bp.route("/api/admin/margin-guard/run", methods=["POST"])
@admin_required
def admin_margin_guard_run():
    cfg = _load_admin_cfg()
    data = safe_json_dict(request)
    hl_cfg = cfg.get("hotlike_services") if isinstance(cfg.get("hotlike_services"), dict) else {}

    from services.partners import _resolve_hotlike_mother_cost, enforce_hotlike_margin_guard

    mother_prices = {}
    for svc_key, svc_cfg in hl_cfg.items():
        if isinstance(svc_cfg, dict):
            cost = _resolve_hotlike_mother_cost(svc_cfg)
            if cost > 0:
                mother_prices[svc_key] = cost

    payload_prices = data.get("mother_prices")
    if isinstance(payload_prices, dict):
        for k, v in payload_prices.items():
            try:
                iv = int(v)
                if iv > 0:
                    mother_prices[str(k)] = iv
            except (TypeError, ValueError):
                continue

    run_cfg = deepcopy(cfg)
    mg = run_cfg.get("margin_guard")
    if not isinstance(mg, dict):
        mg = {
            "enabled": True,
            "min_margin_pct": 20,
            "action_mode": "auto_raise",
            "round_step": 500,
        }
    else:
        mg = {**mg, "enabled": True}
    run_cfg["margin_guard"] = mg

    guard_res = enforce_hotlike_margin_guard(mother_prices, cfg=run_cfg)
    if not isinstance(guard_res, dict):
        guard_res = {}

    if isinstance(run_cfg.get("hotlike_services"), dict):
        cfg["hotlike_services"] = run_cfg["hotlike_services"]
    _save_admin_cfg(cfg)

    results = guard_res.get("results") if isinstance(guard_res.get("results"), dict) else {}
    adjusted = []
    paused = []
    for svc_key, item in results.items():
        if not isinstance(item, dict) or not item.get("triggered"):
            continue
        entry = {
            "service": svc_key,
            "sale_price": item.get("sale_price"),
            "paused": bool(item.get("paused")),
            "reason": item.get("reason", ""),
        }
        if item.get("paused"):
            paused.append(entry)
        else:
            adjusted.append(entry)

    alerts = guard_res.get("alerts") if isinstance(guard_res.get("alerts"), list) else []
    triggered_count = guard_res.get("triggered_count")
    if triggered_count is None:
        triggered_count = len(adjusted) + len(paused)
    triggered_count = int(triggered_count)

    return jsonify({
        "ok": True,
        "success": True,
        "msg": f"Đã kiểm tra Chống lỗ ngược ({triggered_count} gói chạm ngưỡng)." if triggered_count else "Tất cả gói đang ở mức lãi an toàn.",
        "triggered_count": triggered_count,
        "adjusted": adjusted,
        "paused": paused,
        "alerts": alerts,
        "results": results,
        "result": {
            "updated": triggered_count > 0,
            "triggered_count": triggered_count,
            "results": results,
        },
    })


def _invalidate_catalog_cache_safe() -> None:
    """Immediately invalidate catalog RAM & catalog_version caches (services.partners + app fallback)."""
    called_partner_inv = False
    try:
        from services.partners import invalidate_catalog_cache
        if callable(invalidate_catalog_cache):
            invalidate_catalog_cache()
            called_partner_inv = True
    except Exception:
        pass
    try:
        import app as app_mod
        inv = getattr(app_mod, "invalidate_runtime_caches", None)
        if callable(inv):
            inv()
        elif not called_partner_inv:
            lock = getattr(app_mod, "_RAM_CACHE_LOCK", None)
            cache_dict = getattr(app_mod, "_RAM_CACHE", None)
            if isinstance(cache_dict, dict):
                if lock is not None:
                    with lock:
                        cache_dict.clear()
                else:
                    cache_dict.clear()
            if hasattr(app_mod, "_config_cache_mem"):
                app_mod._config_cache_mem = None
            if hasattr(app_mod, "_config_cache_ts"):
                app_mod._config_cache_ts = 0
    except Exception:
        pass
    try:
        import routes.orders as orders_routes
        status_cache = getattr(orders_routes, "_STATUS_CACHE", None)
        if isinstance(status_cache, dict):
            status_cache["ts"] = 0.0
            status_cache["data"] = None
    except Exception:
        pass


def _invalidate_runtime_caches_safe():
    """Best-effort RAM cache invalidation so customers & workers see updated catalog/voucher/leaderboard state immediately."""
    try:
        from routes.orders import invalidate_leaderboard_cache
        invalidate_leaderboard_cache()
    except Exception:
        pass
    _invalidate_catalog_cache_safe()


def _parse_strict_admin_int(raw_amount, min_val: int = 1, max_val: int = 500_000_000):
    """Strictly parse bounded positive integer VNĐ amount, rejecting bool/NaN/inf/huge ints/decimals/negatives/non-numeric strings."""
    if isinstance(raw_amount, bool) or raw_amount is None:
        return False, 0, "Số tiền voucher không hợp lệ."
    if isinstance(raw_amount, float):
        if not math.isfinite(raw_amount) or not raw_amount.is_integer():
            return False, 0, "Số tiền voucher phải là số nguyên VNĐ."
        val = int(raw_amount)
    elif isinstance(raw_amount, int):
        val = int(raw_amount)
    elif isinstance(raw_amount, str):
        s = raw_amount.strip()
        if not s or not s.lstrip("+").isdigit() or s.startswith("-") or len(s.lstrip("+")) > 15:
            return False, 0, "Số tiền voucher phải là số nguyên dương hợp lệ."
        val = int(s)
    else:
        return False, 0, "Số tiền voucher không hợp lệ."

    if val <= 0:
        return False, 0, "Số tiền voucher phải lớn hơn 0."
    if val < min_val:
        return False, 0, f"Số tiền cộng thêm tối thiểu là {format_currency_vnd(min_val)}."
    if val > max_val:
        return False, 0, f"Số tiền voucher vượt quá giới hạn tối đa ({format_currency_vnd(max_val)})."
    return True, val, ""


def _build_topup_success_msg(code: str, added: int, voucher: dict, reactivated: bool) -> str:
    rem_amt = int((voucher or {}).get("remaining_amount", (voucher or {}).get("amount", 0)) or 0)
    init_amt = int((voucher or {}).get("initial_amount", rem_amt) or rem_amt)
    base = (
        f"Đã cộng thêm +{format_currency_vnd(added)} vào mã {code} "
        f"(Số dư mới: {format_currency_vnd(rem_amt)} / {format_currency_vnd(init_amt)})."
    )
    if reactivated:
        base += " Mã đã tự động kích hoạt lại sang Khả dụng!"
    return base


@admin_bp.route("/api/admin/refund-vouchers", methods=["GET"])
@admin_required
def admin_list_refund_vouchers():
    status = str(request.args.get("status", "ALL") or "ALL").strip()
    q = str(request.args.get("q", "") or "").strip()
    res = models.list_refund_vouchers(None, status=status, query_str=q)
    if not isinstance(res, dict):
        res = {"items": res or []}
    return jsonify({"ok": True, "success": True, **_json_safe(res)})


@admin_bp.route("/api/admin/refund-vouchers", methods=["POST"])
@admin_required
def admin_create_refund_voucher():
    data = safe_json_dict(request)
    ok_amt, amount, amt_err = _parse_strict_admin_int(data.get("amount"), min_val=1)
    if not ok_amt:
        return jsonify({"ok": False, "success": False, "error": amt_err, "msg": amt_err}), 400

    code = safe_str(data.get("code"), max_len=64).upper() or None
    order_code = safe_str(data.get("order_code") or data.get("order_id"), max_len=64) or None
    bound_target = safe_str(data.get("bound_target"), max_len=256) or None
    note = safe_str(data.get("note"), max_len=255) or None
    topup_if_exists = bool(data.get("topup_if_exists"))

    if code and topup_if_exists:
        existing = models.get_refund_voucher_by_code(None, code)
        if existing:
            if amount < 1000:
                err_min = "Số tiền cộng thêm vào mã đã tồn tại tối thiểu là 1.000đ."
                return jsonify({"ok": False, "success": False, "error": err_min, "msg": err_min}), 400
            tp_res = models.topup_refund_voucher(None, code, amount, note=note)
            if not tp_res.get("ok"):
                err_msg = str(tp_res.get("error") or "Không thể cộng tiền vào mã voucher.")
                return jsonify({"ok": False, "success": False, "error": err_msg, "msg": err_msg}), int(tp_res.get("status_code") or 400)
            _invalidate_runtime_caches_safe()
            voucher = tp_res.get("voucher") or {}
            stats = (models.list_refund_vouchers(None, status="ALL") or {}).get("stats")
            msg = _build_topup_success_msg(
                str(voucher.get("code") or code),
                amount,
                voucher,
                bool(tp_res.get("reactivated")),
            )
            return jsonify({
                "ok": True,
                "success": True,
                "topped_up": True,
                "added_amount": amount,
                "reactivated": bool(tp_res.get("reactivated")),
                "code": voucher.get("code") or code,
                "voucher": _json_safe(voucher),
                "stats": _json_safe(stats),
                "msg": msg,
            }), 200

    try:
        res = models.create_refund_voucher_manual(
            None,
            amount=amount,
            code=code,
            order_code=order_code,
            bound_target=bound_target,
            note=note,
        )
    except Exception as exc:
        msg = str(exc) or "Không thể tạo voucher hoàn tiền."
        low = msg.lower()
        if (
            getattr(exc, "status_code", None) == 409
            or "unique" in low
            or "duplicate" in low
            or "already exists" in low
            or "trùng" in low
            or "tồn tại" in low
            or "conflict" in low
        ):
            existing_v = models.get_refund_voucher_by_code(None, code) if code else None
            return jsonify({
                "ok": False,
                "success": False,
                "duplicate": True,
                "existing_voucher": _json_safe(existing_v) if existing_v else None,
                "error": msg,
                "msg": msg,
            }), 409
        if getattr(exc, "status_code", None) == 400 or "invalid" in low or "không hợp lệ" in low:
            return jsonify({"ok": False, "success": False, "error": msg, "msg": msg}), 400
        return jsonify({"ok": False, "success": False, "error": msg, "msg": msg}), 500

    if isinstance(res, dict) and (res.get("ok") is False or res.get("error")):
        err_msg = str(res.get("error") or "Không thể tạo voucher hoàn tiền.")
        low = err_msg.lower()
        sc = res.get("status_code")
        is_dup = bool(res.get("duplicate") or res.get("conflict") or "trùng" in low or "tồn tại" in low or "duplicate" in low or "exists" in low)
        if not isinstance(sc, int):
            sc = 409 if is_dup else 400
        existing_v = models.get_refund_voucher_by_code(None, code) if (is_dup and code) else None
        return jsonify({
            "ok": False,
            "success": False,
            "duplicate": is_dup,
            "existing_voucher": _json_safe(existing_v) if existing_v else None,
            "error": err_msg,
            "msg": err_msg,
        }), sc

    _invalidate_runtime_caches_safe()
    voucher = res.get("voucher") if isinstance(res, dict) and isinstance(res.get("voucher"), dict) else res
    return jsonify({
        "ok": True,
        "success": True,
        "voucher": _json_safe(voucher),
    }), 201


@admin_bp.route("/api/admin/refund-vouchers/<code>/topup", methods=["POST"])
@admin_required
def admin_topup_refund_voucher(code):
    clean_code = str(code or "").strip().upper()
    if not clean_code:
        return jsonify({"ok": False, "success": False, "error": "Thiếu mã voucher.", "msg": "Thiếu mã voucher."}), 400

    data = safe_json_dict(request)
    ok_amt, added, amt_err = _parse_strict_admin_int(data.get("amount"), min_val=1000)
    if not ok_amt:
        return jsonify({"ok": False, "success": False, "error": amt_err, "msg": amt_err}), 400

    note = safe_str(data.get("note"), max_len=255) or None
    res = models.topup_refund_voucher(None, clean_code, added, note=note)
    if not isinstance(res, dict) or not res.get("ok"):
        err_msg = str((res or {}).get("error") or "Không thể cộng tiền vào voucher.")
        sc = int((res or {}).get("status_code") or 400)
        return jsonify({"ok": False, "success": False, "error": err_msg, "msg": err_msg}), sc

    _invalidate_runtime_caches_safe()
    voucher = res.get("voucher") or {}
    stats = (models.list_refund_vouchers(None, status="ALL") or {}).get("stats")
    msg = _build_topup_success_msg(
        str(voucher.get("code") or clean_code),
        added,
        voucher,
        bool(res.get("reactivated")),
    )
    return jsonify({
        "ok": True,
        "success": True,
        "code": voucher.get("code") or clean_code,
        "added_amount": added,
        "previous_remaining": res.get("previous_remaining"),
        "previous_initial": res.get("previous_initial"),
        "previous_status": res.get("previous_status"),
        "reactivated": bool(res.get("reactivated")),
        "voucher": _json_safe(voucher),
        "stats": _json_safe(stats),
        "msg": msg,
    }), 200


@admin_bp.route("/api/admin/refund-vouchers/<code>/revoke", methods=["POST"])
@admin_required
def admin_revoke_refund_voucher(code):
    clean_code = str(code or "").strip()
    if not clean_code:
        return jsonify({"ok": False, "success": False, "error": "Thiếu mã voucher."}), 400
    res = models.revoke_refund_voucher(None, clean_code)
    if not isinstance(res, dict):
        res = {"ok": bool(res)}
    status_code = res.get("status_code")
    if not isinstance(status_code, int):
        if res.get("ok", True):
            status_code = 200
        else:
            err_low = str(res.get("error") or "").lower()
            if "không tìm thấy" in err_low or "not found" in err_low:
                status_code = 404
            elif "đã" in err_low or "conflict" in err_low or "used" in err_low or "revoked" in err_low:
                status_code = 409
            else:
                status_code = 400
    if status_code == 200:
        _invalidate_runtime_caches_safe()
    payload = {
        "ok": bool(res.get("ok", status_code == 200)),
        "success": bool(res.get("success", res.get("ok", status_code == 200))),
        **_json_safe(res),
    }
    return jsonify(payload), status_code


def _parse_force_flag(data=None) -> bool:
    raw = None
    if isinstance(data, dict) and "force" in data:
        raw = data.get("force")
    if raw is None:
        raw = request.args.get("force")
    if isinstance(raw, bool):
        return raw
    if isinstance(raw, (int, float)):
        return bool(raw)
    if isinstance(raw, str):
        return raw.strip().lower() in ("1", "true", "yes", "on")
    return False


@admin_bp.route("/api/admin/refund-vouchers/batch-delete", methods=["POST"])
@admin_required
def admin_batch_delete_refund_vouchers():
    data = safe_json_dict(request)
    mode = safe_str(data.get("mode"), max_len=32).lower()
    codes = data.get("codes")
    force = _parse_force_flag(data)

    res = models.batch_delete_refund_vouchers(None, codes=codes, force=force, mode=mode)
    if not isinstance(res, dict):
        res = {"ok": False, "status_code": 500, "error": "Lỗi xử lý xóa hàng loạt voucher."}

    status_code = int(res.get("status_code") or (200 if res.get("ok") else 400))
    if not res.get("ok"):
        err_msg = str(res.get("error") or res.get("msg") or "Không thể xóa danh sách mã hoàn tiền.")
        return jsonify({
            "ok": False,
            "success": False,
            **_json_safe(res),
            "error": err_msg,
            "msg": err_msg,
        }), status_code

    _invalidate_runtime_caches_safe()
    stats = (models.list_refund_vouchers(None, status="ALL") or {}).get("stats")
    return jsonify({
        "ok": True,
        "success": True,
        **_json_safe(res),
        "stats": _json_safe(stats),
    }), 200


@admin_bp.route("/api/admin/refund-vouchers/<code>", methods=["DELETE"])
@admin_bp.route("/api/admin/refund-vouchers/<code>/delete", methods=["POST"])
@admin_required
def admin_delete_refund_voucher(code):
    clean_code = str(code or "").strip().upper()
    if not clean_code:
        return jsonify({
            "ok": False,
            "success": False,
            "error": "Không tìm thấy mã hoàn tiền.",
            "msg": "Không tìm thấy mã hoàn tiền.",
        }), 404

    data = safe_json_dict(request)
    force = _parse_force_flag(data)

    res = models.delete_refund_voucher(None, clean_code, force=force)
    if not isinstance(res, dict):
        res = {"ok": False, "status_code": 500, "error": "Không thể xóa mã hoàn tiền."}

    status_code = int(res.get("status_code") or (200 if res.get("ok") else 400))
    if not res.get("ok"):
        err_msg = str(res.get("error") or res.get("msg") or "Không thể xóa mã hoàn tiền.")
        return jsonify({
            "ok": False,
            "success": False,
            **_json_safe(res),
            "error": err_msg,
            "msg": err_msg,
        }), status_code

    _invalidate_runtime_caches_safe()
    stats = (models.list_refund_vouchers(None, status="ALL") or {}).get("stats")
    return jsonify({
        "ok": True,
        "success": True,
        **_json_safe(res),
        "stats": _json_safe(stats),
    }), 200


_EXCEL_TEXT_DIGITS_RE = re.compile(r"^\d{8,32}$")


def _format_csv_excel_text(val) -> str:
    """
    Format Zalo phones (leading '0') and long numeric UIDs/bank IDs (>=11 digits)
    so Excel keeps exact digits without stripping leading zeros or converting to 4.30E+15,
    while preserving strict CSV formula injection defense for all non-numeric strings.
    """
    if val is None:
        return ""
    raw = str(val).strip()
    if not raw:
        return ""
    if _EXCEL_TEXT_DIGITS_RE.fullmatch(raw) and (raw.startswith("0") or len(raw) >= 11):
        return f'="{raw}"'
    return str(sanitize_csv_cell(raw))


def build_orders_csv_bytes() -> tuple[str, bytes]:
    """Build UTF-8 BOM CSV export of all orders for Web Admin & Telegram Bot (sanitized against CSV formula injection)."""
    db = models.SessionLocal()
    try:
        orders = db.query(models.Order).order_by(models.Order.created_at.desc()).all()
        output = io.StringIO()
        writer = csv.writer(output, delimiter=",", quoting=csv.QUOTE_MINIMAL)
        writer.writerow(["Mã Đơn", "Dịch Vụ", "Tên Gói", "Số Tiền", "Trạng Thái", "Zalo", "Username/Code", "Mã GD Bank", "Thời Gian"])

        for o in orders:
            target_val = o.username or o.uid or o.code or o.link or o.target or ""
            writer.writerow([
                sanitize_csv_cell(o.order_id),
                sanitize_csv_cell(o.service_type),
                sanitize_csv_cell(o.package_name),
                sanitize_csv_cell(o.amount),
                sanitize_csv_cell(o.status),
                _format_csv_excel_text(o.zalo or ""),
                _format_csv_excel_text(target_val),
                _format_csv_excel_text(o.bank_trans_id or ""),
                sanitize_csv_cell(format_datetime_vn(o.created_at) or ""),
            ])

        filename = f"dth_orders_{now_gmt7().strftime('%Y%m%d_%H%M%S')}.csv"
        return filename, output.getvalue().encode("utf-8-sig")
    except Exception:
        _safe_rollback(db)
        raise
    finally:
        db.close()


@admin_bp.route("/api/admin/export-csv", methods=["GET"])
@admin_required
def export_orders_csv():
    filename, csv_bytes = build_orders_csv_bytes()
    response = Response(csv_bytes, content_type="text/csv; charset=utf-8")
    response.headers["Content-Disposition"] = f'attachment; filename="{filename}"'
    response.headers["Cache-Control"] = "private, no-store, no-cache, must-revalidate, max-age=0"
    return response



_UNMATCHED_SERVICE_LABELS_VI = {
    "chungsuc": "Chung Sức",
    "hotlike": "Tăng Hot",
    "locket": "Locket Gold",
    "mxh": "Tương tác MXH",
    "premium": "Chợ Premium",
    "cart": "Giỏ hàng",
}


def _parse_bool_flag_admin(val, default: bool = False) -> bool:
    if val is None:
        return default
    if isinstance(val, bool):
        return val
    if isinstance(val, (int, float)):
        return bool(val)
    if isinstance(val, str):
        s = val.strip().lower()
        if s in ("1", "true", "yes", "on"):
            return True
        if s in ("0", "false", "no", "off", ""):
            return False
    return default


def _to_vn_dt_safe(dt_val):
    if dt_val is None:
        return None
    if isinstance(dt_val, datetime):
        return dt_val.astimezone(models.VN_TZ) if dt_val.tzinfo is not None else dt_val.replace(tzinfo=models.VN_TZ)
    return None


def _build_unmatched_candidate_pool(db, min_tx_dt=None, max_tx_dt=None) -> list[dict]:
    """
    Build the candidate pool (standalone orders + grouped CART batches in PENDING/EXPIRED/PARTIAL_PAID)
    using ONE single DB query (zero N+1):
    - Filters within the ±72h window around unmatched transaction timestamps (plus timezone margin in SQL).
    - Prioritizes active PENDING/PARTIAL_PAID orders ahead of EXPIRED orders so legacy expired rows
      can never evict real active orders.
    """
    from sqlalchemy import case as sa_case

    q = db.query(models.Order).filter(
        models.Order.status.in_(["PENDING", "EXPIRED", "PARTIAL_PAID"])
    )
    if min_tx_dt is not None and max_tx_dt is not None:
        # 80h SQL buffer absorbs any naive-vs-aware SQLite offset; exact ±72h is enforced in Python per tx
        win_start = min_tx_dt - timedelta(hours=80)
        win_end = max_tx_dt + timedelta(hours=80)
        q = q.filter(
            models.Order.created_at >= win_start,
            models.Order.created_at <= win_end,
        )

    status_priority = sa_case(
        (models.Order.status.in_(["PENDING", "PARTIAL_PAID"]), 0),
        else_=1,
    )
    raw_orders = (
        q.order_by(status_priority.asc(), models.Order.created_at.desc())
        .limit(2000)
        .all()
    )
    if not raw_orders:
        return []

    cart_groups: dict[str, list] = {}
    pool: list[dict] = []

    for o in raw_orders:
        oid_up = str(getattr(o, "order_id", "") or "").strip().upper()
        if not oid_up or oid_up.startswith("GC"):
            continue
        if hasattr(o, "get_extra") and o.get_extra("is_giftcode"):
            continue

        bcode = str(getattr(o, "batch_code", None) or "").strip().upper()
        if not bcode and oid_up.startswith("CART") and "-" in oid_up:
            bcode = oid_up.rsplit("-", 1)[0].strip().upper()
        if bcode:
            cart_groups.setdefault(bcode, []).append(o)
            continue

        st = str(getattr(o, "status", "PENDING") or "PENDING").strip().upper()
        base_amt = max(0, int(getattr(o, "amount", 0) or 0))
        req_amt = base_amt
        if st == "PARTIAL_PAID" and hasattr(o, "get_extra"):
            prev_paid = max(0, int(o.get_extra("partial_paid_total") or 0))
            if 0 < prev_paid < base_amt:
                req_amt = base_amt - prev_paid
        if req_amt <= 0:
            continue

        stype = str(getattr(o, "service_type", "") or "").strip().lower()
        svc_label = _UNMATCHED_SERVICE_LABELS_VI.get(stype, stype.upper() or "Dịch vụ")
        created_vn = _to_vn_dt_safe(getattr(o, "created_at", None))
        pool.append({
            "order_id": oid_up,
            "is_cart": False,
            "amount": req_amt,
            "zalo": str(getattr(o, "zalo", "") or ""),
            "service_label": svc_label,
            "status": st,
            "created_at": format_datetime_vn(created_vn) if created_vn else "",
            "child_count": 1,
            "_dt": created_vn,
        })

    for bcode, children in cart_groups.items():
        if not children:
            continue
        children.sort(key=lambda c: (_to_vn_dt_safe(getattr(c, "created_at", None)) or now_gmt7(), str(c.order_id or "")))
        first_c = children[0]
        batch_total = sum(max(0, int(getattr(c, "amount", 0) or 0)) for c in children)
        statuses = {str(getattr(c, "status", "PENDING") or "PENDING").strip().upper() for c in children}
        batch_st = "PARTIAL_PAID" if "PARTIAL_PAID" in statuses else ("PENDING" if "PENDING" in statuses else "EXPIRED")
        req_amt = batch_total
        if batch_st == "PARTIAL_PAID" and hasattr(first_c, "get_extra"):
            prev_batch_paid = max(0, int(first_c.get_extra("batch_partial_paid_total") or 0))
            if 0 < prev_batch_paid < batch_total:
                req_amt = batch_total - prev_batch_paid
        if req_amt <= 0:
            continue

        created_vn = _to_vn_dt_safe(getattr(first_c, "created_at", None))
        pool.append({
            "order_id": bcode,
            "is_cart": True,
            "amount": req_amt,
            "zalo": str(getattr(first_c, "zalo", "") or ""),
            "service_label": f"Giỏ hàng ({len(children)} món)",
            "status": batch_st,
            "created_at": format_datetime_vn(created_vn) if created_vn else "",
            "child_count": len(children),
            "_dt": created_vn,
        })

    return pool


def _match_candidates_for_tx(tx_row, pool: list[dict], max_items: int = 3) -> list[dict]:
    """Select up to `max_items` suggested orders within ±72h of tx_time (exact amount first, then closest amount)."""
    if not pool:
        return []
    tx_amt = max(0, int(getattr(tx_row, "amount", 0) or 0))
    tx_dt = _to_vn_dt_safe(getattr(tx_row, "trans_time", None)) or now_gmt7()
    desc_up = re.sub(r"[^A-Z0-9]", "", str(getattr(tx_row, "description", "") or "").upper())

    window_sec = 72 * 3600
    exact_list = []
    near_list = []
    max_near_diff = max(20_000, int(tx_amt * 0.5)) if tx_amt > 0 else 50_000

    for entry in pool:
        ord_dt = entry.get("_dt")
        time_diff = abs((ord_dt - tx_dt).total_seconds()) if ord_dt is not None else 0.0
        if ord_dt is not None and time_diff > window_sec:
            continue

        oid = entry["order_id"]
        amt = int(entry["amount"] or 0)
        amt_diff = abs(amt - tx_amt)
        is_exact = bool(tx_amt > 0 and amt == tx_amt)
        mentioned_in_desc = bool(oid and len(oid) >= 5 and oid in desc_up)
        status_rank = 0 if entry["status"] in ("PENDING", "PARTIAL_PAID") else 1

        if is_exact:
            exact_list.append(((0 if mentioned_in_desc else 1, time_diff, status_rank), entry, True))
        elif mentioned_in_desc or (tx_amt > 0 and (amt_diff <= max_near_diff or (tx_amt < amt <= tx_amt * 3))):
            near_list.append(((0 if mentioned_in_desc else 1, amt_diff, time_diff, status_rank), entry, False))

    exact_list.sort(key=lambda x: x[0])
    near_list.sort(key=lambda x: x[0])

    selected = (exact_list + near_list)[:max_items]
    out = []
    for _, entry, is_exact in selected:
        out.append({
            "order_id": entry["order_id"],
            "is_cart": bool(entry["is_cart"]),
            "amount": int(entry["amount"]),
            "zalo": entry["zalo"],
            "service_label": entry["service_label"],
            "status": entry["status"],
            "created_at": entry["created_at"],
            "exact_amount_match": bool(is_exact),
            "child_count": int(entry["child_count"]),
        })
    return out


_TX_STATUS_GROUPS = ("UNMATCHED", "MATCHED", "IGNORED")


def _tx_status_group(status) -> str:
    st_up = str(status or "PENDING").strip().upper()
    return st_up if st_up in ("MATCHED", "IGNORED") else "UNMATCHED"


def _cashflow_filter_from_request() -> dict:
    """date_from / date_to (YYYY-MM-DD, Vietnam days) and q, shared by both cashflow lists."""
    def _day(name):
        try:
            return datetime.strptime(str(request.args.get(name) or "").strip()[:10], "%Y-%m-%d").date()
        except ValueError:
            return None

    out = {"date_from": _day("date_from"), "date_to": _day("date_to"), "q": safe_str(request.args.get("q"), max_len=120).lower()}
    out["active"] = bool(out["date_from"] or out["date_to"] or out["q"])
    return out


def _parse_iso_day(raw):
    try:
        return datetime.strptime(str(raw or "").strip(), "%Y-%m-%d").date()
    except ValueError:
        return None


def _cashflow_time_window(query, column, tx_filter):
    """Coarse SQL bound (one spare day each side for time zones); _cashflow_filter_matches() is exact."""
    if tx_filter["date_from"]:
        query = query.filter(column >= datetime.combine(tx_filter["date_from"] - timedelta(days=1), datetime.min.time()))
    if tx_filter["date_to"]:
        query = query.filter(column < datetime.combine(tx_filter["date_to"] + timedelta(days=2), datetime.min.time()))
    return query


def _cashflow_filter_matches(tx_filter, when, trans_id, amount, *texts) -> bool:
    if tx_filter["date_from"] or tx_filter["date_to"]:
        dt_vn = _to_vn_dt_safe(when)
        if dt_vn is None:
            return False
        if tx_filter["date_from"] and dt_vn.date() < tx_filter["date_from"]:
            return False
        if tx_filter["date_to"] and dt_vn.date() > tx_filter["date_to"]:
            return False
    if tx_filter["q"]:
        parts = [trans_id, amount, format_currency_vnd(int(amount or 0)), *texts]
        return tx_filter["q"] in " ".join(str(p or "") for p in parts).lower()
    return True


@admin_bp.route("/api/admin/unmatched-transactions", methods=["GET"])
@admin_required
def get_unmatched_transactions():
    """
    Lấy danh sách các giao dịch ngân hàng/ZaloPay chưa khớp lệnh:
    - Hỗ trợ `?live_scan=1` gọi đồng bộ ngân hàng (tôn trọng cooldown 12s).
    - Tự động dọn giao dịch nhiễu nội bộ/tiền ra trước khi truy vấn.
    - Trả đầy đủ bộ đếm chuẩn toàn DB + gợi ý `candidate_orders` (1 query duy nhất, 0 N+1).
    """
    from sqlalchemy import func as sa_func
    import services.bank as bank_svc

    live_scan = _parse_bool_flag_admin(request.args.get("live_scan"), default=False)
    force_scan = _parse_bool_flag_admin(request.args.get("force"), default=False)
    scan_result = None
    if live_scan:
        try:
            scan_result = bank_svc.fetch_and_sync_zalopay_bank(force=force_scan)
        except Exception as scan_err:
            scan_result = {"ok": False, "success": False, "status": "error", "error": str(scan_err), "msg": str(scan_err)}
        if isinstance(scan_result, dict):
            st_scan = str(scan_result.get("status") or "").strip().lower()
            if "ok" not in scan_result:
                scan_result["ok"] = st_scan in ("success", "skipped")
            if "success" not in scan_result:
                scan_result["success"] = scan_result["ok"]

    db = models.SessionLocal()
    try:
        purged_noise = {"deleted": 0, "internal_sweep": 0, "outgoing_transfer": 0, "ignored_deleted": 0}
        purge_fn = getattr(models, "purge_noise_unmatched_transactions", None)
        if callable(purge_fn):
            try:
                purged_noise = purge_fn(db, include_ignored=False) or purged_noise
            except Exception:
                db.rollback()

        # Full-DB status counts via 1 grouped SQL query (PostgreSQL pg8000 42803 safe: 0 bind params in SELECT/GROUP BY)
        unmatched_count = 0
        matched_count = 0
        ignored_count = 0
        count_rows = (
            db.query(
                models.UnmatchedTransaction.status,
                sa_func.count(models.UnmatchedTransaction.id),
            )
            .group_by(models.UnmatchedTransaction.status)
            .all()
        )
        for st_val, cnt_val in count_rows:
            cnt = int(cnt_val or 0)
            st_up = str(st_val or "PENDING").strip().upper() or "PENDING"
            if st_up == "MATCHED":
                matched_count += cnt
            elif st_up == "IGNORED":
                ignored_count += cnt
            else:
                unmatched_count += cnt
        total_count = unmatched_count + matched_count + ignored_count

        # Totals of the filter in use come from every matching row, never from the rows that fit on screen.
        status_filter = str(request.args.get("status") or "").strip().upper()
        if status_filter not in _TX_STATUS_GROUPS:
            status_filter = ""
        tx_filter = _cashflow_filter_from_request()
        U = models.UnmatchedTransaction
        per_group_cap = 200 if (status_filter or tx_filter["active"]) else 100
        filtered = {g: {"count": 0, "amount": 0} for g in _TX_STATUS_GROUPS}
        wanted_ids = []
        light_rows = _cashflow_time_window(
            db.query(U.id, U.status, U.amount, U.trans_time, U.trans_id, U.description, U.matched_order_id,
                     U.reason_code, U.mismatch_reason),
            U.trans_time, tx_filter,
        ).order_by(U.trans_time.desc().nulls_last(), U.id.desc())
        for r in light_rows:
            if not _cashflow_filter_matches(
                tx_filter, r.trans_time, r.trans_id, r.amount, r.description, r.matched_order_id,
                r.reason_code, r.mismatch_reason,
            ):
                continue
            group = _tx_status_group(r.status)
            filtered[group]["count"] += 1
            filtered[group]["amount"] += max(0, int(r.amount or 0))
            if (not status_filter or group == status_filter) and filtered[group]["count"] <= per_group_cap:
                wanted_ids.append(r.id)
        found = {}
        for i in range(0, len(wanted_ids), 500):
            for row in db.query(U).filter(U.id.in_(wanted_ids[i:i + 500])):
                found[row.id] = row
        items = [found[i] for i in wanted_ids if i in found]

        unmatched_dts = [
            _to_vn_dt_safe(i.trans_time) or now_gmt7()
            for i in items
            if (str(getattr(i, "status", "PENDING") or "PENDING").strip().upper() or "PENDING") not in ("MATCHED", "IGNORED")
        ]
        if unmatched_dts:
            candidate_pool = _build_unmatched_candidate_pool(
                db,
                min_tx_dt=min(unmatched_dts),
                max_tx_dt=max(unmatched_dts),
            )
        else:
            candidate_pool = []

        serialized = []
        for row in items:
            d = _json_safe(row.to_dict())
            st_up = str(row.status or "PENDING").strip().upper() or "PENDING"
            if "status_group" not in d:
                d["status_group"] = "MATCHED" if st_up == "MATCHED" else ("IGNORED" if st_up == "IGNORED" else "UNMATCHED")
            if "trans_time_iso" not in d:
                dt_vn = _to_vn_dt_safe(row.trans_time)
                d["trans_time_iso"] = dt_vn.isoformat() if dt_vn else None
            if d["status_group"] == "UNMATCHED":
                d["candidate_orders"] = _match_candidates_for_tx(row, candidate_pool, max_items=3)
            else:
                d["candidate_orders"] = []
            serialized.append(d)

        last_scan_fn = getattr(bank_svc, "get_last_bank_scan_at", None)
        last_bank_scan_at = last_scan_fn() if callable(last_scan_fn) else None
        last_state_fn = getattr(bank_svc, "get_last_bank_scan_state", None)
        last_bank_scan_state = last_state_fn() if callable(last_state_fn) else None

        res = jsonify({
            "ok": True,
            "success": True,
            "transactions": serialized,
            "total_count": total_count,
            "unmatched_count": unmatched_count,
            "matched_count": matched_count,
            "ignored_count": ignored_count,
            "filtered": filtered,
            "last_bank_scan_at": last_bank_scan_at,
            "last_bank_scan_state": _json_safe(last_bank_scan_state),
            "server_time": now_gmt7().isoformat(),
            "purged_noise": _json_safe(purged_noise),
            "scan_result": _json_safe(scan_result),
        })
        res.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        return res
    except Exception as e:
        _safe_rollback(db)
        current_app.logger.exception("Internal error in admin route: %s", e)
        return jsonify({"ok": False, "success": False, "error": "Lỗi hệ thống nội bộ, vui lòng thử lại sau.", "msg": "Lỗi hệ thống nội bộ, vui lòng thử lại sau."}), 500
    finally:
        db.close()


@admin_bp.route("/api/admin/bank-transactions", methods=["GET"])
@admin_required
def admin_get_all_bank_transactions():
    """Trả lịch sử toàn bộ giao dịch tiền vào (cả tự khớp ProcessedTransaction lẫn chưa khớp/thiếu tiền + lý do),
    sắp xếp theo thời gian giao dịch thực tế giảm dần (`occurred_at DESC, id DESC`), hỗ trợ phân trang."""
    import services.bank as bank_svc

    try:
        page = max(1, int(request.args.get("page") or 1))
    except (TypeError, ValueError):
        page = 1
    try:
        raw_per_page = request.args.get("per_page") or request.args.get("limit") or 100
        per_page = max(10, min(200, int(raw_per_page)))
    except (TypeError, ValueError):
        per_page = 100

    offset = (page - 1) * per_page
    db = models.SessionLocal()
    try:
        U, P = models.UnmatchedTransaction, models.ProcessedTransaction
        tx_filter = _cashflow_filter_from_request()
        # One transaction can sit in both tables; the unmatched row wins, as in the merged list below.
        # Totals cover every row that passes the filter, not only the page being returned.
        light = {}
        for r in _cashflow_time_window(db.query(U.id, U.trans_id, U.amount, U.trans_time, U.description,
                                                U.matched_order_id, U.reason_code, U.mismatch_reason), U.trans_time, tx_filter):
            if r.trans_id and _cashflow_filter_matches(
                tx_filter, r.trans_time, r.trans_id, r.amount, r.description, r.matched_order_id, r.reason_code, r.mismatch_reason
            ):
                light[str(r.trans_id).strip()] = ("U", r.id, int(r.amount or 0), r.trans_time)
        known_unmatched = {str(r[0]).strip() for r in db.query(U.trans_id) if r[0]}
        for r in _cashflow_time_window(
            db.query(P.transaction_id, P.amount, P.processed_at, P.description, P.matched_order_id), P.processed_at, tx_filter
        ):
            tid = str(r.transaction_id or "").strip()
            if tid and tid not in known_unmatched and _cashflow_filter_matches(
                tx_filter, r.processed_at, tid, r.amount, r.description, r.matched_order_id
            ):
                light[tid] = ("P", 0, int(r.amount or 0), r.processed_at)

        total_all_count = len(light)
        total_amount = sum(max(0, v[2]) for v in light.values())
        total_pages = max(1, (total_all_count + per_page - 1) // per_page)

        def _sort_key(entry):
            tid, (_src, row_id, _amount, when) = entry
            dt_vn = _to_vn_dt_safe(when)
            return (dt_vn.timestamp() if dt_vn else 0.0, int(row_id or 0), tid)

        ordered_keys = sorted(light.items(), key=_sort_key, reverse=True)
        page_keys = ordered_keys[offset:offset + per_page]
        latest_dt = _to_vn_dt_safe(ordered_keys[0][1][3]) if ordered_keys else None
        page_u = [v[1] for _t, v in page_keys if v[0] == "U"]
        page_p = [t for t, v in page_keys if v[0] == "P"]
        unmatched_rows = db.query(U).filter(U.id.in_(page_u)).all() if page_u else []
        processed_rows = db.query(P).filter(P.transaction_id.in_(page_p)).all() if page_p else []

        by_tid = {}
        for row in unmatched_rows:
            d = _json_safe(row.to_dict())
            st_up = str(row.status or "PENDING").strip().upper() or "PENDING"
            d["status_group"] = (
                "MATCHED"
                if st_up == "MATCHED"
                else ("IGNORED" if st_up == "IGNORED" else "UNMATCHED")
            )
            dt_vn = _to_vn_dt_safe(row.trans_time)
            iso_str = dt_vn.isoformat() if dt_vn else d.get("trans_time_iso")
            d["trans_time_iso"] = iso_str
            d["occurred_at"] = iso_str
            d["_sort_ts"] = dt_vn.timestamp() if dt_vn else 0.0
            d["_sort_id"] = int(getattr(row, "id", 0) or 0)
            d["source_table"] = "unmatched_transactions"
            by_tid[str(row.trans_id)] = d

        for pt in processed_rows:
            tid = str(pt.transaction_id or "").strip()
            if not tid or tid in by_tid:
                continue
            dt_vn = _to_vn_dt_safe(pt.processed_at)
            iso_str = dt_vn.isoformat() if dt_vn else None
            moid = str(pt.matched_order_id or "").strip()
            by_tid[tid] = _json_safe({
                "id": None,
                "trans_id": tid,
                "amount": int(pt.amount or 0),
                "amount_formatted": f"{int(pt.amount or 0):,}đ",
                "description": pt.description or "",
                "bank_name": pt.bank_name or "",
                "trans_time": format_datetime_vn(dt_vn) if dt_vn else "",
                "trans_time_iso": iso_str,
                "occurred_at": iso_str,
                "status": "AUTO_MATCHED",
                "status_group": "MATCHED",
                "matched_order_id": moid or None,
                "reason_code": "AUTO_MATCHED",
                "mismatch_reason": f"Đã tự động khớp đơn #{moid}" if moid else "Đã xử lý tự động",
                "candidate_orders": [],
                "source_table": "processed_transactions",
                "_sort_ts": dt_vn.timestamp() if dt_vn else 0.0,
                "_sort_id": 0,
            })

        ordered = sorted(
            by_tid.values(),
            key=lambda x: (
                float(x.get("_sort_ts") or 0.0),
                int(x.get("_sort_id") or 0),
                str(x.get("trans_id") or ""),
            ),
            reverse=True,
        )
        page_items = ordered  # only the rows of this page were loaded
        for entry in page_items:
            entry.pop("_sort_ts", None)
            entry.pop("_sort_id", None)

        latest_tx_time = latest_dt.isoformat() if latest_dt else None
        last_scan_fn = getattr(bank_svc, "get_last_bank_scan_at", None)
        last_state_fn = getattr(bank_svc, "get_last_bank_scan_state", None)

        res = jsonify({
            "ok": True,
            "success": True,
            "transactions": page_items,
            "count": len(page_items),
            "total_count": total_all_count,
            "total_amount": total_amount,
            "page": page,
            "per_page": per_page,
            "total_pages": total_pages,
            "has_next": page < total_pages,
            "has_prev": page > 1,
            "latest_tx_time": latest_tx_time,
            "last_bank_scan_at": last_scan_fn() if callable(last_scan_fn) else None,
            "last_bank_scan_state": _json_safe(last_state_fn() if callable(last_state_fn) else None),
            "server_time": now_gmt7().isoformat(),
        })
        res.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        return res
    except Exception as exc:
        _safe_rollback(db)
        current_app.logger.exception("Internal error in admin route: %s", exc)
        return jsonify({"ok": False, "success": False, "error": "Lỗi hệ thống nội bộ, vui lòng thử lại sau.", "msg": "Lỗi hệ thống nội bộ, vui lòng thử lại sau."}), 500
    finally:
        db.close()


@admin_bp.route("/api/admin/bank/test-connection", methods=["POST"])
@admin_required
def admin_test_bank_connection():
    """Kiểm tra kết nối Bank API chỉ đọc (1 trang lịch sử, trả HTTP status code & lỗi, không lộ token)."""
    import services.bank as bank_svc

    res = bank_svc.test_bank_connection_readonly()
    return jsonify(_json_safe(res))


def manual_match_transaction_core(
    trans_id: str,
    order_id: str,
    force_partial: bool = False,
    force_override: bool = False,
) -> tuple[dict, int]:
    """
    Shared DRY core to match an unmatched bank transaction to a single order or CART batch.
    Delegates to `services.bank.reconcile_manual_unmatched_transaction(...)` while preserving
    100% backwards-compatible 2-arg call signature `(trans_id, order_id)`.
    """
    import services.bank as bank_svc

    reconcile_fn = getattr(bank_svc, "reconcile_manual_unmatched_transaction", None)
    if callable(reconcile_fn):
        payload, status_code = reconcile_fn(
            trans_id=str(trans_id or "").strip(),
            order_id=str(order_id or "").strip(),
            force_partial=bool(force_partial),
            force_override=bool(force_override),
        )
        if status_code == 200:
            _invalidate_runtime_caches_safe()
        return _json_safe(payload), int(status_code)

    return {"ok": False, "success": False, "msg": "Dịch vụ đối soát thủ công hiện chưa sẵn sàng."}, 503


@admin_bp.route("/api/admin/match-transaction", methods=["POST"])
@admin_required
def admin_manual_match_transaction():
    """Gán giao dịch chưa khớp vào đơn hàng cụ thể (hoặc lô CART) và kích hoạt trả hàng tự động 1-click."""
    data = safe_json_dict(request)
    payload, status_code = manual_match_transaction_core(
        safe_str(data.get("trans_id"), max_len=128),
        safe_str(data.get("order_id"), max_len=64),
        force_partial=_parse_bool_flag_admin(data.get("force_partial"), default=False),
        force_override=_parse_bool_flag_admin(data.get("force_override"), default=False),
    )
    return jsonify(payload), status_code


@admin_bp.route("/api/admin/unmatched-transactions/<trans_id>/match", methods=["POST"])
@admin_required
def admin_match_unmatched_transaction_alias(trans_id):
    """Alias RESTful cho thao tác gán giao dịch chưa khớp vào đơn hàng/lô CART."""
    data = safe_json_dict(request)
    payload, status_code = manual_match_transaction_core(
        safe_str(trans_id, max_len=128),
        safe_str(data.get("order_id") or data.get("order_code") or data.get("batch_code"), max_len=64),
        force_partial=_parse_bool_flag_admin(data.get("force_partial"), default=False),
        force_override=_parse_bool_flag_admin(data.get("force_override"), default=False),
    )
    return jsonify(payload), status_code


@admin_bp.route("/api/admin/unmatched-transactions/<trans_id>/ignore", methods=["POST"])
@admin_required
def admin_ignore_unmatched_transaction(trans_id):
    """Đánh dấu giao dịch chưa khớp sang trạng thái IGNORED (ẩn khỏi hàng đợi chính)."""
    s_tid = safe_str(trans_id, max_len=128)
    if not s_tid:
        return jsonify({"ok": False, "success": False, "msg": "Thiếu mã giao dịch."}), 400

    db = models.SessionLocal()
    try:
        row = db.query(models.UnmatchedTransaction).filter_by(trans_id=s_tid).first()
        if not row:
            return jsonify({"ok": False, "success": False, "msg": f"Không tìm thấy giao dịch {s_tid}."}), 404
        if str(row.status or "").strip().upper() == "MATCHED":
            return jsonify({"ok": False, "success": False, "msg": f"Giao dịch {s_tid} đã được gán đơn/quy đổi, không thể bỏ qua."}), 409
        row.status = "IGNORED"
        db.commit()
        db.refresh(row)
        _invalidate_runtime_caches_safe()
        return jsonify({
            "ok": True,
            "success": True,
            "trans_id": s_tid,
            "status": "IGNORED",
            "transaction": _json_safe(row.to_dict()),
            "msg": f"Đã chuyển giao dịch {s_tid} sang mục Đã bỏ qua.",
        }), 200
    except Exception as exc:
        db.rollback()
        current_app.logger.exception("Internal error in admin route: %s", exc)
        return jsonify({"ok": False, "success": False, "error": "Lỗi hệ thống nội bộ, vui lòng thử lại sau.", "msg": "Lỗi hệ thống nội bộ, vui lòng thử lại sau."}), 500
    finally:
        db.close()


@admin_bp.route("/api/admin/unmatched-transactions/<trans_id>/unignore", methods=["POST"])
@admin_required
def admin_unignore_unmatched_transaction(trans_id):
    """Khôi phục giao dịch IGNORED trở lại trạng thái PENDING (Chưa gán)."""
    s_tid = safe_str(trans_id, max_len=128)
    if not s_tid:
        return jsonify({"ok": False, "success": False, "msg": "Thiếu mã giao dịch."}), 400

    db = models.SessionLocal()
    try:
        row = db.query(models.UnmatchedTransaction).filter_by(trans_id=s_tid).first()
        if not row:
            return jsonify({"ok": False, "success": False, "msg": f"Không tìm thấy giao dịch {s_tid}."}), 404
        if str(row.status or "").strip().upper() == "MATCHED":
            return jsonify({"ok": False, "success": False, "msg": f"Giao dịch {s_tid} đã được gán đơn/quy đổi, không thể khôi phục."}), 409
        row.status = "PENDING"
        db.commit()
        db.refresh(row)
        _invalidate_runtime_caches_safe()
        return jsonify({
            "ok": True,
            "success": True,
            "trans_id": s_tid,
            "status": "PENDING",
            "transaction": _json_safe(row.to_dict()),
            "msg": f"Đã khôi phục giao dịch {s_tid} về danh sách Chưa gán.",
        }), 200
    except Exception as exc:
        db.rollback()
        current_app.logger.exception("Internal error in admin route: %s", exc)
        return jsonify({"ok": False, "success": False, "error": "Lỗi hệ thống nội bộ, vui lòng thử lại sau.", "msg": "Lỗi hệ thống nội bộ, vui lòng thử lại sau."}), 500
    finally:
        db.close()


@admin_bp.route("/api/admin/unmatched-transactions/<trans_id>", methods=["DELETE"])
@admin_required
def admin_delete_unmatched_transaction(trans_id):
    """Xóa vĩnh viễn giao dịch chưa gán (cấm xóa dòng đã MATCHED)."""
    s_tid = safe_str(trans_id, max_len=128)
    if not s_tid:
        return jsonify({"ok": False, "success": False, "msg": "Thiếu mã giao dịch."}), 400

    db = models.SessionLocal()
    try:
        row = db.query(models.UnmatchedTransaction).filter_by(trans_id=s_tid).first()
        if not row:
            return jsonify({"ok": False, "success": False, "msg": f"Không tìm thấy giao dịch {s_tid}."}), 404
        if str(row.status or "").strip().upper() == "MATCHED":
            return jsonify({"ok": False, "success": False, "msg": f"Không thể xóa giao dịch {s_tid} đã được gán đơn hoặc quy đổi Voucher."}), 409
        db.delete(row)
        db.commit()
        _invalidate_runtime_caches_safe()
        return jsonify({
            "ok": True,
            "success": True,
            "trans_id": s_tid,
            "msg": f"Đã xóa vĩnh viễn giao dịch {s_tid}.",
        }), 200
    except Exception as exc:
        db.rollback()
        current_app.logger.exception("Internal error in admin route: %s", exc)
        return jsonify({"ok": False, "success": False, "error": "Lỗi hệ thống nội bộ, vui lòng thử lại sau.", "msg": "Lỗi hệ thống nội bộ, vui lòng thử lại sau."}), 500
    finally:
        db.close()


@admin_bp.route("/api/admin/unmatched-transactions/cleanup-noise", methods=["POST"])
@admin_required
def admin_cleanup_noise_unmatched_transactions():
    """Dọn sạch các giao dịch nội bộ (Số dư sinh lời/Túi thần tài) & tiền ra còn tồn trong bảng chưa khớp."""
    data = safe_json_dict(request)
    include_ignored = _parse_bool_flag_admin(data.get("include_ignored"), default=False)

    db = models.SessionLocal()
    try:
        purge_fn = getattr(models, "purge_noise_unmatched_transactions", None)
        if not callable(purge_fn):
            return jsonify({"ok": False, "success": False, "msg": "Chức năng dọn giao dịch nhiễu chưa sẵn sàng."}), 503
        stats = purge_fn(db, include_ignored=include_ignored) or {}
        deleted_cnt = int(stats.get("deleted") or 0)
        _invalidate_runtime_caches_safe()
        return jsonify({
            "ok": True,
            "success": True,
            **_json_safe(stats),
            "deleted_count": deleted_cnt,
            "msg": (
                f"Đã dọn sạch {deleted_cnt} giao dịch nội bộ / không phải tiền khách."
                if deleted_cnt > 0
                else "Không phát hiện giao dịch nội bộ / rác nào cần dọn."
            ),
        }), 200
    except Exception as exc:
        db.rollback()
        current_app.logger.exception("Internal error in admin route: %s", exc)
        return jsonify({"ok": False, "success": False, "error": "Lỗi hệ thống nội bộ, vui lòng thử lại sau.", "msg": "Lỗi hệ thống nội bộ, vui lòng thử lại sau."}), 500
    finally:
        db.close()


@admin_bp.route("/api/admin/unmatched-transactions/<trans_id>/to-voucher", methods=["POST"])
@admin_required
def admin_convert_unmatched_transaction_to_voucher(trans_id):
    """
    Quy đổi nguyên tử (chống double-click/race) một giao dịch chưa khớp thành Mã Voucher hoàn tiền:
    - Khóa bằng `UPDATE unmatched_transactions SET status='MATCHED' WHERE trans_id=? AND status!='MATCHED'`.
    - Tạo Voucher hoàn tiền, gán `matched_order_id='VOUCHER:<code>'`, ghi `ProcessedTransaction` chống quét lại.
    """
    from sqlalchemy import func as sa_func
    import services.bank as bank_svc

    s_tid = safe_str(trans_id, max_len=128)
    if not s_tid:
        return jsonify({"ok": False, "success": False, "msg": "Thiếu mã giao dịch."}), 400

    data = safe_json_dict(request)
    raw_target = safe_str(
        data.get("zalo") if data.get("zalo") is not None else (
            data.get("bound_target") if data.get("bound_target") is not None else data.get("phone")
        ),
        max_len=128,
    )
    bound_target = None
    if raw_target:
        norm_p = models.normalize_phone(raw_target) if hasattr(models, "normalize_phone") else raw_target
        digits = re.sub(r"\D+", "", str(norm_p or ""))
        if digits.startswith("84") and len(digits) == 11:
            digits = "0" + digits[2:]
        bound_target = digits if re.fullmatch(r"0[35789][0-9]{8}", digits) else raw_target

    custom_note = safe_str(data.get("note"), max_len=300)

    db = models.SessionLocal()
    try:
        tx = db.query(models.UnmatchedTransaction).filter_by(trans_id=s_tid).first()
        if not tx:
            return jsonify({"ok": False, "success": False, "msg": f"Không tìm thấy giao dịch {s_tid}."}), 404
        if str(tx.status or "").strip().upper() == "MATCHED":
            return jsonify({"ok": False, "success": False, "msg": f"Giao dịch {s_tid} đã được gán đơn hoặc quy đổi Voucher trước đó."}), 409

        tx_amount = int(tx.amount or 0)
        if tx_amount <= 0:
            return jsonify({"ok": False, "success": False, "msg": "Số tiền giao dịch không hợp lệ để quy đổi Voucher."}), 400

        tx_desc = str(tx.description or "")
        tx_bank = str(tx.bank_name or "BVBank - ZaloPay")

        # Atomic lock to prevent concurrent double-voucher issuance
        claimed = (
            db.query(models.UnmatchedTransaction)
            .filter(
                models.UnmatchedTransaction.trans_id == s_tid,
                sa_func.upper(sa_func.coalesce(models.UnmatchedTransaction.status, "PENDING")) != "MATCHED",
            )
            .update(
                {"status": "MATCHED", "matched_order_id": "VOUCHER:CLAIMING"},
                synchronize_session=False,
            )
        )
        if claimed != 1:
            db.rollback()
            return jsonify({"ok": False, "success": False, "msg": f"Giao dịch {s_tid} đã được gán đơn hoặc quy đổi Voucher trước đó."}), 409

        note_val = custom_note or f"Quy đổi từ giao dịch bank {s_tid} ({format_currency_vnd(tx_amount)})"
        voucher = models.create_refund_voucher_manual(
            db,
            amount=tx_amount,
            order_code=f"TX:{s_tid}"[:32],
            bound_target=bound_target,
            note=note_val,
        )
        vcode = str(voucher.get("code") or "").strip().upper()
        matched_tag = f"VOUCHER:{vcode}"[:32]

        tx_ref = db.query(models.UnmatchedTransaction).filter_by(trans_id=s_tid).first()
        if tx_ref:
            tx_ref.status = "MATCHED"
            tx_ref.matched_order_id = matched_tag

        existing_ptx = db.query(models.ProcessedTransaction).filter_by(transaction_id=s_tid).first()
        if not existing_ptx:
            db.add(models.ProcessedTransaction(
                transaction_id=s_tid,
                amount=tx_amount,
                description=(tx_desc or f"Converted to Voucher {vcode}")[:500],
                bank_name=tx_bank,
                matched_order_id=matched_tag,
            ))
        db.commit()

        try:
            bank_svc.KNOWN_PROCESSED_TRANSACTIONS.add(s_tid)
            models.KNOWN_PROCESSED_TRANSACTIONS.add(s_tid)
        except Exception:
            pass

        _invalidate_runtime_caches_safe()
        return jsonify({
            "ok": True,
            "success": True,
            "trans_id": s_tid,
            "voucher_code": vcode,
            "voucher": _json_safe(voucher),
            "amount": tx_amount,
            "amount_formatted": format_currency_vnd(tx_amount),
            "msg": f"Đã quy đổi giao dịch {s_tid} thành Voucher {vcode} ({format_currency_vnd(tx_amount)})!",
        }), 200
    except ValueError as ve:
        db.rollback()
        return jsonify({"ok": False, "success": False, "msg": str(ve)}), 400
    except Exception as exc:
        db.rollback()
        current_app.logger.exception("Internal error in admin route: %s", exc)
        return jsonify({"ok": False, "success": False, "error": "Lỗi hệ thống nội bộ, vui lòng thử lại sau.", "msg": "Lỗi hệ thống nội bộ, vui lòng thử lại sau."}), 500
    finally:
        db.close()



@admin_bp.route("/api/admin/orders", methods=["GET"])
@admin_required
def admin_get_orders():
    from sqlalchemy import func, or_

    service_filter = (request.args.get("service") or "all").strip().lower()
    status_filter = (request.args.get("status") or "all").strip().upper()
    order_type = (request.args.get("order_type") or "all").strip().lower()
    if order_type not in ("all", "normal", "gift"):
        order_type = "all"
    q_raw = (request.args.get("query") or request.args.get("q") or request.args.get("search") or "").strip()
    q = q_raw.lstrip("#").strip().lower()
    batch_filter = (
        request.args.get("batch_code") or request.args.get("cart_id") or ""
    ).strip().lstrip("#").strip().upper()

    db = models.SessionLocal()
    try:
        # Single source of truth: Đọc trực tiếp từ Database
        query = db.query(models.Order)

        if service_filter != "all":
            query = query.filter(models.Order.service_type == service_filter)

        if status_filter != "ALL":
            wanted = [s.strip() for s in status_filter.split(",") if s.strip()]
            query = query.filter(models.Order.status.in_(wanted))

        # Order times are stored in Vietnam time, so these are Vietnam calendar days.
        date_from = _parse_iso_day(request.args.get("date_from"))
        date_to = _parse_iso_day(request.args.get("date_to"))
        if date_from:
            query = query.filter(models.Order.created_at >= datetime.combine(date_from, datetime.min.time()))
        if date_to:
            query = query.filter(models.Order.created_at < datetime.combine(date_to + timedelta(days=1), datetime.min.time()))

        if (request.args.get("cost") or "").strip().lower() == "unknown":
            period = (request.args.get("period") or "all_time").strip().lower()
            query = query.filter(models.Order.order_id.in_(models.list_unknown_cost_order_ids(
                db, period if period in ("today", "month") else "all_time",
                service="" if service_filter == "all" else service_filter,
            )))

        bundle_parent_by_child = {}
        if batch_filter:
            batch_conds = [
                func.upper(models.Order.order_id).like(f"{batch_filter}-%"),
                func.upper(models.Order.order_id) == batch_filter,
            ]
            if hasattr(models.Order, "batch_code"):
                batch_conds.append(func.upper(models.Order.batch_code) == batch_filter)
            if hasattr(models.Order, "extra_data"):
                batch_conds.append(models.Order.extra_data.ilike(f"%{batch_filter}%"))
            if hasattr(models, "BundleOrderMap"):
                b_rows = (
                    db.query(models.BundleOrderMap.child_order_code, models.BundleOrderMap.parent_order_code)
                    .filter(func.upper(models.BundleOrderMap.parent_order_code) == batch_filter)
                    .all()
                )
                child_ids_bf = []
                for c_code, p_code in b_rows:
                    if c_code:
                        c_up = str(c_code).strip().upper()
                        child_ids_bf.append(c_up)
                        bundle_parent_by_child[c_up] = str(p_code or batch_filter).strip().upper()
                if child_ids_bf:
                    batch_conds.append(func.upper(models.Order.order_id).in_(child_ids_bf))
            query = query.filter(or_(*batch_conds))

        if q:
            like_q = f"%{q}%"
            search_conds = [
                models.Order.order_id.ilike(like_q),
                models.Order.zalo.ilike(like_q),
                models.Order.username.ilike(like_q),
                models.Order.code.ilike(like_q),
                models.Order.uid.ilike(like_q),
                models.Order.link.ilike(like_q),
                models.Order.target.ilike(like_q),
                models.Order.package_name.ilike(like_q),
            ]
            if hasattr(models.Order, "batch_code"):
                search_conds.append(models.Order.batch_code.ilike(like_q))
            if hasattr(models.Order, "extra_data") and (q.startswith(("cart", "batch")) or "cart" in q):
                search_conds.append(models.Order.extra_data.ilike(like_q))
            if hasattr(models, "BundleOrderMap"):
                b_search_rows = (
                    db.query(models.BundleOrderMap.child_order_code, models.BundleOrderMap.parent_order_code)
                    .filter(models.BundleOrderMap.parent_order_code.ilike(like_q))
                    .all()
                )
                child_ids_q = []
                for c_code, p_code in b_search_rows:
                    if c_code:
                        c_up = str(c_code).strip().upper()
                        child_ids_q.append(c_up)
                        bundle_parent_by_child[c_up] = str(p_code or "").strip().upper()
                if child_ids_q:
                    search_conds.append(func.upper(models.Order.order_id).in_(child_ids_q))
            query = query.filter(or_(*search_conds))

        ordered = query.order_by(models.Order.created_at.desc(), models.Order.order_id.desc())
        paging = None
        if request.args.get("page"):
            per_page = max(10, min(100, safe_int(request.args.get("per_page"), default=25)))
            total = query.order_by(None).count()
            pages = max(1, (total + per_page - 1) // per_page)
            page = min(max(1, safe_int(request.args.get("page"), default=1)), pages)
            total_amount = query.order_by(None).with_entities(func.sum(models.Order.amount)).scalar() or 0
            paging = {
                "page": page, "pages": pages, "per_page": per_page,
                "total": total, "total_amount": int(total_amount),
            }
            orders = ordered.offset((page - 1) * per_page).limit(per_page).all()
        else:
            orders = ordered.limit(500).all()
        if orders and hasattr(models, "BundleOrderMap"):
            order_ids_upper = [str(o.order_id or "").strip().upper() for o in orders if o.order_id]
            missing_ids = [oid_u for oid_u in order_ids_upper if oid_u not in bundle_parent_by_child]
            if missing_ids:
                for c_code, p_code in (
                    db.query(models.BundleOrderMap.child_order_code, models.BundleOrderMap.parent_order_code)
                    .filter(func.upper(models.BundleOrderMap.child_order_code).in_(missing_ids))
                    .all()
                ):
                    if c_code and p_code:
                        bundle_parent_by_child[str(c_code).strip().upper()] = str(p_code).strip().upper()
        # Compute accurate service-wide normal/gift counts (independent of status/search narrowing)
        count_query = db.query(models.Order)
        if service_filter != "all":
            count_query = count_query.filter(models.Order.service_type == service_filter)
        service_orders_all = count_query.order_by(models.Order.created_at.desc()).limit(1000).all()

        all_checked_ids = list({
            str(o.order_id or "").strip().upper()
            for o in (list(orders) + list(service_orders_all))
            if o.order_id
        })
        gift_map = {}
        if all_checked_ids:
            from sqlalchemy import func
            gift_rows = (
                db.query(models.GiftLink)
                .filter(func.upper(models.GiftLink.order_code).in_(all_checked_ids))
                .all()
            )
            for g in gift_rows:
                gift_map[str(g.order_code or "").strip().upper()] = g

        def _detect_is_gift(ord_obj):
            oid_up = str(ord_obj.order_id or "").strip().upper()
            if oid_up in gift_map:
                return True
            if str(ord_obj.partner_status or "").strip().upper() == "GIFT_READY":
                return True
            for attr in ("target", "username", "uid", "code", "link"):
                if str(getattr(ord_obj, attr, "") or "").strip().upper() == "GIFT_PENDING":
                    return True
            if hasattr(ord_obj, "get_extra") and bool(ord_obj.get_extra("is_gift")):
                return True
            return False

        svc_gift_total = sum(1 for o in service_orders_all if _detect_is_gift(o))
        svc_all_total = len(service_orders_all)
        svc_normal_total = svc_all_total - svc_gift_total

        paid_statuses = ("PAID", "PROCESSING", "COMPLETED", "DONE", "SUCCESS")
        admin_base = (
            _resolve_request_base_url()
            or (request.url_root or "").strip().rstrip("/")
            or "https://dth206.vercel.app"
        ).rstrip("/")
        gift_synced = False
        all_items = []
        normal_items = []
        gift_items = []

        for o in orders:
            oid_up = str(o.order_id or "").strip().upper()
            g = gift_map.get(oid_up)
            is_gift = _detect_is_gift(o)
            o_is_paid = models._is_order_paid_status(o.status, o.paid_at)

            if g is not None and str(g.claim_status or "").upper() == "WAITING_PAYMENT":
                if o_is_paid:
                    g.claim_status = "READY"
                    gift_synced = True

            d = _json_safe(o.to_dict())
            d["amount_formatted"] = format_currency_vnd(o.amount)
            resolved_bcode = (
                str(d.get("batch_code") or "").strip().upper()
                or (str(o.get_extra("batch_code") or "").strip().upper() if hasattr(o, "get_extra") else "")
                or bundle_parent_by_child.get(oid_up, "")
            )
            if not resolved_bcode and oid_up.startswith(("CART", "BATCH")) and "-" in oid_up:
                resolved_bcode = oid_up.rsplit("-", 1)[0].strip().upper()
            if resolved_bcode:
                d["batch_code"] = resolved_bcode
            d["is_gift"] = is_gift
            if is_gift:
                tok = (
                    (g.gift_token if g and g.gift_token else None)
                    or (o.get_extra("gift_token") if hasattr(o, "get_extra") else None)
                )
                tok = str(tok or "").strip() or None
                claim_st = str(g.claim_status or "WAITING_PAYMENT").strip().upper() if g else (
                    "READY" if o_is_paid else "WAITING_PAYMENT"
                )
                if claim_st == "CLAIMED":
                    gift_status = "claimed"
                elif o_is_paid or claim_st == "READY":
                    gift_status = "waiting_claim"
                else:
                    gift_status = "waiting_payment"
                claimed_dt = g.claimed_at if (g and claim_st == "CLAIMED" and g.claimed_at) else None
                d["gift_token"] = tok
                d["gift_url"] = f"/gift/{tok}" if tok else None
                d["gift_full_url"] = f"{admin_base}/gift/{tok}" if tok else None
                d["claim_status"] = claim_st
                d["gift_status"] = gift_status
                d["gift_claimed_at"] = format_datetime_vn(claimed_dt) if claimed_dt else None
                d["gift_claimed_at_iso"] = models._dt_to_iso(claimed_dt) if (claimed_dt and hasattr(models, "_dt_to_iso")) else None
                d["sender_name"] = (
                    (g.sender_name if g and g.sender_name else "")
                    or (str(o.get_extra("sender_name") or "") if hasattr(o, "get_extra") else "")
                )
                d["wish_message"] = (
                    (g.wish_message if g and g.wish_message else "")
                    or (str(o.get_extra("wish_message") or "") if hasattr(o, "get_extra") else "")
                )
                d["claimed_target"] = g.claimed_target if g else None
            else:
                d["gift_token"] = None
                d["gift_url"] = None
                d["gift_full_url"] = None
                d["claim_status"] = None
                d["gift_status"] = None
                d["gift_claimed_at"] = None
                d["gift_claimed_at_iso"] = None
                d["sender_name"] = None
                d["wish_message"] = None
                d["claimed_target"] = None

            all_items.append(d)
            if is_gift:
                gift_items.append(d)
            else:
                normal_items.append(d)

        if gift_synced:
            try:
                db.commit()
            except Exception:
                db.rollback()

        if order_type == "normal":
            out = normal_items
        elif order_type == "gift":
            out = gift_items
        else:
            out = all_items

        counts = {
            "all": svc_all_total,
            "normal": svc_normal_total,
            "gift": svc_gift_total,
        }

        res = jsonify({
            "ok": True,
            "success": True,
            "orders": out,
            "count": len(out),
            "counts": counts,
            "order_type": order_type,
            **({"paging": paging} if paging else {}),
        })
        res.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        res.headers["Pragma"] = "no-cache"
        return res
    except Exception as e:
        _safe_rollback(db)
        current_app.logger.exception("Internal error in admin route: %s", e)
        return jsonify({"ok": False, "success": False, "error": "Lỗi hệ thống nội bộ, vui lòng thử lại sau.", "msg": "Lỗi hệ thống nội bộ, vui lòng thử lại sau."}), 500
    finally:
        db.close()


@admin_bp.route("/api/admin/orders/sync-all", methods=["POST"])
@admin_required
def admin_sync_all_orders():
    """Đồng bộ tất cả đơn hàng từ Web Mẹ và orders.json vào Database."""
    started = time.monotonic()
    try:
        models.migrate_legacy_json_to_db()
    except Exception:
        pass
    db = models.SessionLocal()
    synced = []
    remaining_codes = []
    has_more = False
    try:
        from services.partners import sync_smm_order_live
        active_mxh = db.query(models.Order).filter(
            models.Order.service_type == "mxh",
            models.Order.status.in_(["PROCESSING", "PAID"])
        ).all()
        for idx, o in enumerate(active_mxh):
            if (time.monotonic() - started) >= _BATCH_TIME_BUDGET_SEC:
                has_more = True
                remaining_codes = [
                    str(rem_o.order_id).strip().upper()
                    for rem_o in active_mxh[idx:]
                    if getattr(rem_o, "order_id", None)
                ]
                break
            try:
                with db.begin_nested():
                    if sync_smm_order_live(o, db=db, force=True):
                        synced.append(o.order_id)
            except Exception:
                pass
        db.commit()
        if synced:
            _invalidate_runtime_caches_safe()
        remaining_count = len(remaining_codes)
        msg = f"Đã đồng bộ thành công {len(synced)} đơn MXH!"
        if has_more:
            msg = (
                f"Đã đồng bộ {len(synced)} đơn MXH trong giới hạn thời gian; "
                f"còn {remaining_count} đơn chưa xử lý hết."
            )
        res = jsonify({
            "ok": True,
            "success": True,
            "msg": msg,
            "synced": synced,
            "has_more": has_more,
            "remaining_count": remaining_count,
            "remaining_codes": remaining_codes,
        })
        res.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        return res
    except Exception as e:
        _safe_rollback(db)
        current_app.logger.exception("Internal error in admin route: %s", e)
        return jsonify({"ok": False, "success": False, "error": "Lỗi hệ thống nội bộ, vui lòng thử lại sau.", "msg": "Lỗi hệ thống nội bộ, vui lòng thử lại sau."}), 500
    finally:
        db.close()


def _resolve_order_service_type(order_obj, oid_fallback: str = "") -> str:
    """Classify order service type prioritizing explicit `order.service_type` over order_id prefix."""
    stype = str(getattr(order_obj, "service_type", "") or "").strip().lower()
    if stype:
        return stype
    oid = str(getattr(order_obj, "order_id", "") or oid_fallback or "").strip().upper()
    if oid.startswith("HL"):
        return "hotlike"
    if oid.startswith("CS"):
        return "chungsuc"
    if oid.startswith(("LK", "DIRECT")):
        return "locket"
    if oid.startswith("TT"):
        return "mxh"
    if oid.startswith("PR"):
        return "premium"
    return ""


def _delete_orphan_links_and_empty_batches(db, deleted_order_codes: list[str], affected_batches: set[str]):
    """Delete orphan GiftLink / PayForMeLink rows and any empty CartBatch rows inside the current transaction."""
    from sqlalchemy import or_, func

    norm_codes = [str(c).strip().upper() for c in (deleted_order_codes or []) if str(c or "").strip()]
    if norm_codes:
        db.query(models.GiftLink).filter(
            func.upper(models.GiftLink.order_code).in_(norm_codes)
        ).delete(synchronize_session=False)
        if hasattr(models, "PayForMeLink"):
            db.query(models.PayForMeLink).filter(
                func.upper(models.PayForMeLink.order_code).in_(norm_codes)
            ).delete(synchronize_session=False)

    for raw_bcode in (affected_batches or set()):
        bcode = str(raw_bcode or "").strip().upper()
        if not bcode:
            continue
        rem_q = db.query(models.Order.order_id)
        if hasattr(models.Order, "batch_code"):
            rem_q = rem_q.filter(
                or_(
                    models.Order.batch_code == bcode,
                    models.Order.order_id.like(f"{bcode}-%"),
                )
            )
        else:
            rem_q = rem_q.filter(models.Order.order_id.like(f"{bcode}-%"))
        has_remaining = rem_q.first() is not None
        if not has_remaining:
            if hasattr(models, "CartBatch"):
                db.query(models.CartBatch).filter(
                    func.upper(models.CartBatch.batch_code) == bcode
                ).delete(synchronize_session=False)
            if hasattr(models, "PayForMeLink"):
                db.query(models.PayForMeLink).filter(
                    func.upper(models.PayForMeLink.order_code) == bcode
                ).delete(synchronize_session=False)
            db.query(models.GiftLink).filter(
                func.upper(models.GiftLink.order_code) == bcode
            ).delete(synchronize_session=False)
        else:
            models.cleanup_or_sync_cart_batch(db, bcode)


def admin_order_has_payment(order):
    """Require persisted payment evidence, not a client-supplied status."""
    return bool(getattr(order, "paid_at", None) or getattr(order, "bank_trans_id", None))


def admin_order_has_provider(order):
    return bool(getattr(order, "partner_order_id", None) or
                order.get_extra("partner_order_id") or order.get_extra("tangtim_order_id") or
                order.get_extra("autonhanh_order_id"))


_ADMIN_RETRY_STATES = ("PAID", "FAILED", "MANUAL_REVIEW")
_ADMIN_COMPLETE_STATES = ("PAID", "FAILED", "MANUAL_REVIEW", "PROCESSING")
_ADMIN_EDIT_STATES = ("PENDING", "WAITING_PAYMENT", "PAID", "FAILED", "MANUAL_REVIEW")


def approve_admin_order_in_db(order_id):
    """
    Shared DB-first manual approval for Admin (SQLite & Postgres compatible).
    Requires reconciliation evidence and a paid/retryable state before approval.
    Rejects terminal, in-flight, unpaid, and already submitted orders.
    """
    oid = str(order_id or "").strip().upper()
    if not oid:
        return {"ok": False, "success": False, "error": "Thiếu mã đơn hàng.", "msg": "Thiếu mã đơn hàng."}, 400

    db = models.SessionLocal()
    try:
        order = db.query(models.Order).filter_by(order_id=oid).first()
        if not order:
            try:
                from app import load_orders
                legacy = load_orders().get(oid)
            except Exception:
                legacy = None
            if legacy:
                order = models.Order(
                    order_id=oid,
                    service_type=legacy.get("service_type") or ("hotlike" if oid.startswith("HL") else "chungsuc"),
                    package_id=legacy.get("package_id") or legacy.get("hotlike_type"),
                    package_name=legacy.get("package_name"),
                    amount=int(legacy.get("amount") or 0),
                    amount_formatted=legacy.get("amount_formatted"),
                    status=str(legacy.get("status") or "PENDING").upper(),
                    partner_status=legacy.get("partner_status") or "WAITING",
                    zalo=legacy.get("zalo"),
                    username=legacy.get("username"),
                    uid=legacy.get("uid"),
                    code=legacy.get("code"),
                    link=legacy.get("link"),
                    target=legacy.get("target"),
                    token=legacy.get("token") or f"adm_{int(time.time())}",
                    quantity=int(legacy.get("quantity") or 0),
                    created_at=now_gmt7(),
                )
                db.add(order)
                db.commit()
                db.refresh(order)

        if not order:
            # Support approving a Combo parent batch code (e.g. CARTB...) directly via approve endpoint
            if hasattr(models, "BundleOrderMap"):
                bmaps = (
                    db.query(models.BundleOrderMap)
                    .filter(models.BundleOrderMap.parent_order_code == oid)
                    .all()
                )
                if bmaps:
                    now_dt_b = now_gmt7()
                    child_codes = [str(m.child_order_code).strip().upper() for m in bmaps if m.child_order_code]
                    child_orders = (
                        db.query(models.Order)
                        .filter(models.Order.order_id.in_(child_codes))
                        .all()
                        if child_codes
                        else []
                    )
                    if not child_orders or any(not admin_order_has_payment(ch) for ch in child_orders):
                        return {"ok": False, "success": False, "msg": "Combo chưa được đối soát thanh toán."}, 409
                    for ch in child_orders:
                        if str(ch.status or "").strip().upper() in ("PENDING", "WAITING_PAYMENT", "PARTIAL_PAID", "EXPIRED"):
                            ch.status = "PAID"
                            ch.partner_status = "APPROVED"
                            ch.paid_at = ch.paid_at or now_dt_b
                            if hasattr(ch, "updated_at"):
                                ch.updated_at = now_dt_b
                    if hasattr(models, "CartBatch"):
                        db.query(models.CartBatch).filter(
                            models.CartBatch.batch_code == oid,
                            models.CartBatch.status.in_(("PENDING", "WAITING_PAYMENT", "PARTIAL_PAID", "EXPIRED")),
                        ).update(
                            {models.CartBatch.status: "PAID", models.CartBatch.paid_at: now_dt_b},
                            synchronize_session=False,
                        )
                    db.commit()
                    for ch in child_orders:
                        _trigger_affiliate_commission_safe(db, ch)
                    from services.bundle_service import dispatch_bundle_children
                    dispatch_res = dispatch_bundle_children(oid, db=db, force=False)
                    _invalidate_runtime_caches_safe()
                    return {
                        "ok": bool(dispatch_res.get("ok")),
                        "success": bool(dispatch_res.get("ok")),
                        "is_bundle": True,
                        "batch_code": oid,
                        "order_id": oid,
                        "dispatch": dispatch_res,
                        "msg": (
                            f"Đã duyệt & xử lý Combo #{oid} "
                            f"({dispatch_res.get('dispatched_count', 0)} đẩy mới, "
                            f"{dispatch_res.get('skipped_count', 0)} đã xử lý trước đó, "
                            f"{dispatch_res.get('failed_count', 0)} lỗi)."
                        ),
                    }, 200
            if hasattr(models, "CartBatch"):
                cb_row = db.query(models.CartBatch).filter(models.CartBatch.batch_code == oid).first()
                if cb_row is not None:
                    if not getattr(cb_row, "paid_at", None) or str(cb_row.status or "").upper() not in _ADMIN_RETRY_STATES:
                        return {"ok": False, "success": False, "msg": "Giỏ hàng chưa được đối soát thanh toán hoặc đã xử lý."}, 409
                    db.rollback()
                    from services.telegram_admin_bot import action_cart_batch_approve
                    res_cb = action_cart_batch_approve(oid)
                    ok_cb = bool(res_cb.get("ok"))
                    if ok_cb:
                        _invalidate_runtime_caches_safe()
                    sc_cb = 200 if ok_cb else (409 if res_cb.get("already_processed") else 400)
                    msg_cb = str(res_cb.get("alert_text") or res_cb.get("text") or f"Đã xử lý giỏ #{oid}.")
                    return {
                        "ok": ok_cb,
                        "success": ok_cb,
                        "is_batch": True,
                        "batch_code": oid,
                        "order_id": oid,
                        "already_processed": bool(res_cb.get("already_processed")),
                        "stats": res_cb.get("stats"),
                        "msg": msg_cb,
                        **({} if ok_cb else {"error": msg_cb}),
                    }, sc_cb
            return {"ok": False, "success": False, "error": f"Không tìm thấy đơn #{oid}.", "msg": f"Không tìm thấy đơn #{oid}."}, 404

        cur_status = str(order.status or "PENDING").strip().upper()
        if cur_status not in _ADMIN_RETRY_STATES or not admin_order_has_payment(order) or admin_order_has_provider(order) or (cur_status == "PAID" and str(order.partner_status or "").upper() in ("APPROVED", "GIFT_READY")):
            msg = f"Đơn #{oid} chưa được đối soát hoặc không thể duyệt ở trạng thái {cur_status}."
            return {"ok": False, "success": False, "error": msg, "msg": msg}, 409

        now_dt = now_gmt7()
        # Atomic conditional UPDATE prevents concurrently COMPLETED/PROCESSING order from being reverted to PAID
        from sqlalchemy import func as sa_func
        upd_payload = {
            models.Order.status: "PAID",
            models.Order.partner_status: "APPROVED",
            models.Order.paid_at: sa_func.coalesce(models.Order.paid_at, now_dt),
        }
        if hasattr(models.Order, "updated_at"):
            upd_payload[models.Order.updated_at] = now_dt
        claimed_rows = (
            db.query(models.Order)
            .filter(
                models.Order.order_id == oid,
                sa_func.upper(sa_func.coalesce(models.Order.status, "PENDING")) == cur_status,
                models.Order.updated_at == order.updated_at,
                models.Order.partner_order_id == order.partner_order_id,
            )
            .update(upd_payload, synchronize_session=False)
        )
        if claimed_rows != 1:
            db.rollback()
            fresh_o = db.get(models.Order, oid)
            fresh_st = str(getattr(fresh_o, "status", cur_status) or cur_status).strip().upper()
            msg = f"Đơn #{oid} đang ở trạng thái {fresh_st}, không thể duyệt trùng."
            return {"ok": False, "success": False, "error": msg, "msg": msg}, 409
        db.commit()
        db.expire_all()
        order = db.get(models.Order, oid) or order
        models.mark_gift_ready_by_order(db, oid)
        _trigger_affiliate_commission_safe(db, order)

        if models.is_gift_order(db, order):
            order.partner_status = "GIFT_READY"
            db.commit()
            _invalidate_runtime_caches_safe()
            return {
                "ok": True,
                "success": True,
                "status": order.status,
                "msg": f"Đã duyệt đơn quà tặng #{oid} — Chờ người nhận mở quà.",
                "order": _json_safe(order.to_dict()),
            }, 200

        order_dict = order.to_dict()
        stype = _resolve_order_service_type(order, oid)
        partner_warning = None

        try:
            if stype in ("chungsuc", "hotlike", "mxh"):
                from services.fulfillment import fulfill_single_order
                f_res = fulfill_single_order(
                    oid,
                    force=True,
                    resolve_uid_remote=True,
                    notify_fail=True,
                    partner_timeout=5.5,
                )
                if not f_res.get("ok"):
                    partner_warning = str(
                        f_res.get("error") or "Đối tác báo lỗi, đơn vẫn được giữ trạng thái PAID để đẩy lại."
                    )
                    db.expire_all()
                    post_o = db.get(models.Order, oid)
                    if post_o is not None and str(post_o.status or "").upper() in ("PAID", "DISPATCHING", "FAILED"):
                        post_o.status = "PAID"
                        post_o.partner_status = "APPROVED"
                        post_o.updated_at = now_gmt7()
                        db.commit()
            elif stype == "locket":
                from services.fulfillment import complete_locket_order_in_db
                complete_locket_order_in_db(db, order, now_dt=now_dt, notify_customer=False)
        except Exception as partner_exc:
            db.rollback()
            partner_warning = f"Lỗi đẩy đối tác ({partner_exc}); đơn vẫn đã lưu trạng thái PAID/APPROVED."

        db.expire_all()
        order = db.get(models.Order, oid) or order
        if hasattr(models, "BundleOrderMap"):
            try:
                child_bmap = (
                    db.query(models.BundleOrderMap)
                    .filter(models.BundleOrderMap.child_order_code == oid)
                    .first()
                )
                if child_bmap is not None:
                    post_st = str(order.status or "").strip().upper()
                    if post_st in ("COMPLETED", "DONE"):
                        child_bmap.status = "COMPLETED"
                    elif post_st in ("PROCESSING", "PAID") and not partner_warning:
                        child_bmap.status = "DISPATCHED"
                    elif post_st == "FAILED":
                        child_bmap.status = "FAILED"
                    db.commit()
            except Exception:
                db.rollback()
        _invalidate_runtime_caches_safe()

        try:
            from services.telegram_customer_service import notify_customer_order_status
            post_status_up = str(order.status or "").strip().upper()
            notify_customer_order_status(
                order,
                "COMPLETED" if post_status_up in ("COMPLETED", "DONE", "SUCCESS") else "PAID",
            )
        except Exception:
            pass

        msg = f"Đã duyệt đơn #{oid} ({order.status})."
        if partner_warning:
            msg = f"Đã duyệt đơn #{oid} sang PAID, lưu ý: {partner_warning}"
        return {
            "ok": True,
            "success": True,
            "msg": msg,
            "partner_warning": partner_warning,
            "order": _json_safe(order.to_dict()),
        }, 200
    except Exception as e:
        db.rollback()
        return {"ok": False, "success": False, "error": str(e), "msg": str(e)}, 500
    finally:
        db.close()


def approve_order_internal(conn, order_code):
    """Unified order approval helper shared by Telegram webhook and /admin."""
    payload, status_code = approve_admin_order_in_db(order_code)
    return payload, status_code


@admin_bp.route("/api/admin/order/approve", methods=["POST"])
@admin_bp.route("/api/admin/order/<order_id>/approve", methods=["POST"])
@admin_required
def admin_approve_order_bp(order_id=None):
    data = safe_json_dict(request)
    oid = order_id or safe_str(data.get("order_id") or data.get("order_code"), max_len=64)
    payload, status_code = approve_order_internal(None, oid)
    return jsonify(payload), status_code


@admin_bp.route("/api/admin/order/update-target", methods=["POST"])
@admin_required
def admin_update_order_target_bp():
    return _admin_update_order_target_impl(safe_json_dict(request))


def _admin_update_order_target_impl(data):
    """
    Admin cập nhật target (UID / mã mời / username / link / email) cho MỌI dịch vụ & MỌI trạng thái
    (bao gồm PENDING, Hotlike, Locket, Premium, Chung Sức, MXH).
    Chấp nhận field `target` hoặc `new_target`.
    """
    from sqlalchemy import func
    from utils import clean_locket_username, extract_invite_code, clean_mxh_link

    oid = safe_str(data.get("order_id") or data.get("order_code"), max_len=64).upper()
    raw_target = safe_str(
        data.get("new_target") if data.get("new_target") is not None else data.get("target"),
        max_len=500,
    )
    if not oid:
        return jsonify({"ok": False, "success": False, "error": "Thiếu mã đơn hàng.", "msg": "Thiếu mã đơn hàng."}), 400
    if not raw_target:
        return jsonify({"ok": False, "success": False, "error": "Vui lòng nhập target mới.", "msg": "Vui lòng nhập target mới."}), 400

    db = models.SessionLocal()
    try:
        order = db.query(models.Order).filter(func.upper(models.Order.order_id) == oid).with_for_update().first()
        if not order:
            return jsonify({"ok": False, "success": False, "error": f"Không tìm thấy đơn #{oid}.", "msg": f"Không tìm thấy đơn #{oid}."}), 404

        if str(order.status or "PENDING").upper() not in _ADMIN_EDIT_STATES or admin_order_has_provider(order):
            return jsonify({"ok": False, "success": False, "msg": "Không thể sửa mục tiêu đơn đã đẩy hoặc đã kết thúc."}), 409
        stype = _resolve_order_service_type(order, oid)
        prev_target = str(order.target or order.link or order.username or order.uid or order.code or "")

        if stype == "hotlike":
            cleaned = re.sub(r"\s+", "", raw_target)
            if not re.fullmatch(r"[0-9]{5,25}", cleaned):
                return jsonify({"ok": False, "success": False, "error": "UID Liên Quân phải gồm 5–25 chữ số.", "msg": "UID Liên Quân phải gồm 5–25 chữ số."}), 400
            order.uid = cleaned
            order.code = cleaned
            order.raw_code = cleaned
            order.target = cleaned
        elif stype == "chungsuc":
            cleaned = extract_invite_code(raw_target)
            if not cleaned or len(cleaned) < 4:
                return jsonify({"ok": False, "success": False, "error": "Mã mời Chung Sức không hợp lệ.", "msg": "Mã mời Chung Sức không hợp lệ."}), 400
            order.code = cleaned
            order.raw_code = raw_target
            order.target = cleaned
        elif stype == "locket":
            cleaned = clean_locket_username(raw_target)
            if not cleaned:
                return jsonify({"ok": False, "success": False, "error": "Username Locket không hợp lệ.", "msg": "Username Locket không hợp lệ."}), 400
            order.username = cleaned
            order.target = cleaned
        elif stype == "mxh":
            cleaned = clean_mxh_link(raw_target)
            if not cleaned or len(cleaned) < 4 or any(ch.isspace() for ch in cleaned):
                return jsonify({"ok": False, "success": False, "error": "Link/ID MXH không hợp lệ.", "msg": "Link/ID MXH không hợp lệ."}), 400
            order.link = cleaned
            order.target = cleaned
        else:
            cleaned = raw_target
            order.target = cleaned

        order.needs_customer_update = False
        order.error_msg = None
        order.updated_at = now_gmt7()
        db.commit()
        db.refresh(order)

        bcode = str(getattr(order, "batch_code", None) or order.get_extra("batch_code") or "").strip().upper()
        if bcode:
            try:
                models.cleanup_or_sync_cart_batch(db, bcode)
            except Exception:
                db.rollback()

        order_payload = _json_safe(order.to_dict())
        # Last database step: writing the audit row closes this thread's shared session.
        try:
            from services.security_ops import log_admin_action
            log_admin_action(action="update_target", entity="order", entity_id=oid,
                             # Premium targets can carry an account login, so only say that it changed.
                             before=None if stype == "premium" else {"target": prev_target},
                             after={"target": "(đã đổi)" if stype == "premium" else cleaned})
        except Exception:
            pass

        _invalidate_runtime_caches_safe()
        return jsonify({
            "ok": True,
            "success": True,
            "order_id": order_payload["order_id"],
            "target": cleaned,
            "msg": f"Đã cập nhật mục tiêu đơn #{order_payload['order_id']} thành công!",
            "order": order_payload,
        }), 200
    except Exception as exc:
        db.rollback()
        current_app.logger.exception("Internal error in admin route: %s", exc)
        return jsonify({"ok": False, "success": False, "error": "Lỗi hệ thống nội bộ, vui lòng thử lại sau.", "msg": "Lỗi hệ thống nội bộ, vui lòng thử lại sau."}), 500
    finally:
        db.close()





def delete_admin_order_core(oid_raw: str) -> tuple[dict, int]:
    """Shared safe single-order deletion cleaning orphan GiftLink, PayForMeLink, empty CartBatch, and logs."""
    from sqlalchemy import or_, func
    from utils import clean_locket_username
    from app import (
        get_deleted_order_ids,
        add_deleted_order_id,
        clean_locket_account_cache,
    )

    oid = safe_str(oid_raw, max_len=64).upper()
    if not oid:
        return {"ok": False, "success": False, "msg": "Thiếu mã đơn cần xóa"}, 400

    add_deleted_order_id(oid)

    db = models.SessionLocal()
    deleted_username = None
    deleted_uid = None
    deleted_service = None
    deleted_batch_code = None
    voucher_restored = None
    try:
        db_order = db.query(models.Order).filter(func.upper(models.Order.order_id) == oid).first()
        if db_order:
            deleted_username = db_order.username
            deleted_uid = db_order.uid
            deleted_service = _resolve_order_service_type(db_order, oid)
            ord_st = str(db_order.status or "").strip().upper()
            deleted_batch_code = str(
                getattr(db_order, "batch_code", None) or db_order.get_extra("batch_code") or ""
            ).strip().upper() or None
            if not deleted_batch_code and oid.startswith(("CART", "BATCH")) and "-" in oid:
                deleted_batch_code = oid.rsplit("-", 1)[0].strip().upper() or None
            if ord_st not in ("COMPLETED", "DONE", "SUCCESS"):
                v_res = models.refund_voucher_for_order_item(
                    db, db_order, reason=f"Admin xóa đơn #{oid}"
                )
                if v_res.get("refunded") and int(v_res.get("amount") or 0) > 0:
                    voucher_restored = v_res
                    try:
                        from services.telegram_customer_service import notify_customer_order_status
                        notify_customer_order_status(db_order, "VOUCHER_REFUND", extra_info=v_res)
                    except Exception:
                        pass
                elif ord_st == "PENDING":
                    models.release_refund_voucher_for_order(db, db_order.order_id)
                    if deleted_batch_code:
                        sibling_exists = (
                            db.query(models.Order.order_id)
                            .filter(
                                models.Order.batch_code == deleted_batch_code,
                                models.Order.order_id != db_order.order_id,
                            )
                            .first()
                            is not None
                        )
                        if not sibling_exists:
                            models.release_refund_voucher_for_order(db, deleted_batch_code)
            db.delete(db_order)
            db.flush()

        # High #13: NEVER delete RefundVoucher with remaining balance > 0!
        db.query(models.RefundVoucher).filter(
            or_(
                func.upper(models.RefundVoucher.order_id) == oid,
                func.upper(models.RefundVoucher.order_code) == oid,
            ),
            func.coalesce(models.RefundVoucher.remaining_amount, models.RefundVoucher.amount, 0) <= 0,
            func.upper(func.coalesce(models.RefundVoucher.status, "")) != "ACTIVE",
        ).delete(synchronize_session=False)
        db.query(models.ActivationLog).filter(
            func.upper(models.ActivationLog.order_id) == oid
        ).delete(synchronize_session=False)

        affected_batches = {deleted_batch_code} if deleted_batch_code else set()
        _delete_orphan_links_and_empty_batches(db, [oid], affected_batches)
        db.commit()

        is_locket_deleted = (deleted_service == "locket") if deleted_service else oid.startswith(("LK", "DIRECT"))
        if is_locket_deleted:
            clean_u = clean_locket_username(deleted_username).lower() if deleted_username else ""
            has_other_completed = False
            if clean_u or deleted_uid:
                locket_filter = (models.Order.service_type == "locket") | (
                    ((models.Order.service_type.is_(None)) | (models.Order.service_type == ""))
                    & (
                        (models.Order.order_id.like("LK%"))
                        | (models.Order.order_id.like("DIRECT%"))
                    )
                )
                q = db.query(models.Order).filter(
                    locket_filter,
                    models.Order.status == "COMPLETED",
                )
                conds = []
                if clean_u:
                    conds.append(func.lower(models.Order.username) == clean_u)
                if deleted_uid:
                    conds.append(models.Order.uid == deleted_uid)
                q = q.filter(or_(*conds))
                deleted_ids = get_deleted_order_ids()
                for rem_o in q.all():
                    if str(rem_o.order_id).strip().upper() not in deleted_ids:
                        has_other_completed = True
                        break
            if not has_other_completed:
                clean_locket_account_cache(deleted_username, deleted_uid)
    except Exception as exc:
        db.rollback()
        return {"ok": False, "success": False, "error": str(exc), "msg": str(exc)}, 500
    finally:
        db.close()

    _invalidate_runtime_caches_safe()
    msg_out = f"Đã xóa vĩnh viễn đơn #{oid}"
    if voucher_restored and int(voucher_restored.get("amount") or 0) > 0:
        msg_out += (
            f" và hoàn {format_currency_vnd(voucher_restored['amount'])} về voucher "
            f"{voucher_restored.get('code')} (còn {format_currency_vnd(voucher_restored.get('remaining_after') or 0)})"
        )
    return {
        "ok": True,
        "success": True,
        "voucher_restored": voucher_restored,
        "msg": msg_out,
    }, 200


@admin_bp.route("/api/admin/order/delete", methods=["POST"])
@admin_required
def admin_delete_order_bp():
    data = safe_json_dict(request)
    oid = safe_str(data.get("order_id") or data.get("order_code"), max_len=64).upper()
    res_body, status_code = delete_admin_order_core(oid)
    return jsonify(res_body), status_code





def _execute_bulk_delete_orders(order_codes):
    """Delete orders and related gift_links / zero-balance vouchers / activation_logs cleanly (SQLite & Postgres)."""
    from sqlalchemy import or_, func

    norm_codes = list(dict.fromkeys(
        str(c).strip().upper()
        for c in (order_codes or [])
        if c is not None and str(c).strip()
    ))
    if not norm_codes:
        return {"ok": False, "success": False, "error": "Danh sách mã đơn không được để trống.", "msg": "Danh sách mã đơn không được để trống."}, 400
    if len(norm_codes) > 100:
        return {"ok": False, "success": False, "error": "Chỉ xử lý tối đa 100 đơn mỗi lần.", "msg": "Chỉ xử lý tối đa 100 đơn mỗi lần."}, 400

    db = models.SessionLocal()
    deleted_codes = []
    locket_targets = []
    deleted_count = 0
    try:
        existing_orders = (
            db.query(models.Order)
            .filter(func.upper(models.Order.order_id).in_(norm_codes))
            .all()
        )
        existing_map = {}
        real_ids = []
        affected_batches = set()
        for ord_obj in existing_orders:
            oid_up = str(ord_obj.order_id or "").strip().upper()
            existing_map[oid_up] = ord_obj
            real_ids.append(ord_obj.order_id)
            ord_st = str(ord_obj.status or "").strip().upper()
            bcode = str(getattr(ord_obj, "batch_code", None) or ord_obj.get_extra("batch_code") or "").strip().upper()
            if not bcode and oid_up.startswith(("CART", "BATCH")) and "-" in oid_up:
                bcode = oid_up.rsplit("-", 1)[0].strip().upper()
            if bcode:
                affected_batches.add(bcode)
            if ord_st not in ("COMPLETED", "DONE", "SUCCESS"):
                v_res = models.refund_voucher_for_order_item(
                    db, ord_obj, reason=f"Admin xóa hàng loạt đơn #{oid_up}"
                )
                if not v_res.get("refunded") and ord_st == "PENDING":
                    models.release_refund_voucher_for_order(db, ord_obj.order_id)
                    if bcode:
                        remaining_siblings = (
                            db.query(models.Order.order_id)
                            .filter(
                                models.Order.batch_code == bcode,
                                ~func.upper(models.Order.order_id).in_(norm_codes),
                            )
                            .first()
                            is not None
                        )
                        if not remaining_siblings:
                            models.release_refund_voucher_for_order(db, bcode)
            if _resolve_order_service_type(ord_obj, oid_up) == "locket":
                locket_targets.append((ord_obj.username, ord_obj.uid))

        deleted_codes = [code for code in norm_codes if code in existing_map]
        all_target_ids = list(set(norm_codes + real_ids))

        # High #13: NEVER delete RefundVoucher with remaining balance > 0!
        db.query(models.RefundVoucher).filter(
            or_(
                func.upper(models.RefundVoucher.order_id).in_(norm_codes),
                func.upper(models.RefundVoucher.order_code).in_(norm_codes),
            ),
            func.coalesce(models.RefundVoucher.remaining_amount, models.RefundVoucher.amount, 0) <= 0,
            func.upper(func.coalesce(models.RefundVoucher.status, "")) != "ACTIVE",
        ).delete(synchronize_session=False)
        db.query(models.ActivationLog).filter(
            func.upper(models.ActivationLog.order_id).in_(norm_codes)
        ).delete(synchronize_session=False)

        deleted_count = (
            db.query(models.Order)
            .filter(models.Order.order_id.in_(all_target_ids))
            .delete(synchronize_session=False)
        )
        db.flush()
        _delete_orphan_links_and_empty_batches(db, norm_codes, affected_batches)
        db.commit()
    except Exception as exc:
        db.rollback()
        return {"ok": False, "success": False, "error": str(exc), "msg": str(exc)}, 500
    finally:
        db.close()

    try:
        from app import add_deleted_order_id, clean_locket_account_cache
        for code in norm_codes:
            add_deleted_order_id(code)
        for u, uid in locket_targets:
            clean_locket_account_cache(u, uid)
    except Exception:
        pass
    _invalidate_runtime_caches_safe()

    final_deleted = int(deleted_count or 0)
    return {
        "ok": True,
        "success": True,
        "action": "delete",
        "deleted": final_deleted,
        "deleted_count": final_deleted,
        "deleted_codes": deleted_codes,
        "succeeded": deleted_codes,
        "failed": [],
        "msg": f"Đã xóa thành công {final_deleted} đơn hàng!",
    }, 200


@admin_bp.route("/api/admin/orders/bulk-delete", methods=["POST"])
@admin_required
def admin_bulk_delete_orders_bp():
    data = safe_json_dict(request)
    raw_codes = data.get("order_codes")
    if raw_codes is None:
        raw_codes = data.get("order_ids")
    if not isinstance(raw_codes, (list, tuple)):
        raw_codes = []
    res_body, status_code = _execute_bulk_delete_orders(raw_codes)
    return jsonify(res_body), status_code


@admin_bp.route("/api/admin/orders/batch-action", methods=["POST"])
@admin_bp.route("/api/admin/orders/bulk", methods=["POST"])
@admin_bp.route("/api/admin/orders/bulk-action", methods=["POST"])
@admin_required
def admin_bulk_orders_bp():
    from concurrent.futures import ThreadPoolExecutor, as_completed, TimeoutError as FuturesTimeoutError
    from flask import current_app
    from sqlalchemy import or_

    started = time.monotonic()
    data = safe_json_dict(request)
    action = safe_str(data.get("action"), max_len=32).lower()
    if action not in ("approve", "complete", "push", "delete"):
        return jsonify({
            "ok": False,
            "success": False,
            "error": "Hành động không hợp lệ (chỉ hỗ trợ approve, complete, push hoặc delete).",
            "msg": "Hành động không hợp lệ (chỉ hỗ trợ approve, complete, push hoặc delete).",
        }), 400

    raw_codes = data.get("order_ids")
    if raw_codes is None:
        raw_codes = data.get("order_codes")
    if not isinstance(raw_codes, (list, tuple)):
        raw_codes = []

    order_codes = list(dict.fromkeys(
        str(c).strip().upper()
        for c in raw_codes
        if c is not None and str(c).strip()
    ))

    batch_code = str(data.get("batch_code") or data.get("cart_id") or "").strip().upper()
    if batch_code and not order_codes:
        db_batch = models.SessionLocal()
        try:
            q = db_batch.query(models.Order)
            if hasattr(models.Order, "batch_code"):
                q = q.filter(or_(
                    models.Order.batch_code == batch_code,
                    models.Order.order_id.like(f"{batch_code}-%"),
                ))
            else:
                q = q.filter(models.Order.order_id.like(f"{batch_code}-%"))
            batch_rows = q.order_by(models.Order.order_id.asc()).all()
            if action in ("approve", "push"):
                pending_rows = [
                    r for r in batch_rows
                    if str(r.status or "").strip().upper() not in ("COMPLETED", "DONE", "CANCELLED")
                ]
                target_rows = pending_rows if pending_rows else batch_rows
            else:
                target_rows = batch_rows
            order_codes = [str(r.order_id).strip().upper() for r in target_rows if r.order_id]
        except Exception:
            _safe_rollback(db_batch)
            raise
        finally:
            db_batch.close()

    if not order_codes:
        err_empty = f"Không tìm thấy đơn hàng nào trong giỏ #{batch_code}." if batch_code else "Danh sách mã đơn không được để trống."
        return jsonify({
            "ok": False,
            "success": False,
            "error": err_empty,
            "msg": err_empty,
        }), 400
    if len(order_codes) > 50:
        return jsonify({
            "ok": False,
            "success": False,
            "error": "Chỉ xử lý tối đa 50 đơn mỗi lần.",
            "msg": "Chỉ xử lý tối đa 50 đơn mỗi lần.",
        }), 400

    if action == "delete":
        res_body, status_code = _execute_bulk_delete_orders(order_codes)
        return jsonify(res_body), status_code

    if action == "complete":
        succeeded, failed, remaining_codes = [], [], []
        has_more = False
        from app import _admin_update_order_status_impl
        # Use the same authenticated state machine as single-order completion.
        for idx, code in enumerate(order_codes):
            if (time.monotonic() - started) >= _BATCH_TIME_BUDGET_SEC:
                has_more = True
                remaining_codes = order_codes[idx:]
                break
            result = _admin_update_order_status_impl({"order_id": code, "status": "COMPLETED"})
            response = current_app.make_response(result)
            payload = response.get_json() or {}
            if response.status_code < 300 and payload.get("success"):
                succeeded.append(code)
            else:
                failed.append({"order_id": code, "order_code": code, "error": payload.get("msg") or "Không thể hoàn thành."})
        remaining_count = len(remaining_codes)
        msg_complete = f"Đã hoàn tất {len(succeeded)}/{len(order_codes)} đơn hàng!"
        if has_more:
            msg_complete = (
                f"Đã hoàn tất {len(succeeded)}/{len(order_codes)} đơn hàng "
                f"(dừng theo giới hạn thời gian, còn {remaining_count} đơn)."
            )
        return jsonify({
            "ok": True,
            "success": True,
            "action": "complete",
            "batch_code": batch_code or None,
            "total_count": len(order_codes),
            "success_count": len(succeeded),
            "failed_count": len(failed),
            "succeeded": succeeded,
            "failed": failed,
            "has_more": has_more,
            "remaining_count": remaining_count,
            "remaining_codes": remaining_codes,
            "msg": msg_complete,
        }), 200

    # Dynamic Bundle Builder: dispatch Combo parent batches idempotently via dispatch_bundle_children()
    if batch_code and action in ("approve", "push") and hasattr(models, "BundleOrderMap"):
        db_bchk = models.SessionLocal()
        try:
            has_bmaps = (
                db_bchk.query(models.BundleOrderMap.id)
                .filter(models.BundleOrderMap.parent_order_code == batch_code)
                .first()
                is not None
            )
            if has_bmaps:
                now_dt_b = now_gmt7()
                b_children = (
                    db_bchk.query(models.Order)
                    .filter(models.Order.order_id.in_(order_codes))
                    .all()
                )
                if not b_children or any(not admin_order_has_payment(ch) for ch in b_children):
                    return jsonify({"ok": False, "success": False, "msg": "Combo chưa được đối soát thanh toán."}), 409
                for ch in b_children:
                    if str(ch.status or "").strip().upper() in ("PENDING", "WAITING_PAYMENT", "PARTIAL_PAID", "EXPIRED"):
                        ch.status = "PAID"
                        ch.partner_status = "APPROVED"
                        ch.paid_at = ch.paid_at or now_dt_b
                        if hasattr(ch, "updated_at"):
                            ch.updated_at = now_dt_b
                db_bchk.commit()
                for ch in b_children:
                    _trigger_affiliate_commission_safe(db_bchk, ch)
        except Exception:
            db_bchk.rollback()
            raise
        finally:
            db_bchk.close()

        if has_bmaps:
            if (time.monotonic() - started) >= _BATCH_TIME_BUDGET_SEC:
                return jsonify({
                    "ok": True,
                    "success": True,
                    "action": action,
                    "is_bundle": True,
                    "batch_code": batch_code,
                    "total_count": len(order_codes),
                    "success_count": 0,
                    "failed_count": 0,
                    "succeeded": [],
                    "failed": [],
                    "has_more": True,
                    "remaining_count": len(order_codes),
                    "remaining_codes": list(order_codes),
                    "msg": f"Combo #{batch_code} vượt giới hạn thời gian xử lý; còn {len(order_codes)} đơn.",
                }), 200
            from services.bundle_service import dispatch_bundle_children
            d_res = dispatch_bundle_children(batch_code, db=None, force=(action == "push"))
            _invalidate_runtime_caches_safe()
            res_items = list(d_res.get("results") or [])
            succeeded = [str(r.get("child_order_code") or "") for r in res_items if r.get("ok")]
            failed = [
                {
                    "order_id": str(r.get("child_order_code") or ""),
                    "order_code": str(r.get("child_order_code") or ""),
                    "error": str(r.get("error") or "Lỗi xử lý đơn con"),
                }
                for r in res_items
                if not r.get("ok")
            ]
            act_label = "duyệt" if action == "approve" else "đẩy"
            return jsonify({
                "ok": bool(d_res.get("ok")),
                "success": bool(d_res.get("ok")),
                "action": action,
                "is_bundle": True,
                "batch_code": batch_code,
                "total_count": len(res_items),
                "success_count": len(succeeded),
                "failed_count": len(failed),
                "succeeded": succeeded,
                "failed": failed,
                "has_more": False,
                "remaining_count": 0,
                "remaining_codes": [],
                "dispatch": d_res,
                "msg": (
                    f"Đã {act_label} Combo #{batch_code}: "
                    f"{d_res.get('dispatched_count', 0)} đẩy mới, "
                    f"{d_res.get('skipped_count', 0)} đã xử lý, "
                    f"{len(failed)} lỗi."
                ),
            }), 200

    # Concurrent approve / push inside 1 HTTP request using ThreadPoolExecutor(max_workers=4)
    app_obj = current_app._get_current_object()

    def _process_one_order(code: str):
        with app_obj.app_context():
            try:
                if action == "push":
                    from app import _admin_push_order_db_core
                    res, sc = _admin_push_order_db_core(code)
                else:
                    res, sc = approve_admin_order_in_db(code)
                return code, res, int(sc or 500), None
            except Exception as exc:
                return code, None, 500, str(exc) or "Không thể xử lý đơn"
            finally:
                try:
                    models.SessionLocal.remove()
                except Exception:
                    pass

    raw_results = {}
    remaining_codes = []
    has_more = False
    if len(order_codes) == 1:
        if (time.monotonic() - started) >= _BATCH_TIME_BUDGET_SEC:
            has_more = True
            remaining_codes = list(order_codes)
        else:
            c0, r0, sc0, err0 = _process_one_order(order_codes[0])
            raw_results[c0] = (r0, sc0, err0)
    else:
        workers = min(4, len(order_codes))
        pool = ThreadPoolExecutor(max_workers=workers)
        try:
            for start_idx in range(0, len(order_codes), workers):
                if (time.monotonic() - started) >= _BATCH_TIME_BUDGET_SEC:
                    has_more = True
                    remaining_codes = list(order_codes[start_idx:])
                    break
                chunk = order_codes[start_idx:start_idx + workers]
                futs = {pool.submit(_process_one_order, code): code for code in chunk}
                rem_budget = max(0.05, _BATCH_TIME_BUDGET_SEC - (time.monotonic() - started))
                try:
                    for fut in as_completed(futs, timeout=rem_budget):
                        code, res, sc, err = fut.result()
                        raw_results[code] = (res, sc, err)
                except (FuturesTimeoutError, TimeoutError):
                    has_more = True
                    unfinished_chunk = [
                        code for _fut, code in futs.items()
                        if code not in raw_results
                    ]
                    for fut in futs:
                        fut.cancel()
                    remaining_codes = unfinished_chunk + list(order_codes[start_idx + workers:])
                    break
        finally:
            try:
                pool.shutdown(wait=not has_more, cancel_futures=has_more)
            except TypeError:
                pool.shutdown(wait=not has_more)

    remaining_set = set(remaining_codes)
    succeeded = []
    failed = []
    for code in order_codes:
        if code in remaining_set:
            continue
        res, status_code, err = raw_results.get(code, (None, 500, "Không nhận được kết quả xử lý"))
        if err is None and isinstance(res, dict) and res.get("ok") and status_code < 400:
            succeeded.append(code)
        else:
            err_msg = (
                err
                or ((res.get("error") or res.get("msg")) if isinstance(res, dict) else None)
                or ("Không thể duyệt đơn" if action == "approve" else "Không thể đẩy đơn")
            )
            failed.append({"order_id": code, "order_code": code, "error": err_msg})

    if batch_code:
        try:
            from services.fulfillment import sync_cart_batch_status
            sync_cart_batch_status(None, batch_code)
        except Exception:
            pass
    _invalidate_runtime_caches_safe()

    remaining_count = len(remaining_codes)
    act_label = "duyệt" if action == "approve" else "đẩy"
    msg_bulk = (
        f"Đã {act_label} thành công {len(succeeded)}/{len(order_codes)} đơn hàng"
        + (f" (giỏ #{batch_code})" if batch_code else "")
        + (f", lỗi {len(failed)} đơn" if failed else "")
        + (f", còn {remaining_count} đơn chưa xử lý hết." if has_more else ("." if failed else "!"))
    )
    return jsonify({
        "ok": True,
        "success": True,
        "action": action,
        "batch_code": batch_code or None,
        "total_count": len(order_codes),
        "success_count": len(succeeded),
        "failed_count": len(failed),
        "succeeded": succeeded,
        "failed": failed,
        "has_more": has_more,
        "remaining_count": remaining_count,
        "remaining_codes": remaining_codes,
        "msg": msg_bulk,
    }), 200



@admin_bp.route("/api/admin/github-sync", methods=["POST"])
@admin_bp.route("/api/admin/config/github", methods=["POST"])
@admin_required
def admin_github_sync_route():
    import requests
    from app import load_config, save_config, sync_file_to_github_now
    data = safe_json_dict(request)
    raw_token = safe_str(data.get("token"), max_len=512)
    token = "" if (not raw_token or set(raw_token) <= {"•", "*"}) else raw_token

    cfg = load_config()
    gh = cfg.setdefault("github", {})
    saved_repo = str(gh.get("repo") or cfg.get("github_repo") or "").strip()
    env_repo = str(os.environ.get("GITHUB_REPO") or "").strip()
    repo = str(data.get("repo") or "").strip() or saved_repo or env_repo or "cheatdth206/chungsuclienquan"
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repo) or ".." in repo:
        return jsonify({
            "success": False,
            "ok": False,
            "msg": "Tên repository GitHub không hợp lệ (chỉ chấp nhận định dạng owner/repo).",
        }), 400
    branch = str(data.get("branch") or gh.get("branch") or "main").strip() or "main"
    active_token = token or str(gh.get("token") or "").strip() or str(os.environ.get("GITHUB_TOKEN") or "").strip()

    if not active_token:
        return jsonify({
            "success": False,
            "ok": False,
            "msg": "Chưa có GitHub Personal Access Token trong cấu hình hoặc biến môi trường GITHUB_TOKEN. Vui lòng nhập Token để đồng bộ."
        }), 400

    cfg["github_repo"] = repo
    gh["repo"] = repo
    if token:
        gh["token"] = token
    gh["branch"] = branch
    gh["sync_enabled"] = True
    save_config(cfg, sync_github=False)

    headers = {
        "Accept": "application/vnd.github.v3+json",
        "User-Agent": "DTH-Admin-Sync",
        "Authorization": f"Bearer {active_token}"
    }

    try:
        test_res = requests.get(f"https://api.github.com/repos/{repo}", headers=headers, timeout=5)
        if test_res.status_code == 200:
            try:
                sync_file_to_github_now("config.json")
            except Exception:
                pass
            return jsonify({
                "success": True,
                "ok": True,
                "repo": repo,
                "msg": f"Đã lưu cấu hình và kết nối GitHub {repo} thành công!"
            })
        elif test_res.status_code == 404:
            return jsonify({
                "success": False,
                "ok": False,
                "msg": f"Không tìm thấy repository {repo} trên GitHub hoặc token chưa có quyền truy cập repo riêng tư."
            }), 400
        elif test_res.status_code == 401:
            return jsonify({
                "success": False,
                "ok": False,
                "msg": "GitHub Personal Access Token không hợp lệ hoặc đã hết hạn."
            }), 400
        else:
            return jsonify({
                "success": True,
                "ok": True,
                "msg": f"Đã lưu cấu hình GitHub {repo} (Mã phản hồi GitHub: {test_res.status_code}).",
                "repo": repo
            })
    except Exception as e:
        return jsonify({
            "success": True,
            "ok": True,
            "msg": f"Đã lưu cấu hình GitHub {repo} thành công! (Kết nối kiểm tra: {str(e)})",
            "repo": repo
        })


def _build_admin_page_ctx(active_page: str) -> dict:
    """Build template context dictionary for admin multi-page views."""
    cfg = _load_admin_cfg()
    is_sale, sale_pct = False, 0
    hotlike_service_status = {}
    hotlike_services, hotlike_default_service = [], None

    try:
        import app as app_module
        sale_fn = getattr(app_module, "is_sale_active", None)
        if callable(sale_fn):
            is_sale, sale_pct = sale_fn()
    except Exception:
        is_sale, sale_pct = False, 0

    try:
        import app as app_module
        status_fn = getattr(app_module, "_get_public_hotlike_service_status", None)
        if callable(status_fn):
            hotlike_service_status = status_fn() or {}
        services_fn = getattr(app_module, "build_hotlike_public_services", None)
        if callable(services_fn):
            hotlike_services, hotlike_default_service = services_fn(cfg, hotlike_service_status)
    except Exception:
        hotlike_service_status = {}
        hotlike_services, hotlike_default_service = [], None

    services_enabled = get_services_enabled(cfg.get("services_enabled"))
    try:
        import app as app_module
        loader_prem = getattr(app_module, "_load_premium_services_from_db", None)
        if callable(loader_prem):
            cfg["premium_services"] = loader_prem(cfg.get("premium_services", {}))
    except Exception:
        pass
    try:
        vip_tiers = models._load_vip_tiers()
    except Exception:
        vip_tiers = list(models.DEFAULT_VIP_TIERS)

    from services.admin_password_policy import admin_password_problems
    try:
        from services.security_auth import is_admin_2fa_enabled
        two_factor_active = is_admin_2fa_enabled("admin")
    except Exception:
        two_factor_active = False

    return {
        "admin_password_problems": admin_password_problems(get_admin_password()),
        "admin_2fa_active": two_factor_active,
        "active_page": active_page,
        "cfg": mask_config_secrets(cfg if isinstance(cfg, dict) else {}),
        "is_sale": is_sale,
        "sale_pct": sale_pct,
        "services_enabled": services_enabled,
        "hotlike_services": hotlike_services,
        "hotlike_default_service": hotlike_default_service,
        "hotlike_service_status": hotlike_service_status,
        "vip_tiers": vip_tiers,
    }


def _render_admin_subpage(template_name: str, active_page: str):
    """Redirect unauthenticated visitors to /admin/login or render the admin subpage."""
    if not is_admin_authenticated():
        next_param = urllib.parse.quote(request.path or "/admin", safe="/")
        return redirect(f"/admin/login?next={next_param}")
    return render_template(template_name, **_build_admin_page_ctx(active_page))


@admin_bp.route("/admin", methods=["GET"])
def admin_page():
    if not is_admin_authenticated():
        next_param = urllib.parse.quote(request.path or "/admin", safe="/")
        return redirect(f"/admin/login?next={next_param}", code=302)
    return render_template("admin/dashboard.html", **_build_admin_page_ctx("dashboard"))


@admin_bp.route("/admin/orders", methods=["GET"])
def admin_orders_page():
    return _render_admin_subpage("admin/orders.html", "orders")


@admin_bp.route("/admin/dashboard", methods=["GET"])
def admin_dashboard_page():
    return _render_admin_subpage("admin/dashboard.html", "dashboard")


@admin_bp.route("/admin/cashflow", methods=["GET"])
def admin_cashflow_page():
    return _render_admin_subpage("admin/cashflow.html", "cashflow")


@admin_bp.route("/admin/chungsuc", methods=["GET"])
def admin_chungsuc_page():
    return _render_admin_subpage("admin/chungsuc.html", "chungsuc")


@admin_bp.route("/admin/hotlike", methods=["GET"])
def admin_hotlike_page():
    return _render_admin_subpage("admin/hotlike.html", "hotlike")


@admin_bp.route("/admin/locket", methods=["GET"])
def admin_locket_page():
    return _render_admin_subpage("admin/locket.html", "locket")


@admin_bp.route("/admin/mxh", methods=["GET"])
def admin_mxh_page():
    return _render_admin_subpage("admin/mxh.html", "mxh")


@admin_bp.route("/admin/premium", methods=["GET"])
def admin_premium_page():
    return _render_admin_subpage("admin/premium.html", "premium")


@admin_bp.route("/admin/gifts", methods=["GET"])
def admin_gifts_page():
    return _render_admin_subpage("admin/gifts.html", "gifts")


@admin_bp.route("/admin/customers", methods=["GET"])
def admin_customers_page():
    return _render_admin_subpage("admin/customers.html", "customers")


@admin_bp.route("/admin/giftcodes", methods=["GET"])
def admin_giftcodes_page():
    return _render_admin_subpage("admin/giftcodes.html", "giftcodes")


@admin_bp.route("/admin/vouchers", methods=["GET"])
@admin_bp.route("/admin/refunds", methods=["GET"])
def admin_vouchers_page():
    return _render_admin_subpage("admin/vouchers.html", "vouchers")


def _get_customer_bot_status_safe() -> dict:
    """Safely read Customer Telegram Bot readiness status (NEVER exposes token/secret values)."""
    try:
        from services.telegram_customer_service import get_customer_bot_status
        res = get_customer_bot_status()
        if isinstance(res, dict):
            return {
                "configured": bool(res.get("configured")),
                "has_token": bool(res.get("has_token")),
                "has_webhook_secret": bool(res.get("has_webhook_secret")),
                "webhook_path": str(res.get("webhook_path") or "/api/telegram/customer-webhook"),
            }
    except Exception:
        pass
    return {
        "configured": False,
        "has_token": False,
        "has_webhook_secret": False,
        "webhook_path": "/api/telegram/customer-webhook",
    }


def _get_bank_api_status_safe(cfg: dict | None = None) -> dict:
    """Safely read Bank API key readiness status (NEVER exposes raw API key)."""
    try:
        import services.bank as bank_svc
        status_fn = getattr(bank_svc, "get_bank_api_key_status", None)
        if callable(status_fn):
            res = status_fn(cfg)
            if isinstance(res, dict):
                return res
    except Exception:
        pass
    return {
        "configured": False,
        "source": "",
        "masked_key": "",
        "auto_sync_enabled": False,
        "last_scan_at": None,
    }


@admin_bp.route("/admin/settings", methods=["GET"])
def admin_settings_page():
    if not is_admin_authenticated():
        next_param = urllib.parse.quote(request.path or "/admin/settings", safe="/")
        return redirect(f"/admin/login?next={next_param}")
    ctx = _build_admin_page_ctx("settings")
    ctx["customer_bot_status"] = _get_customer_bot_status_safe()
    ctx["bank_api_status"] = _get_bank_api_status_safe(ctx.get("cfg"))
    return render_template("admin/settings.html", **ctx)


@admin_bp.route("/admin/seo", methods=["GET"])
def admin_seo_page():
    return _render_admin_subpage("admin/seo.html", "seo")


@admin_bp.route("/admin/homepage", methods=["GET"])
@admin_bp.route("/admin/layout", methods=["GET"])
def admin_homepage_layout_page():
    """Bố cục trang chủ: bật/tắt dịch vụ hiển thị + Popup thông báo (tách khỏi /admin/settings)."""
    return _render_admin_subpage("admin/homepage.html", "homepage")


def _ensure_crm_table_ready():
    try:
        models.init_db()
    except Exception:
        pass


def _crm_normalize_phone(raw_val) -> str:
    norm = models.normalize_phone(raw_val)
    digits = re.sub(r"\D+", "", str(norm or ""))
    if digits.startswith("84") and 10 <= len(digits) <= 12:
        digits = "0" + digits[2:]
    return digits if len(digits) >= 8 else ""


def _resolve_crm_vip(total_spent: int, override_row, tiers: list) -> dict:
    spent = max(0, int(total_spent or 0))
    sorted_tiers = models._normalize_vip_tier_list(tiers)
    lowest_tier = sorted_tiers[0] if sorted_tiers else None

    matched = None
    next_tier = None
    for t in sorted_tiers:
        if spent >= int(t.get("min_spent") or 0):
            matched = t
        elif next_tier is None:
            next_tier = t

    auto_tier = str(matched.get("tier") or "STANDARD") if matched else "STANDARD"
    auto_label = str(matched.get("name") or "Thành viên") if matched else "Thành viên"
    auto_pct = int(matched.get("discount_pct") or 0) if matched else 0
    auto_color = str(matched.get("badge_color") or "#64748b") if matched else "#64748b"
    auto_accent = str(matched.get("accent_tier") or "stone") if matched else "stone"
    auto_index = int(matched.get("tier_index") or 0) if matched else 0
    auto_min = int(matched.get("min_spent") or 0) if matched else 0

    ov_tier = str(getattr(override_row, "vip_override_tier", "") or "").strip() if override_row else ""
    ov_pct_raw = getattr(override_row, "vip_override_discount_pct", None) if override_row else None
    has_override = bool(ov_tier or ov_pct_raw is not None)
    if has_override:
        ov_matched = models._match_override_tier(ov_tier, sorted_tiers)
        ov_pct = 0
        if ov_pct_raw is not None:
            try:
                ov_pct = max(0, min(50, int(ov_pct_raw)))
            except (TypeError, ValueError):
                ov_pct = 0
        elif ov_matched is not None:
            ov_pct = int(ov_matched.get("discount_pct") or 0)

        if ov_pct >= auto_pct and (ov_pct > 0 or ov_tier):
            final_pct = max(auto_pct, ov_pct)
            max_cfg_pct = max((int(t.get("discount_pct") or 0) for t in sorted_tiers), default=0)
            if ov_matched is not None:
                final_tier_key = str(ov_matched.get("tier") or ov_tier or "CUSTOM_VIP")
                final_label = str(ov_matched.get("name") or ov_tier)
                final_color = str(ov_matched.get("badge_color") or "#c5a059")
                final_accent = str(ov_matched.get("accent_tier") or "gold")
                final_index = int(ov_matched.get("tier_index") or 0)
                ov_next = next(
                    (t for t in sorted_tiers if int(t.get("tier_index") or 0) > final_index and int(t.get("discount_pct") or 0) > final_pct),
                    None,
                )
            else:
                final_tier_key = ov_tier or "CUSTOM_VIP"
                final_label = ov_tier or f"VIP Đặc Cách ({final_pct}%)"
                final_color = "#c5a059" if final_pct >= max_cfg_pct else "#38bdf8"
                final_accent = "sovereign" if final_pct >= max_cfg_pct else "champagne"
                final_index = len(sorted_tiers) if (sorted_tiers and final_pct >= max_cfg_pct) else auto_index
                ov_next = next(
                    (t for t in sorted_tiers if int(t.get("discount_pct") or 0) > final_pct and int(t.get("min_spent") or 0) > spent),
                    None,
                )

            base_min = int(ov_matched.get("min_spent") or 0) if ov_matched is not None else auto_min
            if spent < base_min:
                base_min = 0
            needed, progress_pct, is_max_tier = models._compute_vip_progress(spent, base_min, ov_next)
            return {
                "vip_tier": final_tier_key,
                "vip_tier_label": final_label,
                "vip_discount_pct": final_pct,
                "badge_color": final_color,
                "accent_tier": final_accent,
                "is_vip": final_pct > 0,
                "is_vip_override": True,
                "vip_override_tier": ov_tier,
                "vip_override_discount_pct": ov_pct_raw,
                "next_tier_name": ov_next["name"] if ov_next else None,
                "next_tier_min_spent": int(ov_next["min_spent"]) if ov_next else 0,
                "next_tier_discount_pct": int(ov_next["discount_pct"]) if ov_next else 0,
                "next_tier_needed": needed,
                "amount_to_next_tier": needed,
                "progress_pct": progress_pct,
                "is_max_tier": is_max_tier,
                "current_tier_index": final_index,
                "next_tier_index": int(ov_next["tier_index"]) if ov_next else None,
            }

    target_next = next_tier if matched else (next_tier or lowest_tier)
    needed, progress_pct, is_max_tier = models._compute_vip_progress(spent, auto_min if matched else 0, target_next)
    return {
        "vip_tier": auto_tier,
        "vip_tier_label": auto_label,
        "vip_discount_pct": auto_pct,
        "badge_color": auto_color,
        "accent_tier": auto_accent,
        "is_vip": auto_pct > 0,
        "is_vip_override": False,
        "vip_override_tier": ov_tier,
        "vip_override_discount_pct": ov_pct_raw,
        "next_tier_name": target_next["name"] if target_next else None,
        "next_tier_min_spent": int(target_next["min_spent"]) if target_next else 0,
        "next_tier_discount_pct": int(target_next["discount_pct"]) if target_next else 0,
        "next_tier_needed": needed,
        "amount_to_next_tier": needed,
        "progress_pct": progress_pct,
        "is_max_tier": is_max_tier,
        "current_tier_index": auto_index,
        "next_tier_index": int(target_next["tier_index"]) if target_next else None,
    }


def _collect_customer_target(targets_map: dict, order_obj, extra: dict):
    stype = str(getattr(order_obj, "service_type", "") or "").strip().lower()
    if stype in ("hotlike", "chungsuc"):
        uid_val = str(getattr(order_obj, "uid", "") or getattr(order_obj, "code", "") or "").strip()
        if uid_val and uid_val.upper() != "GIFT_PENDING":
            pname = str(extra.get("player_name") or extra.get("character_name") or "").strip()
            existing = targets_map["lq"].get(uid_val)
            if not existing or (pname and not existing.get("label")):
                targets_map["lq"][uid_val] = {"type": "lq", "value": uid_val, "label": pname}
    elif stype == "locket":
        u_val = str(
            getattr(order_obj, "username", "")
            or getattr(order_obj, "target", "")
            or extra.get("locket_username")
            or getattr(order_obj, "uid", "")
            or ""
        ).strip().lstrip("@")
        if u_val and u_val.upper() != "GIFT_PENDING":
            dname = str(extra.get("display_name") or "").strip()
            existing = targets_map["locket"].get(u_val.lower())
            if not existing or (dname and not existing.get("label")):
                targets_map["locket"][u_val.lower()] = {"type": "locket", "value": u_val, "label": dname}
    elif stype == "mxh":
        l_val = str(
            getattr(order_obj, "link", "")
            or getattr(order_obj, "target", "")
            or getattr(order_obj, "uid", "")
            or ""
        ).strip()
        if l_val and l_val.upper() != "GIFT_PENDING":
            targets_map["mxh"].setdefault(l_val.lower(), {"type": "mxh", "value": l_val, "label": str(extra.get("platform") or "")})
    elif stype == "premium":
        t_val = str(
            getattr(order_obj, "target", "")
            or extra.get("target")
            or getattr(order_obj, "uid", "")
            or ""
        ).strip()
        if t_val and t_val.upper() != "GIFT_PENDING":
            targets_map["premium"].setdefault(t_val.lower(), {"type": "premium", "value": t_val, "label": str(extra.get("platform") or "")})


@admin_bp.route("/api/admin/customers", methods=["GET"])
@admin_required
def admin_list_customers():
    """CRM Khách Hàng Thân Thiết gom nhóm toàn bộ Order + RefundVoucher + CustomerNoteVip theo SĐT Zalo."""
    _ensure_crm_table_ready()
    db = models.SessionLocal()
    try:
        # Chỉ SELECT các cột CRM cần (không nạp entity 40+ cột): giảm mạnh RAM/CPU mỗi lần mở trang.
        orders = db.query(
            models.Order.order_id,
            models.Order.service_type,
            models.Order.status,
            models.Order.amount,
            models.Order.created_at,
            models.Order.paid_at,
            models.Order.zalo,
            models.Order.uid,
            models.Order.username,
            models.Order.code,
            models.Order.link,
            models.Order.target,
            models.Order.package_id,
            models.Order.package_type,
            models.Order.quantity,
            models.Order.cost_amount,
            models.Order.extra_data,
        ).order_by(models.Order.created_at.desc()).all()
        vouchers = db.query(models.RefundVoucher).all()
        notes = db.query(models.CustomerNoteVip).all()
        tiers = models._load_vip_tiers()
        cfg = config_manager.load_config() or {}

        notes_by_phone = {}
        for n in notes:
            np = _crm_normalize_phone(n.zalo_phone)
            if np:
                notes_by_phone[np] = n

        paid_statuses = {"PAID", "DISPATCHING", "PROCESSING", "COMPLETED", "DONE", "SUCCESS"}
        failed_statuses = {"FAILED", "MANUAL_REVIEW"}
        pending_statuses = {"PENDING", "WAITING_PAYMENT", "PARTIAL_PAID"}

        grouped = {}

        def _ensure_bucket(phone: str):
            b = grouped.get(phone)
            if b is None:
                b = {
                    "zalo_phone": phone,
                    "total_cash_paid": 0,
                    "total_voucher_used": 0,
                    "total_gross_spent": 0,
                    "total_orders": 0,
                    "success_orders": 0,
                    "failed_orders": 0,
                    "pending_orders": 0,
                    "voucher_count": 0,
                    "active_voucher_count": 0,
                    "active_voucher_balance": 0,
                    "last_order_dt": None,
                    "targets": {"lq": {}, "locket": {}, "mxh": {}, "premium": {}},
                }
                grouped[phone] = b
            return b

        for o in orders:
            phone = _crm_normalize_phone(o.zalo)
            if not phone:
                continue
            b = _ensure_bucket(phone)
            st = str(o.status or "PENDING").strip().upper()
            ex = models._parse_order_extra_safe(o)
            fin = models.extract_order_financials(o, cfg=cfg)

            b["total_orders"] += 1
            if st in paid_statuses:
                b["success_orders"] += 1
                b["total_cash_paid"] += fin["cash_paid_amount"]
                b["total_voucher_used"] += fin["voucher_used_amount"]
                b["total_gross_spent"] += fin["gross_amount"]
            elif st in failed_statuses:
                b["failed_orders"] += 1
            elif st in pending_statuses:
                b["pending_orders"] += 1

            _collect_customer_target(b["targets"], o, ex)

            dt = o.paid_at or o.created_at
            if dt is not None:
                dt_vn = dt.astimezone(models.VN_TZ) if dt.tzinfo is not None else dt.replace(tzinfo=models.VN_TZ)
                if b["last_order_dt"] is None or dt_vn > b["last_order_dt"]:
                    b["last_order_dt"] = dt_vn

        for v in vouchers:
            vd = v.to_dict()
            bp = _crm_normalize_phone(vd.get("bound_target"))
            if not bp:
                continue
            b = _ensure_bucket(bp)
            b["voucher_count"] += 1
            if str(vd.get("status") or "").upper() == "ACTIVE":
                rem = max(0, int(vd.get("remaining_amount") or 0))
                if rem > 0:
                    b["active_voucher_count"] += 1
                    b["active_voucher_balance"] += rem

        for np in notes_by_phone.keys():
            _ensure_bucket(np)

        customers = []
        vip_count = 0
        repeat_count = 0
        repeat_cash_total = 0

        for phone, b in grouped.items():
            note_row = notes_by_phone.get(phone)
            vip_meta = _resolve_crm_vip(b["total_cash_paid"], note_row, tiers)
            if vip_meta["is_vip"] or vip_meta["is_vip_override"]:
                vip_count += 1
            if b["success_orders"] >= 2 or b["total_orders"] >= 2:
                repeat_count += 1
                repeat_cash_total += b["total_cash_paid"]

            flat_targets = (
                list(b["targets"]["lq"].values())[:6]
                + list(b["targets"]["locket"].values())[:6]
                + list(b["targets"]["mxh"].values())[:5]
                + list(b["targets"]["premium"].values())[:4]
            )
            last_dt = b["last_order_dt"]
            customers.append({
                "zalo_phone": phone,
                "display_alias": (note_row.display_alias or "") if note_row else "",
                "admin_note": (note_row.admin_note or "") if note_row else "",
                "total_cash_paid": b["total_cash_paid"],
                "total_cash_paid_formatted": format_currency_vnd(b["total_cash_paid"]),
                "total_voucher_used": b["total_voucher_used"],
                "total_voucher_used_formatted": format_currency_vnd(b["total_voucher_used"]),
                "total_gross_spent": b["total_gross_spent"],
                "total_orders": b["total_orders"],
                "success_orders": b["success_orders"],
                "failed_orders": b["failed_orders"],
                "pending_orders": b["pending_orders"],
                "voucher_count": b["voucher_count"],
                "active_voucher_count": b["active_voucher_count"],
                "active_voucher_balance": b["active_voucher_balance"],
                "active_voucher_balance_formatted": format_currency_vnd(b["active_voucher_balance"]),
                "targets": flat_targets,
                "last_order_at": models.format_datetime_vn(last_dt) if last_dt else "",
                "last_order_at_ts": int(last_dt.timestamp()) if last_dt else 0,
                **vip_meta,
            })

        customers.sort(key=lambda c: (-c["total_cash_paid"], -c["total_orders"], -c["last_order_at_ts"]))
        total_customers = len(customers)
        repeat_rate_pct = round((repeat_count * 100.0) / total_customers, 1) if total_customers > 0 else 0.0
        all_cash_total = sum(int(c.get("total_cash_paid") or 0) for c in customers)
        one_time_customers_count = max(0, total_customers - repeat_count)
        one_time_cash_total = max(0, all_cash_total - repeat_cash_total)

        # === Phân trang + lọc phía server ===
        # Trước đây endpoint trả TOÀN BỘ khách (đo thực tế: 20k đơn -> 19,4MB JSON/lần mở trang).
        # Nay trả từng trang (mặc định 100), lọc/sắp xếp ở server để không mất chức năng.
        try:
            page = max(1, int(request.args.get("page") or 1))
        except (TypeError, ValueError):
            page = 1
        try:
            per_page = int(request.args.get("per_page") or 100)
        except (TypeError, ValueError):
            per_page = 100
        per_page = max(20, min(500, per_page))

        segment = str(request.args.get("segment") or "all").strip().lower()
        sort_by = str(request.args.get("sort") or "cash_desc").strip().lower()
        search_q = str(request.args.get("q") or "").strip().lower()

        filtered = customers
        if segment == "repeat":
            filtered = [c for c in filtered if c["success_orders"] >= 2 or c["total_orders"] >= 2]
        elif segment == "loyal":
            filtered = [c for c in filtered if c["total_orders"] >= 3]
        elif segment == "vip":
            filtered = [c for c in filtered if c.get("is_vip") or c.get("is_vip_override")]
        elif segment == "override":
            filtered = [c for c in filtered if c.get("is_vip_override")]
        elif segment == "failed":
            filtered = [c for c in filtered if c["failed_orders"] > 0]

        if search_q:
            def _crm_haystack(cust: dict) -> str:
                targets = cust.get("targets") if isinstance(cust.get("targets"), list) else []
                target_str = " ".join(
                    f"{t.get('value') or ''} {t.get('label') or ''}"
                    for t in targets
                    if isinstance(t, dict)
                )
                return " ".join(
                    str(x or "") for x in (
                        cust.get("zalo_phone"), cust.get("display_alias"), cust.get("admin_note"),
                        cust.get("vip_tier_label"), target_str,
                    )
                ).lower()

            filtered = [c for c in filtered if search_q in _crm_haystack(c)]

        if sort_by == "recent_desc":
            filtered.sort(key=lambda c: -c["last_order_at_ts"])
        elif sort_by == "orders_desc":
            filtered.sort(key=lambda c: (-c["total_orders"], -c["total_cash_paid"]))
        else:
            filtered.sort(key=lambda c: (-c["total_cash_paid"], -c["total_orders"], -c["last_order_at_ts"]))

        filtered_total = len(filtered)
        filtered_cash_total = sum(int(c.get("total_cash_paid") or 0) for c in filtered)
        total_pages = max(1, int(math.ceil(filtered_total / float(per_page))))
        page = min(page, total_pages)
        start_idx = (page - 1) * per_page
        page_customers = filtered[start_idx:start_idx + per_page]

        return jsonify({
            "ok": True,
            "success": True,
            "page": page,
            "per_page": per_page,
            "total_pages": total_pages,
            "filtered_total": filtered_total,
            "filtered_cash_total": filtered_cash_total,
            "filtered_cash_total_formatted": format_currency_vnd(filtered_cash_total),
            "summary": {
                "total_customers": total_customers,
                "vip_customers_count": vip_count,
                "repeat_customers_count": repeat_count,
                "repeat_rate_pct": repeat_rate_pct,
                "repeat_cash_total": repeat_cash_total,
                "repeat_cash_total_formatted": format_currency_vnd(repeat_cash_total),
                "all_cash_total": all_cash_total,
                "all_cash_total_formatted": format_currency_vnd(all_cash_total),
                "one_time_customers_count": one_time_customers_count,
                "one_time_cash_total": one_time_cash_total,
                "one_time_cash_total_formatted": format_currency_vnd(one_time_cash_total),
            },
            "vip_tiers": tiers,
            "customers": _json_safe(page_customers),
        }), 200
    except Exception as exc:
        _safe_rollback(db)
        current_app.logger.exception("Internal error in admin route: %s", exc)
        return jsonify({"ok": False, "success": False, "error": "Lỗi hệ thống nội bộ, vui lòng thử lại sau.", "msg": "Lỗi hệ thống nội bộ, vui lòng thử lại sau."}), 500
    finally:
        db.close()


@admin_bp.route("/api/admin/customers/<phone>/detail", methods=["GET"])
@admin_required
def admin_customer_detail(phone):
    """Hồ sơ 360° cho 1 khách hàng theo SĐT Zalo."""
    _ensure_crm_table_ready()
    norm_phone = _crm_normalize_phone(phone)
    if not norm_phone:
        return jsonify({"ok": False, "success": False, "error": "Số Zalo không hợp lệ.", "msg": "Số Zalo không hợp lệ."}), 400

    db = models.SessionLocal()
    try:
        all_orders = db.query(models.Order).order_by(models.Order.created_at.desc()).all()
        cust_orders = [o for o in all_orders if _crm_normalize_phone(o.zalo) == norm_phone]
        cust_order_ids = {str(o.order_id or "").upper() for o in cust_orders}
        cust_batch_codes = {
            str(getattr(o, "batch_code", None) or (o.get_extra("batch_code") if hasattr(o, "get_extra") else "") or "").upper()
            for o in cust_orders
        }
        cust_batch_codes.discard("")

        all_vouchers = db.query(models.RefundVoucher).order_by(models.RefundVoucher.created_at.desc()).all()
        cust_vouchers = []
        for v in all_vouchers:
            vd = v.to_dict()
            bp = _crm_normalize_phone(vd.get("bound_target"))
            origin = str(vd.get("order_code") or vd.get("order_id") or "").upper()
            used_oid = str(vd.get("used_order_code") or "").upper()
            hist_match = any(
                str(h.get("order_id") or h.get("order_code") or "").upper() in (cust_order_ids | cust_batch_codes)
                for h in (vd.get("usage_history") or [])
                if isinstance(h, dict)
            )
            if bp == norm_phone or origin in cust_order_ids or used_oid in (cust_order_ids | cust_batch_codes) or hist_match:
                cust_vouchers.append(vd)

        note_row = db.query(models.CustomerNoteVip).filter(models.CustomerNoteVip.zalo_phone == norm_phone).first()
        tiers = models._load_vip_tiers()
        cfg = config_manager.load_config() or {}
        paid_statuses = {"PAID", "DISPATCHING", "PROCESSING", "COMPLETED", "DONE", "SUCCESS"}

        targets_map = {"lq": {}, "locket": {}, "mxh": {}, "premium": {}}
        cash_total = 0
        voucher_total = 0
        orders_out = []
        for o in cust_orders:
            ex = models._parse_order_extra_safe(o)
            fin = models.extract_order_financials(o, cfg=cfg)
            st = str(o.status or "PENDING").upper()
            if st in paid_statuses:
                cash_total += fin["cash_paid_amount"]
                voucher_total += fin["voucher_used_amount"]
            _collect_customer_target(targets_map, o, ex)
            od = o.to_dict()
            od["cash_paid_amount"] = fin["cash_paid_amount"]
            od["voucher_used_amount"] = fin["voucher_used_amount"]
            od["partner_cost_amount"] = fin["partner_cost_amount"]
            orders_out.append(od)

        vip_meta = _resolve_crm_vip(cash_total, note_row, tiers)
        flat_targets = (
            list(targets_map["lq"].values())
            + list(targets_map["locket"].values())
            + list(targets_map["mxh"].values())
            + list(targets_map["premium"].values())
        )

        return jsonify({
            "ok": True,
            "success": True,
            "customer": _json_safe({
                "zalo_phone": norm_phone,
                "display_alias": (note_row.display_alias or "") if note_row else "",
                "admin_note": (note_row.admin_note or "") if note_row else "",
                "total_cash_paid": cash_total,
                "total_cash_paid_formatted": format_currency_vnd(cash_total),
                "total_voucher_used": voucher_total,
                "total_voucher_used_formatted": format_currency_vnd(voucher_total),
                "total_orders": len(cust_orders),
                "targets": flat_targets,
                **vip_meta,
            }),
            "orders": _json_safe(orders_out),
            "vouchers": _json_safe(cust_vouchers),
        }), 200
    except Exception as exc:
        _safe_rollback(db)
        current_app.logger.exception("Internal error in admin route: %s", exc)
        return jsonify({"ok": False, "success": False, "error": "Lỗi hệ thống nội bộ, vui lòng thử lại sau.", "msg": "Lỗi hệ thống nội bộ, vui lòng thử lại sau."}), 500
    finally:
        db.close()


@admin_bp.route("/api/admin/customers/<phone>/vip-override", methods=["POST"])
@admin_required
def admin_customer_vip_override(phone):
    """Lưu hoặc gỡ hạng VIP đặc cách & ghi chú nội bộ CRM cho SĐT Zalo."""
    _ensure_crm_table_ready()
    norm_phone = _crm_normalize_phone(phone)
    if not norm_phone:
        return jsonify({"ok": False, "success": False, "error": "Số Zalo không hợp lệ.", "msg": "Số Zalo không hợp lệ."}), 400

    data = safe_json_dict(request)
    clear_override = bool(data.get("clear_override"))
    has_tier = "vip_override_tier" in data
    has_pct = "vip_override_discount_pct" in data
    has_alias = "display_alias" in data
    has_note = "admin_note" in data

    parsed_pct = None
    if not clear_override and has_pct:
        raw_pct = data.get("vip_override_discount_pct")
        if raw_pct is not None and str(raw_pct).strip() != "":
            try:
                parsed_pct = _parse_strict_int(raw_pct)
                if parsed_pct < 0 or parsed_pct > 50:
                    raise ValueError("out of range")
            except (TypeError, ValueError):
                return jsonify({
                    "ok": False,
                    "success": False,
                    "error": "Phần trăm chiết khấu VIP đặc cách phải là số nguyên từ 0 đến 50.",
                    "msg": "Phần trăm chiết khấu VIP đặc cách phải là số nguyên từ 0 đến 50.",
                }), 400

    db = models.SessionLocal()
    try:
        row = db.query(models.CustomerNoteVip).filter(models.CustomerNoteVip.zalo_phone == norm_phone).first()
        if not row:
            row = models.CustomerNoteVip(zalo_phone=norm_phone)
            db.add(row)

        if has_alias:
            row.display_alias = str(data.get("display_alias") or "").strip()[:128] or None
        if has_note:
            row.admin_note = str(data.get("admin_note") or "").strip()[:1000] or None

        if clear_override:
            row.vip_override_tier = None
            row.vip_override_discount_pct = None
        else:
            if has_tier:
                row.vip_override_tier = str(data.get("vip_override_tier") or "").strip()[:64] or None
            if has_pct:
                row.vip_override_discount_pct = parsed_pct

        row.updated_at = models.now_gmt7()
        db.commit()
        db.refresh(row)
        profile_dict = row.to_dict()
    except Exception as exc:
        db.rollback()
        current_app.logger.exception("Internal error in admin route: %s", exc)
        return jsonify({"ok": False, "success": False, "error": "Lỗi hệ thống nội bộ, vui lòng thử lại sau.", "msg": "Lỗi hệ thống nội bộ, vui lòng thử lại sau."}), 500
    finally:
        db.close()

    _invalidate_runtime_caches_safe()
    live_vip = models.get_vip_discount(None, phone=norm_phone)
    return jsonify({
        "ok": True,
        "success": True,
        "msg": f"Đã cập nhật hồ sơ CRM & VIP cho {norm_phone}!",
        "profile": _json_safe(profile_dict),
        "vip_info": _json_safe(live_vip),
    }), 200


def _remove_blacklist_from_json_mirror(entries):
    """Best-effort cleanup of local blacklist.json mirror when entries are removed."""
    try:
        if not models._use_local_json_mirror():
            return
        import json as _json
        json_path = os.path.join(models._writable_data_dir(), "blacklist.json")
        if not os.path.exists(json_path):
            return
        with open(json_path, "r", encoding="utf-8") as f:
            bl_data = _json.load(f)
        if not isinstance(bl_data, dict):
            return
        changed = False
        for b_type, val in entries:
            key = "ips" if b_type == "ip" else ("phones" if b_type == "phone" else None)
            if key and isinstance(bl_data.get(key), list) and val in bl_data[key]:
                bl_data[key] = [x for x in bl_data[key] if x != val]
                changed = True
        if changed:
            with open(json_path, "w", encoding="utf-8") as f:
                _json.dump(bl_data, f, ensure_ascii=False, indent=2)
    except Exception:
        pass


@admin_bp.route("/api/admin/blacklist", methods=["GET", "POST", "DELETE"])
@admin_bp.route("/api/admin/blacklist/<int:entry_id>", methods=["DELETE"])
@admin_required
def admin_blacklist(entry_id=None):
    db = models.SessionLocal()
    try:
        if request.method == "GET":
            items = db.query(models.Blacklist).order_by(
                models.Blacklist.created_at.desc(),
                models.Blacklist.id.desc()
            ).all()
            rows = [_json_safe(item.to_dict()) for item in items]
            return jsonify({
                "ok": True,
                "success": True,
                "blacklist": rows,
                "items": rows,
                "count": len(rows),
            })

        data = safe_json_dict(request)

        if request.method == "POST":
            b_type = safe_str(data.get("type"), max_len=32).lower()
            value = safe_str(data.get("value"), max_len=256)
            reason = safe_str(data.get("reason") or "Chặn thủ công từ Admin", max_len=256) or "Chặn thủ công từ Admin"

            if b_type not in ("ip", "phone", "uid"):
                return jsonify({
                    "ok": False,
                    "success": False,
                    "error": "Loại blacklist không hợp lệ (chỉ chấp nhận ip, phone, uid).",
                    "msg": "Loại blacklist không hợp lệ (chỉ chấp nhận ip, phone, uid).",
                }), 400
            if not value:
                return jsonify({
                    "ok": False,
                    "success": False,
                    "error": "Vui lòng nhập giá trị cần chặn.",
                    "msg": "Vui lòng nhập giá trị cần chặn.",
                }), 400

            db.close()
            models.add_to_blacklist(b_type, value, reason)
            db = models.SessionLocal()
            entry = db.query(models.Blacklist).filter_by(type=b_type, value=value).first()
            return jsonify({
                "ok": True,
                "success": True,
                "msg": "Đã thêm vào danh sách đen!",
                "item": _json_safe(entry.to_dict()) if entry else {"type": b_type, "value": value, "reason": reason},
            })

        # DELETE
        raw_id = entry_id if entry_id is not None else (request.args.get("id") or data.get("id"))
        raw_val = request.args.get("value") or data.get("value")
        raw_type = str(request.args.get("type") or data.get("type") or "").strip().lower()

        removed_pairs = []
        if raw_id is not None and str(raw_id).strip() != "":
            try:
                target_id = int(raw_id)
            except (TypeError, ValueError):
                return jsonify({"ok": False, "success": False, "error": "ID blacklist không hợp lệ.", "msg": "ID blacklist không hợp lệ."}), 400
            entry = db.query(models.Blacklist).filter_by(id=target_id).first()
            if not entry:
                return jsonify({"ok": False, "success": False, "error": "Không tìm thấy mục blacklist.", "msg": "Không tìm thấy mục blacklist."}), 404
            removed_pairs.append((entry.type, entry.value))
            db.delete(entry)
            db.commit()
        elif raw_val is not None and str(raw_val).strip() != "":
            clean_val = str(raw_val).strip()
            query = db.query(models.Blacklist).filter_by(value=clean_val)
            if raw_type:
                query = query.filter_by(type=raw_type)
            matches = query.all()
            if not matches:
                return jsonify({"ok": False, "success": False, "error": "Không tìm thấy mục blacklist.", "msg": "Không tìm thấy mục blacklist."}), 404
            for m in matches:
                removed_pairs.append((m.type, m.value))
                db.delete(m)
            db.commit()
        else:
            return jsonify({"ok": False, "success": False, "error": "Thiếu id hoặc value cần xóa.", "msg": "Thiếu id hoặc value cần xóa."}), 400

        _remove_blacklist_from_json_mirror(removed_pairs)
        return jsonify({
            "ok": True,
            "success": True,
            "msg": "Đã xóa khỏi danh sách đen!",
            "deleted": len(removed_pairs),
        })
    except Exception as e:
        db.rollback()
        current_app.logger.exception("Internal error in admin route: %s", e)
        return jsonify({"ok": False, "success": False, "error": "Lỗi hệ thống nội bộ, vui lòng thử lại sau.", "msg": "Lỗi hệ thống nội bộ, vui lòng thử lại sau."}), 500
    finally:
        db.close()


def _parse_strict_int(raw_val, max_val: int = 500_000_000):
    if isinstance(raw_val, bool):
        raise ValueError("bool not allowed")
    if isinstance(raw_val, float):
        if not math.isfinite(raw_val) or not raw_val.is_integer():
            raise ValueError("decimal/non-finite not allowed")
        val = int(raw_val)
    elif isinstance(raw_val, str):
        s = raw_val.strip()
        if not s or "." in s or len(s.lstrip("+-")) > 15:
            raise ValueError("invalid int string")
        val = int(s)
    elif isinstance(raw_val, int):
        val = int(raw_val)
    else:
        raise ValueError("unsupported type")
    if abs(val) > max_val:
        raise ValueError("integer out of safe bounds")
    return val


def _build_partner_topup_payload(cfg: dict) -> dict:
    defaults = {
        "autonhanh": {
            "bank_bin": "970422",
            "account_no": "521112002",
            "account_name": "NGUYEN VAN THINH",
            "transfer_memo": "dth206 thue auto",
            "topup_amount_vnd": 100000,
            "qr_image_url": "",
        },
        "tangtim": {
            "bank_bin": "",
            "account_no": "",
            "account_name": "",
            "transfer_memo": "",
            "topup_amount_vnd": 100000,
            "qr_image_url": "",
        },
    }
    raw_saved = cfg.get("partner_topup") if isinstance(cfg.get("partner_topup"), dict) else {}
    merged = {}
    for pkey, pdef in defaults.items():
        cur = raw_saved.get(pkey) if isinstance(raw_saved.get(pkey), dict) else {}
        merged[pkey] = {**pdef, **cur}
    return merged


@admin_bp.route("/api/admin/partner-topup", methods=["GET", "POST"])
@admin_required
def admin_partner_topup():
    cfg = _load_admin_cfg()
    merged = _build_partner_topup_payload(cfg)

    if request.method == "GET":
        return jsonify({
            "ok": True,
            "success": True,
            "partner_topup": merged,
        })

    payload = safe_json_dict(request)
    if not payload:
        return jsonify({"ok": False, "success": False, "error": "Dữ liệu không hợp lệ."}), 400

    src = payload.get("partner_topup") if isinstance(payload.get("partner_topup"), dict) else payload
    for pkey in ("autonhanh", "tangtim"):
        part = src.get(pkey)
        if isinstance(part, dict):
            raw_amt = part.get("topup_amount_vnd")
            if raw_amt is None or raw_amt == "":
                amt = int(merged[pkey].get("topup_amount_vnd") or 100000)
            else:
                ok_amt, amt, amt_err = parse_strict_int_bounded(
                    raw_amt, min_v=0, max_v=500_000_000, label=f"Số tiền nạp gợi ý ({pkey})"
                )
                if not ok_amt:
                    return jsonify({"ok": False, "success": False, "error": amt_err}), 400
            qr_img_val = safe_str(part.get("qr_image_url") if "qr_image_url" in part else merged[pkey].get("qr_image_url"), max_len=512)
            if qr_img_val and not qr_img_val.lower().startswith(("http://", "https://")):
                return jsonify({"ok": False, "success": False, "error": "URL ảnh QR phải bắt đầu bằng https:// hoặc http://."}), 400
            merged[pkey] = {
                "bank_bin": safe_str(part.get("bank_bin") if "bank_bin" in part else merged[pkey].get("bank_bin"), max_len=32),
                "account_no": safe_str(part.get("account_no") if "account_no" in part else merged[pkey].get("account_no"), max_len=64),
                "account_name": safe_str(part.get("account_name") if "account_name" in part else merged[pkey].get("account_name"), max_len=120),
                "transfer_memo": safe_str(part.get("transfer_memo") if "transfer_memo" in part else merged[pkey].get("transfer_memo"), max_len=160),
                "topup_amount_vnd": amt,
                "qr_image_url": qr_img_val,
            }

    cfg["partner_topup"] = merged
    _save_admin_cfg(cfg)
    return jsonify({
        "ok": True,
        "success": True,
        "msg": "Đã lưu cấu hình QR nạp tiền web mẹ thành công!",
        "partner_topup": merged,
    })


@admin_bp.route("/api/admin/partner-topup/test-qr", methods=["POST"])
@admin_required
def admin_partner_topup_test_qr():
    payload = safe_json_dict(request)
    partner = safe_str(payload.get("partner") or "autonhanh", max_len=32).lower() or "autonhanh"
    if partner not in ("autonhanh", "tangtim"):
        partner = "autonhanh"

    cfg = _load_admin_cfg()
    all_topup = cfg.get("partner_topup") if isinstance(cfg.get("partner_topup"), dict) else {}
    partner_cfg = dict(all_topup.get(partner) or {})
    # Allow testing unsaved form inputs if provided in request
    for fld in ("bank_bin", "account_no", "account_name", "transfer_memo", "qr_image_url"):
        if fld in payload and payload.get(fld) is not None:
            partner_cfg[fld] = str(payload.get(fld) or "").strip()
    if "topup_amount_vnd" in payload and payload.get("topup_amount_vnd") is not None:
        try:
            partner_cfg["topup_amount_vnd"] = max(0, int(payload.get("topup_amount_vnd")))
        except (TypeError, ValueError):
            pass

    hl_cfg = cfg.get("hotlike_services") if isinstance(cfg.get("hotlike_services"), dict) else {}
    threshold = int(hl_cfg.get("balance_alert_threshold") or cfg.get("min_mother_balance") or 2000)
    an_bal = (cfg.get("autonhanh") or {}).get("last_balance")
    tt_bal = (cfg.get("tangtim") or {}).get("last_balance_vnd")
    bal = an_bal if partner == "autonhanh" else tt_bal

    from services.telegram_bot import send_low_balance_alert_with_qr
    res = send_low_balance_alert_with_qr(
        partner=partner,
        balance=bal,
        threshold=threshold,
        reason="Gửi thử cảnh báo kèm ảnh QR nạp tiền từ Admin Settings",
        force=True,
        partner_cfg=partner_cfg,
    )
    ok = bool(res.get("ok"))
    status_code = 200 if ok else 400
    return jsonify({
        "ok": ok,
        "success": ok,
        "method": res.get("method"),
        "qr_url": res.get("qr_url"),
        "msg": (
            f"Đã gửi thử cảnh báo QR nạp ({partner}) về Telegram qua {res.get('method')}!"
            if ok
            else f"Không thể gửi Telegram: {res.get('detail') or 'Kiểm tra TELEGRAM_BOT_TOKEN & Chat ID'}"
        ),
    }), status_code


def _normalize_excluded_phones(raw_val) -> list:
    if raw_val is None:
        return []
    if isinstance(raw_val, str):
        parts = re.split(r"[,;\n\r]+", raw_val)
    elif isinstance(raw_val, (list, tuple, set)):
        parts = list(raw_val)
    else:
        return []
    cleaned = []
    seen = set()
    for p in parts:
        digits = re.sub(r"\D+", "", str(p or "").strip())
        if digits.startswith("84") and len(digits) == 11:
            digits = "0" + digits[2:]
        if len(digits) >= 8 and digits not in seen:
            seen.add(digits)
            cleaned.append(digits)
    return cleaned


@admin_bp.route("/api/admin/vip-tiers", methods=["GET", "POST"])
@admin_required
def admin_vip_tiers():
    cfg = _load_admin_cfg()

    if request.method == "GET":
        tiers = cfg.get("vip_tiers")
        if not isinstance(tiers, list) or not tiers:
            tiers = list(models.DEFAULT_VIP_TIERS)
        sorted_tiers = sorted(tiers, key=lambda t: int(t.get("min_spent", 0)))
        vip_enabled = cfg.get("vip_enabled", True) is not False
        excluded_phones = _normalize_excluded_phones(cfg.get("leaderboard_excluded_phones"))
        return jsonify({
            "ok": True,
            "success": True,
            "vip_enabled": vip_enabled,
            "vip_tiers": sorted_tiers,
            "tiers": sorted_tiers,
            "leaderboard_excluded_phones": excluded_phones,
        })

    payload = request.get_json(silent=True)
    vip_enabled = cfg.get("vip_enabled", True) is not False
    has_excluded_phones = False
    raw_excluded_phones = None
    if isinstance(payload, list):
        raw_tiers = payload
    elif isinstance(payload, dict):
        if "vip_enabled" in payload:
            vip_enabled = bool(payload.get("vip_enabled"))
        elif "enabled" in payload:
            vip_enabled = bool(payload.get("enabled"))
        if "leaderboard_excluded_phones" in payload:
            has_excluded_phones = True
            raw_excluded_phones = payload.get("leaderboard_excluded_phones")
        raw_tiers = payload.get("vip_tiers") if "vip_tiers" in payload else payload.get("tiers")
    else:
        raw_tiers = None

    if not isinstance(raw_tiers, list) or not raw_tiers:
        return jsonify({
            "ok": False,
            "success": False,
            "error": "Danh sách hạng VIP phải là mảng không rỗng.",
            "msg": "Danh sách hạng VIP phải là mảng không rỗng.",
        }), 400

    cleaned = []
    for idx, item in enumerate(raw_tiers):
        if not isinstance(item, dict):
            return jsonify({
                "ok": False,
                "success": False,
                "error": f"Mục VIP #{idx + 1} không hợp lệ.",
                "msg": f"Mục VIP #{idx + 1} không hợp lệ.",
            }), 400
        try:
            min_spent = _parse_strict_int(item.get("min_spent"))
            if min_spent < 0:
                raise ValueError("min_spent < 0")
        except (TypeError, ValueError):
            return jsonify({
                "ok": False,
                "success": False,
                "error": f"Mức chi tiêu tối thiểu ở mục #{idx + 1} phải là số nguyên >= 0.",
                "msg": f"Mức chi tiêu tối thiểu ở mục #{idx + 1} phải là số nguyên >= 0.",
            }), 400
        try:
            discount_pct = _parse_strict_int(item.get("discount_pct"))
            if discount_pct < 0 or discount_pct > 50:
                raise ValueError("discount_pct out of range")
        except (TypeError, ValueError):
            return jsonify({
                "ok": False,
                "success": False,
                "error": f"Phần trăm giảm giá ở mục #{idx + 1} phải là số nguyên trong [0, 50].",
                "msg": f"Phần trăm giảm giá ở mục #{idx + 1} phải là số nguyên trong [0, 50].",
            }), 400

        name = str(item.get("name") or "").strip()
        if not name:
            return jsonify({
                "ok": False,
                "success": False,
                "error": f"Tên hạng VIP ở mục #{idx + 1} không được để trống.",
                "msg": f"Tên hạng VIP ở mục #{idx + 1} không được để trống.",
            }), 400

        default_tier = "GOLD" if discount_pct >= 10 else "SILVER"
        default_color = "#f59e0b" if discount_pct >= 10 else "#94a3b8"
        cleaned.append({
            "min_spent": min_spent,
            "discount_pct": discount_pct,
            "name": name,
            "tier": str(item.get("tier") or default_tier).strip() or default_tier,
            "badge_color": str(item.get("badge_color") or default_color).strip() or default_color,
        })

    cleaned.sort(key=lambda t: t["min_spent"])
    cfg["vip_enabled"] = vip_enabled
    cfg["vip_tiers"] = cleaned
    if has_excluded_phones:
        cfg["leaderboard_excluded_phones"] = _normalize_excluded_phones(raw_excluded_phones)
    excluded_phones = _normalize_excluded_phones(cfg.get("leaderboard_excluded_phones"))
    _save_admin_cfg(cfg)
    _invalidate_runtime_caches_safe()

    return jsonify({
        "ok": True,
        "success": True,
        "msg": "Đã lưu cấu hình hạng VIP & loại trừ BXH thành công!",
        "vip_enabled": vip_enabled,
        "vip_tiers": cleaned,
        "tiers": cleaned,
        "leaderboard_excluded_phones": excluded_phones,
    })


def _resolve_request_base_url() -> str:
    trusted = resolve_trusted_public_base_url()
    if trusted:
        return trusted
    if os.environ.get("VERCEL") == "1":
        return ""
    proto = str(request.scheme or "https").strip() or "https"
    host = str(request.host or "").split(",")[0].strip()
    return f"{proto}://{host}" if host else ""


@admin_bp.route("/api/admin/telegram/setup-webhook", methods=["POST"])
@admin_required
def admin_telegram_setup_webhook():
    """Đăng ký Telegram Webhook + secret_token + Bot Commands Menu đồng bộ từ Web Admin."""
    base_url = _resolve_request_base_url()
    from services.telegram_admin_bot import setup_telegram_webhook_and_commands
    res = setup_telegram_webhook_and_commands(base_url) or {}
    status_code = 200 if res.get("ok") else 400
    return jsonify(res), status_code


@admin_bp.route("/api/admin/telegram/webhook-status", methods=["GET"])
@admin_required
def admin_telegram_webhook_status():
    """Kiểm tra trạng thái Telegram Webhook hiện tại so với domain đang chạy."""
    base_url = _resolve_request_base_url()
    from services.telegram_admin_bot import get_telegram_webhook_status
    res = get_telegram_webhook_status(current_base_url=base_url) or {}
    return jsonify(res), 200


@admin_bp.route("/api/admin/bootstrap", methods=["GET"])
@admin_bp.route("/api/admin/settings-bundle", methods=["GET"])
@admin_required
def admin_bootstrap():
    """API batching trả toàn bộ cấu hình Admin Settings trong 1 request duy nhất (<20ms, không gọi mạng ngoài)."""
    cfg = _load_admin_cfg()
    cfg_copy = mask_config_secrets(cfg if isinstance(cfg, dict) else {})

    services_enabled = get_services_enabled(cfg_copy.get("services_enabled"))
    cfg_copy["services_enabled"] = services_enabled
    cfg_copy["market_enabled"] = services_enabled.get("premium", True)

    live_mode = str(request.args.get("live") or "").strip().lower() in ("1", "true", "yes")
    try:
        import app as app_module
        load_prem = getattr(app_module, "_load_premium_services_from_db", None)
        if callable(load_prem):
            cfg_copy["premium_services"] = load_prem(cfg_copy.get("premium_services", {}))
        hotlike_fn = getattr(app_module, "_get_public_hotlike_service_status", None)
        if callable(hotlike_fn):
            try:
                hotlike_status = hotlike_fn(force_refresh=live_mode, allow_remote=live_mode)
            except TypeError:
                hotlike_status = hotlike_fn()
        else:
            hotlike_status = {}
    except Exception:
        hotlike_status = {}
    cfg_copy["hotlike_service_status"] = hotlike_status

    flags = _build_feature_flags_dict()
    vip_tiers = models._load_vip_tiers()
    vip_enabled = cfg.get("vip_enabled", True) is not False

    blacklist_rows = []
    affiliate_stats = None
    models.init_db()
    db = models.SessionLocal()
    try:
        items = db.query(models.Blacklist).order_by(
            models.Blacklist.created_at.desc(),
            models.Blacklist.id.desc()
        ).all()
        blacklist_rows = [_json_safe(item.to_dict()) for item in items]
        affiliate_stats = _build_affiliate_stats_payload(db, cfg)
    finally:
        db.close()

    affiliate_cfg = (affiliate_stats or {}).get("config") or models.get_affiliate_config(cfg)
    cfg_copy["affiliate"] = affiliate_cfg

    margin_guard = _build_margin_guard_payload(cfg)
    partner_topup = _build_partner_topup_payload(cfg)
    announcement = models.get_popup_announcement()

    tg_cfg = cfg.get("telegram") if isinstance(cfg.get("telegram"), dict) else {}
    token_configured = bool(str(os.getenv("TELEGRAM_BOT_TOKEN") or "").strip())
    saved_webhook_url = str(tg_cfg.get("webhook_url") or "").strip()
    base_url = _resolve_request_base_url()
    expected_url = f"{base_url.rstrip('/')}/api/telegram/webhook" if base_url else saved_webhook_url
    secret_active = bool(
        tg_cfg.get("webhook_secret_enabled")
        or os.getenv("VERCEL") == "1"
        or str(os.getenv("TELEGRAM_WEBHOOK_SECRET") or "").strip()
    )
    telegram_webhook = {
        "ok": True,
        "cached": True,
        "token_configured": token_configured,
        "active": bool(token_configured and saved_webhook_url),
        "webhook_url": saved_webhook_url,
        "expected_url": expected_url,
        "matches_current_host": bool(saved_webhook_url and expected_url and saved_webhook_url == expected_url),
        "secret_active": secret_active,
        "updated_at": str(tg_cfg.get("webhook_updated_at") or ""),
        "chat_id_configured": bool(str(tg_cfg.get("chat_id") or os.getenv("TELEGRAM_CHAT_ID") or "").strip()),
    }

    customer_bot_status = _get_customer_bot_status_safe()
    bank_api_status = _get_bank_api_status_safe(cfg)
    tg_shop_settings = get_phase3_shop_settings(cfg)
    cfg_copy["tg_shop"] = dict(tg_shop_settings)
    cfg_copy["exchange_rate_usdt"] = tg_shop_settings["exchange_rate_usdt"]
    cfg_copy["binance_pay_id"] = tg_shop_settings["binance_pay_id"]
    cfg_copy["referral_percent"] = tg_shop_settings["referral_percent"]

    res = jsonify({
        "ok": True,
        "success": True,
        "config": cfg_copy,
        "services_enabled": services_enabled,
        "services_order": normalize_services_order(cfg.get("services_order")),
        "flags": flags,
        "vip_tiers": vip_tiers,
        "vip_enabled": vip_enabled,
        "leaderboard_excluded_phones": _normalize_excluded_phones(cfg.get("leaderboard_excluded_phones")),
        "blacklist": blacklist_rows,
        "margin_guard": margin_guard,
        "partner_topup": partner_topup,
        "announcement": announcement,
        "telegram_webhook": telegram_webhook,
        "customer_bot_status": customer_bot_status,
        "bank_api_status": bank_api_status,
        "affiliate": affiliate_cfg,
        "affiliate_stats": affiliate_stats,
        "tg_shop_settings": tg_shop_settings,
    })
    res.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    return res


# ==============================================================================
# PHASE 3 TELEGRAM SHOP SETTINGS (USDT Rate, Binance Pay ID, Referral %)
# ==============================================================================

_PHASE3_SHOP_KEYS = ("exchange_rate_usdt", "binance_pay_id", "referral_percent")
_DEFAULT_EXCHANGE_RATE_USDT = 25500
_DEFAULT_REFERRAL_PERCENT = 5.0


def get_phase3_shop_settings(cfg: dict | None = None) -> dict:
    """Read exchange_rate_usdt, binance_pay_id, referral_percent from AppConfig (with config/env fallbacks)."""
    cfg_map = cfg if isinstance(cfg, dict) else (_load_admin_cfg() or {})
    tg_shop_cfg = cfg_map.get("tg_shop") if isinstance(cfg_map.get("tg_shop"), dict) else {}

    db_vals = {}
    db = models.SessionLocal()
    try:
        try:
            models.ensure_app_config_table()
        except Exception:
            pass
        rows = (
            db.query(models.AppConfig)
            .filter(models.AppConfig.key.in_(_PHASE3_SHOP_KEYS))
            .all()
        )
        for r in rows:
            db_vals[str(r.key)] = str(r.value or "").strip()
    except Exception:
        _safe_rollback(db)
    finally:
        db.close()

    def _pick(key: str, env_name: str, default_val: str = "") -> str:
        if db_vals.get(key):
            return db_vals[key]
        if tg_shop_cfg.get(key) not in (None, ""):
            return str(tg_shop_cfg.get(key)).strip()
        if cfg_map.get(key) not in (None, ""):
            return str(cfg_map.get(key)).strip()
        env_v = str(os.getenv(env_name) or "").strip()
        return env_v if env_v else default_val

    raw_rate = _pick("exchange_rate_usdt", "EXCHANGE_RATE_USDT", str(_DEFAULT_EXCHANGE_RATE_USDT))
    rate_val = safe_int(raw_rate, default=_DEFAULT_EXCHANGE_RATE_USDT, min_v=1000, max_v=1_000_000)

    pay_id_val = safe_str(_pick("binance_pay_id", "BINANCE_PAY_ID", ""), max_len=128)
    pay_id_val = re.sub(r"[\x00-\x1f\x7f]+", "", pay_id_val).strip()

    raw_ref = _pick("referral_percent", "REFERRAL_PERCENT", str(_DEFAULT_REFERRAL_PERCENT))
    ref_float = safe_float(raw_ref, default=_DEFAULT_REFERRAL_PERCENT, min_v=0.0, max_v=50.0)
    ref_val = int(ref_float) if float(ref_float).is_integer() else round(float(ref_float), 2)

    return {
        "exchange_rate_usdt": rate_val,
        "binance_pay_id": pay_id_val,
        "referral_percent": ref_val,
        "binance_pay_id_source": (
            "settings" if (db_vals.get("binance_pay_id") or tg_shop_cfg.get("binance_pay_id"))
            else ("env" if str(os.getenv("BINANCE_PAY_ID") or "").strip() else "unset")
        ),
    }


def save_phase3_shop_settings(exchange_rate_usdt, binance_pay_id, referral_percent) -> tuple[bool, dict, str]:
    """Validate and atomically persist Phase 3 settings into AppConfig and config_manager."""
    ok_rate, rate_val, rate_err = parse_strict_int_bounded(
        exchange_rate_usdt,
        min_v=1000,
        max_v=1_000_000,
        label="Tỷ giá USDT (VNĐ)",
    )
    if not ok_rate:
        return False, {}, rate_err

    clean_pay_id = safe_str(binance_pay_id, max_len=128)
    clean_pay_id = re.sub(r"[\x00-\x1f\x7f]+", "", clean_pay_id).strip()

    ref_num = safe_float(referral_percent, default=float("nan"), min_v=0.0, max_v=50.0)
    if ref_num != ref_num:
        return False, {}, "Tỷ lệ hoa hồng giới thiệu (%) phải nằm trong khoảng 0% đến 50%."
    ref_clean = int(ref_num) if float(ref_num).is_integer() else round(float(ref_num), 2)

    payload_to_store = {
        "exchange_rate_usdt": str(rate_val),
        "binance_pay_id": clean_pay_id,
        "referral_percent": str(ref_clean),
    }

    db = models.SessionLocal()
    try:
        try:
            models.ensure_app_config_table()
        except Exception:
            pass
        now_dt = now_gmt7()
        existing = {
            str(r.key): r
            for r in db.query(models.AppConfig).filter(models.AppConfig.key.in_(_PHASE3_SHOP_KEYS)).all()
        }
        for k, v in payload_to_store.items():
            row = existing.get(k)
            if row is None:
                db.add(models.AppConfig(key=k, value=v, updated_at=now_dt))
            else:
                row.value = v
                row.updated_at = now_dt
        db.commit()
    except Exception as exc:
        _safe_rollback(db)
        return False, {}, f"Không thể lưu cài đặt vào cơ sở dữ liệu: {exc}"
    finally:
        db.close()

    try:
        cfg = _load_admin_cfg()
        if isinstance(cfg, dict):
            cfg["tg_shop"] = {
                "exchange_rate_usdt": rate_val,
                "binance_pay_id": clean_pay_id,
                "referral_percent": ref_clean,
            }
            cfg["exchange_rate_usdt"] = rate_val
            cfg["binance_pay_id"] = clean_pay_id
            cfg["referral_percent"] = ref_clean
            _save_admin_cfg(cfg)
    except Exception:
        pass

    _invalidate_runtime_caches_safe()
    saved = get_phase3_shop_settings()
    return True, saved, "Đã lưu cấu hình Telegram Shop (USDT, Binance Pay ID, Hoa hồng giới thiệu)!"


@admin_bp.route("/api/admin/config/tg-shop", methods=["GET", "POST"])
@admin_required
def admin_tg_shop_settings():
    """Đọc / lưu tỷ giá USDT, Binance Pay ID và % hoa hồng giới thiệu Telegram Shop."""
    if request.method == "GET":
        settings = get_phase3_shop_settings()
        res = jsonify({
            "ok": True,
            "success": True,
            "settings": settings,
            "tg_shop_settings": settings,
            **settings,
        })
        res.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        return res

    data = safe_json_dict(request)
    cur = get_phase3_shop_settings()
    raw_rate = data.get("exchange_rate_usdt", cur["exchange_rate_usdt"])
    raw_pay_id = data.get("binance_pay_id", cur["binance_pay_id"])
    raw_ref = data.get("referral_percent", cur["referral_percent"])

    ok, saved, msg = save_phase3_shop_settings(raw_rate, raw_pay_id, raw_ref)
    if not ok:
        return jsonify({"ok": False, "success": False, "error": msg, "msg": msg}), 400
    res = jsonify({
        "ok": True,
        "success": True,
        "msg": msg,
        "settings": saved,
        "tg_shop_settings": saved,
        **saved,
    })
    res.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    return res


# ==============================================================================
# ADMIN GIFTCODE MANAGEMENT APIS (/api/admin/giftcodes*)
# ==============================================================================


def _build_giftcode_service_catalog(cfg: dict) -> dict:
    """Trả danh sách gói dịch vụ thực tế từ cấu hình cục bộ (0 gọi mạng ngoài) cho Multi-Service Builder."""
    cfg = cfg if isinstance(cfg, dict) else {}
    catalog = {
        "hotlike": [
            {"package_id": "fire", "package_name": "Hot Lửa Liên Quân", "default_quantity": 2000},
            {"package_id": "moment", "package_name": "Hot Like Khoảnh Khắc", "default_quantity": 2000},
        ],
        "chungsuc": [],
        "locket": [],
        "mxh": [],
        "premium": [],
    }

    cs_pkgs = cfg.get("chungsuc_packages") if isinstance(cfg.get("chungsuc_packages"), dict) else {}
    for pk, pv in cs_pkgs.items():
        if isinstance(pv, dict):
            catalog["chungsuc"].append({
                "package_id": str(pk),
                "package_name": str(pv.get("name") or pk),
                "default_quantity": int(pv.get("packs") or pv.get("quantity") or 1),
            })
    if not catalog["chungsuc"]:
        catalog["chungsuc"] = [
            {"package_id": "ruong_1", "package_name": "Rương 1 Chung Sức", "default_quantity": 1},
            {"package_id": "ruong_2", "package_name": "Rương 2 Chung Sức", "default_quantity": 4},
            {"package_id": "full_3_ruong", "package_name": "Full 3 Rương Chung Sức", "default_quantity": 9},
        ]

    locket_pkgs = cfg.get("locket_packages") or (cfg.get("payment") or {}).get("locket_packages") or (cfg.get("payment") or {}).get("packages") or {}
    if isinstance(locket_pkgs, dict):
        for pk, pv in locket_pkgs.items():
            if isinstance(pv, dict):
                catalog["locket"].append({
                    "package_id": str(pk),
                    "package_name": str(pv.get("name") or pk),
                    "default_quantity": 1,
                })
    if not catalog["locket"]:
        catalog["locket"] = [
            {"package_id": "with_dns", "package_name": "Locket Gold (Giữ Gold Vĩnh Viễn)", "default_quantity": 1},
            {"package_id": "no_dns", "package_name": "Locket Gold (1 Lần)", "default_quantity": 1},
        ]

    from services.tangtim_client import canonical_mxh_services_by_id, is_mxh_test_service
    tt_cfg = cfg.get("tangtim") if isinstance(cfg.get("tangtim"), dict) else {}
    mxh_seen = set()
    for raw_list in (list(canonical_mxh_services_by_id(cfg).values()), tt_cfg.get("services"), cfg.get("mxh_services")):
        if isinstance(raw_list, dict):
            raw_list = list(raw_list.values())
        if not isinstance(raw_list, list):
            continue
        for item in raw_list:
            if len(catalog["mxh"]) >= 180:
                break
            if not isinstance(item, dict):
                continue
            sid = str(item.get("service_id") or item.get("service") or item.get("id") or "").strip()
            if not sid or sid in mxh_seen:
                continue
            mxh_seen.add(sid)
            if (item.get("active", True) is False or item.get("admin_disabled") or item.get("enabled", True) is False
                    or item.get("is_active", True) is False or item.get("upstream_available", True) is False
                    or item.get("is_maintenance") or is_mxh_test_service(item, cfg=cfg)):
                continue
            sname = str(item.get("name") or item.get("custom_name") or sid).strip()
            catalog["mxh"].append({
                "package_id": sid,
                "package_name": f"[{sid}] {sname}"[:120],
                "default_quantity": max(10, int(item.get("min") or item.get("min_qty") or item.get("default_qty") or 100)),
            })

    prem_svcs = cfg.get("premium_services") if isinstance(cfg.get("premium_services"), dict) else {}
    try:
        import app as app_module
        load_prem = getattr(app_module, "_load_premium_services_from_db", None)
        if callable(load_prem):
            loaded_prem = load_prem(prem_svcs)
            if isinstance(loaded_prem, dict) and loaded_prem:
                prem_svcs = loaded_prem
    except Exception:
        pass
    for pk, pv in prem_svcs.items():
        if not isinstance(pv, dict) or pv.get("active", True) is False:
            continue
        plat_name = str(pv.get("name") or pv.get("title") or pk).strip()
        sub_pkgs = pv.get("packages")
        if isinstance(sub_pkgs, dict) and sub_pkgs:
            for spk, spv in sub_pkgs.items():
                if not isinstance(spv, dict) or spv.get("active", True) is False:
                    continue
                sp_name = str(spv.get("name") or spv.get("duration") or spk).strip()
                catalog["premium"].append({
                    "package_id": f"{pk}:{spk}"[:80],
                    "package_name": f"{plat_name} — {sp_name}"[:120],
                    "default_quantity": 1,
                })
        else:
            catalog["premium"].append({
                "package_id": str(pk),
                "package_name": plat_name[:120],
                "default_quantity": 1,
            })
    return catalog


def _parse_optional_expires_at(raw_exp):
    s = str(raw_exp or "").strip()
    if not s:
        return None
    for fmt in ("%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            dt = datetime.strptime(s, fmt)
            return dt.replace(tzinfo=models.VN_TZ)
        except ValueError:
            continue
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        return dt.astimezone(models.VN_TZ) if dt.tzinfo else dt.replace(tzinfo=models.VN_TZ)
    except Exception:
        return None


@admin_bp.route("/api/admin/giftcodes", methods=["GET"])
@admin_required
def admin_list_giftcodes():
    models.init_db()
    db = models.SessionLocal()
    try:
        rows = db.query(models.GiftCodeCampaign).order_by(models.GiftCodeCampaign.created_at.desc(), models.GiftCodeCampaign.id.desc()).all()
        items = [r.to_admin_dict() for r in rows]
        active_campaigns = sum(1 for it in items if it["status_code"] == "ACTIVE")
        total_remaining = sum(it["remaining_uses"] for it in items if it["status_code"] == "ACTIVE")
        total_redemptions = sum(it["used_count"] for it in items)
        closed_campaigns = sum(1 for it in items if it["status_code"] in ("EXHAUSTED", "PAUSED", "EXPIRED"))
        cfg = _load_admin_cfg()
        catalog = _build_giftcode_service_catalog(cfg)
        return jsonify({
            "ok": True,
            "success": True,
            "summary": {
                "total_campaigns": len(items),
                "active_campaigns": active_campaigns,
                "total_remaining_uses": total_remaining,
                "total_redemptions": total_redemptions,
                "closed_campaigns": closed_campaigns,
            },
            "giftcodes": _json_safe(items),
            "catalog": _json_safe(catalog),
        }), 200
    finally:
        db.close()


@admin_bp.route("/api/admin/giftcodes", methods=["POST"])
@admin_required
def admin_create_giftcodes():
    """Tạo 1 GiftCode sự kiện SLL hoặc sinh hàng loạt (1–200 mã) với nhiều dịch vụ tặng bên trong."""
    models.init_db()
    data = safe_json_dict(request)
    mode = safe_str(data.get("mode") or "single", max_len=32).lower() or "single"
    title = safe_str(data.get("title") or "Quà Tặng Tri Ân Từ DTH Services", max_len=160) or "Quà Tặng Tri Ân Từ DTH Services"
    reward_mode = safe_str(data.get("reward_mode") or "CHOOSE_ONE", max_len=32).upper()
    if reward_mode not in ("CHOOSE_ONE", "ALL_SERVICES"):
        reward_mode = "CHOOSE_ONE"

    rewards = models.normalize_giftcode_rewards(data.get("rewards"))
    if not rewards:
        return jsonify({"ok": False, "success": False, "error": "Vui lòng thêm ít nhất 1 dịch vụ quà tặng vào GiftCode."}), 400

    try:
        max_uses = _parse_strict_int(data.get("max_uses", 1))
        if max_uses < 1 or max_uses > 100000:
            raise ValueError("out of range")
    except (TypeError, ValueError):
        return jsonify({"ok": False, "success": False, "error": "Số lượt khách được dùng phải là số nguyên từ 1 đến 100.000."}), 400

    one_per_ip = bool(data.get("one_per_ip", True))
    one_per_target = bool(data.get("one_per_target", True))
    auto_fulfill = bool(data.get("auto_fulfill", True))
    is_active = bool(data.get("is_active", True))
    allowed_targets = models.normalize_giftcode_allowed_targets(data.get("allowed_targets"))
    raw_expires = data.get("expires_at")
    expires_at = None
    if raw_expires is not None and str(raw_expires).strip() != "":
        if not isinstance(raw_expires, str):
            return jsonify({"ok": False, "success": False, "error": "Định dạng ngày hết hạn (expires_at) không hợp lệ."}), 400
        expires_at = _parse_optional_expires_at(raw_expires)
        if expires_at is None:
            return jsonify({"ok": False, "success": False, "error": "Định dạng ngày hết hạn (expires_at) không hợp lệ."}), 400
    note = safe_str(data.get("note"), max_len=500) or None

    rewards_json = json.dumps(rewards, ensure_ascii=False)
    allowed_json = json.dumps(allowed_targets, ensure_ascii=False)

    db = models.SessionLocal()
    try:
        created_objs = []
        if mode == "batch":
            try:
                batch_count = _parse_strict_int(data.get("batch_count", 10))
                if batch_count < 1 or batch_count > 200:
                    raise ValueError("out of range")
            except (TypeError, ValueError):
                return jsonify({"ok": False, "success": False, "error": "Số lượng mã tạo hàng loạt phải từ 1 đến 200."}), 400

            raw_prefix = re.sub(r"[^A-Z0-9_-]", "", str(data.get("prefix") or "DTH-").strip().upper())[:20] or "DTH-"
            existing_codes = {r[0] for r in db.query(models.GiftCodeCampaign.code).all()}
            generated = []
            attempts = 0
            while len(generated) < batch_count and attempts < batch_count * 10:
                attempts += 1
                cand = f"{raw_prefix}{secrets.token_hex(3).upper()}"[:40]
                if cand not in existing_codes and models.normalize_giftcode_code(cand):
                    existing_codes.add(cand)
                    generated.append(cand)
            if not generated:
                return jsonify({"ok": False, "success": False, "error": "Không thể sinh mã GiftCode mới."}), 400

            for c in generated:
                gc = models.GiftCodeCampaign(
                    code=c,
                    title=title,
                    reward_mode=reward_mode,
                    rewards_json=rewards_json,
                    max_uses=max_uses,
                    used_count=0,
                    one_per_ip=one_per_ip,
                    one_per_target=one_per_target,
                    allowed_targets_json=allowed_json,
                    auto_fulfill=auto_fulfill,
                    is_active=is_active,
                    expires_at=expires_at,
                    note=note,
                )
                db.add(gc)
                created_objs.append(gc)
            db.commit()
            for obj in created_objs:
                db.refresh(obj)
            created_dicts = [o.to_admin_dict() for o in created_objs]
            return jsonify({
                "ok": True,
                "success": True,
                "mode": "batch",
                "created_count": len(created_dicts),
                "created_codes": [d["code"] for d in created_dicts],
                "giftcodes": _json_safe(created_dicts),
                "msg": f"Đã tạo hàng loạt thành công {len(created_dicts)} mã GiftCode!",
            }), 201

        # Single mode
        raw_code = str(data.get("code") or "").strip()
        if raw_code:
            code = models.normalize_giftcode_code(raw_code)
            if not code:
                return jsonify({"ok": False, "success": False, "error": "Mã GiftCode chỉ gồm chữ cái không dấu, số, dấu '-' hoặc '_' (3–40 ký tự)."}), 400
            if db.query(models.GiftCodeCampaign).filter(models.GiftCodeCampaign.code == code).first():
                return jsonify({"ok": False, "success": False, "error": f"Mã GiftCode \"{code}\" đã tồn tại."}), 409
        else:
            existing_codes = {r[0] for r in db.query(models.GiftCodeCampaign.code).all()}
            code = ""
            for _ in range(20):
                cand = f"DTH{secrets.token_hex(3).upper()}"
                if cand not in existing_codes:
                    code = cand
                    break
            if not code:
                return jsonify({"ok": False, "success": False, "error": "Không thể tạo mã ngẫu nhiên."}), 500

        gc = models.GiftCodeCampaign(
            code=code,
            title=title,
            reward_mode=reward_mode,
            rewards_json=rewards_json,
            max_uses=max_uses,
            used_count=0,
            one_per_ip=one_per_ip,
            one_per_target=one_per_target,
            allowed_targets_json=allowed_json,
            auto_fulfill=auto_fulfill,
            is_active=is_active,
            expires_at=expires_at,
            note=note,
        )
        db.add(gc)
        db.commit()
        db.refresh(gc)
        return jsonify({
            "ok": True,
            "success": True,
            "mode": "single",
            "created_count": 1,
            "created_codes": [gc.code],
            "giftcode": _json_safe(gc.to_admin_dict()),
            "msg": f"Đã tạo GiftCode {gc.code} ({max_uses} lượt dùng) thành công!",
        }), 201
    except Exception as exc:
        db.rollback()
        current_app.logger.exception("Internal error in admin route: %s", exc)
        return jsonify({"ok": False, "success": False, "error": "Lỗi hệ thống nội bộ, vui lòng thử lại sau."}), 500
    finally:
        db.close()


@admin_bp.route("/api/admin/giftcodes/<int:gc_id>", methods=["PUT"])
@admin_required
def admin_update_giftcode(gc_id):
    models.init_db()
    data = safe_json_dict(request)
    db = models.SessionLocal()
    try:
        gc = db.get(models.GiftCodeCampaign, gc_id)
        if not gc:
            return jsonify({"ok": False, "success": False, "error": "Không tìm thấy GiftCode."}), 404

        if "title" in data:
            gc.title = safe_str(data.get("title"), max_len=160) or gc.title
        if "reward_mode" in data:
            rm = safe_str(data.get("reward_mode"), max_len=32).upper()
            if rm in ("CHOOSE_ONE", "ALL_SERVICES"):
                gc.reward_mode = rm
        if "rewards" in data:
            rewards = models.normalize_giftcode_rewards(data.get("rewards"))
            if not rewards:
                return jsonify({"ok": False, "success": False, "error": "GiftCode phải có ít nhất 1 dịch vụ quà tặng."}), 400
            gc.rewards_json = json.dumps(rewards, ensure_ascii=False)
        if "max_uses" in data:
            try:
                mu = _parse_strict_int(data.get("max_uses"))
                if mu < int(gc.used_count or 0):
                    mu = int(gc.used_count or 0)
                gc.max_uses = mu
            except (TypeError, ValueError):
                return jsonify({"ok": False, "success": False, "error": "Số lượt tối đa không hợp lệ."}), 400
        if "one_per_ip" in data:
            gc.one_per_ip = bool(data.get("one_per_ip"))
        if "one_per_target" in data:
            gc.one_per_target = bool(data.get("one_per_target"))
        if "auto_fulfill" in data:
            gc.auto_fulfill = bool(data.get("auto_fulfill"))
        if "is_active" in data:
            gc.is_active = bool(data.get("is_active"))
        if "allowed_targets" in data:
            allowed = models.normalize_giftcode_allowed_targets(data.get("allowed_targets"))
            gc.allowed_targets_json = json.dumps(allowed, ensure_ascii=False)
        if "expires_at" in data:
            raw_exp = data.get("expires_at")
            if raw_exp is None or str(raw_exp).strip() == "":
                gc.expires_at = None
            else:
                if not isinstance(raw_exp, str):
                    return jsonify({"ok": False, "success": False, "error": "Định dạng ngày hết hạn (expires_at) không hợp lệ."}), 400
                parsed_exp = _parse_optional_expires_at(raw_exp)
                if parsed_exp is None:
                    return jsonify({"ok": False, "success": False, "error": "Định dạng ngày hết hạn (expires_at) không hợp lệ."}), 400
                gc.expires_at = parsed_exp
        if "note" in data:
            gc.note = safe_str(data.get("note"), max_len=500) or None

        gc.updated_at = models.now_gmt7()
        db.commit()
        db.refresh(gc)
        return jsonify({
            "ok": True,
            "success": True,
            "giftcode": _json_safe(gc.to_admin_dict()),
            "msg": f"Đã cập nhật GiftCode {gc.code} thành công!",
        }), 200
    except Exception as exc:
        db.rollback()
        current_app.logger.exception("Internal error in admin route: %s", exc)
        return jsonify({"ok": False, "success": False, "error": "Lỗi hệ thống nội bộ, vui lòng thử lại sau."}), 500
    finally:
        db.close()


@admin_bp.route("/api/admin/giftcodes/<int:gc_id>/adjust-uses", methods=["POST"])
@admin_required
def admin_adjust_giftcode_uses(gc_id):
    data = safe_json_dict(request)
    close_rem = bool(data.get("close_remaining"))
    delta = None
    set_max = None
    if not close_rem:
        if "set_max_uses" in data and data.get("set_max_uses") is not None:
            try:
                set_max = _parse_strict_int(data.get("set_max_uses"))
            except (TypeError, ValueError):
                return jsonify({"ok": False, "success": False, "error": "Số lượt tối đa không hợp lệ."}), 400
        elif "delta" in data and data.get("delta") is not None:
            try:
                delta = _parse_strict_int(data.get("delta"))
            except (TypeError, ValueError):
                return jsonify({"ok": False, "success": False, "error": "Số lượt cộng/trừ phải là số nguyên."}), 400
        else:
            return jsonify({"ok": False, "success": False, "error": "Thiếu tham số cộng/trừ số lượt."}), 400

    ok, msg, gc_data = models.adjust_giftcode_max_uses(
        None,
        giftcode_id=gc_id,
        delta=delta,
        set_max_uses=set_max,
        close_remaining=close_rem,
    )
    if not ok:
        return jsonify({"ok": False, "success": False, "error": msg, "msg": msg}), 404 if "Không tìm thấy" in msg else 400
    return jsonify({"ok": True, "success": True, "msg": msg, "giftcode": _json_safe(gc_data)}), 200


@admin_bp.route("/api/admin/giftcodes/<int:gc_id>/toggle", methods=["POST"])
@admin_required
def admin_toggle_giftcode(gc_id):
    db = models.SessionLocal()
    try:
        gc = db.get(models.GiftCodeCampaign, gc_id)
        if not gc:
            return jsonify({"ok": False, "success": False, "error": "Không tìm thấy GiftCode."}), 404
        gc.is_active = not bool(gc.is_active)
        gc.updated_at = models.now_gmt7()
        db.commit()
        db.refresh(gc)
        return jsonify({
            "ok": True,
            "success": True,
            "giftcode": _json_safe(gc.to_admin_dict()),
            "msg": f"Đã {'mở lại' if gc.is_active else 'tạm khóa'} GiftCode {gc.code}!",
        }), 200
    except Exception as exc:
        db.rollback()
        current_app.logger.exception("Internal error in admin route: %s", exc)
        return jsonify({"ok": False, "success": False, "error": "Lỗi hệ thống nội bộ, vui lòng thử lại sau."}), 500
    finally:
        db.close()


@admin_bp.route("/api/admin/giftcodes/<int:gc_id>/redemptions", methods=["GET"])
@admin_required
def admin_list_giftcode_redemptions(gc_id):
    db = models.SessionLocal()
    try:
        gc = db.get(models.GiftCodeCampaign, gc_id)
        if not gc:
            return jsonify({"ok": False, "success": False, "error": "Không tìm thấy GiftCode."}), 404
        reds = (
            db.query(models.GiftCodeRedemption)
            .filter(models.GiftCodeRedemption.gift_code_id == gc_id)
            .order_by(models.GiftCodeRedemption.redeemed_at.desc(), models.GiftCodeRedemption.id.desc())
            .all()
        )
        return jsonify({
            "ok": True,
            "success": True,
            "giftcode": _json_safe(gc.to_admin_dict()),
            "redemptions": _json_safe([r.to_admin_dict() for r in reds]),
        }), 200
    finally:
        db.close()


@admin_bp.route("/api/admin/giftcodes/<int:gc_id>/allowed-targets", methods=["POST"])
@admin_required
def admin_update_giftcode_allowed_targets(gc_id):
    """Thêm thêm nhiều người vào danh sách được phép nhận (append) hoặc thay thế danh sách."""
    data = safe_json_dict(request)
    mode = safe_str(data.get("mode") or "append", max_len=32).lower() or "append"
    incoming = models.normalize_giftcode_allowed_targets(data.get("targets") if "targets" in data else data.get("allowed_targets"))
    db = models.SessionLocal()
    try:
        gc = db.get(models.GiftCodeCampaign, gc_id)
        if not gc:
            return jsonify({"ok": False, "success": False, "error": "Không tìm thấy GiftCode."}), 404
        if mode == "replace":
            merged = incoming
        else:
            existing = gc.get_allowed_targets()
            merged = models.normalize_giftcode_allowed_targets(existing + incoming)
        gc.allowed_targets_json = json.dumps(merged, ensure_ascii=False)
        gc.updated_at = models.now_gmt7()
        db.commit()
        db.refresh(gc)
        return jsonify({
            "ok": True,
            "success": True,
            "giftcode": _json_safe(gc.to_admin_dict()),
            "msg": f"Đã cập nhật danh sách người nhận chỉ định ({len(merged)} người) cho mã {gc.code}!",
        }), 200
    except Exception as exc:
        db.rollback()
        current_app.logger.exception("Internal error in admin route: %s", exc)
        return jsonify({"ok": False, "success": False, "error": "Lỗi hệ thống nội bộ, vui lòng thử lại sau."}), 500
    finally:
        db.close()


@admin_bp.route("/api/admin/giftcodes/<int:gc_id>/redemptions/<int:rid>", methods=["DELETE"])
@admin_required
def admin_delete_giftcode_redemption(gc_id, rid):
    """Gỡ lượt nhận của 1 IP cụ thể để khách lỡ nhập sai UID có thể nhận lại."""
    db = models.SessionLocal()
    try:
        gc = db.get(models.GiftCodeCampaign, gc_id)
        if not gc:
            return jsonify({"ok": False, "success": False, "error": "Không tìm thấy GiftCode."}), 404
        red = (
            db.query(models.GiftCodeRedemption)
            .filter(
                models.GiftCodeRedemption.id == rid,
                models.GiftCodeRedemption.gift_code_id == gc_id,
            )
            .first()
        )
        if not red:
            return jsonify({"ok": False, "success": False, "error": "Không tìm thấy bản ghi lượt nhận IP này."}), 404
        removed_ip = red.client_ip
        target_lock_cls = getattr(models, "GiftCodeTargetLock", None)
        if target_lock_cls is not None:
            deleted_locks = (
                db.query(target_lock_cls)
                .filter(
                    target_lock_cls.gift_code_id == gc_id,
                    target_lock_cls.redemption_id == red.id,
                )
                .delete(synchronize_session=False)
            )
            if not deleted_locks and red.targets_norm_json:
                try:
                    tkeys = json.loads(red.targets_norm_json or "[]")
                    if isinstance(tkeys, list) and tkeys:
                        with db.begin_nested():
                            db.query(target_lock_cls).filter(
                                target_lock_cls.gift_code_id == gc_id,
                                target_lock_cls.target_key.in_([str(x) for x in tkeys]),
                            ).delete(synchronize_session=False)
                except Exception:
                    pass
        db.delete(red)
        from sqlalchemy import case as sa_case, func as sa_func
        db.query(models.GiftCodeCampaign).filter(models.GiftCodeCampaign.id == gc_id).update(
            {
                models.GiftCodeCampaign.used_count: sa_case(
                    (sa_func.coalesce(models.GiftCodeCampaign.used_count, 0) > 0, sa_func.coalesce(models.GiftCodeCampaign.used_count, 0) - 1),
                    else_=0,
                ),
                models.GiftCodeCampaign.updated_at: models.now_gmt7(),
            },
            synchronize_session=False,
        )
        db.commit()
        db.expire_all()
        gc = db.get(models.GiftCodeCampaign, gc_id) or gc
        return jsonify({
            "ok": True,
            "success": True,
            "removed_ip": removed_ip,
            "giftcode": _json_safe(gc.to_admin_dict()),
            "msg": f"Đã gỡ lượt nhận của IP {removed_ip} và hoàn lại 1 suất cho mã {gc.code}!",
        }), 200
    except Exception as exc:
        db.rollback()
        current_app.logger.exception("Internal error in admin route: %s", exc)
        return jsonify({"ok": False, "success": False, "error": "Lỗi hệ thống nội bộ, vui lòng thử lại sau."}), 500
    finally:
        db.close()


@admin_bp.route("/api/admin/giftcodes/<int:gc_id>", methods=["DELETE"])
@admin_required
def admin_delete_giftcode(gc_id):
    db = models.SessionLocal()
    try:
        gc = db.get(models.GiftCodeCampaign, gc_id)
        if not gc:
            return jsonify({"ok": False, "success": False, "error": "Không tìm thấy GiftCode."}), 404
        code_str = gc.code
        target_lock_cls = getattr(models, "GiftCodeTargetLock", None)
        if target_lock_cls is not None:
            db.query(target_lock_cls).filter(target_lock_cls.gift_code_id == gc_id).delete(synchronize_session=False)
        db.query(models.GiftCodeRedemption).filter(models.GiftCodeRedemption.gift_code_id == gc_id).delete(synchronize_session=False)
        db.delete(gc)
        db.commit()
        return jsonify({"ok": True, "success": True, "deleted_code": code_str, "msg": f"Đã xóa GiftCode {code_str}!"}), 200
    except Exception as exc:
        db.rollback()
        current_app.logger.exception("Internal error in admin route: %s", exc)
        return jsonify({"ok": False, "success": False, "error": "Lỗi hệ thống nội bộ, vui lòng thử lại sau."}), 500
    finally:
        db.close()


@admin_bp.route("/api/admin/giftcodes/batch-delete", methods=["POST"])
@admin_required
def admin_batch_delete_giftcodes():
    data = safe_json_dict(request)
    raw_ids = data.get("ids") if data.get("ids") is not None else data.get("giftcode_ids")
    if not isinstance(raw_ids, list):
        return jsonify({"ok": False, "success": False, "error": "Danh sách ID GiftCode không hợp lệ."}), 400
    ids = []
    for x in raw_ids:
        if isinstance(x, bool):
            continue
        try:
            ids.append(int(x))
        except (TypeError, ValueError):
            continue
    ids = list(dict.fromkeys(ids))
    if not ids:
        return jsonify({"ok": False, "success": False, "error": "Vui lòng chọn ít nhất 1 GiftCode cần xóa."}), 400

    db = models.SessionLocal()
    try:
        target_lock_cls = getattr(models, "GiftCodeTargetLock", None)
        if target_lock_cls is not None:
            db.query(target_lock_cls).filter(target_lock_cls.gift_code_id.in_(ids)).delete(synchronize_session=False)
        db.query(models.GiftCodeRedemption).filter(models.GiftCodeRedemption.gift_code_id.in_(ids)).delete(synchronize_session=False)
        deleted = db.query(models.GiftCodeCampaign).filter(models.GiftCodeCampaign.id.in_(ids)).delete(synchronize_session=False)
        db.commit()
        return jsonify({
            "ok": True,
            "success": True,
            "deleted_count": int(deleted or 0),
            "msg": f"Đã xóa thành công {int(deleted or 0)} mã GiftCode!",
        }), 200
    except Exception as exc:
        db.rollback()
        current_app.logger.exception("Internal error in admin route: %s", exc)
        return jsonify({"ok": False, "success": False, "error": "Lỗi hệ thống nội bộ, vui lòng thử lại sau."}), 500
    finally:
        db.close()


# ==============================================================================
# ADMIN AFFILIATE REFERRAL CONFIG & STATS (/api/admin/affiliate/*)
# ==============================================================================
def _trigger_affiliate_commission_safe(db, order):
    """Best-effort idempotent Affiliate commission trigger when Admin marks an order PAID/COMPLETED."""
    if not order:
        return None
    try:
        from services.fulfillment import award_affiliate_commission_if_eligible
        return award_affiliate_commission_if_eligible(db, order)
    except Exception as exc:
        try:
            current_app.logger.warning(
                "Affiliate commission hook failed for %s: %s",
                getattr(order, "order_id", "?"),
                exc,
            )
        except Exception:
            pass
        return None


def _build_affiliate_stats_payload(db, cfg: dict) -> dict:
    aff_cfg = models.get_affiliate_config(cfg)
    try:
        accounts = (
            db.query(models.AffiliateAccount)
            .order_by(
                models.AffiliateAccount.total_commission_earned.desc(),
                models.AffiliateAccount.referred_orders_count.desc(),
                models.AffiliateAccount.clicks_count.desc(),
                models.AffiliateAccount.id.desc(),
            )
            .all()
        )
    except Exception:
        db.rollback()
        accounts = []

    total_accounts = len(accounts)
    total_clicks = sum(int(a.clicks_count or 0) for a in accounts)
    total_referred_orders = sum(int(a.referred_orders_count or 0) for a in accounts)
    total_commission_paid = sum(int(a.total_commission_earned or 0) for a in accounts)

    top_accounts = accounts[:50]
    voucher_codes = [a.reward_voucher_code for a in top_accounts if a.reward_voucher_code]
    voucher_map = {}
    if voucher_codes:
        try:
            rv_rows = (
                db.query(models.RefundVoucher)
                .filter(models.RefundVoucher.code.in_(voucher_codes))
                .all()
            )
            for rv in rv_rows:
                rv_d = rv.to_dict()
                voucher_map[rv.code] = {
                    "balance": int(rv_d.get("remaining_amount") or 0),
                    "status": str(rv.status or "ACTIVE").upper(),
                }
        except Exception:
            db.rollback()
            voucher_map = {}

    top_referrers = []
    for acc in top_accounts:
        row = acc.to_dict(include_phone=True)
        row["zalo_masked"] = models.mask_phone_public(acc.zalo_phone)
        v_info = voucher_map.get(acc.reward_voucher_code or "")
        row["voucher_balance"] = int(v_info["balance"]) if v_info else 0
        row["voucher_status"] = v_info["status"] if v_info else "NOT_ISSUED"
        top_referrers.append(_json_safe(row))

    try:
        logs = (
            db.query(models.AffiliateCommissionLog)
            .order_by(
                models.AffiliateCommissionLog.created_at.desc(),
                models.AffiliateCommissionLog.id.desc(),
            )
            .limit(50)
            .all()
        )
        recent_logs = [_json_safe(lg.to_dict(include_referrer_phone=True)) for lg in logs]
    except Exception:
        db.rollback()
        recent_logs = []

    return {
        "config": aff_cfg,
        "summary": {
            "total_accounts": total_accounts,
            "total_clicks": total_clicks,
            "total_referred_orders": total_referred_orders,
            "total_commission_paid": total_commission_paid,
        },
        "top_referrers": top_referrers,
        "recent_logs": recent_logs,
    }


@admin_bp.route("/api/admin/affiliate/config", methods=["POST"])
@admin_required
def admin_update_affiliate_config():
    """Cập nhật cấu hình hệ thống Cộng Tác Viên / Affiliate vào PostgreSQL ConfigManager."""
    data = safe_json_dict(request)
    cfg = _load_admin_cfg()
    cur_aff = models.get_affiliate_config(cfg)

    if "enabled" in data:
        raw_en = data.get("enabled")
        if isinstance(raw_en, bool):
            enabled = raw_en
        elif isinstance(raw_en, (int, float)) and not isinstance(raw_en, bool):
            enabled = bool(raw_en)
        elif isinstance(raw_en, str):
            enabled = raw_en.strip().lower() not in ("0", "false", "no", "off", "")
        else:
            return jsonify({"ok": False, "success": False, "msg": "Trạng thái bật/tắt Affiliate không hợp lệ."}), 400
    else:
        enabled = bool(cur_aff.get("enabled", True))

    raw_pct = (
        data.get("default_commission_pct")
        if "default_commission_pct" in data
        else data.get("commission_pct")
    )
    if raw_pct is not None and raw_pct != "":
        if isinstance(raw_pct, (bool, dict, list, tuple, set)):
            return jsonify({"ok": False, "success": False, "msg": "Tỷ lệ hoa hồng phải là số từ 1% đến 30%."}), 400
        try:
            pct_val = float(str(raw_pct).strip().replace(",", "."))
        except (TypeError, ValueError):
            return jsonify({"ok": False, "success": False, "msg": "Tỷ lệ hoa hồng phải là số từ 1% đến 30%."}), 400
        if not math.isfinite(pct_val) or pct_val < 1.0 or pct_val > 30.0:
            return jsonify({"ok": False, "success": False, "msg": "Tỷ lệ hoa hồng phải nằm trong khoảng 1% đến 30%."}), 400
        default_commission_pct = round(pct_val, 2)
    else:
        default_commission_pct = float(cur_aff.get("default_commission_pct", 5.0))

    if "min_order_cash_amount" in data and data.get("min_order_cash_amount") not in (None, ""):
        ok_min, min_cash, min_err = parse_strict_int_bounded(
            data.get("min_order_cash_amount"),
            min_v=0,
            max_v=500_000_000,
            label="Giá trị đơn tiền mặt tối thiểu",
            allow_formatted=True,
        )
        if not ok_min:
            return jsonify({"ok": False, "success": False, "msg": min_err}), 400
    else:
        min_cash = int(cur_aff.get("min_order_cash_amount", 10000))

    new_aff = {
        "enabled": bool(enabled),
        "default_commission_pct": default_commission_pct,
        "min_order_cash_amount": int(min_cash),
    }
    cfg["affiliate"] = new_aff
    _save_admin_cfg(cfg)
    _invalidate_runtime_caches_safe()

    res = jsonify({
        "ok": True,
        "success": True,
        "affiliate": new_aff,
        "config": new_aff,
        "msg": "Đã lưu cấu hình Affiliate thành công!",
    })
    res.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    return res, 200


@admin_bp.route("/api/admin/affiliate/stats", methods=["GET"])
@admin_required
def admin_get_affiliate_stats():
    """Thống kê tổng quan & bảng xếp hạng Cộng Tác Viên (Affiliate)."""
    models.init_db()
    cfg = _load_admin_cfg()
    db = models.SessionLocal()
    try:
        stats = _build_affiliate_stats_payload(db, cfg)
        res = jsonify({
            "ok": True,
            "success": True,
            "affiliate": stats["config"],
            **stats,
        })
        res.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        return res, 200
    finally:
        db.close()


# ==============================================================================
# PHASE 13: ADMIN SEO STUDIO & CMS APIs (/api/admin/seo/*)
# ==============================================================================

_SEO_ALLOWED_CATEGORIES = ("lienquan", "mxh", "gift_tips", "tool")


def _seo_parse_faqs_compat(raw_faqs):
    try:
        import services.seo_pages as seo_pages_mod
        fn = getattr(seo_pages_mod, "parse_faqs_json", None) or getattr(seo_pages_mod, "normalize_faqs", None)
        if callable(fn):
            parsed = fn(raw_faqs)
            if isinstance(parsed, list):
                return parsed
    except Exception:
        pass

    items = raw_faqs
    if isinstance(raw_faqs, str):
        raw_str = raw_faqs.strip()
        if not raw_str:
            return []
        try:
            items = json.loads(raw_str)
        except Exception:
            return []
    if not isinstance(items, list):
        return []
    out = []
    for entry in items[:20]:
        if not isinstance(entry, dict):
            continue
        q = safe_str(entry.get("q") or entry.get("question"), max_len=280).strip()
        a = safe_str(entry.get("a") or entry.get("answer"), max_len=1200).strip()
        if q and a:
            out.append({"q": q, "a": a})
    return out


def _seo_sanitize_cta_url(raw_url: str, default_url: str = "/?tab=mxh") -> str:
    candidate = safe_str(raw_url, max_len=255).strip()
    if not candidate:
        return default_url
    lower = candidate.lower()
    if lower.startswith(("javascript:", "data:", "vbscript:", "file:")):
        return default_url
    if (candidate.startswith("/") and not candidate.startswith("//")) or lower.startswith(("https://", "http://")):
        return candidate
    return default_url


def _seo_parse_bool(raw_val, default: bool = True) -> bool:
    if isinstance(raw_val, bool):
        return raw_val
    if isinstance(raw_val, (int, float)) and not isinstance(raw_val, bool):
        return bool(raw_val)
    if isinstance(raw_val, str):
        v = raw_val.strip().lower()
        if v in ("1", "true", "yes", "on"):
            return True
        if v in ("0", "false", "no", "off", ""):
            return False
    return bool(default)


def _seo_no_store_response(payload: dict, status_code: int = 200):
    res = jsonify(payload)
    res.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    return res, status_code


def _seo_reserved_and_static_slugs() -> set:
    from services.seo_pages import RESERVED_SLUGS, get_all_tool_pages, get_all_static_pages
    blocked = {str(s).strip().lower() for s in (RESERVED_SLUGS or ())}
    for p in (get_all_tool_pages() or []):
        if isinstance(p, dict) and p.get("slug"):
            blocked.add(str(p["slug"]).strip().lower())
    for p in (get_all_static_pages() or []):
        if isinstance(p, dict) and p.get("slug"):
            blocked.add(str(p["slug"]).strip().lower())
    return blocked


_ADMIN_SEO_META_CONTENT_RE = re.compile(
    r"""\bcontent\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'/>]+))""",
    re.IGNORECASE,
)
_ADMIN_SEO_CORRUPTED_PREFIX_RE = re.compile(
    r"^meta(?:name)?(?:google-?site-?verification|msvalidate\.?01)content([A-Za-z0-9_-]*)$",
    re.IGNORECASE,
)
_ADMIN_SEO_CORRUPTED_SUFFIX_RE = re.compile(
    r"^metacontent([A-Za-z0-9_-]*?)name(?:google-?site-?verification|msvalidate\.?01)$",
    re.IGNORECASE,
)
_ADMIN_SEO_SAFE_CHARS_RE = re.compile(r"[^A-Za-z0-9_-]")


def sanitize_seo_verification_token(raw_val) -> str:
    """
    Extract clean verification token from <meta name=... content="...">, googleXXXX.html,
    or corrupted flattened strings like 'metanamegoogle-site-verificationcontent...',
    and sanitize strictly to [A-Za-z0-9_-].
    """
    cleaned = safe_str(raw_val, max_len=512).strip()
    if not cleaned:
        return ""
    lowered = cleaned.lower()
    if "<meta" in lowered or ("content=" in lowered and any(ch in cleaned for ch in ("<", ">", '"', "'"))):
        match = _ADMIN_SEO_META_CONTENT_RE.search(cleaned)
        if not match:
            return ""
        cleaned = (match.group(1) or match.group(2) or match.group(3) or "").strip()

    cleaned = re.sub(r"^\s*google-site-verification\s*:\s*", "", cleaned, flags=re.IGNORECASE).strip()
    if cleaned.lower().endswith(".html"):
        cleaned = cleaned[:-5].strip()

    m_pre = _ADMIN_SEO_CORRUPTED_PREFIX_RE.fullmatch(cleaned)
    m_suf = _ADMIN_SEO_CORRUPTED_SUFFIX_RE.fullmatch(cleaned) if not m_pre else None
    if m_pre:
        cleaned = (m_pre.group(1) or "").strip()
    elif m_suf:
        cleaned = (m_suf.group(1) or "").strip()
    elif re.match(r"^meta(?:name)?(?:google-?site-?verification|msvalidate)", cleaned, re.IGNORECASE):
        idx = cleaned.lower().find("content")
        cleaned = cleaned[idx + 7:].strip() if idx >= 0 else ""

    return _ADMIN_SEO_SAFE_CHARS_RE.sub("", cleaned)[:160]


@admin_bp.route("/api/admin/seo/overview", methods=["GET"])
@admin_required
def admin_seo_overview():
    """Tổng quan SEO Studio: cài đặt GSC/Bing, IndexNow, 6 Tool SEO, 15 bài tĩnh & toàn bộ SeoArticle DB."""
    import app as app_mod
    from services.seo_pages import get_all_tool_pages, get_all_static_pages, compute_seo_score
    from services.indexnow import get_indexnow_key

    models.init_db()
    base_url = app_mod._get_seo_public_base_url()
    settings = app_mod.get_seo_verification_settings() or {}
    raw_gsc = str(settings.get("google_site_verification") or "")
    raw_bing = str(settings.get("bing_site_verification") or "")
    clean_gsc = sanitize_seo_verification_token(raw_gsc)
    clean_bing = sanitize_seo_verification_token(raw_bing)
    if clean_gsc != raw_gsc or clean_bing != raw_bing:
        try:
            settings = app_mod.save_seo_verification_settings(clean_gsc, clean_bing)
        except Exception:
            settings = {
                "google_site_verification": clean_gsc,
                "bing_site_verification": clean_bing,
            }
    idx_key = get_indexnow_key()
    idx_info = {
        "key": idx_key,
        "key_url": f"{base_url}/{idx_key}.txt",
        "sitemap_url": f"{base_url}/sitemap.xml",
        "llms_url": f"{base_url}/llms.txt",
    }

    tool_pages = []
    for raw_p in (get_all_tool_pages() or []):
        p = app_mod._normalize_seo_page_dict(raw_p, source_default="tool")
        p["full_url"] = f"{base_url}/{p['slug']}"
        try:
            p["seo_score"] = compute_seo_score(p)
        except Exception:
            p["seo_score"] = {"score": 100, "checks": []}
        tool_pages.append(p)

    static_pages = []
    for raw_p in (get_all_static_pages() or []):
        p = app_mod._normalize_seo_page_dict(raw_p, source_default="static")
        p["full_url"] = f"{base_url}/{p['slug']}"
        try:
            p["seo_score"] = compute_seo_score(p)
        except Exception:
            p["seo_score"] = {"score": 90, "checks": []}
        static_pages.append(p)

    articles = []
    seo_model = getattr(models, "SeoArticle", None)
    if seo_model is not None:
        db = models.SessionLocal()
        try:
            rows = (
                db.query(seo_model)
                .order_by(seo_model.updated_at.desc(), seo_model.id.desc())
                .all()
            )
            for row in rows:
                d = app_mod._normalize_seo_page_dict(row.to_dict(), source_default="dynamic")
                d["full_url"] = f"{base_url}/{d['slug']}"
                try:
                    d["seo_score"] = compute_seo_score(d)
                except Exception:
                    d["seo_score"] = {"score": 0, "checks": []}
                articles.append(_json_safe(d))
        finally:
            db.close()

    published_dyn = sum(1 for a in articles if a.get("is_published"))
    sitemap_urls = app_mod._collect_sitemap_urls(base_url=base_url)

    return _seo_no_store_response({
        "ok": True,
        "success": True,
        "settings": settings,
        "google_site_verification": settings.get("google_site_verification", ""),
        "bing_site_verification": settings.get("bing_site_verification", ""),
        "indexnow": idx_info,
        "indexnow_key": idx_key,
        "indexnow_key_url": idx_info["key_url"],
        "sitemap_url": idx_info["sitemap_url"],
        "llms_url": idx_info["llms_url"],
        "counts": {
            "tools": len(tool_pages),
            "static": len(static_pages),
            "dynamic_total": len(articles),
            "dynamic_published": published_dyn,
            "sitemap_urls": len(sitemap_urls),
            "total_urls": len(sitemap_urls),
        },
        "tool_pages": tool_pages,
        "static_pages": static_pages,
        "articles": articles,
    }, 200)


@admin_bp.route("/api/admin/seo/articles", methods=["POST"])
@admin_required
def admin_create_seo_article():
    """Tạo bài viết SEO động mới (sanitize XSS, slugify_vi, chặn reserved slug, ping IndexNow)."""
    import app as app_mod
    from services.seo_pages import slugify_vi, sanitize_seo_html, compute_seo_score

    data = safe_json_dict(request)
    h1_title = safe_str(data.get("h1_title"), max_len=255).strip()
    meta_title = safe_str(data.get("meta_title"), max_len=255).strip()
    if not h1_title and not meta_title:
        return _seo_no_store_response({
            "ok": False,
            "success": False,
            "error": "Vui lòng nhập tiêu đề H1 hoặc Meta Title cho bài viết SEO.",
            "msg": "Vui lòng nhập tiêu đề H1 hoặc Meta Title cho bài viết SEO.",
        }, 400)
    if not h1_title:
        h1_title = meta_title
    if not meta_title:
        meta_title = h1_title

    raw_slug = safe_str(data.get("slug"), max_len=160).strip()
    slug = slugify_vi(raw_slug or h1_title or meta_title)
    if not slug or len(slug) < 2:
        return _seo_no_store_response({
            "ok": False,
            "success": False,
            "error": "Đường dẫn (slug) bài viết không hợp lệ.",
            "msg": "Đường dẫn (slug) bài viết không hợp lệ.",
        }, 400)

    if slug in _seo_reserved_and_static_slugs():
        return _seo_no_store_response({
            "ok": False,
            "success": False,
            "error": f"Slug '/{slug}' trùng với trang hệ thống, công cụ hoặc bài SEO tĩnh có sẵn.",
            "msg": f"Slug '/{slug}' trùng với trang hệ thống, công cụ hoặc bài SEO tĩnh có sẵn.",
        }, 400)

    category = safe_str(data.get("category"), max_len=32).strip().lower() or "mxh"
    if category not in _SEO_ALLOWED_CATEGORIES:
        return _seo_no_store_response({
            "ok": False,
            "success": False,
            "error": "Danh mục không hợp lệ (chỉ nhận: lienquan, mxh, gift_tips, tool).",
            "msg": "Danh mục không hợp lệ (chỉ nhận: lienquan, mxh, gift_tips, tool).",
        }, 400)

    primary_keyword = safe_str(data.get("primary_keyword"), max_len=200).strip()
    meta_description = safe_str(data.get("meta_description"), max_len=320).strip()
    raw_content_html = safe_str(data.get("content_html"), max_len=100_000)
    clean_html = sanitize_seo_html(raw_content_html)
    raw_faqs = data.get("faqs") if "faqs" in data else data.get("faqs_json", [])
    faqs_list = _seo_parse_faqs_compat(raw_faqs)
    faqs_json = json.dumps(faqs_list, ensure_ascii=False)
    cta_label = safe_str(data.get("cta_label"), max_len=160).strip() or "Đặt Đơn Ngay Tại DTH Portal"
    cta_url = _seo_sanitize_cta_url(data.get("cta_url"), default_url="/?tab=mxh")
    is_published = _seo_parse_bool(data.get("is_published"), default=True) if "is_published" in data else True

    models.init_db()
    seo_model = getattr(models, "SeoArticle", None)
    if seo_model is None:
        return _seo_no_store_response({
            "ok": False,
            "success": False,
            "error": "Bảng SeoArticle chưa sẵn sàng.",
            "msg": "Bảng SeoArticle chưa sẵn sàng.",
        }, 500)

    db = models.SessionLocal()
    try:
        existing = db.query(seo_model).filter(seo_model.slug == slug).first()
        if existing is not None:
            return _seo_no_store_response({
                "ok": False,
                "success": False,
                "error": f"Đã tồn tại bài viết SEO với slug '/{slug}'.",
                "msg": f"Đã tồn tại bài viết SEO với slug '/{slug}'.",
            }, 409)

        art = seo_model(
            slug=slug,
            category=category,
            primary_keyword=primary_keyword,
            meta_title=meta_title,
            meta_description=meta_description,
            h1_title=h1_title,
            content_html=clean_html,
            faqs_json=faqs_json,
            cta_label=cta_label,
            cta_url=cta_url,
            is_published=is_published,
            views_count=0,
        )
        db.add(art)
        db.commit()
        db.refresh(art)
        art_dict = app_mod._normalize_seo_page_dict(art.to_dict(), source_default="dynamic")
        base_url = app_mod._get_seo_public_base_url()
        art_dict["full_url"] = f"{base_url}/{art_dict['slug']}"
        art_dict["seo_score"] = compute_seo_score(art_dict)
    except Exception as exc:
        db.rollback()
        from sqlalchemy.exc import IntegrityError
        if isinstance(exc, IntegrityError):
            return _seo_no_store_response({
                "ok": False,
                "success": False,
                "error": f"Đã tồn tại bài viết SEO với slug '/{slug}'.",
                "msg": f"Đã tồn tại bài viết SEO với slug '/{slug}'.",
            }, 409)
        return _seo_no_store_response({
            "ok": False,
            "success": False,
            "error": f"Không thể tạo bài viết SEO: {exc}",
            "msg": f"Không thể tạo bài viết SEO: {exc}",
        }, 500)
    finally:
        db.close()

    _invalidate_runtime_caches_safe()
    if is_published:
        app_mod._call_ping_indexnow_compat([art_dict["full_url"]], base_url=base_url, async_fire=True)

    return _seo_no_store_response({
        "ok": True,
        "success": True,
        "article": _json_safe(art_dict),
        "seo_score": art_dict["seo_score"],
        "msg": f"Đã tạo bài viết SEO '/{art_dict['slug']}' thành công!",
    }, 201)


@admin_bp.route("/api/admin/seo/articles/<int:article_id>", methods=["PUT"])
@admin_required
def admin_update_seo_article(article_id):
    """Cập nhật bài viết SEO động (sanitize XSS, kiểm tra trùng slug, invalidate cache, ping IndexNow)."""
    import app as app_mod
    from services.seo_pages import slugify_vi, sanitize_seo_html, compute_seo_score

    data = safe_json_dict(request)
    models.init_db()
    seo_model = getattr(models, "SeoArticle", None)
    if seo_model is None:
        return _seo_no_store_response({
            "ok": False,
            "success": False,
            "error": "Bảng SeoArticle chưa sẵn sàng.",
            "msg": "Bảng SeoArticle chưa sẵn sàng.",
        }, 500)

    db = models.SessionLocal()
    try:
        art = db.query(seo_model).filter(seo_model.id == article_id).first()
        if art is None:
            return _seo_no_store_response({
                "ok": False,
                "success": False,
                "error": "Không tìm thấy bài viết SEO cần cập nhật.",
                "msg": "Không tìm thấy bài viết SEO cần cập nhật.",
            }, 404)

        if "slug" in data:
            new_slug = slugify_vi(safe_str(data.get("slug"), max_len=160).strip())
            if not new_slug or len(new_slug) < 2:
                return _seo_no_store_response({
                    "ok": False,
                    "success": False,
                    "error": "Slug bài viết không hợp lệ.",
                    "msg": "Slug bài viết không hợp lệ.",
                }, 400)
            if new_slug in _seo_reserved_and_static_slugs():
                return _seo_no_store_response({
                    "ok": False,
                    "success": False,
                    "error": f"Slug '/{new_slug}' trùng với trang hệ thống, công cụ hoặc bài SEO tĩnh.",
                    "msg": f"Slug '/{new_slug}' trùng với trang hệ thống, công cụ hoặc bài SEO tĩnh.",
                }, 400)
            dup = (
                db.query(seo_model)
                .filter(seo_model.slug == new_slug, seo_model.id != article_id)
                .first()
            )
            if dup is not None:
                return _seo_no_store_response({
                    "ok": False,
                    "success": False,
                    "error": f"Slug '/{new_slug}' đã được sử dụng bởi bài viết khác.",
                    "msg": f"Slug '/{new_slug}' đã được sử dụng bởi bài viết khác.",
                }, 409)
            art.slug = new_slug

        if "category" in data:
            cat = safe_str(data.get("category"), max_len=32).strip().lower()
            if cat not in _SEO_ALLOWED_CATEGORIES:
                return _seo_no_store_response({
                    "ok": False,
                    "success": False,
                    "error": "Danh mục không hợp lệ (lienquan, mxh, gift_tips, tool).",
                    "msg": "Danh mục không hợp lệ (lienquan, mxh, gift_tips, tool).",
                }, 400)
            art.category = cat

        if "primary_keyword" in data:
            art.primary_keyword = safe_str(data.get("primary_keyword"), max_len=200).strip()
        if "meta_title" in data:
            mt = safe_str(data.get("meta_title"), max_len=255).strip()
            if not mt:
                return _seo_no_store_response({
                    "ok": False,
                    "success": False,
                    "error": "Meta Title không được để trống.",
                    "msg": "Meta Title không được để trống.",
                }, 400)
            art.meta_title = mt
        if "meta_description" in data:
            art.meta_description = safe_str(data.get("meta_description"), max_len=320).strip()
        if "h1_title" in data:
            h1 = safe_str(data.get("h1_title"), max_len=255).strip()
            if not h1:
                return _seo_no_store_response({
                    "ok": False,
                    "success": False,
                    "error": "Tiêu đề H1 không được để trống.",
                    "msg": "Tiêu đề H1 không được để trống.",
                }, 400)
            art.h1_title = h1
        if "content_html" in data:
            art.content_html = sanitize_seo_html(safe_str(data.get("content_html"), max_len=100_000))
        if "faqs" in data or "faqs_json" in data:
            raw_faqs = data.get("faqs") if "faqs" in data else data.get("faqs_json", [])
            art.faqs_json = json.dumps(_seo_parse_faqs_compat(raw_faqs), ensure_ascii=False)
        if "cta_label" in data:
            art.cta_label = safe_str(data.get("cta_label"), max_len=160).strip() or "Đặt Đơn Ngay Tại DTH Portal"
        if "cta_url" in data:
            art.cta_url = _seo_sanitize_cta_url(data.get("cta_url"), default_url="/?tab=mxh")
        if "is_published" in data:
            art.is_published = _seo_parse_bool(data.get("is_published"), default=bool(art.is_published))

        art.updated_at = now_gmt7()
        db.commit()
        db.refresh(art)
        art_dict = app_mod._normalize_seo_page_dict(art.to_dict(), source_default="dynamic")
        base_url = app_mod._get_seo_public_base_url()
        art_dict["full_url"] = f"{base_url}/{art_dict['slug']}"
        art_dict["seo_score"] = compute_seo_score(art_dict)
        is_pub_now = bool(art.is_published)
    except Exception as exc:
        db.rollback()
        from sqlalchemy.exc import IntegrityError
        if isinstance(exc, IntegrityError):
            return _seo_no_store_response({
                "ok": False,
                "success": False,
                "error": "Slug bài viết đã được sử dụng bởi bài viết khác.",
                "msg": "Slug bài viết đã được sử dụng bởi bài viết khác.",
            }, 409)
        return _seo_no_store_response({
            "ok": False,
            "success": False,
            "error": f"Không thể cập nhật bài viết SEO: {exc}",
            "msg": f"Không thể cập nhật bài viết SEO: {exc}",
        }, 500)
    finally:
        db.close()

    _invalidate_runtime_caches_safe()
    if is_pub_now:
        app_mod._call_ping_indexnow_compat([art_dict["full_url"]], base_url=base_url, async_fire=True)

    return _seo_no_store_response({
        "ok": True,
        "success": True,
        "article": _json_safe(art_dict),
        "seo_score": art_dict["seo_score"],
        "msg": f"Đã cập nhật bài viết SEO '/{art_dict['slug']}'!",
    }, 200)


@admin_bp.route("/api/admin/seo/articles/<int:article_id>", methods=["DELETE"])
@admin_required
def admin_delete_seo_article(article_id):
    """Xóa bài viết SEO động và làm mới cache."""
    models.init_db()
    seo_model = getattr(models, "SeoArticle", None)
    if seo_model is None:
        return _seo_no_store_response({
            "ok": False,
            "success": False,
            "error": "Bảng SeoArticle chưa sẵn sàng.",
            "msg": "Bảng SeoArticle chưa sẵn sàng.",
        }, 500)

    db = models.SessionLocal()
    try:
        art = db.query(seo_model).filter(seo_model.id == article_id).first()
        if art is None:
            return _seo_no_store_response({
                "ok": False,
                "success": False,
                "error": "Không tìm thấy bài viết SEO cần xóa.",
                "msg": "Không tìm thấy bài viết SEO cần xóa.",
            }, 404)
        deleted_slug = str(art.slug or "")
        db.delete(art)
        db.commit()
    except Exception as exc:
        db.rollback()
        return _seo_no_store_response({
            "ok": False,
            "success": False,
            "error": f"Không thể xóa bài viết SEO: {exc}",
            "msg": f"Không thể xóa bài viết SEO: {exc}",
        }, 500)
    finally:
        db.close()

    _invalidate_runtime_caches_safe()
    return _seo_no_store_response({
        "ok": True,
        "success": True,
        "deleted_id": article_id,
        "deleted_slug": deleted_slug,
        "msg": f"Đã xóa bài viết SEO '/{deleted_slug}'!",
    }, 200)


@admin_bp.route("/api/admin/seo/settings", methods=["POST"])
@admin_required
def admin_save_seo_settings():
    """Lưu mã xác minh Google Search Console & Bing Webmaster Tools vào dth_portal_config."""
    import app as app_mod

    data = safe_json_dict(request)
    gsc = sanitize_seo_verification_token(data.get("google_site_verification"))
    bing = sanitize_seo_verification_token(data.get("bing_site_verification"))
    saved = app_mod.save_seo_verification_settings(gsc, bing)
    if isinstance(saved, dict):
        saved = {
            "google_site_verification": sanitize_seo_verification_token(saved.get("google_site_verification", "")),
            "bing_site_verification": sanitize_seo_verification_token(saved.get("bing_site_verification", "")),
        }
    _invalidate_runtime_caches_safe()

    return _seo_no_store_response({
        "ok": True,
        "success": True,
        "settings": saved,
        "google_site_verification": saved.get("google_site_verification", ""),
        "bing_site_verification": saved.get("bing_site_verification", ""),
        "msg": "Đã lưu cấu hình xác minh Google Search Console & Bing!",
    }, 200)


@admin_bp.route("/api/admin/seo/ping-indexnow", methods=["POST"])
@admin_required
def admin_ping_indexnow():
    """Thu thập toàn bộ URL trong sitemap.xml và gửi lên IndexNow (Bing/Yandex/Seznam/Naver)."""
    import app as app_mod

    base_url = app_mod._get_seo_public_base_url()
    urls = app_mod._collect_sitemap_urls(base_url=base_url)
    ping_res = app_mod._call_ping_indexnow_compat(urls, base_url=base_url, async_fire=False)
    is_ok = bool(ping_res.get("ok"))

    return _seo_no_store_response({
        "ok": is_ok,
        "success": is_ok,
        "urls_count": len(urls),
        "submitted_count": int(ping_res.get("submitted_count") or len(urls)),
        "status_code": ping_res.get("status_code", 0),
        "key": ping_res.get("key", ""),
        "message": ping_res.get("message", ""),
        "msg": ping_res.get("message", "Đã hoàn tất gửi IndexNow."),
        "result": ping_res,
    }, 200)


@admin_bp.route("/api/admin/watchdog/run", methods=["POST"])
def api_admin_watchdog_run():
    """Phase 5.4: Manually or cron-trigger Admin Telegram operational watchdog checks."""
    import app as app_mod
    from services.admin_watchdog import run_admin_watchdog_checks
    cfg = app_mod.load_config()
    bal_vnd = None
    try:
        bal_vnd, _, _ = app_mod.tangtim_fetch_balance()
    except Exception:
        bal_vnd = None
    res = run_admin_watchdog_checks(cfg=cfg, tangtim_balance=bal_vnd)
    return jsonify(res), 200

