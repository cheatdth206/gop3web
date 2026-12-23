"""Canonical reseller tier and non-loss pricing policy for DTHub web and Telegram."""
from __future__ import annotations

from decimal import Decimal, InvalidOperation, ROUND_CEILING

TIERS = (
    {"key": "LOYAL", "name": "Thành viên Thân thiết", "spent": 100_000, "deposit": None, "locket": 5, "premium": 3, "mxh": 3},
    {"key": "CTV", "name": "Cộng Tác Viên", "spent": 500_000, "deposit": 300_000, "locket": 25, "premium": 12, "mxh": 10},
    {"key": "SILVER", "name": "Đại Lý Bạc", "spent": 2_000_000, "deposit": 1_000_000, "locket": 33, "premium": 18, "mxh": 15},
    {"key": "MASTER", "name": "Đại Lý Tổng", "spent": 5_000_000, "deposit": 3_000_000, "locket": 40, "premium": 22, "mxh": 20},
)
GROUPS = ("locket", "premium", "mxh")


def enabled(cfg):
    # A config value cannot disable the server-side pricing floor.
    return True


def tier_for_metrics(spent=0, largest_deposit=0):
    spent = max(0, int(spent or 0))
    largest_deposit = max(0, int(largest_deposit or 0))
    matched = None
    next_tier = None
    for tier in TIERS:
        if spent >= tier["spent"] or (tier["deposit"] is not None and largest_deposit >= tier["deposit"]):
            matched = tier
        elif next_tier is None or matched is not None and next_tier["spent"] <= matched["spent"]:
            next_tier = tier
    if matched:
        next_tier = next((t for t in TIERS if t["spent"] > matched["spent"]), None)
    else:
        next_tier = TIERS[0]
    return {"tier": matched["key"] if matched else "STANDARD",
            "tier_name": matched["name"] if matched else "Thành viên",
            "discounts": {g: matched[g] if matched else 0 for g in GROUPS},
            "next_tier_name": next_tier["name"] if next_tier else None,
            "amount_to_next_tier": max(0, next_tier["spent"] - spent) if next_tier else 0,
            "next_deposit_threshold": next_tier["deposit"] if next_tier else None,
            "total_spent": spent}


def get_partner_profile(db=None, *, phone="", chat_id="", spent_hint=None):
    import models
    from sqlalchemy import func, or_
    own = db is None
    sess = models.SessionLocal.session_factory() if own and hasattr(models.SessionLocal, "session_factory") else (models.SessionLocal() if own else db)
    try:
        norm = models.normalize_phone(phone)
        cid = str(chat_id or "").strip()
        if cid and not norm:
            user = sess.query(models.TelegramWalletUser).filter_by(chat_id=cid).first()
            norm = models.normalize_phone(user.zalo_phone) if user else ""
        conditions = []
        if norm:
            conditions.append(models.Order.zalo == norm)
        if cid:
            conditions.append(models.Order.telegram_chat_id == cid)
        spent = 0
        if conditions:
            spent = int(sess.query(func.coalesce(func.sum(models.Order.amount), 0)).filter(
                models.Order.status.in_(models._VIP_PAID_STATUSES), or_(*conditions)
            ).scalar() or 0)
        # Single confirmed wallet credit; cumulative deposits, bonuses, pending and rejected
        # transactions cannot trigger a one-payment milestone.
        user_conditions = []
        if norm:
            user_conditions.append(models.TelegramWalletUser.zalo_phone == norm)
        if cid:
            user_conditions.append(models.TelegramWalletUser.chat_id == cid)
        largest = 0
        if user_conditions:
            users = sess.query(models.TelegramWalletUser.chat_id).filter(or_(*user_conditions)).all()
            ids = [r[0] for r in users]
            if ids:
                largest = int(sess.query(func.coalesce(func.max(models.TelegramWalletTx.amount_vnd), 0)).filter(
                    models.TelegramWalletTx.chat_id.in_(ids),
                    models.TelegramWalletTx.tx_type.in_(("deposit_vietqr", "deposit_usdt")),
                    models.TelegramWalletTx.status == "completed",
                    models.TelegramWalletTx.gateway_tx_id.isnot(None),
                ).scalar() or 0)
        return tier_for_metrics(spent if conditions else 0, largest)
    finally:
        if own:
            sess.close()


