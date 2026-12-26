"""The LUMI-DTH section of /admin. Session, CSRF and audit trail are the ones every admin route has."""
from __future__ import annotations

import logging
from functools import wraps

from flask import Blueprint, abort, g, jsonify, make_response, render_template, request

from routes.admin import admin_required, check_owner_password
from services.lumi import (admin_pets, ai_client, ai_pool, catalog, chat, clans, clock, gifts, health, liveops, outbox, pets,
                           points, settings as lumi_settings, staff, vouchers)
from validation import safe_json_dict

admin_lumi_bp = Blueprint("admin_lumi_bp", __name__)
logger = logging.getLogger("dth.lumi.admin")
ACTOR = "admin-web"


@admin_lumi_bp.route("/admin/lumi", methods=["GET"])
@admin_required
def admin_lumi_page():
    if not lumi_settings.pet_enabled():
        abort(404)
    resp = make_response(render_template(
        "admin/lumi.html", active_page="lumi", providers=lumi_settings.PROVIDERS,
        items=[item for item in catalog.ITEMS.values() if item.sold],
        token_limits=(lumi_settings.MIN_OUTPUT_TOKENS, lumi_settings.MAX_OUTPUT_TOKENS)))
    resp.headers["Cache-Control"] = "private, no-store, max-age=0"
    return resp


def api(rule: str, methods=("GET",)):
    def decorate(view):
        @admin_lumi_bp.route("/api/admin/lumi" + rule, methods=list(methods), endpoint=view.__name__)
        @admin_required
        @wraps(view)
        def wrapper(*args, **kwargs):
            status = 200
            if not lumi_settings.pet_enabled():
                body, status = {"ok": False, "msg": "LUMI đang tắt trên máy chủ (FEATURE_LUMI_PET)."}, 404
            else:
                try:
                    result = view(*args, **kwargs)
                    body, status = result if isinstance(result, tuple) else (result, 200)
                except lumi_settings.SettingsConflict as exc:
                    body, status = {"ok": False, "conflict": True, "msg": str(exc)}, 409
                except (lumi_settings.SettingsError, staff.StaffError) as exc:
                    body, status = {"ok": False, "msg": str(exc)}, 400
                except pets.ActionError as exc:
                    body, status = {"ok": False, "msg": exc.message}, exc.status
                except points.Busy:
                    body, status = {"ok": False, "msg": "Cơ sở dữ liệu đang bận. Thử lại sau vài giây."}, 503
                except Exception:
                    logger.exception("lumi_admin_failed route=%s", rule)
                    body, status = {"ok": False, "msg": "Máy chủ gặp lỗi, chưa có gì được lưu. Hãy thử lại."}, 500
            resp = jsonify(body)
            resp.headers["Cache-Control"] = "private, no-store"
            return resp, status
        return wrapper
    return decorate


def _audit(action: str, entity_id: str, before=None, after=None) -> None:
    from services.security_ops import log_admin_action

    log_admin_action(action=action, entity="lumi", entity_id=entity_id, before=before, after=after)


def _config(db) -> dict:
    conf = lumi_settings.load(db)
    return {**conf, "token": lumi_settings.token_status(db, conf["ai"]),
            "effective_prices": {item.code: lumi_settings.price_of(conf, item)
                                 for item in catalog.ITEMS.values() if item.sold}}


@api("/overview")
def admin_lumi_overview():
    with lumi_settings.new_session() as db:
        return {"ok": True, "overview": staff.overview(db)}


@api("/config")
def admin_lumi_config():
    with lumi_settings.new_session() as db:
        return {"ok": True, "config": _config(db)}


@api("/config/<section>", methods=["POST"])
def admin_lumi_save(section):
    data = safe_json_dict(request)
    token, delete_token = data.get("token"), data.get("delete_token") is True
    if section == "ai" and (token or delete_token):
        refused = check_owner_password(data.get("password"))
        if refused:
            return {"ok": False, "msg": refused[0]}, refused[1]
    with lumi_settings.new_session() as db:
        before = lumi_settings.load(db).get(section)
        try:
            version = int(data.get("version"))
        except (TypeError, ValueError):
            raise lumi_settings.SettingsError("Thiếu phiên bản cài đặt. Tải lại trang.") from None
        saved = lumi_settings.save(db, section, data.get("values") or {}, version, token=token,
                                   delete_token=delete_token)
        if section == "ai":
            health.reset_breaker(db)
        db.commit()
        config = _config(db)
    note = {"token_changed": True} if token else {"token_deleted": True} if delete_token else {}
    _audit("settings", section, before=before, after={**(saved[section] if isinstance(saved[section], dict) else {}), **note})
    return {"ok": True, "msg": "Đã lưu.", "config": config}


