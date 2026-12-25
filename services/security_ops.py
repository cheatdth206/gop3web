"""Security Operations services:
- #148 Tamper-evident Invoice Digital Signature (base36 + 4-char checksum, HMAC-SHA256 16-hex, secret versioning, /verify)
- #149 Pre-Processing Order Confirmation Gate (cho_xac_nhan, single-use hashed token 30m TTL, cron 15m remind / 60m auto-cancel)
- #152 Automated Gzip DB Backups (private dir, 7 daily + 4 weekly retention, integrity check + Telegram alert, 50k CSV/JSON export)
- #153 Append-Only Admin Audit Log (before/after JSON diff, secret redaction)
"""

from __future__ import annotations

import csv
import gzip
import hashlib
import hmac
import io
import json
import os
import re
import secrets
import shutil
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable

from flask import g, has_request_context, request

import models
from models_growth_security import (
    AdminAuditLog,
    BackupRecord,
    BackupPayload,
    InvoiceSignature,
    MarketingLead,
    OrderConfirmation,
    ServiceOrderReview,
    ensure_growth_security_tables,
)
from services.data_crypto import decrypt
from validation import sanitize_csv_cell

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
_DEFAULT_BACKUP_DIR = _PROJECT_ROOT / "private_assets" / "backups"
_DB_BACKUP_MARKER = "database"
# Vercel currently caps serverless responses at 4.5 MB. Leave headroom so
# a reported successful backup can actually be downloaded in one response.
_MAX_SERVERLESS_BACKUP_BYTES = 4 * 1024 * 1024

_SENSITIVE_AUDIT_KEYS = frozenset({
    "password",
    "passwd",
    "token",
    "secret",
    "api_key",
    "apikey",
    "admin_token",
    "backup_codes",
    "backup_codes_hash",
    "code_hash",
    "token_hash",
    "recovery_secret",
    "data_enc_key",
})


_VN_TZ = timezone(timedelta(hours=7))


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _naive(dt: datetime) -> datetime:
    return dt.astimezone(timezone.utc).replace(tzinfo=None) if dt.tzinfo else dt


def _aware(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


# ---------------------------------------------------------------------------
# #153 — Append-Only Admin Audit Log
# ---------------------------------------------------------------------------
def redact_audit_payload(obj: Any) -> Any:
    if isinstance(obj, dict):
        out: dict[str, Any] = {}
        for k, v in obj.items():
            kl = str(k or "").strip().lower()
            if kl in _SENSITIVE_AUDIT_KEYS or any(s in kl for s in ("password", "secret", "token", "api_key")):
                out[k] = "***"
            else:
                out[k] = redact_audit_payload(v)
        return out
    if isinstance(obj, list):
        return [redact_audit_payload(x) for x in obj]
    return obj


def _resolve_request_ip() -> str:
    if not has_request_context():
        return "system"
    xff = str(request.headers.get("X-Forwarded-For") or "").strip()
    if xff:
        return xff.split(",")[0].strip()[:64]
    return str(request.remote_addr or "127.0.0.1")[:64]


def log_admin_action(
    *,
    action: str,
    entity: str,
    entity_id: str = "",
    before: Any = None,
    after: Any = None,
    admin_id: str = "admin",
    admin_name: str = "Admin",
    ip: str | None = None,
) -> int | None:
    """Append an immutable audit log entry with redacted before/after snapshots."""
    ensure_growth_security_tables()
    db = models.SessionLocal()
    try:
        row = AdminAuditLog(
            admin_id=str(admin_id or "admin")[:64],
            admin_name=str(admin_name or "Admin")[:120],
            action=str(action or "update")[:32],
            entity=str(entity or "system")[:64],
            entity_id=str(entity_id or "")[:120],
            before_json=json.dumps(redact_audit_payload(before), ensure_ascii=False) if before is not None else None,
            after_json=json.dumps(redact_audit_payload(after), ensure_ascii=False) if after is not None else None,
            ip=(ip if ip is not None else _resolve_request_ip())[:64],
            created_at=_naive(_utc_now()),
        )
        db.add(row)
        db.commit()
        db.refresh(row)
        if has_request_context():
            g._admin_action_audited = True
        return row.id
    except Exception:
        db.rollback()
        return None
    finally:
        db.close()


_AUDIT_WRITE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})
_AUDIT_ADMIN_PREFIX = "/api/admin/"
# Admin writes that live outside /api/admin/. The hook still requires an admin session,
# so a customer editing their own order is not recorded as an admin action.
_AUDIT_EXTRA_PATHS = {
    "/api/telegram/set-webhook": ("set_webhook", "telegram_bot", "webhook"),
    "/api/order/update-target": ("update_target", "order", ""),
}
# Non-secret state flags whose VALUE helps an investigator. Every other body field is
# recorded by NAME only: free-text values may hold secrets or customer data, and a
# field called just "key" or "value" cannot be told apart from an API key.
_AUDIT_VALUE_KEYS = frozenset({
    "status", "enabled", "is_active", "active", "force", "action", "decision", "service", "service_key",
})
_AUDIT_ID_BODY_KEYS = ("order_id", "order_code", "code", "id", "service", "service_key")
_AUDIT_VERB_RE = re.compile(r"^[a-z][a-z_-]{1,30}$")


