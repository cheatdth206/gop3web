"""Dynamic 1200x630 Open Graph PNG generator for DTHub (/api/og).

Uses strictly self-hosted Be Vietnam Pro TTFs bundled under `private_assets/fonts/`
(never relies on OS system fonts), applies input sanitization (90-char cap + HTML escape),
pixel-accurate multi-line text wrapping, DTHub brand gradient, logo mark, and right-hand price card.
"""

from __future__ import annotations

import html
import io
import os
import re
from functools import lru_cache
from pathlib import Path
from typing import Tuple
from urllib.parse import urlencode

from PIL import Image, ImageDraw, ImageFont

OG_WIDTH = 1200
OG_HEIGHT = 630
OG_MAX_TEXT_LEN = 90
OG_CACHE_CONTROL = "public, max-age=3600, s-maxage=86400, stale-while-revalidate=604800"

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
_FONT_BOLD_PATH = _PROJECT_ROOT / "private_assets" / "fonts" / "BeVietnamPro-Bold.ttf"
_FONT_MEDIUM_PATH = _PROJECT_ROOT / "private_assets" / "fonts" / "BeVietnamPro-Medium.ttf"

_BRAND_MARK_PATH = _PROJECT_ROOT / "private_assets" / "brand" / "dthub-mark-256.png"


@lru_cache(maxsize=4)
def _load_brand_mark(size: int) -> "Image.Image | None":
    """The DTHub logo mark (RGBA) resized to `size` px, or None if the file is not bundled."""
    try:
        with Image.open(_BRAND_MARK_PATH) as src:
            return src.convert("RGBA").resize((size, size), Image.LANCZOS)
    except (OSError, ValueError):
        return None


_CTRL_RE = re.compile(r"[\x00-\x1f\x7f]+")
_HTML_TAG_RE = re.compile(r"<[^>]*>")
_WS_RE = re.compile(r"\s+")

_TYPE_META: dict[str, tuple[str, str]] = {
    "service": ("DỊCH VỤ TỰ ĐỘNG 24/7", "GIÁ CHỈ TỪ"),
    "order": ("CHI TIẾT ĐƠN HÀNG", "GIÁ TRỊ ĐƠN"),
    "tool": ("CÔNG CỤ MIỄN PHÍ", "CHI PHÍ"),
    "default": ("DTHUB • HỆ THỐNG DỊCH VỤ SỐ", "BẢNG GIÁ"),
}


def sanitize_og_text(raw: str | None, *, fallback: str = "", max_len: int = OG_MAX_TEXT_LEN) -> str:
    """Strip HTML tags/control chars, escape unsafe characters, and cap at 90 chars."""
    text = str(raw or "")
    text = _HTML_TAG_RE.sub(" ", text)
    text = _CTRL_RE.sub(" ", text)
    text = _WS_RE.sub(" ", text).strip()
    if not text:
        text = fallback
    text = html.escape(text, quote=False)
    # Restore common safe Vietnamese punctuation if escaped (keep < > & escaped)
    limit = max(1, min(OG_MAX_TEXT_LEN, int(max_len)))
    if len(text) > limit:
        text = text[: max(1, limit - 1)].rstrip() + "…"
    return text


def normalize_og_type(raw: str | None) -> str:
    key = str(raw or "default").strip().lower()
    return key if key in _TYPE_META else "default"


def build_og_image_url(
    base_url: str,
    *,
    title: str = "",
    subtitle: str = "",
    price: str = "",
    og_type: str = "default",
) -> str:
    """Build sanitized /api/og URL when dynamic_og_image flag is enabled, else static fallback."""
    from config.features import is_feature_enabled

    origin = str(base_url or os.environ.get("APP_BASE_URL") or "https://dth206.vercel.app").strip().rstrip("/")
    if not is_feature_enabled("dynamic_og_image"):
        return f"{origin}/static/favicon.png"

    params: dict[str, str] = {}
    t = sanitize_og_text(title, fallback="DTHub — Dịch Vụ Số Tự Động 24/7")
    s = sanitize_og_text(subtitle, fallback="")
    p = sanitize_og_text(price, fallback="", max_len=40)
    tp = normalize_og_type(og_type)
    if t:
        params["title"] = t
    if s:
        params["subtitle"] = s
    if p:
        params["price"] = p
    if tp != "default":
        params["type"] = tp
    return f"{origin}/api/og?{urlencode(params)}"


@lru_cache(maxsize=32)
def _load_font(weight: str, size: int) -> ImageFont.FreeTypeFont:
    path = _FONT_BOLD_PATH if weight == "bold" else _FONT_MEDIUM_PATH
    if not path.is_file():
        raise FileNotFoundError(f"Missing self-hosted OG font: {path}")
    return ImageFont.truetype(str(path), size=size)