@api("/economy/preview", methods=["POST"])
def admin_lumi_economy_preview():
    g._admin_action_audited = True  # A calculation, nothing is written.
    with lumi_settings.new_session() as db:
        return {"ok": True, "preview": staff.economy_preview(db, safe_json_dict(request).get("values") or {})}


@api("/ai/test", methods=["POST"])
def admin_lumi_ai_test():
    """A real call with the form as it is now. Nothing is saved and no customer pays for it."""
    data = safe_json_dict(request)
    typed = lumi_settings.clean_token(data.get("token"))
    with lumi_settings.new_session() as db:
        saved = lumi_settings.load(db)
        draft = lumi_settings.normalize_ai({**saved["ai"], "enabled": False}, data.get("values") or {})
        wait = health.claim_test(db)
        db.commit()
        if wait:
            return {"ok": False, "msg": f"Bạn thử quá nhanh. Chờ {wait} giây rồi thử lại."}, 429
        token = typed or lumi_settings.token_for(db, draft)
    same = not typed and all(draft[name] == saved["ai"][name] for name in ("provider", "protocol", "base_url", "model", "temperature", "max_tokens"))
    result = {"target": draft["base_url"], "model": draft["model"], "provider": draft["provider"],
              "is_saved_config": same, "at": clock.now()}
    try:
        sample = {"nickname": "bạn", "level": 1, "title": "Mầm Sao Nhỏ", "points": 0, "mood": "calm", "streak": 1,
                  "stats": {"fullness": 70, "energy": 80, "happiness": 70, "cleanliness": 80}}
        reply = ai_client.ask(draft, token, chat.build_prompt(saved, sample, {}),
                              [{"role": "user", "content": "Chào LUMI, hôm nay cậu thế nào?"}])
        result.update(success=True, latency_ms=reply.latency_ms, reply=reply.text, emotion=reply.emotion,
                      message="Kết nối tốt, trả lời đúng định dạng.")
        code, latency = "", reply.latency_ms
    except ai_client.AIError as exc:
        code, latency = exc.code, None
        result.update(success=False, error_code=code, status=exc.status,
                      provider_reason=exc.reason, message=ai_client.diagnostic_message(exc, draft["provider"]))
    event = health.record(health.AI if same else health.AI_DRAFT, code, latency)
    if event:
        health.alert_staff(event, code)
    _audit("test", "ai", after={"provider": draft["provider"], "model": draft["model"], "ok": result["success"],
                                "code": code, "draft": not same})
    return {"ok": True, "result": result}


@api("/ai/gemini-models", methods=["POST"])
def admin_lumi_gemini_models():
    """Check key separately from generation. No customer charges or settings writes."""
    data = safe_json_dict(request)
    typed = lumi_settings.clean_token(data.get("token"))
    with lumi_settings.new_session() as db:
        saved = lumi_settings.load(db)
        draft = lumi_settings.normalize_ai({**saved["ai"], "enabled": False}, data.get("values") or {})
        if draft["provider"] != "gemini":
            raise lumi_settings.SettingsError("Chỉ hỗ trợ tải danh sách từ Google Gemini.")
        wait = health.claim_test(db)
        db.commit()
        if wait:
            return {"ok": False, "msg": f"Bạn thử quá nhanh. Chờ {wait} giây rồi thử lại."}, 429
        token = typed or lumi_settings.token_for(db, draft)
    try:
        models, partial = ai_client.list_gemini_models(token)
        result = {"success": True, "models": models, "partial": partial, "message":
                  "Google đã chấp nhận API key khi đọc danh sách model. Hãy chọn model và kiểm tra tạo nội dung trước khi lưu."}
    except ai_client.AIError as exc:
        result = {"success": False, "error_code": exc.code, "status": exc.status,
                  "provider_reason": exc.reason, "message": ai_client.diagnostic_message(exc, "gemini")}
    _audit("list_models", "ai", after={"provider": "gemini", "ok": result["success"],
                                      "code": result.get("error_code", "")})
    return {"ok": True, "result": result}


@api("/customers")
def admin_lumi_customers():
    query = request.args.get("q", "")
    with lumi_settings.new_session() as db:
        order = staff.explain_order(db, query)
        cards = [staff.customer_card(db, user) for user in staff.find_customers(db, query)]
        entries = staff.ledger(db, order_id=order["order_id"]) if order else []
        return {"ok": True, "customers": cards, "order": order, "order_entries": entries}


