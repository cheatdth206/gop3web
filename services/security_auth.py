"""Security Auth services:
- #145 Login logs, masked IPv4, 30-day anomaly detection, logout all devices (session_version), 90-day cleanup
- #146 Admin 2FA via Telegram 6-digit OTP (5m TTL, hashed, 1 active, 5-fail 15m lock, 8 single-use backup codes, ADMIN_RECOVERY_SECRET)
- #151 Unified temporary attempt lockouts (5 fails/10m -> 15m lock, doubling up to 60m, generic messages)
"""

from __future__ import annotations

import hashlib
import hmac
import json
import math
import os
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

import models
from models_growth_security import (
    AdminOtpCode,
    AdminTwoFactor,
    AttemptLimit,
    LoginLog,
    UserSecurityState,
    ensure_growth_security_tables,
)
from services.data_crypto import decrypt, encrypt, hmac_lookup_hash, is_encryption_enabled


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _to_naive_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt
    return dt.astimezone(timezone.utc).replace(tzinfo=None)


def _to_aware_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


# ---------------------------------------------------------------------------
# #151 — Unified Temporary Lockouts (attempt_limits)
# ---------------------------------------------------------------------------
LOCKOUT_MAX_FAILS = 5
LOCKOUT_WINDOW_MINUTES = 10
LOCKOUT_BASE_MINUTES = 15
LOCKOUT_MAX_MINUTES = 60


def check_attempt_lockout(key: str, *, now_utc: datetime | None = None) -> tuple[bool, int, str]:
    """Return (allowed, retry_after_seconds, generic_message)."""
    ensure_growth_security_tables()
    now = now_utc or _utc_now()
    clean_key = str(key or "").strip()[:160]
    if not clean_key:
        return True, 0, ""

    db = models.SessionLocal()
    try:
        row = db.query(AttemptLimit).filter(AttemptLimit.key == clean_key).first()
        if row is None or row.locked_until is None:
            return True, 0, ""
        locked_until = _to_aware_utc(row.locked_until)
        if locked_until and locked_until > now:
            retry_sec = max(1, int(math.ceil((locked_until - now).total_seconds())))
            mins = max(1, int(math.ceil(retry_sec / 60.0)))
            return (
                False,
                retry_sec,
                f"Sai quá nhiều lần, vui lòng thử lại sau {mins} phút.",
            )
        return True, 0, ""
    finally:
        db.close()


def record_failed_attempt(key: str, *, now_utc: datetime | None = None) -> dict[str, Any]:
    """Record a failed attempt; 5 fails in 10 min locks 15 min, doubling up to 60 min on repeat."""
    ensure_growth_security_tables()
    now = now_utc or _utc_now()
    clean_key = str(key or "").strip()[:160]

    db = models.SessionLocal()
    try:
        row = db.query(AttemptLimit).filter(AttemptLimit.key == clean_key).first()
        if row is None:
            row = AttemptLimit(
                key=clean_key,
                count=1,
                lock_strikes=0,
                first_at=_to_naive_utc(now),
                locked_until=None,
                updated_at=_to_naive_utc(now),
            )
            db.add(row)
        else:
            first_at = _to_aware_utc(row.first_at) or now
            locked_until = _to_aware_utc(row.locked_until)
            # If window elapsed and not currently locked, reset count (keep lock_strikes for backoff)
            if (locked_until is None or locked_until <= now) and (now - first_at) > timedelta(minutes=LOCKOUT_WINDOW_MINUTES):
                row.count = 1
                row.first_at = _to_naive_utc(now)
                row.locked_until = None
            else:
                if locked_until is not None and locked_until <= now:
                    row.count = 1
                    row.first_at = _to_naive_utc(now)
                    row.locked_until = None
                else:
                    row.count = int(row.count or 0) + 1
            row.updated_at = _to_naive_utc(now)

        locked = False
        lock_minutes = 0
        if int(row.count or 0) >= LOCKOUT_MAX_FAILS:
            strikes = int(row.lock_strikes or 0)
            lock_minutes = min(LOCKOUT_MAX_MINUTES, LOCKOUT_BASE_MINUTES * (2 ** strikes))
            row.lock_strikes = strikes + 1
            row.locked_until = _to_naive_utc(now + timedelta(minutes=lock_minutes))
            row.count = 0
            locked = True

        db.commit()
        return {
            "key": clean_key,
            "locked": locked,
            "lock_minutes": lock_minutes,
            "remaining": max(0, LOCKOUT_MAX_FAILS - int(row.count or 0)) if not locked else 0,
            "message": (
                f"Sai quá nhiều lần, vui lòng thử lại sau {lock_minutes} phút."
                if locked
                else "Thông tin không chính xác, vui lòng thử lại."
            ),
        }
    except Exception:
        db.rollback()
        return {"key": clean_key, "locked": False, "lock_minutes": 0, "remaining": 1, "message": "Vui lòng thử lại."}
    finally:
        db.close()


