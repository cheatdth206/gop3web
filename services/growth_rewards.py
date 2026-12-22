# -*- coding: utf-8 -*-
"""
Growth & Retention Rewards Service (Quiet Luxury & Growth).

Provides pg8000 / SQLite WAL-safe helpers:
  - `issue_review_reward_voucher(db, order, rating)`
  - `compute_community_badges(db, orders_or_reviews=None)`
  - `subscribe_maintenance_alert(db, service_key, telegram_chat_id="", zalo_phone="", telegram_username="")`
  - `pop_pending_maintenance_alerts(db, service_key)`
  - `mark_alerts_notified(db, alert_ids)`
  - `compute_mxh_recent_24h_speed(db, service_ids=None)`

Strict guardrails:
  - ZERO `.group_by(...)` / `.having(...)` literal bind params or functions (`pg8000` SQLSTATE 42803 safe).
  - Always `db.rollback()` inside `except` blocks on SQLAlchemy sessions.
"""

from __future__ import annotations

from datetime import datetime, timedelta
import hashlib
import hmac
import logging
import re
import secrets
from typing import Any

from sqlalchemy import or_
from sqlalchemy.exc import IntegrityError

import models

logger = logging.getLogger("services.growth_rewards")

REVIEW_REWARD_NOTE_PREFIX = "[REVIEW_REWARD]"
REVIEW_REWARD_CODE_PREFIX = "RVW"
REVIEW_REWARD_MIN_VND = 2000
REVIEW_REWARD_MAX_VND = 10000
PIONEER_TOP_N = 20
REVIEWER_EXPERT_MIN_REVIEWS = 2
REVIEWER_EXPERT_MIN_CHARS = 60

BADGE_DEFS = {
    "pioneer": {
        "key": "pioneer",
        "label": "Người tiên phong",
        "icon": "🏅",
        "description": "Khách hàng hoặc người đánh giá đời đầu tại DTHub.",
    },
    "reviewer_expert": {
        "key": "reviewer_expert",
        "label": "Chuyên gia đánh giá",
        "icon": "✍️",
        "description": "Có từ 2 đánh giá xác thực hoặc nhận xét chi tiết từ 60 ký tự.",
    },
    "referral_ambassador": {
        "key": "referral_ambassador",
        "label": "Đại sứ giới thiệu",
        "icon": "🤝",
        "description": "Thành viên đã giới thiệu bạn bè hoặc sở hữu mã thưởng Affiliate.",
    },
}

_PCT_IN_NOTE_RE = re.compile(r"\((\d+(?:\.\d+)?)\s*%\)")


def _normalize_phone(raw_phone: Any) -> str:
    s = str(raw_phone or "").strip()
    if not s:
        return ""
    digits = re.sub(r"\D+", "", s)
    if digits.startswith("84") and 10 <= len(digits) <= 12:
        digits = "0" + digits[2:]
    return digits


def _phone_variants(raw_phone: Any) -> list[str]:
    norm = _normalize_phone(raw_phone)
    variants: list[str] = []
    if norm:
        variants.append(norm)
        if norm.startswith("0") and len(norm) == 10:
            variants.append("84" + norm[1:])
            variants.append("+84" + norm[1:])
    raw_clean = str(raw_phone or "").strip()
    if raw_clean and raw_clean not in variants:
        variants.append(raw_clean)
    return variants


def _to_vn_dt(dt_val: Any) -> datetime | None:
    if dt_val is None:
        return None
    if hasattr(models, "_parse_dt_vn"):
        return models._parse_dt_vn(dt_val)
    if isinstance(dt_val, datetime):
        if dt_val.tzinfo is None:
            return dt_val.replace(tzinfo=models.VN_TZ)
        return dt_val.astimezone(models.VN_TZ)
    return None


def _is_pg_session(sess) -> bool:
    try:
        bind = getattr(sess, "bind", None)
        if bind is None and hasattr(sess, "get_bind"):
            bind = sess.get_bind()
        return getattr(getattr(bind, "dialect", None), "name", "") in ("postgresql", "postgres")
    except Exception:
        return False


def _derive_review_voucher_code(order_id: str, salt: int = 0) -> str:
    secret = (
        models._affiliate_hmac_secret()
        if hasattr(models, "_affiliate_hmac_secret")
        else b"dth_review_reward_default_salt_v1"
    )
    payload = f"review_reward_v1:{order_id}" if salt == 0 else f"review_reward_v1:{order_id}#{salt}"
    digest = hmac.new(secret, payload.encode("utf-8"), hashlib.sha256).hexdigest().upper()
    return f"{REVIEW_REWARD_CODE_PREFIX}{digest[:9]}"


