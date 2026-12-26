"""Marketing growth services:
- #139 Lead capture popup (validation, honeypot, 3/hr IP limit, 30-day dedup)
- #140 Onboarding welcome drip (steps 0..3, VN 22:00-07:00 quiet hours, order skip, opt-out)
- #141 Monthly bestsellers leaderboard (1h cache, min threshold hiding, current & previous month)
- #142 Real service stock slots + daily reset countdown (auto from completed orders)
- #144 Verified order reviews + single-use 30-day reward coupons (max 2/month/user, AggregateRating >= 3)
"""

from __future__ import annotations

import csv
import hashlib
import hmac
import io
import re
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

import models
from models_growth_security import (
    MarketingLead,
    OnboardingQueue,
    RewardCoupon,
    ServiceOrderReview,
    ServiceStock,
    ensure_growth_security_tables,
)
from services.affiliate_v2 import COMPLETED_ORDER_STATUSES
from services.ai_common import InMemoryHashCache, InMemoryRateLimiter
from services.catalog_registry import _safe_json_ld, get_service_landing_list, get_services_catalog
from services.data_crypto import (
    decrypt,
    encrypt,
    hmac_lookup_hash,
    is_encryption_enabled,
    mask_sensitive,
    normalize_phone_canonical,
)
from utils import now_gmt7
from validation import sanitize_csv_cell

VN_TZ = timezone(timedelta(hours=7))

LEAD_RATE_LIMITER = InMemoryRateLimiter(max_requests=3, window_seconds=3600.0)
REVIEW_RATE_LIMITER = InMemoryRateLimiter(max_requests=3, window_seconds=86400.0)
BESTSELLER_CACHE = InMemoryHashCache(ttl_seconds=3600.0, max_entries=16)

_EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}$")
_TG_RE = re.compile(r"^(?:@?[A-Za-z0-9_]{5,32}|\d{5,15})$")

ONBOARDING_STEPS: tuple[dict[str, Any], ...] = (
    {
        "step": 0,
        "delay_hours": 5.0 / 60.0,  # 5 minutes
        "title": "Chào mừng đến với DTHub!",
        "template": (
            "Chào mừng bạn đến với DTHub! Hướng dẫn 3 bước nhanh:\n"
            "1) Chọn dịch vụ & gói phù hợp\n"
            "2) Quét mã VietQR thanh toán tự động\n"
            "3) Theo dõi tiến độ đơn ngay trên web hoặc Telegram."
        ),
    },
    {
        "step": 1,
        "delay_hours": 24.0,
        "title": "Top dịch vụ bán chạy tháng này",
        "template": "Gợi ý các dịch vụ đang được đặt nhiều nhất tại DTHub:\n{top_services}",
    },
    {
        "step": 2,
        "delay_hours": 72.0,
        "title": "Quà nhỏ cho đơn đầu tiên",
        "template": "Tặng bạn mã giảm giá ưu đãi cho đơn tiếp theo tại DTHub: {coupon_line}",
    },
    {
        "step": 3,
        "delay_hours": 168.0,
        "title": "Bạn cần DTHub hỗ trợ gì không?",
        "template": (
            "Đã 7 ngày kể từ khi bạn tham gia DTHub. Nếu cần tư vấn gói phù hợp hoặc hỗ trợ đặt đơn, "
            "cứ nhắn ngay cho đội ngũ nhé! (Bấm 'Dừng nhận tin' bất cứ lúc nào nếu không muốn nhận nhắc)."
        ),
    },
)


def reset_growth_runtime_state() -> None:
    LEAD_RATE_LIMITER.reset()
    REVIEW_RATE_LIMITER.reset()
    BESTSELLER_CACHE.clear()


