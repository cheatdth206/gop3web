import os
import re
import time
import threading
import requests
from services.http_pool import DEFAULT_HTTP_TIMEOUT, pooled_get, pooled_post
import logging
from datetime import datetime, timedelta
from sqlalchemy import or_
from config_manager import config_manager
import models
from utils import now_gmt7
from services.telegram_bot import notify_payment_success
from services.partners import autonhanh_process_order, tangtim_process_order

logger = logging.getLogger("bank_service")

LOCKET_SHADOW_MODULE_URL = "https://raw.githubusercontent.com/dth20006/shadow/main/dth.sgmodule"

_last_bank_fetch = 0
_rate_limit_until = 0
_bank_fetch_lock = threading.Lock()
_BANK_FETCH_MIN_INTERVAL = 12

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


def parse_trans_time(tx):
    """Trích xuất và chuẩn hóa thời gian phát sinh giao dịch ngân hàng thành datetime (GMT+7)."""
    if not isinstance(tx, dict):
        return None
    raw_time = (
        tx.get("trans_time") or tx.get("transactionDate") or tx.get("time") or 
        tx.get("date") or tx.get("created_at") or tx.get("created_time")
    )
    if not raw_time:
        return None
    try:
        if isinstance(raw_time, (int, float)):
            if raw_time > 1e11:
                raw_time = raw_time / 1000.0
            return datetime.fromtimestamp(raw_time, tz=models.VN_TZ)
        if isinstance(raw_time, str):
            raw_time = raw_time.strip()
            if "T" in raw_time:
                cleaned = raw_time.replace("Z", "+00:00")
                return datetime.fromisoformat(cleaned).astimezone(models.VN_TZ)
            for fmt in ("%Y-%m-%d %H:%M:%S", "%d/%m/%Y %H:%M:%S", "%Y/%m/%d %H:%M:%S"):
                try:
                    return datetime.strptime(raw_time, fmt).replace(tzinfo=models.VN_TZ)
                except ValueError:
                    continue
    except Exception as exc:
        logger.debug("Failed parsing transaction time %r: %s", raw_time, exc)
    return None


def extract_transaction_details(item):
    tx = item
    if isinstance(item, dict):
        if "data" in item and isinstance(item["data"], dict):
            tx = item["data"].get("transaction") or item["data"]
        elif "transaction" in item and isinstance(item["transaction"], dict):
            tx = item["transaction"]

    trans_id = str(
        tx.get("trans_id")
        or tx.get("transId")
        or tx.get("app_trans_id")
        or tx.get("transaction_id")
        or tx.get("transactionId")
        or tx.get("id")
        or ""
    ).strip()
    raw_amt = (
        tx.get("transferAmount")
        or tx.get("transfer_amount")
        or tx.get("trans_amount")
        or tx.get("transaction_amount")
        or tx.get("amount")
        or tx.get("charge_amount")
        or tx.get("subtotal_amount")
        or tx.get("price")
        or 0
    )
    try:
        if isinstance(raw_amt, (int, float)):
            amount = int(abs(round(raw_amt)))
        else:
            amount_text = str(raw_amt).strip().replace("đ", "").replace("Đ", "").replace(" ", "")
            if re.fullmatch(r"-?\d+[.,]\d{1,2}", amount_text):
                amount = int(abs(float(amount_text.replace(",", "."))))
            else:
                digits = re.sub(r"\D", "", amount_text)
                amount = int(digits or 0)
    except Exception:
        amount = 0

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
        str(tx.get("app_trans_id") or "")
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
    return trans_id, amount, raw_desc