def _extract_pct_from_note(note: Any, default_pct: int = 5) -> int:
    m = _PCT_IN_NOTE_RE.search(str(note or ""))
    if m:
        try:
            val = int(round(float(m.group(1))))
            if 3 <= val <= 5:
                return val
        except (TypeError, ValueError):
            pass
    return default_pct


def _find_existing_review_voucher(sess, oid: str):
    return (
        sess.query(models.RefundVoucher)
        .filter(
            or_(
                models.RefundVoucher.order_id == oid,
                models.RefundVoucher.order_code == oid,
            ),
            or_(
                models.RefundVoucher.note.like(f"{REVIEW_REWARD_NOTE_PREFIX}%"),
                models.RefundVoucher.code.like(f"{REVIEW_REWARD_CODE_PREFIX}%"),
            ),
        )
        .order_by(models.RefundVoucher.id.asc())
        .first()
    )


def _format_existing_reward_result(voucher_row, fallback_pct: int) -> dict:
    init_amt, rem_amt, _, _ = models._resolve_voucher_balances(
        voucher_row.amount,
        getattr(voucher_row, "initial_amount", None),
        getattr(voucher_row, "remaining_amount", None),
        getattr(voucher_row, "used_amount", 0),
        voucher_row.status,
        getattr(voucher_row, "usage_history", None),
    )
    issued_amt = init_amt if init_amt > 0 else max(0, int(getattr(voucher_row, "amount", 0) or rem_amt or 0))
    return {
        "code": str(voucher_row.code),
        "amount": issued_amt,
        "pct": _extract_pct_from_note(getattr(voucher_row, "note", ""), default_pct=fallback_pct),
        "already_issued": True,
    }


def issue_review_reward_voucher(db, order, rating: int = 5) -> dict | None:
    """
    Idempotently issue a 3%-5% review reward RefundVoucher (clamped to [2000, 10000] VND)
    when a COMPLETED paid order receives a review. Maximum 1 reward voucher per order_id.
    """
    if order is None:
        return None

    own_session = db is None
    sess = models.SessionLocal() if own_session else db
    try:
        if isinstance(order, str):
            lookup_oid = order.strip().upper()[:32]
            if not lookup_oid:
                return None
            order = sess.query(models.Order).filter(models.Order.order_id == lookup_oid).first()
            if order is None:
                return None

        order_status = str(getattr(order, "status", "") or "").strip().upper()
        if order_status != "COMPLETED":
            return None

        oid = str(getattr(order, "order_id", "") or "").strip().upper()[:32]
        if not oid:
            return None

        try:
            rating_int = max(1, min(5, int(rating)))
        except (TypeError, ValueError):
            rating_int = 5
        pct = 5 if rating_int >= 4 else 3

        cash_paid = int(models.get_order_cash_paid_amount(order) or 0)
        if cash_paid <= 0:
            return None

        raw_reward = int(round(cash_paid * pct / 100.0))
        reward_amt = max(REVIEW_REWARD_MIN_VND, min(REVIEW_REWARD_MAX_VND, raw_reward))

        if _is_pg_session(sess):
            try:
                sess.query(models.Order.order_id).filter(models.Order.order_id == oid).with_for_update().first()
            except Exception:
                try:
                    sess.rollback()
                except Exception:
                    pass

        existing = _find_existing_review_voucher(sess, oid)
        if existing is not None:
            return _format_existing_reward_result(existing, fallback_pct=pct)

        note_val = f"{REVIEW_REWARD_NOTE_PREFIX} Thưởng đánh giá {rating_int}★ đơn #{oid} ({pct}%)"
        now_dt = models.now_gmt7()

        for attempt in range(4):
            cand_code = (
                _derive_review_voucher_code(oid, salt=attempt)
                if attempt < 2
                else f"{REVIEW_REWARD_CODE_PREFIX}{secrets.token_hex(5).upper()[:9]}"
            )
            voucher = models.RefundVoucher(
                code=cand_code,
                order_id=oid,
                order_code=oid,
                amount=reward_amt,
                initial_amount=reward_amt,
                remaining_amount=reward_amt,
                used_amount=0,
                usage_history="[]",
                bound_target=None,
                status="ACTIVE",
                note=note_val,
                created_at=now_dt,
            )
            try:
                with sess.begin_nested():
                    sess.add(voucher)
                    sess.flush()
                if own_session or not sess.in_nested_transaction():
                    sess.commit()
                return {
                    "code": cand_code,
                    "amount": reward_amt,
                    "pct": pct,
                    "already_issued": False,
                }
            except IntegrityError:
                existing_after = _find_existing_review_voucher(sess, oid)
                if existing_after is not None:
                    return _format_existing_reward_result(existing_after, fallback_pct=pct)
                continue

        return None
    except Exception as exc:
        logger.warning("[issue_review_reward_voucher] order=%r failed: %s", getattr(order, "order_id", order), exc)
        try:
            sess.rollback()
        except Exception:
            pass
        return None
    finally:
        if own_session:
            try:
                sess.close()
            except Exception:
                pass


