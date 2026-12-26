"""What /admin and the staff bot can look up and do. Reading here never changes anything."""
from __future__ import annotations

import hashlib
import hmac
import json
import re
import time

from sqlalchemy import and_, exists, func, or_

import models
from models_lumi import LumiChat, LumiLedger, LumiOutbox, LumiPet, LumiPointCase
from services.auth_session import get_session_secret
from services.lumi import clock, health, links, pets, points, profile, rules, settings as lumi_settings

BATCH_SECONDS = 6
CONFIRM_SECONDS = 15 * 60


class StaffError(ValueError):
    """The message is safe to show to staff."""


# --- Overview ----------------------------------------------------------------------------------------------

def overview(db) -> dict:
    now, day = clock.now(), clock.vn_day()
    conf = lumi_settings.load(db)
    pet = LumiPet
    chats = dict(db.query(LumiChat.status, func.count(LumiChat.id)).filter(
        LumiChat.day == day).group_by(LumiChat.status).all())
    outbox = dict(db.query(LumiOutbox.status, func.count(LumiOutbox.id)).group_by(LumiOutbox.status).all())
    return {
        "pets": db.query(func.count(pet.user_id)).scalar() or 0,
        "pets_active_7d": db.query(func.count(pet.user_id)).filter(
            pet.last_interacted_at >= now - 7 * 86400).scalar() or 0,
        "points_spent": int(db.query(func.coalesce(func.sum(pet.points_spent), 0)).scalar()),
        "points_available": int(db.query(func.coalesce(func.sum(pet.points_balance - pet.points_held), 0)).scalar()),
        "ai_today": chats.get("ai", 0),
        "fallback_today": chats.get("fallback", 0),
        "books_wrong": len(points.audit_balances(db)),
        "cases_open": db.query(func.count(LumiPointCase.id)).filter(LumiPointCase.status == "open").scalar() or 0,
        "messages_waiting": outbox.get("pending", 0) + outbox.get("sending", 0),
        "messages_failed": outbox.get("failed", 0),
        "ai_enabled": conf["ai"]["enabled"],
        "token": lumi_settings.token_status(db, conf["ai"]),
        "ai_health": health.public(health.get(db, health.AI)),
        "draft_health": health.public(health.get(db, health.AI_DRAFT)),
        "points_health": health.public(health.get(db, "points_sync")),
        "switches": {"pet": lumi_settings.pet_enabled(), "points": lumi_settings.points_enabled(),
                     "bots": lumi_settings.bots_enabled()},
        "server_time": now,
    }


# --- Economy preview -----------------------------------------------------------------------------------------

def economy_preview(db, draft: dict) -> dict:
    """What a new rate means, from the orders credited in the last 30 days. Nothing is recalculated."""
    conf = lumi_settings.load(db)
    current = conf["economy"]
    new = lumi_settings.preview_economy(current, draft)
    values = [int(row[0] or 0) for row in db.query(LumiLedger.eligible_vnd).filter(
        LumiLedger.kind == "order_base", LumiLedger.created_at >= clock.now() - 30 * 86400)]
    example = 25_000
    return {
        "example_vnd": example,
        "example_now": rules.order_points(example, current["rate"]),
        "example_new": rules.order_points(example, new["rate"]),
        "orders_30d": len(values),
        "points_30d_now": sum(rules.order_points(value, current["rate"]) for value in values),
        "points_30d_new": sum(rules.order_points(value, new["rate"]) for value in values),
        "rate_changes": new["rate"] != current["rate"],
        "new": new,
    }


# --- Customers and orders ----------------------------------------------------------------------------------------

def find_customers(db, query: str) -> list[models.AuthUser]:
    text = str(query or "").strip().lstrip("#")
    if not 2 <= len(text) <= 120:
        return []
    user = models.AuthUser
    conditions = [user.id == text, user.telegram_id == text, user.email == text.lower()]
    phone = models.normalize_phone(text)
    if phone and len(phone) >= 9:
        conditions.append(user.phone == phone)
    found = db.query(user).filter(or_(*conditions)).limit(10).all()
    order = db.get(models.Order, text.upper())
    if order is not None:
        owner = db.query(LumiLedger.user_id).filter(
            LumiLedger.biz_key == f"order:{order.order_id}:base").scalar() or points.owner_of(db, order)
        if owner and owner not in [row.id for row in found]:
            found.append(db.get(user, owner))
    return found