# ---------------------------------------------------------------------------
# #139 — Marketing Leads
# ---------------------------------------------------------------------------
def validate_lead_contact(contact_type: str, contact: str) -> tuple[bool, str, str]:
    ctype = str(contact_type or "").strip().lower()
    raw = str(contact or "").strip()
    if ctype == "zalo":
        norm = normalize_phone_canonical(raw)
        if not re.fullmatch(r"0[0-9]{8,10}", norm):
            return False, "", "Số Zalo không hợp lệ (cần 9–11 chữ số Việt Nam)."
        return True, norm, ""
    if ctype == "telegram":
        cleaned = raw.lstrip("@")
        if not _TG_RE.fullmatch(raw):
            return False, "", "Tài khoản Telegram không hợp lệ (ví dụ @username hoặc chat ID)."
        return True, f"@{cleaned}" if not cleaned.isdigit() else cleaned, ""
    if ctype == "email":
        norm = raw.lower()
        if not _EMAIL_RE.fullmatch(norm) or len(norm) > 160:
            return False, "", "Địa chỉ email không hợp lệ."
        return True, norm, ""
    return False, "", "Vui lòng chọn kênh Zalo, Telegram hoặc Email."


def create_marketing_lead(
    *,
    contact_type: str,
    contact: str,
    name: str = "",
    source_page: str = "/",
    utm: str = "",
    honeypot: str = "",
    client_ip: str = "127.0.0.1",
) -> tuple[dict[str, Any], int]:
    ensure_growth_security_tables()
    if str(honeypot or "").strip():
        return {"ok": True, "msg": "Cảm ơn bạn đã để lại thông tin."}, 200

    allowed, retry_after = LEAD_RATE_LIMITER.check_and_consume(f"lead:{client_ip}")
    if not allowed:
        return {
            "ok": False,
            "error": "Bạn gửi quá nhiều lần trong 1 giờ. Vui lòng thử lại sau ít phút.",
            "retry_after": retry_after,
        }, 429

    ok, norm_contact, err = validate_lead_contact(contact_type, contact)
    if not ok:
        return {"ok": False, "error": err}, 400

    ctype = str(contact_type).strip().lower()
    c_hash = hmac_lookup_hash(f"{ctype}:{norm_contact}", normalizer="raw")
    cutoff = datetime.now(timezone.utc) - timedelta(days=30)

    db = models.SessionLocal()
    try:
        dup = (
            db.query(MarketingLead.id)
            .filter(MarketingLead.contact_hash == c_hash, MarketingLead.created_at >= cutoff)
            .first()
        )
        if dup is not None:
            return {
                "ok": False,
                "duplicate": True,
                "msg": "Liên hệ này đã có trong danh sách chăm sóc.",
            }, 409

        stored = encrypt(norm_contact, with_prefix=True) if is_encryption_enabled() else norm_contact
        row = MarketingLead(
            contact_type=ctype,
            contact=stored[:255],
            contact_hash=c_hash,
            name=str(name or "").strip()[:120],
            source_page=str(source_page or "/").strip()[:240],
            utm=str(utm or "").strip()[:240],
            status="new",
            note="",
            created_at=datetime.now(timezone.utc),
        )
        db.add(row)
        db.commit()
        db.refresh(row)
        return {"ok": True, "id": row.id, "msg": "Đã lưu thông tin! DTHub sẽ hỗ trợ bạn sớm."}, 201
    except Exception:
        db.rollback()
        return {"ok": False, "error": "Không thể lưu thông tin lúc này."}, 500
    finally:
        db.close()


def serialize_lead(row: MarketingLead, *, decrypt_for_admin: bool = True) -> dict[str, Any]:
    raw_contact = decrypt(row.contact) if decrypt_for_admin else row.contact
    quick_url = ""
    if row.contact_type == "zalo":
        quick_url = f"https://zalo.me/{normalize_phone_canonical(raw_contact)}"
    elif row.contact_type == "telegram":
        handle = raw_contact.lstrip("@")
        if handle and not handle.isdigit():
            quick_url = f"https://t.me/{handle}"
    return {
        "id": row.id,
        "contact_type": row.contact_type,
        "contact": raw_contact,
        "contact_masked": mask_sensitive(raw_contact, style="email" if row.contact_type == "email" else "phone"),
        "name": row.name,
        "source_page": row.source_page,
        "utm": row.utm,
        "status": row.status,
        "note": row.note,
        "quick_url": quick_url,
        "created_at": row.created_at.isoformat() if row.created_at else "",
    }