def _extract_attr_or_key(obj: Any, *keys: str, default: Any = None) -> Any:
    if isinstance(obj, dict):
        for k in keys:
            if k in obj and obj[k] is not None:
                return obj[k]
        return default
    for k in keys:
        if hasattr(obj, k):
            val = getattr(obj, k, None)
            if val is not None:
                return val
    return default


def _is_generic_masked_label(val: str) -> bool:
    low = str(val or "").strip().lower()
    return not low or low in ("khách hàng vip", "khách dthub", "khach hang vip", "***")


def compute_community_badges(db, orders_or_reviews=None) -> dict:
    """
    Compute community badges (`Người tiên phong`, `Chuyên gia đánh giá`, `Đại sứ giới thiệu`)
    for reviewers on `/danh-gia`.

    Returns:
      {
        "by_review_id": {int: [badge_dict, ...]},
        "by_order_id": {str: [badge_dict, ...]},
        "by_phone": {str: [badge_dict, ...]},
        "by_masked_phone": {str: [badge_dict, ...]},
        "badge_defs": dict,
        "summary": {...},
      }
    """
    empty_out = {
        "by_review_id": {},
        "by_order_id": {},
        "by_phone": {},
        "by_masked_phone": {},
        "badge_defs": dict(BADGE_DEFS),
        "summary": {
            "total_reviews": 0,
            "pioneer_count": 0,
            "reviewer_expert_count": 0,
            "referral_ambassador_count": 0,
        },
    }

    own_session = db is None
    sess = models.SessionLocal() if own_session else db
    try:
        db_reviews = []
        db_verified_reviews = []
        try:
            db_reviews = (
                sess.query(models.Review)
                .order_by(models.Review.created_at.asc(), models.Review.id.asc())
                .all()
            )
        except Exception as exc:
            logger.debug("[compute_community_badges] load reviews skipped: %s", exc)
            try:
                sess.rollback()
            except Exception:
                pass

        try:
            db_verified_reviews = (
                sess.query(models.VerifiedReview)
                .filter(models.VerifiedReview.is_approved == True)  # noqa: E712
                .order_by(models.VerifiedReview.created_at.asc(), models.VerifiedReview.id.asc())
                .all()
            )
        except Exception as exc:
            logger.debug("[compute_community_badges] load verified_reviews skipped: %s", exc)
            try:
                sess.rollback()
            except Exception:
                pass

        # Collect candidate order_ids from DB + passed objects
        order_ids_needed: set[str] = set()
        rev_id_to_oid: dict[int, str] = {}
        for r in db_reviews:
            oid = str(getattr(r, "order_id", "") or "").strip().upper()
            if oid:
                order_ids_needed.add(oid)
                if getattr(r, "id", None) is not None:
                    rev_id_to_oid[int(r.id)] = oid
        for vr in db_verified_reviews:
            oid = str(getattr(vr, "order_code", "") or "").strip().upper()
            if oid:
                order_ids_needed.add(oid)

        extra_items = list(orders_or_reviews) if orders_or_reviews else []
        for item in extra_items:
            raw_oid = _extract_attr_or_key(item, "order_id", "order_code")
            oid = str(raw_oid or "").strip().upper()
            if oid:
                order_ids_needed.add(oid)

        order_phone_by_oid: dict[str, str] = {}
        if order_ids_needed:
            oid_list = list(order_ids_needed)
            for chunk_start in range(0, len(oid_list), 500):
                chunk = oid_list[chunk_start:chunk_start + 500]
                try:
                    ord_rows = (
                        sess.query(models.Order.order_id, models.Order.zalo)
                        .filter(models.Order.order_id.in_(chunk))
                        .all()
                    )
                    for row_oid, row_zalo in ord_rows:
                        norm_p = _normalize_phone(row_zalo)
                        if row_oid and norm_p:
                            order_phone_by_oid[str(row_oid).strip().upper()] = norm_p
                except Exception as exc:
                    logger.debug("[compute_community_badges] load order phones skipped: %s", exc)
                    try:
                        sess.rollback()
                    except Exception:
                        pass

        # Early veteran customers ("khách đời đầu")
        pioneer_phones: set[str] = set()
        try:
            early_orders = (
                sess.query(models.Order.zalo)
                .filter(models.Order.status.in_(("PAID", "PROCESSING", "COMPLETED", "DONE")))
                .order_by(models.Order.created_at.asc(), models.Order.order_id.asc())
                .limit(PIONEER_TOP_N * 3)
                .all()
            )
            for (zalo_val,) in early_orders:
                norm_p = _normalize_phone(zalo_val)
                if norm_p:
                    pioneer_phones.add(norm_p)
                    if len(pioneer_phones) >= PIONEER_TOP_N:
                        break
        except Exception as exc:
            logger.debug("[compute_community_badges] load early orders skipped: %s", exc)
            try:
                sess.rollback()
            except Exception:
                pass

        # Affiliate Ambassadors
        ambassador_phones: set[str] = set()
        try:
            aff_rows = (
                sess.query(
                    models.AffiliateAccount.zalo_phone,
                    models.AffiliateAccount.referred_orders_count,
                    models.AffiliateAccount.clicks_count,
                    models.AffiliateAccount.total_commission_earned,
                )
                .all()
            )
            for z_phone, ref_orders, clicks, earned in aff_rows:
                norm_p = _normalize_phone(z_phone)
                if not norm_p:
                    continue
                if int(ref_orders or 0) > 0 or int(clicks or 0) > 0 or int(earned or 0) > 0:
                    ambassador_phones.add(norm_p)
        except Exception as exc:
            logger.debug("[compute_community_badges] load affiliate_accounts skipped: %s", exc)
            try:
                sess.rollback()
            except Exception:
                pass

        try:
            comm_rows = sess.query(models.AffiliateCommissionLog.referrer_zalo).all()
            for (ref_zalo,) in comm_rows:
                norm_p = _normalize_phone(ref_zalo)
                if norm_p:
                    ambassador_phones.add(norm_p)
        except Exception as exc:
            logger.debug("[compute_community_badges] load affiliate_commission_logs skipped: %s", exc)
            try:
                sess.rollback()
            except Exception:
                pass

        try:
            aff_vouchers = (
                sess.query(models.RefundVoucher.bound_target)
                .filter(models.RefundVoucher.code.like("AFF%"))
                .all()
            )
            for (bt,) in aff_vouchers:
                norm_p = _normalize_phone(bt)
                if norm_p and len(norm_p) >= 9:
                    ambassador_phones.add(norm_p)
        except Exception as exc:
            logger.debug("[compute_community_badges] load AFF vouchers skipped: %s", exc)
            try:
                sess.rollback()
            except Exception:
                pass

        # Normalize unified review records (DB reviews + verified_reviews + passed orders_or_reviews)
        records: list[dict[str, Any]] = []
        seen_record_keys: set[tuple[str, Any, str]] = set()

        def _append_record(
            source_kind: str,
            rev_id: int | None,
            oid: str,
            phone: str,
            masked_phone: str,
            comment: str,
            created_at: Any,
        ) -> None:
            clean_oid = str(oid or "").strip().upper()
            if not clean_oid and rev_id is not None:
                clean_oid = rev_id_to_oid.get(rev_id, "")
            norm_p = _normalize_phone(phone) or (order_phone_by_oid.get(clean_oid, "") if clean_oid else "")
            masked = str(masked_phone or "").strip()
            if not masked and norm_p:
                masked = models.mask_phone_public(norm_p)

            dedup_key = (source_kind, rev_id, clean_oid)
            if dedup_key in seen_record_keys:
                return
            seen_record_keys.add(dedup_key)
            records.append(
                {
                    "source_kind": source_kind,
                    "review_id": rev_id,
                    "order_id": clean_oid,
                    "phone": norm_p,
                    "masked_phone": masked,
                    "comment": str(comment or "").strip(),
                    "created_at": _to_vn_dt(created_at),
                }
            )

        for r in db_reviews:
            _append_record(
                "review",
                int(r.id) if getattr(r, "id", None) is not None else None,
                str(getattr(r, "order_id", "") or ""),
                "",
                str(getattr(r, "customer_name", "") or ""),
                str(getattr(r, "comment", "") or ""),
                getattr(r, "created_at", None),
            )

        for vr in db_verified_reviews:
            _append_record(
                "verified_review",
                int(vr.id) if getattr(vr, "id", None) is not None else None,
                str(getattr(vr, "order_code", "") or ""),
                "",
                str(getattr(vr, "masked_buyer", "") or ""),
                str(getattr(vr, "comment", "") or ""),
                getattr(vr, "created_at", None),
            )

        for item in extra_items:
            raw_id = _extract_attr_or_key(item, "id")
            rev_id = int(raw_id) if isinstance(raw_id, int) or (isinstance(raw_id, str) and raw_id.isdigit()) else None
            oid = str(_extract_attr_or_key(item, "order_id", "order_code", default="") or "")
            phone = str(_extract_attr_or_key(item, "zalo", "zalo_phone", "phone", default="") or "")
            masked_p = str(
                _extract_attr_or_key(item, "masked_buyer", "zalo_masked", "customer_name", default="") or ""
            )
            comment = str(_extract_attr_or_key(item, "comment", "review_comment", default="") or "")
            created_at = _extract_attr_or_key(item, "created_at_iso", "created_at")
            # Classify passed item cleanly against existing DB records
            is_verified_obj = (
                isinstance(item, models.VerifiedReview)
                or (isinstance(item, dict) and "verified_badge" in item)
            )
            kind = "verified_review" if is_verified_obj else "review"
            _append_record(kind, rev_id, oid, phone, masked_p, comment, created_at)

        # Pioneer review cutoffs (earliest PIONEER_TOP_N per review stream)
        epoch_min = datetime(1970, 1, 1, tzinfo=models.VN_TZ)
        sorted_records = sorted(
            records,
            key=lambda rec: (
                rec["created_at"] or epoch_min,
                rec["review_id"] if rec["review_id"] is not None else 10**9,
                rec["order_id"],
            ),
        )

        pioneer_order_ids: set[str] = set()
        pioneer_review_ids: set[int] = set()
        for rec in sorted_records[:PIONEER_TOP_N]:
            if rec["order_id"]:
                pioneer_order_ids.add(rec["order_id"])
            if rec["review_id"] is not None:
                pioneer_review_ids.add(rec["review_id"])

        # Count distinct verified/submitted reviews per phone (dedup by order_id when available)
        phone_review_tokens: dict[str, set[str]] = {}
        masked_review_tokens: dict[str, set[str]] = {}
        for idx, rec in enumerate(records):
            tok = rec["order_id"] or f"{rec['source_kind']}:{rec['review_id'] if rec['review_id'] is not None else idx}"
            if rec["phone"]:
                phone_review_tokens.setdefault(rec["phone"], set()).add(tok)
            elif not _is_generic_masked_label(rec["masked_phone"]):
                masked_review_tokens.setdefault(rec["masked_phone"], set()).add(tok)

        by_review_id: dict[int, list[dict]] = {}
        by_order_id: dict[str, list[dict]] = {}
        by_phone: dict[str, list[dict]] = {}
        by_masked_phone: dict[str, list[dict]] = {}

        pioneer_cnt = 0
        expert_cnt = 0
        ambassador_cnt = 0

        def _badges_for_keys(is_pioneer: bool, is_expert: bool, is_ambassador: bool) -> list[dict]:
            out: list[dict] = []
            if is_pioneer:
                out.append(dict(BADGE_DEFS["pioneer"]))
            if is_expert:
                out.append(dict(BADGE_DEFS["reviewer_expert"]))
            if is_ambassador:
                out.append(dict(BADGE_DEFS["referral_ambassador"]))
            return out

        def _merge_badges(target_map: dict, key: Any, badges: list[dict]) -> None:
            if not badges:
                return
            existing_list = target_map.get(key)
            if not existing_list:
                target_map[key] = [dict(b) for b in badges]
                return
            seen_k = {b["key"] for b in existing_list}
            for b in badges:
                if b["key"] not in seen_k:
                    existing_list.append(dict(b))
                    seen_k.add(b["key"])

        for rec in records:
            norm_p = rec["phone"]
            masked_p = rec["masked_phone"]
            oid = rec["order_id"]
            rev_id = rec["review_id"]
            comment_len = len(rec["comment"])

            is_pioneer = (
                (oid in pioneer_order_ids if oid else False)
                or (rev_id in pioneer_review_ids if rev_id is not None else False)
                or (norm_p in pioneer_phones if norm_p else False)
            )
            distinct_cnt = (
                len(phone_review_tokens.get(norm_p, ()))
                if norm_p
                else len(masked_review_tokens.get(masked_p, ()))
            )
            is_expert = (
                distinct_cnt >= REVIEWER_EXPERT_MIN_REVIEWS
                or comment_len >= REVIEWER_EXPERT_MIN_CHARS
            )
            is_ambassador = bool(norm_p and norm_p in ambassador_phones)

            badges = _badges_for_keys(is_pioneer, is_expert, is_ambassador)
            if is_pioneer:
                pioneer_cnt += 1
            if is_expert:
                expert_cnt += 1
            if is_ambassador:
                ambassador_cnt += 1

            if rev_id is not None:
                _merge_badges(by_review_id, rev_id, badges)
            if oid:
                _merge_badges(by_order_id, oid, badges)
            if norm_p:
                _merge_badges(by_phone, norm_p, badges)
            if masked_p and not _is_generic_masked_label(masked_p):
                _merge_badges(by_masked_phone, masked_p, badges)

        # Ensure known ambassadors/pioneers without reviews still appear in by_phone
        for norm_p in ambassador_phones:
            if norm_p not in by_phone:
                is_pio = norm_p in pioneer_phones
                is_exp = len(phone_review_tokens.get(norm_p, ())) >= REVIEWER_EXPERT_MIN_REVIEWS
                _merge_badges(by_phone, norm_p, _badges_for_keys(is_pio, is_exp, True))

        return {
            "by_review_id": by_review_id,
            "by_order_id": by_order_id,
            "by_phone": by_phone,
            "by_masked_phone": by_masked_phone,
            "badge_defs": dict(BADGE_DEFS),
            "summary": {
                "total_reviews": len(records),
                "pioneer_count": pioneer_cnt,
                "reviewer_expert_count": expert_cnt,
                "referral_ambassador_count": ambassador_cnt,
            },
        }
    except Exception as exc:
        logger.warning("[compute_community_badges] unexpected error: %s", exc)
        try:
            sess.rollback()
        except Exception:
            pass
        return empty_out
    finally:
        if own_session:
            try:
                sess.close()
            except Exception:
                pass


