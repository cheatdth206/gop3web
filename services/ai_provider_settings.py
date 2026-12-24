"""Encrypted AI provider settings; never expose plaintext keys to an HTTP caller."""
from __future__ import annotations

import json
import os
import re

from config.crypto_config import ENCRYPTION_ENV_KEY, ENCRYPTION_OLD_ENV_KEY, ENCRYPTION_PREFIX
from services import data_crypto

CONFIG_KEY = "ai_provider_encrypted_v1"
DEFAULT_MODELS = {"gemini": "gemini-3.5-flash-lite", "openai": "gpt-4o-mini"}


class AISettingsError(Exception):
    pass


def _crypto_env():
    if os.getenv("DTH_AI_CONFIG_ENC_KEY"):
        return {
            ENCRYPTION_ENV_KEY: os.environ["DTH_AI_CONFIG_ENC_KEY"],
            ENCRYPTION_OLD_ENV_KEY: os.getenv("DTH_AI_CONFIG_ENC_KEY_OLD", ""),
        }
    return os.environ


def storage_ready():
    return data_crypto.is_encryption_enabled(environ=_crypto_env())


def _validate(provider, model, key):
    if provider not in DEFAULT_MODELS:
        raise AISettingsError("Nhà cung cấp AI không hợp lệ.")
    model = model or DEFAULT_MODELS[provider]
    if not isinstance(model, str) or not re.fullmatch(r"[A-Za-z0-9._-]{1,100}", model):
        raise AISettingsError("Tên mô hình không hợp lệ.")
    if not model.startswith("gemini-" if provider == "gemini" else ("gpt-", "chatgpt-")):
        raise AISettingsError("Mô hình không phù hợp với nhà cung cấp.")
    if not isinstance(key, str) or not re.fullmatch(r"[!-~]{10,512}", key) or key.startswith(ENCRYPTION_PREFIX):
        raise AISettingsError("API key không hợp lệ hoặc chưa được nhập.")
    return {"provider": provider, "model": model, "api_key": key}


def _session():
    import models
    factory = getattr(models.SessionLocal, "session_factory", models.SessionLocal)
    return factory()


def read_override():
    """None only when no override exists; unreadable override is an error."""
    import models
    db = _session()
    try:
        row = db.get(models.AppConfig, CONFIG_KEY)
        if row is None:
            return None
        raw = row.value
    except Exception:
        raise AISettingsError("Không đọc được cấu hình AI.") from None
    finally:
        db.close()
    try:
        if not storage_ready() or not raw.startswith(ENCRYPTION_PREFIX):
            raise ValueError()
        data = json.loads(data_crypto.decrypt(raw, environ=_crypto_env()))
        return _validate(data["provider"], data["model"], data["api_key"])
    except Exception:
        raise AISettingsError("Không giải mã được cấu hình AI. Kiểm tra khoá mã hoá trên máy chủ.") from None


def update_override(provider, model, key, env_config):
    import models
    if not isinstance(provider, str) or provider not in (*DEFAULT_MODELS, "env"):
        raise AISettingsError("Nhà cung cấp AI không hợp lệ.")
    if provider != "env":
        if not storage_ready():
            raise AISettingsError("Chưa cấu hình DTH_AI_CONFIG_ENC_KEY hoặc DATA_ENC_KEY hợp lệ trên máy chủ.")
        if not key:
            current = read_override() or env_config
            if current.get("provider") == provider:
                key = current.get("api_key")
        config = _validate(provider, model, key)
        encrypted = data_crypto.encrypt(json.dumps(config), with_prefix=True, environ=_crypto_env())
        if not encrypted.startswith(ENCRYPTION_PREFIX):
            raise AISettingsError("Không thể mã hoá cấu hình AI.")
    else:
        encrypted = None
    db = _session()
    try:
        row = db.get(models.AppConfig, CONFIG_KEY)
        if encrypted is None:
            if row is not None:
                db.delete(row)
        elif row is None:
            db.add(models.AppConfig(key=CONFIG_KEY, value=encrypted))
        else:
            row.value = encrypted
        db.commit()
    except Exception:
        db.rollback()
        raise AISettingsError("Không lưu được cấu hình AI.") from None
    finally:
        db.close()


def public_status(env_config):
    """Admin-safe metadata only. An installed key is not a verified connection."""
    from services.ai_common import telegram_ai_source
    try:
        override = read_override()
        cfg = override or env_config
        return {
            "provider": cfg["provider"], "model": cfg["model"],
            "source": "admin" if override else "env",
            "configured": bool(cfg["api_key"]), "storage_ready": storage_ready(),
            "connection_status": "not_verified" if cfg["api_key"] else "unconfigured",
            "telegram_ai_source": telegram_ai_source(),
        }
    except AISettingsError:
        return {"provider": "", "model": "", "source": "error", "configured": False,
                "storage_ready": storage_ready(), "connection_status": "storage_error",
                "telegram_ai_source": telegram_ai_source()}


def probe_provider_connection(source, env_config, *, http_post=None):
    """One fixed, nonprivate request to an already configured provider; no writes or failover."""
    from urllib.error import HTTPError
    from services.ai_common import call_llm_structured_json

    result = {"source": source, "provider": "", "model": "", "http_status": None,
              "connection_status": "unconfigured", "error_type": None}
    if source not in ("env", "current"):
        result["error_type"] = "invalid_source"
        return result
    try:
        override = read_override() if source == "current" else None
    except AISettingsError:
        result.update(connection_status="storage_error", error_type="storage_error")
        return result
    cfg = override or env_config
    result["source"] = "admin" if override else "env"
    provider = cfg.get("provider")
    if provider not in DEFAULT_MODELS:
        result["error_type"] = "configuration_missing"
        return result
    result["provider"] = provider
    # Mirror Telegram ENV fail-closed selection; never silently test a different key.
    preferred = str(os.environ.get("AI_PROVIDER") or "").strip().lower()
    if source == "env" and preferred in DEFAULT_MODELS and provider != preferred:
        result["provider"] = preferred
        result["error_type"] = "selected_provider_missing"
        return result
    try:
        cfg = _validate(provider, cfg.get("model"), cfg.get("api_key"))
    except AISettingsError:
        result["error_type"] = "invalid_configuration"
        return result
    result["model"] = cfg["model"]
    try:
        output = call_llm_structured_json(
            provider=provider, model=cfg["model"], api_key=cfg["api_key"],
            system_prompt="Connection self-test. Return valid JSON with ok set to true.",
            messages=[{"role": "user", "content": "Connection test only."}],
            json_schema={"type": "OBJECT", "properties": {"ok": {"type": "BOOLEAN"}}, "required": ["ok"]},
            timeout=4.0, temperature=0.0, max_output_tokens=64, http_post=http_post,
        )
        if output.get("ok") is not True:
            result.update(connection_status="failed", error_type="invalid_probe_response")
        else:
            result.update(connection_status="verified", http_status=200)
    except HTTPError as exc:
        code = exc.code
        result.update(connection_status="failed", error_type="HTTPError",
                      http_status=code if type(code) is int and 100 <= code <= 599 else None)
    except (TimeoutError, OSError, ValueError) as exc:
        # Return only a fixed classification, never a URL, raw error body or key.
        result.update(connection_status="failed", error_type=(
            "timeout" if isinstance(exc, TimeoutError) else
            "invalid_provider_response" if isinstance(exc, ValueError) else "network_error"))
    except Exception:
        result.update(connection_status="failed", error_type="provider_error")
    return result
