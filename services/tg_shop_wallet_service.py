"""
Telegram Shop Wallet, Dual Currency (VNĐ / USDT), VietQR & Binance Pay Deposit,
Referral Commission, and Partner API Key Service.

Strict guardrails:
- Zero hardcoded secrets, tokens, or chat_ids.
- PostgreSQL (`pg8000`) & SQLite WAL compatible: atomic conditional SQL updates,
  explicit `session.rollback()` in every `except` block.
- Double-locked deposit idempotency: `ProcessedTransaction` UNIQUE + `TelegramWalletTx.gateway_tx_id` UNIQUE.
"""

from __future__ import annotations

import hashlib
import html
import logging
import math
import os
import re
import secrets
import time
import urllib.parse
from typing import Any

from sqlalchemy.exc import IntegrityError, OperationalError

from config_manager import config_manager, payment_default
import models
from services.tg_shop_i18n import (
    DEFAULT_EXCHANGE_RATE_USDT,
    DEFAULT_REFERRAL_PERCENT,
    fmt_usdt,
    fmt_vnd,
    normalize_lang,
    t,
)
from utils import now_gmt7

logger = logging.getLogger("tg_shop_wallet_service")

SETTING_KEY_EXCHANGE_RATE_USDT = "exchange_rate_usdt"
SETTING_KEY_BINANCE_PAY_ID = "binance_pay_id"
SETTING_KEY_REFERRAL_PERCENT = "referral_percent"

MIN_VIETQR_DEPOSIT_VND = 10_000
_NAP_CODE_RE = re.compile(r"(?<![A-Z0-9])(NAP)[-_\s:.]*([A-Z0-9]{4,20})(?![A-Z0-9])", re.IGNORECASE)
_NAP_LOOSE_RE = re.compile(r"(NAP)[-_\s:.]*([A-Z0-9]{4,20})", re.IGNORECASE)


def _new_session():
    factory = getattr(models.SessionLocal, "session_factory", None)
    if callable(factory):
        return factory()
    return models.SessionLocal()


def _read_app_config_value(key: str, db=None) -> str:
    own_db = db is None
    sess = _new_session() if own_db else db
    try:
        row = sess.query(models.AppConfig).filter(models.AppConfig.key == key).first()
        return str(row.value or "").strip() if row is not None else ""
    except Exception:
        try:
            sess.rollback()
        except Exception:
            pass
        return ""
    finally:
        if own_db:
            sess.close()


def _write_app_config_value(key: str, value: str, db=None) -> None:
    own_db = db is None
    sess = _new_session() if own_db else db
    try:
        now_dt = now_gmt7()
        row = sess.query(models.AppConfig).filter(models.AppConfig.key == key).first()
        if row is None:
            sess.add(models.AppConfig(key=str(key)[:64], value=str(value), updated_at=now_dt))
        else:
            row.value = str(value)
            row.updated_at = now_dt
        if own_db:
            sess.commit()
        else:
            sess.flush()
    except Exception:
        try:
            sess.rollback()
        except Exception:
            pass
        raise
    finally:
        if own_db:
            sess.close()


# ==============================================================================
# 1. DYNAMIC SETTINGS (EXCHANGE RATE USDT, BINANCE PAY ID, REFERRAL %)
# ==============================================================================


def get_exchange_rate_usdt(db=None) -> float:
    """Resolve live VNĐ/USDT rate: AppConfig -> config_manager -> env -> 25500."""
    raw = _read_app_config_value(SETTING_KEY_EXCHANGE_RATE_USDT, db=db)
    if not raw:
        try:
            cfg = config_manager.load_config() or {}
            tg_shop = cfg.get("tg_shop") if isinstance(cfg.get("tg_shop"), dict) else {}
            cand = tg_shop.get("exchange_rate_usdt") or cfg.get("exchange_rate_usdt")
            if cand is not None and str(cand).strip() != "":
                raw = str(cand).strip()
        except Exception:
            raw = ""
    if not raw:
        raw = str(os.environ.get("EXCHANGE_RATE_USDT") or "").strip()
    try:
        val = float(raw)
        if val >= 1000.0:
            return val
    except (TypeError, ValueError):
        pass
    return float(DEFAULT_EXCHANGE_RATE_USDT)


def set_exchange_rate_usdt(rate: float, db=None) -> float:
    """Persist live VNĐ/USDT rate to AppConfig (and mirror safely to config_manager)."""
    val = float(rate)
    if val < 1000.0 or val > 10_000_000.0:
        raise ValueError("Tỷ giá USDT phải nằm trong khoảng 1.000 – 10.000.000 VNĐ.")
    clean_str = str(int(round(val))) if abs(val - round(val)) < 1e-6 else f"{val:.2f}"
    _write_app_config_value(SETTING_KEY_EXCHANGE_RATE_USDT, clean_str, db=db)
    try:
        cfg = config_manager.load_config() or {}
        if isinstance(cfg, dict):
            cfg.setdefault("tg_shop", {})["exchange_rate_usdt"] = val
            cfg["exchange_rate_usdt"] = val
            config_manager.save_config(cfg)
    except Exception:
        pass
    return val


def get_binance_pay_id(db=None) -> str:
    """Resolve Binance Pay ID: AppConfig -> config_manager -> env BINANCE_PAY_ID."""
    raw = _read_app_config_value(SETTING_KEY_BINANCE_PAY_ID, db=db)
    if not raw:
        try:
            cfg = config_manager.load_config() or {}
            tg_shop = cfg.get("tg_shop") if isinstance(cfg.get("tg_shop"), dict) else {}
            cand = tg_shop.get("binance_pay_id") or cfg.get("binance_pay_id")
            if cand:
                raw = str(cand).strip()
        except Exception:
            raw = ""
    if not raw:
        raw = str(os.environ.get("BINANCE_PAY_ID") or "").strip()
    return raw


def set_binance_pay_id(pay_id: str, db=None) -> str:
    cleaned = str(pay_id or "").strip()[:120]
    _write_app_config_value(SETTING_KEY_BINANCE_PAY_ID, cleaned, db=db)
    try:
        cfg = config_manager.load_config() or {}
        if isinstance(cfg, dict):
            cfg.setdefault("tg_shop", {})["binance_pay_id"] = cleaned
            cfg["binance_pay_id"] = cleaned
            config_manager.save_config(cfg)
    except Exception:
        pass
    return cleaned


