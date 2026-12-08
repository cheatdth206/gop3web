# -*- coding: utf-8 -*-
"""
Phase 19 (Batch C — Track 3): Admin Web Console & API for Telegram Customer Broadcast Hub.

Routes (all protected by @admin_required + CSRF + private, no-store):
- GET  /admin/telegram-broadcast
- GET  /api/admin/telegram-broadcast/overview
- POST /api/admin/telegram-broadcast/campaigns
- POST /api/admin/telegram-broadcast/campaigns/<int:cid>/test
- POST /api/admin/telegram-broadcast/campaigns/<int:cid>/send-batch
- POST /api/admin/telegram-broadcast/campaigns/<int:cid>/cancel
- POST /api/admin/telegram-broadcast/preview-test
"""

from __future__ import annotations

import importlib
import logging
from typing import Any

from flask import Blueprint, jsonify, make_response, request, session

logger = logging.getLogger(__name__)

import models
from routes.admin import _render_admin_subpage, admin_required
from validation import safe_int, safe_json_dict, safe_str

telegram_broadcast_bp = Blueprint("telegram_broadcast", __name__)

_NO_STORE_VALUE = "private, no-cache, no-store, must-revalidate, max-age=0"

_FALLBACK_TEMPLATES = [
    {
        "key": "giftcode",
        "label": "GiftCode Tri Ân",
        "title": "GiftCode Tri Ân Khách Hàng DTH206",
        "message_html": (
            "<b>QUÀ TẶNG GIFTCODE TRI ÂN TỪ DTH206</b>\n\n"
            "Nhập mã quà tặng ngay hôm nay để nhận ưu đãi hoàn toàn miễn phí cho tài khoản của bạn.\n"
            "<i>Số lượng có hạn — bấm nút bên dưới để đổi quà ngay!</i>"
        ),
        "photo_url": "",
        "cta_label": "Nhận GiftCode Ngay",
        "cta_url": "https://dth206.vercel.app/?tab=giftcode",
    },
    {
        "key": "flash_sale",
        "label": "Flash Sale Giảm Sốc",
        "title": "Flash Sale Combo & Tăng Tương Tác DTH206",
        "message_html": (
            "<b>FLASH SALE ƯU ĐÃI CỰC SỐC TẠI DTH206</b>\n\n"
            "Giảm sâu các gói Tăng Độ Hot Liên Quân, Locket Gold và Tăng Tương Tác MXH.\n"
            "Thanh toán VietQR duyệt tự động chỉ 5–15 giây!"
        ),
        "photo_url": "",
        "cta_label": "Săn Deal Ngay",
        "cta_url": "https://dth206.vercel.app/",
    },
    {
        "key": "announcement",
        "label": "Thông Báo Hệ Thống",
        "title": "Thông Báo Cập Nhật Từ DTH206",
        "message_html": (
            "<b>THÔNG BÁO MỚI TỪ HỆ THỐNG DTH206</b>\n\n"
            "Hệ thống vừa nâng cấp tốc độ xử lý đơn và bổ sung nhiều công cụ miễn phí mới cho thành viên.\n"
            "Cảm ơn bạn đã luôn đồng hành cùng DTH206!"
        ),
        "photo_url": "",
        "cta_label": "Khám Phá DTH206",
        "cta_url": "https://dth206.vercel.app/",
    },
]


def _apply_no_store(resp):
    resp.headers["Cache-Control"] = _NO_STORE_VALUE
    resp.headers["Pragma"] = "no-cache"
    resp.headers["Expires"] = "0"
    return resp


def _no_store_json(payload: dict, status_code: int = 200):
    return _apply_no_store(make_response(jsonify(payload), status_code))


def _load_broadcast_service():
    try:
        return importlib.import_module("services.telegram_broadcast_service")
    except Exception:
        return None


def _get_bot_readiness() -> dict:
    try:
        cust_svc = importlib.import_module("services.telegram_customer_service")
        admin_fn = getattr(cust_svc, "get_customer_bot_admin_status", None)
        if callable(admin_fn):
            st = admin_fn() or {}
            if isinstance(st, dict):
                return st
        fn = getattr(cust_svc, "get_customer_bot_status", None)
        if callable(fn):
            st = fn() or {}
            return {
                "configured": bool(st.get("configured")),
                "has_token": bool(st.get("has_token")),
                "has_webhook_secret": bool(st.get("has_webhook_secret")),
                "webhook_path": str(st.get("webhook_path") or "/api/telegram/customer-webhook"),
                "bot_username": "huonglyai_bot",
            }
    except Exception:
        pass
    return {
        "configured": False,
        "has_token": False,
        "has_webhook_secret": False,
        "webhook_path": "/api/telegram/customer-webhook",
        "bot_username": "huonglyai_bot",
    }