@api("/ledger")
def admin_lumi_ledger():
    before = request.args.get("before", "")
    with lumi_settings.new_session() as db:
        return {"ok": True, "entries": staff.ledger(
            db, user_id=request.args.get("user", "")[:64],
            before=int(before) if before.isdigit() and len(before) < 19 else None)}


@api("/sync/preview", methods=["POST"])
def admin_lumi_sync_preview():
    g._admin_action_audited = True  # Counting only.
    data = safe_json_dict(request)
    with lumi_settings.new_session() as db:
        return {"ok": True, "preview": staff.preview_sync(db, data.get("scope"), str(data.get("cursor") or ""))}


@api("/sync/run", methods=["POST"])
def admin_lumi_sync_run():
    if not lumi_settings.points_enabled():
        raise staff.StaffError("Cộng điểm đang tắt trên máy chủ (FEATURE_LUMI_POINTS).")
    data = safe_json_dict(request)
    result = staff.run_sync(data.get("scope"), data.get("confirm"), str(data.get("cursor") or ""))
    _audit("sync", str(data.get("scope") or ""), after={key: result[key] for key in ("accounts", "points", "finished")})
    return {"ok": True, "result": result}


@api("/points/adjust", methods=["POST"])
def admin_lumi_adjust():
    data = safe_json_dict(request)
    result = staff.adjust(data.get("user"), data.get("points"), data.get("reason"), data.get("op"), ACTOR)
    if not result["replayed"]:
        _audit("points", str(data.get("user")), after={"points": data.get("points"), "reason": data.get("reason"),
                                                       "balance": result["balance"]})
    return {"ok": True, "msg": "Đã ghi sổ." if not result["replayed"] else "Thao tác này đã được ghi trước đó.", **result}


@api("/cases")
def admin_lumi_cases():
    with lumi_settings.new_session() as db:
        return {"ok": True, "cases": staff.open_cases(db)}


@api("/cases/<int:case_id>", methods=["POST"])
def admin_lumi_case(case_id):
    waive = safe_json_dict(request).get("decision") != "collect"
    try:
        result = points.run(lambda db: points.settle_case(db, case_id, actor=ACTOR, waive=waive))
    except points.NotEnoughPoints:
        raise staff.StaffError("Khách chưa đủ điểm để thu hồi. Bạn có thể bỏ qua ca này hoặc chờ thêm.") from None
    if not result["ok"]:
        raise staff.StaffError(result["message"])
    _audit("case", str(case_id), after={"decision": "waive" if waive else "collect"})
    return {"ok": True, "msg": result["message"]}


@api("/messages/retry", methods=["POST"])
def admin_lumi_retry_messages():
    """Send what Telegram did not take. Points and pets are not touched."""
    if not lumi_settings.bots_enabled():
        raise staff.StaffError("Phần bot đang tắt trên máy chủ (FEATURE_LUMI_BOTS).")
    waiting = points.run(outbox.revive_failed)
    sent = outbox.deliver(waiting)
    return {"ok": True, "msg": f"Đã gửi {sent}/{len(waiting)} tin.", "sent": sent}


# --- Pets: numbers, the list, one pet, gifts ---------------------------------------------------------------

def _filters(source) -> dict:
    return {name: str(source.get(name) or "") for name in ("q", "status", "rarity", "stage", "page")}


@api("/pets/analytics")
def admin_lumi_pet_analytics():
    with lumi_settings.new_session() as db:
        return {"ok": True, "analytics": admin_pets.analytics(db)}


@api("/pets/choices")
def admin_lumi_pet_choices():
    return {"ok": True, "choices": admin_pets.choices()}


@api("/pets")
def admin_lumi_pet_list():
    with lumi_settings.new_session() as db:
        return {"ok": True, **admin_pets.list_pets(db, _filters(request.args))}


@api("/pets/<user_id>")
def admin_lumi_pet_detail(user_id):
    with lumi_settings.new_session() as db:
        return {"ok": True, "pet": admin_pets.detail(db, user_id[:64])}


def _record(action: str, user_id: str, result: dict, before=None, after=None) -> None:
    if result["replayed"]:
        g._admin_action_audited = True  # Recorded when it was first done.
    else:
        _audit(action, user_id, before=before, after=after)