def subscribe_maintenance_alert(
    db,
    service_key: str,
    telegram_chat_id: str = "",
    zalo_phone: str = "",
    telegram_username: str = "",
    target_channel: str = "",
    email: str = "",
) -> dict:
    """
    Idempotently subscribe a customer to a MaintenanceAlert when a service is in maintenance or out of stock.
    Deduplicates on `(service_key, email)`, `(service_key, telegram_chat_id)`, or `(service_key, zalo_phone)` while `PENDING`.
    """
    if email and not (telegram_chat_id or zalo_phone or telegram_username):
        from services.revenue_automation import subscribe_restock_or_reopen_alert
        return subscribe_restock_or_reopen_alert(
            db,
            service_key=service_key,
            email=email,
            telegram_chat_id=telegram_chat_id,
            telegram_username=telegram_username,
            zalo_phone=zalo_phone,
        )
    svc = str(service_key or "").strip().lower()[:64]
    if not svc:
        return {"ok": False, "error": "Thiếu mã dịch vụ (service_key)."}

    clean_chat_id = str(telegram_chat_id or "").strip()[:64]
    raw_zalo = str(zalo_phone or "").strip()
    norm_zalo = _normalize_phone(raw_zalo)
    clean_zalo = (norm_zalo if len(norm_zalo) >= 9 else raw_zalo)[:32] if raw_zalo else ""
    clean_tg_user = str(telegram_username or "").strip().lstrip("@")[:64]
    clean_email = str(email or "").strip().lower()[:255]

    if not clean_chat_id and not clean_zalo and not clean_tg_user and not clean_email:
        return {
            "ok": False,
            "error": "Vui lòng cung cấp Email, Telegram Chat ID, username hoặc SĐT Zalo để nhận thông báo.",
        }

    channel = str(target_channel or "").strip().lower()[:32]
    if not channel:
        channel = "telegram" if (clean_chat_id or clean_tg_user) else ("email" if clean_email else "zalo")

    own_session = db is None
    sess = models.SessionLocal() if own_session else db
    try:
        match_clauses = []
        if clean_chat_id:
            match_clauses.append(models.MaintenanceAlert.telegram_chat_id == clean_chat_id)
        if clean_zalo:
            match_clauses.append(models.MaintenanceAlert.zalo_phone == clean_zalo)
        if clean_email and hasattr(models.MaintenanceAlert, "email"):
            match_clauses.append(models.MaintenanceAlert.email == clean_email)
        if not match_clauses and clean_tg_user:
            match_clauses.append(models.MaintenanceAlert.telegram_username == clean_tg_user)

        existing = (
            sess.query(models.MaintenanceAlert)
            .filter(
                models.MaintenanceAlert.service_key == svc,
                models.MaintenanceAlert.status == "PENDING",
                or_(*match_clauses),
            )
            .order_by(models.MaintenanceAlert.id.asc())
            .first()
        )
        if existing is not None:
            dirty = False
            if clean_chat_id and not str(existing.telegram_chat_id or "").strip():
                existing.telegram_chat_id = clean_chat_id
                dirty = True
            if clean_zalo and not str(existing.zalo_phone or "").strip():
                existing.zalo_phone = clean_zalo
                dirty = True
            if clean_tg_user and not str(existing.telegram_username or "").strip():
                existing.telegram_username = clean_tg_user
                dirty = True
            if clean_email and hasattr(existing, "email") and not str(getattr(existing, "email", "") or "").strip():
                existing.email = clean_email
                dirty = True
            if dirty and (own_session or not sess.in_nested_transaction()):
                sess.commit()
            elif dirty:
                sess.flush()
            return {
                "ok": True,
                "created": False,
                "already_subscribed": True,
                "id": existing.id,
                "service_key": svc,
                "status": str(existing.status or "PENDING"),
                "alert": existing.to_dict(),
            }

        alert_kwargs = dict(
            service_key=svc,
            target_channel=channel,
            zalo_phone=clean_zalo or None,
            telegram_chat_id=clean_chat_id,
            telegram_username=clean_tg_user or None,
            status="PENDING",
            created_at=models.now_gmt7(),
            notified_at=None,
        )
        if hasattr(models.MaintenanceAlert, "email"):
            alert_kwargs["email"] = clean_email or None
        alert = models.MaintenanceAlert(**alert_kwargs)
        sess.add(alert)
        sess.flush()
        if own_session or not sess.in_nested_transaction():
            sess.commit()
        return {
            "ok": True,
            "created": True,
            "already_subscribed": False,
            "id": alert.id,
            "service_key": svc,
            "status": str(alert.status or "PENDING"),
            "alert": alert.to_dict(),
        }
    except Exception as exc:
        logger.warning("[subscribe_maintenance_alert] service=%s failed: %s", svc, exc)
        try:
            sess.rollback()
        except Exception:
            pass
        return {"ok": False, "error": "Không thể đăng ký thông báo bảo trì lúc này."}
    finally:
        if own_session:
            try:
                sess.close()
            except Exception:
                pass


