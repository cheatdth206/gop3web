import os
import sys
import json
import base64
import hmac
import time
import re
from datetime import datetime
import logging

from validation import redact_config_secrets_for_backup

logger = logging.getLogger(__name__)


def _parse_and_load_env_path(target):
    if not target or not os.path.isfile(target):
        return False
    try:
        with open(target, "r", encoding="utf-8-sig") as f:
            for raw_line in f:
                line = raw_line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                if line.startswith("export "):
                    line = line[7:].strip()
                key, val = line.split("=", 1)
                key = key.strip()
                if not key or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", key):
                    continue
                val = val.strip()
                if len(val) >= 2 and val[0] == val[-1] and val[0] in ('"', "'"):
                    val = val[1:-1]
                os.environ.setdefault(key, val)
        return True
    except OSError as exc:
        logger.debug("[load_local_env_file] Could not read %s: %s", target, exc)
        return False


def load_local_env_file(env_path=None):
    """Load KEY=VALUE pairs from local .env.local and .env using pure stdlib when not on Vercel.

    Precedence: pre-set os.environ > .env.local > .env (never overrides pre-set env vars).
    """
    if os.getenv("VERCEL") == "1":
        return False
    if env_path is not None:
        return _parse_and_load_env_path(env_path)
    base_dir = os.path.dirname(os.path.abspath(__file__))
    loaded_local = _parse_and_load_env_path(os.path.join(base_dir, ".env.local"))
    loaded_env = _parse_and_load_env_path(os.path.join(base_dir, ".env"))
    return bool(loaded_local or loaded_env)


load_local_env_file()

_PG_CONFIG_ENGINE = None
_PG_CONFIG_URL = None
_PG_CONFIG_TABLE_ENSURED = False


def _get_pg_config_engine():
    global _PG_CONFIG_ENGINE, _PG_CONFIG_URL, _PG_CONFIG_TABLE_ENSURED
    raw_url = (os.environ.get("DATABASE_URL") or "").strip()
    if not raw_url:
        return None
    if raw_url.startswith("postgres://"):
        raw_url = "postgresql+pg8000://" + raw_url[len("postgres://"):]
    elif raw_url.startswith("postgresql+psycopg2://"):
        raw_url = "postgresql+pg8000://" + raw_url[len("postgresql+psycopg2://"):]
    elif raw_url.startswith("postgresql+psycopg://"):
        raw_url = "postgresql+pg8000://" + raw_url[len("postgresql+psycopg://"):]
    elif raw_url.startswith("postgresql://"):
        raw_url = "postgresql+pg8000://" + raw_url[len("postgresql://"):]
    if not raw_url.startswith(("postgresql://", "postgresql+")):
        return None
    models_mod = sys.modules.get("models")
    if (
        models_mod is not None
        and getattr(models_mod, "DATABASE_URL", None) == raw_url
        and getattr(models_mod, "engine", None) is not None
    ):
        return models_mod.engine
    if _PG_CONFIG_ENGINE is None or _PG_CONFIG_URL != raw_url:
        try:
            import ssl as _ssl
            from sqlalchemy import create_engine, event
            from sqlalchemy.engine import make_url
            from sqlalchemy.pool import NullPool

            db_url = make_url(raw_url)
            query = dict(db_url.query)
            sslmode = str(query.pop("sslmode", "") or "").lower()
            query.pop("channel_binding", None)
            db_url = db_url.set(query=query)
            connect_args = {}
            if sslmode in ("require", "verify-ca", "verify-full"):
                connect_args["ssl_context"] = _ssl.create_default_context()
            if _PG_CONFIG_ENGINE is not None:
                try:
                    _PG_CONFIG_ENGINE.dispose()
                except Exception:
                    pass
            _PG_CONFIG_ENGINE = create_engine(
                db_url,
                poolclass=NullPool,
                connect_args=connect_args,
            )

            @event.listens_for(_PG_CONFIG_ENGINE, "connect")
            def _on_cfg_pg_connect(dbapi_conn, _rec):
                orig_close = getattr(dbapi_conn, "close", None)
                if not callable(orig_close) or getattr(orig_close, "_dth_safe_close", False):
                    return

                def _safe_close(*args, **kwargs):
                    try:
                        return orig_close(*args, **kwargs)
                    except Exception as close_exc:
                        if isinstance(close_exc, (TimeoutError, OSError, BrokenPipeError)) or close_exc.__class__.__name__ in (
                            "InterfaceError",
                            "OperationalError",
                            "DatabaseError",
                            "TimeoutError",
                        ):
                            return None
                        raise

                _safe_close._dth_safe_close = True
                try:
                    setattr(dbapi_conn, "close", _safe_close)
                except Exception:
                    pass
            _PG_CONFIG_URL = raw_url
            _PG_CONFIG_TABLE_ENSURED = False
        except Exception as exc:
            logger.warning("[ConfigManager] Cannot initialize PostgreSQL engine: %s", exc)
            return None
    return _PG_CONFIG_ENGINE