def get_referral_percent(db=None) -> float:
    """Resolve referral commission percentage: AppConfig -> config_manager -> env -> 5.0%."""
    raw = _read_app_config_value(SETTING_KEY_REFERRAL_PERCENT, db=db)
    if not raw:
        try:
            cfg = config_manager.load_config() or {}
            tg_shop = cfg.get("tg_shop") if isinstance(cfg.get("tg_shop"), dict) else {}
            cand = tg_shop.get("referral_percent")
            if cand is None:
                cand = cfg.get("referral_percent")
            if cand is not None and str(cand).strip() != "":
                raw = str(cand).strip()
        except Exception:
            raw = ""
    if not raw:
        raw = str(os.environ.get("REFERRAL_PERCENT") or "").strip()
    try:
        val = float(raw)
        if 0.0 <= val <= 50.0:
            return val
    except (TypeError, ValueError):
        pass
    return float(DEFAULT_REFERRAL_PERCENT)


# ==============================================================================
# 2. WALLET USER, LANGUAGE, REFERRAL & API KEY MANAGEMENT
# ==============================================================================


def get_or_create_wallet_user(
    chat_id: str | int,
    username: str = "",
    full_name: str = "",
    zalo_phone: str = "",
    lang: str | None = None,
    db=None,
) -> tuple[models.TelegramWalletUser, bool]:
    """Get or create `TelegramWalletUser` safely (concurrency-proof via nested savepoint)."""
    cid = str(chat_id or "").strip()[:64]
    if not cid:
        raise ValueError("chat_id is required")

    own_db = db is None
    sess = _new_session() if own_db else db
    try:
        user = sess.query(models.TelegramWalletUser).filter(models.TelegramWalletUser.chat_id == cid).first()
        if user is not None:
            changed = False
            u_clean = str(username or "").strip().lstrip("@")[:128]
            f_clean = str(full_name or "").strip()[:255]
            z_clean = str(zalo_phone or "").strip()[:32]
            if u_clean and user.username != u_clean:
                user.username = u_clean
                changed = True
            if f_clean and user.full_name != f_clean:
                user.full_name = f_clean
                changed = True
            if z_clean and user.zalo_phone != z_clean:
                user.zalo_phone = z_clean
                changed = True
            if lang is not None:
                norm_l = normalize_lang(lang)
                if user.lang != norm_l:
                    user.lang = norm_l
                    changed = True
            if changed:
                user.updated_at = now_gmt7()
                if own_db:
                    sess.commit()
                else:
                    sess.flush()
            return user, False

        now_dt = now_gmt7()
        user = models.TelegramWalletUser(
            chat_id=cid,
            username=str(username or "").strip().lstrip("@")[:128],
            full_name=str(full_name or "").strip()[:255],
            zalo_phone=str(zalo_phone or "").strip()[:32],
            lang=normalize_lang(lang or "vi"),
            balance_vnd=0,
            total_deposited_vnd=0,
            referral_earned_vnd=0,
            is_partner=False,
            partner_discount_pct=0.0,
            is_banned=False,
            created_at=now_dt,
            updated_at=now_dt,
        )
        try:
            with sess.begin_nested():
                sess.add(user)
                sess.flush()
            if own_db:
                sess.commit()
            return user, True
        except IntegrityError:
            if own_db:
                sess.rollback()
            existing = sess.query(models.TelegramWalletUser).filter(models.TelegramWalletUser.chat_id == cid).first()
            if existing is not None:
                return existing, False
            raise
    except Exception:
        if own_db:
            try:
                sess.rollback()
            except Exception:
                pass
        raise
    finally:
        if own_db:
            sess.close()


def set_user_lang(chat_id: str | int, lang: str, db=None) -> str:
    norm = normalize_lang(lang)
    own_db = db is None
    sess = _new_session() if own_db else db
    try:
        user, _ = get_or_create_wallet_user(chat_id, db=sess)
        user.lang = norm
        user.updated_at = now_gmt7()
        if own_db:
            sess.commit()
        else:
            sess.flush()
        return norm
    except Exception:
        if own_db:
            sess.rollback()
        raise
    finally:
        if own_db:
            sess.close()


def bind_user_referrer(chat_id: str | int, referrer_chat_id: str | int, db=None) -> tuple[bool, str]:
    """
    Bind `referrer_chat_id` for a user once.
    Strictly rejects self-referral (`ref == chat_id`), empty values, or overwriting existing referrer.
    """
    cid = str(chat_id or "").strip()[:64]
    ref = str(referrer_chat_id or "").strip()[:64]
    if not cid or not ref:
        return False, "invalid_ref"
    if cid == ref:
        return False, "self_referral"
    if not re.fullmatch(r"-?[A-Za-z0-9_]{1,64}", ref):
        return False, "invalid_ref"

    own_db = db is None
    sess = _new_session() if own_db else db
    try:
        user, _ = get_or_create_wallet_user(cid, db=sess)
        if str(user.referrer_chat_id or "").strip():
            return False, "already_bound"
        ok = user.bind_referrer(ref)
        if not ok:
            return False, "self_referral"
        user.updated_at = now_gmt7()
        if own_db:
            sess.commit()
        else:
            sess.flush()
        return True, "bound"
    except Exception as exc:
        if own_db:
            sess.rollback()
        logger.warning("[bind_user_referrer error] chat=%s ref=%s: %s", cid, ref, exc)
        return False, "error"
    finally:
        if own_db:
            sess.close()


def count_referred_users(chat_id: str | int, db=None) -> int:
    cid = str(chat_id or "").strip()[:64]
    if not cid:
        return 0
    own_db = db is None
    sess = _new_session() if own_db else db
    try:
        return (
            sess.query(models.TelegramWalletUser)
            .filter(models.TelegramWalletUser.referrer_chat_id == cid)
            .count()
        )
    except Exception:
        try:
            sess.rollback()
        except Exception:
            pass
        return 0
    finally:
        if own_db:
            sess.close()


def generate_partner_api_key(chat_id: str | int, db=None) -> tuple[str, str]:
    """
    Generate/rotate a Partner API key for `chat_id`.
    Stores ONLY the SHA-256 hash (`api_key_hash`) and short prefix (`api_key_prefix`).
    Returns `(plaintext_key_shown_once, api_key_prefix)`.
    """
    own_db = db is None
    sess = _new_session() if own_db else db
    try:
        user, _ = get_or_create_wallet_user(chat_id, db=sess)
        raw_key = f"dth_{secrets.token_urlsafe(32)}"
        user.set_api_key(raw_key)
        user.updated_at = now_gmt7()
        if own_db:
            sess.commit()
        else:
            sess.flush()
        return raw_key, str(user.api_key_prefix or raw_key[:12])
    except Exception:
        if own_db:
            sess.rollback()
        raise
    finally:
        if own_db:
            sess.close()


