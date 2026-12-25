"""Who is calling the Mini App. Every data and action route goes through ``require_owner``.

The only proof of identity is the raw ``initData`` string that Telegram signed with the customer bot token.
It travels in ``Authorization: tma <initData>``: not in the URL, not in a cookie, never stored and never
logged. The link to a DTHub account, its lock and the pilot list are read again on every request, so taking a
right away works at once, also for a Mini App that is already open.

https://core.telegram.org/bots/webapps#validating-data-received-via-the-mini-app
"""
from __future__ import annotations

from dataclasses import dataclass
from functools import wraps
from urllib.parse import parse_qsl

from flask import g, jsonify, request

import models
from services.lumi import clock, settings as lumi_settings
from services.telegram_auth import TelegramAuthError, verify_telegram_init_data

SESSION_SECONDS = 12 * 3600

MESSAGES = {
    "session_missing": "Hãy mở LUMI từ Bot Khách trên Telegram.",
    "session_invalid": "Phiên Telegram không hợp lệ. Hãy đóng và mở lại LUMI từ bot.",
    "session_expired": "Phiên đã hết hạn. Hãy đóng và mở lại LUMI từ bot.",
    "not_verified": "Tài khoản Telegram này chưa liên kết với DTHub.",
    "locked": "Tài khoản đang bị khóa. Nhắn Hỗ trợ trong bot để được giúp.",
    "not_open": "LUMI đang mở thử cho một nhóm khách. Bạn chờ thêm chút nhé.",
    "feature_off": "LUMI đang nghỉ bảo trì. Đơn hàng và tài khoản của bạn vẫn hoạt động bình thường.",
    "unavailable": "Máy chủ chưa sẵn sàng. Thử lại sau ít phút nhé.",
}


class Denied(Exception):
    def __init__(self, code: str, status: int):
        super().__init__(code)
        self.code, self.status = code, status


@dataclass(frozen=True)
class Owner:
    user_id: str
    telegram_id: str


def verify_session(init_data: str, bot_token: str) -> str:
    """Return the Telegram user id that Telegram signed, or raise ``Denied``."""
    if not init_data:
        raise Denied("session_missing", 401)
    if not bot_token:
        raise Denied("unavailable", 503)
    names = [name for name, _ in parse_qsl(init_data, keep_blank_values=True)]
    if len(names) != len(set(names)) or "auth_date" not in names:
        raise Denied("session_invalid", 401)  # Two values for one field: which one was checked?
    try:
        identity, _ = verify_telegram_init_data(init_data, bot_token, max_age_seconds=SESSION_SECONDS,
                                                now_unix=clock.now())
    except TelegramAuthError as exc:
        raise Denied("session_expired" if exc.code == "auth_date_expired" else "session_invalid", 401) from None
    if not identity.external_id.isdigit():
        raise Denied("session_invalid", 401)
    return identity.external_id


def is_banned(db, telegram_id: str) -> bool:
    return bool(db.query(models.TelegramWalletUser.is_banned).filter(
        models.TelegramWalletUser.chat_id == telegram_id).scalar())


def find_owner(db, telegram_id: str) -> models.AuthUser | None:
    """The account this Telegram identity was proven for, or None."""
    return db.query(models.AuthUser).filter(models.AuthUser.telegram_id == telegram_id).first()


def check_access(db, telegram_id: str) -> models.AuthUser:
    """The one rule for "may use LUMI now", shared by the Mini App and the bot."""
    if not lumi_settings.pet_enabled():
        raise Denied("feature_off", 503)
    if is_banned(db, telegram_id):
        raise Denied("locked", 403)
    user = find_owner(db, telegram_id)
    if user is None:
        raise Denied("not_verified", 403)
    if not lumi_settings.allowed(lumi_settings.load(db), telegram_id):
        raise Denied("not_open", 403)
    return user


def _init_data() -> str:
    scheme, _, value = request.headers.get("Authorization", "").partition(" ")
    return value.strip() if scheme.lower() == "tma" else ""


def denied_response(exc: Denied):
    return jsonify({"ok": False, "code": exc.code, "message": MESSAGES[exc.code]}), exc.status


def require_owner(view):
    @wraps(view)
    def wrapper(*args, **kwargs):
        from services.telegram_customer_service import get_customer_bot_config

        try:
            if not lumi_settings.pet_enabled():
                raise Denied("feature_off", 503)
            telegram_id = verify_session(_init_data(), get_customer_bot_config()["token"])
            with lumi_settings.new_session() as db:
                g.lumi_owner = Owner(check_access(db, telegram_id).id, telegram_id)
        except Denied as exc:
            return denied_response(exc)
        return view(*args, **kwargs)

    wrapper.lumi_owner_required = True  # Read by the test that no data route is left open.
    return wrapper
