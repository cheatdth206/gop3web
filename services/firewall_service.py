# -*- coding: utf-8 -*-
"""
Firewall Service — Chặn spam/abuse theo IP/CIDR, SĐT Zalo hoặc Target (UID/Username/Link).
Có RAM cache 15 giây thread-safe, tự bỏ qua rule tắt hoặc hết hạn, và invalidate tức thì khi CRUD.
"""

import ipaddress
import re
import threading
import time
from datetime import timedelta

import models

VALID_RULE_TYPES = frozenset({"ip", "phone", "target"})
FIREWALL_CACHE_TTL_SECONDS = 15.0

_FIREWALL_CACHE_LOCK = threading.Lock()
_FIREWALL_CACHE = {
    "loaded_at": 0.0,
    "engine_id": None,
    "rules": [],
}

_DEFAULT_BLOCK_REASON = (
    "Yêu cầu của bạn tạm thời bị hạn chế bởi hệ thống bảo vệ chống spam. "
    "Vui lòng liên hệ hỗ trợ nếu cần kiểm tra."
)


def invalidate_firewall_cache() -> None:
    """Clear the in-memory 15s firewall rules cache immediately (thread-safe)."""
    with _FIREWALL_CACHE_LOCK:
        _FIREWALL_CACHE["loaded_at"] = 0.0
        _FIREWALL_CACHE["engine_id"] = None
        _FIREWALL_CACHE["rules"] = []


def normalize_rule_type(raw_type: str) -> str:
    """Validate and normalize rule_type into 'ip' | 'phone' | 'target' (or '' if invalid)."""
    rt = str(raw_type or "").strip().lower()
    if rt in VALID_RULE_TYPES:
        return rt
    return ""


def normalize_firewall_value(rule_type: str, raw_value: str) -> str:
    """
    Normalize a firewall value by rule_type:
    - ip: strip/lowercase, normalize IPv4/IPv6/CIDR (unwrap IPv4-mapped IPv6).
    - phone: normalize to standard 10-digit Vietnamese phone '0...' when applicable.
    - target: strip/lowercase, remove '@', 'http(s)://', 'www.' and trailing slashes.
    """
    rt = normalize_rule_type(rule_type)
    raw = str(raw_value or "").strip()
    if not rt or not raw:
        return ""

    if rt == "ip":
        val = raw.lower()
        if "/" in val:
            try:
                return str(ipaddress.ip_network(val, strict=False)).lower()
            except ValueError:
                return val[:255]
        try:
            addr = ipaddress.ip_address(val)
            if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped:
                addr = addr.ipv4_mapped
            return str(addr).lower()
        except ValueError:
            return val[:255]

    if rt == "phone":
        digits = re.sub(r"\D+", "", raw)
        if not digits:
            return ""
        if digits.startswith("0084") and len(digits) == 13:
            digits = "0" + digits[4:]
        elif digits.startswith("84") and len(digits) == 11:
            digits = "0" + digits[2:]
        elif len(digits) == 9 and digits[0] in ("3", "5", "7", "8", "9"):
            digits = "0" + digits
        return digits[:32]

    # target: strip/lowercase, drop https://, http://, www., leading @, trailing /
    val = raw.lower()
    while True:
        prev = val
        val = re.sub(r"^https?://", "", val)
        val = re.sub(r"^www\.", "", val)
        val = val.lstrip("@")
        val = val.strip()
        if val == prev:
            break
    val = val.rstrip("/").strip()
    return val[:255]


def _resolve_bind_id(db) -> int:
    if db is not None:
        try:
            bind = db.get_bind()
            if bind is not None:
                return id(bind)
        except Exception:
            pass
    return id(models.engine)


def _load_active_rules_cached(db=None) -> list[dict]:
    """Return cached active FirewallRule entries (15s TTL, keyed by DB engine identity)."""
    now_mono = time.monotonic()
    bind_id = _resolve_bind_id(db)

    with _FIREWALL_CACHE_LOCK:
        if (
            _FIREWALL_CACHE["engine_id"] == bind_id
            and (now_mono - _FIREWALL_CACHE["loaded_at"]) < FIREWALL_CACHE_TTL_SECONDS
        ):
            return list(_FIREWALL_CACHE["rules"])

    own_db = db is None
    sess = models.SessionLocal() if own_db else db
    loaded: list[dict] = []
    try:
        rows = (
            sess.query(models.FirewallRule)
            .filter(models.FirewallRule.is_active == True)  # noqa: E712
            .order_by(models.FirewallRule.id.desc())
            .all()
        )
        for row in rows:
            rt = normalize_rule_type(row.rule_type)
            norm_val = normalize_firewall_value(rt, row.value) if rt else ""
            if not rt or not norm_val:
                continue
            exp_dt = models._parse_dt_vn(row.expires_at)
            ip_net = None
            if rt == "ip" and "/" in norm_val:
                try:
                    ip_net = ipaddress.ip_network(norm_val, strict=False)
                except ValueError:
                    ip_net = None
            loaded.append({
                "id": row.id,
                "rule_type": rt,
                "value": norm_val,
                "reason": str(row.reason or "").strip(),
                "expires_at_dt": exp_dt,
                "ip_network": ip_net,
                "dict": row.to_dict(),
            })
    except Exception:
        try:
            sess.rollback()
        except Exception:
            pass
        raise
    finally:
        if own_db:
            sess.close()

    with _FIREWALL_CACHE_LOCK:
        _FIREWALL_CACHE["loaded_at"] = time.monotonic()
        _FIREWALL_CACHE["engine_id"] = bind_id
        _FIREWALL_CACHE["rules"] = loaded
    return list(loaded)