def export_leads_csv(leads: list[dict[str, Any]]) -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["ID", "Kenh", "Lien he", "Ten", "Trang nguon", "UTM", "Trang thai", "Ghi chu", "Ngay tao"])
    for item in leads:
        w.writerow([
            sanitize_csv_cell(item.get("id")),
            sanitize_csv_cell(item.get("contact_type")),
            sanitize_csv_cell(item.get("contact")),
            sanitize_csv_cell(item.get("name")),
            sanitize_csv_cell(item.get("source_page")),
            sanitize_csv_cell(item.get("utm")),
            sanitize_csv_cell(item.get("status")),
            sanitize_csv_cell(item.get("note")),
            sanitize_csv_cell(item.get("created_at")),
        ])
    return ("\ufeff" + buf.getvalue()).encode("utf-8")


# ---------------------------------------------------------------------------
# #140 — Onboarding Welcome Drip Queue
# ---------------------------------------------------------------------------
def shift_out_of_quiet_hours_vn(dt_utc: datetime) -> datetime:
    """Ensure send_at is never inside 22:00-07:00 VN time; shift to 08:00 VN."""
    aware_utc = dt_utc.replace(tzinfo=timezone.utc) if dt_utc.tzinfo is None else dt_utc.astimezone(timezone.utc)
    vn_dt = aware_utc.astimezone(VN_TZ)
    if vn_dt.hour >= 22:
        next_morning = (vn_dt + timedelta(days=1)).replace(hour=8, minute=0, second=0, microsecond=0)
        return next_morning.astimezone(timezone.utc)
    if vn_dt.hour < 7:
        same_morning = vn_dt.replace(hour=8, minute=0, second=0, microsecond=0)
        return same_morning.astimezone(timezone.utc)
    return aware_utc


def enqueue_onboarding_for_user(
    *,
    user_id: str | None = None,
    chat_id: str | None = None,
    now_utc: datetime | None = None,
) -> list[int]:
    ensure_growth_security_tables()
    uid = str(user_id or "").strip() or None
    cid = str(chat_id or "").strip() or None
    recipient_key = uid or (f"tg:{cid}" if cid else "")
    if not recipient_key:
        return []

    base_now = now_utc or datetime.now(timezone.utc)
    db = models.SessionLocal()
    created_ids: list[int] = []
    try:
        for spec in ONBOARDING_STEPS:
            step_num = int(spec["step"])
            exists = (
                db.query(OnboardingQueue.id)
                .filter(OnboardingQueue.recipient_key == recipient_key, OnboardingQueue.step == step_num)
                .first()
            )
            if exists is not None:
                continue
            target_send = shift_out_of_quiet_hours_vn(base_now + timedelta(hours=float(spec["delay_hours"])))
            row = OnboardingQueue(
                recipient_key=recipient_key,
                user_id=uid,
                chat_id=cid,
                step=step_num,
                send_at=target_send,
                status="pending",
                created_at=base_now,
            )
            db.add(row)
            db.flush()
            created_ids.append(row.id)
        db.commit()
        return created_ids
    except Exception:
        db.rollback()
        return []
    finally:
        db.close()


def _user_has_completed_order(db, user_id: str | None, chat_id: str | None) -> bool:
    if not user_id and not chat_id:
        return False
    # Check AuthUser phone/username match against completed orders
    phones: set[str] = set()
    if user_id:
        user = db.query(models.AuthUser).filter(models.AuthUser.id == user_id).first()
        if user and user.phone:
            phones.add(normalize_phone_canonical(user.phone))
    if not phones and not user_id:
        return False
    q = db.query(models.Order).filter(models.Order.status.in_(list(COMPLETED_ORDER_STATUSES)))
    for od in q.order_by(models.Order.created_at.desc()).limit(200).all():
        od_phone = normalize_phone_canonical(decrypt(od.zalo) if od.zalo else "")
        if od_phone and od_phone in phones:
            return True
        if user_id and str(od.username or "").strip() == str(user_id):
            return True
    return False


