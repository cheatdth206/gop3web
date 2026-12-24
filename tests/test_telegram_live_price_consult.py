"""Synthetic live catalog regressions for Telegram consultation; no provider writes/real orders."""
from services.telegram_price_consult import parse_price_request, consult_mxh_price, safe_intent_text
from utils import compute_mxh_unit_and_total

BASE = "https://dth206.vercel.app"


def _row(sid, name, rate, **kwargs):
    return {"service_id": str(sid), "tangtim_service_id": int(sid), "platform": "tiktok",
            "action": "like", "category": "TikTok Likes", "name": name,
            "price_per_unit": rate, "min": 100, "max": 100000, **kwargs}


def _cfg():
    return {"services": [
        _row(991, "Gói tim ổn định", 2.5),
        _row(992, "Gói tim tiết kiệm không bảo hành", 0.37),
        _row(993, "Gói tim tạm ngưng", 0.01, upstream_available=False),
        _row(994, "Gói view không liên quan", 0.01, action="view", category="TikTok Views"),
        _row(995, "Gói tim chưa có mapping", 0.01, tangtim_service_id=None),
    ]}


def _quote(cfg, item, *, vip_pct=0, quote_only=False):
    assert quote_only is True
    row = next(r for r in cfg["services"] if r["service_id"] == item["service_id"])
    assert row["min"] <= item["quantity"] <= row["max"]
    return compute_mxh_unit_and_total(row, cfg, item["quantity"], vip_pct=vip_pct)


def test_exact_user_phrase_resolves_cheapest_tiktok_like():
    request = parse_price_request("bảng giá tim tiktok gói rẻ nhất")
    assert request == {"platform": "tiktok", "action": "like", "quantity": None}
    result = consult_mxh_price(request, base_url=BASE, cfg=_cfg(), quote_fn=_quote)
    assert result["status"] == "rate"
    assert "tiết kiệm" in result["reply"]
    assert "0,37đ/lượt" in result["reply"]
    assert "370đ/1.000 lượt" in result["reply"]
    assert "Tối thiểu 100 • tối đa 100.000 lượt" in result["reply"]
    assert "Không bảo hành" in result["reply"]
    assert "tạm ngưng" not in result["reply"]
    assert "service_id=992" in result["order_url"]


def test_known_platform_only_asks_interaction_and_followup_uses_context():
    request = parse_price_request("bảng giá TikTok")
    out = consult_mxh_price(request, base_url=BASE)
    assert "TikTok" in out["reply"] and "tim/like" in out["reply"]
    assert out["status"] == "clarify"
    assert parse_price_request("tim", request)["platform"] == "tiktok"
    assert parse_price_request("1000", {"platform": "tiktok", "action": "like"})["quantity"] == 1000


def test_exact_quantity_quote_uses_shared_rounding_and_vietqr_floor():
    request = parse_price_request("giá 5.000 tim TikTok")
    result = consult_mxh_price(request, base_url=BASE, cfg=_cfg(), quote_fn=_quote)
    assert request["quantity"] == 5000
    assert result["total_vnd"] == 1850
    assert "VietQR tối thiểu 2.000đ" in result["reply"]
    assert result["status"] == "quoted"


def test_unavailable_cheapest_falls_back_to_valid_package():
    def reject_cheapest(cfg, item, **kwargs):
        if item["service_id"] == "992":
            raise ValueError("temporarily unavailable")
        return _quote(cfg, item, **kwargs)
    out = consult_mxh_price(parse_price_request("giá tim TikTok"), base_url=BASE, cfg=_cfg(), quote_fn=reject_cheapest)
    assert out["unit_price"] == 2.5
    assert "service_id=991" in out["order_url"]


def test_all_unavailable_never_invents_price_or_order_link():
    cfg = {"services": [_row(991, "Gói tạm đóng", 1, admin_disabled=True)]}
    out = consult_mxh_price(parse_price_request("giá tim TikTok"), base_url=BASE, cfg=cfg, quote_fn=_quote)
    assert out["status"] == "unavailable"
    assert out["order_url"] is None
    assert "đ/lượt" not in out["reply"]


