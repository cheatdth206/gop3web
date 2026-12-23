# -*- coding: utf-8 -*-
"""
DTHub Revenue & Automation Suite (5 High-ROI Growth & Ops Automations):
  1. Contextual Tool-to-Order Upsell helpers & catalog metadata
  2. Self-Claim for Unmatched Bank Transfers (`/tra-cuu` -> semi-auto & 100%-confidence auto reconciliation)
  3. Service Reopen & Out-of-Stock Product Restock Alerts via Telegram `@huonglyai_bot` + Email
  4. Instant Stock Vault -> Chợ Premium Auto-Delivery + Customer Self-Service Warranty Replacement / Ticket Fallback
  5. 3-Day Pre-Expiry Premium Renewal Reminder + Auto `RefundVoucher` (`/admin/vouchers`) Generator
"""

from __future__ import annotations

from datetime import datetime, timedelta
from email.message import EmailMessage
import html
import json
import logging
import os
import re
import secrets
import smtplib
import ssl
import threading
import time
from typing import Any, Callable
from urllib.parse import quote

import requests
from sqlalchemy import func, or_

import models
from config.features import is_feature_enabled
from utils import format_currency_vnd, normalize_phone_vn, now_gmt7

logger = logging.getLogger("services.revenue_automation")

_EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,24}$")
_DATA_IMAGE_RE = re.compile(r"^data:image/(?:jpeg|jpg|png|webp);base64,[A-Za-z0-9+/=\s]+$", re.IGNORECASE)
_FT_CLEAN_RE = re.compile(r"[^A-Z0-9._\-]")

_SELF_CLAIM_RL_LOCK = threading.Lock()
_SELF_CLAIM_RL_BUCKETS: dict[str, list[float]] = {}
SELF_CLAIM_MAX_PER_10MIN = 8
MAX_RECEIPT_DATA_LEN = 350_000


def _new_session():
    factory = getattr(models.SessionLocal, "session_factory", None)
    if callable(factory):
        return factory()
    return models.SessionLocal()


def _public_base_url() -> str:
    raw = str(os.environ.get("APP_BASE_URL") or "https://dth206.vercel.app").strip().rstrip("/")
    return raw if raw.startswith(("http://", "https://")) else "https://dth206.vercel.app"


def is_valid_email(raw: Any) -> bool:
    s = str(raw or "").strip()
    return bool(s and len(s) <= 254 and _EMAIL_RE.fullmatch(s))


def reset_self_claim_rate_limits() -> None:
    with _SELF_CLAIM_RL_LOCK:
        _SELF_CLAIM_RL_BUCKETS.clear()


def _check_self_claim_rate_limit(ip_addr: str) -> tuple[bool, int]:
    ip = str(ip_addr or "127.0.0.1").strip() or "127.0.0.1"
    now = time.monotonic()
    window = 600.0
    cutoff = now - window
    with _SELF_CLAIM_RL_LOCK:
        if len(_SELF_CLAIM_RL_BUCKETS) > 2048:
            for k in [bk for bk, ts in _SELF_CLAIM_RL_BUCKETS.items() if not ts or ts[-1] <= cutoff]:
                _SELF_CLAIM_RL_BUCKETS.pop(k, None)
        hist = [t for t in _SELF_CLAIM_RL_BUCKETS.get(ip, []) if t > cutoff]
        if len(hist) >= SELF_CLAIM_MAX_PER_10MIN:
            _SELF_CLAIM_RL_BUCKETS[ip] = hist
            return False, max(1, int(window - (now - hist[0])))
        hist.append(now)
        _SELF_CLAIM_RL_BUCKETS[ip] = hist
        return True, 0


# ==============================================================================
# SHARED MULTI-CHANNEL NOTIFICATION HELPERS (EMAIL + @HUONGLYAI_BOT)
# ==============================================================================


def send_transactional_email(
    to_email: str,
    subject: str,
    text_body: str,
    html_body: str | None = None,
    *,
    timeout: float = 6.0,
) -> dict[str, Any]:
    """Send transactional email via configured Brevo / Resend HTTP API or SMTP (never raises)."""
    recipient = str(to_email or "").strip().lower()
    if not is_valid_email(recipient):
        return {"ok": False, "sent": False, "reason": "invalid_email"}

    api_key = str(os.environ.get("EMAIL_PROVIDER_API_KEY") or "").strip().strip("\"'")
    smtp_host = str(os.environ.get("SMTP_HOST") or "").strip().strip("\"'")
    smtp_user = str(os.environ.get("SMTP_USER") or "").strip().strip("\"'")
    smtp_pass = str(os.environ.get("SMTP_PASS") or "").strip().strip("\"'")
    try:
        smtp_port = int(str(os.environ.get("SMTP_PORT") or "587").strip())
    except ValueError:
        smtp_port = 587
    smtp_use_ssl = str(os.environ.get("SMTP_USE_SSL") or "").strip().lower() in ("1", "true", "yes") or smtp_port == 465
    smtp_use_tls = str(os.environ.get("SMTP_USE_TLS") or "true").strip().lower() not in ("0", "false", "no")
    default_sender = smtp_user if (smtp_user and "@" in smtp_user) else "no-reply@dth206.vercel.app"
    sender = str(os.environ.get("EMAIL_FROM_ADDRESS") or default_sender).strip().strip("\"'")

    if not api_key and not smtp_host:
        return {"ok": True, "sent": False, "reason": "email_not_configured"}

    rendered_html = html_body or (
        "<div style='font-family:Inter,Arial,sans-serif;max-width:560px;margin:0 auto;padding:20px;"
        "border:1px solid #E5E2F2;border-radius:16px;color:#14121F;line-height:1.6'>"
        + "<br>".join(html.escape(line) for line in str(text_body or "").splitlines())
        + "</div>"
    )

    if api_key:
        try:
            if api_key.startswith("xkeysib-"):
                resp = requests.post(
                    "https://api.brevo.com/v3/smtp/email",
                    headers={"api-key": api_key, "Content-Type": "application/json"},
                    json={
                        "sender": {"email": sender, "name": "DTHub"},
                        "to": [{"email": recipient}],
                        "subject": subject,
                        "textContent": text_body,
                        "htmlContent": rendered_html,
                    },
                    timeout=timeout,
                )
            else:
                resp = requests.post(
                    "https://api.resend.com/emails",
                    headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
                    json={
                        "from": f"DTHub <{sender}>",
                        "to": [recipient],
                        "subject": subject,
                        "text": text_body,
                        "html": rendered_html,
                    },
                    timeout=timeout,
                )
            if resp.status_code < 400:
                return {"ok": True, "sent": True, "channel": "http_api"}
            logger.warning("[send_transactional_email http=%s]", resp.status_code)
            if not smtp_host:
                return {"ok": False, "sent": False, "reason": f"http_{resp.status_code}"}
        except Exception as exc:
            logger.warning("[send_transactional_email api error] %s", type(exc).__name__)
            if not smtp_host:
                return {"ok": False, "sent": False, "reason": "api_network_error"}

    try:
        msg = EmailMessage()
        msg["Subject"] = subject
        msg["From"] = f"DTHub <{sender}>"
        msg["To"] = recipient
        msg.set_content(text_body)
        msg.add_alternative(rendered_html, subtype="html")
        ctx = ssl.create_default_context()
        if smtp_use_ssl:
            with smtplib.SMTP_SSL(smtp_host, smtp_port, timeout=timeout, context=ctx) as server:
                if smtp_user and smtp_pass:
                    server.login(smtp_user, smtp_pass)
                server.send_message(msg)
        else:
            with smtplib.SMTP(smtp_host, smtp_port, timeout=timeout) as server:
                server.ehlo()
                if smtp_use_tls:
                    server.starttls(context=ctx)
                    server.ehlo()
                if smtp_user and smtp_pass:
                    server.login(smtp_user, smtp_pass)
                server.send_message(msg)
        return {"ok": True, "sent": True, "channel": "smtp"}
    except Exception as exc:
        logger.warning("[send_transactional_email smtp error] %s", type(exc).__name__)
        return {"ok": False, "sent": False, "reason": "smtp_error"}


def _resolve_customer_telegram_chat_id(sess, *, order=None, zalo_phone: str = "", telegram_chat_id: str = "") -> str:
    direct = str(telegram_chat_id or getattr(order, "telegram_chat_id", "") or "").strip()
    if direct:
        return direct
    uid = str(getattr(order, "user_id", "") or "").strip()
    if uid and hasattr(models, "AuthUser"):
        try:
            u = sess.get(models.AuthUser, uid)
            if u and getattr(u, "telegram_id", None):
                return str(u.telegram_id).strip()
        except Exception:
            pass
    phone = normalize_phone_vn(zalo_phone or getattr(order, "zalo", "") or "")
    if phone:
        try:
            from services.growth_rewards import _resolve_chat_id_for_zalo
            cid = _resolve_chat_id_for_zalo(sess, phone)
            if cid:
                return cid
        except Exception:
            pass
    return ""


