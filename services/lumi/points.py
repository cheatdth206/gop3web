"""Purchase points: one ledger, one balance, one function that values an order.

How an order becomes points
1. ``order_value`` reads the order as it is stored now and returns what it is worth in VND.
2. ``reconcile_order`` compares that with what the ledger already holds and writes the difference: the
   base credit once (key ``order:<id>:base``), then adjustments that point back to it.

Because every path (bank webhook, staff, history sync) ends in step 2, running it again, late or twice at
the same time cannot credit an order twice. Nothing here writes to orders, wallets or vouchers.
"""
from __future__ import annotations

import hashlib
import logging
import time
from dataclasses import dataclass

from sqlalchemy import func, or_, text, update
from sqlalchemy.exc import DBAPIError, IntegrityError

import models
from models_lumi import LumiLedger, LumiPet, LumiPointCase
from services.lumi import clock, rules, settings as lumi_settings

logger = logging.getLogger("dth.lumi.points")

PAID = frozenset(models._VIP_PAID_STATUSES)
# Paid, but the outcome is open: staff may still retry, finish or refund. Points stay as they are.
UNDECIDED = frozenset({"FAILED", "MANUAL_REVIEW", "WAITING_GIFT_CLAIM"})
ORDER_KINDS = ("order_base", "order_adjust")
SYNC_BATCH = 100


class NotEnoughPoints(Exception):
    pass


class Busy(Exception):
    """The database could not settle a race in time. Safe to try again."""


class Retry(Exception):
    """Raised inside ``run`` when a value read earlier is no longer true."""


# --- Value of an order --------------------------------------------------------------------------------

@dataclass(frozen=True)
class OrderValue:
    state: str  # paid | open | void
    vnd: int
    reason: str


def _refund_total(vouchers) -> int:
    """VND given back for an order. Rewards share the voucher table, so they are left out by origin."""
    total = 0
    for voucher in vouchers:
        code = str(voucher.code or "").upper()
        note = str(voucher.note or "")
        reward = (code.startswith(("RVW", "AFF", "GH")) or note.startswith("[REVIEW_REWARD]")
                  or "hoa hồng giới thiệu" in note or note.startswith("Mã hoàn tiền gia hạn"))
        if reward or str(voucher.status or "").upper() == "REVOKED":
            continue
        issued = voucher.initial_amount if voucher.initial_amount is not None else voucher.amount
        total += max(0, int(issued or 0))
    return total


def order_value(order, vouchers=()) -> OrderValue:
    """The only place that decides how much of an order earns points."""
    status = str(order.status or "").strip().upper()
    cash = int(models.get_order_cash_paid_amount(order) or 0)
    has_payment = bool(order.paid_at or order.bank_trans_id)
    if status in PAID:
        if cash <= 0:
            return OrderValue("void", 0, "Đơn không có tiền mặt (quà tặng, voucher hoặc 0đ)")
        if not has_payment:
            return OrderValue("open", 0, "Chưa có bằng chứng thanh toán")
        refunded = min(cash, _refund_total(vouchers))
        reason = f"Đã hoàn {refunded}đ" if refunded else "Đơn đã thanh toán"
        return OrderValue("paid", cash - refunded, reason)
    if status in UNDECIDED and has_payment:
        refunded = min(cash, _refund_total(vouchers))
        if refunded:
            return OrderValue("paid", cash - refunded, f"Đã hoàn {refunded}đ")
        return OrderValue("open", 0, "Đơn đang chờ xử lý")
    if status in ("PENDING", "WAITING_PAYMENT", "PARTIAL_PAID"):
        return OrderValue("open", 0, "Chưa thanh toán đủ")
    return OrderValue("void", 0, "Đơn đã hủy, hết hạn hoặc hoàn toàn bộ")


def vouchers_by_order(db, order_ids) -> dict[str, list]:
    ids = [str(value) for value in order_ids]
    found: dict[str, list] = {value: [] for value in ids}
    if not ids:
        return found
    voucher = models.RefundVoucher
    for row in db.query(voucher).filter(or_(voucher.order_id.in_(ids), voucher.order_code.in_(ids))):
        found.get(str(row.order_id or row.order_code), []).append(row)
    return found


# --- Balance and ledger -------------------------------------------------------------------------------