@api("/pets/<user_id>/edit", methods=["POST"])
def admin_lumi_pet_edit(user_id):
    data = safe_json_dict(request)
    result = admin_pets.edit(user_id[:64], data.get("changes"), data.get("reason"), data.get("op"), ACTOR)
    _record("pet_edit", user_id, result, before=result["before"],
            after={**result["after"], "reason": data.get("reason")})
    return {"ok": True, "msg": "Đã lưu thay đổi.", **result}


@api("/pets/<user_id>/grant", methods=["POST"])
def admin_lumi_pet_grant(user_id):
    data = safe_json_dict(request)
    result = admin_pets.grant(user_id[:64], data.get("items"), data.get("points"), data.get("reason"), data.get("op"), ACTOR)
    _record("pet_grant", user_id, result, after={"items": result["given"], "points": result["points"], "reason": data.get("reason")})
    return {"ok": True, "msg": "Đã tặng quà." if not result["replayed"] else "Quà này đã được tặng trước đó.", **result}


@api("/pets/<user_id>/revoke", methods=["POST"])
def admin_lumi_pet_revoke(user_id):
    data = safe_json_dict(request)
    result = admin_pets.revoke(user_id[:64], data.get("code"), data.get("quantity"), data.get("reason"), data.get("op"))
    _record("pet_revoke", user_id, result, after={"code": result["code"], "taken": result["taken"], "reason": data.get("reason")})
    return {"ok": True, "msg": f"Đã thu hồi {result['taken']} {result['name']}.", **result}


@api("/pets/bulk/preview", methods=["POST"])
def admin_lumi_pet_bulk_preview():
    g._admin_action_audited = True  # Counting only.
    data = safe_json_dict(request)
    with lumi_settings.new_session() as db:
        return {"ok": True, "preview": admin_pets.bulk_preview(db, data.get("filters"), data.get("items"), data.get("points"))}


@api("/pets/bulk/run", methods=["POST"])
def admin_lumi_pet_bulk_run():
    """A gift to many accounts at once: the owner password is asked again."""
    data = safe_json_dict(request)
    refused = check_owner_password(data.get("password"))
    if refused:
        return {"ok": False, "msg": refused[0]}, refused[1]
    result = admin_pets.bulk_grant(data.get("filters"), data.get("items"), data.get("points"), data.get("reason"),
                                   data.get("op"), ACTOR, str(data.get("cursor") or ""))
    _audit("pet_bulk_grant", str(data.get("op"))[:64], after={
        "filters": data.get("filters"), "items": data.get("items"), "points": data.get("points"),
        "reason": data.get("reason"), "accounts": result["accounts"], "finished": result["finished"]})
    return {"ok": True, "result": result}


@api("/quests")
def admin_lumi_quests():
    with lumi_settings.new_session() as db:
        return {"ok": True, **admin_pets.quest_config(db)}


@api("/quiz-logs")
def admin_lumi_quiz_logs():
    with lumi_settings.new_session() as db:
        return {"ok": True, **admin_pets.quiz_logs(db, {"user": request.args.get("user", ""), "page": request.args.get("page", "")})}


@api("/referrals")
def admin_lumi_referrals():
    with lumi_settings.new_session() as db:
        return {"ok": True, **admin_pets.referrals(db, _filters(request.args))}


@api("/referrals/<int:referral_id>/reject", methods=["POST"])
def admin_lumi_referral_reject(referral_id):
    result = admin_pets.reject_referral(referral_id, safe_json_dict(request).get("reason"))
    _audit("referral_reject", str(referral_id), after=result)
    return {"ok": True, "msg": "Đã hủy lời mời."}


# --- Backup tokens -------------------------------------------------------------------------------------------

def _owner(data: dict):
    """The refusal for a wrong owner password, or None."""
    refused = check_owner_password(data.get("password"))
    return ({"ok": False, "msg": refused[0]}, refused[1]) if refused else None


def _pool(db) -> dict:
    return {"keys": ai_pool.listing(db), "max": ai_pool.MAX_KEYS, "usage": ai_pool.usage(db)}


@api("/ai/keys")
def admin_lumi_ai_keys():
    with lumi_settings.new_session() as db:
        return {"ok": True, **_pool(db)}


@api("/ai/keys", methods=["POST"])
def admin_lumi_ai_key_add():
    return _save_key(safe_json_dict(request), None)


@api("/ai/keys/<int:key_id>", methods=["POST"])
def admin_lumi_ai_key_edit(key_id):
    return _save_key(safe_json_dict(request), key_id)


