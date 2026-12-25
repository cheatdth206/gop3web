import os
import re
import html
import json
import time
import secrets
import threading
import unicodedata
import requests
from services.http_pool import DEFAULT_HTTP_TIMEOUT, pooled_get, pooled_post
import logging
from datetime import datetime, timedelta
from sqlalchemy import func, or_
from sqlalchemy.exc import IntegrityError
from config_manager import config_manager
import models
from utils import now_gmt7
from services.telegram_bot import notify_payment_success
from services.partners import autonhanh_process_order, tangtim_process_order

_ORIG_NOTIFY_PAYMENT_FN = notify_payment_success
_ORIG_AUTONHANH_FN = autonhanh_process_order
_ORIG_TANGTIM_FN = tangtim_process_order


def _resolve_partner_and_notify_fns():
    """Honor monkeypatches applied to either services.bank.* or services.partners/telegram_bot.*."""
    import services.partners as _partners
    import services.telegram_bot as _tg_bot
    an_fn = (
        autonhanh_process_order
        if autonhanh_process_order is not _ORIG_AUTONHANH_FN
        else getattr(_partners, "autonhanh_process_order", autonhanh_process_order)
    )
    tt_fn = (
        tangtim_process_order
        if tangtim_process_order is not _ORIG_TANGTIM_FN
        else getattr(_partners, "tangtim_process_order", tangtim_process_order)
    )
    nt_fn = (
        notify_payment_success
        if notify_payment_success is not _ORIG_NOTIFY_PAYMENT_FN
        else getattr(_tg_bot, "notify_payment_success", notify_payment_success)
    )
    return an_fn, tt_fn, nt_fn

logger = logging.getLogger("bank_service")


def _new_independent_session():
    factory = getattr(models.SessionLocal, "session_factory", None)
    if callable(factory):
        return factory()
    return models.SessionLocal()

LOCKET_SHADOW_MODULE_URL = "https://raw.githubusercontent.com/dth20006/shadow/main/dth.sgmodule"

_last_bank_fetch = 0
_rate_limit_until = 0
_bank_fetch_lock = threading.Lock()
_BANK_FETCH_MIN_INTERVAL = 12
_last_bank_scan_meta: dict = {
    "status": "never",
    "error": "",
    "http_code": None,
    "last_attempt_at": None,
    "last_success_at": None,
    "fetched_count": 0,
    "new_saved_count": 0,
    "matched_count": 0,
    "latest_tx_time": None,
    "latest_tx_time_formatted": None,
}
_last_match_run_stats: dict = {
    "new_saved_count": 0,
    "latest_tx_time": None,
}

# ==============================================================================
# TẦNG 1 (4-TIER IDEMPOTENCY LOCK): TẬP HỢP GIAO DỊCH ĐÃ XỬ LÝ VĨNH CỬU
# Tuyệt đối không bao giờ xử lý hay gửi Telegram lặp lại các giao dịch này
# ==============================================================================
KNOWN_PROCESSED_TRANSACTIONS = {
    "261104002753031",  # Đơn #CS8IMCWT (+70.000đ - Gói 1k2 Lượt SSS - Zalo 0343817944) - KHÓA VĨNH VIỄN
    "261103005554547",  # Đơn LKG2BZMH (@dal.207)
    "261103005550313",  # Đơn LK46K80R (@amoam)
    "261104000081012",
    "261103005585923",
    "261103005578035",
    "261103005073065",
    "261103004810842",
    "261103004715978",
    "261103003584912",
    "261103000897524",
    "261102005755411",
    "261102005747615",
    "261102005681550",
    "261102005625975",
    "261102005625719",
    "261102005617044",
    "261102005615867",
    "261102005596666",
    "261102005574710",
    "261102005308498",
    "261102004776378",
    "261102004456952",
    "261102004442095",
    "261102003749080",
    "261102003730227",
    "261102000097048",
    "261101004657072",
    "261101004653662",
    "261101004492728",
    "261101004476012"
}
models.KNOWN_PROCESSED_TRANSACTIONS.update(KNOWN_PROCESSED_TRANSACTIONS)


def clean_transaction_description(desc):
    if not desc:
        return ""
    # Strip everything except uppercase alphanumeric
    return re.sub(r'[^A-Z0-9]', '', str(desc).upper())


def _ensure_vn_dt(dt):
    """Ensure a datetime is timezone-aware in VN_TZ (GMT+7)."""
    if dt is None:
        return None
    if getattr(dt, "tzinfo", None) is None:
        return dt.replace(tzinfo=models.VN_TZ)
    return dt.astimezone(models.VN_TZ)


def parse_trans_time(tx):
    """Trích xuất và chuẩn hóa thời gian phát sinh giao dịch ngân hàng thành datetime (GMT+7)."""
    if not isinstance(tx, dict):
        return None
    tx_unwrapped = _unwrap_tx_dict(tx)
    cand_dicts = [tx_unwrapped] if tx_unwrapped is not tx and isinstance(tx_unwrapped, dict) else []
    cand_dicts.append(tx)
    raw_time = None
    time_keys = (
        "trans_time",
        "occurred_at",
        "transactionDateTime",
        "transaction_datetime",
        "transactionDate",
        "transaction_date",
        "when",
        "time",
        "date",
        "created_at",
        "created_time",
        "createdAt",
        "paid_at",
        "transaction_time",
        "posted_at",
        "postingDate",
        "posting_date",
        "trans_date",
        "transDate",
        "date_time",
        "ngayGiaoDich",
        "thoiGian",
    )
    for src in cand_dicts:
        if not isinstance(src, dict):
            continue
        for k in time_keys:
            val = src.get(k)
            if val is not None and str(val).strip() != "":
                raw_time = val
                break
        if raw_time is not None:
            break
    if not raw_time:
        return None
    try:
        if isinstance(raw_time, datetime):
            return _ensure_vn_dt(raw_time)
        if isinstance(raw_time, (int, float)):
            if raw_time > 1e11:
                raw_time = raw_time / 1000.0
            return datetime.fromtimestamp(raw_time, tz=models.VN_TZ)
        if isinstance(raw_time, str):
            raw_time = raw_time.strip()
            if not raw_time:
                return None
            # Handle numeric epoch string
            try:
                num_ts = float(raw_time)
                if num_ts > 1e11:
                    num_ts = num_ts / 1000.0
                if num_ts > 0:
                    return datetime.fromtimestamp(num_ts, tz=models.VN_TZ)
            except ValueError:
                pass
            # Handle ISO timestamps (including Z or +0700 / +07:00 offsets)
            if "T" in raw_time or raw_time.endswith("Z") or re.search(r"[+-]\d{2}:?\d{2}$", raw_time):
                cleaned = raw_time[:-1] + "+00:00" if raw_time.endswith("Z") else raw_time
                cleaned = re.sub(r"([+-]\d{2})(\d{2})$", r"\1:\2", cleaned)
                try:
                    return _ensure_vn_dt(datetime.fromisoformat(cleaned))
                except ValueError:
                    pass
            for fmt in (
                "%Y-%m-%d %H:%M:%S.%f",
                "%Y-%m-%d %H:%M:%S",
                "%Y-%m-%d %H:%M",
                "%d/%m/%Y %H:%M:%S",
                "%d/%m/%Y %H:%M",
                "%H:%M:%S %d/%m/%Y",
                "%H:%M %d/%m/%Y",
                "%Y/%m/%d %H:%M:%S",
                "%Y/%m/%d %H:%M",
                "%d-%m-%Y %H:%M:%S",
                "%d-%m-%Y %H:%M",
                "%d/%m/%Y",
                "%Y-%m-%d",
            ):
                try:
                    return datetime.strptime(raw_time, fmt).replace(tzinfo=models.VN_TZ)
                except ValueError:
                    continue
    except Exception as exc:
        logger.debug("Failed parsing transaction time %r: %s", raw_time, exc)
    return None


_INCOMING_DIRECTION_VALUES = frozenset({
    "in", "incoming", "credit", "cr", "c", "+", "1",
    "receive", "received", "deposit", "thu", "nhan", "cong",
    "transfer_in", "cash_in", "credit_in",
})
_OUTGOING_TYPE_VALUES = frozenset({
    "out", "outgoing", "debit", "dr", "d", "-", "-1",
    "send", "sent", "withdraw", "withdrawal", "expense",
    "transfer_out", "cash_out", "payment_out", "pay",
    "chi", "chuyen_ra", "chuyen_di", "tru", "minus", "refund_out",
})


def _parse_signed_number(val):
    if val is None or isinstance(val, bool):
        return None
    if isinstance(val, (int, float)):
        return float(val)
    s = str(val).strip()
    if not s:
        return None
    cleaned = re.sub(r"(?:VND|VNĐ|đ|Đ|\s)", "", s, flags=re.IGNORECASE)
    if re.fullmatch(r"[+-]?\d+[.,]\d{1,2}", cleaned):
        try:
            return float(cleaned.replace(",", "."))
        except ValueError:
            return None
    neg = cleaned.startswith(("-", "\u2212")) or (cleaned.startswith("(") and cleaned.endswith(")"))
    digits = re.sub(r"\D", "", cleaned)
    if not digits:
        return None
    num = float(int(digits))
    return -num if neg else num


def _is_outgoing_transaction(tx) -> bool:
    """Return True if a bank transaction payload represents an outgoing/debit transfer."""
    if not isinstance(tx, dict):
        return False

    for key in ("is_outgoing", "isOutgoing", "is_debit", "isDebit"):
        if tx.get(key) is True:
            return True
    for key in ("is_credit", "isCredit", "is_incoming", "isIncoming"):
        if tx.get(key) is False:
            return True

    # Strict direction fields: reject explicit outgoing/debit indicators while tolerating bank channel labels (QR/IBFT/NAPAS/Bank)
    for key in ("transferType", "transfer_type", "direction", "credit_debit", "creditDebit", "dc", "cd", "flow"):
        val = tx.get(key)
        if val is not None and str(val).strip() != "":
            norm = str(val).strip().lower()
            if norm in _INCOMING_DIRECTION_VALUES:
                continue
            if norm in _OUTGOING_TYPE_VALUES or norm in ("0", "false") or norm.startswith(
                ("out", "debit", "withdraw", "send", "chi_", "chuyen_ra", "chuyen_di", "tru")
            ):
                return True
            if norm in (
                "qr", "vietqr", "ibft", "napas", "zalopay", "bank_transfer",
                "transfer", "payment", "payos", "casso", "sepay", "online", "bank",
            ):
                continue
            return True

    # Signed indicator fields (ZaloPay / bank APIs: io=1 incoming, io=-1 outgoing)
    for key in ("io", "sign"):
        val = tx.get(key)
        if val is not None and str(val).strip() != "":
            if isinstance(val, bool):
                if val is False:
                    return True
            else:
                norm = str(val).strip().lower()
                if norm in ("-1", "-", "out", "outgoing", "debit", "dr", "d", "0", "false"):
                    return True
                try:
                    if float(norm) <= 0:
                        return True
                except (TypeError, ValueError):
                    pass

    # Generic type fields: reject explicit outgoing / debit values while allowing e.g. TRANSFER / IBFT / QR
    for key in ("type", "trans_type", "transaction_type", "type_trans"):
        val = tx.get(key)
        if val is not None and str(val).strip() != "":
            norm = str(val).strip().lower()
            if norm in _OUTGOING_TYPE_VALUES or norm.startswith(("out_", "debit_", "send_", "withdraw")):
                return True

    # Explicit debitAmount / debit > 0 with no positive creditAmount / credit -> outgoing
    debit_val = None
    for key in ("debitAmount", "debit_amount", "outAmount", "out_amount", "debit"):
        if tx.get(key) is not None and str(tx.get(key)).strip() != "":
            debit_val = _parse_signed_number(tx.get(key))
            break
    credit_val = None
    for key in ("creditAmount", "credit_amount", "inAmount", "in_amount", "credit"):
        if tx.get(key) is not None and str(tx.get(key)).strip() != "":
            credit_val = _parse_signed_number(tx.get(key))
            break
    if debit_val is not None and debit_val > 0 and (credit_val is None or credit_val <= 0):
        return True

    return False


_INTERNAL_SWEEP_PATTERNS = (
    "so du sinh loi",
    "sinh loi tu dong",
    "tra lai tu dong",
    "tui than tai",
    "nhan tien tu dong vao",
    "rut tien tu so du sinh loi",
    "nap tien vao so du sinh loi",
    "tien loi tu so du sinh loi",
    "tien loi tu",
    "so du tich luy",
    "lai suat so du",
)

_OUTGOING_DESC_PATTERNS = (
    "dung zalopay chuyen tien",
    "dung zalopay thanh toan",
    "chuyen tien den",
    "thanh toan cho",
    "rut tien ve",
    "nap tien dien thoai",
    "thanh toan hoa don",
    "chuyen khoan den",
    "mua the dien thoai",
)

_TX_AMOUNT_KEYS = (
    "transferAmount",
    "transfer_amount",
    "trans_amount",
    "transaction_amount",
    "creditAmount",
    "credit_amount",
    "amount",
    "charge_amount",
    "subtotal_amount",
    "price",
)


def _normalize_vi_ascii_desc(text: str) -> str:
    """Lowercase Vietnamese text without diacritics (NFD + strip combining marks + đ/Đ -> d + collapsed spaces)."""
    if not text:
        return ""
    s = str(text).replace("đ", "d").replace("Đ", "D")
    s = unicodedata.normalize("NFD", s)
    s = "".join(ch for ch in s if unicodedata.category(ch) != "Mn")
    return re.sub(r"\s+", " ", s.lower()).strip()


def _unwrap_tx_dict(item):
    tx = item
    if isinstance(item, dict):
        if "data" in item and isinstance(item["data"], dict):
            tx = item["data"].get("transaction") or item["data"]
        elif "transaction" in item and isinstance(item["transaction"], dict):
            tx = item["transaction"]
    return tx if isinstance(tx, dict) else {}


def _collect_tx_desc_text(tx: dict, extra_desc=None) -> str:
    parts = []
    if extra_desc:
        parts.append(str(extra_desc))
    if isinstance(tx, dict):
        for key in (
            "description",
            "transfer_description",
            "transfer_content",
            "transaction_content",
            "trans_note",
            "transaction_note",
            "title",
            "remark",
            "message",
            "order_info",
            "content",
            "comment",
            "memo",
        ):
            val = tx.get(key)
            if val:
                parts.append(str(val))
        tpl = tx.get("template_info") or {}
        if isinstance(tpl, dict):
            cfields = tpl.get("custom_fields") or []
            if isinstance(cfields, list):
                for fld in cfields:
                    if isinstance(fld, dict):
                        if fld.get("value"):
                            parts.append(str(fld.get("value")))
                        if fld.get("name"):
                            parts.append(str(fld.get("name")))
    return " ".join(parts)


def _has_negative_amount(tx: dict) -> bool:
    if not isinstance(tx, dict):
        return False
    for amt_key in _TX_AMOUNT_KEYS:
        cand = tx.get(amt_key)
        if cand is not None and str(cand).strip() != "":
            if isinstance(cand, bool):
                return False
            if isinstance(cand, (int, float)):
                return cand < 0
            raw_text = str(cand).strip()
            sign_probe = re.sub(r"^(?:VND|VNĐ|đ|Đ|\s)+", "", raw_text, flags=re.IGNORECASE)
            if sign_probe.startswith(("-", "\u2212", "(")) or re.match(r"^\s*[-−]", raw_text):
                return True
            return False
    return False


def classify_bank_transaction(tx_dict=None, description=None) -> str:
    """
    Phân loại giao dịch ngân hàng/ZaloPay thành 3 nhóm:
    - "INTERNAL_SWEEP": giao dịch nội bộ túi tích lũy / Số dư sinh lời / Túi Thần Tài
    - "OUTGOING_TRANSFER": giao dịch chuyển ra / thanh toán / số tiền âm / debit
    - "INCOMING_CUSTOMER_PAYMENT": tiền khách hàng chuyển vào hợp lệ
    """
    tx = _unwrap_tx_dict(tx_dict) if isinstance(tx_dict, dict) else {}
    combined_raw = _collect_tx_desc_text(tx, extra_desc=description)
    norm_desc = _normalize_vi_ascii_desc(combined_raw)

    if norm_desc:
        for pat in _INTERNAL_SWEEP_PATTERNS:
            if pat in norm_desc:
                return "INTERNAL_SWEEP"

    if (tx and (_is_outgoing_transaction(tx) or _has_negative_amount(tx))):
        return "OUTGOING_TRANSFER"

    if norm_desc:
        for pat in _OUTGOING_DESC_PATTERNS:
            if pat in norm_desc:
                return "OUTGOING_TRANSFER"

    return "INCOMING_CUSTOMER_PAYMENT"


_PERSISTED_SCAN_CACHE = {"iso": None, "meta": None, "checked_at": 0.0}


def _persist_bank_scan_heartbeat_to_db(success_iso: str, meta_dict: dict | None = None) -> None:
    """Lưu nhịp quét Bank thành công gần nhất vào bảng app_config để chia sẻ giữa các worker Vercel Serverless."""
    if not success_iso:
        return
    _PERSISTED_SCAN_CACHE["iso"] = success_iso
    if isinstance(meta_dict, dict):
        _PERSISTED_SCAN_CACHE["meta"] = dict(meta_dict)
    _PERSISTED_SCAN_CACHE["checked_at"] = time.time()
    db = None
    try:
        db = models.SessionLocal()
        row = db.query(models.AppConfig).filter_by(key="bank_last_success_scan_at").first()
        if row is None:
            row = models.AppConfig(key="bank_last_success_scan_at", value=str(success_iso))
            db.add(row)
        else:
            row.value = str(success_iso)
        if isinstance(meta_dict, dict):
            meta_json = json.dumps(meta_dict, ensure_ascii=False)
            mrow = db.query(models.AppConfig).filter_by(key="bank_last_scan_meta").first()
            if mrow is None:
                mrow = models.AppConfig(key="bank_last_scan_meta", value=meta_json)
                db.add(mrow)
            else:
                mrow.value = meta_json
        db.commit()
    except Exception:
        if db is not None:
            try:
                db.rollback()
            except Exception:
                pass
    finally:
        if db is not None:
            try:
                db.close()
            except Exception:
                pass


