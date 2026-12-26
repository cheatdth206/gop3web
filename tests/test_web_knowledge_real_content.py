"""The knowledge the bots answer from is built from the site's real content."""
from services import web_knowledge


def test_real_site_content_answers_common_customer_questions(monkeypatch):
    monkeypatch.setattr("services.ai_common.get_telegram_ai_provider_config", lambda: {"provider": "", "api_key": "", "model": ""})
    facts = web_knowledge.all_facts(refresh=True)
    groups = {f["group"] for f in facts}
    assert {"Dịch vụ", "Công cụ", "Sổ tay", "FAQ", "LUMI"} <= groups
    cases = {
        "mỗi ngày có bao nhiêu lượt nhắn với lumi free": "LUMI",
        "đặt dịch vụ có cần mật khẩu không": "mật khẩu",
        "đặt đơn xong bao lâu thì chạy": "bao lâu",
        "có tool nào tạo qr không": "QR",
        "hotline zalo hỗ trợ": "Hotline",
    }
    for question, expect in cases.items():
        result = web_knowledge.answer(question)
        assert result and expect.lower() in result["reply"].lower(), question
    # The LUMI answer uses the real configured numbers, not invented ones.
    lumi = web_knowledge.answer("lumi mỗi ngày chat miễn phí mấy lượt")["reply"]
    assert "5 lượt" in lumi


def test_chat_that_is_not_about_the_site_gets_no_site_answer():
    for text in ("thời tiết hôm nay thế nào", "gợi ý việc làm cuối tuần", "hôm nay mình buồn quá"):
        assert web_knowledge.answer(text) is None


def test_what_the_shop_sells_is_one_honest_overview():
    for question in ("dthub bán những gì", "shop này bán gì vậy", "web có dịch vụ nào", "dthub la gi", "kể mình nghe về dthub"):
        found = web_knowledge.retrieve(question)
        assert [fact["title"] for fact in found] == ["DTHub bán những gì"], question
    text = found[0]["text"]
    for part in ("Tăng Hot Liên Quân", "Locket Gold", "TikTok", "VietQR"):
        assert part in text, part


def test_live_prices_closed_services_and_missing_goods(monkeypatch):
    import routes.orders as orders

    base = orders._load_live_checkout_config()
    catalog = {**base, "premium_services": {
        "netflix": {"name": "Netflix", "packages": {"a": {"name": "Gói 1 Tháng", "price": 76500, "cost_price": 41234},
                                                    "b": {"name": "Gói Ẩn", "price": 12345, "active": False}}},
        "chatgpt": {"name": "ChatGPT Plus", "active": False, "packages": {"a": {"name": "1 Tháng", "price": 99000}}}}}
    monkeypatch.setattr(orders, "_load_cart_pricing_config", lambda: catalog)
    monkeypatch.setattr(orders, "_get_resolved_services_enabled", lambda cfg: {})
    closed = set()
    monkeypatch.setattr(orders, "check_service_active", lambda key: (key not in closed, None))
    facts = web_knowledge.all_facts(refresh=True)
    every = " ".join(fact["text"] for fact in facts)
    assert "Gói 1 Tháng 76.500đ" in every and "Netflix từ 76.500đ" in every
    for hidden in ("41234", "41.234", "12.345", "Gói Ẩn", "99.000đ", "ChatGPT"):
        assert hidden not in every, hidden
    assert web_knowledge.retrieve("có acc netflix không")[0]["title"] == "Tài khoản Netflix"
    assert web_knowledge.retrieve("chatgpt giá bao nhiêu") == []

    closed.add("premium")
    text = " ".join(fact["text"] for fact in web_knowledge.all_facts(refresh=True))
    assert "Chợ Premium (đang tạm đóng)" in text and "76.500đ" not in text
    monkeypatch.undo()
    web_knowledge.all_facts(refresh=True)


def test_questions_people_really_type():
    web_knowledge.all_facts(refresh=True)
    cases = {
        "giá locket gold bao nhiêu": "Locket Gold", "gia locket gold bao nhieu": "Locket Gold",
        "thanh toán kiểu gì": "VietQR", "trả tiền bằng momo được không": "VietQR", "bảo hành thế nào": "Bảo hành",
        "liên hệ ai để hỗ trợ": "Hotline", "bị lừa thì sao": "Đánh giá", "đăng ký thế nào": "Tài khoản của tôi",
        "làm cộng tác viên": "Hoa Hồng", "LUMI có mấy loại vũ khí": "Vũ khí", "boss mấy giờ mở": "Boss", "cách chơi pet": "Cách chơi LUMI",
    }
    for question, title in cases.items():
        found = web_knowledge.retrieve(question)
        assert found and title in found[0]["title"], (question, [fact["title"] for fact in found])


def test_accents_and_small_talk_do_not_find_a_page():
    for text in ("yêu cậu nhất", "mai mình thi rồi lo quá", "cậu tên gì", "ăn gì chưa", "lumi ơi hôm nay mình buồn quá", "yêu lumi",
                 "cậu thích gì nhất", "crush không trả lời tin nhắn", "lumi đói không"):
        assert web_knowledge.retrieve(text) == [], text
