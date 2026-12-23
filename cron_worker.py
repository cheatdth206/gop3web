#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
cron_worker.py - Tiến trình chạy nền độc lập cho DTH Portal
Tự động quét tiền từ thueapibank và đồng bộ trạng thái đơn hàng định kỳ.
"""

import sys
import os
import time
from datetime import datetime

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from config_manager import load_local_env_file
load_local_env_file()

import models
from services.bank import fetch_and_sync_zalopay_bank


def _count_pending_orders_db() -> int:
    factory = getattr(models.SessionLocal, "session_factory", None)
    db = factory() if callable(factory) else models.SessionLocal()
    try:
        return db.query(models.Order).filter(
            models.Order.status.in_(["PENDING", "PARTIAL_PAID"])
        ).count()
    except Exception:
        try:
            db.rollback()
        except Exception:
            pass
        raise
    finally:
        db.close()


def main():
    models.init_db()
    print("=" * 60)
    print(" 🚀 DTH PORTAL CRON WORKER - QUÉT TIỀN & HỦY ĐƠN QUÁ HẠN (DB)")
    print("=" * 60)
    interval = 30
    last_expire_ts = 0.0
    last_watchdog_ts = 0.0
    delay = interval
    while True:
        try:
            now_mono = time.monotonic()
            if now_mono - last_expire_ts >= 60:
                expired_count = models.expire_stale_qr_orders()
                last_expire_ts = now_mono
                if expired_count:
                    print(f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] ⏱️ Đã hủy {expired_count} đơn VietQR quá 15 phút.")

            now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            pending_count = _count_pending_orders_db()
            print(f"[{now_str}] Đang quét DB (Đơn chờ: {pending_count})...", end="", flush=True)

            res = fetch_and_sync_zalopay_bank(force=False) or {}
            if not res.get("ok", res.get("success", False)):
                delay = max(min(delay * 2, 300), int(res.get("wait_seconds") or 0))
                print(f"Bank scan failed: {res.get('status')} HTTP={res.get('http_code')} retry={delay}s", flush=True)
            else:
                delay = interval
            matched = res.get("matched", [])
            if matched:
                print(f" 🎉 Khớp {len(matched)} đơn: {matched}")
            else:
                print(f" {res.get('msg') or res.get('status') or 'OK'}")

            if now_mono - last_watchdog_ts >= 30:
                last_watchdog_ts = now_mono
                try:
                    from services.admin_watchdog import run_admin_watchdog_checks
                    run_admin_watchdog_checks()
                except Exception as wd_err:
                    print(f" [Watchdog warn] {wd_err}")

        except Exception as e:
            delay = min(delay * 2, 300)
            print(f"Worker error: {type(e).__name__} retry={delay}s", flush=True)

        # Keep the watchdog responsive even during provider backoff.
        remaining = delay
        while remaining > 0:
            wait = min(30, remaining)
            time.sleep(wait)
            remaining -= wait
            try:
                from services.admin_watchdog import check_bank_scan_stale_watchdog
                check_bank_scan_stale_watchdog()
            except Exception:
                pass

if __name__ == "__main__":
    main()

