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

INTENT_SECONDS = 300

_MUTATING_CALLBACK_PREFIXES = (
    "adm:approve:", "adm:retry:", "adm:ban:", "adm:cancel:", "adm:reject:", "adm:tkd:",
    "d:rall:", "o:cartretry:", "o:ap:", "o:rt:", "o:dt:", "o:ss:", "o:rf:", "o:dn:", "o:rmc:",
    "s:tg:", "s:csp:", "s:prt:", "s:prpt:", "s:mxhpl:",
    "v:mk:", "v:tpa:", "v:rv:", "v:dlc:", "p:bld:",
    "sh:odone:", "sh:oref:", "sh:bcrest:", "sh:ptg:", "sh:uap:", "sh:urj:", "sh:ptn:", "sh:ban:",
    "lm:syn:", "lm:gv:",
)
_MUTATING_CALLBACK_EXACT = {
    "d:bank", "d:sync", "o:b_rt", "o:b_cl", "s:hlref", "s:mgtg", "s:mgrun",
    "s:mxhsync", "p:tg", "p:cl", "p:viptg", "y:gh", "sh:unlim",
    "lm:retry",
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
        return not data.startswith(("adm:cart:", "adm:tkr:", "adm:tkv:", "adm:tkt:"))
    if data.startswith("s:prpi:"):
        return not data.endswith(":e")
    return data in _MUTATING_CALLBACK_EXACT or data.startswith(_MUTATING_CALLBACK_PREFIXES)


def describe_callback(data):
    data = str(data)
    entries = (
        ("adm:approve:", "Duyệt thanh toán đơn"), ("adm:retry:", "Đẩy lại đơn"),
        ("adm:cancel:", "Hủy đơn"), ("adm:reject:", "Từ chối đơn"),
        ("o:ap:", "Duyệt thanh toán đơn"), ("o:rt:", "Gửi lại đơn"),
        ("o:rf:", "Hoàn voucher đơn"), ("o:dn:", "Đánh dấu hoàn tất đơn"),
        ("o:rmc:", "Xóa vĩnh viễn đơn"), ("o:cartretry:", "Đẩy lại giỏ hàng"),
        ("o:ss:", "Đổi trạng thái đơn"), ("o:dt:", "Bàn giao theo mẫu cho đơn"),
        ("v:mk:", "Tạo voucher giá trị (đ)"), ("v:tpa:", "Cộng thêm giá trị voucher"),
        ("v:rv:", "Thu hồi voucher"), ("v:dlc:", "Xóa vĩnh viễn voucher"),
        ("sh:uap:", "Duyệt nạp USDT"), ("sh:urj:", "Từ chối nạp USDT"),
        ("sh:oref:", "Hoàn tiền đơn kho số về ví"), ("sh:odone:", "Đánh dấu đã giao hàng"),
        ("s:tg:", "Bật/tắt dịch vụ"), ("s:csp:", "Đổi tỷ lệ giá Chung Sức"),
        ("s:prpt:", "Bật/tắt gói Premium"), ("s:prt:", "Bật/tắt dịch vụ Premium"),
    )
    for prefix, label in entries:
        if data.startswith(prefix):
            return f"{label}: {data[len(prefix):]}"
    return {
        "d:bank": "Quét và đối soát giao dịch ngân hàng",
        "d:sync": "Đồng bộ trạng thái đơn với đối tác",
        "o:b_rt": "Đẩy lại hàng loạt đơn lỗi",
        "o:b_cl": "Dọn dẹp đơn quá hạn",
        "s:mxhsync": "Đồng bộ bảng giá MXH",
        "s:mgrun": "Chạy bảo vệ biên lợi nhuận",
        "p:tg": "Bật/tắt popup trên web",
        "p:cl": "Xóa nội dung popup",
        "p:viptg": "Bật/tắt ưu đãi VIP",
    }.get(data, f"Thao tác quản trị: {data}")


def message_requires_confirmation(message, action_parts):
    if action_parts:
        return str(action_parts[0]).upper() not in ("FIND", "SH_USR", "LMFIND") and not str(action_parts[0]).upper().startswith("BC_")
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
    from services.telegram_payload_crypto import telegram_cipher
    return telegram_cipher(b"dth-telegram-admin-intent-v1")


def _digest(token):
    return hashlib.sha256(("tg-admin:" + token).encode("ascii")).hexdigest()


def _audit(db, actor, token_hash, action, state, summary=""):
    from models_growth_security import AdminAuditLog
    detail = {"action": action, "state": state}
    if summary:
        detail["summary"] = str(summary)[:220]
    db.add(AdminAuditLog(admin_id=str(actor), admin_name="Telegram Admin", action=state, entity="telegram_admin_intent",
                         entity_id=token_hash, after_json=json.dumps(detail, ensure_ascii=False), ip=""))


def create_intent(actor, action, payload, *, summary=""):
    from models_growth_security import ensure_growth_security_tables
    ensure_growth_security_tables()
    token = secrets.token_urlsafe(24)
    key = _digest(token)
    encrypted = _cipher().encrypt(json.dumps(payload, ensure_ascii=False).encode()).decode()
    now = datetime.now(timezone.utc)
    db = models.SessionLocal()
    try:
        action_name = str(action)[:64]
        # One pending confirmation per actor/action. Serialize issuance across Vercel workers on PostgreSQL.
        if db.get_bind().dialect.name == "postgresql":
            from sqlalchemy import text
            lock_id = int.from_bytes(hashlib.sha256(("tg-intent:" + str(actor)).encode()).digest()[:8], "big", signed=True)
            db.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": lock_id})
        db.query(models.TelegramAdminIntent).filter(
            models.TelegramAdminIntent.actor_id == str(actor),
            models.TelegramAdminIntent.state == "PENDING",
            models.TelegramAdminIntent.expires_at <= now,
        ).update({"state": "EXPIRED", "payload_cipher": ""}, synchronize_session=False)
        db.query(models.TelegramAdminIntent).filter(
            models.TelegramAdminIntent.actor_id == str(actor),
            models.TelegramAdminIntent.action_name == action_name,
            models.TelegramAdminIntent.state == "PENDING",
        ).update({"state": "CANCELLED", "payload_cipher": ""}, synchronize_session=False)
        row = models.TelegramAdminIntent(token_hash=key, actor_id=str(actor), action_name=action_name,
                payload_cipher=encrypted, state="PENDING", created_at=now, expires_at=now + timedelta(seconds=INTENT_SECONDS))
        db.add(row)
        _audit(db, actor, key, row.action_name, "requested", summary=summary)
        db.commit()
        return token
    finally:
        db.close()


def action_of(actor, token):
    """What a used or expired button was for, so its card can show the current state."""
    if not re.fullmatch(r"[A-Za-z0-9_-]{32}", str(token or "")):
        return ""
    db = models.SessionLocal()
    try:
        row = db.get(models.TelegramAdminIntent, _digest(token))
        return row.action_name if row is not None and row.actor_id == str(actor) else ""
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
        payload = json.loads(_cipher().decrypt(row.payload_cipher.encode()).decode())
        if cancel:
            payload = {"back": payload["back"]} if payload.get("back") else {}  # Never the pending text.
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