def _audit_scalar(value: Any) -> Any:
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if isinstance(value, str):
        return value[:80]
    return None


def _describe_admin_write(status_code: int) -> dict[str, Any]:
    path = request.path or ""
    extra = _AUDIT_EXTRA_PATHS.get(path)
    segs = [] if extra else [s for s in path[len(_AUDIT_ADMIN_PREFIX):].split("/") if s]
    view_args = {str(k): str(v) for k, v in (request.view_args or {}).items() if v not in (None, "")}
    body = request.get_json(silent=True)

    entity_id = ""
    for k, v in view_args.items():
        if k.lower().endswith(("id", "code")):
            entity_id = v
            break
    if not entity_id and view_args:
        entity_id = next(iter(view_args.values()))
    if not entity_id and isinstance(body, dict):
        for k in _AUDIT_ID_BODY_KEYS:
            v = body.get(k)
            if isinstance(v, (str, int)) and str(v).strip():
                entity_id = str(v).strip()
                break

    last = segs[-1].lower() if segs else ""
    id_values = {v.lower() for v in view_args.values()}
    if len(segs) >= 2 and _AUDIT_VERB_RE.match(last) and last not in id_values:
        action = last
    elif request.method == "DELETE":
        action = "delete"
    elif status_code == 201:
        action = "create"
    else:
        action = "update"

    after: dict[str, Any] = {"method": request.method, "path": path, "status": status_code}
    if isinstance(body, dict):
        after["fields"] = sorted(str(k)[:40] for k in body.keys())[:40]
        values = {
            str(k): _audit_scalar(v)
            for k, v in body.items()
            if str(k).lower() in _AUDIT_VALUE_KEYS and _audit_scalar(v) is not None
        }
        if values:
            after["values"] = values
        counts = {str(k)[:40]: len(v) for k, v in body.items() if isinstance(v, (list, tuple))}
        if counts:
            after["counts"] = dict(list(counts.items())[:20])
    elif isinstance(body, list):
        after["items"] = len(body)

    entity = segs[0] if segs else "admin"
    if extra:
        action, entity = extra[0], extra[1]
        entity_id = entity_id or extra[2]
    elif len(segs) >= 2 and segs[0] == "config":
        # /api/admin/config/<section>: the section is what changed, "update config" says nothing.
        entity_id = entity_id or segs[1]

    return {
        "action": action[:32],
        "entity": entity[:64],
        "entity_id": entity_id[:120],
        "after": after,
    }


def audit_admin_write_response(response):
    """after_request hook: one audit row for every successful write by a signed-in admin.

    Per-endpoint `log_admin_action(...)` calls were forgotten on most of the ~110 admin
    write routes, so coverage is enforced here instead of being left to each handler.
    Handlers that log richer before/after data themselves are not logged twice.
    Failed (>=400) and unauthenticated requests are skipped so scans cannot flood the log.
    """
    try:
        if (
            request.method not in _AUDIT_WRITE_METHODS
            or not (
                (request.path or "").startswith(_AUDIT_ADMIN_PREFIX)
                or request.path in _AUDIT_EXTRA_PATHS
            )
            or response.status_code >= 400
            or getattr(g, "_admin_action_audited", False)
        ):
            return response
        from routes.admin import is_admin_authenticated

        if not is_admin_authenticated():
            return response
        log_admin_action(**_describe_admin_write(response.status_code))
    except Exception:
        pass
    return response


def format_audit_time_vn(dt: datetime | None) -> str:
    """Audit rows are stored in UTC; admins read them in Vietnam time."""
    aware = _aware(dt)
    return aware.astimezone(_VN_TZ).strftime("%d/%m/%Y %H:%M:%S") if aware else ""


