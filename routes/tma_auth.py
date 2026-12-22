"""Telegram Mini App authentication route sharing Item C's single session layer (Item F)."""

from __future__ import annotations

import logging
import os
import secrets
import threading
import time
from datetime import datetime, timedelta, timezone

from flask import Blueprint, jsonify, request
from sqlalchemy.exc import IntegrityError

import models
from services.auth_session import issue_session, upsert_auth_user
from services.telegram_auth import TELEGRAM_MAX_AGE_SECONDS, TelegramAuthError, verify_telegram_init_data
from validation import safe_json_dict

tma_auth_bp = Blueprint("tma_auth_bp", __name__)
logger = logging.getLogger("dth.auth.tma")

UNIFIED_TMA_ERROR = "Xác thực Telegram Mini App không hợp lệ hoặc đã hết hạn."

_RL_LOCK = threading.Lock()
_RL_BUCKETS: dict[str, list[float]] = {}


def reset_tma_rate_limits() -> None:
    with _RL_LOCK:
        _RL_BUCKETS.clear()


def _check_rate_limit(limit: int = 20, window_sec: float = 60.0) -> bool:
    ip = (request.headers.get("X-Forwarded-For") or request.remote_addr or "127.0.0.1").split(",")[0].strip()
    now = time.monotonic()
    cutoff = now - window_sec
    with _RL_LOCK:
        if len(_RL_BUCKETS) > 2048:
            for k in [bk for bk, ts in _RL_BUCKETS.items() if not ts or ts[-1] <= cutoff]:
                _RL_BUCKETS.pop(k, None)
        hist = [t for t in _RL_BUCKETS.get(ip, []) if t > cutoff]
        if len(hist) >= limit:
            _RL_BUCKETS[ip] = hist
            return False
        hist.append(now)
        _RL_BUCKETS[ip] = hist
        return True


@tma_auth_bp.route("/api/auth/telegram", methods=["POST"])
def api_auth_telegram():
    """F3 + F4: Verify Telegram initData HMAC-SHA256 + 24h anti-replay, then issue shared Item C session."""
    req_id = secrets.token_hex(6)
    if not _check_rate_limit(20):
        return jsonify({"ok": False, "error": "Bạn thao tác quá nhanh, vui lòng thử lại sau."}), 429

    data = safe_json_dict(request)
    # Strictly ignore any client-supplied user_id or initDataUnsafe
    init_data = str(data.get("initData") or data.get("init_data") or "").strip()
    bot_token = str(os.environ.get("TELEGRAM_BOT_TOKEN") or "").strip()

    try:
        identity, verified_hash = verify_telegram_init_data(init_data=init_data, bot_token=bot_token)
    except TelegramAuthError as exc:
        logger.warning("tma_auth_failed req_id=%s code=%s", req_id, exc.code)
        resp = jsonify({"ok": False, "error": UNIFIED_TMA_ERROR})
        resp.headers["Cache-Control"] = "no-store"
        return resp, exc.status_code

    db = models.SessionLocal()
    try:
        now = datetime.now(timezone.utc)
        # Anti-replay: persist verified hash for 24h; reject any duplicate submission with 401
        db.add(
            models.AuthTelegramReplay(
                init_hash=verified_hash,
                telegram_id=identity.external_id,
                used_at=now,
                expires_at=now + timedelta(seconds=TELEGRAM_MAX_AGE_SECONDS),
            )
        )
        try:
            db.flush()
        except IntegrityError:
            db.rollback()
            logger.warning("tma_auth_replay req_id=%s", req_id)
            resp = jsonify({"ok": False, "error": UNIFIED_TMA_ERROR})
            resp.headers["Cache-Control"] = "no-store"
            return resp, 401

        user = upsert_auth_user(db, identity)
        resp = jsonify({"ok": True, "user": user.to_public_dict()})
        # F4: Reuse exact same shared session cookie & auth_sessions table as Zalo Login (Item C)
        issue_session(db, resp, user, provider="telegram", req=request)
        db.commit()
        resp.headers["Cache-Control"] = "private, no-store, max-age=0"
        return resp, 200
    except Exception:
        db.rollback()
        logger.warning("tma_auth_internal_error req_id=%s", req_id)
        resp = jsonify({"ok": False, "error": UNIFIED_TMA_ERROR})
        resp.headers["Cache-Control"] = "no-store"
        return resp, 503
    finally:
        db.close()
