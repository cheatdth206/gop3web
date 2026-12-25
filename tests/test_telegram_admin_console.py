import json
import secrets
import time
from datetime import timedelta

import app as app_mod
import models
from app import app
import services.telegram_admin_bot as tg_admin


def _admin_client(monkeypatch):
    monkeypatch.setenv("ADMIN_PASSWORD", "qa-telegram-admin")
    client = app.test_client()
    assert client.post("/api/admin/login", json={"password": "qa-telegram-admin"}).status_code == 200
    check = client.get("/api/admin/check-auth")
    assert check.status_code == 200
    return client, {"X-Requested-With": "XMLHttpRequest", "X-Admin-CSRF": check.get_json()["csrf_token"]}


def _assert_kb_callbacks_valid(kb):
    assert isinstance(kb, dict) and "inline_keyboard" in kb
    for row in kb["inline_keyboard"]:
        for btn in row:
            cb = btn.get("callback_data")
            if cb is not None:
                raw_len = len(str(cb).encode("utf-8"))
                assert 0 < raw_len <= 64, f"callback_data exceeds 64B ({raw_len}B): {cb}"


def test_all_console_keyboards_stay_within_64_bytes():
    for stype, oid in (
        ("chungsuc", "CS1234567890ABCDEF"),
        ("hotlike", "HL1234567890ABCDEF"),
        ("locket", "LK1234567890ABCDEF"),
        ("mxh", "TT1234567890ABCDEF"),
        ("premium", "PR1234567890ABCDEF"),
    ):
        _assert_kb_callbacks_valid(tg_admin.build_order_alert_keyboard(oid, service_type=stype))

    long_tid = "GD" + ("9" * 90)
    _assert_kb_callbacks_valid(tg_admin.build_unmatched_alert_keyboard(long_tid))
    _assert_kb_callbacks_valid(tg_admin.build_low_balance_keyboard("autonhanh"))
    _assert_kb_callbacks_valid(tg_admin.build_low_balance_keyboard("tangtim"))


