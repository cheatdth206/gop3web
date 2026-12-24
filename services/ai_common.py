"""Shared server-side AI guardrails for DTHub AI & Automation features.

Provides:
- Server-only API key resolution (never exposed to clients)
- Thread-safe per-user/IP sliding-window rate limiter
- Thread-safe SHA-256 input-hash TTL response cache
- Zero-dependency HTTPS JSON caller for Gemini (gemini-2.0-flash) & OpenAI (gpt-4o-mini)
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import threading
import time
import urllib.error
import urllib.request
from typing import Any, Callable


def get_env_ai_provider_config() -> dict[str, str]:
    """Resolve active AI provider & model strictly from server environment variables."""
    preferred = str(os.environ.get("AI_PROVIDER") or "").strip().lower()
    gemini_key = str(os.environ.get("GEMINI_API_KEY") or "").strip()
    openai_key = str(os.environ.get("OPENAI_API_KEY") or "").strip()
    model_override = str(os.environ.get("AI_CONSULT_MODEL") or "").strip()

    if preferred == "openai" and openai_key:
        return {
            "provider": "openai",
            "api_key": openai_key,
            "model": model_override or "gpt-4o-mini",
        }
    if preferred == "gemini" and gemini_key:
        return {
            "provider": "gemini",
            "api_key": gemini_key,
            "model": model_override or "gemini-2.0-flash",
        }
    if gemini_key:
        return {
            "provider": "gemini",
            "api_key": gemini_key,
            "model": model_override or "gemini-2.0-flash",
        }
    if openai_key:
        return {
            "provider": "openai",
            "api_key": openai_key,
            "model": model_override or "gpt-4o-mini",
        }
    return {
        "provider": "local_fallback",
        "api_key": "",
        "model": "catalog-grounding-v1",
    }


def get_ai_provider_config() -> dict[str, str]:
    """Existing environment-only provider configuration for other AI features."""
    return get_env_ai_provider_config()


def get_combo_ai_provider_config() -> dict[str, str]:
    """Resolve the shared encrypted Admin override for supported AI features."""
    from services.ai_provider_settings import AISettingsError, read_override
    try:
        return read_override() or get_env_ai_provider_config()
    except AISettingsError:
        # Do not silently send data using an unrelated key if an override is unreadable.
        return {"provider": "storage_error", "api_key": "", "model": "catalog-grounding-v1"}


def telegram_ai_source() -> str:
    """Only explicit opt-in selects the already configured web AI source."""
    return "web" if str(os.getenv("DTH_TELEGRAM_AI_SOURCE") or "").strip().lower() == "web" else "env"


def get_telegram_ai_provider_config() -> dict[str, str]:
    """Share the web resolver without copying credentials; unreadable overrides fail closed."""
    if telegram_ai_source() == "web":
        return get_combo_ai_provider_config()
    cfg = get_ai_provider_config()
    preferred = str(os.environ.get("AI_PROVIDER") or "").strip().lower()
    if preferred in ("gemini", "openai") and cfg.get("provider") != preferred:
        return {"provider": "local_fallback", "api_key": "", "model": "catalog-grounding-v1"}
    return cfg


def compute_input_hash(namespace: str, payload: Any) -> str:
    """Compute a deterministic SHA-256 hex digest for cache keying."""
    serialized = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    raw = f"{namespace}:{serialized}".encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


class InMemoryRateLimiter:
    """Thread-safe sliding-window rate limiter keyed by user/IP."""

    def __init__(self, *, max_requests: int = 12, window_seconds: float = 60.0, max_keys: int = 2048):
        self.max_requests = max(1, int(max_requests))
        self.window_seconds = max(1.0, float(window_seconds))
        self.max_keys = max(64, int(max_keys))
        self._lock = threading.Lock()
        self._buckets: dict[str, list[float]] = {}

    def check_and_consume(self, key: str, *, limit: int | None = None, now: float | None = None) -> tuple[bool, int]:
        """Return (allowed, retry_after_seconds)."""
        eff_limit = max(1, int(limit)) if limit is not None else self.max_requests
        ts = time.monotonic() if now is None else float(now)
        cutoff = ts - self.window_seconds

        with self._lock:
            if len(self._buckets) > self.max_keys:
                expired = [k for k, vals in self._buckets.items() if not vals or vals[-1] <= cutoff]
                for k in expired:
                    self._buckets.pop(k, None)
                if len(self._buckets) > self.max_keys:
                    # Drop oldest keys if still over capacity
                    for k in list(self._buckets.keys())[: len(self._buckets) - self.max_keys]:
                        self._buckets.pop(k, None)

            hist = [t for t in self._buckets.get(key, []) if t > cutoff]
            if len(hist) >= eff_limit:
                self._buckets[key] = hist
                retry_after = max(1, int(self.window_seconds - (ts - hist[0])) + 1)
                return False, retry_after

            hist.append(ts)
            self._buckets[key] = hist
            return True, 0

    def reset(self) -> None:
        with self._lock:
            self._buckets.clear()


class InMemoryHashCache:
    """Thread-safe bounded TTL cache keyed by input hash."""

    def __init__(self, *, ttl_seconds: float = 600.0, max_entries: int = 256):
        self.ttl_seconds = max(5.0, float(ttl_seconds))
        self.max_entries = max(16, int(max_entries))
        self._lock = threading.Lock()
        self._store: dict[str, tuple[float, Any]] = {}

    def get(self, key: str, *, now: float | None = None) -> Any | None:
        ts = time.monotonic() if now is None else float(now)
        with self._lock:
            entry = self._store.get(key)
            if not entry:
                return None
            expires_at, value = entry
            if ts >= expires_at:
                self._store.pop(key, None)
                return None
            return value

    def set(self, key: str, value: Any, *, ttl_seconds: float | None = None, now: float | None = None) -> None:
        ts = time.monotonic() if now is None else float(now)
        ttl = self.ttl_seconds if ttl_seconds is None else max(1.0, float(ttl_seconds))
        with self._lock:
            if len(self._store) >= self.max_entries:
                expired = [k for k, (exp, _) in self._store.items() if ts >= exp]
                for k in expired:
                    self._store.pop(k, None)
                if len(self._store) >= self.max_entries:
                    oldest_key = next(iter(self._store))
                    self._store.pop(oldest_key, None)
            self._store[key] = (ts + ttl, value)

    def clear(self) -> None:
        with self._lock:
            self._store.clear()


_CODE_FENCE_RE = re.compile(r"^```(?:json)?\s*|\s*```$", re.IGNORECASE)


def extract_json_object(raw_text: str) -> dict[str, Any] | None:
    """Parse a JSON object from model text, tolerating optional markdown code fences."""
    cleaned = _CODE_FENCE_RE.sub("", str(raw_text or "").strip()).strip()
    if not cleaned:
        return None
    try:
        parsed = json.loads(cleaned)
        if isinstance(parsed, dict):
            return parsed
    except Exception:
        pass
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start != -1 and end > start:
        try:
            parsed = json.loads(cleaned[start : end + 1])
            if isinstance(parsed, dict):
                return parsed
        except Exception:
            return None
    return None


def _default_http_post_json(url: str, headers: dict[str, str], body: dict[str, Any], timeout: float = 12.0) -> dict[str, Any]:
    data = json.dumps(body, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read().decode("utf-8", errors="replace")
        parsed = json.loads(raw)
        if not isinstance(parsed, dict):
            raise ValueError("LLM response must be a JSON object")
        return parsed


def _gemini_schema_to_openai_schema(schema: dict[str, Any]) -> dict[str, Any]:
    """Convert a Gemini responseSchema dict to an OpenAI strict json_schema dict."""
    t_raw = str(schema.get("type") or "OBJECT").lower()
    nullable = bool(schema.get("nullable"))
    out: dict[str, Any] = {}

    if t_raw == "object":
        props = {
            k: _gemini_schema_to_openai_schema(v)
            for k, v in (schema.get("properties") or {}).items()
            if isinstance(v, dict)
        }
        out["type"] = ["object", "null"] if nullable else "object"
        out["properties"] = props
        out["required"] = list(schema.get("required") or props.keys())
        out["additionalProperties"] = False
    elif t_raw == "array":
        out["type"] = ["array", "null"] if nullable else "array"
        items = schema.get("items")
        if isinstance(items, dict):
            out["items"] = _gemini_schema_to_openai_schema(items)
    else:
        out["type"] = [t_raw, "null"] if nullable else t_raw
    return out


def call_llm_structured_json(
    *,
    provider: str,
    api_key: str,
    model: str,
    system_prompt: str,
    messages: list[dict[str, str]],
    json_schema: dict[str, Any],
    timeout: float = 8.0,
    temperature: float = 0.2,
    max_output_tokens: int = 480,
    long_form: bool = False,
    http_post: Callable[[str, dict[str, str], dict[str, Any], float], dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Call Gemini (gemini-2.0-flash) or OpenAI (gpt-4o-mini) requesting structured JSON output."""
    post_fn = http_post or _default_http_post_json
    capped_tokens = max(64, min(2400 if long_form else 800, int(max_output_tokens)))
    clamped_temp = max(0.0, min(1.0, float(temperature)))

    if provider == "gemini":
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        contents = []
        for msg in messages:
            role = "model" if msg.get("role") == "assistant" else "user"
            contents.append({"role": role, "parts": [{"text": str(msg.get("content") or "")}]})
        body = {
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": contents,
            "generationConfig": {
                "temperature": clamped_temp,
                "maxOutputTokens": capped_tokens,
                "responseMimeType": "application/json",
                "responseSchema": json_schema,
            },
        }
        headers = {
            "Content-Type": "application/json",
            "x-goog-api-key": api_key,
        }
        resp = post_fn(url, headers, body, timeout)
        candidates = resp.get("candidates") or []
        parts = (((candidates[0] or {}).get("content") or {}).get("parts") or []) if candidates else []
        raw_text = "".join(str(p.get("text") or "") for p in parts if isinstance(p, dict))
        parsed = extract_json_object(raw_text)
        if parsed is None:
            raise ValueError("Gemini did not return valid JSON output")
        return parsed

    if provider == "openai":
        url = "https://api.openai.com/v1/chat/completions"
        oa_messages = [{"role": "system", "content": system_prompt}]
        for msg in messages:
            role = "assistant" if msg.get("role") == "assistant" else "user"
            oa_messages.append({"role": role, "content": str(msg.get("content") or "")})
        body = {
            "model": model,
            "temperature": clamped_temp,
            "max_tokens": capped_tokens,
            "messages": oa_messages,
            "response_format": {
                "type": "json_schema",
                "json_schema": {
                    "name": "dthub_structured_output",
                    "strict": True,
                    "schema": _gemini_schema_to_openai_schema(json_schema),
                },
            },
        }
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        }
        resp = post_fn(url, headers, body, timeout)
        choices = resp.get("choices") or []
        raw_text = str((((choices[0] or {}).get("message") or {}).get("content")) or "") if choices else ""
        parsed = extract_json_object(raw_text)
        if parsed is None:
            raise ValueError("OpenAI did not return valid JSON output")
        return parsed

    raise ValueError(f"Unsupported AI provider: {provider}")
