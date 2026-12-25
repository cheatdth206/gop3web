#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
DTHub - Hệ Thống Dịch Vụ Tổng Hợp 4-in-1
1. Chung Sức Liên Quân Mobile (Mở Rương SS & SSS 2026 qua AutoNhanh)
2. Nâng Cấp Locket Gold (Kích Hoạt & Cấu Hình Giữ Gold iOS)
3. Dịch Vụ Mạng Xã Hội (TikTok, FaceBook, Instagram, YouTube qua TangTim API)
Tích hợp:
- Cổng thanh toán ZaloPay / BVBank tự động qua ThueAPIBank (Quét mã VietQR)
- Tra cứu đơn hàng hợp nhất (CS..., LK..., TT...)
- Hệ thống thông báo Telegram Bot
- Quản trị viên Admin Dashboard đa năng
- Tự động đồng bộ cấu hình và đơn hàng lên GitHub
"""

import os
import sys
import json
import time
import uuid
import re
import html as html_lib
import unicodedata
import base64
import gzip
import threading
import logging
import importlib
from urllib.parse import quote, urlencode, urlparse
from datetime import datetime, timedelta, timezone
from functools import wraps

from validation import (
    canonical_origin,
    safe_json_dict,
    safe_str,
    safe_int,
    parse_strict_int_bounded,
    safe_float,
    safe_amount,
    parse_ts_seconds,
    is_masked_secret,
    mask_config_secrets,
    redact_config_secrets_for_backup,
    resolve_trusted_public_base_url,
    validate_required_vn_zalo,
    build_zalo_error_payload,
)

VN_TZ = timezone(timedelta(hours=7))

# Đảm bảo in tiếng Việt chuẩn trên Windows console
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

from config_manager import config_manager, format_currency_vnd, load_local_env_file, payment_default
load_local_env_file()

import requests
from services.http_pool import DEFAULT_HTTP_TIMEOUT, pooled_get, pooled_post, pooled_put
from flask import (
    Flask, request, jsonify, render_template, redirect, url_for,
    session, send_from_directory, send_file, make_response, Response,
    g, abort
)

# Import module Locket API & Config Manager
from locket_api import LocketAPI, clean_locket_username, safe_print
import secrets
import hmac
from utils import (
    generate_order_id,
    normalize_phone_vn,
    mask_phone,
    format_datetime_vn,
    clean_mxh_link,
    classify_order_service_type,
    is_locket_order_classification,
    is_sale_campaign_active,
    apply_vip_discount_vnd,
    resolve_locket_package_pricing, validate_locket_order_package,
    extract_mxh_raw_unit_price,
    compute_mxh_unit_and_total,
    validate_mxh_link_platform,
    check_upstream_balance_guard,
    resolve_hotlike_package_spec,
)

logger = logging.getLogger(__name__)

# ==========================================
# PATH CONSTANTS
# ==========================================
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
PRIVATE_VIP_DIR = os.path.join(BASE_DIR, "private_assets", "vip")
LOCKET_SHADOW_MODULE_URL = "https://raw.githubusercontent.com/dth20006/shadow/main/dth.sgmodule"


def _resolve_vip_asset_path(*rel_candidates):
    """Resolve a VIP asset path strictly inside PRIVATE_VIP_DIR (never public static/)."""
    root_abs = os.path.abspath(PRIVATE_VIP_DIR)
    for rel in rel_candidates:
        if not rel:
            continue
        cand = os.path.abspath(os.path.join(root_abs, rel))
        if (cand == root_abs or cand.startswith(root_abs + os.sep)) and os.path.isfile(cand):
            return cand
    return None
DELETED_ORDERS_FILE = os.path.join(BASE_DIR, "deleted_orders.json")
if os.environ.get("VERCEL") == "1":
    DELETED_ORDERS_FILE = "/tmp/deleted_orders.json"

_deleted_orders_mem = set()

_DELETED_ORDERS_CONFIG_KEY = "deleted_order_ids"


def _load_deleted_order_ids_from_db() -> set:
    """Load permanently deleted order IDs from DB `app_config` (survives Vercel cold starts)."""
    if "models" not in globals() or not hasattr(models, "SessionLocal"):
        return set()
    try:
        cached = ram_cache_get("app:deleted_order_ids")
        if isinstance(cached, (set, list, tuple)):
            return set(cached)
    except Exception:
        pass
    db = models.SessionLocal()
    try:
        row = db.get(models.AppConfig, _DELETED_ORDERS_CONFIG_KEY)
        if row and row.value:
            parsed = json.loads(row.value)
            if isinstance(parsed, list):
                out = {str(x).strip().upper() for x in parsed if str(x).strip()}
                try:
                    ram_cache_set("app:deleted_order_ids", list(out), ttl=60.0)
                except Exception:
                    pass
                return out
    except Exception:
        try:
            db.rollback()
        except Exception:
            pass
    finally:
        db.close()
    return set()


def _persist_deleted_order_ids_to_db(ids_set: set) -> None:
    """Persist deleted order IDs atomically into DB `app_config` (capped to latest 5000 IDs)."""
    if "models" not in globals() or not hasattr(models, "SessionLocal"):
        return
    clean_list = sorted({str(x).strip().upper() for x in ids_set if str(x).strip()})[-5000:]
    db = models.SessionLocal()
    try:
        payload = json.dumps(clean_list, ensure_ascii=False)
        row = db.get(models.AppConfig, _DELETED_ORDERS_CONFIG_KEY)
        if row is None:
            db.add(models.AppConfig(key=_DELETED_ORDERS_CONFIG_KEY, value=payload, updated_at=models.now_gmt7()))
        else:
            row.value = payload
            row.updated_at = models.now_gmt7()
        db.commit()
        try:
            ram_cache_set("app:deleted_order_ids", clean_list, ttl=60.0)
        except Exception:
            pass
    except Exception:
        try:
            db.rollback()
        except Exception:
            pass
    finally:
        db.close()


def get_deleted_order_ids():
    global _deleted_orders_mem
    s = set(_deleted_orders_mem)
    s.update(_load_deleted_order_ids_from_db())
    for fpath in [DELETED_ORDERS_FILE, os.path.join(BASE_DIR, "deleted_orders.json")]:
        if os.path.exists(fpath):
            try:
                with open(fpath, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    if isinstance(data, list):
                        for x in data:
                            sx = str(x).strip().upper()
                            if "ORDER_ID" in sx:
                                for part in sx.replace("'", '"').split(","):
                                    if "ORDER_ID" in part:
                                        val = part.split(":")[-1].replace('"', '').strip()
                                        s.add(val)
                            else:
                                s.add(sx)
            except Exception:
                pass
    _deleted_orders_mem.update(s)
    return s

def clean_locket_account_cache(username=None, uid=None):
    """Dọn dẹp cache profile / whitelist khi tài khoản không còn đơn COMPLETED nào."""
    try:
        cache_path = "/tmp/profile_cache.json" if os.environ.get("VERCEL") == "1" else os.path.join(BASE_DIR, "profile_cache.json")
        if os.path.exists(cache_path):
            with open(cache_path, "r", encoding="utf-8") as f:
                p_cache = json.load(f)
            changed = False
            u_clean = clean_locket_username(username).lower() if username else ""
            if u_clean and u_clean in p_cache:
                del p_cache[u_clean]
                changed = True
            if uid:
                uids_to_del = [k for k, v in p_cache.items() if isinstance(v, dict) and v.get("uid") == uid]
                for k in uids_to_del:
                    del p_cache[k]
                    changed = True
            if changed:
                with open(cache_path, "w", encoding="utf-8") as f:
                    json.dump(p_cache, f, indent=2, ensure_ascii=False)
    except Exception as e:
        print(f"[clean_locket_account_cache error] {e}")

def check_locket_already_purchased(username, uid=None):
    """
    BẮT BUỘC chỉ trả về (already_purchased, order_code) khi và chỉ khi:
    Trong bảng orders của Database, tồn tại ít nhất 1 đơn hàng Locket Gold
    (prefix LK hoặc DIRECT hoặc service == 'locket') khớp chính xác với username hoặc uid
    VÀ có status == 'COMPLETED' VÀ không bị Admin xóa.
    """
    clean_u = clean_locket_username(username).lower() if username else ""
    uid_val = str(uid).strip() if uid else ""
    if not clean_u and not uid_val:
        return False, None

    deleted_ids = get_deleted_order_ids()
    db = models.SessionLocal()
    try:
        from sqlalchemy import or_, and_, func
        q = db.query(models.Order).filter(
            or_(
                models.Order.service_type == "locket",
                and_(
                    or_(
                        models.Order.service_type.is_(None),
                        models.Order.service_type == "",
                    ),
                    or_(
                        models.Order.order_id.like("LK%"),
                        models.Order.order_id.like("DIRECT%"),
                    ),
                ),
            ),
            models.Order.status == "COMPLETED"
        )
        conds = []
        if clean_u:
            conds.append(func.lower(models.Order.username) == clean_u)
        if uid_val:
            conds.append(models.Order.uid == uid_val)
        
        q = q.filter(or_(*conds)).order_by(models.Order.created_at.desc())
        orders = q.all()
        for o in orders:
            if str(o.order_id).strip().upper() not in deleted_ids:
                return True, o.order_id
        return False, None
    except Exception:
        db.rollback()
        return False, None
    finally:
        db.close()

def check_locket_existing_with_phone(username, uid=None, phone=None):
    """
    Kiểm tra tài khoản Locket Gold đã từng kích hoạt hay chưa và xác minh quyền sở hữu qua SĐT Zalo.
    Trả về tuple (exists: bool, verified: bool, matched_order_id: str | None).
    """
    already_purchased, _fallback_oid = check_locket_already_purchased(username, uid)
    if not already_purchased:
        return False, False, None

    norm_phone = normalize_phone_vn(phone)
    if not norm_phone:
        return True, False, None

    clean_u = clean_locket_username(username).lower() if username else ""
    uid_val = str(uid).strip() if uid else ""
    if not clean_u and not uid_val:
        return True, False, None

    deleted_ids = get_deleted_order_ids()
    db = models.SessionLocal()
    try:
        from sqlalchemy import or_, and_, func
        q = db.query(models.Order).filter(
            or_(
                models.Order.service_type == "locket",
                and_(
                    or_(
                        models.Order.service_type.is_(None),
                        models.Order.service_type == "",
                    ),
                    or_(
                        models.Order.order_id.like("LK%"),
                        models.Order.order_id.like("DIRECT%"),
                    ),
                ),
            ),
            models.Order.status.in_(("PAID", "PROCESSING", "COMPLETED", "DONE", "SUCCESS")),
            or_(
                models.Order.username.is_(None),
                func.upper(models.Order.username) != "GIFT_PENDING",
            ),
        )
        conds = []
        if clean_u:
            conds.append(func.lower(models.Order.username) == clean_u)
            conds.append(func.lower(models.Order.username) == f"@{clean_u}")
        if uid_val:
            conds.append(models.Order.uid == uid_val)

        orders = q.filter(or_(*conds)).order_by(models.Order.created_at.desc()).all()
        for o in orders:
            oid_up = str(o.order_id or "").strip().upper()
            if oid_up in deleted_ids:
                continue
            if str(o.username or "").strip().upper() == "GIFT_PENDING":
                continue
            order_phone = normalize_phone_vn(getattr(o, "zalo", None))
            if order_phone and hmac.compare_digest(order_phone, norm_phone):
                return True, True, o.order_id
        return True, False, None
    finally:
        db.close()

def add_deleted_order_id(oid):
    global _deleted_orders_mem
    if not oid:
        return
    oid_clean = str(oid).strip().upper()
    _deleted_orders_mem.add(oid_clean)
    d_ids = get_deleted_order_ids()
    d_ids.add(oid_clean)
    _deleted_orders_mem.update(d_ids)
    _persist_deleted_order_ids_to_db(d_ids)
    try:
        with open(DELETED_ORDERS_FILE, "w", encoding="utf-8") as f:
            json.dump(list(d_ids), f, indent=2)
        local_del = os.path.join(BASE_DIR, "deleted_orders.json")
        if local_del != DELETED_ORDERS_FILE:
            try:
                with open(local_del, "w", encoding="utf-8") as f:
                    json.dump(list(d_ids), f, indent=2)
            except Exception:
                pass
    except Exception as e:
        print(f"[Error saving deleted orders] {e}")

CONFIG_FILE = os.path.join(BASE_DIR, "config.json")
ORDERS_FILE = os.path.join(BASE_DIR, "orders.json")
BANK_CACHE_FILE = os.path.join(BASE_DIR, "bank_cache.json")
TANGTIM_CACHE_FILE = os.path.join(BASE_DIR, "tangtim_status_cache.json")

# Hỗ trợ Vercel Serverless (/tmp là phân vùng duy nhất cho phép ghi)
if os.environ.get("VERCEL") == "1":
    import shutil
    TMP_DIR = "/tmp"
    for f_name in ["config.json", "orders.json", "bank_cache.json", "tangtim_status_cache.json", "deleted_orders.json"]:
        tmp_path = os.path.join(TMP_DIR, f_name)
        base_path = os.path.join(BASE_DIR, f_name)
        if not os.path.exists(tmp_path) and os.path.exists(base_path):
            try:
                shutil.copyfile(base_path, tmp_path)
            except Exception:
                pass
    CONFIG_FILE = os.path.join(TMP_DIR, "config.json")
    BANK_CACHE_FILE = os.path.join(TMP_DIR, "bank_cache.json")
    TANGTIM_CACHE_FILE = os.path.join(TMP_DIR, "tangtim_status_cache.json")
    DELETED_ORDERS_FILE = os.path.join(TMP_DIR, "deleted_orders.json")
    ORDERS_FILE = os.path.join(TMP_DIR, "orders.json")

app = Flask(
    __name__,
    template_folder=os.path.join(BASE_DIR, "templates"),
    static_folder=os.path.join(BASE_DIR, "static"),
)
_IS_PROD_HTTPS = os.environ.get("VERCEL") == "1" or os.environ.get("FLASK_ENV") == "production"
app.config["JSON_AS_ASCII"] = False
app.config["TEMPLATES_AUTO_RELOAD"] = not _IS_PROD_HTTPS
app.config["SEND_FILE_MAX_AGE_DEFAULT"] = 0
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["SESSION_COOKIE_SECURE"] = _IS_PROD_HTTPS
app.config["PERMANENT_SESSION_LIFETIME"] = timedelta(hours=8)


def _is_https_request() -> bool:
    """Detect HTTPS/Production (Vercel, FLASK_ENV=production, X-Forwarded-Proto=https, or request.is_secure).
    Falls back cleanly to False on plain local HTTP (http://127.0.0.1 / localhost).
    """
    if os.environ.get("VERCEL") == "1" or os.environ.get("FLASK_ENV") == "production":
        return True
    try:
        xfp = str(request.headers.get("X-Forwarded-Proto") or "").split(",")[0].strip().lower()
        if xfp == "https":
            return True
        if getattr(request, "is_secure", False):
            return True
        if str(getattr(request, "scheme", "")).lower() == "https":
            return True
    except RuntimeError:
        pass
    return False


def _append_partitioned_to_set_cookie_headers(response) -> None:
    """Ensure CHIPS attributes (SameSite=None; Secure; HttpOnly; Partitioned) on HTTPS Set-Cookie headers."""
    if not _is_https_request():
        return
    cookies = response.headers.getlist("Set-Cookie")
    if not cookies:
        return
    updated = []
    changed = False
    sess_cookie_name = str(os.environ.get("SESSION_COOKIE_NAME") or "dth_session").strip().lower()
    flask_cookie = str(app.config.get("SESSION_COOKIE_NAME") or "session").lower() + "="
    first_party_lax_cookies = ("dth_zalo_pkce=", "dth_ref=", f"{sess_cookie_name}=", "dth_session=", flask_cookie)
    for raw_cookie in cookies:
        val = str(raw_cookie or "")
        lower = val.lower()
        # Keep first-party OAuth PKCE & shared auth session cookies as SameSite=Lax (no Partitioned)
        # so cross-site top-level OAuth redirects from oauth.zaloapp.com reliably deliver cookies in Opera/Safari.
        if any(lower.startswith(prefix) for prefix in first_party_lax_cookies):
            updated.append(val)
            continue
        if "samesite=lax" in lower or "samesite=strict" in lower:
            val = re.sub(r";\s*SameSite=(?:Lax|Strict)", "; SameSite=None", val, flags=re.IGNORECASE)
            lower = val.lower()
            changed = True
        elif "samesite=" not in lower:
            val = f"{val}; SameSite=None"
            lower = val.lower()
            changed = True
        if "; secure" not in lower and not lower.endswith("secure"):
            val = f"{val}; Secure"
            lower = val.lower()
            changed = True
        if "; partitioned" not in lower and not lower.endswith("partitioned"):
            val = f"{val}; Partitioned"
            changed = True
        updated.append(val)
    if changed:
        response.headers.remove("Set-Cookie")
        for item in updated:
            response.headers.add("Set-Cookie", item)

# ==========================================
# DATABASE & MODULAR BLUEPRINTS REGISTRATION
# ==========================================
import models
try:
    models.init_db()
except Exception as _init_db_exc:
    if hasattr(models, "_is_concurrent_ddl_error") and models._is_concurrent_ddl_error(_init_db_exc):
        logger.debug("Concurrent cold-start init_db race safely ignored: %s", _init_db_exc)
        models._DB_INITIALIZED = True
    else:
        logger.warning("init_db startup warning (non-fatal): %s", _init_db_exc)


_EPHEMERAL_FALLBACK_SECRET = secrets.token_hex(32)


def resolve_persistent_secret_key(*, db=None, target_engine=None, env=None) -> str:
    """
    Resolve Flask SECRET_KEY deterministically across deployments & serverless cold starts:
    1. Explicit env var (`SECRET_KEY` or `FLASK_SECRET_KEY`), if non-empty.
    2. Persisted key `persistent_flask_secret_key` in `app_config` DB table.
    3. If absent, atomically generate `secrets.token_hex(32)` and persist ONCE (race-safe).
    4. Graceful fallback only if DB is completely unreachable (logs warning, never crashes import).
    """
    env_map = env if env is not None else os.environ
    env_secret = str(
        env_map.get("SECRET_KEY") or env_map.get("FLASK_SECRET_KEY") or ""
    ).strip()
    if env_secret:
        return env_secret

    try:
        persisted = models.get_or_create_persistent_secret_key(
            db=db,
            target_engine=target_engine,
        )
        if persisted and str(persisted).strip():
            return str(persisted).strip()
    except Exception as exc:
        logger.warning(
            "SECRET_KEY is not configured and persistent DB secret key is unavailable (%s); "
            "using deterministic fallback key.",
            exc,
        )

    import hashlib
    _seed = (
        env_map.get("TELEGRAM_BOT_TOKEN")
        or env_map.get("DATABASE_URL")
        or env_map.get("ADMIN_PASSWORD")
        or _EPHEMERAL_FALLBACK_SECRET
    )
    return hashlib.sha256(f"dth_session_v1:{_seed}".encode("utf-8")).hexdigest()


ensure_persistent_secret_key = resolve_persistent_secret_key
app.secret_key = resolve_persistent_secret_key()

get_popup_announcement = models.get_popup_announcement
save_popup_announcement = models.save_popup_announcement

if not os.environ.get("VERCEL"):
    try:
        models.migrate_legacy_json_to_db()
    except Exception as _mig_exc:
        logger.debug("migrate_legacy_json_to_db warning: %s", _mig_exc)


@app.teardown_appcontext
def shutdown_db_session(exception=None):
    """Always release scoped SQLAlchemy session cleanly after each request (prevents pool leaks on Serverless)."""
    try:
        models.SessionLocal.remove()
    except Exception:
        pass
from services.partners import get_autonanh_service_status

from routes.orders import is_authorized_cron_request, orders_bp
from routes.payments import payments_bp
from routes.admin import (
    admin_bp,
    extract_admin_token_from_request,
    get_services_enabled,
    get_admin_cookie_csrf_token,
    verify_admin_cookie_csrf_token,
    is_admin_authenticated,
    admin_2fa_enrollment_pending,
    issue_admin_auth_token,
    verify_admin_auth_token,
    verify_telegram_webapp_init_data,
)
from services.bank import create_zalopay_qr
from services import csp
from services.admin_password_policy import admin_password_problems

if admin_password_problems(os.environ.get("ADMIN_PASSWORD")):
    logger.warning(
        "[SECURITY] ADMIN_PASSWORD is weak (%s). Change it before the next deploy; see SECURITY_ACTIONS.md.",
        "; ".join(admin_password_problems(os.environ.get("ADMIN_PASSWORD"))),
    )

app.register_blueprint(orders_bp)
app.register_blueprint(payments_bp)
app.register_blueprint(admin_bp)


def _register_blueprint_if_available(module_name: str, bp_attr: str) -> bool:
    """Safely import and register an optional Flask Blueprint when its module exists."""
    try:
        mod = importlib.import_module(module_name)
    except ModuleNotFoundError as exc:
        if exc.name == module_name or (exc.name and module_name.startswith(f"{exc.name}.")):
            logger.debug("Optional blueprint module not available yet: %s", module_name)
            return False
        logger.warning(
            "Failed to import optional blueprint %s (missing dependency %s): %s",
            module_name,
            exc.name,
            exc,
        )
        return False
    except Exception as exc:
        logger.warning("Failed to load optional blueprint %s.%s: %s", module_name, bp_attr, exc)
        return False

    bp = getattr(mod, bp_attr, None)
    if bp is None:
        logger.warning("Optional blueprint attribute %s not found in %s", bp_attr, module_name)
        return False

    if bp.name in app.blueprints:
        return True
    app.register_blueprint(bp)
    return True


_register_blueprint_if_available("routes.firewall", "firewall_bp")
_register_blueprint_if_available("routes.bundles", "bundles_bp")
_register_blueprint_if_available("routes.pay_for_me", "pay_for_me_bp")
_register_blueprint_if_available("routes.storefront_boost", "storefront_boost_bp")
_register_blueprint_if_available("routes.bio_pages", "bio_pages_bp")
_register_blueprint_if_available("routes.viral_tools", "viral_tools_bp")
_register_blueprint_if_available("routes.tiktok_audit", "tiktok_audit_bp")
_register_blueprint_if_available("routes.telegram_customer_bot", "telegram_customer_bot_bp")
_register_blueprint_if_available("routes.telegram_broadcast", "telegram_broadcast_bp")
_register_blueprint_if_available("routes.vip_public", "vip_public_bp")
_register_blueprint_if_available("routes.viral_vip_tools", "viral_vip_tools_bp")
_register_blueprint_if_available("routes.admin_vip_ops", "admin_vip_ops_bp")
_register_blueprint_if_available("routes.partner_api_v1", "partner_api_v1_bp")
_register_blueprint_if_available("routes.admin_stock_vault", "admin_stock_vault_bp")
_register_blueprint_if_available("routes.mod_hub", "mod_hub_bp")
_register_blueprint_if_available("routes.ux_public", "ux_public_bp")
_register_blueprint_if_available("routes.auth", "auth_bp")
_register_blueprint_if_available("routes.order_lookup", "order_lookup_bp")
_register_blueprint_if_available("routes.reviews_media", "reviews_media_bp")
_register_blueprint_if_available("routes.tma_auth", "tma_auth_bp")
_register_blueprint_if_available("routes.pwa_push", "pwa_push_bp")
_register_blueprint_if_available("routes.admin_qr_cards", "admin_qr_cards_bp")
_register_blueprint_if_available("routes.og_image", "og_image_bp")
_register_blueprint_if_available("routes.customer_handbook", "customer_handbook_bp")
_register_blueprint_if_available("routes.ai_consult", "ai_consult_bp")
_register_blueprint_if_available("routes.ai_combo_builder", "ai_combo_bp")
_register_blueprint_if_available("routes.ai_caption", "ai_caption_bp")
_register_blueprint_if_available("routes.ai_video_script", "ai_video_script_bp")
_register_blueprint_if_available("routes.ai_channel_naming", "ai_channel_naming_bp")
_register_blueprint_if_available("routes.ai_link_analyzer", "ai_link_analyzer_bp")
_register_blueprint_if_available("routes.ai_classify", "ai_classify_bp")
_register_blueprint_if_available("routes.ai_admin_digest", "ai_admin_digest_bp")
_register_blueprint_if_available("routes.ai_moderation", "ai_moderation_bp")
_register_blueprint_if_available("routes.ai_comment_suggester", "ai_comment_suggester_bp")
_register_blueprint_if_available("routes.revenue_automation", "revenue_automation_bp")
_register_blueprint_if_available("routes.marketing_blog", "marketing_blog_bp")
_register_blueprint_if_available("routes.marketing_landing", "marketing_landing_bp")
_register_blueprint_if_available("routes.marketing_share", "marketing_share_bp")
_register_blueprint_if_available("routes.affiliate_v2", "affiliate_v2_bp")
_register_blueprint_if_available("routes.marketing_growth", "marketing_growth_bp")
_register_blueprint_if_available("routes.security_suite", "security_suite_bp")
_register_blueprint_if_available("routes.lumi", "lumi_bp")
_register_blueprint_if_available("routes.admin_lumi", "admin_lumi_bp")

from routes.seo import seo_bp

app.register_blueprint(seo_bp)

def _is_same_origin_url(candidate: str) -> bool:
    """Check scheme and exact host; permit only this request and configured public origin."""
    try:
        parsed = urlparse(str(candidate or "").strip())
        if parsed.scheme not in ("http", "https") or not parsed.netloc or parsed.username or parsed.password:
            return False
        origin = f"{parsed.scheme}://{parsed.netloc}".lower()
        request_origin = f"{'https' if _is_https_request() else 'http'}://{request.host}".lower()
        allowed = {request_origin}
        trusted_base = resolve_trusted_public_base_url()
        if trusted_base:
            allowed.add(trusted_base.lower())
        return origin in allowed
    except (ValueError, TypeError):
        return False


_TELEGRAM_WEBHOOK_PATHS = frozenset({
    "/api/telegram/webhook",
    "/api/telegram/customer-webhook",
})


def _check_admin_origin() -> tuple[bool, str]:
    """Enforce the existing browser origin boundary for admin API calls."""
    sfs = str(request.headers.get("Sec-Fetch-Site") or "").strip().lower()
    if sfs and sfs not in ("same-origin", "none"):
        return False, "Yêu cầu cross-site bị từ chối (CSRF Sec-Fetch-Site)."

    origin = str(request.headers.get("Origin") or "").strip()
    if origin:
        if origin.lower() == "null":
            return False, "Yêu cầu có Origin không hợp lệ (CSRF)."
        if not _is_same_origin_url(origin):
            return False, "Origin không khớp tên miền máy chủ (CSRF)."

    referer = str(request.headers.get("Referer") or "").strip()
    if referer and not origin:
        if not _is_same_origin_url(referer):
            return False, "Referer không khớp tên miền máy chủ (CSRF)."

    return True, ""


def _check_admin_csrf() -> tuple[bool, str]:
    """Keep the existing origin checks and require proof for authenticated cookie writes."""
    if request.path in _TELEGRAM_WEBHOOK_PATHS or request.path.startswith("/api/v1/"):
        return True, ""
    if request.method not in ("POST", "PUT", "PATCH", "DELETE"):
        return True, ""

    origin_ok, origin_error = _check_admin_origin()
    if not origin_ok:
        return False, origin_error

    # Login bootstraps a session. Pending 2FA still requires its existing
    # password-established pending session and original request guards.
    if request.path in ("/api/admin/login", "/api/admin/telegram/webapp-login"):
        return True, ""

    supplied_token = extract_admin_token_from_request()
    token_payload = verify_admin_auth_token(supplied_token, return_payload=True) if supplied_token else None
    if token_payload and (token_payload.get("sid") or request.path == "/api/admin/logout"):
        return True, ""

    xrw = str(request.headers.get("X-Requested-With") or "").strip().lower()
    ua = str(request.headers.get("User-Agent") or "").lower()
    ctype = str(request.headers.get("Content-Type") or "").lower()
    is_browser_like = bool(
        request.headers.get("Origin")
        or request.headers.get("Referer")
        or request.headers.get("Sec-Fetch-Site")
        or any(tok in ua for tok in ("mozilla/", "chrome/", "safari/", "firefox/", "edg/", "applewebkit", "opera"))
    )
    is_simple_form_or_text = any(
        ct in ctype for ct in ("application/x-www-form-urlencoded", "multipart/form-data", "text/plain")
    )
    if (is_browser_like or is_simple_form_or_text) and xrw != "xmlhttprequest":
        return False, "CSRF check failed: thiếu header X-Requested-With: XMLHttpRequest."


    if session.get("is_admin") or session.get("admin_logged_in"):
        if request.path != "/api/admin/logout" and not session.get("admin_sid"):
            return False, "Phiên quản trị cũ. Vui lòng đăng xuất và đăng nhập lại để tiếp tục."
        if not verify_admin_cookie_csrf_token(request.headers.get("X-Admin-CSRF", "")):
            return False, "Xác thực bảo mật hết hạn. Hãy tải lại trang quản trị rồi thử lại."
    elif token_payload:
        return False, "Phiên quản trị cũ. Vui lòng đăng xuất và đăng nhập lại để tiếp tục."
    return True, ""

_PUBLIC_NO_CSRF_PREFIXES = (
    "/api/tools/",
    "/api/public/",
    "/api/pool/",
    "/api/smm/link-doctor",
    "/api/v1/",
)


@app.before_request
def require_admin_authentication():
    # Trang chủ khách hàng "/" & "/home", công cụ miễn phí công khai & Telegram Webhooks tuyệt đối không bị chặn bởi Admin/Browser CSRF
    if (
        request.path in ("/", "/home")
        or request.path in _TELEGRAM_WEBHOOK_PATHS
        or request.path.startswith(_PUBLIC_NO_CSRF_PREFIXES)
    ):
        return None
    if request.path in {"/admin", "/admin/"} and not is_admin_authenticated():
        next_param = quote(request.path or "/admin", safe="/")
        return redirect(f"/admin/login?next={next_param}", code=302)
    if request.path.startswith("/api/admin/"):
        if request.path not in {
            "/api/admin/login",
            "/api/admin/check-auth",
            "/api/admin/telegram/webapp-login",
            "/api/admin/digest",
            "/api/admin/digest/history",
            "/api/admin/moderation/logs",
            "/api/admin/premium-renewals/run",
            "/api/admin/2fa/verify",
            "/api/admin/audit",
        } and not is_admin_authenticated():
            return jsonify({
                "ok": False,
                "success": False,
                "error": "Phiên đăng nhập hết hạn, vui lòng đăng nhập lại.",
                "msg": "Phiên đăng nhập hết hạn, vui lòng đăng nhập lại.",
                "need_login": True,
            }), 401
        csrf_ok, csrf_err = _check_admin_csrf()
        if not csrf_ok:
            return jsonify({
                "ok": False,
                "success": False,
                "error": csrf_err,
                "msg": csrf_err,
            }), 403


def _wants_html_error_page() -> bool:
    req_path = request.path or ""
    if req_path.startswith("/api/") or req_path.startswith("/static/"):
        return False
    accept = request.headers.get("Accept", "")
    if accept and "application/json" in accept and "text/html" not in accept and "*/*" not in accept:
        return False
    return True


def _render_branded_error(template_name: str, status_code: int, fallback):
    try:
        return render_template(template_name), status_code
    except Exception:
        logger.exception("Failed rendering branded %s template", template_name)
        return fallback


@app.errorhandler(404)
def handle_not_found_error(err):
    if request.path.startswith("/api/"):
        safe_desc = getattr(err, "description", None) or "Yêu cầu không hợp lệ."
        return jsonify({
            "ok": False,
            "success": False,
            "error": safe_desc,
            "msg": safe_desc,
        }), 404
    if _wants_html_error_page():
        return _render_branded_error("404.html", 404, err)
    return err


@app.errorhandler(500)
def handle_internal_server_error(err):
    if request.path.startswith("/api/"):
        return jsonify({
            "ok": False,
            "success": False,
            "error": "Hệ thống đang bận, vui lòng thử lại sau.",
            "msg": "Hệ thống đang bận, vui lòng thử lại sau.",
        }), 500
    if _wants_html_error_page():
        return _render_branded_error("500.html", 500, err)
    return err


@app.errorhandler(Exception)
def handle_api_unexpected_error(err):
    from werkzeug.exceptions import HTTPException
    if request.path.startswith("/api/"):
        if isinstance(err, HTTPException):
            safe_desc = err.description or "Yêu cầu không hợp lệ."
            return jsonify({
                "ok": False,
                "success": False,
                "error": safe_desc,
                "msg": safe_desc,
            }), err.code or 500
        logger.exception("Unhandled API error on %s: %s", request.path, err)
        if request.path.startswith("/api/admin/") and is_admin_authenticated():
            err_msg = str(err) or "Lỗi máy chủ nội bộ."
        else:
            err_msg = "Hệ thống đang bận, vui lòng thử lại sau."
        return jsonify({
            "ok": False,
            "success": False,
            "error": err_msg,
            "msg": err_msg,
        }), 500
    if isinstance(err, HTTPException):
        if err.code == 404 and _wants_html_error_page():
            return _render_branded_error("404.html", 404, err)
        if err.code == 500 and _wants_html_error_page():
            return _render_branded_error("500.html", 500, err)
        return err
    if _wants_html_error_page() and not (app.testing or app.debug or app.config.get("PROPAGATE_EXCEPTIONS")):
        logger.exception("Unhandled page error on %s: %s", request.path, err)
        return _render_branded_error("500.html", 500, ("Internal Server Error", 500))
    raise err

_PROTECTED_STATIC_VIP_PREFIXES = (
    "/static/videos/",
    "/static/modules/",
)
_PROTECTED_STATIC_VIP_PATHS = {
    "/static/dth.sgmodule",
    "/static/Locket_15s.sgmodule",
    "/static/locket.mobileconfig",
    "/static/LocketGold_DNS.mobileconfig",
    "/static/LocketGold.mobileconfig",
    "/static/LocketGold_dth206.mobileconfig",
    "/static/DNS_HuyHieu_user.dth.mobileconfig",
}

@app.before_request
def block_direct_video_access():
    p = request.path or ""
    if p.startswith(_PROTECTED_STATIC_VIP_PREFIXES) or p in _PROTECTED_STATIC_VIP_PATHS:
        return jsonify({"success": False, "error": "Chỉ khách hàng đã thanh toán thành công mới có quyền truy cập nội dung VIP này!"}), 403

from flask.sessions import SecureCookieSessionInterface

_PUBLIC_CACHEABLE_PATHS = (
    "/api/public/home-feed",
    "/api/public/recent-history",
    "/api/public/config",
    "/api/public/assistant/faq",
    "/api/public/notifications",
    "/api/public/services",
    "/api/public/leaderboard",
    "/api/public/trending-packages",
    "/api/public/bundles",
    "/api/public/exchange-rate",
    "/api/public/verified-reviews",
    "/api/public/feature-flags",
    "/api/public/vip-tiers",
    "/api/tools/trending-hashtags",
    "/api/announcement",
    "/api/packages",
    "/api/chungsuc/packages",
    "/api/mxh/services",
    "/api/services",
    "/api/premium/services",
)
_CATALOG_EDGE_CACHEABLE_PATHS = (
    "/api/mxh/services",
    "/api/public/services",
    "/api/packages",
    "/api/chungsuc/packages",
    "/api/premium/services",
)
_HOME_EDGE_CACHE = "public, max-age=30, s-maxage=120, stale-while-revalidate=600"
_PUBLIC_EDGE_CACHE = "public, max-age=30, s-maxage=120, stale-while-revalidate=600"
_LEGAL_CACHEABLE_PATHS = (
    "/privacy",
    "/chinh-sach-bao-mat",
    "/terms",
    "/dieu-khoan",
    "/refund-policy",
    "/chinh-sach-hoan-tien",
)
_LEGAL_EDGE_CACHE = "public, max-age=0, s-maxage=86400, stale-while-revalidate=604800"
_SEO_EDGE_CACHE = "public, max-age=30, s-maxage=120, stale-while-revalidate=600"


def _fallback_is_sensitive_private_path(path: str) -> bool:
    p = str(path or "").strip().lower()
    if not p:
        return False
    if p in ("/admin", "/api/admin", "/api/vip", "/api/pool", "/pay", "/gift", "/gop-quy", "/download-config", "/lumi"):
        return True
    return p.startswith((
        "/admin/",
        "/api/lumi/",
        "/api/admin/",
        "/api/v1/",
        "/api/order",
        "/api/vip/",
        "/api/pool/",
        "/api/cart",
        "/api/bundles/order",
        "/api/payment",
        "/pay/",
        "/api/pay-for-me",
        "/gift/",
        "/api/gift",
        "/api/giftcode",
        "/gop-quy/",
        "/api/telegram",
        "/api/cron",
        "/api/download",
        "/api/video/guide",
        "/modules/",
        "/static/videos/",
        "/static/modules/",
    )) or p.endswith((".mobileconfig", ".sgmodule"))


def _fallback_set_edge_cache(resp, s_maxage: int = 120, swr: int = 600, max_age: int = 30):
    resp.headers.pop("Vary", None)
    resp.headers.pop("Set-Cookie", None)
    resp.headers.pop("Pragma", None)
    resp.headers.pop("Expires", None)
    resp.headers["Cache-Control"] = (
        f"public, max-age={int(max_age)}, s-maxage={int(s_maxage)}, stale-while-revalidate={int(swr)}"
    )
    return resp


def _fallback_set_no_store(resp):
    resp.headers["Cache-Control"] = "private, no-cache, no-store, must-revalidate, max-age=0"
    resp.headers["Pragma"] = "no-cache"
    resp.headers["Expires"] = "0"
    return resp


def apply_edge_cache(response, s_maxage: int = 120, swr: int = 600, max_age: int = 30):
    """Apply Vercel Edge CDN cache headers (`public, max-age=30, s-maxage=120, stale-while-revalidate=600`)."""
    _, set_edge_fn, _ = _get_cache_header_helpers()
    return set_edge_fn(response, s_maxage=s_maxage, swr=swr, max_age=max_age)


def _get_cache_header_helpers():
    try:
        from services.cache_headers import (
            is_sensitive_private_path as _svc_is_sensitive,
            apply_edge_cache as _svc_apply_edge,
            set_no_store as _svc_set_no_store,
        )
        return _svc_is_sensitive, _svc_apply_edge, _svc_set_no_store
    except Exception:
        return _fallback_is_sensitive_private_path, _fallback_set_edge_cache, _fallback_set_no_store


def _is_google_site_verification_ua() -> bool:
    return "google-site-verification" in str(request.headers.get("User-Agent") or "").lower()


def _is_home_edge_cacheable_response(response, sess=None) -> bool:
    if sess is not None and getattr(sess, "modified", False):
        return False
    return (
        request.method == "GET"
        and request.path in ("/", "/home")
        and request.endpoint == "index"
        and response.status_code == 200
        and not _has_nocache_query()
        and not _is_google_site_verification_ua()
        and "no-store" not in response.headers.get("Cache-Control", "")
    )


def _is_seo_edge_cacheable_response(response) -> bool:
    return (
        request.method == "GET"
        and response.status_code == 200
        and bool(getattr(g, "_seo_edge_cacheable", False))
        and not _has_nocache_query()
        and "no-store" not in response.headers.get("Cache-Control", "")
    )


def _is_seo_redirect_edge_cacheable_response(response) -> bool:
    return (
        request.method == "GET"
        and response.status_code == 301
        and bool(getattr(g, "_seo_redirect_edge_cacheable", False))
        and not _has_nocache_query()
        and "no-store" not in response.headers.get("Cache-Control", "")
    )


def _strip_session_vary(response) -> None:
    """Remove session-induced Vary: Cookie while preserving Vary: Accept-Encoding on gzip responses."""
    if response.headers.get("Content-Encoding"):
        raw_vary = str(response.headers.get("Vary") or "")
        kept = [p.strip() for p in raw_vary.split(",") if p.strip() and p.strip().lower() != "cookie"]
        if not any(p.lower() == "accept-encoding" for p in kept):
            kept.append("Accept-Encoding")
        response.headers["Vary"] = ", ".join(kept)
    else:
        response.headers.pop("Vary", None)


class _EdgeSafeSessionInterface(SecureCookieSessionInterface):
    """First-party Lax session; CHIPS only for a cryptographically verified Telegram admin context."""

    def get_cookie_secure(self, app_obj):
        return _is_https_request()

    def get_cookie_samesite(self, app_obj):
        return "None" if _is_https_request() and (session.get("admin_tg_id") or session.get("admin_2fa_tg_id")) else "Lax"

    def get_cookie_httponly(self, app_obj):
        return True

    def save_session(self, app_obj, sess, response):
        if _is_home_edge_cacheable_response(response, sess=sess):
            _strip_session_vary(response)
            response.headers.pop("Set-Cookie", None)
            return
        if (
            request.method == "GET"
            and request.path in _LEGAL_CACHEABLE_PATHS
            and response.status_code == 200
            and not _has_nocache_query()
            and "no-store" not in response.headers.get("Cache-Control", "")
        ):
            _strip_session_vary(response)
            response.headers.pop("Set-Cookie", None)
            return
        if _is_seo_edge_cacheable_response(response) or _is_seo_redirect_edge_cacheable_response(response):
            _strip_session_vary(response)
            response.headers.pop("Set-Cookie", None)
            return
        if (
            request.method == "GET"
            and request.path in _PUBLIC_CACHEABLE_PATHS
            and response.status_code == 200
            and not _has_nocache_query()
            and "no-store" not in response.headers.get("Cache-Control", "")
        ):
            _strip_session_vary(response)
            response.headers.pop("Set-Cookie", None)
            return
        super().save_session(app_obj, sess, response)
        if _is_https_request():
            prefix = self.get_cookie_name(app_obj) + "="
            cookies = response.headers.getlist("Set-Cookie")
            if sess.get("admin_tg_id") or sess.get("admin_2fa_tg_id"):
                cookies = [c + "; Partitioned" if c.startswith(prefix) and "Partitioned" not in c else c for c in cookies]
            elif sess.modified and not sess:
                # Also clear legacy/Telegram cookies on logout or expired sessions.
                cookies += [c.replace("SameSite=Lax", "SameSite=None") + "; Partitioned" for c in cookies if c.startswith(prefix)]
            response.headers.setlist("Set-Cookie", cookies)
        _append_partitioned_to_set_cookie_headers(response)


app.session_interface = _EdgeSafeSessionInterface()

_RAM_CACHE = {}
_RAM_CACHE_LOCK = threading.Lock()
_last_tg_webhook_heal_ts = 0.0
_tg_webhook_heal_lock = threading.Lock()


def _has_nocache_query():
    if "t" in request.args or "phone" in request.args or "zalo" in request.args or "ref" in request.args or "ref_code" in request.args:
        return True
    for key in ("fresh", "nocache"):
        val = str(request.args.get(key) or "").strip().lower()
        if val in ("1", "true", "yes"):
            return True
    return False


@app.after_request
def _capture_first_touch_ref_cookie(response):
    """First-touch 30-day attribution. Referral landings must never reach a shared cache."""
    # This hook runs after add_cache_headers (Flask executes after_request in
    # reverse registration order). Guard against cache policies set by other
    # views, even on redirects and when the referral code is malformed.
    if "ref" not in request.args and "ref_code" not in request.args:
        return response
    _, _, set_no_store_fn = _get_cache_header_helpers()
    set_no_store_fn(response)
    response.headers["Vercel-CDN-Cache-Control"] = "no-store"
    if (
        request.method != "GET"
        or not (200 <= response.status_code < 400)
        or request.path.startswith(("/api/", "/admin", "/static/"))
    ):
        return response
    try:
        ref_param = str(request.args.get("ref") or request.args.get("ref_code") or "").strip().upper()
        if re.fullmatch(r"[A-Z0-9]{1,16}", ref_param):
            from routes.orders import get_client_ip
            from services.affiliate_v2 import record_ctv_click

            record_ctv_click(ref_param, client_ip=get_client_ip())
            if not request.cookies.get("dth_ref"):
                response.set_cookie(
                    "dth_ref", ref_param, max_age=30 * 86400, httponly=False,
                    samesite="Lax", secure=_is_https_request(), path="/",
                )
    except Exception:
        # Do not take the storefront down when attribution storage is unavailable.
        logger.debug("Affiliate landing attribution unavailable", exc_info=True)
    return response


def ram_cache_get(key):
    now_mono = time.monotonic()
    with _RAM_CACHE_LOCK:
        entry = _RAM_CACHE.get(key)
        if not entry:
            return None
        expires_at, val = entry
        if now_mono >= expires_at:
            _RAM_CACHE.pop(key, None)
            return None
        return val


def ram_cache_set(key, value, ttl=60.0):
    try:
        ttl_s = max(0.5, float(ttl))
    except (TypeError, ValueError):
        ttl_s = 60.0
    with _RAM_CACHE_LOCK:
        _RAM_CACHE[key] = (time.monotonic() + ttl_s, value)


def invalidate_runtime_caches():
    global _config_cache_mem, _config_cache_ts, _config_cache_mtime
    global _orders_cache_mem, _orders_cache_ts
    global _recent_history_cache, _recent_history_ts
    with _RAM_CACHE_LOCK:
        _RAM_CACHE.clear()
    _config_cache_mem = None
    _config_cache_ts = 0
    _config_cache_mtime = 0
    _orders_cache_mem = None
    _orders_cache_ts = 0
    _recent_history_cache = None
    _recent_history_ts = 0.0
    try:
        import routes.orders as orders_routes
        status_cache = getattr(orders_routes, "_STATUS_CACHE", None)
        if isinstance(status_cache, dict):
            status_cache["ts"] = 0.0
            status_cache["data"] = None
    except Exception:
        pass
    try:
        from routes.storefront_boost import invalidate_storefront_boost_cache
        invalidate_storefront_boost_cache()
    except Exception:
        pass


def _register_catalog_cache_invalidator_safe():
    try:
        from services.partners import register_catalog_cache_invalidator
        register_catalog_cache_invalidator(invalidate_runtime_caches)
    except Exception:
        pass


_register_catalog_cache_invalidator_safe()


def _get_public_catalog_version(cfg=None, services_enabled=None, premium_services=None) -> str:
    try:
        from services.partners import get_catalog_version
        return get_catalog_version(
            cfg=cfg,
            services_enabled=services_enabled,
            premium_services=premium_services,
        )
    except Exception as exc:
        logger.debug("get_catalog_version fallback: %s", exc)
        return "000000000000"


def _is_mxh_service_publicly_available(s, cfg=None) -> bool:
    from services.tangtim_client import is_mxh_test_service

    if not isinstance(s, dict) or is_mxh_test_service(s, cfg=cfg):
        return False
    if s.get("active", True) is False:
        return False
    if s.get("admin_disabled", False) or s.get("enabled", True) is False or s.get("is_active", True) is False:
        return False
    if s.get("upstream_available", True) is False:
        return False
    if not _is_followhot_service_item(s):
        from services.tangtim_client import is_mxh_service_tangtim_ready
        if not is_mxh_service_tangtim_ready(s, cfg=cfg):
            return False
    return True


_GZIP_COMPRESSIBLE_MIMES = frozenset({
    "text/html",
    "text/css",
    "text/javascript",
    "text/plain",
    "text/xml",
    "application/javascript",
    "application/x-javascript",
    "application/json",
    "application/manifest+json",
    "application/xml",
    "image/svg+xml",
})
_GZIP_STATIC_CACHE: dict[tuple[str, str], bytes] = {}
_GZIP_CACHE_LOCK = threading.Lock()


def _accepts_gzip(header_val: str) -> bool:
    """Parse RFC 9110 Accept-Encoding and return True only when gzip is permitted (q > 0)."""
    if not header_val:
        return False
    gzip_q = None
    star_q = None
    for item in str(header_val).split(","):
        parts = [p.strip().lower() for p in item.split(";") if p.strip()]
        if not parts:
            continue
        coding = parts[0]
        q_val = 1.0
        for param in parts[1:]:
            if param.startswith("q="):
                try:
                    q_val = float(param[2:].strip())
                except ValueError:
                    q_val = 0.0
                break
        if coding in ("gzip", "x-gzip"):
            gzip_q = q_val
        elif coding == "*":
            star_q = q_val
    if gzip_q is not None:
        return gzip_q > 0.0
    if star_q is not None:
        return star_q > 0.0
    return False


def _maybe_gzip_response(response):
    """Compress eligible local responses with stdlib gzip when client advertises Accept-Encoding: gzip.

    Skipped on Vercel (Vercel Edge handles Brotli/gzip natively) and skipped when client omits
    Accept-Encoding: gzip (keeps test_client() Vary-free assertions intact).
    """
    if os.environ.get("VERCEL") == "1":
        return response
    if request.method == "HEAD":
        return response
    if response.status_code != 200:
        return response
    if "Content-Encoding" in response.headers or "Content-Range" in response.headers:
        return response
    if "no-transform" in str(response.headers.get("Cache-Control") or "").lower():
        return response
    if str(response.headers.get("Content-Disposition") or "").strip().lower().startswith("attachment"):
        return response
    if response.is_streamed and not response.direct_passthrough:
        return response

    if not _accepts_gzip(request.headers.get("Accept-Encoding") or ""):
        return response

    mime = (response.mimetype or "").split(";", 1)[0].strip().lower()
    if mime not in _GZIP_COMPRESSIBLE_MIMES:
        return response

    cl = response.content_length
    if cl is not None and (cl < 512 or cl > 5 * 1024 * 1024):
        return response

    try:
        if response.direct_passthrough:
            response.direct_passthrough = False
        raw = response.get_data()
    except Exception:
        return response

    if not raw or len(raw) < 512:
        return response

    req_path = request.path or ""
    gz = None
    cache_key = None
    if req_path.startswith("/static/"):
        etag_or_len = str(response.headers.get("ETag") or len(raw))
        cache_key = (req_path, etag_or_len)
        with _GZIP_CACHE_LOCK:
            gz = _GZIP_STATIC_CACHE.get(cache_key)

    if gz is None:
        gz = gzip.compress(raw, compresslevel=5)
        if cache_key is not None:
            with _GZIP_CACHE_LOCK:
                if len(_GZIP_STATIC_CACHE) >= 96:
                    _GZIP_STATIC_CACHE.clear()
                _GZIP_STATIC_CACHE[cache_key] = gz

    if len(gz) >= len(raw):
        return response

    response.set_data(gz)
    response.headers["Content-Encoding"] = "gzip"
    response.headers["Content-Length"] = str(len(gz))
    existing_vary = response.headers.get("Vary")
    if existing_vary:
        parts = [p.strip() for p in existing_vary.split(",") if p.strip()]
        if not any(p.lower() == "accept-encoding" for p in parts):
            parts.append("Accept-Encoding")
            response.headers["Vary"] = ", ".join(parts)
    else:
        response.headers["Vary"] = "Accept-Encoding"
    etag = response.headers.get("ETag")
    if etag and not etag.startswith("W/"):
        response.headers["ETag"] = f"W/{etag}"
    return response


@app.after_request
def _audit_admin_writes(response):
    from services.security_ops import audit_admin_write_response
    return audit_admin_write_response(response)


@app.after_request
def add_cache_headers(response):
    if (
        request.path.startswith("/api/admin/")
        and request.method in ("POST", "PUT", "PATCH", "DELETE")
        and response.status_code < 400
    ):
        invalidate_runtime_caches()

    is_sensitive_fn, set_edge_fn, set_no_store_fn = _get_cache_header_helpers()
    req_path = request.path or ""
    is_vip_static = (
        req_path.startswith(_PROTECTED_STATIC_VIP_PREFIXES)
        or req_path in _PROTECTED_STATIC_VIP_PATHS
        or req_path.endswith((".mobileconfig", ".sgmodule"))
    )

    if is_sensitive_fn(req_path) or is_vip_static or "ref" in request.args or "ref_code" in request.args:
        set_no_store_fn(response)
    elif req_path in ("/robots.txt", "/static/robots.txt") and response.status_code < 400:
        response.headers["Cache-Control"] = "public, max-age=3600"
        response.headers.pop("Pragma", None)
        response.headers.pop("Expires", None)
    elif req_path == "/api/og" and response.status_code == 200:
        response.headers["Cache-Control"] = "public, max-age=3600, s-maxage=86400, stale-while-revalidate=604800"
        response.headers.pop("Vary", None)
        response.headers.pop("Set-Cookie", None)
    elif req_path.startswith("/api/share-card/") and response.status_code == 200:
        response.headers["Cache-Control"] = "public, max-age=86400, s-maxage=86400, stale-while-revalidate=604800"
        response.headers.pop("Vary", None)
        response.headers.pop("Set-Cookie", None)
        response.headers.pop("Pragma", None)
        response.headers.pop("Expires", None)
    elif (
        request.method == "GET"
        and (req_path == "/so-tay" or req_path.startswith("/so-tay/"))
        and response.status_code == 200
    ):
        response.headers["Cache-Control"] = "public, max-age=300, s-maxage=3600, stale-while-revalidate=86400"
        response.headers.pop("Vary", None)
        response.headers.pop("Set-Cookie", None)
        response.headers.pop("Pragma", None)
        response.headers.pop("Expires", None)
    elif request.method == "GET" and req_path == "/offline" and response.status_code == 200:
        response.headers["Cache-Control"] = "public, max-age=3600, s-maxage=3600"
        response.headers.pop("Vary", None)
        response.headers.pop("Set-Cookie", None)
        response.headers.pop("Pragma", None)
        response.headers.pop("Expires", None)
    elif req_path == "/static/sw.js" and response.status_code < 400:
        response.headers["Service-Worker-Allowed"] = "/"
        response.headers["Cache-Control"] = "public, max-age=0, must-revalidate"
        response.headers.pop("Pragma", None)
        response.headers.pop("Expires", None)
    elif (
        (
            req_path.startswith("/static/")
            or req_path
            in (
                "/favicon.ico",
                "/favicon.png",
                "/favicon.svg",
                "/apple-touch-icon.png",
                "/manifest.json",
                "/zalo_verifierETxaS-3JScaUpDnKdkDmOs7N_42DeYuSDJap.html",
            )
        )
        and response.status_code < 400
    ):
        response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        response.headers.pop("Vary", None)
        response.headers.pop("Set-Cookie", None)
        response.headers.pop("Pragma", None)
        response.headers.pop("Expires", None)
    elif _is_home_edge_cacheable_response(response):
        # Vercel Edge Cache cho trang chủ GET / (0 Vary, 0 Set-Cookie, không đụng session)
        set_edge_fn(response, s_maxage=120, swr=600, max_age=30)
    elif (
        request.method == "GET"
        and req_path in _PUBLIC_CACHEABLE_PATHS
        and response.status_code == 200
        and not _has_nocache_query()
        and "no-store" not in response.headers.get("Cache-Control", "")
    ):
        # Vercel Edge CDN cho các GET danh mục & home-feed công khai (xóa Vary & Set-Cookie)
        existing_cc = str(response.headers.get("Cache-Control") or "").strip()
        if req_path == "/api/public/notifications":
            if existing_cc.lower().startswith("public"):
                response.headers.pop("Vary", None)
                response.headers.pop("Set-Cookie", None)
                response.headers.pop("Pragma", None)
                response.headers.pop("Expires", None)
            else:
                set_no_store_fn(response)
        elif req_path == "/api/public/leaderboard":
            if existing_cc.lower().startswith("public"):
                response.headers.pop("Vary", None)
                response.headers.pop("Set-Cookie", None)
                response.headers.pop("Pragma", None)
                response.headers.pop("Expires", None)
            else:
                set_edge_fn(response, s_maxage=15, swr=30, max_age=5)
        elif req_path in _CATALOG_EDGE_CACHEABLE_PATHS:
            set_edge_fn(response, s_maxage=25, swr=45, max_age=10)
        else:
            set_edge_fn(response, s_maxage=120, swr=600, max_age=30)
    elif (
        request.method == "GET"
        and req_path in _LEGAL_CACHEABLE_PATHS
        and response.status_code == 200
    ):
        set_edge_fn(response, s_maxage=86400, swr=604800, max_age=0)
    elif _is_seo_redirect_edge_cacheable_response(response):
        response.headers.pop("Vary", None)
        response.headers.pop("Set-Cookie", None)
        response.headers["Cache-Control"] = "public, s-maxage=86400"
        response.headers.pop("Pragma", None)
        response.headers.pop("Expires", None)
    elif _is_seo_edge_cacheable_response(response):
        # Các trang SEO / Công cụ / /blog / /danh-gia / /sitemap.xml / /llms.txt đệm Edge 120s + SWR 600s
        set_edge_fn(response, s_maxage=120, swr=600, max_age=30)
    elif request.method == "GET" and req_path == "/api/tools/avatar-proxy" and response.status_code == 200:
        response.headers.pop("Set-Cookie", None)
        response.headers.pop("Pragma", None)
        response.headers.pop("Expires", None)
        if not response.headers.get("Cache-Control"):
            response.headers["Cache-Control"] = "public, max-age=86400, s-maxage=86400"
    else:
        set_no_store_fn(response)

    is_admin_document = req_path == "/admin" or req_path.startswith("/admin/")
    telegram_may_frame = is_admin_document or req_path == "/lumi"
    frame_policy = "frame-ancestors 'self' https://web.telegram.org" if telegram_may_frame else "frame-ancestors 'self'"
    if telegram_may_frame:
        # Native Telegram opens a top-level WebView; only its web client needs framing.
        response.headers.pop("X-Frame-Options", None)
    else:
        response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")

    if response.mimetype == "text/html":
        # Lowest-risk enforced document policy. Existing inline scripts/styles
        # and dynamically loaded SDK/assets need a separate migration before
        # script-src/default-src restrictions; don't break checkout or WebViews.
        document_policy = "; ".join((
            "object-src 'none'", "base-uri 'self'", "form-action 'self'", frame_policy,
        ))
        response.headers.setdefault("Content-Security-Policy", document_policy)
        csp.add_report_only_header(response)
    elif is_admin_document:
        # Preserve the prior framing policy for non-HTML admin responses.
        response.headers.setdefault("Content-Security-Policy", frame_policy)

    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=(), payment=()")
    if request.is_secure or request.headers.get("X-Forwarded-Proto", "").lower() == "https":
        response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
    _append_partitioned_to_set_cookie_headers(response)
    return _maybe_gzip_response(response)

# Rate limit cooldown globals
_last_cron_time = 0
_file_locks = {
    "orders": threading.Lock(),
    "config": threading.Lock(),
    "bank_cache": threading.Lock()
}

def admin_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if not is_admin_authenticated():
            return jsonify({
                "ok": False,
                "success": False,
                "error": "Phiên đăng nhập hết hạn, vui lòng đăng nhập lại.",
                "msg": "Phiên đăng nhập hết hạn, vui lòng đăng nhập lại.",
                "need_login": True,
            }), 401
        return f(*args, **kwargs)
    return decorated

AUTONHANH_API_BASE = "https://autonhanh.com/api"

# ==========================================
# DATA ACCESS & GITHUB SYNC HELPERS
# ==========================================
def get_github_auth():
    cfg = load_config()
    gh = cfg.get("github", {})
    repo = os.environ.get("GITHUB_REPO") or gh.get("repo", "")
    token = os.environ.get("GITHUB_TOKEN") or gh.get("token", "")
    branch = os.environ.get("GITHUB_BRANCH") or gh.get("branch", "main")
    sync_enabled = bool(gh.get("sync_enabled", False) and repo and token)
    return repo, token, branch, sync_enabled

def sync_file_to_github_now(filename):
    repo, token, branch, sync_enabled = get_github_auth()
    if not sync_enabled or not token:
        return False, "GitHub sync is disabled or missing credentials."

    if filename == "orders.json":
        filepath = ORDERS_FILE if os.path.exists(ORDERS_FILE) else os.path.join(BASE_DIR, "orders.json")
    elif filename == "deleted_orders.json":
        filepath = DELETED_ORDERS_FILE if os.path.exists(DELETED_ORDERS_FILE) else os.path.join(BASE_DIR, "deleted_orders.json")
    elif filename == "config.json":
        filepath = CONFIG_FILE if os.path.exists(CONFIG_FILE) else os.path.join(BASE_DIR, "config.json")
    else:
        filepath = os.path.join(BASE_DIR, filename)

    if not os.path.exists(filepath):
        return False, f"File {filename} not found."

    target_repos = [repo]

    try:
        with open(filepath, "r", encoding="utf-8") as f:
            content = f.read()

        if filename == "config.json":
            try:
                parsed_cfg = json.loads(content)
                if isinstance(parsed_cfg, dict):
                    content = json.dumps(
                        redact_config_secrets_for_backup(parsed_cfg),
                        indent=2,
                        ensure_ascii=False,
                    )
            except Exception:
                return False, "Refused to push unparseable config.json to GitHub."

        content_b64 = base64.b64encode(content.encode("utf-8")).decode("ascii")
        headers = {
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github.v3+json",
            "Content-Type": "application/json",
            "User-Agent": "DTH-Portal-Sync"
        }

        overall_ok = True
        for r_name in target_repos:
            try:
                url = f"https://api.github.com/repos/{r_name}/contents/{filename}"
                sha = None
                r_get = pooled_get(url, headers=headers, requests_mod=requests, timeout=4)
                if r_get.status_code == 200:
                    sha = r_get.json().get("sha")

                payload = {
                    "message": f"Auto-sync {filename} at {models.now_gmt7().strftime('%Y-%m-%d %H:%M:%S')} [skip ci]",
                    "content": content_b64,
                    "branch": branch
                }
                if sha:
                    payload["sha"] = sha

                r_put = pooled_put(url, headers=headers, json=payload, requests_mod=requests, timeout=4)
                if r_put.status_code not in (200, 201):
                    overall_ok = False
            except Exception:
                overall_ok = False

        return overall_ok, "Synced successfully"
    except Exception as e:
        return False, str(e)

def sync_file_to_github_async(filename):
    if os.environ.get("VERCEL") == "1":
        # Vercel Serverless freezes CPU immediately after return: never spawn detached daemon threads.
        return
    # Run synchronously and bounded; avoid background daemon threads.
    sync_file_to_github_now(filename)

_config_cache_mem = None
_config_cache_mtime = 0
_config_cache_ttl = 60.0  # Giữ cache 60s trong RAM instance để tránh truy vấn PostgreSQL lặp lại
_config_cache_ts = 0

_DEFAULT_CONFIG = {
    "payment": {
        "bank_id": "970454",
        "bank_name": "Ngân Hàng Bản Việt (BVBank - ZaloPay)",
        "account_number": "",
        "account_name": "",
        "thueapibank_token": os.environ.get("THUEAPIBANK_TOKEN", ""),
        "zalopay_phone": os.environ.get("ZALOPAY_PHONE", ""),
    },
    "telegram": {
        "chat_id": os.environ.get("TELEGRAM_CHAT_ID", ""),
    },
    "github": {
        "repo": os.environ.get("GITHUB_REPO", ""),
        "token": os.environ.get("GITHUB_TOKEN", ""),
        "sync_enabled": False,
    },
    "autonhanh": {
        "username": os.environ.get("AUTONHANH_USERNAME", ""),
        "password": os.environ.get("AUTONHANH_PASSWORD", ""),
        "api_token": os.environ.get("AUTONHANH_API_TOKEN", ""),
    },
    "hotlike_services": {
        "balance_alert_threshold": 2000,
        "fire": {
            "enabled": True,
            "min_quantity": 2000,
            "mother_price_per_thousand": 1000,
            "markup_percent": 200,
        },
        "moment": {
            "enabled": True,
            "min_quantity": 2000,
            "mother_price_per_thousand": 800,
            "markup_percent": 200,
        },
    },
    "margin_guard": {
        "enabled": True,
        "min_margin_pct": 20,
        "action_mode": "auto_raise",
        "round_step": 500,
    },
}

_SHOP_INFO_DEFAULTS = {
    "support_zalo": "https://zalo.me/0899195660",
    "support_phone": "0899195660",
    "support_telegram": "https://t.me/dth260106",
    "processing_time": "1 - 3 Phút",
    "announcement": "🔥 Hệ thống nạp tự động 24/7!",
    "guarantee_policy": "Cam kết uy tín 100%, hỗ trợ tận tâm 24/7.",
}

def _apply_config_defaults(data):
    if not isinstance(data, dict):
        data = {}
    for section, defaults in _DEFAULT_CONFIG.items():
        cur = data.get(section)
        if not isinstance(cur, dict):
            cur = {}
        for k, v in defaults.items():
            if isinstance(v, dict):
                sub = cur.get(k) if isinstance(cur.get(k), dict) else {}
                for sk, sv in v.items():
                    if sub.get(sk) in (None, ""):
                        sub[sk] = sv
                cur[k] = sub
            elif cur.get(k) in (None, ""):
                cur[k] = v
        data[section] = cur
    shop_info = data.get("shop_info")
    if not isinstance(shop_info, dict):
        shop_info = {}
    for k, v in _SHOP_INFO_DEFAULTS.items():
        if not shop_info.get(k):
            shop_info[k] = v
    data["shop_info"] = shop_info
    try:
        from config_manager import normalize_legacy_brand_fields
        normalize_legacy_brand_fields(data)
    except Exception:
        data["site_name"] = "DTHub"
    from services.tangtim_client import enforce_mxh_test_catalog_lock
    enforce_mxh_test_catalog_lock(data)
    return data

_APP_BRAND_DB_MIGRATED_ONCE = False

def load_config():
    global _config_cache_mem, _config_cache_mtime, _config_cache_ts, _APP_BRAND_DB_MIGRATED_ONCE
    now = time.time()
    if _config_cache_mem is not None and (now - _config_cache_ts) < _config_cache_ttl:
        return _config_cache_mem

    with _file_locks["config"]:
        if _config_cache_mem is not None and (now - _config_cache_ts) < _config_cache_ttl:
            return _config_cache_mem
        try:
            data = _load_config_from_postgres()
            if isinstance(data, dict):
                brand_dirty = False
                try:
                    from config_manager import normalize_legacy_brand_fields
                    brand_dirty = normalize_legacy_brand_fields(data)
                except Exception:
                    pass
                data = _apply_config_defaults(data)
                if brand_dirty and not _APP_BRAND_DB_MIGRATED_ONCE:
                    _APP_BRAND_DB_MIGRATED_ONCE = True
                    try:
                        _save_config_to_postgres(data)
                    except Exception:
                        pass
                _config_cache_mem = data
                _config_cache_ts = now
                config_manager._data = data
                return data
        except Exception as e:
            logger.error("Error loading config from PostgreSQL: %s", e)
        if os.path.exists(CONFIG_FILE):
            try:
                mtime = os.path.getmtime(CONFIG_FILE)
                if _config_cache_mem is not None and mtime == _config_cache_mtime:
                    _config_cache_ts = now
                    return _config_cache_mem
                with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                    data = _apply_config_defaults(json.load(f))
                    _config_cache_mem = data
                    _config_cache_mtime = mtime
                    _config_cache_ts = now
                    config_manager._data = data
                    return data
            except json.JSONDecodeError as e:
                print(f"[Error loading config JSON] {e}")
                return _apply_config_defaults({})
            except Exception as e:
                print(f"[Error loading config] {e}")
        data = _apply_config_defaults(config_manager.get_data())
        _config_cache_mem = data
        _config_cache_ts = now
        return data


_config_db_engine = None
_config_db_url = None
_config_table_ensured = False


def _get_config_db_engine():
    global _config_db_engine, _config_db_url, _config_table_ensured
    raw_url = (os.environ.get("DATABASE_URL") or "").strip()
    if not raw_url:
        return None
    raw_url = models.normalize_postgres_database_url(raw_url)
    if not raw_url.startswith(("postgresql://", "postgresql+")):
        return None
    # Reuse warm QueuePool from models.engine whenever URL matches (zero duplicate pools/TLS sockets)
    if getattr(models, "DATABASE_URL", None) == raw_url and getattr(models, "engine", None) is not None:
        return models.engine
    if _config_db_engine is None or _config_db_url != raw_url:
        if _config_db_engine is not None:
            try:
                _config_db_engine.dispose()
            except Exception:
                pass
        _config_db_engine = models.build_db_engine(raw_url)
        _config_db_url = raw_url
        _config_table_ensured = False
    return _config_db_engine


def _ensure_app_portal_config_table(engine) -> None:
    """Ensure `dth_portal_config` exists in an isolated tx so concurrent DDL races never abort caller tx (PG 25P02)."""
    global _config_table_ensured
    if _config_table_ensured:
        return
    from sqlalchemy import text
    try:
        with engine.begin() as ddl_conn:
            ddl_conn.execute(text(
                "CREATE TABLE IF NOT EXISTS dth_portal_config ("
                "config_key TEXT PRIMARY KEY, config_json TEXT NOT NULL, "
                "updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW())"
            ))
    except Exception as exc:
        logger.debug("dth_portal_config DDL notice: %s", exc)
    _config_table_ensured = True


def _load_config_from_postgres():
    from sqlalchemy import text
    engine = _get_config_db_engine()
    if engine is None:
        return None

    def _query():
        _ensure_app_portal_config_table(engine)
        with engine.begin() as connection:
            return connection.execute(
                text("SELECT config_json FROM dth_portal_config WHERE config_key = :key"),
                {"key": "site"}
            ).first()

    row = models.run_with_db_retry(_query, target_engine=engine)
    return json.loads(row[0]) if row else None


def _save_config_to_postgres(cfg):
    from sqlalchemy import text
    engine = _get_config_db_engine()
    if engine is None:
        return False
    serialized = json.dumps(cfg, ensure_ascii=False)

    def _write():
        _ensure_app_portal_config_table(engine)
        with engine.begin() as connection:
            connection.execute(
                text(
                    "INSERT INTO dth_portal_config (config_key, config_json) "
                    "VALUES (:key, :value) "
                    "ON CONFLICT (config_key) DO UPDATE SET "
                    "config_json = EXCLUDED.config_json, updated_at = NOW()"
                ),
                {"key": "site", "value": serialized}
            )
        return True

    return models.run_with_db_retry(_write, target_engine=engine)


def save_config(cfg, sync_github=True):
    global _config_cache_mem, _config_cache_mtime, _config_cache_ts
    from services.tangtim_client import enforce_mxh_test_catalog_lock
    enforce_mxh_test_catalog_lock(cfg)
    with _file_locks["config"]:
        database_saved = False
        try:
            database_saved = _save_config_to_postgres(cfg)
        except Exception as e:
            logger.error("Error saving config to PostgreSQL: %s", e)

        file_saved = False
        try:
            with open(CONFIG_FILE, "w", encoding="utf-8") as f:
                json.dump(cfg, f, indent=2, ensure_ascii=False)
            file_saved = True
        except Exception as e:
            logger.error("Error saving config file %s: %s", CONFIG_FILE, e)

        if not database_saved and not file_saved:
            return False

        try:
            config_manager._data = cfg
            _config_cache_mem = None
            _config_cache_ts = 0
            _config_cache_mtime = 0
            with _RAM_CACHE_LOCK:
                _RAM_CACHE.clear()
            try:
                import routes.orders as orders_routes
                status_cache = getattr(orders_routes, "_STATUS_CACHE", None)
                if isinstance(status_cache, dict):
                    status_cache["ts"] = 0.0
                    status_cache["data"] = None
            except Exception:
                pass
            try:
                from services.partners import invalidate_catalog_cache
                invalidate_catalog_cache()
            except Exception:
                pass
        except Exception as e:
            logger.error("Error updating config cache: %s", e)

    if sync_github and file_saved:
        sync_file_to_github_async("config.json")
    return True

_orders_cache_mem = None
_orders_cache_ttl = 10.0  # 10s cache trong cùng serverless invocation
_recent_history_cache = None  # Cache 30s cho ticker /api/public/recent-history
_recent_history_ts = 0.0
_orders_cache_ts = 0

def load_orders():
    global _orders_cache_mem, _orders_cache_ts
    now = time.time()
    if _orders_cache_mem is not None and (now - _orders_cache_ts) < _orders_cache_ttl:
        return _orders_cache_mem

    deleted_ids = get_deleted_order_ids()
    data = {}

    # 1. Primary Source of Truth: Database (models.Order)
    try:
        db = models.SessionLocal()
        try:
            db_orders = db.query(models.Order).all()
            for o in db_orders:
                oid = str(o.order_id).strip().upper()
                if oid not in deleted_ids:
                    data[oid] = o.to_dict()
        except Exception:
            try:
                db.rollback()
            except Exception:
                pass
            raise
        finally:
            db.close()
    except Exception as e:
        print(f"[Error loading orders from DB] {e}")

    # N?u database d? c don, tr? v? ngay (b?n v?ng trn Vercel serverless)
    if data:
        _orders_cache_mem = data
        _orders_cache_ts = now
        return data

    with _file_locks["orders"]:
        target_file = ORDERS_FILE if os.path.exists(ORDERS_FILE) else os.path.join(BASE_DIR, "orders.json")
        if os.path.exists(target_file):
            try:
                with open(target_file, "r", encoding="utf-8") as f:
                    raw = json.load(f)
                    if isinstance(raw, dict):
                        data = {k: v for k, v in raw.items() if str(k).upper() not in deleted_ids}
                    elif isinstance(raw, list):
                        data = {o.get("order_id"): o for o in raw if o.get("order_id") and str(o.get("order_id")).upper() not in deleted_ids}
            except Exception as e:
                print(f"[Error loading orders from {target_file}] {e}")

        # KHÔNG BAO GIỜ hồi sinh đơn đã xóa từ bundled file
        clean_data = {k: v for k, v in data.items() if str(k).upper() not in deleted_ids}
        _orders_cache_mem = clean_data
        _orders_cache_ts = now
        return clean_data

def save_orders(orders, sync_github=True):
    global _orders_cache_mem, _orders_cache_ts, _recent_history_cache, _recent_history_ts
    with _file_locks["orders"]:
        deleted_ids = get_deleted_order_ids()
        clean_orders = {k: v for k, v in orders.items() if str(k).upper() not in deleted_ids}
        _orders_cache_mem = None
        _orders_cache_ts = 0
        _recent_history_cache = None
        _recent_history_ts = 0.0
        with _RAM_CACHE_LOCK:
            _RAM_CACHE.pop("public:recent_history", None)
        try:
            with open(ORDERS_FILE, "w", encoding="utf-8") as f:
                json.dump(clean_orders, f, indent=2, ensure_ascii=False)
            local_orders = os.path.join(BASE_DIR, "orders.json")
            if local_orders != ORDERS_FILE:
                try:
                    with open(local_orders, "w", encoding="utf-8") as f:
                        json.dump(clean_orders, f, indent=2, ensure_ascii=False)
                except Exception:
                    pass
            if sync_github:
                sync_file_to_github_async("orders.json")
            return True
        except Exception as e:
            print(f"[Error saving orders] {e}")
            return False

_bank_cache_mem = {"last_check": 0, "processed_trans": [], "rate_limit_until": 0, "cached_trans_list": [], "last_fetch_time": 0}

def get_bank_cache():
    global _bank_cache_mem
    with _file_locks["bank_cache"]:
        disk_data = {}
        if os.path.exists(BANK_CACHE_FILE):
            try:
                with open(BANK_CACHE_FILE, "r", encoding="utf-8") as f:
                    disk_data = json.load(f)
            except Exception:
                pass
        res = {"last_check": 0, "processed_trans": [], "rate_limit_until": 0, "cached_trans_list": [], "last_fetch_time": 0}
        res.update(disk_data)
        for k, v in _bank_cache_mem.items():
            if v:
                if k in ("rate_limit_until", "last_check", "last_fetch_time"):
                    res[k] = max(res.get(k, 0), v)
                elif k == "cached_trans_list" and not res.get("cached_trans_list"):
                    res[k] = v
                elif k == "processed_trans":
                    merged = list(set(res.get("processed_trans", []) + v))[-200:]
                    res[k] = merged
        return res

def save_bank_cache(cache):
    global _bank_cache_mem
    with _file_locks["bank_cache"]:
        _bank_cache_mem.update(cache)
        try:
            with open(BANK_CACHE_FILE, "w", encoding="utf-8") as f:
                json.dump(cache, f, indent=2, ensure_ascii=False)
        except Exception:
            pass

# ==========================================
# TELEGRAM NOTIFICATIONS & INTERACTIVE TOOLS
# ==========================================
_telegram_msg_debounce_cache = {}

def send_telegram_msg(msg_text, reply_markup=None, chat_id=None, debounce_sec=40):
    from services.telegram_bot import (
        _resolve_target_chat_id,
        _scrub_tg_secret,
        sanitize_inline_keyboard_markup,
        truncate_telegram_html,
    )
    cfg = load_config()
    tg = cfg.get("telegram", {})
    is_direct_reply = chat_id is not None and str(chat_id).strip() != ""
    if not is_direct_reply and not tg.get("enabled", True):
        return False
    bot_token = str(os.getenv("TELEGRAM_BOT_TOKEN") or "").strip()
    cfg_chat = tg.get("chat_id") or cfg.get("telegram_chat_id")
    target_chat_id = _resolve_target_chat_id(chat_id, None) if is_direct_reply else _resolve_target_chat_id(None, cfg_chat)
    if not bot_token or not target_chat_id:
        logger.warning(
            "[Telegram sendMessage skipped] missing_token=%s missing_chat_id=%s",
            not bool(bot_token),
            not bool(target_chat_id),
        )
        return False

    safe_msg_text = truncate_telegram_html(str(msg_text or ""), max_len=4096)

    # Debounce check only for automated admin broadcasts (never suppress direct customer/webhook replies)
    if not is_direct_reply and debounce_sec and debounce_sec > 0:
        try:
            import hashlib
            now_time = time.time()
            for k in list(_telegram_msg_debounce_cache.keys()):
                if now_time - _telegram_msg_debounce_cache[k] > 600:
                    _telegram_msg_debounce_cache.pop(k, None)

            norm_text = re.sub(r"\s+", " ", safe_msg_text).strip()
            msg_hash = hashlib.md5(f"{target_chat_id}:{norm_text}".encode("utf-8")).hexdigest()
            if (now_time - _telegram_msg_debounce_cache.get(msg_hash, 0)) < debounce_sec:
                safe_print(f"[Telegram Debounce] Skipped duplicate message within {debounce_sec}s")
                return True
            _telegram_msg_debounce_cache[msg_hash] = now_time
        except Exception as ex_db:
            safe_print(f"[Telegram Debounce Error] {ex_db}")

    url = f"https://api.telegram.org/bot{bot_token}/sendMessage"
    payload = {
        "chat_id": str(target_chat_id),
        "text": safe_msg_text,
        "parse_mode": "HTML",
        "disable_web_page_preview": True
    }
    if reply_markup:
        payload["reply_markup"] = sanitize_inline_keyboard_markup(reply_markup)

    try:
        r = pooled_post(url, json=payload, requests_mod=requests, timeout=6)
        try:
            data = r.json()
        except ValueError:
            data = {}
        ok = r.status_code == 200 and (data.get("ok", True) if isinstance(data, dict) else True)
        if not ok:
            logger.error(
                "[Telegram sendMessage failed] status=%s chat_id=%s body=%s",
                r.status_code,
                target_chat_id,
                _scrub_tg_secret((r.text or "")[:500], bot_token),
            )
        return ok
    except Exception as e:
        logger.warning("[Telegram sendMessage exception] chat_id=%s err=%s", target_chat_id, _scrub_tg_secret(str(e), bot_token))
        return False


def _build_order_alert_kb_safe(order_id, service_type="", status="", fallback_kb=None):
    if not order_id:
        return fallback_kb
    try:
        from services.telegram_admin_bot import build_order_alert_keyboard
        kb = build_order_alert_keyboard(str(order_id), str(service_type or ""), status=str(status or ""))
        return kb or fallback_kb
    except Exception:
        return fallback_kb


def _send_telegram_alert_safe(msg_text, order_id=None, service_type="", status="", fallback_kb=None):
    kb = _build_order_alert_kb_safe(order_id, service_type=service_type, status=status, fallback_kb=fallback_kb)
    try:
        return send_telegram_msg(msg_text, reply_markup=kb)
    except TypeError:
        return send_telegram_msg(msg_text)

def notify_new_order(order):
    import html as _html
    from services.telegram_bot import safe_callback_data

    stype = classify_order_service_type(order)
    oid = str(order.get("order_id") or "").strip()
    oid_safe = _html.escape(oid)
    amt_safe = _html.escape(str(order.get("amount_formatted") or format_currency_vnd(order.get("amount", 0))))
    zalo_safe = _html.escape(str(order.get("zalo") or "Chưa nhập"))
    pkg_safe = _html.escape(str(order.get("package_name") or ""))

    if stype == "chungsuc":
        title = "🎮 <b>[ĐƠN CHUNG SỨC MỚI]</b>"
        detail = (
            f"• Gói: <b>{pkg_safe}</b> ({_html.escape(str(order.get('turns') or ''))} lượt)\n"
            f"• Mã mời: <code>{_html.escape(str(order.get('code') or ''))}</code>\n"
        )
    elif stype == "locket":
        title = "💛 <b>[ĐƠN LOCKET GOLD MỚI]</b>"
        detail = (
            f"• Username: <b>@{_html.escape(str(order.get('username') or ''))}</b>\n"
            f"• Gói: <b>{pkg_safe}</b>\n"
        )
    elif stype == "hotlike":
        title = "🔥 <b>[ĐƠN TĂNG HOT MỚI]</b>"
        detail = (
            f"• Dịch vụ: <b>{pkg_safe}</b>\n"
            f"• UID: <code>{_html.escape(str(order.get('uid') or order.get('code') or ''))}</code>\n"
            f"• Số lượng: <b>{int(order.get('quantity') or 0):,}</b>\n"
        )
    elif stype == "premium":
        plat = str(order.get("platform_name") or "Chợ Premium")
        title = f"💎 <b>[ĐƠN CHỢ PREMIUM MỚI - {_html.escape(plat.upper())}]</b>"
        detail = (
            f"• Nền tảng: <b>{_html.escape(plat)}</b>\n"
            f"• Gói: <b>{pkg_safe}</b> ({_html.escape(str(order.get('duration', '') or ''))})\n"
            f"• Tài khoản/Email: <code>{_html.escape(str(order.get('target') or ''))}</code>\n"
            f"• Ghi chú: {_html.escape(str(order.get('note') or 'Không có'))}\n"
        )
    else:
        title = "🚀 <b>[ĐƠN MẠNG XÃ HỘI MỚI]</b>"
        detail = (
            f"• Dịch vụ: <b>{pkg_safe}</b>\n"
            f"• Link: <code>{_html.escape(str(order.get('link') or ''))}</code>\n"
            f"• Số lượng: <b>{int(order.get('quantity') or 0):,}</b>\n"
        )

    msg = (
        f"{title}\n"
        f"• Mã đơn: <b>#{oid_safe}</b>\n"
        f"{detail}"
        f"• Số tiền: <b>{amt_safe}</b> | Zalo: <code>{zalo_safe}</code>\n"
        f"⏳ <i>Trạng thái: Chờ thanh toán</i>"
    )
    reply_markup = {
        "inline_keyboard": [
            [
                {"text": f"✅ Duyệt #{oid}", "callback_data": safe_callback_data("btn:duyet:", oid)},
                {"text": f"🚀 Đẩy #{oid}", "callback_data": safe_callback_data("btn:day:", oid)},
            ],
            [
                {"text": "🏦 Quét Bank", "callback_data": "btn:bank"},
                {"text": "📊 Thống Kê", "callback_data": "btn:stats"},
            ],
        ]
    }
    send_telegram_msg(msg, reply_markup=reply_markup)


def notify_payment_success(order, trans_id=None, force=False):
    import html as _html
    from services.telegram_bot import safe_callback_data

    if not order:
        return
    s_tid = str(trans_id or "").strip()
    if s_tid and s_tid in models.KNOWN_PROCESSED_TRANSACTIONS and not force:
        return
    if (order.get("telegram_paid_notified") or order.get("is_notified")) and not force:
        return
    order["telegram_paid_notified"] = True
    order["notified_paid"] = True
    stype = order.get("service_type")
    oid = str(order.get("order_id") or "").strip()
    oid_safe = _html.escape(oid)
    amt_safe = _html.escape(str(order.get("amount_formatted") or f"{int(order.get('amount') or 0):,}đ"))
    pkg_name = str(order.get("package_name") or "")

    if stype == "chungsuc":
        svc_name = f"Chung Sức - {pkg_name}"
    elif stype == "locket":
        svc_name = f"Locket Gold - {pkg_name} (@{order.get('username') or ''})"
    elif stype == "hotlike":
        uid_val = order.get("uid") or order.get("code") or ""
        qty_val = int(order.get("quantity") or 0)
        svc_name = f"Tăng Hot - {pkg_name} (UID: {uid_val}, SL: {qty_val:,})"
    elif stype == "premium" or (oid and str(oid).startswith("PR")):
        plat = str(order.get("platform_name") or "Chợ Premium")
        svc_name = f"Chợ Premium - {plat} ({pkg_name})"
    else:
        svc_name = f"MXH - {pkg_name}"

    msg = (
        f"💰 <b>[THANH TOÁN THÀNH CÔNG: #{oid_safe}]</b> (+{amt_safe})\n"
        f"• Dịch vụ: <b>{_html.escape(svc_name)}</b>\n"
        f"• Zalo: <code>{_html.escape(str(order.get('zalo', 'N/A') or 'N/A'))}</code> | "
        f"GD: <code>{_html.escape(str(trans_id or 'Auto VietQR'))}</code>\n"
        f"⚡ <i>Hệ thống đang tự động kích hoạt...</i>"
    )
    reply_markup = {
        "inline_keyboard": [
            [
                {"text": f"🚀 Đẩy Ngay #{oid}", "callback_data": safe_callback_data("btn:day:", oid)},
                {"text": "🔄 Check Web Mẹ", "callback_data": "btn:check"},
            ]
        ]
    }
    send_telegram_msg(msg, reply_markup=reply_markup)

# ==========================================
# SERVICE 1: CHUNG SỨC LIÊN QUÂN (AUTONHANH)
# ==========================================
def extract_invite_code(text):
    if not text:
        return ""
    text = str(text).strip()
    match_dash = re.search(r"--\s*([A-Za-z0-9_-]+)\s*--", text)
    if match_dash:
        return match_dash.group(1).strip()
    if "http" in text:
        match_url = re.search(r"[?&](?:code|id|invite|c|token)=([A-Za-z0-9_-]+)", text)
        if match_url:
            return match_url.group(1).strip()
    cleaned = re.sub(r"\[\[.*?\]\]", "", text).strip()
    match_kw = re.search(r"(?:mã\s*mời|mã|code)[:\s\-]*([A-Za-z0-9_-]{4,30})", cleaned, re.IGNORECASE)
    if match_kw:
        return match_kw.group(1).strip()
    match_pure = re.match(r"^([A-Za-z0-9_-]{4,35})$", cleaned.strip())
    if match_pure:
        return match_pure.group(1).strip()
    tokens = re.findall(r"[A-Za-z0-9_-]{6,30}", cleaned)
    if tokens:
        return tokens[0].strip()
    return text.strip()

def autonhanh_login(username=None, password=None):
    cfg = load_config()
    an_cfg = cfg.get("autonhanh", {})
    from services.partner_http import build_partner_headers, clean_secret_value, safe_parse_json_response

    user = clean_secret_value(username or an_cfg.get("username"))
    pwd = str(password or an_cfg.get("password") or "").strip()
    if not user or not pwd:
        return None, "Chưa cấu hình tài khoản AutoNhanh"

    url = f"{AUTONHANH_API_BASE}/auth/login"
    headers = build_partner_headers({"Content-Type": "application/json"})
    payload = {"username": user, "password": pwd}
    try:
        res = pooled_post(url, json=payload, headers=headers, requests_mod=requests, timeout=DEFAULT_HTTP_TIMEOUT)
        ok_j, data, parse_err = safe_parse_json_response(res, partner_name="AutoNhanh", url=url, secret_values=(pwd,))
        if not ok_j or not isinstance(data, dict):
            return None, parse_err or f"HTTP {getattr(res, 'status_code', 'N/A')}"
        if res.status_code == 200 and data.get("token"):
            token = data.get("token")
            an_cfg["token"] = token
            cfg["autonhanh"] = an_cfg
            save_config(cfg, sync_github=False)
            return token, None
        return None, data.get("message") or f"HTTP {res.status_code}"
    except Exception as e:
        return None, str(e)

def autonhanh_fetch_balance(token=None):
    cfg = load_config()
    an_cfg = cfg.get("autonhanh", {})
    from services.partner_http import clean_secret_value, safe_partner_request

    api_token = clean_secret_value(token or an_cfg.get("api_token") or os.environ.get("AUTONHANH_API_TOKEN") or "")
    url = f"{AUTONHANH_API_BASE}/wallets/me"
    headers = {"x-api-token": api_token, "Content-Type": "application/json"}
    try:
        ok_j, res, data, err = safe_partner_request(
            "GET",
            url,
            partner_name="AutoNhanh",
            read_only=True,
            secret_values=(api_token,),
            requests_mod=requests,
            http_fn=pooled_get,
            headers=headers,
            timeout=DEFAULT_HTTP_TIMEOUT,
        )
        if ok_j and getattr(res, "status_code", 0) == 200 and isinstance(data, dict):
            return data.get("balance", 0), None
        return None, err or f"HTTP {getattr(res, 'status_code', 'N/A')}"
    except Exception as e:
        return None, str(e)

def autonhanh_calculate_packs(order):
    pkg_id = order.get("package_id")
    turns = int(order.get("turns", 0))
    if pkg_id == "goi_tuy_chon":
        cfg = load_config()
        tuy_chon = cfg.get("chungsuc_packages", {}).get("goi_tuy_chon", {})
        turns_per_pack = int(tuy_chon.get("turns_per_pack", 38))
        return max(1, (turns + turns_per_pack - 1) // turns_per_pack)
    elif pkg_id == "full_3_ruong":
        return 9
    elif pkg_id == "ruong_ss":
        return 4
    elif pkg_id == "san_sss_700":
        return 27
    elif pkg_id == "goi_1k2_sss":
        return 32
    return max(1, (turns + 37) // 38)

def autonhanh_check_batch_status(batch_id, token=None):
    """Kiểm tra trực tiếp trạng thái tiến độ lượt buff batch trên AutoNhanh."""
    if not batch_id:
        return None
    cfg = load_config()
    an_cfg = cfg.get("autonhanh", {})
    if not token:
        token = an_cfg.get("token")
        if not token:
            token, _ = autonhanh_login()
    if not token:
        return None

    url = f"{AUTONHANH_API_BASE}/batches/{batch_id}"
    headers = {
        "Authorization": f"Bearer {token}",
        "User-Agent": "Mozilla/5.0"
    }
    try:
        from services.partner_http import safe_parse_json_response
        res = pooled_get(url, headers=headers, requests_mod=requests, timeout=DEFAULT_HTTP_TIMEOUT)
        if res.status_code == 200:
            ok_j, parsed_b, _ = safe_parse_json_response(res, partner_name="AutoNhanh", url=url, secret_values=(token,))
            return parsed_b if ok_j else None
        elif res.status_code == 401:
            new_tok, _ = autonhanh_login()
            if new_tok:
                headers["Authorization"] = f"Bearer {new_tok}"
                r2 = pooled_get(url, headers=headers, requests_mod=requests, timeout=DEFAULT_HTTP_TIMEOUT)
                if r2.status_code == 200:
                    ok_j2, parsed_b2, _ = safe_parse_json_response(r2, partner_name="AutoNhanh", url=url, secret_values=(new_tok,))
                    return parsed_b2 if ok_j2 else None
    except Exception as e:
        logger.error(f"Error checking AutoNhanh batch {batch_id}: {e}")
    return None

def autonhanh_process_order(order, force=False):
    cfg = load_config()
    an_cfg = cfg.get("autonhanh", {})
    if not force and not an_cfg.get("enabled", True):
        return False, "Tính năng AutoNhanh đang tắt"

    if (
        order.get("service_type") == "hotlike"
        or order.get("hotlike_type")
        or order.get("package_id") in ("fire", "moment")
        or str(order.get("order_id") or "").startswith("HL")
    ):
        from services.partners import autonhanh_submit_hotlike_order
        result = autonhanh_submit_hotlike_order(order, an_cfg)
        orders = load_orders()
        orders[order.get("order_id")] = order
        save_orders(orders)
        return result

    token = an_cfg.get("token")
    if not token:
        token, err = autonhanh_login()
        if not token:
            order["autonhanh_status"] = "AUTH_FAILED"
            order["autonhanh_error"] = err
            orders = load_orders()
            orders[order.get("order_id")] = order
            save_orders(orders)
            return False, err

    if order.get("service_type") == "hotlike":
        hl_uid = str(order.get("uid") or order.get("code") or "").strip()
        hl_qty = int(order.get("quantity") or 2000)
        hl_service_id = str(order.get("provider_service_id") or "").strip()
        url = f"{AUTONHANH_API_BASE}/batches"
        headers = {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "Idempotency-Key": str(uuid.uuid5(uuid.NAMESPACE_URL, f"dth206-hotlike-{order.get('order_id') or hl_uid}"))
        }
        payload = {
            "uid": hl_uid,
            "quantity": hl_qty,
            "service_type": order.get("hotlike_type", "fire"),
            "note": f"DTH Portal #{order.get('order_id')}"
        }
        if hl_service_id:
            payload["service_id"] = hl_service_id
        try:
            from services.partner_http import safe_parse_json_response
            res = pooled_post(url, json=payload, headers=headers, requests_mod=requests, timeout=(5, 25))
            ok_j, parsed_res, parse_err = safe_parse_json_response(res, partner_name="AutoNhanh", url=url, secret_values=(token,))
            res_data = parsed_res if (ok_j and isinstance(parsed_res, dict)) else {}
            if not ok_j and res.status_code not in (200, 201):
                err_msg = parse_err or f"HTTP {res.status_code}"
                order["autonhanh_status"] = "FAILED"
                order["autonhanh_error"] = err_msg
                orders = load_orders()
                orders[order.get("order_id")] = order
                save_orders(orders)
                return False, err_msg
            if res.status_code in (200, 201) and (res_data.get("id") or res_data.get("success")):
                batch_id = res_data.get("id")
                raw_st = str(res_data.get("status", "RUNNING")).upper()
                order["autonhanh_batch_id"] = batch_id
                order["autonhanh_response"] = res_data
                if raw_st == "DONE":
                    order["status"] = "COMPLETED"
                    order["autonhanh_status"] = "DONE"
                    order["completed_at"] = models.now_gmt7().strftime("%Y-%m-%d %H:%M:%S")
                else:
                    order["status"] = "PROCESSING"
                    order["autonhanh_status"] = raw_st or "RUNNING"
                orders = load_orders()
                orders[order.get("order_id")] = order
                save_orders(orders)
                return True, res_data
            err_msg = res_data.get("message") or res_data.get("error") or f"HTTP {res.status_code}"
            order["autonhanh_status"] = "FAILED"
            order["autonhanh_error"] = err_msg
            orders = load_orders()
            orders[order.get("order_id")] = order
            save_orders(orders)
            return False, err_msg
        except Exception as e:
            order["autonhanh_status"] = "ERROR"
            order["autonhanh_error"] = str(e)
            orders = load_orders()
            orders[order.get("order_id")] = order
            save_orders(orders)
            return False, str(e)

    balance, bal_err = autonhanh_fetch_balance(token)
    if balance is not None:
        an_cfg["last_balance"] = balance
        an_cfg["last_check_time"] = models.now_gmt7().strftime("%Y-%m-%d %H:%M:%S")
        cfg["autonhanh"] = an_cfg
        save_config(cfg, sync_github=False)

    packs = autonhanh_calculate_packs(order)
    price_per_pack = int(an_cfg.get("price_per_pack_xu", 760))
    required_xu = packs * price_per_pack

    if balance is not None and balance < required_xu:
        err_msg = f"Thiếu {required_xu - balance:,} Xu (Cần {required_xu:,} Xu, có {balance:,} Xu)"
        order["autonhanh_status"] = "OUT_OF_BALANCE"
        order["autonhanh_error"] = err_msg
        orders = load_orders()
        orders[order.get("order_id")] = order
        save_orders(orders)
        _send_telegram_alert_safe(
            f"⚠️ <b>[CẢNH BÁO AUTONHANH HẾT XU]</b>\nĐơn #{order.get('order_id')}: {err_msg}",
            order_id=order.get("order_id"),
            service_type=order.get("service_type") or "chungsuc",
            status="OUT_OF_BALANCE",
        )
        return False, err_msg

    url = f"{AUTONHANH_API_BASE}/batches"
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        "Idempotency-Key": str(uuid.uuid5(uuid.NAMESPACE_URL, f"dth206-cs-{order.get('order_id') or order.get('code') or ''}"))
    }
    raw_code = str(order.get("code") or "").strip()
    payload = {
        "invite_code": raw_code,
        "pack_count": int(packs),
        "note": f"DTH Portal #{order.get('order_id')}"
    }

    try:
        res = pooled_post(url, json=payload, headers=headers, requests_mod=requests, timeout=(5, 25))
        from services.partner_http import safe_parse_json_response
        ok_j, parsed_res, parse_err = safe_parse_json_response(res, partner_name="AutoNhanh", url=url, secret_values=(token,))
        res_data = parsed_res if (ok_j and isinstance(parsed_res, dict)) else {}
        if not ok_j and getattr(res, "status_code", 0) not in (200, 201):
            order["autonhanh_status"] = "FAILED"
            order["autonhanh_error"] = parse_err
            return False, parse_err
        if res.status_code in (200, 201) and res_data.get("id"):
            batch_id = res_data.get("id")
            raw_st = str(res_data.get("status", "RUNNING")).upper()
            order["autonhanh_batch_id"] = batch_id
            order["autonhanh_response"] = res_data

            if raw_st == "DONE":
                order["status"] = "COMPLETED"
                order["autonhanh_status"] = "DONE"
                order["completed_at"] = models.now_gmt7().strftime("%Y-%m-%d %H:%M:%S")
            else:
                order["status"] = "PROCESSING"
                order["autonhanh_status"] = raw_st or "RUNNING"

            orders = load_orders()
            orders[order.get("order_id")] = order
            save_orders(orders)

            reply_kb = {
                "inline_keyboard": [
                    [
                        {"text": "🔄 Check Trạng Thái", "callback_data": "btn:check"},
                        {"text": "📊 Thống Kê", "callback_data": "btn:stats"}
                    ]
                ]
            }
            send_telegram_msg(
                f"🚀 <b>[AUTONHANH ĐÃ NHẬN BATCH CHUNG SỨC]</b>\n"
                f"• Đơn: <b>#{order.get('order_id')}</b>\n"
                f"• Gói: {order.get('package_name')} ({packs} packs)\n"
                f"• Mã mời: <code>{raw_code}</code>\n"
                f"• Batch ID: <code>{batch_id}</code>\n"
                f"• Trạng thái máy chủ: <b>{order['autonhanh_status']}</b>\n"
                f"<i>Hệ thống cron sẽ tự động theo dõi và báo Telegram khi hoàn tất 100%!</i>",
                reply_markup=reply_kb
            )
            return True, res_data
        else:
            err = res_data.get("message") or f"HTTP {res.status_code}"
            order["autonhanh_status"] = "FAILED"
            order["autonhanh_error"] = err
            order["needs_customer_update"] = True
            order["customer_update_type"] = "code"
            order["customer_error_msg"] = "Mã mời Liên Quân của bạn không hợp lệ hoặc đã hết hạn. Vui lòng dán link sự kiện hoặc mã mời mới bên dưới để hệ thống tiếp tục xử lý tự động!"
            orders = load_orders()
            orders[order.get("order_id")] = order
            save_orders(orders)

            oid = order.get("order_id")
            reply_kb = {
                "inline_keyboard": [
                    [
                        {"text": f"✏️ Sửa Mã #{oid}", "callback_data": f"btn:sua:{oid}"},
                        {"text": f"🚀 Đẩy Lại #{oid}", "callback_data": f"btn:day:{oid}"}
                    ],
                    [
                        {"text": f"🗑️ Xóa Đơn #{oid}", "callback_data": f"btn:xoa:{oid}"},
                        {"text": "📋 Xem Đơn Lỗi", "callback_data": "btn:orders_err"}
                    ]
                ]
            }
            _send_telegram_alert_safe(
                f"⚠️ <b>[ĐƠN CHUNG SỨC: LỖI MÃ MỜI]</b>\n"
                f"━━━━━━━━━━━━━━━━━━\n"
                f"• Đơn hàng: <b>#{oid}</b>\n"
                f"• Gói: {order.get('package_name')}\n"
                f"• Khách điền: <code>{raw_code}</code>\n"
                f"• Trạng thái tiền: <b>✅ ĐÃ THANH TOÁN ({order.get('amount_formatted', '20.000đ')})</b>\n"
                f"• Lỗi máy chủ: <b>Mã mời không hợp lệ hoặc đã hết hạn</b>\n"
                f"• Zalo khách: <code>{order.get('zalo', 'N/A')}</code>\n"
                f"━━━━━━━━━━━━━━━━━━\n"
                f"👉 Admin sửa ngay bằng lệnh: <code>/sua {oid} &lt;mã_mới&gt;</code>\n"
                f"<i>(Khách hàng cũng đã nhận được thông báo yêu cầu dán mã mới trên web)</i>",
                order_id=oid,
                service_type=order.get("service_type") or "chungsuc",
                status="FAILED",
                fallback_kb=reply_kb,
            )
            return False, err
    except Exception as e:
        err = f"Lỗi gọi AutoNhanh: {e}"
        order["autonhanh_status"] = "ERROR"
        order["autonhanh_error"] = err
        orders = load_orders()
        orders[order.get("order_id")] = order
        save_orders(orders)
        return False, err

# ==========================================
# SERVICE 3: MẠNG XÃ HỘI (TANGTIM API)
# ==========================================
def is_sale_active():
    cfg = load_config()
    return is_sale_campaign_active(cfg)

_MXH_LAST_ERROR_TLS = threading.local()


def tangtim_fetch_balance():
    _MXH_LAST_ERROR_TLS.balance = ""
    cfg = load_config()
    tt_cfg = cfg.get("tangtim", {}) if isinstance(cfg, dict) else {}
    api_url = tt_cfg.get("api_url", "https://tangtim.vn/api/v2")
    api_key = tt_cfg.get("api_key") or os.environ.get("TANGTIM_API_KEY") or ""
    usd_rate = float(tt_cfg.get("usd_rate", 25500))
    from services.partner_http import clean_secret_value, normalize_mxh_api_url, redact_partner_secrets, safe_partner_request

    clean_key = clean_secret_value(api_key)
    norm_url = normalize_mxh_api_url(api_url, "https://tangtim.vn/api/v2")
    if not clean_key or not norm_url:
        _MXH_LAST_ERROR_TLS.balance = "Chưa cấu hình API Key hoặc URL TangTim."
        return None, None, None
    try:
        ok, _res, data, err = safe_partner_request(
            "POST",
            norm_url,
            partner_name="MXH",
            read_only=True,
            secret_values=(clean_key,),
            requests_mod=requests,
            http_fn=pooled_post,
            form_encoded=True,
            data={"key": clean_key, "action": "balance"},
            timeout=(4, 7),
        )
        if ok and isinstance(data, dict) and data.get("balance") is not None and not data.get("error"):
            raw_usd = float(data.get("balance") or 0)
            bal_vnd = int(round(raw_usd * usd_rate))
            try:
                from services.admin_watchdog import check_tangtim_balance_watchdog
                check_tangtim_balance_watchdog(bal_vnd, cfg=cfg)
            except Exception:
                pass
            return bal_vnd, format_currency_vnd(bal_vnd), raw_usd
        if ok and isinstance(data, dict) and data.get("error"):
            _MXH_LAST_ERROR_TLS.balance = redact_partner_secrets(str(data.get("error")), (clean_key,))
        elif err:
            _MXH_LAST_ERROR_TLS.balance = err
            print(f"[TangTim Balance Error] {err}")
    except Exception as e:
        _MXH_LAST_ERROR_TLS.balance = redact_partner_secrets(str(e), (clean_key,))
        print(f"[TangTim Balance Error] {e}")
    return None, None, None

def tangtim_fetch_all_services():
    _MXH_LAST_ERROR_TLS.services = ""
    cfg = load_config()
    tt_cfg = cfg.get("tangtim", {}) if isinstance(cfg, dict) else {}
    from services.partner_http import clean_secret_value, normalize_mxh_api_url, redact_partner_secrets, safe_partner_request

    norm_url = normalize_mxh_api_url(tt_cfg.get("api_url"), "https://tangtim.vn/api/v2")
    api_key = clean_secret_value(tt_cfg.get("api_key") or os.environ.get("TANGTIM_API_KEY") or "")
    if not api_key or not norm_url:
        _MXH_LAST_ERROR_TLS.services = "Chưa cấu hình API Key hoặc URL TangTim."
        return None
    try:
        ok, _res, data, err = safe_partner_request(
            "POST",
            norm_url,
            partner_name="MXH",
            read_only=True,
            secret_values=(api_key,),
            requests_mod=requests,
            http_fn=pooled_post,
            form_encoded=True,
            data={"key": api_key, "action": "services"},
            timeout=(4, 8),
        )
        if ok and isinstance(data, dict) and data.get("error"):
            _MXH_LAST_ERROR_TLS.services = redact_partner_secrets(str(data.get("error")), (api_key,))
            return data
        if ok and data is not None:
            return data
        if err:
            _MXH_LAST_ERROR_TLS.services = err
            print(f"[TangTim Services Error] {err}")
    except Exception as e:
        _MXH_LAST_ERROR_TLS.services = redact_partner_secrets(str(e), (api_key,))
        print(f"[TangTim Services Error] {e}")
    return None

def detect_service_origin(cat, name, desc=""):
    """Phân loại chuẩn xác Tài Nguyên Việt vs Quốc Tế (Tây)."""
    text = ((cat or "") + " " + (name or "")).lower()
    desc_low = (desc or "").lower()
    if "việt" in (cat or "").lower() or "viet" in (cat or "").lower():
        return "viet"
    if "tây" in (cat or "").lower() or "tay" in (cat or "").lower() or "ngoại" in (cat or "").lower():
        return "tay"
    if any(k in text for k in ["việt", "viet", "người thật việt", "clone việt", "tên việt", "page việt"]):
        return "viet"
    if any(k in text for k in ["tây", "tay", "ngoại", "global", "worldwide", "hq accounts", "hq ", "đa quốc gia", "tài khoản tây"]):
        return "tay"
    for line in desc_low.splitlines():
        if "tài nguyên" in line:
            if "việt" in line:
                return "viet"
            if any(k in line for k in ["tây", "ngoại", "đa quốc gia", "quốc tế", "global"]):
                return "tay"
    if any(k in text for k in ["tiktok", "facebook"]):
        if "tây" in text or "ngoại" in text:
            return "tay"
        return "viet"
    return "tay"

def is_vip_like_or_monthly(name, cat):
    """Xác định các gói Vip Like / Gói tháng không phù hợp với hệ thống buff đơn lẻ."""
    full = (str(name or "") + " " + str(cat or "")).lower()
    if any(k in full for k in ["vip like", "viplike", "gói tháng", "goi thang", "like tháng", "cmt tháng", "tim tháng"]):
        return True
    if "tháng" in str(cat or "").lower():
        return True
    return False

def classify_service(cat, name):
    cat_l = (cat or "").lower().strip()
    name_l = (name or "").lower().strip()

    # 1. Platform Detection (Category priority with strict word boundaries)
    plat = "other"
    if "tik tok" in cat_l or "tiktok" in cat_l:
        plat = "tiktok"
    elif "facebook" in cat_l or re.search(r'\bfb\b', cat_l):
        plat = "facebook"
    elif "instagram" in cat_l or re.search(r'\b(ig|insta)\b', cat_l):
        plat = "instagram"
    elif "youtube" in cat_l or re.search(r'\byt\b', cat_l):
        plat = "youtube"
    elif "telegram" in cat_l or re.search(r'\btele\b', cat_l):
        plat = "telegram"
    elif "threads" in cat_l:
        plat = "threads"
    elif "twitter" in cat_l or "x.com" in cat_l or "x - twitter" in cat_l:
        plat = "twitter"
    elif "shoppe" in cat_l or "shopee" in cat_l:
        plat = "shopee"
    else:
        # Category is generic (e.g. "Gói Tháng All Nền Tảng") -> Check Name with strict boundaries
        if "tik tok" in name_l or "tiktok" in name_l:
            plat = "tiktok"
        elif "youtube" in name_l or re.search(r'\byt\b', name_l):
            plat = "youtube"
        elif "facebook" in name_l or re.search(r'\bfb\b', name_l):
            plat = "facebook"
        elif "instagram" in name_l or re.search(r'\b(ig|insta)\b', name_l):
            plat = "instagram"
        elif "telegram" in name_l or re.search(r'\btele\b', name_l):
            plat = "telegram"
        elif "threads" in name_l:
            plat = "threads"
        elif "twitter" in name_l or "x.com" in name_l:
            plat = "twitter"
        elif "shoppe" in name_l or "shopee" in name_l:
            plat = "shopee"

    # 2. Action Detection
    c = cat_l + " " + name_l
    if any(k in c for k in ["bình luận", "comment", "cmt"]):
        act = "comment"
    elif any(k in c for k in ["share", "chia sẻ", "lưu", "yêu thích"]):
        act = "share"
    elif any(k in c for k in ["theo dõi", "follow", "sub", "đăng kí", "đăng ký"]):
        act = "follow"
    elif any(k in c for k in ["view", "lượt xem", "story", "mắt live", "xem"]):
        act = "view"
    elif any(k in c for k in ["tim", "like", "thả tim", "cảm xúc", "cáu", "buồn", "haha", "wow", "care", "reaction"]):
        act = "like"
    else:
        act = "other"

    return plat, act

def _fold_vi_text(text: str) -> str:
    """Chuyển chuỗi tiếng Việt sang chữ thường không dấu (dùng cho parser bảo hành)."""
    raw = str(text or "").replace("đ", "d").replace("Đ", "d")
    decomposed = unicodedata.normalize("NFD", raw)
    stripped = "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")
    return stripped.lower()


def _strip_html_preserve_lines(raw_text: str) -> str:
    txt = str(raw_text or "")
    if not txt:
        return ""
    txt = re.sub(r"<\s*br\s*/?\s*>", "\n", txt, flags=re.IGNORECASE)
    txt = re.sub(r"</\s*(?:p|div|li|tr|h[1-6])\s*>", "\n", txt, flags=re.IGNORECASE)
    txt = re.sub(r"<[^>]+>", " ", txt)
    txt = html_lib.unescape(txt)
    lines = [re.sub(r"[ \t]+", " ", ln).strip() for ln in txt.replace("\r", "").split("\n")]
    return "\n".join(ln for ln in lines if ln)


_MXH_WARRANTY_NEG_PATTERNS = (
    re.compile(r"\b(?:khong|ko|k)\s+(?:co\s+|duoc\s+|ho\s+tro\s+)?bao\s+hanh\b"),
    re.compile(r"\b(?:khong|ko)\s*\.?\s*bh\b"),
    re.compile(r"\bk[\s.]+bh\b"),
    re.compile(r"\bkbh\b"),
    re.compile(r"\b(?:chua|khong|ko)\s+ho\s+tro\s+(?:bao\s+hanh|bh|refill)\b"),
    re.compile(r"\b(?:no|non|without)[\s\-]*(?:refill|warranty)\b"),
    re.compile(r"\b0\s*(?:ngay|days?)\b"),
    re.compile(r"\b(?:bao\s+hanh|bh|refill)\s*[:=\-]?\s*0\s*d\b"),
    re.compile(r"\b(?:bao\s+hanh|bh|refill)\s*[:=\-]\s*(?:khong|ko|k\b|chua|no\b|non\b|none\b|false\b|0\b)"),
)

_MXH_WARRANTY_DURATION_RE = re.compile(
    r"(?:\b(?:bao\s+hanh|bh|refill)\s*[:\-]?\s*(\d{1,4})\s*(ngay|days?|d\b|thang|months?|nam|years?)"
    r"|\b(\d{1,4})\s*(ngay|days?|d\b|thang|months?|nam|years?)\s*(?:bao\s+hanh|bh|refill)\b)"
)

_MXH_WARRANTY_LIFETIME_RE = re.compile(
    r"(?:\b(?:bao\s+hanh|bh|refill)\s*[:\-]?\s*(?:tron\s+doi|vinh\s+vien|lifetime)\b"
    r"|\b(?:tron\s+doi|vinh\s+vien|lifetime)\s*(?:bao\s+hanh|bh|refill)\b)"
)

_MXH_WARRANTY_POS_RE = re.compile(
    r"(?:\bbao\s+hanh\b|\brefill\b|\bbh\s*\d+\s*(?:ngay|days?|d\b|thang|months?|nam|years?)\b|\bbh\s*[:\-])"
)

_MXH_WARRANTY_COLON_LINE_RE = re.compile(
    r"(?:bảo\s+hành|bao\s+hanh|\bbh\b|refill)\s*[:\-]\s*(.+)",
    flags=re.IGNORECASE,
)


def _format_mxh_warranty_label(w_info: dict) -> str:
    if not isinstance(w_info, dict) or not w_info.get("has_warranty"):
        return "Không bảo hành"
    w_text = str(w_info.get("warranty_text") or "").strip()
    w_fold = _fold_vi_text(w_text)
    if not w_text or w_fold in ("co", "co bao hanh", "yes", "true", "refill"):
        return "Có bảo hành"
    if w_fold.startswith("bao hanh"):
        return w_text
    return f"Bảo hành {w_text}"


def parse_mxh_warranty(raw_desc, name="") -> dict:
    """
    Phân tích chính sách bảo hành gói MXH từ mô tả & tên gói.
    Luôn ưu tiên kiểm tra cụm phủ định TRƯỚC (không bảo hành / ko bh / no refill / 0 ngày...)
    để tuyệt đối không gắn nhầm gói không bảo hành thành có bảo hành.
    """
    clean_desc = _strip_html_preserve_lines(raw_desc)
    clean_name = _strip_html_preserve_lines(name)
    combined = "\n".join(part for part in (clean_desc, clean_name) if part)
    if not combined:
        return {"has_warranty": False, "warranty_text": "Không"}

    folded = _fold_vi_text(combined)

    # 1. Negative phrases MUST be checked FIRST
    for neg_re in _MXH_WARRANTY_NEG_PATTERNS:
        if neg_re.search(folded):
            return {"has_warranty": False, "warranty_text": "Không"}

    # 2. Positive warranty duration (e.g. "Bảo hành 30 ngày", "BH 60 ngày", "Refill 30 days")
    dur_m = _MXH_WARRANTY_DURATION_RE.search(folded)
    if dur_m:
        num_str = dur_m.group(1) or dur_m.group(3) or ""
        unit_raw = (dur_m.group(2) or dur_m.group(4) or "").strip()
        try:
            qty = int(num_str)
        except (TypeError, ValueError):
            qty = 0
        if qty <= 0:
            return {"has_warranty": False, "warranty_text": "Không"}
        if unit_raw.startswith("thang") or unit_raw.startswith("month"):
            unit_vi = "tháng"
        elif unit_raw.startswith("nam") or unit_raw.startswith("year"):
            unit_vi = "năm"
        else:
            unit_vi = "ngày"
        return {"has_warranty": True, "warranty_text": f"{qty} {unit_vi}"}

    # 3. Lifetime / permanent warranty
    if _MXH_WARRANTY_LIFETIME_RE.search(folded):
        return {"has_warranty": True, "warranty_text": "Trọn đời"}

    # 4. Explicit colon line (e.g. "Bảo hành: 1 đổi 1", "Bảo hành: Có")
    for line in combined.splitlines():
        cm = _MXH_WARRANTY_COLON_LINE_RE.search(line)
        if cm:
            val = re.sub(r"\s+", " ", cm.group(1)).strip(" -–—|•;,.")
            val_fold = _fold_vi_text(val)
            if not val or val_fold in ("khong", "ko", "k", "no", "none", "false", "0"):
                return {"has_warranty": False, "warranty_text": "Không"}
            if len(val) > 48:
                val = val[:48].rstrip()
            return {"has_warranty": True, "warranty_text": val}

    # 5. General positive warranty keyword ("bảo hành", "bao hanh", "refill", "bh \d+ ngày")
    if _MXH_WARRANTY_POS_RE.search(folded):
        return {"has_warranty": True, "warranty_text": "Có"}

    return {"has_warranty": False, "warranty_text": "Không"}


def clean_service_description(raw_desc, name="", service_id=None):
    if not raw_desc or not str(raw_desc).strip():
        return ""
    warranty_info = parse_mxh_warranty(raw_desc, name)
    has_warranty = bool(warranty_info.get("has_warranty"))
    warranty_text = str(warranty_info.get("warranty_text") or ("Có" if has_warranty else "Không"))

    cleaned = re.sub(r'<b[^>]*#6000[dD]9[\s\S]*?</b>', '', str(raw_desc), flags=re.I)
    lines_desc = cleaned.replace("\r", "").split("\n")
    cleaned_lines = []
    has_bh_line = False

    for line in lines_desc:
        l_lower = line.lower()
        if "hoàn tiền" in l_lower or "nút hoàn" in l_lower or "chắc chắn hoàn" in l_lower:
            continue
        if "mã máy chủ" in l_lower or "mã api" in l_lower or "🆔" in line:
            continue
        if "tangtim" in l_lower:
            continue
        if "bảo hành" in l_lower or "bao hanh" in l_lower:
            has_bh_line = True
            if has_warranty:
                line = f"🔰 <b>Bảo hành:</b> {warranty_text}"
            else:
                line = "🔰 <b>Bảo hành:</b> Không"
        cleaned_lines.append(line)

    if not has_bh_line:
        if has_warranty:
            cleaned_lines.append(f"🔰 <b>Bảo hành:</b> {warranty_text}")
        else:
            cleaned_lines.append("🔰 <b>Bảo hành:</b> Không")

    cleaned_html = "\n".join(cleaned_lines)
    cleaned_html = re.sub(r'(<br\s*/?>\s*){2,}', '<br>', cleaned_html, flags=re.I)
    cleaned_html = re.sub(r'(<br\s*/?>\s*)+$', '', cleaned_html, flags=re.I)
    cleaned_html = re.sub(r'color\s*:\s*(#ffffff|#fff|white)', 'color: #1e293b', cleaned_html, flags=re.I)
    return cleaned_html.strip()

_MXH_EMBEDDED_PRICE_PREFIX_RE = re.compile(
    r"^\s*\[\s*\d+(?:[.,]\d+)?\s*(?:đ|d|vnd|xu)?\s*(?:/\s*(?:lượt|luot|1k|1000|unit|cái|cai|sp|view|like|follow|sub)?)?\s*\]\s*",
    flags=re.IGNORECASE,
)
_MXH_EMBEDDED_PRICE_INLINE_RE = re.compile(
    r"\s*\[\s*\d+(?:[.,]\d+)?\s*(?:đ|d|vnd|xu)\s*/\s*(?:lượt|luot|1k|1000|unit)\s*\]\s*",
    flags=re.IGNORECASE,
)


def clean_mxh_service_name(name) -> str:
    """Loại bỏ tiền tố/nhãn giá lỗi dấu phẩy động kiểu '[19.403999999999996đ/lượt]' khỏi tên gói MXH."""
    text = str(name or "").strip()
    if not text:
        return ""
    while True:
        updated = _MXH_EMBEDDED_PRICE_PREFIX_RE.sub("", text).strip()
        if updated == text:
            break
        text = updated
    text = _MXH_EMBEDDED_PRICE_INLINE_RE.sub(" ", text)
    text = re.sub(r"\bshoppe\b", "Shopee", text, flags=re.IGNORECASE)
    return re.sub(r"\s{2,}", " ", text).strip()


def format_clean_mxh_unit_number(val: float) -> str:
    """Format đơn giá MXH làm tròn 2 chữ số thập phân, cắt sạch đuôi .0/.00."""
    rounded = round(float(val or 0.0), 2)
    if rounded <= 0:
        return "0"
    formatted = f"{rounded:.2f}".rstrip("0").rstrip(".")
    return formatted or "0"


def compute_clean_mxh_pricing(raw_price) -> dict:
    """
    Chuẩn hóa giá gói MXH (loại bỏ hoàn toàn đuôi IEEE-754 như 19.403999999999996):
    - price_per_unit = round(float(raw_price), 2)
    - price_per_1k = int(round(price_per_unit * 1000))
    - price_label = '<clean>đ/lượt'
    - price_1k_label = '<thousands>đ/1k'
    - price_formatted = '<clean>đ'
    """
    val = safe_float(raw_price, default=0.0, min_v=0.0, max_v=10_000_000.0)
    unit = round(val, 2)
    if val > 0 and unit <= 0:
        unit = 0.01
    per_1k = int(round(unit * 1000))
    unit_str = format_clean_mxh_unit_number(unit)
    per_1k_str = f"{per_1k:,}".replace(",", ".")
    return {
        "price_per_unit": unit,
        "price_per_1k": per_1k,
        "price_label": f"{unit_str}đ/lượt",
        "price_1k_label": f"{per_1k_str}đ/1k",
        "price_formatted": f"{unit_str}đ",
    }


def _extract_mxh_raw_unit_price(item: dict, cfg: dict = None) -> float:
    return extract_mxh_raw_unit_price(item, cfg=cfg)


def _get_mxh_recent_24h_speed_map_safe() -> dict:
    """Compute 24h average speed map for MXH services safely (fallback {} when DB empty/unavailable)."""
    try:
        from services.growth_rewards import compute_mxh_recent_24h_speed
    except Exception:
        return {}
    db = models.SessionLocal()
    try:
        res = compute_mxh_recent_24h_speed(db)
        return res if isinstance(res, dict) else {}
    except Exception as exc:
        logger.debug("compute_mxh_recent_24h_speed fallback empty: %s", exc)
        try:
            db.rollback()
        except Exception:
            pass
        return {}
    finally:
        try:
            db.close()
        except Exception:
            pass


def format_mxh_service_for_client(
    item: dict,
    cfg: dict = None,
    is_sale: bool = False,
    sale_pct: float = 0.0,
    speed_map: dict = None,
) -> dict:
    """Làm sạch tên gói và chuẩn hóa giá MXH trước khi trả về cho khách hàng / Admin."""
    s_copy = dict(item) if isinstance(item, dict) else {}
    from services.tangtim_client import lock_mxh_test_service
    lock_mxh_test_service(s_copy, cfg=cfg)
    if "name" in s_copy:
        s_copy["name"] = clean_mxh_service_name(s_copy.get("name"))
    if s_copy.get("custom_name"):
        s_copy["custom_name"] = clean_mxh_service_name(s_copy.get("custom_name"))

    raw_unit = _extract_mxh_raw_unit_price(s_copy, cfg=cfg)
    pricing = compute_clean_mxh_pricing(raw_unit)
    s_copy.update(pricing)
    if "unit_price" in s_copy:
        s_copy["unit_price"] = pricing["price_per_unit"]

    raw_desc_w = s_copy.get("description") or s_copy.get("details") or ""
    warranty_info = parse_mxh_warranty(raw_desc_w, s_copy.get("name") or "")
    s_copy["has_warranty"] = bool(warranty_info["has_warranty"])
    s_copy["warranty_label"] = _format_mxh_warranty_label(warranty_info)

    try:
        min_q_val = int(s_copy.get("min") if s_copy.get("min") is not None else (s_copy.get("min_qty") or 0))
    except (TypeError, ValueError):
        min_q_val = 0
    try:
        max_q_val = int(s_copy.get("max") if s_copy.get("max") is not None else (s_copy.get("max_qty") or 0))
    except (TypeError, ValueError):
        max_q_val = 0
    s_copy["is_fixed_qty"] = bool(min_q_val > 0 and min_q_val == max_q_val)

    sid_str = str(s_copy.get("service_id") or s_copy.get("service") or s_copy.get("id") or "").strip()
    sp_entry = speed_map.get(sid_str) if (isinstance(speed_map, dict) and sid_str) else None
    if isinstance(sp_entry, dict):
        s_copy["speed_24h_per_hour"] = sp_entry.get("speed_24h_per_hour")
        s_copy["speed_24h_label"] = str(sp_entry.get("speed_24h_label") or "")
    else:
        s_copy.setdefault("speed_24h_per_hour", None)
        s_copy.setdefault("speed_24h_label", "")

    if is_sale and sale_pct > 0 and pricing["price_per_unit"] > 0:
        sale_pricing = compute_clean_mxh_pricing(pricing["price_per_unit"] * (1.0 - float(sale_pct) / 100.0))
        s_copy["sale_price"] = sale_pricing["price_per_unit"]
        s_copy["sale_price_per_1k"] = sale_pricing["price_per_1k"]
        s_copy["sale_price_label"] = sale_pricing["price_label"]
        s_copy["sale_price_1k_label"] = sale_pricing["price_1k_label"]
        s_copy["sale_price_formatted"] = sale_pricing["price_formatted"]
        s_copy["has_sale"] = True
    return s_copy


def _extract_request_ref_code(data: dict = None) -> str:
    """Trích xuất và chuẩn hóa ref_code (Affiliate) từ JSON body hoặc query string."""
    try:
        if getattr(g, "_self_referral_stripped", False):
            return ""
    except RuntimeError:
        pass
    raw = ""
    if isinstance(data, dict):
        raw = data.get("ref_code") or data.get("ref") or ""
    if not raw:
        try:
            raw = request.args.get("ref") or request.args.get("ref_code") or ""
        except Exception:
            raw = ""
    return models.normalize_affiliate_ref_code(raw)


def recalculate_service_prices(cfg):
    tt_cfg = cfg.get("tangtim", {})
    margin_percent = float(tt_cfg.get("margin_percent", 50))
    multiplier = 1.0 + (margin_percent / 100.0)
    usd_rate = float(tt_cfg.get("usd_rate", 25500))

    mg_cfg = cfg.get("margin_guard") if isinstance(cfg.get("margin_guard"), dict) else {}
    mg_enabled = bool(mg_cfg.get("enabled"))
    mg_min_pct = float(20.0 if mg_cfg.get("min_margin_pct") is None else mg_cfg.get("min_margin_pct"))
    mg_mode = str(mg_cfg.get("action_mode") or "auto_raise").strip().lower()
    mg_step = max(1, int(mg_cfg.get("round_step") or 500))
    mg_alerts = []

    # XÓA BỎ TOÀN BỘ GÓI VIP LIKE / GÓI THÁNG THEO YÊU CẦU
    from services.tangtim_client import parse_positive_tangtim_service_id, resolve_tangtim_service_id

    services = [s for s in cfg.get("services", []) if not is_vip_like_or_monthly(s.get("name"), s.get("category"))]
    for s in services:
        raw_sid = s.get("tangtim_service_id") or s.get("service_id") or s.get("service") or s.get("id")
        parsed_sid = resolve_tangtim_service_id(s) or parse_positive_tangtim_service_id(raw_sid)
        if parsed_sid is not None:
            s["tangtim_service_id"] = parsed_sid
            if parse_positive_tangtim_service_id(s.get("service_id")) is not None or not s.get("service_id"):
                s["service_id"] = parsed_sid
            if not s.get("id"):
                s["id"] = str(parsed_sid)
            sid = parsed_sid
        else:
            sid = str(raw_sid or "").strip()
            if not _is_followhot_service_item(s):
                s["upstream_available"] = False
                s["active"] = False

        cat = s.get("category", "")
        name = clean_mxh_service_name(s.get("name", ""))
        s["name"] = name
        plat, action = classify_service(cat, name)
        s["platform"] = plat
        s["action"] = action
        s["origin"] = detect_service_origin(cat, name, s.get("description", ""))

        base_price = float(s.get("base_price") or 0)
        if base_price <= 0:
            rate_usd = float(s.get("rate_usd_per_1k") or s.get("rate", 0))
            if rate_usd > 0:
                base_price = round(rate_usd * usd_rate / 1000.0, 4)
            else:
                base_price = float(s.get("price_per_unit", 10))
        s["base_price"] = base_price

        pricing = compute_clean_mxh_pricing(base_price * multiplier)
        sell_price = pricing["price_per_unit"] if pricing["price_per_unit"] > 0 else 0.01
        if pricing["price_per_unit"] <= 0:
            pricing = compute_clean_mxh_pricing(sell_price)
        s.update(pricing)

        if mg_enabled and base_price > 0:
            try:
                from services.partners import apply_margin_guard
                cost_per_1k = max(1, int(round(base_price * 1000)))
                sale_per_1k = max(1, int(round(sell_price * 1000)))
                guard_res = apply_margin_guard(
                    service_key=str(s.get("name") or s.get("service_id") or "mxh"),
                    mother_cost_vnd=cost_per_1k,
                    current_sale_vnd=sale_per_1k,
                    min_margin_pct=mg_min_pct,
                    action_mode=mg_mode,
                    round_step=mg_step,
                )
                if isinstance(guard_res, dict) and guard_res.get("triggered"):
                    if guard_res.get("paused"):
                        s["is_maintenance"] = True
                        s["active"] = False
                    else:
                        new_sale_1k = float(guard_res.get("sale_price") or sale_per_1k)
                        new_pricing = compute_clean_mxh_pricing(max(0.01, new_sale_1k / 1000.0))
                        sell_price = new_pricing["price_per_unit"]
                        s.update(new_pricing)
                    mg_alerts.append(
                        guard_res.get("reason")
                        or f"{s.get('name') or s.get('service_id')}: Margin Guard triggered"
                    )
            except Exception as mg_exc:
                logger.warning("Margin guard check failed for service %s: %s", s.get("service_id"), mg_exc)

        # Cài đặt min 1000 cho dịch vụ thường, dịch vụ bình luận giữ raw_min
        raw_max = int(s.get("max") or 1000000)
        raw_min = int(s.get("raw_min") or s.get("min") or 10)
        if s.get("action") == "comment" or "bình luận" in str(s.get("category", "")).lower() or "comment" in str(s.get("name", "")).lower():
            s["min"] = raw_min
        elif raw_max >= 1000:
            s["min"] = 1000 if raw_min <= 1000 else raw_min
        else:
            s["min"] = raw_min
        s["max"] = raw_max
        if not s.get("min"):
            s["min"] = int(s.get("min_qty") or 1000)
        if not s.get("max"):
            s["max"] = int(s.get("max_qty") or 1000000)

        raw_desc = s.get("description") or s.get("details") or ""
        w_info = parse_mxh_warranty(raw_desc, name)
        s["description"] = clean_service_description(raw_desc, name, sid)
        s["has_warranty"] = bool(w_info["has_warranty"])
        s["warranty_label"] = _format_mxh_warranty_label(w_info)

    if mg_alerts:
        try:
            preview_lines = "\n".join(f"• {a}" for a in mg_alerts[:10])
            more_note = f"\n<i>...và {len(mg_alerts) - 10} gói khác.</i>" if len(mg_alerts) > 10 else ""
            send_telegram_msg(
                f"🛡️ <b>[MARGIN GUARD MXH]</b> Đã kích hoạt cho <b>{len(mg_alerts)}</b> dịch vụ:\n"
                f"{preview_lines}{more_note}"
            )
        except Exception as tg_exc:
            logger.warning("Margin guard summary Telegram failed: %s", tg_exc)

    cfg["services"] = services
    return cfg

def tangtim_process_order(order):
    cfg = load_config()
    tt_cfg = cfg.get("tangtim", {}) if isinstance(cfg, dict) else {}
    if not tt_cfg.get("enabled", True):
        return False, "Dịch vụ MXH đang bảo trì"

    from services.partner_http import (
        clean_secret_value,
        mxh_partner_request,
        normalize_mxh_api_url,
        redact_partner_secrets,
    )
    import html

    from services.tangtim_client import resolve_tangtim_service_id

    api_url = normalize_mxh_api_url(tt_cfg.get("api_url"), "https://tangtim.vn/api/v2")
    api_key = clean_secret_value(tt_cfg.get("api_key") or os.environ.get("TANGTIM_API_KEY") or "")
    raw_sid = (
        order.get("tangtim_service_id")
        or order.get("package_id")
        or order.get("service_id")
    )
    service_id = resolve_tangtim_service_id(order, cfg=cfg)
    link = str(order.get("link") or order.get("target") or "").strip()
    quantity = int(order.get("quantity") or 1000)
    comments = order.get("comments") or ""

    if not api_key:
        return False, "Chưa cấu hình API Key đối tác MXH"
    if not api_url:
        return False, "Chưa cấu hình URL API đối tác MXH"
    if not link:
        return False, "Thiếu link mục tiêu MXH"
    if service_id is None:
        err_detail = f"Service ID đối tác không hợp lệ ({raw_sid!r}) — cần cập nhật Service ID số của TangTim rồi đẩy lại."
        try:
            from services.admin_watchdog import alert_invalid_service_id
            alert_invalid_service_id(str(order.get("order_id") or ""), raw_sid, err_detail, cfg=cfg)
        except Exception:
            pass
        return (
            False,
            err_detail,
        )

    payload = {
        "key": api_key,
        "action": "add",
        "service": str(service_id),
        "link": link,
        "quantity": str(quantity),
    }
    if comments:
        payload["comments"] = comments

    oid = str(order.get("order_id") or "").strip()

    def _record_db_dispatch_result(updates: dict, extras: dict) -> None:
        if not oid:
            return
        try:
            db = models.SessionLocal()
            try:
                db_o = db.get(models.Order, oid)
                if db_o:
                    for k, v in updates.items():
                        setattr(db_o, k, v)
                    for ek, ev in extras.items():
                        db_o.set_extra(ek, ev)
                    db.commit()
            except Exception:
                db.rollback()
            finally:
                db.close()
        except Exception:
            pass

    try:
        # Write action (`add` order): ZERO blind retries after sending POST to prevent double-ordering.
        req_res = mxh_partner_request(
            "POST",
            api_url,
            partner_name="MXH",
            read_only=False,
            secret_values=(api_key,),
            requests_mod=requests,
            post_fn=pooled_post,
            data=payload,
            timeout=(4, 8),
        )
        res = req_res.get("response")
        res_data = req_res.get("data")
        if not req_res.get("ok") or not isinstance(res_data, dict):
            parse_err = str(req_res.get("error") or "").strip()
            safe_err = (parse_err or "Máy chủ MXH trả phản hồi không hợp lệ") + " — cần kiểm tra lại trạng thái đơn trên đối tác trước khi đẩy lại"
            _record_db_dispatch_result(
                {"partner_status": "FAILED", "cancel_reason": safe_err},
                {"tangtim_status": "NEEDS_VERIFY", "tangtim_error": safe_err, "error_msg": safe_err, "needs_sync_verify": True},
            )
            order["tangtim_status"] = "NEEDS_VERIFY"
            order["tangtim_error"] = safe_err
            return False, safe_err

        if getattr(res, "status_code", 0) == 200 and res_data.get("order"):
            tt_order_id = res_data.get("order")
            order["tangtim_order_id"] = tt_order_id
            order["tangtim_status"] = "IN_PROGRESS"
            order["tangtim_response"] = res_data
            order["status"] = "PROCESSING"

            _record_db_dispatch_result(
                {
                    "status": "PROCESSING",
                    "partner_status": "PROCESSING",
                    "partner_order_id": str(tt_order_id),
                },
                {
                    "tangtim_order_id": tt_order_id,
                    "tangtim_status": "IN_PROGRESS",
                    "tangtim_error": None,
                    "error_msg": None,
                    "needs_sync_verify": False,
                    "is_dispatched": True,
                    "provider_pushed": True,
                },
            )

            reply_kb = {
                "inline_keyboard": [
                    [
                        {"text": "🔄 Check Tiến Độ", "callback_data": "btn:check"},
                        {"text": "📊 Thống Kê", "callback_data": "btn:stats"}
                    ]
                ]
            }
            send_telegram_msg(
                f"🚀 <b>[MXH ĐÃ NHẬN ĐƠN]</b>\n"
                f"• Đơn: <b>#{html.escape(oid)}</b>\n"
                f"• Gói: {html.escape(str(order.get('package_name') or ''))}\n"
                f"• Order ID máy chủ: <code>{html.escape(str(tt_order_id))}</code>\n"
                f"• Số lượng: <b>{quantity:,}</b>\n"
                f"<i>Hệ thống sẽ tự động kiểm tra và báo Telegram khi hoàn tất 100%!</i>",
                reply_markup=reply_kb
            )
            return True, res_data

        raw_err = res_data.get("error") or res_data.get("message") or f"HTTP {getattr(res, 'status_code', 'N/A')}"
        err = redact_partner_secrets(str(raw_err), (api_key,))
        low_err = err.lower()
        is_customer_link_err = any(
            k in low_err
            for k in ("link", "url", "private", "riêng tư", "not found", "invalid link", "incorrect link", "unavailable")
        )
        _record_db_dispatch_result(
            {"partner_status": "FAILED", "cancel_reason": err},
            {
                "tangtim_status": "FAILED",
                "tangtim_error": err,
                "error_msg": err,
                "needs_customer_update": bool(is_customer_link_err),
                "customer_update_type": "link" if is_customer_link_err else "",
            },
        )
        order["tangtim_status"] = "FAILED"
        order["tangtim_error"] = err
        if is_customer_link_err:
            order["needs_customer_update"] = True
            order["customer_update_type"] = "link"
            order["customer_error_msg"] = "Link bài viết / trang cá nhân của bạn không hợp lệ hoặc đang ở chế độ riêng tư. Vui lòng nhập link công khai mới bên dưới để hệ thống tiếp tục tăng tương tác!"
            reply_kb = {
                "inline_keyboard": [
                    [
                        {"text": f"✏️ Sửa Link #{oid}", "callback_data": f"btn:sua:{oid}"},
                        {"text": f"🚀 Đẩy Lại #{oid}", "callback_data": f"btn:day:{oid}"}
                    ],
                    [
                        {"text": f"🗑️ Xóa Đơn #{oid}", "callback_data": f"btn:xoa:{oid}"},
                        {"text": "📋 Xem Đơn Lỗi", "callback_data": "btn:orders_err"}
                    ]
                ]
            }
            _send_telegram_alert_safe(
                f"⚠️ <b>[ĐƠN MXH: LỖI LINK BÀI VIẾT]</b>\n"
                f"━━━━━━━━━━━━━━━━━━\n"
                f"• Đơn hàng: <b>#{html.escape(oid)}</b>\n"
                f"• Gói: {html.escape(str(order.get('package_name') or ''))}\n"
                f"• Khách điền link: <code>{html.escape(link)}</code>\n"
                f"• Trạng thái tiền: <b>✅ ĐÃ THANH TOÁN ({html.escape(str(order.get('amount_formatted', 'N/A')))})</b>\n"
                f"• Lỗi máy chủ: <b>Link không hợp lệ hoặc bài viết riêng tư</b>\n"
                f"• Zalo khách: <code>{html.escape(str(order.get('zalo', 'N/A')))}</code>\n"
                f"━━━━━━━━━━━━━━━━━━\n"
                f"👉 Admin sửa ngay bằng lệnh: <code>/sua {html.escape(oid)} &lt;link_mới&gt;</code>\n"
                f"<i>(Khách hàng cũng đã nhận được thông báo yêu cầu dán link mới trên web)</i>",
                order_id=oid,
                service_type=order.get("service_type") or "mxh",
                status="FAILED",
                fallback_kb=reply_kb,
            )
        return False, err
    except Exception as e:
        safe_exc = redact_partner_secrets(str(e), (api_key,))
        err = f"Lỗi kết nối máy chủ MXH ({safe_exc}) — cần kiểm tra lại trạng thái đơn trên đối tác trước khi đẩy lại"
        _record_db_dispatch_result(
            {"partner_status": "FAILED", "cancel_reason": err},
            {"tangtim_status": "NEEDS_VERIFY", "tangtim_error": err, "error_msg": err, "needs_sync_verify": True},
        )
        order["tangtim_status"] = "NEEDS_VERIFY"
        order["tangtim_error"] = err
        return False, err

def tangtim_check_orders_status(tangtim_order_ids):
    """Quét trạng thái đơn hàng từ máy chủ qua API v2."""
    if not tangtim_order_ids:
        return {}
    cfg = load_config()
    tt_cfg = cfg.get("tangtim", {}) if isinstance(cfg, dict) else {}
    from services.partner_http import clean_secret_value, normalize_mxh_api_url, safe_partner_request

    api_url = normalize_mxh_api_url(tt_cfg.get("api_url"), "https://tangtim.vn/api/v2")
    api_key = clean_secret_value(tt_cfg.get("api_key") or os.environ.get("TANGTIM_API_KEY") or "")
    if not api_url or not api_key:
        return {}

    clean_ids = [str(i).strip() for i in tangtim_order_ids if str(i).strip()]
    if not clean_ids:
        return {}

    results = {}
    try:
        if len(clean_ids) == 1:
            payload = {"key": api_key, "action": "status", "order": clean_ids[0]}
            ok_req, _res, data, _err = safe_partner_request(
                "POST",
                api_url,
                partner_name="MXH",
                read_only=True,
                secret_values=(api_key,),
                requests_mod=requests,
                http_fn=pooled_post,
                form_encoded=True,
                data=payload,
                timeout=DEFAULT_HTTP_TIMEOUT,
            )
            if ok_req and isinstance(data, dict):
                results[clean_ids[0]] = data
        else:
            ids_str = ",".join(clean_ids[:100])
            payload = {"key": api_key, "action": "status", "orders": ids_str}
            ok_req, _res, data, _err = safe_partner_request(
                "POST",
                api_url,
                partner_name="MXH",
                read_only=True,
                secret_values=(api_key,),
                requests_mod=requests,
                http_fn=pooled_post,
                form_encoded=True,
                data=payload,
                timeout=DEFAULT_HTTP_TIMEOUT,
            )
            if ok_req and isinstance(data, dict):
                results = data
    except Exception as ex:
        print(f"[TangTim Status Check Error] {ex}")

    return results

def classify_order_error(order):
    """
    Phân tích lỗi từ các dịch vụ cấp dưới (web mẹ) một cách tuyệt mật:
    Xác định xem có phải lỗi do khách điền sai link/mã không.
    Trả về: (is_target_error, error_type, customer_msg)
    Tuyệt đối không để lộ tên web mẹ hay thông tin kỹ thuật ra ngoài.
    """
    if not order or not isinstance(order, dict):
        return False, None, None

    oid = str(order.get("order_id", ""))
    stype = order.get("service_type") or ("chungsuc" if oid.startswith("CS") else ("mxh" if oid.startswith("TT") else "locket"))

    an_err = str(order.get("autonhanh_error") or "").lower()
    an_st = str(order.get("autonhanh_status") or "").upper()
    tt_err = str(order.get("tangtim_error") or "").lower()
    tt_st = str(order.get("tangtim_status") or "").lower()

    # 1. Kiểm tra đơn Chung Sức Liên Quân (Mã mời / Link sự kiện)
    if stype == "chungsuc" or oid.startswith("CS"):
        if "out_of_balance" in an_st.lower() or "thiếu" in an_err or "xu" in an_err or "auth_failed" in an_st.lower():
            return False, None, None

        code_err_keywords = [
            "invalid_service_code", "invalid code", "mã không", "sai mã", "mã mời", 
            "hết hạn", "invite_code", "không hợp lệ", "không tồn tại", "syntax", "format"
        ]
        if any(k in an_err for k in code_err_keywords) or an_st in ("FAILED", "INVALID", "ERROR"):
            return True, "code", "Mã mời Liên Quân của bạn không hợp lệ hoặc đã hết hạn. Vui lòng dán link sự kiện hoặc mã mời mới bên dưới để hệ thống tiếp tục xử lý tự động!"

    # 2. Kiểm tra đơn Mạng Xã Hội (Link bài viết / trang cá nhân)
    elif stype == "mxh" or oid.startswith("TT"):
        if "balance" in tt_err or "số dư" in tt_err or "api key" in tt_err:
            return False, None, None

        link_err_keywords = [
            "invalid link", "incorrect link", "link", "url", "không hợp lệ", 
            "riêng tư", "private", "not found", "không tìm thấy", "chặn", "die", "post", "video"
        ]
        if any(k in tt_err for k in link_err_keywords) or tt_st in ("failed", "error", "canceled", "cancelled"):
            return True, "link", "Link bài viết / trang cá nhân của bạn không hợp lệ hoặc đang ở chế độ riêng tư. Vui lòng nhập link công khai mới bên dưới để hệ thống tiếp tục tăng tương tác!"

    return False, None, None

def live_state_text(order):
    """Trạng thái thật hiển thị cho khách / admin."""
    is_target_err, err_type, _ = classify_order_error(order)
    if is_target_err:
        return "Cần điền lại mã mới" if err_type == "code" else "Cần điền lại link mới"

    st = order.get("status")
    if st == "PENDING":
        return "Chờ thanh toán"
    if st == "CANCELED":
        return "Đã hủy"
    if st == "COMPLETED":
        return "Hoàn thành một phần" if str(order.get("tangtim_status", "")).lower() == "partial" else "Hoàn thành"
    tt = str(order.get("tangtim_status") or "").strip().lower()
    if tt in ("in progress", "in_progress", "processing"):
        return "Đang chạy"
    if tt in ("pending", "queued"):
        return "Đang chờ vào hàng đợi"
    if tt in ("failed", "error"):
        return "Đang xử lý lại"
    return "Đang xử lý"

def sanitize_order_for_client(order):
    """
    Làm sạch dữ liệu đơn hàng trước khi trả về cho khách (Frontend / Tra cứu / API công khai).
    NGHIÊM CẤM để lộ tên 2 web mẹ (autonhanh, tangtim) và token/key/id nội bộ.
    """
    if not order or not isinstance(order, dict):
        return {}

    o = dict(order)
    is_target_err, err_type, cust_msg = classify_order_error(o)

    o["needs_customer_update"] = bool(is_target_err)
    o["customer_update_type"] = err_type
    o["customer_error_msg"] = cust_msg
    o["state_text"] = live_state_text(o)

    qty = int(o.get("quantity") or o.get("turns") or 0)
    delivered = int(o.get("delivered") or 0)
    st = o.get("status")
    if st == "COMPLETED":
        delivered = qty if qty else delivered

    remains = o.get("remains")
    if remains is None:
        remains = max(0, qty - delivered) if qty else 0

    prog = o.get("progress")
    if prog is None:
        prog = int(min(100, round(delivered * 100 / qty))) if qty else (100 if st == "COMPLETED" else 0)

    o["delivered"] = delivered
    o["remains"] = remains
    o["progress"] = prog

    forbidden_substrings = [
        "autonhanh", "tangtim", "batch", "token", "password", 
        "secret", "raw_response", "backend", "upstream", "provider"
    ]
    clean_dict = {}
    for k, v in o.items():
        k_lower = str(k).lower()
        if any(sub in k_lower for sub in forbidden_substrings):
            continue
        clean_dict[k] = v

    return clean_dict

def refresh_orders_live(orders, only_ids=None, max_age=15, force=False):
    """Hỏi trạng thái THẬT từ máy chủ cho các đơn đang chạy; cập nhật start_count / remains / delivered."""
    now = time.time()
    targets = []
    for oid, o in orders.items():
        if only_ids is not None and oid not in only_ids:
            continue
        tt_id = o.get("tangtim_order_id")
        if tt_id and o.get("status") in ("PROCESSING", "PAID", "COMPLETED"):
            if o.get("status") == "COMPLETED" and not force:
                continue
            if force or now - float(o.get("live_checked_at", 0)) > max_age:
                targets.append((oid, str(tt_id)))
    if not targets:
        return 0, 0

    status_map = tangtim_check_orders_status([t[1] for t in targets])
    now_str = models.now_gmt7().strftime("%Y-%m-%d %H:%M:%S")
    completed = 0
    changed = False

    for oid, tt_id in targets:
        info = status_map.get(tt_id)
        if not info or not isinstance(info, dict) or info.get("error"):
            continue
        o = orders[oid]
        qty = int(o.get("quantity") or 0)
        o["live_checked_at"] = now

        sc = info.get("start_count")
        if sc is not None and str(sc).strip() != "":
            try:
                new_sc = int(float(sc))
                if o.get("start_count") != new_sc:
                    o["start_count"] = new_sc
                    changed = True
            except Exception:
                pass

        rem = info.get("remains")
        if rem is not None and str(rem).strip() != "":
            try:
                rem_val = int(float(rem))
                new_remains = max(0, rem_val)
                new_delivered = max(0, min(qty, qty - new_remains)) if qty else 0
                if o.get("remains") != new_remains or o.get("delivered") != new_delivered:
                    o["remains"] = new_remains
                    o["delivered"] = new_delivered
                    changed = True
            except Exception:
                pass

        tt_st = str(info.get("status", "")).strip().lower()
        deliv_cnt = int(o.get("delivered") or 0)
        is_completed_now = tt_st in ("completed", "hoàn thành", "hoan thanh")
        if is_completed_now:
            o["status"] = "COMPLETED"
            o["tangtim_status"] = "Completed"
            o["remains"] = 0
            if qty:
                o["delivered"] = qty
            o["progress"] = 100
            if not o.get("completed_at"):
                o["completed_at"] = now_str
            completed += 1
            changed = True
        elif tt_st == "partial":
            o["status"] = "MANUAL_REVIEW"
            o["tangtim_status"] = "Partial"
            changed = True
        elif tt_st in ("canceled", "cancelled", "refunded", "hủy", "đã hủy"):
            o["status"] = "FAILED"
            o["tangtim_status"] = "Canceled"
            changed = True
        elif tt_st in ("in progress", "processing", "đang chạy"):
            if o.get("tangtim_status") != "In progress":
                o["tangtim_status"] = "In progress"
                changed = True
        elif tt_st == "pending":
            if o.get("tangtim_status") != "Pending":
                o["tangtim_status"] = "Pending"
                changed = True

        o["state_text"] = live_state_text(o)
        if qty:
            deliv = int(o.get("delivered") or 0)
            st_cur = str(o.get("status") or "").strip().upper()
            if st_cur in ("COMPLETED", "DONE", "SUCCESS"):
                o["progress"] = 100
            elif st_cur in ("CANCELLED", "CANCELED", "REFUNDED", "EXPIRED", "FAILED"):
                o["progress"] = 0
            else:
                o["progress"] = min(99, max(0, int(round(deliv * 100 / qty))))

    if changed:
        save_orders(orders)
    return completed, len(targets)

def check_web_me_orders_status():
    """
    Quét tự động tiến độ của 2 web mẹ:
    1. AutoNhanh: GET /api/batches/{batch_id} -> nếu DONE chuyển COMPLETED và báo Tele!
    2. TangTim: POST /api/v2 action: status -> nếu Completed/Partial chuyển COMPLETED và báo Tele!
    """
    orders = load_orders()
    now_str = models.now_gmt7().strftime("%Y-%m-%d %H:%M:%S")
    changed = False
    completed_orders = []
    checked_count = 0

    # 1. KIỂM TRA AUTONHANH (CHUNG SỨC)
    for oid, o in list(orders.items()):
        batch_id = o.get("autonhanh_batch_id")
        an_st = str(o.get("autonhanh_status") or "").upper()
        # Đơn có batch_id và chưa hoàn thành
        if batch_id and (o.get("status") in ("PROCESSING", "PAID") or an_st not in ("DONE", "COMPLETED", "FAILED")):
            checked_count += 1
            info = autonhanh_check_batch_status(batch_id)
            if info and isinstance(info, dict):
                st = str(info.get("status", "")).upper()
                processed = info.get("processedItems", 0)
                requested = info.get("requestedItems", 0)
                o["processed_items"] = processed
                o["requested_items"] = requested

                if st == "DONE":
                    o["status"] = "COMPLETED"
                    o["autonhanh_status"] = "DONE"
                    o["completed_at"] = now_str
                    changed = True
                    completed_orders.append(oid)

                    reply_kb = {
                        "inline_keyboard": [
                            [
                                {"text": "📊 Xem Thống Kê", "callback_data": "btn:stats"},
                                {"text": "📋 Xem Đơn Khác", "callback_data": "btn:orders"}
                            ]
                        ]
                    }
                    send_telegram_msg(
                        f"🎉 <b>[CHUNG SỨC ĐÃ HOÀN THÀNH - AUTONHANH]</b>\n"
                        f"━━━━━━━━━━━━━━━━━━\n"
                        f"• Mã đơn: <b>#{oid}</b>\n"
                        f"• Mã mời: <code>{o.get('code')}</code>\n"
                        f"• Gói: <b>{o.get('package_name')}</b>\n"
                        f"• Lượt buff: <b>{processed}/{requested}</b> lượt hoàn tất 100%!\n"
                        f"• Batch ID: <code>{batch_id}</code>\n"
                        f"• Hoàn tất lúc: {now_str}\n"
                        f"━━━━━━━━━━━━━━━━━━",
                        reply_markup=reply_kb
                    )
                elif st in ("RUNNING", "PENDING"):
                    if o.get("autonhanh_status") != st or o.get("status") != "PROCESSING":
                        o["autonhanh_status"] = st
                        o["status"] = "PROCESSING"
                        changed = True
                elif st == "FAILED":
                    o["autonhanh_status"] = "FAILED"
                    changed = True
                    _send_telegram_alert_safe(
                        f"⚠️ <b>[CẢNH BÁO BATCH AUTONHANH THẤT BẠI]</b>\n"
                        f"• Mã đơn: <b>#{oid}</b>\n"
                        f"• Batch ID: <code>{batch_id}</code>\n"
                        f"• Trạng thái máy chủ: FAILED",
                        order_id=oid,
                        service_type=o.get("service_type") or "chungsuc",
                        status="FAILED",
                    )

    # 2. KIỂM TRA TANGTIM (MẠNG XÃ HỘI)
    tt_targets = []
    for oid, o in list(orders.items()):
        tt_id = o.get("tangtim_order_id")
        tt_st = str(o.get("tangtim_status") or "").lower()
        if tt_id and (o.get("status") in ("PROCESSING", "PAID") or tt_st not in ("completed", "partial", "canceled", "cancelled")):
            tt_targets.append((oid, str(tt_id)))

    if tt_targets:
        checked_count += len(tt_targets)
        status_map = tangtim_check_orders_status([t[1] for t in tt_targets])
        for oid, tt_id in tt_targets:
            info = status_map.get(tt_id)
            if not info or not isinstance(info, dict) or info.get("error"):
                continue
            o = orders[oid]
            qty = int(o.get("quantity") or 0)
            tt_st = str(info.get("status", "")).strip().lower()

            sc = info.get("start_count")
            rem = info.get("remains")
            if sc is not None and str(sc).strip() != "":
                try: o["start_count"] = int(float(sc))
                except Exception: pass
            if rem is not None and str(rem).strip() != "":
                try:
                    rem_val = max(0, int(float(rem)))
                    o["remains"] = rem_val
                    o["delivered"] = max(0, qty - rem_val) if qty else 0
                except Exception: pass

            deliv_cnt = int(o.get("delivered") or 0)
            is_done = (
                tt_st in ("completed", "hoàn thành", "finish", "success") or
                (qty > 0 and tt_st not in ("pending", "processing", "in progress", "partial", "canceled", "cancelled") and (o.get("remains", 999) <= 0 or deliv_cnt >= qty)) or
                False  # Chỉ status Completed (hoặc remains<=0 khi không Processing/Partial/Canceled) mới được 100%
            )
            if is_done:
                o["status"] = "COMPLETED"
                o["tangtim_status"] = "Completed"
                o["remains"] = 0
                if qty: o["delivered"] = qty
                o["progress"] = 100
                if not o.get("completed_at"):
                    o["completed_at"] = now_str
                changed = True
                completed_orders.append(oid)

                reply_kb = {
                    "inline_keyboard": [
                        [
                            {"text": "📊 Xem Thống Kê", "callback_data": "btn:stats"},
                            {"text": "📋 Xem Đơn Khác", "callback_data": "btn:orders"}
                        ]
                    ]
                }
                send_telegram_msg(
                    f"🎉 <b>[ĐƠN MXH ĐÃ HOÀN THÀNH - TANGTIM]</b>\n"
                    f"━━━━━━━━━━━━━━━━━━\n"
                    f"• Mã đơn: <b>#{oid}</b>\n"
                    f"• Dịch vụ: <b>{o.get('package_name')}</b>\n"
                    f"• Link: <code>{o.get('link')}</code>\n"
                    f"• Số lượng: <b>{qty:,}</b> (Hoàn tất 100%)\n"
                    f"• Order ID TangTim: <code>{tt_id}</code>\n"
                    f"• Hoàn tất lúc: {now_str}\n"
                    f"━━━━━━━━━━━━━━━━━━",
                    reply_markup=reply_kb
                )
            elif tt_st == "partial":
                o["status"] = "COMPLETED"
                o["tangtim_status"] = "Partial"
                o["completed_at"] = now_str
                changed = True
                completed_orders.append(oid)
                _send_telegram_alert_safe(
                    f"⚠️ <b>[ĐƠN MXH HOÀN THÀNH 1 PHẦN - TANGTIM]</b>\n"
                    f"• Mã đơn: <b>#{oid}</b>\n"
                    f"• Dịch vụ: {o.get('package_name')}\n"
                    f"• Đã giao: <b>{o.get('delivered', 0):,}/{qty:,}</b>\n"
                    f"• Còn lại: {o.get('remains', 0):,}",
                    order_id=oid,
                    service_type=o.get("service_type") or "mxh",
                    status="PARTIAL",
                )
            elif tt_st in ("canceled", "cancelled", "refunded", "hủy", "đã hủy"):
                o["status"] = "CANCELED"
                o["tangtim_status"] = "Canceled"
                changed = True
                _send_telegram_alert_safe(
                    f"❌ <b>[ĐƠN MXH ĐÃ BỊ HỦY BỞI TANGTIM]</b>\n"
                    f"• Mã đơn: <b>#{oid}</b>\n"
                    f"• Dịch vụ: {o.get('package_name')}\n"
                    f"• Order ID máy chủ: <code>{tt_id}</code>",
                    order_id=oid,
                    service_type=o.get("service_type") or "mxh",
                    status="CANCELED",
                )
            elif tt_st in ("in progress", "processing", "đang chạy"):
                if o.get("tangtim_status") != "In progress" or o.get("status") != "PROCESSING":
                    o["tangtim_status"] = "In progress"
                    o["status"] = "PROCESSING"
                    changed = True

    if changed:
        save_orders(orders)

    return {
        "checked_at": now_str,
        "checked_count": checked_count,
        "completed_count": len(completed_orders),
        "completed_orders": completed_orders
    }

def _complete_locket_dict_in_place(order_dict: dict, oid: str) -> None:
    """Complete a legacy dict-backed Locket order using paywall-signed links (never GitHub raw URL)."""
    clean_u = re.sub(r"[^A-Za-z0-9_.-]", "", str(order_dict.get("username", "")).lstrip("@")) or "VIP"
    pkg_type = str(order_dict.get("package_type") or order_dict.get("package_id") or "").strip().lower()
    tok = str(order_dict.get("token") or "").strip() or secrets.token_hex(16)
    order_dict["token"] = tok
    order_dict["status"] = "COMPLETED"
    order_dict["partner_status"] = "SUCCESS"
    order_dict["gold_status"] = "ACTIVE"
    if pkg_type != "no_dns":
        order_dict["dns_link"] = f"/download-config?u={clean_u}&order_id={oid}&token={tok}"
        order_dict["module_link"] = f"/api/download/sgmodule?order_id={oid}&token={tok}"
    else:
        order_dict["dns_link"] = None
        order_dict["module_link"] = None


def auto_push_eligible_orders():
    """Tự động đẩy bất kỳ đơn nào có trạng thái PAID hoặc PROCESSING mà chưa được đẩy sang web mẹ."""
    orders = load_orders()
    pushed = []
    for oid, o in list(orders.items()):
        st = o.get("status")
        if st in ("PAID", "PROCESSING"):
            stype = classify_order_service_type(o, oid)
            if stype == "chungsuc" and not o.get("autonhanh_batch_id"):
                is_err, err_type, _ = classify_order_error(o)
                if is_err and err_type == "code":
                    continue
                ok, res = autonhanh_process_order(o, force=True)
                if ok:
                    pushed.append(oid)
            elif stype == "mxh" and not o.get("tangtim_order_id"):
                is_err, err_type, _ = classify_order_error(o)
                if is_err and err_type == "link":
                    continue
                ok, res = tangtim_process_order(o)
                if ok:
                    pushed.append(oid)
            elif stype == "locket" and o.get("gold_status") != "ACTIVE":
                _complete_locket_dict_in_place(o, oid)
                pushed.append(oid)
    if pushed:
        save_orders(orders)
    return pushed

# ==========================================
# UNIFIED PAYMENT CHECKING (THUEAPIBANK)
# ==========================================
def process_single_transaction_item(tx_raw):
    """Xử lý trực tiếp 1 transaction nhận từ Webhook hoặc từ polling."""
    if not isinstance(tx_raw, dict):
        return []
    tx = tx_raw
    if "data" in tx_raw and isinstance(tx_raw["data"], dict):
        tx = tx_raw["data"].get("transaction") or tx_raw["data"]
    elif "transaction" in tx_raw and isinstance(tx_raw["transaction"], dict):
        tx = tx_raw["transaction"]

    trans_id = str(tx.get("trans_id") or tx.get("app_trans_id") or tx.get("transaction_id") or tx.get("id") or "").strip()
    if trans_id and models.is_transaction_processed(trans_id):
        return []
    raw_amt = tx.get("transferAmount") or tx.get("trans_amount") or tx.get("amount") or tx.get("charge_amount") or tx.get("subtotal_amount") or tx.get("price") or 0
    try:
        amount = int(abs(float(str(raw_amt).replace(",", "").replace(".", "").replace("đ", "") or 0)))
    except Exception:
        amount = 0

    desc_parts = [
        str(tx.get("description") or ""),
        str(tx.get("trans_note") or ""),
        str(tx.get("title") or ""),
        str(tx.get("remark") or ""),
        str(tx.get("message") or ""),
        str(tx.get("order_info") or ""),
        str(tx.get("content") or ""),
        str(tx.get("comment") or ""),
        str(tx.get("memo") or ""),
        str(tx.get("app_trans_id") or "")
    ]
    tpl = tx.get("template_info") or {}
    if isinstance(tpl, dict):
        for fld in (tpl.get("custom_fields") or []):
            if isinstance(fld, dict):
                desc_parts.append(str(fld.get("value") or ""))
                desc_parts.append(str(fld.get("name") or ""))

    desc_clean = " ".join(desc_parts).upper().replace(" ", "").replace("-", "").replace("_", "")

    orders = load_orders()
    matched = []
    changed = False
    now_str = models.now_gmt7().strftime("%Y-%m-%d %H:%M:%S")

    for oid, order in orders.items():
        if order.get("status") == "PENDING" and not order.get("is_notified") and not order.get("telegram_paid_notified") and not order.get("notified_paid"):
            u_oid = str(oid).upper()
            try:
                order_amt = int(abs(float(str(order.get("amount", 0)).replace(",", "").replace(".", "").replace("đ", "") or 0)))
            except Exception:
                order_amt = 0
            num_suffix = re.sub(r"[^\d]", "", u_oid)
            is_matched_id = (u_oid in desc_clean) or (len(num_suffix) >= 4 and num_suffix in desc_clean)
            if is_matched_id and amount > 0 and (amount >= order_amt):
                if trans_id and not models.record_processed_transaction(trans_id, amount=amount, description=desc_clean, matched_order_id=oid):
                    break
                order["status"] = "PAID"
                order["paid_at"] = now_str
                order["bank_trans_id"] = trans_id
                order["is_notified"] = True
                order["notified_paid"] = True
                order["telegram_paid_notified"] = True
                changed = True
                matched.append(oid)
                notify_payment_success(order, trans_id)

                stype = classify_order_service_type(order, oid)
                if stype == "chungsuc":
                    autonhanh_process_order(order)
                elif stype == "locket":
                    order["status"] = "COMPLETED"
                    order["partner_status"] = "SUCCESS"
                    order["gold_status"] = "ACTIVE"
                    order["gold_error"] = None
                elif stype == "premium":
                    order["status"] = "PAID"
                elif stype == "mxh":
                    tangtim_process_order(order)
                break

    if changed:
        save_orders(orders)
    return matched

def check_and_process_zalopay_history(force=False):
    global _last_cron_time
    _last_cron_time = time.time()
    try:
        from services.bank import fetch_and_sync_zalopay_bank
        res = fetch_and_sync_zalopay_bank(force=force)
        if isinstance(res, dict):
            res.setdefault("checked_at", models.now_gmt7().strftime("%Y-%m-%d %H:%M:%S"))
            return res
    except Exception as exc:
        logger.warning("check_and_process_zalopay_history delegate error: %s", exc)
    return {
        "status": "error",
        "matched": [],
        "checked_at": models.now_gmt7().strftime("%Y-%m-%d %H:%M:%S"),
    }

def background_bank_sync_loop():
    if os.environ.get("VERCEL") == "1":
        return
    while True:
        try:
            time.sleep(25)
            check_and_process_zalopay_history(force=False)
        except Exception as e:
            time.sleep(10)

def background_auto_expire_loop():
    if os.environ.get("VERCEL") == "1":
        return
    while True:
        try:
            time.sleep(60)
            expired_count = models.expire_stale_qr_orders()
            if expired_count:
                print(f"[AutoExpireWorker] Đã tự động hủy {expired_count} đơn quá hạn 15 phút.")
            try:
                from services.partners import auto_sync_partner_catalog_if_stale
                auto_sync_partner_catalog_if_stale(max_age_seconds=600)
            except Exception as sync_err:
                logger.debug("[AutoCatalogSyncWorker] skipped/error: %s", sync_err)
        except Exception as e:
            print(f"[AutoExpireWorker Error] {e}")
            time.sleep(15)

# Background daemon threads are disabled (all bank/expiry/fulfillment runs synchronously on requests/crons).

# ==========================================
# PUBLIC FRONTEND & API ROUTES
# ==========================================
def _is_followhot_service_item(item):
    if not isinstance(item, dict):
        return False
    if str(item.get("service_code") or "").strip().upper() == "FOLLOWHOT":
        return True
    for key in ("id", "service_id", "service", "provider_service_id", "name"):
        if "FOLLOWHOT" in str(item.get(key) or "").upper():
            return True
    return False


def _get_local_hotlike_maintenance_status(cfg=None):
    cfg = cfg if isinstance(cfg, dict) else load_config()
    services_enabled = get_services_enabled(cfg.get("services_enabled"))
    local_disabled = services_enabled.get("hotlike", True) is False
    status_state = ""
    maintenance_msg = ""
    db = models.SessionLocal()
    try:
        sc = db.query(models.ServiceConfig).filter_by(service_key="hotlike").first()
        if sc is not None:
            status_state = str(getattr(sc, "status_state", "") or "").strip().upper()
            maintenance_msg = str(getattr(sc, "maintenance_msg", "") or "").strip()
    except Exception as exc:
        try:
            db.rollback()
        except Exception:
            pass
        logger.warning("Could not query local ServiceConfig for hotlike: %s", exc)
    finally:
        db.close()

    if local_disabled or status_state == "MAINTENANCE":
        reason = maintenance_msg or "Dịch vụ Tăng Hot hiện đang tạm ngưng bảo trì."
        return {
            "service_code": "FOLLOWHOT",
            "is_maintenance": True,
            "fire_maintenance": True,
            "moment_maintenance": True,
            "status": "maintenance",
            "status_label": "Bảo trì",
            "reason": reason,
            "source": "admin"
        }
    return None


def _read_models_hotlike_maintenance_state():
    fn = getattr(models, "get_hotlike_maintenance_state", None)
    if not callable(fn):
        return {}
    try:
        state = fn()
        return state if isinstance(state, dict) else {}
    except Exception as exc:
        logger.warning("Could not read models.get_hotlike_maintenance_state(): %s", exc)
        return {}


def _resolve_hotlike_maintenance_flags(upstream_status=None, include_model_state=True):
    up = upstream_status if isinstance(upstream_status, dict) else {}
    up_has_split = ("fire_maintenance" in up) or ("moment_maintenance" in up)
    if up_has_split:
        up_fire = bool(up.get("fire_maintenance"))
        up_moment = bool(up.get("moment_maintenance"))
    else:
        up_all = bool(up.get("is_maintenance"))
        up_fire = up_all
        up_moment = up_all

    mod = _read_models_hotlike_maintenance_state() if include_model_state else {}
    mod_has_split = ("fire_maintenance" in mod) or ("moment_maintenance" in mod)
    if mod_has_split:
        mod_fire = bool(mod.get("fire_maintenance"))
        mod_moment = bool(mod.get("moment_maintenance"))
    else:
        mod_all = bool(mod.get("is_maintenance"))
        mod_fire = mod_all
        mod_moment = mod_all

    fire_maint = up_fire or mod_fire
    moment_maint = up_moment or mod_moment
    reasons = {}
    for key in ("fire", "moment"):
        is_m = fire_maint if key == "fire" else moment_maint
        if is_m:
            reasons[key] = str(
                up.get(f"{key}_reason")
                or mod.get(f"{key}_reason")
                or up.get("reason")
                or mod.get("reason")
                or ""
            ).strip()
        else:
            reasons[key] = ""

    return {
        "fire_maintenance": fire_maint,
        "moment_maintenance": moment_maint,
        "all_maintenance": fire_maint and moment_maint,
        "any_maintenance": fire_maint or moment_maint,
        "reasons": reasons,
        "model_state": mod,
    }


def _apply_hotlike_balance_guard(status_dict: dict, cfg: dict | None = None) -> dict:
    """Overlay real-time AutoNhanh cached balance guard onto hotlike status without sending Telegram spam."""
    out = dict(status_dict or {})
    resolved_cfg = cfg if isinstance(cfg, dict) else load_config()
    if not isinstance(resolved_cfg, dict):
        return out
    settings = resolved_cfg.get("hotlike_services")
    if not isinstance(settings, dict):
        settings = {}

    blocked: dict[str, str] = {}
    for service_id in ("fire", "moment"):
        svc = settings.get(service_id) if isinstance(settings.get(service_id), dict) else {}
        _, _, _, min_cost = resolve_hotlike_package_spec(
            svc,
            default_mother_price=(1000 if service_id == "fire" else 800),
        )
        bal_ok, bal_msg = check_upstream_balance_guard(
            resolved_cfg,
            "autonhanh",
            min_cost,
            send_msg_fn=None,
            context_label=f"Hotlike {service_id}",
        )
        if not bal_ok:
            blocked[service_id] = str(bal_msg or "").strip() or (
                "Dịch vụ hiện đang tạm bảo trì hệ thống xử lý tự động. "
                "Vui lòng thử lại sau ít phút hoặc liên hệ CSKH để được hỗ trợ ngay!"
            )

    if not blocked:
        return out

    if "fire" in blocked:
        out["fire_maintenance"] = True
        out["fire_reason"] = out.get("fire_reason") or blocked["fire"]
    if "moment" in blocked:
        out["moment_maintenance"] = True
        out["moment_reason"] = out.get("moment_reason") or blocked["moment"]

    fire_m = bool(out.get("fire_maintenance"))
    moment_m = bool(out.get("moment_maintenance"))
    all_m = fire_m and moment_m
    any_m = fire_m or moment_m

    if all_m:
        out["is_maintenance"] = True
        out["partial_maintenance"] = False
        out["status"] = "maintenance"
        out["status_label"] = "Bảo trì"
        out["reason"] = blocked.get("fire") or blocked.get("moment") or out.get("reason") or (
            "Dịch vụ Tăng Hot hiện đang tạm bảo trì. Vui lòng quay lại sau."
        )
    elif any_m:
        out["is_maintenance"] = False
        out["partial_maintenance"] = True
        out["status"] = "partial_maintenance"
        out["status_label"] = "Bảo trì 1 phần"
        if fire_m and not moment_m:
            out["reason"] = (
                "Gói Hot lửa hiện đang tạm bảo trì. Vui lòng chọn Hot like khoảnh khắc hoặc quay lại sau."
            )
        elif moment_m and not fire_m:
            out["reason"] = (
                "Gói Hot like khoảnh khắc hiện đang tạm bảo trì. Vui lòng chọn Hot lửa hoặc quay lại sau."
            )
        else:
            out["reason"] = blocked.get("fire") or blocked.get("moment") or out.get("reason") or ""
    return out


def _get_public_hotlike_service_status(force_refresh=False, allow_remote=True):
    local_status = _get_local_hotlike_maintenance_status()
    if local_status:
        return local_status

    def _clean_public_reason(txt, fallback):
        s = str(txt or "").strip()
        if not s or re.search(r"(?i)autonhanh|postlike|chungsuc|chung\s*s[ưuứ]c|followhot", s):
            return fallback
        return s

    def _finalize_hotlike_merged(merged: dict, *, apply_balance_guard: bool = True) -> dict:
        merged.setdefault("service_code", "FOLLOWHOT")
        flags = _resolve_hotlike_maintenance_flags(merged, include_model_state=True)
        merged["fire_maintenance"] = flags["fire_maintenance"]
        merged["moment_maintenance"] = flags["moment_maintenance"]

        if flags["all_maintenance"]:
            reason = _clean_public_reason(
                merged.get("reason") or flags["reasons"]["fire"] or flags["reasons"]["moment"],
                "Dịch vụ Tăng Hot hiện đang tạm bảo trì. Vui lòng quay lại sau."
            )
            merged["reason"] = reason
            merged["is_maintenance"] = True
            merged["partial_maintenance"] = False
            merged.setdefault("source", "upstream")
            merged["status"] = "maintenance"
            merged["status_label"] = "Bảo trì"
        elif flags["any_maintenance"]:
            if flags["moment_maintenance"] and not flags["fire_maintenance"]:
                fallback_partial = "Gói Hot like khoảnh khắc hiện đang tạm bảo trì. Vui lòng chọn Hot lửa hoặc quay lại sau."
            elif flags["fire_maintenance"] and not flags["moment_maintenance"]:
                fallback_partial = "Gói Hot lửa hiện đang tạm bảo trì. Vui lòng chọn Hot like khoảnh khắc hoặc quay lại sau."
            else:
                fallback_partial = "Một gói Tăng Hot hiện đang tạm bảo trì. Vui lòng chọn gói khác hoặc quay lại sau."
            partial_reason = _clean_public_reason(
                flags["reasons"]["fire"] or flags["reasons"]["moment"] or merged.get("reason"),
                fallback_partial
            )
            merged["is_maintenance"] = False
            merged["partial_maintenance"] = True
            merged["reason"] = partial_reason
            merged.setdefault("source", "admin" if flags["model_state"] else "upstream")
            merged["status"] = "partial_maintenance"
            merged["status_label"] = "Bảo trì 1 phần"
        else:
            merged["is_maintenance"] = False
            merged["reason"] = _clean_public_reason(merged.get("reason"), "")
            merged.setdefault("source", "cache" if not allow_remote else "upstream")
            merged.setdefault("status", "active")
            merged["status_label"] = "Không xác định" if merged.get("status") == "unknown" else "Đang hoạt động"
        if apply_balance_guard:
            return _apply_hotlike_balance_guard(merged)
        return merged

    if not allow_remote:
        # Strict 0-outbound-HTTP path for GET /: read strictly from warm 60s RAM cache + DB state.
        if not force_refresh and load_config is _ORIGINAL_LOAD_CONFIG:
            hot_cached = ram_cache_get("public:hotlike_service_status")
            if isinstance(hot_cached, dict):
                return _apply_hotlike_balance_guard(dict(hot_cached))
        cached = None
        try:
            from services.partners import get_cached_autonanh_service_status
            cached = get_cached_autonanh_service_status("FOLLOWHOT")
        except Exception:
            cached = None
        merged = dict(cached) if isinstance(cached, dict) else {"service_code": "FOLLOWHOT", "source": "db_cache"}
        if not force_refresh and load_config is _ORIGINAL_LOAD_CONFIG:
            ram_cache_set(
                "public:hotlike_service_status",
                _finalize_hotlike_merged(dict(merged), apply_balance_guard=False),
                ttl=60.0,
            )
        return _finalize_hotlike_merged(merged)

    try:
        status = get_autonanh_service_status("FOLLOWHOT", force_refresh=force_refresh)
        merged = dict(status) if isinstance(status, dict) else {}
        return _finalize_hotlike_merged(merged)
    except Exception as exc:
        logger.debug("Could not check AutoNhanh FOLLOWHOT status: %s", exc)
        flags = _resolve_hotlike_maintenance_flags({}, include_model_state=True)
        return _apply_hotlike_balance_guard({
            "service_code": "FOLLOWHOT",
            "is_maintenance": flags["all_maintenance"],
            "fire_maintenance": flags["fire_maintenance"],
            "moment_maintenance": flags["moment_maintenance"],
            "reason": flags["reasons"]["fire"] or flags["reasons"]["moment"] or "",
            "source": "db_cache",
            "status": "maintenance" if flags["all_maintenance"] else ("partial_maintenance" if flags["any_maintenance"] else "active"),
            "status_label": "Bảo trì" if flags["all_maintenance"] else ("Bảo trì 1 phần" if flags["any_maintenance"] else "Đang hoạt động"),
        })


def build_hotlike_public_services(cfg, upstream_status=None):
    settings = cfg.get("hotlike_services", {})
    if not isinstance(settings, dict):
        settings = {}
    upstream_status = upstream_status if isinstance(upstream_status, dict) else {}
    flags = _resolve_hotlike_maintenance_flags(upstream_status, include_model_state=True)
    status_error = str(upstream_status.get("status_error") or "").strip()
    service_labels = {
        "fire": {
            "name": "Hot lửa (không phải like khoảnh khắc)",
            "description": "Like lửa, không tụt như like khoảnh khắc."
        },
        "moment": {
            "name": "Hot like khoảnh khắc",
            "description": "Trên 99.000 like có thể chạy khi UID online; từ 99.000 trở xuống cần UID offline. Nhiều bài viết giúp tăng nhanh hơn."
        }
    }
    public_services = []

    for service_id, label in service_labels.items():
        service = settings.get(service_id, {})
        if not isinstance(service, dict):
            service = {}
        minimum, markup, mother_price, min_cost = resolve_hotlike_package_spec(
            service,
            default_mother_price=0,
        )

        sale_price = (mother_price * markup + 99) // 100
        sale_total = (minimum * sale_price + 999) // 1000
        sale_tiers = [{
            "quantity": minimum,
            "sale_total_price": sale_total,
            "sale_price_per_thousand": sale_price
        }] if mother_price > 0 else []
        svc_is_maintenance = bool(
            flags["fire_maintenance"] if service_id == "fire" else flags["moment_maintenance"]
        )
        svc_maintenance_reason = flags["reasons"].get(service_id, "") if svc_is_maintenance else ""
        bal_ok, bal_msg = check_upstream_balance_guard(
            cfg,
            "autonhanh",
            min_cost,
            send_msg_fn=None,
            context_label=f"Hotlike {service_id}",
        )
        if not bal_ok:
            svc_is_maintenance = True
            svc_maintenance_reason = svc_maintenance_reason or str(bal_msg or "").strip()
        available = (
            service.get("enabled") is True
            and mother_price > 0
            and not svc_is_maintenance
            and not status_error
        )
        public_services.append({
            "id": service_id,
            **label,
            "min_quantity": minimum,
            "mother_price_per_thousand": mother_price,
            "sale_tiers": sale_tiers,
            "sale_price_per_thousand": sale_price,
            "sale_price_formatted": format_currency_vnd(sale_price) if sale_price else "",
            "available": available,
            "is_maintenance": svc_is_maintenance,
            "maintenance_reason": svc_maintenance_reason,
            "status_error": status_error
        })

    default_service = next(
        (service for service in public_services if service["available"]),
        None
    )
    return public_services, default_service


_ASSET_VERSION_CACHE = {}


def _compute_asset_version(cache_slot, rel_paths):
    """Compute a 12-char SHA-256 content hash for asset paths, cached by mtime_ns and size."""
    import hashlib
    sig_items = []
    resolved = []
    for rel in rel_paths:
        fpath = os.path.join(BASE_DIR, rel)
        try:
            st = os.stat(fpath)
            sig_items.append((rel, st.st_mtime_ns, st.st_size))
            resolved.append(fpath)
        except OSError:
            sig_items.append((rel, None, None))
    sig = tuple(sig_items)
    cached = _ASSET_VERSION_CACHE.get(cache_slot)
    if cached and cached[0] == sig:
        return cached[1]
    h = hashlib.sha256()
    for fpath in resolved:
        try:
            with open(fpath, "rb") as f:
                h.update(f.read())
        except OSError:
            pass
    digest = h.hexdigest()[:12]
    _ASSET_VERSION_CACHE[cache_slot] = (sig, digest)
    return digest


ASSET_VER = (os.environ.get("VERCEL_GIT_COMMIT_SHA") or "").strip()[:8] or "20261223_qa2"


_SEO_VERIFICATION_TOKEN_RE = re.compile(r"[^A-Za-z0-9_-]")
_SEO_META_CONTENT_ATTR_RE = re.compile(
    r"""\bcontent\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'/>]+))""",
    re.IGNORECASE,
)
_SEO_GOOGLE_HTML_FILE_RE = re.compile(
    r"(?:^|[\s:/])(google[A-Za-z0-9_-]+)\.html\b",
    re.IGNORECASE,
)
_SEO_CORRUPTED_NAME_FIRST_RE = re.compile(
    r"^metaname(?:google-?site-?verification|msvalidate\.?01)content([A-Za-z0-9_-]*)$",
    re.IGNORECASE,
)
_SEO_CORRUPTED_CONTENT_FIRST_RE = re.compile(
    r"^metacontent([A-Za-z0-9_-]*)name(?:google-?site-?verification|msvalidate\.?01)$",
    re.IGNORECASE,
)
_SEO_CONFIG_DB_KEY = "seo_settings"
_DEFAULT_GOOGLE_SITE_VERIFICATION = "roR6hohrk0RCmp9QMoIUBCkUXWcSdOekoDpkd6OhdR0"
_GSC_VERIFICATION_FILENAME = "google70aa8656fc0d4244.html"
_GSC_VERIFICATION_CONTENT = "google-site-verification: google70aa8656fc0d4244.html"
_ZALO_VERIFICATION_FILENAME = "zalo_verifierETxaS-3JScaUpDnKdkDmOs7N_42DeYuSDJap.html"
_ZALO_VERIFICATION_CONTENT = (
    "<!DOCTYPE html>\n"
    '<html lang="en">\n\n'
    "<head>\n"
    '    <meta property="zalo-platform-site-verification" content="ETxaS-3JScaUpDnKdkDmOs7N_42DeYuSDJap" />\n'
    "</head>\n\n"
    "<body>\n"
    "There Is No Limit To What You Can Accomplish Using Zalo!\n"
    "</body>\n\n"
    "</html>"
)


def _get_seo_public_base_url() -> str:
    return canonical_origin()


def _sanitize_seo_verification_token(raw_val) -> str:
    cleaned = safe_str(raw_val, max_len=512).strip()
    if not cleaned:
        return ""
    lowered = cleaned.lower()

    # 1. Full/partial HTML <meta ... content="..."> tag (Google Search Console or Bing msvalidate.01)
    if "<meta" in lowered or "content=" in lowered:
        match = _SEO_META_CONTENT_ATTR_RE.search(cleaned)
        if not match:
            return ""
        cleaned = (match.group(1) or match.group(2) or match.group(3) or "").strip()
        lowered = cleaned.lower()

    # 2. Google HTML verification filename: `googleXXXX.html` or `google-site-verification: googleXXXX.html`
    html_match = _SEO_GOOGLE_HTML_FILE_RE.search(cleaned)
    if html_match:
        cleaned = html_match.group(1).strip()
        lowered = cleaned.lower()
    elif lowered.endswith(".html"):
        cleaned = cleaned[:-5].strip()
        lowered = cleaned.lower()

    # 3. Auto-clean legacy corrupted values stripped from <meta name=... content=...>
    corrupted_m1 = _SEO_CORRUPTED_NAME_FIRST_RE.match(cleaned)
    if corrupted_m1:
        cleaned = (corrupted_m1.group(1) or "").strip()
    else:
        corrupted_m2 = _SEO_CORRUPTED_CONTENT_FIRST_RE.match(cleaned)
        if corrupted_m2:
            cleaned = (corrupted_m2.group(1) or "").strip()
        elif lowered.startswith("metaname") and "content" in lowered:
            idx_c = lowered.find("content")
            tail = cleaned[idx_c + len("content"):].strip()
            tail = re.sub(r"(?:name)?(?:google-?site-?verification|msvalidate\.?01)$", "", tail, flags=re.IGNORECASE).strip()
            cleaned = tail
        elif lowered.startswith("metacontent") and "name" in lowered:
            tail = cleaned[len("metacontent"):].strip()
            tail = re.sub(r"name(?:google-?site-?verification|msvalidate\.?01).*$", "", tail, flags=re.IGNORECASE).strip()
            cleaned = tail

    return _SEO_VERIFICATION_TOKEN_RE.sub("", cleaned)[:160]


def _load_seo_settings_from_portal_config_db():
    from sqlalchemy import text
    engine = _get_config_db_engine()
    if engine is None:
        engine = getattr(models, "engine", None)
    if engine is None:
        return None
    try:
        def _load_seo():
            with engine.begin() as connection:
                dialect = str(getattr(engine.dialect, "name", "") or "").lower()
                if dialect == "sqlite":
                    connection.execute(text(
                        "CREATE TABLE IF NOT EXISTS dth_portal_config ("
                        "config_key TEXT PRIMARY KEY, config_json TEXT NOT NULL, "
                        "updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)"
                    ))
                else:
                    connection.execute(text(
                        "CREATE TABLE IF NOT EXISTS dth_portal_config ("
                        "config_key TEXT PRIMARY KEY, config_json TEXT NOT NULL, "
                        "updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW())"
                    ))
                return connection.execute(
                    text("SELECT config_json FROM dth_portal_config WHERE config_key = :key"),
                    {"key": _SEO_CONFIG_DB_KEY},
                ).first()

        row = models.run_with_db_retry(_load_seo, target_engine=engine)
        if row and row[0]:
            parsed = json.loads(row[0])
            if isinstance(parsed, dict):
                return parsed
    except Exception as exc:
        logger.debug("SEO settings DB load skipped: %s", exc)
    return None


def _save_seo_settings_to_portal_config_db(payload: dict) -> bool:
    from sqlalchemy import text
    engine = _get_config_db_engine()
    if engine is None:
        engine = getattr(models, "engine", None)
    if engine is None:
        return False
    serialized = json.dumps(payload, ensure_ascii=False)
    try:
        def _write_seo():
            with engine.begin() as connection:
                dialect = str(getattr(engine.dialect, "name", "") or "").lower()
                if dialect == "sqlite":
                    connection.execute(text(
                        "CREATE TABLE IF NOT EXISTS dth_portal_config ("
                        "config_key TEXT PRIMARY KEY, config_json TEXT NOT NULL, "
                        "updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)"
                    ))
                    connection.execute(
                        text(
                            "INSERT INTO dth_portal_config (config_key, config_json, updated_at) "
                            "VALUES (:key, :value, CURRENT_TIMESTAMP) "
                            "ON CONFLICT(config_key) DO UPDATE SET "
                            "config_json = excluded.config_json, updated_at = CURRENT_TIMESTAMP"
                        ),
                        {"key": _SEO_CONFIG_DB_KEY, "value": serialized},
                    )
                else:
                    connection.execute(text(
                        "CREATE TABLE IF NOT EXISTS dth_portal_config ("
                        "config_key TEXT PRIMARY KEY, config_json TEXT NOT NULL, "
                        "updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW())"
                    ))
                    connection.execute(
                        text(
                            "INSERT INTO dth_portal_config (config_key, config_json) "
                            "VALUES (:key, :value) "
                            "ON CONFLICT (config_key) DO UPDATE SET "
                            "config_json = EXCLUDED.config_json, updated_at = NOW()"
                        ),
                        {"key": _SEO_CONFIG_DB_KEY, "value": serialized},
                    )
            return True

        return models.run_with_db_retry(_write_seo, target_engine=engine)
    except Exception as exc:
        logger.warning("SEO settings DB save warning: %s", exc)
        return False


def get_seo_verification_settings(bypass_cache: bool = False) -> dict:
    """Đọc mã xác minh Google Search Console & Bing (cache RAM 60s, không đụng flask.session)."""
    if not bypass_cache:
        cached = ram_cache_get("seo:verification_settings")
        if isinstance(cached, dict):
            return dict(cached)

    raw_db = _load_seo_settings_from_portal_config_db()
    if not isinstance(raw_db, dict):
        try:
            cfg = load_config()
            raw_db = cfg.get("seo") if isinstance(cfg, dict) and isinstance(cfg.get("seo"), dict) else {}
        except Exception:
            raw_db = {}

    raw_gsc = safe_str(raw_db.get("google_site_verification", ""), max_len=512).strip()
    raw_bing = safe_str(raw_db.get("bing_site_verification", ""), max_len=512).strip()
    gsc_token = _sanitize_seo_verification_token(raw_gsc)
    bing_token = _sanitize_seo_verification_token(raw_bing)

    # Auto-clean corrupted stored values on read and persist cleaned tokens back
    if (raw_gsc and raw_gsc != gsc_token) or (raw_bing and raw_bing != bing_token):
        cleaned_store = {
            "google_site_verification": gsc_token,
            "bing_site_verification": bing_token,
        }
        try:
            _save_seo_settings_to_portal_config_db(cleaned_store)
        except Exception:
            pass
        try:
            cfg_heal = load_config()
            if isinstance(cfg_heal, dict) and isinstance(cfg_heal.get("seo"), dict):
                cfg_heal["seo"] = dict(cleaned_store)
                save_config(cfg_heal, sync_github=False)
        except Exception:
            pass

    result = {
        "google_site_verification": gsc_token or _DEFAULT_GOOGLE_SITE_VERIFICATION,
        "bing_site_verification": bing_token,
    }
    ram_cache_set("seo:verification_settings", result, ttl=60.0)
    return dict(result)


def save_seo_verification_settings(google_site_verification="", bing_site_verification="") -> dict:
    """Lưu mã xác minh Google Search Console & Bing bền vững vào dth_portal_config và xóa cache."""
    sanitized_gsc = _sanitize_seo_verification_token(google_site_verification)
    sanitized_bing = _sanitize_seo_verification_token(bing_site_verification)
    stored_payload = {
        "google_site_verification": sanitized_gsc,
        "bing_site_verification": sanitized_bing,
    }
    _save_seo_settings_to_portal_config_db(stored_payload)
    try:
        cfg = load_config()
        if isinstance(cfg, dict):
            cfg["seo"] = dict(stored_payload)
            save_config(cfg, sync_github=False)
    except Exception as exc:
        logger.debug("SEO settings config mirror skipped: %s", exc)
    invalidate_runtime_caches()
    effective_payload = {
        "google_site_verification": sanitized_gsc or _DEFAULT_GOOGLE_SITE_VERIFICATION,
        "bing_site_verification": sanitized_bing,
    }
    ram_cache_set("seo:verification_settings", effective_payload, ttl=60.0)
    return dict(effective_payload)


from config.features import get_features as _get_app_features_global, is_feature_enabled as _is_feature_enabled_global
from services.og_image import build_og_image_url as _build_og_image_url_global
from services.share_utils import (
    build_telegram_share_url as _build_telegram_share_url_global,
    build_zalo_share_url as _build_zalo_share_url_global,
    sanitize_share_url as _sanitize_share_url_global,
)

csp.init_app(app)
app.jinja_env.globals["is_feature_enabled"] = _is_feature_enabled_global
app.jinja_env.globals["get_app_features"] = _get_app_features_global
app.jinja_env.globals["build_og_image_url"] = _build_og_image_url_global
app.jinja_env.globals["sanitize_share_url"] = _sanitize_share_url_global
app.jinja_env.globals["build_telegram_share_url"] = _build_telegram_share_url_global
app.jinja_env.globals["build_zalo_share_url"] = _build_zalo_share_url_global
app.jinja_env.globals["app_asset_ver"] = ASSET_VER


@app.context_processor
def inject_asset_version():
    """Inject deploy-scoped asset version & SEO verification tags without touching flask.session."""
    try:
        from services.telegram_customer_service import get_customer_bot_username
        bot_username = get_customer_bot_username() or "huonglyai_bot"
    except Exception:
        bot_username = "huonglyai_bot"
    try:
        seo_settings = get_seo_verification_settings(bypass_cache=_is_google_site_verification_ua())
    except Exception:
        seo_settings = {
            "google_site_verification": _DEFAULT_GOOGLE_SITE_VERIFICATION,
            "bing_site_verification": "",
        }
    try:
        from services.catalog_registry import get_free_tools_count
        free_tools_count = int(get_free_tools_count(active_only=True))
        studio_tools_count = free_tools_count
    except Exception:
        free_tools_count = 17
        studio_tools_count = 17
    try:
        trust_min_orders = max(1, int(os.environ.get("TRUST_STATS_MIN_ORDERS", "100") or 100))
    except Exception:
        trust_min_orders = 100
    try:
        from config.features import get_features as _get_app_features
        app_features = _get_app_features()
    except Exception:
        app_features = {"pwa_complete": False}
    return {
        "asset_ver": ASSET_VER,
        "asset_version": ASSET_VER,
        "admin_asset_version": ASSET_VER,
        "telegram_bot_username": bot_username,
        "google_site_verification": seo_settings.get("google_site_verification") or _DEFAULT_GOOGLE_SITE_VERIFICATION,
        "bing_site_verification": seo_settings.get("bing_site_verification", ""),
        "site_base_url": _get_seo_public_base_url(),
        "canonical_origin": _get_seo_public_base_url(),
        "free_tools_count": free_tools_count,
        "studio_tools_count": studio_tools_count,
        "trust_min_orders": trust_min_orders,
        "app_features": app_features,
    }


@app.template_filter("fmt_date_vn")
def fmt_date_vn_filter(value):
    """Format ISO date strings or Unix timestamps into dd/mm/yyyy without raw timestamps."""
    if value is None or value == "":
        return ""
    if isinstance(value, (int, float)):
        try:
            dt = datetime.fromtimestamp(float(value), tz=VN_TZ)
            return dt.strftime("%d/%m/%Y")
        except Exception:
            return ""
    s = str(value).strip()
    if not s:
        return ""
    if re.fullmatch(r"\d{10,13}(?:\.\d+)?", s):
        try:
            ts = float(s)
            if ts > 1e11:
                ts = ts / 1000.0
            return datetime.fromtimestamp(ts, tz=VN_TZ).strftime("%d/%m/%Y")
        except Exception:
            return ""
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})", s)
    if m:
        return f"{m.group(3)}/{m.group(2)}/{m.group(1)}"
    m2 = re.match(r"^(\d{2})/(\d{2})/(\d{4})", s)
    if m2:
        return f"{m2.group(1)}/{m2.group(2)}/{m2.group(3)}"
    return s


def _safe_positive_int(value) -> int:
    try:
        if isinstance(value, bool):
            return 0
        num = int(float(value))
    except (TypeError, ValueError):
        return 0
    return num if num > 0 else 0


def _build_home_card_prices(cfg, hotlike_services=None, premium_services=None) -> dict:
    """Giá "Từ ..." cho thẻ dịch vụ trang chủ, lấy đúng min giá gói đang bán thực tế."""
    cfg = cfg if isinstance(cfg, dict) else {}

    # Tăng Hot: mức mua tối thiểu = min(số like tối thiểu × đơn giá) của các gói còn bán.
    hl_totals_available, hl_totals_all = [], []
    for svc in hotlike_services or []:
        if not isinstance(svc, dict):
            continue
        for tier in svc.get("sale_tiers") or []:
            total = _safe_positive_int((tier or {}).get("sale_total_price"))
            if total:
                hl_totals_all.append(total)
                if svc.get("available"):
                    hl_totals_available.append(total)
    hotlike_min = min(hl_totals_available or hl_totals_all or [8000])

    # Locket Gold: đồng bộ đúng 4 nguồn cấu hình + fallback giá mặc định của form #panel-locket.
    pay_cfg = cfg.get("payment") if isinstance(cfg.get("payment"), dict) else {}
    lk_cfg = (
        cfg.get("locket_packages")
        or cfg.get("locket_pricing")
        or pay_cfg.get("locket_packages")
        or pay_cfg.get("packages")
        or {}
    )
    lk_prices = []
    if isinstance(lk_cfg, dict) and lk_cfg:
        for pkg_id, pkg in lk_cfg.items():
            if isinstance(pkg, dict) and pkg.get("active", True) is not False:
                price = _safe_positive_int(pkg.get("price"))
                if price:
                    lk_prices.append(price)
        if "no_dns" not in lk_cfg:
            p_no_def = _safe_positive_int(cfg.get("locket_price_no_dns", 10000)) or 10000
            lk_prices.append(p_no_def)
        if "with_dns" not in lk_cfg:
            p_with_def = _safe_positive_int(cfg.get("locket_price_with_dns", 30000)) or 30000
            lk_prices.append(p_with_def)
    else:
        lk_prices = [
            _safe_positive_int(cfg.get("locket_price_no_dns", 10000)) or 10000,
            _safe_positive_int(cfg.get("locket_price_with_dns", 30000)) or 30000,
        ]
    locket_min = min(lk_prices or [10000, 30000])

    # Chung Sức: gói cố định theo price, gói tùy chọn = price_per_pack × min_packs.
    cs_prices = []
    cs_cfg = cfg.get("chungsuc_packages")
    if isinstance(cs_cfg, dict):
        for pkg_id, pkg in cs_cfg.items():
            if not isinstance(pkg, dict) or pkg.get("active", True) is False:
                continue
            if pkg_id == "goi_tuy_chon":
                price = _safe_positive_int(pkg.get("price_per_pack", 2222)) * max(1, _safe_positive_int(pkg.get("min_packs", 4)))
            else:
                price = _safe_positive_int(pkg.get("price"))
            if price:
                cs_prices.append(price)
    chungsuc_min = min(cs_prices) if cs_prices else 8000

    # Chợ Premium: chỉ dịch vụ đang bật và có ít nhất 1 gói đang bán; thứ tự khớp JSON (sort_keys) phía client.
    prem_items = []
    prem_src = premium_services if isinstance(premium_services, dict) else {}
    for sid in sorted(prem_src.keys()):
        svc = prem_src.get(sid)
        if not isinstance(svc, dict) or svc.get("active", True) is False:
            continue
        pkgs = svc.get("packages") if isinstance(svc.get("packages"), dict) else {}
        live_pkgs = [
            (pid, p) for pid, p in pkgs.items()
            if isinstance(p, dict) and p.get("active", True) is not False and _safe_positive_int(p.get("price"))
        ]
        if not live_pkgs:
            continue
        first_pid, first_pkg = live_pkgs[0]
        prem_items.append({
            "id": str(sid),
            "name": str(svc.get("name") or sid),
            "min_price": min(_safe_positive_int(p.get("price")) for _, p in live_pkgs),
            "first_pkg_name": str(first_pkg.get("name") or first_pkg.get("duration") or first_pid),
            "first_pkg_duration": str(first_pkg.get("duration") or first_pkg.get("name") or ""),
            "first_pkg_price": _safe_positive_int(first_pkg.get("price")),
        })
    premium_min = min((it["min_price"] for it in prem_items), default=0)

    return {
        "hotlike_min": hotlike_min,
        "locket_min": locket_min,
        "chungsuc_min": chungsuc_min,
        "premium_min": premium_min,
        "premium_items": prem_items,
        "premium_first": prem_items[0] if prem_items else None,
    }


# Mirrors normalizeTabKey() in static/js/app.js for the tabs index.html can render.
_INITIAL_TAB_ALIASES = {
    alias: tab
    for tab, aliases in {
        "hotlike": ("lq", "hl", "tanghot", "tang-hot", "followhot", "hot"),
        "chungsuc": ("cs", "lienquan", "chung-suc"),
        "locket": ("locketgold", "gold"),
        "mxh": ("social", "mangxahoi"),
        "premium": ("market", "chopremium"),
        "nap": ("topup", "nap-tien", "naptien"),
        "top": ("bxh", "leaderboard", "topdaigia", "top-dai-gia"),
        "vip": ("dacquyenvip", "dac-quyen-vip", "mocvip", "moc-vip", "hangvip", "hang-vip"),
        "giftcode": ("gc", "gift", "qua", "quatang"),
        "tools": ("affiliate", "ref", "hoahong", "freetools", "tool"),
        "guide": ("huongdan", "huong-dan", "hd", "help", "faq"),
    }.items()
    for alias in (tab, *aliases)
}


def _resolve_initial_tab(args, services_enabled, vip_enabled=True):
    """Tab whose Step 2 markup the server must render, or "" for the bare home page.

    bootstrapApp() falls back to the first enabled service when the requested one is
    off; doing the same here keeps the first paint identical to the booted page.
    """
    if (args.get("giftcode") or args.get("gc") or "").strip():
        return "giftcode"
    tab = _INITIAL_TAB_ALIASES.get((args.get("tab") or "").strip().lower().lstrip("#"), "")
    core = ("hotlike", "chungsuc", "locket", "mxh", "premium")
    if (tab in core and not services_enabled.get(tab, True)) or (tab == "vip" and not vip_enabled):
        return next((key for key in core if services_enabled.get(key, True)), "")
    return tab


@app.route("/")
@app.route("/home")
def index():
    req_tab_raw = (request.args.get("tab") or "").strip().lower()
    if req_tab_raw == "lookup":
        order_hint = (
            request.args.get("order")
            or request.args.get("code")
            or request.args.get("q")
            or ""
        ).strip()
        dest = "/tra-cuu"
        if order_hint:
            from urllib.parse import quote as _url_quote
            dest = f"/tra-cuu?order={_url_quote(order_hint, safe='')}"
        return redirect(dest, code=302)

    from services.catalog_registry import (
        get_free_tools_catalog,
        get_free_tools_count,
        get_services_catalog,
        get_services_catalog_map,
    )

    cfg = load_config()
    is_sale, sale_pct = is_sale_active()
    services_enabled = get_services_enabled(cfg.get("services_enabled"))
    # Delegates directly to models.get_popup_announcement() (100% DB-backed via `app_config`)
    popup_announcement = config_manager.get_popup_announcement()
    if not isinstance(popup_announcement, dict):
        popup_announcement = models.get_popup_announcement()
    elif "updated_at" not in popup_announcement or popup_announcement.get("updated_at") in (None, ""):
        popup_announcement = dict(popup_announcement)
        popup_announcement["updated_at"] = getattr(models, "DEFAULT_POPUP_UPDATED_AT", "2026-12-06T00:00:00.000000+07:00")
    # STRICT ZERO OUTBOUND HTTP ON GET /: use persisted DB & memory cache only (< 80ms TTFB)
    try:
        hotlike_service_status = _get_public_hotlike_service_status(force_refresh=False, allow_remote=False)
    except TypeError:
        hotlike_service_status = _get_public_hotlike_service_status()
    hotlike_services, hotlike_default_service = build_hotlike_public_services(cfg, hotlike_service_status)

    services_catalog = get_services_catalog(cfg=cfg, include_maintenance=True)
    services_catalog_map = get_services_catalog_map(cfg=cfg, include_maintenance=True, catalog=services_catalog)
    free_tools = get_free_tools_catalog(active_only=True)
    free_tools_count = get_free_tools_count(active_only=True)
    studio_tools_count = free_tools_count
    core_tools_count = get_free_tools_count(active_only=True, core_only=True)

    from services.trust_stats import get_trust_stats

    trust_stats = get_trust_stats(cfg=cfg)

    try:
        home_premium_services = _load_premium_services_from_db(cfg.get("premium_services", {}))
    except Exception:
        home_premium_services = cfg.get("premium_services", {})
    try:
        home_premium_services_public = _sanitize_public_catalog_obj(home_premium_services)
    except Exception:
        home_premium_services_public = {}
    try:
        home_card_prices = _build_home_card_prices(cfg, hotlike_services, home_premium_services)
    except Exception as exc:
        logger.warning("Không tính được giá thẻ trang chủ: %s", exc)
        home_card_prices = {}

    return render_template(
        "index.html",
        cfg=cfg,
        initial_tab=_resolve_initial_tab(
            request.args, services_enabled, vip_enabled=cfg.get("vip_enabled", True) is not False
        ),
        home_card_prices=home_card_prices,
        home_premium_services_public=home_premium_services_public,
        is_sale=is_sale,
        sale_pct=sale_pct,
        services_enabled=services_enabled,
        hotlike_services=hotlike_services,
        hotlike_default_service=hotlike_default_service,
        hotlike_service_status=hotlike_service_status,
        popup_announcement=popup_announcement,
        services_catalog=services_catalog,
        services_catalog_map=services_catalog_map,
        free_tools=free_tools,
        free_tools_count=free_tools_count,
        studio_tools_count=studio_tools_count,
        core_tools_count=core_tools_count,
        trust_stats=trust_stats,
    )


@app.route("/gift", methods=["GET"])
def giftcode_entry():
    return redirect(url_for("index", tab="giftcode"))


def _is_safe_post_login_next(next_path: str) -> bool:
    p = str(next_path or "").strip()
    if not p or p.startswith("//") or "\\" in p or p == "/admin/login":
        return False
    return p.startswith("/admin") or p == "/mod-aov" or p.startswith("/mod-aov?") or p.startswith("/mod-aov#")


@app.route("/admin/login")
def admin_login_page():
    if is_admin_authenticated():
        next_path = str(request.args.get("next") or "/admin").strip()
        if not _is_safe_post_login_next(next_path):
            next_path = "/admin"
        return redirect(next_path)
    return render_template("admin_login.html")


@app.route("/admin/2fa-setup")
def admin_2fa_setup_page():
    """Only page a password-only session can open while ADMIN_REQUIRE_2FA waits for enrollment."""
    if not is_admin_authenticated():
        return redirect("/admin/login")
    if not admin_2fa_enrollment_pending():
        return redirect("/admin/settings#admin2faSettings")
    response = make_response(render_template("admin_2fa_setup.html"))
    response.headers["Cache-Control"] = "private, no-store"
    return response


_LEGAL_DOC_META = {
    "privacy": {
        "active_doc": "privacy",
        "canonical_path": "/privacy",
        "page_title": "Chính sách Bảo mật & Bảo vệ Dữ liệu Cá nhân — DTHub",
        "page_description": (
            "Chính sách bảo vệ dữ liệu cá nhân theo Nghị định 13/2023/NĐ-CP và công cụ tự quản lý "
            "quyền chủ thể dữ liệu trực tuyến tại DTHub."
        ),
    },
    "terms": {
        "active_doc": "terms",
        "canonical_path": "/terms",
        "page_title": "Điều khoản Dịch vụ & Quy tắc Sử dụng Hợp pháp — DTHub",
        "page_description": (
            "Điều khoản sử dụng hợp pháp, quy trình đặt đơn thanh toán VietQR và tuyên bố độc lập "
            "thương hiệu tại DTHub."
        ),
    },
    "refund": {
        "active_doc": "refund",
        "canonical_path": "/refund-policy",
        "page_title": "Chính sách Bảo hành, Đổi trả & Hoàn tiền — DTHub",
        "page_description": (
            "Quy định bảo hành, cấp Voucher hoàn tiền 100% và các điều kiện áp dụng tại DTHub."
        ),
    },
}


def _render_legal_page(doc_key: str):
    """Render Trung tâm Pháp lý tĩnh hoàn toàn (không chạm flask.session, đệm Edge CDN 24h)."""
    meta = _LEGAL_DOC_META.get(doc_key) or _LEGAL_DOC_META["privacy"]
    resp = make_response(
        render_template(
            "legal.html",
            active_doc=meta["active_doc"],
            canonical_path=meta["canonical_path"],
            page_title=meta["page_title"],
            page_description=meta["page_description"],
            effective_date="06/12/2026",
            support_zalo="0899195660",
            support_telegram="@dth260106",
        )
    )
    resp.headers["Cache-Control"] = _LEGAL_EDGE_CACHE
    resp.headers.pop("Vary", None)
    resp.headers.pop("Set-Cookie", None)
    return resp


@app.route("/privacy", methods=["GET"])
@app.route("/chinh-sach-bao-mat", methods=["GET"])
def legal_privacy_page():
    return _render_legal_page("privacy")


@app.route("/terms", methods=["GET"])
@app.route("/dieu-khoan", methods=["GET"])
def legal_terms_page():
    return _render_legal_page("terms")


@app.route("/refund-policy", methods=["GET"])
@app.route("/chinh-sach-hoan-tien", methods=["GET"])
def legal_refund_page():
    return _render_legal_page("refund")


@app.route("/health")
@app.route("/ping")
def health():
    return jsonify({"status": "ok", "app": "DTHub", "timestamp": int(time.time())})

@app.route('/manifest.json')
@app.route('/static/manifest.json')
def serve_manifest():
    import os
    from flask import send_from_directory, jsonify, make_response
    manifest_path = os.path.join(app.root_path, 'static', 'manifest.json')
    if os.path.exists(manifest_path):
        return send_from_directory(os.path.join(app.root_path, 'static'), 'manifest.json', mimetype='application/manifest+json')
    manifest_data = {
        "name": "DTHub — Dịch Vụ Số Tự Động 24/7",
        "short_name": "DTHub",
        "start_url": "/",
        "display": "standalone",
        "background_color": "#FFFFFF",
        "theme_color": "#151410",
        "icons": [
            {"src": "/static/favicon.svg", "sizes": "any", "type": "image/svg+xml"},
            {"src": "/static/favicon.png", "sizes": "192x192", "type": "image/png"}
        ]
    }
    res = make_response(jsonify(manifest_data))
    res.headers['Content-Type'] = 'application/manifest+json'
    return res

@app.route("/favicon.ico")
def serve_favicon_ico():
    return send_from_directory(os.path.join(app.root_path, "static"), "favicon.ico", mimetype="image/x-icon")

@app.route("/favicon.png")
def serve_favicon_png():
    return send_from_directory(os.path.join(app.root_path, "static"), "favicon.png", mimetype="image/png")

@app.route("/favicon.svg")
def serve_favicon_svg():
    return send_from_directory(os.path.join(app.root_path, "static"), "favicon.svg", mimetype="image/svg+xml")

@app.route("/apple-touch-icon.png")
def serve_apple_touch_icon():
    return send_from_directory(os.path.join(app.root_path, "static"), "apple-touch-icon.png", mimetype="image/png")

@app.route("/robots.txt")
def serve_robots_txt():
    return send_from_directory(os.path.join(app.root_path, "static"), "robots.txt", mimetype="text/plain")


@app.route("/google70aa8656fc0d4244.html", methods=["GET"])
def serve_google_site_verification_file():
    return Response(
        _GSC_VERIFICATION_CONTENT,
        status=200,
        content_type="text/html; charset=utf-8",
    )


@app.route("/zalo_verifierETxaS-3JScaUpDnKdkDmOs7N_42DeYuSDJap.html", methods=["GET"])
def serve_zalo_site_verification_file():
    g._seo_edge_cacheable = True
    zalo_path = os.path.join(app.root_path, "static", _ZALO_VERIFICATION_FILENAME)
    if os.path.exists(zalo_path):
        return send_from_directory(
            os.path.join(app.root_path, "static"),
            _ZALO_VERIFICATION_FILENAME,
            mimetype="text/html",
        )
    return Response(
        _ZALO_VERIFICATION_CONTENT,
        status=200,
        content_type="text/html; charset=utf-8",
    )


def _public_sale_campaign_fields(cfg):
    """Expose only the effective (currently active) sale state; never mutate stored schedule."""
    is_sale, sale_pct = is_sale_campaign_active(cfg)
    raw_campaign = cfg.get("sale_campaign", {})
    campaign = dict(raw_campaign) if isinstance(raw_campaign, dict) else {}
    campaign["enabled"] = bool(is_sale)
    return {"is_sale": bool(is_sale), "sale_discount": sale_pct, "sale_campaign": campaign}


@app.route("/api/public/config")
def public_config():
    force_fresh = _has_nocache_query()
    if not force_fresh and load_config is _ORIGINAL_LOAD_CONFIG:
        cached = ram_cache_get("public:config")
        if cached is not None:
            try:
                fresh_hl_status = _get_public_hotlike_service_status(force_refresh=False, allow_remote=False)
            except TypeError:
                fresh_hl_status = _get_public_hotlike_service_status()
            cfg_cur = load_config()
            fresh_flags = get_services_enabled(cfg_cur.get("services_enabled"))
            out = dict(cached)
            out["hotlike_service_status"] = fresh_hl_status
            out["services_enabled"] = fresh_flags
            out["catalog_version"] = _get_public_catalog_version(cfg=cfg_cur, services_enabled=fresh_flags)
            out.update(_public_sale_campaign_fields(cfg_cur))
            return jsonify(out)

    cfg = load_config()
    pay = cfg.get("payment", {})
    try:
        hotlike_status = _get_public_hotlike_service_status(force_refresh=False, allow_remote=False)
    except TypeError:
        hotlike_status = _get_public_hotlike_service_status()
    try:
        from config_manager import normalize_brand_name
        safe_site_name = normalize_brand_name(cfg.get("site_name") or cfg.get("shop_name") or cfg.get("brand_name"))
    except Exception:
        safe_site_name = "DTHub"
    services_enabled = get_services_enabled(cfg.get("services_enabled"))
    catalog_version = _get_public_catalog_version(cfg=cfg, services_enabled=services_enabled)
    vip_tiers_meta = models.get_public_vip_tiers_payload(cfg=cfg)
    payload = {
        "success": True,
        "catalog_version": catalog_version,
        "site_name": safe_site_name,
        "site_title": cfg.get("site_title", ""),
        "shop_info": cfg.get("shop_info", {}),
        "payment": {
            "bank_id": pay.get("bank_id") or "970454",
            "bank_name": pay.get("bank_name") or "Ngân Hàng Bản Việt (BVBank - ZaloPay)",
            "account_number": pay.get("account_number") or payment_default("account_number"),
            "account_name": pay.get("account_name") or payment_default("account_name"),
            "display_name": pay.get("display_name") or payment_default("display_name"),
            "phone": pay.get("phone") or payment_default("phone")
        },
        **_public_sale_campaign_fields(cfg),
        "services_enabled": services_enabled,
        "hotlike_service_status": hotlike_status,
        "affiliate": models.get_affiliate_config(cfg),
        "vip_enabled": bool(vip_tiers_meta.get("vip_enabled", True)),
        "vip_max_discount_pct": int(vip_tiers_meta.get("max_discount_pct", 0)),
    }
    if not force_fresh and load_config is _ORIGINAL_LOAD_CONFIG:
        ram_cache_set("public:config", payload, ttl=60.0)
    return jsonify(payload)


_PUBLIC_SERVICES_FORBIDDEN_KEYS = frozenset({
    "provider", "provider_id", "provider_service_id", "partner", "partner_id",
    "partner_service_id", "cost", "cost_amount", "cost_price", "base_price",
    "rate_usd_per_1k", "api_key", "api_token", "token", "password", "secret",
    "supplier", "supplier_id", "upstream", "upstream_id", "internal_note",
})
_PUBLIC_SERVICES_FORBIDDEN_PREFIXES = (
    "provider_", "partner_", "cost_", "internal_", "supplier_", "upstream_", "autonhanh", "tangtim", "tikwm",
)
_PUBLIC_SERVICES_PARTNER_RE = re.compile(
    r"\b(?:autonhanh(?:\.com)?|tangtim(?:\.vn)?|tikwm(?:\.com)?)\b",
    re.IGNORECASE,
)


def _sanitize_public_catalog_obj(obj):
    if isinstance(obj, dict):
        cleaned = {}
        for k, v in obj.items():
            k_low = str(k or "").strip().lower()
            if k_low in _PUBLIC_SERVICES_FORBIDDEN_KEYS or k_low.startswith(_PUBLIC_SERVICES_FORBIDDEN_PREFIXES):
                continue
            cleaned[k] = _sanitize_public_catalog_obj(v)
        return cleaned
    if isinstance(obj, list):
        return [_sanitize_public_catalog_obj(item) for item in obj]
    if isinstance(obj, str):
        if _PUBLIC_SERVICES_PARTNER_RE.search(obj):
            return re.sub(r"\s{2,}", " ", _PUBLIC_SERVICES_PARTNER_RE.sub("", obj)).strip()
        return obj
    return obj


def _sanitize_public_order_response(order_dict):
    """Return a customer-safe copy of an order dict with zero partner names, cost_amount, tokens, or PII leaks."""
    if not isinstance(order_dict, dict):
        return order_dict
    return models.sanitize_client_payload_dict(
        order_dict,
        preserve_vip_links=bool(order_dict.get("show_locket_vip_config")),
    )


@app.route("/api/public/services", methods=["GET"])
def public_services_catalog():
    """Danh mục dịch vụ công khai tổng hợp (RAM TTL cache 45s, 0 HTTP ngoài, 0 lộ provider/giá vốn)."""
    force_fresh = _has_nocache_query()
    if not force_fresh and load_config is _ORIGINAL_LOAD_CONFIG:
        cached = ram_cache_get("public:services_catalog")
        if cached is not None:
            cfg_cur = load_config()
            try:
                fresh_hl_status = _get_public_hotlike_service_status(force_refresh=False, allow_remote=False)
            except TypeError:
                fresh_hl_status = _get_public_hotlike_service_status()
            fresh_hl_services, fresh_hl_default = build_hotlike_public_services(cfg_cur, fresh_hl_status)
            out = dict(cached)
            cat_copy = dict(out.get("catalog") or {})
            hl_copy = dict(cat_copy.get("hotlike") or {})
            hl_copy["default_service"] = _sanitize_public_catalog_obj(fresh_hl_default)
            hl_copy["services"] = _sanitize_public_catalog_obj(fresh_hl_services)
            cat_copy["hotlike"] = hl_copy
            out["catalog"] = cat_copy
            return jsonify(out)

    cfg = load_config()
    is_sale, sale_pct = is_sale_active()
    services_enabled = get_services_enabled(cfg.get("services_enabled"))

    try:
        hotlike_status = _get_public_hotlike_service_status(force_refresh=False, allow_remote=False)
    except TypeError:
        hotlike_status = _get_public_hotlike_service_status()
    hotlike_services, hotlike_default = build_hotlike_public_services(cfg, hotlike_status)

    locket_cfg = cfg.get("locket_packages") or cfg.get("locket_pricing") or {}
    if not isinstance(locket_cfg, dict) or not locket_cfg:
        locket_cfg = {
            "with_dns": {"name": "Locket Gold Giữ Vĩnh Viễn", "price": int(cfg.get("locket_price_with_dns", 30000) or 30000)},
            "no_dns": {"name": "Locket Gold Cơ Bản", "price": int(cfg.get("locket_price_no_dns", 15000) or 15000)},
        }

    from services.tangtim_client import canonical_mxh_services_by_id
    speed_map = _get_mxh_recent_24h_speed_map_safe()
    raw_mxh = [
        format_mxh_service_for_client(
            s, cfg=cfg, is_sale=is_sale, sale_pct=sale_pct, speed_map=speed_map
        )
        for s in canonical_mxh_services_by_id(cfg).values()
        if _is_mxh_service_publicly_available(s, cfg=cfg) and not s.get("is_maintenance", False)
    ]
    premium_services = _load_premium_services_from_db(cfg.get("premium_services", {}))

    bundles_out = []
    try:
        db = models.SessionLocal()
        try:
            bundle_rows = (
                db.query(models.ServiceBundle)
                .filter(models.ServiceBundle.is_active == True)  # noqa: E712
                .order_by(models.ServiceBundle.sort_order.asc(), models.ServiceBundle.id.desc())
                .all()
            )
            bundles_out = [b.to_public_dict() for b in bundle_rows]
        except Exception:
            try:
                db.rollback()
            except Exception:
                pass
            raise
        finally:
            db.close()
    except Exception:
        bundles_out = []

    catalog_version = _get_public_catalog_version(
        cfg=cfg,
        services_enabled=services_enabled,
        premium_services=premium_services,
    )
    payload = _sanitize_public_catalog_obj({
        "ok": True,
        "success": True,
        "catalog_version": catalog_version,
        "is_sale": is_sale,
        "sale_discount": sale_pct,
        "services_enabled": services_enabled,
        "catalog": {
            "hotlike": {
                "enabled": bool(services_enabled.get("hotlike", True)),
                "default_service": hotlike_default,
                "services": hotlike_services,
            },
            "chungsuc": {
                "enabled": bool(services_enabled.get("chungsuc", True)),
                "packages": cfg.get("chungsuc_packages", {}),
            },
            "locket": {
                "enabled": bool(services_enabled.get("locket", True)),
                "packages": locket_cfg,
            },
            "mxh": {
                "enabled": bool(services_enabled.get("mxh", True)),
                "services": raw_mxh,
            },
            "premium": {
                "enabled": bool(services_enabled.get("premium", True)),
                "services": premium_services,
            },
            "bundles": bundles_out,
        },
    })

    if not force_fresh and load_config is _ORIGINAL_LOAD_CONFIG:
        ram_cache_set("public:services_catalog", payload, ttl=45.0)
    return jsonify(payload)

@app.route("/api/announcement", methods=["GET"])
def api_get_announcement():
    # Read 100% directly from DB (`app_config`), zero stale RAM-only source of truth across containers
    ann = models.get_popup_announcement()
    payload = {
        "ok": True,
        "success": True,
        "data": ann,
        "announcement": ann,
        "enabled": bool(ann.get("enabled", False)),
        "title": str(ann.get("title", "")),
        "content": str(ann.get("content", "")),
        "updated_at": str(ann.get("updated_at", "")),
    }
    return jsonify(payload)


_RECENT_HISTORY_TTL_SEC = 45.0


def build_recent_history_items(force_fresh: bool = False) -> list:
    """Fetch latest 15 paid/active orders using lightweight scalar-column projection + 45s RAM TTL cache."""
    global _recent_history_cache, _recent_history_ts
    now = time.time()
    if not force_fresh:
        cached = ram_cache_get("public:recent_history")
        if cached is not None:
            return cached
        if _recent_history_cache is not None and (now - _recent_history_ts) < _RECENT_HISTORY_TTL_SEC:
            return _recent_history_cache

    rows = []
    try:
        def _query_recent():
            db = models.SessionLocal()
            try:
                return (
                    db.query(
                        models.Order.order_id,
                        models.Order.zalo,
                        models.Order.service_type,
                        models.Order.package_name,
                        models.Order.username,
                        models.Order.amount,
                        models.Order.amount_formatted,
                        models.Order.created_at,
                    )
                    .filter(models.Order.status.in_(("COMPLETED", "PROCESSING", "PAID")))
                    .order_by(models.Order.created_at.desc())
                    .limit(15)
                    .all()
                )
            except Exception:
                try:
                    db.rollback()
                except Exception:
                    pass
                raise
            finally:
                db.close()
        rows = models.run_with_db_retry(_query_recent)
    except Exception as e:
        print(f"[recent_history DB error] {e}")

    items = []
    for row in rows[:15]:
        oid = str(row.order_id or "")
        zalo = str(row.zalo or "")
        masked_zalo = (zalo[:3] + "***" + zalo[-3:]) if len(zalo) >= 7 else "098***"
        stype = row.service_type or (
            "chungsuc" if oid.startswith("CS") else ("locket" if oid.startswith("LK") else "mxh")
        )
        pkg_name = str(row.package_name or "").strip()

        if stype == "chungsuc":
            desc = f"Mở thành công {pkg_name or 'Full Rương'}"
        elif stype == "locket":
            u = str(row.username or "khách")
            masked_u = (u[:2] + "***" + u[-2:]) if len(u) > 4 else u
            desc = f"Kích hoạt Locket Gold (@{masked_u})"
        elif stype == "premium" or oid.startswith("PR"):
            desc = f"Mua thành công {pkg_name or 'Chợ Premium'}"
        else:
            desc = f"Tăng thành công {pkg_name or 'tương tác MXH'}"

        amt = int(row.amount or 0)
        amt_fmt = row.amount_formatted or f"{amt:,}đ"
        created_fmt = models.format_datetime_vn(row.created_at) if row.created_at else None

        items.append({
            "user": masked_zalo,
            "desc": desc,
            "amount": amt_fmt,
            "time": created_fmt,
        })

    _recent_history_cache = items
    _recent_history_ts = now
    if not force_fresh:
        ram_cache_set("public:recent_history", items, ttl=_RECENT_HISTORY_TTL_SEC)
    return items


@app.route("/api/public/recent-history")
def public_recent_history():
    items = build_recent_history_items(force_fresh=_has_nocache_query())
    return jsonify({"success": True, "items": items})


@app.route("/api/public/home-feed", methods=["GET"])
def public_home_feed():
    """Unified Edge-cached home bootstrap feed: recent-history + trending-packages + bundles in 1 call."""
    force_fresh = _has_nocache_query()
    if not force_fresh and load_config is _ORIGINAL_LOAD_CONFIG:
        cached = ram_cache_get("public:home_feed")
        if isinstance(cached, dict):
            return jsonify(cached)

    from routes.storefront_boost import (
        get_public_bundles_payload,
        get_trending_packages_payload,
    )

    cfg = load_config()
    recent_items = build_recent_history_items(force_fresh=force_fresh)
    trending_payload = get_trending_packages_payload(force_fresh=force_fresh)
    bundles_payload = get_public_bundles_payload(force_fresh=force_fresh)
    catalog_version = _get_public_catalog_version(cfg=cfg)
    speed_map = _get_mxh_recent_24h_speed_map_safe()

    if isinstance(trending_payload, dict) and isinstance(trending_payload.get("items"), list):
        enriched_trending_items = []
        for it in trending_payload["items"]:
            if isinstance(it, dict):
                it_copy = dict(it)
                if str(it_copy.get("service_type") or "").strip().lower() == "mxh":
                    sid = str(it_copy.get("package_id") or "").strip()
                    sp = speed_map.get(sid) if sid else None
                    it_copy["speed_24h_per_hour"] = sp.get("speed_24h_per_hour") if isinstance(sp, dict) else None
                    it_copy["speed_24h_label"] = str(sp.get("speed_24h_label") or "") if isinstance(sp, dict) else ""
                enriched_trending_items.append(it_copy)
            else:
                enriched_trending_items.append(it)
        trending_payload = {**trending_payload, "items": enriched_trending_items}

    if isinstance(bundles_payload, dict):
        bundles_copy = dict(bundles_payload)
        for list_key in ("bundles", "items"):
            raw_list = bundles_copy.get(list_key)
            if isinstance(raw_list, list):
                new_bundles = []
                for b in raw_list:
                    if isinstance(b, dict):
                        b_copy = dict(b)
                        if isinstance(b_copy.get("items"), list):
                            new_b_items = []
                            for bi in b_copy["items"]:
                                if isinstance(bi, dict):
                                    bi_copy = dict(bi)
                                    if str(bi_copy.get("service_type") or "").strip().lower() == "mxh":
                                        sid = str(bi_copy.get("package_id") or "").strip()
                                        sp = speed_map.get(sid) if sid else None
                                        bi_copy["speed_24h_per_hour"] = (
                                            sp.get("speed_24h_per_hour") if isinstance(sp, dict) else None
                                        )
                                        bi_copy["speed_24h_label"] = (
                                            str(sp.get("speed_24h_label") or "") if isinstance(sp, dict) else ""
                                        )
                                    new_b_items.append(bi_copy)
                                else:
                                    new_b_items.append(bi)
                            b_copy["items"] = new_b_items
                        new_bundles.append(b_copy)
                    else:
                        new_bundles.append(b)
                bundles_copy[list_key] = new_bundles
        bundles_payload = bundles_copy

    payload = {
        "ok": True,
        "success": True,
        "catalog_version": catalog_version,
        "recent_history": {
            "success": True,
            "items": recent_items,
        },
        "trending_packages": trending_payload,
        "bundles": bundles_payload,
        "mxh_speed_24h": speed_map,
    }
    if not force_fresh and load_config is _ORIGINAL_LOAD_CONFIG:
        ram_cache_set("public:home_feed", payload, ttl=45.0)
    return jsonify(payload)

# ==========================================
# CHUNG SỨC LIÊN QUÂN ROUTES
# ==========================================
@app.route("/api/chungsuc/packages")
@app.route("/api/packages")
def get_chungsuc_packages():
    force_fresh = _has_nocache_query()
    if not force_fresh and load_config is _ORIGINAL_LOAD_CONFIG:
        cached = ram_cache_get("public:chungsuc_packages")
        if isinstance(cached, dict):
            cfg_cur = load_config()
            try:
                fresh_hl_status = _get_public_hotlike_service_status(force_refresh=False, allow_remote=False)
            except TypeError:
                fresh_hl_status = _get_public_hotlike_service_status()
            fresh_hl_services, fresh_hl_default = build_hotlike_public_services(cfg_cur, fresh_hl_status)
            out = dict(cached)
            out.update(_sanitize_public_catalog_obj({
                "hotlike_services": fresh_hl_services,
                "default_hotlike_service": fresh_hl_default,
                "hotlike_service_status": fresh_hl_status,
            }))
            return jsonify(out)
    cfg = load_config()
    pkgs = cfg.get("chungsuc_packages", {})
    is_sale, sale_pct = is_sale_active()
    try:
        hotlike_service_status = _get_public_hotlike_service_status(force_refresh=False, allow_remote=False)
    except TypeError:
        hotlike_service_status = _get_public_hotlike_service_status()
    hotlike_services, hotlike_default_service = build_hotlike_public_services(cfg, hotlike_service_status)
    catalog_version = _get_public_catalog_version(cfg=cfg)
    from services.tangtim_client import canonical_mxh_services_by_id
    speed_map = _get_mxh_recent_24h_speed_map_safe()
    mxh_services_out = [
        format_mxh_service_for_client(
            s, cfg=cfg, is_sale=is_sale, sale_pct=sale_pct, speed_map=speed_map
        )
        for s in canonical_mxh_services_by_id(cfg).values()
        if _is_mxh_service_publicly_available(s, cfg=cfg) and not s.get("is_maintenance", False)
    ]
    payload = _sanitize_public_catalog_obj({
        "success": True,
        "catalog_version": catalog_version,
        "packages": pkgs,
        "hotlike_services": hotlike_services,
        "default_hotlike_service": hotlike_default_service,
        "hotlike_service_status": hotlike_service_status,
        "mxh_services": mxh_services_out,
        "mxh_speed_24h": speed_map,
    })
    if not force_fresh and load_config is _ORIGINAL_LOAD_CONFIG:
        ram_cache_set("public:chungsuc_packages", payload, ttl=60.0)
    return jsonify(payload)

def _generate_payment_qr_url(cfg, order_code, amount, bank_id, acc_no, acc_name):
    pay = (cfg or {}).get("payment") or {}
    if not isinstance(pay, dict):
        pay = {}
    bank_id = str(bank_id or pay.get("bank_id") or "970454").strip() or "970454"
    bank_name = str(pay.get("bank_name") or "").strip() or "Ngân Hàng Bản Việt (BVBank - ZaloPay)"
    acc_no = str(acc_no or pay.get("account_number") or payment_default("account_number")).strip() or payment_default("account_number")
    acc_name = str(acc_name or pay.get("account_name") or payment_default("account_name")).strip() or payment_default("account_name")
    try:
        details = create_zalopay_qr(amount, order_code)
    except Exception as exc:
        logger.warning("ThueAPIBank ZaloPay QR generation failed for %s: %s", order_code, exc)
        if not acc_no or not acc_name:
            raise ValueError("Cổng thanh toán đang bảo trì, vui lòng thử lại sau.") from exc
        qr_params = urlencode({"amount": amount, "addInfo": order_code, "accountName": acc_name})
        details = {
            "qr_url": f"https://img.vietqr.io/image/{bank_id}-{acc_no}-compact2.png?{qr_params}",
            "bank_name": "",
            "bank_number": "",
            "bank_holder_name": ""
        }
    return {
        **details,
        "bank_name": details.get("bank_name") or bank_name,
        "bank_number": details.get("bank_number") or acc_no,
        "bank_holder_name": details.get("bank_holder_name") or acc_name
    }


def _build_order_payment_details(cfg, order_code, amount):
    pay = (cfg or {}).get("payment") or {}
    if not isinstance(pay, dict):
        pay = {}
    bank_id = str(pay.get("bank_id") or "").strip() or "970454"
    bank_name = str(pay.get("bank_name") or "").strip() or "Ngân Hàng Bản Việt (BVBank - ZaloPay)"
    acc_no = str(pay.get("account_number") or "").strip() or payment_default("account_number")
    acc_name = str(pay.get("account_name") or "").strip() or payment_default("account_name")

    payment_details = _generate_payment_qr_url(cfg, order_code, amount, bank_id, acc_no, acc_name)
    if isinstance(payment_details, dict):
        qr_url = payment_details.get("qr_url")
        resolved_bank_name = str(payment_details.get("bank_name") or "").strip() or bank_name
        resolved_acc_no = str(payment_details.get("bank_number") or "").strip() or acc_no
        resolved_acc_name = str(payment_details.get("bank_holder_name") or "").strip() or acc_name
    else:
        qr_url = payment_details
        resolved_bank_name = bank_name
        resolved_acc_no = acc_no
        resolved_acc_name = acc_name

    return {
        "qr_url": qr_url,
        "bank_name": resolved_bank_name,
        "bank_number": resolved_acc_no,
        "bank_holder_name": resolved_acc_name,
        "account_no": resolved_acc_no,
        "account_number": resolved_acc_no,
        "account_name": resolved_acc_name,
    }

def _build_zero_payment_details(cfg):
    pay = (cfg or {}).get("payment") or {}
    if not isinstance(pay, dict):
        pay = {}
    bank_name = str(pay.get("bank_name") or "").strip() or "Ngân Hàng Bản Việt (BVBank - ZaloPay)"
    acc_no = str(pay.get("account_number") or "").strip() or payment_default("account_number")
    acc_name = str(pay.get("account_name") or "").strip() or payment_default("account_name")
    return {
        "qr_url": "",
        "bank_name": bank_name,
        "bank_number": acc_no,
        "bank_holder_name": acc_name,
        "account_no": acc_no,
        "account_number": acc_no,
        "account_name": acc_name,
    }


def _apply_voucher_for_app_order(voucher_code, order_id, base_amount, candidates):
    """Validate and consume a refund voucher for an app.py order route."""
    clean_code = str(voucher_code or "").strip().upper()
    amt = max(0, int(base_amount or 0))
    if not clean_code:
        return {
            "ok": True,
            "applied": False,
            "voucher_code": None,
            "voucher_discount": 0,
            "voucher_initial_amount": 0,
            "voucher_remaining_after": 0,
            "final_amount": amt,
            "covers_full": False,
        }
    try:
        models.init_db()
    except Exception:
        pass
    vres = models.consume_refund_voucher(
        None,
        code=clean_code,
        order_id=order_id,
        order_amount=amt,
        candidates=candidates,
    )
    if not vres.get("ok"):
        return {"ok": False, "error": vres.get("error") or "Mã voucher không hợp lệ."}
    final_amt = int(vres["final_amount"])
    return {
        "ok": True,
        "applied": True,
        "voucher_code": vres["code"],
        "voucher_discount": int(vres["discount_amount"]),
        "voucher_initial_amount": int(vres.get("initial_amount") or 0),
        "voucher_remaining_after": int(vres.get("remaining_after", vres.get("remaining_amount", 0))),
        "final_amount": final_amt,
        "covers_full": bool(vres.get("covers_full") or final_amt == 0),
    }


def _fulfill_paid_voucher_order(service_type, order_dict, order_id, is_gift):
    """Trigger immediate, synchronous, idempotent fulfillment when a voucher covers 100% of an order (amount == 0)."""
    try:
        if is_gift:
            try:
                models.mark_gift_ready_by_order(None, order_id)
            except Exception as exc:
                logger.warning("mark_gift_ready_by_order error for %s: %s", order_id, exc)
            order_dict["partner_status"] = "GIFT_READY"
            try:
                db_g = models.SessionLocal()
                try:
                    o_row = db_g.query(models.Order).filter_by(order_id=order_id).first()
                    if o_row:
                        o_row.partner_status = "GIFT_READY"
                        db_g.commit()
                except Exception:
                    try:
                        db_g.rollback()
                    except Exception:
                        pass
                finally:
                    db_g.close()
            except Exception:
                pass
            try:
                send_telegram_msg(
                    f"🎁 <b>[ĐƠN QUÀ TẶNG THANH TOÁN BẰNG VOUCHER #{order_id}]</b>\n"
                    f"• Dịch vụ: <b>{order_dict.get('package_name') or service_type}</b>\n"
                    f"• Voucher: <code>{order_dict.get('voucher_code')}</code> (-{format_currency_vnd(order_dict.get('voucher_discount') or 0)})"
                )
            except Exception:
                pass
        else:
            from services.fulfillment import fulfill_single_order
            f_res = fulfill_single_order(
                order_id,
                force=False,
                resolve_uid_remote=(service_type == "locket"),
                autonhanh_fn=autonhanh_process_order,
                tangtim_fn=tangtim_process_order,
                notify_fail=True,
            )
            db_sync = models.SessionLocal()
            try:
                fresh = db_sync.get(models.Order, str(order_id).strip().upper())
                if fresh is not None:
                    fresh_dict = fresh.to_dict()
                    for k in (
                        "status", "partner_status", "partner_order_id", "dns_link", "module_link",
                        "uid", "completed_at", "is_dispatched", "provider_pushed", "fulfilled_at",
                        "error_msg", "note",
                    ):
                        if fresh_dict.get(k) is not None:
                            order_dict[k] = fresh_dict[k]
                    if service_type == "locket" and fresh.status == "COMPLETED":
                        order_dict["gold_status"] = "ACTIVE"
                        order_dict["show_locket_vip_config"] = bool(models.is_locket_vip_order(fresh_dict))
                elif f_res.get("status"):
                    order_dict["status"] = f_res["status"]
                    if f_res.get("error"):
                        order_dict["error_msg"] = f_res["error"]
            finally:
                db_sync.close()

        try:
            all_orders = load_orders()
            if order_id in all_orders and isinstance(all_orders[order_id], dict):
                all_orders[order_id].update(order_dict)
                save_orders(all_orders)
        except Exception:
            pass
    except Exception as exc:
        logger.warning("Voucher fulfillment error for %s: %s", order_id, exc)


_LOCKET_ORACLE_RATE_LOCK = threading.Lock()
_LOCKET_ORACLE_BUCKETS = {}
_LOCKET_ORACLE_WINDOW = 60.0
_LOCKET_ORACLE_MAX = 20


def _check_locket_oracle_rate_limit(client_ip: str, has_phone: bool = False) -> bool:
    """Rate-limit Locket check/user-info endpoints to prevent phone-number brute-force oracle."""
    key = f"{client_ip}:{'p' if has_phone else 'u'}"
    limit = 8 if has_phone else _LOCKET_ORACLE_MAX
    now_m = time.monotonic()
    with _LOCKET_ORACLE_RATE_LOCK:
        arr = [ts for ts in _LOCKET_ORACLE_BUCKETS.get(key, []) if now_m - ts < _LOCKET_ORACLE_WINDOW]
        if len(arr) >= limit:
            _LOCKET_ORACLE_BUCKETS[key] = arr
            return False
        arr.append(now_m)
        _LOCKET_ORACLE_BUCKETS[key] = arr
        if len(_LOCKET_ORACLE_BUCKETS) > 1024:
            stale = [k for k, v in _LOCKET_ORACLE_BUCKETS.items() if not v or (now_m - v[-1]) > _LOCKET_ORACLE_WINDOW]
            for k in stale:
                _LOCKET_ORACLE_BUCKETS.pop(k, None)
    return True


def _enforce_public_order_guards(data: dict, service_type: str, zalo: str = "", check_rate: bool = True, target: str = ""):
    """Unified Privacy-Consent, Blacklist, Firewall, Anti-Abuse, Rate-Limit, and Turnstile enforcement across all 5 public order endpoints."""
    from routes.orders import (
        get_client_ip,
        check_order_rate_limit,
        check_service_active,
        verify_turnstile,
        is_privacy_consent_explicitly_rejected,
        build_privacy_consent_error_payload,
        _check_firewall_guard,
        _build_firewall_block_response,
        _extract_raw_order_target,
    )
    client_ip = get_client_ip()
    if is_privacy_consent_explicitly_rejected(data):
        return client_ip, (jsonify(build_privacy_consent_error_payload()), 400)
    svc_active, svc_maint_msg = check_service_active(service_type)
    if not svc_active:
        return client_ip, (
            jsonify({
                "ok": False,
                "success": False,
                "is_maintenance": True,
                "msg": svc_maint_msg or f"Dịch vụ {str(service_type).upper()} hiện đang tạm bảo trì.",
            }),
            503,
        )
    is_blocked, block_reason = models.is_blacklisted(ip=client_ip, phone=zalo)
    if is_blocked:
        return client_ip, (jsonify({"success": False, "msg": f"Truy cập bị từ chối: {block_reason}"}), 403)
    raw_target = safe_str(target, max_len=500) if target else (
        "" if (isinstance(data, dict) and bool(data.get("is_gift"))) else _extract_raw_order_target(data)
    )
    fw_blocked, fw_reason = _check_firewall_guard(ip=client_ip, phone=zalo, target=raw_target)
    if fw_blocked:
        return client_ip, _build_firewall_block_response(fw_reason)

    try:
        from services.anti_abuse import (
            check_affiliate_self_referral,
            check_limited_slot_pending_spam,
        )
        req_ref = _extract_request_ref_code(data)
        if req_ref:
            req_fp = safe_str(
                (data.get("fingerprint") if isinstance(data, dict) else "")
                or request.headers.get("X-Client-Fingerprint"),
                max_len=120,
            )
            self_ref, _self_reason = check_affiliate_self_referral(
                ref_code=req_ref,
                buyer_phone=zalo,
                buyer_ip=client_ip,
                fingerprint=req_fp,
            )
            if self_ref:
                if isinstance(data, dict):
                    data.pop("ref_code", None)
                    data.pop("ref", None)
                try:
                    g._self_referral_stripped = True
                except RuntimeError:
                    pass
        slot_blocked, slot_reason = check_limited_slot_pending_spam(
            ip_address=client_ip,
            phone=zalo,
            service_type=service_type,
        )
        if slot_blocked:
            return client_ip, (jsonify({"success": False, "ok": False, "msg": slot_reason, "error": slot_reason}), 429)
    except Exception as anti_exc:
        logger.warning("[_enforce_public_order_guards anti-abuse warning] %s", anti_exc)

    if client_ip:
        db = models.SessionLocal()
        try:
            from sqlalchemy import or_
            ip_cond = (
                or_(models.Order.ip_address == client_ip, models.Order.extra_data.like(f"%{client_ip}%"))
                if hasattr(models.Order, "ip_address")
                else models.Order.extra_data.like(f"%{client_ip}%")
            )
            unpaid_orders_count = db.query(models.Order).filter(
                ip_cond,
                models.Order.status.in_(["PENDING", "EXPIRED", "CANCELLED"]),
            ).count()
            paid_orders_count = db.query(models.Order).filter(
                ip_cond,
                models.Order.status.in_(["PAID", "PROCESSING", "COMPLETED"]),
            ).count()
            if unpaid_orders_count >= 10 and paid_orders_count == 0:
                models.add_to_blacklist("ip", client_ip, "Tạo quá 10 đơn ảo liên tiếp không thanh toán")
                return client_ip, (jsonify({
                    "success": False,
                    "msg": "IP của bạn đã bị đưa vào danh sách đen do tạo quá 10 đơn ảo không thanh toán (403 Forbidden)."
                }), 403)
        except Exception as spam_exc:
            try:
                db.rollback()
            except Exception:
                pass
            logger.warning("[_enforce_public_order_guards unpaid check warning] %s", spam_exc)
        finally:
            db.close()

    if check_rate and not check_order_rate_limit(client_ip):
        return client_ip, (jsonify({
            "success": False,
            "msg": "Bạn đang tạo đơn quá nhanh (tối đa 5 đơn/phút). Vui lòng đợi trong giây lát!"
        }), 429)
    turnstile_token = safe_str(data.get("cf-turnstile-response") or data.get("turnstile_token"), max_len=2048)
    if not verify_turnstile(turnstile_token, client_ip):
        return client_ip, (jsonify({
            "success": False,
            "msg": "Xác thực bảo mật Turnstile thất bại. Vui lòng thử lại!"
        }), 400)
    return client_ip, None


def _extract_app_idempotency_key(data: dict = None):
    raw_idem = request.headers.get("X-Idempotency-Key") or (
        safe_str(data.get("idempotency_key"), max_len=64) if isinstance(data, dict) else ""
    )
    return safe_str(raw_idem, max_len=64) or None


def _build_reused_public_order_json(existing_order, cfg: dict):
    exp_dt = existing_order.expires_at or (
        existing_order.created_at + timedelta(minutes=15)
        if existing_order.created_at
        else models.now_gmt7() + timedelta(minutes=15)
    )
    exp_ms = models.dt_to_unix_ms(exp_dt)
    server_ms = int(time.time() * 1000)
    pay_cfg = cfg.get("payment", {}) if isinstance(cfg, dict) else {}
    b_name = pay_cfg.get("bank_name") or "Ngân Hàng Bản Việt (BVBank - ZaloPay)"
    b_no = pay_cfg.get("account_number") or payment_default("account_number")
    b_holder = pay_cfg.get("account_name") or payment_default("account_name")
    reused_dict = _sanitize_public_order_response(
        existing_order.sanitize_for_client(exact_match=True, token_match=True)
    )
    reused_dict.update({
        "order_code": existing_order.order_id,
        "content": existing_order.order_id,
        "expires_at": exp_ms,
        "expires_at_ms": exp_ms,
        "server_time": server_ms,
        "server_time_ms": server_ms,
        "reused": True,
        "bank_name": b_name,
        "account_no": b_no,
        "account_number": b_no,
        "account_name": b_holder,
    })
    reused_resp = {
        "success": True,
        "reused": True,
        "order_id": existing_order.order_id,
        "order_code": existing_order.order_id,
        "status": existing_order.status,
        "expires_at": exp_ms,
        "expires_at_ms": exp_ms,
        "server_time": server_ms,
        "server_time_ms": server_ms,
        "amount": existing_order.amount,
        "amount_formatted": existing_order.amount_formatted or format_currency_vnd(existing_order.amount),
        "discount_pct": int(getattr(existing_order, "discount_pct", 0) or 0),
        "vip_tier": getattr(existing_order, "vip_tier", None),
        "content": existing_order.order_id,
        "qr_url": existing_order.qr_url,
        "bank_name": b_name,
        "bank_number": b_no,
        "bank_holder_name": b_holder,
        "account_no": b_no,
        "account_name": b_holder,
        "order": reused_dict,
    }
    if reused_dict.get("start_count") is not None:
        reused_resp["start_count"] = reused_dict["start_count"]
    return jsonify(reused_resp)


def _lookup_app_idempotent_order(idem_key: str, cfg: dict, fingerprint):
    if not idem_key:
        return None
    try:
        models.init_db()
        db_idem = models.SessionLocal()
        try:
            existing_by_key = db_idem.query(models.Order).filter(models.Order.idempotency_key == idem_key).first()
            if existing_by_key:
                from routes.orders import idempotency_replay_matches, idempotency_conflict_response
                return _build_reused_public_order_json(existing_by_key, cfg) if idempotency_replay_matches(existing_by_key, fingerprint) else idempotency_conflict_response()
        except Exception as exc:
            db_idem.rollback()
            logger.warning("Idempotency lookup query warning: %s", exc)
        finally:
            db_idem.close()
    except Exception as exc:
        logger.warning("Idempotency lookup warning: %s", exc)
    return None


def _find_strict_reusable_pending_order(
    *,
    service_type: str,
    zalo: str,
    package_id: str,
    target: str,
    quantity,
    amount: int,
    platform: str = "",
    min_remaining_sec: int = 45,
):
    """
    Truy vấn SQL mục tiêu (KHÔNG dùng load_orders()) để tìm đơn PENDING còn hiệu lực trong 15 phút gần nhất.
    CHỈ tái sử dụng khi khớp ĐỒNG THỜI tất cả điều kiện:
    - SĐT Zalo chuẩn hóa trùng khớp (hmac.compare_digest)
    - Cùng service_type & package/service
    - Cùng target (link/uid/username/code/target)
    - Cùng quantity & cùng amount
    """
    req_zalo_norm = normalize_phone_vn(zalo)
    if not req_zalo_norm:
        return None
    stype = str(service_type or "").strip().lower()
    pkg_str = str(package_id or "").strip()
    tgt_str = str(target or "").strip()
    if not stype or not tgt_str:
        return None
    amt_int = int(amount or 0)
    plat_low = str(platform or "").strip().lower()

    db = models.SessionLocal()
    try:
        from sqlalchemy import or_, func
        cutoff_dt = models.now_gmt7() - timedelta(minutes=15)
        q = db.query(models.Order).filter(
            models.Order.status == "PENDING",
            models.Order.service_type == stype,
            models.Order.amount == amt_int,
            models.Order.created_at >= cutoff_dt,
        )
        if stype == "locket":
            q = q.filter(
                or_(
                    models.Order.package_id == pkg_str,
                    models.Order.package_type == pkg_str,
                ),
                func.lower(models.Order.username) == tgt_str.lower(),
            )
        elif stype == "mxh":
            q = q.filter(
                models.Order.package_id == pkg_str,
                func.lower(models.Order.link) == tgt_str.lower(),
            )
        elif stype == "chungsuc":
            q = q.filter(
                models.Order.package_id == pkg_str,
                func.lower(models.Order.code) == tgt_str.lower(),
            )
        elif stype == "hotlike":
            q = q.filter(
                models.Order.package_id == pkg_str,
                models.Order.uid == tgt_str,
            )
        elif stype == "premium":
            q = q.filter(
                models.Order.package_id == pkg_str,
                func.lower(models.Order.target) == tgt_str.lower(),
            )
        if quantity is not None:
            q = q.filter(models.Order.quantity == int(quantity))

        candidates = q.order_by(models.Order.created_at.desc()).limit(20).all()
        now_ms = int(time.time() * 1000)
        min_ms = max(0, int(min_remaining_sec)) * 1000

        for cand in candidates:
            from routes.orders import order_owned_by_current_browser
            if not order_owned_by_current_browser(cand):
                continue
            ex_zalo_norm = normalize_phone_vn(getattr(cand, "zalo", None))
            if not ex_zalo_norm or not hmac.compare_digest(ex_zalo_norm, req_zalo_norm):
                continue
            if int(cand.amount or 0) != amt_int:
                continue
            cand_pkg = str(cand.package_id or cand.package_type or "").strip()
            if pkg_str and cand_pkg != pkg_str:
                continue
            if quantity is not None and int(cand.quantity or 0) != int(quantity):
                continue
            if stype == "premium" and plat_low:
                cand_plat = str(cand.get_extra("platform") or cand.package_type or "").strip().lower()
                if cand_plat and cand_plat != plat_low:
                    continue
            if not cand.qr_url:
                continue
            created_ms = models.dt_to_unix_ms(cand.created_at) if cand.created_at else None
            if created_ms is not None and (now_ms - created_ms) >= 900_000:
                continue
            exp_dt = cand.expires_at or (
                cand.created_at + timedelta(minutes=15) if cand.created_at else None
            )
            exp_ms = models.dt_to_unix_ms(exp_dt) if exp_dt else None
            if exp_ms is not None and (exp_ms - now_ms) < min_ms:
                continue
            # Detach-safe: pre-serialize or return detached copy inside caller
            return cand
        return None
    except Exception as exc:
        db.rollback()
        logger.warning("Strict pending order reuse lookup warning (%s): %s", stype, exc)
        return None
    finally:
        db.close()


def _attach_gift_3d_metadata(order_dict: dict, resp_payload: dict, gift_token: str, gift_3d_opts: dict) -> None:
    if not gift_token:
        return
    opts = gift_3d_opts if isinstance(gift_3d_opts, dict) else {}
    meta = {
        "is_gift": True,
        "gift_token": gift_token,
        "gift_url": f"/gift/{gift_token}",
        "card_theme": str(opts.get("card_theme") or "birthday"),
        "music_box_enabled": bool(opts.get("music_box_enabled", True)),
        "has_riddle": bool(opts.get("riddle_answer_hash")),
        "riddle_question": str(opts.get("riddle_question") or ""),
    }
    if opts.get("unlock_at") is not None:
        meta["unlock_at"] = format_datetime_vn(opts.get("unlock_at"))
        if hasattr(models, "_dt_to_iso"):
            meta["unlock_at_iso"] = models._dt_to_iso(opts.get("unlock_at"))
    if isinstance(order_dict, dict):
        order_dict.update(meta)
    if isinstance(resp_payload, dict):
        resp_payload.update(meta)


def _check_firewall_after_target_extract(client_ip: str, zalo: str, *targets):
    from routes.orders import _check_firewall_guard, _build_firewall_block_response
    for raw_t in targets:
        t_val = safe_str(raw_t, max_len=500)
        if not t_val or t_val.upper() == "GIFT_PENDING":
            continue
        fw_blocked, fw_reason = _check_firewall_guard(ip=client_ip, phone=zalo, target=t_val)
        if fw_blocked:
            return _build_firewall_block_response(fw_reason)
    return None


@app.route("/api/hotlike/create-order", methods=["POST"])
def create_hotlike_order():
    import math
    from routes.orders import _parse_gift_3d_options, _resolve_initial_start_count

    data = safe_json_dict(request)
    uid = safe_str(data.get("uid"), max_len=64)
    is_gift = bool(data.get("is_gift"))
    sender_name = safe_str(data.get("sender_name"), max_len=80)
    wish_message = safe_str(data.get("wish_message"), max_len=500)
    gift_3d_opts = _parse_gift_3d_options(data) if is_gift else {}
    voucher_code = safe_str(data.get("voucher_code"), max_len=40).upper()
    raw_zalo_input = data.get("zalo") if data.get("zalo") is not None else data.get("phone")
    zalo_for_guard = safe_str(raw_zalo_input, max_len=32)
    if is_gift and not uid:
        uid = "GIFT_PENDING"
    service_key = safe_str(data.get("service_key"), max_len=32, default="fire")
    idem_key = _extract_app_idempotency_key(data)

    cfg = load_config()
    from routes.orders import idempotency_fingerprint, stamp_order_replay_metadata, idempotency_replay_matches, idempotency_conflict_response
    replay_fingerprint = idempotency_fingerprint(data)
    idem_resp = _lookup_app_idempotent_order(idem_key, cfg, replay_fingerprint)
    if idem_resp is not None:
        return idem_resp

    client_ip, guard_err = _enforce_public_order_guards(
        data,
        "hotlike",
        zalo=zalo_for_guard,
        check_rate=True,
        target="" if is_gift else uid,
    )
    if guard_err is not None:
        return guard_err
    ref_code = _extract_request_ref_code(data)

    local_hotlike_status = _get_local_hotlike_maintenance_status(cfg)
    if local_hotlike_status:
        return jsonify({
            "success": False,
            "is_maintenance": True,
            "source": "admin",
            "msg": local_hotlike_status["reason"]
        }), 400

    zalo, zalo_err = validate_required_vn_zalo(raw_zalo_input)
    if zalo_err:
        return jsonify(build_zalo_error_payload(zalo_err)), 400

    ok_qty, quantity, qty_err = parse_strict_int_bounded(
        data.get("quantity"), min_v=1, max_v=10_000_000, label="Số lượng"
    )
    if not ok_qty:
        return jsonify({"success": False, "msg": qty_err}), 400

    if not is_gift:
        uid = re.sub(r"\s+", "", uid)
        if not re.fullmatch(r"[0-9]{5,25}", uid):
            return jsonify({"success": False, "msg": "Vui lòng nhập đúng UID Liên Quân (5–25 chữ số)."}), 400
        fw_err = _check_firewall_after_target_extract(client_ip, zalo, uid)
        if fw_err is not None:
            return fw_err
    elif not uid or len(uid) < 4:
        return jsonify({"success": False, "msg": "Vui lòng nhập đúng UID cần tăng hot."}), 400

    model_flags = _resolve_hotlike_maintenance_flags(None, include_model_state=True)
    if service_key in ("fire", "moment") and model_flags.get(f"{service_key}_maintenance"):
        reason = model_flags["reasons"].get(service_key) or "Gói dịch vụ Tăng Hot này hiện đang bảo trì."
        return jsonify({
            "success": False,
            "is_maintenance": True,
            "source": "admin",
            "msg": reason
        }), 400

    try:
        hotlike_service_status = get_autonanh_service_status("FOLLOWHOT", force_refresh=True)
    except Exception as exc:
        logger.warning("Cannot create hotlike order; AutoNhanh status check failed: %s", exc)
        return jsonify({
            "success": False,
            "msg": "Hiện chưa thể xác minh trạng thái dịch vụ Tăng Hot. Vui lòng thử lại sau."
        }), 503

    up_flags = _resolve_hotlike_maintenance_flags(hotlike_service_status, include_model_state=True)
    if service_key == "fire":
        pkg_is_maintenance = up_flags["fire_maintenance"]
    elif service_key == "moment":
        pkg_is_maintenance = up_flags["moment_maintenance"]
    else:
        pkg_is_maintenance = bool(hotlike_service_status.get("is_maintenance"))

    if pkg_is_maintenance:
        raw_r = str(up_flags["reasons"].get(service_key) or hotlike_service_status.get("reason") or "").strip()
        if raw_r and not re.search(r"(?i)autonhanh|postlike|chungsuc|followhot", raw_r):
            message = raw_r
        elif service_key == "moment":
            message = "Gói Hot like khoảnh khắc hiện đang tạm bảo trì. Vui lòng chọn Hot lửa hoặc quay lại sau."
        else:
            message = "Dịch vụ Tăng Hot hiện đang tạm bảo trì, vui lòng thử lại sau."
        return jsonify({
            "success": False,
            "is_maintenance": True,
            "source": "upstream",
            "msg": message
        }), 400

    hl_services, _ = build_hotlike_public_services(cfg, hotlike_service_status)
    svc = next((s for s in hl_services if s.get("id") == service_key), None)
    if not svc:
        return jsonify({"success": False, "msg": "Dịch vụ Tăng Hot không khả dụng."}), 400
    if svc.get("is_maintenance"):
        return jsonify({
            "success": False,
            "is_maintenance": True,
            "msg": svc.get("maintenance_reason") or "Gói dịch vụ Tăng Hot hiện đang bảo trì."
        }), 400
    if not svc.get("available"):
        return jsonify({"success": False, "msg": "Dịch vụ Tăng Hot hiện đang tạm đóng."}), 400

    min_qty = int(svc.get("min_quantity") or 2000)
    if quantity < min_qty:
        return jsonify({"success": False, "msg": f"Số lượng tối thiểu là {min_qty:,}."}), 400

    sale_price_per_thousand = int(svc.get("sale_price_per_thousand") or 0)
    mother_price_per_thousand = int(svc.get("mother_price_per_thousand") or 0)
    cost_amount = max(0, math.ceil(quantity * mother_price_per_thousand / 1000))
    bal_ok, bal_msg = check_upstream_balance_guard(
        cfg,
        "autonhanh",
        cost_amount,
        send_msg_fn=send_telegram_msg,
        context_label=f"Hotlike {service_key} x{quantity}",
    )
    if not bal_ok:
        return jsonify({
            "ok": False,
            "success": False,
            "is_maintenance": True,
            "code": "UPSTREAM_MAINTENANCE",
            "msg": bal_msg,
        }), 503

    base_amount = max(1000, math.ceil(quantity * sale_price_per_thousand / 1000))
    if base_amount > 500_000_000:
        return jsonify({"success": False, "msg": "Tổng giá trị đơn hàng vượt quá giới hạn cho phép."}), 400
    vip_info = models.get_vip_discount(None, phone=zalo, uid=uid)
    vip_pct = int(vip_info.get("discount_pct") or 0)
    amount = apply_vip_discount_vnd(base_amount, vip_pct, min_amount=1000, round_step=0)

    # Tái sử dụng mã VietQR cũ CHỈ KHI trùng đồng thời SĐT Zalo, gói, UID, số lượng và số tiền trong 15 phút
    if not is_gift and not voucher_code:
        existing_hl = _find_strict_reusable_pending_order(
            service_type="hotlike",
            zalo=zalo,
            package_id=service_key,
            target=uid,
            quantity=quantity,
            amount=amount,
            min_remaining_sec=45,
        )
        if existing_hl is not None:
            return _build_reused_public_order_json(existing_hl, cfg)

    order_id = generate_order_id("HL")
    v_res = _apply_voucher_for_app_order(voucher_code, order_id, amount, [zalo, uid])
    if not v_res.get("ok"):
        return jsonify({"success": False, "msg": v_res.get("error") or "Mã voucher không hợp lệ."}), 400
    amount = int(v_res["final_amount"])
    paid_by_voucher = bool(v_res.get("covers_full"))
    payment_info = _build_order_payment_details(cfg, order_id, amount) if amount > 0 else _build_zero_payment_details(cfg)
    qr_url = payment_info["qr_url"]
    bank_name = payment_info["bank_name"]
    acc_no = payment_info["account_number"]
    acc_name = payment_info["account_name"]

    created_dt = models.now_gmt7()
    expires_dt = created_dt + timedelta(minutes=15)
    server_ms = models.now_utc_ms()
    expires_ms = min(models.to_unix_ms(expires_dt, assume_vn_if_naive=True), server_ms + 900_000)
    created_str = created_dt.strftime("%Y-%m-%d %H:%M:%S")

    resolved_start_count = (
        _resolve_initial_start_count(
            data,
            service_type="hotlike",
            uid=uid,
            service_key=service_key,
        )
        if not is_gift
        else None
    )

    order = {
        "order_id": order_id,
        "order_code": order_id,
        "service_type": "hotlike",
        "hotlike_type": service_key,
        "uid": uid,
        "code": uid,
        "zalo": zalo,
        "quantity": quantity,
        "provider_service_id": svc.get("provider_service_id", ""),
        "package_name": f"{svc.get('name')} ({quantity:,} hot)",
        "amount": amount,
        "amount_formatted": format_currency_vnd(amount),
        "status": "PAID" if paid_by_voucher else "PENDING",
        "content": order_id,
        "qr_url": qr_url,
        "bank_name": bank_name,
        "bank_number": payment_info["bank_number"],
        "bank_holder_name": payment_info["bank_holder_name"],
        "account_no": acc_no,
        "account_number": acc_no,
        "account_name": acc_name,
        "created_at": int(time.time()),
        "created_time": created_str,
        "expires_at": expires_ms,
        "expires_at_ms": expires_ms,
        "server_time": server_ms,
        "paid_at": created_str if paid_by_voucher else None,
        "autonhanh_status": None,
        "autonhanh_batch_id": None,
        "cost_amount": cost_amount,
        "discount_pct": vip_pct,
        "vip_tier": vip_info.get("tier"),
        "ip_address": client_ip,
    }
    if resolved_start_count is not None:
        order["start_count"] = resolved_start_count
    if v_res.get("applied"):
        order["voucher_code"] = v_res["voucher_code"]
        order["voucher_discount"] = v_res["voucher_discount"]
        order["voucher_initial_amount"] = v_res["voucher_initial_amount"]
        order["voucher_remaining_after"] = v_res["voucher_remaining_after"]
        order["paid_by_voucher"] = paid_by_voucher
    if is_gift:
        order["is_gift"] = True
        order["sender_name"] = sender_name
        order["wish_message"] = wish_message

    gift_token = None
    from sqlalchemy.exc import IntegrityError
    models.init_db()
    db = models.SessionLocal()
    try:
        extra_payload = {"ip": client_ip, "vip": vip_info}
        if resolved_start_count is not None:
            extra_payload["start_count"] = resolved_start_count
        if ref_code:
            extra_payload["ref_code"] = ref_code
        if v_res.get("applied"):
            extra_payload["voucher_code"] = v_res["voucher_code"]
            extra_payload["voucher_discount"] = v_res["voucher_discount"]
            extra_payload["voucher_initial_amount"] = v_res["voucher_initial_amount"]
            extra_payload["voucher_remaining_after"] = v_res["voucher_remaining_after"]
            if paid_by_voucher:
                extra_payload["paid_by_voucher"] = True
        if is_gift:
            extra_payload.update({
                "is_gift": True,
                "sender_name": sender_name,
                "wish_message": wish_message,
            })
        order_kwargs = dict(
            order_id=order_id,
            service_type="hotlike",
            package_id=service_key,
            package_name=order["package_name"],
            amount=amount,
            amount_formatted=order["amount_formatted"],
            status="PAID" if paid_by_voucher else "PENDING",
            partner_status=("GIFT_READY" if is_gift else "WAITING") if paid_by_voucher else "WAITING",
            uid=uid,
            code=uid,
            zalo=zalo or None,
            cost_amount=cost_amount,
            discount_pct=vip_pct,
            vip_tier=vip_info.get("tier"),
            token=secrets.token_hex(16),
            qr_url=qr_url,
            quantity=quantity,
            idempotency_key=idem_key,
            extra_data=json.dumps(extra_payload),
            created_at=created_dt,
            paid_at=created_dt if paid_by_voucher else None,
            expires_at=expires_dt,
        )
        if resolved_start_count is not None and hasattr(models.Order, "start_count"):
            order_kwargs["start_count"] = resolved_start_count
        if hasattr(models.Order, "ip_address"):
            order_kwargs["ip_address"] = client_ip
        db_order = models.Order(**order_kwargs)
        stamp_order_replay_metadata(db_order, replay_fingerprint if idem_key else None)
        db.add(db_order)
        db.commit()
        if is_gift:
            gift_token = models.create_gift_record(
                db,
                order_id,
                "hotlike",
                quantity,
                sender_name,
                wish_message,
                package_name=order["package_name"],
                card_theme=gift_3d_opts.get("card_theme", "birthday"),
                music_box_enabled=gift_3d_opts.get("music_box_enabled", True),
                riddle_question=gift_3d_opts.get("riddle_question", ""),
                riddle_answer_hash=gift_3d_opts.get("riddle_answer_hash", ""),
                unlock_at=gift_3d_opts.get("unlock_at"),
            )
            if gift_token:
                _attach_gift_3d_metadata(order, None, gift_token, gift_3d_opts)
    except IntegrityError:
        db.rollback()
        if v_res.get("applied"):
            try:
                models.release_refund_voucher_for_order(None, order_id)
            except Exception:
                pass
        existing_race = (
            db.query(models.Order).filter(models.Order.idempotency_key == idem_key).first()
            if idem_key
            else None
        )
        if existing_race is not None:
            return _build_reused_public_order_json(existing_race, cfg) if idempotency_replay_matches(existing_race, replay_fingerprint) else idempotency_conflict_response()
        if not is_gift and not voucher_code:
            existing_race = _find_strict_reusable_pending_order(
                service_type="hotlike",
                zalo=zalo,
                package_id=service_key,
                target=uid,
                quantity=quantity,
                amount=amount,
                min_remaining_sec=45,
            )
            if existing_race is not None:
                return _build_reused_public_order_json(existing_race, cfg)
        return jsonify({"success": False, "msg": "Không thể tạo đơn hàng do xung đột dữ liệu, vui lòng thử lại."}), 409
    except (OverflowError, ValueError) as exc:
        db.rollback()
        if v_res.get("applied"):
            try:
                models.release_refund_voucher_for_order(None, order_id)
            except Exception:
                pass
        logger.warning("Hotlike order validation/overflow error %s: %s", order_id, exc)
        return jsonify({"success": False, "msg": "Dữ liệu đơn hàng không hợp lệ hoặc vượt quá giới hạn."}), 400
    except Exception as exc:
        db.rollback()
        if v_res.get("applied"):
            try:
                models.release_refund_voucher_for_order(None, order_id)
            except Exception:
                pass
        logger.exception("Hotlike DB save failed for %s: %s", order_id, exc)
        return jsonify({"success": False, "msg": "Không thể lưu đơn hàng vào hệ thống, vui lòng thử lại."}), 500
    finally:
        db.close()

    try:
        invalidate_runtime_caches()
    except Exception:
        pass

    if paid_by_voucher:
        _fulfill_paid_voucher_order("hotlike", order, order_id, is_gift)

    try:
        notify_new_order(order)
    except Exception as exc:
        logger.warning("Could not send Telegram notification for hotlike order %s: %s", order_id, exc)

    resp_payload = {
        "success": True,
        "order_id": order_id,
        "order_code": order_id,
        "status": order["status"],
        "expires_at": expires_ms,
        "expires_at_ms": expires_ms,
        "server_time": server_ms,
        "server_time_ms": server_ms,
        "amount": amount,
        "amount_formatted": order["amount_formatted"],
        "discount_pct": vip_pct,
        "vip_tier": vip_info.get("tier"),
        "content": order_id,
        "qr_url": qr_url,
        "bank_name": bank_name,
        "bank_number": payment_info["bank_number"],
        "bank_holder_name": payment_info["bank_holder_name"],
        "account_no": acc_no,
        "account_name": acc_name,
        "order": _sanitize_public_order_response(order)
    }
    if resolved_start_count is not None:
        resp_payload["start_count"] = resolved_start_count
    if v_res.get("applied"):
        resp_payload["voucher_code"] = v_res["voucher_code"]
        resp_payload["voucher_discount"] = v_res["voucher_discount"]
        resp_payload["voucher_initial_amount"] = v_res["voucher_initial_amount"]
        resp_payload["voucher_remaining_after"] = v_res["voucher_remaining_after"]
        if paid_by_voucher:
            resp_payload["paid_by_voucher"] = True
    if gift_token:
        _attach_gift_3d_metadata(resp_payload.get("order"), resp_payload, gift_token, gift_3d_opts)
    return jsonify(resp_payload)


@app.route("/api/chungsuc/order", methods=["POST"])
def create_chungsuc_order():
    data = safe_json_dict(request)
    raw_code = safe_str(data.get("code") or data.get("invite_code"), max_len=256)
    package_id = safe_str(data.get("package_id"), max_len=64, default="full_3_ruong")
    raw_zalo_input = data.get("zalo") if data.get("zalo") is not None else data.get("phone")
    zalo_for_guard = safe_str(raw_zalo_input, max_len=32)
    idem_key = _extract_app_idempotency_key(data)

    cfg = load_config()
    from routes.orders import idempotency_fingerprint, stamp_order_replay_metadata, idempotency_replay_matches, idempotency_conflict_response
    replay_fingerprint = idempotency_fingerprint(data)
    idem_resp = _lookup_app_idempotent_order(idem_key, cfg, replay_fingerprint)
    if idem_resp is not None:
        return idem_resp

    client_ip, guard_err = _enforce_public_order_guards(
        data,
        "chungsuc",
        zalo=zalo_for_guard,
        check_rate=True,
        target=raw_code,
    )
    if guard_err is not None:
        return guard_err
    ref_code = _extract_request_ref_code(data)

    services_enabled = get_services_enabled(cfg.get("services_enabled"))
    if services_enabled.get("chungsuc", True) is False:
        return jsonify({"success": False, "msg": "Dịch vụ Chung Sức Liên Quân hiện đang tạm ngưng nhận đơn."}), 503

    zalo, zalo_err = validate_required_vn_zalo(raw_zalo_input)
    if zalo_err:
        return jsonify(build_zalo_error_payload(zalo_err)), 400

    if "custom_packs" in data and data.get("custom_packs") not in (None, ""):
        ok_cp, custom_packs, cp_err = parse_strict_int_bounded(
            data.get("custom_packs"), min_v=1, max_v=500, label="Số gói tùy chọn"
        )
        if not ok_cp:
            return jsonify({"success": False, "msg": cp_err}), 400
    else:
        custom_packs = 4

    clean_code = extract_invite_code(raw_code)
    if not clean_code or len(clean_code) < 4:
        return jsonify({"success": False, "msg": "Vui lòng nhập đúng mã mời hoặc link chia sẻ Chung Sức Liên Quân."}), 400

    fw_err = _check_firewall_after_target_extract(client_ip, zalo, clean_code, raw_code)
    if fw_err is not None:
        return fw_err

    pkgs = cfg.get("chungsuc_packages", {})
    if package_id not in pkgs:
        return jsonify({"success": False, "msg": "Gói sự kiện không hợp lệ."}), 400

    pkg = pkgs[package_id]
    if package_id == "goi_tuy_chon":
        price_per_pack = int(pkg.get("price_per_pack", 2222))
        turns_per_pack = int(pkg.get("turns_per_pack", 38))
        min_packs = int(pkg.get("min_packs", 4))
        packs = max(min_packs, custom_packs)
        amount = packs * price_per_pack
        turns = packs * turns_per_pack
        pkg_name = f"Gói Tùy Chọn ({packs} gói • {turns} lượt)"
        cost_per_pack = int(pkg.get("cost_per_pack") or pkg.get("cost_price") or pkg.get("provider_cost") or 0)
        cost_amount = cost_per_pack * packs if cost_per_pack > 0 else 0
    else:
        amount = int(pkg.get("price", 20000))
        turns = int(pkg.get("turns", 340))
        pkg_name = pkg.get("name", "Gói Chung Sức")
        cost_amount = int(pkg.get("cost_price") or pkg.get("provider_cost") or 0)

    if amount <= 0 or amount > 500_000_000:
        return jsonify({"success": False, "msg": "Giá gói không hợp lệ."}), 400

    vip_info = models.get_vip_discount(None, phone=zalo, uid=clean_code)
    vip_pct = int(vip_info.get("discount_pct") or 0)
    amount = apply_vip_discount_vnd(amount, vip_pct, min_amount=1000, round_step=1000)

    bal_ok, bal_msg = check_upstream_balance_guard(
        cfg,
        "autonhanh",
        cost_amount,
        send_msg_fn=send_telegram_msg,
        context_label=f"ChungSuc {package_id}",
    )
    if not bal_ok:
        return jsonify({
            "ok": False,
            "success": False,
            "is_maintenance": True,
            "code": "UPSTREAM_MAINTENANCE",
            "msg": bal_msg,
        }), 503

    # Chống trùng đơn Chung Sức qua truy vấn SQL mục tiêu (không gọi load_orders())
    existing_cs = _find_strict_reusable_pending_order(
        service_type="chungsuc",
        zalo=zalo,
        package_id=package_id,
        target=clean_code,
        quantity=turns,
        amount=amount,
        min_remaining_sec=45,
    )
    if existing_cs is not None:
        return _build_reused_public_order_json(existing_cs, cfg)

    order_id = generate_order_id("CS")
    pay = cfg.get("payment", {})
    bank_id = pay.get("bank_id") or "970454"
    bank_name = pay.get("bank_name") or "Ngân Hàng Bản Việt (BVBank - ZaloPay)"
    acc_no = pay.get("account_number") or payment_default("account_number")
    acc_name = pay.get("account_name") or payment_default("account_name")

    payment_details = _generate_payment_qr_url(cfg, order_id, amount, bank_id, acc_no, acc_name)
    if isinstance(payment_details, dict):
        qr_url = payment_details.get("qr_url")
        bank_name = payment_details.get("bank_name") or bank_name
        acc_no = payment_details.get("bank_number") or acc_no
        acc_name = payment_details.get("bank_holder_name") or acc_name
    else:
        qr_url = payment_details

    cs_created = models.now_gmt7()
    cs_expires = cs_created + timedelta(minutes=15)
    cs_created_str = cs_created.strftime("%Y-%m-%d %H:%M:%S")
    order = {
        "order_id": order_id,
        "order_code": order_id,
        "service_type": "chungsuc",
        "code": clean_code,
        "raw_code": raw_code,
        "package_id": package_id,
        "package_name": pkg_name,
        "turns": turns,
        "amount": amount,
        "amount_formatted": format_currency_vnd(amount),
        "cost_amount": cost_amount,
        "discount_pct": vip_pct,
        "vip_tier": vip_info.get("tier"),
        "status": "PENDING",
        "zalo": zalo,
        "content": order_id,
        "qr_url": qr_url,
        "bank_name": bank_name,
        "account_no": acc_no,
        "account_number": acc_no,
        "account_name": acc_name,
        "created_at": int(time.time()),
        "created_time": cs_created_str,
        "paid_at": None,
        "autonhanh_status": None,
        "autonhanh_batch_id": None
    }

    # Sync into Database (Single Source of Truth)
    from sqlalchemy.exc import IntegrityError
    db = models.SessionLocal()
    try:
        cs_extra = {"ip": client_ip}
        if ref_code:
            cs_extra["ref_code"] = ref_code
        order_kwargs = dict(
            order_id=order_id,
            service_type="chungsuc",
            package_id=package_id,
            package_name=pkg_name,
            amount=amount,
            amount_formatted=format_currency_vnd(amount),
            cost_amount=cost_amount,
            discount_pct=vip_pct,
            vip_tier=vip_info.get("tier"),
            status="PENDING",
            partner_status="WAITING",
            zalo=zalo,
            code=clean_code,
            raw_code=raw_code,
            token=secrets.token_hex(16),
            qr_url=qr_url,
            quantity=turns,
            idempotency_key=idem_key,
            extra_data=json.dumps(cs_extra),
            created_at=cs_created,
            expires_at=cs_expires,
        )
        if hasattr(models.Order, "ip_address"):
            order_kwargs["ip_address"] = client_ip
        db_order = models.Order(**order_kwargs)
        stamp_order_replay_metadata(db_order, replay_fingerprint if idem_key else None)
        db.add(db_order)
        db.commit()
    except IntegrityError:
        db.rollback()
        existing_race = (
            db.query(models.Order).filter(models.Order.idempotency_key == idem_key).first()
            if idem_key
            else None
        )
        if existing_race is not None:
            return _build_reused_public_order_json(existing_race, cfg) if idempotency_replay_matches(existing_race, replay_fingerprint) else idempotency_conflict_response()
        return jsonify({"success": False, "msg": "Không thể tạo đơn hàng do xung đột dữ liệu, vui lòng thử lại."}), 409
    except Exception as exc:
        db.rollback()
        logger.exception("Chungsuc DB save failed for %s: %s", order_id, exc)
        return jsonify({"success": False, "msg": "Không thể lưu đơn hàng, vui lòng thử lại."}), 500
    finally:
        db.close()

    invalidate_runtime_caches()
    cs_exp_ms = models.dt_to_unix_ms(cs_expires)
    cs_srv_ms = int(time.time() * 1000)
    order["expires_at"] = cs_exp_ms
    order["expires_at_ms"] = cs_exp_ms
    order["server_time"] = cs_srv_ms
    notify_new_order(order)
    return jsonify({
        "success": True,
        "order_id": order_id,
        "order_code": order_id,
        "status": "PENDING",
        "expires_at": cs_exp_ms,
        "expires_at_ms": cs_exp_ms,
        "server_time": cs_srv_ms,
        "server_time_ms": cs_srv_ms,
        "content": order_id,
        "amount": order.get("amount"),
        "amount_formatted": order.get("amount_formatted"),
        "qr_url": order.get("qr_url"),
        "bank_name": order.get("bank_name"),
        "account_no": order.get("account_number"),
        "account_name": order.get("account_name"),
        "discount_pct": vip_pct,
        "vip_tier": vip_info.get("tier"),
        "order": _sanitize_public_order_response(order)
    })

# ==========================================
# LOCKET GOLD ROUTES
# ==========================================
@app.route("/api/locket/user-info", methods=["POST"])
@app.route("/api/get-user-info", methods=["POST"])
def get_locket_user_info():
    from routes.orders import get_client_ip
    if request.method == "POST":
        data = safe_json_dict(request)
        val = safe_str(data.get("username") or data.get("link"), max_len=256)
        uid_in = safe_str(data.get("uid"), max_len=128)
        phone_in = safe_str(data.get("phone") or data.get("zalo"), max_len=32)
    else:
        val = safe_str(request.args.get("username") or request.args.get("link") or request.args.get("q"), max_len=256)
        uid_in = safe_str(request.args.get("uid"), max_len=128)
        phone_in = safe_str(request.args.get("phone") or request.args.get("zalo"), max_len=32)

    if not _check_locket_oracle_rate_limit(get_client_ip(), has_phone=bool(phone_in)):
        return jsonify({"success": False, "msg": "Bạn kiểm tra quá nhiều lần, vui lòng chờ 1 phút rồi thử lại."}), 429

    username = clean_locket_username(val)
    if not username and not uid_in:
        return jsonify({"success": False, "msg": "Vui lòng nhập Username hoặc Link Locket."}), 400

    api = LocketAPI()
    try:
        profile = None
        direct_uid = username if re.fullmatch(r"[A-Za-z0-9_-]{28}", username) else ""
        if username and not direct_uid:
            profile = api.get_full_profile(username)
        
        uid_val = profile.get("uid") if isinstance(profile, dict) else None
        if uid_val:
            from services.locket_identity import remember_verified_profile
            remember_verified_profile(username, profile)

        # Kiểm tra Database Single Source of Truth (chỉ trả order_code khi xác minh SĐT Zalo khớp)
        exists, verified, matched_oid = check_locket_existing_with_phone(username, uid_val, phone_in)
        has_gold = bool(exists)

        disp_name = username
        pic_url = ""
        if profile:
            disp_name = profile.get("display_name") or profile.get("displayName") or profile.get("first_name") or profile.get("firstName") or username
            pic_url = profile.get("profilePicUrl") or profile.get("profile_picture_url") or ""

        if exists and verified and matched_oid:
            track_url = f"/track/{matched_oid}"
            return jsonify({
                "success": True,
                "exists": True,
                "alreadyPurchased": True,
                "is_existing_customer": True,
                "verified": True,
                "orderCode": matched_oid,
                "order_code": matched_oid,
                "existing_order_id": matched_oid,
                "track_url": track_url,
                "user": {
                    "username": username or val,
                    "uid": uid_val,
                    "display_name": disp_name,
                    "profile_picture_url": pic_url,
                    "has_gold": True,
                    "alreadyPurchased": True,
                    "is_existing_customer": True,
                    "verified": True,
                    "orderCode": matched_oid,
                    "order_code": matched_oid,
                    "existing_order_id": matched_oid,
                    "track_url": track_url,
                }
            })

        if exists:
            msg = "Tài khoản này đã từng kích hoạt trên hệ thống. Nhập đúng SĐT Zalo đã mua để xem lại đơn hàng cũ."
            return jsonify({
                "success": True,
                "exists": True,
                "alreadyPurchased": True,
                "is_existing_customer": True,
                "verified": False,
                "message": msg,
                "user": {
                    "username": username or val,
                    "uid": uid_val,
                    "display_name": disp_name,
                    "profile_picture_url": pic_url,
                    "has_gold": True,
                    "alreadyPurchased": True,
                    "is_existing_customer": True,
                    "verified": False,
                }
            })

        if not uid_val:
            return jsonify({"success": False, "found": False, "lookup_status": "unverified",
                            "msg": "Chưa xác minh được tài khoản Locket. Kiểm tra lại username hoặc thử lại sau."}), 503

        return jsonify({
            "success": True,
            "exists": False,
            "alreadyPurchased": False,
            "is_existing_customer": False,
            "verified": False,
            "user": {
                "username": username or val,
                "uid": uid_val,
                "display_name": disp_name,
                "profile_picture_url": pic_url,
                "has_gold": has_gold,
                "alreadyPurchased": False,
                "is_existing_customer": False,
                "verified": False,
            }
        })
    except Exception as e:
        logger.warning("get_locket_user_info error: %s", e)
        return jsonify({"success": False, "msg": "Không thể kết nối kiểm tra tài khoản Locket lúc này, vui lòng thử lại."}), 500

@app.route("/api/locket/order", methods=["POST"])
@app.route("/api/payment/create-order", methods=["POST"])
def create_locket_order():
    from routes.orders import _parse_gift_3d_options

    data = safe_json_dict(request)
    val = safe_str(data.get("username") or data.get("target_user"), max_len=256)
    is_gift = bool(data.get("is_gift"))
    sender_name = safe_str(data.get("sender_name"), max_len=80)
    wish_message = safe_str(data.get("wish_message"), max_len=500)
    gift_3d_opts = _parse_gift_3d_options(data) if is_gift else {}
    raw_zalo_input = data.get("zalo") if data.get("zalo") is not None else data.get("phone")
    zalo_for_guard = safe_str(raw_zalo_input, max_len=32)
    uid = safe_str(data.get("uid"), max_len=128)
    avatar = safe_str(data.get("avatar"), max_len=512)
    voucher_code = safe_str(data.get("voucher_code"), max_len=40).upper()
    idem_key = _extract_app_idempotency_key(data)

    cfg = load_config()
    try:
        pkg_type_raw = validate_locket_order_package(cfg, data)
    except ValueError as exc:
        return jsonify({"success": False, "msg": str(exc)}), 400
    from routes.orders import idempotency_fingerprint, stamp_order_replay_metadata, idempotency_replay_matches, idempotency_conflict_response
    replay_fingerprint = idempotency_fingerprint(data)
    idem_resp = _lookup_app_idempotent_order(idem_key, cfg, replay_fingerprint)
    if idem_resp is not None:
        return idem_resp

    client_ip, guard_err = _enforce_public_order_guards(
        data,
        "locket",
        zalo=zalo_for_guard,
        check_rate=True,
        target="" if is_gift else (val or uid),
    )
    if guard_err is not None:
        return guard_err
    ref_code = _extract_request_ref_code(data)

    services_enabled = get_services_enabled(cfg.get("services_enabled"))
    if services_enabled.get("locket", True) is False:
        return jsonify({"success": False, "msg": "Dịch vụ Locket Gold hiện đang tạm ngưng nhận đơn."}), 503

    zalo, zalo_err = validate_required_vn_zalo(raw_zalo_input)
    if zalo_err:
        return jsonify(build_zalo_error_payload(zalo_err)), 400

    if is_gift and not val:
        username = "GIFT_PENDING"
    else:
        username = clean_locket_username(val)
        if not username:
            return jsonify({"success": False, "msg": "Vui lòng nhập Username Locket."}), 400
        fw_err = _check_firewall_after_target_extract(client_ip, zalo, username, uid, val)
        if fw_err is not None:
            return fw_err

    force_new = bool(data.get("force_new", False))
    if not is_gift and not force_new:
        exists, verified, matched_oid = check_locket_existing_with_phone(username, uid, zalo)
        if exists:
            if verified and matched_oid:
                return jsonify({
                    "success": False,
                    "exists": True,
                    "alreadyPurchased": True,
                    "is_existing_customer": True,
                    "verified": True,
                    "order_code": matched_oid,
                    "orderCode": matched_oid,
                    "existing_order_id": matched_oid,
                    "track_url": f"/track/{matched_oid}",
                    "username": username,
                    "msg": f"Tài khoản @{username} đã từng kích hoạt thành công đơn hàng #{matched_oid} trên hệ thống DTH! Hãy sang trang tra cứu để nhận hướng dẫn và kích hoạt lại Gold."
                }), 200
            msg = "Tài khoản này đã từng kích hoạt trên hệ thống. Nhập đúng SĐT Zalo đã mua để xem lại đơn hàng cũ."
            return jsonify({
                "success": False,
                "exists": True,
                "alreadyPurchased": True,
                "is_existing_customer": True,
                "verified": False,
                "username": username,
                "message": msg,
                "msg": msg,
            }), 200

    if not is_gift:
        from services.locket_identity import resolve_verified_uid
        try:
            uid = resolve_verified_uid(username, uid)
        except ValueError as exc:
            return jsonify({"success": False, "code": "LOCKET_UNVERIFIED", "msg": str(exc)}), 400
        lim_ok, lim_msg = models.check_uid_activation_limit(uid)
        if not lim_ok:
            return jsonify({"success": False, "msg": lim_msg}), 429

    # Đồng bộ giá động Locket + VIP discount theo SĐT Zalo chuẩn hóa (không tự áp global sale_campaign)
    from services.partner_tiers import group_vip
    vip_info = group_vip(models.get_vip_discount(None, phone=zalo, uid=uid or username), cfg, "locket", phone=zalo)
    vip_pct = int(vip_info.get("discount_pct") or 0)
    lk_pricing = resolve_locket_package_pricing(cfg, pkg_type_raw, vip_pct=vip_pct)
    pkg_type = lk_pricing["package_type"]
    amount = int(lk_pricing["amount"])
    pkg_name = lk_pricing["package_name"]
    cost_amount = int(lk_pricing["cost_amount"])

    # Chống trùng đơn Locket qua truy vấn SQL mục tiêu (không gọi load_orders())
    if not is_gift and not voucher_code:
        existing_lk = _find_strict_reusable_pending_order(
            service_type="locket",
            zalo=zalo,
            package_id=pkg_type,
            target=username,
            quantity=None,
            amount=amount,
            min_remaining_sec=45,
        )
        if existing_lk is not None:
            return _build_reused_public_order_json(existing_lk, cfg)

    order_id = generate_order_id("LK")
    v_res = _apply_voucher_for_app_order(voucher_code, order_id, amount, [zalo, uid, username])
    if not v_res.get("ok"):
        return jsonify({"success": False, "msg": v_res.get("error") or "Mã voucher không hợp lệ."}), 400
    amount = int(v_res["final_amount"])
    paid_by_voucher = bool(v_res.get("covers_full"))
    payment_info = _build_order_payment_details(cfg, order_id, amount) if amount > 0 else _build_zero_payment_details(cfg)
    qr_url = payment_info["qr_url"]
    bank_name = payment_info["bank_name"]
    acc_no = payment_info["account_number"]
    acc_name = payment_info["account_name"]

    lk_created = models.now_gmt7()
    lk_expires = lk_created + timedelta(minutes=15)
    lk_created_str = lk_created.strftime("%Y-%m-%d %H:%M:%S")
    order = {
        "order_id": order_id,
        "order_code": order_id,
        "service_type": "locket",
        "username": username,
        "uid": uid,
        "avatar_url": avatar,
        "package_id": pkg_type,
        "package_type": pkg_type,
        "package_name": pkg_name,
        "quantity": 1,
        "amount": amount,
        "amount_formatted": format_currency_vnd(amount),
        "cost_amount": cost_amount,
        "discount_pct": vip_pct,
        "vip_tier": vip_info.get("tier"),
        "status": "PAID" if paid_by_voucher else "PENDING",
        "zalo": zalo,
        "content": order_id,
        "qr_url": qr_url,
        "bank_name": bank_name,
        "bank_number": payment_info["bank_number"],
        "bank_holder_name": payment_info["bank_holder_name"],
        "account_no": acc_no,
        "account_number": acc_no,
        "account_name": acc_name,
        "created_at": int(time.time()),
        "created_time": lk_created_str,
        "paid_at": lk_created_str if paid_by_voucher else None,
        "gold_status": None
    }
    if v_res.get("applied"):
        order["voucher_code"] = v_res["voucher_code"]
        order["voucher_discount"] = v_res["voucher_discount"]
        order["voucher_initial_amount"] = v_res["voucher_initial_amount"]
        order["voucher_remaining_after"] = v_res["voucher_remaining_after"]
        order["paid_by_voucher"] = paid_by_voucher
    if is_gift:
        order["is_gift"] = True
        order["sender_name"] = sender_name
        order["wish_message"] = wish_message

    # Sync into Database (Single Source of Truth)
    gift_token = None
    from sqlalchemy.exc import IntegrityError
    db = models.SessionLocal()
    try:
        extra_payload = {"ip": client_ip, "vip": vip_info}
        if ref_code:
            extra_payload["ref_code"] = ref_code
        if is_gift:
            extra_payload.update({"is_gift": True, "sender_name": sender_name, "wish_message": wish_message})
        if v_res.get("applied"):
            extra_payload["voucher_code"] = v_res["voucher_code"]
            extra_payload["voucher_discount"] = v_res["voucher_discount"]
            extra_payload["voucher_initial_amount"] = v_res["voucher_initial_amount"]
            extra_payload["voucher_remaining_after"] = v_res["voucher_remaining_after"]
            if paid_by_voucher:
                extra_payload["paid_by_voucher"] = True
        order_kwargs = dict(
            order_id=order_id,
            service_type="locket",
            username=username,
            target="GIFT_PENDING" if is_gift else username,
            uid=uid,
            avatar_url=avatar,
            package_id=pkg_type,
            package_type=pkg_type,
            package_name=pkg_name,
            quantity=1,
            amount=amount,
            amount_formatted=format_currency_vnd(amount),
            cost_amount=cost_amount,
            discount_pct=vip_pct,
            vip_tier=vip_info.get("tier"),
            status="PAID" if paid_by_voucher else "PENDING",
            partner_status=("GIFT_READY" if is_gift else "SUCCESS") if paid_by_voucher else "WAITING",
            zalo=zalo,
            token=secrets.token_hex(16),
            qr_url=qr_url,
            idempotency_key=idem_key,
            extra_data=json.dumps(extra_payload),
            created_at=lk_created,
            paid_at=lk_created if paid_by_voucher else None,
            expires_at=lk_expires,
        )
        if hasattr(models.Order, "ip_address"):
            order_kwargs["ip_address"] = client_ip
        db_order = models.Order(**order_kwargs)
        stamp_order_replay_metadata(db_order, replay_fingerprint if idem_key else None)
        db.add(db_order)
        db.commit()
        if is_gift:
            gift_token = models.create_gift_record(
                db,
                order_id,
                "locket",
                1,
                sender_name,
                wish_message,
                package_name=pkg_name,
                card_theme=gift_3d_opts.get("card_theme", "birthday"),
                music_box_enabled=gift_3d_opts.get("music_box_enabled", True),
                riddle_question=gift_3d_opts.get("riddle_question", ""),
                riddle_answer_hash=gift_3d_opts.get("riddle_answer_hash", ""),
                unlock_at=gift_3d_opts.get("unlock_at"),
            )
            if gift_token:
                _attach_gift_3d_metadata(order, None, gift_token, gift_3d_opts)
    except IntegrityError:
        db.rollback()
        if v_res.get("applied"):
            try:
                models.release_refund_voucher_for_order(None, order_id)
            except Exception:
                pass
        existing_race = (
            db.query(models.Order).filter(models.Order.idempotency_key == idem_key).first()
            if idem_key
            else None
        )
        if existing_race is not None:
            return _build_reused_public_order_json(existing_race, cfg) if idempotency_replay_matches(existing_race, replay_fingerprint) else idempotency_conflict_response()
        return jsonify({"success": False, "msg": "Không thể tạo đơn hàng do xung đột dữ liệu, vui lòng thử lại."}), 409
    except Exception as exc:
        db.rollback()
        if v_res.get("applied"):
            try:
                models.release_refund_voucher_for_order(None, order_id)
            except Exception:
                pass
        logger.exception("Locket DB save failed for %s: %s", order_id, exc)
        return jsonify({"success": False, "msg": "Không thể lưu đơn hàng, vui lòng thử lại."}), 500
    finally:
        db.close()

    invalidate_runtime_caches()
    if paid_by_voucher:
        _fulfill_paid_voucher_order("locket", order, order_id, is_gift)

    lk_exp_ms = models.dt_to_unix_ms(lk_expires)
    lk_srv_ms = int(time.time() * 1000)
    order["expires_at"] = lk_exp_ms
    order["expires_at_ms"] = lk_exp_ms
    order["server_time"] = lk_srv_ms
    notify_new_order(order)
    resp_payload = {
        "success": True,
        "order_id": order_id,
        "order_code": order_id,
        "status": order["status"],
        "expires_at": lk_exp_ms,
        "expires_at_ms": lk_exp_ms,
        "server_time": lk_srv_ms,
        "server_time_ms": lk_srv_ms,
        "content": order_id,
        "amount": order.get("amount"),
        "amount_formatted": order.get("amount_formatted"),
        "discount_pct": vip_pct,
        "vip_tier": vip_info.get("tier"),
        "vip": vip_info,
        "qr_url": order.get("qr_url"),
        "bank_name": order.get("bank_name"),
        "bank_number": order.get("bank_number"),
        "bank_holder_name": order.get("bank_holder_name"),
        "account_no": order.get("account_number"),
        "account_name": order.get("account_name"),
        "order": _sanitize_public_order_response(order)
    }
    if v_res.get("applied"):
        resp_payload["voucher_code"] = v_res["voucher_code"]
        resp_payload["voucher_discount"] = v_res["voucher_discount"]
        resp_payload["voucher_initial_amount"] = v_res["voucher_initial_amount"]
        resp_payload["voucher_remaining_after"] = v_res["voucher_remaining_after"]
        if paid_by_voucher:
            resp_payload["paid_by_voucher"] = True
    if gift_token:
        _attach_gift_3d_metadata(resp_payload.get("order"), resp_payload, gift_token, gift_3d_opts)
    return jsonify(resp_payload)

# ==========================================
# LOCKET IOS CONFIG DOWNLOADS & PROFILES (STRICT VIP PAYWALL)
# ==========================================
def _verify_vip_asset_access() -> tuple[bool, str]:
    """
    Xác thực quyền tải tài nguyên Locket Gold VIP:
    - Bắt buộc có order_id đã thanh toán (PAID/COMPLETED) gói Locket VIP (with_dns) trong DB
      KÈM chữ ký HMAC download token gắn với order_id HOẶC video/order token khớp đơn,
      HOẶC gift_token đã CLAIMED gắn đơn Locket VIP, HOẶC phiên Admin hợp lệ.
    """
    if is_admin_authenticated():
        return True, "VIP"

    from routes.orders import get_client_ip
    from utils import verify_hmac_download_token, verify_hmac_video_token

    oid = safe_str(request.args.get("order_id"), max_len=64).upper()
    token = safe_str(request.args.get("token"), max_len=256)
    expires = safe_str(request.args.get("expires"), max_len=32)
    uid = safe_str(request.args.get("uid") or request.args.get("u"), max_len=128)
    gift_token = safe_str(request.args.get("gift_token"), max_len=128)

    db = models.SessionLocal()
    try:
        if gift_token:
            g = db.query(models.GiftLink).filter_by(gift_token=gift_token).first()
            if g and str(g.claim_status or "").upper() == "CLAIMED" and g.order_code:
                o = db.query(models.Order).filter_by(order_id=g.order_code).first()
                if o and models.is_locket_vip_order(o, db):
                    return True, clean_locket_username(o.username or uid) or "VIP"
            return False, ""

        if not oid or not token:
            return False, ""

        o = db.query(models.Order).filter_by(order_id=oid).first()
        if not o or not models.is_locket_vip_order(o, db):
            return False, ""

        if expires:
            valid_hmac, _ = verify_hmac_download_token(
                uid or o.uid or o.username or oid,
                expires,
                get_client_ip(),
                token,
                order_id=oid,
            )
            if valid_hmac:
                return True, clean_locket_username(o.username or uid) or "VIP"

        if verify_hmac_video_token(o.order_id, token, o.token):
            return True, clean_locket_username(o.username or uid) or "VIP"

        return False, ""
    finally:
        db.close()


@app.route("/download-config/<path:user_target>")
@app.route("/LocketGold.mobileconfig")
@app.route("/LocketGold_DNS.mobileconfig")
@app.route("/LocketGold_dth206.mobileconfig")
@app.route("/DNS_HuyHieu_user.dth.mobileconfig")
@app.route("/locket.mobileconfig")
def serve_mobileconfig(user_target=None):
    authorized, _vip_u = _verify_vip_asset_access()
    if not authorized:
        return jsonify({"success": False, "msg": "Truy cập bị từ chối. Chỉ đơn Locket Gold (Giữ Gold Vĩnh Viễn) đã thanh toán kèm chữ ký hợp lệ mới được tải!"}), 403

    filename = "LocketGold.mobileconfig"
    path = _resolve_vip_asset_path("LocketGold_DNS.mobileconfig", "locket.mobileconfig")
    if path:
        resp = make_response(send_file(path, mimetype="application/x-apple-aspen-config"))
        resp.headers["Content-Disposition"] = f'attachment; filename="{filename}"'
        resp.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        return resp
    return jsonify({"success": False, "msg": "Không tìm thấy tệp cấu hình VIP."}), 404


@app.route("/dth.sgmodule")
@app.route("/Locket_15s.sgmodule")
@app.route("/locket-15s.sgmodule")
def serve_sgmodule():
    authorized, _ = _verify_vip_asset_access()
    if not authorized:
        return jsonify({"success": False, "msg": "Truy cập bị từ chối. Module chỉ dành cho đơn Locket Gold (Giữ Gold Vĩnh Viễn) đã thanh toán kèm chữ ký hợp lệ!"}), 403

    path = _resolve_vip_asset_path("dth.sgmodule", "Locket_15s.sgmodule")
    if path:
        resp = make_response(send_file(path, mimetype="text/plain"))
        resp.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        return resp
    return jsonify({"success": False, "msg": "Không tìm thấy tệp module VIP."}), 404


# Legacy static URLs of VIP files -> strictly gated behind VIP Paywall & served from private_assets/vip
STATIC_ALIASES = {
    "LocketGold.mobileconfig": "LocketGold_DNS.mobileconfig",
    "DNS_HuyHieu_user.dth.mobileconfig": "locket.mobileconfig",
    "LocketGold_dth206.mobileconfig": "locket.mobileconfig",
    "modules/Locket_15s.sgmodule": "Locket_15s.sgmodule",
}


@app.route("/static/LocketGold.mobileconfig", defaults={"alias": "LocketGold.mobileconfig"})
@app.route("/static/DNS_HuyHieu_user.dth.mobileconfig", defaults={"alias": "DNS_HuyHieu_user.dth.mobileconfig"})
@app.route("/static/LocketGold_dth206.mobileconfig", defaults={"alias": "LocketGold_dth206.mobileconfig"})
@app.route("/static/modules/Locket_15s.sgmodule", defaults={"alias": "modules/Locket_15s.sgmodule"})
@app.route("/modules/Locket_15s.sgmodule", defaults={"alias": "modules/Locket_15s.sgmodule"})
def serve_static_alias(alias):
    authorized, _ = _verify_vip_asset_access()
    if not authorized:
        return jsonify({"success": False, "msg": "Truy cập bị từ chối. Tài nguyên VIP yêu cầu xác thực đơn hàng đã thanh toán!"}), 403
    target = STATIC_ALIASES[alias]
    path = _resolve_vip_asset_path(target)
    if not path:
        return jsonify({"success": False, "msg": "Không tìm thấy tệp cấu hình VIP."}), 404
    mimetype = "text/plain" if target.endswith(".sgmodule") else "application/x-apple-aspen-config"
    resp = make_response(send_file(path, mimetype=mimetype))
    resp.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    return resp


@app.route("/modules/<path:filename>")
def serve_modules(filename):
    authorized, _ = _verify_vip_asset_access()
    if not authorized:
        return jsonify({"success": False, "msg": "Truy cập bị từ chối. Tài nguyên Module VIP yêu cầu xác thực đơn hàng đã thanh toán!"}), 403
    clean_name = os.path.basename(str(filename or ""))
    if not clean_name or clean_name != str(filename or "").strip("/"):
        return jsonify({"success": False, "msg": "Tên tệp không hợp lệ."}), 400
    path = _resolve_vip_asset_path(os.path.join("modules", clean_name), clean_name)
    if not path:
        return jsonify({"success": False, "msg": "Không tìm thấy tệp module."}), 404
    mimetype = "application/javascript" if clean_name.endswith(".js") else "text/plain"
    resp = make_response(send_file(path, mimetype=mimetype))
    resp.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    return resp

# ==========================================
# MẠNG XÃ HỘI (TANGTIM) ROUTES
# ==========================================
@app.route("/api/mxh/services")
@app.route("/api/services")
def get_mxh_services():
    force_fresh = _has_nocache_query()
    if not force_fresh and load_config is _ORIGINAL_LOAD_CONFIG:
        cached = ram_cache_get("public:mxh_services")
        if cached is not None:
            return jsonify(cached)

    cfg = load_config()
    from services.tangtim_client import canonical_mxh_services_by_id, mxh_catalog_service_id
    indexed = canonical_mxh_services_by_id(cfg)
    featured = cfg.get("featured_packages")
    is_sale, sale_pct = is_sale_active()
    try:
        hotlike_service_status = _get_public_hotlike_service_status(force_refresh=False, allow_remote=False)
    except TypeError:
        hotlike_service_status = _get_public_hotlike_service_status()
    hotlike_maint = bool(hotlike_service_status.get("is_maintenance"))
    hotlike_reason = str(hotlike_service_status.get("reason") or "").strip()

    speed_map = _get_mxh_recent_24h_speed_map_safe()

    # Chuẩn hóa tên gói, làm tròn giá sạch (chống IEEE-754) & áp dụng sale campaign
    def _apply_sale(s):
        s_copy = format_mxh_service_for_client(
            s, cfg=cfg, is_sale=is_sale, sale_pct=sale_pct, speed_map=speed_map
        )
        if s_copy.get("description"):
            s_copy["description"] = re.sub(
                r'color\s*:\s*(#ffffff|#fff|white|#1e293b|#000000|#000|black)',
                'color: inherit',
                str(s_copy["description"]),
                flags=re.IGNORECASE,
            )
        if _is_followhot_service_item(s_copy) and hotlike_maint:
            s_copy["is_maintenance"] = True
            s_copy["maintenance_reason"] = hotlike_reason
        return s_copy

    public_rows = {
        sid: _apply_sale(s) for sid, s in indexed.items()
        if _is_mxh_service_publicly_available(s, cfg=cfg)
        and (not s.get("is_maintenance", False) or _is_followhot_service_item(s))
    }
    # Featured is membership, not a second source of catalog names/price/bounds.
    # Emit each featured service once, using the same live row as the picker/quote.
    featured_out = []
    featured_seen = set()
    for f in featured if isinstance(featured, list) else []:
        sid = mxh_catalog_service_id(f)
        if sid in featured_seen or sid not in public_rows or not _is_mxh_service_publicly_available(f, cfg=cfg):
            continue
        featured_seen.add(sid)
        featured_out.append(dict(public_rows[sid]))
    services_out = list(public_rows.values())
    catalog_version = _get_public_catalog_version(cfg=cfg)

    payload = _sanitize_public_catalog_obj({
        "success": True,
        "catalog_version": catalog_version,
        "featured": featured_out,
        "services": services_out,
        "is_sale": is_sale,
        "sale_discount": sale_pct,
        "hotlike_service_status": hotlike_service_status,
        "mxh_speed_24h": speed_map,
    })
    if not force_fresh and load_config is _ORIGINAL_LOAD_CONFIG:
        ram_cache_set("public:mxh_services", payload, ttl=60.0)
    return jsonify(payload)

@app.route("/api/mxh/order", methods=["POST"])
def create_mxh_order():
    from routes.orders import _parse_gift_3d_options, _has_dangerous_url_scheme, _resolve_initial_start_count

    data = safe_json_dict(request)
    service_id = safe_str(data.get("service_id"), max_len=64)
    raw_link = safe_str(data.get("link"), max_len=1000)
    is_gift = bool(data.get("is_gift"))
    sender_name = safe_str(data.get("sender_name"), max_len=80)
    wish_message = safe_str(data.get("wish_message"), max_len=500)
    gift_3d_opts = _parse_gift_3d_options(data) if is_gift else {}
    comments = safe_str(data.get("comments"), max_len=4000)
    raw_zalo_input = data.get("zalo") if data.get("zalo") is not None else data.get("phone")
    zalo_for_guard = safe_str(raw_zalo_input, max_len=32)
    voucher_code = safe_str(data.get("voucher_code"), max_len=40).upper()
    idem_key = _extract_app_idempotency_key(data)

    cfg = load_config()
    from routes.orders import idempotency_fingerprint, stamp_order_replay_metadata, idempotency_replay_matches, idempotency_conflict_response
    replay_fingerprint = idempotency_fingerprint(data)
    idem_resp = _lookup_app_idempotent_order(idem_key, cfg, replay_fingerprint)
    if idem_resp is not None:
        return idem_resp

    client_ip, guard_err = _enforce_public_order_guards(
        data,
        "mxh",
        zalo=zalo_for_guard,
        check_rate=True,
        target="" if is_gift else raw_link,
    )
    if guard_err is not None:
        return guard_err
    ref_code = _extract_request_ref_code(data)

    services_enabled = get_services_enabled(cfg.get("services_enabled"))
    if services_enabled.get("mxh", True) is False:
        return jsonify({"success": False, "msg": "Dịch vụ Mạng Xã Hội hiện đang tạm ngưng nhận đơn."}), 503

    zalo, zalo_err = validate_required_vn_zalo(raw_zalo_input)
    if zalo_err:
        return jsonify(build_zalo_error_payload(zalo_err)), 400

    if "quantity" in data and data.get("quantity") not in (None, ""):
        ok_q, quantity, q_err = parse_strict_int_bounded(
            data.get("quantity"), min_v=1, max_v=10_000_000, label="Số lượng"
        )
        if not ok_q:
            return jsonify({"success": False, "msg": q_err}), 400
    else:
        quantity = 1000

    if is_gift and not raw_link:
        link = "GIFT_PENDING"
    else:
        if _has_dangerous_url_scheme(raw_link):
            return jsonify({"success": False, "msg": "Đường dẫn MXH không hợp lệ (chỉ chấp nhận http:// hoặc https://)."}), 400
        link = clean_mxh_link(raw_link)
        if not link or _has_dangerous_url_scheme(link):
            return jsonify({"success": False, "msg": "Vui lòng nhập Link hoặc Tên người dùng cần tăng tương tác."}), 400
        fw_err = _check_firewall_after_target_extract(client_ip, zalo, link, raw_link)
        if fw_err is not None:
            return fw_err

    from services.tangtim_client import canonical_mxh_services_by_id
    s_target = canonical_mxh_services_by_id(cfg).get(str(service_id))
    if not s_target:
        return jsonify({"success": False, "msg": "Dịch vụ mạng xã hội không tồn tại."}), 400
    if not _is_mxh_service_publicly_available(s_target, cfg=cfg):
        return jsonify({"success": False, "msg": "Gói dịch vụ mạng xã hội này hiện đang tạm đóng."}), 400
    if s_target.get("is_maintenance", False):
        return jsonify({"success": False, "is_maintenance": True, "msg": "Gói dịch vụ mạng xã hội này hiện đang bảo trì."}), 400

    from services.tangtim_client import is_mxh_service_tangtim_ready, resolve_tangtim_service_id

    if not _is_followhot_service_item(s_target) and not is_mxh_service_tangtim_ready(s_target, cfg=cfg):
        return jsonify({"success": False, "msg": "Gói dịch vụ MXH này chưa được gắn mã máy chủ đối tác hợp lệ, vui lòng chọn gói khác."}), 400
    resolved_tangtim_sid = resolve_tangtim_service_id(s_target, cfg=cfg)

    if not is_gift:
        plat_ok, plat_err = validate_mxh_link_platform(
            link,
            s_target,
            explicit_platform=safe_str(data.get("platform"), max_len=32),
        )
        if not plat_ok:
            return jsonify({"success": False, "msg": plat_err}), 400

    if _is_followhot_service_item(s_target) or "FOLLOWHOT" in str(service_id or "").upper():
        local_hotlike_status = _get_local_hotlike_maintenance_status(cfg)
        if local_hotlike_status:
            return jsonify({
                "success": False,
                "is_maintenance": True,
                "source": "admin",
                "msg": local_hotlike_status["reason"]
            }), 400
        try:
            followhot_status = get_autonanh_service_status("FOLLOWHOT", force_refresh=True)
        except Exception as exc:
            logger.warning("Cannot create MXH FOLLOWHOT order; AutoNhanh status check failed: %s", exc)
            return jsonify({
                "success": False,
                "msg": "Hiện chưa thể xác minh trạng thái dịch vụ Tăng Hot. Vui lòng thử lại sau."
            }), 503
        if followhot_status.get("is_maintenance"):
            raw_r = str(followhot_status.get("reason") or "").strip()
            reason = raw_r if (raw_r and not re.search(r"(?i)autonhanh|postlike|chungsuc|followhot", raw_r)) else ""
            message = reason or "Dịch vụ Tăng Hot hiện đang tạm bảo trì, vui lòng thử lại sau."
            return jsonify({
                "success": False,
                "is_maintenance": True,
                "source": "upstream",
                "msg": message
            }), 400

    min_q = int(s_target.get("min") or s_target.get("min_qty") or 10)
    max_q = int(s_target.get("max") or s_target.get("max_qty") or 1000000)

    if quantity < min_q or quantity > max_q:
        return jsonify({"success": False, "msg": f"Số lượng không hợp lệ (Tối thiểu: {min_q:,}, Tối đa: {max_q:,})."}), 400

    from services.partner_tiers import group_vip
    vip_info = group_vip(models.get_vip_discount(None, phone=zalo, uid=link), cfg, "mxh", phone=zalo)
    vip_pct = int(vip_info.get("discount_pct") or 0)
    mxh_pricing = compute_mxh_unit_and_total(
        s_target,
        cfg,
        quantity,
        vip_pct=vip_pct,
        sale_override=is_sale_active(),
    )
    unit_p = mxh_pricing["effective_unit_price"]
    if unit_p <= 0 or mxh_pricing["amount"] <= 0:
        return jsonify({"success": False, "msg": "Gói dịch vụ chưa được cấu hình giá hợp lệ."}), 400

    total_amount = int(mxh_pricing["amount"])
    cost_amount = int(mxh_pricing["cost_amount"])
    if total_amount > 500_000_000:
        return jsonify({"success": False, "msg": "Tổng giá trị đơn hàng vượt quá giới hạn cho phép."}), 400

    bal_ok, bal_msg = check_upstream_balance_guard(
        cfg,
        "tangtim",
        cost_amount,
        send_msg_fn=send_telegram_msg,
        context_label=f"MXH #{service_id} x{quantity}",
    )
    if not bal_ok:
        return jsonify({
            "ok": False,
            "success": False,
            "is_maintenance": True,
            "code": "UPSTREAM_MAINTENANCE",
            "msg": bal_msg,
        }), 503

    # Chống trùng đơn MXH qua truy vấn SQL mục tiêu (không gọi load_orders())
    if not is_gift and not voucher_code:
        existing_mxh = _find_strict_reusable_pending_order(
            service_type="mxh",
            zalo=zalo,
            package_id=str(service_id),
            target=link,
            quantity=quantity,
            amount=total_amount,
            min_remaining_sec=45,
        )
        if existing_mxh is not None:
            return _build_reused_public_order_json(existing_mxh, cfg)

    order_id = generate_order_id("TT")
    v_res = _apply_voucher_for_app_order(voucher_code, order_id, total_amount, [zalo, link])
    if not v_res.get("ok"):
        return jsonify({"success": False, "msg": v_res.get("error") or "Mã voucher không hợp lệ."}), 400
    total_amount = int(v_res["final_amount"])
    paid_by_voucher = bool(v_res.get("covers_full"))
    payment_info = _build_order_payment_details(cfg, order_id, total_amount) if total_amount > 0 else _build_zero_payment_details(cfg)
    qr_url = payment_info["qr_url"]
    bank_name = payment_info["bank_name"]
    acc_no = payment_info["account_number"]
    acc_name = payment_info["account_name"]
    pkg_name = clean_mxh_service_name(s_target.get("name")) or "Dịch vụ MXH"

    mxh_created = models.now_gmt7()
    mxh_expires = mxh_created + timedelta(minutes=15)
    mxh_created_str = mxh_created.strftime("%Y-%m-%d %H:%M:%S")
    resolved_start_count = (
        _resolve_initial_start_count(
            data,
            service_type="mxh",
            uid=link,
            service_key=str(service_id),
        )
        if not is_gift
        else None
    )
    order = {
        "order_id": order_id,
        "order_code": order_id,
        "service_type": "mxh",
        "service_id": service_id,
        "package_id": str(service_id),
        "tangtim_service_id": resolved_tangtim_sid,
        "package_name": pkg_name,
        "platform": s_target.get("platform", "other"),
        "link": link,
        "quantity": quantity,
        "unit_price": unit_p,
        "amount": total_amount,
        "amount_formatted": format_currency_vnd(total_amount),
        "cost_amount": cost_amount,
        "discount_pct": vip_pct,
        "vip_tier": vip_info.get("tier"),
        "comments": comments,
        "zalo": zalo,
        "status": "PAID" if paid_by_voucher else "PENDING",
        "content": order_id,
        "qr_url": qr_url,
        "bank_name": bank_name,
        "bank_number": payment_info["bank_number"],
        "bank_holder_name": payment_info["bank_holder_name"],
        "account_no": acc_no,
        "account_number": acc_no,
        "account_name": acc_name,
        "created_at": int(time.time()),
        "created_time": mxh_created_str,
        "paid_at": mxh_created_str if paid_by_voucher else None,
        "tangtim_status": None,
        "tangtim_order_id": None
    }
    if resolved_start_count is not None:
        order["start_count"] = resolved_start_count
    if v_res.get("applied"):
        order["voucher_code"] = v_res["voucher_code"]
        order["voucher_discount"] = v_res["voucher_discount"]
        order["voucher_initial_amount"] = v_res["voucher_initial_amount"]
        order["voucher_remaining_after"] = v_res["voucher_remaining_after"]
        order["paid_by_voucher"] = paid_by_voucher
    if is_gift:
        order["is_gift"] = True
        order["sender_name"] = sender_name
        order["wish_message"] = wish_message

    # Sync into Database (Single Source of Truth)
    gift_token = None
    from sqlalchemy.exc import IntegrityError
    db = models.SessionLocal()
    try:
        extra_payload = {"ip": client_ip, "comments": comments, "vip": vip_info}
        if resolved_tangtim_sid is not None:
            extra_payload["tangtim_service_id"] = resolved_tangtim_sid
        if resolved_start_count is not None:
            extra_payload["start_count"] = resolved_start_count
        if ref_code:
            extra_payload["ref_code"] = ref_code
        if is_gift:
            extra_payload.update({"is_gift": True, "sender_name": sender_name, "wish_message": wish_message})
        if v_res.get("applied"):
            extra_payload["voucher_code"] = v_res["voucher_code"]
            extra_payload["voucher_discount"] = v_res["voucher_discount"]
            extra_payload["voucher_initial_amount"] = v_res["voucher_initial_amount"]
            extra_payload["voucher_remaining_after"] = v_res["voucher_remaining_after"]
            if paid_by_voucher:
                extra_payload["paid_by_voucher"] = True
        order_kwargs = dict(
            order_id=order_id,
            service_type="mxh",
            package_id=str(service_id),
            package_name=pkg_name,
            amount=total_amount,
            amount_formatted=format_currency_vnd(total_amount),
            cost_amount=cost_amount,
            discount_pct=vip_pct,
            vip_tier=vip_info.get("tier"),
            status="PAID" if paid_by_voucher else "PENDING",
            partner_status=("GIFT_READY" if is_gift else "WAITING") if paid_by_voucher else "WAITING",
            link=link,
            target="GIFT_PENDING" if is_gift else link,
            quantity=quantity,
            remains=quantity,
            delivered=0,
            zalo=zalo,
            token=secrets.token_hex(16),
            qr_url=qr_url,
            idempotency_key=idem_key,
            extra_data=json.dumps(extra_payload),
            created_at=mxh_created,
            paid_at=mxh_created if paid_by_voucher else None,
            expires_at=mxh_expires,
        )
        if resolved_start_count is not None and hasattr(models.Order, "start_count"):
            order_kwargs["start_count"] = resolved_start_count
        if hasattr(models.Order, "ip_address"):
            order_kwargs["ip_address"] = client_ip
        db_order = models.Order(**order_kwargs)
        stamp_order_replay_metadata(db_order, replay_fingerprint if idem_key else None)
        db.add(db_order)
        db.commit()
        if is_gift:
            gift_token = models.create_gift_record(
                db,
                order_id,
                "mxh",
                quantity,
                sender_name,
                wish_message,
                package_name=pkg_name,
                card_theme=gift_3d_opts.get("card_theme", "birthday"),
                music_box_enabled=gift_3d_opts.get("music_box_enabled", True),
                riddle_question=gift_3d_opts.get("riddle_question", ""),
                riddle_answer_hash=gift_3d_opts.get("riddle_answer_hash", ""),
                unlock_at=gift_3d_opts.get("unlock_at"),
            )
            if gift_token:
                _attach_gift_3d_metadata(order, None, gift_token, gift_3d_opts)
    except IntegrityError:
        db.rollback()
        if v_res.get("applied"):
            try:
                models.release_refund_voucher_for_order(None, order_id)
            except Exception:
                pass
        existing_race = (
            db.query(models.Order).filter(models.Order.idempotency_key == idem_key).first()
            if idem_key
            else None
        )
        if existing_race is not None:
            return _build_reused_public_order_json(existing_race, cfg) if idempotency_replay_matches(existing_race, replay_fingerprint) else idempotency_conflict_response()
        return jsonify({"success": False, "msg": "Không thể tạo đơn hàng do xung đột dữ liệu, vui lòng thử lại."}), 409
    except Exception as exc:
        db.rollback()
        if v_res.get("applied"):
            try:
                models.release_refund_voucher_for_order(None, order_id)
            except Exception:
                pass
        logger.exception("MXH DB save failed for %s: %s", order_id, exc)
        return jsonify({"success": False, "msg": "Không thể lưu đơn hàng, vui lòng thử lại."}), 500
    finally:
        db.close()

    invalidate_runtime_caches()
    if paid_by_voucher:
        _fulfill_paid_voucher_order("mxh", order, order_id, is_gift)

    mxh_exp_ms = models.dt_to_unix_ms(mxh_expires)
    mxh_srv_ms = int(time.time() * 1000)
    order["expires_at"] = mxh_exp_ms
    order["expires_at_ms"] = mxh_exp_ms
    order["server_time"] = mxh_srv_ms
    notify_new_order(order)
    resp_payload = {
        "success": True,
        "order_id": order_id,
        "order_code": order_id,
        "status": order["status"],
        "expires_at": mxh_exp_ms,
        "expires_at_ms": mxh_exp_ms,
        "server_time": mxh_srv_ms,
        "server_time_ms": mxh_srv_ms,
        "content": order_id,
        "amount": order.get("amount"),
        "amount_formatted": order.get("amount_formatted"),
        "discount_pct": vip_pct,
        "vip_tier": vip_info.get("tier"),
        "vip": vip_info,
        "qr_url": order.get("qr_url"),
        "bank_name": order.get("bank_name"),
        "bank_number": order.get("bank_number"),
        "bank_holder_name": order.get("bank_holder_name"),
        "account_no": order.get("account_number"),
        "account_name": order.get("account_name"),
        "order": _sanitize_public_order_response(order)
    }
    if resolved_start_count is not None:
        resp_payload["start_count"] = resolved_start_count
    if v_res.get("applied"):
        resp_payload["voucher_code"] = v_res["voucher_code"]
        resp_payload["voucher_discount"] = v_res["voucher_discount"]
        resp_payload["voucher_initial_amount"] = v_res["voucher_initial_amount"]
        resp_payload["voucher_remaining_after"] = v_res["voucher_remaining_after"]
        if paid_by_voucher:
            resp_payload["paid_by_voucher"] = True
    if gift_token:
        _attach_gift_3d_metadata(resp_payload.get("order"), resp_payload, gift_token, gift_3d_opts)
    return jsonify(resp_payload)

# ==========================================
# CHỢ PREMIUM ROUTES (YOUTUBE, SPOTIFY, NETFLIX)
# ==========================================
_ORIGINAL_LOAD_CONFIG = load_config

def _persist_premium_state_to_db(market_enabled=None, premium_services=None):
    persist_services = isinstance(premium_services, dict) and (load_config is _ORIGINAL_LOAD_CONFIG)
    if market_enabled is None and not persist_services:
        return False
    was_premium_maint = False
    reopened_premium = False
    db = models.SessionLocal()
    try:
        if market_enabled is not None:
            is_active = bool(market_enabled)
            svc_row = db.query(models.ServiceConfig).filter_by(service_key="premium").first()
            if svc_row is not None:
                was_premium_maint = (not bool(svc_row.is_active)) or (
                    str(getattr(svc_row, "status_state", "") or "").strip().upper() == "MAINTENANCE"
                )
            else:
                svc_row = models.ServiceConfig(service_key="premium")
                db.add(svc_row)
            svc_row.is_active = is_active
            svc_row.status_state = "OPERATIONAL" if is_active else "MAINTENANCE"
            svc_row.maintenance_msg = (
                "Hoạt động bình thường"
                if is_active
                else "Chợ Dịch Vụ Premium hiện đang tạm bảo trì."
            )
            svc_row.reopen_at = None
            reopened_premium = was_premium_maint and is_active

        if persist_services:
            payload = json.dumps(premium_services, ensure_ascii=False)
            cfg_row = db.query(models.AppConfig).filter_by(key="premium_services").first()
            if not cfg_row:
                cfg_row = models.AppConfig(key="premium_services", value=payload)
                db.add(cfg_row)
            else:
                cfg_row.value = payload

        db.commit()
        invalidate_runtime_caches()
    except Exception as e:
        db.rollback()
        logger.warning("Failed to persist premium state to DB: %s", e)
        return False
    finally:
        db.close()

    try:
        from services.tg_shop_stock_service import sync_premium_catalog_to_stock_vault

        sync_premium_catalog_to_stock_vault(
            premium_services=premium_services if isinstance(premium_services, dict) else None,
            market_enabled=market_enabled,
            force=True,
        )
    except Exception as exc:
        logger.warning("sync_premium_catalog_to_stock_vault failed safely: %s", exc)

    if reopened_premium:
        try:
            from services.telegram_customer_service import notify_maintenance_reopen_for_service

            notify_maintenance_reopen_for_service("premium", "Chợ Dịch Vụ Premium")
        except Exception as exc:
            logger.warning("notify_maintenance_reopen_for_service failed safely for premium: %s", exc)
    return reopened_premium


def _load_premium_services_from_db(fallback_services=None) -> dict:
    fallback = dict(fallback_services) if isinstance(fallback_services, dict) else {}
    if load_config is not _ORIGINAL_LOAD_CONFIG:
        return fallback
    db = models.SessionLocal()
    try:
        cfg_row = db.query(models.AppConfig).filter_by(key="premium_services").first()
        if cfg_row and cfg_row.value:
            parsed = json.loads(cfg_row.value)
            if isinstance(parsed, dict):
                return parsed
    except Exception as e:
        try:
            db.rollback()
        except Exception:
            pass
        logger.warning("Failed to load premium services from DB: %s", e)
    finally:
        db.close()
    return fallback


@app.route("/api/premium/services")
def get_premium_services():
    force_fresh = _has_nocache_query()
    if not force_fresh and load_config is _ORIGINAL_LOAD_CONFIG:
        cached = ram_cache_get("public:premium_services")
        if cached is not None:
            return jsonify(cached)

    cfg = load_config()
    services_enabled = get_services_enabled(cfg.get("services_enabled"))
    market_enabled = services_enabled.get("premium", True)
    raw_premium = _load_premium_services_from_db(cfg.get("premium_services", {}))
    services = _sanitize_public_catalog_obj(raw_premium)
    catalog_version = _get_public_catalog_version(
        cfg=cfg,
        services_enabled=services_enabled,
        premium_services=raw_premium,
    )
    stock_vault_info = {"by_premium_key": {}, "products": []}
    try:
        from services.revenue_automation import get_public_stock_availability
        stock_vault_info = get_public_stock_availability()
    except Exception:
        pass
    payload = {
        "success": True,
        "catalog_version": catalog_version,
        "market_enabled": market_enabled,
        "enabled": market_enabled,
        "services": services,
        "stock_vault": stock_vault_info,
    }
    if not force_fresh and load_config is _ORIGINAL_LOAD_CONFIG:
        ram_cache_set("public:premium_services", payload, ttl=60.0)
    res = jsonify(payload)
    if force_fresh:
        res.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    return res

@app.route("/api/premium/order", methods=["POST"])
def create_premium_order():
    data = safe_json_dict(request)
    platform = safe_str(data.get("platform"), max_len=64).lower()
    pkg_id = safe_str(data.get("package_id"), max_len=64)
    target = safe_str(data.get("target") or data.get("email") or data.get("account"), max_len=256)
    raw_zalo_input = data.get("zalo") if data.get("zalo") is not None else data.get("phone")
    zalo_for_guard = safe_str(raw_zalo_input, max_len=32)
    note = safe_str(data.get("note"), max_len=500)
    voucher_code = safe_str(data.get("voucher_code"), max_len=40).upper()
    idem_key = _extract_app_idempotency_key(data)

    cfg = load_config()
    from routes.orders import idempotency_fingerprint, stamp_order_replay_metadata, idempotency_replay_matches, idempotency_conflict_response
    replay_fingerprint = idempotency_fingerprint(data)
    idem_resp = _lookup_app_idempotent_order(idem_key, cfg, replay_fingerprint)
    if idem_resp is not None:
        return idem_resp

    client_ip, guard_err = _enforce_public_order_guards(
        data,
        "premium",
        zalo=zalo_for_guard,
        check_rate=True,
        target=target,
    )
    if guard_err is not None:
        return guard_err
    ref_code = _extract_request_ref_code(data)

    services_enabled = get_services_enabled(cfg.get("services_enabled"))
    if not services_enabled.get("premium", True):
        return jsonify({"success": False, "msg": "Chợ Dịch Vụ Premium hiện đang tạm đóng để bảo trì."}), 400

    zalo, zalo_err = validate_required_vn_zalo(raw_zalo_input)
    if zalo_err:
        return jsonify(build_zalo_error_payload(zalo_err)), 400

    prem_services = _load_premium_services_from_db(cfg.get("premium_services", {}))
    if not platform or platform not in prem_services:
        return jsonify({"success": False, "msg": "Dịch vụ Premium không hợp lệ hoặc không tồn tại."}), 400

    plat_info = prem_services.get(platform, {})
    if not plat_info.get("active", True):
        return jsonify({"success": False, "msg": f"Dịch vụ {plat_info.get('name', platform)} hiện đang tạm ngưng phục vụ."}), 400

    pkgs = plat_info.get("packages", {})
    if not pkg_id or pkg_id not in pkgs:
        return jsonify({"success": False, "msg": "Gói đăng ký không tồn tại hoặc chưa chọn gói."}), 400

    pkg = pkgs[pkg_id]
    if not pkg.get("active", True):
        return jsonify({"success": False, "msg": f"Gói {pkg.get('name', pkg_id)} hiện đang tạm hết."}), 400

    from routes.orders import _assert_premium_stock
    try:
        _assert_premium_stock(platform, pkg_id)
    except ValueError as exc:
        return jsonify({"success": False, "code": "PREMIUM_STOCK_UNAVAILABLE", "msg": str(exc)}), 409
    except Exception:
        logger.exception("Premium stock availability unavailable")
        return jsonify({"success": False, "msg": "Chưa kiểm tra được tồn kho. Vui lòng thử lại."}), 503

    if not target:
        input_label = plat_info.get("input_label") or "Tài khoản / Email"
        return jsonify({"success": False, "msg": f"Vui lòng nhập {input_label}."}), 400

    from validation import validate_premium_target
    target_error = validate_premium_target(target, platform, plat_info)
    if target_error:
        return jsonify({"success": False, "msg": target_error}), 400

    fw_err = _check_firewall_after_target_extract(client_ip, zalo, target)
    if fw_err is not None:
        return fw_err

    amount = safe_amount(pkg.get("price"), min_v=0, max_v=500_000_000, default=0)
    if amount <= 0:
        return jsonify({"success": False, "msg": "Giá gói không hợp lệ."}), 400

    from services.partner_tiers import group_vip, enabled, premium_cost, protect_price
    vip_info = group_vip(models.get_vip_discount(None, phone=zalo, uid=target), cfg, "premium", phone=zalo)
    vip_pct = int(vip_info.get("discount_pct") or 0)
    quoted_cost = premium_cost(platform, pkg_id, pkg) if enabled(cfg) else None
    if enabled(cfg):
        quote = protect_price(amount, vip_pct, quoted_cost)
        amount = max(1000, quote["amount"])
        vip_pct = quote["discount_pct"]
    else:
        amount = apply_vip_discount_vnd(amount, vip_pct, min_amount=1000, round_step=1000)

    pkg_name = pkg.get("name", f"Gói {platform.title()}")
    duration = pkg.get("duration", "1 Tháng")
    plat_name = plat_info.get("name", platform.title())

    # Chống trùng đơn Chợ Premium qua truy vấn SQL mục tiêu (không gọi load_orders())
    if not voucher_code:
        existing_pr = _find_strict_reusable_pending_order(
            service_type="premium",
            zalo=zalo,
            package_id=pkg_id,
            target=target,
            quantity=None,
            amount=amount,
            platform=platform,
            min_remaining_sec=45,
        )
        if existing_pr is not None:
            return _build_reused_public_order_json(existing_pr, cfg)

    order_id = generate_order_id("PR")
    v_res = _apply_voucher_for_app_order(voucher_code, order_id, amount, [zalo, target])
    if not v_res.get("ok"):
        return jsonify({"success": False, "msg": v_res.get("error") or "Mã voucher không hợp lệ."}), 400
    amount = int(v_res["final_amount"])
    paid_by_voucher = bool(v_res.get("covers_full"))
    payment_info = _build_order_payment_details(cfg, order_id, amount) if amount > 0 else _build_zero_payment_details(cfg)
    qr_url = payment_info["qr_url"]
    bank_name = payment_info["bank_name"]
    acc_no = payment_info["account_number"]
    acc_name = payment_info["account_name"]

    pr_created = models.now_gmt7()
    pr_expires = pr_created + timedelta(minutes=15)
    pr_created_str = pr_created.strftime("%Y-%m-%d %H:%M:%S")
    pr_exp_ms = models.dt_to_unix_ms(pr_expires)
    pr_srv_ms = int(time.time() * 1000)

    order = {
        "order_id": order_id,
        "order_code": order_id,
        "service_type": "premium",
        "platform": platform,
        "platform_name": plat_name,
        "package_id": pkg_id,
        "package_name": pkg_name,
        "duration": duration,
        "package_desc": str(pkg.get("desc", "")).strip(),
        "target": target,
        "zalo": zalo,
        "note": note,
        "quantity": 1,
        "amount": amount,
        "amount_formatted": format_currency_vnd(amount),
        "discount_pct": vip_pct,
        "vip_tier": vip_info.get("tier"),
        "status": "PAID" if paid_by_voucher else "PENDING",
        "content": order_id,
        "qr_url": qr_url,
        "bank_name": bank_name,
        "bank_number": payment_info["bank_number"],
        "bank_holder_name": payment_info["bank_holder_name"],
        "account_no": acc_no,
        "account_number": acc_no,
        "account_name": acc_name,
        "created_at": int(time.time()),
        "created_time": pr_created_str,
        "paid_at": pr_created_str if paid_by_voucher else None,
        "expires_at": pr_exp_ms,
        "expires_at_ms": pr_exp_ms,
        "server_time": pr_srv_ms,
        "delivery_info": None
    }
    if v_res.get("applied"):
        order["voucher_code"] = v_res["voucher_code"]
        order["voucher_discount"] = v_res["voucher_discount"]
        order["voucher_initial_amount"] = v_res["voucher_initial_amount"]
        order["voucher_remaining_after"] = v_res["voucher_remaining_after"]
        order["paid_by_voucher"] = paid_by_voucher

    # Sync directly into Database (Single Source of Truth)
    from sqlalchemy.exc import IntegrityError
    db = models.SessionLocal()
    try:
        extra_payload = {
            "ip": client_ip,
            "platform": platform,
            "platform_name": plat_name,
            "duration": duration,
            "note": note,
        }
        if ref_code:
            extra_payload["ref_code"] = ref_code
        if v_res.get("applied"):
            extra_payload["voucher_code"] = v_res["voucher_code"]
            extra_payload["voucher_discount"] = v_res["voucher_discount"]
            extra_payload["voucher_initial_amount"] = v_res["voucher_initial_amount"]
            extra_payload["voucher_remaining_after"] = v_res["voucher_remaining_after"]
            if paid_by_voucher:
                extra_payload["paid_by_voucher"] = True
        order_kwargs = dict(
            order_id=order_id,
            service_type="premium",
            package_id=pkg_id,
            package_type=platform,
            package_name=f"{plat_name} - {pkg_name}",
            quantity=1,
            amount=amount,
            amount_formatted=format_currency_vnd(amount),
            status="PAID" if paid_by_voucher else "PENDING",
            partner_status="WAITING",
            zalo=zalo,
            target=target,
            token=secrets.token_hex(16),
            qr_url=qr_url,
            idempotency_key=idem_key,
            cost_amount=int(quoted_cost) if quoted_cost is not None else safe_amount(pkg.get("cost_price") or pkg.get("provider_cost"), default=0),
            discount_pct=vip_pct,
            vip_tier=vip_info.get("tier"),
            extra_data=json.dumps(extra_payload),
            created_at=pr_created,
            paid_at=pr_created if paid_by_voucher else None,
            expires_at=pr_expires,
        )
        if hasattr(models.Order, "ip_address"):
            order_kwargs["ip_address"] = client_ip
        db_order = models.Order(**order_kwargs)
        stamp_order_replay_metadata(db_order, replay_fingerprint if idem_key else None)
        db.add(db_order)
        db.commit()
    except IntegrityError:
        db.rollback()
        if v_res.get("applied"):
            try:
                models.release_refund_voucher_for_order(None, order_id)
            except Exception:
                pass
        existing_race = (
            db.query(models.Order).filter(models.Order.idempotency_key == idem_key).first()
            if idem_key
            else None
        )
        if existing_race is not None:
            return _build_reused_public_order_json(existing_race, cfg) if idempotency_replay_matches(existing_race, replay_fingerprint) else idempotency_conflict_response()
        return jsonify({"success": False, "msg": "Không thể tạo đơn hàng do xung đột dữ liệu, vui lòng thử lại."}), 409
    except Exception as exc:
        db.rollback()
        if v_res.get("applied"):
            try:
                models.release_refund_voucher_for_order(None, order_id)
            except Exception:
                pass
        logger.exception("Premium DB save failed for %s: %s", order_id, exc)
        return jsonify({"success": False, "msg": "Không thể lưu đơn hàng, vui lòng thử lại."}), 500
    finally:
        db.close()

    invalidate_runtime_caches()
    if paid_by_voucher:
        _fulfill_paid_voucher_order("premium", order, order_id, False)

    notify_new_order(order)
    resp_payload = {
        "success": True,
        "order_id": order_id,
        "order_code": order_id,
        "status": order["status"],
        "expires_at": pr_exp_ms,
        "expires_at_ms": pr_exp_ms,
        "server_time": pr_srv_ms,
        "server_time_ms": pr_srv_ms,
        "content": order_id,
        "amount": order.get("amount"),
        "amount_formatted": order.get("amount_formatted"),
        "qr_url": order.get("qr_url"),
        "bank_name": order.get("bank_name"),
        "bank_number": order.get("bank_number"),
        "bank_holder_name": order.get("bank_holder_name"),
        "account_no": order.get("account_number"),
        "account_name": order.get("account_name"),
        "discount_pct": vip_pct,
        "vip_tier": vip_info.get("tier"),
        "order": _sanitize_public_order_response(order)
    }
    if v_res.get("applied"):
        resp_payload["voucher_code"] = v_res["voucher_code"]
        resp_payload["voucher_discount"] = v_res["voucher_discount"]
        resp_payload["voucher_initial_amount"] = v_res["voucher_initial_amount"]
        resp_payload["voucher_remaining_after"] = v_res["voucher_remaining_after"]
        if paid_by_voucher:
            resp_payload["paid_by_voucher"] = True
    return jsonify(resp_payload)


# Payment, webhook, lookup & cron routes are registered via routes/orders.py and routes/payments.py blueprints.

# ==========================================
# TELEGRAM ADMIN WEBHOOK & INTERACTIVE TOOL
# ==========================================
def get_telegram_admin_menu():
    msg = (
        "👑 <b>BẢNG ĐIỀU KHIỂN DTH ADMIN TOOL</b> 🚀\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "<i>Điều khiển toàn bộ hệ thống qua Telegram 24/7</i>\n\n"
        "⚡ <b>CÁC LỆNH QUẢN TRỊ VIÊN:</b>\n"
        "• <code>/duyet &lt;mã&gt;</code> : Duyệt tiền & đẩy sang web mẹ\n"
        "• <code>/day &lt;mã&gt;</code> : Ép đẩy lại đơn sang web mẹ\n"
        "• <code>/sua &lt;mã&gt; &lt;link/mã&gt;</code> : Sửa mã/link & đẩy ngay\n"
        "• <code>/xoa &lt;mã&gt;</code> : <b>Xóa vĩnh viễn đơn hàng</b>\n"
        "• <code>/hoanthanh &lt;mã&gt;</code> : Đánh dấu hoàn thành\n"
        "• <code>/huy &lt;mã&gt;</code> : Hủy đơn hàng\n"
        "• <code>/bank</code> : Quét ZaloPay & ngân hàng tức thì\n"
        "• <code>/check</code> : Kiểm tra tiến độ 2 web mẹ\n"
        "• <code>/stats</code> : Báo cáo doanh thu & số dư\n"
        "• <code>/orders</code> : Xem danh sách đơn đang chờ\n"
        "• <code>/popup &lt;nội dung&gt;</code> : Đổi thông báo & BẬT popup web\n"
        "• <code>/popup_on</code> / <code>/popup_off</code> : Bật / Tắt popup\n"
        "• <code>/popup_clear</code> : Xóa sạch nội dung popup\n"
        "• <code>/popup_status</code> : Xem trạng thái popup web\n"
        "• <code>/broadcast</code> : Trung tâm gửi thông báo khách hàng\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "👇 <i>Hoặc bấm nút phím tắt bên dưới:</i>"
    )
    kb = {
        "inline_keyboard": [
            [
                {"text": "📋 Tất Cả Đơn", "callback_data": "btn:orders"},
                {"text": "⚠️ Đơn Cần Sửa", "callback_data": "btn:orders_err"}
            ],
            [
                {"text": "🎮 Chung Sức", "callback_data": "btn:orders_cs"},
                {"text": "💛 Locket", "callback_data": "btn:orders_lk"},
                {"text": "🚀 MXH", "callback_data": "btn:orders_mxh"}
            ],
            [
                {"text": "🏦 Quét Bank Ngay", "callback_data": "btn:bank"},
                {"text": "🔄 Check Web Mẹ", "callback_data": "btn:check"}
            ],
            [
                {"text": "📊 Báo Cáo Doanh Thu", "callback_data": "btn:stats"},
                {"text": "📢 Quản Lý Popup", "callback_data": "btn:popup_status"}
            ],
            [
                {"text": "📢 Thông Báo Khách", "callback_data": "bc:menu"}
            ]
        ]
    }
    return msg, kb

def handle_admin_stats_menu():
    orders = load_orders()
    cfg = load_config()
    total = len(orders)
    completed = len([o for o in orders.values() if o.get("status") == "COMPLETED"])
    processing = len([o for o in orders.values() if o.get("status") == "PROCESSING"])
    pending = len([o for o in orders.values() if o.get("status") == "PENDING"])

    total_rev = sum(int(o.get("amount", 0) or 0) for o in orders.values() if o.get("status") in ("COMPLETED", "PAID", "PROCESSING"))
    today_str = models.now_gmt7().strftime("%Y-%m-%d")
    today_rev = sum(int(o.get("amount", 0) or 0) for o in orders.values() if (o.get("paid_at") or "").startswith(today_str) or (o.get("created_time") or "").startswith(today_str))

    an_bal = "Đang kiểm tra..."
    an_tok = cfg.get("autonhanh", {}).get("token")
    if an_tok:
        bal, _ = autonhanh_fetch_balance(an_tok)
        if bal is not None:
            an_bal = f"{bal:,} Xu"

    tt_bal = "Đang kiểm tra..."
    tt_cfg_stat = cfg.get("tangtim", {}) if isinstance(cfg, dict) else {}
    from services.partner_http import clean_secret_value, normalize_mxh_api_url, safe_partner_request

    tt_key = clean_secret_value(tt_cfg_stat.get("api_key") or os.environ.get("TANGTIM_API_KEY") or "")
    tt_url = normalize_mxh_api_url(tt_cfg_stat.get("api_url"), "https://tangtim.vn/api/v2")
    if tt_key and tt_url:
        try:
            ok_s, r, d, _ = safe_partner_request(
                "POST",
                tt_url,
                partner_name="MXH",
                read_only=True,
                secret_values=(tt_key,),
                requests_mod=requests,
                http_fn=pooled_post,
                form_encoded=True,
                data={"key": tt_key, "action": "balance"},
                timeout=6,
            )
            if ok_s and getattr(r, "status_code", 0) == 200 and isinstance(d, dict) and "balance" in d:
                b_usd = float(d["balance"])
                usd_r = float(tt_cfg_stat.get("usd_rate") or 25500)
                b_vnd = int(round(b_usd * usd_r))
                tt_bal = f"{b_usd:.2f}$ (~{format_currency_vnd(b_vnd)})"
        except Exception:
            pass

    import html as _html
    msg = (
        "📊 <b>BÁO CÁO TOÀN DIỆN HỆ THỐNG DTH</b>\n"
        f"⏰ <i>Cập nhật: {models.now_gmt7().strftime('%H:%M:%S %d/%m/%Y')}</i>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        f"📦 <b>Tổng đơn:</b> {total} đơn\n"
        f"✅ <b>Đã hoàn thành:</b> {completed} đơn\n"
        f"⚙️ <b>Đang xử lý:</b> {processing} đơn\n"
        f"⏳ <b>Chờ thanh toán:</b> {pending} đơn\n\n"
        f"💰 <b>Tổng doanh thu:</b> {_html.escape(str(format_currency_vnd(total_rev)))}\n"
        f"📈 <b>Doanh thu hôm nay:</b> {_html.escape(str(format_currency_vnd(today_rev)))}\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "💳 <b>SỐ DƯ WEB MẸ (ĐỐI TÁC):</b>\n"
        f"• AutoNhanh (Chung Sức): <b>{_html.escape(str(an_bal))}</b>\n"
        f"• TangTim (Mạng Xã Hội): <b>{_html.escape(str(tt_bal))}</b>\n"
        "━━━━━━━━━━━━━━━━━━"
    )
    kb = {
        "inline_keyboard": [
            [
                {"text": "🔄 Cập Nhật Lại", "callback_data": "btn:stats"},
                {"text": "📋 Xem Đơn Chờ", "callback_data": "btn:orders"}
            ],
            [
                {"text": "🏦 Quét Bank", "callback_data": "btn:bank"},
                {"text": "🔍 Check 2 Web Mẹ", "callback_data": "btn:check"}
            ]
        ]
    }
    return msg, kb

def handle_admin_list_orders(service_filter="all"):
    orders = load_orders()
    active = list(orders.values())

    if service_filter == "cs":
        active = [o for o in active if classify_order_service_type(o) == "chungsuc"]
    elif service_filter == "lk":
        active = [o for o in active if is_locket_order_classification(o)]
    elif service_filter == "mxh":
        active = [o for o in active if classify_order_service_type(o) == "mxh"]
    elif service_filter == "err":
        active = [o for o in active if classify_order_error(o)[0]]
    else:
        active = [o for o in active if o.get("status") in ("PENDING", "PROCESSING", "PAID")]

    active.sort(key=lambda x: parse_ts_seconds(x.get("created_at")), reverse=True)

    filter_title = {
        "all": "ĐƠN ĐANG CHỜ / ĐANG CHẠY",
        "cs": "ĐƠN CHUNG SỨC LIÊN QUÂN",
        "lk": "ĐƠN LOCKET GOLD",
        "mxh": "ĐƠN MẠNG XÃ HỘI",
        "err": "ĐƠN CẦN SỬA LINK / MÃ"
    }.get(service_filter, "ĐƠN HÀNG")

    if not active:
        msg = f"🎉 <b>KHÔNG CÓ {filter_title}!</b>\nTất cả đơn hàng đều đã được xử lý xong."
        kb = {
            "inline_keyboard": [
                [
                    {"text": "📋 Xem Tất Cả Đơn", "callback_data": "btn:orders"},
                    {"text": "📊 Xem Thống Kê", "callback_data": "btn:stats"}
                ]
            ]
        }
        return msg, kb

    msg_lines = [f"📋 <b>DANH SÁCH {filter_title}:</b>\n━━━━━━━━━━━━━━━━━━"]
    kb_rows = []

    import html as _html
    for o in active[:5]:
        oid = o.get("order_id")
        st = o.get("status")
        amt = o.get("amount_formatted") or format_currency_vnd(o.get("amount", 0))
        pname = o.get("package_name") or o.get("service_type") or "Dịch vụ"
        code_or_link = o.get("code") or o.get("link") or o.get("username") or ""
        if len(code_or_link) > 28:
            code_or_link = code_or_link[:25] + "..."

        st_icon = "⏳" if st == "PENDING" else ("⚙️" if st == "PROCESSING" else ("✅" if st == "COMPLETED" else "⚠️"))
        msg_lines.append(
            f"{st_icon} <b>#{_html.escape(str(oid or ''))}</b> | {_html.escape(str(pname))}\n"
            f"• Giá: <b>{_html.escape(str(amt))}</b> [{_html.escape(str(st or ''))}] | Target: <code>{_html.escape(str(code_or_link))}</code>"
        )

        order_btns = []
        from services.telegram_bot import safe_callback_data as _safe_cb_app
        if st in ("PENDING", "PAID"):
            order_btns.append({"text": f"✅ Duyệt #{oid}", "callback_data": _safe_cb_app("btn:duyet:", oid)})
        order_btns.append({"text": f"🚀 Đẩy #{oid}", "callback_data": _safe_cb_app("btn:day:", oid)})
        order_btns.append({"text": f"🗑️ Xóa #{oid}", "callback_data": _safe_cb_app("btn:xoa:", oid)})
        kb_rows.append(order_btns)

    kb_rows.append([
        {"text": "🎮 Chung Sức", "callback_data": "btn:orders_cs"},
        {"text": "💛 Locket", "callback_data": "btn:orders_lk"},
        {"text": "🚀 MXH", "callback_data": "btn:orders_mxh"}
    ])
    kb_rows.append([
        {"text": "🏦 Quét Bank", "callback_data": "btn:bank"},
        {"text": "🔄 Check Web Mẹ", "callback_data": "btn:check"},
        {"text": "📊 Thống Kê", "callback_data": "btn:stats"}
    ])

    return "\n".join(msg_lines), {"inline_keyboard": kb_rows}

def handle_admin_duyet_command(oid):
    import html as _html
    oid = str(oid or "").strip().upper()
    oid_safe = _html.escape(oid)
    from routes.admin import approve_admin_order_in_db
    payload, status_code = approve_admin_order_in_db(oid)
    if status_code != 404:
        if status_code >= 400 or not payload.get("ok"):
            err_msg = _html.escape(str(payload.get("error") or payload.get("msg") or f"Không thể duyệt đơn #{oid}."))
            return f"❌ {err_msg}"
        ord_data = payload.get("order") or {}
        svc_safe = _html.escape(str(ord_data.get("package_name") or ord_data.get("service_type") or "Dịch vụ"))
        st_safe = _html.escape(str(ord_data.get("status") or "COMPLETED"))
        msg_safe = _html.escape(str(payload.get("msg") or "Đã duyệt thành công"))
        return (
            f"✅ <b>[ĐÃ DUYỆT ĐƠN #{oid_safe}]</b>\n"
            f"• Dịch vụ: {svc_safe}\n"
            f"• Trạng thái: <b>{st_safe}</b>\n"
            f"• Kết quả: <b>{msg_safe}</b>"
        )
    orders = load_orders()
    if oid not in orders:
        return f"❌ Không tìm thấy đơn <b>#{oid_safe}</b> trong hệ thống."
    order = orders[oid]
    order["status"] = "PAID"
    order["paid_at"] = f"{models.now_gmt7().strftime('%Y-%m-%d %H:%M:%S')} (Duyệt qua Telegram)"

    stype = classify_order_service_type(order, oid) or "mxh"
    push_msg = ""
    if stype == "chungsuc":
        ok, res = autonhanh_process_order(order, force=True)
        push_msg = f"Đã đẩy AutoNhanh (Batch: {order.get('autonhanh_batch_id')})" if ok else f"Lỗi AutoNhanh: {res}"
    elif stype == "locket":
        _complete_locket_dict_in_place(order, oid)
        order["telegram_gold_notified"] = True
        push_msg = "Đã cấp cấu hình DNS/Module Locket Gold VIP!"
    elif stype == "premium":
        order["status"] = "COMPLETED"
        push_msg = "Đã duyệt hoàn tất đơn Chợ Premium!"
    else:
        ok, res = tangtim_process_order(order)
        push_msg = f"Đã đẩy TangTim (Order ID: {order.get('tangtim_order_id')})" if ok else f"Lỗi TangTim: {res}"

    save_orders(orders)
    return (
        f"✅ <b>[ĐÃ DUYỆT ĐƠN #{oid_safe}]</b>\n"
        f"• Dịch vụ: {_html.escape(str(order.get('package_name') or ''))}\n"
        f"• Số tiền: {_html.escape(str(order.get('amount_formatted') or ''))}\n"
        f"• Trạng thái: <b>{_html.escape(str(order.get('status') or ''))}</b>\n"
        f"• Kết quả đẩy: <b>{_html.escape(push_msg)}</b>"
    )

def handle_admin_update_target(oid, new_val):
    import html as _html
    oid = str(oid or "").strip().upper()
    db = models.SessionLocal()
    try:
        db_order = db.query(models.Order).filter_by(order_id=oid).first()
        if db_order:
            stype = classify_order_service_type(db_order, oid)
            old_val = db_order.code or db_order.link or db_order.uid or db_order.username or db_order.target or ""
            if stype == "chungsuc":
                clean_code = extract_invite_code(new_val)
                if not clean_code or len(clean_code) < 4:
                    return f"❌ Mã mời Liên Quân không hợp lệ (nhập: <code>{_html.escape(str(new_val))}</code>)."
                db_order.code = clean_code
                db_order.raw_code = str(new_val)
                db_order.target = clean_code
                db_order.set_extra("code", clean_code)
                db_order.set_extra("raw_code", str(new_val))
                db_order.set_extra("needs_customer_update", False)
                db_order.set_extra("error_msg", None)
                db_order.updated_at = models.now_gmt7()
                db.commit()
                invalidate_runtime_caches()
                return (
                    f"🔄 <b>[ĐÃ CẬP NHẬT MÃ LIÊN QUÂN #{_html.escape(oid)}]</b>\n"
                    f"• Mã cũ: <code>{_html.escape(str(old_val))}</code>\n"
                    f"• Mã mới: <code>{_html.escape(clean_code)}</code>"
                )
            elif stype == "mxh":
                new_link = str(new_val or "").strip()
                if not (new_link.startswith("http://") or new_link.startswith("https://")):
                    return "❌ Link MXH phải bắt đầu bằng http:// hoặc https://"
                db_order.link = new_link
                db_order.target = new_link
                db_order.set_extra("link", new_link)
                db_order.set_extra("needs_customer_update", False)
                db_order.set_extra("error_msg", None)
                db_order.updated_at = models.now_gmt7()
                db.commit()
                invalidate_runtime_caches()
                return (
                    f"🔄 <b>[ĐÃ CẬP NHẬT LINK MXH #{_html.escape(oid)}]</b>\n"
                    f"• Link cũ: <code>{_html.escape(str(old_val))}</code>\n"
                    f"• Link mới: <code>{_html.escape(new_link)}</code>"
                )
            else:
                clean_target = str(new_val or "").strip()
                if not clean_target:
                    return "❌ Target mới không được để trống."
                db_order.target = clean_target
                if stype == "hotlike":
                    db_order.uid = clean_target
                    db_order.code = clean_target
                elif stype == "locket":
                    db_order.username = clean_locket_username(clean_target) or clean_target
                db_order.set_extra("needs_customer_update", False)
                db_order.set_extra("error_msg", None)
                db_order.updated_at = models.now_gmt7()
                db.commit()
                invalidate_runtime_caches()
                return (
                    f"🔄 <b>[ĐÃ CẬP NHẬT TARGET #{_html.escape(oid)}]</b>\n"
                    f"• Cũ: <code>{_html.escape(str(old_val))}</code>\n"
                    f"• Mới: <code>{_html.escape(clean_target)}</code>"
                )
    except Exception as exc:
        try:
            db.rollback()
        except Exception:
            pass
        logger.warning("handle_admin_update_target failed for %s: %s", oid, exc)
        return f"❌ Lỗi cập nhật target đơn <b>#{_html.escape(oid)}</b>."
    finally:
        db.close()
    return f"❌ Không tìm thấy đơn <b>#{_html.escape(oid)}</b> trong hệ thống."

def handle_admin_day_command(oid):
    import html as _html
    oid = str(oid or "").strip().upper()
    oid_safe = _html.escape(oid)
    from routes.admin import approve_admin_order_in_db
    payload, status_code = approve_admin_order_in_db(oid)
    if status_code != 404:
        if status_code >= 400 or not payload.get("ok"):
            err_msg = _html.escape(str(payload.get("error") or payload.get("msg") or f"Không thể đẩy đơn #{oid}."))
            return f"❌ {err_msg}"
        return f"🚀 <b>[XỬ LÝ ĐƠN #{oid_safe}]</b>\n{_html.escape(str(payload.get('msg') or 'Đã xử lý đơn thành công!'))}"
    orders = load_orders()
    if oid not in orders:
        return f"❌ Không tìm thấy đơn <b>#{oid_safe}</b> trong hệ thống."
    order = orders[oid]
    stype = classify_order_service_type(order, oid) or "mxh"
    if stype == "chungsuc":
        ok, res = autonhanh_process_order(order, force=True)
        res_txt = "✅ Thành công (Batch " + _html.escape(str(order.get("autonhanh_batch_id"))) + ")" if ok else "❌ Thất bại: " + _html.escape(str(res))
        return f"🚀 <b>[ĐẨY AUTONHANH #{oid_safe}]</b>\nKết quả: {res_txt}"
    elif stype == "locket":
        _complete_locket_dict_in_place(order, oid)
        save_orders(orders)
        return f"🚀 <b>[HOÀN THÀNH LOCKET #{oid_safe}]</b>\nĐã cấp cấu hình DNS/Module Gold VIP!"
    else:
        ok, res = tangtim_process_order(order)
        res_txt = "✅ Thành công (Order ID " + _html.escape(str(order.get("tangtim_order_id"))) + ")" if ok else "❌ Thất bại: " + _html.escape(str(res))
        return f"🚀 <b>[ĐẨY TANGTIM #{oid_safe}]</b>\nKết quả: {res_txt}"

def handle_admin_bank_scan():
    import html as _html
    res = check_and_process_zalopay_history(force=True)
    matched = res.get("matched", [])
    if matched:
        matched_safe = ", ".join(_html.escape(str(m)) for m in matched)
        return (
            f"🎉 <b>[QUÉT NGÂN HÀNG THÀNH CÔNG]</b>\n"
            f"• Khớp thành công: <b>{len(matched)} đơn</b> ({matched_safe})\n"
            f"• Hệ thống đã tự động đẩy các đơn này sang web mẹ!"
        )
    else:
        pending_cnt = res.get("pending_count", 0)
        return (
            f"🏦 <b>[QUÉT NGÂN HÀNG HOÀN TẤT]</b>\n"
            f"• Không có giao dịch chuyển tiền mới khớp mã đơn.\n"
            f"• Hiện có <b>{pending_cnt} đơn</b> đang chờ khách chuyển tiền."
        )

def handle_admin_check_web():
    import html as _html
    res = check_web_me_orders_status()
    completed = res.get("completed_orders", [])
    if completed:
        comp_safe = ", ".join(_html.escape(str(c)) for c in completed)
        return (
            f"🎉 <b>[CHECK 2 WEB MẸ: HOÀN TẤT!]</b>\n"
            f"• Đã có <b>{len(completed)} đơn</b> hoàn thành: {comp_safe}\n"
            f"• Hệ thống đã cập nhật sang COMPLETED và gửi thông báo!"
        )
    else:
        return (
            f"🔍 <b>[CHECK 2 WEB MẸ: ĐÃ ĐỒNG BỘ]</b>\n"
            f"• Đã kiểm tra <b>{res.get('checked_count', 0)} đơn</b> đang chạy trên AutoNhanh & TangTim.\n"
            f"• Các đơn đều đang được xử lý hoặc chưa có đơn nào mới hoàn thành."
        )

@app.route("/api/telegram/webhook", methods=["GET", "POST"])
def telegram_webhook():
    if request.method == "GET":
        return jsonify({"ok": True, "status": "Telegram Webhook endpoint ready (POST)"}), 200
    cfg = load_config()
    tg = cfg.get("telegram", {})
    update = safe_json_dict(request)
    from services.telegram_bot import _resolve_target_chat_id, _strip_html_plain, is_telegram_admin_user, truncate_telegram_html
    bot_token = str(os.getenv("TELEGRAM_BOT_TOKEN") or "").strip()
    admin_chat_id = _resolve_target_chat_id(None, tg.get("chat_id") or cfg.get("telegram_chat_id"))

    if not bot_token:
        logger.warning("[Telegram Webhook] TELEGRAM_BOT_TOKEN is not configured; skipping update.")
        return jsonify({"ok": True})

    base_url = resolve_trusted_public_base_url()

    from services.telegram_admin_bot import (
        CONSOLE_CALLBACK_PREFIXES,
        verify_telegram_webhook_secret,
        process_telegram_callback,
        process_telegram_message,
        parse_force_reply_action,
    )
    if not verify_telegram_webhook_secret(request.headers, bot_token, cfg):
        logger.warning("[Telegram Webhook] Rejected invalid X-Telegram-Bot-Api-Secret-Token (returning 200 ignored to stop retry loop).")
        return jsonify({"ok": True, "ignored": True}), 200

    from services.telegram_update_receipts import claim_update, finish_update, get_update_state
    update_id = update.get("update_id")
    if type(update_id) is not int or update_id < 0:
        return jsonify({"ok": False, "error": "invalid_update_id"}), 400
    if not claim_update("admin", update_id):
        state = get_update_state("admin", update_id)
        if state != "DONE":
            logger.warning("Telegram receipt requires review: bot=admin update_id=%s state=%s", update_id, state)
        return jsonify({"ok": state == "DONE", "duplicate": True, "receipt_state": state}), 200
    try:
        result = _handle_telegram_webhook_update(
            update,
            bot_token=bot_token,
            cfg=cfg,
            base_url=base_url,
            admin_chat_id=admin_chat_id,
            CONSOLE_CALLBACK_PREFIXES=CONSOLE_CALLBACK_PREFIXES,
            process_telegram_callback=process_telegram_callback,
            process_telegram_message=process_telegram_message,
            parse_force_reply_action=parse_force_reply_action,
            is_telegram_admin_user=is_telegram_admin_user,
            _strip_html_plain=_strip_html_plain,
            truncate_telegram_html=truncate_telegram_html,
        )
        finish_update("admin", update_id)
        return result
    except Exception as exc:
        finish_update("admin", update_id, failed=True)
        logger.exception("[Telegram Webhook] unhandled error")
        cb_id_fallback = ((update.get("callback_query") or {}).get("id") if isinstance(update, dict) else None)
        if cb_id_fallback:
            try:
                pooled_post(
                    f"https://api.telegram.org/bot{bot_token}/answerCallbackQuery",
                    json={
                        "callback_query_id": cb_id_fallback,
                        "text": "❌ Lỗi hệ thống khi xử lý thao tác.",
                        "show_alert": True,
                    },
                    requests_mod=requests,
                    timeout=5,
                )
            except Exception:
                pass
        return jsonify({"ok": False, "ignored": False, "error": "internal_error"}), 200


def _handle_telegram_webhook_update(
    update,
    *,
    bot_token,
    cfg,
    base_url,
    admin_chat_id,
    CONSOLE_CALLBACK_PREFIXES,
    process_telegram_callback,
    process_telegram_message,
    parse_force_reply_action,
    is_telegram_admin_user,
    _strip_html_plain,
    truncate_telegram_html,
):
    # 1. Xử lý Callback Query (Nút bấm Inline)
    if "callback_query" in update:
        cb = update["callback_query"]
        cb_id = cb.get("id")
        cb_data = str(cb.get("data") or "")
        from_id = str((cb.get("from") or {}).get("id") or "")
        msg_obj = cb.get("message") or {}
        raw_msg_chat_id = (msg_obj.get("chat") or {}).get("id")
        chat_id = raw_msg_chat_id or admin_chat_id

        if not (from_id and str(raw_msg_chat_id or "") == from_id and str((msg_obj.get("chat") or {}).get("type") or "").lower() == "private" and is_telegram_admin_user(from_id, cfg)):
            app.logger.warning("Telegram admin callback denied")
            if cb_id:
                from services.telegram_admin_bot import tg_answer_callback
                tg_answer_callback(cb_id, "Không có quyền quản trị.", show_alert=True)
            return jsonify({"ok": True, "ignored": True}), 200

        if cb_data.startswith("bc:"):
            from services.telegram_admin_broadcast_commands import handle_admin_broadcast_callback
            bc_cb_res = handle_admin_broadcast_callback(
                cb,
                cfg=cfg,
                site_base_url=base_url,
                base_url=base_url,
            )
            if isinstance(bc_cb_res, dict) and bc_cb_res.get("denied"):
                return jsonify({"ok": True, "ignored": True}), 200
            return jsonify({"ok": True}), 200

        is_cb_admin = is_telegram_admin_user(from_id, cfg) and (
            raw_msg_chat_id is None
            or str(raw_msg_chat_id).strip() == ""
            or is_telegram_admin_user(raw_msg_chat_id, cfg)
        )
        if not is_cb_admin:
            if cb_id:
                try:
                    pooled_post(
                        f"https://api.telegram.org/bot{bot_token}/answerCallbackQuery",
                        json={
                            "callback_query_id": cb_id,
                            "text": "⚠️ Bạn không có quyền quản trị bot này!",
                            "show_alert": True,
                        },
                        requests_mod=requests,
                        timeout=5,
                    )
                except Exception:
                    pass
            return jsonify({"ok": True, "ignored": True, "text": "Không có quyền thao tác."}), 200

        # Legacy inline buttons pass through the same actor-bound confirmation gate.
        legacy_prefix = {"btn:duyet:": "o:ap:", "btn:day:": "o:rt:", "btn:sua:": "o:ed:", "btn:xoa:": "o:rm:"}
        legacy_exact = {"btn:bank": "d:bank", "btn:check": "d:sync", "btn:popup_toggle": "p:tg", "btn:popup_clear": "p:cl"}
        canonical_cb = legacy_exact.get(cb_data)
        if canonical_cb is None:
            for old, new in legacy_prefix.items():
                if cb_data.startswith(old):
                    canonical_cb = new + cb_data[len(old):]
                    break
        if canonical_cb:
            process_telegram_callback(dict(cb, data=canonical_cb), base_url=base_url, cfg=cfg)
            return jsonify({"ok": True}), 200

        if cb_data.startswith("adm:"):
            import html as _html
            res = process_telegram_callback(cb, base_url=base_url, cfg=cfg) or {}
            res_text = str(res.get("text") or "")
            if res.get("ok") and not res.get("confirmation_required") and not res.get("html_text") and not cb_data.startswith("adm:tkr:"):
                msg_id = msg_obj.get("message_id")
                msg_chat_id = raw_msg_chat_id or chat_id
                if msg_id and msg_chat_id:
                    orig_text = str(msg_obj.get("text") or "").strip()
                    safe_orig = _html.escape(orig_text) if orig_text else ""
                    safe_res = _html.escape(_strip_html_plain(res_text))
                    new_text = truncate_telegram_html(
                        f"{safe_orig}\n\n{safe_res}".strip() if safe_orig else safe_res,
                        max_len=4096,
                    )
                    try:
                        pooled_post(
                            f"https://api.telegram.org/bot{bot_token}/editMessageText",
                            json={
                                "chat_id": msg_chat_id,
                                "message_id": msg_id,
                                "text": new_text,
                                "parse_mode": "HTML",
                            },
                            requests_mod=requests,
                            timeout=5,
                        )
                    except Exception:
                        pass
            if res.get("ok"):
                return jsonify({"ok": True, "text": res_text}), 200
            return jsonify({"ok": True, "ignored": bool(res.get("forbidden")), "text": res_text}), 200

        if cb_data.startswith(CONSOLE_CALLBACK_PREFIXES):
            process_telegram_callback(cb, base_url=base_url, cfg=cfg)
            return jsonify({"ok": True})

        try:
            pooled_post(f"https://api.telegram.org/bot{bot_token}/answerCallbackQuery", json={
                "callback_query_id": cb_id,
                "text": "⚡ Đang xử lý lệnh..."
            }, requests_mod=requests, timeout=5)
        except Exception:
            pass

        if cb_data.startswith("btn:duyet:"):
            oid = cb_data.split("btn:duyet:")[1].strip().upper()
            msg = handle_admin_duyet_command(oid)
            send_telegram_msg(msg, chat_id=chat_id)

        elif cb_data.startswith("btn:day:"):
            oid = cb_data.split("btn:day:")[1].strip().upper()
            msg = handle_admin_day_command(oid)
            send_telegram_msg(msg, chat_id=chat_id)

        elif cb_data == "btn:bank":
            msg = handle_admin_bank_scan()
            send_telegram_msg(msg, chat_id=chat_id)

        elif cb_data == "btn:check":
            msg = handle_admin_check_web()
            send_telegram_msg(msg, chat_id=chat_id)

        elif cb_data == "btn:stats":
            msg, kb = handle_admin_stats_menu()
            send_telegram_msg(msg, reply_markup=kb, chat_id=chat_id)

        elif cb_data == "btn:orders":
            msg, kb = handle_admin_list_orders("all")
            send_telegram_msg(msg, reply_markup=kb, chat_id=chat_id)

        elif cb_data == "btn:orders_cs":
            msg, kb = handle_admin_list_orders("cs")
            send_telegram_msg(msg, reply_markup=kb, chat_id=chat_id)

        elif cb_data == "btn:orders_lk":
            msg, kb = handle_admin_list_orders("lk")
            send_telegram_msg(msg, reply_markup=kb, chat_id=chat_id)

        elif cb_data == "btn:orders_mxh":
            msg, kb = handle_admin_list_orders("mxh")
            send_telegram_msg(msg, reply_markup=kb, chat_id=chat_id)

        elif cb_data == "btn:orders_err":
            msg, kb = handle_admin_list_orders("err")
            send_telegram_msg(msg, reply_markup=kb, chat_id=chat_id)

        elif cb_data.startswith("btn:sua:"):
            import html as _html
            oid = cb_data.split("btn:sua:")[1].strip().upper()
            orders = load_orders()
            order = orders.get(oid, {})
            stype = order.get("service_type") or ("chungsuc" if oid.startswith("CS") else ("mxh" if oid.startswith("TT") else "locket"))
            target_lbl = "Mã mời Liên Quân" if stype == "chungsuc" else "Link MXH"
            cur_val = order.get("code") if stype == "chungsuc" else order.get("link", "")
            safe_oid = _html.escape(oid)
            send_telegram_msg(
                f"✏️ <b>[HƯỚNG DẪN SỬA {target_lbl.upper()} #{safe_oid}]</b>\n"
                f"━━━━━━━━━━━━━━━━━━\n"
                f"• Giá trị hiện tại: <code>{_html.escape(str(cur_val or ''))}</code>\n"
                f"👉 Gửi tin nhắn theo cú pháp để sửa và đẩy lại ngay:\n\n"
                f"<code>/sua {safe_oid} &lt;giá_trị_mới&gt;</code>\n\n"
                f"<i>Ví dụ: <code>/sua {safe_oid} abcxyz123</code></i>",
                chat_id=chat_id
            )

        elif cb_data.startswith("btn:xoa:"):
            oid = cb_data.split("btn:xoa:")[1].strip().upper()
            add_deleted_order_id(oid)
            db_x = models.SessionLocal()
            try:
                row_x = db_x.get(models.Order, oid)
                bc_x = None
                if row_x:
                    bc_x = getattr(row_x, "batch_code", None) or row_x.get_extra("batch_code")
                    db_x.delete(row_x)
                    db_x.flush()
                if hasattr(models, "cleanup_order_dependents"):
                    models.cleanup_order_dependents(db_x, [oid], batch_codes=[bc_x] if bc_x else None)
                else:
                    db_x.query(models.GiftLink).filter(models.GiftLink.order_code == oid).delete(synchronize_session=False)
                    if hasattr(models, "PayForMeLink"):
                        db_x.query(models.PayForMeLink).filter(models.PayForMeLink.order_code == oid).delete(synchronize_session=False)
                db_x.commit()
                if bc_x:
                    models.cleanup_or_sync_cart_batch(db_x, bc_x)
            except Exception:
                db_x.rollback()
            finally:
                db_x.close()
            import html as _html
            invalidate_runtime_caches()
            send_telegram_msg(f"🗑️ <b>[ĐÃ XÓA VĨNH VIỄN #{_html.escape(oid)}]</b>\nĐơn hàng đã được xóa khỏi hệ thống và sẽ không bao giờ xuất hiện lại.", chat_id=chat_id)

        elif cb_data == "btn:popup_status":
            import html as _html
            ann = models.get_popup_announcement()
            st_icon = "🟢 ĐANG BẬT" if ann.get("enabled") else "🔴 ĐÃ TẮT"
            raw_up = ann.get("updated_at")
            up_time = (
                format_datetime_vn(raw_up, "%d/%m/%Y %H:%M:%S")
                if isinstance(raw_up, str) and raw_up.strip()
                else (
                    datetime.fromtimestamp(float(raw_up)).strftime("%d/%m/%Y %H:%M:%S")
                    if isinstance(raw_up, (int, float))
                    else format_datetime_vn(models.now_gmt7(), "%d/%m/%Y %H:%M:%S")
                )
            )
            kb = {
                "inline_keyboard": [
                    [
                        {"text": "🔄 Bật/Tắt Nhanh", "callback_data": "btn:popup_toggle"},
                        {"text": "🗑️ Xóa Nội Dung", "callback_data": "btn:popup_clear"}
                    ]
                ]
            }
            send_telegram_msg(
                f"📢 <b>[TRẠNG THÁI POPUP THÔNG BÁO]</b>\n"
                f"━━━━━━━━━━━━━━━━━━\n"
                f"• Trạng thái: <b>{st_icon}</b>\n"
                f"• Tiêu đề: <b>{_html.escape(str(ann.get('title') or ''))}</b>\n"
                f"• Cập nhật: <code>{_html.escape(str(up_time or ''))}</code>\n"
                f"• Nội dung:\n<blockquote>{_html.escape(str(ann.get('content') or '(Chưa có nội dung)'))}</blockquote>\n"
                f"━━━━━━━━━━━━━━━━━━\n"
                f"<i>Lệnh: <code>/popup &lt;nội dung&gt;</code> để đổi thông báo và bật ngay.</i>",
                reply_markup=kb,
                chat_id=chat_id
            )

        elif cb_data == "btn:popup_toggle":
            import html as _html
            ann = models.save_popup_announcement(action="toggle")
            st_text = "🟢 <b>ĐÃ BẬT</b>" if ann.get("enabled") else "🔴 <b>ĐÃ TẮT</b>"
            send_telegram_msg(
                f"⚡ <b>[ĐÃ CHUYỂN TRẠNG THÁI POPUP]</b>\n"
                f"• Trạng thái mới: {st_text}\n"
                f"• Tiêu đề: <b>{_html.escape(str(ann.get('title') or ''))}</b>\n"
                f"• Nội dung: <i>{_html.escape(str(ann.get('content') or '(Trống)'))}</i>",
                chat_id=chat_id
            )

        elif cb_data == "btn:popup_clear":
            models.save_popup_announcement(action="clear")
            send_telegram_msg("🗑️ <b>[ĐÃ XÓA SẠCH NỘI DUNG POPUP]</b>\nNội dung thông báo đã được dọn sạch và chuyển sang trạng thái TẮT.", chat_id=chat_id)

        return jsonify({"ok": True})

    # 2. Xử lý Tin nhắn thường / Lệnh text
    message = update.get("message") or {}
    if not isinstance(message, dict) or not message:
        return jsonify({"ok": True})
    text = str(message.get("text") or "").strip()
    caption = str(message.get("caption") or "").strip()
    has_photo = bool(message.get("photo"))
    reply_msg = message.get("reply_to_message") if isinstance(message.get("reply_to_message"), dict) else {}
    reply_to_text = str(reply_msg.get("text") or reply_msg.get("caption") or "")
    chat_obj = message.get("chat") if isinstance(message.get("chat"), dict) else {}
    chat_type = str(chat_obj.get("type") or "").strip().lower()
    from_id = str((message.get("from") or {}).get("id") or "").strip()
    raw_chat_id = chat_obj.get("id")
    chat_id = raw_chat_id or admin_chat_id

    is_admin_sender = is_telegram_admin_user(from_id, cfg)
    is_admin_chat = (raw_chat_id is None) or is_telegram_admin_user(raw_chat_id, cfg)
    is_admin_actor = bool(is_admin_sender and is_admin_chat and chat_type == "private" and str(raw_chat_id or "") == from_id)
    if not is_admin_actor:
        app.logger.warning("Telegram admin message denied")
        return jsonify({"ok": True, "ignored": True}), 200

    if chat_type in ("group", "supergroup", "channel") and not is_admin_actor:
        return jsonify({"ok": True, "ignored": True}), 200

    if raw_chat_id is not None and (text or caption or has_photo):
        action_parts_bc = parse_force_reply_action(message)
        is_non_bc_force_reply = bool(
            action_parts_bc and not str(action_parts_bc[0] or "").strip().upper().startswith("BC_")
        )
        if not is_non_bc_force_reply:
            from services.telegram_admin_broadcast_commands import (
                get_admin_broadcast_state,
                handle_admin_broadcast_message,
                is_broadcast_command_or_state,
            )
            bc_text = text or caption
            if is_broadcast_command_or_state(raw_chat_id, text=bc_text, reply_to_text=reply_to_text) or (
                has_photo and bool(get_admin_broadcast_state(raw_chat_id))
            ):
                bc_res = handle_admin_broadcast_message(
                    message,
                    cfg=cfg,
                    site_base_url=base_url,
                    base_url=base_url,
                )
                if isinstance(bc_res, dict) and bc_res.get("handled"):
                    if bc_res.get("denied"):
                        return jsonify({"ok": True, "ignored": True}), 200
                    return jsonify({"ok": True}), 200

    if not text and not message.get("document"):
        return jsonify({"ok": True})

    is_admin_sender = is_telegram_admin_user(from_id, cfg)
    is_start_command = bool(re.match(r"^/start(?:@\w+)?(?:\s|$)", text, re.IGNORECASE))
    from services.telegram_bot import extract_telegram_order_code, handle_telegram_start
    extracted_order_code = extract_telegram_order_code(text)

    if not is_admin_actor:
        if (
            (raw_chat_id is not None and not is_admin_chat and is_admin_sender)
            or bool(parse_force_reply_action(message))
            or bool(message.get("document") or has_photo)
            or bool(text.startswith("/") and not is_start_command)
        ):
            return jsonify({"ok": True, "ignored": True}), 200

    # Admin ForceReply (e.g. replying an order code to [#ACTION:MATCH:...]) takes priority over customer tracking
    if is_admin_actor and parse_force_reply_action(message):
        res_fr = process_telegram_message(message, base_url=base_url, cfg=cfg)
        if isinstance(res_fr, dict) and res_fr.get("handled"):
            return jsonify({"ok": True})

    # Always check & link extracted order code BEFORE bare /start greeting or admin menu
    if extracted_order_code and (is_start_command or (not is_admin_actor and not text.startswith("/"))):
        reply = handle_telegram_start(None, chat_id, text)
        send_telegram_msg(reply, chat_id=chat_id)
        return jsonify({"ok": True})

    if is_start_command and not is_admin_actor:
        send_telegram_msg(handle_telegram_start(None, chat_id, text), chat_id=chat_id)
        return jsonify({"ok": True})

    if not is_admin_actor:
        send_telegram_msg(
            "Chào bạn! Hãy gửi trực tiếp mã đơn hàng (VD: HL..., LK..., CS...) "
            "vào đây để bot tự động theo dõi và báo tiến độ cho bạn.",
            chat_id=chat_id,
        )
        return jsonify({"ok": True})

    console_res = process_telegram_message(message, base_url=base_url, cfg=cfg)
    if (isinstance(console_res, dict) and console_res.get("handled")) or (console_res is True):
        return jsonify({"ok": True})
    if not text:
        return jsonify({"ok": True})

    parts = text.split()
    cmd = parts[0].lower()
    arg = parts[1] if len(parts) > 1 else ""

    if cmd in ("/start", "/help", "/menu"):
        msg, kb = get_telegram_admin_menu()
        send_telegram_msg(msg, reply_markup=kb, chat_id=chat_id)

    elif cmd in ("/stats", "/thongke"):
        msg, kb = handle_admin_stats_menu()
        send_telegram_msg(msg, reply_markup=kb, chat_id=chat_id)

    elif cmd in ("/orders", "/don", "/pending"):
        msg, kb = handle_admin_list_orders()
        send_telegram_msg(msg, reply_markup=kb, chat_id=chat_id)

    elif cmd in ("/bank", "/quet"):
        msg = handle_admin_bank_scan()
        send_telegram_msg(msg, chat_id=chat_id)

    elif cmd in ("/check", "/checkweb", "/sync"):
        msg = handle_admin_check_web()
        send_telegram_msg(msg, chat_id=chat_id)

    elif cmd in ("/duyet", "/accept"):
        if not arg:
            send_telegram_msg("⚠️ Vui lòng nhập mã đơn. Ví dụ: <code>/duyet CS22445</code> hoặc <code>/duyet TT46479</code>", chat_id=chat_id)
        else:
            msg = handle_admin_duyet_command(arg.upper())
            send_telegram_msg(msg, chat_id=chat_id)

    elif cmd in ("/day", "/push"):
        if not arg:
            send_telegram_msg("⚠️ Vui lòng nhập mã đơn. Ví dụ: <code>/day CS22445</code> hoặc <code>/day TT46479</code>", chat_id=chat_id)
        else:
            msg = handle_admin_day_command(arg.upper())
            send_telegram_msg(msg, chat_id=chat_id)

    elif cmd in ("/sua", "/update", "/doima", "/doilink"):
        if len(parts) < 3:
            send_telegram_msg("⚠️ Cú pháp: <code>/sua &lt;mã_đơn&gt; &lt;mã_hoặc_link_mới&gt;</code>\nVí dụ: <code>/sua CS22912 cCdjaJpazt</code>", chat_id=chat_id)
        else:
            t_oid = parts[1].strip().upper()
            t_val = parts[2].strip()
            msg = handle_admin_update_target(t_oid, t_val)
            send_telegram_msg(msg, chat_id=chat_id)

    elif cmd in ("/hoanthanh", "/done"):
        if not arg:
            send_telegram_msg("⚠️ Vui lòng nhập mã đơn. Ví dụ: <code>/hoanthanh CS22445</code>", chat_id=chat_id)
        else:
            import html as _html
            oid = arg.upper()
            db_c = models.SessionLocal()
            try:
                row_c = db_c.get(models.Order, oid)
                if row_c:
                    row_c.status = "COMPLETED"
                    row_c.partner_status = "SUCCESS"
                    row_c.completed_at = row_c.completed_at or models.now_gmt7()
                    db_c.commit()
                    bc_c = getattr(row_c, "batch_code", None) or row_c.get_extra("batch_code")
                    if bc_c:
                        models.cleanup_or_sync_cart_batch(db_c, bc_c)
                    invalidate_runtime_caches()
                    send_telegram_msg(f"✅ Đã đánh dấu hoàn thành đơn <b>#{_html.escape(oid)}</b>!", chat_id=chat_id)
                else:
                    send_telegram_msg(f"❌ Không tìm thấy mã đơn <b>#{_html.escape(oid)}</b>.", chat_id=chat_id)
            except Exception as exc:
                try:
                    db_c.rollback()
                except Exception:
                    pass
                logger.warning("Telegram /hoanthanh error for %s: %s", oid, exc)
                send_telegram_msg(f"❌ Lỗi cập nhật hoàn thành đơn <b>#{_html.escape(oid)}</b>.", chat_id=chat_id)
            finally:
                db_c.close()

    elif cmd in ("/huy", "/cancel"):
        if not arg:
            send_telegram_msg("⚠️ Vui lòng nhập mã đơn. Ví dụ: <code>/huy CS22445</code>", chat_id=chat_id)
        else:
            import html as _html
            oid = arg.upper()
            db_k = models.SessionLocal()
            try:
                row_k = db_k.get(models.Order, oid)
                if row_k:
                    row_k.status = "CANCELLED"
                    db_k.commit()
                    bc_k = getattr(row_k, "batch_code", None) or row_k.get_extra("batch_code")
                    if bc_k:
                        models.cleanup_or_sync_cart_batch(db_k, bc_k)
                    invalidate_runtime_caches()
                    send_telegram_msg(f"❌ Đã hủy đơn <b>#{_html.escape(oid)}</b>!", chat_id=chat_id)
                else:
                    send_telegram_msg(f"❌ Không tìm thấy mã đơn <b>#{_html.escape(oid)}</b>.", chat_id=chat_id)
            except Exception as exc:
                try:
                    db_k.rollback()
                except Exception:
                    pass
                logger.warning("Telegram /huy error for %s: %s", oid, exc)
                send_telegram_msg(f"❌ Lỗi hủy đơn <b>#{_html.escape(oid)}</b>.", chat_id=chat_id)
            finally:
                db_k.close()

    elif cmd in ("/xoa", "/delete"):
        if not arg:
            send_telegram_msg("⚠️ Vui lòng nhập mã đơn cần xóa. Ví dụ: <code>/xoa CS22445</code>", chat_id=chat_id)
        else:
            oid = arg.upper()
            add_deleted_order_id(oid)
            db_d = models.SessionLocal()
            try:
                row_d = db_d.get(models.Order, oid)
                bc_d = None
                if row_d:
                    bc_d = getattr(row_d, "batch_code", None) or row_d.get_extra("batch_code")
                    db_d.delete(row_d)
                    db_d.flush()
                if hasattr(models, "cleanup_order_dependents"):
                    models.cleanup_order_dependents(db_d, [oid], batch_codes=[bc_d] if bc_d else None)
                else:
                    db_d.query(models.GiftLink).filter(models.GiftLink.order_code == oid).delete(synchronize_session=False)
                    if hasattr(models, "PayForMeLink"):
                        db_d.query(models.PayForMeLink).filter(models.PayForMeLink.order_code == oid).delete(synchronize_session=False)
                db_d.commit()
                if bc_d:
                    models.cleanup_or_sync_cart_batch(db_d, bc_d)
            except Exception:
                db_d.rollback()
            finally:
                db_d.close()
            import html as _html
            invalidate_runtime_caches()
            send_telegram_msg(f"🗑️ <b>[ĐÃ XÓA VĨNH VIỄN #{_html.escape(oid)}]</b>\nĐơn đã được xóa triệt để khỏi hệ thống và sẽ không bao giờ hồi lại.", chat_id=chat_id)

    elif cmd in ("/gold", "/locket"):
        send_telegram_msg(
            "ℹ️ Tính năng kích hoạt trực tiếp đã tắt, vui lòng dùng hệ thống Module/DNS VIP.",
            chat_id=chat_id
        )
    elif cmd in ("/popup", "/thongbao"):
        import html as _html
        content_text = text[len(parts[0]):].strip()
        if not content_text:
            send_telegram_msg("⚠️ Vui lòng nhập nội dung thông báo.\n<i>Ví dụ: <code>/popup Bảo trì nâng cấp hệ thống lúc 23:00 tối nay!</code></i>", chat_id=chat_id)
        else:
            ann = models.save_popup_announcement(enabled=True, content=content_text)
            send_telegram_msg(
                f"📢 <b>[CẬP NHẬT POPUP THÔNG BÁO]</b>\n"
                f"━━━━━━━━━━━━━━━━━━\n"
                f"• Trạng thái: 🟢 <b>ĐANG BẬT</b>\n"
                f"• Tiêu đề: <b>{_html.escape(str(ann.get('title') or ''))}</b>\n"
                f"• Nội dung:\n<blockquote>{_html.escape(str(ann.get('content') or ''))}</blockquote>\n"
                f"━━━━━━━━━━━━━━━━━━\n"
                f"✅ Đã lưu và hiển thị ngay trên trang web khách hàng!",
                chat_id=chat_id
            )

    elif cmd in ("/popup_on", "/popup_bat", "/popupon", "/popupbat"):
        import html as _html
        ann = models.save_popup_announcement(enabled=True)
        send_telegram_msg(
            f"🟢 <b>[ĐÃ BẬT POPUP THÔNG BÁO]</b>\n"
            f"━━━━━━━━━━━━━━━━━━\n"
            f"• Trạng thái: 🟢 <b>ĐANG BẬT</b>\n"
            f"• Tiêu đề: <b>{_html.escape(str(ann.get('title') or ''))}</b>\n"
            f"• Nội dung: <i>{_html.escape(str(ann.get('content') or '(Chưa có nội dung)'))}</i>\n"
            f"━━━━━━━━━━━━━━━━━━\n"
            f"Khách truy cập web sẽ nhìn thấy popup thông báo này.",
            chat_id=chat_id
        )

    elif cmd in ("/popup_off", "/popup_tat", "/popupoff", "/popuptat"):
        ann = models.save_popup_announcement(enabled=False)
        send_telegram_msg(
            f"🔴 <b>[ĐÃ TẮT POPUP THÔNG BÁO]</b>\n"
            f"━━━━━━━━━━━━━━━━━━\n"
            f"• Trạng thái: 🔴 <b>ĐÃ TẮT</b>\n"
            f"Popup đã được ẩn trên trang web khách hàng.",
            chat_id=chat_id
        )

    elif cmd in ("/popup_clear", "/popup_xoa", "/popupclear", "/popupxoa"):
        ann = models.save_popup_announcement(action="clear")
        send_telegram_msg(
            f"🗑️ <b>[ĐÃ XÓA SẠCH NỘI DUNG POPUP]</b>\n"
            f"━━━━━━━━━━━━━━━━━━\n"
            f"• Trạng thái: 🔴 <b>ĐÃ TẮT</b>\n"
            f"Nội dung thông báo đã được dọn sạch.",
            chat_id=chat_id
        )

    elif cmd in ("/popup_status", "/popupstatus", "/trangthaipopup"):
        import html as _html
        ann = models.get_popup_announcement()
        enabled = ann.get("enabled", True)
        content_txt = _html.escape(str(ann.get("content") or "(Chưa có nội dung)"))
        status_txt = "🟢 ĐANG BẬT (/popup_off)" if enabled else "🔴 ĐANG TẮT (/popup_on)"
        msg = f"""📊 <b>TRẠNG THÁI POPUP TRÊN WEB</b>
━━━━━━━━━━━━━━━━━━
🔹 Trạng thái: {status_txt}
📝 Nội dung:
"{content_txt}\""""
        send_telegram_msg(msg, chat_id=chat_id)

    else:
        import html as _html
        msg, kb = get_telegram_admin_menu()
        send_telegram_msg(f"❓ Không rõ lệnh: <code>{_html.escape(text)}</code>\n\n" + msg, reply_markup=kb, chat_id=chat_id)

    return jsonify({"ok": True})

@app.route("/api/telegram/set-webhook", methods=["POST"])
@admin_required
def telegram_set_webhook():
    csrf_ok, csrf_err = _check_admin_csrf()
    if not csrf_ok:
        return jsonify({
            "ok": False,
            "success": False,
            "error": csrf_err,
            "msg": csrf_err,
        }), 403
    bot_token = str(os.getenv("TELEGRAM_BOT_TOKEN") or "").strip()
    if not bot_token:
        return jsonify({"success": False, "msg": "Chưa cấu hình Telegram Bot Token"}), 400

    base_url = resolve_trusted_public_base_url()
    if not base_url:
        return jsonify({
            "success": False,
            "msg": "Chưa cấu hình PUBLIC_BASE_URL hoặc VERCEL_PROJECT_PRODUCTION_URL trên máy chủ.",
        }), 400
    try:
        from services.telegram_admin_bot import setup_telegram_webhook_and_commands
        res = setup_telegram_webhook_and_commands(base_url) or {}
        ok = bool(res.get("ok"))
        return jsonify({
            "success": ok,
            "ok": ok,
            "webhook_url": res.get("webhook_url") or f"{base_url}/api/telegram/webhook",
            "telegram_response": res,
        }), (200 if ok else 400)
    except Exception as e:
        logger.exception("telegram_set_webhook error: %s", e)
        return jsonify({"success": False, "error": "Không thể thiết lập Telegram Webhook."}), 500


@app.route("/api/order/update-target", methods=["POST"])
def customer_update_target():
    """
    Khách hàng tự cập nhật mục tiêu đơn hàng (BẢO MẬT NGHIÊM NGẶT):
    - Bắt buộc xác minh quyền sở hữu: khớp `token`/`order_token` của đơn HOẶC khớp SĐT Zalo chuẩn hóa của đơn.
    - CHỈ cho phép sửa khi `status == 'PENDING'` HOẶC `needs_customer_update == True`.
    - TUYỆT ĐỐI CẤM sửa hoặc đẩy lại đơn đã COMPLETED / PROCESSING / DISPATCHING / DONE / SUCCESS.
    """
    data = safe_json_dict(request)
    order_id = safe_str(data.get("order_id") or data.get("order_code"), max_len=64).upper()
    new_target = safe_str(data.get("new_target") or data.get("target"), max_len=1000)
    provided_token = safe_str(data.get("token") or data.get("order_token") or request.headers.get("X-Order-Token"), max_len=128)
    provided_zalo = safe_str(data.get("zalo") or data.get("phone"), max_len=32)

    if not order_id:
        return jsonify({"success": False, "msg": "Thiếu mã đơn hàng."}), 400
    if not new_target:
        return jsonify({"success": False, "msg": "Vui lòng nhập mã hoặc link mới."}), 400

    db = models.SessionLocal()
    try:
        db_order = db.query(models.Order).filter_by(order_id=order_id).first()
        if not db_order:
            return jsonify({"success": False, "msg": "Không tìm thấy mã đơn hàng."}), 404

        # 1. Ownership verification (required unless authenticated Admin)
        if not is_admin_authenticated():
            owner_ok = False
            ord_tok = str(db_order.token or "").strip()
            if provided_token and ord_tok and hmac.compare_digest(provided_token, ord_tok):
                owner_ok = True
            else:
                norm_prov = normalize_phone_vn(provided_zalo)
                norm_ord = normalize_phone_vn(db_order.zalo)
                if norm_prov and norm_ord and hmac.compare_digest(norm_prov, norm_ord):
                    owner_ok = True
            if not owner_ok:
                return jsonify({
                    "success": False,
                    "msg": "Bạn không có quyền sửa đơn này. Vui lòng nhập đúng SĐT Zalo đặt đơn hoặc mã bảo mật đơn hàng!",
                }), 403

        st = str(db_order.status or "PENDING").strip().upper()
        needs_update = bool(db_order.get_extra("needs_customer_update"))
        if st in ("COMPLETED", "DONE", "SUCCESS", "PROCESSING", "DISPATCHING"):
            return jsonify({
                "success": False,
                "msg": f"Đơn hàng đang ở trạng thái {st}, không thể chỉnh sửa mục tiêu.",
            }), 403
        if st != "PENDING" and not needs_update:
            return jsonify({
                "success": False,
                "msg": "Đơn hàng này không ở trạng thái cho phép khách hàng tự chỉnh sửa mục tiêu.",
            }), 403

        stype = classify_order_service_type(db_order, order_id) or "locket"

        old_val = db_order.code or db_order.uid or db_order.link or db_order.username or db_order.target or ""
        cleaned_val = new_target

        if stype == "chungsuc":
            cleaned_val = extract_invite_code(new_target)
            if not cleaned_val or len(cleaned_val) < 4:
                return jsonify({"success": False, "msg": "Mã mời Liên Quân không đúng định dạng. Vui lòng kiểm tra lại!"}), 400
            db_order.code = cleaned_val
            db_order.raw_code = new_target
            db_order.target = cleaned_val
        elif stype == "hotlike":
            cleaned_val = re.sub(r"\s+", "", new_target)
            if not re.fullmatch(r"[0-9]{5,25}", cleaned_val):
                return jsonify({"success": False, "msg": "UID Liên Quân phải gồm 5–25 chữ số."}), 400
            db_order.uid = cleaned_val
            db_order.code = cleaned_val
            db_order.target = cleaned_val
        elif stype == "mxh":
            cleaned_val = clean_mxh_link(new_target)
            if not cleaned_val or not (cleaned_val.startswith("http://") or cleaned_val.startswith("https://")):
                return jsonify({"success": False, "msg": "Link bài viết mạng xã hội phải bắt đầu bằng https:// hoặc http://"}), 400
            db_order.link = cleaned_val
            db_order.target = cleaned_val
        elif stype == "locket":
            cleaned_val = clean_locket_username(new_target)
            if not cleaned_val:
                return jsonify({"success": False, "msg": "Username Locket không hợp lệ."}), 400
            db_order.username = cleaned_val
            db_order.target = cleaned_val
        else:
            db_order.target = cleaned_val[:256]

        db_order.set_extra("needs_customer_update", False)
        db_order.set_extra("error_msg", None)
        db_order.updated_at = models.now_gmt7()

        should_dispatch = (st != "PENDING") and needs_update
        if should_dispatch:
            db_order.status = "PAID"
            db_order.partner_status = "WAITING"
        db.commit()
        db.refresh(db_order)
        bcode = getattr(db_order, "batch_code", None) or db_order.get_extra("batch_code")
        if bcode:
            models.cleanup_or_sync_cart_batch(db, bcode)
        sanitized_out = db_order.sanitize_for_client(exact_match=True)
        pkg_name_for_tg = db_order.package_name or stype
    except Exception as exc:
        db.rollback()
        logger.exception("customer_update_target error for %s: %s", order_id, exc)
        return jsonify({"success": False, "msg": "Không thể cập nhật mục tiêu đơn hàng lúc này."}), 500
    finally:
        db.close()

    invalidate_runtime_caches()

    if should_dispatch:
        ok_disp = False
        try:
            from services.fulfillment import fulfill_single_order
            f_res = fulfill_single_order(order_id, force=True)
            ok_disp = bool(isinstance(f_res, dict) and f_res.get("ok"))
        except Exception as disp_err:
            logger.warning("customer_update_target dispatch warning %s: %s", order_id, disp_err)

        try:
            import html as _html
            send_telegram_msg(
                f"🔄 <b>[KHÁCH CẬP NHẬT MỤC TIÊU #{_html.escape(order_id)}]</b>\n"
                f"• Gói: {_html.escape(str(pkg_name_for_tg))}\n"
                f"• Cũ: <code>{_html.escape(str(old_val))}</code>\n"
                f"• Mới: <code>{_html.escape(str(cleaned_val))}</code>\n"
                f"• Trạng thái đẩy: <b>{'Đã đẩy lại thành công' if ok_disp else 'Đang điều phối xử lý'}</b>"
            )
        except Exception:
            pass

        db_r = models.SessionLocal()
        try:
            refreshed = db_r.get(models.Order, order_id)
            if refreshed is not None:
                sanitized_out = refreshed.sanitize_for_client(exact_match=True)
        finally:
            db_r.close()

        return jsonify({
            "success": True,
            "msg": "Cập nhật mục tiêu mới thành công! Hệ thống đang tiếp tục xử lý đơn cho bạn.",
            "order": sanitized_out,
        })

    return jsonify({
        "success": True,
        "msg": "Đã cập nhật mục tiêu đơn hàng thành công!",
        "order": sanitized_out,
    })

# ==========================================
# ADMIN AUTH & DASHBOARD (uses unified admin_required defined at top of app.py)
# ==========================================

def merge_preserving_existing(existing, updates):
    if not isinstance(existing, dict) or not isinstance(updates, dict):
        return updates

    merged = dict(existing)
    for key, value in updates.items():
        if isinstance(merged.get(key), dict) and isinstance(value, dict):
            merged[key] = merge_preserving_existing(merged[key], value)
        else:
            merged[key] = value
    return merged

@app.route("/api/admin/premium/save-config", methods=["POST"])
@admin_required
def admin_save_premium_config():
    data = safe_json_dict(request)
    platform = safe_str(data.get("platform"), max_len=64).lower()
    packages = data.get("packages")

    if not platform or not isinstance(packages, dict):
        return jsonify({"success": False, "msg": "Dữ liệu cấu hình không hợp lệ."}), 400

    cfg = load_config()
    cfg["premium_services"] = _load_premium_services_from_db(cfg.get("premium_services", {}))

    if platform in cfg["premium_services"]:
        current_packages = cfg["premium_services"][platform].get("packages", {})
        cfg["premium_services"][platform]["packages"] = merge_preserving_existing(current_packages, packages)
        _persist_premium_state_to_db(premium_services=cfg["premium_services"])
        save_config(cfg)
        return jsonify({"success": True, "msg": f"Đã cập nhật bảng giá gói {cfg['premium_services'][platform].get('name')} thành công!"})

    return jsonify({"success": False, "msg": "Nền tảng không tồn tại."}), 404

@app.route("/api/admin/premium/toggle", methods=["POST"])
@admin_required
def admin_toggle_premium_market():
    data = safe_json_dict(request)
    raw_val = data.get("enabled") if "enabled" in data else data.get("market_enabled", True)
    enabled = bool(raw_val)
    cfg = load_config()
    was_cfg_disabled = (cfg.get("services_enabled") or {}).get("premium", True) is False
    already_notified = bool(_persist_premium_state_to_db(market_enabled=enabled))
    cfg.setdefault("services_enabled", {})["premium"] = enabled
    save_config(cfg)
    if enabled and was_cfg_disabled and not already_notified:
        try:
            from services.telegram_customer_service import notify_maintenance_reopen_for_service

            notify_maintenance_reopen_for_service("premium", "Chợ Dịch Vụ Premium")
        except Exception as exc:
            logger.warning("notify_maintenance_reopen_for_service failed safely for premium toggle: %s", exc)
    try:
        import routes.orders as orders_mod
        orders_mod._STATUS_CACHE["ts"] = 0.0
        orders_mod._STATUS_CACHE["data"] = None
    except Exception:
        pass
    status_str = "BẬT" if enabled else "TẮT"
    res = jsonify({
        "success": True,
        "ok": True,
        "enabled": enabled,
        "market_enabled": enabled,
        "msg": f"Đã {status_str} Chợ Dịch Vụ Premium thành công!"
    })
    res.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    return res

@app.route("/api/admin/premium/service/toggle", methods=["POST"])
@admin_required
def admin_toggle_single_service():
    data = safe_json_dict(request)
    sid = safe_str(data.get("id"), max_len=64).lower()
    active = bool(data.get("active", True))
    cfg = load_config()
    cfg["premium_services"] = _load_premium_services_from_db(cfg.get("premium_services", {}))
    if sid in cfg["premium_services"]:
        cfg["premium_services"][sid]["active"] = active
        _persist_premium_state_to_db(premium_services=cfg.get("premium_services"))
        save_config(cfg)
        status_text = "bật" if active else "tắt"
        sname = cfg["premium_services"][sid].get("name", sid)
        return jsonify({"success": True, "active": active, "msg": f"Đã {status_text} dịch vụ {sname}!"})
    return jsonify({"success": False, "msg": "Không tìm thấy dịch vụ."}), 404

@app.route("/api/admin/premium/package/toggle", methods=["POST"])
@admin_required
def admin_toggle_single_package():
    data = safe_json_dict(request)
    sid = safe_str(data.get("service_id"), max_len=64).lower()
    pkg_id = safe_str(data.get("package_id"), max_len=64)
    active = bool(data.get("active", True))
    cfg = load_config()
    cfg["premium_services"] = _load_premium_services_from_db(cfg.get("premium_services", {}))
    if sid in cfg["premium_services"]:
        pkgs = cfg["premium_services"][sid].get("packages", {})
        if pkg_id in pkgs:
            pkgs[pkg_id]["active"] = active
            _persist_premium_state_to_db(premium_services=cfg.get("premium_services"))
            save_config(cfg)
            status_text = "bật" if active else "tắt"
            pname = pkgs[pkg_id].get("name", pkg_id)
            return jsonify({"success": True, "active": active, "msg": f"Đã {status_text} gói {pname}!"})
    return jsonify({"success": False, "msg": "Không tìm thấy gói."}), 404

@app.route("/api/admin/premium/save-all", methods=["POST"])
@admin_required
def admin_save_all_premium_services():
    data = safe_json_dict(request)
    services = data.get("services")
    if not isinstance(services, dict):
        return jsonify({"success": False, "msg": "Dữ liệu dịch vụ không hợp lệ."}), 400

    for service_id, service in services.items():
        if not isinstance(service_id, str) or not re.fullmatch(r"[a-z0-9_-]{1,64}", service_id):
            return jsonify({"success": False, "msg": "Mã dịch vụ không hợp lệ."}), 400
        if not isinstance(service, dict):
            return jsonify({"success": False, "msg": f"Cấu hình dịch vụ '{service_id}' không hợp lệ."}), 400

        packages = service.get("packages", {})
        if not isinstance(packages, dict):
            return jsonify({"success": False, "msg": f"Danh sách gói của '{service_id}' không hợp lệ."}), 400

        for package_id, package in packages.items():
            if not isinstance(package_id, str) or not re.fullmatch(r"[a-z0-9_-]{1,64}", package_id):
                return jsonify({"success": False, "msg": f"Mã gói trong dịch vụ '{service_id}' không hợp lệ."}), 400
            if not isinstance(package, dict) or not safe_str(package.get("name"), max_len=160):
                return jsonify({"success": False, "msg": f"Tên gói '{package_id}' không được để trống."}), 400
            ok_p, price, _perr = parse_strict_int_bounded(
                package.get("price"), min_v=1, max_v=500_000_000, label=f"Giá gói '{package_id}'"
            )
            if not ok_p:
                return jsonify({"success": False, "msg": f"Giá gói '{package_id}' phải là số nguyên hợp lệ."}), 400

            package["id"] = package_id
            package["name"] = safe_str(package["name"], max_len=160)
            package["price"] = price
            package["price_formatted"] = format_currency_vnd(price)
            if "desc" in package:
                package["desc"] = safe_str(package["desc"], max_len=500)

    cfg = load_config()
    existing_services = _load_premium_services_from_db(cfg.get("premium_services", {}))
    merged_services = merge_preserving_existing(existing_services, services)
    has_explicit_market_flag = ("market_enabled" in data) or ("enabled" in data)
    if "market_enabled" in data:
        resolved_enabled = bool(data["market_enabled"])
    elif "enabled" in data:
        resolved_enabled = bool(data["enabled"])
    else:
        resolved_enabled = get_services_enabled(cfg.get("services_enabled")).get("premium", True)

    _persist_premium_state_to_db(
        market_enabled=resolved_enabled if has_explicit_market_flag else None,
        premium_services=merged_services,
    )
    cfg["premium_services"] = merged_services
    cfg.setdefault("services_enabled", {})["premium"] = resolved_enabled
    save_config(cfg)
    try:
        import routes.orders as orders_mod
        orders_mod._STATUS_CACHE["ts"] = 0.0
        orders_mod._STATUS_CACHE["data"] = None
    except Exception:
        pass
    res = jsonify({
        "success": True,
        "ok": True,
        "enabled": resolved_enabled,
        "market_enabled": resolved_enabled,
        "services": merged_services,
        "msg": "Đã lưu toàn bộ cấu hình dịch vụ & bảng giá Chợ Premium!"
    })
    res.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    return res

@app.route("/api/admin/premium/service/add", methods=["POST"])
@admin_required
def admin_add_premium_service():
    data = safe_json_dict(request)
    sid = safe_str(data.get("id"), max_len=64).lower()
    name = safe_str(data.get("name"), max_len=160)
    icon = safe_str(data.get("icon"), max_len=80, default="fa-solid fa-gem")
    color = safe_str(data.get("color"), max_len=32, default="#2563eb")
    badge = safe_str(data.get("badge"), max_len=64, default="Chính Chủ")
    tagline = safe_str(data.get("tagline"), max_len=240)
    input_label = safe_str(data.get("input_label"), max_len=160, default="Email hoặc Tài khoản nhận nâng cấp")
    input_placeholder = safe_str(data.get("input_placeholder"), max_len=200, default="Ví dụ: emailcuaban@gmail.com...")
    guide_note = safe_str(data.get("guide_note"), max_len=500)
    first_pkg_name = safe_str(data.get("first_pkg_name"), max_len=160) or f"{name} 1 Tháng"
    first_pkg_duration = safe_str(data.get("first_pkg_duration"), max_len=64, default="1 Tháng")
    first_pkg_price = safe_amount(data.get("first_pkg_price"), min_v=1000, max_v=500_000_000, default=49000)

    if not sid or not name:
        return jsonify({"success": False, "msg": "Vui lòng nhập Mã ID dịch vụ và Tên dịch vụ."}), 400

    sid = re.sub(r'[^a-z0-9_-]', '', sid)
    if not sid:
        return jsonify({"success": False, "msg": "Mã ID dịch vụ chỉ gồm chữ cái viết thường, số, dấu '-' hoặc '_'."}), 400

    cfg = load_config()
    cfg["premium_services"] = _load_premium_services_from_db(cfg.get("premium_services", {}))

    if sid in cfg["premium_services"]:
        return jsonify({"success": False, "msg": f"Mã dịch vụ '{sid}' đã tồn tại!"}), 400

    first_pkg_id = f"{sid}_1m"
    new_svc = {
        "id": sid,
        "name": name,
        "icon": icon,
        "color": color,
        "badge": badge,
        "tagline": tagline or f"Dịch vụ {name} bản quyền giá sinh viên",
        "input_label": input_label,
        "input_placeholder": input_placeholder,
        "guide_note": guide_note or f"Bảo hành 1 đổi 1 suốt thời gian sử dụng {name}.",
        "active": True,
        "features": [
            f"Kích hoạt {name} bản quyền chính hãng 100%",
            "Bảo hành trọn đời gói mua, hỗ trợ 24/7",
            "Dùng ổn định mượt mà trên mọi thiết bị"
        ],
        "packages": {
            first_pkg_id: {
                "id": first_pkg_id,
                "name": first_pkg_name,
                "duration": first_pkg_duration,
                "price": first_pkg_price,
                "price_formatted": format_currency_vnd(first_pkg_price),
                "badge": "Tiết Kiệm 🔥",
                "desc": f"Sử dụng {name} {first_pkg_duration} bản quyền.",
                "active": True
            }
        }
    }

    cfg["premium_services"][sid] = new_svc
    _persist_premium_state_to_db(premium_services=cfg.get("premium_services"))
    save_config(cfg)
    return jsonify({"success": True, "msg": f"Đã thêm dịch vụ '{name}' thành công!", "service": new_svc})

@app.route("/api/admin/premium/service/delete", methods=["POST"])
@admin_required
def admin_delete_premium_service():
    data = safe_json_dict(request)
    sid = safe_str(data.get("id"), max_len=64).lower()
    cfg = load_config()
    cfg["premium_services"] = _load_premium_services_from_db(cfg.get("premium_services", {}))
    if sid in cfg["premium_services"]:
        del cfg["premium_services"][sid]
        _persist_premium_state_to_db(premium_services=cfg.get("premium_services"))
        save_config(cfg)
        return jsonify({"success": True, "msg": f"Đã xóa dịch vụ '{sid}' thành công!"})
    return jsonify({"success": False, "msg": "Không tìm thấy dịch vụ cần xóa."}), 404

@app.route("/api/admin/premium/package/add", methods=["POST"])
@admin_required
def admin_add_premium_package():
    data = safe_json_dict(request)
    sid = safe_str(data.get("service_id"), max_len=64).lower()
    pkg_id = safe_str(data.get("id"), max_len=64)
    name = safe_str(data.get("name"), max_len=160)
    duration = safe_str(data.get("duration"), max_len=64, default="1 Tháng")
    ok_p, price, _ = parse_strict_int_bounded(data.get("price"), min_v=1, max_v=500_000_000, label="Giá bán")
    if not ok_p:
        price = 0
    badge = safe_str(data.get("badge"), max_len=64)
    desc = safe_str(data.get("desc"), max_len=500)

    if not sid or not pkg_id or not name or price <= 0:
        return jsonify({"success": False, "msg": "Vui lòng nhập đầy đủ Mã gói, Tên gói và Giá bán (>0)."}), 400
    if not re.fullmatch(r"[a-z0-9_-]{1,64}", pkg_id):
        return jsonify({"success": False, "msg": "Mã gói chỉ gồm chữ thường, số, dấu '-' hoặc '_' (tối đa 64 ký tự)."}), 400

    cfg = load_config()
    cfg["premium_services"] = _load_premium_services_from_db(cfg.get("premium_services", {}))
    if sid not in cfg["premium_services"]:
        return jsonify({"success": False, "msg": f"Dịch vụ '{sid}' không tồn tại."}), 404

    if "packages" not in cfg["premium_services"][sid]:
        cfg["premium_services"][sid]["packages"] = {}
    if pkg_id in cfg["premium_services"][sid]["packages"]:
        return jsonify({"success": False, "msg": f"Mã gói '{pkg_id}' đã tồn tại trong dịch vụ này."}), 400

    cfg["premium_services"][sid]["packages"][pkg_id] = {
        "id": pkg_id,
        "name": name,
        "duration": duration,
        "price": price,
        "price_formatted": format_currency_vnd(price),
        "badge": badge,
        "desc": desc,
        "active": True
    }
    _persist_premium_state_to_db(premium_services=cfg.get("premium_services"))
    save_config(cfg)
    return jsonify({"success": True, "msg": f"Đã thêm gói '{name}' vào dịch vụ '{sid}'!"})

@app.route("/api/admin/premium/package/delete", methods=["POST"])
@admin_required
def admin_delete_premium_package():
    data = safe_json_dict(request)
    sid = safe_str(data.get("service_id"), max_len=64).lower()
    pkg_id = safe_str(data.get("package_id"), max_len=64)

    cfg = load_config()
    cfg["premium_services"] = _load_premium_services_from_db(cfg.get("premium_services", {}))
    if sid in cfg["premium_services"]:
        pkgs = cfg["premium_services"][sid].get("packages", {})
        if pkg_id in pkgs:
            del pkgs[pkg_id]
            _persist_premium_state_to_db(premium_services=cfg.get("premium_services"))
            save_config(cfg)
            return jsonify({"success": True, "msg": f"Đã xóa gói '{pkg_id}'."})
    return jsonify({"success": False, "msg": "Không tìm thấy gói cần xóa."}), 404

@app.route("/api/admin/order/delivery-info", methods=["POST"])
@admin_required
def admin_set_delivery_info():
    data = safe_json_dict(request)
    oid = safe_str(data.get("order_id") or data.get("order_code"), max_len=64).upper()
    delivery_info = safe_str(data.get("delivery_info"), max_len=4000)
    status = safe_str(data.get("status"), max_len=32, default="COMPLETED").upper()

    if not oid:
        return jsonify({"success": False, "msg": "Thiếu mã đơn hàng."}), 400

    db = models.SessionLocal()
    try:
        db_order = db.query(models.Order).filter(models.Order.order_id == oid).with_for_update().first()
        if not db_order:
            return jsonify({"success": False, "msg": "Không tìm thấy đơn hàng."}), 404

        from routes.admin import admin_order_has_payment, _ADMIN_COMPLETE_STATES
        prior = str(db_order.status or "PENDING").upper()
        if prior == "COMPLETED" and status == prior and db_order.get_extra("delivery_info") == delivery_info:
            return jsonify({"success": True, "ok": True, "msg": "Đơn đã bàn giao."})
        if status != "COMPLETED" or prior not in _ADMIN_COMPLETE_STATES or not admin_order_has_payment(db_order) or not delivery_info:
            return jsonify({"success": False, "msg": "Đơn chưa thanh toán, đã kết thúc hoặc thiếu thông tin bàn giao."}), 409

        now_dt = models.now_gmt7()
        db_order.set_extra("delivery_info", delivery_info)
        db_order.status = status
        if status == "COMPLETED":
            db_order.partner_status = "SUCCESS"
            db_order.completed_at = db_order.completed_at or now_dt
        db_order.updated_at = now_dt
        db.commit()
        bcode = getattr(db_order, "batch_code", None) or db_order.get_extra("batch_code")
        if bcode:
            models.cleanup_or_sync_cart_batch(db, bcode)
    except Exception as exc:
        db.rollback()
        return jsonify({"success": False, "msg": f"Lỗi lưu bàn giao vào DB: {exc}"}), 500
    finally:
        db.close()

    invalidate_runtime_caches()
    return jsonify({"success": True, "ok": True, "msg": f"Đã bàn giao tài khoản và cập nhật trạng thái đơn #{oid}!"})


@app.route("/api/admin/check-auth")
def admin_check_auth():
    if not is_admin_authenticated():
        return jsonify({
            "ok": False,
            "is_admin": False,
            "success": False,
            "error": "Phiên đăng nhập hết hạn, vui lòng đăng nhập lại.",
            "need_login": True,
        }), 401
    expires_at = session.get("admin_expires_at")
    if not expires_at:
        tok_payload = verify_admin_auth_token(extract_admin_token_from_request(), return_payload=True)
        if isinstance(tok_payload, dict):
            expires_at = tok_payload.get("exp")
    origin_ok, origin_error = _check_admin_origin()
    if not origin_ok:
        return jsonify({"ok": False, "error": origin_error}), 403
    payload = {
        "ok": True,
        "is_admin": True,
        "success": True,
        "expires_at": expires_at,
    }
    csrf_token = get_admin_cookie_csrf_token()
    if csrf_token:
        payload["csrf_token"] = csrf_token
    if admin_2fa_enrollment_pending():
        payload["requires_2fa_enrollment"] = True
    response = jsonify(payload)
    response.headers["Cache-Control"] = "private, no-store"
    return response

# /api/admin/stats is registered via routes/admin.py (admin_bp.admin_get_stats)

_ORDER_ALLOWED_TRANSITIONS = {
    "PENDING": {"PENDING", "CANCELLED", "CANCELED", "EXPIRED", "FAILED", "MANUAL_REVIEW"},
    "PARTIAL_PAID": {"PARTIAL_PAID", "CANCELLED", "CANCELED", "EXPIRED", "FAILED", "REFUNDED", "MANUAL_REVIEW"},
    "PAID": {"PAID", "DISPATCHING", "PROCESSING", "COMPLETED", "DONE", "SUCCESS", "FAILED", "CANCELLED", "CANCELED", "REFUNDED", "MANUAL_REVIEW"},
    "DISPATCHING": {"DISPATCHING", "PAID", "PROCESSING", "COMPLETED", "DONE", "SUCCESS", "FAILED", "CANCELLED", "CANCELED", "REFUNDED", "MANUAL_REVIEW"},
    "PROCESSING": {"PROCESSING", "COMPLETED", "DONE", "SUCCESS", "FAILED", "CANCELLED", "CANCELED", "REFUNDED", "MANUAL_REVIEW"},
    "MANUAL_REVIEW": {"MANUAL_REVIEW", "PAID", "PROCESSING", "COMPLETED", "DONE", "SUCCESS", "CANCELLED", "CANCELED", "REFUNDED", "FAILED"},
    "COMPLETED": {"COMPLETED", "DONE", "SUCCESS", "REFUNDED"},
    "DONE": {"COMPLETED", "DONE", "SUCCESS", "REFUNDED"},
    "SUCCESS": {"COMPLETED", "DONE", "SUCCESS", "REFUNDED"},
    "CANCELLED": {"CANCELLED", "CANCELED", "REFUNDED"},
    "CANCELED": {"CANCELLED", "CANCELED", "REFUNDED"},
    "EXPIRED": {"EXPIRED", "PAID", "MANUAL_REVIEW"},
    "REFUNDED": {"REFUNDED"},
    "FAILED": {"FAILED", "PAID", "PROCESSING", "CANCELLED", "CANCELED", "REFUNDED", "MANUAL_REVIEW", "COMPLETED", "DONE", "SUCCESS"},
}


@app.route("/api/admin/order/update-status", methods=["POST"])
@admin_required
def admin_update_order_status():
    return _admin_update_order_status_impl(safe_json_dict(request))


def _admin_update_order_status_impl(data):
    oid = safe_str(data.get("order_id") or data.get("order_code"), max_len=64).upper()
    new_st = safe_str(data.get("status"), max_len=32).upper()
    force_transition = data.get("force") is True
    transition_reason = safe_str(data.get("reason") or data.get("note"), max_len=240)
    if not oid or not new_st:
        return jsonify({"success": False, "msg": "Thiếu mã đơn hoặc trạng thái mới"}), 400

    allowed_statuses = {
        "PENDING", "PARTIAL_PAID", "PAID", "DISPATCHING", "PROCESSING",
        "COMPLETED", "DONE", "SUCCESS", "FAILED", "EXPIRED",
        "CANCELLED", "CANCELED", "REFUNDED", "MANUAL_REVIEW",
    }
    if new_st not in allowed_statuses:
        return jsonify({"success": False, "msg": f"Trạng thái '{new_st}' không hợp lệ."}), 400

    voucher_restored = None
    prev_st = ""
    db = models.SessionLocal()
    try:
        db_order = db.query(models.Order).filter(models.Order.order_id == oid).with_for_update().first()
        if not db_order:
            return jsonify({"success": False, "msg": "Đơn không tồn tại"}), 404

        prev_st = str(db_order.status or "PENDING").strip().upper()
        from routes.admin import admin_order_has_payment
        complete_states = ("COMPLETED", "DONE", "SUCCESS")
        if new_st == prev_st or (new_st in complete_states and prev_st in complete_states):
            return jsonify({"ok": True, "success": True, "status": prev_st, "msg": "Đơn đã ở trạng thái yêu cầu."})
        allowed_next = _ORDER_ALLOWED_TRANSITIONS.get(prev_st, set())
        if new_st not in allowed_next or (
            new_st in ("PAID", "DISPATCHING", "PROCESSING", "COMPLETED", "DONE", "SUCCESS", "REFUNDED")
            and not admin_order_has_payment(db_order)
        ) or prev_st == "DISPATCHING":
            return jsonify({"ok": False, "success": False, "msg": f"Không thể chuyển trạng thái đơn từ {prev_st} sang {new_st} khi chưa đủ điều kiện."}), 409

        if new_st in ("CANCELLED", "CANCELED", "REFUNDED") and prev_st not in ("COMPLETED", "DONE", "SUCCESS", "REFUNDED"):
            v_res = models.refund_voucher_for_order_item(
                db, db_order, reason=transition_reason or f"Admin cập nhật trạng thái đơn #{oid} sang {new_st}"
            )
            if v_res.get("refunded") and int(v_res.get("amount") or 0) > 0:
                voucher_restored = v_res
        now_dt = models.now_gmt7()
        effective_st = new_st
        completed_flag = False
        msg_out = f"Đã cập nhật trạng thái đơn {oid} sang {new_st}"
        handled_locket_helper = False

        if new_st in ("COMPLETED", "DONE", "SUCCESS"):
            db_order.token = getattr(db_order, "token", None) or secrets.token_hex(16)
            if models.is_gift_order(db, db_order):
                try:
                    models.mark_gift_ready_by_order(db, oid)
                except Exception as gift_exc:
                    try:
                        db.rollback()
                    except Exception:
                        pass
                    logger.warning("mark_gift_ready_by_order failed on admin status update for %s: %s", oid, gift_exc)
                db_order.status = "PAID"
                db_order.partner_status = "GIFT_READY"
                db_order.paid_at = db_order.paid_at or now_dt
                db_order.updated_at = now_dt
                db.commit()
                effective_st = "PAID"
                completed_flag = False
                msg_out = f"Đã duyệt đơn quà tặng #{oid} — Chờ người nhận mở quà."
            else:
                stype = classify_order_service_type(db_order, oid) or ""
                if stype == "locket":
                    from services.fulfillment import complete_locket_order_in_db
                    lk_res = complete_locket_order_in_db(db, db_order, now_dt=now_dt, notify_customer=True)
                    handled_locket_helper = True
                    effective_st = str(lk_res.get("status") or "COMPLETED")
                    completed_flag = not bool(lk_res.get("is_gift_ready"))
                    msg_out = lk_res.get("msg") or f"Đã cập nhật trạng thái đơn {oid} sang {effective_st}"
                else:
                    db_order.status = new_st
                    db_order.partner_status = "SUCCESS"
                    db_order.paid_at = db_order.paid_at or now_dt
                    db_order.completed_at = db_order.completed_at or now_dt
                    db_order.updated_at = now_dt
                    db.commit()
                    completed_flag = True
        else:
            db_order.status = new_st
            db_order.updated_at = now_dt
            if new_st == "PAID":
                db_order.paid_at = db_order.paid_at or now_dt
            db.commit()

        if not handled_locket_helper:
            if effective_st in ("PAID", "COMPLETED", "DONE", "SUCCESS"):
                try:
                    from services.fulfillment import award_affiliate_commission_if_eligible
                    award_affiliate_commission_if_eligible(db, db_order)
                except Exception as aff_exc:
                    try:
                        db.rollback()
                    except Exception:
                        pass
                    logger.warning("Affiliate commission hook failed on admin status update for %s: %s", oid, aff_exc)
            bcode = getattr(db_order, "batch_code", None) or db_order.get_extra("batch_code")
            if bcode:
                try:
                    models.cleanup_or_sync_cart_batch(db, bcode)
                except Exception as batch_exc:
                    try:
                        db.rollback()
                    except Exception:
                        pass
                    logger.warning("Cart batch sync failed on admin status update for %s: %s", oid, batch_exc)
            if new_st in ("COMPLETED", "DONE", "SUCCESS"):
                try:
                    from services.telegram_customer_service import notify_customer_order_status
                    notify_customer_order_status(db_order, "COMPLETED" if completed_flag else "PAID")
                except Exception as notify_exc:
                    try:
                        db.rollback()
                    except Exception:
                        pass
                    logger.warning("Customer notify failed on admin status update for %s: %s", oid, notify_exc)
    except Exception as exc:
        db.rollback()
        logger.exception("admin_update_order_status DB error for %s: %s", oid, exc)
        return jsonify({"ok": False, "success": False, "msg": "Lỗi hệ thống khi cập nhật trạng thái đơn hàng."}), 500
    finally:
        db.close()

    try:
        from services.security_ops import log_admin_action
        log_admin_action(
            action="update_order_status",
            entity="order",
            entity_id=oid,
            before={"status": prev_st},
            after={"status": effective_st, "reason": transition_reason, "force": force_transition},
        )
    except Exception:
        pass

    invalidate_runtime_caches()
    if voucher_restored and int(voucher_restored.get("amount") or 0) > 0:
        msg_out += (
            f" và hoàn {int(voucher_restored['amount']):,}đ về voucher "
            f"{voucher_restored.get('code')} (còn {int(voucher_restored.get('remaining_after') or 0):,}đ)"
        )
    return jsonify({"success": True, "status": effective_st, "voucher_restored": voucher_restored, "msg": msg_out})

@app.route("/api/admin/order/accept", methods=["POST"])
@admin_required
def admin_accept_order():
    from routes.admin import approve_admin_order_in_db
    data = safe_json_dict(request)
    oid = safe_str(data.get("order_id") or data.get("order_code"), max_len=64).upper()
    payload, status_code = approve_admin_order_in_db(oid)
    return jsonify(payload), status_code


def _admin_push_order_db_core(oid: str, override_service_id=None):
    """DB-first atomic DISPATCHING push for Admin push routes (allows reclaiming stuck DISPATCHING > 180s)."""
    oid_up = safe_str(oid, max_len=64).upper()
    if not oid_up:
        return {"success": False, "ok": False, "msg": "Thiếu mã đơn hàng."}, 400

    parsed_override_sid = None
    if override_service_id is not None and str(override_service_id).strip() != "":
        from services.tangtim_client import parse_positive_tangtim_service_id
        parsed_override_sid = parse_positive_tangtim_service_id(override_service_id)
        if parsed_override_sid is None:
            return {
                "success": False,
                "ok": False,
                "msg": "Service ID đối tác phải là số nguyên dương hợp lệ trên TangTim.",
            }, 400

    db = models.SessionLocal()
    try:
        db_order = db.query(models.Order).filter_by(order_id=oid_up).with_for_update().first()
        if not db_order:
            return {"success": False, "ok": False, "msg": f"Không tìm thấy đơn #{oid_up}"}, 404

        cur_st = str(db_order.status or "PENDING").strip().upper()
        from routes.admin import admin_order_has_payment, admin_order_has_provider, _ADMIN_RETRY_STATES
        if cur_st not in _ADMIN_RETRY_STATES or not admin_order_has_payment(db_order) or admin_order_has_provider(db_order):
            return {"success": False, "ok": False, "msg": f"Đơn #{oid_up} chưa được đối soát hoặc không thể đẩy lại."}, 409
        stype = classify_order_service_type(db_order, oid_up) or "mxh"
        if stype not in ("chungsuc", "hotlike", "mxh", "locket"):
            return {"success": False, "ok": False, "msg": "Loại đơn không hỗ trợ đẩy tự động."}, 400

        if not models.claim_order_for_dispatch(oid_up, allowed_statuses=_ADMIN_RETRY_STATES, db=db):
            return {"success": False, "ok": False, "msg": "Đơn đang được tiến trình khác xử lý."}, 409
        db.commit()
        db.expire_all()
        db_order = db.get(models.Order, oid_up)

        if parsed_override_sid is not None and stype == "mxh":
            prev_pkg = str(db_order.package_id or "").strip()
            prev_tt_sid = db_order.get_extra("tangtim_service_id")
            if prev_pkg and prev_pkg != str(parsed_override_sid) and not db_order.get_extra("previous_package_id"):
                db_order.set_extra("previous_package_id", prev_pkg)
            if prev_tt_sid is not None and str(prev_tt_sid) != str(parsed_override_sid):
                db_order.set_extra("previous_tangtim_service_id", prev_tt_sid)
            db_order.package_id = str(parsed_override_sid)
            db_order.set_extra("tangtim_service_id", parsed_override_sid)
            db_order.set_extra("tangtim_error", None)
            db_order.set_extra("error_msg", None)
            db_order.set_extra("partner_push_error", None)
            db_order.cancel_reason = None
            db_order.updated_at = models.now_gmt7()
            db.commit()

        if stype == "locket":
            from services.fulfillment import complete_locket_order_in_db
            lk_res = complete_locket_order_in_db(db, db_order, now_dt=models.now_gmt7(), notify_customer=True)
            invalidate_runtime_caches()
            if lk_res.get("is_gift_ready"):
                return {"success": True, "ok": True, "result": lk_res["msg"], "msg": lk_res["msg"]}, 200
            return {
                "success": True,
                "ok": True,
                "result": "Đã hoàn thành đơn Locket Gold (DNS/Module VIP)",
                "msg": lk_res.get("msg") or f"Đã hoàn thành đơn Locket #{oid_up}!",
            }, 200

        order_dict = db_order.to_dict() if db_order else {"order_id": oid_up, "service_type": stype}

        if stype in ("chungsuc", "hotlike"):
            try:
                ok, res = autonhanh_process_order(order_dict, force=True, timeout=(2.0, 4.0), allow_retry=False)
            except TypeError:
                ok, res = autonhanh_process_order(order_dict, force=True)
        elif stype == "mxh":
            try:
                ok, res = tangtim_process_order(order_dict, timeout=(2.0, 4.0))
            except TypeError:
                ok, res = tangtim_process_order(order_dict)
        else:
            return {"success": False, "ok": False, "msg": "Loại đơn không hỗ trợ đẩy tự động."}, 400

        was_paid_before_push = (
            cur_st == "PAID"
            or getattr(db_order, "paid_at", None) is not None
            or bool(getattr(db_order, "bank_trans_id", None))
        )
        # Ensure order never stays stuck in DISPATCHING after synchronous partner call returns
        db_after = models.SessionLocal()
        try:
            row_after = db_after.get(models.Order, oid_up)
            if row_after and str(row_after.status or "").upper() == "DISPATCHING":
                if ok:
                    row_after.status = "PROCESSING"
                    row_after.partner_status = "PROCESSING"
                else:
                    is_cust_err = bool(row_after.get_extra("needs_customer_update"))
                    row_after.status = "PAID" if (was_paid_before_push and not is_cust_err) else "FAILED"
                    row_after.partner_status = "FAILED"
                    row_after.set_extra("error_msg", str(res))
                    row_after.set_extra("partner_push_error", str(res))
                    row_after.cancel_reason = str(res)[:500]
                row_after.updated_at = models.now_gmt7()
                db_after.commit()
                if not ok and row_after and not row_after.get_extra("fail_alert_sent"):
                    try:
                        from services.telegram_bot import send_admin_order_alert
                        send_admin_order_alert(
                            oid_up,
                            "LỖI ĐẨY ĐƠN ĐỐI TÁC (GIỮ TRẠNG THÁI ĐÃ THANH TOÁN)",
                            f"Lỗi: {str(res)[:250]} | Vào Admin bấm Đẩy lại.",
                        )
                        row_after.set_extra("fail_alert_sent", True)
                        db_after.commit()
                    except Exception:
                        pass
                bcode = getattr(row_after, "batch_code", None) or row_after.get_extra("batch_code")
                if bcode:
                    models.cleanup_or_sync_cart_batch(db_after, bcode)
        finally:
            db_after.close()

        invalidate_runtime_caches()
        if ok:
            return {"success": True, "ok": True, "result": res, "msg": f"Đã đẩy đơn #{oid_up} sang đối tác thành công!"}, 200
        return {"success": False, "ok": False, "result": res, "msg": f"Thất bại: {res}"}, 400
    except Exception as exc:
        db.rollback()
        return {"success": False, "ok": False, "msg": str(exc)}, 500
    finally:
        db.close()


@app.route("/api/admin/order/push", methods=["POST"])
@admin_required
def admin_push_order():
    data = safe_json_dict(request)
    oid = safe_str(data.get("order_id") or data.get("order_code"), max_len=64).upper()
    override_sid = data.get("override_service_id")
    if override_sid is None or str(override_sid).strip() == "":
        override_sid = data.get("tangtim_service_id") or data.get("service_id")
    payload, sc = _admin_push_order_db_core(oid, override_service_id=override_sid)
    return jsonify(payload), sc

# /api/admin/order/delete is registered via routes/admin.py (admin_bp.admin_delete_order_bp)

@app.route("/api/admin/check-bank", methods=["POST"])
@admin_required
def admin_manual_check_bank():
    from services.bank import fetch_and_sync_zalopay_bank, get_last_bank_scan_at, get_last_bank_scan_state

    deadline_ts = time.monotonic() + 12.5
    try:
        res = fetch_and_sync_zalopay_bank(force=True, deadline_ts=deadline_ts)
    except TypeError:
        res = fetch_and_sync_zalopay_bank(force=True)
    if not isinstance(res, dict):
        res = {"status": "error", "error": "Phản hồi kiểm tra ngân hàng không hợp lệ."}
    out = dict(res)
    st = str(out.get("status") or "").strip().lower()
    is_ok = st in ("success", "skipped") and out.get("ok") is not False and out.get("success") is not False
    out["ok"] = is_ok
    out["success"] = is_ok
    if not is_ok and not out.get("error") and out.get("msg"):
        out["error"] = out["msg"]
    if not is_ok and not out.get("msg") and out.get("error"):
        out["msg"] = out["error"]
    out.setdefault("last_success_scan_at", get_last_bank_scan_at())
    out["last_bank_scan_state"] = get_last_bank_scan_state()
    return jsonify(out)

# ==========================================
# ADMIN CONFIGURATIONS (ALL 3 SERVICES)
# ==========================================
@app.route("/api/admin/config", methods=["GET"])
@admin_required
def admin_get_config():
    cfg = load_config()
    cfg_copy = mask_config_secrets(cfg if isinstance(cfg, dict) else {})
    services_enabled = get_services_enabled(cfg_copy.get("services_enabled"))
    cfg_copy["services_enabled"] = services_enabled
    cfg_copy["market_enabled"] = services_enabled.get("premium", True)
    cfg_copy["premium_services"] = _load_premium_services_from_db(cfg_copy.get("premium_services", {}))
    live_mode = str(request.args.get("live") or "").strip().lower() in ("1", "true", "yes")
    try:
        hotlike_status = _get_public_hotlike_service_status(force_refresh=live_mode, allow_remote=live_mode)
    except TypeError:
        hotlike_status = _get_public_hotlike_service_status()
    cfg_copy["hotlike_service_status"] = hotlike_status
    return jsonify({
        "success": True,
        "config": cfg_copy,
        "hotlike_service_status": hotlike_status
    })

@app.route("/api/admin/chungsuc/config", methods=["POST"])
@admin_required
def admin_update_chungsuc_config():
    data = safe_json_dict(request)
    if "packages" in data and not isinstance(data["packages"], dict):
        return jsonify({"success": False, "msg": "Danh sách gói Chung Sức không hợp lệ."}), 400
    if "autonhanh" in data and not isinstance(data["autonhanh"], dict):
        return jsonify({"success": False, "msg": "Cấu hình AutoNhanh không hợp lệ."}), 400
    cfg = load_config()
    if "packages" in data:
        cfg["chungsuc_packages"] = merge_preserving_existing(cfg.get("chungsuc_packages", {}), data["packages"])
    if isinstance(data.get("autonhanh"), dict):
        an = cfg.setdefault("autonhanh", {})
        for k, v in data["autonhanh"].items():
            if k in ("password", "api_token", "token") and (is_masked_secret(v) or not str(v or "").strip()):
                continue
            an[k] = v
    save_config(cfg)
    return jsonify({"success": True, "msg": "Cập nhật cấu hình Chung Sức thành công!"})


@app.route("/api/admin/hotlike/config", methods=["POST"])
@admin_required
def admin_update_hotlike_config():
    data = safe_json_dict(request)
    if not data:
        return jsonify({"success": False, "msg": "Dữ liệu cấu hình không hợp lệ."}), 400
    services = data.get("services")
    if not isinstance(services, dict):
        return jsonify({"success": False, "msg": "Cấu hình dịch vụ Tăng Hot không hợp lệ."}), 400

    cfg = load_config()
    existing_settings = cfg.get("hotlike_services")
    if not isinstance(existing_settings, dict):
        existing_settings = {}
        cfg["hotlike_services"] = existing_settings

    updated_services = {}
    for service_id in ("fire", "moment"):
        service = services.get(service_id)
        if not isinstance(service, dict):
            return jsonify({"success": False, "msg": "Thiếu cấu hình một loại dịch vụ Tăng Hot."}), 400

        enabled = service.get("enabled")
        minimum = service.get("min_quantity")
        mother_price = service.get("mother_price_per_thousand")
        markup = service.get("markup_percent")
        if not isinstance(enabled, bool):
            return jsonify({"success": False, "msg": "Trạng thái dịch vụ phải là bật hoặc tắt."}), 400
        if isinstance(minimum, bool) or not isinstance(minimum, int) or minimum < 2000 or minimum > 10_000_000:
            return jsonify({"success": False, "msg": "Số like tối thiểu phải là số nguyên từ 2.000 trở lên."}), 400
        if isinstance(mother_price, bool) or not isinstance(mother_price, int) or mother_price < 0 or mother_price > 100_000_000:
            return jsonify({"success": False, "msg": "Giá web mẹ phải là số nguyên không âm."}), 400
        if isinstance(markup, bool) or not isinstance(markup, int) or not 0 <= markup <= 1000:
            return jsonify({"success": False, "msg": "Mức tăng giá phải từ 0% đến 1.000%."}), 400

        updated_services[service_id] = {
            "enabled": enabled,
            "min_quantity": minimum,
            "mother_price_per_thousand": mother_price,
            "markup_percent": markup,
            "provider_service_id": (
                existing_settings.get(service_id, {}).get("provider_service_id", "")
                if isinstance(existing_settings.get(service_id), dict)
                else ""
            )
        }

    threshold = data.get("balance_alert_threshold")
    if isinstance(threshold, bool) or not isinstance(threshold, int) or threshold < 0 or threshold > 500_000_000:
        return jsonify({"success": False, "msg": "Ngưỡng cảnh báo số dư phải là số nguyên không âm."}), 400

    prev_fire_enabled = (
        bool((existing_settings.get("fire") or {}).get("enabled", True))
        if isinstance(existing_settings.get("fire"), dict)
        else True
    )
    prev_moment_enabled = (
        bool((existing_settings.get("moment") or {}).get("enabled", True))
        if isinstance(existing_settings.get("moment"), dict)
        else True
    )

    for service_id, service in updated_services.items():
        saved = existing_settings.get(service_id)
        if not isinstance(saved, dict):
            saved = {}
            existing_settings[service_id] = saved
        saved.update(service)
        saved.pop("price_tiers", None)
    existing_settings["balance_alert_threshold"] = threshold

    autonhanh = data.get("autonhanh", {})
    if autonhanh is not None and not isinstance(autonhanh, dict):
        return jsonify({"success": False, "msg": "Thông tin AutoNhanh không hợp lệ."}), 400
    if isinstance(autonhanh, dict):
        saved_autonhanh = cfg.get("autonhanh")
        if not isinstance(saved_autonhanh, dict):
            saved_autonhanh = {}
            cfg["autonhanh"] = saved_autonhanh
        username = autonhanh.get("username")
        password = autonhanh.get("password")
        api_token = autonhanh.get("api_token")
        if username is not None:
            if not isinstance(username, str) or len(username.strip()) > 128:
                return jsonify({"success": False, "msg": "Tài khoản AutoNhanh không hợp lệ."}), 400
            if username.strip():
                saved_autonhanh["username"] = username.strip()
        if password is not None:
            if not isinstance(password, str) or len(password) > 256:
                return jsonify({"success": False, "msg": "Mật khẩu AutoNhanh không hợp lệ."}), 400
            if password.strip() and not is_masked_secret(password):
                saved_autonhanh["password"] = password
        if api_token is not None:
            if not isinstance(api_token, str) or len(api_token.strip()) > 512:
                return jsonify({"success": False, "msg": "API Token AutoNhanh không hợp lệ."}), 400
            if api_token.strip() and not is_masked_secret(api_token):
                saved_autonhanh["api_token"] = api_token.strip()

    if not save_config(cfg):
        return jsonify({"success": False, "msg": "Không lưu được cấu hình vào PostgreSQL hoặc /tmp."}), 500

    new_fire_enabled = bool(updated_services["fire"]["enabled"])
    new_moment_enabled = bool(updated_services["moment"]["enabled"])
    reopened_hl: list[tuple[str, str]] = []
    if (not prev_fire_enabled) and new_fire_enabled:
        reopened_hl.append(("fire", "Tăng Hot Lửa Liên Quân"))
    if (not prev_moment_enabled) and new_moment_enabled:
        reopened_hl.append(("moment", "Tăng Tim Khoảnh Khắc Liên Quân"))
    if (not prev_fire_enabled or not prev_moment_enabled) and (new_fire_enabled and new_moment_enabled):
        reopened_hl.append(("hotlike", "Tăng Hot Liên Quân"))
    elif (not prev_fire_enabled and not prev_moment_enabled) and (new_fire_enabled or new_moment_enabled):
        reopened_hl.append(("hotlike", "Tăng Hot Liên Quân"))
    if reopened_hl:
        try:
            from services.telegram_customer_service import notify_maintenance_reopen_for_service

            for sk, lbl in reopened_hl:
                try:
                    notify_maintenance_reopen_for_service(sk, lbl)
                except Exception as exc:
                    logger.warning("notify_maintenance_reopen_for_service failed safely for %s: %s", sk, exc)
        except Exception as exc:
            logger.warning("Hotlike reopen notifier import failed safely: %s", exc)
    return jsonify({"success": True, "msg": "Đã lưu cấu hình Tăng Hot."})


@app.route("/api/admin/locket/login", methods=["POST"])
@admin_required
def admin_locket_login():
    data = safe_json_dict(request)
    email = safe_str(data.get("email"), max_len=256)
    pwd = safe_str(data.get("password"), max_len=256)
    if not email or not pwd:
        return jsonify({"success": False, "msg": "Vui lòng nhập Email và Mật khẩu Locket."}), 400

    try:
        fb_key = (os.environ.get("FIREBASE_WEB_API_KEY") or load_config().get("api_tokens", {}).get("firebase_web_api_key") or "").strip()
        if not fb_key:
            return jsonify({"success": False, "msg": "Chưa cấu hình FIREBASE_WEB_API_KEY trên máy chủ."}), 400
        url = f"https://www.googleapis.com/identitytoolkit/v3/relyingparty/verifyPassword?key={fb_key}"
        headers = {
            "X-Ios-Bundle-Identifier": "com.locket.Locket",
            "User-Agent": "Locket/2283 CFNetwork/3896.100.1.2.1 Darwin/27.0.0",
        }
        res = pooled_post(
            url,
            headers=headers,
            json={"email": email, "password": pwd, "returnSecureToken": True},
            requests_mod=requests,
            timeout=DEFAULT_HTTP_TIMEOUT,
        )
        from services.partner_http import safe_parse_json_response
        ok_j, res_data, parse_err = safe_parse_json_response(
            res,
            partner_name="Locket",
            url=url,
            secret_values=(pwd,),
        )
        if not ok_j or not isinstance(res_data, dict):
            return jsonify({"success": False, "msg": parse_err or "Máy chủ Locket phản hồi không hợp lệ."}), 502
        if not res.ok:
            err_code = res_data.get("error", {}).get("message", "Đăng nhập thất bại")
            trans = {
                "EMAIL_NOT_FOUND": "Email này chưa được đăng ký tài khoản Locket.",
                "INVALID_PASSWORD": "Mật khẩu không chính xác.",
                "USER_DISABLED": "Tài khoản Locket đã bị vô hiệu hóa.",
            }
            msg = trans.get(err_code, f"Lỗi từ Locket: {err_code}")
            return jsonify({"success": False, "msg": msg}), 400

        id_token = res_data.get("idToken")
        refresh_token = res_data.get("refreshToken")

        cfg = load_config()
        locket_cfg = cfg.setdefault("locket", {})
        locket_cfg["bearer_token"] = id_token
        if refresh_token:
            locket_cfg["refresh_token"] = refresh_token
        api_toks = cfg.setdefault("api_tokens", {})
        api_toks["locket_bearer"] = id_token
        save_config(cfg)

        return jsonify({
            "success": True,
            "msg": "Đăng nhập thành công! Đã tự động cập nhật Locket Bearer Token.",
        })
    except Exception as e:
        app.logger.exception("Locket login upstream error: %s", e)
        return jsonify({"success": False, "msg": "Lỗi kết nối máy chủ, vui lòng thử lại sau."}), 500


@app.route("/api/admin/tokens/import-locket-raw", methods=["POST"])
@admin_required
def import_locket_raw_token():
    data = safe_json_dict(request)
    raw_text = safe_str(data.get("text"), max_len=20000)
    if not raw_text:
        return jsonify({"success": False, "msg": "Vui lòng dán nội dung gói tin HTTP Catcher."}), 400

    auth_match = re.search(r"authorization:\s*(Bearer\s+[A-Za-z0-9_\-\.]+)", raw_text, re.IGNORECASE)
    appcheck_match = re.search(r"x-firebase-appcheck:\s*([A-Za-z0-9_\-\.]+)", raw_text, re.IGNORECASE)
    iid_match = re.search(r"firebase-instance-id-token:\s*([^\s\r\n]+)", raw_text, re.IGNORECASE)

    extracted_bearer = auth_match.group(1).strip() if auth_match else ""
    if not extracted_bearer:
        jwt_match = re.search(r"(Bearer\s+eyJ[A-Za-z0-9_\-]+\.eyJ[A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]+)", raw_text)
        if jwt_match:
            extracted_bearer = jwt_match.group(1).strip()

    extracted_appcheck = appcheck_match.group(1).strip() if appcheck_match else ""
    extracted_iid = iid_match.group(1).strip() if iid_match else ""

    if not extracted_bearer and not extracted_appcheck:
        return jsonify({"success": False, "msg": "Không tìm thấy header Authorization hoặc X-Firebase-AppCheck trong gói tin."}), 400

    cfg = load_config()
    locket_cfg = cfg.setdefault("locket", {})
    api_toks = cfg.setdefault("api_tokens", {})
    if extracted_bearer:
        locket_cfg["bearer_token"] = extracted_bearer
        api_toks["locket_bearer"] = extracted_bearer
    if extracted_appcheck:
        locket_cfg["appcheck_token"] = extracted_appcheck
        api_toks["firebase_appcheck"] = extracted_appcheck
    if extracted_iid:
        api_toks["firebase_instance_id_token"] = extracted_iid
    save_config(cfg)

    return jsonify({
        "success": True,
        "msg": "Đã bóc tách và lưu Authorization & AppCheck từ gói tin thành công!",
    })

@app.route("/api/admin/mxh/config", methods=["POST"])
@admin_required
def admin_update_mxh_config():
    data = safe_json_dict(request)
    if "sale_campaign" in data and not isinstance(data["sale_campaign"], dict):
        return jsonify({"success": False, "msg": "Cấu hình khuyến mãi không hợp lệ."}), 400
    if "tangtim" in data and not isinstance(data["tangtim"], dict):
        return jsonify({"success": False, "msg": "Cấu hình TangTim không hợp lệ."}), 400
    cfg = load_config()
    if isinstance(data.get("tangtim"), dict):
        from services.partner_http import clean_secret_value, normalize_mxh_api_url

        tt = cfg.setdefault("tangtim", {})
        for k, v in data["tangtim"].items():
            if k == "api_key":
                if is_masked_secret(v) or not str(v or "").strip():
                    continue
                tt["api_key"] = clean_secret_value(v)
            elif k == "api_url":
                tt["api_url"] = normalize_mxh_api_url(v, "https://tangtim.vn/api/v2")
            else:
                tt[k] = v
    if "sale_campaign" in data:
        cfg["sale_campaign"] = merge_preserving_existing(cfg.get("sale_campaign", {}), data["sale_campaign"])
    save_config(cfg)
    return jsonify({"success": True, "msg": "Cập nhật cấu hình MXH thành công!"})


@app.route("/api/admin/mxh/test-connection", methods=["POST"])
@app.route("/api/admin/tangtim/test-connection", methods=["POST"])
@admin_required
def admin_test_mxh_connection():
    """Read-only MXH partner connectivity check (calls `balance` or `services`, never `add`)."""
    from services.partner_http import clean_secret_value, diagnose_mxh_connection

    payload = safe_json_dict(request)
    cfg = load_config() or {}
    tt_cfg = cfg.get("tangtim", {}) if isinstance(cfg, dict) else {}

    raw_url = payload.get("api_url") if isinstance(payload, dict) else ""
    raw_key = payload.get("api_key") if isinstance(payload, dict) else ""
    if is_masked_secret(raw_key):
        raw_key = ""
    raw_action = (payload.get("action") if isinstance(payload, dict) else "") or "balance"
    usd_rate = float(tt_cfg.get("usd_rate") or 25500)

    diag = diagnose_mxh_connection(
        api_url=str(raw_url or "").strip(),
        api_key=clean_secret_value(raw_key),
        action=str(raw_action).strip().lower(),
        usd_rate=usd_rate,
        cfg=cfg,
        requests_mod=requests,
        timeout=(4, 8),
    )

    if diag.get("ok") and diag.get("action_tested") == "balance" and diag.get("balance_vnd") is not None:
        try:
            tt_store = cfg.setdefault("tangtim", {})
            tt_store["last_balance_vnd"] = diag["balance_vnd"]
            tt_store["last_balance"] = diag.get("balance_usd")
            tt_store["last_check_time"] = models.now_gmt7().strftime("%Y-%m-%d %H:%M:%S")
            save_config(cfg, sync_github=False)
        except Exception:
            pass

    return jsonify(diag), 200

@app.route("/api/admin/margin", methods=["POST"])
@app.route("/api/admin/tangtim/margin", methods=["POST"])
@admin_required
def admin_update_margin():
    """Cài đặt % chênh lệch giá so với máy chủ TangTim (Ví dụ: +50% = x1.5, +100% = x2.0)."""
    data = safe_json_dict(request)
    raw_mp = data.get("margin_percent", 50)
    margin_percent = safe_float(raw_mp, default=float("nan"), min_v=0.0, max_v=1000.0)
    if margin_percent != margin_percent:  # NaN check
        return jsonify({"success": False, "msg": "Tỷ lệ % không hợp lệ!"}), 400

    cfg = load_config()
    cfg.setdefault("tangtim", {})["margin_percent"] = margin_percent
    cfg = recalculate_service_prices(cfg)
    save_config(cfg)
    return jsonify({
        "success": True,
        "msg": f"Đã cập nhật tỷ lệ chênh lệch giá thành +{margin_percent:g}% cho toàn bộ {len(cfg.get('services', []))} dịch vụ!",
        "margin_percent": margin_percent
    })

@app.route("/api/admin/chungsuc/adjust-percent", methods=["POST"])
@admin_required
def admin_adjust_chungsuc_percent():
    """Tăng / giảm giá toàn bộ gói Chung Sức theo % (Ví dụ: +10%, +20%, -10%)."""
    data = safe_json_dict(request)
    pct = safe_float(data.get("percent"), default=float("nan"), min_v=-95.0, max_v=1000.0)
    if pct != pct or pct == 0:
        return jsonify({"success": False, "msg": "Tỷ lệ % không hợp lệ (khác 0 và trong khoảng -95% đến +1000%)!"}), 400

    cfg = load_config()
    pkgs = cfg.get("chungsuc_packages", {})
    mult = 1.0 + (pct / 100.0)
    for k, p in pkgs.items():
        old_p = int(p.get("price", 0))
        new_p = max(1000, int(round((old_p * mult) / 1000.0) * 1000))
        p["price"] = new_p
        p["price_formatted"] = f"{new_p:,}đ".replace(",", ".")
    save_config(cfg)
    sign = "+" if pct > 0 else ""
    return jsonify({
        "success": True,
        "msg": f"Đã điều chỉnh giá toàn bộ gói Chung Sức theo {sign}{pct:g}%!",
        "packages": pkgs
    })

@app.route("/api/admin/mxh/sync-services", methods=["POST"])
@admin_required
def admin_sync_mxh_services():
    _MXH_LAST_ERROR_TLS.services = ""
    raw_services = tangtim_fetch_all_services()
    if not raw_services or not isinstance(raw_services, list):
        detail_err = getattr(_MXH_LAST_ERROR_TLS, "services", "") or "Không thể kết nối máy chủ TangTim."
        return jsonify({"success": False, "msg": detail_err}), 502

    cfg = load_config()
    tt_cfg = cfg.get("tangtim", {})
    margin_percent = float(tt_cfg.get("margin_percent", 50))
    multiplier = 1.0 + (margin_percent / 100.0)
    usd_rate = float(tt_cfg.get("usd_rate", 25500))

    # Lưu lại trạng thái bật/tắt (active / admin_disabled) & tên hiển thị tiếng Việt hiện tại của admin
    existing_services = cfg.get("services", [])
    existing_map = {str(s.get("id") or s.get("service_id")): s for s in existing_services if isinstance(s, dict)}
    admin_disabled_map = {
        sid_k: (
            bool(s_val.get("admin_disabled"))
            if "admin_disabled" in s_val
            else (s_val.get("active", True) is False and s_val.get("upstream_available", True) is not False)
        )
        for sid_k, s_val in existing_map.items()
    }

    from services.tangtim_client import is_mxh_test_service, lock_mxh_test_service

    new_services = []
    seen_ids = set()

    for s in raw_services:
        sid = int(s.get("service") or s.get("service_id") or 0)
        name = clean_mxh_service_name(s.get("name", ""))
        cat = str(s.get("category", "")).strip()

        # Bỏ qua tuyệt đối toàn bộ gói Vip Like / Gói tháng
        if is_vip_like_or_monthly(name, cat):
            continue
        plat, action = classify_service(cat, name)

        rate_usd = float(s.get("rate") or 0)
        base_price = round(rate_usd * usd_rate / 1000.0, 4)
        pricing = compute_clean_mxh_pricing(max(0.01, base_price * multiplier))
        sell_price = pricing["price_per_unit"]

        raw_desc = s.get("description") or s.get("details") or ""
        w_info = parse_mxh_warranty(raw_desc, name)
        clean_desc = clean_service_description(raw_desc, name, sid)
        origin = detect_service_origin(cat, name, clean_desc)

        sid_str = str(sid)
        seen_ids.add(sid_str)
        old_s = existing_map.get(sid_str) or {}
        is_admin_disabled = admin_disabled_map.get(sid_str, False)
        is_active = False if is_admin_disabled else True

        raw_min = int(s.get("min") or 10)
        raw_max = int(s.get("max") or 1000000)
        if s.get("action") == "comment" or "bình luận" in str(s.get("category", "")).lower() or "comment" in str(name).lower():
            eff_min = raw_min
        else:
            eff_min = 1000 if (raw_max >= 1000 and raw_min <= 1000) else raw_min

        entry = {
            "id": sid_str,
            "service_id": sid,
            "name": old_s.get("name") or name,
            "category": cat,
            "platform": plat,
            "action": action,
            "origin": origin,
            "description": clean_desc,
            "has_warranty": bool(w_info["has_warranty"]),
            "warranty_label": _format_mxh_warranty_label(w_info),
            "rate_usd_per_1k": rate_usd,
            "base_price": base_price,
            "cost_price": base_price,
            "price_per_unit": pricing["price_per_unit"],
            "price_per_1k": pricing["price_per_1k"],
            "price_label": pricing["price_label"],
            "price_1k_label": pricing["price_1k_label"],
            "price_formatted": pricing["price_formatted"],
            "min": eff_min,
            "max": raw_max,
            "raw_min": raw_min,
            "refill": bool(s.get("refill", False)),
            "active": is_active,
            "admin_disabled": is_admin_disabled,
            "upstream_available": True,
            "is_maintenance": False
        }
        if old_s.get("custom_name"):
            entry["custom_name"] = old_s["custom_name"]
        if is_mxh_test_service(s) or is_mxh_test_service(old_s):
            entry["is_test"] = True
        lock_mxh_test_service(entry)
        new_services.append(entry)

    # Giữ lại các gói không còn trên upstream nhưng đánh dấu upstream_available=False (ẩn khỏi khách, giữ nguyên hàng)
    for sid_str, old_s in existing_map.items():
        if sid_str not in seen_ids and not is_vip_like_or_monthly(old_s.get("name"), old_s.get("category")):
            preserved = dict(old_s)
            preserved.setdefault("admin_disabled", admin_disabled_map.get(sid_str, False))
            if sid_str.isdigit():
                preserved["upstream_available"] = False
                preserved["active"] = False
            new_services.append(preserved)

    cfg["services"] = new_services
    cfg = recalculate_service_prices(cfg)
    save_config(cfg)
    return jsonify({"success": True, "msg": f"Đã đồng bộ và tính giá (+{margin_percent:g}%) cho {len(cfg.get('services', []))} dịch vụ!"})

# /api/admin/announcement is registered via routes/admin.py (admin_bp.admin_popup_announcement_bp)


@app.route("/api/admin/config/payment", methods=["POST"])
@admin_required
def admin_update_payment_config():
    data = safe_json_dict(request)
    cfg = load_config()
    pay = cfg.setdefault("payment", {})
    for k in ["bank_id", "bank_name", "account_number", "account_name", "display_name", "phone"]:
        if k in data:
            pay[k] = safe_str(data[k], max_len=128)

    tapi = pay.setdefault("thueapibank", {})
    incoming_keys = []
    if "bank_api_key" in data:
        incoming_keys.append(safe_str(data.get("bank_api_key"), max_len=512))
    if "thueapibank_token" in data:
        incoming_keys.append(safe_str(data.get("thueapibank_token"), max_len=512))
    if isinstance(data.get("thueapibank"), dict):
        for k, v in data["thueapibank"].items():
            if k == "token":
                incoming_keys.append(safe_str(v, max_len=512))
                continue
            if k == "signature" and (is_masked_secret(v) or not str(v or "").strip()):
                continue
            tapi[k] = v

    # Preserve existing saved Bank API key when submitted value is empty or masked ('••••' / '****')
    new_bank_key = ""
    for cand in incoming_keys:
        c = str(cand or "").strip()
        if c and not is_masked_secret(c):
            new_bank_key = c
            break
    if new_bank_key:
        pay["bank_api_key"] = new_bank_key
        pay["thueapibank_token"] = new_bank_key
        tapi["token"] = new_bank_key

    save_config(cfg)
    bank_api_status = {}
    try:
        import services.bank as bank_svc
        status_fn = getattr(bank_svc, "get_bank_api_key_status", None)
        if callable(status_fn):
            bank_api_status = status_fn(cfg) or {}
    except Exception:
        bank_api_status = {}
    return jsonify({
        "success": True,
        "ok": True,
        "msg": "Cập nhật thông tin ngân hàng thành công!",
        "bank_api_status": bank_api_status,
    })

@app.route("/api/admin/config/telegram", methods=["POST"])
@admin_required
def admin_update_telegram_config():
    data = safe_json_dict(request)
    cfg = load_config()
    tg = cfg.setdefault("telegram", {})
    tg.pop("bot_token", None)
    tg.pop("webhook_secret", None)
    tg.pop("customer_webhook_secret", None)
    if "chat_id" in data:
        tg["chat_id"] = safe_str(data["chat_id"], max_len=64)
    if "enabled" in data:
        tg["enabled"] = bool(data["enabled"])
    save_config(cfg)

    webhook_res = None
    bot_token = str(os.getenv("TELEGRAM_BOT_TOKEN") or "").strip()
    if bot_token and data.get("auto_setup_webhook", True) is not False:
        try:
            trusted_base = resolve_trusted_public_base_url()
            if trusted_base:
                from services.telegram_admin_bot import setup_telegram_webhook_and_commands
                webhook_res = setup_telegram_webhook_and_commands(trusted_base, cfg=cfg)
        except Exception:
            webhook_res = None

    return jsonify({
        "success": True,
        "msg": "Cập nhật Telegram; Bot Token lấy từ TELEGRAM_BOT_TOKEN.",
        "webhook": webhook_res,
    })

@app.route("/api/admin/config/telegram/test", methods=["POST"])
@admin_required
def admin_test_telegram():
    ok = send_telegram_msg("🤖 <b>[TEST TELEGRAM BOT]</b>\nKết nối từ DTHub hoạt động bình thường 100%!")
    if ok:
        return jsonify({"success": True, "msg": "Đã gửi tin nhắn test đến Telegram!"})
    return jsonify({"success": False, "msg": "Chưa bật Telegram hoặc thiếu Bot Token / Chat ID."}), 400

@app.route("/api/admin/config/password", methods=["POST"])
@admin_required
def admin_update_password():
    from werkzeug.security import generate_password_hash
    data = safe_json_dict(request)
    new_pwd = safe_str(data.get("password"), max_len=256)
    if not new_pwd or is_masked_secret(new_pwd):
        return jsonify({"success": False, "msg": "Mật khẩu không được để trống"}), 400
    problems = admin_password_problems(new_pwd)
    if problems:
        return jsonify({"success": False, "msg": "Mật khẩu quản trị quá yếu: " + ", ".join(problems) + "."}), 400
    if os.environ.get("ADMIN_PASSWORD"):
        return jsonify({"success": False, "msg": "Mật khẩu được quản lý bởi biến môi trường ADMIN_PASSWORD."}), 400
    cfg = load_config()
    cfg["admin_password"] = generate_password_hash(new_pwd)
    save_config(cfg)
    try:
        from services.security_ops import log_admin_action
        log_admin_action(action="change_admin_password", entity="admin_config", entity_id="admin", after={"hashed": True})
    except Exception:
        pass
    return jsonify({"success": True, "msg": "Đã đổi mật khẩu Admin thành công!"})

@app.route("/api/admin/config/shop", methods=["POST"])
@admin_required
def admin_update_shop_config():
    data = safe_json_dict(request)
    cfg = load_config()
    shop = cfg.setdefault("shop_info", {})
    for k in ["support_zalo", "support_phone", "support_telegram", "announcement", "guarantee_policy"]:
        if k in data:
            shop[k] = safe_str(data[k], max_len=1000)
    save_config(cfg)
    return jsonify({"success": True, "msg": "Cập nhật thông tin shop thành công!"})

# /api/admin/config/github, /api/admin/github-sync, /api/order/create, /api/payment/check are registered via blueprints.


# ==========================================
# COMPATIBILITY ROUTES FOR SUKIENCHUNGSUC, UPLOCKET & TESTWEB
# ==========================================
@app.route("/api/order/status/<order_id>")
def order_status_compat(order_id):
    from routes.orders import check_order_status
    return check_order_status(order_id)

@app.route("/api/payment-info")
def payment_info_compat():
    cfg = load_config()
    pay = cfg.get("payment", {})
    return jsonify({
        "success": True,
        "bank_id": pay.get("bank_id") or "970454",
        "bank_name": pay.get("bank_name") or "Ngân Hàng Bản Việt (BVBank - ZaloPay)",
        "account_number": pay.get("account_number") or payment_default("account_number"),
        "account_name": pay.get("account_name") or payment_default("account_name"),
        "phone": pay.get("phone") or payment_default("phone")
    })

@app.route("/api/locket/status")
def locket_status_compat():
    return jsonify({"ok": True, "status": "online"})

@app.route("/api/payment/check-user-paid")
def check_user_paid():
    from routes.orders import get_client_ip
    if not _check_locket_oracle_rate_limit(get_client_ip(), has_phone=True):
        return jsonify({"success": False, "paid": False, "msg": "Quá nhiều yêu cầu, vui lòng thử lại sau 1 phút."}), 429
    u = safe_str(request.args.get("username"), max_len=128).lower()
    if not u:
        return jsonify({"success": False, "paid": False})
    db = models.SessionLocal()
    try:
        from sqlalchemy import func
        o = (
            db.query(models.Order)
            .filter(
                func.lower(models.Order.username) == u,
                models.Order.status.in_(["PAID", "PROCESSING", "COMPLETED"]),
            )
            .order_by(models.Order.created_at.desc())
            .first()
        )
        if o:
            safe_order = models.mask_public_lookup_payload(o.sanitize_for_client(exact_match=False))
            return jsonify({"success": True, "paid": True, "order": safe_order})
        return jsonify({"success": True, "paid": False})
    finally:
        db.close()

@app.route("/api/admin/balance")
@app.route("/api/admin/tangtim/balance")
@admin_required
def admin_tangtim_balance():
    cfg_bal = load_config() or {}
    tt_cfg_bal = cfg_bal.get("tangtim", {}) if isinstance(cfg_bal, dict) else {}
    has_key = bool(str(tt_cfg_bal.get("api_key") or os.environ.get("TANGTIM_API_KEY") or "").strip())
    if not has_key:
        return jsonify({"success": False, "msg": "Chưa cấu hình API Key TangTim."}), 400
    _MXH_LAST_ERROR_TLS.balance = ""
    bal_vnd, formatted, raw_usd = tangtim_fetch_balance()
    if bal_vnd is not None:
        cfg = load_config()
        cfg.setdefault("tangtim", {})["last_balance_vnd"] = bal_vnd
        cfg["tangtim"]["last_balance"] = raw_usd
        cfg["tangtim"]["last_check_time"] = models.now_gmt7().strftime("%Y-%m-%d %H:%M:%S")
        save_config(cfg, sync_github=False)
        return jsonify({
            "success": True,
            "balance_vnd": bal_vnd,
            "balance_formatted": formatted,
            "balance_usd": raw_usd
        })
    detail_err = getattr(_MXH_LAST_ERROR_TLS, "balance", "") or "Lỗi kết nối máy chủ TangTim."
    return jsonify({"success": False, "msg": detail_err}), 502

@app.route("/api/admin/autonhanh/balance")
@admin_required
def admin_autonhanh_balance():
    an_cfg = load_config().get("autonhanh", {})
    if not (an_cfg.get("api_token") or an_cfg.get("token") or (an_cfg.get("username") and an_cfg.get("password"))):
        return jsonify({"success": False, "msg": "Chưa cấu hình tài khoản AutoNhanh."}), 400
    balance, error = autonhanh_fetch_balance()
    if balance is None:
        return jsonify({"success": False, "msg": error or "Lỗi kết nối máy chủ AutoNhanh."}), 502
    return jsonify({"success": True, "balance": balance})

@app.route("/api/admin/autonhanh/status")
@admin_required
def admin_autonhanh_status():
    cfg = load_config()
    an_cfg = cfg.get("autonhanh", {})
    balance, err = autonhanh_fetch_balance()
    if balance is not None:
        an_cfg["last_balance"] = balance
        an_cfg["last_check_time"] = models.now_gmt7().strftime("%Y-%m-%d %H:%M:%S")
        cfg["autonhanh"] = an_cfg
        save_config(cfg, sync_github=False)
        return jsonify({"success": True, "balance_xu": balance, "msg": f"Số dư AutoNhanh: {balance:,} Xu"})
    return jsonify({"success": False, "msg": err or "Không thể kiểm tra số dư AutoNhanh"}), 400

@app.route("/api/admin/hotlike/refresh-status", methods=["POST"])
@admin_required
def admin_refresh_hotlike_status():
    status = _get_public_hotlike_service_status(force_refresh=True)
    return jsonify({"success": True, "hotlike_service_status": status})


@app.route("/api/admin/autonhanh/sync", methods=["POST"])
@admin_required
def admin_autonhanh_sync():
    hotlike_status = _get_public_hotlike_service_status(force_refresh=True)
    balance, err = autonhanh_fetch_balance()
    if balance is not None:
        return jsonify({
            "success": True,
            "msg": f"Đồng bộ AutoNhanh thành công! Số dư: {balance:,} Xu",
            "balance_xu": balance,
            "hotlike_service_status": hotlike_status,
        })
    return jsonify({
        "success": False,
        "msg": f"Đồng bộ AutoNhanh thất bại: {err}",
        "hotlike_service_status": hotlike_status,
    }), 400

@app.route("/api/admin/autonhanh/push-order/<order_id>", methods=["POST"])
@admin_required
def admin_autonhanh_push_order(order_id):
    payload, sc = _admin_push_order_db_core(order_id)
    return jsonify(payload), sc

@app.route("/api/admin/services/sync", methods=["POST"])
@app.route("/api/admin/tangtim/sync", methods=["POST"])
@admin_required
def admin_sync_services_alias():
    return admin_sync_mxh_services()

@app.route("/api/admin/services/sync-maintenance", methods=["POST"])
@app.route("/api/admin/tangtim/sync-maintenance", methods=["POST"])
@admin_required
def admin_sync_maintenance():
    _MXH_LAST_ERROR_TLS.services = ""
    raw_services = tangtim_fetch_all_services()
    if not raw_services or not isinstance(raw_services, list):
        detail_err = getattr(_MXH_LAST_ERROR_TLS, "services", "") or "Không thể kết nối máy chủ TangTim."
        return jsonify({"success": False, "msg": detail_err}), 502
    cfg = load_config()
    existing = {str(s.get("service_id") or s.get("service")): s for s in cfg.get("services", [])}
    for rs in raw_services:
        sid = str(rs.get("service") or rs.get("service_id"))
        if sid in existing:
            existing[sid]["is_maintenance"] = bool(rs.get("is_maintenance", False))
    save_config(cfg)
    return jsonify({"success": True, "msg": "Đã đồng bộ trạng thái bảo trì máy chủ!"})


@app.route("/api/admin/mxh/services", methods=["GET"])
@admin_required
def admin_get_mxh_services_list():
    live_mode = str(request.args.get("live") or "").strip().lower() in ("1", "true", "yes")
    cfg = load_config()
    if live_mode:
        _MXH_LAST_ERROR_TLS.services = ""
        raw_live = tangtim_fetch_all_services()
        if isinstance(raw_live, list) and raw_live:
            live_clean = []
            for s in raw_live:
                if not isinstance(s, dict):
                    continue
                sid = s.get("service") if s.get("service") is not None else s.get("service_id")
                name = clean_mxh_service_name(s.get("name") or "")
                cat = str(s.get("category") or "").strip()
                if is_vip_like_or_monthly(name, cat):
                    continue
                plat, action = classify_service(cat, name)
                entry = {
                    "id": str(sid),
                    "service_id": sid,
                    "service": sid,
                    "name": name,
                    "category": cat,
                    "platform": plat,
                    "action": action,
                    "rate": s.get("rate"),
                    "min": s.get("min"),
                    "max": s.get("max"),
                    "refill": bool(s.get("refill", False)),
                    "active": True,
                }
                from services.tangtim_client import is_mxh_test_service, lock_mxh_test_service
                if is_mxh_test_service(s):
                    entry["is_test"] = True
                lock_mxh_test_service(entry, cfg=cfg)
                live_clean.append(entry)
            return jsonify({"success": True, "services": live_clean, "total": len(live_clean), "source": "live"})
        live_err = getattr(_MXH_LAST_ERROR_TLS, "services", "") or "Không thể tải danh sách dịch vụ live từ TangTim."
        services = cfg.get("services", [])
        clean = [
            format_mxh_service_for_client(s, cfg=cfg)
            for s in services
            if not is_vip_like_or_monthly(s.get("name"), s.get("category"))
        ]
        return jsonify({"success": True, "services": clean, "total": len(clean), "source": "cache", "live_error": live_err})

    services = cfg.get("services", [])
    clean = [
        format_mxh_service_for_client(s, cfg=cfg)
        for s in services
        if not is_vip_like_or_monthly(s.get("name"), s.get("category"))
    ]
    return jsonify({"success": True, "services": clean, "total": len(clean), "source": "cache"})


@app.route("/api/admin/mxh/service/<service_id>/toggle-active", methods=["POST"])
@admin_required
def admin_toggle_mxh_service_active(service_id):
    data = safe_json_dict(request)
    new_active = data.get("active")
    cfg = load_config()
    from services.tangtim_client import is_mxh_test_service, MXH_TEST_SERVICE_REASON
    services = cfg.get("services", [])
    found = False
    for s in services:
        if str(s.get("id")) == str(service_id) or str(s.get("service_id")) == str(service_id):
            if is_mxh_test_service(s, cfg=cfg) and (new_active is None or bool(new_active)):
                return jsonify({"success": False, "msg": MXH_TEST_SERVICE_REASON}), 400
            if new_active is not None:
                s["active"] = bool(new_active)
            else:
                s["active"] = not bool(s.get("active", True))
            s["admin_disabled"] = not bool(s["active"])
            found = True
            break
    if found:
        save_config(cfg)
        return jsonify({"success": True, "msg": f"Đã cập nhật trạng thái gói #{service_id}!"})
    return jsonify({"success": False, "msg": "Không tìm thấy dịch vụ."}), 404


@app.route("/api/admin/mxh/services/batch-toggle", methods=["POST"])
@admin_required
def admin_batch_toggle_mxh_services():
    data = safe_json_dict(request)
    raw_ids = data.get("service_ids", [])
    if not isinstance(raw_ids, list):
        return jsonify({"success": False, "msg": "Danh sách service_ids không hợp lệ."}), 400
    service_ids = set(str(i) for i in raw_ids if i is not None)
    make_active = bool(data.get("active", True))
    if not service_ids:
        return jsonify({"success": False, "msg": "Không có dịch vụ nào được chọn."}), 400

    cfg = load_config()
    services = cfg.get("services", [])
    from services.tangtim_client import is_mxh_test_service, MXH_TEST_SERVICE_REASON
    if make_active and any(
        str(s.get("id") or s.get("service_id")) in service_ids and is_mxh_test_service(s, cfg=cfg)
        for s in services if isinstance(s, dict)
    ):
        return jsonify({"success": False, "msg": MXH_TEST_SERVICE_REASON}), 400
    updated = 0
    for s in services:
        sid = str(s.get("id") or s.get("service_id"))
        if sid in service_ids:
            s["active"] = make_active
            s["admin_disabled"] = not make_active
            updated += 1
    if updated > 0:
        save_config(cfg)
    return jsonify({"success": True, "msg": f"Đã {'bật' if make_active else 'tắt'} thành công {updated} dịch vụ!", "updated": updated})

@app.route("/api/admin/service/<service_id>/toggle-maintenance", methods=["POST"])
@admin_required
def admin_toggle_service_maintenance(service_id):
    cfg = load_config()
    services = cfg.get("services", [])
    updated = False
    was_maintenance = False
    new_state = False
    service_label = f"Dịch vụ #{service_id}"
    for s in services:
        if str(s.get("service_id") or s.get("service")) == str(service_id):
            from services.tangtim_client import is_mxh_test_service, MXH_TEST_SERVICE_REASON
            if is_mxh_test_service(s, cfg=cfg):
                return jsonify({"success": False, "msg": MXH_TEST_SERVICE_REASON}), 400
            was_maintenance = bool(s.get("is_maintenance", False))
            s["is_maintenance"] = not was_maintenance
            new_state = s["is_maintenance"]
            raw_label = s.get("custom_name") or s.get("name") or service_label
            service_label = clean_mxh_service_name(raw_label) or service_label
            updated = True
            break
    if updated:
        save_config(cfg)
        if was_maintenance and not new_state:
            try:
                from services.telegram_customer_service import notify_maintenance_reopen_for_service

                notify_maintenance_reopen_for_service(str(service_id), service_label)
            except Exception as exc:
                logger.warning(
                    "notify_maintenance_reopen_for_service failed safely for %s: %s",
                    service_id,
                    exc,
                )
        state_str = "Bảo Trì" if new_state else "Hoạt Động"
        return jsonify({"success": True, "msg": f"Đã chuyển dịch vụ #{service_id} sang {state_str}!", "is_maintenance": new_state})
    return jsonify({"success": False, "msg": "Không tìm thấy dịch vụ."}), 404

@app.route("/api/admin/sale/save", methods=["POST"])
@admin_required
def admin_save_sale_compat():
    data = safe_json_dict(request)
    disc_pct = safe_float(data.get("discount_percent", 25), default=float("nan"), min_v=1.0, max_v=99.0)
    if disc_pct != disc_pct:
        return jsonify({"success": False, "msg": "Tỷ lệ giảm giá phải từ 1% đến 99%."}), 400
    ok_d, duration_days, d_err = parse_strict_int_bounded(
        data.get("duration_days", 5), min_v=1, max_v=180, label="Số ngày khuyến mãi"
    )
    if not ok_d:
        return jsonify({"success": False, "msg": d_err}), 400
    cfg = load_config()
    sale = cfg.setdefault("sale_campaign", {})
    sale["enabled"] = bool(data.get("enabled", True))
    sale["discount_percent"] = disc_pct
    sale["duration_days"] = duration_days
    now = time.time()
    sale["start_time"] = now
    sale["end_time"] = now + duration_days * 86400
    save_config(cfg)
    return jsonify({"success": True, "msg": f"Đã lưu chiến dịch Sale (-{sale['discount_percent']}%) trong {duration_days} ngày!"})

@app.route("/api/admin/tangtim/test-low-balance", methods=["POST"])
@admin_required
def admin_test_low_balance():
    bal_vnd, formatted, raw_usd = tangtim_fetch_balance()
    ok = send_telegram_msg(
        f"⚠️ <b>[CẢNH BÁO SỐ DƯ TANGTIM MXH]</b>\n"
        f"Số dư máy chủ TangTim hiện tại: <b>{raw_usd}$</b> (~<b>{formatted}</b>).\n"
        f"Vui lòng nạp thêm để đảm bảo dịch vụ không bị gián đoạn!"
    )
    if ok:
        return jsonify({"success": True, "msg": f"Đã gửi cảnh báo số dư ({formatted}) đến Telegram!"})
    return jsonify({"success": False, "msg": "Chưa cấu hình Telegram Bot!"}), 400

@app.route("/api/admin/price", methods=["POST"])
@app.route("/api/admin/locket/price", methods=["POST"])
@admin_required
def admin_update_locket_price():
    data = safe_json_dict(request)
    pkg_id = safe_str(data.get("package_id") or data.get("pkg_id"), max_len=64)
    name = safe_str(data.get("name"), max_len=160)
    badge = safe_str(data.get("badge"), max_len=80)
    desc = safe_str(data.get("desc"), max_len=500)

    if not pkg_id:
        return jsonify({"success": False, "msg": "Thiếu mã gói package_id"}), 400

    price = 0
    if "price" in data and data.get("price") not in (None, ""):
        ok_p, price, p_err = parse_strict_int_bounded(
            data.get("price"), min_v=1000, max_v=500_000_000, label="Giá gói Locket"
        )
        if not ok_p:
            return jsonify({"success": False, "msg": p_err}), 400

    cfg = load_config()
    default_locket_pkgs = {
        "no_dns": {
            "name": "Không Giữ Gold",
            "price": 10000,
            "price_formatted": "10.000đ",
            "badge": "Tiết Kiệm",
            "desc": "Kích hoạt nhanh 1 lần. Không kèm cấu hình DNS chống quét, có thể bị mất khi Locket quét."
        },
        "with_dns": {
            "name": "Giữ Gold (Vĩnh Viễn)",
            "price": 30000,
            "price_formatted": "30.000đ",
            "badge": "Khuyên Dùng 🔥",
            "desc": "Kèm cấu hình DNS VIP chống quét trọn đời. Nâng 1 lần dùng mãi mãi trên iOS."
        }
    }
    l_pkgs = cfg.setdefault("locket_packages", default_locket_pkgs)
    if pkg_id not in l_pkgs or not isinstance(l_pkgs[pkg_id], dict):
        l_pkgs[pkg_id] = {}

    if price > 0:
        l_pkgs[pkg_id]["price"] = price
        l_pkgs[pkg_id]["price_formatted"] = f"{price:,}đ".replace(",", ".")
    if name:
        l_pkgs[pkg_id]["name"] = name
    if badge:
        l_pkgs[pkg_id]["badge"] = badge
    if desc:
        l_pkgs[pkg_id]["desc"] = desc

    # Đồng bộ vào payment.packages & payment.locket_packages để mọi API đọc đồng nhất
    pay = cfg.setdefault("payment", {})
    for sub_key in ("packages", "locket_packages"):
        sub_map = pay.setdefault(sub_key, {})
        if isinstance(sub_map, dict):
            sub_entry = sub_map.setdefault(pkg_id, {})
            if isinstance(sub_entry, dict):
                sub_entry.update(l_pkgs[pkg_id])

    save_config(cfg)
    return jsonify({"success": True, "msg": f"Đã cập nhật giá gói {pkg_id} thành công!", "locket_packages": l_pkgs})

@app.route("/api/admin/order/<order_id>/accept", methods=["POST"])
@admin_required
def admin_accept_order_url(order_id):
    from routes.admin import approve_admin_order_in_db
    payload, status_code = approve_admin_order_in_db(order_id)
    return jsonify(payload), status_code

@app.route("/api/admin/order/<order_id>/push", methods=["POST"])
@app.route("/api/admin/order/<order_id>/push-tangtim", methods=["POST"])
@admin_required
def admin_push_order_url(order_id):
    payload, sc = _admin_push_order_db_core(order_id)
    return jsonify(payload), sc

@app.route("/api/admin/order/<order_id>/delete", methods=["POST", "DELETE"])
@admin_required
def admin_delete_order_url(order_id):
    oid = safe_str(order_id, max_len=64).upper()
    if not oid:
        return jsonify({"success": False, "msg": "Thiếu mã đơn cần xóa"}), 400

    add_deleted_order_id(oid)
    voucher_restored = None
    deleted_batch_code = None
    db = models.SessionLocal()
    try:
        db_order = db.query(models.Order).filter(models.Order.order_id == oid).first()
        if db_order:
            ord_st = str(db_order.status or "").strip().upper()
            deleted_batch_code = str(
                getattr(db_order, "batch_code", None) or db_order.get_extra("batch_code") or ""
            ).strip().upper() or None
            if ord_st not in ("COMPLETED", "DONE", "SUCCESS"):
                v_res = models.refund_voucher_for_order_item(
                    db, db_order, reason=f"Admin xóa đơn #{oid}"
                )
                if v_res.get("refunded") and int(v_res.get("amount") or 0) > 0:
                    voucher_restored = v_res
            db.delete(db_order)
            db.flush()
        if hasattr(models, "cleanup_order_dependents"):
            models.cleanup_order_dependents(
                db,
                [oid],
                batch_codes=[deleted_batch_code] if deleted_batch_code else None,
            )
        else:
            db.query(models.GiftLink).filter(models.GiftLink.order_code == oid).delete(synchronize_session=False)
            if hasattr(models, "PayForMeLink"):
                db.query(models.PayForMeLink).filter(models.PayForMeLink.order_code == oid).delete(synchronize_session=False)
        db.commit()
        if deleted_batch_code:
            models.cleanup_or_sync_cart_batch(db, deleted_batch_code)
        invalidate_runtime_caches()
    except Exception as e:
        db.rollback()
        return jsonify({"success": False, "msg": f"Lỗi xóa đơn hàng: {e}"}), 500
    finally:
        db.close()

    msg_out = f"Đã xóa vĩnh viễn đơn #{oid}!"
    if voucher_restored and int(voucher_restored.get("amount") or 0) > 0:
        msg_out += (
            f" Đã hoàn {format_currency_vnd(int(voucher_restored['amount']))} về voucher "
            f"{voucher_restored.get('code')} (còn {format_currency_vnd(int(voucher_restored.get('remaining_after') or 0))})."
        )
    return jsonify({"success": True, "voucher_restored": voucher_restored, "msg": msg_out})

# ==============================================================================
# PHASE 13: TOOL-LED SEO, /llms.txt, /sitemap.xml, INDEXNOW, /danh-gia, /blog
# ==============================================================================

_PUBLIC_REVIEW_RATE_LOCK = threading.Lock()
_PUBLIC_REVIEW_RATE_BUCKETS = {}
_PUBLIC_REVIEW_RATE_LIMIT = 5
_PUBLIC_REVIEW_RATE_WINDOW_SEC = 900.0

_REVIEW_SERVICE_LABELS = {
    "chungsuc": "Chung Sức Liên Quân",
    "hotlike": "Tăng Độ Hot Liên Quân",
    "locket": "Locket Gold iOS",
    "mxh": "Dịch Vụ Mạng Xã Hội",
    "premium": "Tài Khoản Premium",
    "giftcode": "Quà Tặng / GiftCode",
    "cart": "Đơn Giỏ Hàng",
}

_FALLBACK_RESERVED_SEO_SLUGS = frozenset({
    "home", "admin", "api", "static", "modules", "privacy", "chinh-sach-bao-mat",
    "terms", "dieu-khoan", "refund-policy", "chinh-sach-hoan-tien",
    "blog", "danh-gia", "uy-tin", "dac-quyen-vip", "moc-vip", "status", "track", "gift", "pay",
    "u", "dich-vu", "kiem-tra-shadowban-tiktok", "tinh-thu-nhap-kenh",
    "tao-bio-mien-phi", "tao-ten-ki-tu-dac-biet-lien-quan",
    "pk-do-hot-lien-quan", "cham-diem-kenh-tiktok",
    "hashtag-xu-huong", "tao-gop-quy", "tao-khung-avatar", "mod-aov", "kho-mod",
    "sitemap.xml", "robots.txt", "llms.txt", "favicon.ico",
    "google70aa8656fc0d4244.html",
    "zalo_verifierETxaS-3JScaUpDnKdkDmOs7N_42DeYuSDJap.html",
    "favicon.png", "favicon.svg", "apple-touch-icon.png", "manifest.json",
    "health", "ping", "cron", "cron.php", "download-config",
})
_SEO_RESERVED_SLUGS = _FALLBACK_RESERVED_SEO_SLUGS


def reset_public_review_rate_limit() -> None:
    """Reset per-IP rate-limit buckets for POST /api/public/reviews (for tests)."""
    with _PUBLIC_REVIEW_RATE_LOCK:
        _PUBLIC_REVIEW_RATE_BUCKETS.clear()


def _get_public_review_client_ip() -> str:
    try:
        from routes.orders import get_client_ip as _orders_get_client_ip
    except Exception:
        _orders_get_client_ip = None

    xvff = str(request.headers.get("X-Vercel-Forwarded-For") or "").strip()
    if xvff:
        parts = [p.strip() for p in xvff.split(",") if p.strip()]
        if parts:
            return parts[-1][:64]
    remote_ip = str(request.remote_addr or "").strip() or "127.0.0.1"
    if os.environ.get("VERCEL") == "1":
        fallback = _orders_get_client_ip() if callable(_orders_get_client_ip) else remote_ip
        return str(fallback or remote_ip)[:64]
    xff = str(request.headers.get("X-Forwarded-For") or "").strip()
    if xff and remote_ip in ("127.0.0.1", "::1"):
        parts = [p.strip() for p in xff.split(",") if p.strip()]
        if parts:
            return parts[-1][:64]
    fallback = _orders_get_client_ip() if callable(_orders_get_client_ip) else remote_ip
    return str(fallback or remote_ip)[:64]


def _consume_public_review_rate_limit(client_ip: str) -> bool:
    key = str(client_ip or "unknown").strip() or "unknown"
    now_mono = time.monotonic()
    cutoff = now_mono - _PUBLIC_REVIEW_RATE_WINDOW_SEC
    with _PUBLIC_REVIEW_RATE_LOCK:
        hits = [ts for ts in _PUBLIC_REVIEW_RATE_BUCKETS.get(key, []) if ts > cutoff]
        if len(hits) >= _PUBLIC_REVIEW_RATE_LIMIT:
            _PUBLIC_REVIEW_RATE_BUCKETS[key] = hits
            return False
        hits.append(now_mono)
        _PUBLIC_REVIEW_RATE_BUCKETS[key] = hits
        if len(_PUBLIC_REVIEW_RATE_BUCKETS) > 1000:
            stale = [
                k for k, v in _PUBLIC_REVIEW_RATE_BUCKETS.items()
                if not v or v[-1] <= cutoff
            ]
            for k in stale:
                _PUBLIC_REVIEW_RATE_BUCKETS.pop(k, None)
        return True


def _mask_order_id_public(order_id: str) -> str:
    oid = str(order_id or "").strip().upper()
    if len(oid) <= 4:
        return (oid[:1] + "***") if oid else "DTH***"
    if len(oid) <= 7:
        return f"{oid[:2]}***{oid[-2:]}"
    return f"{oid[:4]}***{oid[-2:]}"


def _mask_reviewer_display(customer_name: str, fallback_phone: str = "") -> str:
    raw = str(customer_name or "").strip()
    if raw and "***" in raw:
        return raw
    digits = re.sub(r"\D+", "", raw or fallback_phone or "")
    if len(digits) >= 8:
        return mask_phone(digits)
    if raw:
        return raw[:48]
    return "Khách Hàng VIP"


def _strip_html_excerpt(html_text: str, max_len: int = 180) -> str:
    plain = re.sub(r"<[^>]+>", " ", str(html_text or ""))
    plain = re.sub(r"\s+", " ", plain).strip()
    if len(plain) <= max_len:
        return plain
    return plain[: max_len - 1].rstrip() + "…"


def _call_ping_indexnow_compat(urls, base_url=None, async_fire=False, force=False) -> dict:
    from services.indexnow import ping_indexnow, get_indexnow_key
    effective_base = (base_url or _get_seo_public_base_url()).rstrip("/")
    clean_urls = [str(u).strip() for u in (urls or []) if str(u).strip()]
    if not clean_urls:
        return {
            "ok": False,
            "status_code": 0,
            "submitted_count": 0,
            "key": get_indexnow_key(),
            "message": "Không có URL hợp lệ để gửi IndexNow.",
        }
    try:
        import inspect
        sig = inspect.signature(ping_indexnow)
        params = sig.parameters
        kwargs = {}
        if "base_url" in params:
            kwargs["base_url"] = effective_base
        elif "host_url" in params:
            kwargs["host_url"] = effective_base
        if "async_fire" in params:
            kwargs["async_fire"] = bool(async_fire)
        elif "async_mode" in params:
            kwargs["async_mode"] = bool(async_fire)
        if "force" in params:
            kwargs["force"] = bool(force)
        if "timeout" in params:
            kwargs["timeout"] = 3.0
        res = ping_indexnow(clean_urls, **kwargs)
        if isinstance(res, dict):
            return res
        return {
            "ok": bool(res),
            "status_code": 200 if res else 0,
            "submitted_count": len(clean_urls),
            "key": get_indexnow_key(),
            "message": "Đã gửi yêu cầu IndexNow.",
        }
    except Exception as exc:
        logger.warning("IndexNow ping failed safely: %s", exc)
        return {
            "ok": False,
            "status_code": 0,
            "submitted_count": 0,
            "key": get_indexnow_key(),
            "message": f"Lỗi gửi IndexNow: {exc}",
        }


def _call_build_llms_txt_compat(
    base_url,
    static_pages,
    tool_pages,
    dynamic_articles,
    stats=None,
    *,
    services_catalog=None,
    free_tools_count=None,
) -> str:
    import inspect
    from services.indexnow import build_llms_txt
    sig = inspect.signature(build_llms_txt)
    params = sig.parameters
    kwargs = {}
    if "base_url" in params:
        kwargs["base_url"] = base_url
    if "static_pages" in params:
        kwargs["static_pages"] = static_pages
    if "tool_pages" in params:
        kwargs["tool_pages"] = tool_pages
    if "dynamic_articles" in params:
        kwargs["dynamic_articles"] = dynamic_articles
    if "stats" in params:
        kwargs["stats"] = stats or {}
    if "services_catalog" in params and services_catalog is not None:
        kwargs["services_catalog"] = services_catalog
    if "free_tools_count" in params and free_tools_count is not None:
        kwargs["free_tools_count"] = free_tools_count
    raw = build_llms_txt(**kwargs)
    if isinstance(raw, str):
        raw = re.sub(r"\bDTH\s+(?:Portal|Services)\b", "DTHub", raw)
    return raw


def _normalize_seo_page_dict(raw_page: dict, source_default: str = "static") -> dict:
    item = dict(raw_page or {})
    slug = str(item.get("slug") or "").strip().lower()
    is_tool = bool(item.get("is_tool") or item.get("tool_key"))
    source = str(item.get("source") or ("tool" if is_tool else source_default))
    is_dynamic = bool(item.get("is_dynamic") or source == "dynamic")
    faqs = item.get("faqs")
    if not isinstance(faqs, list):
        faqs = []
    meta_desc = str(item.get("meta_description") or "").strip()
    excerpt = str(item.get("excerpt") or meta_desc or _strip_html_excerpt(item.get("content_html", ""))).strip()
    item["slug"] = slug
    item["url"] = f"/{slug}" if slug else "/"
    item["is_tool"] = is_tool
    item["is_dynamic"] = is_dynamic
    item["source"] = source
    item["category"] = str(item.get("category") or ("tool" if is_tool else "mxh")).strip().lower()
    item["faqs"] = faqs
    item["excerpt"] = excerpt
    item["cta_label"] = str(item.get("cta_label") or "Đặt Đơn Ngay Tại DTHub").strip()
    item["cta_url"] = str(item.get("cta_url") or "/").strip()
    return item


def _list_published_seo_articles_cached() -> list:
    cached = ram_cache_get("seo:published_articles")
    if isinstance(cached, list):
        return [dict(x) for x in cached]

    seo_model = getattr(models, "SeoArticle", None)
    if seo_model is None:
        return []

    def _query_once():
        db = models.SessionLocal()
        try:
            rows = (
                db.query(seo_model)
                .filter(seo_model.is_published == True)  # noqa: E712
                .order_by(seo_model.updated_at.desc(), seo_model.id.desc())
                .all()
            )
            return [_normalize_seo_page_dict(r.to_dict(), source_default="dynamic") for r in rows]
        finally:
            db.close()

    try:
        items = _query_once()
    except Exception:
        try:
            models.init_db()
            items = _query_once()
        except Exception as exc:
            logger.debug("Published SeoArticle query fallback empty: %s", exc)
            items = []

    ram_cache_set("seo:published_articles", items, ttl=60.0)
    return [dict(x) for x in items]


def _get_seo_catalog():
    from services.seo_pages import get_all_tool_pages, get_all_static_pages
    tool_pages = [_normalize_seo_page_dict(p, source_default="tool") for p in (get_all_tool_pages() or [])]
    static_pages = [_normalize_seo_page_dict(p, source_default="static") for p in (get_all_static_pages() or [])]
    dynamic_articles = _list_published_seo_articles_cached()
    return tool_pages, static_pages, dynamic_articles


def _safe_json_ld(obj) -> str:
    """Serialize JSON-LD safely for embedding inside <script type='application/ld+json'> (blocks </script> breakout XSS)."""
    raw = json.dumps(obj, ensure_ascii=False)
    return (
        raw.replace("&", "\\u0026")
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )


def _build_seo_page_schemas(page: dict, base_url: str):
    """Return (json_ld_blocks: list[dict], schema_json: str) for Tool/Article + FAQPage + BreadcrumbList."""
    try:
        from services.seo_pages import build_seo_json_ld as _ext_builder
        blocks = _ext_builder(page, base_url=base_url)
        if isinstance(blocks, list) and blocks:
            normalized = []
            for blk in blocks:
                if isinstance(blk, dict):
                    b_copy = dict(blk)
                    b_copy.setdefault("@context", "https://schema.org")
                    normalized.append(b_copy)
            if normalized:
                schema_json = _safe_json_ld(
                    {"@context": "https://schema.org", "@graph": normalized}
                    if len(normalized) > 1 else normalized[0]
                )
                return normalized, schema_json
    except Exception:
        pass

    base = base_url.rstrip("/")
    slug = str(page.get("slug") or "").strip("/")
    canonical_url = f"{base}/{slug}" if slug else base
    publisher = {
        "@type": "Organization",
        "name": "DTHub",
        "url": base,
        "logo": {"@type": "ImageObject", "url": f"{base}/static/favicon.png"},
    }
    blocks = []

    if page.get("is_tool"):
        blocks.append({
            "@context": "https://schema.org",
            "@type": "SoftwareApplication",
            "name": page.get("software_name") or page.get("h1_title") or page.get("meta_title") or "Công cụ DTHub",
            "applicationCategory": page.get("software_category") or "UtilitiesApplication",
            "operatingSystem": "Web, iOS, Android",
            "url": canonical_url,
            "description": page.get("meta_description") or page.get("excerpt") or "",
            "inLanguage": "vi-VN",
            "offers": {
                "@type": "Offer",
                "price": "0",
                "priceCurrency": "VND",
            },
            "publisher": publisher,
        })
    else:
        article_schema = {
            "@context": "https://schema.org",
            "@type": "Article",
            "headline": page.get("h1_title") or page.get("meta_title") or "DTHub",
            "description": page.get("meta_description") or page.get("excerpt") or "",
            "mainEntityOfPage": {"@type": "WebPage", "@id": canonical_url},
            "url": canonical_url,
            "inLanguage": "vi-VN",
            "author": publisher,
            "publisher": publisher,
        }
        if page.get("updated_at"):
            article_schema["dateModified"] = str(page["updated_at"])
        blocks.append(article_schema)

    faq_entities = []
    for faq in (page.get("faqs") or []):
        if isinstance(faq, dict):
            q_txt = str(faq.get("q") or faq.get("question") or "").strip()
            a_txt = str(faq.get("a") or faq.get("answer") or "").strip()
            if q_txt and a_txt:
                faq_entities.append({
                    "@type": "Question",
                    "name": q_txt,
                    "acceptedAnswer": {"@type": "Answer", "text": a_txt},
                })
    if faq_entities:
        blocks.append({
            "@context": "https://schema.org",
            "@type": "FAQPage",
            "mainEntity": faq_entities,
        })

    blocks.append({
        "@context": "https://schema.org",
        "@type": "BreadcrumbList",
        "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": "Trang chủ", "item": f"{base}/"},
            {"@type": "ListItem", "position": 2, "name": "Cẩm nang & Công cụ", "item": f"{base}/blog"},
            {"@type": "ListItem", "position": 3, "name": page.get("h1_title") or slug, "item": canonical_url},
        ],
    })

    schema_json = _safe_json_ld(
        {"@context": "https://schema.org", "@graph": blocks}
        if len(blocks) > 1 else blocks[0]
    )
    return blocks, schema_json


_PHASE17B_VIRAL_SEO_ENTRIES = (
    {
        "slug": "tao-bio-mien-phi",
        "h1_title": "Tạo Trang Bio Cá Nhân Miễn Phí (/u/<username>)",
        "meta_description": (
            "Tạo trang Bio cá nhân miễn phí chuẩn iOS Liquid Holographic, gom link Locket, TikTok, "
            "Facebook, Instagram, UID Liên Quân và mã VietQR cá nhân."
        ),
        "changefreq": "weekly",
        "priority": "0.85",
    },
    {
        "slug": "tao-ten-ki-tu-dac-biet-lien-quan",
        "h1_title": "Tạo Tên Kí Tự Đặc Biệt Liên Quân 12 Ký Tự, Chữ Kiểu Bio & Ảnh Bìa HD YouTube",
        "meta_description": (
            "Công cụ tạo tên kí tự đặc biệt Liên Quân chuẩn giới hạn 12 ký tự, đổi 12 kiểu chữ Bio đẹp "
            "và tải ảnh bìa HD YouTube miễn phí."
        ),
        "changefreq": "weekly",
        "priority": "0.85",
    },
    {
        "slug": "pk-do-hot-lien-quan",
        "h1_title": "Đấu Trường So Kè PK Độ Hot 1v1 Liên Quân & Xuất Thẻ PK HD",
        "meta_description": (
            "So kè PK Độ Hot 1v1 Liên Quân bằng 2 UID, phân định thắng bại tức thì và xuất thẻ ảnh PK HD."
        ),
        "changefreq": "weekly",
        "priority": "0.85",
    },
    {
        "slug": "cham-diem-kenh-tiktok",
        "h1_title": "Bác Sĩ Chấm Điểm Sức Khỏe Kênh TikTok 0–100",
        "meta_description": (
            "Chấm điểm sức khỏe kênh TikTok 0–100 theo tỷ lệ Tim/View, Bình luận/View, chẩn đoán điểm nghẽn "
            "và gợi ý tối ưu tương tác."
        ),
        "changefreq": "weekly",
        "priority": "0.85",
    },
    {
        "slug": "hashtag-xu-huong",
        "h1_title": "Bộ Hashtag Xu Hướng TikTok & Reels Việt Nam Cập Nhật 24H",
        "meta_description": (
            "Kho Hashtag Xu Hướng Việt Nam cập nhật mới mỗi 24 giờ cho Liên Quân, Locket, Biến hình, "
            "Review Đồ Ăn, Thời trang, Affiliate và Tâm sự — sao chép 1 chạm."
        ),
        "changefreq": "daily",
        "priority": "0.85",
    },
    {
        "slug": "tao-gop-quy",
        "h1_title": "Góp Quỹ Chung VietQR — Cùng Bạn Bè Chốt Đơn Nhóm Tự Động",
        "meta_description": (
            "Tạo quỹ góp chung VietQR với mã GOP riêng, nhiều bạn bè cùng chuyển khoản tự động cộng dồn "
            "tiến độ và tự kích hoạt đơn ngay khi đủ 100% mục tiêu."
        ),
        "changefreq": "weekly",
        "priority": "0.85",
    },
    {
        "slug": "tao-khung-avatar",
        "h1_title": "Xưởng Tạo Khung Avatar Phát Sáng VIP 1080×1080 Miễn Phí",
        "meta_description": (
            "Tạo khung avatar phát sáng HD 1080×1080 ngay trên trình duyệt với 6 khung VIP "
            "(Thách Đấu, Vương Miện Locket Gold, Champagne VIP, Neon Cyber, Sakura Glow, Obsidian Black)."
        ),
        "changefreq": "weekly",
        "priority": "0.85",
    },
    {
        "slug": "mod-aov",
        "h1_title": "Kho Mod & Công Cụ Gộp File Mod Liên Quân (.zip / .3105) Trực Tiếp Trên Trình Duyệt",
        "meta_description": (
            "Quản lý Kho Mod Liên Quân, chuẩn hoá cấu trúc Resources/, gộp cộng dồn nhiều gói mod "
            "không mất tiếng, xem cây thư mục và chuyển đổi .zip ⇄ .3105 100% trên trình duyệt."
        ),
        "changefreq": "weekly",
        "priority": "0.90",
    },
)


def _collect_sitemap_entries(base_url=None) -> list:
    base = (base_url or _get_seo_public_base_url()).rstrip("/")
    today_iso = datetime.now(VN_TZ).strftime("%Y-%m-%d")
    tool_pages, static_pages, dynamic_articles = _get_seo_catalog()

    entries = [
        {"loc": f"{base}/", "lastmod": today_iso, "changefreq": "daily", "priority": "1.0"},
        {"loc": f"{base}/dac-quyen-vip", "lastmod": today_iso, "changefreq": "weekly", "priority": "0.9"},
        {"loc": f"{base}/blog", "lastmod": today_iso, "changefreq": "daily", "priority": "0.9"},
        {"loc": f"{base}/danh-gia", "lastmod": today_iso, "changefreq": "daily", "priority": "0.9"},
        {"loc": f"{base}/status", "lastmod": today_iso, "changefreq": "hourly", "priority": "0.7"},
        {"loc": f"{base}/privacy", "lastmod": today_iso, "changefreq": "monthly", "priority": "0.5"},
        {"loc": f"{base}/terms", "lastmod": today_iso, "changefreq": "monthly", "priority": "0.5"},
        {"loc": f"{base}/refund-policy", "lastmod": today_iso, "changefreq": "monthly", "priority": "0.5"},
    ]
    seen = {e["loc"] for e in entries}

    def _pick_lastmod(item: dict) -> str:
        raw_dt = str(item.get("updated_at") or "").strip()
        if len(raw_dt) >= 10 and re.match(r"^\d{4}-\d{2}-\d{2}", raw_dt):
            return raw_dt[:10]
        return today_iso

    for p in tool_pages:
        loc = f"{base}/{p['slug']}"
        if loc not in seen:
            seen.add(loc)
            entries.append({"loc": loc, "lastmod": _pick_lastmod(p), "changefreq": "weekly", "priority": "0.95"})

    for vp in _PHASE17B_VIRAL_SEO_ENTRIES:
        loc = f"{base}/{vp['slug']}"
        if loc not in seen:
            seen.add(loc)
            entries.append({
                "loc": loc,
                "lastmod": today_iso,
                "changefreq": vp.get("changefreq", "weekly"),
                "priority": vp.get("priority", "0.85"),
            })

    for p in static_pages:
        loc = f"{base}/{p['slug']}"
        if loc not in seen:
            seen.add(loc)
            entries.append({"loc": loc, "lastmod": _pick_lastmod(p), "changefreq": "weekly", "priority": "0.85"})

    for p in dynamic_articles:
        loc = f"{base}/{p['slug']}"
        if loc not in seen:
            seen.add(loc)
            entries.append({"loc": loc, "lastmod": _pick_lastmod(p), "changefreq": "weekly", "priority": "0.8"})

    try:
        from services.catalog_registry import (
            get_sitemap_service_landing_entries,
            get_sitemap_tool_entries,
        )

        for item in get_sitemap_service_landing_entries(base_url=base, lastmod=today_iso) or ():
            loc = str(item.get("loc") or "").strip()
            if loc and loc not in seen:
                seen.add(loc)
                entries.append(item)
        for item in get_sitemap_tool_entries(base_url=base, lastmod=today_iso) or ():
            loc = str(item.get("loc") or "").strip()
            if loc and loc not in seen:
                seen.add(loc)
                entries.append(item)
    except Exception as exc:
        logger.debug("catalog_registry sitemap entries skipped: %s", exc)

    # #133 Include published AI SEO blog posts in /sitemap.xml
    try:
        from services.marketing_blog import list_published_blog_posts

        for bp_post in list_published_blog_posts(limit=200):
            loc = f"{base}/blog/{bp_post['slug']}"
            if loc not in seen:
                seen.add(loc)
                entries.append({
                    "loc": loc,
                    "lastmod": _pick_lastmod(bp_post),
                    "changefreq": "weekly",
                    "priority": "0.8",
                })
    except Exception as exc:
        logger.debug("marketing_blog sitemap entries skipped: %s", exc)

    return entries


def _collect_sitemap_urls(base_url=None) -> list:
    return [entry["loc"] for entry in _collect_sitemap_entries(base_url=base_url)]


def _query_public_reviews_summary():
    """Truy vấn thật đánh giá & tổng đơn hoàn thành từ DB (cache RAM 30s, xóa ngay khi có review mới)."""
    cached = ram_cache_get("seo:public_reviews_summary")
    if isinstance(cached, dict):
        return dict(cached)

    reviews_list = []
    total_reviews = 0
    avg_rating = 0.0
    dist_counts = {5: 0, 4: 0, 3: 0, 2: 0, 1: 0}
    total_completed_orders = 0

    def _run_query():
        nonlocal reviews_list, total_reviews, avg_rating, dist_counts, total_completed_orders
        db = models.SessionLocal()
        try:
            # Unify legacy, verified VietQR and photo reviews by order ID (never double count).
            entries = {}
            def add_review(order_code, created_at, item, rank):
                key = str(order_code or "").strip().upper()
                if not key:
                    return
                dt = created_at or now_gmt7()
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=models.VN_TZ)
                prev = entries.get(key)
                if prev is None or (rank, dt) > (prev[0], prev[1]):
                    entries[key] = (rank, dt, item)

            for r in db.query(models.Review).all():
                svc_key = str(r.service_type or "mxh").strip().lower()
                display = _mask_reviewer_display(r.customer_name)
                add_review(r.order_id, r.created_at, {
                    "id": r.id, "order_id_masked": _mask_order_id_public(r.order_id),
                    "service_type": svc_key, "service_label": _REVIEW_SERVICE_LABELS.get(svc_key, svc_key.upper()),
                    "rating": r.rating, "comment": str(r.comment or "").strip(),
                    "customer_name": display, "zalo_masked": display,
                    "created_at": format_datetime_vn(r.created_at) if r.created_at else "",
                }, 1)

            for r in db.query(models.VerifiedReview).filter(models.VerifiedReview.is_approved.is_(True)).all():
                display = str(r.masked_buyer or "Khách DTHub")
                add_review(r.order_code, r.created_at, {
                    "id": f"verified:{r.id}", "order_id_masked": _mask_order_id_public(r.order_code),
                    "service_label": str(r.service_name or "Dịch vụ DTHub"),
                    "rating": r.rating, "comment": str(r.comment or ""),
                    "customer_name": display, "zalo_masked": display,
                    "created_at": format_datetime_vn(r.created_at) if r.created_at else "",
                }, 2)

            for r in db.query(models.OrderPhotoReview).filter_by(moderation_status="approved").all():
                item = r.to_public_dict()
                item.update({"id": f"photo:{r.id}", "order_id_masked": _mask_order_id_public(r.order_id),
                             "service_label": _REVIEW_SERVICE_LABELS.get(r.service_type, r.service_type),
                             "customer_name": _mask_reviewer_display(r.reviewer_label),
                             "zalo_masked": _mask_reviewer_display(r.reviewer_label)})
                add_review(r.order_id, r.created_at, item, 3)

            all_revs = [item for _, _, item in sorted(entries.values(), key=lambda row: row[1], reverse=True)]
            total_reviews = len(all_revs)
            rating_sum = 0
            for idx, item in enumerate(all_revs):
                star = max(1, min(5, safe_int(item.get("rating"), default=5, min_v=1, max_v=5)))
                dist_counts[star] = dist_counts.get(star, 0) + 1
                rating_sum += star
                if idx < 100:
                    reviews_list.append(dict(item, rating=star))
            avg_rating = round(rating_sum / total_reviews, 1) if total_reviews else 0.0
            total_completed_orders = (
                db.query(models.Order)
                .filter(models.Order.status.in_(("COMPLETED", "DONE")))
                .count()
            )
        except Exception:
            try:
                db.rollback()
            except Exception:
                pass
            raise
        finally:
            db.close()

    try:
        _run_query()
    except Exception:
        try:
            models.init_db()
            _run_query()
        except Exception as exc:
            logger.debug("Public reviews summary fallback empty: %s", exc)

    rating_bars = []
    for star in (5, 4, 3, 2, 1):
        cnt = dist_counts.get(star, 0)
        pct = round((cnt * 100.0) / total_reviews, 1) if total_reviews > 0 else 0.0
        rating_bars.append({"star": star, "count": cnt, "pct": pct})

    summary = {
        "reviews": reviews_list,
        "total_reviews": total_reviews,
        "avg_rating": avg_rating,
        "rating_distribution": dist_counts,
        "rating_bars": rating_bars,
        "total_completed_orders": total_completed_orders,
    }
    ram_cache_set("seo:public_reviews_summary", summary, ttl=60.0)
    return dict(summary)


@app.route("/llms.txt", methods=["GET"])
def serve_llms_txt():
    g._seo_edge_cacheable = True
    base_url = _get_seo_public_base_url()
    cfg = load_config()
    tool_pages, static_pages, dynamic_articles = _get_seo_catalog()

    catalog_tools = []
    services_catalog = []
    free_tools_count = None
    try:
        from services.catalog_registry import (
            get_free_tools_catalog,
            get_free_tools_count,
            get_services_catalog,
        )

        for item in get_free_tools_catalog(active_only=True):
            slug = str(item.get("slug") or "").strip().lstrip("/")
            if not slug:
                continue
            catalog_tools.append({
                "slug": slug,
                "h1_title": item.get("title") or item.get("short_label") or slug,
                "meta_description": item.get("description") or "",
                "excerpt": item.get("description") or "",
            })
        services_catalog = get_services_catalog(cfg=cfg, include_maintenance=False)
        free_tools_count = get_free_tools_count(active_only=True)
    except Exception as exc:
        logger.debug("catalog_registry llms.txt enrichment skipped: %s", exc)

    combined_tools = list(tool_pages) + catalog_tools + [dict(vp) for vp in _PHASE17B_VIRAL_SEO_ENTRIES]
    rev_stats = _query_public_reviews_summary()
    body = _call_build_llms_txt_compat(
        base_url=base_url,
        static_pages=static_pages,
        tool_pages=combined_tools,
        dynamic_articles=dynamic_articles,
        stats={
            "total_reviews": rev_stats["total_reviews"],
            "avg_rating": rev_stats["avg_rating"],
            "total_completed_orders": rev_stats["total_completed_orders"],
            "review_count": rev_stats["total_reviews"],
            "completed_orders": rev_stats["total_completed_orders"],
        },
        services_catalog=services_catalog,
        free_tools_count=free_tools_count,
    )
    return Response(body, mimetype="text/plain")


@app.route("/sitemap.xml", methods=["GET"])
def serve_sitemap_xml():
    from xml.sax.saxutils import escape as xml_escape
    g._seo_edge_cacheable = True
    entries = _collect_sitemap_entries()
    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">',
    ]
    for item in entries:
        lines.append("  <url>")
        lines.append(f"    <loc>{xml_escape(item['loc'])}</loc>")
        if item.get("lastmod"):
            lines.append(f"    <lastmod>{xml_escape(str(item['lastmod']))}</lastmod>")
        if item.get("changefreq"):
            lines.append(f"    <changefreq>{xml_escape(str(item['changefreq']))}</changefreq>")
        if item.get("priority"):
            lines.append(f"    <priority>{xml_escape(str(item['priority']))}</priority>")
        lines.append("  </url>")
    lines.append("</urlset>")
    return Response("\n".join(lines), mimetype="application/xml; charset=utf-8")


@app.route("/<string:key_name>.txt", methods=["GET"])
def serve_indexnow_key_txt(key_name):
    from services.indexnow import get_indexnow_key
    expected_key = str(get_indexnow_key() or "").strip()
    candidate = str(key_name or "").strip()
    if not expected_key or not candidate or not hmac.compare_digest(candidate, expected_key):
        abort(404)
    g._seo_edge_cacheable = True
    return Response(expected_key, mimetype="text/plain")


@app.route("/ctv", methods=["GET"])
def ctv_landing_page():
    from services.partner_tiers import TIERS
    return render_template("ctv.html", tiers=TIERS)


@app.route("/danh-gia", methods=["GET"])
@app.route("/uy-tin", methods=["GET"])
def public_reviews_page():
    prefill_order = safe_str(request.args.get("order"), max_len=64).lstrip("#").upper()
    g._seo_edge_cacheable = (not prefill_order) and (not _has_nocache_query())
    base_url = _get_seo_public_base_url()
    summary = _query_public_reviews_summary()
    total_reviews = int(summary["total_reviews"])
    avg_rating = float(summary["avg_rating"])

    badge_defs = {}
    community_badges = {}
    try:
        from services.growth_rewards import BADGE_DEFS, compute_community_badges

        badge_defs = dict(BADGE_DEFS)
        db_badges = models.SessionLocal()
        try:
            raw_badges = compute_community_badges(db_badges)
            if isinstance(raw_badges, dict):
                badge_defs = dict(raw_badges.get("badge_defs") or BADGE_DEFS)
                community_badges = {
                    "by_review_id": dict(raw_badges.get("by_review_id") or {}),
                    "by_order_id_masked": {
                        _mask_order_id_public(k): v
                        for k, v in (raw_badges.get("by_order_id") or {}).items()
                        if k
                    },
                    "by_masked_phone": dict(raw_badges.get("by_masked_phone") or {}),
                    "badge_defs": badge_defs,
                    "summary": dict(raw_badges.get("summary") or {}),
                }
        except Exception as badge_exc:
            logger.debug("compute_community_badges fallback empty on /danh-gia: %s", badge_exc)
            try:
                db_badges.rollback()
            except Exception:
                pass
            community_badges = {}
        finally:
            try:
                db_badges.close()
            except Exception:
                pass
    except Exception as exc:
        logger.debug("growth_rewards unavailable on /danh-gia: %s", exc)
        community_badges = {}

    by_rev_id = community_badges.get("by_review_id") or {}
    by_masked_phone = community_badges.get("by_masked_phone") or {}
    reviews_out = []
    for rv in (summary.get("reviews") or []):
        if isinstance(rv, dict):
            rv_copy = dict(rv)
            rv_id = rv_copy.get("id")
            masked_p = str(rv_copy.get("zalo_masked") or rv_copy.get("customer_name") or "").strip()
            rv_copy["badges"] = list(
                by_rev_id.get(rv_id)
                or by_masked_phone.get(masked_p)
                or []
            )
            reviews_out.append(rv_copy)
        else:
            reviews_out.append(rv)

    org_schema = {
        "@context": "https://schema.org",
        "@type": "Organization",
        "name": "DTHub",
        "url": f"{base_url}/",
        "logo": f"{base_url}/static/favicon.png",
        "description": "Cổng dịch vụ Liên Quân Mobile, Locket Gold iOS và tăng tương tác MXH tự động 24/7.",
    }
    # Tuân thủ tuyệt đối Google Rich Results: CHỈ gắn aggregateRating khi có >= 1 đánh giá thật
    if total_reviews >= 1:
        org_schema["aggregateRating"] = {
            "@type": "AggregateRating",
            "ratingValue": f"{avg_rating:.1f}",
            "bestRating": "5",
            "worstRating": "1",
            "reviewCount": total_reviews,
        }

    website_schema = {
        "@context": "https://schema.org",
        "@type": "WebSite",
        "name": "DTHub",
        "url": f"{base_url}/",
    }
    breadcrumb_schema = {
        "@context": "https://schema.org",
        "@type": "BreadcrumbList",
        "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": "Trang chủ", "item": f"{base_url}/"},
            {"@type": "ListItem", "position": 2, "name": "Đánh giá khách hàng", "item": f"{base_url}/danh-gia"},
        ],
    }
    json_ld_blocks = [org_schema, website_schema, breadcrumb_schema]
    schema_json = _safe_json_ld({"@context": "https://schema.org", "@graph": json_ld_blocks})

    return render_template(
        "reviews.html",
        reviews=reviews_out,
        total_reviews=total_reviews,
        review_count=total_reviews,
        avg_rating=avg_rating,
        average_rating=avg_rating,
        rating_distribution=summary["rating_distribution"],
        rating_bars=summary["rating_bars"],
        total_completed_orders=summary["total_completed_orders"],
        completed_orders_count=summary["total_completed_orders"],
        prefill_order=prefill_order,
        community_badges=community_badges,
        badge_defs=badge_defs,
        json_ld_blocks=json_ld_blocks,
        schema_json=schema_json,
        canonical_url=f"{base_url}/danh-gia",
        canonical_path="/danh-gia",
        page_title="Đánh Giá Thực Tế & Độ Uy Tín Khách Hàng — DTHub",
        page_description=(
            "Tổng hợp đánh giá xác thực từ đơn hàng đã thanh toán tại DTHub. "
            "Minh bạch 100%, không đánh giá ảo, hỗ trợ gửi nhận xét theo mã đơn."
        ),
    )


@app.route("/api/public/reviews", methods=["POST"])
def api_submit_public_review():
    client_ip = _get_public_review_client_ip()
    if not _consume_public_review_rate_limit(client_ip):
        return jsonify({
            "ok": False,
            "success": False,
            "error": "Bạn gửi đánh giá quá nhanh. Vui lòng thử lại sau 15 phút.",
            "msg": "Bạn gửi đánh giá quá nhanh. Vui lòng thử lại sau 15 phút.",
        }), 429

    data = safe_json_dict(request)
    order_id = safe_str(data.get("order_id"), max_len=64).upper()
    if not order_id:
        return jsonify({
            "ok": False,
            "success": False,
            "error": "Vui lòng nhập mã đơn hàng cần đánh giá.",
            "msg": "Vui lòng nhập mã đơn hàng cần đánh giá.",
        }), 400

    raw_zalo_last4 = safe_str(data.get("zalo_last4"), max_len=32)
    raw_zalo_full = safe_str(data.get("zalo") or data.get("phone"), max_len=32)
    raw_verifier = raw_zalo_last4 or raw_zalo_full
    verifier_digits = re.sub(r"\D+", "", raw_verifier)
    if not verifier_digits or (len(verifier_digits) != 4 and len(verifier_digits) < 9):
        return jsonify({
            "ok": False,
            "success": False,
            "error": "Vui lòng nhập 4 số cuối hoặc đầy đủ SĐT Zalo đã đặt đơn.",
            "msg": "Vui lòng nhập 4 số cuối hoặc đầy đủ SĐT Zalo đã đặt đơn.",
        }), 400

    if data.get("rating") is None:
        return jsonify({
            "ok": False,
            "success": False,
            "error": "Vui lòng chọn số sao đánh giá (từ 1 đến 5 sao).",
            "msg": "Vui lòng chọn số sao đánh giá (từ 1 đến 5 sao).",
        }), 400

    ok_r, rating, r_err = parse_strict_int_bounded(
        data.get("rating"),
        min_v=1,
        max_v=5,
        label="Số sao đánh giá",
    )
    if not ok_r:
        return jsonify({
            "ok": False,
            "success": False,
            "error": r_err,
            "msg": r_err,
        }), 400

    comment = safe_str(data.get("comment"), max_len=500)

    models.init_db()
    db = models.SessionLocal()
    try:
        order = db.query(models.Order).filter(models.Order.order_id == order_id).first()
        if not order:
            return jsonify({
                "ok": False,
                "success": False,
                "error": "Không tìm thấy mã đơn hàng này trong hệ thống.",
                "msg": "Không tìm thấy mã đơn hàng này trong hệ thống.",
            }), 404

        if str(order.status or "").strip().upper() not in ("PAID", "PROCESSING", "COMPLETED", "DONE"):
            return jsonify({
                "ok": False,
                "success": False,
                "error": "Chỉ đơn hàng đã thanh toán hoặc hoàn thành mới được gửi đánh giá.",
                "msg": "Chỉ đơn hàng đã thanh toán hoặc hoàn thành mới được gửi đánh giá.",
            }), 400

        order_phone = normalize_phone_vn(order.zalo or "")
        order_digits = re.sub(r"\D+", "", order_phone)
        if not order_digits or len(order_digits) < 4:
            return jsonify({
                "ok": False,
                "success": False,
                "error": "Đơn hàng này không có SĐT Zalo xác thực để đánh giá công khai.",
                "msg": "Đơn hàng này không có SĐT Zalo xác thực để đánh giá công khai.",
            }), 403

        if len(verifier_digits) == 4:
            matched = hmac.compare_digest(order_digits[-4:], verifier_digits)
        else:
            provided_norm = normalize_phone_vn(raw_verifier)
            matched = bool(provided_norm and order_phone and hmac.compare_digest(order_phone, provided_norm))

        if not matched:
            return jsonify({
                "ok": False,
                "success": False,
                "error": "SĐT Zalo hoặc 4 số cuối không khớp với chủ đơn hàng.",
                "msg": "SĐT Zalo hoặc 4 số cuối không khớp với chủ đơn hàng.",
            }), 403

        existing_rev = db.query(models.Review).filter(models.Review.order_id == order.order_id).first()
        if existing_rev is not None:
            return jsonify({
                "ok": False,
                "success": False,
                "error": "Đơn hàng này đã được đánh giá trước đó.",
                "msg": "Đơn hàng này đã được đánh giá trước đó.",
            }), 409

        masked_customer = mask_phone(order_phone) if order_phone else "Khách Hàng VIP"
        rev = models.Review(
            order_id=order.order_id,
            service_type=str(order.service_type or "mxh").strip().lower(),
            rating=rating,
            comment=comment,
            customer_name=masked_customer,
        )
        order.rating = rating
        order.review_comment = comment
        db.add(rev)
        db.commit()
        db.refresh(rev)

        reward_res = None
        if str(getattr(order, "status", "") or "").strip().upper() == "COMPLETED":
            try:
                from services.growth_rewards import issue_review_reward_voucher

                reward_res = issue_review_reward_voucher(db, order, rating)
            except Exception as rew_exc:
                logger.warning("issue_review_reward_voucher skipped for %s: %s", order.order_id, rew_exc)
                try:
                    db.rollback()
                except Exception:
                    pass
                reward_res = None

        invalidate_runtime_caches()

        svc_key = str(rev.service_type or "mxh").strip().lower()
        masked_disp = _mask_reviewer_display(rev.customer_name)
        review_badges = []
        try:
            from services.growth_rewards import compute_community_badges

            cb_res = compute_community_badges(db)
            if isinstance(cb_res, dict):
                review_badges = list(
                    (cb_res.get("by_review_id") or {}).get(rev.id)
                    or (cb_res.get("by_order_id") or {}).get(order.order_id)
                    or (cb_res.get("by_masked_phone") or {}).get(masked_disp)
                    or []
                )
        except Exception as badge_exc:
            logger.debug("compute_community_badges skipped on POST /api/public/reviews: %s", badge_exc)
            try:
                db.rollback()
            except Exception:
                pass
            review_badges = []

        review_out = {
            "id": rev.id,
            "order_id_masked": _mask_order_id_public(rev.order_id),
            "service_type": svc_key,
            "service_label": _REVIEW_SERVICE_LABELS.get(svc_key, svc_key.upper()),
            "rating": rev.rating,
            "comment": str(rev.comment or ""),
            "customer_name": masked_disp,
            "zalo_masked": masked_disp,
            "badges": review_badges,
            "created_at": format_datetime_vn(rev.created_at) if rev.created_at else "",
        }
        return jsonify({
            "ok": True,
            "success": True,
            "review": review_out,
            "badges": review_badges,
            "reward_voucher": reward_res,
            "msg": "Cảm ơn bạn đã gửi đánh giá xác thực!",
        }), 201
    except Exception as exc:
        db.rollback()
        logger.error("Error submitting public review: %s", exc)
        return jsonify({
            "ok": False,
            "success": False,
            "error": "Không thể lưu đánh giá lúc này, vui lòng thử lại sau.",
            "msg": "Không thể lưu đánh giá lúc này, vui lòng thử lại sau.",
        }), 500
    finally:
        db.close()


def _is_blog_article_enabled_by_services(article: dict, services_enabled: dict) -> bool:
    if not isinstance(article, dict) or not isinstance(services_enabled, dict):
        return True
    slug = str(article.get("slug") or "").strip().lower()
    cta_url = str(article.get("cta_url") or "").strip().lower()
    svc_key = str(article.get("service_key") or article.get("service_type") or "").strip().lower()
    title_kw = f"{article.get('h1_title') or ''} {article.get('primary_keyword') or ''}".lower()

    if not services_enabled.get("chungsuc", True):
        if (
            svc_key == "chungsuc"
            or "chung-suc" in slug
            or "chungsuc" in slug
            or "tab=chungsuc" in cta_url
            or "chung sức" in title_kw
            or "chung suc" in title_kw
        ):
            return False
    if not services_enabled.get("premium", True):
        if (
            svc_key == "premium"
            or "tai-khoan-premium" in slug
            or "cho-premium" in slug
            or "tab=premium" in cta_url
        ):
            return False
    return True


def _build_blog_free_tools_list() -> list:
    from services.catalog_registry import get_free_tools_catalog

    tools_out = []
    for item in get_free_tools_catalog(active_only=True):
        t = dict(item)
        t.setdefault("tool_key", t.get("key") or "")
        t.setdefault("h1_title", t.get("title") or t.get("short_label") or "")
        t.setdefault("meta_title", t["h1_title"])
        t.setdefault("meta_description", t.get("description") or "")
        t.setdefault("excerpt", t.get("description") or "")
        t.setdefault("is_tool", True)
        tools_out.append(t)
    return tools_out


@app.route("/blog", methods=["GET"])
def public_blog_index():
    from services.catalog_registry import (
        get_free_tools_count,
        get_services_catalog,
    )

    g._seo_edge_cacheable = True
    base_url = _get_seo_public_base_url()
    cfg = load_config()
    services_enabled = get_services_enabled(cfg.get("services_enabled"))
    services_catalog = get_services_catalog(cfg=cfg, include_maintenance=True)

    tool_pages, raw_static_pages, raw_dynamic_articles = _get_seo_catalog()
    static_pages = [
        p for p in raw_static_pages if _is_blog_article_enabled_by_services(p, services_enabled)
    ]
    dynamic_articles = [
        a for a in raw_dynamic_articles if _is_blog_article_enabled_by_services(a, services_enabled)
    ]
    # #133 Append published AI SEO blog posts to /blog index
    try:
        from services.marketing_blog import list_published_blog_posts

        for bp_post in list_published_blog_posts(limit=50):
            dynamic_articles.append({
                "slug": f"blog/{bp_post['slug']}",
                "url": f"/blog/{bp_post['slug']}",
                "h1_title": bp_post["title"],
                "meta_title": bp_post["title"],
                "meta_description": bp_post.get("meta_description") or "",
                "excerpt": bp_post.get("meta_description") or "",
                "category": "mxh",
                "updated_at": bp_post.get("updated_at") or "",
            })
    except Exception as exc:
        logger.debug("marketing_blog index merge skipped: %s", exc)

    free_tools = _build_blog_free_tools_list()
    free_tools_count = get_free_tools_count(active_only=True)
    core_tools_count = get_free_tools_count(active_only=True, core_only=True)

    active_category = safe_str(request.args.get("category"), max_len=32).strip().lower() or "all"
    if active_category not in ("all", "tool", "lienquan", "mxh", "gift_tips"):
        active_category = "all"

    all_articles = list(dynamic_articles) + list(static_pages)
    if active_category == "all":
        filtered_articles = all_articles
    elif active_category == "tool":
        filtered_articles = list(free_tools)
    else:
        filtered_articles = [a for a in all_articles if a.get("category") == active_category]

    collection_schema = {
        "@context": "https://schema.org",
        "@type": "CollectionPage",
        "name": f"Cẩm Nang Dịch Vụ & Bộ {free_tools_count} Công Cụ Miễn Phí — DTHub",
        "url": f"{base_url}/blog",
        "description": f"Thư viện {free_tools_count} công cụ MXH/Liên Quân miễn phí và cẩm nang hướng dẫn chi tiết từ DTHub.",
    }
    breadcrumb_schema = {
        "@context": "https://schema.org",
        "@type": "BreadcrumbList",
        "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": "Trang chủ", "item": f"{base_url}/"},
            {"@type": "ListItem", "position": 2, "name": "Cẩm nang & Công cụ", "item": f"{base_url}/blog"},
        ],
    }
    json_ld_blocks = [collection_schema, breadcrumb_schema]
    schema_json = _safe_json_ld({"@context": "https://schema.org", "@graph": json_ld_blocks})

    return render_template(
        "blog_index.html",
        tool_pages=tool_pages,
        all_tool_pages=tool_pages,
        free_tools=free_tools,
        free_tools_count=free_tools_count,
        tools_count=free_tools_count,
        core_tools_count=core_tools_count,
        services_catalog=services_catalog,
        services_enabled=services_enabled,
        static_pages=static_pages,
        dynamic_articles=dynamic_articles,
        articles=all_articles,
        all_articles=all_articles,
        filtered_articles=filtered_articles,
        active_category=active_category,
        json_ld_blocks=json_ld_blocks,
        schema_json=schema_json,
        canonical_url=f"{base_url}/blog",
        canonical_path="/blog",
        page_title=f"Cẩm Nang & Bộ {free_tools_count} Công Cụ MXH, Liên Quân Miễn Phí — DTHub",
        page_description=(
            f"Sử dụng miễn phí {free_tools_count} công cụ tải TikTok không logo, kiểm tra Shadowban TikTok, "
            "tính thu nhập kênh, check UID Liên Quân, lấy UID Facebook, kiểm tra link công khai, "
            "tạo mã QR và đọc cẩm nang dịch vụ DTHub."
        ),
    )


@app.route("/<string:seo_slug>", methods=["GET"])
def serve_seo_slug_page(seo_slug):
    slug = str(seo_slug or "").strip().lower()
    if not slug or len(slug) > 140 or "." in slug or "/" in slug or not re.match(r"^[a-z0-9-]+$", slug):
        abort(404)

    import services.seo_pages as _seo_pages_mod
    RESERVED_SLUGS = getattr(_seo_pages_mod, "RESERVED_SLUGS", ())
    SEO_SLUG_ALIASES = getattr(_seo_pages_mod, "SEO_SLUG_ALIASES", {})
    get_tool_seo_page = _seo_pages_mod.get_tool_seo_page
    get_static_seo_page = _seo_pages_mod.get_static_seo_page
    get_all_tool_pages = _seo_pages_mod.get_all_tool_pages
    get_all_static_pages = _seo_pages_mod.get_all_static_pages

    # Canonical 301 redirect for SEO slug aliases (e.g. /buff-do-hot-lien-quan -> /tang-do-hot-lien-quan)
    # Checked BEFORE reserved_all because alias keys are also reserved against dynamic article creation.
    if isinstance(SEO_SLUG_ALIASES, dict):
        alias_target = str(SEO_SLUG_ALIASES.get(slug) or "").strip().lstrip("/").lower()
        if alias_target and alias_target != slug:
            if request.query_string:
                # Preserve ordering and duplicate keys in retired tool links.
                # Never mark query-bearing redirects as shared-cache eligible.
                from urllib.parse import quote_from_bytes
                query = quote_from_bytes(request.query_string, safe="!&$'()*+,-./:;=?@_%~")
                response = redirect(f"/{alias_target}?{query}", code=301)
                response.headers["Cache-Control"] = "private, no-store"
                return response
            g._seo_redirect_edge_cacheable = True
            resp_301 = redirect(f"/{alias_target}", code=301)
            resp_301.headers["Cache-Control"] = "public, s-maxage=86400"
            resp_301.headers.pop("Vary", None)
            resp_301.headers.pop("Set-Cookie", None)
            return resp_301

    reserved_all = (
        set(_SEO_RESERVED_SLUGS)
        | set(_FALLBACK_RESERVED_SEO_SLUGS)
        | {str(s).strip().lower() for s in (RESERVED_SLUGS or ())}
    )
    if slug in reserved_all:
        abort(404)

    page = None
    raw_tool = get_tool_seo_page(slug)
    if raw_tool:
        page = _normalize_seo_page_dict(raw_tool, source_default="tool")
    else:
        raw_static = get_static_seo_page(slug)
        if raw_static:
            page = _normalize_seo_page_dict(raw_static, source_default="static")
        else:
            seo_model = getattr(models, "SeoArticle", None)
            if seo_model is not None:
                db = models.SessionLocal()
                try:
                    art = (
                        db.query(seo_model)
                        .filter(
                            seo_model.slug == slug,
                            seo_model.is_published == True,  # noqa: E712
                        )
                        .first()
                    )
                    if art is not None:
                        page = _normalize_seo_page_dict(art.to_dict(), source_default="dynamic")
                        try:
                            art.views_count = int(art.views_count or 0) + 1
                            db.commit()
                        except Exception:
                            db.rollback()
                except Exception as exc:
                    try:
                        db.rollback()
                    except Exception:
                        pass
                    logger.debug("SeoArticle lookup failed for %s: %s", slug, exc)
                finally:
                    db.close()

    if not page:
        abort(404)

    g._seo_edge_cacheable = True
    base_url = _get_seo_public_base_url()
    all_tool_pages = [_normalize_seo_page_dict(p, source_default="tool") for p in (get_all_tool_pages() or [])]
    all_static_pages = [_normalize_seo_page_dict(p, source_default="static") for p in (get_all_static_pages() or [])]
    dynamic_articles = _list_published_seo_articles_cached()

    same_cat = [
        p for p in (all_tool_pages + dynamic_articles + all_static_pages)
        if p.get("slug") != slug and p.get("category") == page.get("category")
    ]
    other_pool = [
        p for p in (all_tool_pages + dynamic_articles + all_static_pages)
        if p.get("slug") != slug and p.get("category") != page.get("category")
    ]
    related_pages = (same_cat + other_pool)[:6]

    json_ld_blocks, schema_json = _build_seo_page_schemas(page, base_url=base_url)
    if slug == "tao-anh-the-locket-lien-quan":
        try:
            maintenance = _get_public_hotlike_service_status(force_refresh=False, allow_remote=False)
            if maintenance.get("is_maintenance"):
                page = dict(page, cta_url="/?tab=locket", cta_label="Xem gói Locket Gold")
        except Exception:
            pass
    template_name = "seo_tool_page.html" if page.get("is_tool") else "seo_page.html"
    seo_free_tools_count = len(all_tool_pages)
    try:
        from services.catalog_registry import get_free_tools_count

        seo_free_tools_count = get_free_tools_count(active_only=True)
    except Exception:
        pass

    return render_template(
        template_name,
        page=page,
        all_tool_pages=all_tool_pages,
        tool_pages=all_tool_pages,
        free_tools_count=seo_free_tools_count,
        related_pages=related_pages,
        json_ld_blocks=json_ld_blocks,
        schema_json=schema_json,
        canonical_url=f"{base_url}/{slug}",
        canonical_path=f"/{slug}",
        page_title=page.get("meta_title") or page.get("h1_title") or "DTHub",
        page_description=page.get("meta_description") or page.get("excerpt") or "",
    )


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    print("=" * 65)
    print(" 🚀 DTHUB - HỆ THỐNG DỊCH VỤ TỔNG HỢP TỰ ĐỘNG 24/7")
    print(f" 🌐 Khởi động trên cổng: http://localhost:{port}")
    print("    • 🎮 Chung Sức Liên Quân Mobile")
    print("    • 💛 Nâng Cấp Locket Gold iOS")
    print("    • 🚀 Dịch Vụ Mạng Xã Hội Đa Nền Tảng")
    print(f" ⚙️ Quản trị viên: http://localhost:{port}/admin")
    print("=" * 65)
    app.run(host="0.0.0.0", port=port, debug=False)