def authenticate_partner_api_key(raw_key: str, db=None) -> tuple[models.TelegramWalletUser | None, str]:
    """Authenticate an `X-API-Key` header via SHA-256 lookup + constant-time verification."""
    cleaned = str(raw_key or "").strip()
    if not cleaned or len(cleaned) < 12:
        return None, "missing_or_invalid"
    digest = models.hash_tg_wallet_api_key(cleaned)
    if not digest:
        return None, "missing_or_invalid"

    own_db = db is None
    sess = _new_session() if own_db else db
    try:
        user = (
            sess.query(models.TelegramWalletUser)
            .filter(models.TelegramWalletUser.api_key_hash == digest)
            .first()
        )
        if user is None or not user.verify_api_key(cleaned):
            return None, "invalid_api_key"
        if bool(user.is_banned):
            return user, "banned"
        return user, "ok"
    except Exception:
        try:
            sess.rollback()
        except Exception:
            pass
        return None, "error"
    finally:
        if own_db:
            sess.close()


# ==============================================================================
# 3. ATOMIC WALLET DEBIT / CREDIT LEDGER OPERATIONS
# ==============================================================================


def atomic_debit_wallet(
    db,
    chat_id: str | int,
    amount_vnd: int,
    tx_type: str,
    tx_code: str,
    note: str = "",
    amount_usdt: float = 0.0,
    auto_commit: bool = False,
) -> tuple[bool, int, str]:
    """
    Atomically debit `amount_vnd` from `TelegramWalletUser` using conditional SQL:
      UPDATE telegram_wallet_users SET balance_vnd = balance_vnd - :amt
      WHERE chat_id = :cid AND is_banned = FALSE AND balance_vnd >= :amt
    Returns `(ok, balance_after_vnd, reason)`.
    """
    cid = str(chat_id or "").strip()[:64]
    amt = max(0, int(amount_vnd or 0))
    now_dt = now_gmt7()

    user = db.query(models.TelegramWalletUser).filter(models.TelegramWalletUser.chat_id == cid).first()
    if user is None:
        return False, 0, "user_not_found"
    if bool(user.is_banned):
        return False, int(user.balance_vnd or 0), "banned"

    if amt > 0:
        updated = (
            db.query(models.TelegramWalletUser)
            .filter(
                models.TelegramWalletUser.chat_id == cid,
                models.TelegramWalletUser.is_banned == False,  # noqa: E712
                models.TelegramWalletUser.balance_vnd >= amt,
            )
            .update(
                {
                    "balance_vnd": models.TelegramWalletUser.balance_vnd - amt,
                    "updated_at": now_dt,
                },
                synchronize_session=False,
            )
        )
        if int(updated or 0) != 1:
            db.expire(user)
            cur_bal = int(
                (
                    db.query(models.TelegramWalletUser.balance_vnd)
                    .filter(models.TelegramWalletUser.chat_id == cid)
                    .scalar()
                )
                or 0
            )
            return False, cur_bal, "insufficient_balance"

    bal_after = int(
        (
            db.query(models.TelegramWalletUser.balance_vnd)
            .filter(models.TelegramWalletUser.chat_id == cid)
            .scalar()
        )
        or 0
    )
    tx = models.TelegramWalletTx(
        tx_code=str(tx_code).strip()[:64],
        chat_id=cid,
        tx_type=str(tx_type).strip()[:32],
        amount_vnd=-amt,
        amount_usdt=float(amount_usdt or 0.0),
        balance_after_vnd=bal_after,
        gateway_tx_id=None,
        status="completed",
        note=str(note or "")[:500],
        created_at=now_dt,
    )
    db.add(tx)
    if auto_commit:
        db.commit()
    else:
        db.flush()
    return True, bal_after, "ok"


def atomic_credit_wallet(
    db,
    chat_id: str | int,
    amount_vnd: int,
    tx_type: str,
    tx_code: str,
    note: str = "",
    gateway_tx_id: str | None = None,
    amount_usdt: float = 0.0,
    count_as_deposit: bool = False,
    count_as_referral: bool = False,
    auto_commit: bool = False,
) -> tuple[bool, int, str]:
    """
    Atomically credit `amount_vnd` (> 0) to `TelegramWalletUser` with optional
    `gateway_tx_id` idempotency lock.
    """
    cid = str(chat_id or "").strip()[:64]
    amt = int(amount_vnd or 0)
    if amt <= 0:
        return False, 0, "invalid_amount"
    gw_clean = str(gateway_tx_id).strip()[:128] if gateway_tx_id else None
    if gw_clean == "":
        gw_clean = None

    user, _ = get_or_create_wallet_user(cid, db=db)

    if gw_clean:
        dup = (
            db.query(models.TelegramWalletTx.id)
            .filter(models.TelegramWalletTx.gateway_tx_id == gw_clean)
            .first()
        )
        if dup is not None:
            return False, int(user.balance_vnd or 0), "duplicate_gateway_tx"

    now_dt = now_gmt7()
    upd_vals: dict[str, Any] = {
        "balance_vnd": models.TelegramWalletUser.balance_vnd + amt,
        "updated_at": now_dt,
    }
    if count_as_deposit:
        upd_vals["total_deposited_vnd"] = models.TelegramWalletUser.total_deposited_vnd + amt
    if count_as_referral:
        upd_vals["referral_earned_vnd"] = models.TelegramWalletUser.referral_earned_vnd + amt

    try:
        with db.begin_nested():
            db.query(models.TelegramWalletUser).filter(
                models.TelegramWalletUser.chat_id == cid
            ).update(upd_vals, synchronize_session=False)

            bal_after = int(
                (
                    db.query(models.TelegramWalletUser.balance_vnd)
                    .filter(models.TelegramWalletUser.chat_id == cid)
                    .scalar()
                )
                or 0
            )
            tx = models.TelegramWalletTx(
                tx_code=str(tx_code).strip()[:64],
                chat_id=cid,
                tx_type=str(tx_type).strip()[:32],
                amount_vnd=amt,
                amount_usdt=float(amount_usdt or 0.0),
                balance_after_vnd=bal_after,
                gateway_tx_id=gw_clean,
                status="completed",
                note=str(note or "")[:500],
                created_at=now_dt,
            )
            db.add(tx)
            db.flush()
        if auto_commit:
            db.commit()
        return True, bal_after, "ok"
    except IntegrityError:
        if auto_commit:
            db.rollback()
        cur_bal = int(
            (
                db.query(models.TelegramWalletUser.balance_vnd)
                .filter(models.TelegramWalletUser.chat_id == cid)
                .scalar()
            )
            or 0
        )
        return False, cur_bal, "duplicate_tx"


