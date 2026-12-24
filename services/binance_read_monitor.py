"""Read-only Binance balance and Pay activity monitor. No fund/ledger writes."""
from __future__ import annotations

import hashlib
import hmac
import html
import json
import os
import re
import time
from decimal import Decimal, InvalidOperation
from urllib.parse import urlencode

import requests
from sqlalchemy.exc import IntegrityError

from config.crypto_config import ENCRYPTION_ENV_KEY, ENCRYPTION_OLD_ENV_KEY, ENCRYPTION_PREFIX
from services import data_crypto

CONFIG_KEY = "binance_read_config_v1"
STATE_KEY = "binance_read_state_v1"
MIN_INTERVAL = 120
BASE_URL = "https://api.binance.com"
# Explicit read-only endpoint and verb allowlist: no trade, withdraw, transfer.
PERMISSIONS = "/sapi/v1/account/apiRestrictions"
FUNDING = "/sapi/v1/asset/get-funding-asset"
HISTORY = "/sapi/v1/pay/transactions"
_ALLOWED = {PERMISSIONS: "GET", FUNDING: "POST", HISTORY: "GET"}


class MonitorError(Exception):
    pass


def _crypto_env():
    return {ENCRYPTION_ENV_KEY: os.getenv("DTH_BINANCE_READ_ENC_KEY", ""),
            ENCRYPTION_OLD_ENV_KEY: os.getenv("DTH_BINANCE_READ_ENC_KEY_OLD", "")}


def storage_ready():
    return data_crypto.is_encryption_enabled(environ=_crypto_env())


def _session():
    import models
    factory = getattr(models.SessionLocal, "session_factory", models.SessionLocal)
    return factory()


def _encode(value):
    if not storage_ready():
        raise MonitorError("Chưa có khóa mã hóa Binance trên máy chủ.")
    result = data_crypto.encrypt(json.dumps(value, ensure_ascii=False), with_prefix=True, environ=_crypto_env())
    if not result.startswith(ENCRYPTION_PREFIX):
        raise MonitorError("Không thể lưu dữ liệu mã hóa.")
    return result


def _decode(raw):
    if not raw:
        return None
    try:
        if not storage_ready() or not raw.startswith(ENCRYPTION_PREFIX):
            raise ValueError()
        obj = json.loads(data_crypto.decrypt(raw, environ=_crypto_env()))
        if not isinstance(obj, dict):
            raise ValueError()
        return obj
    except Exception:
        raise MonitorError("Không đọc được cấu hình Binance mã hóa.") from None


def _read(key):
    import models
    db = _session()
    try:
        row = db.get(models.AppConfig, key)
        raw = row.value if row else ""
        return raw, _decode(raw)
    finally:
        db.close()


def _credentials(key, secret):
    if not all(isinstance(s, str) and re.fullmatch(r"[A-Za-z0-9_-]{16,256}", s) for s in (key, secret)):
        raise MonitorError("API Key hoặc Secret Key không hợp lệ.")
    return key, secret


def _request(path, key, secret, params=None):
    if path not in _ALLOWED:
        raise MonitorError("Endpoint không nằm trong danh sách chỉ đọc.")
    args = {**(params or {}), "timestamp": int(time.time()*1000), "recvWindow": 5000}
    query = urlencode(args)
    signature = hmac.new(secret.encode(), query.encode(), hashlib.sha256).hexdigest()
    try:
        # Do not follow redirects or propagate URL/response text (may contain key/signature).
        resp = requests.request(_ALLOWED[path], BASE_URL + path + "?" + query + "&signature=" + signature,
                                headers={"X-MBX-APIKEY": key}, timeout=(1.2, 2.2), allow_redirects=False)
        if resp.status_code not in range(200, 300):
            code = None
            try:
                raw = resp.json()
                code = raw.get("code") if isinstance(raw, dict) else None
            except Exception:
                pass
            if code in (-2014, -2015):
                raise MonitorError("Binance từ chối key, quyền API hoặc IP máy chủ.")
            if code == -1021:
                raise MonitorError("Binance từ chối thời gian ký yêu cầu.")
            if resp.status_code == 451:
                raise MonitorError("Binance không cung cấp API cho vị trí máy chủ hiện tại.")
            if resp.status_code in (418, 429):
                raise MonitorError("Binance đang giới hạn tần suất yêu cầu.")
            raise MonitorError(f"Binance trả HTTP {int(resp.status_code)}.")
        obj = resp.json()
        if isinstance(obj, dict) and isinstance(obj.get("code"), int) and obj["code"] < 0:
            raise MonitorError("Binance từ chối yêu cầu chỉ đọc.")
        return obj
    except MonitorError:
        raise
    except Exception:
        raise MonitorError("Kết nối Binance lỗi hoặc quá thời gian chờ.") from None