def _build_onboarding_message(db, step_num: int, recipient_key: str) -> str:
    spec = next((s for s in ONBOARDING_STEPS if s["step"] == step_num), ONBOARDING_STEPS[0])
    tpl = str(spec["template"])
    if step_num == 1:
        top = get_monthly_bestsellers(month_offset=0, min_display_orders=1)
        items = top.get("items") or []
        if items:
            lines = [f"• #{it['rank']} {it['service_name']}" for it in items[:5]]
            top_str = "\n".join(lines)
        else:
            svcs = get_service_landing_list()[:4]
            top_str = "\n".join(f"• {s.get('name') or s.get('slug')}" for s in svcs) or "• Các gói MXH & Locket tự động"
        return tpl.format(top_services=top_str)
    if step_num == 2:
        code = f"WELCOME{secrets.token_hex(2).upper()}"
        coupon = RewardCoupon(
            code=code,
            discount_type="percent",
            value=5,
            min_order=20000,
            max_uses=1,
            used_count=0,
            owner_user_id=recipient_key,
            expires_at=datetime.now(timezone.utc) + timedelta(days=14),
            active=True,
            created_at=datetime.now(timezone.utc),
        )
        db.add(coupon)
        return tpl.format(coupon_line=f"{code} (giảm 5% đơn từ 20.000đ, hạn 14 ngày)")
    return tpl


def onboarding_opt_out_token(recipient_key: str) -> str:
    """HMAC proof that an opt-out request comes from a link issued to this recipient."""
    from services.auth_session import get_session_secret

    msg = f"onboarding-opt-out:{recipient_key}".encode("utf-8")
    return hmac.new(get_session_secret(), msg, hashlib.sha256).hexdigest()


def opt_out_onboarding(recipient_key: str) -> int:
    ensure_growth_security_tables()
    db = models.SessionLocal()
    try:
        rows = (
            db.query(OnboardingQueue)
            .filter(OnboardingQueue.recipient_key == str(recipient_key), OnboardingQueue.status == "pending")
            .all()
        )
        for r in rows:
            r.status = "skipped"
        db.commit()
        return len(rows)
    finally:
        db.close()


def process_onboarding_queue(
    *,
    now_utc: datetime | None = None,
    telegram_sender: Callable[[str, str], bool] | None = None,
) -> dict[str, int]:
    """Process due onboarding steps, deferring quiet hours (22:00-07:00 VN) and skipping buyers."""
    ensure_growth_security_tables()
    now = now_utc or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    vn_now = now.astimezone(VN_TZ)
    in_quiet = vn_now.hour >= 22 or vn_now.hour < 7

    sent = 0
    skipped = 0
    deferred = 0

    db = models.SessionLocal()
    try:
        due_rows = (
            db.query(OnboardingQueue)
            .filter(OnboardingQueue.status == "pending", OnboardingQueue.send_at <= now.replace(tzinfo=None))
            .order_by(OnboardingQueue.send_at.asc(), OnboardingQueue.id.asc())
            .limit(100)
            .all()
        )
        # Also include aware comparison if DB stores tz-aware datetimes
        if not due_rows:
            due_rows = (
                db.query(OnboardingQueue)
                .filter(OnboardingQueue.status == "pending")
                .order_by(OnboardingQueue.send_at.asc(), OnboardingQueue.id.asc())
                .limit(100)
                .all()
            )
            filtered = []
            for r in due_rows:
                sat = r.send_at
                if sat is None:
                    continue
                sat_utc = sat.replace(tzinfo=timezone.utc) if sat.tzinfo is None else sat.astimezone(timezone.utc)
                if sat_utc <= now:
                    filtered.append(r)
            due_rows = filtered

        skipped_recipients: set[str] = set()
        for row in due_rows:
            if row.recipient_key in skipped_recipients:
                row.status = "skipped"
                skipped += 1
                continue

            if _user_has_completed_order(db, row.user_id, row.chat_id):
                skipped_recipients.add(row.recipient_key)
                all_pending = (
                    db.query(OnboardingQueue)
                    .filter(OnboardingQueue.recipient_key == row.recipient_key, OnboardingQueue.status == "pending")
                    .all()
                )
                for p in all_pending:
                    p.status = "skipped"
                    skipped += 1
                continue

            if in_quiet:
                row.send_at = shift_out_of_quiet_hours_vn(now)
                deferred += 1
                continue

            msg = _build_onboarding_message(db, row.step, row.recipient_key)
            row.payload_preview = msg[:500]
            if row.chat_id and telegram_sender is not None:
                try:
                    telegram_sender(row.chat_id, msg)
                except Exception:
                    pass
            row.status = "sent"
            row.sent_at = now
            sent += 1

        db.commit()
        return {"sent": sent, "skipped": skipped, "deferred": deferred}
    except Exception:
        db.rollback()
        return {"sent": 0, "skipped": 0, "deferred": 0}
    finally:
        db.close()