def _normalize_templates(raw_templates: Any) -> list[dict]:
    items: list[dict] = []
    if isinstance(raw_templates, dict):
        for key, val in raw_templates.items():
            if not isinstance(val, dict):
                continue
            items.append(
                {
                    "key": str(val.get("key") or key).strip(),
                    "label": str(val.get("label") or val.get("name") or val.get("title") or key).strip(),
                    "title": str(val.get("title") or val.get("label") or key).strip(),
                    "message_html": str(val.get("message_html") or val.get("text") or ""),
                    "photo_url": str(val.get("photo_url") or ""),
                    "cta_label": str(val.get("cta_label") or ""),
                    "cta_url": str(val.get("cta_url") or ""),
                }
            )
    elif isinstance(raw_templates, (list, tuple)):
        for idx, val in enumerate(raw_templates):
            if not isinstance(val, dict):
                continue
            k = str(val.get("key") or val.get("id") or f"tpl_{idx + 1}").strip()
            items.append(
                {
                    "key": k,
                    "label": str(val.get("label") or val.get("name") or val.get("title") or k).strip(),
                    "title": str(val.get("title") or val.get("label") or k).strip(),
                    "message_html": str(val.get("message_html") or val.get("text") or ""),
                    "photo_url": str(val.get("photo_url") or ""),
                    "cta_label": str(val.get("cta_label") or ""),
                    "cta_url": str(val.get("cta_url") or ""),
                }
            )
    return items or list(_FALLBACK_TEMPLATES)


def _strip_secret_keys(obj: Any) -> Any:
    if isinstance(obj, dict):
        out = {}
        for k, v in obj.items():
            kl = str(k or "").lower()
            if any(sec in kl for sec in ("token", "secret", "password", "api_key")):
                if kl in ("has_token", "has_webhook_secret"):
                    out[k] = bool(v)
                elif kl == "token_masked":
                    raw_m = str(v or "").strip()
                    if raw_m and "••" not in raw_m:
                        raw_m = ("••••••••" + raw_m[-4:]) if len(raw_m) > 4 else "••••••••"
                    out[k] = raw_m
                elif kl in ("token_source", "secret_source"):
                    out[k] = str(v or "")
                continue
            out[k] = _strip_secret_keys(v)
        return out
    if isinstance(obj, list):
        return [_strip_secret_keys(x) for x in obj]
    return obj


def _current_admin_actor() -> str:
    return safe_str(session.get("admin_username") or "admin", max_len=64) or "admin"


def _is_valid_optional_http_url(raw_url: str) -> bool:
    val = str(raw_url or "").strip()
    if not val:
        return True
    low = val.lower()
    if not low.startswith(("http://", "https://")):
        return False
    if any(ch in val for ch in ('"', "'", "<", ">", "`", " ", "\t", "\r", "\n")):
        return False
    return True


@telegram_broadcast_bp.route("/admin/telegram-broadcast", methods=["GET"])
def admin_telegram_broadcast_page():
    resp = make_response(_render_admin_subpage("admin/telegram_broadcast.html", "telegram_broadcast"))
    return _apply_no_store(resp)