def award_tg_referral_bonus(
    db,
    buyer_chat_id: str | int,
    purchase_amount_vnd: int,
    order_code: str,
) -> dict[str, Any]:
    """
    Award configurable `%` (`referral_percent`) bonus to `buyer.referrer_chat_id`
    inside the active transaction (flush only; caller commits).
    Deterministic `REF...` tx_code guarantees a given order can NEVER award twice.
    """
    cid = str(buyer_chat_id or "").strip()[:64]
    amt = max(0, int(purchase_amount_vnd or 0))
    oc = str(order_code or "").strip().upper()
    if not cid or amt <= 0 or not oc:
        return {"awarded": False}

    buyer = db.query(models.TelegramWalletUser).filter(models.TelegramWalletUser.chat_id == cid).first()
    if buyer is None:
        return {"awarded": False}
    ref_cid = str(buyer.referrer_chat_id or "").strip()
    if not ref_cid or ref_cid == cid:
        return {"awarded": False}

    ref_pct = get_referral_percent(db=db)
    if ref_pct <= 0:
        return {"awarded": False}
    bonus_vnd = int(round(amt * ref_pct / 100.0))
    if bonus_vnd <= 0:
        return {"awarded": False}

    tx_hash = hashlib.sha256(f"{oc}:{ref_cid}".encode("utf-8")).hexdigest()[:10].upper()
    tx_code = f"REF{tx_hash}"
    ok, bal_after, reason = atomic_credit_wallet(
        db=db,
        chat_id=ref_cid,
        amount_vnd=bonus_vnd,
        tx_type="referral_bonus",
        tx_code=tx_code,
        note=f"Hoa hồng {ref_pct:g}% từ đơn {oc} của user {cid}",
        count_as_referral=True,
        auto_commit=False,
    )
    if not ok:
        return {"awarded": False, "reason": reason}

    ref_user = db.query(models.TelegramWalletUser).filter(models.TelegramWalletUser.chat_id == ref_cid).first()
    return {
        "awarded": True,
        "referrer_chat_id": ref_cid,
        "referrer_lang": str(getattr(ref_user, "lang", "vi") or "vi"),
        "bonus_vnd": bonus_vnd,
        "ref_pct": ref_pct,
        "order_code": oc,
        "tx_code": tx_code,
        "balance_after_vnd": bal_after,
    }


def notify_referral_bonus_safe(bonus_info: dict[str, Any] | None) -> None:
    """Best-effort Telegram push to referrer after transaction commits."""
    if not isinstance(bonus_info, dict) or not bonus_info.get("awarded"):
        return
    try:
        from services.telegram_customer_service import send_customer_message

        lang = normalize_lang(bonus_info.get("referrer_lang") or "vi")
        msg = t(
            "referral_bonus_received",
            lang,
            bonus_vnd=fmt_vnd(bonus_info["bonus_vnd"]),
            ref_pct=f"{float(bonus_info.get('ref_pct') or 5.0):g}",
            order_code=html.escape(str(bonus_info.get("order_code") or "")),
            balance_after_vnd=fmt_vnd(bonus_info["balance_after_vnd"]),
        )
        send_customer_message(str(bonus_info["referrer_chat_id"]), msg, timeout=4.0)
    except Exception as exc:
        logger.debug("[notify_referral_bonus_safe warning] %s", exc)


# ==============================================================================
# 4. VIETQR DEPOSIT & AUTO-RECONCILIATION (`NAP...`)
# ==============================================================================


def _build_vietqr_details(amount_vnd: int, tx_code: str) -> dict[str, str]:
    cfg = config_manager.load_config() or {}
    pay_cfg = cfg.get("payment") if isinstance(cfg.get("payment"), dict) else {}
    bank_id = str(pay_cfg.get("bank_id") or "").strip() or "970454"
    bank_name = str(pay_cfg.get("bank_name") or "").strip() or "BVBank - ZaloPay (970454)"
    acc_no = str(pay_cfg.get("account_number") or "").strip() or payment_default("account_number")
    acc_name = str(pay_cfg.get("account_name") or "").strip() or payment_default("account_name")

    details = None
    try:
        import services.bank as bank_mod

        details = bank_mod.create_zalopay_qr(int(amount_vnd), tx_code)
    except Exception as exc:
        logger.warning("[tg_shop VietQR fallback] %s: %s", tx_code, exc)

    if not isinstance(details, dict):
        details = {}

    resolved_bank = str(details.get("bank_name") or "").strip() or bank_name
    resolved_no = str(details.get("bank_number") or details.get("account_number") or "").strip() or acc_no
    resolved_holder = str(details.get("bank_holder_name") or details.get("account_name") or "").strip() or acc_name
    qr_url = str(details.get("qr_url") or "").strip()
    if not qr_url:
        params = urllib.parse.urlencode(
            {"amount": int(amount_vnd), "addInfo": tx_code, "accountName": resolved_holder}
        )
        qr_url = f"https://img.vietqr.io/image/{bank_id}-{resolved_no}-compact2.png?{params}"

    return {
        "qr_url": qr_url,
        "bank_name": resolved_bank,
        "account_number": resolved_no,
        "account_name": resolved_holder,
    }


def create_vietqr_deposit_request(chat_id: str | int, amount_vnd: int, db=None) -> dict[str, Any]:
    """Create a pending `NAP<short_id>` VietQR wallet deposit request and return QR info."""
    amt = int(amount_vnd or 0)
    if amt < MIN_VIETQR_DEPOSIT_VND:
        return {"ok": False, "error": f"Minimum deposit is {MIN_VIETQR_DEPOSIT_VND} VND."}

    cid = str(chat_id or "").strip()[:64]
    own_db = db is None
    sess = _new_session() if own_db else db
    try:
        user, _ = get_or_create_wallet_user(cid, db=sess)
        rate = get_exchange_rate_usdt(db=sess)
        tx_code = f"NAP{secrets.token_hex(4).upper()}"
        amt_usdt = round(amt / rate, 4) if rate > 0 else 0.0

        tx = models.TelegramWalletTx(
            tx_code=tx_code,
            chat_id=cid,
            tx_type="deposit_vietqr",
            amount_vnd=amt,
            amount_usdt=amt_usdt,
            balance_after_vnd=int(user.balance_vnd or 0),
            gateway_tx_id=None,
            status="pending",
            note="VietQR BVBank wallet top-up",
            created_at=now_gmt7(),
        )
        with sess.begin_nested():
            sess.add(tx)
            sess.flush()
        if own_db:
            sess.commit()
        else:
            sess.flush()

        qr_info = _build_vietqr_details(amt, tx_code)
        return {
            "ok": True,
            "tx_code": tx_code,
            "amount_vnd": amt,
            "amount_usdt": amt_usdt,
            "exchange_rate_usdt": rate,
            **qr_info,
        }
    except Exception as exc:
        if own_db:
            sess.rollback()
        logger.error("[create_vietqr_deposit_request error] chat=%s: %s", cid, exc)
        return {"ok": False, "error": str(exc)}
    finally:
        if own_db:
            sess.close()