def get_onboarding_stats() -> dict[str, Any]:
    ensure_growth_security_tables()
    db = models.SessionLocal()
    try:
        rows = db.query(OnboardingQueue).all()
        sent = sum(1 for r in rows if r.status == "sent")
        skipped = sum(1 for r in rows if r.status == "skipped")
        pending = sum(1 for r in rows if r.status == "pending")
        recipients = {r.recipient_key: (r.user_id, r.chat_id) for r in rows}
        buyers = sum(1 for uid, cid in recipients.values() if _user_has_completed_order(db, uid, cid))
        conv_rate = round((buyers / len(recipients)) * 100.0, 1) if recipients else 0.0
        return {
            "total_users": len(recipients),
            "sent": sent,
            "skipped": skipped,
            "pending": pending,
            "converted_buyers": buyers,
            "conversion_rate_pct": conv_rate,
        }
    finally:
        db.close()


# ---------------------------------------------------------------------------
# #141 — Monthly Bestsellers Leaderboard (1h cache)
# ---------------------------------------------------------------------------
def _month_bounds_vn(month_offset: int = 0) -> tuple[datetime, datetime, str]:
    now_vn = now_gmt7()
    year = now_vn.year
    month = now_vn.month + int(month_offset)
    while month <= 0:
        month += 12
        year -= 1
    while month > 12:
        month -= 12
        year += 1
    start = datetime(year, month, 1, 0, 0, 0)
    if month == 12:
        end = datetime(year + 1, 1, 1, 0, 0, 0)
    else:
        end = datetime(year, month + 1, 1, 0, 0, 0)
    return start, end, f"{year:04d}-{month:02d}"


def _service_display_name_map() -> dict[str, str]:
    mapping: dict[str, str] = {}
    for s in get_service_landing_list() or ():
        slug = str(s.get("slug") or "").strip().lower()
        if slug:
            mapping[slug] = str(s.get("name") or s.get("h1_title") or slug)
    for svc in get_services_catalog(include_maintenance=True) or ():
        k = str(svc.get("key") or svc.get("slug") or "").strip().lower()
        if k:
            mapping.setdefault(k, str(svc.get("title") or svc.get("name") or k))
    return mapping