def _read_persisted_bank_scan_from_db() -> tuple[str | None, dict | None]:
    now_ts = time.time()
    if (now_ts - float(_PERSISTED_SCAN_CACHE.get("checked_at") or 0.0)) < 15.0:
        return _PERSISTED_SCAN_CACHE.get("iso"), _PERSISTED_SCAN_CACHE.get("meta")
    _PERSISTED_SCAN_CACHE["checked_at"] = now_ts
    db = None
    try:
        db = models.SessionLocal()
        rows = (
            db.query(models.AppConfig.key, models.AppConfig.value)
            .filter(models.AppConfig.key.in_(("bank_last_success_scan_at", "bank_last_scan_meta")))
            .all()
        )
        kv = {str(k): str(v or "").strip() for k, v in rows}
        iso_val = kv.get("bank_last_success_scan_at") or None
        meta_val = None
        if kv.get("bank_last_scan_meta"):
            try:
                parsed = json.loads(kv["bank_last_scan_meta"])
                if isinstance(parsed, dict):
                    meta_val = parsed
            except Exception:
                pass
        _PERSISTED_SCAN_CACHE["iso"] = iso_val
        _PERSISTED_SCAN_CACHE["meta"] = meta_val
        return iso_val, meta_val
    except Exception:
        return _PERSISTED_SCAN_CACHE.get("iso"), _PERSISTED_SCAN_CACHE.get("meta")
    finally:
        if db is not None:
            try:
                db.close()
            except Exception:
                pass


def get_last_bank_scan_at() -> str | None:
    """Trả thời điểm quét ngân hàng THÀNH CÔNG gần nhất dạng ISO-8601 (GMT+7) hoặc None nếu chưa từng thành công."""
    persisted_iso, _ = _read_persisted_bank_scan_from_db()
    candidates = []
    if _last_bank_fetch and _last_bank_fetch > 0:
        try:
            candidates.append(datetime.fromtimestamp(float(_last_bank_fetch), tz=models.VN_TZ))
        except Exception:
            pass
    if persisted_iso:
        try:
            ts = datetime.fromisoformat(str(persisted_iso).replace("Z", "+00:00"))
            candidates.append(ts if ts.tzinfo else ts.replace(tzinfo=models.VN_TZ))
        except (ValueError, TypeError):
            pass
    return max(candidates).astimezone(models.VN_TZ).isoformat() if candidates else None


def get_last_bank_scan_state() -> dict:
    """Trả trạng thái quét Bank gần nhất (phân biệt rõ lần thành công gần nhất vs lỗi nếu có)."""
    state = dict(_last_bank_scan_meta or {})
    if not state:
        _, persisted_meta = _read_persisted_bank_scan_from_db()
        if isinstance(persisted_meta, dict):
            state = dict(persisted_meta)
    success_iso = get_last_bank_scan_at() or state.get("last_success_at")
    state["running"] = _bank_fetch_lock.locked()
    state["last_success_at"] = success_iso
    return state


def extract_transaction_details(item):
    tx = item
    if isinstance(item, dict):
        if "data" in item and isinstance(item["data"], dict):
            tx = item["data"].get("transaction") or item["data"]
        elif "transaction" in item and isinstance(item["transaction"], dict):
            tx = item["transaction"]

    if not isinstance(tx, dict):
        return "", 0, ""

    trans_id = str(
        tx.get("trans_id")
        or tx.get("transId")
        or tx.get("app_trans_id")
        or tx.get("transaction_id")
        or tx.get("transactionId")
        or tx.get("transactionID")
        or tx.get("id")
        or tx.get("reference")
        or tx.get("referenceCode")
        or tx.get("reference_code")
        or tx.get("tid")
        or tx.get("transaction_code")
        or tx.get("ft_code")
        or ""
    ).strip()

    code_hint = str(tx.get("code") or "").strip()
    desc_parts = [
        str(tx.get("description") or ""),
        str(tx.get("transfer_description") or ""),
        str(tx.get("transfer_content") or ""),
        str(tx.get("transaction_content") or ""),
        str(tx.get("trans_note") or ""),
        str(tx.get("transaction_note") or ""),
        str(tx.get("title") or ""),
        str(tx.get("remark") or ""),
        str(tx.get("message") or ""),
        str(tx.get("order_info") or ""),
        str(tx.get("content") or ""),
        str(tx.get("comment") or ""),
        str(tx.get("memo") or ""),
        str(tx.get("app_trans_id") or ""),
        code_hint if len(code_hint) >= 4 else "",
    ]
    tpl = tx.get("template_info") or {}
    if isinstance(tpl, dict):
        cfields = tpl.get("custom_fields") or []
        if isinstance(cfields, list):
            for fld in cfields:
                if isinstance(fld, dict):
                    desc_parts.append(str(fld.get("value") or ""))
                    desc_parts.append(str(fld.get("name") or ""))

    raw_desc = " ".join(desc_parts)

    # Double Gate 1: Reject internal sweep & outgoing/debit transfers completely (return amount = 0)
    if classify_bank_transaction(tx, raw_desc) != "INCOMING_CUSTOMER_PAYMENT":
        return trans_id, 0, raw_desc

    raw_amt = None
    for amt_key in (
        "transferAmount",
        "transfer_amount",
        "trans_amount",
        "transaction_amount",
        "creditAmount",
        "credit_amount",
        "amount",
        "charge_amount",
        "subtotal_amount",
        "price",
    ):
        cand = tx.get(amt_key)
        if cand is not None and str(cand).strip() != "":
            raw_amt = cand
            break

    amount = 0
    if raw_amt is not None and not isinstance(raw_amt, bool):
        try:
            if isinstance(raw_amt, (int, float)):
                # NEVER apply abs() to negative numbers; reject <= 0
                amount = int(round(raw_amt)) if raw_amt > 0 else 0
            else:
                raw_text = str(raw_amt).strip()
                # Inspect raw amount string for leading '-' / unicode minus / '(...)' BEFORE stripping non-digits
                sign_probe = re.sub(r"^(?:VND|VNĐ|đ|Đ|\s)+", "", raw_text, flags=re.IGNORECASE)
                if (
                    not sign_probe
                    or sign_probe.startswith(("-", "\u2212", "("))
                    or re.match(r"^\s*[-−]", raw_text)
                ):
                    amount = 0
                else:
                    amount_text = re.sub(r"(?:VND|VNĐ|đ|Đ|\s)", "", raw_text, flags=re.IGNORECASE)
                    if amount_text.startswith("+"):
                        amount_text = amount_text[1:]
                    if re.fullmatch(r"\d{1,3}(?:,\d{3})+\.\d{1,2}", amount_text):
                        parsed_f = float(amount_text.replace(",", ""))
                        amount = int(round(parsed_f)) if parsed_f > 0 else 0
                    elif re.fullmatch(r"\d{1,3}(?:\.\d{3})+,\d{1,2}", amount_text):
                        parsed_f = float(amount_text.replace(".", "").replace(",", "."))
                        amount = int(round(parsed_f)) if parsed_f > 0 else 0
                    elif re.fullmatch(r"\d+[.,]\d{1,2}", amount_text):
                        parsed_f = float(amount_text.replace(",", "."))
                        amount = int(round(parsed_f)) if parsed_f > 0 else 0
                    else:
                        digits = re.sub(r"\D", "", amount_text)
                        amount = int(digits) if digits else 0
        except Exception:
            amount = 0

    if amount <= 0:
        amount = 0

    return trans_id, amount, raw_desc


_BANK_API_URL_SECRET_RE = re.compile(r"(historyapizalopay/)([^/\s?&#'\"]+)", re.IGNORECASE)


def _is_masked_secret(val) -> bool:
    """Detect masked placeholder strings such as '••••••••1234', '********', or bullet masks."""
    if not isinstance(val, str):
        return False
    s = val.strip()
    if not s:
        return False
    return ("••" in s) or ("****" in s) or bool(re.fullmatch(r"[•\*]+", s))


def mask_bank_api_key(raw_key: str) -> str:
    """Mask bank API key safely: '' -> '', len <= 4 -> '••••••••', len > 4 -> '••••••••' + last 4 chars."""
    s = str(raw_key or "").strip()
    if not s:
        return ""
    if _is_masked_secret(s):
        tail = s[-4:]
        if len(s) > 4 and "•" not in tail and "*" not in tail:
            return f"••••••••{tail}"
        return "••••••••"
    if len(s) <= 4:
        return "••••••••"
    return f"••••••••{s[-4:]}"


def _sanitize_bank_secret_text(text: str, api_token: str = "") -> str:
    """Scrub plaintext bank API token and historyapizalopay/<token> path from logs and exception strings."""
    msg = str(text or "")
    if not msg:
        return ""
    tok = str(api_token or "").strip()
    if tok and len(tok) >= 4 and not _is_masked_secret(tok):
        msg = msg.replace(tok, mask_bank_api_key(tok))

    def _mask_url_match(match):
        return f"{match.group(1)}{mask_bank_api_key(match.group(2))}"

    return _BANK_API_URL_SECRET_RE.sub(_mask_url_match, msg)


def _extract_valid_secret(raw_val) -> str:
    if not isinstance(raw_val, str):
        return ""
    from services.partner_http import clean_secret_value

    cleaned = clean_secret_value(raw_val)
    if not cleaned or _is_masked_secret(cleaned):
        return ""
    return cleaned


def resolve_bank_api_key(cfg=None) -> tuple[str, str]:
    """
    Resolve Bank API key in strict priority order:
      1. Saved DB /admin/settings config (`payment.bank_api_key`, `payment.thueapibank.token`, `payment.thueapibank_token`) -> 'settings'
      2. Environment `BANK_API_KEY` -> 'env:BANK_API_KEY'
      3. Environment `THUEBANK_API_KEY` -> 'env:THUEBANK_API_KEY'
      4. Environment `THUEAPIBANK_ZALOPAY_TOKEN` -> 'env:THUEAPIBANK_ZALOPAY_TOKEN'
      5. Environment `THUEAPIBANK_TOKEN` -> 'env:THUEAPIBANK_TOKEN'
    Masked values ('••••', '****') and empty strings are always skipped.
    """
    resolved_cfg = cfg
    if resolved_cfg is None:
        try:
            resolved_cfg = config_manager.load_config() or {}
        except Exception:
            resolved_cfg = {}

    if isinstance(resolved_cfg, dict):
        pay_cfg = resolved_cfg.get("payment") if isinstance(resolved_cfg.get("payment"), dict) else {}
        tapi = pay_cfg.get("thueapibank") if isinstance(pay_cfg.get("thueapibank"), dict) else {}
        for candidate in (
            pay_cfg.get("bank_api_key"),
            tapi.get("token"),
            pay_cfg.get("thueapibank_token"),
        ):
            valid = _extract_valid_secret(candidate)
            if valid:
                return valid, "settings"

    for env_name in (
        "BANK_API_KEY",
        "THUEBANK_API_KEY",
        "THUEAPIBANK_ZALOPAY_TOKEN",
        "THUEAPIBANK_TOKEN",
    ):
        valid = _extract_valid_secret(os.environ.get(env_name, ""))
        if valid:
            return valid, f"env:{env_name}"

    return "", ""


def get_bank_api_key_status(cfg=None) -> dict:
    """Return safe Bank API Key status payload (NEVER includes plaintext key)."""
    resolved_cfg = cfg
    if resolved_cfg is None:
        try:
            resolved_cfg = config_manager.load_config() or {}
        except Exception:
            resolved_cfg = {}

    pay_cfg = resolved_cfg.get("payment") if isinstance(resolved_cfg, dict) and isinstance(resolved_cfg.get("payment"), dict) else {}
    tapi = pay_cfg.get("thueapibank") if isinstance(pay_cfg.get("thueapibank"), dict) else {}
    api_key, source = resolve_bank_api_key(resolved_cfg)

    last_scan_at = None
    if _last_bank_fetch and _last_bank_fetch > 0:
        try:
            last_scan_at = datetime.fromtimestamp(_last_bank_fetch, tz=models.VN_TZ).strftime("%d/%m/%Y %H:%M:%S")
        except Exception:
            last_scan_at = None

    return {
        "configured": bool(api_key),
        "source": source,
        "masked_key": mask_bank_api_key(api_key),
        "auto_sync_enabled": bool(tapi.get("enabled", True)),
        "last_scan_at": last_scan_at,
        "last_scan_status": _last_bank_scan_meta.get("status"),
        "last_scan_error": _last_bank_scan_meta.get("error") or None,
    }


def create_zalopay_qr(amount, order_code, cfg=None):
    from services.partner_http import build_partner_headers, clean_secret_value, safe_parse_json_response

    api_token, _source = resolve_bank_api_key(cfg)
    api_token = clean_secret_value(api_token)
    if not api_token:
        raise RuntimeError("Bank API key is not configured.")

    qr_api_url = "https://thueapibank.vn/zalopay/qrcode"
    try:
        response = pooled_post(
            qr_api_url,
            data={
                "token": api_token,
                "amount": int(amount),
                "message": str(order_code)
            },
            headers=build_partner_headers(form_encoded=True),
            requests_mod=requests,
            timeout=DEFAULT_HTTP_TIMEOUT,
        )
    except Exception as exc:
        raise RuntimeError(_sanitize_bank_secret_text(str(exc), api_token)) from None
    if response.status_code < 200 or response.status_code >= 300:
        raise RuntimeError(f"ZaloPay QR API returned HTTP {response.status_code}.")

    ok_j, payload, parse_err = safe_parse_json_response(
        response,
        partner_name="ZaloPay QR",
        url=qr_api_url,
        secret_values=(api_token,),
    )
    if not ok_j:
        raise RuntimeError(parse_err or "ZaloPay QR API returned invalid JSON.")

    if not isinstance(payload, dict):
        raise RuntimeError("ZaloPay QR API returned an invalid response.")
    data = payload.get("data") if isinstance(payload.get("data"), dict) else payload
    qr_image = str(data.get("qrcode") or data.get("qr_code") or "").strip()
    if not qr_image:
        raise RuntimeError("ZaloPay QR API response did not contain a QR image.")

    return {
        "qr_url": qr_image if qr_image.startswith("data:") else f"data:image/png;base64,{qr_image}",
        "bank_name": str(data.get("bank_name") or data.get("bankName") or "").strip(),
        "bank_number": str(
            data.get("bank_number")
            or data.get("bankNumber")
            or data.get("account_number")
            or data.get("accountNumber")
            or ""
        ).strip(),
        "bank_holder_name": str(
            data.get("bank_holder_name")
            or data.get("bankHolderName")
            or data.get("account_name")
            or data.get("accountName")
            or ""
        ).strip()
    }


def _is_gift_pending_order(db, order) -> bool:
    oid = order.order_id
    gift_marked = False
    if hasattr(models, "mark_gift_ready_by_order"):
        try:
            gift_marked = bool(models.mark_gift_ready_by_order(db, oid))
        except Exception as gift_err:
            try:
                db.rollback()
            except Exception:
                pass
            logger.error(f"[mark_gift_ready_by_order Error] #{oid}: {gift_err}")
    if hasattr(models, "is_gift_order") and models.is_gift_order(db, order):
        return True
    targets = [
        str(getattr(order, attr, "") or "").strip().upper()
        for attr in ("target", "code", "username", "link", "uid")
    ]
    return gift_marked or ("GIFT_PENDING" in targets)


def _has_bundle_order_maps(db, batch_code: str) -> bool:
    """Return True if `batch_code` is a Dynamic Bundle parent code with BundleOrderMap entries."""
    bcode = str(batch_code or "").strip().upper()
    if not bcode or not hasattr(models, "BundleOrderMap"):
        return False
    try:
        return (
            db.query(models.BundleOrderMap.id)
            .filter(models.BundleOrderMap.parent_order_code == bcode)
            .first()
            is not None
        )
    except Exception:
        try:
            db.rollback()
        except Exception:
            pass
        return False


def _award_affiliate_commission_safe(db, order):
    """Safely trigger idempotent affiliate commission payout without disrupting bank reconciliation."""
    if not order:
        return None
    try:
        from services.fulfillment import award_affiliate_commission_if_eligible
        return award_affiliate_commission_if_eligible(db, order)
    except Exception as aff_err:
        try:
            if db is not None:
                db.rollback()
        except Exception:
            pass
        logger.warning(
            "[affiliate commission hook Error] #%s: %s",
            getattr(order, "order_id", "?"),
            aff_err,
        )
        return None


def _invalidate_leaderboard_cache_safe() -> None:
    """Safely invalidate Top Đại Gia leaderboard RAM cache right after bank payment match."""
    try:
        from routes.orders import invalidate_leaderboard_cache
        invalidate_leaderboard_cache()
    except Exception:
        pass


