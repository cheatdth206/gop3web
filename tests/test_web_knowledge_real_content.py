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
