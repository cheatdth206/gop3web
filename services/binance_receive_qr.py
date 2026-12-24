"""Optional Binance personal receive QR for the existing manual USDT workflow.

The image is provisioned outside Git. Bind it to the configured recipient so
changing the Pay ID cannot leave a QR for a previous recipient in circulation.
No transfers, payment confirmation or wallet credit are performed here.
"""
from __future__ import annotations

import base64
import io
import json
import os
from PIL import Image, UnidentifiedImageError

ENV_KEY = "BINANCE_PAY_RECEIVE_QR"
MAX_BASE64 = 50_000


def get_binance_receive_qr(pay_id: str) -> str:
    """Return only a bounded, valid configured PNG for this precise Pay ID."""
    raw = os.environ.get(ENV_KEY, "")
    if not raw or len(raw) > MAX_BASE64 + 500 or not pay_id:
        return ""
    try:
        cfg = json.loads(raw)
        if not isinstance(cfg, dict) or cfg.get("pay_id") != str(pay_id).strip():
            return ""
        b64 = cfg.get("png_b64")
        if not isinstance(b64, str) or not b64 or len(b64) > MAX_BASE64:
            return ""
        data = base64.b64decode(b64, validate=True)
        with Image.open(io.BytesIO(data)) as im:
            if im.format != "PNG" or not (200 <= im.width <= 1024 and 200 <= im.height <= 1024):
                return ""
            im.verify()
        return "data:image/png;base64," + b64
    except (ValueError, TypeError, OSError, UnidentifiedImageError, Image.DecompressionBombError):
        return ""
