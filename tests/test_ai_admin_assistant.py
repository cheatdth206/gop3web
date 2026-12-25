"""Read-only Admin Telegram AI: tests use synthetic orders and no live APIs."""
import datetime as dt
import os
import secrets

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

import models
from services import ai_admin_assistant as assistant

PHONE = "0900000001"
OTHER = "0900000002"


@pytest.fixture
def demo_db(monkeypatch, tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'ai-admin.sqlite'}")
    models.Order.__table__.create(engine)
    models.UnmatchedTransaction.__table__.create(engine)
    factory = sessionmaker(bind=engine)
    fixed = dt.datetime(2026, 12, 24, 15, 0, tzinfo=models.VN_TZ)
    monkeypatch.setattr(models, "now_gmt7", lambda: fixed)
    monkeypatch.setattr(models, "SessionLocal", factory)
    session = factory()

    def order(oid, name, phone, status="COMPLETED", amount=100_000, minutes=15,
              cost=40_000, service="premium", paid=True):
        when = fixed - dt.timedelta(minutes=minutes)
        return models.Order(
            order_id=oid, package_name=name, service_type=service, zalo=phone,
            status=status, amount=amount, cost_amount=cost, token=secrets.token_hex(12),
            target="SENSITIVE_TARGET", raw_code="SENSITIVE_DELIVERY",
            created_at=when, paid_at=when if paid else None,
        )

    session.add_all([
        order("PRTEST0001", "Spotify Premium <b>1 tháng</b>", PHONE),
        order("PRTEST0002", "YouTube Premium", "+84900000001", "PROCESSING", minutes=55),
        order("PRTEST0003", "Đơn KHÁC", OTHER),
        order("PRTEST0004", "Đơn chưa trả tiền", PHONE, "PENDING", paid=False),
        order("PRTEST0005", "Đơn lỗi đã thanh toán", PHONE, "FAILED", minutes=60),
        order("PRTEST0006", "Đơn hết hạn", PHONE, "EXPIRED", paid=False),
        order("PRTEST0007", "Nạp ví", PHONE, service="topup"),
        order("PRTEST0008", "Giá vốn chưa rõ", OTHER, cost=0, service="premium"),
        models.UnmatchedTransaction(trans_id="SYNTHETICBANK", amount=10000, status="PENDING"),
    ])
    session.commit()
    session.close()
    yield factory, order
    engine.dispose()


def test_customer_history_exact_phone_and_privacy(demo_db, monkeypatch):
    monkeypatch.setattr(assistant, "_intent_from_model", lambda _: pytest.fail("phone sent to model"))
    reply = assistant.answer_admin_question("Khách Zalo +84 900 000 001 đã mua gì?")
    assert "Spotify Premium &lt;b&gt;1 tháng&lt;/b&gt;" in reply
    assert "YouTube Premium" in reply and "Đang xử lý" in reply
    assert "Đơn lỗi đã thanh toán" in reply
    assert "Tìm thấy <b>3</b>" in reply
    for forbidden in (PHONE, OTHER, "Đơn KHÁC", "Đơn chưa trả tiền", "Đơn hết hạn",
                      "Nạp ví", "SENSITIVE_TARGET", "SENSITIVE_DELIVERY", "SYNTHETICBANK"):
        assert forbidden not in reply
    assert "Không tìm thấy" in assistant.answer_admin_question("Zalo 0900000099.")
    assert "đầy đủ" in assistant.answer_admin_question("zalo 09000")
    assert "từng số" in assistant.answer_admin_question(f"zalo {PHONE} {OTHER}")


def test_customer_history_pages(demo_db):
    factory, order = demo_db
    with factory() as db:
        db.add_all([order(f"PRPAGE{i:04}", f"Gói {i}", PHONE, minutes=100+i) for i in range(11)])
        db.commit()
    first = assistant.answer_admin_question(f"zalo {PHONE}")
    second = assistant.answer_admin_question(f"zalo {PHONE} trang 2")
    assert "trang 1/2" in first and "trang 2/2" in second
    assert "PRTEST0001" in first and "PRTEST0001" not in second
    assert "PRPAGE0010" in second
    assert "Chỉ có 2 trang" in assistant.answer_admin_question(f"zalo {PHONE} trang 4")


