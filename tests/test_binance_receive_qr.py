"""Use synthetic PNG fixtures only; never send an actual Telegram message."""
import base64
import io
import json

from PIL import Image

from services.binance_receive_qr import ENV_KEY, get_binance_receive_qr


def _fixture_image(format="PNG", size=(256, 256)):
    out = io.BytesIO()
    Image.new("RGB", size, "white").save(out, format=format)
    return base64.b64encode(out.getvalue()).decode("ascii")


def test_qr_requires_matching_pay_id_and_valid_png(monkeypatch):
    monkeypatch.delenv(ENV_KEY, raising=False)
    assert not get_binance_receive_qr("QA_TEST_RECEIVER")
    b64 = _fixture_image()
    monkeypatch.setenv(ENV_KEY, json.dumps({"pay_id": "QA_TEST_RECEIVER", "png_b64": b64}))
    assert not get_binance_receive_qr("QA_DIFFERENT_RECEIVER")
    assert get_binance_receive_qr("QA_TEST_RECEIVER") == "data:image/png;base64," + b64


def test_malformed_and_non_png_fall_back(monkeypatch):
    for b64 in ["invalid!", _fixture_image("JPEG"), _fixture_image(size=(100,100)), "A"*50004]:
        monkeypatch.setenv(ENV_KEY, json.dumps({"pay_id": "QA_TEST_RECEIVER", "png_b64": b64}))
        assert not get_binance_receive_qr("QA_TEST_RECEIVER")
    for raw in ["not json", "[]", '{"pay_id":"QA_TEST_RECEIVER","png_b64":null}']:
        monkeypatch.setenv(ENV_KEY, raw)
        assert not get_binance_receive_qr("QA_TEST_RECEIVER")


def test_usdt_callback_qr_and_text_fallback_never_credits(monkeypatch):
    from services import telegram_customer_service as bot
    from services import tg_shop_wallet_service as wallet

    monkeypatch.setattr(wallet, "get_binance_pay_id", lambda db=None: "QA_TEST_RECEIVER")
    monkeypatch.setattr(wallet, "get_exchange_rate_usdt", lambda db=None: 25500)
    monkeypatch.setattr(bot, "_update_customer_session", lambda *args, **kw: None)
    b64 = _fixture_image()
    monkeypatch.setenv(ENV_KEY, json.dumps({"pay_id": "QA_TEST_RECEIVER", "png_b64": b64}))
    calls = []
    monkeypatch.setattr(bot, "_send_or_edit", lambda *args, **kwargs: calls.append(("text",args,kwargs)))
    monkeypatch.setattr(bot, "send_customer_photo", lambda *args, **kwargs: (calls.append(("photo",args,kwargs)) or (True,"ok")))

    result = bot._handle_shop_or_wallet_callback(None,None,"QA_CHAT","wallet:usdt",None,"vi",1)
    assert result["state"] == bot.STATE_AWAITING_USDT_ORDER_ID and result["photo_sent"]
    assert len(calls)==1 and calls[0][0]=="photo"
    assert calls[0][1][1] == "data:image/png;base64," + b64
    assert "thủ công" in calls[0][2]["caption"] and "QA_TEST_RECEIVER" in calls[0][2]["caption"]
    assert calls[0][2]["reply_markup"]

    calls.clear()
    monkeypatch.setattr(bot, "send_customer_photo", lambda *args, **kwargs: (calls.append(("photo",args,kwargs)) or (False,"synthetic failure")))
    result = bot._handle_shop_or_wallet_callback(None,None,"QA_CHAT","wallet:usdt",None,"vi",1)
    assert result["state"] == bot.STATE_AWAITING_USDT_ORDER_ID and not result["photo_sent"]
    assert [x[0] for x in calls]==["photo","text"]

    calls.clear()
    monkeypatch.setattr(wallet, "get_binance_pay_id", lambda db=None: "QA_NEW_RECEIVER")
    result = bot._handle_shop_or_wallet_callback(None,None,"QA_CHAT","wallet:usdt",None,"vi",1)
    assert not result["photo_sent"] and [x[0] for x in calls]==["text"]
