"""Client chuẩn cho SMM Panel API v2 của tangtim.vn (POST form-urlencoded).

Actions: services, add, status (đơn / batch ≤100), balance, refill, refill_status.
Mọi request đi qua `mxh_partner_request` (header Chrome + Origin/Referer, fallback TLS, proxy).
`add` KHÔNG BAO GIỜ retry; các action chỉ đọc retry nhanh 1 lần.
API key lấy từ config Admin / env `TANGTIM_API_KEY`, không hardcode.
"""

from __future__ import annotations

import os
import re
import unicodedata
from typing import Any

from services.partner_http import (
    DEFAULT_MXH_API_URL,
    clean_secret_value,
    mxh_partner_request,
    normalize_mxh_api_url,
    redact_partner_secrets,
)

MAX_BATCH_STATUS_IDS = 100

# 6 trạng thái chuẩn của tangtim.vn -> trạng thái nội bộ
_STATUS_MAP = {
    "pending": "PENDING",
    "processing": "PROCESSING",
    "in progress": "PROCESSING",
    "completed": "COMPLETED",
    "partial": "PARTIAL",
    "canceled": "CANCELED",
    "cancelled": "CANCELED",
}


def map_partner_status(raw: Any) -> str:
    """Ánh xạ status của tangtim.vn sang trạng thái nội bộ; chỉ `Completed` -> COMPLETED."""
    key = " ".join(str(raw or "").replace("_", " ").strip().lower().split())
    return _STATUS_MAP.get(key, "UNKNOWN")


def parse_remains(raw: Any) -> int | None:
    """Parse `remains` (có thể âm như "-2" khi buff dư) và clamp về >= 0. None nếu không có."""
    if raw is None or str(raw).strip() == "":
        return None
    try:
        return max(0, int(float(str(raw).strip())))
    except (TypeError, ValueError):
        return None


def compute_progress(quantity: Any, remains: Any, internal_status: str = "") -> int:
    """% tiến độ hiển thị cho khách: clamp 0..100; 100 chỉ khi trạng thái COMPLETED."""
    try:
        qty = int(float(quantity or 0))
    except (TypeError, ValueError):
        qty = 0
    if str(internal_status).upper() == "COMPLETED":
        return 100
    rem = parse_remains(remains)
    if qty <= 0 or rem is None:
        return 0
    pct = int((qty - min(rem, qty)) * 100 / qty)
    return max(0, min(99, pct))


def normalize_status_info(info: Any, quantity: Any = 0) -> dict[str, Any]:
    """Chuẩn hóa `{charge, start_count, status, remains}` của một đơn."""
    if not isinstance(info, dict):
        return {"error": "Phản hồi trạng thái không hợp lệ"}
    if info.get("error"):
        return {"error": str(info.get("error"))}
    internal = map_partner_status(info.get("status"))
    remains = parse_remains(info.get("remains"))
    return {
        "charge": info.get("charge"),
        "start_count": info.get("start_count"),
        "partner_status": str(info.get("status") or ""),
        "status": internal,
        "remains": remains,
        "progress": compute_progress(quantity, remains, internal),
        "currency": info.get("currency"),
    }


def resolve_credentials(cfg: dict | None = None) -> tuple[str, str]:
    """Trả `(api_url, api_key)` đã chuẩn hóa từ config Admin / env."""
    tt = cfg.get("tangtim") if isinstance(cfg, dict) and isinstance(cfg.get("tangtim"), dict) else {}
    url = normalize_mxh_api_url(tt.get("api_url") or os.environ.get("TANGTIM_API_URL"), DEFAULT_MXH_API_URL)
    key = clean_secret_value(tt.get("api_key") or os.environ.get("TANGTIM_API_KEY") or "")
    return url, key


def _call(
    cfg: dict | None,
    payload: dict[str, Any],
    *,
    read_only: bool,
    requests_mod: Any = None,
    timeout: Any = (4, 8),
) -> dict[str, Any]:
    url, key = resolve_credentials(cfg)
    if not key:
        return {"ok": False, "data": None, "error": "Chưa cấu hình TangTim API Key"}
    res = mxh_partner_request(
        "POST",
        url,
        partner_name="MXH",
        read_only=read_only,
        max_retries=1 if read_only else 0,
        secret_values=(key,),
        requests_mod=requests_mod,
        form_encoded=True,
        data={"key": key, **payload},
        timeout=timeout,
    )
    err = redact_partner_secrets(res.get("error") or "", (key,))
    return {"ok": bool(res.get("ok")), "data": res.get("data"), "error": err, "raw": res}


def _api_error(data: Any) -> str:
    if isinstance(data, dict) and data.get("error"):
        return str(data["error"])
    return ""


