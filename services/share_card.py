"""#137 Product Share Card (1080x1080 PNG) & #138 Short Link QR + Printable A4 PDF generator.

Uses Pillow + self-hosted Be Vietnam Pro TTF fonts + qrcode (zero AI image calls, 100% real DB prices).
"""

from __future__ import annotations

import io
import secrets
from functools import lru_cache
from pathlib import Path
from typing import Any

import qrcode
from PIL import Image, ImageDraw, ImageFont

from services.ai_common import InMemoryHashCache, compute_input_hash
from services.catalog_registry import DEFAULT_PUBLIC_BASE_URL
from services.marketing_blog import resolve_service_snapshot

CARD_SIZE = 1080
SHARE_CARD_CACHE = InMemoryHashCache(ttl_seconds=86400.0, max_entries=128)
SHARE_CARD_CACHE_CONTROL = "public, max-age=86400, s-maxage=86400, stale-while-revalidate=604800"

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
_FONT_BOLD = _PROJECT_ROOT / "private_assets" / "fonts" / "BeVietnamPro-Bold.ttf"
_FONT_MEDIUM = _PROJECT_ROOT / "private_assets" / "fonts" / "BeVietnamPro-Medium.ttf"

_STYLES: dict[str, dict[str, tuple[int, int, int]]] = {
    "brand": {
        "bg_top": (30, 27, 75),
        "bg_bottom": (79, 70, 229),
        "card_bg": (255, 255, 255),
        "title": (15, 23, 42),
        "sub": (71, 85, 105),
        "accent": (79, 70, 229),
        "price_bg": (238, 242, 255),
        "header_fg": (255, 255, 255),
    },
    "light": {
        "bg_top": (248, 250, 252),
        "bg_bottom": (226, 232, 240),
        "card_bg": (255, 255, 255),
        "title": (15, 23, 42),
        "sub": (71, 85, 105),
        "accent": (37, 99, 235),
        "price_bg": (239, 246, 255),
        "header_fg": (15, 23, 42),
    },
    "dark": {
        "bg_top": (9, 9, 11),
        "bg_bottom": (24, 24, 27),
        "card_bg": (39, 39, 42),
        "title": (250, 250, 250),
        "sub": (212, 212, 216),
        "accent": (129, 140, 248),
        "price_bg": (49, 46, 129),
        "header_fg": (250, 250, 250),
    },
}

_SHORT_CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
_BANNED_SHORT_SUBSTRINGS = ("SEX", "FUK", "DM", "CLM", "VCL", "XXX", "ASS", "DIE", "BAD")


@lru_cache(maxsize=32)
def _load_font(weight: str, size: int) -> ImageFont.FreeTypeFont:
    path = _FONT_BOLD if weight == "bold" else _FONT_MEDIUM
    if path.is_file():
        return ImageFont.truetype(str(path), size=size)
    return ImageFont.load_default()  # type: ignore[return-value]


def _wrap(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.FreeTypeFont, max_w: int, max_lines: int) -> list[str]:
    words = str(text or "").split()
    lines: list[str] = []
    cur = ""
    for w in words:
        cand = f"{cur} {w}".strip() if cur else w
        bbox = draw.textbbox((0, 0), cand, font=font)
        if (bbox[2] - bbox[0]) <= max_w:
            cur = cand
        else:
            if cur:
                lines.append(cur)
            cur = w
            if len(lines) >= max_lines:
                break
    if cur and len(lines) < max_lines:
        lines.append(cur)
    return lines[:max_lines]


def make_qr_image(url: str, *, box_size: int = 8, border: int = 2) -> Image.Image:
    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=box_size,
        border=border,
    )
    qr.add_data(url)
    qr.make(fit=True)
    return qr.make_image(fill_color="black", back_color="white").convert("RGB")