def _fulfill_paid_order(db, order, s_trans_id, deadline_ts: float | None = None):
    oid = order.order_id.upper()
    an_fn, tt_fn, notify_fn = _resolve_partner_and_notify_fns()
    # Critical #16: Call notify_payment_success() BEFORE setting is_notified=True in DB
    # so telegram_bot.notify_payment_success() never short-circuits.
    order_dict = order.to_dict()
    order_dict["is_notified"] = False
    order_dict["telegram_paid_notified"] = False
    try:
        notify_fn(order_dict, s_trans_id)
    except Exception as notify_err:
        logger.warning("[notify_payment_success Error] #%s: %s", oid, notify_err)

    try:
        from services.telegram_customer_service import notify_customer_order_status
        notify_customer_order_status(order_dict, "PAID")
    except Exception as cust_notify_err:
        logger.warning("[notify_customer_order_status PAID Error] #%s: %s", oid, cust_notify_err)

    try:
        db.query(models.Order).filter(models.Order.order_id == oid).update(
            {"is_notified": True}, synchronize_session=False
        )
        db.commit()
    except Exception as flag_err:
        db.rollback()
        logger.warning("[set is_notified Error] #%s: %s", oid, flag_err)

    # Check remaining Vercel 15s deadline BEFORE calling partner APIs
    if deadline_ts is not None and (float(deadline_ts) - time.monotonic()) < 1.25:
        try:
            fresh_o = db.get(models.Order, oid)
            if fresh_o:
                fresh_o.status = "PAID"
                if str(fresh_o.partner_status or "").upper() in ("", "DISPATCHING"):
                    fresh_o.partner_status = "WAITING"
                fresh_o.set_extra("note", "Đã ghi nhận thanh toán, đơn đang xếp hàng đẩy tự động.")
                db.commit()
        except Exception:
            db.rollback()
        return

    try:
        from services.fulfillment import fulfill_single_order
        try:
            fulfill_single_order(
                oid,
                force=False,
                resolve_uid_remote=True,
                autonhanh_fn=an_fn,
                tangtim_fn=tt_fn,
                notify_fail=True,
                overall_deadline_ts=deadline_ts,
            )
        except TypeError:
            fulfill_single_order(
                oid,
                force=False,
                resolve_uid_remote=True,
                autonhanh_fn=an_fn,
                tangtim_fn=tt_fn,
                notify_fail=True,
            )
    except Exception as fulfill_err:
        logger.warning("[_fulfill_paid_order Error] #%s: %s", oid, fulfill_err)
    if db is not None:
        try:
            db.expire_all()
        except Exception:
            pass


def _parse_extra_dict(order) -> dict:
    raw = getattr(order, "extra_data", None)
    if not raw:
        return {}
    try:
        data = json.loads(raw)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _claim_processed_transaction(
    s_trans_id: str,
    amount: int,
    raw_desc: str,
    matched_order_id: str,
    *,
    processed_at=None,
    bank_name: str = "BVBank - ZaloPay (99ZP24261M43061759)",
    db=None,
) -> bool:
    """
    Atomically claim a transaction ID via insert-only models.record_processed_transaction().
    Returns True ONLY if newly inserted (False if already processed by another order/worker).
    """
    if db is not None:
        # Never fall back to a standalone committed claim during reconciliation.
        return bool(models.record_processed_transaction(
            trans_id=s_trans_id, amount=amount, description=(raw_desc or "")[:500],
            bank_name=(bank_name or "BVBank - ZaloPay")[:128],
            matched_order_id=matched_order_id, processed_at=processed_at, db=db,
        ))
    try:
        return bool(
            models.record_processed_transaction(
                trans_id=s_trans_id,
                amount=amount,
                description=(raw_desc or "")[:500],
                bank_name=(bank_name or "BVBank - ZaloPay (99ZP24261M43061759)")[:128],
                matched_order_id=matched_order_id,
                processed_at=processed_at,
            )
        )
    except TypeError:
        return bool(
            models.record_processed_transaction(
                trans_id=s_trans_id,
                amount=amount,
                description=(raw_desc or "")[:500],
                bank_name=(bank_name or "BVBank - ZaloPay (99ZP24261M43061759)")[:128],
                matched_order_id=matched_order_id,
            )
        )


_ORDER_CODE_EXTRACTOR_RE = re.compile(
    r"(?:^|[^A-Z0-9])#?(CARTB?|CS|LK|TT|PR|HL|BND|VIP|NAP|GOP)[-_\s:.]*([A-Z0-9]{2,20}(?:[-_][A-Z0-9]{1,12})*)(?=[^A-Z0-9]|$)",
    re.IGNORECASE,
)


def extract_order_codes_from_description(raw_desc: str) -> list[str]:
    """Extract normalized order/batch/deposit codes from noisy bank descriptions (SEVQR/MBVCB/dashes/spaces/lowercase)."""
    raw = str(raw_desc or "").strip()
    if not raw:
        return []
    found = []
    seen = set()

    def _add(code: str) -> None:
        c = re.sub(r"[^A-Z0-9]", "", str(code or "").strip().upper())
        if len(c) >= 6 and c not in seen:
            seen.add(c)
            found.append(c)

    for m in _ORDER_CODE_EXTRACTOR_RE.finditer(raw):
        tail_clean = re.sub(r"[^A-Z0-9]", "", m.group(2).upper())
        if 4 <= len(tail_clean) <= 20:
            _add(f"{m.group(1)}{tail_clean}")

    clean = clean_transaction_description(raw)
    if clean:
        # Lookahead scan prevents overlapping bank words (e.g. 'THANHLK...') from shadowing the real prefix
        for m in re.finditer(r"(?=(CARTB?|CS|LK|TT|PR|HL|BND|VIP|NAP|GOP)([A-Z0-9]{4,20}))", clean, re.IGNORECASE):
            _add(f"{m.group(1)}{m.group(2)}")
    return found


def _record_unmatched_tx_safe(
    db,
    s_trans_id: str,
    amount: int,
    raw_desc: str,
    *,
    reason_code: str = "",
    mismatch_reason: str = "",
    matched_order_id: str | None = None,
    status: str = "PENDING",
    notify_telegram: bool = True,
    trans_time=None,
    bank_name: str | None = None,
    transaction_bound: bool = False,
) -> bool:
    """Persist unmatched money. transaction_bound stages the inbox entry inside the caller's claim transaction."""
    if transaction_bound and notify_telegram:
        raise ValueError("Cannot send unmatched notification before its transaction commits")
    if not s_trans_id or amount <= 0:
        return False
    resolved_dt = _ensure_vn_dt(trans_time) if isinstance(trans_time, datetime) else None
    existing = db.query(models.UnmatchedTransaction).filter_by(trans_id=s_trans_id).first()
    if existing is not None:
        changed = False
        if resolved_dt is not None and getattr(existing, "trans_time", None) is None:
            existing.trans_time = resolved_dt
            changed = True
        if status == "PENDING" and str(existing.status or "PENDING").upper() == "PENDING":
            if reason_code and not getattr(existing, "reason_code", None):
                existing.reason_code = reason_code
                changed = True
            if mismatch_reason and not getattr(existing, "mismatch_reason", None):
                existing.mismatch_reason = mismatch_reason
                changed = True
            if matched_order_id and not existing.matched_order_id:
                existing.matched_order_id = matched_order_id
                changed = True
        if changed:
            if transaction_bound:
                db.flush()
            else:
                try:
                    db.commit()
                except Exception:
                    db.rollback()
        return False

    inserted = False
    try:
        eff_bank = str(bank_name or "BVBank - ZaloPay (99ZP24261M43061759)").strip()[:128] or "BVBank - ZaloPay (99ZP24261M43061759)"
        row_kwargs = dict(
            trans_id=s_trans_id,
            amount=amount,
            description=(raw_desc or "")[:500],
            bank_name=eff_bank,
            trans_time=resolved_dt or now_gmt7(),
            status=status,
            matched_order_id=matched_order_id,
        )
        if hasattr(models.UnmatchedTransaction, "reason_code"):
            row_kwargs["reason_code"] = reason_code or None
        if hasattr(models.UnmatchedTransaction, "mismatch_reason"):
            row_kwargs["mismatch_reason"] = (mismatch_reason or "")[:500] or None
        if transaction_bound:
            # ON CONFLICT prevents an existing inbox row from aborting the
            # caller's claim+order transaction. Other DB errors must propagate.
            dialect = db.get_bind().dialect.name
            if dialect == "postgresql":
                from sqlalchemy.dialects.postgresql import insert
            elif dialect == "sqlite":
                from sqlalchemy.dialects.sqlite import insert
            else:
                raise RuntimeError("Unsupported bank reconciliation database")
            return db.execute(insert(models.UnmatchedTransaction.__table__).values(
                **row_kwargs
            ).on_conflict_do_nothing(index_elements=["trans_id"])).rowcount == 1
        db.add(models.UnmatchedTransaction(**row_kwargs))
        db.commit()
        inserted = True
    except IntegrityError:
        if transaction_bound:
            raise
        db.rollback()
    except Exception as exc:
        if transaction_bound:
            raise
        db.rollback()
        logger.warning("[_record_unmatched_tx_safe Error] tx=%s: %s", s_trans_id, exc)

    if inserted and notify_telegram:
        try:
            from services.telegram_bot import notify_unmatched_transaction
            notify_unmatched_transaction(s_trans_id, amount, raw_desc, "BVBank - ZaloPay")
        except Exception:
            pass
    return inserted


def _extract_tx_bank_name(tx: dict) -> str:
    if isinstance(tx, dict):
        for k in ("bankName", "bank_name", "gateway", "bank", "bankCode", "bank_code"):
            v = str(tx.get(k) or "").strip()
            if v:
                return v[:128]
    return "BVBank - ZaloPay (99ZP24261M43061759)"


def match_and_process_transactions(trans_list, deadline_ts: float | None = None, stats_out: dict | None = None):
    global _last_match_run_stats
    run_stats = {"new_saved_count": 0, "latest_tx_time": None, "failed_count": 0}
    if not trans_list:
        _last_match_run_stats = dict(run_stats)
        if isinstance(stats_out, dict):
            stats_out.update(run_stats)
        return []

    eff_deadline = float(deadline_ts) if deadline_ts is not None else (time.monotonic() + 12.5)
    db = _new_independent_session()
    matched_order_ids = []

    try:
        # Get all processed transaction IDs from DB
        processed_db_ids = {r[0] for r in db.query(models.ProcessedTransaction.transaction_id).all()}
        # Skip UnmatchedTransaction rows that are already closed/matched/ignored by Admin
        # OR are PENDING without any extractable order code (MISSING_ORDER_CODE / OLD_UNMATCHED_TX),
        # preventing repetitive DB work and [BANK_INCOMING_TX] log spam on every 45s live_scan poll.
        skip_unmatched_db_ids = set()
        if hasattr(models, "UnmatchedTransaction"):
            um_cols = [models.UnmatchedTransaction.trans_id, models.UnmatchedTransaction.status]
            has_rc = hasattr(models.UnmatchedTransaction, "reason_code")
            if has_rc:
                um_cols.append(models.UnmatchedTransaction.reason_code)
            for row_u in db.query(*um_cols).all():
                u_tid = str(row_u[0] or "").strip()
                if not u_tid:
                    continue
                u_st = str(row_u[1] or "PENDING").strip().upper()
                u_rc = str(row_u[2] or "").strip().upper() if (has_rc and len(row_u) > 2) else ""
                if u_st != "PENDING" or u_rc in ("MISSING_ORDER_CODE", "OLD_UNMATCHED_TX"):
                    skip_unmatched_db_ids.add(u_tid)

        # Get active candidate orders (PENDING, EXPIRED within 48h, or PARTIAL_PAID)
        cutoff_time = now_gmt7() - timedelta(hours=48)
        active_order_ids = [
            row[0]
            for row in db.query(models.Order.order_id).filter(
                models.Order.status.in_(["PENDING", "EXPIRED", "PARTIAL_PAID"]),
                models.Order.created_at >= cutoff_time
            ).all()
        ]
        active_oid_set = {str(x).strip().upper() for x in active_order_ids if x}

        for item in trans_list:
            try:
                _process_single_incoming_tx_item(
                    db=db,
                    item=item,
                    processed_db_ids=processed_db_ids,
                    active_order_ids=active_order_ids,
                    active_oid_set=active_oid_set,
                    matched_order_ids=matched_order_ids,
                    deadline_ts=eff_deadline,
                    run_stats=run_stats,
                    skip_unmatched_db_ids=skip_unmatched_db_ids,
                )
            except Exception as item_exc:
                try:
                    db.rollback()
                except Exception:
                    pass
                run_stats["failed_count"] += 1
                logger.warning("[match_and_process_transactions item rollback] err=%s", item_exc)

        # Check for expired pending orders (> 15 minutes)
        models.expire_stale_qr_orders()

    except Exception as e:
        try:
            db.rollback()
        except Exception:
            pass
        run_stats["failed_count"] += 1
        logger.error(f"[match_and_process_transactions Error] {e}")
    finally:
        db.close()

    _last_match_run_stats = dict(run_stats)
    if isinstance(stats_out, dict):
        stats_out.update(run_stats)
    return matched_order_ids


