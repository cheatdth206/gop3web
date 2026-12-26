"""QA_FULL_REPORT CUST-SEC-02, second pass: endpoints next to the three status APIs of the report.

A stranger who knows (or guesses) an order code must get exactly the answer an unknown code gets:
no package, amount, status or masked phone, and no way to tell that the order exists.
All data is fake.
"""
import re
import secrets

import pytest

import models
from app import app
from order_owner import owner_headers
from utils import now_gmt7

PHONE = "0965003366"
STRANGER = {
    "token": "x" * 32, "zalo": "0900000009", "phone": "0900000009", "zalo_last4": "0009",
    "rating": 5, "comment": "QA nhận xét thử", "reason": "QA lý do thử", "new_target": "qa_new_user",
    "content": "QA nội dung đánh giá đủ hai mươi ký tự",
}
ENDPOINTS = (
    "/api/public/assistant", "/api/order/review", "/api/public/reviews", "/api/public/verified-reviews",
    "/api/reviews/v2", "/api/pay-for-me/create", "/api/public/orders/warranty-claim",
    "/api/order/update-target",
)


@pytest.fixture()
def orders():
    models.init_db()
    tag = secrets.token_hex(3).upper()
    db = models.SessionLocal()
    codes = []
    try:
        for status in ("PENDING", "COMPLETED"):
            code = f"PR{tag}{status[0]}"
            db.add(models.Order(
                order_id=code, service_type="premium", package_name="QA GOI RIENG TU", amount=81234,
                status=status, zalo=PHONE, token=secrets.token_hex(16), created_at=now_gmt7(),
            ))
            codes.append(code)
        db.commit()
    finally:
        db.close()
    yield codes
    db = models.SessionLocal()
    try:
        db.query(models.Order).filter(models.Order.order_id.in_(codes)).delete(synchronize_session=False)
        db.commit()
    finally:
        db.close()


def _answer(client, path, code):
    app_reset = getattr(__import__("app"), "reset_public_review_rate_limit", None)
    if app_reset:
        app_reset()
    r = client.post(path, json={**STRANGER, "order_id": code, "order_code": code, "message": f"đơn #{code}"})
    return r.status_code, r.get_data(as_text=True).replace(code, "CODE")


@pytest.mark.parametrize("path", ENDPOINTS)
def test_stranger_cannot_tell_a_real_order_from_an_unknown_code(orders, path):
    for code in orders:
        unknown = "PR" + secrets.token_hex(3).upper() + code[-1]
        real = _answer(app.test_client(), path, code)
        assert real == _answer(app.test_client(), path, unknown)
        assert "QA GOI RIENG TU" not in real[1] and "81.234" not in real[1]


def test_assistant_answers_the_buyer(orders):
    r = app.test_client().post("/api/public/assistant", json={"message": f"đơn #{orders[1]}"},
                               headers=owner_headers(orders[1]))
    data = r.get_json()
    assert data["intent"] == "order_status" and data["order_summary"]["order_code"] == orders[1]


def test_notification_bell_lists_only_the_callers_own_orders(orders):
    url = "/api/public/notifications?orders=" + ",".join(orders)
    assert app.test_client().get(url).get_json()["order_updates"] == []
    mine = app.test_client().get(url, headers=owner_headers(orders[0])).get_json()["order_updates"]
    assert [u["order_code"] for u in mine] == [orders[0]]


def test_support_conversation_is_not_readable_by_someone_who_knows_the_phone(monkeypatch):
    import services.telegram_admin_bot as admin_bot
    monkeypatch.setattr(admin_bot, "notify_admin_support_ticket", lambda *a, **k: {"ok": False})
    phone = "09" + "".join(secrets.choice("0123456789") for _ in range(8))
    customer, stranger = app.test_client(), app.test_client()
    try:
        code = customer.post("/api/public/support-tickets", json={
            "zalo_phone": phone, "subject": "QA-PRIVATE-SUBJECT", "body": "QA-PRIVATE-BODY"}).get_json()["ticket"]["ticket_code"]

        joined = stranger.post("/api/public/support-tickets", json={"zalo_phone": phone, "body": "QA guess"})
        assert joined.status_code == 201 and "QA-PRIVATE" not in joined.get_data(as_text=True)
        peek = stranger.get(f"/api/public/support-tickets/{code}")
        assert peek.status_code == 404 and "QA-PRIVATE" not in peek.get_data(as_text=True)

        own = customer.get(f"/api/public/support-tickets/{code}")
        assert own.status_code == 200 and "QA-PRIVATE-BODY" in own.get_data(as_text=True)
    finally:
        db = models.SessionLocal()
        try:
            ids = [t.id for t in db.query(models.SupportTicket).filter_by(zalo_phone=phone)]
            db.query(models.SupportMessage).filter(models.SupportMessage.ticket_id.in_(ids)).delete(synchronize_session=False)
            db.query(models.SupportTicket).filter(models.SupportTicket.id.in_(ids)).delete(synchronize_session=False)
            db.commit()
        finally:
            db.close()


def test_review_coupon_cannot_be_claimed_for_someone_elses_order(orders):
    r = app.test_client().post("/api/reviews/reward-submit", json={
        **STRANGER, "order_id": orders[1], "user_id": "qa_fake_account"})
    assert r.status_code == 400 and not re.search(r"REV[0-9A-F]{6}", r.get_data(as_text=True))
    from services.marketing_growth import submit_verified_order_review
    body, status = submit_verified_order_review(
        order_id=orders[1], user_id="qa_fake_account", rating=5, content=STRANGER["content"])
    assert status == 404 and "coupon" not in body
