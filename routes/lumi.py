"""The LUMI-DTH 4D Mini App: its page and its APIs.

The page itself holds nothing private. Every API route goes through ``require_owner`` and works on ``g.lumi_owner`` only: a user id, balance, price
or reward sent by the client is never used. Writes carry an operation key; see ``services.lumi.pets.act``.
"""
from __future__ import annotations

import logging
import threading
import time
from functools import wraps

from flask import Blueprint, current_app, g, jsonify, render_template, request

from models_lumi import LumiPet
from services.lumi import (
    chat, clock, codex, expedition, growth, links, pets, points, quests, quiz, referral, settings as lumi_settings,
    training,
)
from services.lumi.auth import MESSAGES, require_owner
from validation import safe_json_dict

lumi_bp = Blueprint("lumi_bp", __name__)
logger = logging.getLogger("dth.lumi.routes")

RESYNC_AFTER = 15 * 60
WRITES, WRITE_WINDOW = 40, 10.0
_recent: dict[str, list[float]] = {}
_recent_lock = threading.Lock()


def _too_fast(user_id: str) -> bool:
    """A cheap first filter per process. The rules that matter are cooldowns and quotas in the database."""
    now = time.monotonic()
    with _recent_lock:
        if len(_recent) > 2000:
            for key in [key for key, hits in _recent.items() if hits[-1] < now - WRITE_WINDOW]:
                del _recent[key]
        hits = [at for at in _recent.get(user_id, []) if at > now - WRITE_WINDOW]
        hits.append(now)
        _recent[user_id] = hits[-(WRITES + 1):]
        return len(hits) > WRITES


def _refusal(code: str, message: str, status: int, **extra):
    return jsonify({"ok": False, "code": code, "message": message, "server_time": clock.now(), **extra}), status


def api(rule: str, methods=("GET",)):
    """Register a protected route and translate refusals into one JSON shape."""
    def decorate(view):
        @lumi_bp.route(rule, methods=list(methods), endpoint=view.__name__)
        @require_owner
        @wraps(view)
        def wrapper(*args, **kwargs):
            if request.method == "POST" and _too_fast(g.lumi_owner.user_id):
                return _refusal("too_fast", "Nhanh quá, LUMI chóng mặt mất. Chờ vài giây nhé.", 429, wait=5)
            try:
                return jsonify(view(*args, **kwargs))
            except pets.ActionError as exc:
                return _refusal(exc.code, exc.message, exc.status, **exc.extra)
            except points.Busy:
                return _refusal("busy", MESSAGES["unavailable"], 503)
            except Exception:
                logger.exception("lumi_api_failed route=%s", rule)
                return _refusal("unavailable", MESSAGES["unavailable"], 500)
        return wrapper
    return decorate


@lumi_bp.route("/lumi")
def lumi_page():
    """The same page for everyone. Who may see a pet is decided by the APIs, never here."""
    from services.telegram_customer_service import get_customer_bot_username

    return render_template("lumi.html", lumi_config={
        "enabled": lumi_settings.pet_enabled(), "points_on": lumi_settings.points_enabled(),
        "bot": f"https://t.me/{get_customer_bot_username()}?start=lumi",
        "images": "/static/img/lumi/", "version": current_app.jinja_env.globals.get("app_asset_ver", ""),
    })


def _me() -> str:
    return g.lumi_owner.user_id


def _body() -> dict:
    return safe_json_dict(request)


def _pet(db) -> LumiPet:
    pet = db.get(LumiPet, _me())
    if pet is None:
        raise pets.ActionError("no_pet", "Chưa có LUMI cho tài khoản này. Hãy mở lại từ bot.", 404)
    return pet


@api("/api/lumi/open", methods=["POST"])
def lumi_open():
    """First call of a visit: the pet exists afterwards and recent orders have been counted."""
    links.open_pet(_me())
    visit = links.visit(_me())
    syncing = False
    if lumi_settings.points_enabled():
        with lumi_settings.new_session() as db:
            pet = _pet(db)
            stale = pet.synced_at is None or pet.synced_at < clock.now() - RESYNC_AFTER or bool(pet.sync_cursor)
        if stale:
            try:
                syncing = not links.continue_sync(_me(), seconds=1)["finished"]
            except Exception:  # The visit goes on with the points confirmed so far.
                logger.exception("lumi_open_sync_failed")
                syncing = True
    referral.try_settle(_me())
    return {**_overview(), "syncing": syncing, "visit": visit}