def _process_single_incoming_tx_item(
    *,
    db,
    item,
    processed_db_ids: set,
    active_order_ids: list,
    active_oid_set: set,
    matched_order_ids: list,
    deadline_ts: float,
    run_stats: dict | None = None,
    skip_unmatched_db_ids: set | None = None,
):
    if True:
        if True:
            tx = item
            if isinstance(item, dict):
                if "data" in item and isinstance(item["data"], dict):
                    tx = item["data"].get("transaction") or item["data"]
                elif "transaction" in item and isinstance(item["transaction"], dict):
                    tx = item["transaction"]

            trans_id, amount, raw_desc = extract_transaction_details(item)
            s_trans_id = str(trans_id).strip()

            # Double Gate 2: Explicitly reject non-customer-incoming noise (internal sweep / outgoing)
            if classify_bank_transaction(tx, raw_desc) != "INCOMING_CUSTOMER_PAYMENT":
                return

            # Critical #2: Strictly require positive incoming credit amount > 0
            if amount <= 0:
                return

            # TẦNG 1: Hardcoded / Seeded Idempotency Lock
            if (
                not s_trans_id
                or s_trans_id in KNOWN_PROCESSED_TRANSACTIONS
                or s_trans_id in processed_db_ids
                or models.is_transaction_processed(s_trans_id)
            ):
                return

            tx_time = _ensure_vn_dt(parse_trans_time(tx) or parse_trans_time(item))
            tx_bank_name = _extract_tx_bank_name(tx)

            if run_stats is not None and tx_time is not None:
                prev_latest = run_stats.get("latest_tx_time")
                if prev_latest is None or tx_time > prev_latest:
                    run_stats["latest_tx_time"] = tx_time

            if skip_unmatched_db_ids is not None and s_trans_id in skip_unmatched_db_ids:
                return

            def _claim_with_stats(tid_val: str, amt_val: int, desc_val: str, oid_val: str) -> bool:
                ok_c = _claim_processed_transaction(
                    tid_val,
                    amt_val,
                    desc_val,
                    oid_val,
                    processed_at=tx_time,
                    bank_name=tx_bank_name,
                    db=db,
                )
                if not ok_c:
                    db.rollback()  # release row locks without any partial changes
                return ok_c

            def _commit_claimed():
                # Only after the business state and any unmatched inbox entry
                # commit together may this process cache the transaction as done.
                db.commit()
                KNOWN_PROCESSED_TRANSACTIONS.add(s_trans_id)
                processed_db_ids.add(s_trans_id)
                if run_stats is not None:
                    run_stats["new_saved_count"] = int(run_stats.get("new_saved_count") or 0) + 1
                db.expire_all()

            cancelled_order_with_money = ""

            def _notify_committed_unmatched():
                try:
                    from services.telegram_bot import notify_unmatched_transaction
                    refund = {"refund_order_id": cancelled_order_with_money} if cancelled_order_with_money else {}
                    notify_unmatched_transaction(s_trans_id, amount, raw_desc, tx_bank_name, **refund)
                except Exception as exc:
                    logger.warning("[bank unmatched notification failed] %s", exc)

            def _record_unmatched_with_stats(
                tid_val: str,
                amt_val: int,
                desc_val: str,
                *,
                reason_code: str = "",
                mismatch_reason: str = "",
                matched_order_id: str | None = None,
                status: str = "PENDING",
                notify_telegram: bool = True,
                transaction_bound: bool = False,
            ) -> bool:
                nonlocal cancelled_order_with_money
                if reason_code == "CANCELLED_ORDER":
                    cancelled_order_with_money = str(matched_order_id or "")
                ok_u = _record_unmatched_tx_safe(
                    db,
                    tid_val,
                    amt_val,
                    desc_val,
                    reason_code=reason_code,
                    mismatch_reason=mismatch_reason,
                    matched_order_id=matched_order_id,
                    status=status,
                    notify_telegram=False,
                    trans_time=tx_time,
                    bank_name=tx_bank_name,
                    transaction_bound=True,
                )
                if not transaction_bound:
                    db.commit()
                    if ok_u and run_stats is not None:
                        run_stats["new_saved_count"] = int(run_stats.get("new_saved_count") or 0) + 1
                    if ok_u and notify_telegram:
                        _notify_committed_unmatched()
                return ok_u

            # TẦNG 4: Giao dịch quá 24h -> không tự duyệt đơn mới tránh khớp nhầm, nhưng VẪN lưu vào Lịch sử tiền vào với timestamp thật!
            if tx_time:
                diff_sec = (now_gmt7() - tx_time).total_seconds()
                if diff_sec > 86400:
                    inserted_old = _record_unmatched_with_stats(
                        s_trans_id,
                        amount,
                        raw_desc,
                        reason_code="OLD_UNMATCHED_TX",
                        mismatch_reason=(
                            f"Giao dịch phát sinh quá 24h ({tx_time.strftime('%d/%m/%Y %H:%M:%S')}) — đã lưu lịch sử để Admin đối soát"
                        ),
                        matched_order_id=None,
                        status="PENDING",
                        notify_telegram=False,
                    )
                    if skip_unmatched_db_ids is not None:
                        skip_unmatched_db_ids.add(s_trans_id)
                    if inserted_old:
                        logger.info("[Tier 4 History Log] tx=%s amount=%s recorded (>24h old: %sh)", s_trans_id, amount, int(diff_sec / 3600))
                    return

            clean_desc = clean_transaction_description(raw_desc)
            extracted_codes = extract_order_codes_from_description(raw_desc) if raw_desc else []
            matched_this_item = False
            already_paid_conflict_oid = None
            already_paid_status = None

            # Batch cart reconciliation (CART... / CARTB... / BND...) before single-order matching
            if hasattr(models.Order, "batch_code"):
                batch_candidates = [
                    c for c in extracted_codes if c.startswith(("CART", "BND"))
                ]

                if clean_desc:
                    pending_batch_vals = set()
                    for (bc_val,) in db.query(models.Order.batch_code).filter(
                        models.Order.status.in_(["PENDING", "PARTIAL_PAID", "EXPIRED"]),
                        models.Order.batch_code.isnot(None),
                    ).distinct().all():
                        if bc_val:
                            pending_batch_vals.add(str(bc_val).strip().upper())
                    if hasattr(models, "CartBatch"):
                        for (cb_val,) in db.query(models.CartBatch.batch_code).filter(
                            models.CartBatch.status.in_(["PENDING", "PARTIAL_PAID", "EXPIRED"])
                        ).all():
                            if cb_val:
                                pending_batch_vals.add(str(cb_val).strip().upper())
                    for bc_up in pending_batch_vals:
                        bc_clean = re.sub(r"[^A-Z0-9]", "", bc_up)
                        if bc_clean and bc_clean in clean_desc and bc_up not in batch_candidates:
                            batch_candidates.append(bc_up)

                for bc in batch_candidates:
                    all_batch_orders = db.query(models.Order).filter(
                        func.upper(models.Order.batch_code) == bc.upper(),
                    ).order_by(models.Order.order_id).with_for_update().populate_existing().all()
                    if not all_batch_orders:
                        continue
                    batch_orders = [
                        o for o in all_batch_orders
                        if str(o.status or "").strip().upper() in ("PENDING", "PARTIAL_PAID", "EXPIRED")
                    ]
                    if not batch_orders:
                        first_b = all_batch_orders[0]
                        if str(getattr(first_b, "bank_trans_id", "") or "").strip() != s_trans_id:
                            already_paid_conflict_oid = bc
                            already_paid_status = str(first_b.status or "PAID").upper()
                        continue

                    matched_this_item = True
                    # Gateway receipt time, when available, determines deadline;
                    # already EXPIRED database rows still require review.
                    received_ms = models.dt_to_unix_ms(min(tx_time, now_gmt7()) if tx_time else now_gmt7())
                    is_batch_expired = False
                    for bo in batch_orders:
                        exp_dt = bo.expires_at or (bo.created_at + timedelta(minutes=15) if bo.created_at else None)
                        exp_ms = models.dt_to_unix_ms(exp_dt) if exp_dt else None
                        if bo.status == "EXPIRED" or (bo.status == "PENDING" and exp_ms is not None and received_ms > exp_ms):
                            is_batch_expired = True
                            break

                    batch_total = sum(int(o.amount or 0) for o in batch_orders)
                    if is_batch_expired:
                        if not _claim_with_stats(s_trans_id, amount, raw_desc, bc):
                            processed_db_ids.add(s_trans_id)
                            KNOWN_PROCESSED_TRANSACTIONS.add(s_trans_id)
                            break
                        batch_oids = [o.order_id for o in batch_orders]
                        db.query(models.Order).filter(
                            models.Order.order_id.in_(batch_oids),
                            models.Order.status.in_(["PENDING", "PARTIAL_PAID", "EXPIRED"]),
                        ).update({
                            "status": "EXPIRED",
                            "partner_status": "LATE_PAYMENT_REVIEW",
                            "bank_trans_id": s_trans_id,
                        }, synchronize_session=False)
                        _record_unmatched_with_stats(
                            s_trans_id,
                            amount,
                            f"[LATE_EXPIRED #{bc}] {raw_desc[:450]}",
                            reason_code="EXPIRED_ORDER",
                            mismatch_reason=f"Đơn giỏ hàng #{bc} đã quá hạn thanh toán 15 phút (Nhận {amount:,}đ / Cần {batch_total:,}đ)",
                            matched_order_id=bc,
                            status="PENDING",
                            notify_telegram=False,
                            transaction_bound=True,
                        )
                        _commit_claimed()
                        try:
                            from services.telegram_bot import send_admin_order_alert
                            send_admin_order_alert(
                                bc,
                                "THANH TOÁN GIỎ HÀNG QUÁ HẠN 15 PHÚT",
                                f"Nhận: {amount:,}đ / {batch_total:,}đ | Số đơn: {len(batch_orders)} | GD: {s_trans_id}",
                            )
                        except Exception:
                            pass
                        break

                    # High #10: Accumulate partial payments on cart batch across transfers
                    lead_extra = _parse_extra_dict(batch_orders[0])
                    prev_batch_tx_ids = [str(x) for x in (lead_extra.get("batch_partial_tx_ids") or [])]
                    if s_trans_id in prev_batch_tx_ids:
                        processed_db_ids.add(s_trans_id)
                        KNOWN_PROCESSED_TRANSACTIONS.add(s_trans_id)
                        break
                    prev_batch_paid = int(lead_extra.get("batch_partial_paid_total") or 0)
                    cumulative_batch_paid = prev_batch_paid + amount

                    if cumulative_batch_paid >= batch_total:
                        # Critical #1: Atomically claim tx before marking batch PAID (blocks 1-pays-N)
                        if not _claim_with_stats(s_trans_id, amount, raw_desc, bc):
                            processed_db_ids.add(s_trans_id)
                            KNOWN_PROCESSED_TRANSACTIONS.add(s_trans_id)
                            break

                        paid_dt_batch = now_gmt7()
                        batch_oids = [o.order_id for o in batch_orders]
                        # Critical #16: Keep is_notified=False until AFTER notify_payment_success()
                        affected_batch = db.query(models.Order).filter(
                            models.Order.order_id.in_(batch_oids),
                            models.Order.status.in_(["PENDING", "PARTIAL_PAID"]),
                            or_(models.Order.is_notified == False, models.Order.is_notified.is_(None))
                        ).update({
                            "status": "PAID",
                            "bank_trans_id": s_trans_id,
                            "paid_at": paid_dt_batch,
                        }, synchronize_session=False)
                        if affected_batch != len(batch_oids):
                            # Don't partially mark a basket paid. Preserve the real
                            # credit for review, including when order state changed.
                            db.rollback()
                            if _claim_with_stats(s_trans_id, amount, raw_desc, bc):
                                _record_unmatched_with_stats(
                                    s_trans_id, amount, raw_desc, reason_code="ORDER_STATE_CHANGED",
                                    mismatch_reason=f"Giỏ #{bc} thay đổi trạng thái trước khi đối soát. Cần xử lý thủ công.",
                                    matched_order_id=bc, status="PENDING", notify_telegram=False, transaction_bound=True,
                                )
                                _commit_claimed()
                                _notify_committed_unmatched()
                            break
                        if hasattr(models, "CartBatch"):
                            cb_row = db.get(models.CartBatch, bc.upper())
                            if cb_row is not None:
                                cb_row.status = "PAID"
                                cb_row.paid_at = cb_row.paid_at or paid_dt_batch
                        if prev_batch_tx_ids:
                            db.query(models.UnmatchedTransaction).filter(
                                models.UnmatchedTransaction.trans_id.in_(prev_batch_tx_ids),
                                models.UnmatchedTransaction.matched_order_id == bc,
                                models.UnmatchedTransaction.reason_code == "UNDERPAID",
                                models.UnmatchedTransaction.status == "PENDING",
                            ).update({"status": "MATCHED"}, synchronize_session=False)
                        db.flush()
                        db.expire_all()
                        for child_id in batch_oids:
                            child = db.get(models.Order, child_id)
                            child.set_extra("batch_partial_paid_total", cumulative_batch_paid)
                            child.set_extra("batch_partial_tx_ids", prev_batch_tx_ids + [s_trans_id])
                        _commit_claimed()

                        if affected_batch > 0:
                            _invalidate_leaderboard_cache_safe()
                            an_fn, tt_fn, notify_fn = _resolve_partner_and_notify_fns()
                            confirmed_oids = []
                            for bo_oid in batch_oids:
                                fresh_order = db.get(models.Order, bo_oid)
                                if not fresh_order or fresh_order.status != "PAID" or fresh_order.bank_trans_id != s_trans_id:
                                    continue
                                if hasattr(models, "mark_gift_ready_by_order"):
                                    try:
                                        if models.mark_gift_ready_by_order(db, bo_oid):
                                            fresh_order = db.get(models.Order, bo_oid) or fresh_order
                                            if str(getattr(fresh_order, "partner_status", "") or "").upper() != "GIFT_READY":
                                                fresh_order.partner_status = "GIFT_READY"
                                    except Exception:
                                        db.rollback()
                                        fresh_order = db.get(models.Order, bo_oid) or fresh_order
                                fresh_order.set_extra("batch_partial_paid_total", cumulative_batch_paid)
                                fresh_order.set_extra("batch_partial_tx_ids", prev_batch_tx_ids + [s_trans_id])
                                matched_order_ids.append(bo_oid)
                                confirmed_oids.append(bo_oid)
                                order_dict = fresh_order.to_dict()
                                order_dict["is_notified"] = False
                                order_dict["telegram_paid_notified"] = False
                                try:
                                    notify_fn(order_dict, s_trans_id)
                                except Exception as notify_err:
                                    logger.warning("[batch notify_payment_success Error] #%s: %s", bo_oid, notify_err)
                                fresh_order.is_notified = True
                            db.commit()
                            try:
                                if confirmed_oids:
                                    first_bo = db.get(models.Order, confirmed_oids[0])
                                    if first_bo is not None:
                                        from services.telegram_customer_service import notify_customer_order_status
                                        notify_customer_order_status({
                                            "order_id": bc,
                                            "zalo": first_bo.zalo or "",
                                            "package_name": f"Giỏ hàng {len(confirmed_oids)} dịch vụ",
                                            "amount": batch_total,
                                            "customer_tg_chat_id": first_bo.get_extra("customer_tg_chat_id") if hasattr(first_bo, "get_extra") else "",
                                        }, "PAID", db=db)
                            except Exception as cust_notify_err:
                                logger.warning("[batch notify_customer_order_status Error] #%s: %s", bc, cust_notify_err)
                            db.expire_all()
                            KNOWN_PROCESSED_TRANSACTIONS.add(s_trans_id)
                            processed_db_ids.add(s_trans_id)
                            logger.info("[BANK_INCOMING_TX] tx=%s amount=%s status=MATCHED_CART order=%s", s_trans_id, amount, bc)
                            if confirmed_oids:
                                for bo_oid in confirmed_oids:
                                    child_order = db.get(models.Order, bo_oid)
                                    if child_order:
                                        _award_affiliate_commission_safe(db, child_order)
                                db.expire_all()
                                rem_budget = float(deadline_ts) - time.monotonic()
                                if rem_budget >= 1.5:
                                    try:
                                        if _has_bundle_order_maps(db, bc):
                                            from services.bundle_service import dispatch_bundle_children
                                            dispatch_bundle_children(bc, db=db, force=False)
                                        else:
                                            from services.fulfillment import fulfill_cart_batch
                                            fulfill_cart_batch(
                                                bc,
                                                force=False,
                                                resolve_uid_remote=True,
                                                autonhanh_fn=an_fn,
                                                tangtim_fn=tt_fn,
                                                notify_fail=True,
                                                overall_timeout=min(9.5, max(1.0, rem_budget - 0.5)),
                                            )
                                    except Exception as batch_fulfill_err:
                                        logger.warning("[batch fulfill Error] #%s: %s", bc, batch_fulfill_err)
                                    try:
                                        db.expire_all()
                                    except Exception:
                                        pass
                        else:
                            KNOWN_PROCESSED_TRANSACTIONS.add(s_trans_id)
                            processed_db_ids.add(s_trans_id)
                        break

                    elif 0 < cumulative_batch_paid < batch_total:
                        # Claim tx atomically so same partial tx never spams or double-counts
                        if not _claim_with_stats(s_trans_id, amount, raw_desc, bc):
                            processed_db_ids.add(s_trans_id)
                            KNOWN_PROCESSED_TRANSACTIONS.add(s_trans_id)
                            break
                        updated_tx_ids = prev_batch_tx_ids + [s_trans_id]
                        now_dt_b = now_gmt7()
                        updated_count = 0
                        for bo in batch_orders:
                            fresh_bo = db.get(models.Order, bo.order_id)
                            if not fresh_bo or fresh_bo.status not in ("PENDING", "PARTIAL_PAID"):
                                continue
                            ex = _parse_extra_dict(fresh_bo)
                            ex["batch_partial_paid_total"] = cumulative_batch_paid
                            ex["batch_partial_tx_ids"] = updated_tx_ids
                            res_u = db.query(models.Order).filter(
                                models.Order.order_id == fresh_bo.order_id,
                                models.Order.status.in_(["PENDING", "PARTIAL_PAID"]),
                            ).update({
                                "status": "PARTIAL_PAID",
                                "bank_trans_id": s_trans_id,
                                "paid_at": fresh_bo.paid_at or now_dt_b,
                                "extra_data": json.dumps(ex),
                            }, synchronize_session=False)
                            if res_u == 1:
                                updated_count += 1
                        if updated_count != len(batch_orders):
                            db.rollback()
                            if _claim_with_stats(s_trans_id, amount, raw_desc, bc):
                                _record_unmatched_with_stats(
                                    s_trans_id, amount, raw_desc, reason_code="ORDER_STATE_CHANGED",
                                    mismatch_reason=f"Giỏ #{bc} thay đổi trạng thái trước khi cộng dồn. Cần đối soát.",
                                    matched_order_id=bc, status="PENDING", notify_telegram=False, transaction_bound=True,
                                )
                                _commit_claimed()
                                _notify_committed_unmatched()
                            break
                        if hasattr(models, "CartBatch"):
                            cb_partial = db.get(models.CartBatch, bc.upper())
                            if cb_partial is not None and cb_partial.status in ("PENDING", "PARTIAL_PAID"):
                                cb_partial.status = "PARTIAL_PAID"
                        rem_batch = max(0, batch_total - cumulative_batch_paid)
                        _record_unmatched_with_stats(
                            s_trans_id,
                            amount,
                            raw_desc,
                            reason_code="UNDERPAID",
                            mismatch_reason=f"Chuyển thiếu {rem_batch:,}đ cho giỏ hàng #{bc} (Đã nhận {cumulative_batch_paid:,}đ / Cần {batch_total:,}đ)",
                            matched_order_id=bc,
                            status="PENDING",
                            notify_telegram=False,
                            transaction_bound=True,
                        )
                        _commit_claimed()
                        if updated_count > 0:
                            from services.telegram_bot import send_telegram_msg, _send_msg_with_optional_markup
                            kb = None
                            try:
                                from services.telegram_admin_bot import build_unmatched_alert_keyboard
                                kb = build_unmatched_alert_keyboard(s_trans_id)
                            except Exception:
                                kb = None
                            _send_msg_with_optional_markup(
                                send_telegram_msg,
                                f"⚠️ <b>[CẢNH BÁO CHUYỂN THIẾU TIỀN GIỎ HÀNG #{html.escape(bc)}]</b>\n"
                                f"• Số tiền cần chuyển: <b>{batch_total:,}đ</b>\n"
                                f"• Giao dịch này: <b>{amount:,}đ</b>\n"
                                f"• Tổng ĐÃ nhận (cộng dồn): <b>{cumulative_batch_paid:,}đ</b> (Còn thiếu: {rem_batch:,}đ)\n"
                                f"• Mã giao dịch: <code>{html.escape(s_trans_id)}</code>",
                                reply_markup=kb,
                            )
                        logger.info("[BANK_INCOMING_TX] tx=%s amount=%s status=UNDERPAID_CART order=%s", s_trans_id, amount, bc)
                        break

            if matched_this_item:
                return

            single_candidates = list(active_order_ids)
            db_lookup_codes = []
            for ext_c in extracted_codes:
                if ext_c.startswith(("CART", "NAP", "GOP")):
                    continue
                if ext_c not in active_oid_set:
                    db_lookup_codes.append(ext_c.upper())
            if db_lookup_codes:
                for (old_oid,) in db.query(models.Order.order_id).filter(
                    func.upper(models.Order.order_id).in_(db_lookup_codes)
                ).all():
                    if old_oid and old_oid not in single_candidates:
                        single_candidates.append(old_oid)

            for candidate_oid in single_candidates:
                order = db.get(models.Order, candidate_oid)
                if not order:
                    continue
                oid = order.order_id.upper()
                clean_oid = re.sub(r'[^A-Z0-9]', '', oid)

                # TẦNG 3 & High #10: Strictly skip orders already PAID/DISPATCHING/PROCESSING/COMPLETED or notified
                cur_order_status = str(order.status or "").strip().upper()
                if (
                    cur_order_status not in ("PENDING", "EXPIRED", "PARTIAL_PAID")
                    or getattr(order, "is_notified", False) is True
                ):
                    if ((oid in extracted_codes) or (clean_oid in extracted_codes) or (clean_oid and clean_oid in clean_desc)) and str(getattr(order, "bank_trans_id", "") or "").strip() != s_trans_id:
                        already_paid_conflict_oid = oid
                        already_paid_status = cur_order_status
                    logger.info(
                        f"[Tier 3 Order Check] Đơn #{oid} đã được xử lý trước đó "
                        f"(status={order.status}, is_notified={getattr(order, 'is_notified', False)}). Bỏ qua."
                    )
                    continue

                is_matched = bool(
                    (oid in extracted_codes)
                    or (clean_oid in extracted_codes)
                    or (oid in clean_desc)
                    or (clean_oid in clean_desc)
                )

                if is_matched:
                    # Serialize different transfers targeting this order before
                    # reading partial-paid totals. Don't lock unrelated orders.
                    order = db.query(models.Order).filter(models.Order.order_id == candidate_oid).with_for_update().populate_existing().first()
                    if not order:
                        continue
                    cur_order_status = str(order.status or "").strip().upper()
                    if cur_order_status not in ("PENDING", "EXPIRED", "PARTIAL_PAID") or getattr(order, "is_notified", False):
                        already_paid_conflict_oid = oid
                        already_paid_status = cur_order_status
                        continue
                    matched_this_item = True
                    expected_amount = int(order.amount or 0)

                    now_dt = now_gmt7()
                    exp_dt = order.expires_at or (order.created_at + timedelta(minutes=15) if order.created_at else None)
                    exp_ms = models.dt_to_unix_ms(exp_dt) if exp_dt else None
                    is_order_expired = (
                        cur_order_status == "EXPIRED"
                        or (cur_order_status == "PENDING" and exp_ms is not None and models.dt_to_unix_ms(min(tx_time, now_dt) if tx_time else now_dt) > exp_ms)
                    )

                    if is_order_expired:
                        # Late payment after 15m expiry: claim tx atomically, DO NOT auto-activate; flag for admin review/refund
                        if not _claim_with_stats(s_trans_id, amount, raw_desc, oid):
                            processed_db_ids.add(s_trans_id)
                            KNOWN_PROCESSED_TRANSACTIONS.add(s_trans_id)
                            break

                        db.query(models.Order).filter(
                            models.Order.order_id == oid,
                            models.Order.status.in_(["PENDING", "EXPIRED", "PARTIAL_PAID"]),
                        ).update({
                            "status": "EXPIRED",
                            "partner_status": "LATE_PAYMENT_REVIEW",
                            "bank_trans_id": s_trans_id,
                        }, synchronize_session=False)
                        _record_unmatched_with_stats(
                            s_trans_id,
                            amount,
                            f"[LATE_EXPIRED #{oid}] {raw_desc[:450]}",
                            reason_code="EXPIRED_ORDER",
                            mismatch_reason=f"Đơn #{oid} đã quá hạn thanh toán 15 phút (Nhận {amount:,}đ / Cần {expected_amount:,}đ)",
                            matched_order_id=oid,
                            status="PENDING",
                            notify_telegram=False,
                            transaction_bound=True,
                        )
                        _commit_claimed()

                        from services.telegram_bot import send_telegram_msg, _send_msg_with_optional_markup
                        kb_late = None
                        try:
                            from services.telegram_admin_bot import build_unmatched_alert_keyboard
                            kb_late = build_unmatched_alert_keyboard(s_trans_id)
                        except Exception:
                            kb_late = None
                        _send_msg_with_optional_markup(
                            send_telegram_msg,
                            f"⚠️ <b>[THANH TOÁN QUÁ HẠN 15 PHÚT - CẦN ADMIN KIỂM TRA/HOÀN TIỀN]</b>\n"
                            f"━━━━━━━━━━━━━━━━━━\n"
                            f"• Mã đơn: <b>#{html.escape(oid)}</b> (Đã EXPIRED)\n"
                            f"• Dịch vụ: <b>{html.escape(str(order.package_name or order.service_type or 'N/A'))}</b>\n"
                            f"• Số tiền nhận: <b>{amount:,}đ</b> (Đơn: {expected_amount:,}đ)\n"
                            f"• Số Zalo khách: <code>{html.escape(str(order.zalo or 'Không có'))}</code>\n"
                            f"• Mã giao dịch: <code>{html.escape(s_trans_id)}</code>\n"
                            f"━━━━━━━━━━━━━━━━━━\n"
                            f"🛑 Hệ thống KHÔNG tự kích hoạt đơn quá hạn. Vui lòng kiểm tra & hoàn tiền/xử lý thủ công!",
                            reply_markup=kb_late,
                        )
                        try:
                            from services.telegram_bot import send_admin_order_alert
                            send_admin_order_alert(
                                oid,
                                "THANH TOÁN QUÁ HẠN 15 PHÚT",
                                f"Nhận: {amount:,}đ | Zalo: {order.zalo or 'N/A'} | GD: {s_trans_id}",
                                target=str(order.code or order.username or order.uid or order.target or order.link or "").strip(),
                                ip=str(getattr(order, "ip_address", None) or (order.get_extra("ip") if hasattr(order, "get_extra") else None) or "").strip(),
                            )
                        except Exception:
                            pass
                        logger.info("[BANK_INCOMING_TX] tx=%s amount=%s status=EXPIRED_ORDER order=%s", s_trans_id, amount, oid)
                        # Critical #1: Never allow one transaction to fall through to other orders
                        break

                    # High #10: Accumulate partial payments across multiple transfers for the same order
                    extra_dict = _parse_extra_dict(order)
                    prev_partial_tx_ids = [str(x) for x in (extra_dict.get("partial_tx_ids") or [])]
                    if s_trans_id in prev_partial_tx_ids:
                        processed_db_ids.add(s_trans_id)
                        KNOWN_PROCESSED_TRANSACTIONS.add(s_trans_id)
                        break

                    prev_paid_total = int(extra_dict.get("partial_paid_total") or 0)
                    prev_payments = list(extra_dict.get("partial_payments") or [])
                    cumulative_paid = prev_paid_total + amount

                    if cumulative_paid >= expected_amount:
                        # Critical #1: Atomically claim transaction BEFORE marking order PAID (blocks 1-pays-N)
                        if not _claim_with_stats(s_trans_id, amount, raw_desc, oid):
                            processed_db_ids.add(s_trans_id)
                            KNOWN_PROCESSED_TRANSACTIONS.add(s_trans_id)
                            break

                        extra_dict["partial_paid_total"] = cumulative_paid
                        extra_dict["partial_tx_ids"] = prev_partial_tx_ids + [s_trans_id]
                        extra_dict["partial_payments"] = prev_payments + [{
                            "trans_id": s_trans_id,
                            "amount": amount,
                            "at": now_dt.isoformat(),
                        }]

                        # Full payment - Atomic update (ONLY when PENDING/PARTIAL_PAID and not yet notified).
                        # Critical #16: Keep is_notified=False here so notify_payment_success() runs BEFORE is_notified=True!
                        affected = db.query(models.Order).filter(
                            models.Order.order_id == oid,
                            models.Order.status.in_(["PENDING", "PARTIAL_PAID"]),
                            or_(models.Order.is_notified == False, models.Order.is_notified.is_(None))
                        ).update({
                            "status": "PAID",
                            "bank_trans_id": s_trans_id,
                            "paid_at": now_dt,
                            "extra_data": json.dumps(extra_dict),
                        }, synchronize_session=False)
                        if affected != 1:
                            db.expire_all()
                            fresh = db.get(models.Order, oid)
                            fresh_status = str(getattr(fresh, "status", "") or "").strip().upper()
                            _record_unmatched_with_stats(
                                s_trans_id, amount, raw_desc,
                                reason_code="CANCELLED_ORDER" if fresh_status in ("CANCELLED", "CANCELED") else "ORDER_STATE_CHANGED",
                                mismatch_reason=f"Đã nhận tiền nhưng đơn #{oid} chuyển sang trạng thái {fresh_status or 'UNKNOWN'} trước khi đối soát. Cần xử lý thủ công.",
                                matched_order_id=oid, status="PENDING", notify_telegram=False, transaction_bound=True,
                            )
                        elif prev_partial_tx_ids:
                            # Close only earlier partial credits for this exact
                            # order now that their cumulative total has settled.
                            db.query(models.UnmatchedTransaction).filter(
                                models.UnmatchedTransaction.trans_id.in_(prev_partial_tx_ids),
                                models.UnmatchedTransaction.matched_order_id == oid,
                                models.UnmatchedTransaction.reason_code == "UNDERPAID",
                                models.UnmatchedTransaction.status == "PENDING",
                            ).update({"status": "MATCHED"}, synchronize_session=False)
                        _commit_claimed()
                        if affected == 1:
                            _invalidate_leaderboard_cache_safe()
                            matched_order_ids.append(oid)
                            order = db.get(models.Order, oid)
                            if order:
                                # Immediately unlock Gift 3D links BEFORE partner API calls
                                if _is_gift_pending_order(db, order):
                                    if str(getattr(order, "partner_status", "") or "").upper() != "GIFT_READY":
                                        order.partner_status = "GIFT_READY"
                                        db.commit()
                                _award_affiliate_commission_safe(db, order)
                                logger.info("[BANK_INCOMING_TX] tx=%s amount=%s status=MATCHED_ORDER order=%s", s_trans_id, amount, oid)
                                # Critical #16: Notify Telegram first, then mark is_notified=True, then fulfill
                                _fulfill_paid_order(db, order, s_trans_id, deadline_ts=deadline_ts)
                        else:
                            _notify_committed_unmatched()

                        KNOWN_PROCESSED_TRANSACTIONS.add(s_trans_id)
                        processed_db_ids.add(s_trans_id)
                        # Critical #1: Immediately break so 1 transfer can NEVER pay multiple orders
                        break

                    elif 0 < cumulative_paid < expected_amount:
                        # High #10: Atomically claim partial tx so it never spams alerts or double-counts
                        if not _claim_with_stats(s_trans_id, amount, raw_desc, oid):
                            processed_db_ids.add(s_trans_id)
                            KNOWN_PROCESSED_TRANSACTIONS.add(s_trans_id)
                            break
                        extra_dict["partial_paid_total"] = cumulative_paid
                        extra_dict["partial_tx_ids"] = prev_partial_tx_ids + [s_trans_id]
                        extra_dict["partial_payments"] = prev_payments + [{
                            "trans_id": s_trans_id,
                            "amount": amount,
                            "at": now_dt.isoformat(),
                        }]

                        # High #10: FORBID downgrading PAID/DISPATCHING/PROCESSING/COMPLETED back to PARTIAL_PAID
                        affected_partial = db.query(models.Order).filter(
                            models.Order.order_id == oid,
                            models.Order.status.in_(["PENDING", "PARTIAL_PAID"]),
                        ).update({
                            "status": "PARTIAL_PAID",
                            "bank_trans_id": s_trans_id,
                            "paid_at": order.paid_at or now_dt,
                            "extra_data": json.dumps(extra_dict),
                        }, synchronize_session=False)
                        db.expire_all()
                        remaining_amt = max(0, expected_amount - cumulative_paid)
                        current_partial_order = db.get(models.Order, oid) if affected_partial != 1 else None
                        current_partial_status = str(getattr(current_partial_order, "status", "") or "").strip().upper()
                        _record_unmatched_with_stats(
                            s_trans_id,
                            amount,
                            raw_desc,
                            reason_code=(
                                "UNDERPAID" if affected_partial == 1 else
                                ("CANCELLED_ORDER" if current_partial_status in ("CANCELLED", "CANCELED") else "ORDER_STATE_CHANGED")
                            ),
                            mismatch_reason=(
                                f"Chuyển thiếu {remaining_amt:,}đ cho đơn #{oid} (Đã nhận {cumulative_paid:,}đ / Cần {expected_amount:,}đ)"
                                if affected_partial == 1 else
                                f"Đã nhận tiền nhưng đơn #{oid} chuyển sang trạng thái {current_partial_status or 'UNKNOWN'} trước khi đối soát. Cần xử lý thủ công."
                            ),
                            matched_order_id=oid,
                            status="PENDING",
                            notify_telegram=False,
                            transaction_bound=True,
                        )
                        _commit_claimed()
                        if affected_partial != 1:
                            _notify_committed_unmatched()

                        if affected_partial == 1:
                            order = db.get(models.Order, oid)
                            if order:
                                from services.telegram_bot import send_telegram_msg, _send_msg_with_optional_markup
                                kb_partial = None
                                try:
                                    from services.telegram_admin_bot import build_order_alert_keyboard
                                    kb_partial = build_order_alert_keyboard(oid, getattr(order, "service_type", ""), status="PARTIAL_PAID")
                                except Exception:
                                    kb_partial = None
                                _send_msg_with_optional_markup(
                                    send_telegram_msg,
                                    f"⚠️ <b>[CẢNH BÁO CHUYỂN THIẾU TIỀN]</b>\n"
                                    f"━━━━━━━━━━━━━━━━━━\n"
                                    f"• Mã đơn: <b>#{html.escape(oid)}</b>\n"
                                    f"• Dịch vụ: <b>{html.escape(str(order.package_name or order.service_type or 'N/A'))}</b>\n"
                                    f"• Số tiền cần chuyển: <b>{expected_amount:,}đ</b>\n"
                                    f"• Giao dịch này: <b>{amount:,}đ</b>\n"
                                    f"• Tổng ĐÃ chuyển (cộng dồn): <b>{cumulative_paid:,}đ</b> (Còn thiếu: {remaining_amt:,}đ)\n"
                                    f"• Số Zalo khách: <code>{html.escape(str(order.zalo or 'Không có'))}</code>\n"
                                    f"• Mã giao dịch: <code>{html.escape(s_trans_id)}</code>\n"
                                    f"• Nội dung: <i>{html.escape(raw_desc[:200])}</i>\n"
                                    f"━━━━━━━━━━━━━━━━━━\n"
                                    f"👉 Khách chuyển thêm <b>{remaining_amt:,}đ</b> cùng mã đơn để hệ thống tự cộng dồn và duyệt!",
                                    reply_markup=kb_partial,
                                )
                        logger.info("[BANK_INCOMING_TX] tx=%s amount=%s status=UNDERPAID_ORDER order=%s", s_trans_id, amount, oid)
                        # Critical #1: Immediately break so 1 partial transfer cannot match other orders
                        break

            # Telegram Shop Wallet VietQR deposit (NAP<CODE>) automatic reconciliation
            if not matched_this_item and amount > 0 and "NAP" in clean_desc:
                try:
                    from services.tg_shop_wallet_service import reconcile_vietqr_wallet_deposit
                    nap_res = reconcile_vietqr_wallet_deposit(
                        db,
                        raw_desc=raw_desc,
                        amount_vnd=amount,
                        gateway_tx_id=s_trans_id,
                        clean_desc=clean_desc,
                    )
                    if nap_res.get("error"):
                        raise RuntimeError("Wallet reconciliation did not commit; retry required")
                    if nap_res.get("matched"):
                        matched_this_item = True
                        KNOWN_PROCESSED_TRANSACTIONS.add(s_trans_id)
                        processed_db_ids.add(s_trans_id)
                        if not nap_res.get("already_processed") and run_stats is not None:
                            run_stats["new_saved_count"] = int(run_stats.get("new_saved_count") or 0) + 1
                        if not nap_res.get("already_processed") and nap_res.get("tx_code"):
                            matched_order_ids.append(nap_res["tx_code"])
                            logger.info("[BANK_INCOMING_TX] tx=%s amount=%s status=MATCHED_NAP order=%s", s_trans_id, amount, nap_res.get("tx_code"))
                except Exception as nap_exc:
                    try:
                        db.rollback()
                    except Exception:
                        pass
                    logger.warning("[bank tg_wallet nap hook warning] %s", nap_exc)
                    raise

            # Group PoolPot (GOP<CODE>) automatic multi-contributor matching
            if not matched_this_item and amount > 0 and "GOP" in str(raw_desc or "").upper():
                try:
                    from routes.viral_vip_tools import process_pool_pot_bank_tx
                    pool_res = process_pool_pot_bank_tx(db, s_trans_id, amount, raw_desc)
                    if pool_res.get("matched"):
                        matched_this_item = True
                        if pool_res.get("triggered_order_code"):
                            matched_order_ids.append(pool_res["triggered_order_code"])
                            _invalidate_leaderboard_cache_safe()
                        logger.info("[BANK_INCOMING_TX] tx=%s amount=%s status=MATCHED_GOP", s_trans_id, amount)
                except Exception as pool_exc:
                    try:
                        db.rollback()
                    except Exception:
                        pass
                    logger.warning("[bank pool_pot hook warning] %s", pool_exc)
                    raise

            if not matched_this_item and amount > 0:
                if already_paid_conflict_oid:
                    if already_paid_status in ("CANCELLED", "CANCELED"):
                        r_code = "CANCELLED_ORDER"
                        r_msg = f"Đã nhận tiền cho đơn #{already_paid_conflict_oid} đã hủy. Cần kiểm tra và hoàn tiền thủ công."
                    else:
                        r_code = "ALREADY_PAID_ORDER"
                        r_msg = f"Đơn #{already_paid_conflict_oid} đã được thanh toán trước đó ({already_paid_status or 'PAID'})"
                    m_oid = already_paid_conflict_oid
                elif extracted_codes:
                    r_code = "WRONG_ORDER_CODE"
                    r_msg = f"Không tìm thấy đơn hàng khớp mã {', '.join('#' + c for c in extracted_codes[:3])}"
                    m_oid = None
                else:
                    r_code = "MISSING_ORDER_CODE"
                    r_msg = "Nội dung chuyển khoản trống hoặc không chứa mã đơn hàng hợp lệ" if not clean_desc else "Nội dung chuyển khoản không chứa mã đơn hàng hợp lệ"
                    m_oid = None
                inserted_unmatched = _record_unmatched_with_stats(
                    s_trans_id,
                    amount,
                    raw_desc,
                    reason_code=r_code,
                    mismatch_reason=r_msg,
                    matched_order_id=m_oid,
                    status="PENDING",
                    notify_telegram=True,
                )
                if skip_unmatched_db_ids is not None and r_code == "MISSING_ORDER_CODE":
                    skip_unmatched_db_ids.add(s_trans_id)
                if inserted_unmatched:
                    logger.info("[BANK_INCOMING_TX] tx=%s amount=%s status=UNMATCHED reason=%s", s_trans_id, amount, r_code)