def generate_share_card_png(
    service_slug: str,
    *,
    style: str = "brand",
    base_url: str = DEFAULT_PUBLIC_BASE_URL,
) -> bytes | None:
    """Render 1080x1080 PNG share card with real DB pricing & scannable QR. Returns None if slug unknown."""
    snap = resolve_service_snapshot(service_slug, base_url=base_url)
    if not snap:
        return None

    style_key = style if style in _STYLES else "brand"
    pal = _STYLES[style_key]
    origin = base_url.rstrip("/")
    target_url = f"{origin}{snap['service_url']}"
    price_text = snap.get("price_range") or (
        snap["pricing_rows"][0]["price_formatted"] if snap.get("pricing_rows") else "Xem bảng giá"
    )

    cache_key = compute_input_hash(
        "share_card_1080",
        {"slug": snap["slug"], "style": style_key, "price": price_text, "name": snap["name"], "url": target_url},
    )
    cached = SHARE_CARD_CACHE.get(cache_key)
    if isinstance(cached, bytes):
        return cached

    img = Image.new("RGB", (CARD_SIZE, CARD_SIZE), pal["bg_top"])
    draw = ImageDraw.Draw(img)

    # Vertical gradient backdrop
    r1, g1, b1 = pal["bg_top"]
    r2, g2, b2 = pal["bg_bottom"]
    for y in range(CARD_SIZE):
        ratio = y / float(CARD_SIZE - 1)
        c = (
            int(r1 + (r2 - r1) * ratio),
            int(g1 + (g2 - g1) * ratio),
            int(b1 + (b2 - b1) * ratio),
        )
        draw.line([(0, y), (CARD_SIZE, y)], fill=c)

    # Header brand badge
    font_brand = _load_font("bold", 40)
    font_tag = _load_font("medium", 26)
    draw.text((72, 56), "DTHUB.VN", fill=pal["header_fg"], font=font_brand)
    draw.text((72, 108), "Dịch vụ số tự động 24/7 • Minh bạch • Nhanh chóng", fill=pal["header_fg"], font=font_tag)

    # Main rounded white/dark card
    draw.rounded_rectangle([56, 174, CARD_SIZE - 56, CARD_SIZE - 56], radius=40, fill=pal["card_bg"])

    # Service title
    font_title = _load_font("bold", 54)
    title_lines = _wrap(draw, snap["name"], font_title, CARD_SIZE - 200, 2)
    y_cur = 224
    for line in title_lines:
        draw.text((100, y_cur), line, fill=pal["title"], font=font_title)
        y_cur += 68

    # Price pill box
    y_cur += 16
    draw.rounded_rectangle([100, y_cur, CARD_SIZE - 100, y_cur + 116], radius=24, fill=pal["price_bg"])
    font_price_lbl = _load_font("medium", 24)
    font_price_val = _load_font("bold", 46)
    draw.text((132, y_cur + 16), "GIÁ NIÊM YẾT TỪ HỆ THỐNG", fill=pal["sub"], font=font_price_lbl)
    draw.text((132, y_cur + 50), str(price_text)[:36], fill=pal["accent"], font=font_price_val)
    y_cur += 148

    # Highlights
    font_bullet = _load_font("medium", 28)
    bullets = snap.get("highlights") or [
        "Xử lý tự động 24/7, rõ ràng trạng thái từng bước",
        "Hỗ trợ nhanh qua Zalo & Telegram khi cần",
        "Giá hiển thị đồng bộ trực tiếp từ hệ thống DTHub",
    ]
    for b in bullets[:3]:
        wrapped = _wrap(draw, f"✓  {b}", font_bullet, CARD_SIZE - 220, 1)
        if wrapped:
            draw.text((100, y_cur), wrapped[0], fill=pal["sub"], font=font_bullet)
            y_cur += 48

    # Bottom QR + scan CTA strip
    qr_img = make_qr_image(target_url, box_size=8, border=2).resize((230, 230), Image.Resampling.NEAREST)
    qr_x = CARD_SIZE - 100 - 230
    qr_y = CARD_SIZE - 100 - 230
    draw.rounded_rectangle([qr_x - 14, qr_y - 14, qr_x + 244, qr_y + 244], radius=20, fill=(255, 255, 255))
    img.paste(qr_img, (qr_x, qr_y))

    font_cta = _load_font("bold", 34)
    font_url = _load_font("medium", 24)
    draw.text((100, qr_y + 36), "Quét mã QR để đặt ngay", fill=pal["title"], font=font_cta)
    draw.text((100, qr_y + 92), "Truy cập trực tiếp trang dịch vụ:", fill=pal["sub"], font=font_url)
    draw.text((100, qr_y + 132), target_url.replace("https://", "")[:42], fill=pal["accent"], font=font_url)

    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    png_bytes = buf.getvalue()
    SHARE_CARD_CACHE.set(cache_key, png_bytes)
    return png_bytes