def create_zalopay_qr(amount, order_code):
    api_token = os.environ.get("THUEAPIBANK_ZALOPAY_TOKEN", "").strip()
    if not api_token:
        raise RuntimeError("THUEAPIBANK_ZALOPAY_TOKEN is not configured.")

    response = pooled_post(
        "https://thueapibank.vn/zalopay/qrcode",
        data={
            "token": api_token,
            "amount": int(amount),
            "message": str(order_code)
        },
        requests_mod=requests,
        timeout=DEFAULT_HTTP_TIMEOUT,
    )
    if response.status_code < 200 or response.status_code >= 300:
        raise RuntimeError(f"ZaloPay QR API returned HTTP {response.status_code}.")

    try:
        payload = response.json()
    except ValueError as exc:
        raise RuntimeError("ZaloPay QR API returned invalid JSON.") from exc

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
            logger.error(f"[mark_gift_ready_by_order Error] #{oid}: {gift_err}")
    if hasattr(models, "is_gift_order") and models.is_gift_order(db, order):
        return True
    targets = [
        str(getattr(order, attr, "") or "").strip().upper()
        for attr in ("target", "code", "username", "link", "uid")
    ]
    return gift_marked or ("GIFT_PENDING" in targets)


def _fulfill_paid_order(db, order, s_trans_id):
    oid = order.order_id.upper()
    order_dict = order.to_dict()
    notify_payment_success(order_dict, s_trans_id)

    from services.fulfillment import fulfill_single_order
    fulfill_single_order(
        oid,
        force=False,
        resolve_uid_remote=True,
        autonhanh_fn=autonhanh_process_order,
        tangtim_fn=tangtim_process_order,
        notify_fail=True,
    )
    if db is not None:
        db.expire_all()


