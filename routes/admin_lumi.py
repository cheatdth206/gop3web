"""The LUMI-DTH section of /admin. Session, CSRF and audit trail are the ones every admin route has."""
from __future__ import annotations

import logging
from functools import wraps

from flask import Blueprint, abort, g, jsonify, make_response, render_template, request

from routes.admin import admin_required, check_owner_password
from services.lumi import ai_client, catalog, chat, clock, health, outbox, points, settings as lumi_settings, staff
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