def customer_card(db, user: models.AuthUser) -> dict:
    pet = db.get(LumiPet, user.id)
    card = {"user_id": user.id, "name": user.display_name, "telegram_id": user.telegram_id or "",
            "verified": bool(user.telegram_id), "has_pet": pet is not None}
    if pet is not None:
        ledger = int(db.query(func.coalesce(func.sum(LumiLedger.points), 0)).filter(
            LumiLedger.user_id == user.id).scalar())
        progress = rules.level_info(pet.exp)
        card.update(nickname=pet.owner_nickname, pet_name=profile.name_of(profile.of(db, user.id)), balance=pet.points_balance, held=pet.points_held,
                    ledger_sum=ledger, books_agree=ledger == pet.points_balance, spent=pet.points_spent,
                    level=progress["level"], title=progress["title"], synced_at=pet.synced_at,
                    last_interacted_at=pet.last_interacted_at)
    return card


def ledger(db, user_id: str = "", order_id: str = "", before: int | None = None, limit: int = 50) -> list[dict]:
    row = LumiLedger
    query = db.query(row)
    if user_id:
        query = query.filter(row.user_id == user_id)
    if order_id:
        query = query.filter(row.order_id == order_id)
    if before:
        query = query.filter(row.id < before)
    return [{"id": entry.id, "user_id": entry.user_id, "points": entry.points, "kind": entry.kind,
             "label": pets.KIND_LABELS.get(entry.kind, entry.kind), "source": entry.source, "ref": entry.ref,
             "order_id": entry.order_id or "", "base_id": entry.base_id, "balance_after": entry.balance_after,
             "eligible_vnd": entry.eligible_vnd, "rate": entry.rate, "rate_version": entry.rate_version,
             "actor": entry.actor, "note": entry.note, "at": entry.created_at}
            for entry in query.order_by(row.id.desc()).limit(limit)]


def explain_order(db, order_id: str) -> dict | None:
    """Why an order has the points it has, in one sentence staff can act on."""
    order = db.get(models.Order, str(order_id or "").strip().lstrip("#").upper())
    if order is None:
        return None
    value = points.order_value(order, points.vouchers_by_order(db, [order.order_id])[order.order_id])
    base = db.query(LumiLedger).filter(LumiLedger.biz_key == f"order:{order.order_id}:base").first()
    recorded = int(db.query(func.coalesce(func.sum(LumiLedger.points), 0)).filter(
        LumiLedger.order_id == order.order_id, LumiLedger.kind.in_(points.ORDER_KINDS)).scalar())
    case = db.query(LumiPointCase).filter(LumiPointCase.order_id == order.order_id).first()
    owner = base.user_id if base else points.owner_of(db, order)
    rate = base.rate if base else lumi_settings.load(db)["economy"]["rate"]
    expected = rules.order_points(value.vnd, rate) if value.state == "paid" else 0
    if value.state == "open":
        why = f"{value.reason}. Điểm giữ nguyên cho tới khi đơn có kết quả."
    elif case and case.missing:
        why = f"Khách đã tiêu trước khi đơn được hoàn, còn thiếu {case.missing} điểm. Xem mục Ca thiếu điểm."
    elif not owner:
        why = "Đơn chưa gắn với tài khoản đã xác minh Telegram, nên chưa cộng điểm cho ai."
    elif base is None and expected and db.get(LumiPet, owner) is None:
        why = "Khách đã xác minh nhưng chưa mở LUMI. Điểm được cộng ở lần mở đầu tiên."
    elif recorded == expected:
        why = "Sổ khớp với đơn hàng."
    else:
        why = "Sổ chưa khớp. Chạy đồng bộ cho khách này để ghi phần chênh lệch."
    return {"order_id": order.order_id, "status": order.status, "eligible_vnd": value.vnd, "reason": value.reason,
            "owner": owner, "rate": rate, "rate_version": base.rate_version if base else None,
            "expected": expected, "recorded": recorded, "why": why}


def open_cases(db, limit: int = 50) -> list[dict]:
    return [{"id": case.id, "user_id": case.user_id, "order_id": case.order_id, "missing": case.missing,
             "note": case.note, "at": case.created_at}
            for case in db.query(LumiPointCase).filter(LumiPointCase.status == "open").order_by(
                LumiPointCase.id.desc()).limit(limit)]


# --- History sync ------------------------------------------------------------------------------------------------

def unlinked_orders(db) -> int:
    """Paid orders that belong to nobody with a verified Telegram identity."""
    order, user = models.Order, models.AuthUser
    linked = exists().where(user.telegram_id.isnot(None), or_(
        user.id == order.user_id,
        and_(or_(order.user_id.is_(None), order.user_id == ""), user.telegram_id == order.telegram_chat_id)))
    return db.query(func.count(order.order_id)).filter(order.status.in_(points.PAID), ~linked).scalar() or 0