def get_services(cfg: dict | None = None, **kw: Any) -> dict[str, Any]:
    r = _call(cfg, {"action": "services"}, read_only=True, **kw)
    if not r["ok"]:
        return {"ok": False, "services": [], "error": r["error"]}
    data = r["data"]
    if not isinstance(data, list):
        return {"ok": False, "services": [], "error": _api_error(data) or "Phản hồi services không hợp lệ"}
    out = []
    for s in data:
        if not isinstance(s, dict):
            continue
        out.append({k: s.get(k) for k in ("service", "name", "type", "category", "rate", "min", "max", "refill")})
    return {"ok": True, "services": out, "error": ""}


def add_order(service: Any, link: str, quantity: Any, cfg: dict | None = None, **kw: Any) -> dict[str, Any]:
    """Đẩy đơn: POST một lần duy nhất, KHÔNG retry."""
    payload = {"action": "add", "service": str(service), "link": str(link or "").strip(), "quantity": str(quantity)}
    r = _call(cfg, payload, read_only=False, **kw)
    if not r["ok"]:
        return {"ok": False, "order": None, "error": r["error"]}
    data = r["data"]
    err = _api_error(data)
    if err:
        return {"ok": False, "order": None, "error": err}
    oid = data.get("order") if isinstance(data, dict) else None
    if oid in (None, ""):
        return {"ok": False, "order": None, "error": "TangTim không trả mã đơn"}
    return {"ok": True, "order": str(oid), "error": ""}


def get_status(order_id: Any, cfg: dict | None = None, quantity: Any = 0, **kw: Any) -> dict[str, Any]:
    r = _call(cfg, {"action": "status", "order": str(order_id).strip()}, read_only=True, **kw)
    if not r["ok"]:
        return {"ok": False, "error": r["error"]}
    info = normalize_status_info(r["data"], quantity)
    if info.get("error"):
        return {"ok": False, "error": info["error"]}
    return {"ok": True, "error": "", **info}


def get_status_batch(order_ids: Any, cfg: dict | None = None, **kw: Any) -> dict[str, Any]:
    """Tối đa 100 ID/lần. Trả `{"ok", "orders": {id: info|{"error"}}}`."""
    ids = [str(i).strip() for i in (order_ids or []) if str(i).strip()]
    if not ids:
        return {"ok": True, "orders": {}, "error": ""}
    merged: dict[str, Any] = {}
    for i in range(0, len(ids), MAX_BATCH_STATUS_IDS):
        chunk = ids[i : i + MAX_BATCH_STATUS_IDS]
        r = _call(cfg, {"action": "status", "orders": ",".join(chunk)}, read_only=True, **kw)
        if not r["ok"]:
            return {"ok": False, "orders": merged, "error": r["error"]}
        data = r["data"]
        if not isinstance(data, dict):
            return {"ok": False, "orders": merged, "error": "Phản hồi status batch không hợp lệ"}
        for oid in chunk:
            item = data.get(oid)
            merged[oid] = normalize_status_info(item) if item is not None else {"error": "Không có dữ liệu"}
    return {"ok": True, "orders": merged, "error": ""}


def get_balance(cfg: dict | None = None, **kw: Any) -> dict[str, Any]:
    r = _call(cfg, {"action": "balance"}, read_only=True, **kw)
    if not r["ok"]:
        return {"ok": False, "error": r["error"]}
    data = r["data"]
    err = _api_error(data)
    if err or not isinstance(data, dict) or data.get("balance") is None:
        return {"ok": False, "error": err or "Không đọc được số dư"}
    try:
        bal = float(data["balance"])
    except (TypeError, ValueError):
        return {"ok": False, "error": "Số dư không hợp lệ"}
    return {"ok": True, "balance": bal, "currency": str(data.get("currency") or "VND").upper(), "error": ""}


def _refill_items(data: Any, key: str) -> list[dict[str, Any]]:
    """Chuẩn hóa mảng/đối tượng kết quả refill: giữ cả item `{"error": ...}`."""
    if isinstance(data, dict):
        data = [data]
    items = []
    for it in data if isinstance(data, list) else []:
        if not isinstance(it, dict):
            continue
        nested = it.get(key) if isinstance(it.get(key), dict) else (
            it.get("refill") if isinstance(it.get("refill"), dict) else (
                it.get("status") if isinstance(it.get("status"), dict) else None
            )
        )
        err_val = it.get("error") or (nested.get("error") if isinstance(nested, dict) else None)
        item_id = None if isinstance(it.get(key), dict) else it.get(key)
        if item_id is None and not isinstance(it.get("order"), dict):
            item_id = it.get("order")
        if err_val:
            items.append({"ok": False, "id": item_id, "error": str(err_val)})
        else:
            items.append({"ok": True, "id": item_id, **it})
    return items


