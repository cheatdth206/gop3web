"""Public UX API routes: live trust stats and 3-step top-up quote validation."""

from __future__ import annotations

import re
import secrets
import threading
import time
from urllib.parse import quote

from flask import Blueprint, jsonify, request

from config_manager import config_manager
from services.trust_stats import get_trust_stats
from utils import format_currency_vnd
from validation import safe_json_dict

ux_public_bp = Blueprint("ux_public_bp", __name__)

TOPUP_MIN_VND = 10_000
TOPUP_MAX_VND = 50_000_000
ALLOWED_METHODS = {
    "vietqr": "Chuyển khoản VietQR tự động 24/7",
    "zalopay": "Ví ZaloPay",
    "bank": "Chuyển khoản ngân hàng nội địa",
}

_RL_LOCK = threading.Lock()
_RL_BUCKETS: dict[str, list[float]] = {}


def _rate_limit_ok(scope: str, limit: int, window_sec: float = 60.0) -> bool:
    ip = (request.headers.get("X-Forwarded-For") or request.remote_addr or "127.0.0.1").split(",")[0].strip()
    key = f"{scope}:{ip}"
    now = time.monotonic()
    cutoff = now - window_sec
    with _RL_LOCK:
        if len(_RL_BUCKETS) > 2048:
            for k in [bk for bk, ts in _RL_BUCKETS.items() if not ts or ts[-1] <= cutoff]:
                _RL_BUCKETS.pop(k, None)
        hist = [t for t in _RL_BUCKETS.get(key, []) if t > cutoff]
        if len(hist) >= limit:
            _RL_BUCKETS[key] = hist
            return False
        hist.append(now)
        _RL_BUCKETS[key] = hist
        return True


def _normalize_phone_optional(raw: str) -> str:
    cleaned = re.sub(r"[\s.\-()]+", "", str(raw or "").strip())
    if cleaned.startswith("+84"):
        cleaned = "0" + cleaned[3:]
    elif cleaned.startswith("84") and len(cleaned) >= 10:
        cleaned = "0" + cleaned[2:]
    return cleaned


@ux_public_bp.route("/api/public/trust-stats", methods=["GET"])
def api_public_trust_stats():
    if not _rate_limit_ok("trust_stats", 60):
        return jsonify({"ok": False, "error": "Bạn thao tác quá nhanh, vui lòng thử lại sau ít phút."}), 429
    cfg = config_manager.load_config()
    stats = get_trust_stats(cfg)
    return jsonify({"ok": True, "stats": stats}), 200


@ux_public_bp.route("/api/topup/quote", methods=["POST"])
def api_topup_quote():
    """Validate 3-step top-up payload server-side and return VietQR transfer details."""
    if not _rate_limit_ok("topup_quote", 20):
        return jsonify({"ok": False, "error": "Bạn tạo yêu cầu quá nhanh, vui lòng chờ 1 phút rồi thử lại."}), 429

    data = safe_json_dict(request)
    raw_amount = data.get("amount")
    amount = None
    if isinstance(raw_amount, bool) or raw_amount is None:
        amount = None
    elif isinstance(raw_amount, int):
        amount = raw_amount
    elif isinstance(raw_amount, float):
        amount = int(raw_amount) if raw_amount.is_integer() else None
    elif isinstance(raw_amount, str):
        s_amt = raw_amount.strip()
        if re.fullmatch(r"\d+", s_amt):
            amount = int(s_amt)
        elif re.fullmatch(r"\d{1,3}(?:[.,]\d{3})+", s_amt):
            amount = int(s_amt.replace(".", "").replace(",", ""))
    if amount is None:
        return jsonify({"ok": False, "error": "Số tiền nạp không hợp lệ. Vui lòng nhập số nguyên (VNĐ)."}), 400

    if amount < TOPUP_MIN_VND or amount > TOPUP_MAX_VND:
        return (
            jsonify(
                {
                    "ok": False,
                    "error": f"Số tiền nạp phải từ {format_currency_vnd(TOPUP_MIN_VND)} đến {format_currency_vnd(TOPUP_MAX_VND)}.",
                }
            ),
            400,
        )

    method = str(data.get("method") or "").strip().lower()
    if method not in ALLOWED_METHODS:
        return jsonify({"ok": False, "error": "Vui lòng chọn phương thức thanh toán hợp lệ."}), 400

    contact = _normalize_phone_optional(str(data.get("contact") or ""))
    if contact and not re.fullmatch(r"0[0-9]{8,10}", contact):
        return jsonify({"ok": False, "error": "Số điện thoại liên hệ chưa đúng định dạng (VD: 09xxxxxxxx)."}), 400

    note = str(data.get("note") or "").strip()[:120]

    cfg = config_manager.load_config() or {}
    payment = cfg.get("payment") if isinstance(cfg.get("payment"), dict) else {}
    bank_id = str(payment.get("bank_id") or "970454").strip()
    account_no = str(payment.get("account_number") or payment.get("account_no") or "").strip()
    account_name = str(payment.get("account_name") or "DTHUB").strip()

    ref_code = f"NAP{secrets.token_hex(4).upper()}"
    qr_url = ""
    if account_no:
        qr_url = (
            f"https://img.vietqr.io/image/{quote(bank_id)}-{quote(account_no)}-compact2.png"
            f"?amount={amount}&addInfo={quote(ref_code)}&accountName={quote(account_name)}"
        )

    return (
        jsonify(
            {
                "ok": True,
                "quote": {
                    "ref_code": ref_code,
                    "amount": amount,
                    "amount_formatted": format_currency_vnd(amount),
                    "method": method,
                    "method_label": ALLOWED_METHODS[method],
                    "contact": contact,
                    "note": note,
                    "bank_id": bank_id,
                    "account_no": account_no,
                    "account_name": account_name,
                    "qr_url": qr_url,
                },
            }
        ),
        200,
    )