def post(db, user_id: str, points: int, *, kind: str, source: str, biz_key: str, ref: str = "",
         spend: bool = False, from_hold: int = 0, **fields) -> LumiLedger:
    """Move the balance and write the entry in the caller's transaction.

    ``from_hold`` releases points that a chat turn had reserved, in the same UPDATE. The condition on the
    row is what stops two devices from spending the same points.
    """
    pet = LumiPet
    conditions = [pet.user_id == user_id]
    if points < 0:
        conditions.append(pet.points_balance - pet.points_held + from_hold >= -points)
    if from_hold:
        conditions.append(pet.points_held >= from_hold)
    values = {"points_balance": pet.points_balance + points, "points_held": pet.points_held - from_hold,
              "version": pet.version + 1}
    if spend:
        values["points_spent"] = pet.points_spent - points
    balance = db.execute(update(pet).where(*conditions).values(**values).returning(pet.points_balance)
                         .execution_options(synchronize_session=False)).scalar()
    if balance is None:
        raise NotEnoughPoints()
    entry = LumiLedger(user_id=user_id, points=points, kind=kind, source=source, biz_key=biz_key, ref=ref,
                       balance_after=balance, created_at=clock.now(), **fields)
    db.add(entry)
    db.flush()
    return entry


def hold(db, user_id: str, points: int) -> bool:
    """Reserve points without spending them."""
    if points <= 0:
        return True
    pet = LumiPet
    return db.execute(
        update(pet).where(pet.user_id == user_id, pet.points_balance - pet.points_held >= points)
        .values(points_held=pet.points_held + points).execution_options(synchronize_session=False)
    ).rowcount == 1


def release(db, user_id: str, points: int) -> None:
    if points > 0:
        pet = LumiPet
        db.execute(update(pet).where(pet.user_id == user_id, pet.points_held >= points)
                   .values(points_held=pet.points_held - points).execution_options(synchronize_session=False))


def run(work, attempts: int = 6):
    """Run ``work(db)`` in its own transaction, again when a concurrent writer got there first.

    ``work`` must read what it needs from ``db`` each time, so a retry sees the winner's result.
    """
    last = None
    for attempt in range(attempts):
        db = lumi_settings.new_session()
        try:
            _take_writer_lock(db)
            result = work(db)
            db.commit()
            return result
        except (DBAPIError, Retry) as exc:
            db.rollback()
            last = exc
            if not isinstance(exc, (IntegrityError, Retry)) and not _is_lock_error(exc):
                raise
            time.sleep(0.02 * (attempt + 1))
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()
    raise Busy() from last


def _take_writer_lock(db) -> None:
    """SQLite: queue behind the other writer now, so what is read next cannot go stale."""
    if db.get_bind().dialect.name != "sqlite":
        return
    try:
        db.execute(text("BEGIN IMMEDIATE"))
    except DBAPIError as exc:
        if "within a transaction" not in str(exc).lower():  # An in-memory database has one connection.
            raise


def _is_lock_error(exc) -> bool:
    message = str(exc).lower()
    return any(part in message for part in ("locked", "deadlock", "serializ", "40001", "40p01"))


# --- Orders -------------------------------------------------------------------------------------------

def owner_of(db, order) -> str:
    """The verified account an order belongs to, by the rule the bots already use to show orders."""
    from services.telegram_order_access import _recipient_for_order

    chat = _recipient_for_order(db, order)
    if not chat:
        return ""
    return db.query(models.AuthUser.id).filter(models.AuthUser.telegram_id == chat).scalar() or ""


@dataclass
class Books:
    """What the ledger holds for one order."""
    base: LumiLedger | None = None
    net: int = 0
    count: int = 0
    case: LumiPointCase | None = None


def read_books(db, order_ids) -> dict[str, Books]:
    books = {str(order_id): Books() for order_id in order_ids}
    if not books:
        return books
    row = LumiLedger
    for entry in db.query(row).filter(row.order_id.in_(books), row.kind.in_(ORDER_KINDS)).populate_existing():
        book = books[entry.order_id]
        book.net += entry.points
        book.count += 1
        if entry.kind == "order_base":
            book.base = entry
    for case in db.query(LumiPointCase).filter(LumiPointCase.order_id.in_(books)).populate_existing():
        books[case.order_id].case = case
    return books


def reconcile_order(db, order, *, user_id: str, conf: dict, source: str, vouchers, book: Books) -> int:
    """Bring the ledger in line with one order. Returns the change in available points."""
    order_id = str(order.order_id)
    value = order_value(order, vouchers)
    if book.base is None:
        if value.state != "paid":
            return 0
        economy = conf["economy"]
        points = rules.order_points(value.vnd, economy["rate"])
        post(db, user_id, points, kind="order_base", source=source, biz_key=f"order:{order_id}:base",
             ref=order_id, order_id=order_id, eligible_vnd=value.vnd, rate=economy["rate"],
             rate_version=economy["rate_version"], note=value.reason)
        return points
    if value.state == "open":
        return 0
    return _adjust(db, order_id, book, value, source)