def _resolve_customer_email(sess, *, order=None, explicit_email: str = "") -> str:
    if is_valid_email(explicit_email):
        return str(explicit_email).strip().lower()
    if order is not None:
        for cand in (
            getattr(order, "target", ""),
            getattr(order, "uid", ""),
            getattr(order, "username", ""),
            order.get_extra("email") if hasattr(order, "get_extra") else "",
        ):
            if is_valid_email(cand):
                return str(cand).strip().lower()
        uid = str(getattr(order, "user_id", "") or "").strip()
        if uid and hasattr(models, "AuthUser"):
            try:
                u = sess.get(models.AuthUser, uid)
                if u and is_valid_email(getattr(u, "email", "")):
                    return str(u.email).strip().lower()
            except Exception:
                pass
    return ""


# ==============================================================================
# FEATURE 2: SELF-CLAIM FOR UNMATCHED BANK TRANSACTIONS (/tra-cuu -> Admin 1-Click)
# ==============================================================================


def _normalize_ft_token(raw: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", str(raw or "").strip().upper())


def _parse_vnd_amount(raw: Any) -> int | None:
    if isinstance(raw, bool) or raw is None:
        return None
    if isinstance(raw, int):
        return raw
    if isinstance(raw, float):
        return int(raw) if raw.is_integer() else None
    s = re.sub(r"[^\d]", "", str(raw).strip())
    if not s:
        return None
    try:
        return int(s)
    except ValueError:
        return None


def _ft_matches_unmatched_tx(ft_norm: str, tx: models.UnmatchedTransaction) -> bool:
    if len(ft_norm) < 6:
        return False
    tx_id_norm = _normalize_ft_token(tx.trans_id or "")
    desc_norm = _normalize_ft_token(tx.description or "")
    if tx_id_norm and (ft_norm == tx_id_norm or (len(ft_norm) >= 8 and (tx_id_norm.endswith(ft_norm) or ft_norm.endswith(tx_id_norm)))):
        return True
    if len(ft_norm) >= 7 and desc_norm and ft_norm in desc_norm:
        return True
    return False


def submit_payment_self_claim(
    payload: dict[str, Any],
    *,
    client_ip: str = "127.0.0.1",
    current_user: dict[str, Any] | None = None,
    reconcile_fn: Callable[..., tuple[dict[str, Any], int]] | None = None,
    checkout_claim: bool = False,
) -> tuple[dict[str, Any], int]:
    """
    Process a customer's Self-Claim for a bank transfer missing/mistyping the order code.
    - Never exposes raw UnmatchedTransaction details to unauthenticated callers.
    - Auto-reconciles immediately (100% confidence) when buyer owns a pending/expired order AND
      both exact amount + bank FT code match an unmatched bank transaction.
    - Otherwise pairs with best unmatched candidate (60-95 confidence) for 1-touch Admin approval.
    """
    if not is_feature_enabled("payment_self_claim"):
        return {"ok": False, "error": "Tính năng tự đối soát chuyển khoản hiện đang tạm tắt."}, 404

    allowed, retry_after = _check_self_claim_rate_limit(client_ip)
    if not allowed:
        return {
            "ok": False,
            "error": "Bạn đã gửi nhiều yêu cầu đối soát liên tiếp. Vui lòng thử lại sau ít phút.",
            "retry_after": retry_after,
        }, 429

    order_code = str(payload.get("order_code") or "").strip().lstrip("#").upper()[:32]
    raw_phone = str(payload.get("zalo_phone") or payload.get("phone") or "").strip()
    norm_phone = normalize_phone_vn(raw_phone)
    if not norm_phone and current_user and current_user.get("phone"):
        norm_phone = normalize_phone_vn(str(current_user.get("phone") or ""))
    if not norm_phone or len(norm_phone) < 9:
        return {"ok": False, "error": "Vui lòng nhập đúng số điện thoại đặt hàng (9–11 chữ số)."}, 400

    amount = _parse_vnd_amount(payload.get("amount") if payload.get("amount") is not None else payload.get("claimed_amount"))
    if amount is None or amount < 1_000 or amount > 500_000_000:
        return {"ok": False, "error": "Số tiền chuyển khoản phải từ 1.000đ đến 500.000.000đ."}, 400

    raw_ft = _FT_CLEAN_RE.sub("", str(payload.get("bank_ft_code") or payload.get("ft_code") or "").strip().upper())[:128]
    ft_norm = _normalize_ft_token(raw_ft)
    if len(ft_norm) < 4 and (not checkout_claim or bool(raw_ft)):
        return {"ok": False, "error": "Vui lòng nhập mã giao dịch ngân hàng (mã FT / mã tham chiếu tối thiểu 4 ký tự)."}, 400

    bank_name = str(payload.get("bank_name") or "").strip()[:64] or None
    transfer_note = str(payload.get("transfer_note") or payload.get("note") or "").strip()[:255] or None
    receipt_raw = str(payload.get("receipt_image_data") or payload.get("receipt_url") or "").strip()
    receipt_clean: str | None = None
    if receipt_raw:
        if len(receipt_raw) > MAX_RECEIPT_DATA_LEN:
            return {"ok": False, "error": "Ảnh biên lai quá lớn (tối đa ~250KB sau nén). Vui lòng chọn ảnh nhẹ hơn."}, 400
        if receipt_raw.startswith("https://") or _DATA_IMAGE_RE.fullmatch(receipt_raw):
            receipt_clean = receipt_raw
        else:
            return {"ok": False, "error": "Định dạng ảnh biên lai không hợp lệ (chỉ nhận PNG/JPEG/WEBP)."}, 400

    sess = _new_session()
    try:
        # Prevent duplicate pending claim spam for the same FT + phone
        dup_claim = (
            sess.query(models.PaymentSelfClaim)
            .filter(
                models.PaymentSelfClaim.bank_ft_code == raw_ft,
                models.PaymentSelfClaim.zalo_phone == norm_phone,
                *([models.PaymentSelfClaim.order_code == order_code] if checkout_claim else []),
                models.PaymentSelfClaim.status.in_(("PENDING_REVIEW", "AUTO_MATCHED", "APPROVED")),
            )
            .order_by(models.PaymentSelfClaim.id.desc())
            .first()
        )
        if dup_claim is not None:
            return {
                "ok": True,
                "duplicate": True,
                "claim_code": dup_claim.claim_code,
                "status": dup_claim.status,
                "auto_matched": dup_claim.status == "AUTO_MATCHED",
                "msg": f"Yêu cầu #{dup_claim.claim_code} của bạn đã được ghi nhận ({dup_claim.status}).",
            }, 200

        # Verify target order ownership if order_code was supplied
        verified_order: models.Order | None = None
        if order_code:
            cand_order = sess.query(models.Order).filter(models.Order.order_id == order_code).first()
            if cand_order is not None:
                ord_phone = normalize_phone_vn(getattr(cand_order, "zalo", "") or "")
                ord_uid = str(getattr(cand_order, "user_id", "") or "").strip()
                owns_by_user = bool(current_user and ord_uid and str(current_user.get("id") or "") == ord_uid)
                owns_by_phone = bool(ord_phone and ord_phone == norm_phone)
                if owns_by_user or owns_by_phone:
                    verified_order = cand_order
        else:
            # If customer forgot order_code, look for their most recent PENDING/EXPIRED order matching amount + phone
            recent_cutoff = now_gmt7() - timedelta(hours=72)
            recent_orders = (
                sess.query(models.Order)
                .filter(
                    models.Order.status.in_(("PENDING", "EXPIRED", "PARTIAL_PAID")),
                    models.Order.created_at >= recent_cutoff,
                )
                .order_by(models.Order.created_at.desc())
                .limit(60)
                .all()
            )
            for ro in recent_orders:
                if normalize_phone_vn(getattr(ro, "zalo", "") or "") == norm_phone and int(ro.amount or 0) == amount:
                    verified_order = ro
                    order_code = str(ro.order_id)
                    break

        # Scan pending UnmatchedTransaction rows within recent window
        unmatched_pool = (
            sess.query(models.UnmatchedTransaction)
            .filter(func.upper(func.coalesce(models.UnmatchedTransaction.status, "PENDING")) != "MATCHED")
            .order_by(models.UnmatchedTransaction.trans_time.desc(), models.UnmatchedTransaction.id.desc())
            .limit(200)
            .all()
        )

        best_tx: models.UnmatchedTransaction | None = None
        best_score = 0
        exact_ft_amount_tx: models.UnmatchedTransaction | None = None

        for tx in unmatched_pool:
            if str(tx.status or "").strip().upper() == "IGNORED":
                continue
            tx_amt = int(tx.amount or 0)
            ft_hit = bool(ft_norm) and _ft_matches_unmatched_tx(ft_norm, tx)
            amt_exact = tx_amt == amount

            if ft_hit and amt_exact:
                exact_ft_amount_tx = tx
                best_tx = tx
                best_score = 100
                break

            score = 0
            if ft_hit:
                score += 65
            if amt_exact:
                score += 55
            elif abs(tx_amt - amount) <= 2_000:
                score += 25
            if verified_order is not None and tx_amt == int(verified_order.amount or 0):
                score += 20
            if receipt_clean:
                score += 5
            score = min(95, score)
            if score > best_score and score >= 55:
                best_score = score
                best_tx = tx

        now_dt = now_gmt7()
        claim_code = f"CLM{secrets.token_hex(3).upper()}"
        claim_row = models.PaymentSelfClaim(
            claim_code=claim_code,
            order_code=order_code or None,
            zalo_phone=norm_phone,
            claimed_amount=amount,
            bank_ft_code=raw_ft,
            bank_name=bank_name,
            transfer_note=transfer_note,
            receipt_image_data=receipt_clean,
            status="PENDING_REVIEW",
            candidate_trans_id=best_tx.trans_id if best_tx is not None else None,
            matched_trans_id=None,
            confidence_score=best_score,
            ip_address=str(client_ip or "")[:64],
            created_at=now_dt,
        )
        sess.add(claim_row)
        sess.commit()
        claim_id = int(claim_row.id)

        # Attempt instant 100%-confidence auto-reconciliation when buyer owns an unpaid order & FT+amount match!
        order_status_up = str(getattr(verified_order, "status", "") or "").strip().upper() if verified_order else ""
        can_auto_reconcile = (
            exact_ft_amount_tx is not None
            and verified_order is not None
            and order_status_up in ("PENDING", "EXPIRED", "PARTIAL_PAID", "CANCELLED")
            and amount >= int(verified_order.amount or 0)
        )
        if can_auto_reconcile:
            rec_fn = reconcile_fn
            if rec_fn is None:
                from services.bank import reconcile_manual_unmatched_transaction
                rec_fn = reconcile_manual_unmatched_transaction

            rec_payload, rec_status = rec_fn(
                exact_ft_amount_tx.trans_id,
                verified_order.order_id,
                force_override=False,
            )
            if rec_status == 200 and rec_payload.get("ok"):
                fresh_claim = sess.get(models.PaymentSelfClaim, claim_id)
                if fresh_claim is not None:
                    fresh_claim.status = "AUTO_MATCHED"
                    fresh_claim.matched_trans_id = exact_ft_amount_tx.trans_id
                    fresh_claim.resolved_at = now_gmt7()
                    fresh_claim.admin_note = f"Tự động khớp 100% FT {raw_ft} -> đơn #{verified_order.order_id}"
                    sess.commit()
                try:
                    from services.telegram_bot import send_telegram_msg
                    send_telegram_msg(
                        f"🤖 <b>[SELF-CLAIM TỰ KHỚP 100% #{html.escape(claim_code)}]</b>\n"
                        f"• Đơn hàng: <code>#{html.escape(verified_order.order_id)}</code>\n"
                        f"• Số tiền: <b>{format_currency_vnd(amount)}</b>\n"
                        f"• Mã GD Bank: <code>{html.escape(exact_ft_amount_tx.trans_id)}</code>\n"
                        f"✅ Đã tự động kích hoạt đơn hàng cho khách!"
                    )
                except Exception:
                    pass
                return {
                    "ok": True,
                    "auto_matched": True,
                    "claim_code": claim_code,
                    "order_code": verified_order.order_id,
                    "status": "AUTO_MATCHED",
                    "msg": f"Đối soát tự động thành công! Đơn #{verified_order.order_id} đã được xác nhận thanh toán và đang xử lý ngay.",
                }, 200

        # Notify Admin Telegram of queued Self-Claim with candidate score
        try:
            from services.telegram_bot import send_telegram_msg
            cand_line = (
                f"• Gợi ý khớp ({best_score}%): GD <code>{html.escape(str(best_tx.trans_id))}</code> ({format_currency_vnd(int(best_tx.amount or 0))})\n"
                if best_tx is not None
                else "• Chưa thấy GD chờ trùng khớp ngay — sẽ đối chiếu khi bank quét kỳ tới.\n"
            )
            send_telegram_msg(
                f"💸 <b>[KHÁCH BÁO QUÊN GHI MÃ ĐƠN #{html.escape(claim_code)}]</b>\n"
                f"• Mã đơn khách khai: <code>{html.escape(order_code or 'Chưa rõ')}</code>\n"
                f"• SĐT Zalo: <code>{html.escape(norm_phone)}</code>\n"
                f"• Số tiền: <b>{format_currency_vnd(amount)}</b> • Mã FT: <code>{html.escape(raw_ft)}</code>\n"
                f"• Biên lai đính kèm: {'Có ảnh' if receipt_clean else 'Không'}\n"
                f"{cand_line}"
                f"👉 Mở Admin Dòng Tiền Chờ để duyệt 1 chạm."
            )
        except Exception:
            pass

        return {
            "ok": True,
            "auto_matched": False,
            "claim_code": claim_code,
            "order_code": order_code or None,
            "status": "PENDING_REVIEW",
            "has_candidate_pair": best_tx is not None,
            "msg": (
                f"Đã ghi nhận yêu cầu đối soát #{claim_code}! Hệ thống đã gom sẵn cặp giao dịch gợi ý để Admin duyệt nhanh cho bạn."
                if best_tx is not None
                else f"Đã ghi nhận yêu cầu đối soát #{claim_code}! Hệ thống sẽ khớp ngay khi giao dịch ngân hàng đổ về."
            ),
        }, 201
    except Exception as exc:
        sess.rollback()
        logger.exception("[submit_payment_self_claim error] %s", exc)
        return {"ok": False, "error": "Không thể gửi yêu cầu đối soát lúc này. Vui lòng thử lại."}, 500
    finally:
        sess.close()


def list_payment_self_claims(
    *,
    status_filter: str = "",
    include_receipt: bool = False,
    limit: int = 100,
    db=None,
) -> list[dict[str, Any]]:
    own_db = db is None
    sess = _new_session() if own_db else db
    try:
        q = sess.query(models.PaymentSelfClaim)
        st = str(status_filter or "").strip().upper()
        if st and st != "ALL":
            q = q.filter(models.PaymentSelfClaim.status == st)
        rows = q.order_by(models.PaymentSelfClaim.created_at.desc(), models.PaymentSelfClaim.id.desc()).limit(limit).all()

        cand_tids = list({str(r.candidate_trans_id) for r in rows if r.candidate_trans_id})
        tx_map: dict[str, dict[str, Any]] = {}
        if cand_tids:
            for tx in sess.query(models.UnmatchedTransaction).filter(models.UnmatchedTransaction.trans_id.in_(cand_tids)).all():
                tx_map[str(tx.trans_id)] = tx.to_dict()

        ord_ids = list({str(r.order_code) for r in rows if r.order_code})
        ord_map: dict[str, dict[str, Any]] = {}
        if ord_ids:
            for o in sess.query(models.Order).filter(models.Order.order_id.in_(ord_ids)).all():
                ord_map[str(o.order_id)] = {
                    "order_id": o.order_id,
                    "package_name": o.package_name,
                    "amount": int(o.amount or 0),
                    "amount_formatted": format_currency_vnd(int(o.amount or 0)),
                    "status": o.status,
                    "zalo": o.zalo,
                }

        out = []
        for r in rows:
            d = r.to_dict(include_receipt=include_receipt)
            d["candidate_transaction"] = tx_map.get(str(r.candidate_trans_id or ""))
            d["target_order"] = ord_map.get(str(r.order_code or ""))
            out.append(d)
        return out
    finally:
        if own_db:
            sess.close()


def approve_payment_self_claim(
    claim_id: int,
    *,
    trans_id_override: str = "",
    order_code_override: str = "",
    force_override: bool = False,
    admin_note: str = "",
    reconcile_fn: Callable[..., tuple[dict[str, Any], int]] | None = None,
) -> tuple[dict[str, Any], int]:
    """1-Touch Admin Approval: reconciles the paired UnmatchedTransaction -> Order and marks claim APPROVED."""
    sess = _new_session()
    try:
        claim = sess.get(models.PaymentSelfClaim, int(claim_id))
        if claim is None:
            return {"ok": False, "error": "Không tìm thấy yêu cầu tự nhận tiền."}, 404
        if claim.status in ("AUTO_MATCHED", "APPROVED"):
            return {"ok": False, "error": f"Yêu cầu #{claim.claim_code} đã được duyệt khớp trước đó."}, 409

        target_tid = str(trans_id_override or claim.candidate_trans_id or "").strip()
        target_oid = str(order_code_override or claim.order_code or "").strip().lstrip("#").upper()
        if not target_tid or not target_oid:
            return {
                "ok": False,
                "error": "Cần chọn đủ Mã giao dịch ngân hàng (trans_id) và Mã đơn hàng (order_code) để duyệt khớp.",
            }, 400

        rec_fn = reconcile_fn
        if rec_fn is None:
            from services.bank import reconcile_manual_unmatched_transaction
            rec_fn = reconcile_manual_unmatched_transaction

        rec_payload, rec_status = rec_fn(target_tid, target_oid, force_override=force_override)
        if rec_status != 200 or not rec_payload.get("ok"):
            return {
                "ok": False,
                "error": str(rec_payload.get("error") or rec_payload.get("msg") or "Không thể khớp giao dịch vào đơn."),
                "reconcile_detail": rec_payload,
            }, rec_status

        fresh_claim = sess.get(models.PaymentSelfClaim, int(claim_id))
        if fresh_claim is not None:
            fresh_claim.status = "APPROVED"
            fresh_claim.matched_trans_id = target_tid
            fresh_claim.order_code = target_oid
            fresh_claim.resolved_at = now_gmt7()
            fresh_claim.admin_note = str(admin_note or f"Admin duyệt khớp 1 chạm GD {target_tid} -> #{target_oid}")[:500]
            sess.commit()
            return {
                "ok": True,
                "claim": fresh_claim.to_dict(),
                "reconcile": rec_payload,
                "msg": f"Đã duyệt khớp yêu cầu #{fresh_claim.claim_code}: GD {target_tid} -> đơn #{target_oid}!",
            }, 200
        return {"ok": True, "reconcile": rec_payload}, 200
    except Exception as exc:
        sess.rollback()
        logger.exception("[approve_payment_self_claim error] %s", exc)
        return {"ok": False, "error": str(exc)}, 500
    finally:
        sess.close()


def reject_payment_self_claim(claim_id: int, *, admin_note: str = "") -> tuple[dict[str, Any], int]:
    sess = _new_session()
    try:
        claim = sess.get(models.PaymentSelfClaim, int(claim_id))
        if claim is None:
            return {"ok": False, "error": "Không tìm thấy yêu cầu tự nhận tiền."}, 404
        if claim.status in ("AUTO_MATCHED", "APPROVED"):
            return {"ok": False, "error": "Yêu cầu đã khớp thành công, không thể từ chối."}, 409
        claim.status = "REJECTED"
        claim.resolved_at = now_gmt7()
        claim.admin_note = str(admin_note or "Thông tin FT / biên lai chưa khớp giao dịch thực tế.")[:500]
        sess.commit()
        return {"ok": True, "claim": claim.to_dict()}, 200
    except Exception as exc:
        sess.rollback()
        return {"ok": False, "error": str(exc)}, 500
    finally:
        sess.close()


# ==============================================================================
# FEATURE 3: SERVICE REOPEN & STOCK VAULT RESTOCK ALERTS (TELEGRAM + EMAIL)
# ==============================================================================


def normalize_restock_alert_key(raw_key: str = "", *, product_id: int | None = None, platform: str = "", package_id: str = "") -> str:
    if product_id and int(product_id) > 0:
        return f"stock_product:{int(product_id)}"
    clean = str(raw_key or "").strip().lower()[:64]
    if clean.startswith(("stock_product:", "premium:")):
        return clean
    if platform and package_id:
        return f"premium:{platform.strip().lower()}:{package_id.strip().lower()}"[:64]
    if platform:
        return f"premium:{platform.strip().lower()}"[:64]
    return clean


def subscribe_restock_or_reopen_alert(
    db,
    *,
    service_key: str,
    email: str = "",
    telegram_chat_id: str = "",
    telegram_username: str = "",
    zalo_phone: str = "",
) -> dict[str, Any]:
    """Subscribe a customer via Email, Telegram (@username / chat_id), or Zalo phone for reopen/restock alerts."""
    if not is_feature_enabled("restock_reopen_alerts"):
        return {"ok": False, "error": "Tính năng nhận thông báo mở lại hiện đang tạm tắt."}

    svc = str(service_key or "").strip().lower()[:64]
    if not svc:
        return {"ok": False, "error": "Thiếu mã dịch vụ hoặc sản phẩm cần nhận thông báo."}

    clean_email = str(email or "").strip().lower()[:255]
    if clean_email and not is_valid_email(clean_email):
        return {"ok": False, "error": "Địa chỉ Email không đúng định dạng."}

    clean_chat_id = re.sub(r"[^0-9\-]", "", str(telegram_chat_id or "")).strip()[:64]
    clean_tg_user = re.sub(r"[^A-Za-z0-9_]", "", str(telegram_username or "").lstrip("@"))[:64]
    norm_zalo = normalize_phone_vn(zalo_phone)

    if not clean_email and not clean_chat_id and not clean_tg_user and not norm_zalo:
        return {
            "ok": False,
            "error": "Vui lòng nhập Email, Telegram (@username) hoặc SĐT Zalo để nhận thông báo mở lại.",
        }

    channels = []
    if clean_chat_id or clean_tg_user:
        channels.append("telegram")
    if clean_email:
        channels.append("email")
    if norm_zalo and not channels:
        channels.append("zalo")
    target_channel = "+".join(channels) or "telegram"

    own_db = db is None
    sess = _new_session() if own_db else db
    try:
        clauses = []
        if clean_email and hasattr(models.MaintenanceAlert, "email"):
            clauses.append(func.lower(models.MaintenanceAlert.email) == clean_email)
        if clean_chat_id:
            clauses.append(models.MaintenanceAlert.telegram_chat_id == clean_chat_id)
        if norm_zalo:
            clauses.append(models.MaintenanceAlert.zalo_phone == norm_zalo)
        if clean_tg_user and not clauses:
            clauses.append(func.lower(models.MaintenanceAlert.telegram_username) == clean_tg_user.lower())

        existing = (
            sess.query(models.MaintenanceAlert)
            .filter(
                models.MaintenanceAlert.service_key == svc,
                models.MaintenanceAlert.status == "PENDING",
                or_(*clauses),
            )
            .order_by(models.MaintenanceAlert.id.asc())
            .first()
        )
        if existing is not None:
            dirty = False
            if clean_email and hasattr(existing, "email") and not existing.email:
                existing.email = clean_email
                dirty = True
            if clean_chat_id and not existing.telegram_chat_id:
                existing.telegram_chat_id = clean_chat_id
                dirty = True
            if clean_tg_user and not existing.telegram_username:
                existing.telegram_username = clean_tg_user
                dirty = True
            if norm_zalo and not existing.zalo_phone:
                existing.zalo_phone = norm_zalo
                dirty = True
            if dirty:
                sess.commit()
            return {
                "ok": True,
                "created": False,
                "already_subscribed": True,
                "id": existing.id,
                "service_key": svc,
                "status": "PENDING",
                "alert": existing.to_dict(),
            }

        row_kwargs: dict[str, Any] = {
            "service_key": svc,
            "target_channel": target_channel[:32],
            "zalo_phone": norm_zalo or None,
            "telegram_chat_id": clean_chat_id,
            "telegram_username": clean_tg_user or None,
            "status": "PENDING",
            "created_at": now_gmt7(),
            "notified_at": None,
        }
        if hasattr(models.MaintenanceAlert, "email"):
            row_kwargs["email"] = clean_email or None

        alert = models.MaintenanceAlert(**row_kwargs)
        sess.add(alert)
        sess.commit()
        return {
            "ok": True,
            "created": True,
            "already_subscribed": False,
            "id": alert.id,
            "service_key": svc,
            "status": "PENDING",
            "alert": alert.to_dict(),
        }
    except Exception as exc:
        if own_db:
            sess.rollback()
        logger.warning("[subscribe_restock_or_reopen_alert error] %s: %s", svc, exc)
        return {"ok": False, "error": "Không thể lưu đăng ký thông báo lúc này."}
    finally:
        if own_db:
            sess.close()


def dispatch_email_reopen_alerts(
    service_key: str,
    service_label: str = "",
    action_url: str = "",
    *,
    db=None,
    email_sender: Callable[..., dict[str, Any]] | None = None,
    defer_status_for_telegram: bool = False,
) -> dict[str, Any]:
    """Dispatch Email notifications for any PENDING `MaintenanceAlert` rows with an `email`."""
    s_key = str(service_key or "").strip().lower()[:64]
    if not s_key or not hasattr(models.MaintenanceAlert, "email"):
        return {"ok": True, "email_sent": 0}

    sender = email_sender or send_transactional_email
    own_db = db is None
    sess = _new_session() if own_db else db
    sent = 0
    try:
        rows = (
            sess.query(models.MaintenanceAlert)
            .filter(
                func.lower(models.MaintenanceAlert.service_key) == s_key,
                func.upper(models.MaintenanceAlert.status) == "PENDING",
                models.MaintenanceAlert.email.isnot(None),
            )
            .order_by(models.MaintenanceAlert.id.asc())
            .all()
        )
        if not rows:
            return {"ok": True, "email_sent": 0}

        base = _public_base_url()
        target_url = action_url or f"{base}/"
        label = str(service_label or s_key).strip()
        subject = f"[DTHub] {label} đã mở lại / có hàng trở lại!"
        text_body = (
            f"Xin chào bạn,\n\n"
            f"Dịch vụ / sản phẩm \"{label}\" mà bạn đăng ký theo dõi tại DTHub vừa mở lại và sẵn sàng giao tự động 24/7!\n\n"
            f"Đặt ngay tại: {target_url}\n\n"
            f"Cảm ơn bạn đã tin tưởng DTHub!"
        )
        now_dt = now_gmt7()
        delivered_emails: set[str] = set()
        for row in rows:
            em = str(getattr(row, "email", "") or "").strip().lower()
            if not is_valid_email(em):
                continue
            has_tg_target = bool(
                str(getattr(row, "telegram_chat_id", "") or "").strip()
                or str(getattr(row, "telegram_username", "") or "").strip()
                or str(getattr(row, "zalo_phone", "") or "").strip()
            )
            should_mark_now = not (defer_status_for_telegram and has_tg_target)
            if em in delivered_emails:
                if should_mark_now:
                    row.status = "NOTIFIED"
                    row.notified_at = now_dt
                continue
            res = sender(em, subject, text_body)
            if res.get("sent"):
                delivered_emails.add(em)
                if should_mark_now:
                    row.status = "NOTIFIED"
                    row.notified_at = now_dt
                sent += 1
        if sent > 0:
            if own_db:
                sess.commit()
            else:
                sess.flush()
        return {"ok": True, "email_sent": sent}
    except Exception as exc:
        if own_db:
            sess.rollback()
        logger.warning("[dispatch_email_reopen_alerts warning] %s: %s", s_key, exc)
        return {"ok": False, "email_sent": sent, "error": str(exc)}
    finally:
        if own_db:
            sess.close()


def notify_stock_product_restocked(
    product_id: int,
    *,
    db=None,
    email_sender: Callable[..., dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Notify waiting Telegram (@huonglyai_bot) + Email subscribers when a Stock Vault product is restocked."""
    if not is_feature_enabled("restock_reopen_alerts"):
        return {"ok": True, "skipped": True}

    own_db = db is None
    sess = _new_session() if own_db else db
    try:
        prod = sess.get(models.DigitalStockProduct, int(product_id))
        if prod is None:
            return {"ok": False, "error": "product_not_found"}
        prod_name = str(prod.name_vi or f"Sản phẩm #{product_id}")
        prem_key = str(prod.premium_service_key or "").strip().lower()

        keys_to_notify = [f"stock_product:{int(product_id)}"]
        if prem_key:
            keys_to_notify.append(f"premium:{prem_key}")
            if ":" in prem_key:
                plat_only = prem_key.split(":", 1)[0].strip()
                if plat_only:
                    keys_to_notify.append(f"premium:{plat_only}")

        tg_sent = 0
        em_sent = 0
        from services.telegram_customer_service import notify_maintenance_reopen_for_service

        for k in dict.fromkeys(keys_to_notify):
            res = notify_maintenance_reopen_for_service(k, prod_name, db=sess)
            tg_sent += int(res.get("sent") or 0)
            em_sent += int(res.get("email_sent") or 0)

        if own_db:
            sess.commit()
        return {"ok": True, "product_id": int(product_id), "telegram_sent": tg_sent, "email_sent": em_sent}
    except Exception as exc:
        if own_db:
            sess.rollback()
        logger.warning("[notify_stock_product_restocked warning] prod=%s: %s", product_id, exc)
        return {"ok": False, "error": str(exc)}
    finally:
        if own_db:
            sess.close()


def get_public_stock_availability(db=None) -> dict[str, Any]:
    """Return public-safe availability counts for Stock Vault products (zero secret leakage)."""
    own_db = db is None
    sess = _new_session() if own_db else db
    try:
        prods = (
            sess.query(models.DigitalStockProduct)
            .filter(models.DigitalStockProduct.is_active == True)  # noqa: E712
            .order_by(models.DigitalStockProduct.sort_order.asc(), models.DigitalStockProduct.id.asc())
            .all()
        )
        pids = [int(p.id) for p in prods]
        avail_map: dict[int, int] = {}
        if pids:
            rows = (
                sess.query(models.DigitalStockItem.product_id, func.count(models.DigitalStockItem.id))
                .filter(
                    models.DigitalStockItem.product_id.in_(pids),
                    models.DigitalStockItem.status == "available",
                )
                .group_by(models.DigitalStockItem.product_id)
                .all()
            )
            avail_map = {int(pid): int(cnt or 0) for pid, cnt in rows}

        # A zero automatic-delivery count does not mean an unlimited/backorder
        # product is unavailable for purchase. Read the global mode once.
        from services.tg_shop_stock_service import _get_unlimited_mode_raw
        stock_mode = _get_unlimited_mode_raw(sess)
        by_premium_key: dict[str, dict[str, Any]] = {}
        products_public: list[dict[str, Any]] = []
        for p in prods:
            avail = avail_map.get(int(p.id), 0)
            entry = {
                "product_id": int(p.id),
                "name": str(p.name_vi or ""),
                "price_vnd": int(p.price_vnd or 0),
                "available_stock": avail,
                "unlimited": stock_mode in ("1", "true", "yes", "on") or (
                    stock_mode not in ("0", "false", "no", "off")
                    and ":" in str(p.premium_service_key or "")
                ),
                "in_stock": avail > 0,
                "premium_service_key": str(p.premium_service_key or ""),
                "alert_key": f"stock_product:{int(p.id)}",
            }
            products_public.append(entry)
            pkey = str(p.premium_service_key or "").strip().lower()
            if pkey:
                prev = by_premium_key.get(pkey)
                if prev is None:
                    by_premium_key[pkey] = dict(entry)
                else:
                    prev["available_stock"] += avail
                    prev["unlimited"] = prev["unlimited"] or entry["unlimited"]
                    prev["in_stock"] = prev["available_stock"] > 0

        return {"ok": True, "by_premium_key": by_premium_key, "products": products_public}
    finally:
        if own_db:
            sess.close()


# ==============================================================================
# FEATURE 4: INSTANT STOCK VAULT -> CHỢ PREMIUM DELIVERY + AUTO WARRANTY CLAIM
# ==============================================================================


def parse_duration_days(raw_duration: str = "", fallback_name: str = "") -> int | None:
    """Parse Vietnamese subscription duration into days; return None for permanent/lifetime packages."""
    combined = f"{raw_duration or ''} {fallback_name or ''}".strip().lower()
    if not combined:
        return 30
    if any(tok in combined for tok in ("vĩnh viễn", "vinh vien", "trọn đời", "tron doi", "lifetime")):
        return None
    m_year = re.search(r"(\d+)\s*(?:năm|nam|year)", combined)
    if m_year:
        return max(1, int(m_year.group(1))) * 365
    m_month = re.search(r"(\d+)\s*(?:tháng|thang|month|thg|\bm\b)", combined)
    if m_month:
        return max(1, int(m_month.group(1))) * 30
    m_week = re.search(r"(\d+)\s*(?:tuần|tuan|week)", combined)
    if m_week:
        return max(1, int(m_week.group(1))) * 7
    m_day = re.search(r"(\d+)\s*(?:ngày|ngay|day)", combined)
    if m_day:
        return max(1, int(m_day.group(1)))
    return 30


def compute_warranty_max_replacements(duration_days: int | None) -> int:
    if duration_days is None:
        return 3
    if duration_days >= 360:
        return 5
    if duration_days >= 180:
        return 3
    if duration_days >= 90:
        return 2
    return 1


def _find_matching_vault_product_for_order(sess, order: models.Order) -> models.DigitalStockProduct | None:
    platform = str(order.get_extra("platform") or order.package_type or "").strip().lower()
    pkg_id = str(order.package_id or order.get_extra("package_id") or order.get_extra("pkg_id") or "").strip().lower()

    candidate_keys: list[str] = []
    if platform and pkg_id:
        candidate_keys.append(f"{platform}:{pkg_id}")
        candidate_keys.append(f"{platform}_{pkg_id}")
    if pkg_id:
        candidate_keys.append(pkg_id)
    if platform:
        candidate_keys.append(platform)
    candidate_keys = [k for k in dict.fromkeys(candidate_keys) if k]
    if not candidate_keys:
        return None

    prods = (
        sess.query(models.DigitalStockProduct)
        .filter(
            models.DigitalStockProduct.is_active == True,  # noqa: E712
            func.lower(models.DigitalStockProduct.premium_service_key).in_(candidate_keys),
        )
        .order_by(models.DigitalStockProduct.sort_order.asc(), models.DigitalStockProduct.id.asc())
        .all()
    )
    if not prods:
        return None

    # Sort by key specificity (exact platform:pkg_id before generic platform)
    key_rank = {k: idx for idx, k in enumerate(candidate_keys)}
    prods.sort(key=lambda p: (key_rank.get(str(p.premium_service_key or "").strip().lower(), 99), int(p.id)))
    return prods[0]


def try_instant_fulfill_premium_from_vault(
    sess,
    order: models.Order,
    *,
    email_sender: Callable[..., dict[str, Any]] | None = None,
) -> dict[str, Any] | None:
    """
    Attempt atomic instant account/invite release from `/admin/stock-vault` for a PAID Chợ Premium order.
    Returns fulfillment result dict if stock was claimed & delivered, or None to fall back to manual delivery.
    """
    if not is_feature_enabled("stock_vault_instant_warranty"):
        return None

    prod = _find_matching_vault_product_for_order(sess, order)
    if prod is None:
        return None

    qty = max(1, int(order.quantity or 1))
    now_dt = now_gmt7()
    buyer_cid = _resolve_customer_telegram_chat_id(sess, order=order)
    from services.tg_shop_stock_service import _claim_available_stock_items_in_tx, read_claimed_stock_cost

    claimed_ok, payloads, remaining_after = _claim_available_stock_items_in_tx(
        sess=sess,
        product_id=int(prod.id),
        quantity=qty,
        order_code=str(order.order_id),
        buyer_chat_id=buyer_cid or str(order.zalo or "web"),
        now_dt=now_dt,
    )
    if not claimed_ok or not payloads:
        return None

    dur_days = parse_duration_days(str(order.get_extra("duration") or ""), str(order.package_name or ""))
    max_rep = compute_warranty_max_replacements(dur_days)
    exp_dt = (now_dt + timedelta(days=dur_days)) if dur_days is not None else None

    delivery_text = "\n".join(payloads)
    warranty_desc = str(prod.warranty_desc or "Bảo hành 1 đổi 1 trong suốt thời hạn gói").strip()

    stock_cost = read_claimed_stock_cost(sess, str(order.order_id), qty)
    if stock_cost is not None:
        order.cost_amount = stock_cost
        order.set_extra("partner_cost_amount", stock_cost)
        order.set_extra("stock_cost_verified", True)
    order.status = "COMPLETED"
    order.partner_status = "SUCCESS"
    order.completed_at = now_dt
    order.updated_at = now_dt
    order.delivered = qty
    order.remains = 0
    order.set_extra("is_dispatched", True)
    order.set_extra("provider_pushed", True)
    order.set_extra("fulfilled_at", now_dt.isoformat())
    order.set_extra("fulfilled_via", "stock_vault_auto")
    order.set_extra("stock_product_id", int(prod.id))
    order.set_extra("delivery_info", delivery_text)
    order.set_extra("warranty_desc", warranty_desc)
    order.set_extra("warranty_max_replacements", max_rep)
    order.set_extra("warranty_used_count", 0)
    if exp_dt is not None:
        order.set_extra("premium_expires_at", exp_dt.isoformat())
        order.set_extra("warranty_expires_at", exp_dt.isoformat())
    sess.commit()

    # Multi-channel instant delivery notifications (never raise)
    base = _public_base_url()
    lookup_url = f"{base}/tra-cuu?order={quote(str(order.order_id))}"

    if buyer_cid:
        try:
            from services.telegram_customer_service import send_customer_message
            send_customer_message(
                buyer_cid,
                (
                    f"👑 <b>Đơn Premium #{html.escape(str(order.order_id))} đã xuất tài khoản tức thì!</b>\n\n"
                    f"• Gói: <b>{html.escape(str(order.package_name or prod.name_vi))}</b>\n"
                    f"• Thông tin tài khoản / link kích hoạt:\n"
                    f"<code>{html.escape(delivery_text)}</code>\n\n"
                    f"• Bảo hành: {html.escape(warranty_desc)} (hỗ trợ đổi tự động tối đa {max_rep} lần tại trang đơn).\n"
                    f"🔗 Xem đơn &amp; đổi bảo hành: {html.escape(lookup_url)}"
                ),
            )
        except Exception:
            pass

    buyer_email = _resolve_customer_email(sess, order=order)
    if buyer_email:
        (email_sender or send_transactional_email)(
            buyer_email,
            f"[DTHub] Bàn giao tài khoản Premium #{order.order_id} ({order.package_name or prod.name_vi})",
            (
                f"Cảm ơn bạn đã thanh toán đơn #{order.order_id} tại DTHub!\n\n"
                f"Gói dịch vụ: {order.package_name or prod.name_vi}\n"
                f"Tài khoản / Link kích hoạt của bạn:\n{delivery_text}\n\n"
                f"Chính sách bảo hành: {warranty_desc} (đổi bảo hành tự động tối đa {max_rep} lần).\n"
                f"Tra cứu & đổi bảo hành tại: {lookup_url}\n"
            ),
        )

    try:
        from routes.pwa_push import notify_order_completed_push
        notify_order_completed_push(order)
    except Exception:
        pass

    try:
        from services.telegram_bot import send_telegram_msg
        send_telegram_msg(
            f"⚡ <b>[KHO SỐ TỰ XUẤT PREMIUM #{html.escape(str(order.order_id))}]</b>\n"
            f"• Sản phẩm kho: <b>{html.escape(str(prod.name_vi))}</b> (còn tồn: <b>{remaining_after}</b>)\n"
            f"• Khách Zalo: <code>{html.escape(str(order.zalo or 'N/A'))}</code>"
        )
    except Exception:
        pass

    return {
        "ok": True,
        "skipped": False,
        "auto_vault": True,
        "order_id": str(order.order_id),
        "status": "COMPLETED",
        "partner_status": "SUCCESS",
        "stock_product_id": int(prod.id),
        "remaining_stock": remaining_after,
    }


def get_order_premium_delivery_view(order: models.Order | None) -> dict[str, Any] | None:
    """Build authenticated buyer-only Premium credentials & warranty state view."""
    if order is None or not is_feature_enabled("stock_vault_instant_warranty"):
        return None
    stype = str(order.service_type or "").strip().lower()
    oid = str(order.order_id or "").strip().upper()
    if stype not in ("premium", "vip") and not oid.startswith("PR"):
        return None

    st_up = str(order.status or "").strip().upper()
    if st_up not in ("COMPLETED", "DONE", "SUCCESS", "PAID", "PROCESSING"):
        return None

    delivery_info = str(order.get_extra("delivery_info") or "").strip()
    dur_days = parse_duration_days(str(order.get_extra("duration") or ""), str(order.package_name or ""))
    max_rep = int(order.get_extra("warranty_max_replacements") or compute_warranty_max_replacements(dur_days))
    used_rep = int(order.get_extra("warranty_used_count") or 0)
    exp_iso = str(order.get_extra("warranty_expires_at") or order.get_extra("premium_expires_at") or "").strip()

    within_expiry = True
    if exp_iso:
        try:
            exp_dt = datetime.fromisoformat(exp_iso.replace("Z", "+00:00"))
            if exp_dt.tzinfo is None:
                exp_dt = exp_dt.replace(tzinfo=models.VN_TZ)
            within_expiry = exp_dt > now_gmt7()
        except Exception:
            within_expiry = True

    is_completed = st_up in ("COMPLETED", "DONE", "SUCCESS")
    return {
        "is_premium": True,
        "has_delivery": bool(delivery_info),
        "delivery_info": delivery_info,
        "warranty_desc": str(order.get_extra("warranty_desc") or "Bảo hành theo thời hạn gói tại DTHub"),
        "warranty_used": used_rep,
        "warranty_max": max_rep,
        "warranty_remaining": max(0, max_rep - used_rep),
        "warranty_expires_at": exp_iso or None,
        "within_warranty": within_expiry,
        "can_claim_warranty": bool(is_completed and within_expiry),
        "active_warranty_ticket": order.get_extra("last_warranty_ticket_code") or None,
    }


def claim_premium_order_warranty(
    *,
    order_code: str,
    reason: str,
    phone: str = "",
    share_token: str = "",
    lookup_cookie_order_id: str | None = None,
    current_user: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], int]:
    """
    Handle customer 'Báo lỗi đăng nhập / Đổi bảo hành' on a completed Premium order:
    - Enforces strict buyer verification (logged-in owner, verified lookup session cookie, full phone, or share token).
    - Auto-dispenses 1 backup account from Stock Vault when within warranty period & quota & stock > 0.
    - Falls back cleanly to opening a pre-filled SupportTicket in `/admin/inbox` when out of stock / quota reached / manual order.
    """
    if not is_feature_enabled("stock_vault_instant_warranty"):
        return {"ok": False, "error": "Tính năng đổi bảo hành tự động hiện đang tạm tắt."}, 404

    clean_oid = str(order_code or "").strip().lstrip("#").upper()
    clean_reason = re.sub(r"\s+", " ", str(reason or "").strip())[:500]
    if not clean_oid:
        return {"ok": False, "error": "Thiếu mã đơn hàng cần bảo hành."}, 400
    if len(clean_reason) < 5:
        return {"ok": False, "error": "Vui lòng mô tả ngắn lỗi gặp phải (tối thiểu 5 ký tự, VD: Sai mật khẩu / bị văng nhóm)."}, 400

    sess = _new_session()
    try:
        order = sess.query(models.Order).filter(models.Order.order_id == clean_oid).first()
        if order is None:
            return {"ok": False, "error": "Không tìm thấy đơn phù hợp hoặc bạn chưa xác thực quyền sở hữu đơn."}, 404

        # Strict buyer authorization gate
        order_uid = str(getattr(order, "user_id", "") or "").strip()
        authorized = False
        if order_uid:
            if current_user and str(current_user.get("id") or "") == order_uid:
                authorized = True
        else:
            if lookup_cookie_order_id and lookup_cookie_order_id.upper() == clean_oid:
                authorized = True
            elif phone:
                p_in = normalize_phone_vn(phone)
                p_ord = normalize_phone_vn(getattr(order, "zalo", "") or "")
                if p_in and p_ord and p_in == p_ord:
                    authorized = True

        if not authorized and share_token:
            from services.order_lookup_service import verify_order_share_token
            if verify_order_share_token(order, share_token):
                authorized = True

        if not authorized:
            return {"ok": False, "error": "Không tìm thấy đơn phù hợp hoặc phiên tra cứu đã hết hạn. Vui lòng nhập lại SĐT đặt đơn."}, 403

        stype = str(order.service_type or "").strip().lower()
        if stype not in ("premium", "vip") and not clean_oid.startswith("PR"):
            return {"ok": False, "error": "Chức năng đổi tài khoản bảo hành chỉ áp dụng cho đơn Chợ Premium."}, 400

        st_up = str(order.status or "").strip().upper()
        if st_up not in ("COMPLETED", "DONE", "SUCCESS"):
            return {"ok": False, "error": "Đơn hàng chưa ở trạng thái hoàn tất bàn giao nên chưa thể yêu cầu đổi bảo hành."}, 400

        view = get_order_premium_delivery_view(order) or {}
        if not view.get("within_warranty", True):
            return {"ok": False, "error": "Gói dịch vụ của đơn hàng này đã hết thời hạn bảo hành."}, 400

        used_rep = int(order.get_extra("warranty_used_count") or 0)
        max_rep = int(order.get_extra("warranty_max_replacements") or 1)
        stock_pid = order.get_extra("stock_product_id")
        if not stock_pid:
            matched_prod = _find_matching_vault_product_for_order(sess, order)
            if matched_prod is not None:
                stock_pid = int(matched_prod.id)

        now_dt = now_gmt7()

        # Path A: Auto-replace from Stock Vault if under replacement cap & stock available
        if stock_pid and used_rep < max_rep:
            from services.tg_shop_stock_service import _claim_available_stock_items_in_tx
            buyer_cid = _resolve_customer_telegram_chat_id(sess, order=order)
            claimed_ok, new_items, rem_after = _claim_available_stock_items_in_tx(
                sess=sess,
                product_id=int(stock_pid),
                quantity=1,
                order_code=f"{clean_oid}_WR{used_rep + 1}",
                buyer_chat_id=buyer_cid or str(order.zalo or "web"),
                now_dt=now_dt,
            )
            if claimed_ok and new_items:
                prev_delivery = str(order.get_extra("delivery_info") or "")
                hist = list(order.get_extra("warranty_history") or [])
                hist.append(
                    {
                        "replaced_at": now_dt.isoformat(),
                        "reason": clean_reason,
                        "previous_delivery": prev_delivery,
                    }
                )
                new_delivery = "\n".join(new_items)
                new_used = used_rep + 1
                order.set_extra("warranty_history", hist)
                order.set_extra("delivery_info", new_delivery)
                order.set_extra("warranty_used_count", new_used)
                order.set_extra("warranty_max_replacements", max_rep)
                order.set_extra("stock_product_id", int(stock_pid))
                order.updated_at = now_dt
                sess.commit()

                try:
                    from services.telegram_bot import send_telegram_msg
                    send_telegram_msg(
                        f"🛡️ <b>[ĐỔI BẢO HÀNH TỰ ĐỘNG #{html.escape(clean_oid)}]</b>\n"
                        f"• Lần đổi: <b>{new_used}/{max_rep}</b> (Tồn kho còn: {rem_after})\n"
                        f"• Lý do khách báo: {html.escape(clean_reason)}"
                    )
                except Exception:
                    pass

                return {
                    "ok": True,
                    "resolution": "auto_replaced",
                    "order_id": clean_oid,
                    "delivery_info": new_delivery,
                    "new_delivery_info": new_delivery,
                    "warranty_used": new_used,
                    "warranty_max": max_rep,
                    "warranty_remaining": max(0, max_rep - new_used),
                    "msg": f"Đã cấp tự động tài khoản bảo hành mới cho đơn #{clean_oid} (lần {new_used}/{max_rep})!",
                }, 200

        # Path B: Out of stock, replacement cap reached, or manual order -> Open ticket in /admin/inbox
        existing_tk = (
            sess.query(models.SupportTicket)
            .filter(
                models.SupportTicket.order_code == clean_oid,
                models.SupportTicket.status == "OPEN",
            )
            .order_by(models.SupportTicket.id.desc())
            .first()
        )
        if existing_tk is not None:
            sess.add(
                models.SupportMessage(
                    ticket_id=existing_tk.id,
                    sender="customer",
                    body=f"[Yêu cầu đổi bảo hành Premium] {clean_reason}",
                    created_at=now_dt,
                )
            )
            existing_tk.updated_at = now_dt
            ticket_code = existing_tk.ticket_code
        else:
            ticket_code = f"TK{secrets.token_hex(3).upper()}"
            cap_note = f"(Đã dùng {used_rep}/{max_rep} lần đổi tự động)" if used_rep >= max_rep else "(Kho dự phòng tạm hết)"
            tk = models.SupportTicket(
                ticket_code=ticket_code,
                source="web",
                zalo_phone=normalize_phone_vn(getattr(order, "zalo", "") or "") or getattr(order, "zalo", None),
                telegram_chat_id=_resolve_customer_telegram_chat_id(sess, order=order) or None,
                order_code=clean_oid,
                subject=f"[Bảo hành Premium #{clean_oid}] {clean_reason[:80]}",
                status="OPEN",
                created_at=now_dt,
                updated_at=now_dt,
            )
            sess.add(tk)
            sess.flush()
            sess.add(
                models.SupportMessage(
                    ticket_id=tk.id,
                    sender="customer",
                    body=f"Yêu cầu bảo hành gói {order.package_name or 'Premium'} #{clean_oid} {cap_note}: {clean_reason}",
                    created_at=now_dt,
                )
            )

        order.set_extra("last_warranty_ticket_code", ticket_code)
        sess.commit()

        try:
            from services.telegram_bot import send_telegram_msg
            send_telegram_msg(
                f"🆘 <b>[TICKET BẢO HÀNH PREMIUM #{html.escape(ticket_code)}]</b>\n"
                f"• Đơn hàng: <code>#{html.escape(clean_oid)}</code> ({html.escape(str(order.package_name or ''))})\n"
                f"• SĐT Zalo: <code>{html.escape(str(order.zalo or 'N/A'))}</code>\n"
                f"• Lỗi khách báo: {html.escape(clean_reason)}\n"
                f"👉 Xử lý ngay tại <code>/admin/inbox</code>."
            )
        except Exception:
            pass

        return {
            "ok": True,
            "resolution": "ticket_created",
            "order_id": clean_oid,
            "ticket_code": ticket_code,
            "warranty_used": used_rep,
            "warranty_max": max_rep,
            "msg": f"Đã mở phiếu bảo hành ưu tiên #{ticket_code} gửi thẳng tới Admin Inbox! Admin sẽ cấp lại tài khoản cho bạn sớm nhất.",
        }, 200
    except Exception as exc:
        sess.rollback()
        logger.exception("[claim_premium_order_warranty error] %s", exc)
        return {"ok": False, "error": "Không thể xử lý yêu cầu bảo hành lúc này. Vui lòng thử lại."}, 500
    finally:
        sess.close()


# ==============================================================================
# FEATURE 5: 3-DAY PRE-EXPIRY PREMIUM RENEWAL REMINDER + AUTO REFUND VOUCHER
# ==============================================================================


def _compute_renewal_voucher_amount(order_amount: int, discount_pct: int = 10) -> int:
    raw = int(round(max(0, int(order_amount or 0)) * max(1, min(50, discount_pct)) / 100.0 / 1000.0)) * 1000
    return max(5_000, min(50_000, raw if raw > 0 else 5_000))


def _generate_unique_renewal_voucher_code(sess) -> str:
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    for _ in range(16):
        cand = "GH" + "".join(secrets.choice(alphabet) for _ in range(6))
        exists = (
            sess.query(models.RefundVoucher.id)
            .filter(func.upper(models.RefundVoucher.code) == cand)
            .first()
        )
        if exists is None:
            return cand
    return f"GH{secrets.token_hex(4).upper()}"


def run_premium_renewal_reminders(
    *,
    days_before: int = 3,
    discount_pct: int = 10,
    now_override: datetime | None = None,
    email_sender: Callable[..., dict[str, Any]] | None = None,
    telegram_sender: Callable[..., tuple[bool, str]] | None = None,
    db=None,
) -> dict[str, Any]:
    """
    Scan COMPLETED timed Chợ Premium orders expiring within `days_before` days (default 3 days):
    - Auto-generates an ACTIVE `RefundVoucher` (`GHxxxxxx`) in `/admin/vouchers` bound to buyer's Zalo/target.
    - Dispatches renewal reminder + voucher code + 1-click renewal URL via `@huonglyai_bot` & Email.
    - Strictly idempotent via `order.extra_data["renewal_reminder_sent_at"]`.
    """
    if not is_feature_enabled("premium_renewal_voucher_reminder"):
        return {"ok": True, "skipped": True, "reminded_count": 0, "vouchers_created": 0}

    now_dt = now_override or now_gmt7()
    window_end = now_dt + timedelta(days=max(1, int(days_before or 3)))
    lookback_start = now_dt - timedelta(days=400)

    own_db = db is None
    sess = _new_session() if own_db else db
    reminded_orders: list[dict[str, Any]] = []
    vouchers_created = 0
    tg_sent_cnt = 0
    email_sent_cnt = 0

    try:
        candidates = (
            sess.query(models.Order)
            .filter(
                models.Order.service_type == "premium",
                models.Order.status.in_(("COMPLETED", "DONE", "SUCCESS")),
                models.Order.created_at >= lookback_start,
            )
            .order_by(models.Order.created_at.asc())
            .all()
        )

        tg_send_fn = telegram_sender
        if tg_send_fn is None:
            try:
                from services.telegram_customer_service import send_customer_message
                tg_send_fn = send_customer_message
            except Exception:
                tg_send_fn = None

        base = _public_base_url()

        for order in candidates:
            if order.get_extra("renewal_reminder_sent_at"):
                continue

            dur_days = parse_duration_days(str(order.get_extra("duration") or ""), str(order.package_name or ""))
            if dur_days is None:
                continue  # Perpetual / lifetime package -> never expires

            exp_dt: datetime | None = None
            raw_exp = str(order.get_extra("premium_expires_at") or "").strip()
            if raw_exp:
                try:
                    exp_dt = datetime.fromisoformat(raw_exp.replace("Z", "+00:00"))
                    if exp_dt.tzinfo is None:
                        exp_dt = exp_dt.replace(tzinfo=models.VN_TZ)
                except Exception:
                    exp_dt = None

            if exp_dt is None:
                anchor = order.completed_at or order.paid_at or order.created_at
                if anchor is None:
                    continue
                if anchor.tzinfo is None:
                    anchor = anchor.replace(tzinfo=models.VN_TZ)
                exp_dt = anchor + timedelta(days=dur_days)

            # Must expire within (now_dt - 6h, now_dt + days_before]
            if not ((now_dt - timedelta(hours=6)) <= exp_dt <= window_end):
                continue

            base_paid = max(int(order.amount or 0), int(order.get_extra("item_amount") or 0))
            if base_paid <= 0:
                base_paid = 50_000
            voucher_amt = _compute_renewal_voucher_amount(base_paid, discount_pct=discount_pct)
            vcode = _generate_unique_renewal_voucher_code(sess)
            bound_target = normalize_phone_vn(getattr(order, "zalo", "") or "") or str(order.target or "").strip()[:128] or None

            note_str = f"Mã hoàn tiền gia hạn {order.package_name or 'Chợ Premium'} (đơn #{order.order_id})"
            hist_entry = [
                {
                    "type": "ISSUE",
                    "source": "PREMIUM_RENEWAL_AUTO",
                    "order_id": str(order.order_id),
                    "amount": voucher_amt,
                    "remaining_after": voucher_amt,
                    "initial_after": voucher_amt,
                    "note": note_str,
                    "at": int(now_dt.timestamp()),
                    "at_iso": now_dt.isoformat(),
                }
            ]
            voucher = models.RefundVoucher(
                code=vcode,
                order_id=str(order.order_id),
                order_code=str(order.order_id),
                amount=voucher_amt,
                initial_amount=voucher_amt,
                remaining_amount=voucher_amt,
                used_amount=0,
                usage_history=json.dumps(hist_entry, ensure_ascii=False),
                bound_target=bound_target,
                status="ACTIVE",
                note=note_str,
                created_at=now_dt,
            )
            sess.add(voucher)
            vouchers_created += 1

            platform = str(order.get_extra("platform") or order.package_type or "").strip().lower()
            pkg_id = str(order.package_id or order.get_extra("package_id") or order.get_extra("pkg_id") or "").strip()
            renew_url = f"{base}/?tab=premium"
            if platform:
                renew_url += f"&platform={quote(platform)}"
            if pkg_id:
                renew_url += f"&pkg={quote(pkg_id)}"
            renew_url += f"&voucher={quote(vcode)}"

            days_left = max(1, int(round((exp_dt - now_dt).total_seconds() / 86400.0)) or 1)
            exp_str = exp_dt.astimezone(models.VN_TZ).strftime("%d/%m/%Y")
            pkg_title = str(order.package_name or "Gói Premium")

            tg_ok = False
            buyer_cid = _resolve_customer_telegram_chat_id(sess, order=order)
            if buyer_cid and callable(tg_send_fn):
                try:
                    tg_msg = (
                        f"⏰ <b>Nhắc gia hạn gói {html.escape(pkg_title)} (còn ~{days_left} ngày)</b>\n\n"
                        f"• Đơn hiện tại: <code>#{html.escape(str(order.order_id))}</code> (hết hạn dự kiến: <b>{exp_str}</b>)\n"
                        f"🎁 DTHub tặng riêng bạn Mã Hoàn Tiền <b>{format_currency_vnd(voucher_amt)}</b> khi gia hạn:\n"
                        f"👉 Mã giảm trực tiếp: <code>{html.escape(vcode)}</code>\n\n"
                        f"🔗 Gia hạn 1 chạm đã điền sẵn mã: <a href=\"{html.escape(renew_url)}\">{html.escape(renew_url)}</a>"
                    )
                    kb = {"inline_keyboard": [[{"text": f"👑 Gia hạn ngay (-{format_currency_vnd(voucher_amt)})", "url": renew_url}]]}
                    tg_ok, _ = tg_send_fn(buyer_cid, tg_msg, reply_markup=kb)
                    if tg_ok:
                        tg_sent_cnt += 1
                except Exception:
                    tg_ok = False

            em_ok = False
            buyer_email = _resolve_customer_email(sess, order=order)
            if buyer_email:
                em_res = (email_sender or send_transactional_email)(
                    buyer_email,
                    f"[DTHub] Gói {pkg_title} sắp hết hạn — Tặng bạn mã giảm {format_currency_vnd(voucher_amt)} ({vcode})",
                    (
                        f"Xin chào bạn,\n\n"
                        f"Gói \"{pkg_title}\" (đơn #{order.order_id}) của bạn tại DTHub sẽ hết hạn vào khoảng ngày {exp_str} (còn ~{days_left} ngày).\n\n"
                        f"Để không bị gián đoạn trải nghiệm, DTHub gửi tặng riêng bạn Mã Hoàn Tiền / Giảm Giá:\n"
                        f"- Mã ưu đãi: {vcode}\n"
                        f"- Giá trị giảm trực tiếp: {format_currency_vnd(voucher_amt)}\n\n"
                        f"Bấm vào liên kết dưới đây để gia hạn ngay (đã điền sẵn gói & mã ưu đãi):\n"
                        f"{renew_url}\n\n"
                        f"Cảm ơn bạn đã đồng hành cùng DTHub!"
                    ),
                )
                em_ok = bool(em_res.get("sent"))
                if em_ok:
                    email_sent_cnt += 1

            order.set_extra("premium_expires_at", exp_dt.isoformat())
            order.set_extra("renewal_reminder_sent_at", now_dt.isoformat())
            order.set_extra("renewal_voucher_code", vcode)
            order.set_extra("renewal_voucher_amount", voucher_amt)

            reminded_orders.append(
                {
                    "order_id": str(order.order_id),
                    "package_name": pkg_title,
                    "expires_at": exp_str,
                    "voucher_code": vcode,
                    "voucher_amount": voucher_amt,
                    "telegram_sent": tg_ok,
                    "email_sent": em_ok,
                }
            )

        if vouchers_created > 0:
            if own_db:
                sess.commit()
            else:
                sess.flush()

        return {
            "ok": True,
            "reminded_count": len(reminded_orders),
            "sent_count": len(reminded_orders),
            "vouchers_created": vouchers_created,
            "telegram_sent": tg_sent_cnt,
            "email_sent": email_sent_cnt,
            "items": reminded_orders,
        }
    except Exception as exc:
        if own_db:
            sess.rollback()
        logger.exception("[run_premium_renewal_reminders error] %s", exc)
        return {"ok": False, "error": str(exc), "reminded_count": 0, "vouchers_created": 0}
    finally:
        if own_db:
            sess.close()