def _measure_text(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.FreeTypeFont) -> Tuple[int, int]:
    bbox = draw.textbbox((0, 0), text, font=font)
    return int(bbox[2] - bbox[0]), int(bbox[3] - bbox[1])


def _wrap_text(
    draw: ImageDraw.ImageDraw,
    text: str,
    font: ImageFont.FreeTypeFont,
    max_width: int,
    max_lines: int,
) -> list[str]:
    """Pixel-width word wrapper with character-level fallback so long text never clips."""
    words = text.split()
    if not words:
        return []
    lines: list[str] = []
    cur = ""
    idx = 0
    while idx < len(words):
        word = words[idx]
        candidate = f"{cur} {word}".strip() if cur else word
        w, _ = _measure_text(draw, candidate, font)
        if w <= max_width:
            cur = candidate
            idx += 1
        elif not cur:
            # Single overly long token -> trim smoothly to fit
            cut = word
            while len(cut) > 1 and _measure_text(draw, cut + "…", font)[0] > max_width:
                cut = cut[:-1]
            lines.append(cut + "…")
            idx += 1
            if len(lines) >= max_lines:
                return lines[:max_lines]
        else:
            lines.append(cur)
            cur = ""
            if len(lines) >= max_lines:
                break
    if cur and len(lines) < max_lines:
        lines.append(cur)
    elif idx < len(words) and lines:
        last = lines[-1]
        while len(last) > 1 and _measure_text(draw, last + "…", font)[0] > max_width:
            last = last[:-1].rstrip()
        lines[-1] = last.rstrip("…") + "…"
    return lines


def _fit_title_font_and_lines(
    draw: ImageDraw.ImageDraw,
    title: str,
    max_width: int,
    max_lines: int = 3,
) -> tuple[ImageFont.FreeTypeFont, list[str], int]:
    for sz in (54, 46, 40, 34):
        font = _load_font("bold", sz)
        lines = _wrap_text(draw, title, font, max_width, max_lines + 1)
        if len(lines) <= max_lines:
            return font, lines, int(sz * 1.24)
    font = _load_font("bold", 34)
    return font, _wrap_text(draw, title, font, max_width, max_lines), int(34 * 1.24)


def _fit_single_line_font(
    draw: ImageDraw.ImageDraw,
    text: str,
    max_width: int,
    sizes: tuple[int, ...] = (52, 44, 36, 30, 24),
) -> tuple[ImageFont.FreeTypeFont, str]:
    for sz in sizes:
        font = _load_font("bold", sz)
        if _measure_text(draw, text, font)[0] <= max_width:
            return font, text
    font = _load_font("bold", sizes[-1])
    trimmed = text
    while len(trimmed) > 1 and _measure_text(draw, trimmed + "…", font)[0] > max_width:
        trimmed = trimmed[:-1].rstrip()
    return font, trimmed + "…"


