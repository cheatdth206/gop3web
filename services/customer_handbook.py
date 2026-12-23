"""Static offline-first Customer Handbook loader & revision metadata."""

from __future__ import annotations

import hashlib
import json
import os
from functools import lru_cache
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parent.parent
HANDBOOK_JSON_PATH = PROJECT_ROOT / "content" / "customer_handbook.json"

# Must stay aligned with HANDBOOK_BUILD_REV in static/sw.js
HANDBOOK_BUILD_REV = "20261223-r3"
HANDBOOK_CACHE_NAME = f"dthub-handbook-{HANDBOOK_BUILD_REV}"


@lru_cache(maxsize=1)
def load_customer_handbook() -> dict[str, Any]:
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