def test_webhook_secret_token_and_admin_sender_auth(monkeypatch):
    bot_token = "123456:TEST_BOT_TOKEN_SECRET_CHECK"
    expected_secret = tg_admin.compute_telegram_webhook_secret(bot_token)
    assert len(expected_secret) >= 32

    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", bot_token)
    monkeypatch.setenv("ADMIN_TELEGRAM_IDS", "900111222,900111333")
    monkeypatch.delenv("TELEGRAM_WEBHOOK_SECRET", raising=False)
    monkeypatch.setattr(
        app_mod,
        "load_config",
        lambda: {"telegram": {"chat_id": "900111222", "webhook_secret_enabled": True}},
    )

    api_calls = []
    monkeypatch.setattr(
        tg_admin,
        "tg_api_call",
        lambda method, payload=None, files=None, timeout=8: api_calls.append((method, payload, files)) or {"ok": True, "result": {"message_id": 1}},
    )
    monkeypatch.setattr(
        app_mod,
        "send_telegram_msg",
        lambda text, reply_markup=None, chat_id=None, **kw: api_calls.append(("sendMessage_app", {"text": text, "chat_id": chat_id}, None)) or True,
    )

    client = app.test_client()
    update_base = secrets.randbelow(2**30) + 1

    # 1. Missing or invalid X-Telegram-Bot-Api-Secret-Token -> HTTP 200 ignored (stops Telegram retry storm) & zero admin actions
    r_no_hdr = client.post(
        "/api/telegram/webhook",
        json={"update_id": update_base, "message": {"from": {"id": 900111222}, "chat": {"id": 900111222, "type": "private"}, "text": "/admin"}},
    )
    assert r_no_hdr.status_code == 200
    assert r_no_hdr.get_json().get("ignored") is True
    assert not any(m in ("sendMessage", "sendMessage_app", "editMessageText") for m, _, _ in api_calls)

    api_calls.clear()
    r_bad_hdr = client.post(
        "/api/telegram/webhook",
        headers={"X-Telegram-Bot-Api-Secret-Token": "wrong-secret"},
        json={"message": {"from": {"id": 900111222}, "chat": {"id": 900111222}, "text": "/admin"}},
    )
    assert r_bad_hdr.status_code == 200
    assert r_bad_hdr.get_json().get("ignored") is True
    assert not any(m in ("sendMessage", "sendMessage_app", "editMessageText") for m, _, _ in api_calls)

    # 2. Valid secret + unauthorized sender -> rejected, no console opened
    api_calls.clear()
    r_stranger = client.post(
        "/api/telegram/webhook",
        headers={"X-Telegram-Bot-Api-Secret-Token": expected_secret},
        json={
            "update_id": update_base + 1,
            "callback_query": {
                "id": "cb_stranger",
                "from": {"id": 555000111},
                "message": {"chat": {"id": 555000111, "type": "private"}, "message_id": 99},
                "data": "m:dash",
            }
        },
    )
    assert r_stranger.status_code == 200
    assert r_stranger.get_json().get("ignored") is True
    assert not any(m == "editMessageText" for m, _, _ in api_calls)

    # Valid secret + whitelisted sender in a group is still denied.
    api_calls.clear()
    group_update = client.post(
        "/api/telegram/webhook",
        headers={"X-Telegram-Bot-Api-Secret-Token": expected_secret},
        json={"update_id": update_base + 3, "message": {
            "from": {"id": 900111222}, "chat": {"id": -100111222, "type": "supergroup"}, "text": "/admin"
        }},
    )
    assert group_update.status_code == 200 and group_update.get_json().get("ignored") is True
    assert not any(m in ("sendMessage", "sendMessage_app", "editMessageText") for m, _, _ in api_calls)

    # 3. Valid secret + authorized admin from ADMIN_TELEGRAM_IDS -> opens Home Console with WebApp + 6 subsystems
    # Trusted base URL comes from server env (PUBLIC_BASE_URL), NEVER spoofed X-Forwarded-Host
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://dth206.vercel.app")
    api_calls.clear()
    r_admin = client.post(
        "/api/telegram/webhook",
        headers={
            "X-Telegram-Bot-Api-Secret-Token": expected_secret,
            "X-Forwarded-Proto": "https",
            "X-Forwarded-Host": "evil.attacker.example",
        },
        json={"update_id": update_base + 2, "message": {"from": {"id": 900111333}, "chat": {"id": 900111333, "type": "private"}, "text": "/admin"}},
    )
    assert r_admin.status_code == 200
    send_msgs = [p for m, p, _ in api_calls if m == "sendMessage"]
    assert len(send_msgs) == 1
    kb = send_msgs[0]["reply_markup"]
    if isinstance(kb, str):
        kb = json.loads(kb)
    _assert_kb_callbacks_valid(kb)
    all_btns = [b for row in kb["inline_keyboard"] for b in row]
    assert any((b.get("web_app") or {}).get("url") == "https://dth206.vercel.app/admin" for b in all_btns)
    cb_values = {b.get("callback_data") for b in all_btns}
    for sub in ("m:dash", "m:ord", "m:svc", "m:vch", "m:pop", "m:sys"):
        assert sub in cb_values, sub