def _adjust(db, order_id: str, book: Books, value: OrderValue, source: str) -> int:
    base, case = book.base, book.case
    owner = base.user_id  # An order keeps the account it was credited to.
    owed = case.missing if case else 0
    # The rate of the purchase, not of today, and never more than the original credit.
    target = min(int(base.points), rules.order_points(value.vnd, base.rate or 0))
    difference = target - (book.net - owed)
    if difference == 0:
        return 0
    now = clock.now()
    if difference > 0 and owed:
        settled = min(difference, owed)
        case.missing -= settled
        case.waived = min(case.waived, case.missing)
        if case.missing == 0:
            case.status = "collected"
        case.updated_at = now
        difference -= settled
    move = difference
    if difference < 0:
        available = db.query(LumiPet.points_balance - LumiPet.points_held).filter(
            LumiPet.user_id == owner).scalar() or 0
        move = -min(-difference, max(0, int(available)))
        short = move - difference
        if short and case is None:
            db.add(LumiPointCase(user_id=owner, order_id=order_id, missing=short, created_at=now, updated_at=now,
                                 note="Đơn được hoàn sau khi khách đã dùng điểm."))
        elif short:
            case.missing += short
            case.status = "open"
            case.updated_at = now
    db.flush()
    if move:
        try:
            post(db, owner, move, kind="order_adjust", source=source, biz_key=f"order:{order_id}:adj:{book.count}",
                 ref=order_id, order_id=order_id, base_id=base.id, eligible_vnd=value.vnd, rate=base.rate,
                 rate_version=base.rate_version, note=value.reason)
        except NotEnoughPoints:
            raise Retry() from None  # Spent between the read and the write.
    return move


def reconcile_order_id(order_id: str, source: str = "order") -> int:
    """Used after an order commit. Does nothing until its owner has a verified account with a pet."""
    def work(db):
        order = db.get(models.Order, order_id)
        if order is None:
            return 0
        book = read_books(db, [order_id])[order_id]
        user_id = book.base.user_id if book.base else owner_of(db, order)
        if not user_id or not _lock_pet(db, user_id):
            return 0
        return reconcile_order(db, order, user_id=user_id, conf=lumi_settings.load(db), source=source,
                               vouchers=vouchers_by_order(db, [order_id])[order_id], book=book)

    return run(work)


def _lock_pet(db, user_id: str) -> bool:
    """Let changes to one balance queue up. SQLite already queues in ``run``."""
    return db.query(LumiPet.user_id).filter(LumiPet.user_id == user_id).with_for_update().first() is not None


# --- History sync of one account ------------------------------------------------------------------------

def _owned(db, user):
    from services.telegram_order_access import owned_orders_query

    return owned_orders_query(db, user.telegram_id)


def preview_account(db, user) -> dict:
    """Count what a sync would do, without writing."""
    conf = lumi_settings.load(db)
    totals = {"eligible": 0, "recorded": 0, "excluded": 0, "points_to_add": 0}
    cursor = ""
    while True:
        orders = _owned(db, user).filter(models.Order.order_id > cursor).order_by(
            models.Order.order_id).limit(SYNC_BATCH).all()
        if not orders:
            return totals
        ids = [order.order_id for order in orders]
        recorded = {row[0] for row in db.query(LumiLedger.order_id).filter(
            LumiLedger.order_id.in_(ids), LumiLedger.kind == "order_base")}
        vouchers = vouchers_by_order(db, ids)
        for order in orders:
            value = order_value(order, vouchers[order.order_id])
            if order.order_id in recorded:
                totals["recorded"] += 1
            elif value.state == "paid":
                totals["eligible"] += 1
                totals["points_to_add"] += rules.order_points(value.vnd, conf["economy"]["rate"])
            else:
                totals["excluded"] += 1
        cursor = ids[-1]