def group_vip(legacy, cfg, group, *, phone="", chat_id="", db=None):
    legacy = dict(legacy or {})
    if group not in GROUPS or not enabled(cfg) or legacy.get("vip_enabled") is False:
        return legacy
    try:
        profile = get_partner_profile(db, phone=phone, chat_id=chat_id, spent_hint=legacy.get("total_spent"))
    except Exception:
        # Do not grant a discount from an unverified ledger if unavailable.
        profile = tier_for_metrics()
    pct = profile["discounts"][group]
    if legacy.get("is_vip_override"):
        pct = max(pct, int(legacy.get("discount_pct") or 0))
    return {**legacy, **profile, "tier_label": profile["tier_name"], "current_tier_name": profile["tier_name"],
            "discount_pct": pct, "current_discount_pct": pct, "discount_percent": pct,
            "is_vip": pct > 0}


def protect_price(retail, discount_pct, cost, *, allow_unknown_retail=True):
    """Return integer VND quote. Unknown cost never becomes a fake zero-cost wholesale quote."""
    price = max(0, int(retail or 0))
    pct = min(Decimal("90"), max(Decimal("0"), Decimal(str(discount_pct or 0))))
    try:
        amount_cost = Decimal(str(cost)) if cost is not None else None
        if amount_cost is not None and (not amount_cost.is_finite() or amount_cost < 0):
            amount_cost = None
    except (InvalidOperation, TypeError, ValueError):
        amount_cost = None
    if amount_cost is None:
        if not allow_unknown_retail:
            raise ValueError("Chưa có giá vốn xác thực; vui lòng liên hệ hỗ trợ.")
        return {"amount": price, "cost_known": False, "discount_pct": 0, "floor": None}
    discounted = (Decimal(price) * (1 - pct / 100)).to_integral_value(rounding=ROUND_CEILING)
    floor = (amount_cost * Decimal("1.15")).to_integral_value(rounding=ROUND_CEILING)
    amount = max(int(discounted), int(floor))
    applied = max(0, int((Decimal(price - amount) * 100 / price))) if price else 0
    return {"amount": amount, "cost_known": True, "discount_pct": applied, "floor": int(floor)}


def configured_cost(pkg):
    for key in ("cost_price", "provider_cost", "cost"):
        if key in (pkg or {}) and pkg[key] is not None:
            try:
                value = Decimal(str(pkg[key]))
                if value.is_finite() and value >= 0:
                    return value
            except (InvalidOperation, TypeError, ValueError):
                pass
    return None


def premium_cost(platform, package_id, pkg, db=None):
    """Conservative current FIFO inventory cost; unknown inventory is not zero."""
    import models
    own = db is None
    sess = models.SessionLocal.session_factory() if own and hasattr(models.SessionLocal, "session_factory") else (models.SessionLocal() if own else db)
    try:
        keys = {f"{platform}:{package_id}".lower(), f"{platform}_{package_id}".lower(), str(package_id).lower(), str(platform).lower()}
        from sqlalchemy import func
        rows = sess.query(models.DigitalStockItem.acquisition_cost_vnd).join(models.DigitalStockProduct).filter(
            func.lower(models.DigitalStockProduct.premium_service_key).in_(keys),
            models.DigitalStockItem.status == "available",
            models.DigitalStockProduct.is_active.is_(True),
        ).all()
        if rows:
            if any(r[0] is None for r in rows):
                return None
            return max(int(r[0]) for r in rows)
        return configured_cost(pkg)
    finally:
        if own:
            sess.close()