def _ip_matches_rule(norm_ip: str, parsed_ip, rule_entry: dict) -> bool:
    if not norm_ip:
        return False
    r_val = rule_entry["value"]
    if norm_ip == r_val:
        return True
    ip_net = rule_entry.get("ip_network")
    if ip_net is not None and parsed_ip is not None:
        try:
            return parsed_ip in ip_net
        except TypeError:
            return False
    return False


def _target_matches_rule(norm_target: str, target_no_query: str, rule_entry: dict) -> bool:
    if not norm_target:
        return False
    r_val = rule_entry["value"]
    if norm_target == r_val:
        return True
    if target_no_query and target_no_query == r_val:
        return True
    return False


def check_firewall_block(
    ip: str = "",
    phone: str = "",
    target: str = "",
    db=None,
) -> tuple[bool, str, dict | None]:
    """
    Check whether an incoming request's ip, phone, or target is blocked by an active,
    non-expired FirewallRule (backed by a 15s thread-safe RAM cache).

    Returns:
        (True, reason_msg, matched_rule_dict) if blocked
        (False, "", None) if allowed
    """
    norm_ip = normalize_firewall_value("ip", ip) if ip else ""
    norm_phone = normalize_firewall_value("phone", phone) if phone else ""
    norm_target = normalize_firewall_value("target", target) if target else ""
    if not (norm_ip or norm_phone or norm_target):
        return False, "", None

    parsed_ip = None
    if norm_ip and "/" not in norm_ip:
        try:
            parsed_ip = ipaddress.ip_address(norm_ip)
        except ValueError:
            parsed_ip = None

    target_no_query = ""
    if norm_target and ("?" in norm_target or "#" in norm_target):
        target_no_query = re.split(r"[?#]", norm_target, maxsplit=1)[0].rstrip("/").strip()

    rules = _load_active_rules_cached(db=db)
    if not rules:
        return False, "", None

    now_dt = models.now_gmt7()
    for entry in rules:
        exp_dt = entry.get("expires_at_dt")
        if exp_dt is not None and exp_dt <= now_dt:
            continue

        rt = entry["rule_type"]
        matched = False
        if rt == "ip" and norm_ip:
            matched = _ip_matches_rule(norm_ip, parsed_ip, entry)
        elif rt == "phone" and norm_phone:
            matched = norm_phone == entry["value"]
        elif rt == "target" and norm_target:
            matched = _target_matches_rule(norm_target, target_no_query, entry)

        if matched:
            rule_dict = dict(entry["dict"])
            rule_dict["is_expired"] = False
            reason_msg = entry["reason"] or _DEFAULT_BLOCK_REASON
            return True, reason_msg, rule_dict

    return False, "", None


def add_firewall_rule(
    rule_type: str,
    value: str,
    reason: str = "",
    duration_hours=None,
    db=None,
) -> dict:
    """
    Add or upsert a FirewallRule by normalized (rule_type, value).
    - duration_hours = 24 -> expires in 24 hours
    - duration_hours = None or 0 -> permanent (expires_at = None)
    Invalidates the RAM cache after commit.
    """
    rt = normalize_rule_type(rule_type)
    if not rt:
        raise ValueError("Loại quy tắc không hợp lệ (chỉ chấp nhận: ip, phone, target).")

    norm_val = normalize_firewall_value(rt, value)
    if not norm_val:
        raise ValueError("Vui lòng nhập giá trị cần chặn hợp lệ.")

    clean_reason = str(reason or "").strip()[:500]
    expires_at = None
    if duration_hours is not None and str(duration_hours).strip() != "":
        try:
            hrs = float(duration_hours)
        except (TypeError, ValueError) as exc:
            raise ValueError("Thời hạn chặn (duration_hours) phải là số hợp lệ.") from exc
        if hrs < 0:
            raise ValueError("Thời hạn chặn không được nhỏ hơn 0.")
        if hrs > 0:
            hrs = min(hrs, 87600.0)
            expires_at = models.now_gmt7() + timedelta(hours=hrs)

    own_db = db is None
    sess = models.SessionLocal() if own_db else db
    try:
        existing = (
            sess.query(models.FirewallRule)
            .filter(
                models.FirewallRule.rule_type == rt,
                models.FirewallRule.value == norm_val,
            )
            .first()
        )
        if existing is not None:
            existing.reason = clean_reason or existing.reason or ""
            existing.expires_at = expires_at
            existing.is_active = True
            existing.created_at = models.now_gmt7()
            rule = existing
        else:
            rule = models.FirewallRule(
                rule_type=rt,
                value=norm_val,
                reason=clean_reason,
                expires_at=expires_at,
                is_active=True,
                created_at=models.now_gmt7(),
            )
            sess.add(rule)

        sess.commit()
        sess.refresh(rule)
        result = rule.to_dict()
        invalidate_firewall_cache()
        return result
    except Exception:
        sess.rollback()
        raise
    finally:
        if own_db:
            sess.close()


