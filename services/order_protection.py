"""#147 Order Anti-Spam (Phone/IP Soft-Hold) & #150 4-Layer Bot Order Protection (Risk Score)."""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

import models
from models_growth_security import OrderSecurityMeta, ensure_growth_security_tables
from services.affiliate_v2 import COMPLETED_ORDER_STATUSES
from services.data_crypto import decrypt, hmac_lookup_hash, normalize_phone_canonical

DEFAULT_SPAM_RULES: dict[str, int] = {
    "max_orders_per_phone_hour": 3,
    "max_orders_per_ip_hour": 8,
    "max_distinct_phones_per_ip_day": 5,
    "vip_whitelist_multiplier": 2,
    "min_completed_orders_for_whitelist": 2,
    "min_form_fill_seconds": 3,
}


def _form_ts_secret() -> bytes:
    secret = (
        os.environ.get("FORM_TS_SECRET")
        or os.environ.get("HMAC_SECRET_KEY")
        or os.environ.get("SECRET_KEY")
        or "dthub-form-ts-secret"
    )
    return str(secret).encode("utf-8")


def issue_signed_form_timestamp(now_ts: int | None = None) -> str:
    """Issue HMAC-signed render timestamp for #150 bot timing check (tamper-proof)."""
    ts = int(time.time()) if now_ts is None else int(now_ts)
    sig = hmac.new(_form_ts_secret(), str(ts).encode("utf-8"), hashlib.sha256).hexdigest()[:24]
    return f"{ts}.{sig}"


def verify_signed_form_timestamp(token: str | None, *, now_ts: int | None = None) -> tuple[bool, int]:
    """Return (valid_signature, elapsed_seconds)."""
    raw = str(token or "").strip()
    if "." not in raw:
        return False, 0
    ts_part, sig_part = raw.split(".", 1)
    if not ts_part.isdigit():
        return False, 0
    expected = hmac.new(_form_ts_secret(), ts_part.encode("utf-8"), hashlib.sha256).hexdigest()[:24]
    if not hmac.compare_digest(sig_part.encode("utf-8"), expected.encode("utf-8")):
        return False, 0
    now_i = int(time.time()) if now_ts is None else int(now_ts)
    elapsed = now_i - int(ts_part)
    return True, elapsed


def verify_turnstile_token(
    token: str | None,
    *,
    client_ip: str = "",
    http_verify: Callable[[str, str, str], bool] | None = None,
) -> tuple[bool, bool]:
    """Verify Cloudflare Turnstile token server-side.
    Returns (configured, passed). When TURNSTILE_SECRET_KEY is unset, returns (False, True).
    """
    secret = str(os.environ.get("TURNSTILE_SECRET_KEY") or "").strip()
    if not secret:
        return False, True
    tok = str(token or "").strip()
    if not tok:
        return True, False
    if http_verify is not None:
        return True, bool(http_verify(secret, tok, client_ip))
    try:
        body = urllib.parse.urlencode({"secret": secret, "response": tok, "remoteip": client_ip}).encode("utf-8")
        req = urllib.request.Request(
            "https://challenges.cloudflare.com/turnstile/v0/siteverify",
            data=body,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=5.0) as resp:
            parsed = json.loads(resp.read().decode("utf-8", errors="replace"))
            return True, bool(parsed.get("success"))
    except Exception:
        # Fail-safe: external captcha network hiccup should not hard-block legitimate orders
        return True, False


def _is_whitelisted_customer(db, norm_phone: str, is_vip: bool = False) -> bool:
    if is_vip:
        return True
    if not norm_phone:
        return False
    completed = 0
    for od in (
        db.query(models.Order)
        .filter(models.Order.status.in_(list(COMPLETED_ORDER_STATUSES)))
        .order_by(models.Order.created_at.desc())
        .limit(300)
        .all()
    ):
        od_phone = normalize_phone_canonical(decrypt(od.zalo) if od.zalo else "")
        if od_phone == norm_phone:
            completed += 1
            if completed >= DEFAULT_SPAM_RULES["min_completed_orders_for_whitelist"]:
                return True
    return False