def clear_attempt_limit(key: str) -> None:
    """Clear login failure counter on successful login (caller keeps login-ip key intact)."""
    ensure_growth_security_tables()
    clean_key = str(key or "").strip()[:160]
    if not clean_key:
        return
    db = models.SessionLocal()
    try:
        row = db.query(AttemptLimit).filter(AttemptLimit.key == clean_key).first()
        if row is not None:
            db.delete(row)
            db.commit()
    except Exception:
        db.rollback()
    finally:
        db.close()


def cleanup_expired_attempt_limits(*, now_utc: datetime | None = None) -> int:
    ensure_growth_security_tables()
    now = now_utc or _utc_now()
    stale_cutoff = _to_naive_utc(now - timedelta(hours=24))
    db = models.SessionLocal()
    try:
        rows = db.query(AttemptLimit).filter(AttemptLimit.updated_at < stale_cutoff).all()
        n = len(rows)
        for r in rows:
            db.delete(r)
        db.commit()
        return n
    except Exception:
        db.rollback()
        return 0
    finally:
        db.close()


# ---------------------------------------------------------------------------
# #145 — Login Logs, Truncated IP, Anomaly Detection & Logout All Devices
# ---------------------------------------------------------------------------
def truncate_ip_privacy(ip_raw: str | None) -> str:
    """Keep first 3 IPv4 octets (e.g. 203.113.152.0/24) or truncated IPv6 to minimize PII."""
    ip = str(ip_raw or "").strip()
    if not ip:
        return "unknown"
    parts = ip.split(".")
    if len(parts) == 4 and all(p.isdigit() for p in parts):
        return f"{parts[0]}.{parts[1]}.{parts[2]}.0"
    if ":" in ip:
        segs = ip.split(":")
        return ":".join(segs[:3]) + "::"
    return ip[:32]