def match_and_process_transactions(trans_list):
    if not trans_list:
        return []

    db = models.SessionLocal()
    matched_order_ids = []

    try:
        # Get all processed transaction IDs from DB
        processed_db_ids = {r[0] for r in db.query(models.ProcessedTransaction.transaction_id).all()}
        
        # Get active candidate orders (PENDING, EXPIRED within 24h, or PARTIAL_PAID)
        cutoff_time = now_gmt7() - timedelta(hours=24)
        active_orders = db.query(models.Order).filter(
            models.Order.status.in_(["PENDING", "EXPIRED", "PARTIAL_PAID"]),
            models.Order.created_at >= cutoff_time
        ).all()

        for item in trans_list:
            tx = item
            if isinstance(item, dict):
                if "data" in item and isinstance(item["data"], dict):
                    tx = item["data"].get("transaction") or item["data"]
                elif "transaction" in item and isinstance(item["transaction"], dict):
                    tx = item["transaction"]

            trans_id, amount, raw_desc = extract_transaction_details(item)
            s_trans_id = str(trans_id).strip()

            # TẦNG 1: Hardcoded / Seeded Idempotency Lock
            if not s_trans_id or s_trans_id in KNOWN_PROCESSED_TRANSACTIONS or s_trans_id in processed_db_ids or models.is_transaction_processed(s_trans_id):
                continue

            # TẦNG 4: Bộ lọc thời gian giao dịch (Chỉ xử lý trong vòng 60 phút gần nhất)
            tx_time = parse_trans_time(tx)
            if tx_time:
                diff_sec = (now_gmt7() - tx_time).total_seconds()
                if diff_sec > 3600:
                    logger.debug(f"[Tier 4 Time Window] Bỏ qua giao dịch cũ {s_trans_id} phát sinh {int(diff_sec/60)} phút trước (> 60 phút).")
                    continue

            clean_desc = clean_transaction_description(raw_desc)
            if not clean_desc:
                continue

            matched_this_item = False

            # Batch cart reconciliation (CART[A-Z0-9]{4,10}) before single-order matching
            if hasattr(models.Order, "batch_code"):
                batch_candidates = []
                for src, pat in (
                    (raw_desc or "", r'(?<![A-Z0-9])CART[A-Z0-9]{4,10}(?![A-Z0-9])'),
                    (raw_desc or "", r'CART[A-Z0-9]{4,10}'),
                    (clean_desc or "", r'CART[A-Z0-9]{4,10}'),
                ):
                    for m in re.finditer(pat, src, re.IGNORECASE):
                        bc = m.group(0).upper()
                        if bc not in batch_candidates:
                            batch_candidates.append(bc)

                if not batch_candidates and "CART" in clean_desc:
                    pending_batch_rows = db.query(models.Order.batch_code).filter(
                        models.Order.status == "PENDING",
                        models.Order.batch_code.isnot(None),
                    ).distinct().all()
                    for (bc_val,) in pending_batch_rows:
                        bc_up = str(bc_val or "").strip().upper()
                        if bc_up and bc_up in clean_desc and bc_up not in batch_candidates:
                            batch_candidates.append(bc_up)

                for bc in batch_candidates:
                    batch_orders = db.query(models.Order).filter(
                        models.Order.batch_code == bc,
                        models.Order.status == "PENDING",
                    ).all()
                    if not batch_orders:
                        continue

                    matched_this_item = True
                    now_ms = int(time.time() * 1000)
                    is_batch_expired = False
                    for bo in batch_orders:
                        exp_dt = bo.expires_at or (bo.created_at + timedelta(minutes=15) if bo.created_at else None)
                        exp_ms = models.dt_to_unix_ms(exp_dt) if exp_dt else None
                        if bo.status == "EXPIRED" or (exp_ms is not None and now_ms > exp_ms):
                            is_batch_expired = True
                            break

                    batch_total = sum(int(o.amount or 0) for o in batch_orders)
                    if is_batch_expired:
                        batch_oids = [o.order_id for o in batch_orders]
                        db.query(models.Order).filter(
                            models.Order.order_id.in_(batch_oids),
                            models.Order.status == "PENDING",
                        ).update({
                            "status": "EXPIRED",
                            "partner_status": "LATE_PAYMENT_REVIEW",
                            "bank_trans_id": s_trans_id,
                        }, synchronize_session=False)
                        db.commit()
                        db.expire_all()
                        models.record_processed_transaction(
                            trans_id=s_trans_id,
                            amount=amount,
                            description=raw_desc[:500],
                            bank_name="BVBank - ZaloPay (99ZP24261M43061759)",
                            matched_order_id=bc,
                        )
                        KNOWN_PROCESSED_TRANSACTIONS.add(s_trans_id)
                        processed_db_ids.add(s_trans_id)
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

                    if amount >= batch_total:
                        batch_oids = [o.order_id for o in batch_orders]
                        affected_batch = db.query(models.Order).filter(
                            models.Order.order_id.in_(batch_oids),
                            models.Order.status == "PENDING",
                            or_(models.Order.is_notified == False, models.Order.is_notified.is_(None))
                        ).update({
                            "status": "PAID",
                            "is_notified": True,
                            "bank_trans_id": s_trans_id,
                            "paid_at": now_gmt7(),
                        }, synchronize_session=False)
                        db.commit()
                        db.expire_all()

                        models.record_processed_transaction(
                            trans_id=s_trans_id,
                            amount=amount,
                            description=raw_desc[:500],
                            bank_name="BVBank - ZaloPay (99ZP24261M43061759)",
                            matched_order_id=bc,
                        )
                        KNOWN_PROCESSED_TRANSACTIONS.add(s_trans_id)
                        processed_db_ids.add(s_trans_id)

                        if affected_batch > 0:
                            confirmed_oids = []
                            for bo_oid in batch_oids:
                                fresh_order = db.get(models.Order, bo_oid)
                                if not fresh_order or fresh_order.status != "PAID" or fresh_order.bank_trans_id != s_trans_id:
                                    continue
                                matched_order_ids.append(bo_oid)
                                confirmed_oids.append(bo_oid)
                                try:
                                    notify_payment_success(fresh_order.to_dict(), s_trans_id)
                                except Exception:
                                    pass
                            if confirmed_oids:
                                from services.fulfillment import fulfill_cart_batch
                                fulfill_cart_batch(
                                    bc,
                                    force=False,
                                    resolve_uid_remote=True,
                                    autonhanh_fn=autonhanh_process_order,
                                    tangtim_fn=tangtim_process_order,
                                    notify_fail=True,
                                )
                                db.expire_all()
                        break

                    elif 0 < amount < batch_total:
                        from services.telegram_bot import send_telegram_msg, _send_msg_with_optional_markup
                        kb = None
                        try:
                            from services.telegram_admin_bot import build_unmatched_alert_keyboard
                            kb = build_unmatched_alert_keyboard(s_trans_id)
                        except Exception:
                            kb = None
                        _send_msg_with_optional_markup(
                            send_telegram_msg,
                            f"⚠️ <b>[CẢNH BÁO CHUYỂN THIẾU TIỀN GIỎ HÀNG #{bc}]</b>\n"
                            f"• Số tiền cần chuyển: <b>{batch_total:,}đ</b>\n"
                            f"• Số tiền ĐÃ chuyển: <b>{amount:,}đ</b> (Thiếu: {batch_total - amount:,}đ)\n"
                            f"• Mã giao dịch: <code>{s_trans_id}</code>",
                            reply_markup=kb,
                        )
                        break

            if matched_this_item:
                continue

            for candidate_order in active_orders:
                order = db.get(models.Order, candidate_order.order_id)
                if not order:
                    continue
                oid = order.order_id.upper()
                clean_oid = re.sub(r'[^A-Z0-9]', '', oid)

                # TẦNG 3: Kiểm tra trạng thái đơn hàng & cờ đã thông báo trước khi xử lý
                if order.status in ("paid", "completed", "PAID", "COMPLETED") or getattr(order, "is_notified", False) is True:
                    logger.info(f"[Tier 3 Order Check] Đơn #{oid} đã được xử lý thanh toán trước đó (status={order.status}, is_notified={getattr(order, 'is_notified', False)}). Bỏ qua gửi Telegram.")
                    continue

                # Regex bóc tách mã đơn chuẩn hóa: Prefix (CS, LK, TT, PR) + 4-10 ký tự [A-Z0-9]
                extracted_oids = [m.group(0).strip().upper() for m in re.finditer(r'(?:^|\s)(CS|LK|TT|PR|HL)[A-Z0-9]{4,10}(?:\s|$)', raw_desc, re.IGNORECASE)]
                is_matched = bool((oid in extracted_oids) or (clean_oid in extracted_oids) or (oid in clean_desc) or (clean_oid in clean_desc))

                if is_matched:
                    matched_this_item = True
                    expected_amount = order.amount

                    now_dt = now_gmt7()
                    exp_dt = order.expires_at or (order.created_at + timedelta(minutes=15) if order.created_at else None)
                    exp_ms = models.dt_to_unix_ms(exp_dt) if exp_dt else None
                    is_order_expired = (
                        order.status == "EXPIRED"
                        or (exp_ms is not None and int(time.time() * 1000) > exp_ms)
                    )

                    if is_order_expired:
                        # Late payment after 15m expiry: DO NOT auto-activate; flag for admin review/refund
                        db.query(models.Order).filter(
                            models.Order.order_id == oid,
                            models.Order.status.in_(["PENDING", "EXPIRED", "PARTIAL_PAID"]),
                        ).update({
                            "status": "EXPIRED",
                            "partner_status": "LATE_PAYMENT_REVIEW",
                            "bank_trans_id": s_trans_id,
                        }, synchronize_session=False)
                        db.commit()
                        db.expire_all()

                        models.record_processed_transaction(
                            trans_id=s_trans_id,
                            amount=amount,
                            description=raw_desc[:500],
                            bank_name="BVBank - ZaloPay (99ZP24261M43061759)",
                            matched_order_id=oid
                        )
                        KNOWN_PROCESSED_TRANSACTIONS.add(s_trans_id)
                        processed_db_ids.add(s_trans_id)

                        unmatched_existing = db.query(models.UnmatchedTransaction).filter_by(trans_id=s_trans_id).first()
                        if not unmatched_existing:
                            db.add(models.UnmatchedTransaction(
                                trans_id=s_trans_id,
                                amount=amount,
                                description=f"[LATE_EXPIRED #{oid}] {raw_desc[:450]}",
                                bank_name="BVBank - ZaloPay (99ZP24261M43061759)",
                                trans_time=now_dt,
                                status="PENDING",
                                matched_order_id=oid,
                            ))
                            db.commit()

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
                            f"• Mã đơn: <b>#{oid}</b> (Đã EXPIRED)\n"
                            f"• Dịch vụ: <b>{order.package_name}</b>\n"
                            f"• Số tiền nhận: <b>{amount:,}đ</b> (Đơn: {expected_amount:,}đ)\n"
                            f"• Số Zalo khách: <code>{order.zalo or 'Không có'}</code>\n"
                            f"• Mã giao dịch: <code>{s_trans_id}</code>\n"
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
                        continue

                    if amount >= expected_amount:
                        # Full payment - Atomic update (Chỉ update khi PENDING/PARTIAL_PAID và chưa notified)
                        affected = db.query(models.Order).filter(
                            models.Order.order_id == oid,
                            models.Order.status.in_(["PENDING", "PARTIAL_PAID"]),
                            or_(models.Order.is_notified == False, models.Order.is_notified.is_(None))
                        ).update({
                            "status": "PAID",
                            "is_notified": True,
                            "bank_trans_id": s_trans_id,
                            "paid_at": now_gmt7()
                        }, synchronize_session=False)

                        # Ghi nhận ngay transaction_id đã xử lý bất kể affected (idempotent lock)
                        db.commit()
                        db.expire_all()
                        models.record_processed_transaction(
                            trans_id=s_trans_id,
                            amount=amount,
                            description=raw_desc[:500],
                            bank_name="BVBank - ZaloPay (99ZP24261M43061759)",
                            matched_order_id=oid
                        )
                        KNOWN_PROCESSED_TRANSACTIONS.add(s_trans_id)
                        processed_db_ids.add(s_trans_id)

                        if affected == 1:
                            matched_order_ids.append(oid)
                            order = db.get(models.Order, oid)
                            if not order:
                                continue

                            # TẦNG 3: Gửi Telegram đúng 1 lần duy nhất + Gift / Partner fulfillment
                            _fulfill_paid_order(db, order, s_trans_id)
                    
                    elif 0 < amount < expected_amount:
                        # Partial payment
                        db.query(models.Order).filter_by(order_id=oid).update({
                            "status": "PARTIAL_PAID",
                            "bank_trans_id": s_trans_id,
                            "paid_at": now_gmt7()
                        }, synchronize_session=False)
                        db.commit()
                        db.expire_all()
                        order = db.get(models.Order, oid)
                        if not order:
                            continue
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
                            f"• Mã đơn: <b>#{oid}</b>\n"
                            f"• Dịch vụ: <b>{order.package_name}</b>\n"
                            f"• Số tiền cần chuyển: <b>{expected_amount:,}đ</b>\n"
                            f"• Số tiền ĐÃ chuyển: <b>{amount:,}đ</b> (Thiếu: {expected_amount - amount:,}đ)\n"
                            f"• Số Zalo khách: <code>{order.zalo or 'Không có'}</code>\n"
                            f"• Mã giao dịch: <code>{s_trans_id}</code>\n"
                            f"• Nội dung: <i>{raw_desc[:200]}</i>\n"
                            f"━━━━━━━━━━━━━━━━━━\n"
                            f"👉 Vui lòng liên hệ khách hoặc xử lý thủ công!",
                            reply_markup=kb_partial,
                        )

            if not matched_this_item and amount > 0:
                unmatched_existing = db.query(models.UnmatchedTransaction).filter_by(trans_id=s_trans_id).first()
                if not unmatched_existing:
                    db.add(models.UnmatchedTransaction(
                        trans_id=s_trans_id,
                        amount=amount,
                        description=raw_desc[:500],
                        bank_name="BVBank - ZaloPay (99ZP24261M43061759)",
                        trans_time=now_gmt7(),
                        status="PENDING"
                    ))
                    db.commit()
                    try:
                        from services.telegram_bot import notify_unmatched_transaction
                        notify_unmatched_transaction(s_trans_id, amount, raw_desc, "BVBank - ZaloPay")
                    except Exception:
                        pass

        # Check for expired pending orders (> 15 minutes)
        models.expire_stale_qr_orders()

    except Exception as e:
        db.rollback()
        logger.error(f"[match_and_process_transactions Error] {e}")
    finally:
        db.close()

    return matched_order_ids