def _detect_bank_api_payload_error(data) -> str:
    """Detect explicit API errors returned inside HTTP 200 JSON responses (without breaking Casso `error: 0`)."""
    if isinstance(data, list):
        return ""
    if not isinstance(data, dict):
        return "API Ngân hàng trả về định dạng JSON không hợp lệ."

    if data.get("success") is False:
        return str(data.get("msg") or data.get("message") or data.get("error") or "API Ngân hàng báo thất bại (success=false).")
    st_val = data.get("status")
    if isinstance(st_val, bool) and st_val is False:
        return str(data.get("msg") or data.get("message") or data.get("error") or "API Ngân hàng báo thất bại (status=false).")
    if isinstance(st_val, str) and st_val.strip().lower() in ("error", "fail", "failed", "false", "unauthorized", "invalid", "expired", "401", "403"):
        return str(data.get("msg") or data.get("message") or data.get("error") or f"API Ngân hàng trả lỗi (status={st_val}).")
    if isinstance(st_val, int) and st_val >= 400:
        return str(data.get("msg") or data.get("message") or data.get("error") or f"API Ngân hàng trả mã lỗi {st_val}.")
    code_val = data.get("code")
    if isinstance(code_val, int) and code_val >= 400:
        return str(data.get("msg") or data.get("message") or data.get("error") or f"API Ngân hàng trả mã lỗi {code_val}.")
    err_val = data.get("error")
    if err_val not in (None, False, 0, "0", ""):
        return str(data.get("msg") or data.get("message") or err_val or "API Ngân hàng trả lỗi.")
    return ""