def _resolve_chat_id_for_zalo(sess, zalo_phone: str) -> str:
    variants = _phone_variants(zalo_phone)
    if not variants:
        return ""

    for model_cls, has_active_filters in (
        (getattr(models, "TelegramSubscriber", None), True),
        (getattr(models, "TelegramWalletUser", None), False),
        (getattr(models, "TelegramCustomerSession", None), False),
    ):
        if model_cls is None:
            continue
        try:
            q = sess.query(model_cls.chat_id).filter(model_cls.zalo_phone.in_(variants))
            if has_active_filters:
                q = q.filter(model_cls.is_blocked == False)  # noqa: E712
            row = q.first()
            if row and row[0]:
                cid = str(row[0]).strip()
                if cid:
                    return cid
        except Exception:
            try:
                sess.rollback()
            except Exception:
                pass
    return ""


def pop_pending_maintenance_alerts(db, service_key: str) -> list[dict]:
    """
    Return all PENDING MaintenanceAlert records for `service_key` ready for reopen notification,
    resolving linked Telegram `chat_id` by `zalo_phone` when `telegram_chat_id` is empty.
    """
    svc = str(service_key or "").strip().lower()[:64]
    if not svc:
        return []

    own_session = db is None
    sess = models.SessionLocal() if own_session else db
    try:
        rows = (
            sess.query(models.MaintenanceAlert)
            .filter(
                models.MaintenanceAlert.service_key == svc,
                models.MaintenanceAlert.status == "PENDING",
            )
            .order_by(models.MaintenanceAlert.created_at.asc(), models.MaintenanceAlert.id.asc())
            .all()
        )
        out: list[dict] = []
        zalo_cache: dict[str, str] = {}
        for row in rows:
            item = row.to_dict()
            cid = str(item.get("telegram_chat_id") or "").strip()
            if not cid and item.get("zalo_phone"):
                z_key = _normalize_phone(item["zalo_phone"]) or str(item["zalo_phone"])
                if z_key not in zalo_cache:
                    zalo_cache[z_key] = _resolve_chat_id_for_zalo(sess, item["zalo_phone"])
                cid = zalo_cache[z_key]
                if cid:
                    item["telegram_chat_id"] = cid
            item["resolved_telegram_chat_id"] = cid
            out.append(item)
        return out
    except Exception as exc:
        logger.warning("[pop_pending_maintenance_alerts] service=%s failed: %s", svc, exc)
        try:
            sess.rollback()
        except Exception:
            pass
        return []
    finally:
        if own_session:
            try:
                sess.close()
            except Exception:
                pass


