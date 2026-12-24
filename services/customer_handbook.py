"""Static offline-first Customer Handbook loader & revision metadata."""

from __future__ import annotations

import copy
import hashlib
import json
import os
from functools import lru_cache
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parent.parent
HANDBOOK_JSON_PATH = PROJECT_ROOT / "content" / "customer_handbook.json"

# Must stay aligned with HANDBOOK_BUILD_REV in static/sw.js
HANDBOOK_BUILD_REV = "20261225-ui16"
HANDBOOK_CACHE_NAME = f"dthub-handbook-{HANDBOOK_BUILD_REV}"


def _sync_handbook_vip_copy(sections: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Synchronize VIP discount copy in handbook sections with the single-source VIP config."""
    vip_note = "theo bảng mốc VIP hiện hành tại /dac-quyen-vip"
    try:
        import models

        payload = models.get_public_vip_tiers_payload()
        if isinstance(payload, dict) and payload.get("vip_enabled", True):
            max_pct = int(payload.get("max_discount_pct") or 0)
            if max_pct > 0:
                vip_note = f"lên tới {max_pct}% theo bảng mốc tại /dac-quyen-vip"
    except Exception:
        pass

    synced = copy.deepcopy(sections)
    for sec in synced:
        if not isinstance(sec, dict):
            continue
        steps = sec.get("steps")
        if isinstance(steps, list):
            for step in steps:
                if isinstance(step, dict) and isinstance(step.get("detail"), str):
                    step["detail"] = step["detail"].replace(
                        "theo bảng mốc VIP hiện hành tại /dac-quyen-vip",
                        vip_note,
                    )
    return synced


@lru_cache(maxsize=1)
def _load_static_customer_handbook() -> dict[str, Any]:
    """Load and parse the static customer handbook JSON from disk."""
    raw_bytes = HANDBOOK_JSON_PATH.read_bytes()
    data = json.loads(raw_bytes.decode("utf-8"))
    if not isinstance(data, dict):
        raise ValueError("customer_handbook.json must be a JSON object")

    content_hash = hashlib.sha256(raw_bytes).hexdigest()[:8]
    build_sha = (os.environ.get("VERCEL_GIT_COMMIT_SHA") or "").strip()[:8]
    revision = f"{data.get('revision') or HANDBOOK_BUILD_REV}-{build_sha or content_hash}"

    sections = data.get("sections") or []
    section_urls = [f"/so-tay/{s['slug']}" for s in sections if isinstance(s, dict) and s.get("slug")]
    image_urls = [
        str(s["image"]["src"])
        for s in sections
        if isinstance(s, dict) and isinstance(s.get("image"), dict) and s["image"].get("src")
    ]

    precache_urls = [
        "/so-tay",
        *section_urls,
        *image_urls,
        "/offline",
        "/static/icons/icon-192.png",
    ]

    return {
        "title": str(data.get("title") or "Sổ tay khách hàng DTHub"),
        "subtitle": str(data.get("subtitle") or ""),
        "updated_at": str(data.get("updated_at") or ""),
        "revision": revision,
        "cache_name": HANDBOOK_CACHE_NAME,
        "sections": sections,
        "precache_urls": precache_urls,
    }


def load_customer_handbook() -> dict[str, Any]:
    """Return customer handbook with live-synced VIP discount percentages."""
    base = _load_static_customer_handbook()
    return {
        **base,
        "sections": _sync_handbook_vip_copy(base["sections"]),
    }


def get_handbook_section(slug: str) -> dict[str, Any] | None:
    """Return a matching section dict by slug, or None if not found."""
    clean = str(slug or "").strip().lower()
    if not clean:
        return None
    hb = load_customer_handbook()
    for sec in hb["sections"]:
        if isinstance(sec, dict) and str(sec.get("slug") or "").lower() == clean:
            return sec
    return None