def _ensure_pg_portal_config_table(engine) -> None:
    """Create `dth_portal_config` in its own transaction so concurrent DDL races never poison caller tx (PG 25P02)."""
    global _PG_CONFIG_TABLE_ENSURED
    if _PG_CONFIG_TABLE_ENSURED:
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
        logger.debug("[ConfigManager] dth_portal_config DDL notice: %s", exc)
    _PG_CONFIG_TABLE_ENSURED = True


def _load_portal_config_from_db():
    engine = _get_pg_config_engine()
    if engine is None:
        return None
    try:
        from sqlalchemy import text
        _ensure_pg_portal_config_table(engine)
        with engine.begin() as conn:
            row = conn.execute(
                text("SELECT config_json FROM dth_portal_config WHERE config_key = :key"),
                {"key": "site"},
            ).first()
        if row and row[0]:
            parsed = json.loads(row[0])
            return parsed if isinstance(parsed, dict) else None
    except Exception as exc:
        logger.warning("[ConfigManager] PostgreSQL load error: %s", exc)
    return None


def _save_portal_config_to_db(cfg: dict) -> bool:
    engine = _get_pg_config_engine()
    if engine is None or not isinstance(cfg, dict):
        return False
    try:
        from sqlalchemy import text
        _ensure_pg_portal_config_table(engine)
        with engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO dth_portal_config (config_key, config_json) "
                    "VALUES (:key, :value) "
                    "ON CONFLICT (config_key) DO UPDATE SET "
                    "config_json = EXCLUDED.config_json, updated_at = NOW()"
                ),
                {"key": "site", "value": json.dumps(cfg, ensure_ascii=False)},
            )
        return True
    except Exception as exc:
        logger.warning("[ConfigManager] PostgreSQL save error: %s", exc)
        return False

CONFIG_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.json")
if os.environ.get("VERCEL") == "1":
    TMP_CONFIG = "/tmp/config.json"
    if not os.path.exists(TMP_CONFIG) and os.path.exists(CONFIG_FILE):
        try:
            import shutil
            shutil.copyfile(CONFIG_FILE, TMP_CONFIG)
        except Exception:
            pass
    if os.path.exists(TMP_CONFIG):
        CONFIG_FILE = TMP_CONFIG