def record_login_event(
    *,
    user_id: str,
    ip: str,
    user_agent: str,
    method: str = "password",
    success: bool = True,
    telegram_alerter: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """Record login attempt, flag new IP/UA within 30 days without blocking, and alert admin/user."""
    ensure_growth_security_tables()
    uid = str(user_id or "unknown").strip()[:80]
    masked_ip = truncate_ip_privacy(ip)
    ip_h = hmac_lookup_hash(masked_ip, normalizer="raw")
    ua = str(user_agent or "").strip()[:280]
    now = _utc_now()
    cutoff_30d = _to_naive_utc(now - timedelta(days=30))

    db = models.SessionLocal()
    try:
        is_anomaly = False
        if success:
            prior = (
                db.query(LoginLog)
                .filter(
                    LoginLog.user_id == uid,
                    LoginLog.success.is_(True),
                    LoginLog.created_at >= cutoff_30d,
                )
                .all()
            )
            if prior:
                seen_ips = {p.ip_hash for p in prior}
                seen_uas = {p.user_agent for p in prior}
                if ip_h not in seen_ips or (ua and ua not in seen_uas):
                    is_anomaly = True

        entry = LoginLog(
            user_id=uid,
            ip=masked_ip,
            ip_hash=ip_h,
            user_agent=ua,
            method=str(method or "password")[:24],
            success=bool(success),
            is_anomaly=is_anomaly,
            acknowledged=False,
            created_at=_to_naive_utc(now),
        )
        db.add(entry)

        if is_anomaly:
            sec = db.query(UserSecurityState).filter(UserSecurityState.user_id == uid).first()
            if sec is None:
                sec = UserSecurityState(
                    user_id=uid,
                    session_version=1,
                    anomaly_banner=True,
                    anomaly_message=f"Có đăng nhập từ thiết bị lạ ({masked_ip}).",
                    updated_at=_to_naive_utc(now),
                )
                db.add(sec)
            else:
                sec.anomaly_banner = True
                sec.anomaly_message = f"Có đăng nhập từ thiết bị lạ ({masked_ip})."
                sec.updated_at = _to_naive_utc(now)

        db.commit()
        db.refresh(entry)

        if is_anomaly and uid == "admin" and telegram_alerter is not None:
            try:
                telegram_alerter(f"⚠️ Cảnh báo đăng nhập Admin lạ: IP {masked_ip} | Thiết bị: {ua[:100]}")
            except Exception:
                pass

        return {
            "id": entry.id,
            "user_id": uid,
            "ip": masked_ip,
            "user_agent": ua,
            "method": entry.method,
            "success": bool(entry.success),
            "is_anomaly": is_anomaly,
            "created_at": entry.created_at.isoformat() if entry.created_at else "",
        }
    except Exception:
        db.rollback()
        return {"user_id": uid, "is_anomaly": False}
    finally:
        db.close()


def get_user_recent_logins(user_id: str, limit: int = 10) -> dict[str, Any]:
    ensure_growth_security_tables()
    uid = str(user_id).strip()
    db = models.SessionLocal()
    try:
        rows = (
            db.query(LoginLog)
            .filter(LoginLog.user_id == uid)
            .order_by(LoginLog.created_at.desc(), LoginLog.id.desc())
            .limit(max(1, min(50, int(limit))))
            .all()
        )
        sec = db.query(UserSecurityState).filter(UserSecurityState.user_id == uid).first()
        return {
            "session_version": int(sec.session_version) if sec else 1,
            "anomaly_banner": bool(sec.anomaly_banner) if sec else False,
            "anomaly_message": (sec.anomaly_message if sec else "") or "",
            "activities": [
                {
                    "id": r.id,
                    "ip": r.ip,
                    "user_agent": r.user_agent,
                    "method": r.method,
                    "success": bool(r.success),
                    "is_anomaly": bool(r.is_anomaly),
                    "created_at": r.created_at.isoformat() if r.created_at else "",
                }
                for r in rows
            ],
        }
    finally:
        db.close()


def revoke_all_user_sessions(user_id: str, *, reason: str = "user_logout_all") -> dict[str, Any]:
    """Increment user's session_version and revoke all active AuthSession rows in DB."""
    ensure_growth_security_tables()
    uid = str(user_id).strip()
    now = _utc_now()
    db = models.SessionLocal()
    try:
        sec = db.query(UserSecurityState).filter(UserSecurityState.user_id == uid).first()
        if sec is None:
            sec = UserSecurityState(
                user_id=uid,
                session_version=2,
                anomaly_banner=False,
                anomaly_message="",
                updated_at=_to_naive_utc(now),
            )
            db.add(sec)
        else:
            sec.session_version = int(sec.session_version or 1) + 1
            sec.anomaly_banner = False
            sec.anomaly_message = ""
            sec.updated_at = _to_naive_utc(now)

        # Revoke all DB auth_sessions for this user
        revoked_count = 0
        try:
            sessions = (
                db.query(models.AuthSession)
                .filter(models.AuthSession.user_id == uid, models.AuthSession.revoked_at.is_(None))
                .all()
            )
            for s in sessions:
                s.revoked_at = _to_naive_utc(now)
                revoked_count += 1
        except Exception:
            pass

        # Record action in LoginLog
        db.add(
            LoginLog(
                user_id=uid,
                ip="system",
                ip_hash="",
                user_agent=reason[:120],
                method="revoke_all",
                success=True,
                is_anomaly=False,
                created_at=_to_naive_utc(now),
            )
        )
        db.commit()
        return {"ok": True, "session_version": sec.session_version, "revoked_sessions": revoked_count}
    except Exception:
        db.rollback()
        return {"ok": False, "error": "Không thể đăng xuất mọi thiết bị."}
    finally:
        db.close()


def cleanup_old_login_logs(days: int = 90) -> int:
    ensure_growth_security_tables()
    cutoff = _to_naive_utc(_utc_now() - timedelta(days=max(1, int(days))))
    db = models.SessionLocal()
    try:
        rows = db.query(LoginLog).filter(LoginLog.created_at < cutoff).all()
        n = len(rows)
        for r in rows:
            db.delete(r)
        db.commit()
        return n
    except Exception:
        db.rollback()
        return 0
    finally:
        db.close()


# ---------------------------------------------------------------------------
# #146 — Admin 2FA (Telegram 6-digit OTP + 8 Single-Use Backup Codes)
# ---------------------------------------------------------------------------
OTP_TTL_SECONDS = 300


def _hash_otp_code(admin_id: str, code: str) -> str:
    salt = os.environ.get("HMAC_SECRET_KEY") or os.environ.get("SECRET_KEY") or "dthub-2fa-salt"
    return hmac.new(str(salt).encode("utf-8"), f"{admin_id}:{code.strip()}".encode("utf-8"), hashlib.sha256).hexdigest()


def is_admin_2fa_enabled(admin_id: str = "admin") -> bool:
    ensure_growth_security_tables()
    db = models.SessionLocal()
    try:
        row = db.query(AdminTwoFactor).filter(AdminTwoFactor.admin_id == admin_id).first()
        return bool(row and row.enabled)
    finally:
        db.close()


def get_admin_2fa_status(admin_id: str = "admin") -> dict[str, Any]:
    ensure_growth_security_tables()
    db = models.SessionLocal()
    try:
        row = db.query(AdminTwoFactor).filter(AdminTwoFactor.admin_id == admin_id).first()
        if row is None:
            return {"enabled": False, "chat_id_set": False, "backup_codes_remaining": 0}
        try:
            hashes = json.loads(row.backup_codes_hash or "[]")
            if not isinstance(hashes, list):
                hashes = []
        except Exception:
            hashes = []
        return {
            "enabled": bool(row.enabled),
            "chat_id_set": bool(row.chat_id),
            "backup_codes_remaining": len(hashes),
            "updated_at": row.updated_at.isoformat() if row.updated_at else "",
        }
    finally:
        db.close()


def issue_admin_otp(
    *,
    admin_id: str = "admin",
    purpose: str = "login",
    chat_id_override: str | None = None,
    telegram_sender: Callable[[str, str], bool] | None = None,
) -> tuple[dict[str, Any], int]:
    """Generate a single active 6-digit OTP (5m TTL, hashed in DB, invalidates previous OTPs)."""
    ensure_growth_security_tables()
    allowed, retry_after, msg = check_attempt_lockout(f"otp:{admin_id}")
    if not allowed:
        return {"ok": False, "locked": True, "retry_after": retry_after, "error": msg}, 429

    db = models.SessionLocal()
    try:
        cfg = db.query(AdminTwoFactor).filter(AdminTwoFactor.admin_id == admin_id).first()
        target_chat_id = str(chat_id_override or "").strip()
        if not target_chat_id and cfg and cfg.chat_id:
            target_chat_id = decrypt(cfg.chat_id)
        if not target_chat_id:
            return {"ok": False, "error": "Chưa cấu hình Telegram chat_id nhận mã OTP."}, 400

        # Invalidate all previous active OTPs for this admin
        db.query(AdminOtpCode).filter(
            AdminOtpCode.admin_id == admin_id,
            AdminOtpCode.consumed.is_(False),
        ).update({"consumed": True})

        plain_code = f"{secrets.randbelow(1_000_000):06d}"
        now = _utc_now()
        otp_row = AdminOtpCode(
            admin_id=admin_id,
            purpose=purpose[:24],
            code_hash=_hash_otp_code(admin_id, plain_code),
            expires_at=_to_naive_utc(now + timedelta(seconds=OTP_TTL_SECONDS)),
            attempts=0,
            consumed=False,
            created_at=_to_naive_utc(now),
        )
        db.add(otp_row)

        if purpose == "setup":
            enc_chat = encrypt(target_chat_id, with_prefix=True) if is_encryption_enabled() else target_chat_id
            if cfg is None:
                db.add(AdminTwoFactor(admin_id=admin_id, enabled=False, chat_id=enc_chat, backup_codes_hash="[]", updated_at=_to_naive_utc(now)))
            else:
                cfg.chat_id = enc_chat
                cfg.updated_at = _to_naive_utc(now)

        db.commit()

        delivered = False
        if telegram_sender is not None:
            try:
                delivered = bool(
                    telegram_sender(
                        target_chat_id,
                        f"🔐 Mã OTP quản trị DTHub ({purpose}): {plain_code}\nHiệu lực 5 phút. Không chia sẻ mã này.",
                    )
                )
            except Exception:
                delivered = False
        else:
            # Attempt default Telegram admin bot if configured
            try:
                from services.telegram_bot import send_telegram_message

                delivered = bool(
                    send_telegram_message(
                        f"🔐 Mã OTP quản trị DTHub: {plain_code} (hiệu lực 5 phút)",
                        chat_id=target_chat_id,
                    )
                )
            except Exception:
                delivered = False

        res: dict[str, Any] = {
            "ok": True,
            "delivered": delivered,
            "expires_in": OTP_TTL_SECONDS,
            "msg": "Đã gửi mã OTP 6 số qua Telegram (hiệu lực 5 phút).",
        }
        # Expose plain code ONLY in test/dev hook return when caller explicitly passes telegram_sender
        if telegram_sender is not None:
            res["_test_otp"] = plain_code
        return res, 200
    except Exception:
        db.rollback()
        return {"ok": False, "error": "Không thể tạo mã OTP lúc này."}, 500
    finally:
        db.close()


def verify_admin_otp_or_backup(
    *,
    code: str,
    admin_id: str = "admin",
    purpose: str = "login",
    recovery_secret: str = "",
) -> tuple[dict[str, Any], int]:
    """Verify 6-digit OTP, single-use backup code, or ADMIN_RECOVERY_SECRET."""
    ensure_growth_security_tables()
    lock_key = f"otp:{admin_id}"
    allowed, retry_after, msg = check_attempt_lockout(lock_key)
    if not allowed:
        return {"ok": False, "locked": True, "retry_after": retry_after, "error": msg}, 429

    # Emergency recovery via env ADMIN_RECOVERY_SECRET
    env_recovery = str(os.environ.get("ADMIN_RECOVERY_SECRET") or "").strip()
    if recovery_secret and env_recovery and hmac.compare_digest(recovery_secret.strip().encode("utf-8"), env_recovery.encode("utf-8")):
        clear_attempt_limit(lock_key)
        return {"ok": True, "method": "recovery_secret", "msg": "Khôi phục 2FA thành công."}, 200

    raw_code = str(code or "").strip()
    if not raw_code:
        return {"ok": False, "error": "Vui lòng nhập mã xác thực."}, 400

    now = _utc_now()
    db = models.SessionLocal()
    try:
        # 1. Check active OTP
        otp = (
            db.query(AdminOtpCode)
            .filter(
                AdminOtpCode.admin_id == admin_id,
                AdminOtpCode.purpose == purpose,
                AdminOtpCode.consumed.is_(False),
            )
            .order_by(AdminOtpCode.id.desc())
            .first()
        )
        provided_hash = _hash_otp_code(admin_id, raw_code)
        if otp is not None:
            exp = _to_aware_utc(otp.expires_at)
            if exp and exp >= now and hmac.compare_digest(otp.code_hash.encode("utf-8"), provided_hash.encode("utf-8")):
                otp.consumed = True
                backup_plain: list[str] = []
                if purpose == "setup":
                    cfg = db.query(AdminTwoFactor).filter(AdminTwoFactor.admin_id == admin_id).first()
                    if cfg is None:
                        cfg = AdminTwoFactor(admin_id=admin_id, enabled=True, chat_id="", backup_codes_hash="[]", updated_at=_to_naive_utc(now))
                        db.add(cfg)
                    backup_plain = [f"{secrets.token_hex(2).upper()}-{secrets.token_hex(2).upper()}" for _ in range(8)]
                    cfg.enabled = True
                    cfg.backup_codes_hash = json.dumps([_hash_otp_code(admin_id, c) for c in backup_plain])
                    cfg.updated_at = _to_naive_utc(now)
                db.commit()
                clear_attempt_limit(lock_key)
                out: dict[str, Any] = {"ok": True, "method": "otp", "msg": "Xác thực 2FA thành công."}
                if backup_plain:
                    out["backup_codes"] = backup_plain
                return out, 200
            else:
                otp.attempts = int(otp.attempts or 0) + 1
                db.commit()

        # 2. Check single-use backup codes (login purpose only)
        if purpose == "login":
            cfg = db.query(AdminTwoFactor).filter(AdminTwoFactor.admin_id == admin_id, AdminTwoFactor.enabled.is_(True)).first()
            if cfg is not None:
                try:
                    hashes = json.loads(cfg.backup_codes_hash or "[]")
                except Exception:
                    hashes = []
                b_hash = _hash_otp_code(admin_id, raw_code.upper())
                if b_hash in hashes:
                    hashes.remove(b_hash)
                    cfg.backup_codes_hash = json.dumps(hashes)
                    cfg.updated_at = _to_naive_utc(now)
                    db.commit()
                    clear_attempt_limit(lock_key)
                    return {
                        "ok": True,
                        "method": "backup_code",
                        "backup_codes_remaining": len(hashes),
                        "msg": "Xác thực bằng mã dự phòng thành công.",
                    }, 200

        fail_info = record_failed_attempt(lock_key)
        status = 429 if fail_info.get("locked") else 401
        return {
            "ok": False,
            "locked": bool(fail_info.get("locked")),
            "remaining": fail_info.get("remaining", 0),
            "error": fail_info.get("message") or "Mã xác thực không chính xác hoặc đã hết hạn.",
        }, status
    except Exception:
        db.rollback()
        return {"ok": False, "error": "Không thể xác thực mã 2FA."}, 500
    finally:
        db.close()


def disable_admin_2fa(admin_id: str = "admin") -> bool:
    ensure_growth_security_tables()
    db = models.SessionLocal()
    try:
        cfg = db.query(AdminTwoFactor).filter(AdminTwoFactor.admin_id == admin_id).first()
        if cfg is not None:
            cfg.enabled = False
            cfg.updated_at = _to_naive_utc(_utc_now())
            db.commit()
        return True
    except Exception:
        db.rollback()
        return False
    finally:
        db.close()
