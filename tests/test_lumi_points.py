"""LUMI: crediting orders, refunds, sync, books. Test ids refer to the acceptance matrix (T02, T03)."""
import threading

import pytest

import models
from lumi_helpers import *  # noqa: F401,F403
from lumi_helpers import add_order, add_user
from models_lumi import LumiLedger, LumiPet, LumiPointCase
from services.lumi import links, points, settings as lumi_settings, staff


def balance(user):
    with lumi_settings.new_session() as db:
        return db.get(LumiPet, user.id).points_balance


def books_agree():
    with lumi_settings.new_session() as db:
        return points.audit_balances(db) == []


@pytest.fixture
def user(lumi_db, now, telegram):
    return add_user(lumi_db())


def test_verifying_creates_one_pet_with_one_bonus(lumi_db, user):
    for _ in range(3):
        links.open_pet(user.id)
    with lumi_settings.new_session() as db:
        assert db.query(LumiPet).count() == 1
        assert [(row.kind, row.points) for row in db.query(LumiLedger)] == [("welcome_bonus", 10)]


def test_order_is_credited_once_by_whole_thousands(lumi_db, user):
    db = lumi_db()
    order = add_order(db, "MXH0001", 25_900, user=user)
    assert balance(user) == 10 + 50
    for status in ("PROCESSING", "COMPLETED"):
        order.status = status
        db.commit()
    points.sync_account(user.id)
    points.reconcile_order_id("MXH0001")
    assert balance(user) == 60
    with lumi_settings.new_session() as fresh:
        entry = fresh.query(LumiLedger).filter_by(kind="order_base").one()
        assert (entry.eligible_vnd, entry.rate, entry.rate_version, entry.balance_after) == (25_900, 2, 1, 60)
    assert books_agree()


def test_unpaid_gift_and_failed_orders_earn_nothing(lumi_db, user):
    db = lumi_db()
    add_order(db, "MXH0002", status="PENDING", paid=False, user=user)
    add_order(db, "MXH0003", user=user, extra={"cash_paid_amount": 0})
    add_order(db, "GC0004", user=user, extra={"is_giftcode": True})
    add_order(db, "MXH0005", status="MANUAL_REVIEW", user=user)
    add_order(db, "MXH0006", paid=False, user=user)
    points.sync_account(user.id)
    assert balance(user) == 10


def test_voucher_part_of_the_price_earns_nothing(lumi_db, user):
    add_order(lumi_db(), "MXH0007", 40_000, user=user, extra={"cash_paid_amount": 15_000, "voucher_used_amount": 25_000})
    assert balance(user) == 10 + 30


def test_partial_then_full_refund_follow_what_is_left(lumi_db, user):
    db = lumi_db()
    order = add_order(db, "MXH0008", 50_000, user=user)
    assert balance(user) == 110
    db.add(models.RefundVoucher(code="RFQA1", amount=20_000, initial_amount=20_000, order_id="MXH0008", note="Hoàn tiền từ đơn MXH0008"))
    db.commit()
    assert balance(user) == 10 + 60
    order.status = "REFUNDED"
    db.commit()
    assert balance(user) == 10
    with lumi_settings.new_session() as fresh:
        base = fresh.query(LumiLedger).filter_by(kind="order_base").one()
        changes = fresh.query(LumiLedger).filter_by(kind="order_adjust").order_by(LumiLedger.id).all()
        assert [(row.points, row.base_id) for row in changes] == [(-40, base.id), (-60, base.id)]
    order.status = "COMPLETED"  # Staff take the cancellation back; the partial refund still stands.
    db.commit()
    assert balance(user) == 70
    assert books_agree()


def test_reward_vouchers_are_not_refunds(lumi_db, user):
    db = lumi_db()
    add_order(db, "MXH0009", 50_000, user=user)
    for code, note in (("RVW1", "[REVIEW_REWARD]"), ("GH1", "Mã hoàn tiền gia hạn"), ("AFF1", "")):
        db.add(models.RefundVoucher(code=code, amount=5_000, initial_amount=5_000, order_id="MXH0009", note=note))
    db.commit()
    assert balance(user) == 110


def test_refund_after_spending_opens_a_case_and_never_a_debt(lumi_db, user):
    db = lumi_db()
    order = add_order(db, "MXH0010", 25_000, user=user)
    points.run(lambda s: points.post(s, user.id, -45, kind="purchase", source="shop", biz_key="qa:1", spend=True))
    order.status = "CANCELLED"
    db.commit()
    assert balance(user) == 0
    with lumi_settings.new_session() as fresh:
        case = fresh.query(LumiPointCase).one()
        assert (case.missing, case.status) == (35, "open")
    points.sync_account(user.id)
    points.reconcile_order_id("MXH0010")
    with lumi_settings.new_session() as fresh:
        assert fresh.query(LumiPointCase).one().missing == 35
    # Paid again: the shortage goes first, then points come back.
    order.status = "PAID"
    db.commit()
    assert balance(user) == 15
    with lumi_settings.new_session() as fresh:
        assert (fresh.query(LumiPointCase).one().missing, fresh.query(LumiPointCase).one().status) == (0, "collected")
    assert books_agree()


