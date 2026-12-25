"""Shared Telegram helpers for the test-suite.

They follow the production contract instead of bypassing it:
* Telegram gives every update a unique ``update_id`` (the webhooks drop repeats).
* Admin actions are accepted only from the admin's own private chat.
* State-changing admin actions run only after a one-time confirmation button.
"""
import itertools
import time
from unittest import mock

_UPDATE_IDS = itertools.count(int(time.time() * 1000))


def next_update_id() -> int:
    return next(_UPDATE_IDS)


def _capture_intents(run):
    import services.telegram_admin_intents as intents

    tokens = []
    real_create = intents.create_intent

    def recording_create(*args, **kwargs):
        token = real_create(*args, **kwargs)
        tokens.append(token)
        return token

    with mock.patch.object(intents, "create_intent", recording_create):
        result = run()
    return result, tokens


def _press_confirm(tokens, actor, kwargs):
    from services.telegram_admin_bot import process_telegram_callback

    assert len(tokens) == 1, "a mutating admin action must ask for exactly one confirmation"
    return process_telegram_callback(
        {
            "id": "cb_confirm",
            "from": {"id": actor},
            "message": {"message_id": 1, "chat": {"id": actor, "type": "private"}},
            "data": f"cf:y:{tokens[0]}",
        },
        **kwargs,
    )


def confirmed_admin_message(message, **kwargs):
    """Send a mutating admin message, require the confirmation step, then confirm it."""
    from services.telegram_admin_bot import process_telegram_message

    first, tokens = _capture_intents(
        lambda: process_telegram_message(message, **kwargs)
    )
    assert first.get("confirmation_required") is True, first
    return _press_confirm(tokens, message["from"]["id"], kwargs)


def confirmed_admin_callback(callback, **kwargs):
    """Press a mutating admin button, require the confirmation step, then confirm it."""
    from services.telegram_admin_bot import process_telegram_callback

    first, tokens = _capture_intents(
        lambda: process_telegram_callback(callback, **kwargs)
    )
    assert first.get("confirmation_required") is True, first
    return _press_confirm(tokens, callback["from"]["id"], kwargs)


def confirmed_admin_webhook(post, update):
    """Same two-step flow through the HTTP webhook. ``post(update)`` returns the response."""
    first, tokens = _capture_intents(lambda: post(update))
    assert len(tokens) == 1, "a mutating admin action must ask for exactly one confirmation"
    source = update.get("callback_query") or update["message"]
    actor = source["from"]["id"]
    return first, post({
        "update_id": next_update_id(),
        "callback_query": {
            "id": "cb_confirm",
            "from": {"id": actor},
            "message": {"message_id": 1, "chat": {"id": actor, "type": "private"}},
            "data": f"cf:y:{tokens[0]}",
        },
    })


def last_callback_data(payloads, prefix):
    """Newest inline button whose callback_data starts with ``prefix``."""
    for payload in reversed(list(payloads)):
        markup = (payload or {}).get("reply_markup") or {}
        for row in markup.get("inline_keyboard") or []:
            for button in row:
                if str(button.get("callback_data") or "").startswith(prefix):
                    return button["callback_data"]
    raise AssertionError(f"no inline button with callback_data {prefix}*")


def stub_locket_profiles(monkeypatch, uid="UID_QA_LOCKET"):
    """Offline provider answer: checkout only accepts Locket names the provider resolves."""
    from locket_api import LocketAPI

    monkeypatch.setattr(
        LocketAPI, "get_full_profile",
        lambda self, username, *a, **kw: {"username": username, "uid": uid},
    )