def extract_nap_codes(raw_desc: str, clean_desc: str = "") -> list[str]:
    """Extract candidate `NAP...` deposit codes from a bank transfer description (tolerates spaces/hyphens/case)."""
    found: list[str] = []
    for src, pat in (
        (str(raw_desc or ""), _NAP_CODE_RE),
        (str(raw_desc or ""), _NAP_LOOSE_RE),
        (str(clean_desc or ""), _NAP_LOOSE_RE),
    ):
        for m in pat.finditer(src):
            code = f"{m.group(1)}{re.sub(r'[^A-Z0-9]', '', m.group(2).upper())}".upper()
            if code not in found:
                found.append(code)
    return found


def reconcile_vietqr_wallet_deposit(
    db,
    raw_desc: str,
    amount_vnd: int,
    gateway_tx_id: str,
    clean_desc: str = "",
) -> dict[str, Any]:
    """
    Match & atomically credit a `NAP...` VietQR deposit from bank sync (`services/bank.py`).
    DOUBLE-LOCKED IDEMPOTENCY:
      1. Rejects if `TelegramWalletTx.gateway_tx_id == gateway_tx_id` already exists.
      2. Atomically inserts `ProcessedTransaction(transaction_id=gateway_tx_id)` BEFORE crediting.
      3. Atomically updates `TelegramWalletUser.balance_vnd` + `TelegramWalletTx`.
    """
    amt = int(amount_vnd or 0)
    gw_id = str(gateway_tx_id or "").strip()[:128]
    if amt <= 0 or not gw_id:
        return {"matched": False}

    # Fast check: already recorded in wallet ledger by gateway_tx_id?
    existing_gw = (
        db.query(models.TelegramWalletTx)
        .filter(models.TelegramWalletTx.gateway_tx_id == gw_id)
        .first()
    )
    if existing_gw is not None:
        return {
            "matched": True,
            "already_processed": True,
            "tx_code": existing_gw.tx_code,
            "chat_id": existing_gw.chat_id,
        }

    candidates = extract_nap_codes(raw_desc, clean_desc)
    # Also scan pending deposit_vietqr tx_codes in case bank description stripped spaces around NAP code
    norm_clean = re.sub(r"[^A-Z0-9]", "", str(clean_desc or raw_desc or "").upper())
    if "NAP" in norm_clean:
        pending_codes = (
            db.query(models.TelegramWalletTx.tx_code)
            .filter(
                models.TelegramWalletTx.tx_type == "deposit_vietqr",
                models.TelegramWalletTx.status == "pending",
            )
            .all()
        )
        for (pcode,) in pending_codes:
            pup = str(pcode or "").strip().upper()
            if pup and pup in norm_clean and pup not in candidates:
                candidates.append(pup)

    if not candidates:
        return {"matched": False}

    matched_pending_tx = None
    matched_chat_id = ""
    matched_code = ""

    for code in candidates:
        tx_row = (
            db.query(models.TelegramWalletTx)
            .filter(
                models.TelegramWalletTx.tx_code == code,
                models.TelegramWalletTx.tx_type == "deposit_vietqr",
            )
            .with_for_update()
            .populate_existing()
            .first()
        )
        if tx_row is not None:
            matched_code = tx_row.tx_code
            matched_chat_id = str(tx_row.chat_id or "").strip()
            if str(tx_row.status or "").lower() == "pending":
                matched_pending_tx = tx_row
            break

        # Support direct `NAP<chat_id>` memo targeting an existing TelegramWalletUser
        suffix = code[3:]
        if suffix.isdigit():
            u_row = (
                db.query(models.TelegramWalletUser)
                .filter(models.TelegramWalletUser.chat_id == suffix)
                .first()
            )
            if u_row is not None:
                matched_code = code
                matched_chat_id = str(u_row.chat_id)
                break

    if not matched_chat_id:
        return {"matched": False}

    # Check underpayment against pending VietQR deposit request BEFORE crediting wallet
    expected_nap_vnd = int(getattr(matched_pending_tx, "amount_vnd", 0) or 0) if matched_pending_tx is not None else 0
    if matched_pending_tx is not None and expected_nap_vnd > 0 and amt < expected_nap_vnd:
        claimed_under = bool(
            models.record_processed_transaction(
                trans_id=gw_id,
                amount=amt,
                description=(raw_desc or "")[:500],
                bank_name="BVBank - ZaloPay",
                matched_order_id=matched_code[:32],
                db=db,
            )
        )
        if not claimed_under:
            db.rollback()
            return {
                "matched": True,
                "already_processed": True,
                "tx_code": matched_code,
                "chat_id": matched_chat_id,
            }
        shortfall = expected_nap_vnd - amt
        mismatch_msg = (
            f"Nạp ví #{matched_code} chuyển thiếu {shortfall:,}đ "
            f"(Nhận {amt:,}đ / Yêu cầu {expected_nap_vnd:,}đ)"
        )
        try:
            from services.bank import _record_unmatched_tx_safe
            _record_unmatched_tx_safe(
                db,
                gw_id,
                amt,
                raw_desc,
                reason_code="UNDERPAID",
                mismatch_reason=mismatch_msg,
                matched_order_id=matched_code[:32],
                status="PENDING",
                notify_telegram=False,
                transaction_bound=True,
            )
            db.commit()
        except Exception:
            db.rollback()
            raise
        try:
            from services.telegram_bot import send_telegram_msg
            send_telegram_msg(
                f"⚠️ <b>[NẠP VÍ TELEGRAM THIẾU TIỀN #{html.escape(matched_code)}]</b>\n"
                f"• Chat ID: <code>{html.escape(matched_chat_id)}</code>\n"
                f"• Số tiền cần nạp: <b>{expected_nap_vnd:,}đ</b>\n"
                f"• Thực nhận: <b>{amt:,}đ</b> (Thiếu {shortfall:,}đ)\n"
                f"• Mã GD Bank: <code>{html.escape(gw_id)}</code>\n"
                f"🛑 Không tự cộng ví."
            )
        except Exception as tg_err:
            logger.warning("[nap underpaid telegram warning] %s", tg_err)
        return {
            "matched": True,
            "underpaid": True,
            "already_processed": False,
            "tx_code": None,
            "chat_id": matched_chat_id,
            "reason_code": "UNDERPAID",
        }

    # Lock 1: Atomic insert into ProcessedTransaction (unique transaction_id)
    claimed = bool(
        models.record_processed_transaction(
            trans_id=gw_id,
            amount=amt,
            description=(raw_desc or "")[:500],
            bank_name="BVBank - ZaloPay",
            matched_order_id=matched_code[:32],
            db=db,
        )
    )
    if not claimed:
        db.rollback()
        return {
            "matched": True,
            "already_processed": True,
            "tx_code": matched_code,
            "chat_id": matched_chat_id,
        }

    # The config reader may roll back its own failed lookup. Keep that
    # best-effort read outside the settlement session to preserve its claim.
    rate = get_exchange_rate_usdt()
    amt_usdt = round(amt / rate, 4) if rate > 0 else 0.0
    now_dt = now_gmt7()
    final_tx_code = matched_code

    try:
        user, _ = get_or_create_wallet_user(matched_chat_id, db=db)

        if matched_pending_tx is not None:
            # Atomic transition pending -> completed with unique gateway_tx_id
            updated_tx = (
                db.query(models.TelegramWalletTx)
                .filter(
                    models.TelegramWalletTx.id == matched_pending_tx.id,
                    models.TelegramWalletTx.status == "pending",
                )
                .update(
                    {
                        "status": "completed",
                        "amount_vnd": amt,
                        "amount_usdt": amt_usdt,
                        "gateway_tx_id": gw_id,
                        "note": f"VietQR auto-credited ({gw_id})",
                    },
                    synchronize_session=False,
                )
            )
            if int(updated_tx or 0) == 1:
                credited_rows = db.query(models.TelegramWalletUser).filter(
                    models.TelegramWalletUser.chat_id == matched_chat_id
                ).update(
                    {
                        "balance_vnd": models.TelegramWalletUser.balance_vnd + amt,
                        "total_deposited_vnd": models.TelegramWalletUser.total_deposited_vnd + amt,
                        "updated_at": now_dt,
                    },
                    synchronize_session=False,
                )
                if credited_rows != 1:
                    db.rollback()
                    return {"matched": False, "error": "wallet_user_transition_failed"}
                bal_after = int(
                    (
                        db.query(models.TelegramWalletUser.balance_vnd)
                        .filter(models.TelegramWalletUser.chat_id == matched_chat_id)
                        .scalar()
                    )
                    or 0
                )
                db.query(models.TelegramWalletTx).filter(
                    models.TelegramWalletTx.id == matched_pending_tx.id
                ).update({"balance_after_vnd": bal_after}, synchronize_session=False)
                db.commit()
            else:
                db.rollback()
                return {
                    "matched": False,
                    "error": "wallet_transition_failed",
                }
        else:
            # Reused NAP code or direct NAP<chat_id> with a brand-new gateway_tx_id
            final_tx_code = f"{matched_code[:40]}_{secrets.token_hex(2).upper()}"
            ok_c, bal_after, reason_c = atomic_credit_wallet(
                db=db,
                chat_id=matched_chat_id,
                amount_vnd=amt,
                tx_type="deposit_vietqr",
                tx_code=final_tx_code,
                note=f"VietQR auto-credited ({gw_id})",
                gateway_tx_id=gw_id,
                amount_usdt=amt_usdt,
                count_as_deposit=True,
                auto_commit=False,
            )
            if not ok_c:
                db.rollback()
                return {"matched": False, "error": reason_c}
            db.commit()
    except IntegrityError:
        db.rollback()
        return {"matched": False, "error": "wallet_integrity_error"}
    except Exception as exc:
        db.rollback()
        logger.error("[reconcile_vietqr_wallet_deposit error] tx=%s: %s", gw_id, exc)
        return {"matched": False, "error": str(exc)}

    # Push instant confirmation via Customer Bot (@huonglyai_bot)
    try:
        from services.telegram_customer_service import send_customer_message
        from services.tg_shop_keyboards import build_balance_keyboard

        user_lang = str(getattr(user, "lang", "vi") or "vi")
        msg = t(
            "deposit_vietqr_credited",
            user_lang,
            tx_code=html.escape(final_tx_code),
            amount_vnd=fmt_vnd(amt),
            balance_after_vnd=fmt_vnd(bal_after),
            balance_after_usdt=fmt_usdt(bal_after, rate),
        )
        send_customer_message(
            matched_chat_id,
            msg,
            reply_markup=build_balance_keyboard(user_lang),
            timeout=4.0,
        )
    except Exception as notify_exc:
        logger.warning("[vietqr wallet notify warning] chat=%s: %s", matched_chat_id, notify_exc)

    return {
        "matched": True,
        "already_processed": False,
        "tx_code": final_tx_code,
        "chat_id": matched_chat_id,
        "amount_vnd": amt,
        "balance_after_vnd": bal_after,
    }