def validate_permissions(key, secret, request_fn=None):
    result = (request_fn or _request)(PERMISSIONS, key, secret)
    if not isinstance(result, dict) or result.get("enableReading") is not True:
        raise MonitorError("Khóa này chưa có quyền Enable Reading.")
    dangerous = [k for k, value in result.items() if value is True and
                 ((k.startswith("enable") and k not in ("enableReading", "enableFixReadOnly"))
                  or k.startswith("permits"))]
    if dangerous:
        raise MonitorError("Từ chối khóa có quyền giao dịch, chuyển hoặc rút tiền. Chỉ bật Enable Reading.")
    return {"ip_restricted": result.get("ipRestrict") is True}


def save_config(key, secret, notify, remove=False, request_fn=None):
    import models
    if remove:
        db = _session()
        try:
            for name in (CONFIG_KEY, STATE_KEY):
                row = db.get(models.AppConfig, name)
                if row:
                    db.delete(row)
            db.commit()
        finally:
            db.close()
        return status()
    _, old = _read(CONFIG_KEY)
    if bool(key) != bool(secret):
        raise MonitorError("Nhập cả API Key và Secret Key hoặc để trống cả hai.")
    if not key and not secret:
        if not old:
            raise MonitorError("Nhập API Key và Secret Key mới.")
        key, secret = old["key"], old["secret"]
    key, secret = _credentials(key, secret)
    permissions = validate_permissions(key, secret, request_fn)
    raw = _encode({"key": key, "secret": secret, "notify": bool(notify)})
    db = _session()
    try:
        row = db.get(models.AppConfig, CONFIG_KEY)
        if row is None:
            db.add(models.AppConfig(key=CONFIG_KEY, value=raw))
        else:
            row.value = raw
        if not old or old.get("key") != key or old.get("secret") != secret:
            state = db.get(models.AppConfig, STATE_KEY)
            if state:
                db.delete(state)
        db.commit()
    finally:
        db.close()
    return {**status(), "permissions": permissions}


def status():
    try:
        _, cfg = _read(CONFIG_KEY)
        _, snap = _read(STATE_KEY)
        # Never return key, secret, raw history or payer identity.
        safe = {k: snap.get(k) for k in ("last_success", "last_attempt", "balance", "locked",
                "recent", "error", "notification", "truncated", "memo_stats") if k in snap} if snap and cfg else {}
        return {"configured": bool(cfg), "notify": bool(cfg and cfg.get("notify")),
                "storage_ready": storage_ready(), "snapshot": safe}
    except MonitorError:
        return {"configured": False, "notify": False, "storage_ready": storage_ready(),
                "storage_error": True, "snapshot": {}}


def _decimal(value):
    try:
        raw = str(value)
        if len(raw) > 50 or not re.fullmatch(r"[0-9]+(?:\.[0-9]{1,12})?", raw):
            return None
        d = Decimal(raw)
        if not d.is_finite() or d < 0 or d > Decimal("1000000000000000"):
            return None
        return format(d, "f")
    except (InvalidOperation, ValueError, TypeError):
        return None


def incoming_usdt(history, pay_id, start_ms, end_ms):
    """Only confirmed history records with matching receiver, positive USDT,
    recognized payment type and sane time. No inference from memo or balance."""
    if not isinstance(history, dict) or history.get("success") is not True or not isinstance(history.get("data"), list):
        raise MonitorError("Binance chưa trả lịch sử giao dịch hợp lệ.")
    result = {}
    for row in history["data"]:
        if not isinstance(row, dict):
            continue
        receiver = row.get("receiverInfo")
        payer = row.get("payerInfo")
        if not isinstance(receiver, dict) or str(receiver.get("binanceId") or "") != pay_id:
            continue
        if isinstance(payer, dict) and str(payer.get("binanceId") or "") == pay_id:
            continue
        if row.get("orderType") not in ("C2C", "PAY") or row.get("currency") != "USDT":
            continue
        tx_id = str(row.get("transactionId") or "")
        amount = _decimal(row.get("amount"))
        timestamp = row.get("transactionTime")
        if not re.fullmatch(r"[A-Za-z0-9_-]{4,128}", tx_id) or amount is None or Decimal(amount) <= 0:
            continue
        if not isinstance(timestamp, int) or not (start_ms <= timestamp <= end_ms):
            continue
        result[tx_id] = {"id": tx_id, "amount": amount, "time_ms": timestamp}
    return sorted(result.values(), key=lambda t: (t["time_ms"], t["id"]), reverse=True)