def evaluate_order_spam_and_bot_risk(
    *,
    phone: str,
    client_ip: str,
    honeypot: str = "",
    form_ts_token: str | None = None,
    turnstile_token: str | None = None,
    is_vip: bool = False,
    rules_override: dict[str, int] | None = None,
    now_utc: datetime | None = None,
    turnstile_verifier: Callable[[str, str, str], bool] | None = None,
) -> dict[str, Any]:
    """Combined #147 (anti-spam soft-hold) + #150 (4-layer bot risk score).

    Returns:
      - action: "allow" | "hold" | "reject"
      - risk_score: int (never shown to customer)
      - reasons: list[str] (e.g. ["spam_sdt"], ["honeypot", "fast_submit"])
      - customer_message: polite Vietnamese text when rejected
    """
    ensure_growth_security_tables()
    rules = dict(DEFAULT_SPAM_RULES)
    if rules_override:
        rules.update(rules_override)

    now = now_utc or datetime.now(timezone.utc)
    now_naive = now.replace(tzinfo=None) if now.tzinfo else now
    norm_phone = normalize_phone_canonical(phone)
    phone_h = hmac_lookup_hash(norm_phone, normalizer="phone") if norm_phone else ""
    ip_h = hmac_lookup_hash(client_ip or "127.0.0.1", normalizer="raw")

    risk_score = 0
    reasons: list[str] = []
    signals: dict[str, Any] = {}

    # Layer 1 (#150): Honeypot -> +100
    if str(honeypot or "").strip():
        risk_score += 100
        reasons.append("honeypot")
        signals["honeypot_filled"] = True

    # Layer 2 (#150): Form fill time < 3s (HMAC-signed timestamp) -> +50
    if form_ts_token is not None and str(form_ts_token).strip():
        valid_sig, elapsed = verify_signed_form_timestamp(form_ts_token, now_ts=int(now.timestamp()))
        signals["form_ts_valid"] = valid_sig
        signals["form_elapsed_sec"] = elapsed
        if not valid_sig or elapsed < int(rules["min_form_fill_seconds"]):
            risk_score += 50
            reasons.append("fast_submit")

    # Layer 3 (#150): Cloudflare Turnstile (skipped if TURNSTILE_SECRET_KEY unset) -> fail +60
    ts_configured, ts_passed = verify_turnstile_token(
        turnstile_token,
        client_ip=client_ip,
        http_verify=turnstile_verifier,
    )
    signals["turnstile_configured"] = ts_configured
    signals["turnstile_passed"] = ts_passed
    if ts_configured and not ts_passed:
        risk_score += 60
        reasons.append("turnstile_fail")

    # Layer 4 (#147 + #150): Phone & IP frequency limits (with 2x VIP/repeat-buyer whitelist)
    db = models.SessionLocal()
    try:
        whitelisted = _is_whitelisted_customer(db, norm_phone, is_vip=is_vip)
        mult = int(rules["vip_whitelist_multiplier"]) if whitelisted else 1
        max_phone_hr = int(rules["max_orders_per_phone_hour"]) * mult
        max_ip_hr = int(rules["max_orders_per_ip_hour"]) * mult
        max_phones_ip_day = int(rules["max_distinct_phones_per_ip_day"]) * mult
        signals["whitelisted"] = whitelisted

        cutoff_1h = now_naive - timedelta(hours=1)
        cutoff_24h = now_naive - timedelta(hours=24)

        if phone_h:
            phone_1h_count = (
                db.query(OrderSecurityMeta.id)
                .filter(OrderSecurityMeta.phone_hash == phone_h, OrderSecurityMeta.created_at >= cutoff_1h)
                .count()
            )
            signals["phone_1h_count"] = phone_1h_count
            if phone_1h_count >= max_phone_hr:
                risk_score += 60
                reasons.append("spam_sdt")

        ip_1h_rows = (
            db.query(OrderSecurityMeta)
            .filter(OrderSecurityMeta.ip_hash == ip_h, OrderSecurityMeta.created_at >= cutoff_1h)
            .all()
        )
        signals["ip_1h_count"] = len(ip_1h_rows)
        if len(ip_1h_rows) >= max_ip_hr:
            risk_score += 60
            reasons.append("spam_ip")

        ip_24h_rows = (
            db.query(OrderSecurityMeta.phone_hash)
            .filter(OrderSecurityMeta.ip_hash == ip_h, OrderSecurityMeta.created_at >= cutoff_24h)
            .all()
        )
        distinct_phones = {r[0] for r in ip_24h_rows if r[0]}
        if phone_h:
            distinct_phones.add(phone_h)
        signals["ip_24h_distinct_phones"] = len(distinct_phones)
        if len(distinct_phones) > max_phones_ip_day:
            risk_score += 60
            reasons.append("spam_ip_multi_phone")
    finally:
        db.close()

    # Decision policy: >=100 reject (unless pure spam soft-hold without bot signals), >=60 soft-hold
    has_bot_signal = any(r in ("honeypot", "fast_submit", "turnstile_fail") for r in reasons)
    if risk_score >= 100 and has_bot_signal:
        action = "reject"
    elif risk_score >= 60 or reasons:
        action = "hold"
    else:
        action = "allow"

    return {
        "action": action,
        "risk_score": risk_score,
        "reasons": reasons,
        "reason_str": ",".join(reasons),
        "phone_hash": phone_h,
        "ip_hash": ip_h,
        "signals": signals,
        "customer_message": "Vui lòng thử lại sau ít phút." if action == "reject" else "",
    }


def record_order_security_meta(
    *,
    order_id: str,
    evaluation: dict[str, Any],
    source_tag: str = "",
    utm_dict: dict[str, Any] | None = None,
) -> None:
    ensure_growth_security_tables()
    db = models.SessionLocal()
    try:
        review_status = "pending_review" if evaluation.get("action") == "hold" else "clear"
        row = db.query(OrderSecurityMeta).filter(OrderSecurityMeta.order_id == order_id).first()
        if row is None:
            row = OrderSecurityMeta(
                order_id=order_id,
                phone_hash=str(evaluation.get("phone_hash") or ""),
                ip_hash=str(evaluation.get("ip_hash") or ""),
                risk_score=int(evaluation.get("risk_score") or 0),
                review_reason=str(evaluation.get("reason_str") or "")[:160],
                review_status=review_status,
                source_tag=str(source_tag or "")[:160],
                utm_json=json.dumps(utm_dict or {}, ensure_ascii=False),
                signals_json=json.dumps(evaluation.get("signals") or {}, ensure_ascii=False),
                created_at=datetime.now(timezone.utc).replace(tzinfo=None),
            )
            db.add(row)
        else:
            row.risk_score = int(evaluation.get("risk_score") or 0)
            row.review_reason = str(evaluation.get("reason_str") or "")[:160]
            row.review_status = review_status
            row.signals_json = json.dumps(evaluation.get("signals") or {}, ensure_ascii=False)
        db.commit()
    except Exception:
        db.rollback()
    finally:
        db.close()