def test_stateless_force_reply_match_voucher_delivery_and_locket_tokens(monkeypatch, tmp_path):
    bot_token = "123456:TEST_CONSOLE_FLOW"
    secret = tg_admin.compute_telegram_webhook_secret(bot_token)
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", bot_token)
    monkeypatch.setenv("ADMIN_TELEGRAM_IDS", "888000111")

    api_calls = []
    monkeypatch.setattr(
        tg_admin,
        "tg_api_call",
        lambda method, payload=None, files=None, timeout=8: api_calls.append((method, payload, files)) or {"ok": True, "result": {"message_id": 42}},
    )
    monkeypatch.setattr(
        tg_admin,
        "tg_download_file_text",
        lambda file_id: "tok_alpha_001\ntok_beta_002\ntok_alpha_001\n",
    )

    def confirm_latest(label):
        # Use the actual one-time button returned by the bot, not an invented
        # confirmation token or a call to an implementation that skips approval.
        buttons = []
        for method, payload, _ in api_calls:
            # A button asks on its own card (edit); a typed form has no card yet (send).
            if method not in ("sendMessage", "editMessageText") or not isinstance(payload, dict):
                continue
            markup = payload.get("reply_markup")
            if isinstance(markup, str):
                markup = json.loads(markup)
            if isinstance(markup, dict):
                buttons.extend(btn["callback_data"] for row in markup.get("inline_keyboard", [])
                               for btn in row if str(btn.get("callback_data", "")).startswith("cf:y:"))
        assert len(buttons) == 1, label
        result = tg_admin.process_telegram_callback(
            {"id": f"confirm_{label}", "from": {"id": 888000111},
             "message": {"chat": {"id": 888000111, "type": "private"}, "message_id": 42},
             "data": buttons[0]},
            base_url="https://dth206.vercel.app",
        )
        assert result.get("ok") is True, label
        return result

    oid_pr = f"PRTG{secrets.token_hex(3).upper()}"
    tid = f"GDTG{secrets.token_hex(3).upper()}"
    created_vouchers = []

    db = models.SessionLocal()
    try:
        db.add(
            models.Order(
                order_id=oid_pr,
                service_type="premium",
                package_id="yt_1m",
                package_name="YouTube Premium 1 Tháng",
                amount=35000,
                status="PENDING",
                partner_status="WAITING",
                target="khach@gmail.com",
                zalo="0911223344",
                token=secrets.token_hex(8),
                created_at=models.now_gmt7(),
                expires_at=models.now_gmt7() + timedelta(minutes=15),
            )
        )
        db.add(
            models.UnmatchedTransaction(
                trans_id=tid,
                amount=35000,
                description="CK sai noi dung",
                bank_name="BVBank",
                trans_time=models.now_gmt7(),
                status="PENDING",
            )
        )
        db.commit()

        # Patch telegram_bot.send_telegram_msg to prevent real HTTP on match notification
        import services.telegram_bot as tg_bot
        monkeypatch.setattr(tg_bot, "send_telegram_msg", lambda *a, **kw: (True, "ok"))

        # 1. Click unmatched match button -> ForceReply with [#ACTION:MATCH:<tid>]
        api_calls.clear()
        tg_admin.process_telegram_callback(
            {
                "id": "cb_m1",
                "from": {"id": 888000111},
                "message": {"chat": {"id": 888000111, "type": "private"}, "message_id": 5},
                "data": f"u:m:{tid}",
            },
            base_url="https://dth206.vercel.app",
        )
        force_msgs = [p for m, p, _ in api_calls if m == "sendMessage" and f"[#ACTION:MATCH:{tid}]" in str(p.get("text", ""))]
        assert len(force_msgs) == 1

        # 2. Stateless reply to ForceReply -> matches transaction & marks order PAID
        api_calls.clear()
        handled = tg_admin.process_telegram_message(
            {
                "from": {"id": 888000111},
                "chat": {"id": 888000111, "type": "private"},
                "text": oid_pr,
                "reply_to_message": {"text": force_msgs[0]["text"]},
            },
            base_url="https://dth206.vercel.app",
        )
        assert handled.get("handled") is True and handled.get("confirmation_required") is True
        db.expire_all()
        assert db.get(models.Order, oid_pr).status == "PENDING"
        assert db.query(models.UnmatchedTransaction).filter_by(trans_id=tid).first().status == "PENDING"
        confirm_latest("match")
        db.expire_all()
        o_after = db.get(models.Order, oid_pr)
        u_after = db.query(models.UnmatchedTransaction).filter_by(trans_id=tid).first()
        assert o_after.status == "PAID"
        assert u_after.status == "MATCHED"
        assert u_after.matched_order_id == oid_pr

        # 3. Stateless delivery reply [#ACTION:DELIV:<oid_pr>] -> saves delivery_info & completes Premium order
        api_calls.clear()
        handled_deliv = tg_admin.process_telegram_message(
            {
                "from": {"id": 888000111},
                "chat": {"id": 888000111, "type": "private"},
                "text": "Email: vip@dth.vn | Pass: 123456 | Da moi Family",
                "reply_to_message": {"text": f"Nhập nội dung bàn giao\n[#ACTION:DELIV:{oid_pr}]"},
            },
            base_url="https://dth206.vercel.app",
        )
        assert handled_deliv.get("handled") is True and handled_deliv.get("confirmation_required") is True
        db.expire_all()
        assert db.get(models.Order, oid_pr).status == "PAID"
        confirm_latest("delivery")
        db.expire_all()
        o_done = db.get(models.Order, oid_pr)
        assert o_done.status == "COMPLETED"
        assert "vip@dth.vn" in str(o_done.get_extra("delivery_info") or "")

        # 4. Quick voucher creation (v:mk:50000) & revoke (v:rv:<code>)
        api_calls.clear()
        voucher_count_before = db.query(models.RefundVoucher).count()
        tg_admin.process_telegram_callback(
            {
                "id": "cb_v1",
                "from": {"id": 888000111},
                "message": {"chat": {"id": 888000111, "type": "private"}, "message_id": 6},
                "data": "v:mk:50000",
            },
            base_url="https://dth206.vercel.app",
        )
        db.expire_all()
        assert db.query(models.RefundVoucher).count() == voucher_count_before
        confirm_latest("create_voucher")
        import re
        v_texts = " ".join(str(p.get("text", "")) for _, p, _ in api_calls if isinstance(p, dict))
        m_code = re.search(r"<code>(RF[A-Z0-9]+)</code>", v_texts)
        assert m_code is not None, v_texts
        vcode = m_code.group(1)
        created_vouchers.append(vcode)
        v_row = db.query(models.RefundVoucher).filter_by(code=vcode).first()
        assert v_row is not None and v_row.initial_amount == 50000 and v_row.remaining_amount == 50000

        api_calls.clear()
        tg_admin.process_telegram_callback(
            {
                "id": "cb_v2",
                "from": {"id": 888000111},
                "message": {"chat": {"id": 888000111, "type": "private"}, "message_id": 6},
                "data": f"v:rv:{vcode}",
            },
            base_url="https://dth206.vercel.app",
        )
        db.expire_all()
        assert db.query(models.RefundVoucher).filter_by(code=vcode).first().status != "REVOKED"
        confirm_latest("revoke_voucher")
        db.expire_all()
        assert db.query(models.RefundVoucher).filter_by(code=vcode).first().status == "REVOKED"

        # 5. CSV export via sendDocument (d:csv)
        api_calls.clear()
        tg_admin.process_telegram_callback(
            {
                "id": "cb_csv",
                "from": {"id": 888000111},
                "message": {"chat": {"id": 888000111, "type": "private"}, "message_id": 7},
                "data": "d:csv",
            },
            base_url="https://dth206.vercel.app",
        )
        doc_calls = [(p, f) for m, p, f in api_calls if m == "sendDocument"]
        assert len(doc_calls) == 1
        doc_payload, files_dict = doc_calls[0]
        assert isinstance(doc_payload, dict) and doc_payload.get("chat_id") == 888000111
        assert isinstance(files_dict, dict) and "document" in files_dict
        fname, fbytes = files_dict["document"][0], files_dict["document"][1]
        assert fname.endswith(".csv") and len(fbytes) > 10

        # 6. Locket Token .txt document import via ForceReply [#ACTION:LKTOK]
        # Redirect the actual module's token-file fallback to a disposable
        # directory; never read/write any repository-root token file.
        tokens_txt_path = tmp_path / "tokens.txt"
        monkeypatch.setattr(tg_admin, "__file__", str(tmp_path / "services" / "telegram_admin_bot.py"))
        api_calls.clear()
        orig_tok_row = db.query(models.AppConfig).filter_by(key="locket_tokens").first()
        orig_tok_val = orig_tok_row.value if orig_tok_row else None
        try:
            handled_tok = tg_admin.process_telegram_message(
                {
                    "from": {"id": 888000111},
                    "chat": {"id": 888000111, "type": "private"},
                    "document": {"file_id": "file_tok_1", "file_name": "tokens.txt"},
                    "reply_to_message": {"text": "Gửi file .txt\n[#ACTION:LKTOK]"},
                },
                base_url="https://dth206.vercel.app",
            )
            assert handled_tok.get("handled") is True and handled_tok.get("confirmation_required") is True
            db.expire_all()
            before_row = db.query(models.AppConfig).filter_by(key="locket_tokens").first()
            assert (before_row.value if before_row else None) == orig_tok_val
            confirm_latest("import_locket")
            db.expire_all()
            saved_tok = db.query(models.AppConfig).filter_by(key="locket_tokens").first()
            assert saved_tok is not None
            parsed_toks = json.loads(saved_tok.value)
            assert parsed_toks.count("tok_alpha_001") == 1 and parsed_toks.count("tok_beta_002") == 1
        finally:
            row_t = db.query(models.AppConfig).filter_by(key="locket_tokens").first()
            if orig_tok_val is None and row_t:
                db.delete(row_t)
            elif row_t and orig_tok_val is not None:
                row_t.value = orig_tok_val
            db.commit()
            if tokens_txt_path.exists():
                tokens_txt_path.unlink()

        # 7. Search order command /tim <oid_pr>
        api_calls.clear()
        res_tim = tg_admin.process_telegram_message(
            {"from": {"id": 888000111}, "chat": {"id": 888000111, "type": "private"}, "text": f"/tim {oid_pr}"},
            base_url="https://dth206.vercel.app",
        )
        assert res_tim.get("handled") is True
        assert any(oid_pr in str((p or {}).get("text", "")) for m, p, _ in api_calls if m == "sendMessage")

        # 8. Navigate all 6 subsystem screens without errors
        for cb_key in ("m:home", "m:dash", "m:ord", "ol:all:A:1", "m:svc", "s:cs", "s:lk", "s:mxh", "s:pr", "m:vch", "m:pop", "p:bl", "p:vip", "m:sys"):
            api_calls.clear()
            res = tg_admin.process_telegram_callback(
                {
                    "id": f"cb_{cb_key}",
                    "from": {"id": 888000111},
                    "message": {"chat": {"id": 888000111, "type": "private"}, "message_id": 10},
                    "data": cb_key,
                },
                base_url="https://dth206.vercel.app",
            )
            assert res.get("ok") is True, (cb_key, res)
            assert any(m == "answerCallbackQuery" for m, _, _ in api_calls), cb_key
            edit_or_send = [p for m, p, _ in api_calls if m in ("editMessageText", "sendMessage")]
            assert edit_or_send, cb_key
            if edit_or_send[0].get("reply_markup"):
                rm = edit_or_send[0]["reply_markup"]
                if isinstance(rm, str):
                    rm = json.loads(rm)
                _assert_kb_callbacks_valid(rm)
    finally:
        db.rollback()
        for vc in created_vouchers:
            db.query(models.RefundVoucher).filter_by(code=vc).delete()
        db.query(models.UnmatchedTransaction).filter_by(trans_id=tid).delete()
        db.query(models.ProcessedTransaction).filter_by(transaction_id=tid).delete()
        db.query(models.Order).filter_by(order_id=oid_pr).delete()
        db.commit()
        db.close()