def payment_default(field):
    """Server-only fallback; production values live in Vercel secret storage.
    Never include the serialized environment value in logs or errors.
    """
    if field not in ("bank_id", "bank_name", "account_number", "account_name", "display_name", "phone"):
        return ""
    try:
        data = json.loads(os.environ.get("DTH_PAYMENT_DEFAULTS_JSON", "{}"))
    except (ValueError, TypeError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    value = data.get(field)
    if isinstance(value, str) and value.strip():
        return value.strip()
    return {"bank_id": "970454", "bank_name": "Ngân Hàng Bản Việt (BVBank - ZaloPay)"}.get(field, "")


DEFAULT_CONFIG = {
    "payment": {
        "bank_id": "970454",
        "bank_name": "Ngân Hàng Bản Việt (BVBank - ZaloPay)",
        "account_number": payment_default("account_number"),
        "account_name": payment_default("account_name"),
        "display_name": payment_default("display_name"),
        "phone": payment_default("phone"),
        "packages": {
            "no_dns": {
                "id": "no_dns",
                "name": "Không Giữ Gold (1 Lần)",
                "price": 10000,
                "price_formatted": "10.000đ",
                "badge": "Không Bảo Hành ⚠️",
                "desc": "Chỉ cài 1 lần duy nhất, không bảo hành, không kèm VPN/DNS, có thể mất Gold bất cứ lúc nào khi Locket quét.",
                "warning": "Không bảo hành • Không kèm VPN/DNS • Có thể mất bất kì lúc nào",
                "has_dns": False
            },
            "with_dns": {
                "id": "with_dns",
                "name": "Giữ Gold (Vĩnh Viễn)",
                "price": 30000,
                "price_formatted": "30.000đ",
                "badge": "Khuyên Dùng ⭐",
                "desc": "Kèm cấu hình DNS bảo vệ, bảo hành trọn đời, chuyển 1 lần dùng liên tục vĩnh viễn.",
                "warning": "Mở tải DNS để giữ Gold vĩnh viễn trên iOS",
                "has_dns": True
            }
        },
        "thueapibank": {
            "enabled": True,
            "token": os.getenv("THUEAPIBANK_TOKEN", ""),
            "signature": os.getenv("THUEAPIBANK_SIGNATURE", ""),
            "phone": os.getenv("ZALOPAY_PHONE", "")
        }
    },
    "api_tokens": {
        "firebase_appcheck": ""
    },
    "telegram": {
        "bot_token": os.getenv("TELEGRAM_BOT_TOKEN", ""),
        "chat_id": os.getenv("TELEGRAM_CHAT_ID", "")
    },
    "hotlike_services": {
        "fire": {
            "enabled": True,
            "min_quantity": 2000,
            "price_tiers": [
                {"quantity": 1000, "provider_cost": 1000},
                {"quantity": 2000, "provider_cost": 2000},
                {"quantity": 5000, "provider_cost": 5000},
                {"quantity": 10000, "provider_cost": 9000},
                {"quantity": 20000, "provider_cost": 16000},
                {"quantity": 40000, "provider_cost": 30000},
                {"quantity": 50000, "provider_cost": 39000},
                {"quantity": 100000, "provider_cost": 69000}
            ],
            "markup_percent": 200,
            "provider_service_id": ""
        },
        "moment": {
            "enabled": True,
            "min_quantity": 2000,
            "price_tiers": [
                {"quantity": 1000, "provider_cost": 800},
                {"quantity": 10000, "provider_cost": 8000},
                {"quantity": 20000, "provider_cost": 15000},
                {"quantity": 50000, "provider_cost": 38000},
                {"quantity": 100000, "provider_cost": 75000},
                {"quantity": 200000, "provider_cost": 140000},
                {"quantity": 400000, "provider_cost": 220000},
                {"quantity": 500000, "provider_cost": 250000},
                {"quantity": 1000000, "provider_cost": 350000}
            ],
            "markup_percent": 200,
            "provider_service_id": ""
        },
        "balance_alert_threshold": 2000
    },
    "margin_guard": {
        "enabled": True,
        "min_margin_pct": 20,
        "action_mode": "auto_raise",
        "round_step": 500
    },
    "partner_topup": {
        "autonhanh": {
            "bank_bin": "970422",
            "account_no": "521112002",
            "account_name": "NGUYEN VAN THINH",
            "transfer_memo": "dth206 thue auto",
            "topup_amount_vnd": 100000,
            "qr_image_url": ""
        },
        "tangtim": {
            "bank_bin": "",
            "account_no": "",
            "account_name": "",
            "transfer_memo": "",
            "topup_amount_vnd": 100000,
            "qr_image_url": ""
        }
    },
    "vip_enabled": True,
    "vip_tiers": [
        {"name": "VIP Bạc", "min_spent": 100000, "discount_pct": 5, "tier": "SILVER", "badge_color": "#94a3b8"},
        {"name": "VIP Vàng", "min_spent": 300000, "discount_pct": 10, "tier": "GOLD", "badge_color": "#f59e0b"}
    ],
    "shop_info": {
        "support_zalo": "https://zalo.me/0899195660",
        "support_phone": "0899195660",
        "support_telegram": "https://t.me/dth260106",
        "processing_time": "1 - 3 Phút",
        "announcement": "🔥 Hệ thống nạp tự động 24/7!",
        "guarantee_policy": "Cam kết uy tín 100%, hỗ trợ tận tâm 24/7."
    },
    "mobileconfig": "LocketGold.mobileconfig",
    "popup_announcement": {
        "enabled": True,
        "title": "🎉 THÔNG BÁO TỪ HỆ THỐNG",
        "content": "Chào mừng bạn đến với DTHub! Hệ thống dịch vụ tự động 24/7 — chúc bạn một ngày tốt lành.",
        "updated_at": "2026-12-06T00:00:00.000000+07:00"
    }
}

_LEGACY_BRAND_EXACT = frozenset({
    "dth portal",
    "dth portal - dịch vụ tổng hợp",
    "dth portal - dich vu tong hop",
    "dth services",
    "dth206",
    "dthub",
})
_BRAND_SETTING_MIGRATED_ONCE = False


def normalize_brand_name(raw_name, default: str = "DTHub") -> str:
    """Normalize legacy DTH Portal/DTH Services/DTH206 brand names to DTHub and strip trailing dots."""
    base = str(raw_name or "").strip().rstrip(".").strip()
    if not base:
        return default
    low = base.lower()
    if low in _LEGACY_BRAND_EXACT or low.startswith(("dth portal", "dth services", "dth206")):
        return default
    return base


def normalize_legacy_brand_fields(data: dict) -> bool:
    """Normalize legacy brand keys inside a config dict in-place. Returns True if modified."""
    if not isinstance(data, dict):
        return False
    changed = False
    for key in ("site_name", "shop_name", "brand_name"):
        if key in data and data.get(key) is not None:
            old_val = str(data.get(key) or "")
            new_val = normalize_brand_name(old_val)
            if old_val != new_val:
                data[key] = new_val
                changed = True
    if not data.get("site_name"):
        data["site_name"] = "DTHub"

    raw_title = str(data.get("site_title") or "").strip()
    if raw_title and ("dth portal" in raw_title.lower() or "dth services" in raw_title.lower()):
        data["site_title"] = "DTHub — Tăng Hot Liên Quân • Locket Gold • Dịch Vụ MXH"
        changed = True

    shop_info = data.get("shop_info")
    if isinstance(shop_info, dict):
        for key in ("site_name", "shop_name", "brand_name"):
            if key in shop_info and shop_info.get(key) is not None:
                old_val = str(shop_info.get(key) or "")
                new_val = normalize_brand_name(old_val)
                if old_val != new_val:
                    shop_info[key] = new_val
                    changed = True

    popup_ann = data.get("popup_announcement")
    if isinstance(popup_ann, dict) and popup_ann.get("content") is not None:
        old_popup = str(popup_ann.get("content") or "")
        if "dth services" in old_popup.lower():
            popup_ann["content"] = re.sub(r"dth\s+services", "DTHub", old_popup, flags=re.IGNORECASE)
            changed = True
    return changed


def format_currency_vnd(amount):
    """Format integer/float amount to VND display string (e.g. 10000 -> 10.000đ)."""
    try:
        val = int(amount)
        return f"{val:,}".replace(",", ".") + "đ"
    except Exception:
        return f"{amount}đ"


class ConfigManager:
    def __init__(self, config_path=CONFIG_FILE):
        self.config_path = config_path
        self._last_github_pull_time = 0
        self._data = None
        self.load()

    def fetch_config_from_github(self, gh_cfg=None):
        """Fetches the latest config.json directly from GitHub repository contents API without recursion."""
        try:
            import urllib.request
            gh = gh_cfg if isinstance(gh_cfg, dict) else ((self._data or {}).get("github", {}) if isinstance(self._data, dict) else {})
            repo = gh.get("repo") or os.environ.get("GITHUB_REPO", "") or "dth20006/gop3web"
            pat = gh.get("token") or os.environ.get("GITHUB_TOKEN", "")
            if not pat:
                return None
            url = f"https://api.github.com/repos/{repo}/contents/config.json"
            headers = {
                "Authorization": f"Bearer {pat}",
                "User-Agent": "LocketConfig-Sync",
                "Accept": "application/vnd.github.v3+json"
            }
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=6) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                raw = base64.b64decode(data.get("content", "")).decode("utf-8")
                loaded = json.loads(raw)
                if isinstance(loaded, dict) and "api_tokens" in loaded:
                    return loaded
        except Exception:
            pass
        return None

    def load(self, force=False):
        """Load configuration from PostgreSQL (dth_portal_config) or config.json with RAM cache."""
        now = time.time()
        mtime = 0
        if os.path.exists(self.config_path):
            try:
                mtime = os.path.getmtime(self.config_path)
            except Exception:
                pass

        # In-memory RAM cache hit: avoid repeated DB/disk reads on every serverless invocation
        if not force and self._data is not None:
            last_load = getattr(self, "_last_load_time", 0)
            last_mtime = getattr(self, "_last_disk_mtime", 0)
            if (now - last_load) < 5.0 and (mtime == last_mtime or mtime == 0):
                return self._data

        # 1. Primary Source of Truth on Production/Vercel: PostgreSQL dth_portal_config
        db_loaded = _load_portal_config_from_db()

        # 2. Local / Fallback disk config.json
        disk_loaded = None
        if os.path.exists(self.config_path):
            try:
                with open(self.config_path, "r", encoding="utf-8") as f:
                    disk_loaded = json.load(f)
            except Exception as e:
                print(f"Warning: Failed to load {self.config_path}: {e}")

        # Only pull from GitHub when explicitly enabled in config (disabled by default; PostgreSQL is primary)
        gh_loaded = None
        source_for_gh = db_loaded if isinstance(db_loaded, dict) else (disk_loaded if isinstance(disk_loaded, dict) else {})
        gh_cfg = source_for_gh.get("github", {}) if isinstance(source_for_gh, dict) else {}
        if (
            isinstance(gh_cfg, dict)
            and gh_cfg.get("sync_enabled") is True
            and not db_loaded
            and ((now - getattr(self, "_last_github_pull_time", 0)) > 60 or not disk_loaded)
        ):
            gh_loaded = self.fetch_config_from_github(gh_cfg=gh_cfg)
            if gh_loaded:
                self._last_github_pull_time = now

        # Ensure all keys from DEFAULT_CONFIG are present (priority: DB > GitHub > Disk > Defaults)
        merged = json.loads(json.dumps(DEFAULT_CONFIG))
        if disk_loaded and isinstance(disk_loaded, dict):
            self._deep_update(merged, disk_loaded)
        if gh_loaded and isinstance(gh_loaded, dict):
            self._deep_update(merged, gh_loaded)
        if db_loaded and isinstance(db_loaded, dict):
            self._deep_update(merged, db_loaded)

        # A saved nonempty receiver always wins. If a legacy configuration
        # has a blank field, restore the encrypted production fallback only.
        if not isinstance(merged.get("payment"), dict):
            merged["payment"] = {}
        for field in ("bank_id", "bank_name", "account_number", "account_name", "display_name", "phone"):
            if not str(merged["payment"].get(field) or "").strip():
                merged["payment"][field] = payment_default(field)

        brand_changed = normalize_legacy_brand_fields(merged)
        global _BRAND_SETTING_MIGRATED_ONCE
        if brand_changed and db_loaded and not _BRAND_SETTING_MIGRATED_ONCE:
            _BRAND_SETTING_MIGRATED_ONCE = True
            try:
                _save_portal_config_to_db(merged)
            except Exception:
                pass

        if not isinstance(merged.get("margin_guard"), dict):
            merged["margin_guard"] = json.loads(json.dumps(DEFAULT_CONFIG["margin_guard"]))
        else:
            for mk, mv in DEFAULT_CONFIG["margin_guard"].items():
                merged["margin_guard"].setdefault(mk, mv)

        from services.tangtim_client import enforce_mxh_test_catalog_lock
        enforce_mxh_test_catalog_lock(merged)
        self._data = merged
        self._last_load_time = now
        self._last_disk_mtime = mtime
        return self._data

    def _deep_update(self, base, update):
        for k, v in update.items():
            if isinstance(v, dict) and k in base and isinstance(base[k], dict):
                self._deep_update(base[k], v)
            else:
                base[k] = v

    def sync_github_now(self):
        try:
            if not self._data or not isinstance(self._data, dict):
                return False, "Dữ liệu trống"
            import urllib.request
            gh = self._data.get("github", {}) if isinstance(self._data.get("github"), dict) else {}
            repo = gh.get("repo") or os.environ.get("GITHUB_REPO", "") or "dth20006/gop3web"
            pat = gh.get("token") or os.environ.get("GITHUB_TOKEN", "")
            if not pat:
                return False, "Thiếu GitHub Token"
            url = f"https://api.github.com/repos/{repo}/contents/config.json"
            headers = {
                "Authorization": f"Bearer {pat}",
                "User-Agent": "LocketConfig-Sync",
                "Accept": "application/vnd.github.v3+json",
                "Content-Type": "application/json"
            }
            sha = None
            try:
                req_get = urllib.request.Request(url, headers=headers)
                with urllib.request.urlopen(req_get, timeout=5) as r_get:
                    meta = json.loads(r_get.read().decode("utf-8"))
                    sha = meta.get("sha")
            except Exception:
                pass

            redacted_payload = redact_config_secrets_for_backup(self._data)
            content_bytes = json.dumps(redacted_payload, indent=2, ensure_ascii=False).encode("utf-8")
            b64 = base64.b64encode(content_bytes).decode("ascii")
            body = {
                "message": "sync config.json [skip ci]",
                "content": b64
            }
            if sha:
                body["sha"] = sha
            req_put = urllib.request.Request(url, data=json.dumps(body).encode("utf-8"), headers=headers, method="PUT")
            with urllib.request.urlopen(req_put, timeout=7) as r_put:
                return True, "OK"
        except Exception as e:
            return False, str(e)

    def _sync_github_async(self):
        # Never spawn detached daemon threads in serverless/runtime paths; run bounded synchronous sync.
        self.sync_github_now()

    def save(self, sync_github=False):
        """Persist current configuration to PostgreSQL (dth_portal_config) and local config.json cache."""
        from services.tangtim_client import enforce_mxh_test_catalog_lock
        enforce_mxh_test_catalog_lock(self._data)
        self._last_load_time = time.time()
        db_saved = _save_portal_config_to_db(self._data)
        disk_saved = False
        try:
            with open(self.config_path, "w", encoding="utf-8") as f:
                json.dump(self._data, f, indent=2, ensure_ascii=False)
            disk_saved = True
            try:
                self._last_disk_mtime = os.path.getmtime(self.config_path)
            except Exception:
                pass
        except Exception as e:
            if os.environ.get("VERCEL") == "1" and self.config_path != "/tmp/config.json":
                try:
                    self.config_path = "/tmp/config.json"
                    with open(self.config_path, "w", encoding="utf-8") as f:
                        json.dump(self._data, f, indent=2, ensure_ascii=False)
                    disk_saved = True
                    try:
                        self._last_disk_mtime = os.path.getmtime(self.config_path)
                    except Exception:
                        pass
                except Exception as inner_e:
                    if not db_saved:
                        print(f"Error saving to /tmp/config.json: {inner_e}")
            elif not db_saved:
                print(f"Error saving {self.config_path}: {e}")

        if db_saved or disk_saved:
            # Keep app.py in-memory config cache synchronized (zero split-brain)
            app_mod = sys.modules.get("app")
            if app_mod is not None and hasattr(app_mod, "invalidate_runtime_caches"):
                try:
                    app_mod.invalidate_runtime_caches()
                except Exception:
                    pass
            if sync_github and isinstance(self._data, dict) and self._data.get("github", {}).get("sync_enabled") is True:
                self._sync_github_async()
            return True
        return False

    def get_data(self):
        now = time.time()
        if self._data is None:
            self.load()
        elif self._data.get("github", {}).get("sync_enabled") is True and (now - getattr(self, "_last_github_pull_time", 0)) > 60:
            self.load(force=True)
        return self._data

    # Admin Password
    def verify_password(self, password):
        configured_password = os.environ.get("ADMIN_PASSWORD") or self.get_data().get("admin_password")
        return bool(configured_password) and hmac.compare_digest(
            str(password).encode("utf-8"),
            str(configured_password).encode("utf-8")
        )

    def set_admin_password(self, new_password):
        if not new_password or not str(new_password).strip():
            return False, "Mật khẩu không được để trống."
        self.get_data()["admin_password"] = str(new_password).strip()
        self.save()
        return True, "Cập nhật mật khẩu thành công."

    # Payment & Packages
    def get_payment_config(self):
        data = self.get_data().get("payment", {})
        # Ensure price_formatted are up to date
        for pkg_id, pkg in data.get("packages", {}).items():
            if "price" in pkg:
                pkg["price_formatted"] = format_currency_vnd(pkg["price"])
        return data

    def update_package_price(self, package_id, price, name=None, badge=None, desc=None, warning=None):
        payment = self.get_data().setdefault("payment", {})
        packages = payment.setdefault("packages", {})
        if package_id not in packages:
            return False, f"Gói '{package_id}' không tồn tại."

        pkg = packages[package_id]
        try:
            num_price = int(price)
            if num_price < 0:
                return False, "Giá tiền không được nhỏ hơn 0."
            pkg["price"] = num_price
            pkg["price_formatted"] = format_currency_vnd(num_price)
        except (ValueError, TypeError):
            return False, "Giá tiền phải là số hợp lệ."

        if name:
            pkg["name"] = str(name).strip()
        if badge:
            pkg["badge"] = str(badge).strip()
        if desc:
            pkg["desc"] = str(desc).strip()
        if warning is not None:
            pkg["warning"] = str(warning).strip()

        self.save()
        return True, "Cập nhật giá gói thành công."

    def update_bank_info(self, bank_id, bank_name, account_number, account_name):
        payment = self.get_data().setdefault("payment", {})
        payment["bank_id"] = str(bank_id).strip().upper()
        payment["bank_name"] = str(bank_name).strip()
        payment["account_number"] = str(account_number).strip().replace(" ", "")
        payment["account_name"] = str(account_name).strip().upper()
        self.save()
        return True, "Cập nhật thông tin ngân hàng thành công."

    # API Tokens
    def get_api_tokens(self):
        return self.get_data().get("api_tokens", {})

    def set_firebase_appcheck(self, token_str):
        self.get_data().setdefault("api_tokens", {})["firebase_appcheck"] = str(token_str).strip()
        self.save()
        return True, "Cập nhật Firebase AppCheck token thành công."

    def set_firebase_instance_id_token(self, token_str):
        self.get_data().setdefault("api_tokens", {})["firebase_instance_id_token"] = str(token_str).strip()
        self.save()
        return True, "Cập nhật Firebase Instance ID token thành công."

    def set_locket_bearer(self, token_str):
        bearer = str(token_str).strip()
        if bearer and not bearer.lower().startswith("bearer "):
            bearer = f"Bearer {bearer}"
        api_tokens = self.get_data().setdefault("api_tokens", {})
        api_tokens["locket_bearer"] = bearer
        try:
            import re, base64, json
            raw_jwt = re.sub(r"^Bearer\s+", "", bearer, flags=re.IGNORECASE).strip()
            parts = raw_jwt.split(".")
            if len(parts) >= 2:
                p = parts[1]
                p += "=" * ((4 - len(p) % 4) % 4)
                claims = json.loads(base64.urlsafe_b64decode(p).decode("utf-8", errors="ignore"))
                if claims.get("name"):
                    api_tokens["locket_account_name"] = claims["name"]
                if claims.get("email"):
                    api_tokens["locket_account_email"] = claims["email"]
                if claims.get("user_id") or claims.get("sub"):
                    api_tokens["locket_account_uid"] = claims.get("user_id") or claims.get("sub")
        except Exception:
            pass
        self.save()
        return True, "Cập nhật Locket Bearer token thành công."

    def set_locket_refresh_token(self, token_str):
        self.get_data().setdefault("api_tokens", {})["locket_refresh_token"] = str(token_str).strip()
        self.save()
        return True, "Cập nhật Locket Refresh token thành công."

    def refresh_firebase_auth_token(self):
        rf_token = self.get_data().get("api_tokens", {}).get("locket_refresh_token")
        if not rf_token:
            return None
        firebase_api_key = (
            os.getenv("FIREBASE_WEB_API_KEY")
            or self.get_data().get("api_tokens", {}).get("firebase_web_api_key")
            or ""
        ).strip()
        if not firebase_api_key:
            logger.warning("FIREBASE_WEB_API_KEY is not configured; cannot refresh Firebase auth token.")
            return None
        try:
            import requests
            from services.http_pool import pooled_post
            from services.partner_http import safe_parse_json_response
            url = f"https://securetoken.googleapis.com/v1/token?key={firebase_api_key}"
            headers = {
                "X-Ios-Bundle-Identifier": "com.locket.Locket",
                "User-Agent": "Locket/2283 CFNetwork/3896.100.1.2.1 Darwin/27.0.0"
            }
            res = pooled_post(
                url,
                headers=headers,
                data={"grant_type": "refresh_token", "refresh_token": rf_token},
                requests_mod=requests,
                timeout=8
            )
            ok_j, data, _ = safe_parse_json_response(
                res,
                partner_name="Locket Firebase",
                url=url,
                secret_values=(firebase_api_key, rf_token),
            )
            if res.ok and ok_j and isinstance(data, dict):
                new_id_token = data.get("id_token")
                new_refresh = data.get("refresh_token")
                if new_id_token:
                    self.set_locket_bearer(new_id_token)
                if new_refresh:
                    self.set_locket_refresh_token(new_refresh)
                return new_id_token
        except Exception as e:
            print(f"[refresh_firebase_auth_token] Error: {e}")
        return None

    # Telegram
    def get_telegram_config(self):
        return self.get_data().get("telegram", {})

    def update_telegram(self, chat_id):
        tg = self.get_data().setdefault("telegram", {})
        tg.pop("bot_token", None)
        tg["chat_id"] = str(chat_id).strip()
        self.save()
        return True, "Cập nhật Telegram; Bot Token lấy từ TELEGRAM_BOT_TOKEN."

    # MobileConfig VIP (LocketGold.mobileconfig)
    def get_mobileconfig_filename(self):
        return self.get_data().get("mobileconfig", "LocketGold.mobileconfig")

    def get_mobileconfig_url(self):
        return "/download-config"

    # Popup Announcement (100% Database-Backed via models.AppConfig / `app_config`)
    def get_popup_announcement(self):
        import models
        return models.get_popup_announcement()

    def update_popup_announcement(self, enabled=None, title=None, content=None, action=None):
        import models
        return models.save_popup_announcement(
            enabled=enabled,
            title=title,
            content=content,
            action=action,
        )


# Singleton instance
config_manager = ConfigManager()

def load_config():
    return config_manager.load()

def save_config(cfg=None, sync_github=False):
    if isinstance(cfg, dict):
        config_manager._data = cfg
    return config_manager.save(sync_github=sync_github)

def _cm_save_config(self, cfg=None, sync_github=False):
    if isinstance(cfg, dict):
        self._data = cfg
    return self.save(sync_github=sync_github)

ConfigManager.load_config = lambda self: self.load()
ConfigManager.save_config = _cm_save_config
