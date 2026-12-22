#!/usr/bin/env python3
"""Build static client-side search index (`static/js/search_index.js`) for Command Palette."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from services.search_index import STATIC_INDEX_JS_PATH, write_static_search_index_js


def main() -> int:
    count = write_static_search_index_js(STATIC_INDEX_JS_PATH)
    print(f"Generated {STATIC_INDEX_JS_PATH} with {count} items.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