def mark_alerts_notified(db, alert_ids) -> int:
    """Mark the given MaintenanceAlert IDs as NOTIFIED with `notified_at = now_gmt7()`."""
    if alert_ids is None:
        return 0
    if isinstance(alert_ids, (int, str)):
        raw_ids = [alert_ids]
    else:
        raw_ids = list(alert_ids)

    clean_ids: list[int] = []
    seen: set[int] = set()
    for val in raw_ids:
        try:
            num = int(val)
        except (TypeError, ValueError):
            continue
        if num > 0 and num not in seen:
            seen.add(num)
            clean_ids.append(num)
    if not clean_ids:
        return 0

    own_session = db is None
    sess = models.SessionLocal() if own_session else db
    try:
        now_dt = models.now_gmt7()
        updated = (
            sess.query(models.MaintenanceAlert)
            .filter(
                models.MaintenanceAlert.id.in_(clean_ids),
                models.MaintenanceAlert.status == "PENDING",
            )
            .update(
                {
                    "status": "NOTIFIED",
                    "notified_at": now_dt,
                },
                synchronize_session=False,
            )
        )
        if own_session or not sess.in_nested_transaction():
            sess.commit()
        else:
            sess.flush()
        return int(updated or 0)
    except Exception as exc:
        logger.warning("[mark_alerts_notified] ids=%r failed: %s", clean_ids, exc)
        try:
            sess.rollback()
        except Exception:
            pass
        return 0
    finally:
        if own_session:
            try:
                sess.close()
            except Exception:
                pass