@telegram_broadcast_bp.route("/api/admin/telegram-broadcast/overview", methods=["GET"])
@admin_required
def api_admin_broadcast_overview():
    svc = _load_broadcast_service()
    db = models.SessionLocal()
    try:
        if svc is not None and callable(getattr(svc, "backfill_subscribers_from_sessions", None)):
            svc.backfill_subscribers_from_sessions(db=db)

        if svc is not None and callable(getattr(svc, "get_broadcast_audience_stats", None)):
            audience_stats = svc.get_broadcast_audience_stats(db=db) or {}
        else:
            total = db.query(models.TelegramSubscriber).count()
            active = (
                db.query(models.TelegramSubscriber)
                .filter(
                    models.TelegramSubscriber.is_subscribed == True,  # noqa: E712
                    models.TelegramSubscriber.is_blocked == False,  # noqa: E712
                )
                .count()
            )
            muted = (
                db.query(models.TelegramSubscriber)
                .filter(
                    models.TelegramSubscriber.is_subscribed == False,  # noqa: E712
                    models.TelegramSubscriber.is_blocked == False,  # noqa: E712
                )
                .count()
            )
            blocked = (
                db.query(models.TelegramSubscriber)
                .filter(models.TelegramSubscriber.is_blocked == True)  # noqa: E712
                .count()
            )
            with_zalo = (
                db.query(models.TelegramSubscriber)
                .filter(models.TelegramSubscriber.zalo_phone != "")
                .count()
            )
            audience_stats = {
                "total_subscribers": total,
                "active_reachable": active,
                "muted_count": muted,
                "blocked_count": blocked,
                "with_zalo_count": with_zalo,
            }

        if svc is not None and callable(getattr(svc, "list_campaigns", None)):
            campaigns = svc.list_campaigns(limit=30, db=db) or []
        else:
            rows = (
                db.query(models.TelegramBroadcastCampaign)
                .order_by(models.TelegramBroadcastCampaign.id.desc())
                .limit(30)
                .all()
            )
            campaigns = [r.to_dict() for r in rows]

        sub_rows = (
            db.query(models.TelegramSubscriber)
            .order_by(
                models.TelegramSubscriber.last_active_at.desc(),
                models.TelegramSubscriber.id.desc(),
            )
            .limit(30)
            .all()
        )
        recent_subscribers = [s.to_dict() for s in sub_rows]

        templates = _normalize_templates(getattr(svc, "BROADCAST_TEMPLATES", None) if svc is not None else None)
        bot_status = _get_bot_readiness()

        return _no_store_json(
            _strip_secret_keys(
                {
                    "ok": True,
                    "success": True,
                    "audience_stats": audience_stats,
                    "templates": templates,
                    "campaigns": campaigns,
                    "recent_subscribers": recent_subscribers,
                    "bot_status": bot_status,
                }
            )
        )
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


@telegram_broadcast_bp.route("/api/admin/telegram-broadcast/sync-webhook", methods=["POST"])
@admin_required
def api_admin_sync_customer_webhook():
    """1-click verify Customer Bot token via getMe, save DB Setting, setWebhook & getWebhookInfo."""
    try:
        cust_svc = importlib.import_module("services.telegram_customer_service")
    except Exception:
        return _no_store_json(
            {"ok": False, "success": False, "msg": "Dịch vụ Customer Telegram Bot chưa sẵn sàng."},
            503,
        )

    data = safe_json_dict(request)
    raw_token = str(data.get("bot_token") or data.get("token") or "").strip()
    raw_username = safe_str(data.get("bot_username") or data.get("username") or "", max_len=120)

    db = models.SessionLocal()
    try:
        res = cust_svc.sync_customer_bot_webhook(
            bot_token=raw_token,
            bot_username=raw_username,
            db=db,
        ) or {}
        ok = bool(res.get("ok"))
        status_code = 200 if ok else int(res.get("status_code") or 400)
        return _no_store_json(_strip_secret_keys(res), status_code)
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


@telegram_broadcast_bp.route("/api/admin/telegram-broadcast/campaigns", methods=["POST"])
@admin_required
def api_admin_create_broadcast_campaign():
    svc = _load_broadcast_service()
    if svc is None or not callable(getattr(svc, "create_campaign", None)):
        return _no_store_json(
            {"ok": False, "success": False, "msg": "Dịch vụ Telegram Broadcast chưa sẵn sàng."},
            503,
        )

    data = safe_json_dict(request)
    title = safe_str(data.get("title"), max_len=160)
    message_html = str(data.get("message_html") or "").strip()
    photo_url = safe_str(data.get("photo_url"), max_len=512)
    cta_label = safe_str(data.get("cta_label"), max_len=80)
    cta_url = safe_str(data.get("cta_url"), max_len=512)
    target_segment = safe_str(data.get("target_segment") or "all_active", max_len=40) or "all_active"

    if not title:
        return _no_store_json(
            {"ok": False, "success": False, "msg": "Vui lòng nhập tiêu đề chiến dịch."},
            400,
        )
    if not message_html:
        return _no_store_json(
            {"ok": False, "success": False, "msg": "Vui lòng nhập nội dung tin nhắn gửi khách."},
            400,
        )
    if not _is_valid_optional_http_url(photo_url):
        return _no_store_json(
            {"ok": False, "success": False, "msg": "URL ảnh đính kèm phải bắt đầu bằng https:// hoặc http://."},
            400,
        )
    if not _is_valid_optional_http_url(cta_url):
        return _no_store_json(
            {"ok": False, "success": False, "msg": "URL nút CTA phải bắt đầu bằng https:// hoặc http://."},
            400,
        )

    db = models.SessionLocal()
    try:
        campaign = svc.create_campaign(
            title=title,
            message_html=message_html,
            photo_url=photo_url,
            cta_label=cta_label,
            cta_url=cta_url,
            target_segment=target_segment,
            created_by=_current_admin_actor(),
            db=db,
        )
        return _no_store_json(
            _strip_secret_keys(
                {
                    "ok": True,
                    "success": True,
                    "campaign": campaign,
                    "msg": f"Đã tạo chiến dịch #{campaign.get('id')} ({campaign.get('total_targets', 0)} khách mục tiêu).",
                }
            ),
            201,
        )
    except ValueError as exc:
        db.rollback()
        return _no_store_json({"ok": False, "success": False, "msg": str(exc)}, 400)
    except Exception:
        db.rollback()
        return _no_store_json(
            {"ok": False, "success": False, "msg": "Không thể tạo chiến dịch lúc này."},
            500,
        )
    finally:
        db.close()