def test_finance_matches_existing_profit_formula(demo_db):
    factory, _ = demo_db
    with factory() as db:
        summary = models.get_profit_summary(db, cfg={})["today"]
    reply = assistant.answer_admin_question("Hôm nay lợi nhuận bao nhiêu?", cfg={})
    assert assistant._money(summary["cash_revenue"]) in reply
    assert assistant._money(summary["profit"]) in reply
    assert "chưa xác minh giá vốn" in reply
    assert "Tháng này" in assistant.answer_admin_question("Doanh thu tháng này", cfg={})
    assert "Hiện hỗ trợ lợi nhuận" in assistant.answer_admin_question("Lãi ngày 23/12", cfg={})


def test_late_overview_and_unmatched(demo_db):
    assert "PRTEST0002" in assistant.answer_admin_question("Đơn nào đang bị kẹt?")
    assert "PRTEST0005" in assistant.answer_admin_question("Đơn nào đang bị kẹt?")
    assert "PRTEST0001" not in assistant.answer_admin_question("Đơn nào đang bị kẹt?")
    assert "Tổng: <b>8</b>" in assistant.answer_admin_question("Tổng quan đơn hàng hôm nay")
    assert "<b>1</b> giao dịch chưa khớp" in assistant.answer_admin_question("Giao dịch chưa khớp?")


def test_private_admin_only_and_existing_commands_not_intercepted(monkeypatch):
    calls = []
    monkeypatch.setattr(assistant, "answer_admin_question", lambda *a, **kw: calls.append("queried") or "answer")
    sent = []
    def send(*args):
        sent.append(args)
        return {"ok": True}
    auth = lambda val, cfg: str(val) in {"10", "20"}
    def message(text, sender, chat_id, chat_type="private"):
        return {"text": text, "from": {"id": sender}, "chat": {"id": chat_id, "type": chat_type}}
    for msg in (message(f"/ai zalo {PHONE}", 11, 11), message("/ai doanh thu", 10, 20),
                message("/ai doanh thu", 10, 10, "group")):
        res = assistant.handle_admin_ai_message(msg, {}, is_admin=auth, send_message=send)
        assert res["handled"] and not res["is_admin"]
    assert calls == [] and sent == []
    assert assistant.handle_admin_ai_message(message("/tim PRTEST0001", 10, 10), {}, is_admin=auth, send_message=send) is None
    assert assistant.handle_admin_ai_message(message("/ai", 10, 10), {}, is_admin=auth, send_message=send)["ok"]
    assert calls == ["queried"] and sent == [(10, "answer")]


def test_ai_can_only_select_read_intent_and_never_sees_raw_pii(demo_db, monkeypatch):
    from services import ai_common
    monkeypatch.setattr(ai_common, "get_ai_provider_config", lambda: {"provider": "openai", "api_key": "fake", "model": "fake"})
    seen = []
    def fake(**kw):
        seen.append(kw["messages"][0]["content"])
        return {"intent": "finance", "reply": "FAKE NUMBER 99999", "sql": "DROP TABLE orders"}
    monkeypatch.setattr(ai_common, "call_llm_structured_json", fake)
    reply = assistant.answer_admin_question("Hôm nay shop bỏ túi được bao nhiêu Nguyễn", cfg={})
    assert "Tài chính" in reply and "FAKE NUMBER" not in reply
    assert len(seen) == 1 and "nguyen" not in seen[0]
    assert "chỉ đọc" in assistant.answer_admin_question(f"Xóa đơn khách {PHONE}")
    assert len(seen) == 1
    monkeypatch.setattr(ai_common, "call_llm_structured_json", lambda **kw: {"intent": "DROP TABLE orders"})
    assert "Trợ lý AI DTHub" in assistant.answer_admin_question("Shop bỏ túi được bao nhiêu?", cfg={})


def test_actual_admin_bot_entry_point(demo_db, monkeypatch):
    from services import telegram_admin_bot as bot
    from services import telegram_admin_broadcast_commands as broadcast
    monkeypatch.setattr(broadcast, "is_broadcast_command_or_state", lambda *a, **kw: False)
    monkeypatch.setattr(bot, "_is_admin", lambda v, cfg=None: str(v) == "10")
    sent = []
    monkeypatch.setattr(bot, "tg_send_message", lambda chat, text, **kw: sent.append((chat, text)) or {"ok": True})
    msg = {"text": f"/ai zalo {PHONE}", "from": {"id": 10}, "chat": {"id": 10, "type": "private"}}
    assert bot.process_telegram_message(msg, cfg={})["ok"]
    assert sent[0][0] == 10 and "Spotify Premium" in sent[0][1]
    msg["chat"]["type"] = "group"  # Admin data is served in the admin's private chat only.
    assert bot.process_telegram_message(msg, cfg={})["handled"] is False
    assert len(sent) == 1
    msg["chat"]["type"] = "private"
    msg["text"] = "/stats"
    monkeypatch.setattr(bot, "_render_dash_screen", lambda: ("existing stats", {}))
    assert bot.process_telegram_message(msg, cfg={})["handled"]
    assert sent[-1][1] == "existing stats"


