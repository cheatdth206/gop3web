"""The pet itself: creation, time, actions, shop, inventory, game.

Every write goes through ``act``: it checks the operation key, brings the stats up to date with the server
clock, applies one change and stores the answer, all in one transaction.
"""
from __future__ import annotations

import hashlib
import json
import re
import secrets

from sqlalchemy import update
from sqlalchemy.exc import IntegrityError

import models
from models_lumi import LumiGame, LumiInventory, LumiLedger, LumiOperation, LumiPet, LumiPointCase
from services.lumi import care, catalog, clock, counters, perks, points, profile, rules, settings as lumi_settings

OP_KEY = re.compile(r"[A-Za-z0-9_-]{16,64}")
OPERATION_TTL = 7 * 86400


class ActionError(Exception):
    """A refusal the customer should read. Nothing was changed."""

    def __init__(self, code: str, message: str, status: int = 409, **extra):
        super().__init__(code)
        self.code, self.message, self.status, self.extra = code, message, status, extra


# --- Creation and reading -------------------------------------------------------------------------------

def default_nickname(user) -> str:
    """First usable word of the display name; never a phone number, address or id."""
    name = str(user.display_name or "").strip()
    if not name or name.startswith(("@", "Telegram #")) or re.search(r"\d{4,}|@", name) or name == "Khách hàng":
        return "bạn"
    return name.split()[-1][:24]


def clean_nickname(value, label: str = "Biệt danh") -> str:
    if not isinstance(value, str):
        raise ActionError("bad_nickname", f"{label} không hợp lệ.", 400)
    name = re.sub(r"\s+", " ", "".join(ch for ch in value if ch.isprintable() and ch not in "<>")).strip()
    if not 1 <= len(name) <= 24 or re.search(r"\d{6,}", name):
        raise ActionError("bad_nickname", f"{label} dài 1 đến 24 ký tự và không chứa số điện thoại.", 400)
    return name


def ensure_pet(db, user) -> tuple[LumiPet, bool]:
    """Return the account's only pet, created on first use. Safe when two requests create it at once."""
    pet = db.get(LumiPet, user.id)
    if pet is not None:
        return pet, False
    now = clock.now()
    pet = LumiPet(user_id=user.id, owner_nickname=default_nickname(user), stats_at=now, created_at=now,
                  **rules.START)
    try:
        with db.begin_nested():
            db.add(pet)
            db.flush()
    except IntegrityError:
        return db.get(LumiPet, user.id, populate_existing=True), False
    return pet, True


def _locked(db, user_id: str) -> LumiPet:
    """Read the pet for writing: a row lock on PostgreSQL, the writer lock of ``points.run`` on SQLite."""
    pet = db.query(LumiPet).filter(LumiPet.user_id == user_id).populate_existing().with_for_update().first()
    if pet is None:
        raise ActionError("no_pet", "Chưa có LUMI cho tài khoản này. Hãy mở lại từ bot.", 404)
    return pet


def stats_of(pet) -> dict:
    return {name: getattr(pet, name) for name in rules.STATS}


def _advance(pet, now: int, slow: dict | None = None) -> rules.Progress:
    return rules.advance(stats_of(pet), pet.is_sleeping, pet.stats_at, now, slow)


def settle_time(pet, now: int, slow: dict | None = None) -> bool:
    """Write the decay up to ``now``. Returns True when LUMI woke by itself in between."""
    progress = _advance(pet, now, slow)
    for name in rules.STATS:
        setattr(pet, name, getattr(progress, name))
    pet.stats_at = max(pet.stats_at, now)
    pet.is_sleeping = progress.is_sleeping
    if not progress.is_sleeping:
        pet.slept_at = None
    return progress.woke_at is not None


def _last(pet) -> dict:
    try:
        data = json.loads(pet.last_actions or "{}")
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def _mark(pet, action: str, value) -> None:
    pet.last_actions = json.dumps({**_last(pet), action: value}, sort_keys=True)


COOLDOWNS = {"pet": rules.PET_COOLDOWN, "poke": rules.POKE_COOLDOWN, "bathe": rules.BATHE_COOLDOWN,
             "play": rules.PLAY_COOLDOWN, "groom": rules.GROOM_COOLDOWN, "train": rules.TRAIN_COOLDOWN}