def _save_key(data: dict, key_id: int | None):
    """The password is asked for whatever sends the shop's token somewhere else; switching off is not."""
    if set(data) - {"enabled"} or data.get("enabled") is not False:
        refused = _owner(data)
        if refused:
            return refused
    with lumi_settings.new_session() as db:
        saved = ai_pool.save(db, data, key_id)
        db.commit()
        view = _pool(db)
    _audit("ai_key", str(saved["id"]), after={**{name: saved[name] for name in ("label", "provider", "model", "enabled")},
                                              "token_changed": bool(data.get("token"))})
    return {"ok": True, "msg": "Đã lưu token dự phòng.", **view}


@api("/ai/keys/<int:key_id>/delete", methods=["POST"])
def admin_lumi_ai_key_delete(key_id):
    refused = _owner(safe_json_dict(request))
    if refused:
        return refused
    with lumi_settings.new_session() as db:
        gone = ai_pool.remove(db, key_id)
        db.commit()
        view = _pool(db)
    _audit("ai_key_delete", str(key_id), before={name: gone[name] for name in ("label", "provider", "model")})
    return {"ok": True, "msg": "Đã xóa token dự phòng.", **view}


@api("/ai/keys/order", methods=["POST"])
def admin_lumi_ai_key_order():
    order = safe_json_dict(request).get("order")
    with lumi_settings.new_session() as db:
        ai_pool.move(db, order)
        db.commit()
        view = _pool(db)
    _audit("ai_key_order", "pool", after={"order": order})
    return {"ok": True, "msg": "Đã đổi thứ tự.", **view}


@api("/ai/keys/<int:key_id>/test", methods=["POST"])
def admin_lumi_ai_key_test(key_id):
    with lumi_settings.new_session() as db:
        wait = health.claim_test(db)
        db.commit()
    if wait:
        return {"ok": False, "msg": f"Bạn thử quá nhanh. Chờ {wait} giây rồi thử lại."}, 429
    result = ai_pool.test(key_id)
    _audit("ai_key_test", str(key_id), after={"ok": result["success"], "code": result.get("error_code", "")})
    with lumi_settings.new_session() as db:
        return {"ok": True, "result": result, **_pool(db)}


# --- The adventure --------------------------------------------------------------------------------------------

@api("/live")
def admin_lumi_live():
    with lumi_settings.new_session() as db:
        return {"ok": True, "live": liveops.today(db), "vouchers": vouchers.log(db), "gifts": gifts.listing(db),
                "server_time": clock.now()}


@api("/gifts", methods=["POST"])
def admin_lumi_gift_create():
    """A present for the mailbox of one customer or of everybody. The whole server needs the password again."""
    data = safe_json_dict(request)
    user_id = str(data.get("user") or "")[:64]
    if not user_id:
        refused = _owner(data)
        if refused:
            return refused
    chosen = data.get("items") if isinstance(data.get("items"), list) else []
    gift = gifts.create(data.get("op"), user_id=user_id or None, title=data.get("title"), text=data.get("text") or "",
                        items=[[entry.get("code"), entry.get("quantity")] for entry in chosen if isinstance(entry, dict)],
                        amount=data.get("points") or 0, days=data.get("days"), actor=ACTOR)
    _record("gift", str(gift["id"]), {"replayed": gift.get("replayed", False)}, after={
        "for": user_id or "all", "title": gift["title"], "points": gift["points"], "days": data.get("days"),
        "items": {entry["code"]: entry["quantity"] for entry in gift["items"]}})
    with lumi_settings.new_session() as db:
        return {"ok": True, "msg": "Đã gửi quà vào hộp thư.", "gift": gift, "gifts": gifts.listing(db)}


@api("/gifts/<int:gift_id>/cancel", methods=["POST"])
def admin_lumi_gift_cancel(gift_id):
    gift = gifts.cancel(gift_id)
    _audit("gift_cancel", str(gift_id), after={"title": gift["title"]})
    with lumi_settings.new_session() as db:
        return {"ok": True, "msg": "Đã thu lại quà chưa mở. Quà đã mở vẫn thuộc về khách.", "gifts": gifts.listing(db)}


@api("/clans")
def admin_lumi_clans():
    with lumi_settings.new_session() as db:
        return {"ok": True, "clans": clans.listing(db, request.args.get("q", ""), 50)}


@api("/clans/<int:clan_id>/disband", methods=["POST"])
def admin_lumi_clan_disband(clan_id):
    reason = admin_pets.clean_reason(safe_json_dict(request).get("reason"))
    before = points.run(lambda db: clans.disband(db, clan_id))
    _audit("clan_disband", str(clan_id), before=before, after={"reason": reason})
    return {"ok": True, "msg": f"Đã giải tán bang {before['name']}."}