def test_case_can_be_waived_or_collected_once(lumi_db, user):
    db = lumi_db()
    order = add_order(db, "MXH0011", 25_000, user=user)
    points.run(lambda s: points.post(s, user.id, -60, kind="purchase", source="shop", biz_key="qa:2", spend=True))
    order.status = "CANCELLED"
    db.commit()
    with lumi_settings.new_session() as fresh:
        case_id = fresh.query(LumiPointCase.id).scalar()
    with pytest.raises(points.NotEnoughPoints):
        points.run(lambda s: points.settle_case(s, case_id, actor="qa", waive=False))
    staff.adjust(user.id, 80, "Bù điểm sự kiện", "a" * 32, "qa")
    assert points.run(lambda s: points.settle_case(s, case_id, actor="qa", waive=False))["ok"]
    assert not points.run(lambda s: points.settle_case(s, case_id, actor="qa", waive=False))["ok"]
    assert balance(user) == 30
    points.sync_account(user.id)
    assert balance(user) == 30
    assert books_agree()


def test_waived_shortage_stays_closed(lumi_db, user):
    db = lumi_db()
    order = add_order(db, "MXH0012", 25_000, user=user)
    points.run(lambda s: points.post(s, user.id, -60, kind="purchase", source="shop", biz_key="qa:3", spend=True))
    order.status = "CANCELLED"
    db.commit()
    with lumi_settings.new_session() as fresh:
        case_id = fresh.query(LumiPointCase.id).scalar()
    points.run(lambda s: points.settle_case(s, case_id, actor="qa", waive=True))
    points.sync_account(user.id)
    with lumi_settings.new_session() as fresh:
        assert fresh.query(LumiPointCase).one().status == "waived"
        assert staff.open_cases(fresh) == []
    assert balance(user) == 0


def test_new_rate_leaves_history_alone(lumi_db, user):
    db = lumi_db()
    order = add_order(db, "MXH0013", 10_000, user=user)
    with lumi_settings.new_session() as fresh:
        lumi_settings.save(fresh, "economy", {"rate": 5}, 0)
        fresh.commit()
    points.sync_account(user.id)
    assert balance(user) == 30
    add_order(db, "MXH0014", 10_000, user=user)
    assert balance(user) == 80
    db.add(models.RefundVoucher(code="RFQA2", amount=5_000, initial_amount=5_000, order_id="MXH0013", note="Hoàn tiền"))
    db.commit()
    assert balance(user) == 70  # 5 x the old rate of 2, not 5 x 5
    assert order is not None and books_agree()


def test_history_before_linking_is_synced_in_resumable_batches(lumi_db, now, telegram, monkeypatch):
    db = lumi_db()
    monkeypatch.setattr(points, "SYNC_BATCH", 4)
    for index in range(10):
        add_order(db, f"MXH1{index:03}", 1_000, chat="777")
    add_order(db, "MXH1900", 1_000, chat="888")
    user = models.AuthUser(id="usr_sync", provider="telegram", external_id="777", telegram_id="777", display_name="Bình")
    real, stopped = links.continue_sync, []
    monkeypatch.setattr(links, "continue_sync", lambda *a, **k: stopped.append(a))  # The process dies here.
    db.add(user)
    db.commit()
    assert balance(user) == 10 + 4 * 2
    card = telegram.of("sendMessage")[-1]
    assert "18 điểm" in card["text"] and "Đang cộng tiếp" in card["text"]
    real("usr_sync")
    assert balance(user) == 30
    card = telegram.of("editMessageText")[-1]
    assert "20 điểm" in card["text"] and "Đang cộng tiếp" not in card["text"]
    assert len(telegram.of("sendMessage")) == 1
    assert points.sync_account("usr_sync", seconds=5) == {"points": 0, "finished": True}


