from config_manager import payment_default
#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
check_bank.py - Công Cụ Quét & Khớp Tiền Tự Động Cho DTH Portal
Hỗ trợ:
  1. Quét trực tiếp 1 lần: python check_bank.py
  2. Vòng lặp tự động (loop): python check_bank.py --loop 10
  3. Xem chi tiết giao dịch từ thueapibank: python check_bank.py --raw
"""

import sys
import os
import time
import json
import argparse
from datetime import datetime

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

try:
    from config_manager import config_manager, load_local_env_file
    load_local_env_file()
    import models
    from services.bank import fetch_and_sync_zalopay_bank
except ImportError as e:
    print(f"❌ Không thể import module hệ thống: {e}")
    sys.exit(1)


def print_banner():
    print("=" * 65)
    print(" 🚀 DTH PORTAL - HỆ THỐNG AUTO THANH TOÁN ZALOPAY / BVBANK")
    print("    Gộp Chung Sức • Locket Gold • Mạng Xã Hội")
    print("=" * 65)


def _load_pending_orders_from_db():
    models.init_db()
    factory = getattr(models.SessionLocal, "session_factory", None)
    db = factory() if callable(factory) else models.SessionLocal()
    try:
        rows = (
            db.query(models.Order)
            .filter(models.Order.status.in_(["PENDING", "PARTIAL_PAID"]))
            .order_by(models.Order.created_at.desc())
            .all()
        )
        return [o.to_dict() for o in rows]
    except Exception:
        try:
            db.rollback()
        except Exception:
            pass
        raise
    finally:
        db.close()


def run_single_check():
    cfg = config_manager.load_config() or {}
    pay = cfg.get("payment", {}) or {}
    tapi = pay.get("thueapibank", {}) or {}
    token = (
        os.environ.get("THUEAPIBANK_ZALOPAY_TOKEN")
        or tapi.get("token")
        or pay.get("thueapibank_token")
        or os.environ.get("THUEAPIBANK_TOKEN")
        or ""
    ).strip()
    phone = tapi.get("phone") or payment_default("phone")
    acc_no = pay.get("account_number") or payment_default("account_number")
    acc_name = pay.get("account_name") or payment_default("account_name")

    print(f"\n⏰ Thời gian: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"🏦 Tài khoản nhận: {'đã cấu hình' if acc_no and acc_name else 'chưa cấu hình'} | SĐT ZaloPay: {'đã cấu hình' if phone else 'chưa cấu hình'}")
    masked_tok = f"{token[:6]}...{token[-4:]}" if len(token) > 12 else ("(chưa cấu hình)" if not token else "****")
    print(f"🔑 Token thueapibank: {masked_tok}")

    pending = _load_pending_orders_from_db()
    print(f"📋 Số đơn đang chờ thanh toán (PENDING/PARTIAL_PAID): {len(pending)}")
    for p in pending[:5]:
        print(f"   • Đơn: {p.get('order_id')} | Tiền: {p.get('amount_formatted', p.get('amount'))} | Dịch vụ: {p.get('package_name')}")

    print("\n🔍 Đang gọi thueapibank.vn kiểm tra giao dịch (SQLAlchemy DB-backed)...")
    result = fetch_and_sync_zalopay_bank(force=True) or {}

    status = result.get("status")
    matched = result.get("matched", [])

    if status == "success":
        if matched:
            print(f"🎉 KHỚP THÀNH CÔNG {len(matched)} ĐƠN HÀNG:")
            for m in matched:
                print(f"   ✅ Đơn #{m} -> Đã duyệt & tự động chuyển sang trạng thái xử lý!")
        else:
            print("ℹ️ Chưa có giao dịch mới khớp với các đơn PENDING.")
    elif status == "rate_limited":
        print(f"⏳ Cảnh báo giãn cách chống spam: {result.get('msg') or result.get('wait_seconds')}")
    else:
        print(f"❌ Lỗi: {result.get('msg') or result.get('error') or status}")


def run_raw_view():
    import requests
    cfg = config_manager.load_config() or {}
    pay = cfg.get("payment", {}) or {}
    tapi = pay.get("thueapibank", {}) or {}
    token = (
        os.environ.get("THUEAPIBANK_ZALOPAY_TOKEN")
        or tapi.get("token")
        or pay.get("thueapibank_token")
        or os.environ.get("THUEAPIBANK_TOKEN")
        or ""
    ).strip()
    if not token:
        print("❌ Chưa cấu hình THUEAPIBANK_TOKEN.")
        return
    url = f"https://thueapibank.vn/historyapizalopay/{token}"
    print("🔍 Đang lấy dữ liệu thô từ thueapibank.vn...")
    try:
        r = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=15)
        print(f"HTTP Status: {r.status_code}")
        print(json.dumps(r.json(), indent=2, ensure_ascii=False))
    except Exception as e:
        print(f"Lỗi: {e}")


def main():
    parser = argparse.ArgumentParser(description="Tool kiểm tra và khớp tiền thanh toán ZaloPay")
    parser.add_argument("--loop", type=int, default=0, help="Chạy lặp lại sau mỗi N giây (ví dụ: --loop 10)")
    parser.add_argument("--raw", action="store_true", help="Xem chi tiết JSON thô từ thueapibank")
    args = parser.parse_args()

    print_banner()

    if args.raw:
        run_raw_view()
        return

    if args.loop > 0:
        interval = max(5, args.loop)
        print(f"🔄 Bắt đầu vòng lặp quét tự động mỗi {interval} giây... (Bấm Ctrl + C để dừng)\n")
        try:
            while True:
                run_single_check()
                time.sleep(interval)
        except KeyboardInterrupt:
            print("\n👋 Đã dừng tool.")
    else:
        run_single_check()


if __name__ == "__main__":
    main()