# ==============================================================================
# 5. BINANCE PAY (USDT) DEPOSIT + 1-TAP ADMIN BOT APPROVAL
# ==============================================================================


def create_usdt_deposit_request(
    chat_id: str | int,
    binance_order_id: str,
    amount_usdt: float,
    db=None,
    notify_admin: bool = True,
) -> dict[str, Any]:
    """Create a pending Binance Pay USDT deposit and push 1-tap Approve/Reject card to Admin Bot."""
    cid = str(chat_id or "").strip()[:64]
    clean_oid = re.sub(r"[^A-Za-z0-9._-]", "", str(binance_order_id or "").strip())[:80]
    try:
        usdt_val = round(float(amount_usdt), 4)
    except (TypeError, ValueError):
        usdt_val = 0.0

    if len(clean_oid) < 4:
        return {"ok": False, "error": "Mã Binance Order ID không hợp lệ."}
    if not math.isfinite(usdt_val) or usdt_val <= 0 or usdt_val > 1_000_000:
        return {"ok": False, "error": "Số lượng USDT không hợp lệ."}

    gw_id = f"BINANCE:{clean_oid.upper()}"
    own_db = db is None
    sess = _new_session() if own_db else db
    try:
        user, _ = get_or_create_wallet_user(cid, db=sess)
        dup = (
            sess.query(models.TelegramWalletTx)
            .filter(models.TelegramWalletTx.gateway_tx_id == gw_id)
            .first()
        )
        if dup is not None:
            return {
                "ok": False,
                "error": f"Mã Binance Order ID {clean_oid} đã được gửi trước đó ({dup.tx_code}).",
            }

        rate = get_exchange_rate_usdt(db=sess)
        estimated_vnd = int(round(usdt_val * rate))
        tx_code = f"USDT{secrets.token_hex(4).upper()}"

        tx = models.TelegramWalletTx(
            tx_code=tx_code,
            chat_id=cid,
            tx_type="deposit_usdt",
            amount_vnd=estimated_vnd,
            amount_usdt=usdt_val,
            balance_after_vnd=int(user.balance_vnd or 0),
            gateway_tx_id=gw_id,
            status="pending",
            note=f"Binance Pay Order ID: {clean_oid}",
            created_at=now_gmt7(),
        )
        with sess.begin_nested():
            sess.add(tx)
            sess.flush()
        if own_db:
            sess.commit()
        else:
            sess.flush()

        uname = f"@{user.username}" if user.username else (user.full_name or cid)
        if notify_admin:
            try:
                from services.telegram_bot import (
                    _send_msg_with_optional_markup,
                    get_allowed_telegram_admin_ids,
                    get_telegram_config,
                    send_telegram_msg,
                )
                from services.tg_shop_keyboards import build_usdt_admin_approval_keyboard

                admin_msg = (
                    f"💛 <b>[DUYỆT NẠP BINANCE PAY USDT — {html.escape(tx_code)}]</b>\n"
                    f"━━━━━━━━━━━━━━━━━━\n"
                    f"• Khách hàng: <b>{html.escape(uname)}</b> (<code>{html.escape(cid)}</code>)\n"
                    f"• Binance Order ID: <code>{html.escape(clean_oid)}</code>\n"
                    f"• Số tiền USDT: <b>{usdt_val:g} USDT</b>\n"
                    f"• Tỷ giá hiện tại: <code>1 USDT = {html.escape(fmt_vnd(rate))}</code>\n"
                    f"• Quy đổi dự kiến: <b>{html.escape(fmt_vnd(estimated_vnd))}</b>\n"
                    f"━━━━━━━━━━━━━━━━━━\n"
                    f"Bấm 1 chạm bên dưới để duyệt cộng ví hoặc từ chối:"
                )
                kb = build_usdt_admin_approval_keyboard(tx_code)
                _, default_admin_chat = get_telegram_config()
                target_chats: list[str] = []
                if str(default_admin_chat or "").strip():
                    target_chats.append(str(default_admin_chat).strip())
                else:
                    for aid in sorted(get_allowed_telegram_admin_ids() or set()):
                        if str(aid).strip() and str(aid).strip() not in target_chats:
                            target_chats.append(str(aid).strip())
                    env_fallback = str(os.getenv("TELEGRAM_CHAT_ID") or "").strip()
                    if not target_chats and env_fallback:
                        target_chats.append(env_fallback)
                if target_chats:
                    for target_cid in target_chats:
                        _send_msg_with_optional_markup(
                            send_telegram_msg,
                            admin_msg,
                            reply_markup=kb,
                            chat_id=target_cid,
                        )
                else:
                    _send_msg_with_optional_markup(send_telegram_msg, admin_msg, reply_markup=kb)
            except Exception as adm_exc:
                logger.warning("[usdt deposit admin push warning] %s: %s", tx_code, adm_exc)

        return {
            "ok": True,
            "tx_code": tx_code,
            "binance_order_id": clean_oid,
            "amount_usdt": usdt_val,
            "estimated_vnd": estimated_vnd,
            "exchange_rate_usdt": rate,
        }
    except IntegrityError:
        if own_db:
            sess.rollback()
        return {"ok": False, "error": f"Mã Binance Order ID {clean_oid} đã tồn tại."}
    except Exception as exc:
        if own_db:
            sess.rollback()
        logger.error("[create_usdt_deposit_request error] chat=%s: %s", cid, exc)
        return {"ok": False, "error": str(exc)}
    finally:
        if own_db:
            sess.close()