def request_refill(order_ids: Any, cfg: dict | None = None, **kw: Any) -> dict[str, Any]:
    ids = [order_ids] if isinstance(order_ids, (str, int)) else list(order_ids or [])
    ids = [str(i).strip() for i in ids if str(i).strip()]
    field = {"order": ids[0]} if len(ids) == 1 else {"orders": ",".join(ids)}
    r = _call(cfg, {"action": "refill", **field}, read_only=False, **kw)
    if not r["ok"]:
        return {"ok": False, "items": [], "error": r["error"]}
    err = _api_error(r["data"])
    if err:
        return {"ok": False, "items": [], "error": err}
    data = r["data"]
    if isinstance(data, dict) and "refill" in data:
        return {"ok": True, "items": [{"ok": True, "id": ids[0] if ids else None, "refill": data["refill"]}], "error": ""}
    return {"ok": True, "items": _refill_items(data, "order"), "error": ""}


def get_refill_status(refill_ids: Any, cfg: dict | None = None, **kw: Any) -> dict[str, Any]:
    ids = [refill_ids] if isinstance(refill_ids, (str, int)) else list(refill_ids or [])
    ids = [str(i).strip() for i in ids if str(i).strip()]
    field = {"refill": ids[0]} if len(ids) == 1 else {"refills": ",".join(ids)}
    r = _call(cfg, {"action": "refill_status", **field}, read_only=True, **kw)
    if not r["ok"]:
        return {"ok": False, "items": [], "error": r["error"]}
    data = r["data"]
    if isinstance(data, dict) and "status" in data and not data.get("error"):
        return {"ok": True, "items": [{"ok": True, "id": ids[0] if ids else None, "status": data["status"]}], "error": ""}
    err = _api_error(data)
    if err:
        return {"ok": False, "items": [], "error": err}
    return {"ok": True, "items": _refill_items(data, "refill"), "error": ""}


def parse_positive_tangtim_service_id(raw_val: Any) -> int | None:
    """Parse strictly positive integer service ID for tangtim.vn (rejects slugs like 'S7', bools, <=0)."""
    if raw_val is None or isinstance(raw_val, bool):
        return None
    if isinstance(raw_val, int):
        return raw_val if raw_val > 0 else None
    s = str(raw_val).strip()
    if not s or not s.isdigit():
        return None
    val = int(s)
    return val if val > 0 else None


def _extract_extra_dict(source: dict) -> dict:
    raw_extra = source.get("extra_data")
    if isinstance(raw_extra, dict):
        return raw_extra
    if isinstance(raw_extra, str) and raw_extra.strip():
        try:
            import json
            parsed = json.loads(raw_extra)
            if isinstance(parsed, dict):
                return parsed
        except Exception:
            pass
    return {}


def resolve_tangtim_service_id(source: Any, cfg: dict | None = None) -> int | None:
    """Resolve the numeric tangtim.vn `service` ID from an order, service dict, or catalog fallback."""
    if source is None:
        return None
    if not isinstance(source, dict):
        return parse_positive_tangtim_service_id(source)

    extra = _extract_extra_dict(source)
    # 1. Explicit partner/override IDs take top priority (so 'S7' package_id never overrides a mapped numeric ID)
    for container in (source, extra):
        for key in ("override_service_id", "tangtim_service_id", "provider_service_id", "partner_service_id"):
            parsed = parse_positive_tangtim_service_id(container.get(key))
            if parsed is not None:
                return parsed

    # 2. Direct service/package IDs on the item/order
    for container in (source, extra):
        for key in ("service", "service_id", "id", "package_id"):
            parsed = parse_positive_tangtim_service_id(container.get(key))
            if parsed is not None:
                return parsed

    # 3. Catalog lookup when order carries an internal slug/code (e.g. 'S7', 'mxh-1')
    if isinstance(cfg, dict):
        lookup_keys = {
            str(v).strip()
            for v in (
                source.get("package_id"),
                source.get("service_id"),
                source.get("id"),
                extra.get("package_id"),
                extra.get("service_id"),
            )
            if v is not None and str(v).strip()
        }
        if lookup_keys:
            for list_key in ("services", "featured_packages", "mxh_services"):
                raw_list = cfg.get(list_key)
                if not isinstance(raw_list, list):
                    continue
                for item in raw_list:
                    if not isinstance(item, dict):
                        continue
                    item_ids = {
                        str(item.get(k)).strip()
                        for k in ("service_id", "id", "service", "package_id")
                        if item.get(k) is not None and str(item.get(k)).strip()
                    }
                    if item_ids & lookup_keys:
                        for k in ("tangtim_service_id", "provider_service_id", "partner_service_id", "service", "service_id", "id"):
                            parsed = parse_positive_tangtim_service_id(item.get(k))
                            if parsed is not None:
                                return parsed
    return None