def list_firewall_rules(
    rule_type: str = "",
    status: str = "all",
    q: str = "",
    db=None,
) -> dict:
    """List FirewallRule records with optional filtering and summary counters."""
    rt_filter = normalize_rule_type(rule_type) if str(rule_type or "").strip().lower() not in ("", "all") else ""
    st_filter = str(status or "all").strip().lower()
    if st_filter not in ("all", "active", "expired", "inactive"):
        st_filter = "all"
    q_clean = str(q or "").strip().lower()

    own_db = db is None
    sess = models.SessionLocal() if own_db else db
    try:
        rows = (
            sess.query(models.FirewallRule)
            .order_by(models.FirewallRule.id.desc())
            .all()
        )
        all_dicts = [r.to_dict() for r in rows]
    except Exception:
        try:
            sess.rollback()
        except Exception:
            pass
        raise
    finally:
        if own_db:
            sess.close()

    by_type = {"ip": 0, "phone": 0, "target": 0}
    active_count = 0
    permanent_count = 0
    temp_24h_count = 0
    expired_count = 0
    inactive_count = 0

    for item in all_dicts:
        rt = item.get("rule_type", "")
        if rt in by_type:
            by_type[rt] += 1
        is_act = bool(item.get("is_active"))
        is_exp = bool(item.get("is_expired"))
        is_perm = bool(item.get("is_permanent"))
        if not is_act:
            inactive_count += 1
        elif is_exp:
            expired_count += 1
        else:
            active_count += 1
            if is_perm:
                permanent_count += 1
            else:
                temp_24h_count += 1

    filtered = []
    for item in all_dicts:
        if rt_filter and item.get("rule_type") != rt_filter:
            continue
        is_act = bool(item.get("is_active"))
        is_exp = bool(item.get("is_expired"))
        if st_filter == "active" and not (is_act and not is_exp):
            continue
        elif st_filter == "expired" and not is_exp:
            continue
        elif st_filter == "inactive" and is_act:
            continue
        if q_clean:
            haystack = f"{item.get('value', '')} {item.get('reason', '')} {item.get('rule_type', '')}".lower()
            if q_clean not in haystack:
                continue
        filtered.append(item)

    return {
        "rules": filtered,
        "counts": {
            "total": len(all_dicts),
            "active": active_count,
            "permanent": permanent_count,
            "temp_24h": temp_24h_count,
            "expired": expired_count,
            "inactive": inactive_count,
            "by_type": by_type,
        },
    }


def toggle_firewall_rule(rule_id: int, db=None) -> dict | None:
    """Toggle a FirewallRule's is_active flag and invalidate cache."""
    own_db = db is None
    sess = models.SessionLocal() if own_db else db
    try:
        rule = sess.query(models.FirewallRule).filter(models.FirewallRule.id == int(rule_id)).first()
        if rule is None:
            return None
        rule.is_active = not bool(rule.is_active)
        sess.commit()
        sess.refresh(rule)
        result = rule.to_dict()
        invalidate_firewall_cache()
        return result
    except Exception:
        sess.rollback()
        raise
    finally:
        if own_db:
            sess.close()


def delete_firewall_rule(rule_id: int, db=None) -> bool:
    """Delete a FirewallRule by ID and invalidate cache."""
    own_db = db is None
    sess = models.SessionLocal() if own_db else db
    try:
        rule = sess.query(models.FirewallRule).filter(models.FirewallRule.id == int(rule_id)).first()
        if rule is None:
            return False
        sess.delete(rule)
        sess.commit()
        invalidate_firewall_cache()
        return True
    except Exception:
        sess.rollback()
        raise
    finally:
        if own_db:
            sess.close()