def _hub(db, pet, conf) -> dict:
    """The little numbers on the feature buttons."""
    today = quiz.status(db, pet.user_id, conf)
    trips = expedition.status(db, pet)["running"]
    return {"quests": quests.board(db, pet, conf)["claimable"],
            "quiz": {"enabled": today["enabled"], "used": today["answered"], "limit": today["limit"]},
            "expeditions": {"running": len(trips), "ready": sum(1 for trip in trips if trip["ready"])}}


def _overview() -> dict:
    with lumi_settings.new_session() as db:
        conf = lumi_settings.load(db)
        pet = _pet(db)
        return {"ok": True, "state": pets.snapshot(db, pet, conf), "moments": pets.moments(db, pet),
                "chat": chat.terms(db, pet.user_id, conf), "shop": pets.shop(conf), "hub": _hub(db, pet, conf)}


def _read(view) -> dict:
    """One private read: ``view(db, pet, conf)``."""
    with lumi_settings.new_session() as db:
        return {"ok": True, **view(db, _pet(db), lumi_settings.load(db))}


@api("/api/lumi/state")
def lumi_state():
    return _overview()


@api("/api/lumi/sync", methods=["POST"])
def lumi_sync():
    if not lumi_settings.points_enabled():
        return {**_overview(), "syncing": False, "added": 0}
    result = links.continue_sync(_me())
    return {**_overview(), "syncing": not result["finished"], "added": result["points"]}


@api("/api/lumi/shop")
def lumi_shop():
    with lumi_settings.new_session() as db:
        conf = lumi_settings.load(db)
        return {"ok": True, "items": pets.shop(conf), "state": pets.snapshot(db, _pet(db), conf)}


@api("/api/lumi/inventory")
def lumi_inventory():
    with lumi_settings.new_session() as db:
        return {"ok": True, "inventory": pets.inventory_of(db, _pet(db).user_id)}


@api("/api/lumi/history")
def lumi_history():
    before = request.args.get("before", "")
    with lumi_settings.new_session() as db:
        entries = pets.history(db, _me(), before=int(before) if before.isdigit() and len(before) < 19 else None)
    return {"ok": True, "entries": entries}


@api("/api/lumi/operation/<op_key>")
def lumi_operation(op_key):
    """For a client that lost the answer: what became of this operation, before sending it again."""
    with lumi_settings.new_session() as db:
        result = pets.find_operation(db, _me(), op_key[:64])
        return {"ok": True, "found": result is not None, "result": result,
                "state": pets.snapshot(db, _pet(db), lumi_settings.load(db))}


@api("/api/lumi/touch", methods=["POST"])
def lumi_touch():
    data = _body()
    return pets.touch(_me(), data.get("op"), data.get("kind"), data.get("zone") or "")


@api("/api/lumi/bathe", methods=["POST"])
def lumi_bathe():
    return pets.bathe(_me(), _body().get("op"))


@api("/api/lumi/sleep", methods=["POST"])
def lumi_sleep():
    return pets.sleep(_me(), _body().get("op"), awake=False)


@api("/api/lumi/wake", methods=["POST"])
def lumi_wake():
    return pets.sleep(_me(), _body().get("op"), awake=True)


@api("/api/lumi/buy", methods=["POST"])
def lumi_buy():
    data = _body()
    return pets.buy(_me(), data.get("op"), data.get("item"), data.get("quantity", 1), data.get("price"))


@api("/api/lumi/use", methods=["POST"])
def lumi_use():
    data = _body()
    return pets.feed(_me(), data.get("op"), data.get("item"), data.get("price"))


@api("/api/lumi/equip", methods=["POST"])
def lumi_equip():
    data = _body()
    return pets.equip(_me(), data.get("op"), data.get("slot"), data.get("item", ""))


@api("/api/lumi/rename", methods=["POST"])
def lumi_rename():
    data = _body()
    return pets.rename(_me(), data.get("op"), data.get("nickname"))


@api("/api/lumi/play/start", methods=["POST"])
def lumi_play_start():
    return pets.start_game(_me(), _body().get("op"))


@api("/api/lumi/play/finish", methods=["POST"])
def lumi_play_finish():
    data = _body()
    return pets.finish_game(_me(), data.get("op"), data.get("game"), data.get("taps"))


@api("/api/lumi/seen", methods=["POST"])
def lumi_seen():
    data = _body()
    pets.mark_seen(_me(), data.get("ledger"), data.get("level"))
    return {"ok": True}