def _accounts_after(db, scope: str, cursor: str, limit: int = 200) -> list[str]:
    """A sync writes only to accounts that opened LUMI. The others are counted at their first opening."""
    if scope != "all":
        return [scope] if not cursor and db.get(LumiPet, scope) is not None else []
    return [row[0] for row in db.query(LumiPet.user_id).join(
        models.AuthUser, models.AuthUser.id == LumiPet.user_id).filter(
        models.AuthUser.telegram_id.isnot(None), LumiPet.user_id > cursor).order_by(LumiPet.user_id).limit(limit)]


def _signature(scope: str, issued: int) -> str:
    return hmac.new(get_session_secret(), f"lumi-sync:{scope}:{issued}".encode(), hashlib.sha256).hexdigest()[:40]


def _check_scope(db, scope) -> str:
    if scope != "all" and (not isinstance(scope, str) or db.get(LumiPet, scope) is None):
        raise StaffError("Khách này chưa có LUMI nên chưa cần đồng bộ.")
    return scope


def preview_sync(db, scope, cursor: str = "") -> dict:
    """Count one slice without writing. The last slice carries the confirmation for ``run_sync``."""
    scope = _check_scope(db, scope)
    totals = {"accounts": 0, "eligible": 0, "recorded": 0, "excluded": 0, "points_to_add": 0}
    started = time.monotonic()
    accounts = _accounts_after(db, scope, cursor)
    done = 0
    for user_id in accounts:
        user = db.get(models.AuthUser, user_id)
        if user.telegram_id:
            for name, amount in points.preview_account(db, user).items():
                totals[name] += amount
        totals["accounts"] += 1
        done += 1
        cursor = user_id
        if time.monotonic() - started > BATCH_SECONDS:
            break
    finished = done == len(accounts) and (scope != "all" or len(accounts) < 200)
    result = {**totals, "cursor": cursor, "finished": finished}
    if finished:
        issued = clock.now()
        result.update(unlinked=unlinked_orders(db), confirm=f"{issued}.{_signature(scope, issued)}")
    return result


def run_sync(scope, confirm, cursor: str = "") -> dict:
    """Write what the preview announced, one slice per call. Safe to repeat and to resume."""
    issued, _, signature = str(confirm or "").partition(".")
    valid = issued.isdigit() and hmac.compare_digest(signature, _signature(str(scope), int(issued)))
    if not valid or not 0 <= clock.now() - int(issued) <= CONFIRM_SECONDS:
        raise StaffError("Hãy xem trước lại rồi xác nhận. Bản xem trước chỉ có hiệu lực 15 phút.")
    with lumi_settings.new_session() as db:
        accounts = _accounts_after(db, _check_scope(db, scope), cursor)
    started, added, done, finished = time.monotonic(), 0, 0, True
    for user_id in accounts:
        result = links.continue_sync(user_id)
        added += result["points"]
        if not result["finished"]:
            finished = False  # The account remembers its position; ask for it again.
            break
        done += 1
        cursor = user_id
        if time.monotonic() - started > BATCH_SECONDS:
            break
    finished = finished and done == len(accounts) and (scope != "all" or len(accounts) < 200)
    return {"accounts": done, "points": added, "cursor": cursor, "finished": finished}


# --- Corrections -------------------------------------------------------------------------------------------------

def adjust(user_id, amount, reason, op_key, actor: str) -> dict:
    """Add or take points by hand, with a reason, once per operation key."""
    if isinstance(amount, bool) or not isinstance(amount, int) or not 1 <= abs(amount) <= 100_000:
        raise StaffError("Số điểm phải là số nguyên khác 0, tối đa 100.000.")
    reason = re.sub(r"\s+", " ", str(reason or "")).strip()
    if not 5 <= len(reason) <= 200:
        raise StaffError("Nhập lý do từ 5 đến 200 ký tự.")
    if not isinstance(op_key, str) or not pets.OP_KEY.fullmatch(op_key):
        raise StaffError("Thiếu mã thao tác. Tải lại trang rồi thử lại.")
    digest = hashlib.sha256(json.dumps([user_id, amount, reason]).encode()).hexdigest()[:24]

    def work(db):
        if db.get(LumiPet, str(user_id or "")) is None:
            raise StaffError("Khách này chưa mở LUMI nên chưa có ví điểm.")
        earlier = db.query(LumiLedger).filter(LumiLedger.biz_key == f"staff:{op_key}").first()
        if earlier is not None:
            if earlier.ref != digest:
                raise StaffError("Mã thao tác đã dùng cho lần điều chỉnh khác.")
            return {"balance": earlier.balance_after, "replayed": True}
        try:
            entry = points.post(db, user_id, amount, kind="staff_adjust", source="admin", biz_key=f"staff:{op_key}",
                                ref=digest, actor=actor[:64], note=reason)
        except points.NotEnoughPoints:
            raise StaffError("Khách không còn đủ điểm khả dụng để trừ.") from None
        return {"balance": entry.balance_after, "replayed": False}

    return points.run(work)