def fetch_and_sync_zalopay_bank(force=False):
    """
    Quét API ZaloPay/BVBank qua thueapibank.vn có kiểm soát cooldown và rate limit an toàn.
    Tự động khớp đơn hàng PENDING trong cơ sở dữ liệu ACID.
    """
    global _last_bank_fetch, _rate_limit_until
    if not _bank_fetch_lock.acquire(blocking=False):
        return {"status": "skipped", "msg": "Bank sync already in progress"}

    try:
        now = time.time()
        if now < _rate_limit_until:
            return {"status": "rate_limited", "wait_seconds": int(_rate_limit_until - now)}

        if not force and now - _last_bank_fetch < _BANK_FETCH_MIN_INTERVAL:
            return {"status": "skipped", "msg": f"Cooldown {int(_BANK_FETCH_MIN_INTERVAL)}s active"}

        cfg = config_manager.load_config()
        pay_cfg = cfg.get("payment", {})
        tapi = pay_cfg.get("thueapibank", {})
        if not tapi.get("enabled", True):
            return {"status": "disabled", "msg": "Quét ngân hàng tự động đang tắt"}

        api_token = (
            os.environ.get("THUEAPIBANK_ZALOPAY_TOKEN")
            or tapi.get("token")
            or pay_cfg.get("thueapibank_token")
            or os.environ.get("THUEAPIBANK_TOKEN")
            or ""
        ).strip()
        if not api_token:
            return {"status": "unconfigured", "msg": "Chưa cấu hình THUEAPIBANK_TOKEN"}
        api_url = f"https://thueapibank.vn/historyapizalopay/{api_token}"

        try:
            _last_bank_fetch = now
            r = pooled_get(
                api_url,
                headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) DTH-BankSync/2.0"},
                requests_mod=requests,
                timeout=DEFAULT_HTTP_TIMEOUT,
            )

            if r.status_code == 429:
                _rate_limit_until = now + 60
                return {"status": "rate_limited", "msg": "429 backoff 60s"}

            if r.status_code == 200:
                data = r.json()
                trans_list = []
                if isinstance(data, dict):
                    trans_list = data.get("data") or data.get("transactions") or data.get("records") or []
                    if isinstance(trans_list, dict):
                        trans_list = list(trans_list.values())
                elif isinstance(data, list):
                    trans_list = data

                if len(trans_list) > 15:
                    timed_transactions = [
                        (parse_trans_time(item), index, item)
                        for index, item in enumerate(trans_list)
                    ]
                    if all(trans_time is not None for trans_time, _, _ in timed_transactions):
                        trans_list = [
                            item for _, _, item in sorted(
                                timed_transactions,
                                key=lambda entry: entry[0],
                                reverse=True
                            )[:15]
                        ]
                    else:
                        trans_list = trans_list[:15]

                matched = match_and_process_transactions(trans_list)
                return {"status": "success", "matched": matched, "count": len(trans_list)}

            return {"status": "error", "http_code": r.status_code}

        except Exception as e:
            return {"status": "error", "error": str(e)}
    finally:
        _bank_fetch_lock.release()


def check_bank_transactions(force=False):
    """Kiểm tra đối soát biến động ngân hàng tự động (alias cho fetch_and_sync_zalopay_bank)."""
    return fetch_and_sync_zalopay_bank(force=force)


def check_mbbank_transactions(force=False):
    """Kiểm tra đối soát MBBank / BVBank tự động."""
    return fetch_and_sync_zalopay_bank(force=force)