def generate_short_code(length: int = 6, existing_checker=None) -> str:
    """Generate a 6-char safe, non-profane, collision-free short link code."""
    for _ in range(80):
        code = "".join(secrets.choice(_SHORT_CODE_ALPHABET) for _ in range(max(4, min(10, length))))
        if any(bad in code for bad in _BANNED_SHORT_SUBSTRINGS):
            continue
        if existing_checker and existing_checker(code):
            continue
        return code
    return secrets.token_hex(3).upper()


def generate_a4_qr_cards_pdf(cards: list[dict[str, Any]]) -> bytes:
    """Render printable A4 sheet (4 cards per page with cut guides) as PDF using Pillow."""
    # A4 at 150 DPI = 1240 x 1754 px
    page_w, page_h = 1240, 1754
    margin = 60
    gap = 40
    card_w = (page_w - margin * 2 - gap) // 2
    card_h = (page_h - margin * 2 - gap) // 2

    font_h = _load_font("bold", 30)
    font_p = _load_font("bold", 34)
    font_u = _load_font("medium", 22)
    font_brand = _load_font("bold", 22)

    pages: list[Image.Image] = []
    chunks = [cards[i : i + 4] for i in range(0, max(1, len(cards)), 4)]
    for chunk in chunks:
        page = Image.new("RGB", (page_w, page_h), (255, 255, 255))
        draw = ImageDraw.Draw(page)

        # Dashed cut guide center lines
        mid_x = page_w // 2
        mid_y = page_h // 2
        for y in range(20, page_h - 20, 24):
            draw.line([(mid_x, y), (mid_x, min(page_h - 20, y + 12))], fill=(180, 180, 180), width=2)
        for x in range(20, page_w - 20, 24):
            draw.line([(x, mid_y), (min(page_w - 20, x + 12), mid_y)], fill=(180, 180, 180), width=2)

        for idx, card in enumerate(chunk):
            col = idx % 2
            row = idx // 2
            x0 = margin + col * (card_w + gap)
            y0 = margin + row * (card_h + gap)
            x1 = x0 + card_w
            y1 = y0 + card_h
            draw.rounded_rectangle([x0, y0, x1, y1], radius=24, outline=(148, 163, 184), width=3)
            draw.text((x0 + 28, y0 + 26), "DTHUB.VN", fill=(79, 70, 229), font=font_brand)

            title_lines = _wrap(draw, str(card.get("title") or "Dịch vụ DTHub"), font_h, card_w - 56, 2)
            ty = y0 + 70
            for ln in title_lines:
                draw.text((x0 + 28, ty), ln, fill=(15, 23, 42), font=font_h)
                ty += 40

            price_str = str(card.get("price") or "Xem giá trên web")
            draw.text((x0 + 28, ty + 14), price_str[:28], fill=(37, 99, 235), font=font_p)

            short_url = str(card.get("short_url") or DEFAULT_PUBLIC_BASE_URL)
            qr_img = make_qr_image(short_url, box_size=8, border=2).resize((300, 300), Image.Resampling.NEAREST)
            qr_x = x0 + (card_w - 300) // 2
            qr_y = y0 + 250
            page.paste(qr_img, (qr_x, qr_y))

            draw.text((x0 + 28, y1 - 110), "Quét QR hoặc truy cập:", fill=(71, 85, 105), font=font_u)
            draw.text((x0 + 28, y1 - 74), short_url.replace("https://", "")[:38], fill=(15, 23, 42), font=font_u)

        pages.append(page)

    buf = io.BytesIO()
    pages[0].save(buf, format="PDF", resolution=150.0, save_all=True, append_images=pages[1:])
    return buf.getvalue()