def test_disable_switch_and_missing_ai_key(monkeypatch, demo_db):
    from services import ai_common
    monkeypatch.setattr(ai_common, "get_ai_provider_config", lambda: {"provider": "local_fallback", "api_key": ""})
    assert "Trợ lý AI DTHub" in assistant.answer_admin_question("Shop bỏ túi được bao nhiêu?", cfg={})
    assert "Tài chính" in assistant.answer_admin_question("Doanh thu hôm nay", cfg={})
    monkeypatch.setenv("DTH_ADMIN_AI_ENABLED", "false")
    msg = {"text": f"/ai zalo {PHONE}", "from": {"id": 10}, "chat": {"id": 10, "type": "private"}}
    sent = []
    monkeypatch.setattr(assistant, "answer_admin_question", lambda *a, **kw: pytest.fail("disabled assistant queried DB"))
    assert assistant.handle_admin_ai_message(msg, {}, is_admin=lambda *a: True,
                                             send_message=lambda c, t: sent.append(t) or {"ok": True})["ok"]
    assert "đang tắt" in sent[0]
    msg["text"] = PHONE
    assert assistant.handle_admin_ai_message(msg, {}, is_admin=lambda *a: True,
                                             send_message=lambda *a: pytest.fail("disabled bare number intercepted")) is None


def test_model_timeout_does_not_break_supported_queries(demo_db, monkeypatch):
    from services import ai_common
    monkeypatch.setattr(ai_common, "get_ai_provider_config", lambda: {"provider": "gemini", "api_key": "fake", "model": "fake"})
    def timeout(**kwargs):
        raise TimeoutError("synthetic provider failure")
    monkeypatch.setattr(ai_common, "call_llm_structured_json", timeout)
    assert "Trợ lý AI DTHub" in assistant.answer_admin_question("Shop bỏ túi được bao nhiêu?", cfg={})
    assert "Spotify Premium" in assistant.answer_admin_question(f"Zalo {PHONE}", cfg={})

def test_compact_mobile_cards_keep_amount_status_time_and_order_id(demo_db):
    factory, order = demo_db
    with factory() as db:
        db.add(order("PRCARD0001", "Share Vip S2 ~ ghi chú marketing rất dài " + "abc " * 25,
                     PHONE, status="PROCESSING", amount=120000))
        db.commit()
    reply = assistant.answer_admin_question(f"/ai zalo {PHONE}".split(" ", 1)[1], cfg={})
    assert "<b>LỊCH SỬ MUA HÀNG</b>" in reply
    assert "Share Vip S2" in reply and "ghi chú marketing" not in reply
    assert "💰 Giá trị: <b>120.000đ</b>" in reply
    assert "🟡 Đang xử lý" in reply
    assert "🕒 24/12/2026 · 14:45" in reply
    assert "<code>PRCARD0001</code>" in reply
    assert "Tên gói dài được rút gọn" in reply
    assert "không nhất thiết là tiền thực thu" in reply
    assert reply.count("<blockquote>") == reply.count("</blockquote>") == 4
    assert PHONE not in reply
    from services.telegram_bot import truncate_telegram_html
    rendered = truncate_telegram_html(reply, max_len=4096)
    assert rendered.count("<blockquote>") == rendered.count("</blockquote>") == 4
    assert "PRCARD0001" in rendered and "PRTEST0001" in rendered


def test_eight_long_packages_do_not_truncate_order_data(demo_db):
    factory, order = demo_db
    with factory() as db:
        db.add_all([order(f"PRLONG{i:04}", "<& test &> " * 19, PHONE, minutes=i)
                    for i in range(8)])
        db.commit()
    reply = assistant.answer_admin_question(f"zalo {PHONE}", cfg={})
    from services.telegram_bot import truncate_telegram_html
    rendered = truncate_telegram_html(reply, max_len=4096)
    for i in range(8):
        assert f"PRLONG{i:04}" in rendered
    assert rendered.count("<blockquote>") == rendered.count("</blockquote>") == 8
    assert "trang 1/2" in rendered
    assert "trang 2" in rendered
    assert "<& test &>" not in rendered
    assert PHONE not in rendered