def get_monthly_bestsellers(*, month_offset: int = 0, min_display_orders: int = 5) -> dict[str, Any]:
    start, end, label = _month_bounds_vn(month_offset)
    cache_key = f"bestsellers:{label}:{min_display_orders}"
    cached = BESTSELLER_CACHE.get(cache_key)
    if isinstance(cached, dict):
        return cached

    name_map = _service_display_name_map()
    db = models.SessionLocal()
    try:
        rows = (
            db.query(models.Order)
            .filter(models.Order.status.in_(list(COMPLETED_ORDER_STATUSES)))
            .all()
        )
        agg: dict[str, dict[str, Any]] = {}
        for od in rows:
            dt = od.created_at
            if dt is None:
                continue
            dt_naive = dt.replace(tzinfo=None) if dt.tzinfo is not None else dt
            if not (start <= dt_naive < end):
                continue
            slug = str(od.service_type or "other").strip().lower()
            entry = agg.setdefault(slug, {"service_slug": slug, "orders": 0, "revenue": 0})
            entry["orders"] += 1
            entry["revenue"] += int(od.amount or 0)

        ranked = sorted(agg.values(), key=lambda x: (-x["orders"], -x["revenue"], x["service_slug"]))[:10]
        medals = {1: "gold", 2: "silver", 3: "bronze"}
        items = []
        for idx, it in enumerate(ranked, 1):
            orders_cnt = int(it["orders"])
            items.append({
                "rank": idx,
                "service_slug": it["service_slug"],
                "service_name": name_map.get(it["service_slug"], it["service_slug"].replace("-", " ").title()),
                "orders": orders_cnt,
                "hide_exact_count": orders_cnt < int(min_display_orders),
                "orders_label": f"{orders_cnt} đơn" if orders_cnt >= int(min_display_orders) else "Đang tăng trưởng",
                "revenue": int(it["revenue"]),
                "medal": medals.get(idx, ""),
            })
        result = {
            "month": label,
            "has_data": len(items) > 0,
            "min_display_orders": int(min_display_orders),
            "items": items,
        }
        BESTSELLER_CACHE.set(cache_key, result)
        return result
    finally:
        db.close()


def get_service_bestseller_rank(service_slug: str) -> int | None:
    clean = str(service_slug or "").strip().lower()
    if not clean:
        return None
    data = get_monthly_bestsellers(month_offset=0)
    for item in data.get("items") or []:
        if item["service_slug"] == clean:
            return int(item["rank"])
    return None