def mxh_catalog_service_id(row: Any) -> str:
    """Public order key (distinct from an optional merchandising/featured card ID)."""
    if not isinstance(row, dict):
        return ""
    value = row.get("service_id") or row.get("service")
    return str(value).strip() if value is not None else ""


def canonical_mxh_services_by_id(cfg: dict | None) -> dict[str, dict]:
    """One source of truth for sale: services first, then distinct featured-only rows.

    Index before filtering so a disabled canonical row is never resurrected by a
    stale featured duplicate. Never change saved prices, bounds, or provider IDs.
    """
    rows: dict[str, dict] = {}
    if not isinstance(cfg, dict):
        return rows
    for key in ("services", "featured_packages"):
        source = cfg.get(key)
        if not isinstance(source, list):
            continue
        for row in source:
            sid = mxh_catalog_service_id(row)
            if sid:
                rows.setdefault(sid, row)
    return rows


def has_synced_tangtim_catalog(cfg: dict | None) -> bool:
    """True when config contains at least one synced numeric TangTim service."""
    if not isinstance(cfg, dict):
        return False
    for list_key in ("services", "mxh_services"):
        raw_list = cfg.get(list_key)
        if not isinstance(raw_list, list):
            continue
        for item in raw_list:
            if not isinstance(item, dict):
                continue
            if resolve_tangtim_service_id(item) is not None:
                return True
    return False


# The upstream explicitly labels these servers "Test cấm dùng". Never offer
# them for sale, even if an admin overrides their display name or activation.
MXH_TEST_SERVICE_IDS = frozenset({21277, 297527, 297710})
MXH_TEST_SERVICE_REASON = "Máy chủ thử nghiệm — không được mở bán."


def is_mxh_test_service(item: Any, cfg: dict | None = None) -> bool:
    if not isinstance(item, dict):
        return False
    if item.get("is_test") is True:
        return True
    if any(parse_positive_tangtim_service_id(item.get(k)) in MXH_TEST_SERVICE_IDS
           for k in ("service", "service_id", "id", "package_id", "tangtim_service_id",
                     "provider_service_id", "partner_service_id", "override_service_id")):
        return True
    if resolve_tangtim_service_id(item, cfg=cfg) in MXH_TEST_SERVICE_IDS:
        return True
    for key in ("name", "custom_name"):
        raw = str(item.get(key) or "").casefold().replace("đ", "d")
        folded = "".join(c for c in unicodedata.normalize("NFKD", raw)
                         if not unicodedata.combining(c))
        if re.search(r"\btest\s+cam\s+dung\b", re.sub(r"[\W_]+", " ", folded)):
            return True
    return False


def lock_mxh_test_service(item: Any, cfg: dict | None = None) -> bool:
    """Keep a test row available for admin inspection, but impossible to sell."""
    if not is_mxh_test_service(item, cfg=cfg):
        return False
    item.update(is_test=True, active=False, admin_disabled=True, is_maintenance=True,
                maintenance_reason=MXH_TEST_SERVICE_REASON)
    return True


def enforce_mxh_test_catalog_lock(cfg: Any) -> None:
    """Enforce on config reads/saves; this function never persists anything itself."""
    if not isinstance(cfg, dict):
        return
    lists = [cfg.get(key) for key in ("services", "featured_packages", "mxh_services")]
    tangtim = cfg.get("tangtim")
    if isinstance(tangtim, dict):
        lists.append(tangtim.get("services"))
    for rows in lists:
        if isinstance(rows, list):
            for row in rows:
                lock_mxh_test_service(row, cfg=cfg)


def is_mxh_service_tangtim_ready(service_item: Any, cfg: dict | None = None) -> bool:
    """Validate that a catalog item is mapped to a valid TangTim numeric ID when TangTim catalog is active."""
    if not isinstance(service_item, dict) or is_mxh_test_service(service_item, cfg=cfg):
        return False
    if service_item.get("upstream_available", True) is False:
        return False
    explicit_keys = ("tangtim_service_id", "provider_service_id", "partner_service_id")
    if any(k in service_item for k in explicit_keys):
        return any(parse_positive_tangtim_service_id(service_item.get(k)) is not None for k in explicit_keys)
    if has_synced_tangtim_catalog(cfg):
        return resolve_tangtim_service_id(service_item, cfg=cfg) is not None
    return True
