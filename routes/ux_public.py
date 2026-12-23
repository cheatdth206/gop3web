"""Public UX API routes: live trust stats and 3-step top-up quote validation."""

from __future__ import annotations

import threading
import time

from flask import Blueprint, jsonify, request

from config_manager import config_manager
from services.trust_stats import get_trust_stats
from validation import safe_json_dict, parse_strict_int_bounded, validate_required_vn_zalo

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
    from routes.orders import get_client_ip
    ip = get_client_ip()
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
    valid_amount, amount, amount_error = parse_strict_int_bounded(
        data.get("amount"), min_v=TOPUP_MIN_VND, max_v=TOPUP_MAX_VND,
        label="Số tiền nạp", allow_formatted=True,
    )
    if not valid_amount:
        return jsonify({"ok": False, "error": amount_error}), 400

    method = str(data.get("method") or "").strip().lower()
    if method not in ALLOWED_METHODS:
        return jsonify({"ok": False, "error": "Vui lòng chọn phương thức thanh toán hợp lệ."}), 400

    raw_contact = data.get("contact")
    if raw_contact not in (None, ""):
        contact, contact_error = validate_required_vn_zalo(raw_contact)
        if contact_error:
            return jsonify({"ok": False, "error": contact_error}), 400

    # The bank reconciler accepts NAP codes only when a persisted TelegramWalletTx
    # is linked to the authenticated Telegram wallet. An anonymous web phone is
    # not wallet ownership proof. Never issue a payable QR/code without that record.
    return jsonify({
        "ok": False,
        "code": "TOPUP_WALLET_LINK_REQUIRED",
        "error": "Nạp tiền trên web chưa hỗ trợ ví đã xác thực. Vui lòng nạp qua bot Telegram chính thức của DTHub. Không chuyển tiền theo mã nạp cũ trên web.",
    }), 409
