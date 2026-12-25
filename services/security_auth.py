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
import logging
import os
import secrets
import re
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

import models
from models_growth_security import (
    AdminOtpCode,
    AdminTwoFactorChange,
    AdminTwoFactor,
    AttemptLimit,
    LoginLog,
    UserSecurityState,
    ensure_growth_security_tables,
)
from services.data_crypto import decrypt, encrypt, hmac_lookup_hash, is_encryption_enabled
from services.admin_password_policy import admin_2fa_required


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
    # Required policy must never allow password-only login or an old session.
    if admin_2fa_required():
        return True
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


def _admin_otp_delivery_ok(result: Any) -> bool:
    """Telegram's existing sender returns (ok, description), not a bare bool."""
    if isinstance(result, tuple):
        return bool(result and result[0] is True)
    return result is True


def _deliver_admin_otp(chat_id: str, text: str, sender=None) -> bool:
    try:
        if sender is not None:
            return _admin_otp_delivery_ok(sender(chat_id, text))
        from services.telegram_bot import send_telegram_message
        return _admin_otp_delivery_ok(send_telegram_message(text, chat_id=chat_id, sensitive=True))
    except Exception:
        return False


def _challenge_hash(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _allowed_private_admin_chat(chat_id: str) -> bool:
    from services.telegram_bot import get_allowed_telegram_admin_ids
    return bool(re.fullmatch(r"[1-9][0-9]{0,18}", chat_id or "") and
                chat_id in get_allowed_telegram_admin_ids())


def _2fa_config_revision(cfg: AdminTwoFactor | None) -> str:
    if cfg is None:
        return _challenge_hash("absent")
    return _challenge_hash(json.dumps([
        bool(cfg.enabled), str(cfg.chat_id or ""), str(cfg.backup_codes_hash or ""),
        cfg.updated_at.isoformat() if cfg.updated_at else "",
    ], separators=(",", ":")))


def start_admin_2fa_change(*, session_id: str, action: str, target_chat_id: str = "",
                           admin_id: str = "admin", telegram_sender=None) -> tuple[dict[str, Any], int]:
    """Stage an OTP challenge after the route verified a fresh password.
    Existing 2FA state is never changed by challenge generation or delivery.
    """
    if not re.fullmatch(r"[0-9a-f]{32}", session_id or "") or action not in ("setup", "reconfigure", "disable"):
        return {"ok": False, "error": "Phiên hoặc thao tác bảo mật không hợp lệ."}, 400
    if action == "disable" and admin_2fa_required():
        return {"ok": False, "error": "Chính sách máy chủ bắt buộc 2FA."}, 403
    if not (os.environ.get("HMAC_SECRET_KEY") or os.environ.get("SECRET_KEY")):
        return {"ok": False, "error": "Chưa cấu hình khóa bảo mật máy chủ."}, 503
    ensure_growth_security_tables()
    lock_key = f"otp-change:{admin_id}"
    allowed, retry_after, msg = check_attempt_lockout(lock_key)
    if not allowed:
        return {"ok": False, "locked": True, "retry_after": retry_after, "error": msg}, 429
    challenge = secrets.token_urlsafe(32)
    challenge_hash = _challenge_hash(challenge)
    session_hash = _challenge_hash(session_id)
    now = _utc_now()
    current_chat = ""
    current_code = ""
    target_code = ""
    target_chat = str(target_chat_id or "").strip()
    db = models.SessionLocal()
    try:
        pending = db.query(AdminTwoFactorChange).filter_by(admin_id=admin_id).with_for_update().first()
        if pending and pending.created_at and _to_aware_utc(pending.created_at) > now - timedelta(seconds=30):
            return {"ok": False, "error": "Vui lòng chờ 30 giây trước khi yêu cầu mã mới."}, 429
        cfg = db.query(AdminTwoFactor).filter_by(admin_id=admin_id).first()
        enabled = bool(cfg and cfg.enabled)
        if action == "setup" and enabled:
            return {"ok": False, "error": "2FA đã bật. Hãy chọn đổi nơi nhận mã."}, 409
        if action != "setup" and not enabled:
            return {"ok": False, "error": "2FA chưa bật."}, 409
        if action != "setup":
            current_chat = str(decrypt(cfg.chat_id) or "").strip()
            if not _allowed_private_admin_chat(current_chat):
                return {"ok": False, "error": "Nơi nhận mã hiện tại không còn trong danh sách quản trị. Hãy kiểm tra cấu hình trước."}, 409
            current_code = f"{secrets.randbelow(1_000_000):06d}"
        if action != "disable":
            if not _allowed_private_admin_chat(target_chat):
                return {"ok": False, "error": "Chỉ nhận mã tại Telegram cá nhân có trong danh sách quản trị."}, 400
            if action == "reconfigure" and target_chat == current_chat:
                return {"ok": False, "error": "Nơi nhận mã mới phải khác nơi hiện tại."}, 400
            target_code = f"{secrets.randbelow(1_000_000):06d}"
            while current_code and target_code == current_code:
                target_code = f"{secrets.randbelow(1_000_000):06d}"
        else:
            target_chat = ""
        if pending is None:
            pending = AdminTwoFactorChange(admin_id=admin_id)
            db.add(pending)
        pending.challenge_hash = challenge_hash
        pending.session_hash = session_hash
        pending.action = action
        pending.target_chat_id = (encrypt(target_chat, with_prefix=True) if is_encryption_enabled() else target_chat) if target_chat else ""
        pending.config_revision = _2fa_config_revision(cfg)
        pending.current_code_hash = _hash_otp_code(f"{admin_id}:change:{challenge}:current", current_code) if current_code else ""
        pending.target_code_hash = _hash_otp_code(f"{admin_id}:change:{challenge}:target", target_code) if target_code else ""
        pending.delivered = False
        pending.consumed = False
        pending.created_at = _to_naive_utc(now)
        pending.expires_at = _to_naive_utc(now + timedelta(seconds=OTP_TTL_SECONDS))
        db.commit()
    except Exception:
        db.rollback()
        return {"ok": False, "error": "Chưa thể tạo yêu cầu bảo mật. Cấu hình cũ vẫn giữ nguyên."}, 503
    finally:
        db.close()

    delivered = True
    if current_code:
        delivered = _deliver_admin_otp(current_chat, f"🔐 Mã DTHub xác nhận thay đổi 2FA hiện tại: {current_code} (5 phút). Không chia sẻ.", telegram_sender)
    if delivered and target_code:
        delivered = _deliver_admin_otp(target_chat, f"🔐 Mã DTHub xác minh nơi nhận 2FA mới: {target_code} (5 phút). Không chia sẻ.", telegram_sender)
    db = models.SessionLocal()
    try:
        updated = db.query(AdminTwoFactorChange).filter_by(
            admin_id=admin_id, challenge_hash=challenge_hash, session_hash=session_hash, consumed=False,
        ).update({"delivered": delivered, "consumed": not delivered}, synchronize_session=False)
        db.commit()
        if updated != 1 or not delivered:
            return {"ok": False, "error": "Không gửi được đầy đủ mã xác nhận. Cấu hình 2FA cũ vẫn giữ nguyên."}, 503
    except Exception:
        db.rollback()
        return {"ok": False, "error": "Chưa thể xác nhận gửi mã. Cấu hình cũ vẫn giữ nguyên."}, 503
    finally:
        db.close()
    return {
        "ok": True, "delivered": True, "challenge_id": challenge, "expires_in": OTP_TTL_SECONDS,
        "requires_current": bool(current_code), "requires_target": bool(target_code),
        "msg": "Đã gửi mã xác nhận qua Telegram cá nhân. Mã có hiệu lực 5 phút.",
    }, 200


def confirm_admin_2fa_change(*, session_id: str, challenge_id: str, current_code: str = "",
                             target_code: str = "", admin_id: str = "admin") -> tuple[dict[str, Any], int]:
    """Consume the delivered challenge and change factor/config/revocation in one transaction."""
    if not re.fullmatch(r"[0-9a-f]{32}", session_id or "") or not re.fullmatch(r"[A-Za-z0-9_-]{43}", challenge_id or ""):
        return {"ok": False, "error": "Yêu cầu xác nhận không hợp lệ."}, 400
    ensure_growth_security_tables()
    lock_key = f"otp-change:{admin_id}"
    allowed, retry_after, msg = check_attempt_lockout(lock_key)
    if not allowed:
        return {"ok": False, "locked": True, "retry_after": retry_after, "error": msg}, 429
    now = _utc_now()
    db = models.SessionLocal()
    backups = []
    try:
        pending = db.query(AdminTwoFactorChange).filter_by(
            admin_id=admin_id, challenge_hash=_challenge_hash(challenge_id), session_hash=_challenge_hash(session_id),
            delivered=True, consumed=False,
        ).with_for_update().first()
        if pending is None or _to_aware_utc(pending.expires_at) < now:
            return {"ok": False, "error": "Yêu cầu đã hết hạn hoặc đã sử dụng. Hãy yêu cầu mã mới."}, 400
        if pending.action == "disable" and admin_2fa_required():
            return {"ok": False, "error": "Chính sách máy chủ bắt buộc 2FA."}, 403
        cfg = db.query(AdminTwoFactor).filter_by(admin_id=admin_id).with_for_update().first()
        if pending.config_revision != _2fa_config_revision(cfg):
            return {"ok": False, "error": "Cấu hình đã thay đổi. Hãy tải lại và yêu cầu mã mới."}, 409
        current_chat = str(decrypt(cfg.chat_id) or "").strip() if cfg and cfg.enabled else ""
        target_chat = str(decrypt(pending.target_chat_id) or "").strip() if pending.target_chat_id else ""
        if (pending.current_code_hash and not _allowed_private_admin_chat(current_chat)) or (pending.target_code_hash and not _allowed_private_admin_chat(target_chat)):
            return {"ok": False, "error": "Danh sách quản trị đã thay đổi. Cấu hình 2FA không thay đổi."}, 409
        def matches(expected, supplied, label):
            return not expected or bool(re.fullmatch(r"[0-9]{6}", supplied or "") and
                hmac.compare_digest(expected, _hash_otp_code(f"{admin_id}:change:{challenge_id}:{label}", supplied)))
        if not matches(pending.current_code_hash, current_code, "current") or not matches(pending.target_code_hash, target_code, "target"):
            db.rollback()
            failed = record_failed_attempt(lock_key)
            return {"ok": False, "locked": bool(failed.get("locked")), "error": failed.get("message") or "Mã xác nhận không đúng."}, 429 if failed.get("locked") else 400
        claimed = db.query(AdminTwoFactorChange).filter_by(
            admin_id=admin_id, challenge_hash=pending.challenge_hash, consumed=False, delivered=True,
        ).update({"consumed": True}, synchronize_session=False)
        if claimed != 1:
            db.rollback()
            return {"ok": False, "error": "Yêu cầu đã được sử dụng."}, 409
        if pending.action == "disable":
            cfg.enabled = False
            # Retain existing destination and hashed backup state; old backup
            # codes cannot be used while the factor is disabled.
            cfg.updated_at = _to_naive_utc(now)
        else:
            if cfg is None:
                cfg = AdminTwoFactor(admin_id=admin_id)
                db.add(cfg)
            cfg.enabled = True
            cfg.chat_id = pending.target_chat_id
            backups = [f"{secrets.token_hex(2).upper()}-{secrets.token_hex(2).upper()}" for _ in range(8)]
            cfg.backup_codes_hash = json.dumps([_hash_otp_code(admin_id, c) for c in backups])
            cfg.updated_at = _to_naive_utc(now)
        # Old pending login OTPs and previously issued authentication sessions
        # must not become usable after a security-policy change.
        db.query(AdminOtpCode).filter_by(admin_id=admin_id, consumed=False).update({"consumed": True}, synchronize_session=False)
        from routes.admin import _bump_admin_revocation_state_in_tx
        _bump_admin_revocation_state_in_tx(db, models.AppConfig, time.time())
        enabled = bool(cfg.enabled)
        db.commit()
    except Exception:
        db.rollback()
        return {"ok": False, "error": "Thay đổi bảo mật không thành công. Cấu hình cũ vẫn giữ nguyên."}, 503
    finally:
        db.close()
    try:
        clear_attempt_limit(lock_key)
    except Exception:
        # Committed factor state and one-time backup codes must still reach the owner.
        logging.getLogger(__name__).warning("Could not clear 2FA change attempt limit")
    out = {"ok": True, "enabled": enabled, "msg": "Đã cập nhật bảo mật 2FA."}
    if backups:
        out["backup_codes"] = backups
    return out, 200


def cancel_admin_2fa_change(*, session_id: str, challenge_id: str, admin_id: str = "admin") -> tuple[dict[str, Any], int]:
    if not re.fullmatch(r"[0-9a-f]{32}", session_id or "") or not re.fullmatch(r"[A-Za-z0-9_-]{43}", challenge_id or ""):
        return {"ok": False, "error": "Yêu cầu hủy không hợp lệ."}, 400
    ensure_growth_security_tables()
    db = models.SessionLocal()
    try:
        db.query(AdminTwoFactorChange).filter_by(
            admin_id=admin_id, challenge_hash=_challenge_hash(challenge_id), session_hash=_challenge_hash(session_id), consumed=False,
        ).update({"consumed": True}, synchronize_session=False)
        db.commit()
        return {"ok": True, "msg": "Đã hủy yêu cầu bảo mật."}, 200
    except Exception:
        db.rollback()
        return {"ok": False, "error": "Chưa thể hủy yêu cầu. Hãy thử lại."}, 503
    finally:
        db.close()


def issue_admin_otp(
    *,
    admin_id: str = "admin",
    purpose: str = "login",
    chat_id_override: str | None = None,
    telegram_sender: Callable[[str, str], bool] | None = None,
) -> tuple[dict[str, Any], int]:
    """Generate a single active login OTP (5m TTL, hashed in DB)."""
    if purpose != "login" or chat_id_override:
        return {"ok": False, "error": "Hãy dùng quy trình thay đổi 2FA được xác thực."}, 400
    ensure_growth_security_tables()
    allowed, retry_after, msg = check_attempt_lockout(f"otp:{admin_id}")
    if not allowed:
        return {"ok": False, "locked": True, "retry_after": retry_after, "error": msg}, 429

    db = models.SessionLocal()
    try:
        cfg = db.query(AdminTwoFactor).filter(AdminTwoFactor.admin_id == admin_id).with_for_update().first()
        target_chat_id = str(decrypt(cfg.chat_id) or "").strip() if cfg and cfg.enabled and cfg.chat_id else ""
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

        db.commit()

        delivered = _deliver_admin_otp(
            target_chat_id, f"🔐 Mã OTP quản trị DTHub: {plain_code} (hiệu lực 5 phút). Không chia sẻ.", telegram_sender,
        )

        if not delivered:
            db.query(AdminOtpCode).filter_by(id=otp_row.id, consumed=False).update({"consumed": True}, synchronize_session=False)
            db.commit()
        res: dict[str, Any] = {
            "ok": True,
            "delivered": delivered,
            "expires_in": OTP_TTL_SECONDS,
            "msg": "Đã gửi mã OTP 6 số qua Telegram (hiệu lực 5 phút)." if delivered else "Không gửi được OTP. Có thể dùng mã dự phòng.",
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
    """Verify login OTP, single-use backup code, or ADMIN_RECOVERY_SECRET."""
    if purpose != "login":
        return {"ok": False, "error": "Hãy dùng quy trình thay đổi 2FA được xác thực."}, 400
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
            .with_for_update()
            .first()
        )
        provided_hash = _hash_otp_code(admin_id, raw_code)
        if otp is not None:
            exp = _to_aware_utc(otp.expires_at)
            if exp and exp >= now and hmac.compare_digest(otp.code_hash.encode("utf-8"), provided_hash.encode("utf-8")):
                consumed = db.query(AdminOtpCode).filter_by(id=otp.id, consumed=False).update({"consumed": True}, synchronize_session=False)
                if consumed != 1:
                    db.rollback()
                    return {"ok": False, "error": "Mã đã được sử dụng."}, 401
                db.commit()
                clear_attempt_limit(lock_key)
                return {"ok": True, "method": "otp", "msg": "Xác thực 2FA thành công!"}, 200
            else:
                otp.attempts = int(otp.attempts or 0) + 1
                db.commit()

        # 2. Check single-use backup codes (login purpose only)
        if purpose == "login":
            cfg = db.query(AdminTwoFactor).filter(AdminTwoFactor.admin_id == admin_id, AdminTwoFactor.enabled.is_(True)).with_for_update().first()
            if cfg is not None:
                try:
                    hashes = json.loads(cfg.backup_codes_hash or "[]")
                except Exception:
                    hashes = []
                b_hash = _hash_otp_code(admin_id, raw_code.upper())
                if b_hash in hashes:
                    previous = cfg.backup_codes_hash
                    hashes.remove(b_hash)
                    claimed = db.query(AdminTwoFactor).filter_by(admin_id=admin_id, enabled=True, backup_codes_hash=previous).update(
                        {"backup_codes_hash": json.dumps(hashes), "updated_at": _to_naive_utc(now)}, synchronize_session=False)
                    if claimed != 1:
                        db.rollback()
                        return {"ok": False, "error": "Mã dự phòng đã được sử dụng."}, 401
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
    if admin_2fa_required():
        return False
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