def _extract_bank_api_items_and_meta(data) -> tuple[list, dict]:
    """Extract normalized transaction list and optional pagination metadata across ThueAPIBank/SePay/Casso/Web2M."""
    meta = {
        "has_more": False,
        "next_url": "",
        "total_pages": None,
        "current_page": None,
        "recognized_envelope": False,
    }
    if isinstance(data, list):
        meta["recognized_envelope"] = True
        return [x for x in data if isinstance(x, dict)], meta
    if not isinstance(data, dict):
        return [], meta

    raw_items = None
    for key in ("data", "transactions", "records", "items", "history", "result"):
        if key in data:
            val = data.get(key)
            if isinstance(val, list):
                raw_items = val
                meta["recognized_envelope"] = True
                break
            if isinstance(val, dict):
                for sub_k in ("records", "transactions", "items", "data", "rows", "list"):
                    if sub_k in val and isinstance(val.get(sub_k), list):
                        raw_items = val.get(sub_k)
                        meta["recognized_envelope"] = True
                        for pg_k in ("totalPages", "total_pages", "last_page"):
                            if val.get(pg_k) is not None:
                                try:
                                    meta["total_pages"] = int(val.get(pg_k))
                                except (TypeError, ValueError):
                                    pass
                        for cur_k in ("page", "current_page"):
                            if val.get(cur_k) is not None:
                                try:
                                    meta["current_page"] = int(val.get(cur_k))
                                except (TypeError, ValueError):
                                    pass
                        meta["next_url"] = str(val.get("next_page_url") or val.get("next") or "").strip()
                        if val.get("has_more") is True or val.get("hasMore") is True:
                            meta["has_more"] = True
                        break
                if raw_items is None:
                    # Legacy dict-keyed transaction map (e.g. {"data": {"tx1": {...}, ...}})
                    dict_vals = [v for v in val.values() if isinstance(v, dict)]
                    if dict_vals or not val:
                        raw_items = dict_vals
                        meta["recognized_envelope"] = True
                if raw_items is not None:
                    break

    for pg_k in ("totalPages", "total_pages", "last_page"):
        if meta["total_pages"] is None and data.get(pg_k) is not None:
            try:
                meta["total_pages"] = int(data.get(pg_k))
            except (TypeError, ValueError):
                pass
    for cur_k in ("page", "current_page"):
        if meta["current_page"] is None and data.get(cur_k) is not None:
            try:
                meta["current_page"] = int(data.get(cur_k))
            except (TypeError, ValueError):
                pass
    if not meta["next_url"]:
        meta["next_url"] = str(data.get("next_page_url") or data.get("next") or "").strip()
    if data.get("has_more") is True or data.get("hasMore") is True:
        meta["has_more"] = True

    if raw_items is None:
        return [], meta

    clean_items = [x for x in raw_items if isinstance(x, dict)]
    if meta["next_url"]:
        meta["has_more"] = True
    elif meta["total_pages"] is not None and meta["current_page"] is not None:
        if meta["current_page"] < meta["total_pages"]:
            meta["has_more"] = True
    return clean_items, meta


def _resolve_bank_sync_request(
    cfg: dict,
    api_token: str,
    *,
    from_dt: datetime,
    to_dt: datetime,
    page: int = 1,
    limit: int = 100,
) -> tuple[str, dict | None, dict | None]:
    """Build target (url, params, headers) for ThueAPIBank (default) or configured SePay/Casso/Web2M endpoint."""
    from services.partner_http import clean_secret_value

    pay_cfg = cfg.get("payment", {}) if isinstance(cfg, dict) and isinstance(cfg.get("payment"), dict) else {}
    tapi = pay_cfg.get("thueapibank", {}) if isinstance(pay_cfg.get("thueapibank"), dict) else {}

    provider = str(
        pay_cfg.get("bank_api_provider")
        or tapi.get("provider")
        or os.environ.get("BANK_API_PROVIDER")
        or ""
    ).strip().lower()
    raw_custom_url = clean_secret_value(
        pay_cfg.get("bank_api_url")
        or tapi.get("api_url")
        or tapi.get("url")
        or os.environ.get("BANK_API_URL")
        or ""
    )

    if raw_custom_url:
        eff_url = raw_custom_url.replace("{token}", api_token).replace("{api_key}", api_token)
        low_u = eff_url.lower()
        if provider == "casso" or "casso.vn" in low_u:
            return (
                eff_url,
                {
                    "fromDate": from_dt.strftime("%Y-%m-%d"),
                    "toDate": to_dt.strftime("%Y-%m-%d"),
                    "page": page,
                    "pageSize": limit,
                    "sort": "DESC",
                },
                {"Authorization": f"Apikey {api_token}"},
            )
        if provider == "sepay" or "sepay.vn" in low_u:
            return (
                eff_url,
                {
                    "transaction_date_min": from_dt.strftime("%Y-%m-%d %H:%M:%S"),
                    "transaction_date_max": to_dt.strftime("%Y-%m-%d %H:%M:%S"),
                    "limit": limit,
                    "offset": max(0, (page - 1) * limit),
                },
                {"Authorization": f"Bearer {api_token}"},
            )
        return (
            eff_url,
            {
                "from_date": from_dt.strftime("%Y-%m-%d"),
                "to_date": to_dt.strftime("%Y-%m-%d"),
                "page": page,
                "limit": limit,
                "sort": "DESC",
            },
            None,
        )

    base_url = f"https://thueapibank.vn/historyapizalopay/{api_token}"
    if page <= 1:
        return base_url, None, None
    return (
        base_url,
        {
            "from_date": from_dt.strftime("%Y-%m-%d"),
            "to_date": to_dt.strftime("%Y-%m-%d"),
            "page": page,
            "limit": limit,
            "sort": "DESC",
        },
        None,
    )


def _all_page_ids_already_known(items: list) -> bool:
    """Return True iff `items` is non-empty and every extractable trans_id is already saved in DB."""
    if not items:
        return False
    seen_any_id = False
    unknown_ids: list[str] = []
    for item in items:
        tid, _, _ = extract_transaction_details(item)
        s_tid = str(tid or "").strip()
        if not s_tid:
            continue
        seen_any_id = True
        if s_tid in KNOWN_PROCESSED_TRANSACTIONS or models.is_transaction_processed(s_tid):
            continue
        unknown_ids.append(s_tid)
    if not seen_any_id:
        return False
    if not unknown_ids:
        return True
    db = _new_independent_session()
    try:
        existing_unmatched = {
            r[0]
            for r in db.query(models.UnmatchedTransaction.trans_id)
            .filter(models.UnmatchedTransaction.trans_id.in_(unknown_ids))
            .all()
        }
        return all(uid in existing_unmatched for uid in unknown_ids)
    except Exception:
        return False
    finally:
        db.close()


def _format_bank_http_error(status_code: int | None, err_req: str, source: str = "") -> str:
    base = str(err_req or "").strip()
    src_hint = f" (nguồn: {source})" if source else ""
    if status_code == 401:
        return (
            f"401: token sai/hết hạn{src_hint} — cập nhật tại Admin /admin/settings "
            f"(ô API Key Thuê Bank) hoặc Vercel Env BANK_API_KEY / THUEBANK_API_KEY / "
            f"THUEAPIBANK_ZALOPAY_TOKEN / THUEAPIBANK_TOKEN. {base}"
        ).strip()
    if status_code == 403:
        return f"API Ngân hàng bị từ chối/chặn WAF (HTTP 403){src_hint}. {base}".strip()
    return base or f"API Ngân hàng trả lỗi HTTP {status_code or 'N/A'}"


def test_bank_connection_readonly(cfg=None) -> dict:
    """Kiểm tra kết nối Bank API chỉ đọc (1 trang lịch sử, không retry 401, không ghi/khớp đơn, không lộ token)."""
    resolved_cfg = cfg
    if resolved_cfg is None:
        try:
            resolved_cfg = config_manager.load_config() or {}
        except Exception:
            resolved_cfg = {}

    from services.partner_http import clean_secret_value, safe_partner_request

    api_token, api_source = resolve_bank_api_key(resolved_cfg)
    api_token = clean_secret_value(api_token)
    masked_token = mask_bank_api_key(api_token)
    if not api_token:
        err_msg = (
            "Chưa cấu hình API Key Thuê Bank — dán vào Admin /admin/settings "
            "(ô API Key Thuê Bank) hoặc Vercel Env BANK_API_KEY / THUEBANK_API_KEY / "
            "THUEAPIBANK_ZALOPAY_TOKEN / THUEAPIBANK_TOKEN."
        )
        return {
            "ok": False,
            "success": False,
            "status": "unconfigured",
            "http_code": None,
            "source": "",
            "masked_key": "",
            "fetched_count": 0,
            "error": err_msg,
            "msg": err_msg,
        }

    to_dt = now_gmt7()
    from_dt = to_dt - timedelta(days=3)
    req_url, req_params, req_headers = _resolve_bank_sync_request(
        resolved_cfg,
        api_token,
        from_dt=from_dt,
        to_dt=to_dt,
        page=1,
        limit=10,
    )
    req_kwargs = {"timeout": (3.0, 5.0)}
    if req_params is not None:
        req_kwargs["params"] = req_params
    if req_headers:
        req_kwargs["headers"] = req_headers

    ok_j, r, data, err_req = safe_partner_request(
        "GET",
        req_url,
        partner_name="Ngân hàng",
        read_only=True,
        max_retries=0,
        mask_replacements={api_token: masked_token},
        requests_mod=requests,
        http_fn=pooled_get,
        **req_kwargs,
    )
    status_code = getattr(r, "status_code", None) if r is not None else None
    if not ok_j or r is None or status_code != 200 or data is None:
        safe_err = _sanitize_bank_secret_text(
            _format_bank_http_error(status_code, err_req, source=api_source),
            api_token,
        )
        return {
            "ok": False,
            "success": False,
            "status": "error",
            "http_code": status_code,
            "source": api_source,
            "masked_key": masked_token,
            "fetched_count": 0,
            "error": safe_err,
            "msg": safe_err,
        }

    payload_err = _detect_bank_api_payload_error(data)
    if payload_err:
        safe_err = _sanitize_bank_secret_text(payload_err, api_token)
        return {
            "ok": False,
            "success": False,
            "status": "error",
            "http_code": status_code,
            "source": api_source,
            "masked_key": masked_token,
            "fetched_count": 0,
            "error": safe_err,
            "msg": safe_err,
        }

    items, meta = _extract_bank_api_items_and_meta(data)
    if not meta.get("recognized_envelope"):
        safe_err = "API Ngân hàng trả về JSON thiếu danh sách giao dịch (data/transactions/records)."
        return {
            "ok": False,
            "success": False,
            "status": "error",
            "http_code": status_code,
            "source": api_source,
            "masked_key": masked_token,
            "fetched_count": 0,
            "error": safe_err,
            "msg": safe_err,
        }

    ok_msg = f"Kết nối thành công (HTTP {status_code}) • Nguồn: {api_source} ({masked_token}) • Trả về {len(items)} GD."
    return {
        "ok": True,
        "success": True,
        "status": "success",
        "http_code": status_code,
        "source": api_source,
        "masked_key": masked_token,
        "fetched_count": len(items),
        "error": "",
        "msg": ok_msg,
    }


