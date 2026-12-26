#!/usr/bin/env python3
"""Write static/js/lumi/registry.js from the tables in services/lumi, so the browser and the server never disagree.

Run it after a change to ``skin_registry.py`` or ``arsenal.py``. ``tests/test_lumi_registry.py`` fails until it is run.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from services.lumi import arsenal, catalog, skin_registry  # noqa: E402

TARGET = ROOT / "static/js/lumi/registry.js"


def table(name: str, rows: dict) -> str:
    lines = ",\n".join(f"    {json.dumps(key)}: {json.dumps(value, ensure_ascii=False, separators=(',', ':'))}"
                       for key, value in rows.items())
    return f"  {name}: {{\n{lines}\n  }}"


def build() -> str:
    skins = {}
    for skin in skin_registry.SKIN_REGISTRY:
        row = skin.public()
        for name in ("code", "text"):  # The key says it, and the text comes with the shop.
            row.pop(name)
        skins[skin.code] = row
    tables = (
        table("skins", skins),
        table("sets", {str(number): short for number, _name, short, _place in skin_registry.SETS}),
        table("elements", {code: {"name": name, "color": color} for code, (name, color) in skin_registry.ELEMENTS.items()}),
        table("counters", skin_registry.COUNTERS),
        table("systems", {row.code: {"name": row.name, "ultimate": row.ultimate} for row in arsenal.SYSTEMS.values()}),
        table("weapons", {row.code: {"name": row.name, "system": row.system, "rarity": row.rarity, "element": row.element,
                                     "colors": list(row.colors)} for row in arsenal.WEAPONS.values()}),
        table("mounts", {row.code: {"name": row.name, "rarity": row.rarity, "colors": list(row.colors)}
                         for row in arsenal.MOUNTS.values()}),
        table("gems", {code: {"name": name, "color": color} for code, (name, _stat, _values, color) in arsenal.GEMS.items()}),
        table("skills", {row.code: {"name": row.name} for row in arsenal.SKILLS.values()}),
        f"  shaders: {json.dumps(list(skin_registry.SHADERS))}",
        f"  milestones: {json.dumps(list(arsenal.MILESTONES))}",
        f"  first: {json.dumps(catalog.FIRST_FORM.code)}",
    )
    return ("/* Written by scripts/build_lumi_registry.py from services/lumi/skin_registry.py and arsenal.py. Do not edit. */\n"
            "(function (root) {\n  \"use strict\";\n  const LUMI = (root.LUMI = root.LUMI || {});\n  LUMI.REGISTRY = {\n"
            + ",\n".join(tables) + "\n  };\n})(typeof window === \"undefined\" ? globalThis : window);\n")


if __name__ == "__main__":
    TARGET.write_text(build(), encoding="utf-8")
    print(f"{TARGET.relative_to(ROOT)}: {TARGET.stat().st_size // 1024} KB")
