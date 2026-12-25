"""Admin Operational Watchdog (Phase 5.4) — Automated Telegram Alerts via @huonglyai_bot.

Monitors 3 critical operational signals and notifies Admin privately via Telegram:
  (a) Partner wallet (TangTim) balance drops below configured safe threshold in /admin/settings.
  (b) Bank scan gateway (Cổng Quét Bank) has not recorded a fresh scan for > 5 minutes.
  (c) A newly created/dispatched MXH order fails due to missing or invalid Service ID mapping.
"""

from __future__ import annotations

import logging
import os
import threading
import time
from datetime import datetime, timezone, timedelta
from typing import Any, Callable

from config_manager import config_manager

logger = logging.getLogger(__name__)

_VN_TZ = timezone(timedelta(hours=7))
_COOLDOWN_LOCK = threading.Lock()
_LAST_ALERT_TS: dict[str, float] = {}
DEFAULT_COOLDOWN_SEC = 1800  # 30 minutes per alert key to prevent Telegram spam
DEFAULT_BANK_STALE_SEC = 300  # 5 minutes
DEFAULT_TANGTIM_MIN_VND = 50_000


def _default_send_admin(text: str, cfg: dict | None = None) -> bool:
    """Send a private Markdown/HTML alert message to Admin via configured Telegram bot."""
    try:
        from utils import send_telegram_admin
        return bool(send_telegram_admin(text))
    except Exception:
        pass
    try:
        import requests
        c = cfg if isinstance(cfg, dict) else (config_manager.load_config() or {})
        tg = c.get("telegram") if isinstance(c.get("telegram"), dict) else {}
        token = str(
            os.environ.get("TELEGRAM_BOT_TOKEN")
            or tg.get("bot_token")
            or ""
        ).strip()
        chat_id = str(
            os.environ.get("TELEGRAM_ADMIN_CHAT_ID")
            or os.environ.get("ADMIN_TELEGRAM_CHAT_ID")
            or tg.get("admin_chat_id")
            or tg.get("chat_id")
            or ""
        ).strip()
        if not token or not chat_id:
            return False
        resp = requests.post(
            f"https://api.telegram.org/bot{token}/sendMessage",
            json={
                "chat_id": chat_id,
                "text": text,
                "parse_mode": "HTML",
                "disable_web_page_preview": True,
            },
            timeout=6,
        )
        return resp.ok
    except Exception as exc:
        logger.debug("admin_watchdog send failed: %s", exc)
        return False


def _should_fire(alert_key: str, cooldown_sec: int = DEFAULT_COOLDOWN_SEC, *, now_ts: float | None = None) -> bool:
    now = time.time() if now_ts is None else float(now_ts)
    with _COOLDOWN_LOCK:
        last = _LAST_ALERT_TS.get(alert_key, 0.0)
        if cooldown_sec > 0 and (now - last) < cooldown_sec:
            return False
        _LAST_ALERT_TS[alert_key] = now
        return True


def reset_watchdog_cooldowns() -> None:
    with _COOLDOWN_LOCK:
        _LAST_ALERT_TS.clear()


def _parse_iso_to_epoch(raw: str | None) -> float | None:
    s = str(raw or "").strip()
    if not s:
        return None
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=_VN_TZ)
        return dt.timestamp()
    except Exception:
        return None


def check_tangtim_balance_watchdog(
    balance_vnd: float | int | None,
    *,
    cfg: dict | None = None,
    threshold_vnd: float | int | None = None,
    cooldown_sec: int = DEFAULT_COOLDOWN_SEC,
    sender: Callable[[str], bool] | None = None,
) -> dict[str, Any]:
    """(a) Alert Admin when TangTim partner balance drops below configured safe threshold."""
    if balance_vnd is None:
        return {"alerted": False, "reason": "no_balance"}
    try:
        bal = float(balance_vnd)
    except Exception:
        return {"alerted": False, "reason": "invalid_balance"}

    c = cfg if isinstance(cfg, dict) else (config_manager.load_config() or {})
    pt = c.get("partner_topup") if isinstance(c.get("partner_topup"), dict) else {}
    if threshold_vnd is None:
        raw_th = pt.get("tangtim_min_balance", pt.get("min_tangtim_balance", DEFAULT_TANGTIM_MIN_VND))
        try:
            th = float(raw_th)
        except Exception:
            th = float(DEFAULT_TANGTIM_MIN_VND)
    else:
        th = float(threshold_vnd)

    if bal >= th:
        return {"alerted": False, "reason": "healthy", "balance": bal, "threshold": th}

    if not _should_fire("tangtim_low_balance", cooldown_sec):
        return {"alerted": False, "reason": "cooldown", "balance": bal, "threshold": th}

    msg = (
        "⚠️ <b>[WATCHDOG] SỐ DƯ VÍ TANGTIM DƯỚI NGƯỠNG AN TOÀN</b>\n"
        f"• Số dư hiện tại: <b>{int(round(bal)):,}đ</b>\n"
        f"• Ngưỡng cảnh báo: <b>{int(round(th)):,}đ</b>\n"
        "• Hành động: Vui lòng nạp thêm số dư ví nguồn TangTim để tránh gián đoạn đơn MXH."
    ).replace(",", ".")
    send_fn = sender or (lambda t: _default_send_admin(t, c))
    sent = bool(send_fn(msg))
    return {"alerted": sent, "reason": "low_balance", "balance": bal, "threshold": th}