def cooldowns_of(pet, now: int) -> dict:
    last = _last(pet)
    return {name: max(0, int(last.get(name) or 0) + wait - now) if last.get(name) else 0
            for name, wait in COOLDOWNS.items()}


def inventory_of(db, user_id: str) -> dict:
    return {row.item_code: row.quantity for row in db.query(LumiInventory).filter(
        LumiInventory.user_id == user_id, LumiInventory.quantity > 0)}


def _shown_stats(pet, extra, now: int, slow: dict) -> tuple[rules.Progress, dict, int]:
    progress = _advance(pet, now, slow)
    ticks = {name: getattr(progress, name) for name in rules.STATS}
    cleanliness = care.cleanliness_of(extra, now, slow.get("cleanliness", 0), slow.get("pace", 100))
    return progress, {**ticks, "cleanliness": cleanliness}, cleanliness


def growth_of(extra) -> dict:
    stage = extra.stage if extra else 1
    room = extra.room if extra else 1
    return {"stage": stage, "stage_name": rules.STAGES[stage - 1][1], "room": room, "room_name": rules.ROOMS[room - 1][1],
            "upgrades": perks.read_json(extra.upgrades) if extra else {}, "bond": extra.bond if extra else 0}


def snapshot(db, pet, conf: dict, now: int | None = None) -> dict:
    """The canonical state. Reading it never writes, so opening the app changes nothing."""
    now = clock.now() if now is None else now
    extra = care.extra_of(db, pet.user_id)
    bonus = perks.of_pet(pet, extra)
    pace = conf["game"]["decay_pct"]
    progress, ticks, cleanliness = _shown_stats(pet, extra, now, perks.at_pace(bonus, conf))
    owned = inventory_of(db, pet.user_id)
    daily_day = _last(pet).get("daily")
    day = clock.vn_day(now)
    base = rules.ASLEEP if progress.is_sleeping else rules.AWAKE
    rates = {name: rules.slowed(value, bonus.get(name, 0), pace) / 10 for name, value in base.items()}
    rates["cleanliness"] = rules.slowed(rules.CLEAN_RATE, bonus["cleanliness"], pace) / 10
    return {
        "server_time": now,
        "version": pet.version,
        "nickname": pet.owner_nickname,
        "pet_name": profile.name_of(profile.of(db, pet.user_id), conf),
        "points": pet.points_balance - pet.points_held,
        "stats": {name: rules.shown(value) for name, value in ticks.items()},
        "rates": rates,
        **rules.level_info(pet.exp),
        "sleeping": progress.is_sleeping,
        "slept_at": pet.slept_at if progress.is_sleeping else None,
        "energy_full_at": (now + -(-(rules.FULL - ticks["energy"]) // rules.ASLEEP["energy"])
                           if progress.is_sleeping else None),
        "mood": rules.mood_of(ticks, progress.is_sleeping, cleanliness),
        "last_interacted_at": pet.last_interacted_at,
        "cooldowns": cooldowns_of(pet, now),
        "daily_ready": daily_day != day,
        "daily_reset_at": clock.vn_midnight_after(now),
        "skin": pet.skin,
        "rarity": catalog.skin_meta(pet.skin)[1],
        "aura": pet.aura,
        "accessory": pet.accessory,
        "inventory": owned,
        "shards": owned.get(catalog.SHARD, 0),
        **growth_of(extra),
        "streak": care.streak_of(extra, now),
        "best_streak": extra.best_streak if extra else 0,
        "perks": [{"kind": kind, "value": value, "label": perks.label(kind, value)}
                  for kind, value in bonus.items() if value],
        "buffs": perks.active_buffs(extra, now),
    }


def shop(conf: dict) -> list[dict]:
    """What can be bought with points. Mythic skins and shards are not for sale."""
    return [{"code": item.code, "name": item.name, "kind": item.kind, "text": item.text, "gains": item.gains,
             "price": lumi_settings.price_of(conf, item), "permanent": item.permanent, "daily": item.daily,
             "theme": item.theme, "rarity": item.rarity, "buff": list(item.buff) or None, "mood": list(item.mood) or None,
             "battle": list(item.battle) or None, "perk": perks.label(*item.perk) if item.perk else ""}
            for item in catalog.ITEMS.values() if item.sold or item.daily]


def skins(db, user_id: str, conf: dict) -> list[dict]:
    """Every skin with what it gives and how it is obtained, for the wardrobe."""
    owned = inventory_of(db, user_id)
    found = []
    for code in catalog.ALL_SKINS:
        theme, rarity, perk = catalog.skin_meta(code)
        item = catalog.ITEMS.get(code)
        free = item is None
        found.append({
            "code": code, "name": catalog.skin_name(code), "theme": theme, "theme_name": catalog.THEMES[theme],
            "rarity": rarity, "rarity_name": catalog.RARITY_NAMES[rarity],
            "perk": perks.label(*perk) if perk else "", "text": "" if free else item.text,
            "owned": free or bool(owned.get(code)), "free": free,
            "price": 0 if free or not item.sold else lumi_settings.price_of(conf, item),
            "craft": 0 if free else item.craft, "form": theme.startswith("set"),
        })
    return found


# --- Writes ---------------------------------------------------------------------------------------------

def content_hash(action: str, content: dict) -> str:
    return hashlib.sha256(json.dumps([action, content], sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def find_operation(db, user_id: str, op_key: str) -> dict | None:
    """The stored answer of an earlier request, for a client that lost the response."""
    row = db.get(LumiOperation, (user_id, op_key))
    return json.loads(row.result) if row is not None and row.result else None


def act(user_id: str, action: str, op_key: str, content: dict, change) -> dict:
    """Run ``change(db, pet, conf, now)`` once for this key and return its stored answer ever after."""
    if not isinstance(op_key, str) or not OP_KEY.fullmatch(op_key):
        raise ActionError("bad_operation", "Thiếu mã thao tác hợp lệ.", 400)
    digest = content_hash(action, content)

    def work(db):
        pet = _locked(db, user_id)  # Requests of one account queue here, so duplicates see the stored answer.
        earlier = db.get(LumiOperation, (user_id, op_key))
        conf = lumi_settings.load(db)
        now = clock.now()
        if earlier is not None:
            if earlier.content_hash != digest:
                raise ActionError("operation_reused", "Mã thao tác đã dùng cho việc khác.", 409)
            return {**json.loads(earlier.result), "replayed": True, "state": snapshot(db, pet, conf, now)}
        level_before = rules.level_of(pet.exp)
        extra = care.ensure_extra(db, user_id, now)
        slow = perks.at_pace(perks.of_pet(pet, extra), conf)  # As it was until now: a change below counts from now on.
        before = {**{name: rules.shown(value) for name, value in _shown_stats(pet, extra, now, slow)[1].items()},
                  "exp": pet.exp, "points": pet.points_balance - pet.points_held}
        settle_time(pet, now, slow)
        care.settle_clean(extra, now, slow["cleanliness"], slow["pace"])
        db.flush()
        result = change(db, pet, conf, now) or {}
        pet.last_interacted_at = now
        db.flush()
        db.execute(update(LumiPet).where(LumiPet.user_id == user_id).values(version=LumiPet.version + 1)
                   .execution_options(synchronize_session=False))
        db.refresh(pet)
        level = rules.level_of(pet.exp)
        after = {**{name: rules.shown(getattr(pet, name)) for name in rules.STATS},
                 "cleanliness": rules.shown(extra.cleanliness),
                 "exp": pet.exp, "points": pet.points_balance - pet.points_held}
        answer = {"ok": True, "action": action, **result,
                  "delta": {name: after[name] - before[name] for name in after if after[name] != before[name]},
                  "level_up": level if level > level_before else None}
        db.add(LumiOperation(user_id=user_id, op_key=op_key, action=action, content_hash=digest,
                             result=json.dumps(answer, ensure_ascii=False), created_at=now))
        db.flush()
        return {**answer, "state": snapshot(db, pet, conf, now)}

    return points.run(work)


def _reward(db, pet, gains: dict, now: int) -> None:
    extra = care.ensure_extra(db, pet.user_id, now)
    for name, amount in gains.items():
        if name == "exp":
            pet.exp += perks.exp_gain(amount, pet, extra, now)
        elif name == "cleanliness":
            extra.cleanliness = rules.add(extra.cleanliness, amount)
        elif name == "bond":
            care.add_bond(extra, amount)
        else:
            setattr(pet, name, rules.add(getattr(pet, name), amount))


def _need_awake(pet, verb: str) -> None:
    if pet.is_sleeping:
        raise ActionError("asleep", f"LUMI đang ngủ. Đánh thức bé trước khi {verb} nhé.")


def _cooldown(pet, action: str, now: int, message: str) -> None:
    left = cooldowns_of(pet, now)[action]
    if left > 0:
        raise ActionError("cooldown", message, 409, wait=left)


def touch(user_id: str, op_key: str, kind: str, zone: str = "") -> dict:
    """Stroke or poke. LUMI always reacts on screen; the server decides whether it counts."""
    if kind not in ("pet", "poke") or zone not in ("", "head", "body", "belly", "badge", "engine"):
        raise ActionError("bad_action", "Thao tác không hợp lệ.", 400)

    def change(db, pet, conf, now):
        if pet.first_touch_at is None:
            pet.first_touch_at = now
        reward = rules.PET_REWARD if kind == "pet" else rules.POKE_REWARD
        if pet.is_sleeping or cooldowns_of(pet, now)[kind] > 0 or pet.happiness >= rules.FULL:
            return {"rewarded": False}
        _reward(db, pet, {**reward, "bond": 1 if kind == "pet" else 0}, now)
        _mark(pet, kind, now)
        counters.bump(db, pet.user_id, kind, now)
        return {"rewarded": True}

    return act(user_id, kind, op_key, {"zone": zone}, change)


def bathe(user_id: str, op_key: str) -> dict:
    def change(db, pet, conf, now):
        _need_awake(pet, "tắm")
        _cooldown(pet, "bathe", now, "LUMI vẫn còn thơm phức. Lát nữa tắm tiếp nhé.")
        _reward(db, pet, {**rules.BATHE_REWARD, "bond": 2}, now)
        _mark(pet, "bathe", now)
        counters.bump(db, pet.user_id, "bath", now)

    return act(user_id, "bathe", op_key, {}, change)


def groom(user_id: str, op_key: str) -> dict:
    """Brush with the brush that was bought once."""
    brush = catalog.ITEMS["soft_brush"]

    def change(db, pet, conf, now):
        if not inventory_of(db, user_id).get(brush.code):
            raise ActionError("not_owned", "Bạn chưa có bàn chải. Mua một lần trong cửa hàng nhé.")
        _need_awake(pet, "chải lông")
        _cooldown(pet, "groom", now, "Lông LUMI vẫn mượt. Lát nữa chải tiếp nhé.")
        _reward(db, pet, {**brush.ticks, "exp": brush.gains.get("exp", 0), "bond": 1}, now)
        _mark(pet, "groom", now)
        counters.bump(db, pet.user_id, "bath", now)
        return {"item": brush.code}

    return act(user_id, "groom", op_key, {}, change)


def sleep(user_id: str, op_key: str, awake: bool) -> dict:
    def change(db, pet, conf, now):
        if awake:
            if not pet.is_sleeping:
                raise ActionError("already_awake", "LUMI đang thức rồi.")
            pet.is_sleeping, pet.slept_at = False, None
            return None
        if pet.is_sleeping:
            raise ActionError("asleep", "LUMI đang ngủ rồi.")
        if pet.energy > rules.SLEEP_MAX_ENERGY:
            raise ActionError("not_sleepy", "LUMI còn tỉnh như sao, chưa buồn ngủ đâu.")
        pet.is_sleeping, pet.slept_at = True, now
        return None

    return act(user_id, "wake" if awake else "sleep", op_key, {}, change)


# --- Shop -------------------------------------------------------------------------------------------------

def _item(code) -> catalog.Item:
    item = catalog.ITEMS.get(code) if isinstance(code, str) else None
    if item is None:
        raise ActionError("unknown_item", "Món này không có trong cửa hàng.", 404)
    return item


def take(db, user_id: str, code: str, amount: int = 1) -> bool:
    row = LumiInventory
    return db.execute(
        update(row).where(row.user_id == user_id, row.item_code == code, row.quantity >= amount)
        .values(quantity=row.quantity - amount, updated_at=clock.now()).execution_options(synchronize_session=False)
    ).rowcount == 1


def give(db, user_id: str, item: catalog.Item, quantity: int) -> None:
    now = clock.now()
    row = LumiInventory
    changed = db.execute(
        update(row).where(row.user_id == user_id, row.item_code == item.code)
        .values(quantity=1 if item.permanent else row.quantity + quantity, updated_at=now)
        .execution_options(synchronize_session=False)
    ).rowcount
    if not changed:
        db.add(LumiInventory(user_id=user_id, item_code=item.code, quantity=quantity, permanent=item.permanent,
                             first_owned_at=now, updated_at=now))
        db.flush()


def _pay(db, pet, conf, item: catalog.Item, quantity: int, expected_price, op_key: str) -> int:
    price = lumi_settings.price_of(conf, item)
    if isinstance(expected_price, bool) or not isinstance(expected_price, int) or expected_price != price:
        raise ActionError("price_changed", "Giá món này vừa thay đổi. Xem lại giá mới rồi mua nhé.", 409, price=price)
    total = price * quantity
    try:
        points.post(db, pet.user_id, -total, kind="purchase", source="shop", spend=True, ref=item.code,
                    biz_key=f"buy:{pet.user_id}:{op_key}", note=f"{item.name} x{quantity}")
    except points.NotEnoughPoints:
        available = pet.points_balance - pet.points_held
        raise ActionError("not_enough_points", "Bạn chưa đủ điểm cho món này.", 409,
                          price=total, missing=max(1, total - available)) from None
    return total


def buy(user_id: str, op_key: str, code, quantity, expected_price) -> dict:
    item = _item(code)
    if isinstance(quantity, bool) or not isinstance(quantity, int) or not 1 <= quantity <= 20:
        raise ActionError("bad_quantity", "Mỗi lần mua từ 1 đến 20 món.", 400)
    if item.daily:
        raise ActionError("free_item", "Món này miễn phí mỗi ngày, không cần mua.", 400)
    if not item.sold:
        raise ActionError("not_for_sale", "Món này không bán. Hãy ghép mảnh hoặc nhận quà sự kiện.", 400)
    if item.permanent and quantity != 1:
        raise ActionError("bad_quantity", "Phụ kiện chỉ cần mua một lần.", 400)

    def change(db, pet, conf, now):
        if item.permanent and inventory_of(db, user_id).get(item.code):
            raise ActionError("already_owned", "Bạn đã sở hữu món này rồi.")
        total = _pay(db, pet, conf, item, quantity, expected_price, op_key)
        give(db, user_id, item, quantity)
        counters.bump(db, user_id, "buy", now)
        return {"item": item.code, "quantity": quantity, "paid": total}

    return act(user_id, "buy", op_key, {"item": code, "quantity": quantity, "price": expected_price}, change)


def feed(user_id: str, op_key: str, code, expected_price=None) -> dict:
    """Use one item from the inventory or, when the customer confirmed a price, buy one and use it."""
    item = _item(code)
    if item.permanent or item.kind not in ("food", "care"):
        raise ActionError("not_food", "Món này để mặc, không ăn được.", 400)

    def change(db, pet, conf, now):
        _need_awake(pet, "cho ăn" if item.kind == "food" else "tắm")
        extra = care.ensure_extra(db, pet.user_id, now)
        useful = item.buff or item.battle or any(
            rules.FULL - (extra.cleanliness if name == "cleanliness" else getattr(pet, name)) >= rules.TICKS
            for name in item.ticks)
        if not useful:
            raise ActionError("full", "LUMI no căng rồi. Để dành món này lát nữa nhé."
                              if "fullness" in item.gains else "LUMI đang tràn đầy rồi. Để dành món này nhé.")
        paid = 0
        if item.daily:
            if _last(pet).get("daily") == clock.vn_day(now):
                raise ActionError("daily_used", "Hôm nay LUMI đã uống sữa rồi. Mai lại có ly mới nhé.", 409,
                                  wait=clock.vn_midnight_after(now) - now)
            _mark(pet, "daily", clock.vn_day(now))
        elif not take(db, user_id, item.code):
            if expected_price is None:
                raise ActionError("out_of_stock", "Trong kho đã hết món này.")
            paid = _pay(db, pet, conf, item, 1, expected_price, op_key)
        _reward(db, pet, {**item.ticks, "exp": item.gains.get("exp", 0), "bond": 1}, now)
        care.set_buffs(extra, now, exp=item.buff, mood=item.mood, battle=item.battle)  # After the EXP: it starts with the next action.
        counters.bump(db, pet.user_id, "feed" if item.kind == "food" else "bath", now)
        return {"item": item.code, "paid": paid, "buff": list(item.buff), "mood": list(item.mood),
                "battle": list(item.battle)}

    return act(user_id, "feed", op_key, {"item": code, "price": expected_price}, change)


SLOTS = {"skin": "skin", "aura": "aura", "accessory": "accessory"}


def equip(user_id: str, op_key: str, slot, code) -> dict:
    """Wear something owned. An empty code takes it off; a skin goes back to the original."""
    if slot not in SLOTS or not isinstance(code, str):
        raise ActionError("bad_action", "Thao tác không hợp lệ.", 400)
    if code and not (slot == "skin" and code in catalog.FREE_SKINS):
        if _item(code).kind != slot:
            raise ActionError("bad_action", "Món này không mặc vào vị trí đó được.", 400)

    def change(db, pet, conf, now):
        if code in catalog.ITEMS and not inventory_of(db, user_id).get(code):
            raise ActionError("not_owned", "Bạn chưa sở hữu món này.")
        setattr(pet, SLOTS[slot], code or ("light" if slot == "skin" else ""))
        counters.bump(db, user_id, "equip", now)
        return {"slot": slot, "item": code}

    return act(user_id, "equip", op_key, {"slot": slot, "item": code}, change)


def rename(user_id: str, op_key: str, nickname=None, pet_name=None) -> dict:
    """What LUMI calls its owner, and the pet's own name. Either or both."""
    names = {}
    if nickname is not None or pet_name is None:
        names["nickname"] = clean_nickname(nickname)
    if pet_name is not None:
        names["pet_name"] = clean_nickname(pet_name, "Tên thú cưng")
        if profile.reserved(names["pet_name"]):
            raise ActionError("bad_nickname", "Tên này dễ nhầm với shop, chọn tên khác nhé.", 400)

    def change(db, pet, conf, now):
        if "nickname" in names:
            pet.owner_nickname = names["nickname"]
        if "pet_name" in names:
            row = profile.ensure(db, user_id, now)
            row.pet_name, row.updated_at = names["pet_name"], now

    return act(user_id, "rename", op_key, names, change)


# --- Game -------------------------------------------------------------------------------------------------

def start_game(user_id: str, op_key: str) -> dict:
    def change(db, pet, conf, now):
        _need_awake(pet, "chơi")
        if pet.energy < rules.PLAY_MIN_ENERGY:
            raise ActionError("too_tired", "LUMI mệt rồi, cho bé ngủ một giấc đã nhé.")
        _cooldown(pet, "play", now, "LUMI vừa chơi xong, đang nghỉ một chút.")
        db.execute(update(LumiGame).where(LumiGame.user_id == user_id, LumiGame.status == "open")
                   .values(status="void", finished_at=now).execution_options(synchronize_session=False))
        targets = [secrets.randbelow(3)]
        while len(targets) < rules.PLAY_TARGETS:  # Never the same satellite twice in a row.
            targets.append((targets[-1] + 1 + secrets.randbelow(2)) % 3)
        game = LumiGame(id=secrets.token_hex(16), user_id=user_id, started_at=now,
                        targets="".join(map(str, targets)))
        db.add(game)
        db.flush()
        return {"game": {"id": game.id, "targets": targets, "seconds": rules.PLAY_SECONDS}}

    return act(user_id, "play_start", op_key, {}, change)


def finish_game(user_id: str, op_key: str, game_id, taps) -> dict:
    """Score the taps against the server's own sequence and pay the reward once."""
    if not isinstance(game_id, str) or not isinstance(taps, list) or len(taps) > rules.PLAY_TARGETS:
        raise ActionError("bad_action", "Kết quả chơi không hợp lệ.", 400)
    if any(tap is not None and (isinstance(tap, bool) or tap not in (0, 1, 2)) for tap in taps):
        raise ActionError("bad_action", "Kết quả chơi không hợp lệ.", 400)

    def change(db, pet, conf, now):
        game = db.query(LumiGame).filter(LumiGame.id == game_id, LumiGame.user_id == user_id).first()
        if game is None:
            raise ActionError("unknown_game", "Không tìm thấy lượt chơi này.", 404)
        hits = sum(1 for target, tap in zip(game.targets, taps) if tap is not None and int(target) == tap)
        elapsed = now - game.started_at
        too_late = elapsed > rules.PLAY_SECONDS + rules.PLAY_GRACE_SECONDS
        if too_late or (hits and elapsed < rules.PLAY_MIN_SECONDS * hits // rules.PLAY_TARGETS):
            raise ActionError("game_expired", "Lượt chơi đã hết giờ. Chơi lại lượt mới nhé.")
        claimed = db.execute(
            update(LumiGame).where(LumiGame.id == game_id, LumiGame.status == "open")
            .values(status="done", hits=hits, finished_at=now).execution_options(synchronize_session=False)
        ).rowcount
        if claimed != 1:
            raise ActionError("game_claimed", "Lượt chơi này đã nhận thưởng rồi.")
        _need_awake(pet, "chơi")
        reward = rules.play_reward(hits)
        _reward(db, pet, {**reward, "energy": -rules.PLAY_ENERGY_COST, "bond": hits // 4}, now)
        _mark(pet, "play", now)
        counters.bump(db, user_id, "play", now)
        return {"hits": hits, "total": len(game.targets)}

    return act(user_id, "play_finish", op_key, {"game": game_id, "taps": taps}, change)


# --- Moments, history, clean-up ------------------------------------------------------------------------------

def moments(db, pet) -> dict:
    """What to celebrate now: order credits and levels the customer has not been shown yet."""
    rows = db.query(LumiLedger.id, LumiLedger.kind, LumiLedger.order_id, LumiLedger.points).filter(
        LumiLedger.user_id == pet.user_id, LumiLedger.id > pet.seen_ledger_id,
        LumiLedger.kind.in_(("order_base", "order_adjust"))).order_by(LumiLedger.id).all()
    # An order that was refunded before the customer came back is nothing to celebrate, also when the points
    # were already spent and are now missing.
    changed = {}
    for row in rows:
        if row.kind == "order_adjust":
            changed[row.order_id] = changed.get(row.order_id, 0) + row.points
    if rows:
        for order_id, missing in db.query(LumiPointCase.order_id, LumiPointCase.missing).filter(
                LumiPointCase.user_id == pet.user_id):
            changed[order_id] = changed.get(order_id, 0) - missing
    credits = [(row.id, row.points + changed.get(row.order_id, 0)) for row in rows if row.kind == "order_base"]
    fresh = [(ledger_id, amount) for ledger_id, amount in credits if amount > 0]
    level = rules.level_of(pet.exp)
    return {
        "first_touch": pet.first_touch_at is None,
        "orders": {"count": len(fresh), "points": sum(amount for _, amount in fresh), "until": fresh[-1][0]}
        if fresh else None,
        "level_up": level if level > pet.seen_level else None,
    }


def mark_seen(user_id: str, ledger_id=None, level=None) -> None:
    """Forward only, and never beyond what really happened."""
    def work(db):
        pet = _locked(db, user_id)
        if isinstance(ledger_id, int) and not isinstance(ledger_id, bool) and ledger_id > pet.seen_ledger_id:
            newest = db.query(LumiLedger.id).filter(LumiLedger.user_id == user_id).order_by(
                LumiLedger.id.desc()).limit(1).scalar() or 0
            pet.seen_ledger_id = min(ledger_id, newest)
        if isinstance(level, int) and not isinstance(level, bool) and level > pet.seen_level:
            pet.seen_level = min(level, rules.level_of(pet.exp))

    points.run(work)


KIND_LABELS = {
    "order_base": "Đơn hàng", "order_adjust": "Điều chỉnh đơn hoàn", "welcome_bonus": "Quà chào mừng",
    "purchase": "Cửa hàng LUMI", "chat_fee": "Trò chuyện", "staff_adjust": "Shop điều chỉnh",
    "merge": "Gộp tài khoản", "quest": "Nhiệm vụ", "quiz": "Quiz mỗi ngày", "referral": "Giới thiệu bạn bè",
    "expedition": "Thám hiểm", "training": "Huấn luyện", "upgrade": "Nâng cấp", "adventure": "Phiêu lưu",
    "gift": "Quà từ DTHub",
}


def history(db, user_id: str, before: int | None = None, limit: int = 30) -> list[dict]:
    query = db.query(LumiLedger).filter(LumiLedger.user_id == user_id)
    if before:
        query = query.filter(LumiLedger.id < before)
    return [{"id": row.id, "points": row.points, "kind": row.kind, "label": KIND_LABELS.get(row.kind, "Khác"),
             "note": row.note if row.kind in ("purchase", "staff_adjust", "quest", "upgrade") else "",
             "order_id": row.order_id or "", "balance": row.balance_after, "at": row.created_at}
            for row in query.order_by(LumiLedger.id.desc()).limit(max(1, min(50, limit)))]


def merge_accounts(db, old_id: str, new_id: str) -> None:
    """Fold the pet of a second account of the same person into the one that stays. Caller commits."""
    from models_lumi import LumiChat, LumiDailyQuota, LumiPointCase
    from services.lumi import hero

    if db.get(LumiPet, old_id) is None:
        return
    ensure_pet(db, db.get(models.AuthUser, new_id))
    old, kept = _locked(db, old_id), _locked(db, new_id)
    now, conf = clock.now(), lumi_settings.load(db)
    for pet in (old, kept):
        extra = care.ensure_extra(db, pet.user_id, now)
        slow = perks.at_pace(perks.of_pet(pet, extra), conf)
        settle_time(pet, now, slow)
        care.settle_clean(extra, now, slow["cleanliness"], slow["pace"])
    kept.points_balance = LumiPet.points_balance + old.points_balance
    kept.points_held = LumiPet.points_held + old.points_held
    kept.points_spent = LumiPet.points_spent + old.points_spent
    kept.exp += old.exp
    for name in rules.STATS:
        setattr(kept, name, max(getattr(kept, name), getattr(old, name)))
    kept.bonus_at = kept.bonus_at or old.bonus_at
    kept.first_touch_at = kept.first_touch_at or old.first_touch_at
    kept.seen_ledger_id = max(kept.seen_ledger_id, old.seen_ledger_id)
    kept.seen_level = max(kept.seen_level, old.seen_level)
    kept.version = LumiPet.version + old.version
    owned = {row.item_code: row for row in db.query(LumiInventory).filter(LumiInventory.user_id == new_id)}
    for row in db.query(LumiInventory).filter(LumiInventory.user_id == old_id).all():
        mine = owned.get(row.item_code)
        if mine is None:
            db.add(LumiInventory(user_id=new_id, item_code=row.item_code, quantity=row.quantity,
                                 permanent=row.permanent, first_owned_at=row.first_owned_at, updated_at=now))
        elif not row.permanent:
            mine.quantity += row.quantity
        db.delete(row)
    db.flush()
    for model in (LumiLedger, LumiPointCase, LumiChat, LumiGame):
        db.query(model).filter(model.user_id == old_id).update({"user_id": new_id}, synchronize_session=False)
    for model in (LumiOperation, LumiDailyQuota):
        db.query(model).filter(model.user_id == old_id).delete(synchronize_session=False)
    care.merge_extras(db, old_id, new_id)
    profile.merge(db, old_id, new_id)
    hero.merge(db, old_id, new_id)
    db.delete(old)
    db.flush()


def purge_operations(db) -> int:
    """Forget old answers. The ledger keys keep protecting purchases after that."""
    return db.query(LumiOperation).filter(LumiOperation.created_at < clock.now() - OPERATION_TTL).delete(
        synchronize_session=False)
