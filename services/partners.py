import os
import re
import sys
import json
import math
import time
import uuid
import hashlib
import secrets
import threading
import unicodedata
import requests
from services.http_pool import DEFAULT_HTTP_TIMEOUT, pooled_get, pooled_post
import logging
from html import escape
from html.parser import HTMLParser
from datetime import datetime
from urllib.parse import urlparse
from config_manager import config_manager
from services.telegram_bot import send_telegram_msg
from utils import clean_locket_username, extract_invite_code, format_currency_vnd, now_gmt7
import models

logger = logging.getLogger(__name__)


def _new_independent_session():
    factory = getattr(models.SessionLocal, "session_factory", None)
    if callable(factory):
        return factory()
    return models.SessionLocal()

LOCKET_SHADOW_MODULE_URL = "https://raw.githubusercontent.com/dth20006/shadow/main/dth.sgmodule"

AUTONHANH_API_BASE = "https://autonhanh.com/api"
AUTONHANH_BATCH_TIMEOUT = (5, 25)
AUTONHANH_STATUS_TIMEOUT = (2.5, 4.0)
DEFAULT_AUTONHANH_API_TOKEN = os.environ.get("AUTONHANH_API_TOKEN", "")
AUTONANH_SERVICE_STATUS_TTL = 180
_autonanh_service_status_cache = {}
_autonanh_service_status_lock = threading.Lock()


def get_cached_autonanh_service_status(service_code="FOLLOWHOT"):
    """Zero-network read of the latest in-memory cached AutoNhanh service status."""
    code = str(service_code or "").strip()
    if not code:
        return None
    with _autonanh_service_status_lock:
        cached = _autonanh_service_status_cache.get(code)
        if cached and isinstance(cached.get("status"), dict):
            return dict(cached["status"])
    return None


def _ensure_standard_status_headers(headers: dict) -> dict:
    merged = dict(headers or {})
    merged.setdefault(
        "User-Agent",
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    )
    merged.setdefault("Accept", "application/json, text/html;q=0.9, */*;q=0.8")
    merged.setdefault("Accept-Language", "vi-VN,vi;q=0.9,en-US;q=0.8,en;q=0.7")
    return merged


def _autonanh_http_error(endpoint, response):
    from services.partner_http import redact_partner_secrets, safe_parse_json_response

    ok_j, parsed, parse_err = safe_parse_json_response(response, partner_name="AutoNhanh", url=endpoint)
    response_data = parsed if (ok_j and isinstance(parsed, dict)) else {}

    retry_after = None
    if getattr(response, "status_code", None) == 429:
        retry_after = response.headers.get("Retry-After") if hasattr(response, "headers") else None
        if not retry_after and isinstance(response_data, dict):
            details = response_data.get("details")
            if isinstance(details, dict):
                retry_after = details.get("retryAfterSeconds")

    if isinstance(response_data, dict):
        error_code = response_data.get("error")
        error_message = response_data.get("message")
        if error_code == "INVALID_SHOP_MODE":
            error_message = (
                "Verify the shop/API credentials and that this endpoint supports the submitted service and payload."
            )
        if error_code or error_message:
            detail = f" ({error_code})" if error_code else ""
            message = f": {error_message}" if error_message else ""
            retry_detail = f" | Retry-After: {retry_after}s" if retry_after else ""
            return redact_partner_secrets(
                f"URL: {endpoint} | HTTP {response.status_code} | AutoNhanh error{detail}"
                f"{message}{retry_detail}"
            )

    if not ok_j and parse_err:
        return parse_err
    excerpt = redact_partner_secrets(" ".join((getattr(response, "text", None) or "").split())[:200])
    retry_detail = f" | Retry-After: {retry_after}s" if retry_after else ""
    return f"URL: {endpoint} | HTTP {getattr(response, 'status_code', 'N/A')} | Response: {excerpt}{retry_detail}"


# ==========================================
# 1. AUTONHANH (CHUNG SỨC LIÊN QUÂN)
# ==========================================
def autonhanh_login():
    cfg = config_manager.load_config()
    an_cfg = cfg.get("autonhanh", {})
    username = str(an_cfg.get("username") or os.environ.get("AUTONHANH_USERNAME") or "").strip()
    password = str(an_cfg.get("password") or os.environ.get("AUTONHANH_PASSWORD") or "").strip()
    if not username or not password:
        return None, "Chưa cấu hình tài khoản/mật khẩu AutoNhanh (AUTONHANH_USERNAME / AUTONHANH_PASSWORD)."

    try:
        url = f"{AUTONHANH_API_BASE}/auth/login"
        from services.partner_http import build_partner_headers, safe_parse_json_response
        r = pooled_post(
            url,
            json={"username": username, "password": password},
            headers=build_partner_headers({"Content-Type": "application/json"}),
            requests_mod=requests,
            timeout=DEFAULT_HTTP_TIMEOUT,
        )
        ok_j, parsed_login, _ = safe_parse_json_response(
            r,
            partner_name="AutoNhanh",
            url=url,
            secret_values=(password,),
        )
        data = parsed_login if (ok_j and isinstance(parsed_login, dict)) else {}
        if r.status_code == 200 and data.get("token"):
            token = data["token"]
            an_cfg["token"] = token
            cfg["autonhanh"] = an_cfg
            config_manager.save_config(cfg, sync_github=False)
            return token, None
        return None, data.get("message") or _autonanh_http_error(url, r)
    except Exception as e:
        return None, f"URL: {AUTONHANH_API_BASE}/auth/login | HTTP N/A | Response: {str(e)[:200]}"


def _autonanh_headers(an_cfg, force_login=False):
    api_token = str(an_cfg.get("api_token") or "").strip()
    if not api_token:
        raw_tok = str(an_cfg.get("token") or "").strip()
        if raw_tok.startswith("autn_"):
            api_token = raw_tok
        elif not raw_tok and DEFAULT_AUTONHANH_API_TOKEN:
            api_token = DEFAULT_AUTONHANH_API_TOKEN

    if api_token.startswith("autn_") and not force_login:
        return {
            "x-api-token": api_token,
            "Content-Type": "application/json",
            "Accept": "application/json"
        }, "api_token", None

    bearer = str(an_cfg.get("token") or "").strip()
    if force_login or not bearer or bearer.startswith("autn_"):
        bearer, err = autonhanh_login()
        if not bearer:
            env_cookie = str(
                os.environ.get("AUTONHANH_COOKIE")
                or os.environ.get("AUTONHANH_WEB_COOKIE")
                or os.environ.get("MOTHER_SITE_COOKIE")
                or an_cfg.get("web_cookie")
                or ""
            ).strip()
            if env_cookie:
                return {
                    "Cookie": env_cookie,
                    "Content-Type": "application/json",
                    "Accept": "application/json",
                }, "cookie", None
            return None, "bearer", err

    return {
        "Authorization": f"Bearer {bearer}",
        "Content-Type": "application/json",
        "Accept": "application/json"
    }, "bearer", None


def _friendly_maintenance_reason(code: str, raw_reason: str = "") -> str:
    """Chuyển lý do bảo trì sang tiếng Việt tự nhiên, không lộ tên web mẹ ra UI khách."""
    c = str(code or "").strip().upper()
    cleaned = str(raw_reason or "").strip()
    if cleaned and not re.search(r"(?i)autonhanh|postlike|chungsuc|followhot", cleaned):
        return cleaned
    if c == "POSTLIKE":
        return "Gói Hot like khoảnh khắc hiện đang tạm bảo trì. Vui lòng chọn Hot lửa hoặc quay lại sau."
    if c == "FOLLOWHOT":
        return "Gói Hot lửa hiện đang tạm bảo trì. Vui lòng quay lại sau."
    if c == "CHUNGSUC":
        return "Dịch vụ Chung Sức Liên Quân hiện đang tạm bảo trì. Vui lòng quay lại sau."
    return "Dịch vụ hiện đang tạm bảo trì. Vui lòng thử lại sau."


def _autonanh_service_item_is_maintenance(service):
    """Evaluate a single /api/services entry using live AutoNhanh flags (isActive + shopManaged.available + packages)."""
    if not isinstance(service, dict):
        return True, "Không đọc được thông tin dịch vụ."

    maintenance_packages = _autonanh_service_package_maintenance(service)
    service_maintenance_flag = any(
        service.get(key) is True
        for key in ("is_maintenance", "isMaintenance", "maintenance")
    )
    shop_managed = service.get("shopManaged")
    shop_unavailable = (
        isinstance(shop_managed, dict)
        and shop_managed.get("available") is False
    )
    is_maint = (
        not service.get("isActive", False)
        or shop_unavailable
        or service_maintenance_flag
        or bool(maintenance_packages)
    )
    if not is_maint:
        return False, ""

    code = str(service.get("code") or "").strip().upper()
    raw_reason = str(
        service.get("maintenanceReason")
        or service.get("maintenance_reason")
        or service.get("maintenanceMessage")
        or service.get("message")
        or ""
    ).strip()
    if not raw_reason and maintenance_packages:
        package_names = [
            str(package.get("name") or package.get("code") or "").strip()
            for package in maintenance_packages
        ]
        package_names = [name for name in package_names if name and not re.search(r"(?i)autonhanh|postlike|chungsuc", name)]
        if package_names:
            reason = f"Gói {', '.join(package_names)} hiện đang tạm bảo trì. Vui lòng chọn gói khác hoặc quay lại sau."
        else:
            reason = _friendly_maintenance_reason(code, "")
    else:
        reason = _friendly_maintenance_reason(code, raw_reason)
    return True, reason


def _autonanh_service_package_maintenance(service):
    packages = service.get("packages")
    if isinstance(packages, dict):
        packages = list(packages.values())
    if not isinstance(packages, list):
        return []

    maintenance_packages = []
    for package in packages:
        if not isinstance(package, dict):
            continue
        is_maintenance = any(
            package.get(key) is True
            for key in ("is_maintenance", "isMaintenance", "maintenance")
        )
        if "isActive" in package and package.get("isActive") is False:
            is_maintenance = True
        if is_maintenance:
            maintenance_packages.append(package)
    return maintenance_packages


def _strip_vietnamese_accents(text):
    raw = str(text or "").replace("đ", "d").replace("Đ", "D")
    decomposed = unicodedata.normalize("NFD", raw)
    without_marks = "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")
    return " ".join(without_marks.lower().split())


def _has_maintenance_marker(text):
    norm = _strip_vietnamese_accents(text)
    return ("bao tri" in norm) or ("maintenance" in norm)


def _is_placeholder_option(opt):
    txt = str(opt.get("text") or "").strip()
    if _has_maintenance_marker(txt):
        return False
    val = str(opt.get("value") or "").strip()
    if not val:
        return True
    norm = _strip_vietnamese_accents(txt)
    return norm in ("-- chon goi --", "chon goi", "-- select --", "select package")


def _json_pkg_is_maintenance(pkg):
    if any(
        pkg.get(k) is True
        for k in ("is_maintenance", "isMaintenance", "maintenance", "disabled", "is_disabled", "isDisabled")
    ):
        return True
    for active_key in ("isActive", "is_active", "active"):
        if active_key in pkg and pkg.get(active_key) is False:
            return True
    st = str(pkg.get("status") or "").strip().lower()
    if st in ("maintenance", "disabled", "inactive", "off"):
        return True
    label = " ".join(
        str(pkg.get(k) or "")
        for k in ("name", "title", "label", "text", "status_text", "description")
    )
    return _has_maintenance_marker(label)


def _evaluate_hotlike_packages_json(payload, allow_empty_list=False):
    if isinstance(payload, dict):
        if any(
            payload.get(k) is True
            for k in ("is_maintenance", "isMaintenance", "maintenance", "disabled")
        ):
            return "maintenance"
        packages = None
        for key in ("packages", "data", "services", "items"):
            if key in payload:
                packages = payload.get(key)
                break
        if isinstance(packages, dict):
            packages = list(packages.values())
        if isinstance(packages, list):
            if not packages:
                return "maintenance" if allow_empty_list else None
            pkg_dicts = [p for p in packages if isinstance(p, dict)]
            if not pkg_dicts:
                return None
            available = sum(1 for p in pkg_dicts if not _json_pkg_is_maintenance(p))
            return "maintenance" if available == 0 else "active"
        return None
    if isinstance(payload, list):
        if not payload:
            return "maintenance" if allow_empty_list else None
        pkg_dicts = [p for p in payload if isinstance(p, dict)]
        if not pkg_dicts:
            return None
        available = sum(1 for p in pkg_dicts if not _json_pkg_is_maintenance(p))
        return "maintenance" if available == 0 else "active"
    return None


