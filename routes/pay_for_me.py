"""
Phase 17A — Pay-For-Me (/pay/<token>) & 3D Gift Riddle Verification (/api/gift/<token>/verify-riddle).

Strict Privacy & Security Invariants:
- Public Pay-For-Me HTML & JSON endpoints NEVER expose buyer Zalo phone, masked phone,
  client IP, order target (UID/username/link), or internal upstream provider names.
- Gift riddle verification checks server-side time locks (unlock_at) and constant-time
  SHA-256 comparison (models.verify_gift_riddle_answer) without ever leaking riddle_answer_hash.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import os
import re
import secrets
import sys
import threading
import time
import urllib.parse
from datetime import timedelta

from flask import Blueprint, current_app, jsonify, make_response, render_template, request
from sqlalchemy.exc import IntegrityError

import config_manager
import models

logger = logging.getLogger("routes.pay_for_me")
pay_for_me_bp = Blueprint("pay_for_me_bp", __name__)

_PAID_STATUSES = frozenset({"PAID", "DISPATCHING", "PROCESSING", "COMPLETED", "DONE"})
_CANCELLED_STATUSES = frozenset({"CANCELLED", "CANCELED", "REFUNDED"})

_PROVIDER_NOISE_RE = re.compile(
    r"\b(?:autonhanh|tangtim|tikwm|thueapibank)(?:\.[a-z0-9-]+)?\b",
    re.IGNORECASE,
)

_SERVICE_LABELS = {
    "hotlike": "Tăng Độ Hot Liên Quân",
    "chungsuc": "Chung Sức Liên Quân",
    "locket": "Locket Gold VIP",
    "mxh": "Tăng Tương Tác MXH",
    "premium": "Dịch Vụ Premium",
    "bundle": "Combo Ưu Đãi",
}

_NO_STORE_HEADER = "no-store, no-cache, must-revalidate, max-age=0"

_PFM_RATE_LOCK = threading.Lock()
_PFM_CREATE_RATE_BUCKETS: dict[str, list[float]] = {}
_PFM_LOOKUP_RATE_BUCKETS: dict[str, list[float]] = {}
_PFM_MISS_RATE_BUCKETS: dict[str, list[float]] = {}
_PFM_RATE_WINDOW_SEC = 60.0
_PFM_CREATE_MAX_REQ = 20
_PFM_LOOKUP_MAX_REQ = 60
_PFM_MISS_MAX_REQ = 20


def reset_pay_for_me_rate_limits() -> None:
    """Clear per-IP Pay-For-Me rate-limit buckets (useful for isolated unit tests)."""
    with _PFM_RATE_LOCK:
        _PFM_CREATE_RATE_BUCKETS.clear()
        _PFM_LOOKUP_RATE_BUCKETS.clear()
        _PFM_MISS_RATE_BUCKETS.clear()


def _resolve_pfm_client_ip() -> str:
    try:
        from routes.orders import get_client_ip
        ip_val = str(get_client_ip() or "").strip()
        if ip_val:
            return ip_val[:64]
    except Exception:
        pass
    return str(request.remote_addr or "127.0.0.1").strip()[:64] or "127.0.0.1"


def _consume_pfm_bucket(
    buckets: dict[str, list[float]],
    client_ip: str,
    max_req: int,
    window_sec: float = _PFM_RATE_WINDOW_SEC,
) -> bool:
    now_mono = time.monotonic()
    with _PFM_RATE_LOCK:
        if len(buckets) > 2048:
            stale = [
                k for k, vals in buckets.items()
                if not vals or (now_mono - vals[-1]) >= window_sec
            ]
            for k in stale:
                buckets.pop(k, None)
        hits = [ts for ts in buckets.get(client_ip, []) if (now_mono - ts) < window_sec]
        if len(hits) >= max_req:
            buckets[client_ip] = hits
            return False
        hits.append(now_mono)
        buckets[client_ip] = hits
        return True


def _is_pfm_bucket_exhausted(
    buckets: dict[str, list[float]],
    client_ip: str,
    max_req: int,
    window_sec: float = _PFM_RATE_WINDOW_SEC,
) -> bool:
    now_mono = time.monotonic()
    with _PFM_RATE_LOCK:
        hits = [ts for ts in buckets.get(client_ip, []) if (now_mono - ts) < window_sec]
        if hits:
            buckets[client_ip] = hits
        else:
            buckets.pop(client_ip, None)
        return len(hits) >= max_req


def _normalize_pfm_zalo(raw_val) -> str:
    if hasattr(models, "normalize_phone"):
        return str(models.normalize_phone(raw_val) or "").strip()
    digits = re.sub(r"\D", "", str(raw_val or ""))
    if digits.startswith("84") and len(digits) >= 10:
        digits = "0" + digits[2:]
    return digits


def _is_pfm_admin_authenticated() -> bool:
    try:
        from routes.admin import is_admin_authenticated
        return bool(is_admin_authenticated())
    except Exception:
        return False


def _verify_pay_for_me_owner(
    db,
    order_code: str,
    is_cart: bool,
    provided_token: str,
    provided_zalo: str,
) -> bool:
    """Verify caller owns the Order/CartBatch via Admin auth, order token, or normalized Zalo phone."""
    if _is_pfm_admin_authenticated():
        return True

    expected_tokens: list[str] = []
    expected_zalos: list[str] = []
    if is_cart:
        batch = db.get(models.CartBatch, order_code)
        children = (
            db.query(models.Order)
            .filter(models.Order.batch_code == order_code)
            .all()
        )
        if not children:
            children = (
                db.query(models.Order)
                .filter(models.Order.order_id.like(f"{order_code}-%"))
                .all()
            )
        if batch is not None and getattr(batch, "zalo", None):
            expected_zalos.append(str(batch.zalo))
        for ch in children:
            tok = str(getattr(ch, "token", "") or "").strip()
            if tok:
                expected_tokens.append(tok)
            zal = str(getattr(ch, "zalo", "") or "").strip()
            if zal:
                expected_zalos.append(zal)
    else:
        order = db.get(models.Order, order_code)
        if order is not None:
            tok = str(getattr(order, "token", "") or "").strip()
            if tok:
                expected_tokens.append(tok)
            zal = str(getattr(order, "zalo", "") or "").strip()
            if zal:
                expected_zalos.append(zal)

    clean_tok = str(provided_token or "").strip()
    if clean_tok:
        tok_bytes = clean_tok.encode("utf-8")
        for exp_tok in expected_tokens:
            if hmac.compare_digest(tok_bytes, exp_tok.encode("utf-8")):
                return True

    norm_provided = _normalize_pfm_zalo(provided_zalo)
    if norm_provided and len(norm_provided) >= 8:
        z_bytes = norm_provided.encode("utf-8")
        for raw_exp_z in expected_zalos:
            norm_exp = _normalize_pfm_zalo(raw_exp_z)
            if norm_exp and hmac.compare_digest(z_bytes, norm_exp.encode("utf-8")):
                return True

    return False


def _no_store_response(payload, status: int = 200):
    resp = make_response(jsonify(payload), status)
    resp.headers["Cache-Control"] = _NO_STORE_HEADER
    return resp


def _safe_json_body() -> dict:
    try:
        data = request.get_json(silent=True)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _clean_public_text(raw: str, max_len: int = 180) -> str:
    txt = str(raw or "").strip()
    if not txt:
        return ""
    txt = _PROVIDER_NOISE_RE.sub("DTH", txt)
    txt = re.sub(r"\s+", " ", txt).strip()
    return txt[:max_len]


def _service_label(service_type: str) -> str:
    key = str(service_type or "").strip().lower()
    return _SERVICE_LABELS.get(key, "Dịch Vụ DTH Services")


def _load_payment_cfg() -> dict:
    try:
        cfg = config_manager.load_config() or {}
    except Exception:
        cfg = {}
    pay = cfg.get("payment") if isinstance(cfg, dict) else {}
    pay = pay if isinstance(pay, dict) else {}
    return {
        "bank_id": str(pay.get("bank_id") or pay.get("bank_bin") or "970454").strip(),
        "bank_name": str(pay.get("bank_name") or "BVBank (Timo / VietQR)").strip(),
        "account_number": str(pay.get("account_number") or "").strip(),
        "account_name": str(pay.get("account_name") or "DTH SERVICES").strip(),
    }


def _build_vietqr_url(amount: int, transfer_content: str, bank_id: str, account_number: str, account_name: str) -> str:
    if not bank_id or not account_number:
        return ""
    params = urllib.parse.urlencode(
        {
            "amount": max(0, int(amount or 0)),
            "addInfo": str(transfer_content or "").strip(),
            "accountName": str(account_name or "").strip(),
        }
    )
    return f"https://img.vietqr.io/image/{bank_id}-{account_number}-compact2.png?{params}"


def _resolve_qr_and_bank(
    amount: int,
    transfer_content: str,
    stored_qr: str = "",
    stored_bank_name: str = "",
    stored_account_number: str = "",
    stored_account_name: str = "",
) -> tuple[str, dict]:
    pay_cfg = _load_payment_cfg()
    bank_id = pay_cfg["bank_id"]
    bank_name = _clean_public_text(stored_bank_name or pay_cfg["bank_name"], 100)
    account_number = str(stored_account_number or pay_cfg["account_number"]).strip()
    account_name = _clean_public_text(stored_account_name or pay_cfg["account_name"], 120)

    qr_url = str(stored_qr or "").strip()
    if not qr_url:
        qr_url = _build_vietqr_url(amount, transfer_content, bank_id, account_number, account_name)

    bank_info = {
        "bank_id": bank_id,
        "bank_name": bank_name,
        "account_number": account_number,
        "account_name": account_name,
        "transfer_content": str(transfer_content or "").strip(),
    }
    return qr_url, bank_info


def _resolve_order_or_cart(db, raw_order_code: str, is_cart_hint=None) -> dict | None:
    """Resolve either a CartBatch or single Order into a strictly PII-free payment summary."""
    code = str(raw_order_code or "").strip().lstrip("#").upper()
    if not code or len(code) > 64:
        return None

    now_vn = models.now_gmt7()
    try_cart_first = (is_cart_hint is True) or code.startswith(("CART", "BND"))

    batch = db.get(models.CartBatch, code) if try_cart_first else None
    order = None if batch is not None else db.get(models.Order, code)
    if order is None and batch is None and not try_cart_first:
        batch = db.get(models.CartBatch, code)

    if batch is not None:
        children = (
            db.query(models.Order)
            .filter(models.Order.batch_code == code)
            .order_by(models.Order.created_at.asc())
            .all()
        )
        batch_status = str(batch.status or "PENDING").strip().upper()
        all_children_paid = bool(children) and all(
            str(c.status or "").strip().upper() in _PAID_STATUSES for c in children
        )
        is_paid = (batch_status in _PAID_STATUSES) or all_children_paid
        effective_status = "PAID" if (is_paid and batch_status not in _PAID_STATUSES) else batch_status
        is_cancelled = (not is_paid) and (batch_status in _CANCELLED_STATUSES)

        exp_dt = models._parse_dt_vn(batch.expires_at)
        if exp_dt is None and batch.created_at is not None:
            created_dt = models._parse_dt_vn(batch.created_at)
            if created_dt is not None:
                exp_dt = created_dt + timedelta(minutes=30)

        is_expired = (not is_paid) and (
            effective_status == "EXPIRED" or (exp_dt is not None and exp_dt <= now_vn)
        )

        items_preview = []
        if children:
            for c in children:
                pkg = _clean_public_text(c.package_name or _service_label(c.service_type), 120)
                items_preview.append(
                    {
                        "service_label": _service_label(c.service_type),
                        "package_name": pkg,
                        "quantity": int(c.quantity or 1),
                    }
                )
        else:
            try:
                raw_items = json.loads(batch.items_json or "[]")
            except Exception:
                raw_items = []
            if isinstance(raw_items, list):
                for it in raw_items:
                    if not isinstance(it, dict):
                        continue
                    svc = str(it.get("service_type") or it.get("service") or "")
                    pkg = _clean_public_text(
                        it.get("package_name") or it.get("name") or _service_label(svc), 120
                    )
                    items_preview.append(
                        {
                            "service_label": _service_label(svc),
                            "package_name": pkg,
                            "quantity": int(it.get("quantity") or 1),
                        }
                    )

        item_count = int(batch.item_count or len(items_preview) or 1)
        if items_preview:
            top_names = ", ".join(it["package_name"] for it in items_preview[:2])
            suffix = f" (+{len(items_preview) - 2} gói)" if len(items_preview) > 2 else ""
            package_summary = f"Giỏ hàng {item_count} dịch vụ: {top_names}{suffix}"
        else:
            package_summary = f"Giỏ hàng {item_count} dịch vụ DTH"

        amount = max(0, int(batch.total_amount or 0))
        qr_url, bank_info = _resolve_qr_and_bank(
            amount=amount,
            transfer_content=code,
            stored_qr=str(batch.qr_url or ""),
            stored_bank_name=str(batch.bank_name or ""),
            stored_account_number=str(batch.account_number or ""),
            stored_account_name=str(batch.account_name or ""),
        )
        return {
            "order_code": code,
            "is_cart": True,
            "status": effective_status,
            "is_paid": is_paid,
            "is_cancelled": is_cancelled,
            "is_expired": is_expired,
            "amount": amount,
            "amount_formatted": models.format_currency_vnd(amount),
            "qr_url": qr_url,
            "bank_info": bank_info,
            "package_summary": _clean_public_text(package_summary, 220),
            "items_preview": items_preview,
            "expires_at_dt": exp_dt,
        }

    if order is not None:
        status = str(order.status or "PENDING").strip().upper()
        is_paid = status in _PAID_STATUSES
        is_cancelled = (not is_paid) and (status in _CANCELLED_STATUSES)

        exp_dt = models._parse_dt_vn(order.expires_at)
        if exp_dt is None and order.created_at is not None:
            created_dt = models._parse_dt_vn(order.created_at)
            if created_dt is not None:
                exp_dt = created_dt + timedelta(minutes=30)

        is_expired = (not is_paid) and (
            status == "EXPIRED" or (exp_dt is not None and exp_dt <= now_vn)
        )

        amount = max(0, int(order.amount or 0))
        svc_lbl = _service_label(order.service_type)
        pkg_clean = _clean_public_text(order.package_name or svc_lbl, 120)
        qty_val = int(order.quantity or 1)
        qty_hint = f" (SL: {qty_val:,})" if qty_val > 1 else ""
        package_summary = f"{svc_lbl} — {pkg_clean}{qty_hint}" if pkg_clean != svc_lbl else f"{svc_lbl}{qty_hint}"

        qr_url, bank_info = _resolve_qr_and_bank(
            amount=amount,
            transfer_content=code,
            stored_qr=str(getattr(order, "qr_url", None) or order.get_extra("qr_url") or ""),
            stored_bank_name=str(getattr(order, "bank_name", None) or order.get_extra("bank_name") or ""),
            stored_account_number=str(getattr(order, "account_number", None) or order.get_extra("account_number") or ""),
            stored_account_name=str(getattr(order, "account_name", None) or order.get_extra("account_name") or ""),
        )
        return {
            "order_code": code,
            "is_cart": False,
            "status": status,
            "is_paid": is_paid,
            "is_cancelled": is_cancelled,
            "is_expired": is_expired,
            "amount": amount,
            "amount_formatted": models.format_currency_vnd(amount),
            "qr_url": qr_url,
            "bank_info": bank_info,
            "package_summary": _clean_public_text(package_summary, 220),
            "items_preview": [
                {
                    "service_label": svc_lbl,
                    "package_name": pkg_clean,
                    "quantity": qty_val,
                }
            ],
            "expires_at_dt": exp_dt,
        }

    return None


def _build_public_pay_payload(link: models.PayForMeLink, resolved: dict) -> dict:
    """Assemble strictly PII-free public payload for /pay/<token> and /api/pay-for-me/<token>/status."""
    now_vn = models.now_gmt7()
    link_exp = models._parse_dt_vn(link.expires_at)
    order_exp = resolved.get("expires_at_dt")
    eff_exp = order_exp or link_exp
    is_paid = bool(resolved["is_paid"])
    is_expired = (not is_paid) and (
        bool(resolved["is_expired"]) or (eff_exp is not None and eff_exp <= now_vn)
    )
    return {
        "ok": True,
        "success": True,
        "token": str(link.token or ""),
        "order_code": str(resolved["order_code"] or ""),
        "is_cart": bool(resolved["is_cart"]),
        "status": str(resolved["status"] or "PENDING"),
        "is_paid": is_paid,
        "is_expired": is_expired,
        "amount": int(resolved["amount"] or 0),
        "amount_formatted": str(resolved["amount_formatted"] or "0đ"),
        "qr_url": str(resolved["qr_url"] or ""),
        "bank_info": dict(resolved["bank_info"] or {}),
        "package_summary": str(resolved["package_summary"] or "Đơn hàng DTH Services"),
        "items_preview": list(resolved.get("items_preview") or []),
        "sender_alias": _clean_public_text(link.sender_alias, 60) or "Người bạn của bạn",
        "message": _clean_public_text(link.message, 280),
        "expires_at": models.format_datetime_vn(eff_exp) if eff_exp else None,
        "expires_at_iso": models._dt_to_iso(eff_exp) if eff_exp else None,
        "server_time_iso": models._dt_to_iso(now_vn),
    }


def _resolve_riddle_hmac_secret() -> str:
    """Resolve consistent signing secret across both Flask request & offline test contexts."""
    env_sec = str(os.environ.get("SECRET_KEY") or os.environ.get("FLASK_SECRET_KEY") or "").strip()
    if env_sec:
        return env_sec
    try:
        app_sec = str(current_app.secret_key or "").strip()
        if app_sec:
            return app_sec
    except RuntimeError:
        pass
    app_mod = sys.modules.get("app")
    if app_mod is not None:
        mod_sec = str(getattr(getattr(app_mod, "app", None), "secret_key", "") or "").strip()
        if mod_sec:
            return mod_sec
    try:
        db_sec = str(models.get_or_create_persistent_secret_key() or "").strip()
        if db_sec:
            return db_sec
    except Exception:
        pass
    seed = os.environ.get("DATABASE_URL") or os.environ.get("ADMIN_PASSWORD") or "dth-gift-riddle-v1"
    return hashlib.sha256(f"dth-gift-riddle:{seed}".encode("utf-8")).hexdigest()


def _build_riddle_unlock_proof(gift_token: str, expected_hash: str) -> str:
    secret = _resolve_riddle_hmac_secret()
    msg = f"gift-riddle:{gift_token}:{expected_hash}".encode("utf-8")
    return hmac.new(secret.encode("utf-8"), msg, hashlib.sha256).hexdigest()


def verify_riddle_unlock_proof(gift_token: str, expected_hash: str, proof: str) -> bool:
    if not proof or not gift_token:
        return False
    expected = _build_riddle_unlock_proof(gift_token, expected_hash)
    return hmac.compare_digest(str(proof).strip().lower(), expected)


# ==============================================================================
# 1. PAY-FOR-ME ROUTES (/api/pay-for-me/* & /pay/<token>)
# ==============================================================================
@pay_for_me_bp.route("/api/pay-for-me/create", methods=["POST"])
def create_pay_for_me_link():
    client_ip = _resolve_pfm_client_ip()
    if not _consume_pfm_bucket(_PFM_CREATE_RATE_BUCKETS, client_ip, _PFM_CREATE_MAX_REQ):
        return _no_store_response(
            {
                "ok": False,
                "success": False,
                "code": "RATE_LIMITED",
                "msg": "Bạn thao tác quá nhanh. Vui lòng thử lại sau 1 phút.",
            },
            429,
        )

    data = _safe_json_body()
    raw_code = str(data.get("order_code") or data.get("order_id") or data.get("batch_code") or "").strip()
    is_cart_hint = data.get("is_cart")
    if isinstance(is_cart_hint, str):
        is_cart_hint = is_cart_hint.strip().lower() in ("1", "true", "yes")
    elif not isinstance(is_cart_hint, bool):
        is_cart_hint = None

    sender_alias = _clean_public_text(data.get("sender_alias") or "", 60)
    message = _clean_public_text(data.get("message") or "", 280)
    provided_token = str(
        data.get("token") or data.get("order_token") or request.headers.get("X-Order-Token") or ""
    ).strip()
    provided_zalo = str(
        data.get("zalo") or data.get("phone") or data.get("customer_zalo") or ""
    ).strip()

    if not raw_code:
        return _no_store_response(
            {"ok": False, "success": False, "msg": "Vui lòng cung cấp mã đơn hàng cần nhờ thanh toán hộ."},
            400,
        )

    is_admin = _is_pfm_admin_authenticated()
    norm_provided_zalo = _normalize_pfm_zalo(provided_zalo)
    if not is_admin and not provided_token and len(norm_provided_zalo) < 8:
        return _no_store_response(
            {
                "ok": False,
                "success": False,
                "code": "PAY_FOR_ME_FORBIDDEN",
                "msg": "Vui lòng xác thực chủ đơn (SĐT Zalo đặt đơn hoặc mã token đơn hàng) để tạo link nhờ trả hộ.",
            },
            403,
        )

    models.init_db()
    db = models.SessionLocal()
    try:
        resolved = _resolve_order_or_cart(db, raw_code, is_cart_hint=is_cart_hint)
        # An unknown code gets the same answer as someone else's order.
        if not resolved and is_admin:
            return _no_store_response(
                {"ok": False, "success": False, "msg": "Không tìm thấy đơn hàng hoặc giỏ hàng hợp lệ."},
                404,
            )

        code = resolved["order_code"] if resolved else ""
        is_cart = bool(resolved and resolved["is_cart"])
        if not resolved or not _verify_pay_for_me_owner(db, code, is_cart, provided_token, provided_zalo):
            return _no_store_response(
                {
                    "ok": False,
                    "success": False,
                    "code": "PAY_FOR_ME_FORBIDDEN",
                    "msg": "Mã đơn hoặc thông tin xác thực không khớp với chủ đơn hàng, không thể tạo hoặc ghi đè liên kết.",
                },
                403,
            )

        if resolved.get("is_cancelled"):
            return _no_store_response(
                {"ok": False, "success": False, "msg": "Đơn hàng này đã bị hủy, không thể tạo link nhờ trả hộ."},
                400,
            )

        now_vn = models.now_gmt7()
        exp_dt = resolved.get("expires_at_dt") or (now_vn + timedelta(minutes=30))

        existing = (
            db.query(models.PayForMeLink)
            .filter(
                models.PayForMeLink.order_code == code,
                models.PayForMeLink.is_cart == is_cart,
            )
            .order_by(models.PayForMeLink.id.desc())
            .first()
        )
        if existing is not None:
            if sender_alias:
                existing.sender_alias = sender_alias
            if message:
                existing.message = message
            if exp_dt is not None:
                existing.expires_at = exp_dt
            db.commit()
            db.refresh(existing)
            link = existing
        else:
            token = secrets.token_urlsafe(16)
            link = models.PayForMeLink(
                token=token,
                order_code=code,
                is_cart=is_cart,
                sender_alias=sender_alias or "Người bạn của bạn",
                message=message,
                expires_at=exp_dt,
            )
            db.add(link)
            db.commit()
            db.refresh(link)

        rel_url = f"/pay/{link.token}"
        host_base = request.host_url.rstrip("/")
        full_url = f"{host_base}{rel_url}"
        link_exp = models._parse_dt_vn(link.expires_at)
        return _no_store_response(
            {
                "ok": True,
                "success": True,
                "token": link.token,
                "order_code": link.order_code,
                "is_cart": bool(link.is_cart),
                "url": rel_url,
                "full_url": full_url,
                "sender_alias": link.sender_alias,
                "message": link.message,
                "expires_at": models.format_datetime_vn(link_exp) if link_exp else None,
                "expires_at_iso": models._dt_to_iso(link_exp) if link_exp else None,
            },
            200,
        )
    except IntegrityError:
        db.rollback()
        return _no_store_response(
            {"ok": False, "success": False, "msg": "Vui lòng thử tạo lại liên kết nhờ thanh toán hộ."},
            409,
        )
    except Exception as exc:
        db.rollback()
        logger.warning("create_pay_for_me_link failed: %s", type(exc).__name__)
        return _no_store_response(
            {"ok": False, "success": False, "msg": "Không thể tạo liên kết nhờ thanh toán hộ lúc này."},
            500,
        )
    finally:
        db.close()


@pay_for_me_bp.route("/pay/<token>", methods=["GET"])
def pay_for_me_page(token):
    client_ip = _resolve_pfm_client_ip()
    if (
        not _consume_pfm_bucket(_PFM_LOOKUP_RATE_BUCKETS, client_ip, _PFM_LOOKUP_MAX_REQ)
        or _is_pfm_bucket_exhausted(_PFM_MISS_RATE_BUCKETS, client_ip, _PFM_MISS_MAX_REQ)
    ):
        resp = make_response("Bạn thao tác quá nhanh. Vui lòng thử lại sau 1 phút.", 429)
        resp.headers["Cache-Control"] = _NO_STORE_HEADER
        return resp

    clean_tok = str(token or "").strip()
    if not clean_tok or len(clean_tok) > 64:
        if not _consume_pfm_bucket(_PFM_MISS_RATE_BUCKETS, client_ip, _PFM_MISS_MAX_REQ):
            resp = make_response("Bạn thao tác quá nhanh. Vui lòng thử lại sau 1 phút.", 429)
            resp.headers["Cache-Control"] = _NO_STORE_HEADER
            return resp
        resp = make_response(
            render_template("pay_for_me.html", not_found=True, pay_data=None, pay_token=""),
            404,
        )
        resp.headers["Cache-Control"] = _NO_STORE_HEADER
        return resp

    models.init_db()
    db = models.SessionLocal()
    try:
        link = db.query(models.PayForMeLink).filter(models.PayForMeLink.token == clean_tok).first()
        if link is None:
            if not _consume_pfm_bucket(_PFM_MISS_RATE_BUCKETS, client_ip, _PFM_MISS_MAX_REQ):
                resp = make_response("Bạn thao tác quá nhanh. Vui lòng thử lại sau 1 phút.", 429)
                resp.headers["Cache-Control"] = _NO_STORE_HEADER
                return resp
            resp = make_response(
                render_template("pay_for_me.html", not_found=True, pay_data=None, pay_token=clean_tok),
                404,
            )
            resp.headers["Cache-Control"] = _NO_STORE_HEADER
            return resp

        resolved = _resolve_order_or_cart(db, link.order_code, is_cart_hint=bool(link.is_cart))
        if not resolved:
            if not _consume_pfm_bucket(_PFM_MISS_RATE_BUCKETS, client_ip, _PFM_MISS_MAX_REQ):
                resp = make_response("Bạn thao tác quá nhanh. Vui lòng thử lại sau 1 phút.", 429)
                resp.headers["Cache-Control"] = _NO_STORE_HEADER
                return resp
            resp = make_response(
                render_template("pay_for_me.html", not_found=True, pay_data=None, pay_token=clean_tok),
                404,
            )
            resp.headers["Cache-Control"] = _NO_STORE_HEADER
            return resp

        pay_data = _build_public_pay_payload(link, resolved)
        resp = make_response(
            render_template("pay_for_me.html", not_found=False, pay_data=pay_data, pay_token=clean_tok),
            200,
        )
        resp.headers["Cache-Control"] = _NO_STORE_HEADER
        return resp
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


@pay_for_me_bp.route("/api/pay-for-me/<token>/status", methods=["GET"])
def pay_for_me_status(token):
    client_ip = _resolve_pfm_client_ip()
    if (
        not _consume_pfm_bucket(_PFM_LOOKUP_RATE_BUCKETS, client_ip, _PFM_LOOKUP_MAX_REQ)
        or _is_pfm_bucket_exhausted(_PFM_MISS_RATE_BUCKETS, client_ip, _PFM_MISS_MAX_REQ)
    ):
        return _no_store_response(
            {
                "ok": False,
                "success": False,
                "code": "RATE_LIMITED",
                "msg": "Bạn thao tác quá nhanh. Vui lòng thử lại sau 1 phút.",
            },
            429,
        )

    clean_tok = str(token or "").strip()
    if not clean_tok or len(clean_tok) > 64:
        if not _consume_pfm_bucket(_PFM_MISS_RATE_BUCKETS, client_ip, _PFM_MISS_MAX_REQ):
            return _no_store_response(
                {
                    "ok": False,
                    "success": False,
                    "code": "RATE_LIMITED",
                    "msg": "Bạn thao tác quá nhanh. Vui lòng thử lại sau 1 phút.",
                },
                429,
            )
        return _no_store_response(
            {"ok": False, "success": False, "msg": "Không tìm thấy liên kết nhờ thanh toán hộ."},
            404,
        )

    models.init_db()
    db = models.SessionLocal()
    try:
        link = db.query(models.PayForMeLink).filter(models.PayForMeLink.token == clean_tok).first()
        if link is None:
            if not _consume_pfm_bucket(_PFM_MISS_RATE_BUCKETS, client_ip, _PFM_MISS_MAX_REQ):
                return _no_store_response(
                    {
                        "ok": False,
                        "success": False,
                        "code": "RATE_LIMITED",
                        "msg": "Bạn thao tác quá nhanh. Vui lòng thử lại sau 1 phút.",
                    },
                    429,
                )
            return _no_store_response(
                {"ok": False, "success": False, "msg": "Không tìm thấy liên kết nhờ thanh toán hộ."},
                404,
            )
        resolved = _resolve_order_or_cart(db, link.order_code, is_cart_hint=bool(link.is_cart))
        if not resolved:
            if not _consume_pfm_bucket(_PFM_MISS_RATE_BUCKETS, client_ip, _PFM_MISS_MAX_REQ):
                return _no_store_response(
                    {
                        "ok": False,
                        "success": False,
                        "code": "RATE_LIMITED",
                        "msg": "Bạn thao tác quá nhanh. Vui lòng thử lại sau 1 phút.",
                    },
                    429,
                )
            return _no_store_response(
                {"ok": False, "success": False, "msg": "Đơn hàng tương ứng không còn tồn tại."},
                404,
            )
        # Backup throttled bank scan when payer keeps Pay-For-Me QR page open
        res_st = str(resolved.get("status") or "").strip().upper()
        if res_st in ("PENDING", "WAITING_PAYMENT", "PARTIAL_PAID"):
            order_code_snap = link.order_code
            is_cart_snap = bool(link.is_cart)
            try:
                if models.try_acquire_global_bank_scan_slot(cooldown_seconds=12, force=False):
                    db.close()
                    models.SessionLocal.remove()
                    try:
                        from services.bank import fetch_and_sync_zalopay_bank
                        fetch_and_sync_zalopay_bank(force=False)
                    except Exception:
                        pass
                    finally:
                        models.SessionLocal.remove()
                        db = models.SessionLocal()
                    link = db.query(models.PayForMeLink).filter(models.PayForMeLink.token == clean_tok).first()
                    if link is None:
                        return _no_store_response(
                            {"ok": False, "success": False, "msg": "Không tìm thấy liên kết nhờ thanh toán hộ."},
                            404,
                        )
                    resolved = _resolve_order_or_cart(db, order_code_snap, is_cart_hint=is_cart_snap) or resolved
            except Exception:
                try:
                    db.rollback()
                except Exception:
                    pass
        payload = _build_public_pay_payload(link, resolved)
        return _no_store_response(payload, 200)
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


# ==============================================================================
# 2. 3D GIFT RIDDLE & TIME-LOCK VERIFICATION (/api/gift/<token>/verify-riddle)
# ==============================================================================
@pay_for_me_bp.route("/api/gift/<token>/verify-riddle", methods=["POST"])
def verify_gift_riddle(token):
    clean_tok = str(token or "").strip()
    if not clean_tok or len(clean_tok) > 64:
        return _no_store_response(
            {"ok": False, "success": False, "unlocked": False, "msg": "Không tìm thấy hộp quà này."},
            404,
        )

    data = _safe_json_body()
    raw_answer = data.get("answer")
    if raw_answer is None:
        raw_answer = data.get("riddle_answer")

    models.init_db()
    db = models.SessionLocal()
    try:
        gift = db.query(models.GiftLink).filter(models.GiftLink.gift_token == clean_tok).first()
        if gift is None:
            return _no_store_response(
                {"ok": False, "success": False, "unlocked": False, "msg": "Không tìm thấy hộp quà này."},
                404,
            )

        now_vn = models.now_gmt7()
        unlock_dt = models._parse_dt_vn(gift.unlock_at)
        if unlock_dt is not None and unlock_dt > now_vn:
            seconds_remaining = max(1, int((unlock_dt - now_vn).total_seconds()))
            return _no_store_response(
                {
                    "ok": False,
                    "success": False,
                    "unlocked": False,
                    "code": "LOCKED_BY_TIME",
                    "is_locked_by_time": True,
                    "unlock_at": models.format_datetime_vn(unlock_dt),
                    "unlock_at_iso": models._dt_to_iso(unlock_dt),
                    "seconds_remaining": seconds_remaining,
                    "msg": "Món quà đang được khóa hẹn giờ mở. Vui lòng chờ hết đếm ngược!",
                },
                423,
            )

        expected_hash = str(gift.riddle_answer_hash or "").strip()
        if not expected_hash:
            proof = _build_riddle_unlock_proof(clean_tok, "")
            return _no_store_response(
                {
                    "ok": True,
                    "success": True,
                    "unlocked": True,
                    "unlock_proof": proof,
                    "msg": "Hộp quà đã sẵn sàng mở khóa!",
                },
                200,
            )

        if not models.verify_gift_riddle_answer(str(raw_answer or ""), expected_hash):
            return _no_store_response(
                {
                    "ok": False,
                    "success": False,
                    "unlocked": False,
                    "code": "WRONG_RIDDLE_ANSWER",
                    "msg": "Đáp án chưa chính xác! Thử lại nhé (không phân biệt chữ hoa/thường hay khoảng trắng thừa).",
                },
                403,
            )

        proof = _build_riddle_unlock_proof(clean_tok, expected_hash)
        return _no_store_response(
            {
                "ok": True,
                "success": True,
                "unlocked": True,
                "unlock_proof": proof,
                "msg": "Chính xác! Đã mở khóa hộp quà thành công.",
            },
            200,
        )
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