def test_out_of_range_and_multiple_platforms_are_clarified():
    out = consult_mxh_price(parse_price_request("giá 10 tim TikTok"), base_url=BASE, cfg=_cfg(), quote_fn=_quote)
    assert out["status"] == "quantity_out_of_range"
    assert out["order_url"] is None
    request = parse_price_request("giá tim TikTok Facebook")
    assert request["platform"] is None and request["action"] == "like"


def test_no_customer_identifiers_in_ai_prompt_and_complaint_not_price():
    prompt = safe_intent_text("Hùng 0923383486 mail hung@example.com #TTQA9988 @private_name hỏi giá tim TikTok")
    assert "0923383486" not in prompt and "hung" not in prompt and "private" not in prompt and "ttqa9988" not in prompt
    assert "gia tim tiktok" in prompt
    assert parse_price_request("đơn TTQA9988 tim TikTok chưa lên giá bao nhiêu") is None


def test_actual_web_price_calculator_and_customer_router(monkeypatch):
    from types import SimpleNamespace
    from services import ai_telegram_classifier as router
    import services.telegram_price_consult as consult
    import routes.orders as orders

    cfg = _cfg()
    monkeypatch.setattr(orders, "_load_live_checkout_config", lambda: cfg)
    monkeypatch.setattr(orders, "_get_resolved_services_enabled", lambda cfg: {"mxh": True})
    monkeypatch.setattr(orders, "check_service_active", lambda *_: (True, ""))
    monkeypatch.setattr(orders, "check_upstream_balance_guard", lambda *a, **kw: (True, ""))
    sent = []
    def forbidden_ai(*a, **kw):
        raise AssertionError("Clear price enquiry must not send customer message to external AI")
    monkeypatch.setattr(router, "classify_customer_message", forbidden_ai)
    out = router.handle_classified_telegram_message(
        None, SimpleNamespace(), "111", "bảng giá tim tiktok gói rẻ nhất",
        send_fn=lambda chat, reply: sent.append((chat, reply)),
    )
    assert out["action"] == "ai_price_reply"
    assert out["status"] == "rate"
    assert "0,37đ/lượt" in sent[-1][1]
    assert "service_id=992" in out["order_url"]
    assert "Bạn muốn tăng tim" not in sent[-1][1]


def test_customer_ai_classifier_receives_no_raw_private_text(monkeypatch):
    from types import SimpleNamespace
    from services import ai_telegram_classifier as router
    seen = []
    def fake_classify(text, **kwargs):
        seen.append(text)
        return {"ok": True, "intent": "khac", "urgency": 1}, 200
    monkeypatch.setattr(router, "classify_customer_message", fake_classify)
    router.handle_classified_telegram_message(
        None, SimpleNamespace(), "111", "xin chào Hùng mail hung@example.com @private_handle",
        send_fn=lambda *a, **kw: None,
    )
    assert seen
    assert "hung" not in seen[0] and "private" not in seen[0] and "example" not in seen[0]


def test_trailing_quantity_and_no_customer_order_support_access(monkeypatch):
    from types import SimpleNamespace
    from services import ai_telegram_classifier as router
    assert parse_price_request("tim tiktok 5000")["quantity"] == 5000
    monkeypatch.setattr(router, "_lookup_order_for_reply", lambda db, **kw: None)
    called = []
    monkeypatch.setattr(router, "classify_customer_message", lambda *a, **kw: called.append(a) or ({"intent":"khac"}, 200))
    result = router.handle_classified_telegram_message(
        None, SimpleNamespace(zalo_phone="0900000000"), "111", "kiểm tra đơn TTQA9988",
        send_fn=lambda *a, **kw: None,
    )
    assert result["action"] == "ai_order_lookup_missing"
    assert not called