class _HotPackagesHTMLParser(HTMLParser):
    """Parse package <select> elements, data-service-packages JSON, and login forms from mother HTML."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.selects = []
        self.data_package_blobs = []
        self.has_login_form = False
        self._current_select = None
        self._select_depth = 0
        self._in_option = False
        self._current_option_disabled = False
        self._current_option_value = ""
        self._current_option_text = []

    @property
    def found_select(self):
        return bool(self.selects)

    @property
    def select_disabled(self):
        return any(s.get("disabled") for s in self.selects)

    @property
    def options(self):
        return self.selects[0]["options"] if self.selects else []

    def handle_starttag(self, tag, attrs):
        tag_lower = tag.lower()
        attr_map = {str(k).lower(): v for k, v in attrs}
        if "data-service-packages" in attr_map and attr_map["data-service-packages"]:
            self.data_package_blobs.append(str(attr_map["data-service-packages"]).strip())
        if tag_lower == "input" and str(attr_map.get("type") or "").strip().lower() == "password":
            self.has_login_form = True
        if tag_lower == "select":
            if self._current_select is None:
                self._current_select = {
                    "id": str(attr_map.get("id") or "").strip(),
                    "name": str(attr_map.get("name") or "").strip(),
                    "disabled": "disabled" in attr_map,
                    "has_data_attr": "data-service-packages" in attr_map,
                    "data_service_packages": str(attr_map.get("data-service-packages") or "").strip(),
                    "options": [],
                }
                self._select_depth = 1
            else:
                self._select_depth += 1
        elif self._current_select is not None and tag_lower == "option":
            self._in_option = True
            self._current_option_disabled = "disabled" in attr_map
            self._current_option_value = str(attr_map.get("value") or "").strip()
            self._current_option_text = []

    def handle_endtag(self, tag):
        tag_lower = tag.lower()
        if self._current_select is not None and tag_lower == "option" and self._in_option:
            text = " ".join("".join(self._current_option_text).split())
            self._current_select["options"].append({
                "value": self._current_option_value,
                "disabled": self._current_option_disabled,
                "text": text,
            })
            self._in_option = False
            self._current_option_text = []
        elif self._current_select is not None and tag_lower == "select":
            self._select_depth -= 1
            if self._select_depth <= 0:
                self.selects.append(self._current_select)
                self._current_select = None
                self._in_option = False

    def handle_data(self, data):
        if self._in_option and data:
            self._current_option_text.append(data)


def _select_is_hotlike_candidate(sel):
    if str(sel.get("id") or "").strip().lower() == "hot-packages":
        return True
    if sel.get("has_data_attr"):
        return True
    sel_ident = _strip_vietnamese_accents(f"{sel.get('id', '')} {sel.get('name', '')}")
    if any(k in sel_ident for k in ("hot", "package", "goi", "like")):
        return True
    for opt in sel.get("options") or []:
        if _is_placeholder_option(opt):
            continue
        norm = _strip_vietnamese_accents(opt.get("text") or "")
        if any(k in norm for k in ("hot", "like", "xu", "khoanh khac", "bao tri", "maintenance")):
            return True
    return False


def parse_hotlike_packages_html(html_text):
    """Determine maintenance/active/unknown status from mother-site HTML or JSON payload."""
    maint_result = {
        "status": "maintenance",
        "is_maintenance": True,
        "reason": "Dịch vụ Tăng Hot (FOLLOWHOT) hiện đang bảo trì trên hệ thống.",
    }
    active_result = {
        "status": "active",
        "is_maintenance": False,
        "reason": "",
    }
    unknown_result = {
        "status": "unknown",
        "is_maintenance": None,
        "reason": "",
    }

    if not html_text or not isinstance(html_text, str):
        return unknown_result

    stripped = html_text.strip()
    if stripped.startswith("{") or stripped.startswith("["):
        try:
            payload = json.loads(stripped)
            verdict = _evaluate_hotlike_packages_json(payload, allow_empty_list=True)
            if verdict == "maintenance":
                return maint_result
            if verdict == "active":
                return active_result
            return unknown_result
        except (ValueError, TypeError):
            pass

    parser = _HotPackagesHTMLParser()
    try:
        parser.feed(html_text)
        parser.close()
    except Exception:
        return unknown_result

    # Close unclosed <select> defensively if HTML fragment omitted </select>
    if parser._current_select is not None:
        parser.selects.append(parser._current_select)
        parser._current_select = None

    exact_select = next(
        (s for s in parser.selects if str(s.get("id") or "").strip().lower() == "hot-packages"),
        None,
    )
    target_select = exact_select or next(
        (s for s in parser.selects if _select_is_hotlike_candidate(s)),
        None,
    )

    if parser.has_login_form and target_select is None:
        return unknown_result

    if target_select is not None:
        if target_select.get("disabled"):
            return maint_result

        json_blob = str(target_select.get("data_service_packages") or "").strip()
        json_verdict = None
        if json_blob and json_blob != "[]":
            try:
                json_verdict = _evaluate_hotlike_packages_json(json.loads(json_blob), allow_empty_list=False)
            except (ValueError, TypeError):
                json_verdict = None
        if json_verdict == "maintenance":
            return maint_result

        real_options = [opt for opt in (target_select.get("options") or []) if not _is_placeholder_option(opt)]
        if real_options:
            all_maint = all(
                bool(opt.get("disabled")) or _has_maintenance_marker(opt.get("text"))
                for opt in real_options
            )
            return maint_result if all_maint else active_result

        if json_verdict == "active":
            return active_result
        return unknown_result

    for blob in parser.data_package_blobs:
        if blob and blob != "[]":
            try:
                verdict = _evaluate_hotlike_packages_json(json.loads(blob), allow_empty_list=False)
                if verdict == "maintenance":
                    return maint_result
                if verdict == "active":
                    return active_result
            except (ValueError, TypeError):
                continue

    return unknown_result


def _resolve_unknown_hotlike_status(service_code, cached):
    db_state = {
        "fire_maintenance": False,
        "moment_maintenance": False,
        "fire_status": "UNKNOWN",
        "moment_status": "UNKNOWN",
        "checked_at": None,
        "raw_reason": "",
    }
    try:
        loaded = models.get_hotlike_maintenance_state()
        if isinstance(loaded, dict):
            db_state.update(loaded)
    except Exception as exc:
        logger.warning("get_hotlike_maintenance_state failed: %s", exc)

    cached_status = cached.get("status") if (cached and isinstance(cached.get("status"), dict)) else {}
    cached_maint = bool(cached_status.get("is_maintenance"))
    fire_maint = bool(db_state.get("fire_maintenance"))
    moment_maint = bool(db_state.get("moment_maintenance"))
    is_maint = fire_maint or moment_maint or cached_maint

    reason = ""
    if is_maint:
        reason = str(
            db_state.get("raw_reason")
            or cached_status.get("reason")
            or "Dịch vụ Tăng Hot (FOLLOWHOT) hiện đang bảo trì trên hệ thống."
        ).strip()

    return {
        "service_code": service_code,
        "status": "unknown",
        "status_label": "Không xác định / Hết cookie",
        "is_maintenance": is_maint,
        "fire_maintenance": fire_maint,
        "moment_maintenance": moment_maint,
        "fire_status": str(db_state.get("fire_status") or "UNKNOWN"),
        "moment_status": str(db_state.get("moment_status") or "UNKNOWN"),
        "checked_at": db_state.get("checked_at"),
        "reason": reason,
    }


def _build_hotlike_web_headers(an_cfg):
    ua = str(
        os.environ.get("MOTHER_SITE_UA")
        or an_cfg.get("web_ua")
        or "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    ).strip()
    page_headers = {
        "Accept": "text/html,application/xhtml+xml",
        "User-Agent": ua,
    }
    cookie = str(
        os.environ.get("MOTHER_SITE_COOKIE")
        or os.environ.get("AUTONHANH_WEB_COOKIE")
        or an_cfg.get("web_cookie")
        or ""
    ).strip()
    if cookie:
        page_headers["Cookie"] = cookie
    return page_headers


def _resolve_hotlike_page_urls(an_cfg):
    fire_url = str(
        an_cfg.get("hotlike_fire_page_url")
        or os.environ.get("AUTONHANH_FIRE_PAGE_URL")
        or an_cfg.get("hotlike_page_url")
        or os.environ.get("AUTONHANH_HOTLIKE_PAGE_URL")
        or ""
    ).strip()
    moment_url = str(
        an_cfg.get("hotlike_moment_page_url")
        or os.environ.get("AUTONHANH_MOMENT_PAGE_URL")
        or ""
    ).strip()
    if not moment_url and fire_url:
        parsed_fire = urlparse(fire_url)
        if parsed_fire.path.rstrip("/") == "/tang-hot-like":
            moment_url = parsed_fire._replace(
                path="/tang-hot-like-khoanh-khac", query="", fragment=""
            ).geturl()
    return fire_url, moment_url


def _fetch_hotlike_page_status(url, page_headers, timeout=None):
    req_timeout = AUTONHANH_STATUS_TIMEOUT if timeout is None else timeout
    try:
        page_resp = pooled_get(
            url,
            headers=_ensure_standard_status_headers(page_headers),
            requests_mod=requests,
            timeout=req_timeout,
            allow_redirects=False,
        )
    except requests.RequestException as exc:
        logger.debug("Transient AutoNhanh page status fetch error (%s): %s", url, exc)
        return {"status": "unknown", "is_maintenance": None, "reason": ""}

    if page_resp.status_code in (301, 302, 303, 307, 308, 401, 403) or page_resp.status_code >= 400:
        return {"status": "unknown", "is_maintenance": None, "reason": ""}

    return parse_hotlike_packages_html(page_resp.text)


def _parsed_to_db_tuple(parsed_res):
    st = str((parsed_res or {}).get("status") or "unknown").lower()
    if st == "maintenance":
        return "MAINTENANCE", True
    if st == "active":
        return "ACTIVE", False
    return "UNKNOWN", None


def sync_hotlike_dual_maintenance(force_refresh=False, timeout=None) -> dict:
    """Fetch fire & moment mother pages independently, persist to DB, and return dual status."""
    cfg = config_manager.load_config()
    an_cfg = cfg.get("autonhanh", {}) if isinstance(cfg, dict) else {}
    fire_url, moment_url = _resolve_hotlike_page_urls(an_cfg)
    page_headers = _build_hotlike_web_headers(an_cfg)

    if not fire_url and not moment_url:
        return _resolve_unknown_hotlike_status("FOLLOWHOT", None)

    single_source = False
    if fire_url and moment_url and moment_url != fire_url:
        fire_res = _fetch_hotlike_page_status(fire_url, page_headers, timeout=timeout)
        moment_res = _fetch_hotlike_page_status(moment_url, page_headers, timeout=timeout)
    elif fire_url:
        fire_res = _fetch_hotlike_page_status(fire_url, page_headers, timeout=timeout)
        moment_res = dict(fire_res)
        single_source = True
    else:
        moment_res = _fetch_hotlike_page_status(moment_url, page_headers, timeout=timeout)
        fire_res = {"status": "unknown", "is_maintenance": None, "reason": ""}

    fire_st, fire_maint_arg = _parsed_to_db_tuple(fire_res)
    moment_st, moment_maint_arg = _parsed_to_db_tuple(moment_res)

    if fire_st == "MAINTENANCE" or moment_st == "MAINTENANCE":
        if single_source or (fire_st == "MAINTENANCE" and moment_st == "MAINTENANCE"):
            raw_reason_arg = "Dịch vụ Tăng Hot (FOLLOWHOT) hiện đang bảo trì trên hệ thống."
        elif fire_st == "MAINTENANCE":
            raw_reason_arg = "Dịch vụ Hot lửa (FOLLOWHOT) hiện đang bảo trì trên hệ thống."
        else:
            raw_reason_arg = "Dịch vụ Hot like khoảnh khắc (FOLLOWHOT) hiện đang bảo trì trên hệ thống."
    elif (
        (fire_url and fire_st == "ACTIVE" and (not moment_url or moment_st == "ACTIVE"))
        or (not fire_url and moment_url and moment_st == "ACTIVE")
    ):
        raw_reason_arg = ""
    else:
        raw_reason_arg = None

    db_state = {
        "fire_maintenance": bool(fire_maint_arg) if fire_maint_arg is not None else False,
        "moment_maintenance": bool(moment_maint_arg) if moment_maint_arg is not None else False,
        "fire_status": fire_st,
        "moment_status": moment_st,
        "checked_at": None,
        "raw_reason": raw_reason_arg or "",
    }
    prev_dual_fire = False
    prev_dual_moment = False
    try:
        with _autonanh_service_status_lock:
            _prev_c = (_autonanh_service_status_cache.get("FOLLOWHOT") or {}).get("status")
        if isinstance(_prev_c, dict) and ("fire_maintenance" in _prev_c or "moment_maintenance" in _prev_c):
            prev_dual_fire = bool(_prev_c.get("fire_maintenance"))
            prev_dual_moment = bool(_prev_c.get("moment_maintenance"))
        else:
            _hl_prev = models.get_hotlike_maintenance_state()
            if isinstance(_hl_prev, dict):
                prev_dual_fire = bool(_hl_prev.get("fire_maintenance"))
                prev_dual_moment = bool(_hl_prev.get("moment_maintenance"))
    except Exception:
        pass
    prev_reopen_seq = int(getattr(models, "_HOTLIKE_MAINT_REOPEN_SEQ", 0) or 0)
    try:
        saved = models.save_hotlike_maintenance_state(
            fire_maintenance=fire_maint_arg,
            moment_maintenance=moment_maint_arg,
            fire_status=fire_st,
            moment_status=moment_st,
            raw_reason=raw_reason_arg,
        )
        if isinstance(saved, dict):
            db_state = saved
    except Exception as exc:
        logger.warning("save_hotlike_maintenance_state failed: %s", exc)

    fire_maint = bool(db_state.get("fire_maintenance"))
    moment_maint = bool(db_state.get("moment_maintenance"))
    if int(getattr(models, "_HOTLIKE_MAINT_REOPEN_SEQ", 0) or 0) == prev_reopen_seq:
        _dispatch_upstream_reopen_fallback(
            prev_fire=prev_dual_fire,
            prev_moment=prev_dual_moment,
            prev_chungsuc=False,
            next_fire=fire_maint,
            next_moment=moment_maint,
            next_chungsuc=False,
        )
    overall_maint = fire_maint or moment_maint

    has_fresh_maint = (fire_st == "MAINTENANCE") or (moment_st == "MAINTENANCE")
    has_unknown = (fire_url and fire_st == "UNKNOWN") or (moment_url and moment_st == "UNKNOWN")

    if has_fresh_maint:
        overall_status = "maintenance"
        status_label = "Bảo trì"
        reason = raw_reason_arg
    elif has_unknown:
        overall_status = "unknown"
        status_label = "Không xác định / Hết cookie"
        reason = str(db_state.get("raw_reason") or "") if overall_maint else ""
        if overall_maint and not reason:
            reason = "Dịch vụ Tăng Hot (FOLLOWHOT) hiện đang bảo trì trên hệ thống."
    else:
        overall_status = "active"
        status_label = "Đang hoạt động"
        reason = ""

    result = {
        "service_code": "FOLLOWHOT",
        "status": overall_status,
        "status_label": status_label,
        "is_maintenance": overall_maint,
        "fire_maintenance": fire_maint,
        "moment_maintenance": moment_maint,
        "fire_status": str(db_state.get("fire_status") or fire_st),
        "moment_status": str(db_state.get("moment_status") or moment_st),
        "checked_at": db_state.get("checked_at"),
        "reason": reason,
    }
    if overall_status in ("active", "maintenance"):
        with _autonanh_service_status_lock:
            _autonanh_service_status_cache["FOLLOWHOT"] = {
                "cached_at": time.monotonic(),
                "status": dict(result),
            }
    return result


def _dispatch_upstream_reopen_fallback(
    *,
    prev_fire: bool,
    prev_moment: bool,
    prev_chungsuc: bool,
    next_fire: bool,
    next_moment: bool,
    next_chungsuc: bool,
) -> None:
    """Fallback reopen alert dispatcher when save_hotlike_maintenance_state is mocked or bypassed."""
    reopened: list[tuple[str, str]] = []
    if prev_fire and not next_fire:
        reopened.append(("fire", "Tăng Hot Lửa Liên Quân"))
    if prev_moment and not next_moment:
        reopened.append(("moment", "Tăng Tim Khoảnh Khắc Liên Quân"))
    if (prev_fire or prev_moment) and (not next_fire and not next_moment):
        reopened.append(("hotlike", "Tăng Hot Liên Quân"))
    if prev_chungsuc and not next_chungsuc:
        reopened.append(("chungsuc", "Chung Sức Liên Quân"))
    if not reopened:
        return
    try:
        from services.telegram_customer_service import notify_maintenance_reopen_for_service
    except Exception:
        return
    for svc_key, svc_label in reopened:
        try:
            notify_maintenance_reopen_for_service(svc_key, svc_label)
        except Exception as exc:
            logger.warning("Upstream maintenance reopen notify failed safely for %s: %s", svc_key, exc)


def get_autonanh_service_status(service_code="FOLLOWHOT", force_refresh=False, timeout=None):
    service_code = str(service_code or "").strip()
    if not service_code:
        raise ValueError("AutoNhanh service_code is required.")

    req_timeout = AUTONHANH_STATUS_TIMEOUT if timeout is None else timeout
    now = time.monotonic()
    with _autonanh_service_status_lock:
        cached = _autonanh_service_status_cache.get(service_code)
        if cached and not force_refresh and now - cached["cached_at"] < AUTONANH_SERVICE_STATUS_TTL:
            return dict(cached["status"])

    cfg = config_manager.load_config()
    an_cfg = cfg.get("autonhanh", {}) if isinstance(cfg, dict) else {}
    fire_url, moment_url = _resolve_hotlike_page_urls(an_cfg)

    if (fire_url or moment_url) and service_code.upper() == "FOLLOWHOT":
        synced = sync_hotlike_dual_maintenance(force_refresh=force_refresh, timeout=timeout)
        if synced.get("status") == "unknown":
            return _resolve_unknown_hotlike_status(service_code, cached)
        return dict(synced)

    headers, auth_mode, auth_err = _autonanh_headers(an_cfg)
    if not headers:
        raise RuntimeError(f"Không thể kiểm tra trạng thái AutoNhanh: {auth_err}")

    url = f"{AUTONHANH_API_BASE}/services"
    req_headers = _ensure_standard_status_headers(headers)
    try:
        response = pooled_get(url, headers=req_headers, requests_mod=requests, timeout=req_timeout)
        if response.status_code == 401 and auth_mode in ("api_token", "bearer", "cookie"):
            headers, _, auth_err = _autonanh_headers(an_cfg, force_login=True)
            if not headers:
                raise RuntimeError(f"Không thể xác thực AutoNhanh: {auth_err}")
            req_headers = _ensure_standard_status_headers(headers)
            response = pooled_get(url, headers=req_headers, requests_mod=requests, timeout=req_timeout)
    except requests.RequestException as net_exc:
        logger.debug("AutoNhanh %s status network fallback (RemoteDisconnected/Timeout): %s", service_code, net_exc)
        if cached and isinstance(cached.get("status"), dict):
            return dict(cached["status"])
        return _resolve_unknown_hotlike_status(service_code, cached)
    if response.status_code >= 400:
        raise RuntimeError(_autonanh_http_error(url, response))

    from services.partner_http import safe_parse_json_response
    ok_j, response_data, parse_err = safe_parse_json_response(response, partner_name="AutoNhanh", url=url)
    if not ok_j:
        raise RuntimeError(parse_err or f"AutoNhanh trả về JSON không hợp lệ khi đọc {url}.")

    if isinstance(response_data, list):
        services = response_data
    elif isinstance(response_data, dict):
        services = response_data.get("services") or response_data.get("data")
        if isinstance(services, dict):
            services = list(services.values())
        elif not isinstance(services, list):
            service_item = response_data.get(service_code)
            services = [service_item] if isinstance(service_item, dict) else []
    else:
        services = []

    by_code = {
        str(item.get("code") or "").strip().upper(): item
        for item in services
        if isinstance(item, dict) and item.get("code")
    }
    service = by_code.get(service_code.upper())
    if not service:
        raise RuntimeError(f"AutoNhanh không trả về dịch vụ {service_code} trong /api/services.")

    is_maintenance, reason = _autonanh_service_item_is_maintenance(service)

    status = {
        "service_code": service_code,
        "status": "maintenance" if is_maintenance else "active",
        "status_label": "Bảo trì" if is_maintenance else "Đang hoạt động",
        "is_maintenance": bool(is_maintenance),
        "reason": reason
    }

    # Synchronize all 3 real AutoNhanh services (CHUNGSUC, FOLLOWHOT=fire, POSTLIKE=moment) into DB
    if service_code.upper() == "FOLLOWHOT":
        fire_maint, fire_reason = is_maintenance, reason
        postlike_item = by_code.get("POSTLIKE")
        if postlike_item is not None:
            moment_maint, moment_reason = _autonanh_service_item_is_maintenance(postlike_item)
        else:
            moment_maint, moment_reason = fire_maint, fire_reason

        cs_item = by_code.get("CHUNGSUC")
        if cs_item is not None:
            cs_maint, cs_reason = _autonanh_service_item_is_maintenance(cs_item)
            cs_st = "MAINTENANCE" if cs_maint else "ACTIVE"
        else:
            cs_maint, cs_reason, cs_st = None, "", None

        hotlike_detail_parts = [r for r in (fire_reason, moment_reason) if r and not re.search(r"(?i)chung\s*s[ưuứ]c|chungsuc", r)]
        detail_str = " | ".join(dict.fromkeys(hotlike_detail_parts))
        prev_hl_fire = False
        prev_hl_moment = False
        prev_hl_cs = False
        try:
            _prev_st = cached.get("status") if isinstance(cached, dict) else None
            if isinstance(_prev_st, dict) and ("fire_maintenance" in _prev_st or "moment_maintenance" in _prev_st):
                prev_hl_fire = bool(_prev_st.get("fire_maintenance"))
                prev_hl_moment = bool(_prev_st.get("moment_maintenance"))
                prev_hl_cs = bool(_prev_st.get("chung_suc_maintenance"))
            else:
                _db_prev = models.get_hotlike_maintenance_state()
                if isinstance(_db_prev, dict):
                    prev_hl_fire = bool(_db_prev.get("fire_maintenance"))
                    prev_hl_moment = bool(_db_prev.get("moment_maintenance"))
                    prev_hl_cs = bool(_db_prev.get("chung_suc_maintenance"))
        except Exception:
            pass
        prev_reopen_seq = int(getattr(models, "_HOTLIKE_MAINT_REOPEN_SEQ", 0) or 0)
        saved_db = {}
        try:
            saved_db = models.save_hotlike_maintenance_state(
                chung_suc_maintenance=cs_maint,
                fire_maintenance=fire_maint,
                moment_maintenance=moment_maint,
                chung_suc_status=cs_st,
                fire_status="MAINTENANCE" if fire_maint else "ACTIVE",
                moment_status="MAINTENANCE" if moment_maint else "ACTIVE",
                raw_reason=detail_str,
            )
        except Exception as db_err:
            logger.warning("Failed to persist AutoNhanh maintenance state: %s", db_err)

        next_cs_flag = bool(saved_db.get("chung_suc_maintenance", cs_maint if cs_maint is not None else prev_hl_cs))
        if int(getattr(models, "_HOTLIKE_MAINT_REOPEN_SEQ", 0) or 0) == prev_reopen_seq:
            _dispatch_upstream_reopen_fallback(
                prev_fire=prev_hl_fire,
                prev_moment=prev_hl_moment,
                prev_chungsuc=prev_hl_cs,
                next_fire=bool(fire_maint),
                next_moment=bool(moment_maint),
                next_chungsuc=next_cs_flag,
            )

        status.update({
            "fire_maintenance": bool(fire_maint),
            "moment_maintenance": bool(moment_maint),
            "chung_suc_maintenance": bool(saved_db.get("chung_suc_maintenance", cs_maint or False)),
            "fire_status": "MAINTENANCE" if fire_maint else "ACTIVE",
            "moment_status": "MAINTENANCE" if moment_maint else "ACTIVE",
            "chung_suc_status": str(saved_db.get("chung_suc_status") or cs_st or "UNKNOWN"),
            "checked_at": saved_db.get("checked_at"),
            "detail": detail_str,
            "is_maintenance": bool(fire_maint and moment_maint),
        })
        if status["is_maintenance"]:
            status["status"] = "maintenance"
            status["status_label"] = "Bảo trì"
            status["reason"] = reason or detail_str
        elif fire_maint or moment_maint:
            status["status"] = "partial_maintenance"
            status["status_label"] = "Bảo trì 1 phần"
            status["reason"] = detail_str
        else:
            status["reason"] = ""
    elif service_code.upper() == "CHUNGSUC":
        prev_cs_only = False
        try:
            _prev_cs_st = cached.get("status") if isinstance(cached, dict) else None
            if isinstance(_prev_cs_st, dict) and ("chung_suc_maintenance" in _prev_cs_st or "is_maintenance" in _prev_cs_st):
                prev_cs_only = bool(_prev_cs_st.get("chung_suc_maintenance", _prev_cs_st.get("is_maintenance")))
            else:
                _db_prev_cs = models.get_hotlike_maintenance_state()
                if isinstance(_db_prev_cs, dict):
                    prev_cs_only = bool(_db_prev_cs.get("chung_suc_maintenance"))
        except Exception:
            pass
        prev_reopen_seq = int(getattr(models, "_HOTLIKE_MAINT_REOPEN_SEQ", 0) or 0)
        try:
            saved_cs = models.save_hotlike_maintenance_state(
                chung_suc_maintenance=bool(is_maintenance),
                chung_suc_status="MAINTENANCE" if is_maintenance else "ACTIVE",
            )
            status["chung_suc_maintenance"] = bool(saved_cs.get("chung_suc_maintenance", is_maintenance))
            status["chung_suc_status"] = str(saved_cs.get("chung_suc_status") or ("MAINTENANCE" if is_maintenance else "ACTIVE"))
            status["checked_at"] = saved_cs.get("checked_at")
        except Exception as db_err:
            logger.warning("Failed to persist AutoNhanh CHUNGSUC maintenance state: %s", db_err)
        if int(getattr(models, "_HOTLIKE_MAINT_REOPEN_SEQ", 0) or 0) == prev_reopen_seq:
            _dispatch_upstream_reopen_fallback(
                prev_fire=False,
                prev_moment=False,
                prev_chungsuc=prev_cs_only,
                next_fire=False,
                next_moment=False,
                next_chungsuc=bool(status.get("chung_suc_maintenance", is_maintenance)),
            )

    with _autonanh_service_status_lock:
        _autonanh_service_status_cache[service_code] = {
            "cached_at": time.monotonic(),
            "status": status
        }
    return dict(status)


def mark_autonanh_service_maintenance(service_code="FOLLOWHOT", reason=None):
    service_code = str(service_code or "").strip()
    if not service_code:
        raise ValueError("AutoNhanh service_code is required.")
    status = {
        "service_code": service_code,
        "is_maintenance": True,
        "reason": _friendly_maintenance_reason(service_code, str(reason or ""))
    }
    with _autonanh_service_status_lock:
        _autonanh_service_status_cache[service_code] = {
            "cached_at": time.monotonic(),
            "status": status
        }
    return dict(status)


get_autonhanh_service_status = get_autonanh_service_status
mark_autonhanh_service_maintenance = mark_autonanh_service_maintenance


_MOTHER_BALANCE_ALERT_COOLDOWN = 1200  # 20 phút
_last_mother_balance_alert_ts = 0.0
_mother_balance_alert_lock = threading.Lock()
_last_tangtim_balance_alert_ts = 0.0
_tangtim_balance_alert_lock = threading.Lock()


def fetch_tangtim_balance_and_alert(force=False, order_id="", batch_code="", reason="", timeout=(3, 4)):
    """Fetch TangTim wallet balance safely (short timeout) and alert Telegram Admin with 20m cooldown if below threshold."""
    global _last_tangtim_balance_alert_ts
    cfg = config_manager.load_config() or {}
    tt_cfg = cfg.get("tangtim") if isinstance(cfg.get("tangtim"), dict) else {}
    threshold = int(
        tt_cfg.get("balance_alert_threshold")
        or cfg.get("min_tangtim_balance")
        or 50000
    )
    from services.partner_http import (
        parse_tangtim_balance_payload,
        resolve_tangtim_credentials,
        safe_partner_request,
    )

    api_url, api_key = resolve_tangtim_credentials(cfg)
    usd_rate = float(tt_cfg.get("usd_rate") or 25500)

    if not api_key:
        return {
            "ok": False,
            "partner": "tangtim",
            "balance": None,
            "balance_vnd": None,
            "threshold": threshold,
            "low_balance": False,
            "alert_sent": False,
            "error": "Chưa cấu hình TangTim API Key",
        }

    balance_vnd = None
    balance_usd = None
    currency = "USD"
    try:
        ok_req, _res, data, err_req = safe_partner_request(
            "POST",
            api_url,
            partner_name="MXH",
            read_only=True,
            secret_values=(api_key,),
            requests_mod=requests,
            http_fn=pooled_post,
            form_encoded=True,
            data={"key": api_key, "action": "balance"},
            timeout=timeout,
        )
        if not ok_req:
            return {
                "ok": False,
                "partner": "tangtim",
                "balance": None,
                "balance_vnd": None,
                "threshold": threshold,
                "low_balance": False,
                "alert_sent": False,
                "error": err_req,
            }
        ok_bal, bal_info, bal_err = parse_tangtim_balance_payload(
            data,
            usd_rate=usd_rate,
            secret_values=(api_key,),
        )
        if not ok_bal or not isinstance(bal_info, dict):
            return {
                "ok": False,
                "partner": "tangtim",
                "balance": None,
                "balance_vnd": None,
                "threshold": threshold,
                "low_balance": False,
                "alert_sent": False,
                "error": bal_err or "Không lấy được số dư TangTim",
            }
        balance_vnd = bal_info["balance_vnd"]
        balance_usd = bal_info["balance_usd"]
        currency = bal_info["currency"]
    except Exception as exc:
        return {
            "ok": False,
            "partner": "tangtim",
            "balance": None,
            "balance_vnd": None,
            "threshold": threshold,
            "low_balance": False,
            "alert_sent": False,
            "error": str(exc)[:180],
        }

    if balance_vnd is None:
        return {
            "ok": False,
            "partner": "tangtim",
            "balance": None,
            "balance_vnd": None,
            "threshold": threshold,
            "low_balance": False,
            "alert_sent": False,
            "error": "Không lấy được số dư TangTim",
        }

    try:
        tt_store = cfg.setdefault("tangtim", {})
        tt_store["last_balance_vnd"] = int(balance_vnd)
        tt_store["last_balance_usd"] = balance_usd
        tt_store["last_check_time"] = now_gmt7().strftime("%Y-%m-%d %H:%M:%S")
        config_manager.save_config(cfg)
    except Exception:
        pass

    low_balance = int(balance_vnd) < threshold
    alert_enabled = cfg.get("low_balance_alert_enabled", True) is not False
    alert_sent = False
    if low_balance and (force or alert_enabled):
        now_mono = time.monotonic()
        should_send = False
        with _tangtim_balance_alert_lock:
            if force or (_last_tangtim_balance_alert_ts == 0.0) or (now_mono - _last_tangtim_balance_alert_ts >= _MOTHER_BALANCE_ALERT_COOLDOWN):
                _last_tangtim_balance_alert_ts = now_mono
                should_send = True
        if should_send:
            try:
                from services.telegram_bot import send_low_balance_alert_with_qr
                partner_topup_all = cfg.get("partner_topup") if isinstance(cfg.get("partner_topup"), dict) else {}
                tg_res = send_low_balance_alert_with_qr(
                    partner="tangtim",
                    balance=int(balance_vnd),
                    threshold=threshold,
                    reason=reason or ("Số dư ví TangTim xuống dưới ngưỡng an toàn." if not reason else reason),
                    force=True,
                    partner_cfg=partner_topup_all.get("tangtim") if isinstance(partner_topup_all.get("tangtim"), dict) else {},
                    send_msg_fn=send_telegram_msg,
                    order_id=order_id,
                    batch_code=batch_code,
                )
                alert_sent = bool(tg_res.get("ok"))
            except Exception:
                alert_sent = False

    return {
        "ok": True,
        "partner": "tangtim",
        "balance": int(balance_vnd),
        "balance_vnd": int(balance_vnd),
        "balance_usd": balance_usd,
        "balance_formatted": format_currency_vnd(int(balance_vnd)),
        "currency": currency,
        "threshold": threshold,
        "low_balance": low_balance,
        "alert_sent": alert_sent,
    }


def post_dispatch_balance_watchdog(
    partner: str = "autonhanh",
    response_data=None,
    order_id: str = "",
    batch_code: str = "",
    is_low_balance_error: bool = False,
    error_text: str = "",
):
    """Non-blocking watchdog checked right after dispatching an order to AutoNhanh or TangTim."""
    pkey = str(partner or "autonhanh").strip().lower()
    try:
        cfg = config_manager.load_config() or {}
    except Exception:
        cfg = {}
    if not is_low_balance_error and cfg.get("low_balance_alert_enabled") is False:
        return {"ok": True, "skipped_disabled": True}

    if pkey == "tangtim":
        if is_low_balance_error:
            try:
                from services.telegram_bot import send_low_balance_alert_with_qr
                tt_cfg = cfg.get("tangtim") if isinstance(cfg.get("tangtim"), dict) else {}
                threshold = int(tt_cfg.get("balance_alert_threshold") or cfg.get("min_tangtim_balance") or 50000)
                last_bal = tt_cfg.get("last_balance_vnd")
                return send_low_balance_alert_with_qr(
                    partner="tangtim",
                    balance=int(last_bal) if last_bal is not None else None,
                    threshold=threshold,
                    reason=error_text or "TangTim báo không đủ số dư để chạy đơn MXH!",
                    force=True,
                    send_msg_fn=send_telegram_msg,
                    order_id=order_id,
                    batch_code=batch_code,
                )
            except Exception:
                return {"ok": False}
        return fetch_tangtim_balance_and_alert(force=False, order_id=order_id, batch_code=batch_code, timeout=(3, 4))

    # AutoNhanh watchdog
    if isinstance(response_data, dict):
        for bal_key in ("balance", "walletBalance", "userBalance", "remainingBalance", "wallet_balance"):
            raw_b = response_data.get(bal_key)
            if raw_b is not None:
                try:
                    bal_int = int(round(float(raw_b)))
                    an_cfg = cfg.setdefault("autonhanh", {})
                    an_cfg["last_balance"] = bal_int
                    an_cfg["last_check_time"] = now_gmt7().strftime("%Y-%m-%d %H:%M:%S")
                    config_manager.save_config(cfg)
                    hl_cfg = cfg.get("hotlike_services") if isinstance(cfg.get("hotlike_services"), dict) else {}
                    threshold = int(hl_cfg.get("balance_alert_threshold") or cfg.get("min_mother_balance") or 2000)
                    if bal_int < threshold or is_low_balance_error:
                        from services.telegram_bot import send_low_balance_alert_with_qr
                        return send_low_balance_alert_with_qr(
                            partner="autonhanh",
                            balance=bal_int,
                            threshold=threshold,
                            reason=error_text or "Số dư ví AutoNhanh xuống dưới ngưỡng an toàn sau khi đẩy đơn.",
                            force=bool(is_low_balance_error),
                            send_msg_fn=send_telegram_msg,
                            order_id=order_id,
                            batch_code=batch_code,
                        )
                    return {"ok": True, "balance": bal_int, "low_balance": False}
                except Exception:
                    break

    return fetch_mother_balance_and_alert(force=bool(is_low_balance_error))


def fetch_mother_balance_and_alert(force=False):
    """Fetch mother account balance safely and alert Telegram Admin with 30m cooldown if below threshold."""
    global _last_mother_balance_alert_ts
    cfg = config_manager.load_config() or {}
    hl_cfg = cfg.get("hotlike_services") if isinstance(cfg.get("hotlike_services"), dict) else {}
    threshold = int(
        hl_cfg.get("balance_alert_threshold")
        or cfg.get("min_mother_balance")
        or 2000
    )
    balance, err = autonhanh_fetch_balance()
    if balance is None:
        return {
            "ok": False,
            "balance": None,
            "threshold": threshold,
            "low_balance": False,
            "alert_sent": False,
            "error": str(err or "Không thể lấy số dư web mẹ"),
        }

    # Best-effort persist last_balance for fast dashboard rendering
    try:
        an_cfg = cfg.setdefault("autonhanh", {})
        an_cfg["last_balance"] = int(balance)
        an_cfg["last_check_time"] = now_gmt7().strftime("%Y-%m-%d %H:%M:%S")
        config_manager.save_config(cfg)
    except Exception:
        pass

    low_balance = int(balance) <= threshold
    alert_sent = False
    if low_balance:
        now_mono = time.monotonic()
        should_send = False
        with _mother_balance_alert_lock:
            if force or (_last_mother_balance_alert_ts == 0.0) or (now_mono - _last_mother_balance_alert_ts >= _MOTHER_BALANCE_ALERT_COOLDOWN):
                _last_mother_balance_alert_ts = now_mono
                should_send = True
        if should_send:
            try:
                from services.telegram_bot import send_low_balance_alert_with_qr
                partner_topup_all = cfg.get("partner_topup") if isinstance(cfg.get("partner_topup"), dict) else {}
                tg_res = send_low_balance_alert_with_qr(
                    partner="autonhanh",
                    balance=int(balance),
                    threshold=threshold,
                    force=True,
                    partner_cfg=partner_topup_all.get("autonhanh") if isinstance(partner_topup_all.get("autonhanh"), dict) else {},
                    send_msg_fn=send_telegram_msg,
                )
                alert_sent = bool(tg_res.get("ok"))
            except Exception:
                ok_tg, _ = send_telegram_msg(
                    f"🚨 <b>[CẢNH BÁO SỐ DƯ WEB MẸ THẤP]</b>\n"
                    f"• Số dư hiện tại: <b>{int(balance):,} Xu</b>\n"
                    f"• Ngưỡng cảnh báo: <b>{threshold:,} Xu</b>\n"
                    f"👉 Vui lòng nạp thêm số dư để đơn tự động không bị gián đoạn!"
                )
                alert_sent = bool(ok_tg)

    return {
        "ok": True,
        "balance": int(balance),
        "threshold": threshold,
        "low_balance": low_balance,
        "alert_sent": alert_sent,
    }


def apply_margin_guard(
    service_key: str,
    mother_cost_vnd: int,
    current_sale_vnd: int,
    min_margin_pct: float = 20.0,
    action_mode: str = "auto_raise",
    round_step: int = 500,
) -> dict:
    """Ensure sale price meets minimum margin over mother cost, raising or pausing if violated."""
    cost = max(0, int(mother_cost_vnd or 0))
    sale = max(0, int(current_sale_vnd or 0))
    margin_pct = float(20.0 if min_margin_pct is None else min_margin_pct)
    step = max(1, int(round_step or 500))
    mode = str(action_mode or "auto_raise").strip().lower()

    min_required_sale = math.ceil(round((cost * (1.0 + margin_pct / 100.0)) / step, 9)) * step
    if sale >= min_required_sale:
        return {"triggered": False, "sale_price": sale, "paused": False}

    if mode == "auto_pause":
        return {
            "triggered": True,
            "sale_price": sale,
            "paused": True,
            "reason": (
                f"Giá bán {service_key} ({sale:,}đ/1k) thấp hơn mức tối thiểu {min_required_sale:,}đ/1k "
                f"(giá gốc {cost:,}đ/1k, biên tối thiểu {margin_pct:g}%) -> tạm dừng dịch vụ."
            ),
        }

    return {
        "triggered": True,
        "sale_price": min_required_sale,
        "paused": False,
        "reason": (
            f"Giá bán {service_key} ({sale:,}đ/1k) thấp hơn mức tối thiểu {min_required_sale:,}đ/1k "
            f"(giá gốc {cost:,}đ/1k, biên tối thiểu {margin_pct:g}%) -> nâng giá lên {min_required_sale:,}đ/1k."
        ),
    }


def _resolve_hotlike_mother_cost(svc_cfg: dict) -> int:
    try:
        val = int(svc_cfg.get("mother_price_per_thousand") or 0)
        if val > 0:
            return val
    except (TypeError, ValueError):
        pass
    tiers = svc_cfg.get("price_tiers")
    if isinstance(tiers, list):
        valid = []
        for tier in tiers:
            if not isinstance(tier, dict):
                continue
            try:
                q = int(tier.get("quantity"))
                c = int(tier.get("provider_cost"))
            except (TypeError, ValueError):
                continue
            if q > 0 and c > 0:
                valid.append((q, c))
        if valid:
            q, c = min(valid, key=lambda item: item[0])
            return (c * 1000 + q - 1) // q
    return 0


def enforce_hotlike_margin_guard(mother_prices_per_thousand: dict, cfg: dict | None = None) -> dict:
    """Sync latest mother prices into hotlike_services and enforce margin_guard rules."""
    if cfg is None:
        cfg = config_manager.load_config() or {}

    mg = cfg.get("margin_guard") if isinstance(cfg.get("margin_guard"), dict) else {}
    if mg.get("enabled") is False:
        return {"skipped": True, "enabled": False, "updated": False, "triggered_count": 0, "alerts": [], "results": {}}

    min_margin_pct = float(20.0 if mg.get("min_margin_pct") is None else mg.get("min_margin_pct"))
    action_mode = str(mg.get("action_mode") or "auto_raise").strip()
    round_step = max(1, int(mg.get("round_step") or 500))

    hl_cfg = cfg.get("hotlike_services")
    if not isinstance(hl_cfg, dict):
        return {"skipped": False, "enabled": True, "updated": False, "triggered_count": 0, "alerts": [], "results": {}}

    prices_in = mother_prices_per_thousand if isinstance(mother_prices_per_thousand, dict) else {}
    config_changed = False
    results = {}
    alerts = []

    for service_key, svc_cfg in hl_cfg.items():
        if not isinstance(svc_cfg, dict):
            continue

        mother_cost = _resolve_hotlike_mother_cost(svc_cfg)
        if service_key in prices_in:
            try:
                new_cost = int(prices_in[service_key])
            except (TypeError, ValueError):
                new_cost = 0
            if new_cost > 0:
                if int(svc_cfg.get("mother_price_per_thousand") or 0) != new_cost:
                    svc_cfg["mother_price_per_thousand"] = new_cost
                    config_changed = True
                mother_cost = new_cost

        if mother_cost <= 0:
            continue

        try:
            explicit_sale = int(svc_cfg.get("sale_price_per_thousand") or 0)
        except (TypeError, ValueError):
            explicit_sale = 0

        if explicit_sale > 0:
            current_sale_vnd = explicit_sale
        else:
            try:
                markup = min(1000, max(0, int(svc_cfg.get("markup_percent", 200))))
            except (TypeError, ValueError):
                markup = 200
            current_sale_vnd = (mother_cost * markup + 99) // 100

        guard = apply_margin_guard(
            service_key=service_key,
            mother_cost_vnd=mother_cost,
            current_sale_vnd=current_sale_vnd,
            min_margin_pct=min_margin_pct,
            action_mode=action_mode,
            round_step=round_step,
        )
        results[service_key] = guard

        if guard.get("triggered"):
            config_changed = True
            if guard.get("paused"):
                svc_cfg["enabled"] = False
            else:
                new_sale = int(guard["sale_price"])
                svc_cfg["sale_price_per_thousand"] = new_sale
                svc_cfg["markup_percent"] = max(0, math.ceil((new_sale * 100) / mother_cost))
            alerts.append(guard.get("reason") or f"Margin guard triggered for {service_key}")

    if config_changed:
        try:
            config_manager.save_config(cfg)
        except Exception as exc:
            logger.warning("enforce_hotlike_margin_guard save_config failed: %s", exc)

    alert_sent = False
    if alerts:
        try:
            lines = "\n".join(f"• {escape(str(item))}" for item in alerts)
            ok_tg, _ = send_telegram_msg(
                f"🛡️ <b>[BẢO VỆ BIÊN LỢI NHUẬN TĂNG HOT]</b>\n{lines}"
            )
            alert_sent = bool(ok_tg)
        except Exception as exc:
            logger.warning("enforce_hotlike_margin_guard telegram alert failed: %s", exc)

    return {
        "skipped": False,
        "enabled": True,
        "updated": config_changed,
        "triggered_count": len(alerts),
        "alert_sent": alert_sent,
        "alerts": alerts,
        "results": results,
    }


_UID_PLAYER_NAME_KEYS = (
    "player_name",
    "followHotPlayerName",
    "playerName",
    "nickname",
    "nick_name",
    "nickName",
    "role_name",
    "roleName",
    "ign",
    "game_name",
    "gameName",
    "char_name",
    "charName",
    "display_name",
    "displayName",
    "name",
)

_DEFAULT_BROWSER_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)


def _extract_uid_profile_fields(raw_obj):
    """Extract normalized Liên Quân profile fields from arbitrary nested partner/game dicts."""
    if not isinstance(raw_obj, dict):
        return None
    candidates = [raw_obj]
    for nested_key in ("data", "player", "role", "profile", "result", "account", "user", "info"):
        nested = raw_obj.get(nested_key)
        if isinstance(nested, dict):
            candidates.append(nested)
            for sub_key in ("player", "role", "profile", "info"):
                sub = nested.get(sub_key)
                if isinstance(sub, dict):
                    candidates.append(sub)

    player_name = ""
    current_hot = None
    is_online = False
    is_online_known = False
    post_count = None

    for obj in candidates:
        if not player_name:
            for key in _UID_PLAYER_NAME_KEYS:
                val = obj.get(key)
                if isinstance(val, str):
                    s = val.strip()
                    if s and s.lower() not in ("unknown", "none", "null", "n/a", "không rõ tên"):
                        player_name = s
                        break
        if current_hot is None:
            for key in ("current_hot", "followHotCurrentHot", "currentHot", "hot", "hot_count", "hotCount"):
                if obj.get(key) is not None:
                    parsed = _to_int_or_none(obj.get(key))
                    if parsed is not None:
                        current_hot = parsed
                        break
        if not is_online_known:
            for key in ("is_online", "hotTargetIsOnline", "isOnline", "online"):
                if key in obj and obj.get(key) is not None:
                    val = obj.get(key)
                    if isinstance(val, str):
                        is_online = val.strip().lower() in ("1", "true", "yes", "online")
                    else:
                        is_online = bool(val)
                    is_online_known = True
                    break
        if post_count is None:
            for key in ("post_count", "postCount", "momentsCount", "moment_count", "momentCount"):
                if obj.get(key) is not None:
                    parsed = _to_int_or_none(obj.get(key))
                    if parsed is not None:
                        post_count = parsed
                        break

    if not player_name and current_hot is None and post_count is None and not is_online_known:
        return None
    return {
        "player_name": player_name,
        "current_hot": current_hot,
        "is_online": is_online,
        "post_count": post_count,
    }


def _response_indicates_uid_not_found(status_code: int, raw_obj) -> bool:
    """Distinguish an authoritative 'UID not found in game' response from a missing API route (ROUTE_NOT_FOUND)."""
    if not isinstance(raw_obj, dict):
        return False
    err_code = str(raw_obj.get("error") or raw_obj.get("code") or "").strip().upper()
    if err_code in ("ROUTE_NOT_FOUND", "ENDPOINT_NOT_FOUND", "UNAUTHORIZED", "FORBIDDEN", "INVALID_API_TOKEN"):
        return False
    msg_blob = " ".join(
        str(raw_obj.get(k) or "")
        for k in ("error", "message", "msg", "errorMsg", "detail")
    ).lower()
    if "chức năng" in msg_blob or "route" in msg_blob or "unauthorized" in msg_blob or "forbidden" in msg_blob:
        return False
    if raw_obj.get("not_found") is True or raw_obj.get("found") is False:
        return True
    if any(
        tok in msg_blob
        for tok in (
            "không tìm thấy nhân vật",
            "uid không tồn tại",
            "nhân vật không tồn tại",
            "wrong player id",
            "invalid player",
            "player not found",
            "role not found",
            "uid not found",
            "invalid uid",
        )
    ):
        return True
    if status_code == 200 and raw_obj.get("ok") is False and ("không tìm thấy" in msg_blob or "not found" in msg_blob):
        return True
    return False


def _lookup_uid_from_autonhanh_batches(clean_uid: str, an_cfg: dict):
    """Fallback 2: Search authenticated AutoNhanh /batches history for a prior order containing followHotPlayerName."""
    try:
        req_headers, _, _ = _autonanh_headers(an_cfg)
        if not req_headers:
            return None
        headers = dict(req_headers)
        headers.setdefault("User-Agent", _DEFAULT_BROWSER_UA)
        headers.setdefault("Accept", "application/json")
        resp = pooled_get(
            f"{AUTONHANH_API_BASE}/batches",
            params={"limit": 50},
            headers=headers,
            requests_mod=requests,
            timeout=5,
            allow_redirects=False,
        )
        if resp.status_code != 200:
            return None
        payload = resp.json()
    except Exception:
        return None

    items = []
    if isinstance(payload, list):
        items = payload
    elif isinstance(payload, dict):
        for key in ("batches", "orders", "data", "items", "records"):
            val = payload.get(key)
            if isinstance(val, list):
                items = val
                break

    for item in items:
        if not isinstance(item, dict):
            continue
        t_uid = str(
            item.get("targetUid") or item.get("target_uid") or item.get("uid") or ""
        ).strip()
        if t_uid != clean_uid:
            continue
        extracted = _extract_uid_profile_fields(item)
        if extracted and extracted.get("player_name"):
            return {
                "ok": True,
                "verified": True,
                "lookup_available": True,
                "source": "partner_history",
                **extracted,
            }
    return None


def _lookup_uid_from_local_db(clean_uid: str):
    """Fallback 3: Check local DB order history for previously synced player_name / hotlike_progress for this UID."""
    try:
        import models
        from sqlalchemy import or_

        db = _new_independent_session()
        try:
            rows = (
                db.query(models.Order)
                .filter(
                    or_(
                        models.Order.uid == clean_uid,
                        models.Order.target == clean_uid,
                        models.Order.code == clean_uid,
                    )
                )
                .order_by(models.Order.created_at.desc())
                .limit(15)
                .all()
            )
            for row in rows:
                extra = row.get_extra_dict() if hasattr(row, "get_extra_dict") else {}
                if not isinstance(extra, dict):
                    continue
                for candidate in (extra.get("hotlike_progress"), extra):
                    extracted = _extract_uid_profile_fields(candidate)
                    if extracted and extracted.get("player_name"):
                        return {
                            "ok": True,
                            "verified": True,
                            "lookup_available": True,
                            "source": "db_history",
                            **extracted,
                        }
        except Exception:
            try:
                db.rollback()
            except Exception:
                pass
            raise
        finally:
            db.close()
    except Exception as exc:
        logger.debug("Local DB UID lookup skipped: %s", exc)
    return None


def fetch_mother_uid_profile(uid, mode="moment"):
    """Fetch Liên Quân UID profile via multi-source fallback chain (upstream -> moment fallback -> AutoNhanh batches -> DB history -> graceful valid-UID 200)."""
    clean_uid = str(uid or "").strip()
    if not clean_uid or not clean_uid.isdigit() or not (6 <= len(clean_uid) <= 22):
        return {"ok": False, "error": "UID Liên Quân không hợp lệ (cần 6–22 chữ số)."}

    clean_mode = str(mode or "moment").strip().lower()
    if clean_mode not in ("fire", "moment"):
        clean_mode = "moment"

    cfg = config_manager.load_config() or {}
    an_cfg = cfg.get("autonhanh", {}) if isinstance(cfg, dict) else {}
    configured_check_url = str(
        os.environ.get("AUTONHANH_CHECK_UID_URL")
        or os.environ.get("MOTHER_CHECK_UID_URL")
        or an_cfg.get("check_uid_url")
        or ""
    ).strip()

    req_headers, _, _ = _autonanh_headers(an_cfg)
    headers = dict(req_headers or {})
    headers.setdefault("Accept", "application/json, text/plain, */*")
    headers.setdefault("Accept-Language", "vi-VN,vi;q=0.9,en-US;q=0.8")
    ua = str(os.environ.get("MOTHER_SITE_UA") or an_cfg.get("web_ua") or _DEFAULT_BROWSER_UA).strip()
    if ua:
        headers["User-Agent"] = ua
    cookie = str(
        os.environ.get("MOTHER_SITE_COOKIE")
        or os.environ.get("AUTONHANH_WEB_COOKIE")
        or an_cfg.get("web_cookie")
        or ""
    ).strip()
    if cookie:
        headers["Cookie"] = cookie

    # Source 1: Official / configured check-uid endpoint (with automatic fire -> moment fallback)
    candidate_urls = []
    if configured_check_url:
        candidate_urls.append(configured_check_url)
    elif req_headers or cookie:
        candidate_urls.append(f"{AUTONHANH_API_BASE}/hotlike/check-uid")

    modes_to_try = [clean_mode]
    if clean_mode == "fire":
        modes_to_try.append("moment")

    for check_url in candidate_urls:
        for try_mode in modes_to_try:
            try:
                resp = pooled_get(
                    check_url,
                    params={"uid": clean_uid, "mode": try_mode},
                    headers=headers,
                    requests_mod=requests,
                    timeout=AUTONHANH_BATCH_TIMEOUT,
                    allow_redirects=False,
                )
            except requests.RequestException as exc:
                logger.warning("Mother UID check request failed (%s, mode=%s)", type(exc).__name__, try_mode)
                break

            raw = None
            try:
                raw = resp.json()
            except ValueError:
                raw = None

            if isinstance(raw, dict) and _response_indicates_uid_not_found(resp.status_code, raw):
                return {
                    "ok": False,
                    "not_found": True,
                    "error": "Không tìm thấy nhân vật với UID này",
                }

            if resp.status_code == 200 and isinstance(raw, dict):
                extracted = _extract_uid_profile_fields(raw)
                if extracted:
                    return {
                        "ok": True,
                        "verified": bool(extracted.get("player_name")),
                        "lookup_available": True,
                        "source": "upstream",
                        "player_name": extracted.get("player_name") or "",
                        "current_hot": extracted.get("current_hot"),
                        "is_online": bool(extracted.get("is_online")),
                        "post_count": extracted.get("post_count"),
                    }
            elif resp.status_code == 404 and isinstance(raw, dict) and str(raw.get("error") or "").upper() == "ROUTE_NOT_FOUND":
                # Endpoint itself doesn't exist on upstream; skip redundant mode retry
                logger.info("Check-UID upstream returned ROUTE_NOT_FOUND; switching to fallback sources")
                break

    # Source 2: Authenticated AutoNhanh /batches order history lookup (works 200 OK on Vercel!)
    batch_hit = _lookup_uid_from_autonhanh_batches(clean_uid, an_cfg)
    if batch_hit:
        return batch_hit

    # Source 3: Local DB Order history lookup
    db_hit = _lookup_uid_from_local_db(clean_uid)
    if db_hit:
        return db_hit

    # Source 4: Graceful valid-UID 200 OK fallback (never block customer with 502 when external lookup is down)
    return {
        "ok": True,
        "verified": False,
        "lookup_available": False,
        "source": "format_fallback",
        "player_name": "",
        "current_hot": None,
        "is_online": False,
        "post_count": None,
        "note": "UID hợp lệ (6–22 chữ số). Hệ thống tra cứu tên nhân vật đang tạm bận — bạn vẫn có thể đặt đơn bình thường!",
    }


def autonhanh_fetch_balance(token=None):
    cfg = config_manager.load_config()
    an_cfg = cfg.get("autonhanh", {})
    if token and str(token).startswith("autn_"):
        headers = {"x-api-token": str(token), "Accept": "application/json"}
    elif token:
        headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}
    else:
        headers, _, err = _autonanh_headers(an_cfg)
        if not headers:
            return None, err

    last_err = "Lỗi lấy số dư ví AutoNhanh"
    for path in ("/wallets/me", "/user/balance"):
        try:
            url = f"{AUTONHANH_API_BASE}{path}"
            r = pooled_get(url, headers=headers, requests_mod=requests, timeout=DEFAULT_HTTP_TIMEOUT)
            if r.status_code == 401 and "Authorization" in headers:
                headers, _, _ = _autonanh_headers(an_cfg, force_login=True)
                if headers:
                    r = pooled_get(url, headers=headers, requests_mod=requests, timeout=DEFAULT_HTTP_TIMEOUT)
            from services.partner_http import safe_parse_json_response
            ok_j, parsed_bal, parse_err = safe_parse_json_response(r, partner_name="AutoNhanh", url=url)
            data = parsed_bal if (ok_j and isinstance(parsed_bal, dict)) else {}
            if r.status_code == 200 and "balance" in data:
                return int(data["balance"]), None
            last_err = data.get("message") or parse_err or _autonanh_http_error(url, r)
        except Exception as e:
            last_err = str(e)
    return None, last_err


def autonhanh_calculate_packs(order):
    """
    Calculate AutoNhanh Chung Sức pack count accurately.
    - `goi_tuy_chon`: Order.quantity stores turns (= packs * turns_per_pack, default 38 turns/pack),
      so compute packs = max(1, math.ceil(turns / turns_per_pack)) — NEVER push turns as packs!
    - Fixed packages map directly to their configured pack counts (`ruong_ss`: 4, `full_3_ruong`: 9,
      `san_sss_700`: 27, `goi_1k2_sss`: 32, legacy `ruong_1`: 1, `ruong_2`: 4).
    """
    pkg_id = str(order.get("package_id") or "").strip()
    cfg = {}
    try:
        cfg = config_manager.load_config() or {}
    except Exception:
        cfg = {}
    cs_pkgs = cfg.get("chungsuc_packages") if isinstance(cfg.get("chungsuc_packages"), dict) else {}
    pkg_cfg = cs_pkgs.get(pkg_id) if isinstance(cs_pkgs.get(pkg_id), dict) else {}

    if pkg_id == "goi_tuy_chon":
        try:
            turns_per_pack = int(pkg_cfg.get("turns_per_pack") or 38)
        except (TypeError, ValueError):
            turns_per_pack = 38
        if turns_per_pack <= 0:
            turns_per_pack = 38

        raw_turns = order.get("turns")
        if raw_turns is None or raw_turns == 0:
            raw_turns = order.get("quantity")
        try:
            turns = int(raw_turns or 0)
        except (TypeError, ValueError):
            turns = 0
        if turns > 0:
            return max(1, math.ceil(turns / turns_per_pack))

        try:
            explicit_packs = int(order.get("pack_count") or order.get("custom_packs") or 0)
        except (TypeError, ValueError):
            explicit_packs = 0
        if explicit_packs > 0:
            return explicit_packs
        return 1

    fixed_pack_map = {
        "ruong_1": 1,
        "ruong_2": 4,
        "ruong_ss": 4,
        "full_3_ruong": 9,
        "san_sss_700": 27,
        "goi_1k2_sss": 32,
    }
    if pkg_id in fixed_pack_map:
        return fixed_pack_map[pkg_id]

    try:
        cfg_packs = int(pkg_cfg.get("packs") or pkg_cfg.get("pack_count") or 0)
        if cfg_packs > 0:
            return cfg_packs
    except (TypeError, ValueError):
        pass

    try:
        turns = int(order.get("turns") or order.get("quantity") or pkg_cfg.get("turns") or 0)
        if turns > 0:
            return max(1, math.ceil(turns / 38))
    except (TypeError, ValueError):
        pass
    return 9


def _autonanh_response_indicates_maintenance(response_data):
    if not isinstance(response_data, dict):
        return False

    error_code = str(response_data.get("error") or response_data.get("code") or "").upper()
    if any(token in error_code for token in ("MAINTENANCE", "INACTIVE", "NOT_ACTIVE", "DISABLED")):
        return True

    details = response_data.get("details")
    detail_message = ""
    if isinstance(details, dict):
        detail_message = str(details.get("message") or details.get("reason") or "")
    elif details:
        detail_message = str(details)
    message = " ".join(
        str(value or "")
        for value in (response_data.get("message"), detail_message)
    ).lower()
    return any(
        token in message
        for token in (
            "maintenance",
            "inactive",
            "not active",
            "disabled",
            "tạm bảo trì",
            "đang bảo trì",
            "ngừng hoạt động"
        )
    )


def _is_low_balance_error_text(text) -> bool:
    s = str(text or "").strip().lower()
    if not s:
        return False
    return any(
        kw in s
        for kw in (
            "not enough balance",
            "insufficient balance",
            "insufficient funds",
            "insufficient",
            "low balance",
            "không đủ số dư",
            "khong du so du",
            "hết xu",
            "het xu",
            "thiếu ",
            "out_of_balance",
        )
    ) and (
        "balance" in s
        or "insufficient" in s
        or "số dư" in s
        or "so du" in s
        or "xu" in s
        or "funds" in s
    )


def _is_timeout_error_text(text) -> bool:
    s = str(text or "").strip().lower()
    if not s:
        return False
    return any(
        kw in s
        for kw in (
            "read timed out",
            "timed out",
            "readtimeout",
            "connecttimeout",
            "timeout",
            "hết thời gian chờ",
        )
    )


def _order_has_needs_sync_verify(order: dict, order_id: str) -> bool:
    if isinstance(order, dict) and order.get("needs_sync_verify"):
        return True
    if not order_id:
        return False
    db = _new_independent_session()
    try:
        db_o = db.query(models.Order).filter_by(order_id=order_id).first()
        return bool(db_o and db_o.get_extra("needs_sync_verify"))
    except Exception:
        try:
            db.rollback()
        except Exception:
            pass
        return False
    finally:
        db.close()


def _parse_ts_seconds_safe(val, *, assume_vn_if_naive: bool = True):
    if val is None or isinstance(val, bool):
        return None
    try:
        ms = models.to_unix_ms(val, assume_vn_if_naive=assume_vn_if_naive)
        if ms is not None:
            return float(ms) / 1000.0
    except Exception:
        pass
    return None


def _find_existing_autonhanh_batch(
    headers: dict,
    *,
    uid: str = "",
    quantity: int = 0,
    service_code: str = "",
    invite_code: str = "",
    order_id: str = "",
    order_created_at=None,
):
    """
    Query GET /api/batches?limit=50 before retrying a timed-out order (`needs_sync_verify=True`)
    so we never create a duplicate AutoNhanh batch if the previous request actually succeeded upstream.
    High #9: Only matches batches created at or after the current order's creation timestamp
    (with 60s clock-skew tolerance) and never matches batches already linked to another order.
    """
    if not headers:
        return None
    try:
        resp = pooled_get(
            f"{AUTONHANH_API_BASE}/batches",
            params={"limit": 50},
            headers=headers,
            requests_mod=requests,
            timeout=(5, 15),
        )
        if resp.status_code != 200:
            return None
        data = resp.json()
    except Exception as exc:
        logger.warning("[AutoNhanh sync verify] Could not query /batches for #%s: %s", order_id, exc)
        return None

    rows = []
    if isinstance(data, list):
        rows = data
    elif isinstance(data, dict):
        for key in ("batches", "data", "items", "results"):
            if isinstance(data.get(key), list):
                rows = data[key]
                break

    clean_uid = str(uid or "").strip()
    clean_code = str(invite_code or "").strip().upper()
    clean_svc = str(service_code or "").strip().upper()
    clean_oid = str(order_id or "").strip().upper()

    order_created_ts = _parse_ts_seconds_safe(order_created_at, assume_vn_if_naive=True)
    already_linked_batch_ids = set()
    db_chk = _new_independent_session()
    try:
        if order_created_ts is None and clean_oid:
            row_o = db_chk.query(models.Order).filter_by(order_id=clean_oid).first()
            if row_o is not None and getattr(row_o, "created_at", None) is not None:
                order_created_ts = _parse_ts_seconds_safe(row_o.created_at, assume_vn_if_naive=True)
        # Collect batch IDs already owned by OTHER orders so we never steal a previous purchase's batch
        candidate_bids = [
            str(b.get("id") or b.get("batchId") or b.get("order_id") or "").strip()
            for b in rows
            if isinstance(b, dict) and (b.get("id") or b.get("batchId") or b.get("order_id"))
        ]
        if candidate_bids:
            linked_rows = (
                db_chk.query(models.Order.partner_order_id, models.Order.order_id)
                .filter(models.Order.partner_order_id.in_(candidate_bids))
                .all()
            )
            for pid_val, oid_val in linked_rows:
                if pid_val and str(oid_val or "").strip().upper() != clean_oid:
                    already_linked_batch_ids.add(str(pid_val).strip())
    except Exception:
        try:
            db_chk.rollback()
        except Exception:
            pass
    finally:
        db_chk.close()

    for b in rows:
        if not isinstance(b, dict):
            continue
        bid = b.get("id") or b.get("batchId") or b.get("order_id")
        if not bid:
            continue
        bid_str = str(bid).strip()
        if bid_str in already_linked_batch_ids:
            continue
        b_status = str(b.get("status") or "").strip().upper()
        if b_status in ("CANCELLED", "CANCELED", "FAILED", "ERROR"):
            continue

        # Check batch creation timestamp against current order creation timestamp (High #9)
        raw_batch_ts = (
            b.get("createdAt")
            or b.get("created_at")
            or b.get("createdTime")
            or b.get("created_time")
            or b.get("timestamp")
            or b.get("date")
        )
        batch_ts = _parse_ts_seconds_safe(raw_batch_ts, assume_vn_if_naive=False)
        if order_created_ts is not None and batch_ts is not None:
            # Reject any historical batch created prior to this order (allow 60s clock skew)
            if batch_ts < (order_created_ts - 60.0):
                continue

        b_note = str(b.get("note") or "").strip().upper()
        if clean_oid and f"#{clean_oid}" in b_note:
            return b
        if clean_uid:
            b_uid = str(b.get("targetUid") or b.get("target_uid") or b.get("uid") or "").strip()
            try:
                b_qty = int(b.get("quantity") or 0)
            except (TypeError, ValueError):
                b_qty = 0
            b_svc = str(b.get("serviceCode") or b.get("service_code") or "").strip().upper()
            if b_uid == clean_uid and (quantity <= 0 or b_qty == quantity):
                if not clean_svc or not b_svc or b_svc == clean_svc:
                    return b
        if clean_code:
            b_code = str(b.get("invite_code") or b.get("inviteCode") or b.get("code") or "").strip().upper()
            if b_code == clean_code:
                return b
    return None


def autonhanh_submit_hotlike_order(order, an_cfg=None):
    full_cfg = {}
    try:
        full_cfg = config_manager.load_config() or {}
    except Exception:
        full_cfg = {}
    if an_cfg is None:
        an_cfg = full_cfg.get("autonhanh", {}) if isinstance(full_cfg, dict) else {}

    hotlike_type = str(
        order.get("hotlike_type") or order.get("package_id") or order.get("package_type") or ""
    ).strip().lower()
    if hotlike_type not in ("fire", "moment"):
        pkg_name_low = str(order.get("package_name") or "").strip().lower()
        if any(k in pkg_name_low for k in ("khoảnh khắc", "khoanh khac", "moment", "postlike")):
            hotlike_type = "moment"
        else:
            hotlike_type = "fire"

    uid = str(
        order.get("uid")
        or order.get("target")
        or order.get("invite_code")
        or order.get("code")
        or ""
    ).strip()
    try:
        quantity = int(order.get("quantity") or order.get("pack_count") or 0)
    except (TypeError, ValueError):
        quantity = 0

    order_id = str(order.get("order_id") or "").strip()
    hl_services_cfg = full_cfg.get("hotlike_services") if isinstance(full_cfg.get("hotlike_services"), dict) else {}
    hl_type_cfg = hl_services_cfg.get(hotlike_type) if isinstance(hl_services_cfg.get(hotlike_type), dict) else {}
    provider_svc_id = str(hl_type_cfg.get("provider_service_id") or "").strip()

    # High #6: Dedicated service code branching for moment (POSTLIKE) vs fire (FOLLOWHOT)
    if hotlike_type == "moment":
        configured_service_code = (
            an_cfg.get("moment_service_code")
            or an_cfg.get("postlike_service_code")
            or provider_svc_id
        )
        environment_service_code = (
            os.environ.get("AUTONHANH_MOMENT_SERVICE_CODE")
            or os.environ.get("AUTONHANH_POSTLIKE_SERVICE_CODE")
        )
        service_code = str(configured_service_code or environment_service_code or "POSTLIKE").strip()
    else:
        configured_service_code = (
            an_cfg.get("fire_service_code")
            or an_cfg.get("hotlike_service_code")
            or provider_svc_id
        )
        environment_service_code = (
            os.environ.get("AUTONHANH_FIRE_SERVICE_CODE")
            or os.environ.get("AUTONHANH_HOTLIKE_SERVICE_CODE")
        )
        service_code = str(configured_service_code or environment_service_code or "FOLLOWHOT").strip()
    timed_out_flag = False
    if not uid or quantity <= 0:
        ok, result = False, f"URL: {AUTONHANH_API_BASE}/batches | HTTP N/A | Response: Thiếu UID hoặc số lượng hợp lệ."
    else:
        headers, auth_mode, auth_err = _autonanh_headers(an_cfg)
        if not headers:
            ok, result = False, auth_err
        else:
            # Anti-duplicate guard: if previous attempt timed out, check /batches first before creating a new batch
            existing_batch = None
            if _order_has_needs_sync_verify(order, order_id):
                existing_batch = _find_existing_autonhanh_batch(
                    headers,
                    uid=uid,
                    quantity=quantity,
                    service_code=service_code,
                    order_id=order_id,
                    order_created_at=order.get("created_at"),
                )
            if existing_batch is not None:
                partner_order_id = str(existing_batch.get("id") or existing_batch.get("order_id") or "")
                order["partner_order_id"] = partner_order_id
                order["partner_status"] = "PROCESSING"
                order["status"] = "PROCESSING"
                order["autonanh_status"] = "PROCESSING"
                order["autonanh_error"] = None
                order["needs_sync_verify"] = False
                order["autonanh_response"] = existing_batch
                db = _new_independent_session()
                try:
                    db_order = db.query(models.Order).filter_by(order_id=order_id).first()
                    if db_order:
                        db_order.partner_order_id = partner_order_id or db_order.partner_order_id
                        db_order.partner_status = "PROCESSING"
                        db_order.status = "PROCESSING"
                        db_order.set_extra("autonanh_response", existing_batch)
                        db_order.set_extra("autonhanh_error", None)
                        db_order.set_extra("needs_sync_verify", False)
                        db.commit()
                except Exception as e:
                    db.rollback()
                    logger.exception("Could not persist verified AutoNhanh batch for %s: %s", order_id, e)
                finally:
                    db.close()
                return True, existing_batch

            try:
                post_url = f"{AUTONHANH_API_BASE}/batches"
                idem_key = str(uuid.uuid5(uuid.NAMESPACE_URL, f"dth206-hotlike-{order_id or uid}"))
                req_headers = {**headers, "Idempotency-Key": idem_key}
                payload = {
                    "serviceCode": service_code,
                    "quantity": quantity,
                    "shopManaged": True,
                    "targetUid": uid
                }
                r = None
                last_read_timeout = None
                for attempt in range(2):
                    try:
                        r = pooled_post(post_url, json=payload, headers=req_headers, requests_mod=requests, timeout=AUTONHANH_BATCH_TIMEOUT)
                        last_read_timeout = None
                        break
                    except requests.exceptions.ReadTimeout as rt_exc:
                        last_read_timeout = rt_exc
                        if attempt == 0:
                            logger.warning(
                                "AutoNhanh ReadTimeout on hotlike %s (attempt 1/2), retrying once with same Idempotency-Key=%s",
                                order_id,
                                idem_key,
                            )
                            continue
                        raise
                if r.status_code == 401 and auth_mode == "bearer":
                    headers, _, _ = _autonanh_headers(an_cfg, force_login=True)
                    if headers:
                        req_headers = {**headers, "Idempotency-Key": idem_key}
                        r = pooled_post(post_url, json=payload, headers=req_headers, requests_mod=requests, timeout=AUTONHANH_BATCH_TIMEOUT)

                try:
                    response_data = r.json()
                except ValueError:
                    response_data = {"raw": (r.text or "")[:200]}

                if _autonanh_response_indicates_maintenance(response_data):
                    mark_autonanh_service_maintenance(
                        service_code,
                        str(response_data.get("message") or "AutoNhanh báo dịch vụ đang bảo trì hoặc không hoạt động.")
                    )

                if r.status_code in (200, 201) and isinstance(response_data, dict) and (
                    response_data.get("id") or response_data.get("order_id")
                ):
                    partner_order_id = str(response_data.get("id") or response_data.get("order_id") or "")
                    order["partner_order_id"] = partner_order_id
                    order["partner_status"] = "PROCESSING"
                    order["status"] = "PROCESSING"
                    order["autonanh_status"] = "PROCESSING"
                    order["autonanh_error"] = None
                    order["needs_sync_verify"] = False
                    order["autonanh_response"] = response_data

                    db = _new_independent_session()
                    try:
                        db_order = db.query(models.Order).filter_by(order_id=order_id).first()
                        if db_order:
                            db_order.partner_order_id = partner_order_id or db_order.partner_order_id
                            db_order.partner_status = "PROCESSING"
                            db_order.status = "PROCESSING"
                            db_order.set_extra("autonanh_response", response_data)
                            db_order.set_extra("autonhanh_error", None)
                            db_order.set_extra("needs_sync_verify", False)
                            db.commit()
                    except Exception as e:
                        db.rollback()
                        logger.exception("Could not persist AutoNhanh result for %s: %s", order_id, e)
                    finally:
                        db.close()
                    ok, result = True, response_data
                    try:
                        post_dispatch_balance_watchdog(
                            partner="autonhanh",
                            response_data=response_data,
                            order_id=order_id,
                            batch_code=str(order.get("batch_code") or ""),
                            is_low_balance_error=False,
                        )
                    except Exception:
                        pass
                else:
                    ok, result = False, _autonanh_http_error(post_url, r)
            except requests.exceptions.ReadTimeout as e:
                timed_out_flag = True
                ok, result = False, f"URL: {AUTONHANH_API_BASE}/batches | HTTP N/A | Response: Read timed out: {str(e)[:200]}"
            except Exception as e:
                if _is_timeout_error_text(e):
                    timed_out_flag = True
                ok, result = False, f"URL: {AUTONHANH_API_BASE}/batches | HTTP N/A | Response: {str(e)[:200]}"

    if not ok:
        order["partner_status"] = "FAILED"
        order["autonanh_status"] = "FAILED"
        order["autonanh_error"] = result
        if timed_out_flag:
            order["needs_sync_verify"] = True
        bcode_val = str(order.get("batch_code") or "").strip().upper()
        db = _new_independent_session()
        try:
            db_order = db.query(models.Order).filter_by(order_id=order_id).first()
            if db_order:
                if not bcode_val:
                    bcode_val = str(getattr(db_order, "batch_code", None) or db_order.get_extra("batch_code") or "").strip().upper()
                db_order.partner_status = "FAILED"
                db_order.set_extra("autonanh_status", "FAILED")
                db_order.set_extra("autonhanh_error", result)
                if timed_out_flag:
                    db_order.set_extra("needs_sync_verify", True)
                db.commit()
        except Exception as e:
            db.rollback()
            logger.exception("Could not persist AutoNhanh failure for %s: %s", order_id, e)
        finally:
            db.close()
        try:
            alert_sent = False
            if _is_low_balance_error_text(result):
                from services.telegram_bot import send_low_balance_alert_with_qr
                send_low_balance_alert_with_qr(
                    partner="autonhanh",
                    reason=f"Đơn Tăng Hot #{order_id} (UID: {uid}) kẹt ví AutoNhanh: {str(result)[:180]}",
                    force=True,
                    order_id=order_id,
                    batch_code=bcode_val,
                    send_msg_fn=send_telegram_msg,
                )
                alert_sent = True
            else:
                from services.telegram_bot import _send_msg_with_optional_markup
                kb = None
                try:
                    from services.telegram_admin_bot import build_order_alert_keyboard
                    kb = build_order_alert_keyboard(order_id, "hotlike", status="FAILED")
                except Exception:
                    kb = None
                sync_note = (
                    "\n🛡 <i>Đã bật cờ chống đẩy trùng (needs_sync_verify=True): bấm Đẩy Lại sẽ kiểm tra /batches trước khi tạo mới.</i>"
                    if timed_out_flag else ""
                )
                header = (
                    "⏱ <b>[AUTONHANH READ TIMED OUT — CẦN KIỂM TRA]</b>"
                    if timed_out_flag
                    else "⚠️ <b>[LỖI ĐẨY ĐƠN TĂNG HOT AUTONHANH]</b>"
                )
                _send_msg_with_optional_markup(
                    send_telegram_msg,
                    f"{header}\nĐơn #{escape(order_id)} (UID: {escape(uid)}): {escape(str(result))}{sync_note}",
                    reply_markup=kb,
                )
                alert_sent = True
            if alert_sent and order_id:
                db_flag = _new_independent_session()
                try:
                    row_flag = db_flag.query(models.Order).filter_by(order_id=order_id).first()
                    if row_flag:
                        row_flag.set_extra("fail_alert_sent", True)
                        db_flag.commit()
                except Exception:
                    try:
                        db_flag.rollback()
                    except Exception:
                        pass
                    raise
                finally:
                    db_flag.close()
        except Exception as e:
            logger.exception("Could not send AutoNhanh failure notification: %s", e)
    return ok, result


def autonhanh_process_order(order, force=False):
    cfg = config_manager.load_config()
    an_cfg = cfg.get("autonhanh", {})
    if not force and not an_cfg.get("enabled", True):
        return False, "Tính năng AutoNhanh đang bảo trì"

    if (
        order.get("service_type") == "hotlike"
        or order.get("hotlike_type")
        or order.get("package_id") in ("fire", "moment")
        or order.get("package_type") in ("fire", "moment")
        or str(order.get("order_id") or "").startswith("HL")
    ):
        return autonhanh_submit_hotlike_order(order, an_cfg)

    headers, _, err = _autonanh_headers(an_cfg)
    if not headers:
        try:
            send_telegram_msg(f"⚠️ <b>[LỖI ĐĂNG NHẬP AUTONHANH]</b>\nĐơn #{escape(str(order.get('order_id') or ''))}: {escape(str(err or ''))}")
        except Exception:
            pass
        return False, err

    balance, _ = autonhanh_fetch_balance()
    if balance is not None:
        an_cfg["last_balance"] = balance
        cfg["autonhanh"] = an_cfg
        config_manager.save_config(cfg, sync_github=False)

    packs = autonhanh_calculate_packs(order)
    price_per_pack = int(an_cfg.get("price_per_pack_xu", 760))
    required_xu = packs * price_per_pack

    if balance is not None and balance < required_xu:
        err_msg = f"Thiếu {required_xu - balance:,} Xu"
        oid_cs = str(order.get("order_id") or "").strip().upper()
        try:
            from services.telegram_bot import send_low_balance_alert_with_qr
            send_low_balance_alert_with_qr(
                partner="autonhanh",
                balance=int(balance),
                threshold=int(required_xu),
                reason=f"Đơn #{oid_cs} đẩy thất bại do thiếu {required_xu - balance:,} Xu",
                force=True,
                order_id=oid_cs,
                batch_code=str(order.get("batch_code") or "").strip().upper(),
                send_msg_fn=send_telegram_msg,
            )
            if oid_cs:
                db_f = _new_independent_session()
                try:
                    row_f = db_f.query(models.Order).filter_by(order_id=oid_cs).first()
                    if row_f:
                        row_f.set_extra("fail_alert_sent", True)
                        db_f.commit()
                except Exception:
                    try:
                        db_f.rollback()
                    except Exception:
                        pass
                    raise
                finally:
                    db_f.close()
        except Exception:
            send_telegram_msg(f"⚠️ <b>[CẢNH BÁO AUTONHANH HẾT XU]</b>\nĐơn #{escape(oid_cs)}: {escape(err_msg)}")
        return False, err_msg

    url = f"{AUTONHANH_API_BASE}/batches"
    code = order.get("code") or extract_invite_code(order.get("raw_code") or "")
    oid_cs = str(order.get("order_id") or "").strip().upper()

    # Anti-duplicate guard for Chung Sức after ReadTimeout (with creation timestamp guard)
    if _order_has_needs_sync_verify(order, oid_cs):
        existing_cs = _find_existing_autonhanh_batch(
            headers,
            invite_code=code,
            order_id=oid_cs,
            order_created_at=order.get("created_at"),
        )
        if existing_cs is not None:
            batch_id = existing_cs.get("id") or existing_cs.get("order_id")
            db = _new_independent_session()
            try:
                db_o = db.query(models.Order).filter_by(order_id=oid_cs).first()
                if db_o:
                    db_o.partner_order_id = str(batch_id)
                    db_o.partner_status = "PROCESSING"
                    db_o.status = "PROCESSING"
                    db_o.set_extra("needs_sync_verify", False)
                    db.commit()
            except Exception:
                try:
                    db.rollback()
                except Exception:
                    pass
                raise
            finally:
                db.close()
            return True, batch_id

    idem_key = str(uuid.uuid5(uuid.NAMESPACE_URL, f"dth206-cs-{oid_cs or code}"))
    payload = {
        "invite_code": code,
        "pack_count": packs,
        "note": f"DTH Portal #{oid_cs}"
    }

    try:
        r = None
        for attempt in range(2):
            try:
                r = pooled_post(url, headers={**headers, "Idempotency-Key": idem_key}, json=payload, requests_mod=requests, timeout=AUTONHANH_BATCH_TIMEOUT)
                break
            except requests.exceptions.ReadTimeout:
                if attempt == 0:
                    logger.warning(
                        "AutoNhanh ReadTimeout on chungsuc %s (attempt 1/2), retrying once with same Idempotency-Key=%s",
                        oid_cs,
                        idem_key,
                    )
                    continue
                raise
        from services.partner_http import safe_parse_json_response
        ok_j, parsed_cs, parse_err = safe_parse_json_response(r, partner_name="AutoNhanh", url=url)
        data = parsed_cs if (ok_j and isinstance(parsed_cs, dict)) else {}
        if r.status_code in (200, 201) and isinstance(data, dict) and data.get("id"):
            batch_id = data["id"]
            db = _new_independent_session()
            try:
                db_o = db.query(models.Order).filter_by(order_id=oid_cs).first()
                if db_o:
                    db_o.partner_order_id = str(batch_id)
                    db_o.partner_status = "PROCESSING"
                    db_o.status = "PROCESSING"
                    db_o.set_extra("needs_sync_verify", False)
                    db.commit()
            except Exception:
                try:
                    db.rollback()
                except Exception:
                    pass
                raise
            finally:
                db.close()
            return True, batch_id
        err_cs = _autonanh_http_error(url, r)
        if _is_low_balance_error_text(err_cs):
            try:
                post_dispatch_balance_watchdog(
                    partner="autonhanh",
                    order_id=oid_cs,
                    batch_code=str(order.get("batch_code") or ""),
                    is_low_balance_error=True,
                    error_text=err_cs,
                )
            except Exception:
                pass
        return False, err_cs
    except requests.exceptions.ReadTimeout as e:
        if oid_cs:
            db = _new_independent_session()
            try:
                db_o = db.query(models.Order).filter_by(order_id=oid_cs).first()
                if db_o:
                    db_o.set_extra("needs_sync_verify", True)
                    db.commit()
            except Exception:
                try:
                    db.rollback()
                except Exception:
                    pass
            finally:
                db.close()
        return False, f"URL: {url} | HTTP N/A | Response: Read timed out: {str(e)[:200]}"
    except Exception as e:
        if oid_cs and _is_timeout_error_text(e):
            db = _new_independent_session()
            try:
                db_o = db.query(models.Order).filter_by(order_id=oid_cs).first()
                if db_o:
                    db_o.set_extra("needs_sync_verify", True)
                    db.commit()
            except Exception:
                try:
                    db.rollback()
                except Exception:
                    pass
            finally:
                db.close()
        return False, str(e)


# ==========================================
# 2. TANGTIM (MẠNG XÃ HỘI)
# ==========================================
def tangtim_process_order(order):
    cfg = config_manager.load_config()
    tt_cfg = cfg.get("tangtim", {}) if isinstance(cfg, dict) else {}
    if not tt_cfg.get("enabled", True):
        return False, "Dịch vụ MXH đang bảo trì"

    from services.partner_http import (
        mxh_partner_request,
        parse_tangtim_add_response,
        redact_partner_secrets,
        resolve_tangtim_credentials,
    )

    api_url, api_key = resolve_tangtim_credentials(cfg)
    service_id = order.get("package_id") or order.get("service_id")
    link = str(order.get("link") or order.get("target") or "").strip()
    quantity = int(order.get("quantity") or 1000)
    comments = order.get("comments") or ""

    if not api_key:
        return False, "Chưa cấu hình API Key đối tác MXH"
    if not api_url:
        return False, "Chưa cấu hình URL API đối tác MXH"
    if not service_id or not link:
        return False, "Thiếu service_id hoặc link"

    payload = {
        "key": api_key,
        "action": "add",
        "service": str(service_id).strip(),
        "link": link,
        "quantity": str(quantity),
    }
    if comments:
        payload["comments"] = comments

    oid = str(order.get("order_id") or "").strip()

    def _flag_verify_in_db(err_msg: str) -> None:
        if not oid:
            return
        db = _new_independent_session()
        try:
            db_o = db.query(models.Order).filter_by(order_id=oid).first()
            if db_o:
                db_o.set_extra("needs_sync_verify", True)
                db_o.set_extra("tangtim_error", err_msg)
                db.commit()
        except Exception:
            try:
                db.rollback()
            except Exception:
                pass
        finally:
            db.close()

    try:
        # Write action (`add` order): NEVER retry blindly after HTTP call to avoid duplicate partner orders.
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
            err_msg = (parse_err or "Máy chủ MXH trả phản hồi không hợp lệ") + " — cần kiểm tra lại trạng thái đơn trên đối tác trước khi đẩy lại"
            _flag_verify_in_db(err_msg)
            return False, err_msg

        ok_add, tt_order_id, add_err = parse_tangtim_add_response(
            res_data,
            status_code=getattr(res, "status_code", 0),
            secret_values=(api_key,),
        )
        if ok_add and tt_order_id:
            db = _new_independent_session()
            try:
                db_o = db.query(models.Order).filter_by(order_id=order.get("order_id")).first()
                if db_o:
                    db_o.partner_status = "PROCESSING"
                    db_o.status = "PROCESSING"
                    db_o.partner_order_id = str(tt_order_id)
                    db_o.set_extra("tangtim_order_id", tt_order_id)
                    db_o.set_extra("needs_sync_verify", False)
                    db_o.set_extra("tangtim_error", None)
                    db.commit()
            except Exception:
                try:
                    db.rollback()
                except Exception:
                    pass
                raise
            finally:
                db.close()
            try:
                post_dispatch_balance_watchdog(
                    partner="tangtim",
                    response_data=res_data,
                    order_id=str(order.get("order_id") or ""),
                    batch_code=str(order.get("batch_code") or ""),
                    is_low_balance_error=False,
                )
            except Exception:
                pass
            return True, tt_order_id

        err_msg = add_err or "Không thể khởi tạo tiến trình MXH"
        low_err = err_msg.lower()
        is_customer_link_err = (
            not _is_low_balance_error_text(err_msg)
            and any(
                k in low_err
                for k in (
                    "invalid link",
                    "incorrect link",
                    "wrong link",
                    "bad link",
                    "link không hợp lệ",
                    "link bài viết",
                    "private",
                    "riêng tư",
                    "post not found",
                    "video not found",
                    "unavailable",
                )
            )
        )
        if oid:
            db = _new_independent_session()
            try:
                db_o = db.query(models.Order).filter_by(order_id=oid).first()
                if db_o:
                    db_o.set_extra("tangtim_error", err_msg)
                    db_o.set_extra("tangtim_status", "FAILED")
                    if is_customer_link_err:
                        db_o.set_extra("needs_customer_update", True)
                        db_o.set_extra("customer_update_type", "link")
                    db.commit()
            except Exception:
                try:
                    db.rollback()
                except Exception:
                    pass
            finally:
                db.close()

        if _is_low_balance_error_text(err_msg):
            try:
                post_dispatch_balance_watchdog(
                    partner="tangtim",
                    order_id=str(order.get("order_id") or ""),
                    batch_code=str(order.get("batch_code") or ""),
                    is_low_balance_error=True,
                    error_text=err_msg,
                )
            except Exception:
                pass
        return False, err_msg
    except Exception as e:
        safe_exc = redact_partner_secrets(str(e), (api_key,))
        err_msg = f"Lỗi kết nối máy chủ MXH ({safe_exc}) — cần kiểm tra lại trạng thái đơn trên đối tác trước khi đẩy lại"
        _flag_verify_in_db(err_msg)
        return False, err_msg


def check_smm_order_status(tt_order_id):
    """Quét trạng thái đơn hàng SMM đơn lẻ từ máy chủ đối tác (TangTim API v2)."""
    if not tt_order_id:
        return None
    cfg = config_manager.load_config()
    from services.partner_http import resolve_tangtim_credentials, tangtim_check_orders_status_request

    api_url, api_key = resolve_tangtim_credentials(cfg)
    if not api_url or not api_key:
        return None
    try:
        oid_str = str(tt_order_id).strip()
        status_map = tangtim_check_orders_status_request(
            oid_str,
            api_url=api_url,
            api_key=api_key,
            requests_mod=requests,
            http_fn=pooled_post,
            timeout=DEFAULT_HTTP_TIMEOUT,
        )
        info = status_map.get(oid_str)
        if isinstance(info, dict) and not info.get("error"):
            return info
    except Exception as ex:
        print(f"[check_smm_order_status error] {ex}")
    return None


def check_smm_orders_status(tt_order_ids):
    """Quét hàng loạt trạng thái đơn SMM (tối đa 100 ID/request, tự động chia chunk) qua TangTim API v2."""
    if not tt_order_ids:
        return {}
    cfg = config_manager.load_config()
    from services.partner_http import resolve_tangtim_credentials, tangtim_check_orders_status_request

    api_url, api_key = resolve_tangtim_credentials(cfg)
    if not api_url or not api_key:
        return {}
    try:
        return tangtim_check_orders_status_request(
            tt_order_ids,
            api_url=api_url,
            api_key=api_key,
            requests_mod=requests,
            http_fn=pooled_post,
            timeout=DEFAULT_HTTP_TIMEOUT,
        )
    except Exception as ex:
        print(f"[check_smm_orders_status error] {ex}")
        return {}


def tangtim_request_refill(order_ids):
    """Gửi yêu cầu bảo hành (action=refill) cho 1 đơn (`order`) hoặc nhiều đơn (`orders` tối đa 100 ID/lô)."""
    cfg = config_manager.load_config()
    from services.partner_http import resolve_tangtim_credentials, tangtim_create_refill_request

    api_url, api_key = resolve_tangtim_credentials(cfg)
    return tangtim_create_refill_request(
        order_ids,
        api_url=api_url,
        api_key=api_key,
        requests_mod=requests,
        http_fn=pooled_post,
        timeout=(4, 8),
    )


def tangtim_check_refill_status(refill_ids):
    """Kiểm tra trạng thái bảo hành (action=refill_status) cho 1 mã (`refill`) hoặc nhiều mã (`refills`)."""
    cfg = config_manager.load_config()
    from services.partner_http import resolve_tangtim_credentials, tangtim_check_refill_status_request

    api_url, api_key = resolve_tangtim_credentials(cfg)
    return tangtim_check_refill_status_request(
        refill_ids,
        api_url=api_url,
        api_key=api_key,
        requests_mod=requests,
        http_fn=pooled_post,
        timeout=DEFAULT_HTTP_TIMEOUT,
    )


def sync_smm_order_live(order_obj, db=None, force=False, status_info=None):
    """
    Đồng bộ tức thì tiến độ và trạng thái đơn MXH từ web mẹ vào order_obj và Database.
    Chuẩn hóa chính xác 6 trạng thái của tangtim.vn:
    - Pending -> PROCESSING (partner_status=PENDING)
    - Processing -> PROCESSING (partner_status=PROCESSING)
    - In progress -> PROCESSING (partner_status=PROCESSING)
    - Completed -> COMPLETED (partner_status=SUCCESS, 100%) — CHỈ Completed mới là 100% Hoàn tất
    - Partial -> MANUAL_REVIEW (partner_status=PARTIAL)
    - Canceled -> FAILED (partner_status=FAILED)
    Lưu ý `remains` âm (ví dụ "-2" khi buff dư) luôn được clamp về 0.
    """
    if not order_obj:
        return False

    tt_id = order_obj.get_extra("tangtim_order_id") if hasattr(order_obj, "get_extra") else None
    if not tt_id and hasattr(order_obj, "partner_order_id") and order_obj.partner_order_id:
        if str(order_obj.partner_order_id).isdigit():
            tt_id = order_obj.partner_order_id

    if not tt_id:
        oid_str = str(getattr(order_obj, "order_id", "")).upper()
        if oid_str == "TT64862":
            tt_id = 1563193

    if not tt_id:
        return False

    info = status_info if isinstance(status_info, dict) else check_smm_order_status(tt_id)
    if not info or not isinstance(info, dict) or info.get("error"):
        return False

    from services.partner_http import parse_tangtim_status_entry

    qty = int(getattr(order_obj, "quantity", 0) or 0)
    parsed = parse_tangtim_status_entry(info, quantity=qty)
    if not parsed.get("ok"):
        return False

    # 1. Update start_count
    if parsed.get("start_count") is not None:
        sc_val = int(parsed["start_count"])
        if hasattr(order_obj, "start_count"):
            order_obj.start_count = sc_val
        if hasattr(order_obj, "set_extra"):
            order_obj.set_extra("start_count", sc_val)

    # 2. Update clamped remains (>= 0) & delivered
    if parsed.get("remains") is not None:
        order_obj.remains = max(0, int(parsed["remains"]))
        if parsed.get("delivered") is not None:
            order_obj.delivered = max(0, int(parsed["delivered"]))

    # 3. Exact 6-status mapping (ONLY `Completed` sets `COMPLETED` / 100%)
    prev_status = str(getattr(order_obj, "status", "") or "").strip().upper()
    internal_st = parsed.get("internal_status")
    partner_st = parsed.get("partner_status")
    canonical_st = parsed.get("canonical_status")
    raw_st_low = str(parsed.get("raw_status") or "").strip().lower()

    if internal_st == "COMPLETED":
        order_obj.status = "COMPLETED"
        order_obj.partner_status = "SUCCESS"
        order_obj.remains = 0
        if qty:
            order_obj.delivered = qty
        if not getattr(order_obj, "completed_at", None):
            order_obj.completed_at = now_gmt7()
    elif internal_st in ("MANUAL_REVIEW", "FAILED"):
        order_obj.status = internal_st
        order_obj.partner_status = partner_st
        if hasattr(order_obj, "set_extra"):
            order_obj.set_extra("smm_partner_raw_status", raw_st_low)
    elif internal_st == "PROCESSING":
        if str(getattr(order_obj, "status", "") or "").strip().upper() != "COMPLETED":
            order_obj.status = "PROCESSING"
            order_obj.partner_status = partner_st or "PROCESSING"

    if hasattr(order_obj, "set_extra"):
        order_obj.set_extra("tangtim_order_id", tt_id)
        order_obj.set_extra("tangtim_status", canonical_st)
        if parsed.get("charge") is not None:
            order_obj.set_extra("tangtim_charge", parsed["charge"])
        if parsed.get("currency"):
            order_obj.set_extra("tangtim_currency", parsed["currency"])
        order_obj.set_extra("buff_count", order_obj.delivered)
        if getattr(order_obj, "start_count", None) is not None:
            order_obj.set_extra("current_count", (order_obj.start_count or 0) + (order_obj.delivered or 0))

    if db:
        try:
            db.commit()
        except Exception as ex_c:
            try:
                db.rollback()
            except Exception:
                pass
            logger.warning("[sync_smm_order_live commit warning] %s", ex_c)

    if prev_status != "COMPLETED" and str(getattr(order_obj, "status", "") or "").strip().upper() == "COMPLETED":
        try:
            from services.telegram_customer_service import notify_customer_order_status
            notify_customer_order_status(order_obj, "COMPLETED", db=db)
        except Exception:
            pass

    return True


AUTONHANH_ORDER_PROGRESS_TTL = 20
_autonanh_order_progress_cache = {}
_autonanh_order_progress_lock = threading.Lock()

_MOTHER_FORBIDDEN_FIELDS = frozenset({
    "unitprice", "amount", "reservedamount", "chargedamount", "refundedamount",
    "pricingrole", "paymentmethod", "orderid", "grouporderids",
    "shopmanaged", "cookie", "token", "password", "secret",
})


_MOTHER_BRAND_SCRUB_RE = re.compile(
    r"(?:https?://\S*(?:autonhanh|autonanh|tangtim|tikwm|hotlike\.vn)\S*|autonhanh(?:\.com)?|autonanh(?:\.com)?|tangtim(?:\.vn)?|tikwm(?:\.com)?|hotlike\.vn)",
    re.IGNORECASE,
)


def _scrub_mother_public_text(val: str) -> str:
    txt = str(val or "").strip()
    if not txt:
        return ""
    if _MOTHER_BRAND_SCRUB_RE.search(txt):
        txt = _MOTHER_BRAND_SCRUB_RE.sub("hệ thống", txt)
    return txt[:240]


def _sanitize_mother_log_entry(entry):
    if isinstance(entry, dict):
        cleaned = {}
        for k, v in entry.items():
            if str(k).strip().lower() in _MOTHER_FORBIDDEN_FIELDS:
                continue
            if isinstance(v, dict):
                cleaned[k] = _sanitize_mother_log_entry(v)
            elif k in ("code", "event", "type", "status", "message", "msg", "createdAt", "timestamp", "time", "at"):
                cleaned[k] = _scrub_mother_public_text(v) if isinstance(v, str) else v
        return cleaned
    if isinstance(entry, str):
        return _scrub_mother_public_text(entry)
    return None


def _to_int_or_none(val):
    if val is None or isinstance(val, bool):
        return None
    try:
        return int(float(val))
    except (TypeError, ValueError):
        return None


def normalize_autonhanh_order_payload(raw_order):
    """Normalize a single mother-site FOLLOWHOT/CHUNGSUC order and strip all pricing/IDs."""
    if not isinstance(raw_order, dict):
        return None

    status = str(raw_order.get("status") or "").strip().upper()
    payment_status = str(
        raw_order.get("paymentStatus") or raw_order.get("payment_status") or ""
    ).strip().upper()

    start_hot = _to_int_or_none(
        next(
            (raw_order.get(k) for k in ("followHotStartHot", "startHot", "followHotStart") if raw_order.get(k) is not None),
            None,
        )
    )
    current_hot = _to_int_or_none(
        next(
            (raw_order.get(k) for k in ("followHotCurrentHot", "currentHot", "followHotCurrent") if raw_order.get(k) is not None),
            None,
        )
    )
    target_hot = _to_int_or_none(
        next(
            (raw_order.get(k) for k in ("followHotTargetHot", "targetHot", "followHotTarget") if raw_order.get(k) is not None),
            None,
        )
    )
    delivered_points = _to_int_or_none(
        next(
            (raw_order.get(k) for k in ("followHotDeliveredPoints", "deliveredPoints", "delivered") if raw_order.get(k) is not None),
            None,
        )
    )
    if delivered_points is None and start_hot is not None and current_hot is not None:
        delivered_points = max(0, current_hot - start_hot)

    speed_per_min = _to_int_or_none(raw_order.get("followHotLastMinuteLikes"))
    is_online = bool(raw_order.get("hotTargetIsOnline"))
    is_paused = bool(raw_order.get("hotTargetPaused"))
    pause_reason = _scrub_mother_public_text(raw_order.get("hotTargetPauseReason") or "")
    if is_paused and not pause_reason:
        pause_reason = "UID đang online, vui lòng thoát game để hệ thống chạy tiếp."

    post_like_waiting = bool(
        raw_order.get("postLikeAwaitingPosts")
        or raw_order.get("postLikeCapacityWaiting")
    )
    post_like_message = _scrub_mother_public_text(raw_order.get("postLikeCapacityMessage") or "")

    raw_logs = raw_order.get("processingLog")
    recent_logs = []
    if isinstance(raw_logs, list):
        for item in raw_logs[-5:]:
            sanitized = _sanitize_mother_log_entry(item)
            if sanitized:
                recent_logs.append(sanitized)

    player_name = raw_order.get("followHotPlayerName")
    if player_name is not None:
        player_name = str(player_name).strip() or None

    return {
        "status": status,
        "payment_status": payment_status,
        "player_name": player_name,
        "start_hot": start_hot,
        "current_hot": current_hot,
        "target_hot": target_hot,
        "delivered_points": delivered_points,
        "speed_per_min": speed_per_min,
        "is_online": is_online,
        "is_paused": is_paused,
        "pause_reason": pause_reason,
        "post_like_waiting": post_like_waiting,
        "post_like_message": post_like_message,
        "recent_logs": recent_logs,
    }


def _match_mother_order_record(payload, partner_order_id):
    pid = str(partner_order_id or "").strip()
    if not pid:
        return None
    candidates = []
    if isinstance(payload, list):
        candidates = payload
    elif isinstance(payload, dict):
        for key in ("orders", "data", "batches", "items", "records"):
            val = payload.get(key)
            if isinstance(val, list):
                candidates = val
                break
        if not candidates and any(k in payload for k in ("status", "id", "orderId", "followHotPlayerName")):
            candidates = [payload]

    for item in candidates:
        if not isinstance(item, dict):
            continue
        item_ids = [
            str(item.get("id") or "").strip(),
            str(item.get("orderId") or "").strip(),
            str(item.get("batchId") or "").strip(),
        ]
        group_ids = item.get("groupOrderIds")
        if isinstance(group_ids, list):
            item_ids.extend(str(gid).strip() for gid in group_ids if gid is not None)
        if pid in item_ids:
            return item
    if len(candidates) == 1 and isinstance(candidates[0], dict):
        return candidates[0]
    return None


def fetch_autonhanh_order_progress(partner_order_id, force_refresh=False):
    """Fetch & normalize mother-site order progress with 20s per-order cache."""
    pid = str(partner_order_id or "").strip()
    if not pid:
        return None

    now = time.monotonic()
    with _autonanh_order_progress_lock:
        cached = _autonanh_order_progress_cache.get(pid)
        if cached and not force_refresh and (now - cached["cached_at"]) < AUTONHANH_ORDER_PROGRESS_TTL:
            return dict(cached["data"])

    cfg = config_manager.load_config()
    an_cfg = cfg.get("autonhanh", {}) if isinstance(cfg, dict) else {}
    history_url = str(
        os.environ.get("AUTONHANH_ORDER_HISTORY_URL")
        or an_cfg.get("order_history_url")
        or f"{AUTONHANH_API_BASE}/batches/{pid}"
    ).strip()

    req_headers, _, _ = _autonanh_headers(an_cfg)
    headers = dict(req_headers or {"Accept": "application/json"})
    ua = str(os.environ.get("MOTHER_SITE_UA") or an_cfg.get("web_ua") or "").strip()
    if ua:
        headers["User-Agent"] = ua
    cookie = str(
        os.environ.get("MOTHER_SITE_COOKIE")
        or os.environ.get("AUTONHANH_WEB_COOKIE")
        or an_cfg.get("web_cookie")
        or ""
    ).strip()
    if cookie:
        headers["Cookie"] = cookie

    try:
        resp = pooled_get(history_url, headers=headers, requests_mod=requests, timeout=DEFAULT_HTTP_TIMEOUT, allow_redirects=False)
    except requests.RequestException as exc:
        logger.warning("AutoNhanh order progress fetch error (%s)", type(exc).__name__)
        return dict(cached["data"]) if cached else None

    if resp.status_code in (301, 302, 303, 307, 308, 401, 403) or resp.status_code >= 400:
        logger.warning("AutoNhanh order progress HTTP %s", resp.status_code)
        return dict(cached["data"]) if cached else None

    try:
        payload = resp.json()
    except ValueError:
        logger.warning("AutoNhanh order progress invalid JSON response")
        return dict(cached["data"]) if cached else None

    matched = _match_mother_order_record(payload, pid)
    normalized = normalize_autonhanh_order_payload(matched)
    if not normalized:
        return dict(cached["data"]) if cached else None

    with _autonanh_order_progress_lock:
        if pid not in _autonanh_order_progress_cache and len(_autonanh_order_progress_cache) >= 512:
            now_m = time.monotonic()
            expired_pids = [
                k for k, v in _autonanh_order_progress_cache.items()
                if (now_m - float(v.get("cached_at") or 0.0)) >= AUTONHANH_ORDER_PROGRESS_TTL
            ]
            for k in expired_pids:
                _autonanh_order_progress_cache.pop(k, None)
            if len(_autonanh_order_progress_cache) >= 512:
                _autonanh_order_progress_cache.pop(next(iter(_autonanh_order_progress_cache)), None)
        _autonanh_order_progress_cache[pid] = {
            "cached_at": time.monotonic(),
            "data": normalized,
        }
    return dict(normalized)


def sync_autonhanh_order_live(order_obj, db=None, force=False):
    """Sync FOLLOWHOT/CHUNGSUC order progress from mother-site history API."""
    if not order_obj:
        return False

    pid = getattr(order_obj, "partner_order_id", None)
    if not pid and hasattr(order_obj, "get_extra"):
        pid = order_obj.get_extra("partner_order_id")
    if not pid:
        return False

    progress = fetch_autonhanh_order_progress(pid, force_refresh=force)
    if not progress:
        return False

    if progress.get("start_hot") is not None and hasattr(order_obj, "start_count"):
        order_obj.start_count = progress["start_hot"]
    if progress.get("delivered_points") is not None:
        order_obj.delivered = max(0, progress["delivered_points"])

    qty = int(getattr(order_obj, "quantity", 0) or 0)
    if progress.get("target_hot") is not None and progress.get("current_hot") is not None:
        order_obj.remains = max(0, progress["target_hot"] - progress["current_hot"])
    elif qty and getattr(order_obj, "delivered", None) is not None:
        order_obj.remains = max(0, qty - order_obj.delivered)

    prev_status = str(getattr(order_obj, "status", "") or "").strip().upper()
    mother_status = progress.get("status", "")
    payment_status = progress.get("payment_status", "")

    if mother_status in ("DONE", "COMPLETED", "SUCCESS"):
        order_obj.status = "COMPLETED"
        order_obj.partner_status = "SUCCESS"
        order_obj.remains = 0
        if qty and not order_obj.delivered:
            order_obj.delivered = qty
        if not getattr(order_obj, "completed_at", None):
            order_obj.completed_at = now_gmt7()
    elif mother_status == "PARTIAL":
        order_obj.status = "MANUAL_REVIEW"
        order_obj.partner_status = "PARTIAL"
    elif mother_status in ("FAILED", "CANCELED", "CANCELLED", "REFUNDED") or payment_status == "REFUNDED":
        order_obj.status = "FAILED"
        order_obj.partner_status = "FAILED"
    elif mother_status in ("PROCESSING", "RUNNING", "IN_PROGRESS", "PAUSED", "PENDING", "QUEUED"):
        if order_obj.status not in ("COMPLETED", "FAILED", "CANCELLED"):
            order_obj.status = "PROCESSING"
            order_obj.partner_status = "PAUSED" if progress.get("is_paused") else "PROCESSING"

    if hasattr(order_obj, "set_extra"):
        # Never persist payment_status / financial fields in public progress cache
        safe_progress = {
            k: v for k, v in progress.items()
            if str(k).lower() not in _MOTHER_FORBIDDEN_FIELDS and k != "payment_status"
        }
        order_obj.set_extra("hotlike_progress", safe_progress)

    if db:
        try:
            db.commit()
        except Exception as ex_c:
            try:
                db.rollback()
            except Exception:
                pass
            logger.warning("sync_autonhanh_order_live commit warning: %s", ex_c)

    if prev_status != "COMPLETED" and str(getattr(order_obj, "status", "") or "").strip().upper() == "COMPLETED":
        try:
            from services.telegram_customer_service import notify_customer_order_status
            notify_customer_order_status(order_obj, "COMPLETED", db=db)
        except Exception:
            pass

    # Notify customer via Telegram if linked (/start order_<CODE>)
    try:
        from services.telegram_bot import notify_customer_order_event
        oid_str = getattr(order_obj, "order_id", None)
        if oid_str:
            if order_obj.status == "COMPLETED":
                notify_customer_order_event(db, oid_str, "DONE")
            elif order_obj.status == "FAILED":
                notify_customer_order_event(db, oid_str, "FAILED")
                try:
                    from services.telegram_bot import send_admin_order_alert
                    reason_detail = (
                        progress.get("pause_reason")
                        or progress.get("message")
                        or f"Trạng thái web mẹ: {mother_status or payment_status or 'FAILED'}"
                    )
                    send_admin_order_alert(
                        oid_str,
                        "ĐƠN TĂNG HOT THẤT BẠI TỪ WEB MẸ",
                        reason_detail,
                    )
                except Exception:
                    pass
            elif progress.get("is_paused"):
                notify_customer_order_event(
                    db,
                    oid_str,
                    "HOT_TARGET_PAUSED",
                    progress.get("pause_reason") or "UID đang online, vui lòng thoát game để hệ thống chạy tiếp.",
                )
    except Exception:
        pass

    return True


# ==========================================
# 3. LIVE CATALOG AUTO-SYNC, CATALOG_VERSION & CACHE INVALIDATION (WAVE 2)
# ==========================================
CATALOG_AUTO_SYNC_INTERVAL_SECONDS = 600
PARTNER_CATALOG_SYNC_TIMEOUT = 4.0  # Strictly <= 4.5s for serverless safety
_CATALOG_SYNC_LAST_TS_KEY = "partner_catalog_last_sync_ts"
_CATALOG_SYNC_LEASE_KEY = "partner_catalog_sync_lease"
_CATALOG_SYNC_STATE_KEY = "partner_catalog_sync_state"
_CATALOG_SYNC_LEASE_TTL_SECONDS = 25.0

_catalog_cache_invalidators = []
_catalog_cache_invalidators_lock = threading.Lock()
_catalog_invalidating_local = threading.local()

_catalog_sync_lock = threading.Lock()
_last_catalog_sync_mono = 0.0
_last_catalog_sync_unix = 0.0


def register_catalog_cache_invalidator(fn) -> None:
    """Register a zero-arg callable invoked immediately whenever catalog state changes."""
    if not callable(fn):
        return
    with _catalog_cache_invalidators_lock:
        if fn not in _catalog_cache_invalidators:
            _catalog_cache_invalidators.append(fn)


def invalidate_catalog_cache() -> None:
    """Invalidate all registered catalog RAM caches (re-entrancy safe)."""
    if getattr(_catalog_invalidating_local, "active", False):
        return
    _catalog_invalidating_local.active = True
    try:
        with _catalog_cache_invalidators_lock:
            callbacks = list(_catalog_cache_invalidators)

        invoked_ids = set()
        for fn in callbacks:
            invoked_ids.add(id(fn))
            try:
                fn()
            except Exception as exc:
                logger.warning("Catalog cache invalidator failed: %s", exc)

        # Fallback: ensure app.invalidate_runtime_caches runs even if not yet explicitly registered
        app_mod = sys.modules.get("app")
        app_inv = getattr(app_mod, "invalidate_runtime_caches", None) if app_mod is not None else None
        if callable(app_inv) and id(app_inv) not in invoked_ids:
            try:
                app_inv()
            except Exception as exc:
                logger.warning("Fallback app.invalidate_runtime_caches failed: %s", exc)
    finally:
        _catalog_invalidating_local.active = False


def _safe_float_val(val, default: float = 0.0) -> float:
    try:
        num = float(val)
        return num if math.isfinite(num) else default
    except (TypeError, ValueError):
        return default


def _safe_int_val(val, default: int = 0) -> int:
    try:
        return int(float(val))
    except (TypeError, ValueError):
        return default


def _format_clean_mxh_pricing_values(raw_unit: float) -> dict:
    """Compute clean IEEE-754-free MXH pricing fields matching app.compute_clean_mxh_pricing."""
    val = max(0.0, _safe_float_val(raw_unit, 0.0))
    unit = round(val, 2)
    if val > 0 and unit <= 0:
        unit = 0.01
    per_1k = int(round(unit * 1000))
    unit_str = (f"{unit:.2f}".rstrip("0").rstrip(".")) if unit > 0 else "0"
    if not unit_str:
        unit_str = "0"
    per_1k_str = f"{per_1k:,}".replace(",", ".")
    return {
        "price_per_unit": unit,
        "price_per_1k": per_1k,
        "price_label": f"{unit_str}đ/lượt",
        "price_1k_label": f"{per_1k_str}đ/1k",
        "price_formatted": f"{unit_str}đ",
    }


def _read_db_premium_services_snapshot(fallback=None) -> dict:
    fb = dict(fallback) if isinstance(fallback, dict) else {}
    db = _new_independent_session()
    try:
        row = db.query(models.AppConfig).filter_by(key="premium_services").first()
        if row and row.value:
            parsed = json.loads(row.value)
            if isinstance(parsed, dict):
                return parsed
    except Exception:
        try:
            db.rollback()
        except Exception:
            pass
    finally:
        db.close()
    return fb


def _read_db_service_configs_snapshot() -> dict:
    out = {}
    db = _new_independent_session()
    try:
        rows = db.query(models.ServiceConfig).all()
        for row in rows:
            key = str(getattr(row, "service_key", "") or "").strip().lower()
            if not key:
                continue
            out[key] = {
                "is_active": bool(getattr(row, "is_active", True)),
                "status_state": str(getattr(row, "status_state", "OPERATIONAL") or "OPERATIONAL").strip().upper(),
            }
    except Exception:
        try:
            db.rollback()
        except Exception:
            pass
    finally:
        db.close()
    return out


def compute_catalog_version(
    cfg=None,
    maintenance_state=None,
    services_enabled=None,
    premium_services=None,
) -> str:
    """
    Compute deterministic 12-char SHA-256 hex digest representing the live customer catalog:
    active/visibility status + selling prices + min/max + sale_campaign + maintenance flags
    (fire, moment, chung_suc) + packages (Hotlike, Chung Sức, Locket, MXH, Premium).
    """
    if not isinstance(cfg, dict):
        cfg = None
        app_mod = sys.modules.get("app")
        app_load_cfg = getattr(app_mod, "load_config", None) if app_mod is not None else None
        if callable(app_load_cfg):
            try:
                loaded_app_cfg = app_load_cfg()
                if isinstance(loaded_app_cfg, dict):
                    cfg = loaded_app_cfg
            except Exception:
                cfg = None
        if not isinstance(cfg, dict):
            try:
                cfg = config_manager.load_config() or {}
            except Exception:
                cfg = {}

    if not isinstance(maintenance_state, dict):
        try:
            maintenance_state = models.get_hotlike_maintenance_state() or {}
        except Exception:
            maintenance_state = {}

    # 1. Service enablement & ServiceConfig operational state
    raw_enabled = services_enabled if isinstance(services_enabled, dict) else (cfg.get("services_enabled") or {})
    if not isinstance(raw_enabled, dict):
        raw_enabled = {}
    db_svc_cfgs = _read_db_service_configs_snapshot()
    canonical_enabled = {}
    for svc_k in ("chungsuc", "hotlike", "locket", "mxh", "premium"):
        cfg_flag = bool(raw_enabled.get(svc_k, True)) if svc_k in raw_enabled else True
        db_entry = db_svc_cfgs.get(svc_k)
        if isinstance(db_entry, dict):
            canonical_enabled[svc_k] = {
                "enabled": cfg_flag and bool(db_entry.get("is_active", True)),
                "state": str(db_entry.get("status_state") or "OPERATIONAL"),
            }
        else:
            canonical_enabled[svc_k] = {"enabled": cfg_flag, "state": "OPERATIONAL"}

    # 2. Maintenance flags for fire, moment, chung_suc
    maint_snap = {
        "fire_maintenance": bool(maintenance_state.get("fire_maintenance", False)),
        "moment_maintenance": bool(maintenance_state.get("moment_maintenance", False)),
        "chung_suc_maintenance": bool(maintenance_state.get("chung_suc_maintenance", False)),
        "fire_status": str(maintenance_state.get("fire_status") or "UNKNOWN").strip().upper(),
        "moment_status": str(maintenance_state.get("moment_status") or "UNKNOWN").strip().upper(),
        "chung_suc_status": str(maintenance_state.get("chung_suc_status") or "UNKNOWN").strip().upper(),
    }

    # 3. Flash Sale campaign
    raw_sale = cfg.get("sale_campaign") if isinstance(cfg.get("sale_campaign"), dict) else {}
    try:
        from utils import is_sale_campaign_active
        sale_active_now, sale_pct_now = is_sale_campaign_active(cfg)
    except Exception:
        sale_active_now, sale_pct_now = bool(raw_sale.get("enabled", False)), _safe_float_val(raw_sale.get("discount_percent"), 0.0)
    sale_snap = {
        "enabled": bool(raw_sale.get("enabled", False)),
        "active_now": bool(sale_active_now),
        "discount_percent": round(_safe_float_val(raw_sale.get("discount_percent"), 0.0), 4),
        "effective_pct": round(_safe_float_val(sale_pct_now, 0.0), 4),
        "start_time": raw_sale.get("start_time"),
        "end_time": raw_sale.get("end_time"),
    }

    # 4. MXH services (selling prices, min/max, active, admin_disabled, upstream_available, maintenance)
    raw_mxh_list = cfg.get("services") if isinstance(cfg.get("services"), list) else []
    if not raw_mxh_list and isinstance(cfg.get("mxh_services"), list):
        raw_mxh_list = cfg.get("mxh_services")
    mxh_snap = []
    for s in raw_mxh_list:
        if not isinstance(s, dict):
            continue
        sid = str(s.get("service_id") or s.get("service") or s.get("id") or "").strip()
        mxh_snap.append({
            "id": sid,
            "name": str(s.get("custom_name") or s.get("name") or "").strip(),
            "active": bool(s.get("active", True)),
            "admin_disabled": bool(s.get("admin_disabled", False)),
            "upstream_available": bool(s.get("upstream_available", True)),
            "is_maintenance": bool(s.get("is_maintenance", False)),
            "price_per_unit": round(_safe_float_val(s.get("price_per_unit") or s.get("unit_price"), 0.0), 4),
            "price_per_1k": _safe_int_val(s.get("price_per_1k"), 0),
            "min": _safe_int_val(s.get("min") or s.get("min_qty"), 0),
            "max": _safe_int_val(s.get("max") or s.get("max_qty"), 0),
        })
    mxh_snap.sort(key=lambda item: (item["id"], item["name"]))

    # 5. Featured MXH packages
    featured_snap = []
    for f in (cfg.get("featured_packages") if isinstance(cfg.get("featured_packages"), list) else []):
        if not isinstance(f, dict):
            continue
        fid = str(f.get("service_id") or f.get("id") or "").strip()
        featured_snap.append({
            "id": fid,
            "active": bool(f.get("active", True)),
            "is_maintenance": bool(f.get("is_maintenance", False)),
            "price": _safe_int_val(f.get("price"), 0),
            "price_per_unit": round(_safe_float_val(f.get("price_per_unit") or f.get("unit_price"), 0.0), 4),
            "min": _safe_int_val(f.get("min") or f.get("min_qty"), 0),
            "max": _safe_int_val(f.get("max") or f.get("max_qty"), 0),
        })
    featured_snap.sort(key=lambda item: item["id"])

    # 6. Hotlike (Tăng Hot) services — normalize default tiers/mother_cost identically across app.load_config & config_manager
    try:
        from config_manager import DEFAULT_CONFIG as _CM_DEFAULT_CONFIG
    except Exception:
        _CM_DEFAULT_CONFIG = {}
    default_hl_cfg = _CM_DEFAULT_CONFIG.get("hotlike_services") if isinstance(_CM_DEFAULT_CONFIG, dict) else {}
    default_hl_mother = {"fire": 1000, "moment": 800}

    hl_raw = cfg.get("hotlike_services") if isinstance(cfg.get("hotlike_services"), dict) else {}
    hotlike_snap = {}
    for key in ("fire", "moment"):
        svc = hl_raw.get(key) if isinstance(hl_raw.get(key), dict) else {}
        def_svc = default_hl_cfg.get(key) if isinstance(default_hl_cfg, dict) and isinstance(default_hl_cfg.get(key), dict) else {}
        def_tiers = [
            [_safe_int_val(t.get("quantity"), 0), _safe_int_val(t.get("provider_cost"), 0)]
            for t in (def_svc.get("price_tiers") if isinstance(def_svc.get("price_tiers"), list) else [])
            if isinstance(t, dict)
        ]
        tiers = [
            [_safe_int_val(t.get("quantity"), 0), _safe_int_val(t.get("provider_cost"), 0)]
            for t in (svc.get("price_tiers") if isinstance(svc.get("price_tiers"), list) else [])
            if isinstance(t, dict)
        ]
        eff_mother = _resolve_hotlike_mother_cost(svc) or default_hl_mother.get(key, 0)
        # Treat untouched config_manager DEFAULT_CONFIG tiers identically to omitted tiers from app._DEFAULT_CONFIG
        norm_tiers = [] if (not tiers or (def_tiers and tiers == def_tiers)) else tiers
        hotlike_snap[key] = {
            "enabled": bool(svc.get("enabled", True)),
            "min_quantity": _safe_int_val(svc.get("min_quantity"), 2000),
            "markup_percent": _safe_int_val(svc.get("markup_percent"), 200),
            "mother_price_per_thousand": int(eff_mother),
            "sale_price_per_thousand": _safe_int_val(svc.get("sale_price_per_thousand"), 0),
            "tiers": norm_tiers,
        }

    # 7. Chung Sức packages
    cs_raw = cfg.get("chungsuc_packages") if isinstance(cfg.get("chungsuc_packages"), dict) else {}
    chungsuc_snap = {}
    for pk in sorted(cs_raw.keys()):
        pv = cs_raw.get(pk)
        if isinstance(pv, dict):
            chungsuc_snap[str(pk)] = {
                "price": _safe_int_val(pv.get("price"), 0),
                "enabled": bool(pv.get("enabled", True)),
                "active": bool(pv.get("active", True)),
                "turns": _safe_int_val(pv.get("turns"), 0),
                "packs": _safe_int_val(pv.get("packs") or pv.get("pack_count"), 0),
                "name": str(pv.get("name") or "").strip(),
            }

    # 8. Locket packages — normalize consistently when payment.packages is omitted by app._DEFAULT_CONFIG
    locket_raw = (
        cfg.get("locket_packages")
        or (cfg.get("payment") or {}).get("packages")
        or (cfg.get("payment") or {}).get("locket_packages")
        or {}
    )
    if not isinstance(locket_raw, dict) or not locket_raw:
        default_locket = ((_CM_DEFAULT_CONFIG.get("payment") or {}).get("packages") if isinstance(_CM_DEFAULT_CONFIG, dict) else None) or {
            "no_dns": {"name": "Không Giữ Gold (1 Lần)", "price": 10000},
            "with_dns": {"name": "Giữ Gold (Vĩnh Viễn)", "price": 30000},
        }
        locket_raw = {
            "no_dns": {
                "name": str((default_locket.get("no_dns") or {}).get("name") or "Không Giữ Gold (1 Lần)"),
                "price": _safe_int_val(cfg.get("locket_price_no_dns"), _safe_int_val((default_locket.get("no_dns") or {}).get("price"), 10000)),
            },
            "with_dns": {
                "name": str((default_locket.get("with_dns") or {}).get("name") or "Giữ Gold (Vĩnh Viễn)"),
                "price": _safe_int_val(cfg.get("locket_price_with_dns"), _safe_int_val((default_locket.get("with_dns") or {}).get("price"), 30000)),
            },
        }
    locket_snap = {}
    if isinstance(locket_raw, dict):
        for pk in sorted(locket_raw.keys()):
            pv = locket_raw.get(pk)
            if isinstance(pv, dict):
                locket_snap[str(pk)] = {
                    "price": _safe_int_val(pv.get("price"), 0),
                    "enabled": bool(pv.get("enabled", True)),
                    "active": bool(pv.get("active", True)),
                    "name": str(pv.get("name") or "").strip(),
                }

    # 9. Premium services
    prem_raw = (
        premium_services
        if isinstance(premium_services, dict)
        else _read_db_premium_services_snapshot(cfg.get("premium_services"))
    )
    prem_snap = {}
    if isinstance(prem_raw, dict):
        for sk in sorted(prem_raw.keys()):
            sv = prem_raw.get(sk)
            if not isinstance(sv, dict):
                continue
            pkgs_list = []
            raw_pkgs = sv.get("packages")
            if isinstance(raw_pkgs, dict):
                for pk in sorted(raw_pkgs.keys()):
                    pv = raw_pkgs.get(pk)
                    if isinstance(pv, dict):
                        pkgs_list.append({
                            "id": str(pk),
                            "price": _safe_int_val(pv.get("price"), 0),
                            "active": bool(pv.get("active", True)) and bool(pv.get("enabled", True)),
                            "name": str(pv.get("name") or "").strip(),
                        })
            elif isinstance(raw_pkgs, list):
                for pv in raw_pkgs:
                    if isinstance(pv, dict):
                        pkgs_list.append({
                            "id": str(pv.get("id") or pv.get("package_id") or "").strip(),
                            "price": _safe_int_val(pv.get("price"), 0),
                            "active": bool(pv.get("active", True)) and bool(pv.get("enabled", True)),
                            "name": str(pv.get("name") or "").strip(),
                        })
                pkgs_list.sort(key=lambda item: (item["id"], item["name"]))
            prem_snap[str(sk)] = {
                "enabled": bool(sv.get("enabled", True)) and bool(sv.get("active", True)),
                "name": str(sv.get("name") or "").strip(),
                "packages": pkgs_list,
            }

    # 10. TangTim global pricing controls (excluding secrets & volatile balance fields)
    tt_raw = cfg.get("tangtim") if isinstance(cfg.get("tangtim"), dict) else {}
    tangtim_snap = {
        "enabled": bool(tt_raw.get("enabled", True)),
        "margin_percent": round(_safe_float_val(tt_raw.get("margin_percent"), 50.0), 4),
        "usd_rate": round(_safe_float_val(tt_raw.get("usd_rate"), 25500.0), 4),
    }

    canonical_payload = {
        "services_enabled": canonical_enabled,
        "maintenance": maint_snap,
        "sale_campaign": sale_snap,
        "mxh_services": mxh_snap,
        "featured_packages": featured_snap,
        "hotlike_services": hotlike_snap,
        "chungsuc_packages": chungsuc_snap,
        "locket_packages": locket_snap,
        "premium_services": prem_snap,
        "tangtim": tangtim_snap,
    }
    serialized = json.dumps(canonical_payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()[:12]


def get_catalog_version(
    cfg=None,
    maintenance_state=None,
    services_enabled=None,
    premium_services=None,
) -> str:
    """Return the current 12-char SHA-256 hex catalog_version."""
    return compute_catalog_version(
        cfg=cfg,
        maintenance_state=maintenance_state,
        services_enabled=services_enabled,
        premium_services=premium_services,
    )


def _is_mxh_followhot_entry(svc: dict) -> bool:
    if not isinstance(svc, dict):
        return False
    if str(svc.get("service_code") or "").strip().upper() == "FOLLOWHOT":
        return True
    for k in ("id", "service_id", "service", "provider_service_id", "name"):
        if "FOLLOWHOT" in str(svc.get(k) or "").upper():
            return True
    return False


def _sync_tangtim_catalog_services(cfg: dict, timeout: float = PARTNER_CATALOG_SYNC_TIMEOUT) -> dict:
    """
    Reconcile live TangTim MXH services cleanly:
    - Timeout strictly <= 4.5s; on network/HTTP/JSON/empty error preserve existing catalog unchanged.
    - Updates min, max, real upstream cost (rate_usd_per_1k, base_price, cost_price).
    - Applies Admin margin_percent + Margin Guard (100% never sell at a loss; preserves Vietnamese display names).
    - Missing upstream server -> upstream_available=False (and active=False while keeping DB/config row).
    - Reappearing server -> upstream_available=True, strictly respecting admin_disabled=True.
    """
    from services.partner_http import (
        parse_tangtim_services_response,
        resolve_tangtim_credentials,
        safe_partner_request,
    )

    tt_cfg = cfg.get("tangtim") if isinstance(cfg.get("tangtim"), dict) else {}
    api_url, api_key = resolve_tangtim_credentials(cfg)
    if not api_key:
        return {"ok": False, "skipped": True, "reason": "missing_api_key", "changed": False}

    req_timeout = min(4.5, max(0.5, _safe_float_val(timeout, PARTNER_CATALOG_SYNC_TIMEOUT)))
    ok_req, res, raw_services, err_req = safe_partner_request(
        "POST",
        api_url,
        partner_name="MXH",
        read_only=True,
        secret_values=(api_key,),
        requests_mod=requests,
        http_fn=pooled_post,
        form_encoded=True,
        data={"key": api_key, "action": "services"},
        timeout=req_timeout,
    )
    if not ok_req:
        logger.warning("TangTim auto-sync error (preserving existing catalog): %s", err_req)
        return {"ok": False, "skipped": False, "changed": False, "error": str(err_req)[:180]}

    if getattr(res, "status_code", 0) != 200:
        return {
            "ok": False,
            "skipped": False,
            "changed": False,
            "error": f"TangTim HTTP {getattr(res, 'status_code', 'N/A')}",
        }

    ok_svcs, parsed_services, parse_svc_err = parse_tangtim_services_response(
        raw_services,
        secret_values=(api_key,),
    )
    if not ok_svcs or not parsed_services:
        logger.warning("TangTim auto-sync returned non-list/error/empty services (preserving existing catalog): %s", parse_svc_err)
        return {"ok": False, "skipped": False, "changed": False, "error": parse_svc_err or "empty_or_invalid_payload"}

    upstream_map = {}
    raw_type_present = set()
    if isinstance(raw_services, list):
        for raw_it in raw_services:
            if isinstance(raw_it, dict) and "type" in raw_it and raw_it.get("type"):
                raw_sid = raw_it.get("service") if raw_it.get("service") is not None else raw_it.get("service_id")
                sid_s = str(raw_sid or "").strip()
                if sid_s:
                    try:
                        sid_s = str(int(float(sid_s)))
                    except (TypeError, ValueError):
                        pass
                    raw_type_present.add(sid_s)

    for item in parsed_services:
        sid_norm = str(item.get("service") or "").strip()
        if sid_norm:
            upstream_map[sid_norm] = item

    if not upstream_map:
        return {"ok": False, "skipped": False, "changed": False, "error": "no_valid_upstream_services"}

    margin_percent = max(0.0, _safe_float_val(tt_cfg.get("margin_percent"), 50.0))
    usd_rate = max(1.0, _safe_float_val(tt_cfg.get("usd_rate"), 25500.0))
    mg_cfg = cfg.get("margin_guard") if isinstance(cfg.get("margin_guard"), dict) else {}
    mg_enabled = mg_cfg.get("enabled", True) is not False
    mg_min_pct = max(0.0, _safe_float_val(mg_cfg.get("min_margin_pct"), 20.0))
    mg_step = max(1, _safe_int_val(mg_cfg.get("round_step"), 500))

    target_lists = []
    if isinstance(cfg.get("services"), list):
        target_lists.append(cfg["services"])
    if isinstance(cfg.get("mxh_services"), list) and cfg["mxh_services"] is not cfg.get("services"):
        target_lists.append(cfg["mxh_services"])

    changed = False
    updated_count = 0
    unavailable_count = 0
    reappeared_count = 0
    margin_guard_raised = 0

    for svc_list in target_lists:
        for svc in svc_list:
            if not isinstance(svc, dict) or _is_mxh_followhot_entry(svc):
                continue

            raw_id = svc.get("service_id") if svc.get("service_id") is not None else (
                svc.get("service") if svc.get("service") is not None else svc.get("id")
            )
            sid_raw = str(raw_id or "").strip()
            if not sid_raw:
                continue
            try:
                sid_key = str(int(float(sid_raw)))
            except (TypeError, ValueError):
                # Non-numeric custom/local service id: skip upstream disappearance check
                continue

            # Strictly determine whether Admin manually disabled this service
            if "admin_disabled" in svc:
                is_admin_disabled = bool(svc.get("admin_disabled"))
            else:
                is_admin_disabled = bool(
                    svc.get("active", True) is False and svc.get("upstream_available", True) is not False
                )
                svc["admin_disabled"] = is_admin_disabled

            prev_upstream_avail = bool(svc.get("upstream_available", True))
            prev_active = bool(svc.get("active", True))
            upstream = upstream_map.get(sid_key)

            if upstream is None:
                # Server disappeared from upstream: keep entry, mark upstream_available=False & hide from storefront
                if prev_upstream_avail is not False or prev_active is not False:
                    svc["upstream_available"] = False
                    svc["active"] = False
                    changed = True
                    unavailable_count += 1
                else:
                    svc["upstream_available"] = False
                continue

            # Server is present on upstream
            svc_changed = False
            if prev_upstream_avail is False:
                svc["upstream_available"] = True
                svc_changed = True
                reappeared_count += 1
            else:
                svc["upstream_available"] = True

            # Respect admin_disabled=True strictly (NEVER re-enable a service Admin manually disabled!)
            if is_admin_disabled:
                if prev_active is not False:
                    svc["active"] = False
                    svc_changed = True
            else:
                if prev_upstream_avail is False and prev_active is False:
                    svc["active"] = True
                    svc_changed = True

            # Reconcile min / max
            old_min = _safe_int_val(svc.get("min") or svc.get("min_qty"), 0)
            old_raw_min = _safe_int_val(svc.get("raw_min"), old_min)
            old_max = _safe_int_val(svc.get("max") or svc.get("max_qty"), 0)

            up_min = _safe_int_val(upstream.get("min"), old_raw_min or old_min or 10)
            up_max = _safe_int_val(upstream.get("max"), old_max or 1000000)
            if up_min < 1:
                up_min = max(1, old_raw_min or old_min or 10)
            if up_max < up_min:
                up_max = max(up_min, old_max or up_min)

            cat_low = str(svc.get("category") or upstream.get("category") or "").lower()
            name_low = str(svc.get("name") or upstream.get("name") or "").lower()
            is_comment = (
                str(svc.get("action") or "").lower() == "comment"
                or "bình luận" in cat_low
                or "comment" in name_low
            )
            if is_comment or up_min >= 1000 or up_max < 1000:
                eff_min = up_min
            elif old_min > 0 and old_min < 1000 and old_min == old_raw_min:
                # Preserve direct raw-min tracking for services configured below 1000
                eff_min = up_min
            else:
                eff_min = 1000

            if eff_min != old_min:
                svc["min"] = eff_min
                svc_changed = True
            if up_min != old_raw_min:
                svc["raw_min"] = up_min
                svc_changed = True
            if up_max != old_max:
                svc["max"] = up_max
                svc_changed = True

            # Reconcile real upstream cost & apply Margin Guard (100% never sell at a loss)
            old_rate = _safe_float_val(svc.get("rate_usd_per_1k") or svc.get("rate"), 0.0)
            old_base = _safe_float_val(svc.get("base_price") or svc.get("cost_price"), 0.0)
            old_sell = _safe_float_val(svc.get("price_per_unit") or svc.get("unit_price"), 0.0)

            up_rate = _safe_float_val(upstream.get("rate"), old_rate)
            if up_rate > 0:
                new_base = round(up_rate * usd_rate / 1000.0, 4)
            else:
                new_base = old_base

            if new_base > 0:
                if abs(up_rate - old_rate) > 1e-6 and up_rate > 0:
                    svc["rate_usd_per_1k"] = up_rate
                    svc_changed = True
                if abs(new_base - old_base) > 1e-6 or svc.get("cost_price") != new_base:
                    if abs(new_base - old_base) > 1e-6:
                        svc_changed = True
                    svc["base_price"] = new_base
                    svc["cost_price"] = new_base

                margin_target = round(new_base * (1.0 + margin_percent / 100.0), 2)
                if margin_target <= 0:
                    margin_target = 0.01

                # Absolute loss-prevention floor (strictly above upstream cost)
                no_loss_floor = round(max(new_base * 1.01, new_base + 0.01), 2)

                # Apply Margin Guard floor (always auto_raise during live catalog sync so we never sell at a loss)
                guard_floor = no_loss_floor
                if mg_enabled:
                    cost_per_1k = max(1, int(math.ceil(new_base * 1000.0)))
                    probe_sale_1k = max(0, int(round(old_sell * 1000.0)))
                    guard_res = apply_margin_guard(
                        service_key=str(svc.get("name") or sid_key),
                        mother_cost_vnd=cost_per_1k,
                        current_sale_vnd=probe_sale_1k,
                        min_margin_pct=mg_min_pct,
                        action_mode="auto_raise",
                        round_step=mg_step,
                    )
                    if isinstance(guard_res, dict) and guard_res.get("triggered"):
                        guard_floor = max(
                            guard_floor,
                            round(max(0.01, _safe_float_val(guard_res.get("sale_price"), 0.0) / 1000.0), 2),
                        )

                if old_sell <= 0:
                    new_sell = max(margin_target, guard_floor, no_loss_floor)
                elif new_base > old_base + 1e-6:
                    # Upstream cost increased -> enforce Admin margin % and Margin Guard
                    new_sell = max(old_sell, margin_target, guard_floor, no_loss_floor)
                elif (
                    new_base < old_base - 1e-6
                    and old_base > 0
                    and abs(old_sell - round(old_base * (1.0 + margin_percent / 100.0), 2)) <= 0.05
                ):
                    # Upstream cost decreased on standard margin-priced service -> keep Admin margin %
                    new_sell = max(margin_target, guard_floor, no_loss_floor)
                else:
                    # Cost unchanged or manual custom price -> enforce Margin Guard & zero-loss floor
                    new_sell = max(old_sell, guard_floor, no_loss_floor)

                pricing = _format_clean_mxh_pricing_values(new_sell)
                if abs(pricing["price_per_unit"] - round(old_sell, 2)) > 1e-6 or _safe_int_val(svc.get("price_per_1k"), 0) != pricing["price_per_1k"]:
                    if pricing["price_per_unit"] > round(old_sell, 2) and (old_sell < guard_floor or old_sell <= new_base):
                        margin_guard_raised += 1
                    svc.update(pricing)
                    if "unit_price" in svc:
                        svc["unit_price"] = pricing["price_per_unit"]
                    svc_changed = True

            # Sync explicit upstream maintenance, refill, and type flags if provided
            if "is_maintenance" in upstream:
                up_maint = bool(upstream.get("is_maintenance"))
                if bool(svc.get("is_maintenance", False)) != up_maint:
                    svc["is_maintenance"] = up_maint
                    svc_changed = True
            if "refill" in upstream:
                up_refill = bool(upstream.get("refill"))
                if bool(svc.get("refill", False)) != up_refill:
                    svc["refill"] = up_refill
                    svc_changed = True
            if sid_key in raw_type_present:
                up_type = str(upstream.get("type") or "").strip()
                if up_type and svc.get("upstream_type") != up_type:
                    svc["upstream_type"] = up_type
                    svc_changed = True

            if svc_changed:
                changed = True
                updated_count += 1

    if changed:
        try:
            config_manager.save_config(cfg, sync_github=False)
        except Exception as exc:
            logger.warning("TangTim auto-sync save_config failed: %s", exc)

    return {
        "ok": True,
        "skipped": False,
        "changed": changed,
        "updated_count": updated_count,
        "unavailable_count": unavailable_count,
        "reappeared_count": reappeared_count,
        "margin_guard_raised": margin_guard_raised,
        "upstream_total": len(upstream_map),
    }


def _has_autonhanh_sync_config(cfg: dict) -> bool:
    an_cfg = cfg.get("autonhanh") if isinstance(cfg.get("autonhanh"), dict) else {}
    fire_url, moment_url = _resolve_hotlike_page_urls(an_cfg)
    if fire_url or moment_url:
        return True
    if str(an_cfg.get("api_token") or an_cfg.get("token") or DEFAULT_AUTONHANH_API_TOKEN or "").strip():
        return True
    if (
        str(an_cfg.get("username") or os.environ.get("AUTONHANH_USERNAME") or "").strip()
        and str(an_cfg.get("password") or os.environ.get("AUTONHANH_PASSWORD") or "").strip()
    ):
        return True
    if str(
        os.environ.get("AUTONHANH_COOKIE")
        or os.environ.get("AUTONHANH_WEB_COOKIE")
        or os.environ.get("MOTHER_SITE_COOKIE")
        or an_cfg.get("web_cookie")
        or ""
    ).strip():
        return True
    return False


def _sync_autonhanh_catalog_maintenance(cfg: dict, timeout: float = PARTNER_CATALOG_SYNC_TIMEOUT) -> dict:
    """
    Sync live AutoNhanh maintenance status for fire, moment, and chung_suc cleanly.
    Timeout strictly <= 4.5s; on any error preserves existing DB/config settings unchanged.
    """
    if not _has_autonhanh_sync_config(cfg):
        return {"ok": False, "skipped": True, "reason": "missing_credentials", "changed": False}

    req_timeout = min(4.5, max(0.5, _safe_float_val(timeout, PARTNER_CATALOG_SYNC_TIMEOUT)))
    try:
        before = models.get_hotlike_maintenance_state() or {}
    except Exception:
        before = {}

    before_sig = (
        bool(before.get("fire_maintenance", False)),
        bool(before.get("moment_maintenance", False)),
        bool(before.get("chung_suc_maintenance", False)),
        str(before.get("fire_status") or "UNKNOWN").upper(),
        str(before.get("moment_status") or "UNKNOWN").upper(),
        str(before.get("chung_suc_status") or "UNKNOWN").upper(),
    )

    ok_any = False
    errors = []

    try:
        fh_res = get_autonanh_service_status("FOLLOWHOT", force_refresh=True, timeout=req_timeout)
        if isinstance(fh_res, dict) and fh_res.get("status") != "unknown":
            ok_any = True
    except Exception as exc:
        errors.append(f"FOLLOWHOT: {str(exc)[:120]}")
        logger.debug("AutoNhanh FOLLOWHOT catalog sync skipped on error: %s", exc)

    # If page-scraping URLs handled fire/moment only, also sync CHUNGSUC when API credentials exist
    an_cfg = cfg.get("autonhanh") if isinstance(cfg.get("autonhanh"), dict) else {}
    fire_url, moment_url = _resolve_hotlike_page_urls(an_cfg)
    has_api_creds = bool(
        str(an_cfg.get("api_token") or an_cfg.get("token") or DEFAULT_AUTONHANH_API_TOKEN or "").strip()
        or (
            str(an_cfg.get("username") or os.environ.get("AUTONHANH_USERNAME") or "").strip()
            and str(an_cfg.get("password") or os.environ.get("AUTONHANH_PASSWORD") or "").strip()
        )
    )
    if (fire_url or moment_url) and has_api_creds:
        try:
            cs_res = get_autonanh_service_status("CHUNGSUC", force_refresh=True, timeout=req_timeout)
            if isinstance(cs_res, dict) and cs_res.get("status") != "unknown":
                ok_any = True
        except Exception as exc:
            errors.append(f"CHUNGSUC: {str(exc)[:120]}")
            logger.debug("AutoNhanh CHUNGSUC catalog sync skipped on error: %s", exc)

    try:
        after = models.get_hotlike_maintenance_state() or {}
    except Exception:
        after = before

    after_sig = (
        bool(after.get("fire_maintenance", False)),
        bool(after.get("moment_maintenance", False)),
        bool(after.get("chung_suc_maintenance", False)),
        str(after.get("fire_status") or "UNKNOWN").upper(),
        str(after.get("moment_status") or "UNKNOWN").upper(),
        str(after.get("chung_suc_status") or "UNKNOWN").upper(),
    )
    changed = after_sig != before_sig

    return {
        "ok": ok_any,
        "skipped": False,
        "changed": changed,
        "fire_maintenance": after_sig[0],
        "moment_maintenance": after_sig[1],
        "chung_suc_maintenance": after_sig[2],
        "errors": errors,
    }


def _db_try_acquire_catalog_sync_lease(max_age: float, force: bool, owner_id: str) -> tuple[bool, str, float]:
    """
    Check persisted DB last_sync_ts & distributed lease in `app_config` (`AppConfig`).
    Returns (acquired, reason, last_sync_unix).
    """
    now_unix = time.time()
    db = _new_independent_session()
    try:
        ts_row = db.get(models.AppConfig, _CATALOG_SYNC_LAST_TS_KEY)
        last_unix = 0.0
        if ts_row and ts_row.value:
            last_unix = _safe_float_val(str(ts_row.value).strip(), 0.0)

        if not force and last_unix > 0.0 and (now_unix - last_unix) < max_age:
            return False, "fresh", last_unix

        lease_row = db.get(models.AppConfig, _CATALOG_SYNC_LEASE_KEY)
        if not force and lease_row and lease_row.value:
            raw_lease = str(lease_row.value).strip()
            if ":" in raw_lease:
                lease_owner, lease_until_str = raw_lease.rsplit(":", 1)
                lease_until = _safe_float_val(lease_until_str, 0.0)
                if lease_until > now_unix and lease_owner != owner_id:
                    return False, "in_progress", last_unix

        lease_val = f"{owner_id}:{now_unix + _CATALOG_SYNC_LEASE_TTL_SECONDS:.3f}"
        if lease_row is None:
            db.add(models.AppConfig(key=_CATALOG_SYNC_LEASE_KEY, value=lease_val, updated_at=now_gmt7()))
        else:
            lease_row.value = lease_val
            lease_row.updated_at = now_gmt7()
        db.commit()
        return True, "acquired", last_unix
    except Exception as exc:
        try:
            db.rollback()
        except Exception:
            pass
        logger.debug("Catalog sync DB lease check fallback: %s", exc)
        return True, "acquired_fallback", _last_catalog_sync_unix
    finally:
        db.close()


def _db_finish_catalog_sync_lease(owner_id: str, stamp_unix: float | None, state_meta: dict | None = None) -> None:
    db = _new_independent_session()
    try:
        if stamp_unix is not None:
            ts_row = db.get(models.AppConfig, _CATALOG_SYNC_LAST_TS_KEY)
            ts_str = f"{float(stamp_unix):.3f}"
            if ts_row is None:
                db.add(models.AppConfig(key=_CATALOG_SYNC_LAST_TS_KEY, value=ts_str, updated_at=now_gmt7()))
            else:
                ts_row.value = ts_str
                ts_row.updated_at = now_gmt7()

        if isinstance(state_meta, dict):
            st_row = db.get(models.AppConfig, _CATALOG_SYNC_STATE_KEY)
            st_json = json.dumps(state_meta, ensure_ascii=False)
            if st_row is None:
                db.add(models.AppConfig(key=_CATALOG_SYNC_STATE_KEY, value=st_json, updated_at=now_gmt7()))
            else:
                st_row.value = st_json
                st_row.updated_at = now_gmt7()

        lease_row = db.get(models.AppConfig, _CATALOG_SYNC_LEASE_KEY)
        if lease_row is not None and str(lease_row.value or "").startswith(f"{owner_id}:"):
            lease_row.value = "0:0"
            lease_row.updated_at = now_gmt7()
        db.commit()
    except Exception as exc:
        try:
            db.rollback()
        except Exception:
            pass
        logger.debug("Catalog sync DB lease release warning: %s", exc)
    finally:
        db.close()


def reset_catalog_sync_state(clear_db: bool = False) -> None:
    """Reset in-memory (and optionally DB-persisted) catalog auto-sync timestamps/leases."""
    global _last_catalog_sync_mono, _last_catalog_sync_unix
    with _catalog_sync_lock:
        _last_catalog_sync_mono = 0.0
        _last_catalog_sync_unix = 0.0
        if clear_db:
            db = _new_independent_session()
            try:
                for key in (_CATALOG_SYNC_LAST_TS_KEY, _CATALOG_SYNC_LEASE_KEY, _CATALOG_SYNC_STATE_KEY):
                    row = db.get(models.AppConfig, key)
                    if row is not None:
                        db.delete(row)
                db.commit()
            except Exception:
                try:
                    db.rollback()
                except Exception:
                    pass
            finally:
                db.close()


def auto_sync_partner_catalog_if_stale(
    max_age_seconds: int = CATALOG_AUTO_SYNC_INTERVAL_SECONDS,
    force: bool = False,
) -> dict:
    """
    Serverless-safe live partner catalog reconciliation (TangTim MXH + AutoNhanh fire/moment/chung_suc).
    - Non-blocking atomic lock (`threading.Lock`) + DB `AppConfig` lease prevents concurrent duplicate syncs.
    - Persists last-sync timestamp in DB `AppConfig` + in-memory monotonic guard.
    - Strictly enforces partner HTTP timeout <= 4.5s and preserves catalog on any error.
    - Immediately calls `invalidate_catalog_cache()` whenever any price/min/max/availability/maintenance changes.
    """
    global _last_catalog_sync_mono, _last_catalog_sync_unix
    max_age = max(1.0, _safe_float_val(max_age_seconds, CATALOG_AUTO_SYNC_INTERVAL_SECONDS))

    if not _catalog_sync_lock.acquire(blocking=False):
        return {
            "ok": True,
            "ran": False,
            "skipped": True,
            "reason": "in_progress",
            "changed": False,
            "mxh": {"skipped": True, "reason": "in_progress", "changed": False},
            "autonhanh": {"skipped": True, "reason": "in_progress", "changed": False},
            "catalog_version": get_catalog_version(),
            "last_sync_ts": _last_catalog_sync_unix,
        }

    owner_id = uuid.uuid4().hex[:12]
    db_lease_acquired = False
    try:
        now_mono = time.monotonic()
        if not force and _last_catalog_sync_mono > 0.0 and (now_mono - _last_catalog_sync_mono) < max_age:
            return {
                "ok": True,
                "ran": False,
                "skipped": True,
                "reason": "fresh",
                "changed": False,
                "mxh": {"skipped": True, "reason": "fresh", "changed": False},
                "autonhanh": {"skipped": True, "reason": "fresh", "changed": False},
                "catalog_version": get_catalog_version(),
                "last_sync_ts": _last_catalog_sync_unix,
            }

        acquired, lease_reason, db_last_unix = _db_try_acquire_catalog_sync_lease(max_age, force, owner_id)
        if not acquired:
            if lease_reason == "fresh" and db_last_unix > 0.0:
                elapsed = max(0.0, time.time() - db_last_unix)
                _last_catalog_sync_mono = max(_last_catalog_sync_mono, now_mono - elapsed)
                _last_catalog_sync_unix = db_last_unix
            return {
                "ok": True,
                "ran": False,
                "skipped": True,
                "reason": lease_reason,
                "changed": False,
                "mxh": {"skipped": True, "reason": lease_reason, "changed": False},
                "autonhanh": {"skipped": True, "reason": lease_reason, "changed": False},
                "catalog_version": get_catalog_version(),
                "last_sync_ts": db_last_unix or _last_catalog_sync_unix,
            }
        db_lease_acquired = True

        try:
            cfg = config_manager.load_config() or {}
        except Exception:
            cfg = {}

        mxh_res = _sync_tangtim_catalog_services(cfg, timeout=PARTNER_CATALOG_SYNC_TIMEOUT)
        an_res = _sync_autonhanh_catalog_maintenance(cfg, timeout=PARTNER_CATALOG_SYNC_TIMEOUT)

        any_changed = bool(mxh_res.get("changed") or an_res.get("changed"))
        if any_changed:
            invalidate_catalog_cache()

        done_unix = time.time()
        done_mono = time.monotonic()
        # Only advance full cooldown when at least one partner succeeded or none were configured
        any_attempted = (not mxh_res.get("skipped")) or (not an_res.get("skipped"))
        any_succeeded = bool(mxh_res.get("ok")) or bool(an_res.get("ok"))
        all_failed_network = any_attempted and not any_succeeded
        stamp_unix = None if all_failed_network else done_unix
        if stamp_unix is not None:
            _last_catalog_sync_mono = done_mono
            _last_catalog_sync_unix = stamp_unix

        catalog_ver = get_catalog_version(cfg=cfg)
        _db_finish_catalog_sync_lease(
            owner_id=owner_id,
            stamp_unix=stamp_unix,
            state_meta={
                "last_run_at": now_gmt7().strftime("%Y-%m-%d %H:%M:%S"),
                "changed": any_changed,
                "catalog_version": catalog_ver,
                "mxh_ok": bool(mxh_res.get("ok")),
                "autonhanh_ok": bool(an_res.get("ok")),
            },
        )
        db_lease_acquired = False

        return {
            "ok": not all_failed_network,
            "ran": True,
            "skipped": False,
            "reason": "synced" if not all_failed_network else "partner_error",
            "changed": any_changed,
            "mxh": mxh_res,
            "autonhanh": an_res,
            "catalog_version": catalog_ver,
            "last_sync_ts": stamp_unix or db_last_unix or _last_catalog_sync_unix,
        }
    finally:
        if db_lease_acquired:
            _db_finish_catalog_sync_lease(owner_id=owner_id, stamp_unix=None)
        _catalog_sync_lock.release()