@telegram_broadcast_bp.route("/api/admin/telegram-broadcast/preview-test", methods=["POST"])
@admin_required
def api_admin_preview_test_broadcast():
    """Send an unsaved composer draft directly to Admin's Telegram chat for visual verification."""
    svc = _load_broadcast_service()
    if svc is None or not callable(getattr(svc, "send_test_to_admin", None)):
        return _no_store_json(
            {"ok": False, "success": False, "msg": "Dịch vụ Telegram Broadcast chưa sẵn sàng."},
            503,
        )

    data = safe_json_dict(request)
    preview_payload = {
        "title": safe_str(data.get("title"), max_len=160),
        "message_html": str(data.get("message_html") or "").strip(),
        "photo_url": safe_str(data.get("photo_url"), max_len=512),
        "cta_label": safe_str(data.get("cta_label"), max_len=80),
        "cta_url": safe_str(data.get("cta_url"), max_len=512),
    }
    if not preview_payload["message_html"]:
        return _no_store_json(
            {"ok": False, "success": False, "msg": "Vui lòng nhập nội dung tin nhắn trước khi gửi thử."},
            400,
        )
    if not _is_valid_optional_http_url(preview_payload["photo_url"]):
        return _no_store_json(
            {"ok": False, "success": False, "msg": "URL ảnh đính kèm phải bắt đầu bằng https:// hoặc http://."},
            400,
        )
    if not _is_valid_optional_http_url(preview_payload["cta_url"]):
        return _no_store_json(
            {"ok": False, "success": False, "msg": "URL nút CTA phải bắt đầu bằng https:// hoặc http://."},
            400,
        )

    db = models.SessionLocal()
    try:
        result = svc.send_test_to_admin(preview_payload=preview_payload, db=db) or {}
        ok = bool(result.get("ok") or result.get("success"))
        status_code = 200 if ok else int(result.get("status_code") or 400)
        return _no_store_json(
            _strip_secret_keys(
                {
                    **result,
                    "ok": ok,
                    "success": ok,
                    "msg": result.get("msg")
                    or ("Đã gửi bản tin thử tới Telegram Admin!" if ok else "Không thể gửi tin thử tới Admin."),
                }
            ),
            status_code,
        )
    except ValueError as exc:
        db.rollback()
        return _no_store_json({"ok": False, "success": False, "msg": str(exc)}, 400)
    except Exception as exc:
        db.rollback()
        logger.exception("[api_admin_preview_test_broadcast] error: %s", exc)
        return _no_store_json(
            {"ok": False, "success": False, "msg": "Không thể gửi tin thử tới Admin lúc này."},
            500,
        )
    finally:
        db.close()