def test_complaint_with_price_words_still_routes_to_support(monkeypatch):
    from types import SimpleNamespace
    from services import ai_telegram_classifier as router
    observed = []
    sent = []
    def ticket(db, **kwargs):
        observed.append(kwargs)
        return {"ok": True, "ticket_code": "TKQA001", "admin_notified": False}
    result = router.handle_classified_telegram_message(
        None, SimpleNamespace(zalo_phone=""), "111", "đơn tim TikTok chưa chạy, giá bao nhiêu",
        send_fn=lambda chat, reply: sent.append(reply), upsert_ticket_fn=ticket,
    )
    assert result["intent"] == "khieu_nai"
    assert result["action"] == "ai_complaint_ticket"
    assert observed and "chưa chạy" in observed[0]["body"]
    assert "TKQA001" in sent[-1]
    assert parse_price_request("tim TikTok bị tụt") is None


def test_actual_customer_webhook_dispatch_with_followup_and_flag_off(monkeypatch):
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    import models
    import routes.orders as orders
    from services import telegram_customer_service as customer
    import config.features as features
    engine = create_engine("sqlite:///:memory:")
    models.Base.metadata.create_all(engine, tables=[models.TelegramCustomerSession.__table__])
    db = sessionmaker(bind=engine)()
    try:
        row = models.TelegramCustomerSession(chat_id="111", state="IDLE")
        db.add(row)
        db.commit()
        monkeypatch.setattr(customer, "_get_or_create_customer_session", lambda sess, cid: row)
        monkeypatch.setattr(customer, "_ensure_wallet_user_safe", lambda *a, **kw: (None, "vi"))
        monkeypatch.setattr(customer, "_sync_broadcast_subscriber_safe", lambda **kw: None)
        monkeypatch.setattr(features, "is_feature_enabled", lambda *_: False)
        monkeypatch.setattr(orders, "_load_live_checkout_config", _cfg)
        monkeypatch.setattr(orders, "_get_resolved_services_enabled", lambda cfg: {"mxh": True})
        monkeypatch.setattr(orders, "check_service_active", lambda *_: (True, ""))
        monkeypatch.setattr(orders, "check_upstream_balance_guard", lambda *a, **kw: (True, ""))
        sent = []
        monkeypatch.setattr(customer, "send_customer_message", lambda cid, reply, **kw: sent.append(reply) or (True, "ok"))
        def update(text, update_id):
            return {"update_id": update_id, "message": {"chat": {"type": "private", "id": 111}, "from": {"id": 111}, "text": text}}
        first = customer.process_customer_telegram_update(update("bảng giá TikTok", 1), db=db)
        assert first["handled"] and first["status"] == "clarify"
        assert "Bạn muốn tăng tim/like" in sent[-1]
        second = customer.process_customer_telegram_update(update("tim rẻ nhất", 2), db=db)
        assert second["handled"] and second["status"] == "rate"
        assert "0,37đ/lượt" in sent[-1]
        third = customer.process_customer_telegram_update(update("5000", 3), db=db)
        assert third["handled"] and third["status"] == "quoted"
        assert third["total_vnd"] == 1850
        assert row.state == "IDLE"
    finally:
        db.close()
        engine.dispose()


def test_xem_gia_is_not_view_and_budget_does_not_become_quantity():
    ask = parse_price_request("xem giá tim TikTok gói rẻ nhất")
    assert ask["platform"] == "tiktok" and ask["action"] == "like"
    assert parse_price_request("xem bảng giá view TikTok")["action"] == "view"
    assert parse_price_request("ngân sách 50k tim TikTok")["quantity"] is None
    assert parse_price_request("50k") is None


def test_order_extractor_does_not_confuse_telegram_handle_or_email_with_order_code():
    from services.ai_telegram_classifier import extract_order_id_from_text
    assert extract_order_id_from_text("xin chào @private_handle PRshop@example.com") is None
    assert extract_order_id_from_text("tra cứu mã đơn PRQA1234") == "PRQA1234"