def approve_usdt_deposit(tx_code: str, admin_actor: str = "admin", db=None) -> dict[str, Any]:
    """
    Atomically approve a pending Binance Pay USDT deposit:
      - Transitions `pending -> completed` (strict CAS `rowcount == 1` blocks double-approve).
      - Converts `amount_usdt * exchange_rate_usdt` to VNĐ, credits `TelegramWalletUser`.
      - Notifies customer via `@huonglyai_bot`.
    """
    code = str(tx_code or "").strip().upper()
    if not code:
        return {"ok": False, "error": "Thiếu mã phiếu nạp USDT."}

    own_db = db is None
    sess = _new_session() if own_db else db
    try:
        tx = (
            sess.query(models.TelegramWalletTx)
            .filter(
                models.TelegramWalletTx.tx_code == code,
                models.TelegramWalletTx.tx_type == "deposit_usdt",
            )
            .first()
        )
        if tx is None:
            return {"ok": False, "error": f"Không tìm thấy phiếu nạp USDT {code}."}
        if str(tx.status or "").lower() != "pending":
            return {
                "ok": False,
                "already_processed": True,
                "status": tx.status,
                "error": f"Phiếu {code} đã ở trạng thái '{tx.status}'.",
            }

        rate = get_exchange_rate_usdt(db=sess)
        usdt_val = float(tx.amount_usdt or 0.0)
        credited_vnd = int(round(usdt_val * rate))
        if credited_vnd <= 0:
            return {"ok": False, "error": "Giá trị quy đổi VNĐ không hợp lệ."}

        cid = str(tx.chat_id)
        now_dt = now_gmt7()

        # Atomic CAS: only 1 caller can win pending -> completed
        updated = (
            sess.query(models.TelegramWalletTx)
            .filter(
                models.TelegramWalletTx.id == tx.id,
                models.TelegramWalletTx.status == "pending",
            )
            .update(
                {
                    "status": "completed",
                    "amount_vnd": credited_vnd,
                    "note": f"{tx.note or ''} | Approved by {admin_actor} @ rate {int(round(rate))}".strip(" |"),
                },
                synchronize_session=False,
            )
        )
        if int(updated or 0) != 1:
            if own_db:
                sess.rollback()
            return {"ok": False, "already_processed": True, "error": f"Phiếu {code} đã được xử lý."}

        user, _ = get_or_create_wallet_user(cid, db=sess)
        sess.query(models.TelegramWalletUser).filter(
            models.TelegramWalletUser.chat_id == cid
        ).update(
            {
                "balance_vnd": models.TelegramWalletUser.balance_vnd + credited_vnd,
                "total_deposited_vnd": models.TelegramWalletUser.total_deposited_vnd + credited_vnd,
                "updated_at": now_dt,
            },
            synchronize_session=False,
        )
        bal_after = int(
            (
                sess.query(models.TelegramWalletUser.balance_vnd)
                .filter(models.TelegramWalletUser.chat_id == cid)
                .scalar()
            )
            or 0
        )
        sess.query(models.TelegramWalletTx).filter(models.TelegramWalletTx.id == tx.id).update(
            {"balance_after_vnd": bal_after}, synchronize_session=False
        )
        if own_db:
            sess.commit()
        else:
            sess.flush()

        user_lang = str(getattr(user, "lang", "vi") or "vi")
        try:
            from services.telegram_customer_service import send_customer_message
            from services.tg_shop_keyboards import build_balance_keyboard

            msg = t(
                "deposit_usdt_approved",
                user_lang,
                tx_code=html.escape(code),
                amount_usdt=f"{usdt_val:g}",
                amount_vnd=fmt_vnd(credited_vnd),
                balance_after_vnd=fmt_vnd(bal_after),
            )
            send_customer_message(cid, msg, reply_markup=build_balance_keyboard(user_lang), timeout=4.0)
        except Exception as notify_exc:
            logger.warning("[approve_usdt_deposit notify warning] %s: %s", code, notify_exc)

        return {
            "ok": True,
            "tx_code": code,
            "chat_id": cid,
            "amount_usdt": usdt_val,
            "exchange_rate_usdt": rate,
            "credited_vnd": credited_vnd,
            "balance_after_vnd": bal_after,
        }
    except Exception as exc:
        if own_db:
            sess.rollback()
        logger.error("[approve_usdt_deposit error] %s: %s", code, exc)
        return {"ok": False, "error": str(exc)}
    finally:
        if own_db:
            sess.close()


