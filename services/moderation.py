"""Feature 78: Two-Layer Content Moderation Pipeline (`moderate_text` / `moderateText`).

Layer 1 (< 5ms): VI/EN keyword policy + leetspeak normalization + regex link/phone/spam detectors.
Layer 2 (only if Layer 1 passes & API key configured, timeout 650ms): OpenAI Moderations or Gemini Safety.
Returns `{ok, reasons, reason_labels, layer, elapsed_ms}` in < 800ms.
Logs blocked cases to admin review log WITHOUT ever storing full sensitive content.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import threading
import time
import urllib.request
from typing import Any, Callable

import models
from config.features import is_feature_enabled
from config.policy import (
    GEMINI_CATEGORY_MAP,
    LAYER2_TIMEOUT_SECONDS,
    OPENAI_CATEGORY_MAP,
    POLICY_CATEGORY_LABELS,
    POLICY_KEYWORDS,
    SPAM_LINK_RE,
    SPAM_PHONE_RE,
    SPAM_REPEAT_RE,
)
from services.search_index import normalize_vi

logger = logging.getLogger("services.moderation")

MODERATION_LOG_CONFIG_KEY = "ai_moderation_blocked_logs"
MAX_MODERATION_LOGS = 100

_LOG_LOCK = threading.Lock()
_MEMORY_LOGS: list[dict[str, Any]] = []

_LEET_MAP = str.maketrans({"0": "o", "1": "i", "3": "e", "4": "a", "5": "s", "@": "a", "$": "s"})


def _normalize_for_keyword_match(text: str) -> tuple[str, str]:
    """Return (folded_vi, leetspeak_folded_vi) for resilient Layer 1 keyword matching."""
    folded = normalize_vi(text)
    folded_spaced = re.sub(r"[^a-z0-9\s]+", " ", folded)
    folded_spaced = re.sub(r"\s+", " ", folded_spaced).strip()

    leet = folded.translate(_LEET_MAP)
    leet_spaced = re.sub(r"[^a-z0-9\s]+", " ", leet)
    leet_spaced = re.sub(r"\s+", " ", leet_spaced).strip()
    return folded_spaced, leet_spaced


def _has_boundary_phrase(haystack: str, phrase: str) -> bool:
    if not haystack or not phrase:
        return False
    return bool(re.search(rf"(?<![a-z0-9]){re.escape(phrase)}(?![a-z0-9])", haystack))


def _layer1_check(text: str, *, allow_links: bool = False, allow_phones: bool = False) -> list[str]:
    """Fast local Layer 1 check (< 5ms): VI/EN keyword rules + regex spam/link/phone detectors."""
    reasons: list[str] = []
    raw = str(text or "").strip()
    if not raw:
        return reasons

    folded, leet = _normalize_for_keyword_match(raw)

    for category, phrases in POLICY_KEYWORDS.items():
        matched = False
        for raw_phrase in phrases:
            p = normalize_vi(raw_phrase)
            if _has_boundary_phrase(folded, p) or _has_boundary_phrase(leet, p):
                matched = True
                break
        if matched and category not in reasons:
            reasons.append(category)

    spam_hit = False
    if not allow_links and SPAM_LINK_RE.search(raw):
        spam_hit = True
    if not allow_phones and SPAM_PHONE_RE.search(raw):
        spam_hit = True
    if SPAM_REPEAT_RE.search(raw):
        spam_hit = True
    if spam_hit and "spam_link_contact" not in reasons:
        reasons.append("spam_link_contact")

    return reasons


def _default_mod_post(url: str, headers: dict[str, str], body: dict[str, Any], timeout: float) -> dict[str, Any]:
    data = json.dumps(body, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        parsed = json.loads(resp.read().decode("utf-8", errors="replace"))
        return parsed if isinstance(parsed, dict) else {}


def _layer2_api_check(
    text: str,
    *,
    http_post: Callable[[str, dict[str, str], dict[str, Any], float], dict[str, Any]] | None = None,
    timeout: float = LAYER2_TIMEOUT_SECONDS,
) -> tuple[list[str], str]:
    """Layer 2 external moderation API check (OpenAI moderations or Gemini safety) within strict timeout."""
    openai_key = str(os.environ.get("OPENAI_API_KEY") or "").strip()
    gemini_key = str(os.environ.get("GEMINI_API_KEY") or "").strip()
    if not openai_key and not gemini_key:
        return [], "skipped_no_key"

    post_fn = http_post or _default_mod_post
    reasons: list[str] = []

    if openai_key:
        try:
            resp = post_fn(
                "https://api.openai.com/v1/moderations",
                {"Content-Type": "application/json", "Authorization": f"Bearer {openai_key}"},
                {"model": "omni-moderation-latest", "input": text[:2000]},
                timeout,
            )
            results = resp.get("results") or []
            first = results[0] if results and isinstance(results[0], dict) else {}
            if first.get("flagged"):
                cats = first.get("categories") or {}
                for k, is_hit in cats.items():
                    if is_hit:
                        mapped = OPENAI_CATEGORY_MAP.get(str(k), "profanity_severe")
                        if mapped not in reasons:
                            reasons.append(mapped)
                if not reasons:
                    reasons.append("profanity_severe")
            return reasons, "openai_moderation"
        except Exception:
            if not gemini_key:
                return [], "layer2_error_failopen"

    if gemini_key:
        try:
            resp = post_fn(
                "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent",
                {"Content-Type": "application/json", "x-goog-api-key": gemini_key},
                {
                    "contents": [{"role": "user", "parts": [{"text": f"Kiểm duyệt an toàn nội dung (chỉ trả OK): {text[:1200]}"}]}],
                    "generationConfig": {"maxOutputTokens": 4, "temperature": 0.0},
                },
                timeout,
            )
            pf = resp.get("promptFeedback") or {}
            if pf.get("blockReason"):
                for sr in pf.get("safetyRatings") or []:
                    if isinstance(sr, dict) and str(sr.get("probability") or "").upper() in ("MEDIUM", "HIGH"):
                        mapped = GEMINI_CATEGORY_MAP.get(str(sr.get("category") or ""), "profanity_severe")
                        if mapped not in reasons:
                            reasons.append(mapped)
                if not reasons:
                    reasons.append("profanity_severe")
            else:
                cands = resp.get("candidates") or []
                first_c = cands[0] if cands and isinstance(cands[0], dict) else {}
                for sr in first_c.get("safetyRatings") or []:
                    if isinstance(sr, dict) and str(sr.get("probability") or "").upper() == "HIGH":
                        mapped = GEMINI_CATEGORY_MAP.get(str(sr.get("category") or ""), "profanity_severe")
                        if mapped not in reasons:
                            reasons.append(mapped)
            return reasons, "gemini_safety"
        except Exception:
            return [], "layer2_error_failopen"

    return [], "skipped"


def log_blocked_moderation_event(
    text: str,
    *,
    reasons: list[str],
    layer: int,
    context: str = "general",
    actor_key: str = "",
) -> dict[str, Any]:
    """Record a privacy-safe admin audit event WITHOUT ever logging full sensitive text."""
    raw = str(text or "")
    digest = hashlib.sha256(raw.encode("utf-8", errors="replace")).hexdigest()[:12]
    actor_hash = hashlib.sha256(str(actor_key or "anon").encode("utf-8")).hexdigest()[:8]
    entry = {
        "ts": models.now_gmt7().isoformat(),
        "context": str(context or "general")[:48],
        "layer": int(layer),
        "reasons": list(reasons),
        "reason_labels": [POLICY_CATEGORY_LABELS.get(r, r) for r in reasons],
        "content_hash": digest,
        "char_len": len(raw),
        "actor_hash": actor_hash,
        "redacted_note": f"[Đã ẩn nội dung vi phạm • {len(raw)} ký tự • sha256:{digest}]",
    }

    logger.warning(
        "[moderation_blocked] ctx=%s layer=%s reasons=%s len=%d hash=%s",
        entry["context"],
        entry["layer"],
        ",".join(entry["reasons"]),
        entry["char_len"],
        entry["content_hash"],
    )

    with _LOG_LOCK:
        _MEMORY_LOGS.append(entry)
        if len(_MEMORY_LOGS) > MAX_MODERATION_LOGS:
            del _MEMORY_LOGS[: len(_MEMORY_LOGS) - MAX_MODERATION_LOGS]

    # Persist privacy-safe summary into AppConfig for Admin review (best-effort, never blocks)
    try:
        db = models.SessionLocal()
        try:
            row = db.query(models.AppConfig).filter_by(key=MODERATION_LOG_CONFIG_KEY).first()
            existing = []
            if row and row.value:
                parsed = json.loads(row.value)
                if isinstance(parsed, list):
                    existing = parsed
            existing.append(entry)
            clipped = existing[-MAX_MODERATION_LOGS:]
            serialized = json.dumps(clipped, ensure_ascii=False)
            if row is None:
                db.add(models.AppConfig(key=MODERATION_LOG_CONFIG_KEY, value=serialized))
            else:
                row.value = serialized
            db.commit()
        except Exception:
            db.rollback()
        finally:
            db.close()
    except Exception:
        pass

    return entry


def get_moderation_blocked_logs(limit: int = 50) -> list[dict[str, Any]]:
    """Return most recent privacy-safe blocked moderation records for admin review."""
    cap = max(1, min(MAX_MODERATION_LOGS, int(limit or 50)))
    try:
        db = models.SessionLocal()
        try:
            row = db.query(models.AppConfig).filter_by(key=MODERATION_LOG_CONFIG_KEY).first()
            if row and row.value:
                parsed = json.loads(row.value)
                if isinstance(parsed, list):
                    return list(reversed(parsed[-cap:]))
        finally:
            db.close()
    except Exception:
        pass
    with _LOG_LOCK:
        return list(reversed(_MEMORY_LOGS[-cap:]))


def moderate_text(
    text: str,
    *,
    context: str = "general",
    actor_key: str = "",
    allow_links: bool = False,
    allow_phones: bool = False,
    enable_layer2: bool = True,
    record_log: bool = True,
    http_post: Callable[[str, dict[str, str], dict[str, Any], float], dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Run 2-layer moderation pipeline and return {ok, reasons, reason_labels, layer, elapsed_ms}."""
    t0 = time.monotonic()
    clean = str(text or "").strip()
    if not clean:
        return {
            "ok": True,
            "reasons": [],
            "reason_labels": [],
            "layer": 0,
            "elapsed_ms": round((time.monotonic() - t0) * 1000, 2),
        }

    # Layer 1: fast local VI/EN keywords + regex link/phone/spam
    l1_reasons = _layer1_check(clean, allow_links=allow_links, allow_phones=allow_phones)
    if l1_reasons:
        elapsed_ms = round((time.monotonic() - t0) * 1000, 2)
        if record_log:
            log_blocked_moderation_event(clean, reasons=l1_reasons, layer=1, context=context, actor_key=actor_key)
        return {
            "ok": False,
            "reasons": l1_reasons,
            "reason_labels": [POLICY_CATEGORY_LABELS.get(r, r) for r in l1_reasons],
            "layer": 1,
            "elapsed_ms": elapsed_ms,
        }

    # Layer 2: external moderation API ONLY when Layer 1 passed
    if enable_layer2:
        l2_reasons, provider_tag = _layer2_api_check(clean, http_post=http_post, timeout=LAYER2_TIMEOUT_SECONDS)
        if l2_reasons:
            elapsed_ms = round((time.monotonic() - t0) * 1000, 2)
            if record_log:
                log_blocked_moderation_event(clean, reasons=l2_reasons, layer=2, context=context, actor_key=actor_key)
            return {
                "ok": False,
                "reasons": l2_reasons,
                "reason_labels": [POLICY_CATEGORY_LABELS.get(r, r) for r in l2_reasons],
                "layer": 2,
                "provider": provider_tag,
                "elapsed_ms": elapsed_ms,
            }

    return {
        "ok": True,
        "reasons": [],
        "reason_labels": [],
        "layer": 2 if enable_layer2 else 1,
        "elapsed_ms": round((time.monotonic() - t0) * 1000, 2),
    }


# CamelCase alias matching prompt convention
moderateText = moderate_text


def enforce_moderation_if_enabled(
    text: str,
    *,
    context: str = "general",
    actor_key: str = "",
    allow_links: bool = False,
    allow_phones: bool = False,
) -> tuple[bool, str, dict[str, Any]]:
    """Run moderation when `ai_content_moderation` feature flag is True; pass through when False."""
    if not is_feature_enabled("ai_content_moderation"):
        return True, "", {"ok": True, "reasons": [], "skipped": True}

    res = moderate_text(
        text,
        context=context,
        actor_key=actor_key,
        allow_links=allow_links,
        allow_phones=allow_phones,
    )
    if res["ok"]:
        return True, "", res

    labels = ", ".join(res.get("reason_labels") or res.get("reasons") or ["Vi phạm chính sách nội dung"])
    msg = f"Nội dung không đạt kiểm duyệt ({labels}). Vui lòng chỉnh sửa lại bằng ngôn từ phù hợp."
    return False, msg, res