def check_bank_scan_stale_watchdog(
    *,
    last_scan_at: str | None = None,
    stale_seconds: int = DEFAULT_BANK_STALE_SEC,
    now_ts: float | None = None,
    cooldown_sec: int = DEFAULT_COOLDOWN_SEC,
    cfg: dict | None = None,
    sender: Callable[[str], bool] | None = None,
) -> dict[str, Any]:
    """(b) Alert Admin when Cổng Quét Bank has no fresh scan for > 5 minutes."""
    if last_scan_at is None:
        try:
            from services.bank import get_last_bank_scan_at
            last_scan_at = get_last_bank_scan_at()
        except Exception:
            last_scan_at = None

    now = time.time() if now_ts is None else float(now_ts)
    last_epoch = _parse_iso_to_epoch(last_scan_at)
    if last_epoch is None:
        age_sec = None
        is_stale = True
    else:
        age_sec = max(0, int(now - last_epoch))
        is_stale = age_sec > int(stale_seconds)

    if not is_stale:
        return {"alerted": False, "reason": "healthy", "age_seconds": age_sec}

    if not _should_fire("bank_scan_stale", cooldown_sec, now_ts=now):
        return {"alerted": False, "reason": "cooldown", "age_seconds": age_sec}

    age_label = "chưa có nhịp quét nào" if age_sec is None else f"{age_sec // 60} phút {age_sec % 60} giây"
    msg = (
        "🚨 <b>[WATCHDOG] CỔNG QUÉT BANK NGỪNG QUÉT (&gt;5P)</b>\n"
        f"• Trạng thái: Không ghi nhận nhịp quét mới trong <b>{age_label}</b>.\n"
        f"• Lần quét cuối: <code>{last_scan_at or 'Chưa có dữ liệu'}</code>\n"
        "• Hành động: Kiểm tra ngay Bank API Token hoặc cron worker trên /admin/settings."
    )
    send_fn = sender or (lambda t: _default_send_admin(t, cfg))
    sent = bool(send_fn(msg))
    if not sent:
        # A failed Telegram delivery must not suppress the next recovery attempt.
        with _COOLDOWN_LOCK:
            _LAST_ALERT_TS.pop("bank_scan_stale", None)
    return {"alerted": sent, "reason": "stale", "age_seconds": age_sec}


def scan_bank_then_check(*, max_seconds: float = 8, cfg: dict | None = None,
                         sender: Callable[[str], bool] | None = None) -> dict[str, Any]:
    """Scan the bank, then alert Admin only if the last successful scan is still old.

    Between scheduled runs an old scan is normal, so alerting before scanning would send a false alarm every time.
    """
    from services import bank

    try:
        # Not forced: the scan keeps its own cooldown, rate limit and concurrency guard.
        scan = bank.fetch_and_sync_zalopay_bank(force=False, deadline_ts=time.monotonic() + max_seconds) or {}
    except Exception:
        logger.exception("scheduled bank scan failed")
        scan = {}
    if scan.get("status") == "disabled":
        return {"scan_ok": False, "bank_scan": {"alerted": False, "reason": "disabled"}}
    return {
        "scan_ok": bool(scan.get("ok", scan.get("success", False))),
        "bank_scan": check_bank_scan_stale_watchdog(cfg=cfg, sender=sender),
    }


def alert_invalid_service_id(
    order_id: str,
    service_id: str | int | None = "",
    error_msg: str = "",
    *,
    cooldown_sec: int = 300,
    cfg: dict | None = None,
    sender: Callable[[str], bool] | None = None,
) -> dict[str, Any]:
    """(c) Alert Admin immediately when a new order fails due to invalid Service ID mapping."""
    oid = str(order_id or "").strip()
    sid = str(service_id or "").strip()
    key = f"invalid_sid:{oid or sid or 'unknown'}"
    if not _should_fire(key, cooldown_sec):
        return {"alerted": False, "reason": "cooldown", "order_id": oid}

    safe_err = str(error_msg or "Thiếu hoặc sai mã Service ID đối tác").strip()[:240]
    msg = (
        "🔴 <b>[WATCHDOG] LỖI ÁNH XẠ SERVICE ID ĐƠN HÀNG MỚI</b>\n"
        f"• Mã đơn: <code>#{oid or 'N/A'}</code>\n"
        f"• Service ID: <code>{sid or 'TRỐNG'}</code>\n"
        f"• Chi tiết: {safe_err}\n"
        "• Hành động: Vào <b>/admin/mxh</b> kiểm tra cấu hình gói và đẩy lại đơn cho khách."
    )
    send_fn = sender or (lambda t: _default_send_admin(t, cfg))
    sent = bool(send_fn(msg))
    return {"alerted": sent, "reason": "invalid_service_id", "order_id": oid}


def run_admin_watchdog_checks(
    *,
    cfg: dict | None = None,
    tangtim_balance: float | int | None = None,
    sender: Callable[[str], bool] | None = None,
) -> dict[str, Any]:
    """Run periodic operational checks (bank scan staleness + TangTim balance if provided)."""
    c = cfg if isinstance(cfg, dict) else (config_manager.load_config() or {})
    bank_res = check_bank_scan_stale_watchdog(cfg=c, sender=sender)
    tt_res = (
        check_tangtim_balance_watchdog(tangtim_balance, cfg=c, sender=sender)
        if tangtim_balance is not None
        else {"alerted": False, "reason": "not_provided"}
    )
    return {
        "ok": True,
        "bank_scan": bank_res,
        "tangtim_balance": tt_res,
    }