def fetch_and_sync_zalopay_bank(
    force=False,
    deadline_ts: float | None = None,
    max_items: int | None = None,
    days_back: int = 14,
):
    """
    Quét API ZaloPay/BVBank (thueapibank.vn hoặc provider cấu hình) có kiểm soát cooldown,
    phân trang, sắp xếp DESC mới nhất trước, lưu đủ lịch sử & báo lỗi rõ ràng (không nuốt lỗi).
    """
    global _last_bank_fetch, _rate_limit_until, _last_bank_scan_meta
    if not _bank_fetch_lock.acquire(blocking=False):
        return {
            "ok": True,
            "success": True,
            "status": "skipped",
            "msg": "Đang có tiến trình quét Bank chạy song song.",
            "last_success_scan_at": get_last_bank_scan_at(),
        }

    eff_deadline = float(deadline_ts) if deadline_ts is not None else (time.monotonic() + 12.5)
    attempt_dt_iso = now_gmt7().isoformat()
    try:
        now = time.time()
        if now < _rate_limit_until:
            wait_s = max(1, int(_rate_limit_until - now))
            err_msg = f"API Ngân hàng đang giới hạn tần suất (429), vui lòng đợi {wait_s}s."
            _last_bank_scan_meta.update({
                "status": "rate_limited",
                "error": err_msg,
                "http_code": 429,
                "last_attempt_at": attempt_dt_iso,
            })
            return {
                "ok": False,
                "success": False,
                "status": "rate_limited",
                "wait_seconds": wait_s,
                "http_code": 429,
                "error": err_msg,
                "msg": err_msg,
                "fetched_count": 0,
                "count": 0,
                "new_saved_count": 0,
                "matched": [],
                "latest_tx_time": _last_bank_scan_meta.get("latest_tx_time"),
                "latest_tx_time_formatted": _last_bank_scan_meta.get("latest_tx_time_formatted"),
                "last_success_scan_at": get_last_bank_scan_at(),
            }

        if not force and _last_bank_fetch > 0 and (now - _last_bank_fetch) < _BANK_FETCH_MIN_INTERVAL:
            return {
                "ok": True,
                "success": True,
                "status": "skipped",
                "msg": f"Cooldown {int(_BANK_FETCH_MIN_INTERVAL)}s active",
                "last_success_scan_at": get_last_bank_scan_at(),
            }

        cfg = config_manager.load_config() or {}
        pay_cfg = cfg.get("payment", {}) if isinstance(cfg, dict) else {}
        tapi = pay_cfg.get("thueapibank", {}) if isinstance(pay_cfg, dict) else {}
        if not tapi.get("enabled", True):
            err_msg = "Quét ngân hàng tự động đang tắt trong cấu hình."
            _last_bank_scan_meta.update({
                "status": "disabled",
                "error": err_msg,
                "http_code": None,
                "last_attempt_at": attempt_dt_iso,
            })
            return {
                "ok": False,
                "success": False,
                "status": "disabled",
                "error": err_msg,
                "msg": err_msg,
                "fetched_count": 0,
                "count": 0,
                "new_saved_count": 0,
                "matched": [],
                "last_success_scan_at": get_last_bank_scan_at(),
            }

        api_token, api_source = resolve_bank_api_key(cfg)
        from services.partner_http import clean_secret_value, safe_partner_request

        api_token = clean_secret_value(api_token)
        if not api_token:
            err_msg = "Chưa cấu hình API Key Thuê Bank (Settings hoặc BANK_API_KEY / THUEBANK_API_KEY / THUEAPIBANK_TOKEN)"
            _last_bank_scan_meta.update({
                "status": "unconfigured",
                "error": err_msg,
                "http_code": None,
                "last_attempt_at": attempt_dt_iso,
            })
            return {
                "ok": False,
                "success": False,
                "status": "unconfigured",
                "error": err_msg,
                "msg": err_msg,
                "fetched_count": 0,
                "count": 0,
                "new_saved_count": 0,
                "matched": [],
                "last_success_scan_at": get_last_bank_scan_at(),
            }

        try:
            masked_token = mask_bank_api_key(api_token)
            to_dt = now_gmt7()
            from_dt = to_dt - timedelta(days=max(1, int(days_back or 14)))
            page_limit = 100
            max_pages = 5 if force else 3

            collected: list[dict] = []
            seen_tids: set[str] = set()
            next_override_url = ""
            page = 1

            while page <= max_pages:
                if page > 1 and (eff_deadline - time.monotonic()) < 1.8:
                    break

                req_url, req_params, req_headers = _resolve_bank_sync_request(
                    cfg,
                    api_token,
                    from_dt=from_dt,
                    to_dt=to_dt,
                    page=page,
                    limit=page_limit,
                )
                if next_override_url:
                    req_url = next_override_url
                    req_params = None

                rem_budget = max(1.0, eff_deadline - time.monotonic())
                step_read_timeout = min(float(DEFAULT_HTTP_TIMEOUT[1] if isinstance(DEFAULT_HTTP_TIMEOUT, (tuple, list)) else 5.5), 5.5, max(1.0, rem_budget - 0.6))
                step_conn_timeout = min(float(DEFAULT_HTTP_TIMEOUT[0] if isinstance(DEFAULT_HTTP_TIMEOUT, (tuple, list)) else 3.0), 3.0, step_read_timeout)
                req_kwargs = {
                    "timeout": (step_conn_timeout, step_read_timeout),
                }
                if req_params is not None:
                    req_kwargs["params"] = req_params
                if req_headers:
                    req_kwargs["headers"] = req_headers

                ok_j, r, data, err_req = safe_partner_request(
                    "GET",
                    req_url,
                    partner_name="Ngân hàng",
                    read_only=True,
                    mask_replacements={api_token: masked_token},
                    requests_mod=requests,
                    http_fn=pooled_get,
                    **req_kwargs,
                )

                status_code = getattr(r, "status_code", None) if r is not None else None
                if status_code == 429:
                    _rate_limit_until = time.time() + 60
                    err_msg = "API Ngân hàng báo quá tải (HTTP 429), tạm giãn 60s."
                    _last_bank_scan_meta.update({
                        "status": "rate_limited",
                        "error": err_msg,
                        "http_code": 429,
                        "last_attempt_at": attempt_dt_iso,
                    })
                    return {
                        "ok": False,
                        "success": False,
                        "status": "rate_limited",
                        "http_code": 429,
                        "error": err_msg,
                        "msg": err_msg,
                        "fetched_count": len(collected),
                        "count": 0,
                        "new_saved_count": 0,
                        "matched": [],
                        "last_success_scan_at": get_last_bank_scan_at(),
                    }

                if not ok_j or r is None or status_code != 200 or data is None:
                    safe_err = _sanitize_bank_secret_text(
                        _format_bank_http_error(status_code, err_req, source=api_source),
                        api_token,
                    )
                    _last_bank_scan_meta.update({
                        "status": "error",
                        "error": safe_err,
                        "http_code": status_code,
                        "source": api_source,
                        "masked_key": masked_token,
                        "last_attempt_at": attempt_dt_iso,
                    })
                    return {
                        "ok": False,
                        "success": False,
                        "status": "error",
                        "http_code": status_code,
                        "source": api_source,
                        "masked_key": masked_token,
                        "error": safe_err,
                        "msg": safe_err,
                        "fetched_count": len(collected),
                        "count": 0,
                        "new_saved_count": 0,
                        "matched": [],
                        "last_success_scan_at": get_last_bank_scan_at(),
                    }

                payload_err = _detect_bank_api_payload_error(data)
                if payload_err:
                    safe_err = _sanitize_bank_secret_text(payload_err, api_token)
                    _last_bank_scan_meta.update({
                        "status": "error",
                        "error": safe_err,
                        "http_code": status_code,
                        "last_attempt_at": attempt_dt_iso,
                    })
                    return {
                        "ok": False,
                        "success": False,
                        "status": "error",
                        "http_code": status_code,
                        "error": safe_err,
                        "msg": safe_err,
                        "fetched_count": len(collected),
                        "count": 0,
                        "new_saved_count": 0,
                        "matched": [],
                        "last_success_scan_at": get_last_bank_scan_at(),
                    }

                page_items, page_meta = _extract_bank_api_items_and_meta(data)
                if not page_meta.get("recognized_envelope"):
                    safe_err = "API Ngân hàng trả về JSON thiếu danh sách giao dịch (data/transactions/records)."
                    _last_bank_scan_meta.update({
                        "status": "error",
                        "error": safe_err,
                        "http_code": status_code,
                        "last_attempt_at": attempt_dt_iso,
                    })
                    return {
                        "ok": False,
                        "success": False,
                        "status": "error",
                        "http_code": status_code,
                        "error": safe_err,
                        "msg": safe_err,
                        "fetched_count": len(collected),
                        "count": 0,
                        "new_saved_count": 0,
                        "matched": [],
                        "last_success_scan_at": get_last_bank_scan_at(),
                    }

                for item in page_items:
                    tid, _, _ = extract_transaction_details(item)
                    s_tid = str(tid or "").strip()
                    if s_tid and s_tid in seen_tids:
                        continue
                    if s_tid:
                        seen_tids.add(s_tid)
                    collected.append(item)

                # Multi-page dedup early stop when descending page is already 100% present in DB
                if not page_meta.get("has_more"):
                    break
                if page >= 1 and _all_page_ids_already_known(page_items):
                    break
                next_override_url = str(page_meta.get("next_url") or "").strip()
                page += 1

            fetched_total = len(collected)
            fallback_dt = datetime.min.replace(tzinfo=models.VN_TZ)
            parsed_pairs = []
            latest_dt = None
            for index, item in enumerate(collected):
                parsed_dt = parse_trans_time(item)
                if parsed_dt is not None:
                    vn_dt = _ensure_vn_dt(parsed_dt)
                    if latest_dt is None or vn_dt > latest_dt:
                        latest_dt = vn_dt
                    parsed_pairs.append((1, vn_dt, -index, item))
                else:
                    parsed_pairs.append((0, fallback_dt, -index, item))

            sorted_items = [
                entry[3]
                for entry in sorted(
                    parsed_pairs,
                    key=lambda entry: (entry[0], entry[1], entry[2]),
                    reverse=True,
                )
            ]

            if max_items is not None:
                effective_cap = max(1, int(max_items))
            elif not force:
                effective_cap = 15
            else:
                effective_cap = 200
            trans_list = sorted_items[:effective_cap]

            global _last_match_run_stats
            _last_match_run_stats = {"new_saved_count": 0, "latest_tx_time": None}
            match_stats = {}
            matched = match_and_process_transactions(trans_list, deadline_ts=eff_deadline, stats_out=match_stats)
            if int(match_stats.get("failed_count") or 0):
                failure_msg = "Một số giao dịch chưa được đối soát; hệ thống sẽ thử lại."
                _last_bank_scan_meta.update({"status": "error", "error": failure_msg, "last_attempt_at": attempt_dt_iso})
                return {
                    "ok": False, "success": False, "status": "error",
                    "error": failure_msg, "msg": failure_msg,
                    "failed_count": int(match_stats["failed_count"]),
                    "matched": matched, "fetched_count": fetched_total,
                    "new_saved_count": int(match_stats.get("new_saved_count") or 0),
                    "last_success_scan_at": get_last_bank_scan_at(),
                }

            new_saved_count = int((_last_match_run_stats or {}).get("new_saved_count") or 0)
            stats_latest_dt = (_last_match_run_stats or {}).get("latest_tx_time")
            eff_latest_dt = latest_dt or stats_latest_dt
            latest_iso = eff_latest_dt.isoformat() if eff_latest_dt is not None else None
            latest_fmt = eff_latest_dt.strftime("%d/%m/%Y %H:%M:%S") if eff_latest_dt is not None else None

            # ONLY update `_last_bank_fetch` after Bank API succeeded cleanly
            _last_bank_fetch = time.time()
            success_iso = get_last_bank_scan_at() or now_gmt7().isoformat()
            _last_bank_scan_meta = {
                "status": "success",
                "error": "",
                "http_code": 200,
                "last_attempt_at": attempt_dt_iso,
                "last_success_at": success_iso,
                "fetched_count": fetched_total,
                "new_saved_count": new_saved_count,
                "matched_count": len(matched or []),
                "latest_tx_time": latest_iso,
                "latest_tx_time_formatted": latest_fmt,
            }
            _persist_bank_scan_heartbeat_to_db(success_iso, _last_bank_scan_meta)

            msg_parts = [f"Bank API trả về {fetched_total} GD"]
            if new_saved_count > 0:
                msg_parts.append(f"lưu mới {new_saved_count} GD")
            if matched:
                msg_parts.append(f"khớp {len(matched)} đơn")
            if latest_fmt:
                msg_parts.append(f"GD mới nhất: {latest_fmt}")

            return {
                "ok": True,
                "success": True,
                "status": "success",
                "matched": matched,
                "count": len(trans_list),
                "fetched_count": fetched_total,
                "new_saved_count": new_saved_count,
                "matched_count": len(matched or []),
                "latest_tx_time": latest_iso,
                "latest_tx_time_formatted": latest_fmt,
                "last_success_scan_at": success_iso,
                "source": api_source,
                "msg": " • ".join(msg_parts),
            }

        except Exception as e:
            safe_err = _sanitize_bank_secret_text(str(e), api_token)
            logger.warning("[fetch_and_sync_zalopay_bank Error] source=%s: %s", api_source or "unknown", safe_err)
            _last_bank_scan_meta.update({
                "status": "error",
                "error": safe_err,
                "http_code": None,
                "last_attempt_at": attempt_dt_iso,
            })
            return {
                "ok": False,
                "success": False,
                "status": "error",
                "error": safe_err,
                "msg": safe_err,
                "fetched_count": 0,
                "count": 0,
                "new_saved_count": 0,
                "matched": [],
                "last_success_scan_at": get_last_bank_scan_at(),
            }
    finally:
        _bank_fetch_lock.release()


def check_bank_transactions(force=False):
    """Kiểm tra đối soát biến động ngân hàng tự động (alias cho fetch_and_sync_zalopay_bank)."""
    return fetch_and_sync_zalopay_bank(force=force)


def check_mbbank_transactions(force=False):
    """Kiểm tra đối soát MBBank / BVBank tự động."""
    return fetch_and_sync_zalopay_bank(force=force)


_MANUAL_NON_DOWNGRADE_STATUSES = frozenset({
    "PAID",
    "DISPATCHING",
    "PROCESSING",
    "COMPLETED",
    "DONE",
})


def _notify_manual_partial_payment(order_id: str, expected_amt: int, tx_amount: int, cumulative_paid: int, trans_id: str, zalo: str = "", package_name: str = "", is_cart: bool = False):
    try:
        from services.telegram_bot import send_telegram_msg, _send_msg_with_optional_markup
        remaining_amt = max(0, expected_amt - cumulative_paid)
        title = (
            f"⚠️ <b>[GÁN THỦ CÔNG — THANH TOÁN 1 PHẦN GIỎ #{html.escape(order_id)}]</b>"
            if is_cart
            else f"⚠️ <b>[GÁN THỦ CÔNG — THANH TOÁN 1 PHẦN ĐƠN #{html.escape(order_id)}]</b>"
        )
        msg = (
            f"{title}\n"
            f"• Dịch vụ: <b>{html.escape(str(package_name or 'N/A'))}</b>\n"
            f"• Tổng cần thanh toán: <b>{expected_amt:,}đ</b>\n"
            f"• Giao dịch vừa gán: <b>{tx_amount:,}đ</b>\n"
            f"• Tổng ĐÃ nhận (cộng dồn): <b>{cumulative_paid:,}đ</b> (Còn thiếu: <b>{remaining_amt:,}đ</b>)\n"
            f"• SĐT Zalo: <code>{html.escape(str(zalo or 'Không có'))}</code>\n"
            f"• Mã GD Bank: <code>{html.escape(trans_id)}</code>"
        )
        _send_msg_with_optional_markup(send_telegram_msg, msg, reply_markup=None)
    except Exception as exc:
        logger.warning("[_notify_manual_partial_payment Error] #%s: %s", order_id, exc)