def query_audit_logs(db, *, admin_id="", action="", entity="", q="", date_from="", date_to="", page=1, per_page=25):
    """Filtered page of audit rows, newest first. Dates are Vietnam calendar days (YYYY-MM-DD)."""
    from sqlalchemy import or_

    query = db.query(AdminAuditLog)
    if admin_id:
        query = query.filter(AdminAuditLog.admin_id == admin_id)
    if action:
        query = query.filter(AdminAuditLog.action == action)
    if entity:
        query = query.filter(AdminAuditLog.entity == entity)
    if q:
        needle = q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        query = query.filter(or_(*[
            col.ilike(f"%{needle}%", escape="\\")
            for col in (AdminAuditLog.entity_id, AdminAuditLog.ip, AdminAuditLog.admin_name)
        ]))
    for raw, days in ((date_from, 0), (date_to, 1)):
        try:
            day = datetime.strptime(raw, "%Y-%m-%d").replace(tzinfo=_VN_TZ) + timedelta(days=days)
        except (TypeError, ValueError, OverflowError):
            continue
        bound = _naive(day.astimezone(timezone.utc))
        query = query.filter(AdminAuditLog.created_at < bound if days else AdminAuditLog.created_at >= bound)
    total = query.count()
    pages = max(1, (total + per_page - 1) // per_page)
    page = min(max(1, page), pages)
    rows = (
        query.order_by(AdminAuditLog.created_at.desc(), AdminAuditLog.id.desc())
        .offset((page - 1) * per_page).limit(per_page).all()
    )
    return rows, total, page, pages


def audit_row_to_dict(r) -> dict[str, Any]:
    before = json.loads(r.before_json) if r.before_json else None
    after = json.loads(r.after_json) if r.after_json else None
    return {
        "id": r.id,
        "admin_id": r.admin_id,
        "admin_name": r.admin_name,
        "action": r.action,
        "entity": r.entity,
        "entity_id": r.entity_id,
        "before": before,
        "after": after,
        "diff": compute_audit_diff(before, after),
        "ip": r.ip,
        "created_at": r.created_at.isoformat() if r.created_at else "",
        "created_at_vn": format_audit_time_vn(r.created_at),
    }


def compute_audit_diff(before_obj: Any, after_obj: Any) -> list[dict[str, Any]]:
    if not isinstance(before_obj, dict) and not isinstance(after_obj, dict):
        return []
    b = before_obj if isinstance(before_obj, dict) else {}
    a = after_obj if isinstance(after_obj, dict) else {}
    diffs = []
    for k in sorted(set(b.keys()) | set(a.keys())):
        if b.get(k) != a.get(k):
            diffs.append({"field": k, "before": b.get(k), "after": a.get(k)})
    return diffs


# ---------------------------------------------------------------------------
# #148 — Signed Tamper-Evident Invoices & Public Verification
# ---------------------------------------------------------------------------
_B36_DIGITS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"


def to_base36(num: int) -> str:
    n = abs(int(num))
    if n == 0:
        return "0"
    out = []
    while n:
        n, rem = divmod(n, 36)
        out.append(_B36_DIGITS[rem])
    return "".join(reversed(out))


def _invoice_secret_for_version(version: int) -> bytes:
    if version > 1:
        v_key = os.environ.get(f"INVOICE_SECRET_V{version}")
        if v_key:
            return str(v_key).encode("utf-8")
    v1_key = os.environ.get("INVOICE_SECRET_V1") if version == 1 else None
    cur = (
        v1_key
        or os.environ.get("INVOICE_SECRET")
        or os.environ.get("HMAC_SECRET_KEY")
        or os.environ.get("SECRET_KEY")
        or "dthub-invoice-dev-secret"
    )
    return str(cur).encode("utf-8")


def _current_invoice_secret_version() -> int:
    try:
        return max(1, int(os.environ.get("INVOICE_SECRET_VERSION") or "1"))
    except ValueError:
        return 1


def compute_public_invoice_code(order_id: str, secret_version: int = 1) -> str:
    """base36(numeric_id_or_hash) + 4-char HMAC checksum."""
    digits = "".join(ch for ch in str(order_id) if ch.isdigit())
    num_part = int(digits[-10:]) if digits else int(hashlib.sha256(str(order_id).encode("utf-8")).hexdigest()[:10], 16)
    b36 = to_base36(num_part)
    chk = hmac.new(
        _invoice_secret_for_version(secret_version),
        f"code:{order_id}:v{secret_version}".encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()[:4].upper()
    return f"{b36}-{chk}"


def compute_invoice_signature(
    *,
    order_id: str,
    amount: int,
    created_at_str: str,
    service_slug: str,
    secret_version: int = 1,
) -> str:
    """HMAC-SHA256(INVOICE_SECRET, id|amount|created_at|service_slug) -> 16-char hex."""
    payload = f"{order_id}|{int(amount or 0)}|{created_at_str}|{service_slug}"
    return hmac.new(
        _invoice_secret_for_version(secret_version),
        payload.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()[:16].upper()


def issue_invoice_signature(order_id: str) -> dict[str, Any] | None:
    """Create or fetch the immutable invoice signature for an order."""
    ensure_growth_security_tables()
    db = models.SessionLocal()
    try:
        order = db.query(models.Order).filter(models.Order.order_id == str(order_id)).first()
        if order is None:
            return None

        existing = db.query(InvoiceSignature).filter(InvoiceSignature.order_id == order.order_id).first()
        if existing is not None:
            return {
                "order_id": existing.order_id,
                "public_code": existing.public_code,
                "sig": existing.sig,
                "secret_version": existing.secret_version,
                "amount": existing.amount_snapshot,
                "service_slug": existing.service_slug_snapshot,
                "created_at": existing.created_at_snapshot,
            }

        ver = _current_invoice_secret_version()
        created_str = order.created_at.strftime("%Y-%m-%dT%H:%M:%S") if order.created_at else ""
        svc = str(order.service_type or "").strip().lower()
        amt = int(order.amount or 0)
        pub_code = compute_public_invoice_code(order.order_id, secret_version=ver)
        # Ensure uniqueness if numeric suffix collides
        if db.query(InvoiceSignature.id).filter(InvoiceSignature.public_code == pub_code).first() is not None:
            pub_code = f"{pub_code}{secrets.token_hex(1).upper()}"
        sig = compute_invoice_signature(
            order_id=order.order_id,
            amount=amt,
            created_at_str=created_str,
            service_slug=svc,
            secret_version=ver,
        )
        rec = InvoiceSignature(
            order_id=order.order_id,
            public_code=pub_code,
            sig=sig,
            secret_version=ver,
            amount_snapshot=amt,
            service_slug_snapshot=svc,
            created_at_snapshot=created_str,
            created_at=_naive(_utc_now()),
        )
        db.add(rec)
        db.commit()
        return {
            "order_id": rec.order_id,
            "public_code": rec.public_code,
            "sig": rec.sig,
            "secret_version": rec.secret_version,
            "amount": rec.amount_snapshot,
            "service_slug": rec.service_slug_snapshot,
            "created_at": rec.created_at_snapshot,
        }
    except Exception:
        db.rollback()
        return None
    finally:
        db.close()


def verify_invoice_by_code(public_code: str) -> dict[str, Any]:
    """Recompute HMAC from live Order DB row and compare against issued InvoiceSignature.

    Accepts only the checksummed code printed on the invoice. An order code is deliberately not
    accepted: it would let anyone who knows one read the order's service, amount and date.
    """
    ensure_growth_security_tables()
    raw = str(public_code or "").strip().upper()
    if not raw:
        return {"ok": False, "valid": False, "status": "missing", "message": "Vui lòng nhập mã hoá đơn."}

    db = models.SessionLocal()
    try:
        rec = (
            db.query(InvoiceSignature)
            .filter(InvoiceSignature.public_code == raw)
            .first()
        )
        if rec is None:
            return {"ok": False, "valid": False, "status": "not_found", "message": "Không tìm thấy hoá đơn tương ứng."}

        order = db.query(models.Order).filter(models.Order.order_id == rec.order_id).first()
        if order is None:
            return {
                "ok": True,
                "valid": False,
                "status": "tampered",
                "public_code": rec.public_code,
                "message": "Dữ liệu đã thay đổi (đơn hàng không còn tồn tại).",
            }

        created_str = order.created_at.strftime("%Y-%m-%dT%H:%M:%S") if order.created_at else ""
        live_sig = compute_invoice_signature(
            order_id=order.order_id,
            amount=int(order.amount or 0),
            created_at_str=created_str,
            service_slug=str(order.service_type or "").strip().lower(),
            secret_version=int(rec.secret_version or 1),
        )
        is_valid = hmac.compare_digest(live_sig.encode("utf-8"), rec.sig.encode("utf-8"))
        return {
            "ok": True,
            "valid": is_valid,
            "status": "valid" if is_valid else "tampered",
            "public_code": rec.public_code,
            "order_id": order.order_id,
            "service_slug": order.service_type,
            "amount": int(order.amount or 0),
            "created_at": created_str,
            "sig_short": rec.sig[:8] + "…",
            "message": "Hợp lệ — dữ liệu hoá đơn nguyên vẹn." if is_valid else "Dữ liệu đã thay đổi — chữ ký không khớp.",
        }
    finally:
        db.close()


# ---------------------------------------------------------------------------
# #149 — Order Confirmation Gate (30m TTL, 15m remind, 60m auto-cancel)
# ---------------------------------------------------------------------------
def _hash_confirm_token(raw_token: str) -> str:
    return hashlib.sha256(f"dth-confirm:{raw_token}".encode("utf-8")).hexdigest()


def create_order_confirmation_token(order_id: str, *, ttl_minutes: int = 30, now_utc: datetime | None = None) -> dict[str, Any]:
    """Create a single-use 30-min confirmation token and put order in cho_xac_nhan state."""
    ensure_growth_security_tables()
    now = now_utc or _utc_now()
    raw_token = secrets.token_urlsafe(24)
    tok_hash = _hash_confirm_token(raw_token)
    expires = now + timedelta(minutes=max(5, int(ttl_minutes)))

    db = models.SessionLocal()
    try:
        order = db.query(models.Order).filter(models.Order.order_id == str(order_id)).first()
        if order is not None and str(order.status or "").lower() in ("pending", "waiting", "cho_thanh_toan", ""):
            order.status = "cho_xac_nhan"

        existing = db.query(OrderConfirmation).filter(OrderConfirmation.order_id == str(order_id)).first()
        if existing is None:
            db.add(
                OrderConfirmation(
                    order_id=str(order_id),
                    token_hash=tok_hash,
                    expires_at=_naive(expires),
                    created_at=_naive(now),
                )
            )
        else:
            existing.token_hash = tok_hash
            existing.expires_at = _naive(expires)
            existing.confirmed_at = None
            existing.cancelled_at = None
        db.commit()
        return {
            "order_id": str(order_id),
            "token": raw_token,
            "confirm_path": f"/xac-nhan-don/{raw_token}",
            "expires_at": expires.isoformat(),
        }
    except Exception:
        db.rollback()
        return {"order_id": str(order_id), "token": "", "confirm_path": ""}
    finally:
        db.close()


def confirm_order_by_token(raw_token: str, *, now_utc: datetime | None = None) -> tuple[dict[str, Any], int]:
    """Single-use confirmation without login; moves order from cho_xac_nhan -> pending (chờ thanh toán)."""
    ensure_growth_security_tables()
    now = now_utc or _utc_now()
    tok = str(raw_token or "").strip()
    if not tok:
        return {"ok": False, "error": "Link xác nhận không hợp lệ."}, 400

    tok_hash = _hash_confirm_token(tok)
    db = models.SessionLocal()
    try:
        rec = db.query(OrderConfirmation).filter(OrderConfirmation.token_hash == tok_hash).first()
        if rec is None:
            return {"ok": False, "error": "Link xác nhận không tồn tại."}, 404
        if rec.confirmed_at is not None:
            return {"ok": True, "already_confirmed": True, "order_id": rec.order_id, "msg": "Đơn hàng đã được xác nhận trước đó."}, 200
        if rec.cancelled_at is not None:
            return {"ok": False, "error": "Đơn hàng đã bị huỷ do quá hạn xác nhận."}, 410
        exp = _aware(rec.expires_at)
        if exp and exp < now:
            return {"ok": False, "error": "Link xác nhận đã hết hạn (30 phút)."}, 410

        rec.confirmed_at = _naive(now)
        order = db.query(models.Order).filter(models.Order.order_id == rec.order_id).first()
        if order is not None:
            order.status = "pending"
        db.commit()
        return {
            "ok": True,
            "order_id": rec.order_id,
            "status": "pending",
            "msg": "Đã xác nhận đơn hàng thành công! Đơn đã chuyển sang chờ thanh toán.",
        }, 200
    except Exception:
        db.rollback()
        return {"ok": False, "error": "Không thể xác nhận đơn hàng."}, 500
    finally:
        db.close()


def process_order_confirmations_cron(
    *,
    now_utc: datetime | None = None,
    reminder_sender: Callable[[str], None] | None = None,
) -> dict[str, int]:
    """Cron every 10m: remind once after 15m; auto-cancel after 60m with reason 'không xác nhận'."""
    ensure_growth_security_tables()
    now = now_utc or _utc_now()
    reminded = 0
    cancelled = 0
    db = models.SessionLocal()
    try:
        rows = (
            db.query(OrderConfirmation)
            .filter(OrderConfirmation.confirmed_at.is_(None), OrderConfirmation.cancelled_at.is_(None))
            .all()
        )
        for rec in rows:
            created = _aware(rec.created_at) or now
            elapsed_min = (now - created).total_seconds() / 60.0
            if elapsed_min >= 60.0:
                rec.cancelled_at = _naive(now)
                rec.cancel_reason = "không xác nhận"
                order = db.query(models.Order).filter(models.Order.order_id == rec.order_id).first()
                if order is not None and str(order.status or "").lower() == "cho_xac_nhan":
                    order.status = "cancelled"
                cancelled += 1
            elif elapsed_min >= 15.0 and rec.reminded_at is None:
                rec.reminded_at = _naive(now)
                if reminder_sender is not None:
                    try:
                        reminder_sender(rec.order_id)
                    except Exception:
                        pass
                reminded += 1
        db.commit()
        return {"reminded": reminded, "cancelled": cancelled}
    except Exception:
        db.rollback()
        return {"reminded": 0, "cancelled": 0}
    finally:
        db.close()


# ---------------------------------------------------------------------------
# #152 — Automated Gzip DB Backup + Retention + Integrity Check + 1-Click Export
# ---------------------------------------------------------------------------
def get_backup_dir() -> Path:
    custom = str(os.environ.get("BACKUP_DIR") or "").strip()
    target = Path(custom) if custom else _DEFAULT_BACKUP_DIR
    if os.environ.get("VERCEL") == "1":
        # Used only for legacy callers; new serverless backups are DB-backed.
        target = Path("/tmp/dthub_backups")
    # Safety check: NEVER store inside static/ or public/
    resolved = target.resolve()
    parts_low = [p.lower() for p in resolved.parts]
    if "static" in parts_low or "public" in parts_low:
        resolved = _DEFAULT_BACKUP_DIR.resolve()
    resolved.mkdir(parents=True, exist_ok=True)
    return resolved


def _dump_database_bytes() -> bytes:
    """Dump SQLite SQL text or logical JSON snapshot of core tables for PostgreSQL."""
    eng = models.engine
    if eng.dialect.name == "sqlite":
        db_path = eng.url.database
        if db_path and db_path != ":memory:" and os.path.isfile(db_path):
            conn = sqlite3.connect(db_path)
            try:
                # Do not recursively embed previously compressed backups (or
                # their now-orphaned metadata) in the next SQL dump.
                sql_text = "\n".join(
                    stmt for stmt in conn.iterdump()
                    if not stmt.startswith(('INSERT INTO "backup_payloads"', 'INSERT INTO "backup_records"'))
                )
                return sql_text.encode("utf-8")
            finally:
                conn.close()
    # Logical JSON dump fallback (works for :memory: SQLite and PostgreSQL without pg_dump binary)
    db = models.SessionLocal()
    try:
        orders = db.query(models.Order).limit(50000).all()
        payload = {
            "dumped_at": _utc_now().isoformat(),
            "dialect": eng.dialect.name,
            "orders_count": len(orders),
            "orders": [
                {
                    "order_id": o.order_id,
                    "service_type": o.service_type,
                    "amount": int(o.amount or 0),
                    "status": o.status,
                    "created_at": o.created_at.isoformat() if o.created_at else "",
                }
                for o in orders
            ],
        }
        return json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")
    finally:
        db.close()


def verify_gzip_backup_file(path: Path) -> bool:
    try:
        if not path.is_file() or path.stat().st_size <= 0:
            return False
        with gzip.open(path, "rb") as gz:
            sample = gz.read(256)
            return len(sample) > 0
    except Exception:
        return False


def enforce_backup_retention(backup_dir: Path, keep_daily: int = 7, keep_weekly: int = 4) -> int:
    """Keep latest 7 daily + 4 weekly backups, remove older files."""
    files = sorted(backup_dir.glob("dthub-backup-*.gz"), key=lambda p: p.stat().st_mtime, reverse=True)
    daily = [f for f in files if "-weekly-" not in f.name]
    weekly = [f for f in files if "-weekly-" in f.name]
    to_delete = daily[keep_daily:] + weekly[keep_weekly:]
    removed = 0
    for f in to_delete:
        try:
            f.unlink()
            removed += 1
        except Exception:
            pass
    return removed


def _is_durable_backup_database() -> bool:
    # Vercel's SQLite fallback has per-instance storage just like /tmp files.
    # Refuse to report a durable backup when production DB is not configured.
    return models.engine.dialect.name != "sqlite"


def _retain_serverless_backup_payloads(db) -> None:
    """Keep seven daily/manual and four weekly snapshots per existing policy.

    Retain history metadata, but mark expired downloads unavailable. This is
    done transactionally with creation and never touches local legacy files.
    """
    for weekly, keep in ((False, 7), (True, 4)):
        query = db.query(BackupRecord).join(BackupPayload).filter(
            BackupRecord.storage_path == _DB_BACKUP_MARKER,
        )
        query = query.filter(BackupRecord.tier == "weekly" if weekly else BackupRecord.tier != "weekly")
        old = query.order_by(BackupRecord.created_at.desc(), BackupRecord.id.desc()).offset(keep).all()
        if old:
            ids = [rec.id for rec in old]
            db.query(BackupPayload).filter(BackupPayload.backup_id.in_(ids)).delete(synchronize_session=False)
            for rec in old:
                rec.status = "expired"
                rec.note = "Bản sao lưu đã hết thời hạn lưu trữ."


def read_backup_file(db, rec: BackupRecord) -> bytes | None:
    if rec.status not in ("ok", "verified"):
        return None
    if rec.storage_path == _DB_BACKUP_MARKER:
        payload = db.query(BackupPayload).filter_by(backup_id=rec.id).first()
        raw = bytes(payload.gzip_data) if payload is not None else None
    else:
        # Legacy filesystem backups: only read an exact filename directly
        # within the configured private backup directory, never arbitrary paths.
        try:
            path = Path(rec.storage_path).resolve()
            if path.parent != get_backup_dir() or path.name != rec.filename or not path.is_file():
                return None
            raw = path.read_bytes()
        except OSError:
            return None
    if raw is None or not raw or len(raw) != rec.size_bytes:
        return None
    if not rec.checksum_sha256 or not hmac.compare_digest(
        hashlib.sha256(raw).hexdigest(), rec.checksum_sha256
    ):
        return None
    return raw


def create_database_backup(
    *,
    tier: str = "daily",
    backup_dir: Path | None = None,
    telegram_alerter: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    ensure_growth_security_tables()
    serverless = os.environ.get("VERCEL") == "1"
    if serverless and not _is_durable_backup_database():
        return {"ok": False, "error": "Cần cấu hình cơ sở dữ liệu lưu trữ bền vững để sao lưu trên serverless."}
    ts = _utc_now().strftime("%Y%m%d-%H%M%S")
    clean_tier = tier if tier in ("daily", "weekly", "manual") else "daily"
    is_sqlite = models.engine.dialect.name == "sqlite"
    ext = "sql.gz" if is_sqlite else "json.gz"
    filename = f"dthub-backup-{clean_tier}-{ts}-{secrets.token_hex(4)}.{ext}"
    out_path = None
    created_file = False
    try:
        raw_bytes = _dump_database_bytes()
        compressed = gzip.compress(raw_bytes, compresslevel=6, mtime=0)
        ok_integrity = bool(raw_bytes) and gzip.decompress(compressed) == raw_bytes
        if not ok_integrity:
            raise ValueError("Invalid gzip stream")
        if serverless and len(compressed) > _MAX_SERVERLESS_BACKUP_BYTES:
            return {
                "ok": False,
                "error": "Bản sao lưu vượt giới hạn tải xuống 4 MB của môi trường serverless. "
                         "Hãy dùng chức năng xuất dữ liệu hoặc giải pháp lưu trữ chuyên dụng.",
            }
        if not serverless:
            bdir = (backup_dir or get_backup_dir()).resolve()
            if any(part.lower() in ("static", "public") for part in bdir.parts):
                raise ValueError("Public backup directory")
            bdir.mkdir(parents=True, exist_ok=True)
            out_path = bdir / filename
            # Ensure an interrupted write cannot leave a readable partial file.
            fd = os.open(out_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            created_file = True
            with os.fdopen(fd, "wb") as f:
                f.write(compressed)
    except Exception:
        if created_file:
            try:
                out_path.unlink(missing_ok=True)
            except OSError:
                pass
        if telegram_alerter is not None:
            try:
                telegram_alerter(f"🚨 Không thể tạo/kiểm tra file backup {filename}.")
            except Exception:
                pass
        return {"ok": False, "error": "Không thể tạo hoặc kiểm tra bản sao lưu."}

    db = models.SessionLocal()
    try:
        rec = BackupRecord(
            filename=filename,
            storage_path=_DB_BACKUP_MARKER if serverless else str(out_path),
            tier=clean_tier,
            size_bytes=len(compressed),
            status="verified",
            checksum_sha256=hashlib.sha256(compressed).hexdigest(),
            note=("Kiểm tra giải nén thành công" if is_sqlite else
                  "Snapshot đơn hàng (JSON), không phải bản sao lưu toàn bộ CSDL; tải xuống để lưu ngoài CSDL."),
            created_at=_naive(_utc_now()),
        )
        db.add(rec)
        db.flush()
        if serverless:
            db.add(BackupPayload(backup_id=rec.id, gzip_data=compressed))
            db.flush()
            _retain_serverless_backup_payloads(db)
        db.commit()
        db.refresh(rec)
        result = {
            "ok": True,
            "id": rec.id,
            "filename": rec.filename,
            "size_bytes": rec.size_bytes,
            "status": rec.status,
            "checksum_sha256": rec.checksum_sha256,
            "created_at": rec.created_at.isoformat() if rec.created_at else "",
            "note": rec.note,
        }
    except Exception:
        db.rollback()
        if created_file:
            try:
                out_path.unlink(missing_ok=True)
            except OSError:
                pass
        return {"ok": False, "error": "Không thể ghi nhận backup."}
    finally:
        db.close()
    if not serverless:
        enforce_backup_retention(out_path.parent)
    return result


def export_admin_entity_data(entity: str, *, fmt: str = "csv", limit: int = 50000) -> tuple[bytes, str, str, int]:
    """Export orders/users/leads/reviews as UTF-8 BOM CSV or JSON (max 50,000 rows)."""
    ensure_growth_security_tables()
    cap = max(1, min(50000, int(limit)))
    ent = str(entity or "").strip().lower()
    db = models.SessionLocal()
    try:
        rows_data: list[dict[str, Any]] = []
        if ent == "orders":
            for o in db.query(models.Order).order_by(models.Order.created_at.desc()).limit(cap).all():
                rows_data.append({
                    "order_id": o.order_id,
                    "service_type": o.service_type,
                    "package_name": o.package_name,
                    "amount": int(o.amount or 0),
                    "status": o.status,
                    "phone": decrypt(o.zalo) if o.zalo else "",
                    "username": o.username or "",
                    "created_at": o.created_at.isoformat() if o.created_at else "",
                })
        elif ent == "users":
            for u in db.query(models.AuthUser).order_by(models.AuthUser.created_at.desc()).limit(cap).all():
                rows_data.append({
                    "id": u.id,
                    "provider": u.provider,
                    "display_name": u.display_name,
                    "phone": decrypt(u.phone) if u.phone else "",
                    "email": decrypt(u.email) if u.email else "",
                    "created_at": u.created_at.isoformat() if u.created_at else "",
                })
        elif ent == "leads":
            for l in db.query(MarketingLead).order_by(MarketingLead.created_at.desc()).limit(cap).all():
                rows_data.append({
                    "id": l.id,
                    "contact_type": l.contact_type,
                    "contact": decrypt(l.contact) if l.contact else "",
                    "name": l.name,
                    "source_page": l.source_page,
                    "status": l.status,
                    "note": l.note,
                    "created_at": l.created_at.isoformat() if l.created_at else "",
                })
        elif ent == "reviews":
            for r in db.query(ServiceOrderReview).order_by(ServiceOrderReview.created_at.desc()).limit(cap).all():
                rows_data.append({
                    "id": r.id,
                    "order_id": r.order_id,
                    "user_id": r.user_id,
                    "service_slug": r.service_slug,
                    "rating": r.rating,
                    "content": r.content,
                    "status": r.status,
                    "coupon_code": r.coupon_code,
                    "created_at": r.created_at.isoformat() if r.created_at else "",
                })
        else:
            raise ValueError("Loại dữ liệu xuất không được hỗ trợ.")
    finally:
        db.close()

    if fmt == "json":
        raw = json.dumps({"entity": ent, "count": len(rows_data), "rows": rows_data}, ensure_ascii=False, indent=2).encode("utf-8")
        return raw, "application/json; charset=utf-8", f"dthub-{ent}.json", len(rows_data)

    buf = io.StringIO()
    if rows_data:
        headers = list(rows_data[0].keys())
        w = csv.writer(buf)
        w.writerow(headers)
        for item in rows_data:
            w.writerow([sanitize_csv_cell(item.get(h)) for h in headers])
    else:
        csv.writer(buf).writerow(["empty"])
    return ("\ufeff" + buf.getvalue()).encode("utf-8"), "text/csv; charset=utf-8", f"dthub-{ent}.csv", len(rows_data)
