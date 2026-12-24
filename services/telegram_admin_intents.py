"""Server-side two-step confirmation for Telegram Admin mutations."""
from datetime import datetime, timedelta, timezone
import base64
import hashlib
import hmac
import json
import os
import re
import secrets

from cryptography.fernet import Fernet
import models

_MUTATING_CALLBACK_PREFIXES = (
    "adm:approve:", "adm:retry:", "adm:ban:", "adm:cancel:", "adm:reject:", "adm:tkd:",
    "d:rall:", "o:cartretry:", "o:ap:", "o:rt:", "o:dt:", "o:ss:", "o:rf:", "o:dn:", "o:rmc:",
    "s:tg:", "s:csp:", "s:prt:", "s:prpt:", "s:mxhpl:",
    "v:mk:", "v:tpa:", "v:rv:", "v:dlc:", "p:bld:",
    "sh:odone:", "sh:oref:", "sh:bcrest:", "sh:ptg:", "sh:uap:", "sh:urj:", "sh:ptn:", "sh:ban:",
)
_MUTATING_CALLBACK_EXACT = {
    "d:bank", "d:sync", "o:b_rt", "o:b_cl", "s:hlref", "s:mgtg", "s:mgrun",
    "s:mxhsync", "p:tg", "p:cl", "p:viptg", "y:gh", "sh:unlim",
}
_MUTATING_COMMANDS = {
    "/duyet", "/accept", "/day", "/push", "/sua", "/update", "/doima", "/doilink",
    "/hoanthanh", "/done", "/huy", "/cancel", "/xoa", "/delete", "/bank", "/quet",
    "/delvoucher", "/xoavoucher", "/popup_on", "/popup_bat", "/popupon", "/popupbat",
    "/popup_off", "/popup_tat", "/popupoff", "/popuptat",
    "/popup_clear", "/popup_xoa", "/popupclear", "/popupxoa",
}


def callback_requires_confirmation(data):
    data = str(data or "")
    # All adm actions other than the explicit read/open actions are state-changing.
    if data.startswith("adm:"):
        return not data.startswith(("adm:cart:", "adm:tkr:"))
    if data.startswith("s:prpi:"):
        return not data.endswith(":e")
    return data in _MUTATING_CALLBACK_EXACT or data.startswith(_MUTATING_CALLBACK_PREFIXES)


def message_requires_confirmation(message, action_parts):
    if action_parts:
        return str(action_parts[0]).upper() not in ("FIND", "SH_USR") and not str(action_parts[0]).upper().startswith("BC_")
    if isinstance(message.get("document"), dict) and message["document"].get("file_id"):
        return True
    parts = str(message.get("text") or "").strip().split()
    if not parts:
        return False
    cmd = parts[0].lower().split("@", 1)[0]
    if cmd in _MUTATING_COMMANDS:
        return True
    if cmd in ("/giftcode", "/gc"):
        return len(parts) >= 3
    if cmd in ("/popup", "/thongbao"):
        return len(parts) >= 2
    if cmd in ("/check", "/checkweb", "/sync"):
        return len(parts) == 1
    if cmd in ("/shopadmin", "/khoso", "/shop") and len(parts) > 1:
        return parts[1].lower() in ("rate", "wallet", "ban", "unban", "partner")
    return False


def _cipher():
    raw = str(os.getenv("SESSION_SECRET") or os.getenv("HMAC_SECRET_KEY") or os.getenv("SECRET_KEY") or "").encode()
    if len(raw) < 32:
        raise RuntimeError("Admin confirmation encryption secret not configured")
    key = hmac.new(raw, b"dth-telegram-admin-intent-v1", hashlib.sha256).digest()
    return Fernet(base64.urlsafe_b64encode(key))


def _digest(token):
    return hashlib.sha256(("tg-admin:" + token).encode("ascii")).hexdigest()


def _audit(db, actor, token_hash, action, state):
    from models_growth_security import AdminAuditLog
    db.add(AdminAuditLog(admin_id=str(actor), admin_name="Telegram Admin", action=state, entity="telegram_admin_intent",
                         entity_id=token_hash, after_json=json.dumps({"action": action, "state": state}), ip=""))


def create_intent(actor, action, payload):
    from models_growth_security import ensure_growth_security_tables
    ensure_growth_security_tables()
    token = secrets.token_urlsafe(24)
    key = _digest(token)
    encrypted = _cipher().encrypt(json.dumps(payload, ensure_ascii=False).encode()).decode()
    now = datetime.now(timezone.utc)
    db = models.SessionLocal()
    try:
        row = models.TelegramAdminIntent(token_hash=key, actor_id=str(actor), action_name=str(action)[:64],
                payload_cipher=encrypted, state="PENDING", created_at=now, expires_at=now + timedelta(minutes=5))
        db.add(row)
        _audit(db, actor, key, row.action_name, "requested")
        db.commit()
        return token
    finally:
        db.close()


def claim_intent(actor, token, cancel=False):
    if not re.fullmatch(r"[A-Za-z0-9_-]{32}", str(token or "")):
        return None
    key = _digest(token)
    now = datetime.now(timezone.utc)
    db = models.SessionLocal()
    try:
        row = db.get(models.TelegramAdminIntent, key)
        if row is None or row.actor_id != str(actor) or row.state != "PENDING":
            return None
        expiry = row.expires_at
        if expiry.tzinfo is None:
            expiry = expiry.replace(tzinfo=timezone.utc)
        if expiry <= now:
            return None
        action = row.action_name
        state = "CANCELLED" if cancel else "EXECUTING"
        payload = {} if cancel else json.loads(_cipher().decrypt(row.payload_cipher.encode()).decode())
        changed = db.query(models.TelegramAdminIntent).filter(
            models.TelegramAdminIntent.token_hash == key,
            models.TelegramAdminIntent.actor_id == str(actor),
            models.TelegramAdminIntent.state == "PENDING",
            models.TelegramAdminIntent.expires_at > now,
        ).update({"state": state, "consumed_at": now, "payload_cipher": ""}, synchronize_session=False)
        if changed != 1:
            db.rollback()
            return None
        _audit(db, actor, key, action, state.lower())
        db.commit()
        return payload
    finally:
        db.close()


def finish_intent(actor, token, succeeded):
    key = _digest(token)
    db = models.SessionLocal()
    try:
        row = db.get(models.TelegramAdminIntent, key)
        if row is None or row.actor_id != str(actor) or row.state != "EXECUTING":
            raise RuntimeError("Admin confirmation receipt missing")
        row.state = "DONE" if succeeded else "FAILED"
        _audit(db, actor, key, row.action_name, row.state.lower())
        db.commit()
    finally:
        db.close()