@lru_cache(maxsize=1)
def _build_gradient_base() -> bytes:
    """Pre-render crisp DTHub brand gradient canvas (1200x630) fast for Vercel cold starts."""
    sw, sh = 240, 126
    small = Image.new("RGB", (sw, sh))
    px = small.load()
    # Brand gradient: Night Indigo (#191640) -> Brand Violet (#6459DB) with warm pink touch at top-right
    for y in range(sh):
        ty = y / float(sh - 1)
        for x in range(sw):
            tx = x / float(sw - 1)
            t = min(1.0, max(0.0, tx * 0.68 + ty * 0.32))
            r = int(25 + (100 - 25) * t)
            g = int(22 + (89 - 22) * t)
            b = int(64 + (219 - 64) * t)
            dx = tx - 0.92
            dy = ty - 0.14
            dist2 = dx * dx + dy * dy
            if dist2 < 0.25:
                glow = (1.0 - dist2 / 0.25) ** 2 * 0.32
                r = min(255, int(r + (255 - r) * glow))
                g = min(255, int(g + (61 - g) * glow))
                b = min(255, int(b + (154 - b) * glow))
            px[x, y] = (r, g, b)
    img = small.resize((OG_WIDTH, OG_HEIGHT), Image.Resampling.BILINEAR)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def render_og_png(
    *,
    title: str = "",
    subtitle: str = "",
    price: str = "",
    og_type: str = "default",
) -> bytes:
    """Render a 1200x630 dynamic Open Graph PNG image with self-hosted Be Vietnam Pro fonts."""
    clean_type = normalize_og_type(og_type)
    badge_label, price_kicker = _TYPE_META[clean_type]
    clean_title = sanitize_og_text(title, fallback="DTHub — Dịch Vụ Số Tự Động 24/7")
    clean_sub = sanitize_og_text(
        subtitle,
        fallback="Tăng Hot Liên Quân • Locket Gold • Dịch Vụ MXH Tự Động 24/7",
    )
    clean_price = sanitize_og_text(price, fallback="", max_len=40)

    img = Image.open(io.BytesIO(_build_gradient_base())).convert("RGBA")
    draw = ImageDraw.Draw(img)

    # Subtle structural paper-card frame
    draw.rounded_rectangle((36, 36, OG_WIDTH - 36, OG_HEIGHT - 36), radius=28, outline=(255, 255, 255, 48), width=2)

    # Top-left: DTHub emblem + wordmark + category badge
    mark = _load_brand_mark(56)
    if mark is not None:
        img.alpha_composite(mark, (72, 68))
    else:  # brand file missing from the bundle: keep the old plain emblem rather than failing the image
        draw.rounded_rectangle((72, 68, 128, 124), radius=14, fill=(255, 255, 255, 255))
        logo_d_font = _load_font("bold", 34)
        draw.text((86, 73), "D", font=logo_d_font, fill=(100, 89, 219, 255))
        draw.ellipse((110, 104, 120, 114), fill=(255, 61, 154, 255))

    wordmark_font = _load_font("bold", 36)
    draw.text((144, 74), "DTHub", font=wordmark_font, fill=(255, 255, 255, 255))

    badge_font = _load_font("bold", 17)
    bw, bh = _measure_text(draw, badge_label, badge_font)
    badge_x = 304
    draw.rounded_rectangle(
        (badge_x, 78, badge_x + bw + 32, 78 + bh + 18),
        radius=999,
        fill=(255, 255, 255, 34),
        outline=(255, 255, 255, 92),
        width=1,
    )
    draw.text((badge_x + 16, 85), badge_label, font=badge_font, fill=(244, 242, 255, 255))

    # Content layout: left text column + optional prominent right price card
    has_price = bool(clean_price)
    left_x = 72
    left_max_w = 665 if has_price else 1040

    title_font, title_lines, title_lh = _fit_title_font_and_lines(draw, clean_title, left_max_w, max_lines=3)
    y_cursor = 178
    for line in title_lines:
        draw.text((left_x, y_cursor), line, font=title_font, fill=(255, 255, 255, 255))
        y_cursor += title_lh

    if clean_sub:
        sub_font = _load_font("medium", 25)
        sub_lines = _wrap_text(draw, clean_sub, sub_font, left_max_w, max_lines=2)
        y_cursor += 16
        for sline in sub_lines:
            draw.text((left_x, y_cursor), sline, font=sub_font, fill=(224, 220, 255, 255))
            y_cursor += 35

    if has_price:
        card_x1, card_y1, card_x2, card_y2 = 772, 174, 1128, 468
        # Solid shadow offset (Anime Giay style)
        draw.rounded_rectangle((card_x1 + 8, card_y1 + 10, card_x2 + 8, card_y2 + 10), radius=24, fill=(14, 11, 42, 130))
        draw.rounded_rectangle((card_x1, card_y1, card_x2, card_y2), radius=24, fill=(255, 255, 255, 255), outline=(39, 37, 58, 255), width=3)

        kicker_font = _load_font("bold", 17)
        kw, kh = _measure_text(draw, price_kicker, kicker_font)
        draw.rounded_rectangle((card_x1 + 28, card_y1 + 28, card_x1 + 28 + kw + 24, card_y1 + 28 + kh + 14), radius=999, fill=(236, 233, 255, 255))
        draw.text((card_x1 + 40, card_y1 + 34), price_kicker, font=kicker_font, fill=(82, 70, 196, 255))

        price_font, fitted_price = _fit_single_line_font(draw, clean_price, (card_x2 - card_x1) - 56)
        draw.text((card_x1 + 28, card_y1 + 108), fitted_price, font=price_font, fill=(20, 18, 31, 255))

        note_font = _load_font("medium", 19)
        draw.text((card_x1 + 28, card_y2 - 74), "VietQR tự động 24/7", font=note_font, fill=(60, 56, 86, 255))
        draw.text((card_x1 + 28, card_y2 - 46), "Xử lý nhanh • Minh bạch", font=note_font, fill=(107, 103, 135, 255))

    # Footer bar
    draw.line((72, OG_HEIGHT - 102, OG_WIDTH - 72, OG_HEIGHT - 102), fill=(255, 255, 255, 56), width=1)
    foot_bold = _load_font("bold", 22)
    foot_med = _load_font("medium", 20)
    draw.text((72, OG_HEIGHT - 84), "dth206.vercel.app", font=foot_bold, fill=(255, 255, 255, 255))
    right_tag = "Tự động 24/7 • VietQR • Bảo hành rõ ràng"
    rw, _ = _measure_text(draw, right_tag, foot_med)
    draw.text((OG_WIDTH - 72 - rw, OG_HEIGHT - 82), right_tag, font=foot_med, fill=(224, 220, 255, 255))

    out = io.BytesIO()
    img.convert("RGB").save(out, format="PNG", optimize=True)
    return out.getvalue()