def sync_account(user_id: str, source: str = "sync", seconds: float = 0) -> dict:
    """Walk the account's orders in committed batches: at least one, then more while ``seconds`` last.

    The position is stored on the pet, so an interrupted run continues where it stopped, and the next
    complete run starts over to pick up later refunds. New orders during the run are credited by their own
    commit; whichever side comes second finds the base entry and adds nothing.
    """
    def work(db):
        user = db.get(models.AuthUser, user_id)
        if user is None or not user.telegram_id or not _lock_pet(db, user_id):
            return 0, True
        pet = db.get(LumiPet, user_id)
        conf = lumi_settings.load(db)
        orders = _owned(db, user).filter(models.Order.order_id > pet.sync_cursor).order_by(
            models.Order.order_id).limit(SYNC_BATCH).all()
        ids = [order.order_id for order in orders]
        vouchers, books = vouchers_by_order(db, ids), read_books(db, ids)
        change = 0
        for order in orders:
            book = books[order.order_id]
            if book.base is None or book.base.user_id == user_id:  # Else it stays with its earlier account.
                change += reconcile_order(db, order, user_id=user_id, conf=conf, source=source,
                                          vouchers=vouchers[order.order_id], book=book)
        finished = len(orders) < SYNC_BATCH
        values = {"sync_cursor": "" if finished else ids[-1]}
        if finished:
            values["synced_at"] = clock.now()
        db.execute(update(LumiPet).where(LumiPet.user_id == user_id).values(**values)
                   .execution_options(synchronize_session=False))
        return change, finished

    started, added = time.monotonic(), 0
    while True:
        change, finished = run(work)
        added += change
        if finished or time.monotonic() - started >= seconds:
            return {"points": added, "finished": finished}


# --- Welcome bonus, shortages ---------------------------------------------------------

def identity_key(telegram_id: str) -> str:
    return hashlib.sha256(f"lumi-bonus:{telegram_id}".encode()).hexdigest()[:40]


def grant_welcome_bonus(db, user, amount: int) -> int:
    """Once per account and once per Telegram identity, so unlinking and linking again earns nothing."""
    now = clock.now()
    taken = db.execute(update(LumiPet).where(LumiPet.user_id == user.id, LumiPet.bonus_at.is_(None))
                       .values(bonus_at=now).execution_options(synchronize_session=False)).rowcount
    key = f"bonus:{identity_key(user.telegram_id)}"
    if taken != 1 or amount <= 0 or db.query(LumiLedger.id).filter(LumiLedger.biz_key == key).first():
        return 0
    post(db, user.id, amount, kind="welcome_bonus", source="verify", biz_key=key, ref=user.id,
         note="Thưởng xác minh Telegram lần đầu")
    return amount


def settle_case(db, case_id: int, *, actor: str, waive: bool) -> dict:
    """Close a shortage: forgive it, or take it from points the customer has now."""
    case = db.get(LumiPointCase, case_id)
    if case is None or case.status != "open" or case.missing <= 0:
        return {"ok": False, "message": "Ca thiếu điểm này đã được xử lý."}
    now = clock.now()
    if waive:
        # ``missing`` stays, so a later sync still knows these points were never taken back.
        changed = db.execute(update(LumiPointCase).where(
            LumiPointCase.id == case_id, LumiPointCase.status == "open", LumiPointCase.missing == case.missing,
        ).values(status="waived", waived=case.missing, updated_at=now)
            .execution_options(synchronize_session=False)).rowcount
        return {"ok": changed == 1, "message": "Đã bỏ qua phần điểm thiếu."}
    book = read_books(db, [case.order_id])[case.order_id]
    base, amount = book.base, case.missing
    changed = db.execute(update(LumiPointCase).where(
        LumiPointCase.id == case_id, LumiPointCase.status == "open", LumiPointCase.missing == amount,
    ).values(status="collected", missing=0, updated_at=now).execution_options(synchronize_session=False)).rowcount
    if changed != 1:
        return {"ok": False, "message": "Ca thiếu điểm này đã được xử lý."}
    post(db, case.user_id, -amount, kind="order_adjust", source="admin", biz_key=f"order:{case.order_id}:adj:{book.count}",
         ref=case.order_id, order_id=case.order_id, base_id=base.id, rate=base.rate, rate_version=base.rate_version,
         actor=actor[:64], note="Thu hồi điểm thiếu của đơn đã hoàn")
    return {"ok": True, "message": f"Đã thu hồi {amount} điểm."}


def audit_balances(db) -> list[dict]:
    """Accounts whose balance is not the sum of their ledger. An empty list means the books agree."""
    sums = dict(db.query(LumiLedger.user_id, func.sum(LumiLedger.points)).group_by(LumiLedger.user_id).all())
    return [{"user_id": user_id, "balance": int(balance), "ledger": int(sums.get(user_id) or 0)}
            for user_id, balance in db.query(LumiPet.user_id, LumiPet.points_balance)
            if int(balance) != int(sums.get(user_id) or 0)]
