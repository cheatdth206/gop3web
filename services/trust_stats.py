"""Live trust bar statistics sourced exclusively from DB / config / ENV.

Never returns hardcoded fabricated numbers; falls back to "—" when data is unavailable.
"""

from __future__ import annotations

import os
import threading
import time
from typing import Any

from sqlalchemy import func

import models

_CACHE_LOCK = threading.Lock()
_CACHE_TTL_SECONDS = 60.0
_CACHE_PAYLOAD: dict[str, Any] | None = None
_CACHE_EXPIRES_AT: float = 0.0

COMPLETED_STATUSES = ("COMPLETED", "DONE", "SUCCESS")


def _format_duration_vi(seconds: float | None) -> str:
    if seconds is None or seconds <= 0:
        return "—"
    if seconds < 60:
        return f"~{max(1, int(round(seconds)))} giây"
    minutes = seconds / 60.0
    if minutes < 60:
        return f"~{minutes:.1f} phút" if minutes < 10 else f"~{int(round(minutes))} phút"
    hours = minutes / 60.0
    return f"~{hours:.1f} giờ"


def _sanitize_support_url(raw_url: str) -> str:
    """Allow only safe HTTP(S) or root-relative internal paths for support CTA links."""
    candidate = str(raw_url or "").strip()
    if not candidate:
        return "/tra-cuu"
    low = candidate.lower()
    if low.startswith("https://") or low.startswith("http://"):
        return candidate
    if candidate.startswith("/") and not candidate.startswith("//"):
        return candidate
    return "/tra-cuu"


def _resolve_support_channel(cfg: dict[str, Any] | None) -> tuple[str, str]:
    env_label = str(os.environ.get("TRUST_SUPPORT_CHANNEL") or "").strip()
    env_url = str(os.environ.get("TRUST_SUPPORT_URL") or "").strip()
    if env_label:
        return env_label, _sanitize_support_url(env_url)
    if env_url:
        return "Hỗ trợ trực tuyến", _sanitize_support_url(env_url)

    shop_info = cfg.get("shop_info", {}) if isinstance(cfg, dict) and isinstance(cfg.get("shop_info"), dict) else {}
    zalo_link = str(
        shop_info.get("support_zalo")
        or shop_info.get("zalo_link")
        or shop_info.get("zalo_group")
        or ""
    ).strip()
    tg_bot = str(
        os.environ.get("TELEGRAM_BOT_USERNAME")
        or (cfg.get("telegram", {}).get("bot_username") if isinstance(cfg, dict) and isinstance(cfg.get("telegram"), dict) else "")
        or shop_info.get("support_telegram")
        or shop_info.get("telegram_link")
        or ""
    ).strip()

    if zalo_link and tg_bot:
        return "Zalo & Telegram", _sanitize_support_url(zalo_link)
    if zalo_link:
        return "Hỗ trợ Zalo", _sanitize_support_url(zalo_link)
    if tg_bot:
        clean_bot = tg_bot.lstrip("@")
        url = tg_bot if tg_bot.startswith("http") else f"https://t.me/{clean_bot}"
        return f"Telegram @{clean_bot}" if not tg_bot.startswith("http") else "Hỗ trợ Telegram", _sanitize_support_url(url)
    return "—", "/tra-cuu"


def get_trust_stats(cfg: dict[str, Any] | None = None, *, bypass_cache: bool = False) -> dict[str, Any]:
    """Read live order metrics from DB + ENV/config. Returns '—' fallbacks if unavailable."""
    global _CACHE_PAYLOAD, _CACHE_EXPIRES_AT

    now = time.monotonic()
    if not bypass_cache:
        with _CACHE_LOCK:
            if _CACHE_PAYLOAD is not None and now < _CACHE_EXPIRES_AT:
                return dict(_CACHE_PAYLOAD)

    orders_count: int | None = None
    avg_seconds: float | None = None
    source = "db"

    db = None
    try:
        db = models.SessionLocal()
        orders_count = int(
            db.query(func.count(models.Order.order_id))
            .filter(func.upper(models.Order.status).in_(COMPLETED_STATUSES))
            .scalar()
            or 0
        )

        # Sample up to 300 most recent completed orders with valid timestamps for real average time
        rows = (
            db.query(models.Order.created_at, models.Order.paid_at, models.Order.completed_at)
            .filter(
                func.upper(models.Order.status).in_(COMPLETED_STATUSES),
                models.Order.completed_at.isnot(None),
            )
            .order_by(models.Order.completed_at.desc())
            .limit(300)
            .all()
        )
        durations: list[float] = []
        for created_at, paid_at, completed_at in rows:
            start_ts = paid_at or created_at
            if start_ts is not None and completed_at is not None:
                try:
                    delta = (completed_at - start_ts).total_seconds()
                    # Ignore clock skew or multi-day outliers (> 24h)
                    if 1.0 <= delta <= 86400.0:
                        durations.append(delta)
                except Exception:
                    continue
        if durations:
            durations.sort()
            # Use trimmed mean (10%-90%) for realistic typical processing speed
            lo = int(len(durations) * 0.1)
            hi = max(lo + 1, int(len(durations) * 0.9))
            sample = durations[lo:hi]
            avg_seconds = sum(sample) / len(sample)
    except Exception:
        source = "unavailable"
        orders_count = None
        avg_seconds = None
    finally:
        if db is not None:
            try:
                db.close()
            except Exception:
                pass

    env_avg_label = str(os.environ.get("TRUST_AVG_TIME_LABEL") or "").strip()
    orders_display = f"{orders_count:,}".replace(",", ".") if (orders_count is not None and orders_count > 0) else "—"
    avg_display = _format_duration_vi(avg_seconds) if avg_seconds is not None else (env_avg_label or "—")
    support_label, support_url = _resolve_support_channel(cfg)

    payload = {
        "orders_processed": orders_count if (orders_count is not None and orders_count > 0) else None,
        "orders_processed_display": orders_display,
        "avg_processing_seconds": round(avg_seconds, 1) if avg_seconds is not None else None,
        "avg_processing_display": avg_display,
        "support_channel": support_label,
        "support_url": support_url,
        "source": source,
        "has_live_data": bool(orders_count and orders_count > 0),
    }

    if not bypass_cache:
        with _CACHE_LOCK:
            _CACHE_PAYLOAD = dict(payload)
            _CACHE_EXPIRES_AT = now + _CACHE_TTL_SECONDS

    return payload


def clear_trust_stats_cache() -> None:
    global _CACHE_PAYLOAD, _CACHE_EXPIRES_AT
    with _CACHE_LOCK:
        _CACHE_PAYLOAD = None
        _CACHE_EXPIRES_AT = 0.0