# These are candidate field names, not a guarantee of Binance's personal API.
# Count only validated incoming USDT records, never store or log note contents.
_MEMO_FIELDS = ("note", "memo", "remark", "remarks")

def memo_diagnostics(history, records, pay_id, start_ms, end_ms):
    by_id = {r["id"]: r for r in records}
    ids = set(by_id)
    present, nonempty = set(), set()
    field_counts = {field: set() for field in _MEMO_FIELDS}
    for row in history.get("data", []):
        if not isinstance(row, dict) or str(row.get("transactionId") or "") not in ids:
            continue
        tx_id = str(row.get("transactionId"))
        # A malformed duplicate or outgoing record must not affect evidence.
        filtered = incoming_usdt({"success": True, "data": [row]}, pay_id, start_ms, end_ms)
        if filtered != [by_id[tx_id]]:
            continue
        for field in _MEMO_FIELDS:
            if field not in row:
                continue
            present.add(tx_id)
            value = row[field]
            if isinstance(value, str) and value.strip():
                nonempty.add(tx_id)
                field_counts[field].add(tx_id)
    return {"incoming": len(ids), "field_present": len(present),
            "nonempty": len(nonempty),
            "fields": {name: len(matches) for name, matches in field_counts.items()}}


def enrich_manual_matches(records):
    """Read only existing deposit-claim records; never mark them approved."""
    import models
    if not records:
        return records
    ids = ["BINANCE:" + r["id"].upper() for r in records]
    db = _session()
    try:
        rows = db.query(models.TelegramWalletTx).filter(
            models.TelegramWalletTx.gateway_tx_id.in_(ids),
            models.TelegramWalletTx.tx_type == "deposit_usdt").all()
        by_id = {row.gateway_tx_id: row for row in rows}
        result = []
        for r in records:
            row = by_id.get("BINANCE:" + r["id"].upper())
            if row is None:
                result.append({**r, "match":"no_matching_claim"})
                continue
            recorded = _decimal(row.amount_usdt)
            equal = recorded is not None and Decimal(recorded) == Decimal(r["amount"])
            state = "amount_mismatch" if not equal else ("pending_exact" if row.status == "pending" else "already_processed")
            result.append({**r,"match":state,"claim_code":str(row.tx_code)[:64]})
        return result
    finally:
        db.close()


def _cas_state(old_raw, new_state):
    import models
    encrypted = _encode(new_state)
    db = _session()
    try:
        if old_raw:
            count = db.query(models.AppConfig).filter(models.AppConfig.key == STATE_KEY,
                    models.AppConfig.value == old_raw).update({"value": encrypted}, synchronize_session=False)
            if count != 1:
                db.rollback()
                return ""
        else:
            db.add(models.AppConfig(key=STATE_KEY, value=encrypted))
        db.commit()
        return encrypted
    except IntegrityError:
        db.rollback()
        return ""
    finally:
        db.close()