def _format_speed_label(speed_per_hour: float) -> str:
    if speed_per_hour >= 10:
        rounded_int = int(round(speed_per_hour))
        fmt = f"{rounded_int:,}".replace(",", ".")
        return f"~{fmt} / giờ"
    if speed_per_hour >= 1:
        return f"~{round(speed_per_hour, 1)} / giờ"
    return f"~{round(speed_per_hour, 2)} / giờ"


def compute_mxh_recent_24h_speed(db, service_ids=None) -> dict:
    """
    Compute real 24h average delivery speed (`speed_24h_per_hour`) per MXH `service_id`
    from COMPLETED MXH orders with valid start/completion timestamps and positive quantity.
    Returns `{}` safely on errors or when no qualifying orders exist.
    """
    target_sids: set[str] | None = None
    if service_ids is not None:
        if isinstance(service_ids, (str, int)):
            raw_list = [service_ids]
        else:
            raw_list = list(service_ids)
        target_sids = {str(x).strip() for x in raw_list if str(x or "").strip()}
        if not target_sids:
            return {}

    own_session = db is None
    sess = models.SessionLocal() if own_session else db
    try:
        now_vn = models.now_gmt7()
        cutoff_24h = now_vn - timedelta(hours=24)

        orders = (
            sess.query(models.Order)
            .filter(
                models.Order.service_type == "mxh",
                models.Order.status.in_(("COMPLETED", "DONE")),
                models.Order.completed_at.isnot(None),
                models.Order.completed_at >= cutoff_24h,
            )
            .order_by(models.Order.completed_at.desc())
            .limit(2000)
            .all()
        )

        buckets: dict[str, dict[str, Any]] = {}
        for o in orders:
            sid = str(getattr(o, "package_id", None) or (o.get_extra("service_id") if hasattr(o, "get_extra") else "") or "").strip()
            if not sid:
                continue
            if target_sids is not None and sid not in target_sids:
                continue

            comp_dt = _to_vn_dt(getattr(o, "completed_at", None))
            if comp_dt is None or comp_dt < cutoff_24h:
                continue

            dispatch_dt = _to_vn_dt(o.get_extra("dispatch_started_at")) if hasattr(o, "get_extra") else None
            paid_dt = _to_vn_dt(getattr(o, "paid_at", None))
            created_dt = _to_vn_dt(getattr(o, "created_at", None))

            start_dt = None
            for cand_dt in (dispatch_dt, paid_dt, created_dt):
                if cand_dt is not None and comp_dt > cand_dt:
                    start_dt = cand_dt
                    break
            if start_dt is None:
                continue

            elapsed_sec = (comp_dt - start_dt).total_seconds()
            if elapsed_sec <= 0:
                continue

            deliv = int(getattr(o, "delivered", 0) or 0)
            qty = int(getattr(o, "quantity", 0) or 0)
            eff_qty = deliv if deliv > 0 else qty
            if eff_qty <= 0:
                continue

            b = buckets.get(sid)
            if b is None:
                b = {"total_qty": 0, "total_hours": 0.0, "orders_count": 0}
                buckets[sid] = b
            b["total_qty"] += eff_qty
            b["total_hours"] += max(elapsed_sec, 1.0) / 3600.0
            b["orders_count"] += 1

        now_iso = models._dt_to_iso(now_vn) if hasattr(models, "_dt_to_iso") else now_vn.isoformat()
        result: dict[str, dict[str, Any]] = {}
        for sid, b in buckets.items():
            if b["total_hours"] <= 0 or b["total_qty"] <= 0 or b["orders_count"] <= 0:
                continue
            speed = round(b["total_qty"] / b["total_hours"], 1)
            if speed <= 0:
                continue
            avg_min = round((b["total_hours"] * 60.0) / b["orders_count"], 1)
            result[sid] = {
                "service_id": sid,
                "speed_24h_per_hour": speed,
                "speed_24h_label": _format_speed_label(speed),
                "orders_count": int(b["orders_count"]),
                "total_quantity": int(b["total_qty"]),
                "avg_completion_minutes": avg_min,
                "computed_at_iso": now_iso,
            }
        return result
    except Exception as exc:
        logger.warning("[compute_mxh_recent_24h_speed] failed: %s", exc)
        try:
            sess.rollback()
        except Exception:
            pass
        return {}
    finally:
        if own_session:
            try:
                sess.close()
            except Exception:
                pass