def reconcile_manual_unmatched_transaction(
    trans_id: str,
    order_id: str,
    force_partial: bool = False,
    force_override: bool = False,
) -> tuple[dict, int]:
    """
    Hàm lõi đối soát thủ công 1 giao dịch chưa khớp lệnh vào Đơn lẻ hoặc Lô giỏ hàng (CART...).
    - Chặn 409 nếu UnmatchedTransaction đã ở trạng thái MATCHED.
    - Kiểm tra lệch số tiền: trả 409 (needs_confirmation=True, code='AMOUNT_SHORTFALL') nếu tx_amount < required_amount
      và chưa truyền force_partial / force_override.
    - force_partial=True: cộng dồn partial_paid_total -> PARTIAL_PAID (cấm hạ cấp trạng thái đã thanh toán/hoàn thành).
    - Đủ tiền hoặc force_override=True: duyệt PAID, lưu ProcessedTransaction, kích hoạt fulfill tự động,
      tính hoa hồng Affiliate và thông báo Telegram.
    """
    s_trans_id = str(trans_id or "").strip()
    s_order_id = str(order_id or "").strip().lstrip("#").strip().upper()

    if not s_trans_id or not s_order_id:
        return {"ok": False, "success": False, "msg": "Thiếu trans_id hoặc order_id."}, 400

    db = _new_independent_session()
    try:
        def _already_matched_409(matched_oid=None):
            return {
                "ok": False,
                "success": False,
                "code": "ALREADY_MATCHED",
                "trans_id": s_trans_id,
                "matched_order_id": matched_oid,
                "msg": f"Giao dịch {s_trans_id} đã được gán trước đó ({matched_oid or 'MATCHED'}).",
            }, 409

        def _claim_unmatched_row_atomically():
            if unmatched is None:
                return True, None
            claimed = (
                db.query(models.UnmatchedTransaction)
                .filter(
                    models.UnmatchedTransaction.trans_id == s_trans_id,
                    models.UnmatchedTransaction.status != "MATCHED",
                )
                .update(
                    {"status": "MATCHED", "matched_order_id": s_order_id},
                    synchronize_session=False,
                )
            )
            if claimed != 1:
                db.rollback()
                cur_u = db.query(models.UnmatchedTransaction).filter_by(trans_id=s_trans_id).first()
                return False, (cur_u.matched_order_id if cur_u is not None else None)
            return True, None

        unmatched = db.query(models.UnmatchedTransaction).filter_by(trans_id=s_trans_id).first()
        if unmatched is not None and str(unmatched.status or "").strip().upper() == "MATCHED":
            return _already_matched_409(unmatched.matched_order_id)

        tx_amount = int(unmatched.amount or 0) if unmatched is not None else 0
        tx_desc = str(unmatched.description or "") if unmatched is not None else ""
        order = db.query(models.Order).filter_by(order_id=s_order_id).first()

        # ------------------------------------------------------------------
        # BRANCH A: Cart Batch (CARTxxxxxx / batch_code)
        # ------------------------------------------------------------------
        if not order:
            batch_children = (
                db.query(models.Order)
                .filter(models.Order.batch_code == s_order_id)
                .order_by(models.Order.created_at.asc(), models.Order.order_id.asc())
                .all()
            )
            if not batch_children:
                batch_children = (
                    db.query(models.Order)
                    .filter(models.Order.order_id.like(f"{s_order_id}-%"))
                    .order_by(models.Order.created_at.asc(), models.Order.order_id.asc())
                    .all()
                )
            if not batch_children:
                return {"ok": False, "success": False, "msg": f"Không tìm thấy đơn hàng {s_order_id}."}, 404

            total_batch_amt = sum(int(ch.amount or 0) for ch in batch_children)
            lead_extra = _parse_extra_dict(batch_children[0])
            prev_batch_paid = int(lead_extra.get("batch_partial_paid_total") or 0)
            prev_batch_tx_ids = [str(x) for x in (lead_extra.get("batch_partial_tx_ids") or [])]
            is_batch_partial = any(str(ch.status or "").strip().upper() == "PARTIAL_PAID" for ch in batch_children)
            required_amount = (
                max(0, total_batch_amt - prev_batch_paid)
                if is_batch_partial
                else total_batch_amt
            )

            if unmatched is not None and tx_amount > 0 and required_amount > 0 and tx_amount < required_amount:
                shortfall = required_amount - tx_amount
                if not force_partial and not force_override:
                    return {
                        "ok": False,
                        "success": False,
                        "needs_confirmation": True,
                        "code": "AMOUNT_SHORTFALL",
                        "tx_amount": tx_amount,
                        "required_amount": required_amount,
                        "shortfall_amount": shortfall,
                        "order_id": s_order_id,
                        "is_cart_batch": True,
                        "msg": (
                            f"Số tiền giao dịch ({tx_amount:,}đ) nhỏ hơn số tiền cần thanh toán "
                            f"của giỏ #{s_order_id} ({required_amount:,}đ, thiếu {shortfall:,}đ)."
                        ),
                    }, 409

                if force_partial and not force_override:
                    claimed_ok, prev_matched_oid = _claim_unmatched_row_atomically()
                    if not claimed_ok:
                        return _already_matched_409(prev_matched_oid)
                    now_dt = models.now_gmt7()
                    cumulative_paid = prev_batch_paid + tx_amount
                    remaining_amount = max(0, total_batch_amt - cumulative_paid)
                    updated_tx_ids = prev_batch_tx_ids if s_trans_id in prev_batch_tx_ids else (prev_batch_tx_ids + [s_trans_id])
                    for ch in batch_children:
                        ch_status = str(ch.status or "").strip().upper()
                        ch_ex = _parse_extra_dict(ch)
                        ch_ex["batch_partial_paid_total"] = cumulative_paid
                        ch_ex["batch_partial_tx_ids"] = updated_tx_ids
                        if ch_status not in _MANUAL_NON_DOWNGRADE_STATUSES:
                            ch.status = "PARTIAL_PAID"
                        ch.bank_trans_id = s_trans_id
                        ch.paid_at = ch.paid_at or now_dt
                        ch.extra_data = json.dumps(ch_ex)

                    cb_row = db.query(models.CartBatch).filter_by(batch_code=s_order_id).first() if hasattr(models, "CartBatch") else None
                    if cb_row and str(cb_row.status or "").strip().upper() not in _MANUAL_NON_DOWNGRADE_STATUSES:
                        cb_row.status = "PARTIAL_PAID"

                    p_tx = db.query(models.ProcessedTransaction).filter_by(transaction_id=s_trans_id).first()
                    if not p_tx:
                        db.add(models.ProcessedTransaction(
                            transaction_id=s_trans_id,
                            amount=tx_amount,
                            description=tx_desc[:500] or f"Manual partial match to batch {s_order_id}",
                            bank_name="BVBank - ZaloPay",
                            matched_order_id=s_order_id,
                        ))
                    try:
                        db.commit()
                    except IntegrityError:
                        db.rollback()
                        cur_u = db.query(models.UnmatchedTransaction).filter_by(trans_id=s_trans_id).first()
                        return _already_matched_409(cur_u.matched_order_id if cur_u is not None else s_order_id)
                    KNOWN_PROCESSED_TRANSACTIONS.add(s_trans_id)

                    _notify_manual_partial_payment(
                        s_order_id,
                        total_batch_amt,
                        tx_amount,
                        cumulative_paid,
                        s_trans_id,
                        zalo=batch_children[0].zalo or "",
                        package_name=f"Giỏ hàng gộp ({len(batch_children)} món)",
                        is_cart=True,
                    )
                    return {
                        "ok": True,
                        "success": True,
                        "is_cart_batch": True,
                        "batch_code": s_order_id,
                        "order_id": s_order_id,
                        "partial_paid": True,
                        "tx_amount": tx_amount,
                        "cumulative_paid": cumulative_paid,
                        "remaining_amount": remaining_amount,
                        "msg": (
                            f"Đã cộng dồn thanh toán 1 phần ({tx_amount:,}đ) vào giỏ #{s_order_id}. "
                            f"Tổng đã nhận: {cumulative_paid:,}đ / {total_batch_amt:,}đ (còn thiếu {remaining_amount:,}đ)."
                        ),
                    }, 200

            # Full payment or force_override=True for Cart Batch
            claimed_ok, prev_matched_oid = _claim_unmatched_row_atomically()
            if not claimed_ok:
                return _already_matched_409(prev_matched_oid)

            now_paid = models.now_gmt7()
            effective_batch_paid = prev_batch_paid + (tx_amount if tx_amount > 0 else total_batch_amt)
            updated_tx_ids = prev_batch_tx_ids if s_trans_id in prev_batch_tx_ids else (prev_batch_tx_ids + [s_trans_id])
            for ch in batch_children:
                ch_status = str(ch.status or "").strip().upper()
                ch_ex = _parse_extra_dict(ch)
                ch_ex["batch_partial_paid_total"] = effective_batch_paid
                ch_ex["batch_partial_tx_ids"] = updated_tx_ids
                if force_override:
                    ch_ex["manual_force_override"] = True
                if ch_status not in ("PROCESSING", "COMPLETED", "DONE"):
                    ch.status = "PAID"
                ch.is_notified = True
                ch.bank_trans_id = s_trans_id
                ch.paid_at = ch.paid_at or now_paid
                ch.extra_data = json.dumps(ch_ex)

            cb_row = db.query(models.CartBatch).filter_by(batch_code=s_order_id).first() if hasattr(models, "CartBatch") else None
            if cb_row:
                if str(cb_row.status or "").strip().upper() not in ("PROCESSING", "COMPLETED", "DONE"):
                    cb_row.status = "PAID"
                cb_row.paid_at = cb_row.paid_at or now_paid

            p_tx = db.query(models.ProcessedTransaction).filter_by(transaction_id=s_trans_id).first()
            if not p_tx:
                db.add(models.ProcessedTransaction(
                    transaction_id=s_trans_id,
                    amount=tx_amount if unmatched is not None else total_batch_amt,
                    description=tx_desc[:500] or f"Manual match to batch {s_order_id}",
                    bank_name="BVBank - ZaloPay",
                    matched_order_id=s_order_id,
                ))
            try:
                db.commit()
            except IntegrityError:
                db.rollback()
                cur_u = db.query(models.UnmatchedTransaction).filter_by(trans_id=s_trans_id).first()
                return _already_matched_409(cur_u.matched_order_id if cur_u is not None else s_order_id)
            KNOWN_PROCESSED_TRANSACTIONS.add(s_trans_id)
            _invalidate_leaderboard_cache_safe()

            for ch in batch_children:
                _award_affiliate_commission_safe(db, ch)

            _an_fn, _tt_fn, _nt_fn = _resolve_partner_and_notify_fns()
            if _has_bundle_order_maps(db, s_order_id):
                from services.bundle_service import dispatch_bundle_children
                dispatch_bundle_children(s_order_id, db=db, force=False)
            else:
                from services.fulfillment import fulfill_cart_batch
                fulfill_cart_batch(
                    s_order_id,
                    force=True,
                    resolve_uid_remote=True,
                    autonhanh_fn=_an_fn,
                    tangtim_fn=_tt_fn,
                    notify_fail=True,
                )
            db.expire_all()
            fulfilled_ids = [ch.order_id for ch in batch_children]

            try:
                _nt_fn({
                    "order_id": s_order_id,
                    "service_type": "cart",
                    "package_name": f"Giỏ hàng gộp ({len(batch_children)} món)",
                    "amount": total_batch_amt,
                    "zalo": batch_children[0].zalo or "",
                    "is_notified": False,
                }, s_trans_id)
            except Exception as notify_err:
                logger.warning("[manual batch notify_payment_success Error] #%s: %s", s_order_id, notify_err)

            try:
                from services.telegram_customer_service import notify_customer_order_status
                first_ch = batch_children[0] if batch_children else None
                notify_customer_order_status({
                    "order_id": s_order_id,
                    "zalo": (first_ch.zalo if first_ch else "") or "",
                    "package_name": f"Giỏ hàng gộp ({len(batch_children)} món)",
                    "amount": total_batch_amt,
                    "customer_tg_chat_id": (first_ch.get_extra("customer_tg_chat_id") if (first_ch and hasattr(first_ch, "get_extra")) else ""),
                }, "PAID", db=db)
            except Exception as cust_notify_err:
                logger.warning("[manual batch notify_customer_order_status Error] #%s: %s", s_order_id, cust_notify_err)

            return {
                "ok": True,
                "success": True,
                "is_cart_batch": True,
                "batch_code": s_order_id,
                "order_id": s_order_id,
                "partial_paid": False,
                "force_override": bool(force_override),
                "matched_orders": fulfilled_ids,
                "msg": f"Đã gán thành công giao dịch {s_trans_id} vào giỏ hàng gộp {s_order_id} ({len(fulfilled_ids)} đơn con) và kích hoạt trả hàng tự động!",
            }, 200

        # ------------------------------------------------------------------
        # BRANCH B: Single Order
        # ------------------------------------------------------------------
        expected_amount = int(order.amount or 0)
        cur_status = str(order.status or "").strip().upper()
        extra_dict = _parse_extra_dict(order)
        prev_paid_total = int(extra_dict.get("partial_paid_total") or 0)
        prev_partial_tx_ids = [str(x) for x in (extra_dict.get("partial_tx_ids") or [])]
        prev_payments = list(extra_dict.get("partial_payments") or [])
        required_amount = (
            max(0, expected_amount - prev_paid_total)
            if cur_status == "PARTIAL_PAID"
            else expected_amount
        )

        if unmatched is not None and tx_amount > 0 and required_amount > 0 and tx_amount < required_amount:
            shortfall = required_amount - tx_amount
            if not force_partial and not force_override:
                return {
                    "ok": False,
                    "success": False,
                    "needs_confirmation": True,
                    "code": "AMOUNT_SHORTFALL",
                    "tx_amount": tx_amount,
                    "required_amount": required_amount,
                    "shortfall_amount": shortfall,
                    "order_id": s_order_id,
                    "is_cart_batch": False,
                    "msg": (
                        f"Số tiền giao dịch ({tx_amount:,}đ) nhỏ hơn số tiền cần thanh toán "
                        f"của đơn #{s_order_id} ({required_amount:,}đ, thiếu {shortfall:,}đ)."
                    ),
                }, 409

            if force_partial and not force_override:
                claimed_ok, prev_matched_oid = _claim_unmatched_row_atomically()
                if not claimed_ok:
                    return _already_matched_409(prev_matched_oid)
                now_dt = models.now_gmt7()
                cumulative_paid = prev_paid_total + tx_amount
                remaining_amount = max(0, expected_amount - cumulative_paid)
                extra_dict["partial_paid_total"] = cumulative_paid
                if s_trans_id not in prev_partial_tx_ids:
                    extra_dict["partial_tx_ids"] = prev_partial_tx_ids + [s_trans_id]
                extra_dict["partial_payments"] = prev_payments + [{
                    "trans_id": s_trans_id,
                    "amount": tx_amount,
                    "at": now_dt.isoformat(),
                    "manual": True,
                }]

                # Strictly forbid downgrading PAID / DISPATCHING / PROCESSING / COMPLETED / DONE
                if cur_status not in _MANUAL_NON_DOWNGRADE_STATUSES:
                    order.status = "PARTIAL_PAID"
                order.bank_trans_id = s_trans_id
                order.paid_at = order.paid_at or now_dt
                order.extra_data = json.dumps(extra_dict)

                p_tx = db.query(models.ProcessedTransaction).filter_by(transaction_id=s_trans_id).first()
                if not p_tx:
                    db.add(models.ProcessedTransaction(
                        transaction_id=s_trans_id,
                        amount=tx_amount,
                        description=tx_desc[:500] or f"Manual partial match to {s_order_id}",
                        bank_name="BVBank - ZaloPay",
                        matched_order_id=s_order_id,
                    ))
                try:
                    db.commit()
                except IntegrityError:
                    db.rollback()
                    cur_u = db.query(models.UnmatchedTransaction).filter_by(trans_id=s_trans_id).first()
                    return _already_matched_409(cur_u.matched_order_id if cur_u is not None else s_order_id)
                KNOWN_PROCESSED_TRANSACTIONS.add(s_trans_id)

                _notify_manual_partial_payment(
                    s_order_id,
                    expected_amount,
                    tx_amount,
                    cumulative_paid,
                    s_trans_id,
                    zalo=order.zalo or "",
                    package_name=order.package_name or order.service_type or "",
                    is_cart=False,
                )
                return {
                    "ok": True,
                    "success": True,
                    "is_cart_batch": False,
                    "order_id": s_order_id,
                    "partial_paid": True,
                    "tx_amount": tx_amount,
                    "cumulative_paid": cumulative_paid,
                    "remaining_amount": remaining_amount,
                    "order": order.to_dict(),
                    "msg": (
                        f"Đã cộng dồn thanh toán 1 phần ({tx_amount:,}đ) vào đơn #{s_order_id}. "
                        f"Tổng đã nhận: {cumulative_paid:,}đ / {expected_amount:,}đ (còn thiếu {remaining_amount:,}đ)."
                    ),
                }, 200

        # Full payment or force_override=True for Single Order
        claimed_ok, prev_matched_oid = _claim_unmatched_row_atomically()
        if not claimed_ok:
            return _already_matched_409(prev_matched_oid)

        now_dt = models.now_gmt7()
        effective_paid = prev_paid_total + (tx_amount if tx_amount > 0 else expected_amount)
        extra_dict["partial_paid_total"] = effective_paid
        if s_trans_id not in prev_partial_tx_ids:
            extra_dict["partial_tx_ids"] = prev_partial_tx_ids + [s_trans_id]
        extra_dict["partial_payments"] = prev_payments + [{
            "trans_id": s_trans_id,
            "amount": tx_amount if tx_amount > 0 else expected_amount,
            "at": now_dt.isoformat(),
            "manual": True,
            "force_override": bool(force_override),
        }]
        if force_override:
            extra_dict["manual_force_override"] = True

        if cur_status not in ("PROCESSING", "COMPLETED", "DONE"):
            order.status = "PAID"
        order.is_notified = True
        order.bank_trans_id = s_trans_id
        order.paid_at = order.paid_at or now_dt
        order.extra_data = json.dumps(extra_dict)

        p_tx = db.query(models.ProcessedTransaction).filter_by(transaction_id=s_trans_id).first()
        if not p_tx:
            db.add(models.ProcessedTransaction(
                transaction_id=s_trans_id,
                amount=tx_amount if unmatched is not None else expected_amount,
                description=tx_desc[:500] or f"Manual match to {s_order_id}",
                bank_name="BVBank - ZaloPay",
                matched_order_id=s_order_id,
            ))

        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            cur_u = db.query(models.UnmatchedTransaction).filter_by(trans_id=s_trans_id).first()
            return _already_matched_409(cur_u.matched_order_id if cur_u is not None else s_order_id)
        KNOWN_PROCESSED_TRANSACTIONS.add(s_trans_id)
        _invalidate_leaderboard_cache_safe()

        if hasattr(models, "mark_gift_ready_by_order"):
            try:
                models.mark_gift_ready_by_order(db, s_order_id)
            except Exception as gift_err:
                try:
                    db.rollback()
                except Exception:
                    pass
                logger.warning("[manual mark_gift_ready Error] #%s: %s", s_order_id, gift_err)

        _award_affiliate_commission_safe(db, order)

        _an_fn, _tt_fn, _nt_fn = _resolve_partner_and_notify_fns()
        order_dict = order.to_dict()
        notify_dict = dict(order_dict)
        notify_dict["is_notified"] = False
        notify_dict["telegram_paid_notified"] = False
        try:
            _nt_fn(notify_dict, s_trans_id)
        except Exception as notify_err:
            logger.warning("[manual notify_payment_success Error] #%s: %s", s_order_id, notify_err)

        try:
            from services.telegram_customer_service import notify_customer_order_status
            notify_customer_order_status(order_dict, "PAID")
        except Exception as cust_notify_err:
            logger.warning("[manual notify_customer_order_status Error] #%s: %s", s_order_id, cust_notify_err)

        if hasattr(models, "is_gift_order") and models.is_gift_order(db, order):
            order.partner_status = "GIFT_READY"
            db.commit()
            return {
                "ok": True,
                "success": True,
                "is_cart_batch": False,
                "order_id": s_order_id,
                "partial_paid": False,
                "force_override": bool(force_override),
                "order": order.to_dict(),
                "msg": f"Đã gán thành công giao dịch {s_trans_id} vào đơn quà tặng {s_order_id}. Đang chờ người nhận mở quà!",
            }, 200

        stype = str(order.service_type or "").strip().lower()
        if stype in ("chungsuc", "hotlike") or s_order_id.startswith(("CS", "HL")):
            if models.claim_order_for_dispatch(s_order_id, stale_seconds=180, allowed_statuses=("PAID",)):
                try:
                    _an_fn(order_dict, force=True)
                finally:
                    db.expire_all()
                    ref_o = db.get(models.Order, s_order_id)
                    if ref_o and str(ref_o.status or "").upper() == "DISPATCHING":
                        ref_o.status = "PAID"
                        ref_o.updated_at = models.now_gmt7()
                        db.commit()
        elif stype == "locket" or s_order_id.startswith("LK"):
            clean_u = re.sub(r"[^A-Za-z0-9_.-]", "", str(order.username or "").lstrip("@")) or "VIP"
            pkg_type = str(order.package_type or order.package_id or "").strip().lower()
            if not order.token:
                order.token = secrets.token_hex(16)
            order.status = "COMPLETED"
            order.partner_status = "SUCCESS"
            if pkg_type != "no_dns":
                order.dns_link = f"/download-config?u={clean_u}&order_id={s_order_id}&token={order.token}"
                order.module_link = f"/api/download/sgmodule?order_id={s_order_id}&token={order.token}"
            order.completed_at = models.now_gmt7()
            db.commit()
            try:
                from services.telegram_customer_service import notify_customer_order_status
                notify_customer_order_status(order, "COMPLETED")
            except Exception:
                pass
        elif stype == "mxh" or s_order_id.startswith("TT"):
            if models.claim_order_for_dispatch(s_order_id, stale_seconds=180, allowed_statuses=("PAID",)):
                try:
                    _tt_fn(order_dict)
                finally:
                    db.expire_all()
                    ref_o = db.get(models.Order, s_order_id)
                    if ref_o and str(ref_o.status or "").upper() == "DISPATCHING":
                        ref_o.status = "PAID"
                        ref_o.updated_at = models.now_gmt7()
                        db.commit()
        elif stype in ("premium", "vip") or s_order_id.startswith(("PR", "VIP")):
            try:
                from services.fulfillment import fulfill_single_order
                fulfill_single_order(s_order_id, force=False, resolve_uid_remote=False)
                db.expire_all()
            except Exception as prem_fulfill_err:
                logger.warning("[reconcile_manual premium fulfill warning] #%s: %s", s_order_id, prem_fulfill_err)

        order = db.get(models.Order, s_order_id) or order
        return {
            "ok": True,
            "success": True,
            "is_cart_batch": False,
            "order_id": s_order_id,
            "partial_paid": False,
            "force_override": bool(force_override),
            "msg": f"Đã gán thành công giao dịch {s_trans_id} vào đơn {s_order_id} và kích hoạt trả hàng tự động!",
            "order": order.to_dict(),
        }, 200
    except Exception as exc:
        db.rollback()
        logger.error("[reconcile_manual_unmatched_transaction Error] %s -> %s: %s", s_trans_id, s_order_id, exc)
        return {"ok": False, "success": False, "error": str(exc), "msg": str(exc)}, 500
    finally:
        db.close()