@telegram_broadcast_bp.route("/api/admin/telegram-broadcast/campaigns/<int:cid>/test", methods=["POST"])
@admin_required
def api_admin_test_broadcast_campaign(cid: int):
    svc = _load_broadcast_service()
    if svc is None or not callable(getattr(svc, "send_test_to_admin", None)):
        return _no_store_json(
            {"ok": False, "success": False, "msg": "Dịch vụ Telegram Broadcast chưa sẵn sàng."},
            503,
        )

    db = models.SessionLocal()
    try:
        result = svc.send_test_to_admin(campaign_id=cid, db=db) or {}
        ok = bool(result.get("ok") or result.get("success"))
        if not ok and result.get("not_found"):
            return _no_store_json(
                {"ok": False, "success": False, "msg": result.get("msg") or "Không tìm thấy chiến dịch."},
                404,
            )
        status_code = 200 if ok else int(result.get("status_code") or 400)
        return _no_store_json(
            _strip_secret_keys(
                {
                    **result,
                    "ok": ok,
                    "success": ok,
                    "msg": result.get("msg")
                    or (f"Đã gửi tin thử chiến dịch #{cid} tới Telegram Admin!" if ok else "Gửi tin thử thất bại."),
                }
            ),
            status_code,
        )
    except ValueError as exc:
        db.rollback()
        return _no_store_json({"ok": False, "success": False, "msg": str(exc)}, 400)
    except Exception as exc:
        db.rollback()
        logger.exception("[api_admin_test_broadcast_campaign] error: %s", exc)
        return _no_store_json(
            {"ok": False, "success": False, "msg": "Không thể gửi tin thử chiến dịch lúc này."},
            500,
        )
    finally:
        db.close()


@telegram_broadcast_bp.route("/api/admin/telegram-broadcast/campaigns/<int:cid>/send-batch", methods=["POST"])
@admin_required
def api_admin_send_broadcast_batch(cid: int):
    svc = _load_broadcast_service()
    if svc is None or not callable(getattr(svc, "execute_campaign_batch", None)):
        return _no_store_json(
            {"ok": False, "success": False, "msg": "Dịch vụ Telegram Broadcast chưa sẵn sàng."},
            503,
        )

    data = safe_json_dict(request)
    batch_size = safe_int(data.get("batch_size"), default=25, min_v=1, max_v=50)

    db = models.SessionLocal()
    try:
        result = svc.execute_campaign_batch(campaign_id=cid, batch_size=batch_size, db=db) or {}
        ok = bool(result.get("ok", True) and result.get("success", True))
        if result.get("not_found"):
            return _no_store_json(
                {"ok": False, "success": False, "msg": result.get("msg") or "Không tìm thấy chiến dịch."},
                404,
            )
        status_code = 200 if ok else int(result.get("status_code") or 400)
        remaining = int(result.get("remaining_count") or 0)
        has_more = bool(result.get("has_more", remaining > 0))
        return _no_store_json(
            _strip_secret_keys(
                {
                    **result,
                    "ok": ok,
                    "success": ok,
                    "remaining_count": remaining,
                    "has_more": has_more,
                }
            ),
            status_code,
        )
    except ValueError as exc:
        db.rollback()
        return _no_store_json({"ok": False, "success": False, "msg": str(exc)}, 400)
    except Exception as exc:
        db.rollback()
        logger.exception("[api_admin_send_broadcast_batch] error: %s", exc)
        return _no_store_json(
            {"ok": False, "success": False, "msg": "Không thể phát lô broadcast lúc này."},
            500,
        )
    finally:
        db.close()


@telegram_broadcast_bp.route("/api/admin/telegram-broadcast/campaigns/<int:cid>/cancel", methods=["POST"])
@admin_required
def api_admin_cancel_broadcast_campaign(cid: int):
    svc = _load_broadcast_service()
    if svc is None or not callable(getattr(svc, "cancel_campaign", None)):
        return _no_store_json(
            {"ok": False, "success": False, "msg": "Dịch vụ Telegram Broadcast chưa sẵn sàng."},
            503,
        )

    db = models.SessionLocal()
    try:
        campaign = svc.cancel_campaign(campaign_id=cid, db=db)
        if not campaign:
            return _no_store_json(
                {"ok": False, "success": False, "msg": f"Không tìm thấy chiến dịch #{cid}."},
                404,
            )
        return _no_store_json(
            _strip_secret_keys(
                {
                    "ok": True,
                    "success": True,
                    "campaign": campaign,
                    "msg": f"Đã hủy chiến dịch #{cid}.",
                }
            )
        )
    except ValueError as exc:
        db.rollback()
        return _no_store_json({"ok": False, "success": False, "msg": str(exc)}, 400)
    except Exception as exc:
        db.rollback()
        logger.exception("[api_admin_cancel_broadcast_campaign] error: %s", exc)
        return _no_store_json(
            {"ok": False, "success": False, "msg": "Không thể hủy chiến dịch lúc này."},
            500,
        )
    finally:
        db.close()