def reject_usdt_deposit(
    tx_code: str,
    reason: str = "Chưa nhận được USDT hoặc sai Order ID",
    admin_actor: str = "admin",
    db=None,
) -> dict[str, Any]:
    """Atomically reject a pending Binance Pay USDT deposit (never credits wallet)."""
    code = str(tx_code or "").strip().upper()
    if not code:
        return {"ok": False, "error": "Thiếu mã phiếu nạp USDT."}

    own_db = db is None
    sess = _new_session() if own_db else db
    try:
        tx = (
            sess.query(models.TelegramWalletTx)
            .filter(
                models.TelegramWalletTx.tx_code == code,
                models.TelegramWalletTx.tx_type == "deposit_usdt",
            )
            .first()
        )
        if tx is None:
            return {"ok": False, "error": f"Không tìm thấy phiếu nạp USDT {code}."}
        if str(tx.status or "").lower() != "pending":
            return {
                "ok": False,
                "already_processed": True,
                "status": tx.status,
                "error": f"Phiếu {code} đã ở trạng thái '{tx.status}'.",
            }

        clean_reason = str(reason or "Từ chối bởi Admin").strip()[:240]
        updated = (
            sess.query(models.TelegramWalletTx)
            .filter(
                models.TelegramWalletTx.id == tx.id,
                models.TelegramWalletTx.status == "pending",
            )
            .update(
                {
                    "status": "rejected",
                    "note": f"{tx.note or ''} | Rejected by {admin_actor}: {clean_reason}".strip(" |"),
                },
                synchronize_session=False,
            )
        )
        if int(updated or 0) != 1:
            if own_db:
                sess.rollback()
            return {"ok": False, "already_processed": True, "error": f"Phiếu {code} đã được xử lý."}

        if own_db:
            sess.commit()
        else:
            sess.flush()

        cid = str(tx.chat_id)
        user = sess.query(models.TelegramWalletUser).filter(models.TelegramWalletUser.chat_id == cid).first()
        user_lang = str(getattr(user, "lang", "vi") or "vi")
        try:
            from services.telegram_customer_service import send_customer_message
            from services.tg_shop_i18n import SUPPORT_TELEGRAM, SUPPORT_ZALO
            from services.tg_shop_keyboards import build_back_home_keyboard

            msg = t(
                "deposit_usdt_rejected",
                user_lang,
                tx_code=html.escape(code),
                reason=html.escape(clean_reason),
                support_tg=SUPPORT_TELEGRAM,
                support_zalo=SUPPORT_ZALO,
            )
            send_customer_message(cid, msg, reply_markup=build_back_home_keyboard(user_lang), timeout=4.0)
        except Exception as notify_exc:
            logger.warning("[reject_usdt_deposit notify warning] %s: %s", code, notify_exc)

        return {"ok": True, "tx_code": code, "chat_id": cid, "status": "rejected"}
    except Exception as exc:
        if own_db:
            sess.rollback()
        logger.error("[reject_usdt_deposit error] %s: %s", code, exc)
        return {"ok": False, "error": str(exc)}
    finally:
        if own_db:
            sess.close()


# ==============================================================================
# 6. ADMIN WALLET ADJUSTMENT & TRANSACTION HISTORY
# ==============================================================================


def admin_adjust_wallet(
    chat_id: str | int,
    delta_vnd: int,
    reason: str = "Admin adjustment",
    db=None,
) -> dict[str, Any]:
    """Credit (+) or debit (-) a user's wallet with full ledger audit trail (never negative)."""
    cid = str(chat_id or "").strip()[:64]
    delta = int(delta_vnd or 0)
    if not cid or delta == 0:
        return {"ok": False, "error": "Thiếu chat_id hoặc số tiền điều chỉnh bằng 0."}

    own_db = db is None
    sess = _new_session() if own_db else db
    try:
        user, _ = get_or_create_wallet_user(cid, db=sess)
        tx_code = f"ADJ{secrets.token_hex(4).upper()}"
        clean_reason = str(reason or "Admin điều chỉnh số dư").strip()[:300]

        if delta > 0:
            ok, bal_after, err = atomic_credit_wallet(
                db=sess,
                chat_id=cid,
                amount_vnd=delta,
                tx_type="admin_adjust",
                tx_code=tx_code,
                note=clean_reason,
                auto_commit=own_db,
            )
        else:
            ok, bal_after, err = atomic_debit_wallet(
                db=sess,
                chat_id=cid,
                amount_vnd=abs(delta),
                tx_type="admin_adjust",
                tx_code=tx_code,
                note=clean_reason,
                auto_commit=own_db,
            )

        if not ok:
            if own_db:
                sess.rollback()
            return {"ok": False, "error": f"Không thể điều chỉnh ví ({err}). Số dư hiện tại: {fmt_vnd(bal_after)}."}

        return {
            "ok": True,
            "chat_id": cid,
            "tx_code": tx_code,
            "delta_vnd": delta,
            "balance_after_vnd": bal_after,
            "reason": clean_reason,
        }
    except Exception as exc:
        if own_db:
            sess.rollback()
        return {"ok": False, "error": str(exc)}
    finally:
        if own_db:
            sess.close()


def list_wallet_transactions(
    chat_id: str | int,
    page: int = 1,
    per_page: int = 8,
    db=None,
) -> dict[str, Any]:
    cid = str(chat_id or "").strip()[:64]
    own_db = db is None
    sess = _new_session() if own_db else db
    try:
        q = sess.query(models.TelegramWalletTx).filter(models.TelegramWalletTx.chat_id == cid)
        total = q.count()
        total_pages = max(1, (total + per_page - 1) // per_page)
        cur_page = max(1, min(int(page or 1), total_pages))
        rows = (
            q.order_by(models.TelegramWalletTx.created_at.desc(), models.TelegramWalletTx.id.desc())
            .offset((cur_page - 1) * per_page)
            .limit(per_page)
            .all()
        )
        return {
            "items": [r.to_dict() for r in rows],
            "total": total,
            "page": cur_page,
            "total_pages": total_pages,
        }
    except Exception:
        try:
            sess.rollback()
        except Exception:
            pass
        return {"items": [], "total": 0, "page": 1, "total_pages": 1}
    finally:
        if own_db:
            sess.close()