# ---------------------------------------------------------------------------
# #142 — Service Stock Slots + Daily Reset Countdown
# ---------------------------------------------------------------------------
def default_next_midnight_vn() -> datetime:
    now_vn = now_gmt7()
    next_mid = (now_vn + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    return next_mid.astimezone(timezone.utc) if next_mid.tzinfo else next_mid.replace(tzinfo=VN_TZ).astimezone(timezone.utc)


def get_service_stock_status(service_slug: str) -> dict[str, Any] | None:
    """Return real stock remaining & reset timestamp, or None when unconfigured (never fake!)."""
    ensure_growth_security_tables()
    clean = str(service_slug or "").strip().lower()
    if not clean:
        return None

    db = models.SessionLocal()
    try:
        row = db.query(ServiceStock).filter(ServiceStock.slug == clean).first()
        if row is None or int(row.total_slots or 0) <= 0:
            return None

        now_utc = datetime.now(timezone.utc)
        reset_at = row.reset_at
        if reset_at is None:
            reset_at = default_next_midnight_vn()
        elif reset_at.tzinfo is None:
            reset_at = reset_at.replace(tzinfo=timezone.utc)
        if reset_at <= now_utc:
            reset_at = default_next_midnight_vn()

        cycle_start = reset_at - timedelta(days=1)
        if row.auto_from_orders:
            # Count completed orders for this service in current cycle
            sold = 0
            for od in (
                db.query(models.Order)
                .filter(
                    models.Order.service_type == clean,
                    models.Order.status.in_(list(COMPLETED_ORDER_STATUSES)),
                )
                .all()
            ):
                if od.created_at is None:
                    continue
                od_dt = od.created_at
                od_utc = (
                    od_dt.replace(tzinfo=VN_TZ).astimezone(timezone.utc)
                    if od_dt.tzinfo is None
                    else od_dt.astimezone(timezone.utc)
                )
                if od_utc >= cycle_start:
                    sold += 1
        else:
            sold = max(0, int(row.sold_slots or 0))

        total = int(row.total_slots)
        remaining = max(0, total - sold)
        return {
            "slug": clean,
            "total_slots": total,
            "sold_slots": sold,
            "remaining": remaining,
            "sold_out": remaining == 0,
            "auto_from_orders": bool(row.auto_from_orders),
            "reset_at": reset_at.isoformat(),
            "message": (
                f"Chỉ còn {remaining} suất trong hôm nay"
                if remaining > 0
                else "Hết suất hôm nay, mai mở lại"
            ),
        }
    finally:
        db.close()


# ---------------------------------------------------------------------------
# #144 — Verified Order Reviews + Reward Coupons
# ---------------------------------------------------------------------------
def submit_verified_order_review(
    *,
    order_id: str,
    user_id: str,
    rating: int,
    content: str,
    owns_order=None,
) -> tuple[dict[str, Any], int]:
    """`owns_order(order)` is the caller's own proof for an order that is not tied to `user_id`."""
    ensure_growth_security_tables()
    oid = str(order_id or "").strip()
    uid = str(user_id or "").strip()
    clean_content = str(content or "").strip()

    if not oid or not uid:
        return {"ok": False, "error": "Thiếu thông tin đơn hàng hoặc tài khoản."}, 400
    if not (1 <= int(rating or 0) <= 5):
        return {"ok": False, "error": "Số sao đánh giá phải từ 1 đến 5."}, 400
    if len(clean_content) < 20 or len(clean_content) > 500:
        return {"ok": False, "error": "Nội dung đánh giá phải từ 20 đến 500 ký tự."}, 400

    db = models.SessionLocal()
    try:
        order = db.query(models.Order).filter(models.Order.order_id == oid).first()
        # The reward coupon belongs to the buyer: one answer for "no such order" and "not your order".
        if order is None or not (
            str(order.user_id or "").strip() == uid or (owns_order is not None and owns_order(order))
        ):
            return {"ok": False, "error": "Không tìm thấy đơn hàng của bạn."}, 404
        if str(order.status or "").strip().lower() not in COMPLETED_ORDER_STATUSES:
            return {"ok": False, "error": "Chỉ đơn hàng đã hoàn tất mới được đánh giá."}, 400

        if db.query(ServiceOrderReview.id).filter(ServiceOrderReview.order_id == oid).first() is not None:
            return {"ok": False, "error": "Đơn hàng này đã được đánh giá trước đó."}, 409

        allowed, retry_after = REVIEW_RATE_LIMITER.check_and_consume(f"review:{uid}")
        if not allowed:
            return {
                "ok": False,
                "error": "Bạn đã đạt giới hạn 3 đánh giá/ngày. Vui lòng thử lại vào ngày mai.",
                "retry_after": retry_after,
            }, 429

        # Anti-spam: max 2 reward coupons per user per calendar month
        now_utc = datetime.now(timezone.utc)
        month_start = now_utc.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        monthly_coupons = (
            db.query(RewardCoupon.id)
            .filter(
                RewardCoupon.owner_user_id == uid,
                RewardCoupon.created_at >= month_start.replace(tzinfo=None),
            )
            .count()
        )

        issued_coupon_code = ""
        coupon_data = None
        if monthly_coupons < 2:
            issued_coupon_code = f"REV{secrets.token_hex(3).upper()}"
            coupon = RewardCoupon(
                code=issued_coupon_code,
                discount_type="percent",
                value=5,
                min_order=20000,
                max_uses=1,
                used_count=0,
                owner_user_id=uid,
                source_order_id=oid,
                expires_at=now_utc + timedelta(days=30),
                active=True,
                created_at=now_utc,
            )
            db.add(coupon)
            coupon_data = {
                "code": issued_coupon_code,
                "discount_type": "percent",
                "value": 5,
                "min_order": 20000,
                "expires_at": coupon.expires_at.isoformat(),
            }

        review = ServiceOrderReview(
            order_id=oid,
            user_id=uid,
            service_slug=str(order.service_type or "general").strip().lower(),
            rating=int(rating),
            content=clean_content,
            status="pending",
            coupon_code=issued_coupon_code,
            created_at=now_utc,
        )
        db.add(review)
        db.commit()
        db.refresh(review)
        return {
            "ok": True,
            "review": {
                "id": review.id,
                "order_id": review.order_id,
                "service_slug": review.service_slug,
                "rating": review.rating,
                "content": review.content,
                "status": review.status,
            },
            "coupon": coupon_data,
            "msg": (
                f"Cảm ơn bạn đã đánh giá! Mã giảm giá của bạn là {issued_coupon_code}."
                if issued_coupon_code
                else "Cảm ơn bạn đã đánh giá! Đánh giá đang chờ duyệt."
            ),
        }, 201
    except Exception:
        db.rollback()
        return {"ok": False, "error": "Không thể gửi đánh giá lúc này."}, 500
    finally:
        db.close()


def apply_reward_coupon(code: str, order_amount: int, *, consume: bool = False) -> tuple[dict[str, Any], int]:
    ensure_growth_security_tables()
    clean = str(code or "").strip().upper()
    amt = max(0, int(order_amount or 0))
    if not clean:
        return {"ok": False, "error": "Vui lòng nhập mã giảm giá."}, 400

    db = models.SessionLocal()
    try:
        cp = db.query(RewardCoupon).filter(RewardCoupon.code == clean, RewardCoupon.active.is_(True)).first()
        if cp is None:
            return {"ok": False, "error": "Mã giảm giá không tồn tại hoặc đã tắt."}, 404
        now_utc = datetime.now(timezone.utc)
        if cp.expires_at is not None:
            exp = cp.expires_at.replace(tzinfo=timezone.utc) if cp.expires_at.tzinfo is None else cp.expires_at.astimezone(timezone.utc)
            if exp < now_utc:
                return {"ok": False, "error": "Mã giảm giá đã hết hạn."}, 400
        if int(cp.used_count or 0) >= int(cp.max_uses or 1):
            return {"ok": False, "error": "Mã giảm giá đã hết lượt sử dụng."}, 400
        if amt < int(cp.min_order or 0):
            return {"ok": False, "error": f"Đơn tối thiểu {cp.min_order:,}đ để áp dụng mã này."}, 400

        if cp.discount_type == "percent":
            discount = int(round(amt * int(cp.value) / 100.0))
        else:
            discount = min(amt, int(cp.value))
        final_amount = max(0, amt - discount)

        if consume:
            cp.used_count = int(cp.used_count or 0) + 1
            db.commit()

        return {
            "ok": True,
            "code": cp.code,
            "discount": discount,
            "final_amount": final_amount,
            "discount_type": cp.discount_type,
            "value": cp.value,
        }, 200
    finally:
        db.close()


def get_approved_service_reviews(service_slug: str, limit: int = 20) -> dict[str, Any]:
    ensure_growth_security_tables()
    clean = str(service_slug or "").strip().lower()
    db = models.SessionLocal()
    try:
        rows = (
            db.query(ServiceOrderReview)
            .filter(ServiceOrderReview.service_slug == clean, ServiceOrderReview.status == "approved")
            .order_by(ServiceOrderReview.created_at.desc(), ServiceOrderReview.id.desc())
            .limit(max(1, int(limit)))
            .all()
        )
        total = (
            db.query(ServiceOrderReview)
            .filter(ServiceOrderReview.service_slug == clean, ServiceOrderReview.status == "approved")
            .all()
        )
        count = len(total)
        avg = round(sum(int(r.rating) for r in total) / count, 2) if count else 0.0
        agg_schema = (
            {
                "@type": "AggregateRating",
                "ratingValue": avg,
                "reviewCount": count,
                "bestRating": 5,
                "worstRating": 1,
            }
            if count >= 3
            else None
        )
        return {
            "count": count,
            "avg_rating": avg,
            "aggregate_rating_schema": agg_schema,
            "aggregate_rating_json": _safe_json_ld(agg_schema) if agg_schema else "",
            "reviews": [
                {
                    "id": r.id,
                    "rating": r.rating,
                    "content": r.content,
                    "created_at": r.created_at.isoformat() if r.created_at else "",
                }
                for r in rows
            ],
        }
    finally:
        db.close()