def scan(automatic=False, request_fn=None, notify_fn=None, now=None):
    """Snapshot and notification only; never touch credit or order tables.
    CAS claims suppress concurrent jobs and periodic duplicates."""
    from services.tg_shop_wallet_service import get_binance_pay_id
    _, cfg = _read(CONFIG_KEY)
    if not cfg or (automatic and not cfg.get("notify")):
        return {"ok": True, "skipped": True, "reason": "disabled"}
    key, secret = _credentials(cfg["key"], cfg["secret"])
    pay_id = str(get_binance_pay_id() or "").strip()
    stamp = int(now if now is not None else time.time())
    fingerprint = hashlib.sha256((key + "\0" + secret + "\0" + pay_id).encode()).hexdigest()
    old_raw, old = _read(STATE_KEY)
    old = old or {}
    if old.get("fingerprint") != fingerprint:
        old = {"fingerprint": fingerprint}
    if stamp-int(old.get("last_attempt") or 0) < MIN_INTERVAL:
        return {"ok": True, "skipped": True, "reason": "cooldown"}
    claim = {**old, "last_attempt": stamp}
    claim_raw = _cas_state(old_raw, claim)
    if not claim_raw:
        return {"ok": True, "skipped": True, "reason": "busy"}
    api = request_fn or _request
    try:
        validate_permissions(key, secret, api)
        funding = api(FUNDING, key, secret, {"asset":"USDT", "needBtcValuation":"false"})
        if not isinstance(funding, list):
            raise MonitorError("Không đọc được số dư ví Funding.")
        matches = [r for r in funding if isinstance(r, dict) and r.get("asset") == "USDT"]
        if len(matches) > 1:
            raise MonitorError("Dữ liệu số dư USDT không rõ ràng.")
        balance = _decimal(matches[0].get("free")) if matches else "0"
        locked = _decimal(matches[0].get("locked", "0")) if matches else "0"
        if balance is None or locked is None:
            raise MonitorError("Số dư USDT trả về không hợp lệ.")
        if not pay_id:
            raise MonitorError("Cài Binance Pay ID trước để lọc đúng giao dịch đến.")
        end_ms = stamp*1000
        start_ms = end_ms-48*3600*1000
        history = api(HISTORY, key, secret, {"startTime":start_ms,"endTime":end_ms,"limit":100})
        incoming = incoming_usdt(history, pay_id, start_ms, end_ms)
        memo_stats = memo_diagnostics(history, incoming, pay_id, start_ms, end_ms)
        recent = enrich_manual_matches(incoming)
        truncated = len(history["data"]) >= 100
        seen = set(old.get("seen") or [])
        new = [r for r in recent if r["id"] not in seen and old.get("last_success")]
        # First scan establishes baseline, so no stale transaction alerts.
        new_ids = list(dict.fromkeys([r["id"] for r in recent] + list(old.get("seen") or [])))[:500]
        snap = {**claim, "last_success":stamp, "balance":balance, "locked":locked,
                "recent":recent[:15], "seen":new_ids, "truncated":truncated, "error":"", "memo_stats":memo_stats,
                "notification":"none"}
        # Mark seen before notifying so a repeated cron does not announce the same transfer.
        if new and cfg.get("notify"):
            snap["notification"] = "pending"
        next_raw = _cas_state(claim_raw, snap)
        if not next_raw:
            return {"ok":True,"skipped":True,"reason":"config_changed"}
        # Aggregate operational evidence only, with no transaction ID, amount,
        # personal details, note content, or credentials.
        print("[binance-note-diagnostic] incoming=%d presence=%d nonempty=%d truncated=%d" %
              (memo_stats["incoming"], memo_stats["field_present"], memo_stats["nonempty"], int(truncated)))
        if new and cfg.get("notify"):
            lines = ["📥 <b>Binance Pay — giao dịch USDT đến</b>",
                     f"Ví Funding khả dụng: <b>{html.escape(balance)} USDT</b>",
                     f"Ghi nhận {len(new)} giao dịch mới; KHÔNG tự cộng ví khách."]
            for item in new[:8]:
                label = {"pending_exact":"trùng mã + số tiền với phiếu chờ duyệt",
                         "amount_mismatch":"số tiền không khớp", "already_processed":"phiếu đã xử lý",
                         "no_matching_claim":"chưa có phiếu trùng mã"}.get(item.get("match"), "chưa đối soát")
                lines.append(f"• {html.escape(item['amount'])} USDT · <code>{html.escape(item['id'])}</code> · {label}")
            if truncated:
                lines.append("Lịch sử có thể chưa đầy đủ; kiểm tra lại trên Binance.")
            if notify_fn is None:
                from services.telegram_bot import send_telegram_msg
                notify_fn = lambda msg: send_telegram_msg(msg, timeout=(1, 2))
            try:
                sent = notify_fn("\n".join(lines))
                snap["notification"] = "sent" if isinstance(sent, tuple) and sent[0] else "failed"
            except Exception:
                snap["notification"] = "failed"
            _cas_state(next_raw, snap)
        return {"ok":True,"new_count":len(new),"truncated":truncated}
    except MonitorError as exc:
        _cas_state(claim_raw, {**claim,"error":str(exc)})
        return {"ok":False,"error":str(exc)}
    except Exception:
        _cas_state(claim_raw, {**claim,"error":"Không hoàn thành được lần kiểm tra."})
        return {"ok":False,"error":"Không hoàn thành được lần kiểm tra."}