@api("/api/lumi/chat", methods=["GET", "POST"])
def lumi_chat():
    if request.method == "POST":
        data = _body()
        return chat.send(_me(), data.get("op"), data.get("message"), data.get("fee"), data.get("mode") != "free")
    with lumi_settings.new_session() as db:
        return {"ok": True, "turns": chat.recent_turns(db, _me()),
                "chat": chat.terms(db, _me(), lumi_settings.load(db))}


@api("/api/lumi/groom", methods=["POST"])
def lumi_groom():
    return pets.groom(_me(), _body().get("op"))


@api("/api/lumi/wardrobe")
def lumi_wardrobe():
    return _read(lambda db, pet, conf: {"skins": pets.skins(db, pet.user_id, conf),
                                        "state": pets.snapshot(db, pet, conf)})


@api("/api/lumi/quests")
def lumi_quests():
    return _read(lambda db, pet, conf: {"board": quests.board(db, pet, conf)})


@api("/api/lumi/quests/claim", methods=["POST"])
def lumi_quest_claim():
    data = _body()
    return quests.claim(_me(), data.get("op"), data.get("quest"))


@api("/api/lumi/quiz")
def lumi_quiz():
    return _read(lambda db, pet, conf: {"quiz": quiz.status(db, pet.user_id, conf)})


@api("/api/lumi/quiz/next", methods=["POST"])
def lumi_quiz_next():
    return quiz.next_question(_me())


@api("/api/lumi/quiz/answer", methods=["POST"])
def lumi_quiz_answer():
    data = _body()
    result = quiz.answer(_me(), data.get("attempt"), data.get("choice"))
    referral.try_settle(_me())
    return result


@api("/api/lumi/growth")
def lumi_growth():
    return _read(lambda db, pet, conf: {"growth": growth.status(db, pet), "state": pets.snapshot(db, pet, conf)})


@api("/api/lumi/growth/evolve", methods=["POST"])
def lumi_evolve():
    data = _body()
    return growth.evolve(_me(), data.get("op"), data.get("cost"))


@api("/api/lumi/growth/room", methods=["POST"])
def lumi_room():
    data = _body()
    return growth.upgrade_room(_me(), data.get("op"), data.get("cost"))


@api("/api/lumi/growth/upgrade", methods=["POST"])
def lumi_upgrade():
    data = _body()
    return growth.upgrade_skill(_me(), data.get("op"), data.get("code"), data.get("cost"))


@api("/api/lumi/growth/craft", methods=["POST"])
def lumi_craft():
    data = _body()
    return growth.craft(_me(), data.get("op"), data.get("item"))


@api("/api/lumi/train")
def lumi_train():
    return _read(lambda db, pet, conf: {"training": training.status(db, pet.user_id)})


@api("/api/lumi/train/start", methods=["POST"])
def lumi_train_start():
    return training.start(_me(), _body().get("op"))


@api("/api/lumi/train/finish", methods=["POST"])
def lumi_train_finish():
    data = _body()
    return training.finish(_me(), data.get("op"), data.get("lesson"), data.get("taps"))


@api("/api/lumi/expeditions")
def lumi_expeditions():
    return _read(lambda db, pet, conf: {"expeditions": expedition.status(db, pet)})


@api("/api/lumi/expeditions/start", methods=["POST"])
def lumi_expedition_start():
    data = _body()
    return expedition.start(_me(), data.get("op"), data.get("zone"))


@api("/api/lumi/expeditions/claim", methods=["POST"])
def lumi_expedition_claim():
    data = _body()
    return expedition.claim(_me(), data.get("op"), data.get("id"))


@api("/api/lumi/referral")
def lumi_referral():
    from services.telegram_customer_service import get_customer_bot_username

    bot = get_customer_bot_username()

    def work(db):
        _pet(db)
        return referral.summary(db, _me(), bot, lumi_settings.load(db))

    return {"ok": True, "referral": points.run(work)}


@api("/api/lumi/referral/redeem", methods=["POST"])
def lumi_referral_redeem():
    data = _body()
    result = referral.redeem(_me(), data.get("op"), data.get("code"))
    referral.try_settle(_me())
    return result


@api("/api/lumi/codex")
def lumi_codex():
    return _read(lambda db, pet, conf: {"codex": codex.book(db, pet, conf)})


@api("/api/lumi/leaderboard")
def lumi_leaderboard():
    return _read(lambda db, pet, conf: {"board": codex.leaderboard(db, pet.user_id)})