def test_admin_setup_webhook_and_status_endpoints(monkeypatch):
    bot_token = "123456:SETUP_WEBHOOK_TEST_TOKEN"
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", bot_token)
    monkeypatch.delenv("TELEGRAM_WEBHOOK_SECRET", raising=False)

    # Unauthenticated -> 401
    unauth = app.test_client()
    assert unauth.post("/api/admin/telegram/setup-webhook").status_code == 401
    assert unauth.get("/api/admin/telegram/webhook-status").status_code == 401

    tg_calls = []

    def fake_tg_api(method, payload=None, files=None, timeout=8):
        tg_calls.append((method, payload))
        if method == "setWebhook":
            return {"ok": True, "result": True, "description": "Webhook was set"}
        if method == "setMyCommands":
            return {"ok": True, "result": True}
        if method == "getWebhookInfo":
            return {
                "ok": True,
                "result": {
                    "url": "https://dth206.vercel.app/api/telegram/webhook",
                    "pending_update_count": 0,
                    "last_error_message": "",
                },
            }
        return {"ok": True, "result": {}}

    monkeypatch.setattr(tg_admin, "tg_api_call", fake_tg_api)
    import services.telegram_bot as tg_bot
    monkeypatch.setattr(tg_bot, "get_telegram_bot_username", lambda: "dth_admin_bot")

    monkeypatch.setenv("PUBLIC_BASE_URL", "https://dth206.vercel.app")
    orig_cfg = app_mod.load_config()
    orig_tg = dict(orig_cfg.get("telegram") or {})
    try:
        client, headers = _admin_client(monkeypatch)
        r_setup = client.post(
            "/api/admin/telegram/setup-webhook",
            headers={**headers, "X-Forwarded-Proto": "https", "X-Forwarded-Host": "evil.attacker.example"},
        )
        assert r_setup.status_code == 200
        d_setup = r_setup.get_json()
        assert d_setup["ok"] is True
        assert d_setup["webhook_url"] == "https://dth206.vercel.app/api/telegram/webhook"
        assert d_setup["secret_active"] is True
        assert d_setup["commands_set"] is True

        sw_calls = [p for m, p in tg_calls if m == "setWebhook"]
        assert len(sw_calls) == 1
        assert sw_calls[0]["secret_token"] == tg_admin.compute_telegram_webhook_secret(bot_token)
        assert any(m == "setMyCommands" for m, _ in tg_calls)

        r_status = client.get(
            "/api/admin/telegram/webhook-status",
            headers={"X-Forwarded-Proto": "https", "X-Forwarded-Host": "dth206.vercel.app"},
        )
        assert r_status.status_code == 200
        d_st = r_status.get_json()
        assert d_st["active"] is True
        assert d_st["matches_current_host"] is True
        assert d_st["bot_username"] == "dth_admin_bot"

        # Verify Telegram Broadcast & Bot Console renders the 1-click Webhook button & status box
        tg_console_html = client.get("/admin/telegram-broadcast").get_data(as_text=True)
        assert 'id="btnSetupTgWebhook"' in tg_console_html
        assert 'id="tgWebhookStatusBadge"' in tg_console_html
        assert 'id="tgWebhookUrlText"' in tg_console_html
    finally:
        orig_cfg["telegram"] = orig_tg
        app_mod.save_config(orig_cfg, sync_github=False)