def test_preview_counts_without_writing_and_confirms_the_scope(lumi_db, user, monkeypatch):
    db = lumi_db()
    monkeypatch.setenv("FEATURE_LUMI_POINTS", "0")
    add_order(db, "MXH2001", 10_000, user=user)
    add_order(db, "MXH2002", 10_000, status="CANCELLED", user=user)
    add_order(db, "MXH2003", 10_000, chat="999")
    monkeypatch.setenv("FEATURE_LUMI_POINTS", "1")
    before = balance(user)
    with lumi_settings.new_session() as fresh:
        preview = staff.preview_sync(fresh, "all")
    assert balance(user) == before
    assert (preview["eligible"], preview["excluded"], preview["points_to_add"], preview["unlinked"]) == (1, 1, 20, 1)
    with pytest.raises(staff.StaffError):
        staff.run_sync(user.id, preview["confirm"])  # Confirmed for everybody, not for this customer.
    assert staff.run_sync("all", preview["confirm"])["points"] == 20
    assert staff.run_sync("all", preview["confirm"])["points"] == 0
    assert balance(user) == before + 20


def test_same_order_from_many_places_at_once(lumi_db, user, monkeypatch):
    """T03: bank webhook, staff approval and history sync race for one order."""
    monkeypatch.setenv("FEATURE_LUMI_POINTS", "0")
    add_order(lumi_db(), "MXH3001", 25_000, user=user)
    monkeypatch.setenv("FEATURE_LUMI_POINTS", "1")
    barrier, errors = threading.Barrier(8), []

    def work(index):
        try:
            barrier.wait()
            points.sync_account(user.id) if index % 2 else points.reconcile_order_id("MXH3001", source=f"t{index}")
        except Exception as exc:
            errors.append(exc)

    threads = [threading.Thread(target=work, args=(index,)) for index in range(8)]
    [thread.start() for thread in threads]
    [thread.join() for thread in threads]
    assert errors == []
    assert balance(user) == 60
    assert books_agree()


def test_first_opening_from_many_devices_at_once(lumi_db, user):
    """T03: one pet and one bonus however many verifications arrive together."""
    with lumi_settings.new_session() as db:
        db.query(LumiLedger).delete()
        db.query(LumiPet).delete()
        db.commit()
    barrier, errors = threading.Barrier(6), []

    def work():
        try:
            barrier.wait()
            links.open_pet(user.id, announce=True)
        except Exception as exc:
            errors.append(exc)

    threads = [threading.Thread(target=work) for _ in range(6)]
    [thread.start() for thread in threads]
    [thread.join() for thread in threads]
    assert errors == []
    with lumi_settings.new_session() as db:
        assert db.query(LumiPet).count() == 1
        assert db.query(LumiLedger).filter_by(kind="welcome_bonus").count() == 1


def test_order_survives_a_broken_pet(lumi_db, user, monkeypatch):
    monkeypatch.setattr(points, "reconcile_order_id", lambda *a, **k: 1 / 0)
    order = add_order(lumi_db(), "MXH4001", user=user)
    assert models.SessionLocal().get(models.Order, "MXH4001").status == order.status == "PAID"


def test_savepoints_and_rollbacks_do_not_credit(lumi_db, user):
    db = lumi_db()
    db.add(models.Order(order_id="MXH5001", token="qa-token-5001", service_type="mxh", amount=9_000, status="PENDING", user_id=user.id, zalo="0900000000"))
    db.commit()
    order = db.get(models.Order, "MXH5001")
    with db.begin_nested():
        order.status, order.paid_at = "PAID", models.now_gmt7()
    assert balance(user) == 10
    db.rollback()
    assert balance(user) == 10
    order = db.get(models.Order, "MXH5001")
    order.status, order.paid_at = "PAID", models.now_gmt7()
    db.commit()
    assert balance(user) == 28


def test_switched_off_means_no_trace(lumi_db, now, telegram, monkeypatch):
    monkeypatch.setenv("FEATURE_LUMI_PET", "0")
    db = lumi_db()
    user = add_user(db, "12345678")
    add_order(db, "MXH6001", user=user)
    with lumi_settings.new_session() as fresh:
        assert fresh.query(LumiPet).count() == fresh.query(LumiLedger).count() == 0
    assert telegram.calls == []


def test_staff_adjustment_needs_reason_and_is_written_once(lumi_db, user):
    with pytest.raises(staff.StaffError):
        staff.adjust(user.id, 5, "x", "b" * 32, "qa")
    first = staff.adjust(user.id, 5, "Tặng sinh nhật", "b" * 32, "qa")
    assert staff.adjust(user.id, 5, "Tặng sinh nhật", "b" * 32, "qa") == {**first, "replayed": True}
    with pytest.raises(staff.StaffError):
        staff.adjust(user.id, 50, "Tặng sinh nhật", "b" * 32, "qa")
    with pytest.raises(staff.StaffError):
        staff.adjust(user.id, -500, "Trừ quá số dư", "c" * 32, "qa")
    assert balance(user) == 15 and books_agree()
