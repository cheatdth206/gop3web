"""Playwright 1920x1080 landscape screen recorder for DTHub walkthrough video.

Reads `video_output/audio/audio_manifest.json` to ensure every sync_anchor
segment lasts at least as long as its voiceover cues + pause, captures real
user interactions on https://dth206.vercel.app/ at 1920x1080, exports
`raw_1920x1080.webm` and `raw_timestamps.json`, and extracts 3 verification
frames for QA.
"""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from playwright.async_api import Locator, Page, async_playwright

TARGET_URL = "https://dth206.vercel.app/"
VIEWPORT = {"width": 1920, "height": 1080}

TEST_UID = "4300808049198193"
TEST_LOCKET = "dth206"
TEST_MXH_URL = "https://www.tiktok.com/@user.tuanhung"
TEST_ZALO = "0912345678"
TEST_LOOKUP_CODE = "HL94U2TI"

ROOT_DIR = Path(__file__).resolve().parents[2]
VIDEO_OUTPUT_DIR = ROOT_DIR / "video_output"
MANIFEST_PATH = VIDEO_OUTPUT_DIR / "audio" / "audio_manifest.json"
RAW_DIR = VIDEO_OUTPUT_DIR / "raw_landscape"
OUTPUT_WEBM = RAW_DIR / "raw_1920x1080.webm"
TIMESTAMPS_PATH = RAW_DIR / "raw_timestamps.json"

SCENE_NAMES = {
    "scene_1": "Cảnh 1: Trang chủ & Tiện ích nhanh",
    "scene_2": "Cảnh 2: Lên đơn Tăng Hot Liên Quân & VietQR",
    "scene_3": "Cảnh 3: Locket Gold, MXH & Giỏ hàng gộp",
    "scene_4": "Cảnh 4: Tra cứu đơn hàng thời gian thực",
    "scene_5": "Cảnh 5: Free Tools, Top Đại Gia, GiftCode & Hướng dẫn",
}


@dataclass
class CursorState:
    """Tracks current synthetic mouse coordinates and 1px jitter polarity."""

    x: float = 960.0
    y: float = 540.0
    jitter_sign: int = 1


def resolve_binary(manifest: dict[str, Any], key: str, fallback_name: str) -> str:
    """Resolve ffmpeg/ffprobe binary path from manifest, video_output/bin, or PATH."""
    candidate = str(manifest.get(key) or "").strip()
    if candidate and Path(candidate).exists():
        return candidate
    local_bin = VIDEO_OUTPUT_DIR / "bin" / f"{fallback_name}.exe"
    if local_bin.exists():
        return str(local_bin)
    which_hit = shutil.which(fallback_name)
    if which_hit:
        return which_hit
    if fallback_name == "ffprobe":
        ffmpeg_cand = resolve_binary(manifest, "ffmpeg_path", "ffmpeg")
        sibling = Path(ffmpeg_cand).with_name("ffprobe.exe" if os.name == "nt" else "ffprobe")
        if sibling.exists():
            return str(sibling)
    raise FileNotFoundError(f"Cannot locate {fallback_name} binary (checked manifest[{key!r}], video_output/bin, PATH).")


def load_manifest_durations(manifest_path: Path) -> tuple[dict[str, Any], dict[str, float]]:
    """Load audio_manifest.json and extract minimum required duration per sync_anchor."""
    if not manifest_path.exists():
        raise FileNotFoundError(f"Missing audio manifest: {manifest_path}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    anchor_mins: dict[str, float] = {}

    raw_anchors = manifest.get("anchors")
    if isinstance(raw_anchors, dict):
        for anchor_id, info in raw_anchors.items():
            if isinstance(info, dict):
                val = info.get("min_duration_sec") or info.get("duration_sec") or 0.0
                anchor_mins[anchor_id] = max(anchor_mins.get(anchor_id, 0.0), float(val))
            elif isinstance(info, (int, float)):
                anchor_mins[anchor_id] = max(anchor_mins.get(anchor_id, 0.0), float(info))
    elif isinstance(raw_anchors, list):
        for item in raw_anchors:
            if isinstance(item, dict):
                aid = str(item.get("id") or item.get("anchor") or item.get("sync_anchor") or "").strip()
                if aid:
                    val = item.get("min_duration_sec") or item.get("duration_sec") or 0.0
                    anchor_mins[aid] = max(anchor_mins.get(aid, 0.0), float(val))

    cue_sums: dict[str, float] = {}
    cue_lists: list[list[dict[str, Any]]] = []
    if isinstance(manifest.get("cues"), list):
        cue_lists.append(manifest["cues"])
    if isinstance(manifest.get("scenes"), list):
        for scene in manifest["scenes"]:
            if isinstance(scene, dict) and isinstance(scene.get("cues"), list):
                cue_lists.append(scene["cues"])

    for cues in cue_lists:
        for cue in cues:
            if not isinstance(cue, dict):
                continue
            aid = str(cue.get("sync_anchor") or "").strip()
            if not aid:
                continue
            dur = float(cue.get("duration_sec") or 0.0)
            pause = float(cue.get("pause_after_sec") or 0.0)
            cue_sums[aid] = cue_sums.get(aid, 0.0) + dur + pause

    for aid, total in cue_sums.items():
        anchor_mins[aid] = max(anchor_mins.get(aid, 0.0), total)

    return manifest, anchor_mins


async def hold_with_jitter(
    page: Page,
    duration_sec: float,
    cursor: CursorState,
    interval_sec: float = 0.38,
) -> None:
    """Sleep for `duration_sec` while nudging mouse 1px periodically so VP8 encodes all frames."""
    if duration_sec <= 0:
        return
    deadline = time.monotonic() + duration_sec
    while True:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        await asyncio.sleep(min(interval_sec, remaining))
        cursor.jitter_sign *= -1
        nx = max(10.0, min(1910.0, cursor.x + cursor.jitter_sign))
        await page.mouse.move(nx, cursor.y, steps=1)
        cursor.x = nx


async def smooth_scroll_to_y(
    page: Page,
    target_y: float,
    cursor: CursorState,
    steps: int = 16,
    step_delay: float = 0.024,
) -> None:
    """Smoothly scroll window vertically to `target_y` without sudden jumps."""
    cur_y, max_y = await page.evaluate(
        "() => [window.scrollY, Math.max(0, document.documentElement.scrollHeight - window.innerHeight)]"
    )
    clamped = max(0.0, min(float(max_y), float(target_y)))
    delta = clamped - float(cur_y)
    if abs(delta) < 6:
        return
    for i in range(1, steps + 1):
        t = i / steps
        # Ease in-out cubic
        ease = 3 * t * t - 2 * t * t * t
        y_pos = float(cur_y) + delta * ease
        await page.evaluate("(y) => window.scrollTo({ top: y, behavior: 'instant' })", y_pos)
        await asyncio.sleep(step_delay)
    cursor.jitter_sign *= -1
    await page.mouse.move(max(10.0, min(1910.0, cursor.x + cursor.jitter_sign)), cursor.y, steps=1)


async def smooth_scroll_locator(
    page: Page,
    locator: Locator,
    cursor: CursorState,
    offset_from_top: float = 280.0,
) -> None:
    """Scroll smoothly until `locator` sits comfortably around `offset_from_top` px from top."""
    await locator.wait_for(state="attached", timeout=15000)
    target_y = await locator.evaluate(
        """(el, offset) => {
            const rect = el.getBoundingClientRect();
            return window.scrollY + rect.top - offset;
        }""",
        offset_from_top,
    )
    await smooth_scroll_to_y(page, float(target_y), cursor)
    await asyncio.sleep(0.12)


async def move_to_locator(
    page: Page,
    locator: Locator,
    cursor: CursorState,
    steps: int = 15,
    offset_from_top: float = 340.0,
) -> tuple[float, float]:
    """Ensure locator is in view and move the mouse cursor smoothly to its center."""
    await smooth_scroll_locator(page, locator, cursor, offset_from_top=offset_from_top)
    box = await locator.bounding_box()
    if not box:
        await locator.scroll_into_view_if_needed()
        await asyncio.sleep(0.12)
        box = await locator.bounding_box()
    if not box:
        raise RuntimeError(f"Element has no bounding box: {locator}")
    tx = box["x"] + box["width"] / 2.0
    ty = box["y"] + box["height"] / 2.0
    await page.mouse.move(tx, ty, steps=steps)
    cursor.x, cursor.y = tx, ty
    return tx, ty


async def click_smooth(
    page: Page,
    locator: Locator,
    cursor: CursorState,
    steps: int = 15,
    pause_after: float = 0.22,
    offset_from_top: float = 340.0,
) -> None:
    """Move smoothly to `locator`, click it, and pause briefly."""
    await move_to_locator(page, locator, cursor, steps=steps, offset_from_top=offset_from_top)
    await page.mouse.down()
    await asyncio.sleep(0.05)
    await page.mouse.up()
    await hold_with_jitter(page, pause_after, cursor)


async def type_smooth(
    page: Page,
    locator: Locator,
    text: str,
    cursor: CursorState,
    delay_ms: int = 40,
    clear_first: bool = True,
    offset_from_top: float = 340.0,
) -> None:
    """Click `locator`, optionally clear existing value, and type with realistic delay."""
    await click_smooth(page, locator, cursor, steps=15, pause_after=0.12, offset_from_top=offset_from_top)
    if clear_first:
        await page.keyboard.press("Control+A")
        await page.keyboard.press("Backspace")
        await asyncio.sleep(0.06)
    await locator.press_sequentially(text, delay=delay_ms)
    await hold_with_jitter(page, 0.18, cursor)


class AnchorRecorder:
    """Tracks wall-clock timestamps for scenes and sync_anchors relative to video start."""

    def __init__(self, rec_t0: float, anchor_mins: dict[str, float]) -> None:
        self.rec_t0 = rec_t0
        self.anchor_mins = anchor_mins
        self.anchors: dict[str, dict[str, float]] = {}
        self.scenes: dict[str, dict[str, Any]] = {}
        self._active_anchor_t0: float | None = None
        self._active_anchor_id: str | None = None

    def now_sec(self) -> float:
        return round(time.monotonic() - self.rec_t0, 3)

    def start_scene(self, scene_id: str) -> None:
        self.scenes[scene_id] = {
            "id": scene_id,
            "name": SCENE_NAMES.get(scene_id, scene_id),
            "start_sec": self.now_sec(),
            "end_sec": 0.0,
            "duration_sec": 0.0,
        }

    def end_scene(self, scene_id: str) -> None:
        end_s = self.now_sec()
        sc = self.scenes[scene_id]
        sc["end_sec"] = end_s
        sc["duration_sec"] = round(end_s - sc["start_sec"], 3)

    def start_anchor(self, anchor_id: str) -> None:
        self._active_anchor_id = anchor_id
        self._active_anchor_t0 = time.monotonic()
        self.anchors[anchor_id] = {
            "start_sec": round(self._active_anchor_t0 - self.rec_t0, 3),
            "end_sec": 0.0,
            "duration_sec": 0.0,
            "min_required_sec": round(self.anchor_mins.get(anchor_id, 0.0), 3),
        }

    async def end_anchor(
        self,
        page: Page,
        cursor: CursorState,
        anchor_id: str,
        explicit_min_sec: float = 0.0,
        buffer_sec: float = 0.25,
    ) -> None:
        if self._active_anchor_id != anchor_id or self._active_anchor_t0 is None:
            raise RuntimeError(f"Anchor mismatch: expected {self._active_anchor_id}, got {anchor_id}")
        target_dur = max(self.anchor_mins.get(anchor_id, 0.0) + buffer_sec, explicit_min_sec)
        elapsed = time.monotonic() - self._active_anchor_t0
        if elapsed < target_dur:
            await hold_with_jitter(page, target_dur - elapsed, cursor)
        end_t = time.monotonic()
        rec = self.anchors[anchor_id]
        rec["end_sec"] = round(end_t - self.rec_t0, 3)
        rec["duration_sec"] = round(rec["end_sec"] - rec["start_sec"], 3)
        self._active_anchor_id = None
        self._active_anchor_t0 = None


async def accept_privacy_consent_if_visible(page: Page, scope: str, cursor: CursorState) -> None:
    """Tick the privacy consent checkbox only if it is visible and not yet checked."""
    cb = page.locator(f"#privacyConsentCb_{scope}")
    if await cb.count() > 0 and await cb.is_visible():
        if not await cb.is_checked():
            await click_smooth(page, page.locator(f"label[for='privacyConsentCb_{scope}']"), cursor)


async def open_drawer_and_switch_tab(page: Page, drawer_btn_selector: str, cursor: CursorState) -> None:
    """Open hamburger navigation drawer and click the target tab button."""
    await smooth_scroll_to_y(page, 0.0, cursor)
    await click_smooth(page, page.locator("#dthMenuToggleBtn"), cursor, pause_after=0.35, offset_from_top=40.0)
    await page.locator("#dthSideDrawer").wait_for(state="visible", timeout=5000)
    btn = page.locator(drawer_btn_selector)
    await click_smooth(page, btn, cursor, pause_after=0.35, offset_from_top=200.0)


async def run_recording() -> dict[str, Any]:
    """Execute full 5-scene real Chromium recording and return metadata dictionary."""
    manifest, anchor_mins = load_manifest_durations(MANIFEST_PATH)
    ffprobe_bin = resolve_binary(manifest, "ffprobe_path", "ffprobe")
    ffmpeg_bin = resolve_binary(manifest, "ffmpeg_path", "ffmpeg")

    RAW_DIR.mkdir(parents=True, exist_ok=True)
    for old_webm in RAW_DIR.glob("*.webm"):
        old_webm.unlink()

    cursor = CursorState()
    maintenance_notes: list[str] = []
    created_order_code = ""

    async with async_playwright() as pw:
        browser = await pw.chromium.launch(
            headless=True,
            args=[
                "--disable-blink-features=AutomationControlled",
                "--autoplay-policy=no-user-gesture-required",
            ],
        )
        context = await browser.new_context(
            viewport=VIEWPORT,
            locale="vi-VN",
            timezone_id="Asia/Ho_Chi_Minh",
            record_video_dir=str(RAW_DIR),
            record_video_size=VIEWPORT,
        )

        rec_t0 = time.monotonic()
        page = await context.new_page()
        video = page.video

        await page.goto(TARGET_URL, wait_until="domcontentloaded", timeout=30000)
        await page.locator("#mainServiceNav").wait_for(state="visible", timeout=15000)
        await page.evaluate("() => document.fonts ? document.fonts.ready : Promise.resolve()")
        await asyncio.sleep(0.6)

        # Close BẢN TIN DTH popup if shown (short ~2s timeout)
        ann_modal = page.locator("#popupAnnouncementModal")
        try:
            await ann_modal.wait_for(state="visible", timeout=2000)
            close_ann_btn = ann_modal.locator(".btn-announcement-close")
            if await close_ann_btn.is_visible():
                await click_smooth(page, close_ann_btn, cursor, steps=10, pause_after=0.25)
                await ann_modal.wait_for(state="hidden", timeout=3000)
        except Exception:
            pass

        await hold_with_jitter(page, 0.35, cursor)
        trim_start_sec = round(time.monotonic() - rec_t0, 3)
        tracker = AnchorRecorder(rec_t0, anchor_mins)

        # ==============================================================
        # CẢNH 1: Trang chủ, tab dịch vụ, TIỆN ÍCH NHANH
        # ==============================================================
        tracker.start_scene("scene_1")
        tracker.start_anchor("s1_start")
        for tab_sel in ("#tab-hotlike", "#tab-locket", "#tab-mxh", "#tab-chungsuc", "#tab-premium"):
            loc = page.locator(tab_sel)
            if await loc.count() > 0 and await loc.is_visible():
                await move_to_locator(page, loc, cursor, steps=15, offset_from_top=120.0)
                await hold_with_jitter(page, 0.25, cursor)
        await move_to_locator(page, page.locator("#tab-hotlike"), cursor, steps=15, offset_from_top=120.0)
        await tracker.end_anchor(page, cursor, "s1_start")

        tracker.start_anchor("s1_quick")
        utility_shell = page.locator("#utilityStripShell")
        is_collapsed = await utility_shell.evaluate("el => el.classList.contains('is-collapsed')")
        if is_collapsed:
            await click_smooth(page, page.locator("#utilityStripToggle"), cursor, steps=15, pause_after=0.35, offset_from_top=150.0)
        await smooth_scroll_locator(page, utility_shell, cursor, offset_from_top=140.0)
        if await page.locator("#dthSmartClipboardMount").is_visible():
            await move_to_locator(page, page.locator("#dthSmartClipboardMount"), cursor, steps=15, offset_from_top=140.0)
            await hold_with_jitter(page, 0.45, cursor)
        if await page.locator("#vipAboveFoldStrip").is_visible():
            await move_to_locator(page, page.locator("#vipAboveFoldStrip"), cursor, steps=15, offset_from_top=140.0)
        await tracker.end_anchor(page, cursor, "s1_quick")
        tracker.end_scene("scene_1")

        # ==============================================================
        # CẢNH 2: Tăng Hot Liên Quân + Gift 3D + Modal VietQR
        # ==============================================================
        tracker.start_scene("scene_2")
        tracker.start_anchor("s2_start")
        await click_smooth(page, page.locator("#tab-hotlike"), cursor, steps=15, pause_after=0.25, offset_from_top=80.0)
        await type_smooth(page, page.locator("#hotLikeUid"), TEST_UID, cursor, delay_ms=45)
        await click_smooth(page, page.locator("#btnCheckHotUid"), cursor, steps=15, pause_after=0.3)

        uid_res = page.locator("#hotLikeUidResult")
        await uid_res.wait_for(state="visible", timeout=15000)
        await page.wait_for_function(
            "() => (document.getElementById('hotLikeUidResult')?.innerText || '').toLowerCase().includes('huongiy')",
            timeout=15000,
        )
        await hold_with_jitter(page, 0.6, cursor)

        # Inspect maintenance status on hotlike services & select Hot lửa
        svc_info = await page.evaluate(
            """() => Array.from(document.querySelectorAll('label.hotlike-service-option')).map((lbl, idx) => {
                const inp = lbl.querySelector('input[name="hotLikeService"]');
                return {
                    idx,
                    text: lbl.innerText.trim().replace(/\\s+/g, ' '),
                    value: inp ? inp.value : '',
                    name: inp ? (inp.dataset.name || '') : '',
                    disabled: Boolean(inp && inp.disabled) || lbl.classList.contains('is-disabled'),
                    maint: inp ? inp.dataset.maintenance === 'true' : false,
                    maintReason: inp ? (inp.dataset.maintenanceReason || '') : ''
                };
            })"""
        )
        fire_idx: int | None = None
        for item in svc_info:
            low_name = f"{item['name']} {item['text']}".lower()
            if item["disabled"] or item["maint"] or "bảo trì" in low_name:
                note = f"{item['name'] or item['value']}: đang bảo trì"
                if item["maintReason"]:
                    note += f" ({item['maintReason']})"
                maintenance_notes.append(note)
            elif "hot lửa" in low_name and "khoảnh khắc" not in low_name and fire_idx is None:
                fire_idx = item["idx"]

        if fire_idx is None:
            raise RuntimeError(f"Could not find available 'Hot lửa' service option: {svc_info}")

        await click_smooth(
            page,
            page.locator("label.hotlike-service-option").nth(fire_idx),
            cursor,
            steps=15,
            pause_after=0.25,
        )
        await type_smooth(page, page.locator("#hotLikeQuantity"), "2000", cursor, delay_ms=55)
        await page.locator("#hotLikeQuantity").press("Tab")
        await type_smooth(page, page.locator("#hotLikeZalo"), TEST_ZALO, cursor, delay_ms=42)
        await tracker.end_anchor(page, cursor, "s2_start")

        tracker.start_anchor("s2_gift_card")
        gift_lbl = page.locator('label[for="hotlikeIsGift"]')
        await click_smooth(page, gift_lbl, cursor, steps=15, pause_after=0.25, offset_from_top=260.0)
        await page.locator("#hotlikeGiftFields").wait_for(state="visible", timeout=5000)
        theme_sel = page.locator("#hotlikeGiftTheme")
        await smooth_scroll_locator(page, theme_sel, cursor, offset_from_top=360.0)
        await move_to_locator(page, theme_sel, cursor, steps=15, offset_from_top=360.0)
        # Hold ~2.5s exposing the 4 3D themes, then untick
        await hold_with_jitter(page, max(2.5, anchor_mins.get("s2_gift_card", 0.0) - 0.5), cursor)
        await click_smooth(page, gift_lbl, cursor, steps=15, pause_after=0.25, offset_from_top=260.0)
        if await page.locator("#hotlikeIsGift").is_checked():
            await click_smooth(page, gift_lbl, cursor, steps=10, pause_after=0.2)
        await tracker.end_anchor(page, cursor, "s2_gift_card", explicit_min_sec=2.8)

        tracker.start_anchor("s2_vietqr")
        await accept_privacy_consent_if_visible(page, "hotlike", cursor)
        await click_smooth(page, page.locator("#btnBuyHotlike"), cursor, steps=15, pause_after=0.35)
        pay_modal = page.locator("#paymentModal")
        await pay_modal.wait_for(state="visible", timeout=20000)
        await page.wait_for_function(
            """() => {
                const oid = (document.getElementById('payModalOrderId')?.innerText || '').trim();
                const img = document.getElementById('qrImage');
                return oid && oid !== '---' && img && img.complete && img.naturalWidth > 0;
            }""",
            timeout=20000,
        )
        created_order_code = (await page.locator("#payModalOrderId").inner_text()).strip()
        # Hover QR, bank buttons, and Pay-For-Me button while holding >= 4s (DO NOT transfer)
        await move_to_locator(page, page.locator("#qrImage"), cursor, steps=15, offset_from_top=220.0)
        await hold_with_jitter(page, 1.3, cursor)
        bank_picker = page.locator("#paymentModal .banking-app-picker")
        if await bank_picker.is_visible():
            await move_to_locator(page, bank_picker, cursor, steps=15, offset_from_top=320.0)
            await hold_with_jitter(page, 1.2, cursor)
        pfm_btn = page.locator("#btnTogglePayForMePanel")
        if await pfm_btn.is_visible():
            await move_to_locator(page, pfm_btn, cursor, steps=15, offset_from_top=360.0)
        await tracker.end_anchor(page, cursor, "s2_vietqr", explicit_min_sec=4.6)

        await click_smooth(page, page.locator("#btnCloseModal"), cursor, steps=15, pause_after=0.25, offset_from_top=60.0)
        await pay_modal.wait_for(state="hidden", timeout=5000)
        tracker.end_scene("scene_2")

        # ==============================================================
        # CẢNH 3: Locket Gold + TikTok Follow/Sub + Giỏ hàng gộp (2 đơn)
        # ==============================================================
        tracker.start_scene("scene_3")
        tracker.start_anchor("s3_locket")
        await smooth_scroll_to_y(page, 0.0, cursor)
        await click_smooth(page, page.locator("#tab-locket"), cursor, steps=15, pause_after=0.3, offset_from_top=80.0)
        await page.locator("#panel-locket.active").wait_for(state="visible", timeout=8000)
        await type_smooth(page, page.locator("#locketUserInput"), TEST_LOCKET, cursor, delay_ms=55)
        await click_smooth(page, page.locator("#btnCheckLocketUser"), cursor, steps=15, pause_after=0.35)
        await page.locator("#locketProfilePreview").wait_for(state="visible", timeout=15000)
        await page.wait_for_function(
            "() => { const img = document.getElementById('locketAvatarImg'); return img && img.complete && img.naturalWidth > 0; }",
            timeout=15000,
        )
        await hold_with_jitter(page, 0.7, cursor)

        # Close existing customer modal cleanly if dth206 already has an order
        existing_modal = page.locator("#modalExistingCustomerLocket")
        if await existing_modal.is_visible():
            await click_smooth(page, existing_modal.locator(".modal-close-btn"), cursor, steps=12, pause_after=0.25)
            await existing_modal.wait_for(state="hidden", timeout=4000)

        await click_smooth(
            page,
            page.locator('.locket-pkg-item[data-pkg="with_dns"]'),
            cursor,
            steps=15,
            pause_after=0.25,
        )
        cur_locket_zalo = (await page.locator("#locketZaloInput").input_value()).strip()
        if cur_locket_zalo != TEST_ZALO:
            await type_smooth(page, page.locator("#locketZaloInput"), TEST_ZALO, cursor, delay_ms=42)
        else:
            await move_to_locator(page, page.locator("#locketZaloInput"), cursor, steps=15)
        await accept_privacy_consent_if_visible(page, "locket", cursor)
        await click_smooth(page, page.locator("#btnAddLocketToCart"), cursor, steps=15, pause_after=0.3)
        await page.wait_for_function(
            "() => parseInt(document.getElementById('headerCartBadge')?.innerText || '0', 10) >= 1",
            timeout=8000,
        )
        await tracker.end_anchor(page, cursor, "s3_locket")

        tracker.start_anchor("s3_mxh")
        await smooth_scroll_to_y(page, 0.0, cursor)
        await click_smooth(page, page.locator("#tab-mxh"), cursor, steps=15, pause_after=0.3, offset_from_top=80.0)
        await page.locator("#panel-mxh.active").wait_for(state="visible", timeout=8000)
        await page.locator("#mxhServerList .mxh-radio-row").first.wait_for(state="visible", timeout=15000)

        # Strictly select TikTok -> Follow / Sub (NEVER Tim / Like)
        await click_smooth(
            page,
            page.locator('#mxhPlatformFilter button[data-platform="tiktok"]'),
            cursor,
            steps=15,
            pause_after=0.25,
        )
        await click_smooth(
            page,
            page.locator('#mxhActionFilter button[data-action="follow"]'),
            cursor,
            steps=15,
            pause_after=0.35,
        )

        # Pick an active server supporting 1000 (prefer S1 or S5), expanding chunks if needed
        await page.wait_for_function(
            "() => document.querySelectorAll('#mxhServerList .mxh-radio-row[data-service-id]').length > 0",
            timeout=10000,
        )
        picked_sid = None
        for _ in range(5):
            picked_sid = await page.evaluate(
                """() => {
                    const rows = Array.from(document.querySelectorAll('#mxhServerList .mxh-radio-row[data-service-id]'));
                    const svcs = Array.isArray(window.gMxhServices) ? window.gMxhServices : [];
                    const candidates = [];
                    for (const row of rows) {
                        if (row.classList.contains('is-maintenance')) continue;
                        const sid = String(row.dataset.serviceId || '');
                        const code = (row.querySelector('.mxh-radio-code')?.innerText || '').trim().toUpperCase();
                        const svc = svcs.find(x => String(x.service_id) === sid);
                        const minQ = svc ? Number(svc.min || svc.min_qty || 0) : 0;
                        const maxQ = svc ? Number(svc.max || svc.max_qty || 9999999) : 9999999;
                        if (minQ <= 1000 && maxQ >= 1000) {
                            candidates.push({ sid, code });
                        }
                    }
                    const pref = candidates.find(c => c.code === 'S1' || c.code === 'S5') || candidates[0];
                    return pref ? pref.sid : null;
                }"""
            )
            if picked_sid:
                break
            more_btn = page.locator('#mxhServerList .mxh-load-more-btn')
            if await more_btn.count() > 0 and await more_btn.is_visible():
                await click_smooth(page, more_btn, cursor, steps=12, pause_after=0.25)
            else:
                break
        if not picked_sid:
            raise RuntimeError("No active TikTok Follow/Sub server supporting quantity 1000 was found.")
        server_row = page.locator(f'#mxhServerList .mxh-radio-row[data-service-id="{picked_sid}"]')
        await click_smooth(page, server_row, cursor, steps=15, pause_after=0.25)

        await type_smooth(page, page.locator("#mxhLinkInput"), TEST_MXH_URL, cursor, delay_ms=32)
        # Wait for green link verification (@user.tuanhung — Vỹ Hương Lu)
        await page.wait_for_function(
            """() => {
                const box = document.getElementById('mxhLinkDoctorBox');
                if (!box || box.hidden) return false;
                const banner = box.querySelector('.link-doctor-banner');
                if (!banner || banner.classList.contains('is-loading')) return false;
                const txt = box.innerText.toLowerCase();
                return txt.includes('user.tuanhung') || txt.includes('công khai') || banner.classList.contains('is-public');
            }""",
            timeout=15000,
        )
        await hold_with_jitter(page, 0.5, cursor)

        qty_chip_1k = page.locator('#mxhQtyPresets button[data-qty="1000"]')
        if await qty_chip_1k.count() > 0 and await qty_chip_1k.is_visible():
            await click_smooth(page, qty_chip_1k, cursor, steps=15, pause_after=0.2)
        else:
            await type_smooth(page, page.locator("#mxhQtyInput"), "1000", cursor, delay_ms=50)

        cur_mxh_zalo = (await page.locator("#mxhZaloInput").input_value()).strip()
        if cur_mxh_zalo != TEST_ZALO:
            await type_smooth(page, page.locator("#mxhZaloInput"), TEST_ZALO, cursor, delay_ms=42)

        # Open "Khung Giờ Vàng Đăng Bài & Mẹo Seeding 15 Phút Đầu"
        advisor = page.locator("#vipPostingAdvisor")
        await advisor.wait_for(state="attached", timeout=8000)
        is_open = await advisor.evaluate("el => el.hasAttribute('open')")
        if not is_open:
            await click_smooth(page, advisor.locator("summary.vip-pa-summary"), cursor, steps=15, pause_after=0.35)
        await smooth_scroll_locator(page, advisor, cursor, offset_from_top=260.0)
        await hold_with_jitter(page, 1.4, cursor)

        await accept_privacy_consent_if_visible(page, "mxh", cursor)
        await click_smooth(page, page.locator("#btnAddMxhToCart"), cursor, steps=15, pause_after=0.3)
        await page.wait_for_function(
            "() => parseInt(document.getElementById('headerCartBadge')?.innerText || '0', 10) >= 2",
            timeout=8000,
        )
        await tracker.end_anchor(page, cursor, "s3_mxh")

        tracker.start_anchor("s3_cart")
        await smooth_scroll_to_y(page, 0.0, cursor)
        await click_smooth(page, page.locator("#headerCartBtn"), cursor, steps=15, pause_after=0.35, offset_from_top=40.0)
        cart_modal = page.locator("#cartModal")
        await cart_modal.wait_for(state="visible", timeout=5000)
        await page.wait_for_function(
            "() => parseInt(document.getElementById('cartModalCount')?.innerText || '0', 10) >= 2",
            timeout=5000,
        )
        cur_cart_zalo = (await page.locator("#cartZaloInput").input_value()).strip()
        if cur_cart_zalo != TEST_ZALO:
            await type_smooth(page, page.locator("#cartZaloInput"), TEST_ZALO, cursor, delay_ms=42)
        await move_to_locator(page, page.locator("#cartItemsList"), cursor, steps=15, offset_from_top=220.0)
        await hold_with_jitter(page, 1.5, cursor)
        await move_to_locator(page, page.locator("#btnCheckoutCartBatch"), cursor, steps=15, offset_from_top=400.0)
        await tracker.end_anchor(page, cursor, "s3_cart", explicit_min_sec=3.6)

        await click_smooth(page, cart_modal.locator(".modal-close-btn"), cursor, steps=15, pause_after=0.25, offset_from_top=80.0)
        await cart_modal.wait_for(state="hidden", timeout=5000)
        tracker.end_scene("scene_3")

        # ==============================================================
        # CẢNH 4: Tra Cứu Đơn HL94U2TI
        # ==============================================================
        tracker.start_scene("scene_4")
        tracker.start_anchor("s4_start")
        await click_smooth(page, page.locator("#btnHeaderLookup"), cursor, steps=15, pause_after=0.3, offset_from_top=40.0)
        await page.locator("#panel-lookup.active").wait_for(state="visible", timeout=8000)
        await type_smooth(page, page.locator("#lookupInput"), TEST_LOOKUP_CODE, cursor, delay_ms=55)
        await click_smooth(page, page.locator("#btnLookup"), cursor, steps=15, pause_after=0.35)
        await page.locator("#lookupResultsContainer .lookup-card").first.wait_for(state="visible", timeout=15000)
        await page.wait_for_function(
            "() => (document.getElementById('lookupResultsContainer')?.innerText || '').toLowerCase().includes('hoàn thành')",
            timeout=15000,
        )
        await hold_with_jitter(page, 1.2, cursor)

        track_btn = page.locator("#btnTrackOrder")
        if await track_btn.is_visible():
            await move_to_locator(page, track_btn, cursor, steps=15, offset_from_top=200.0)
            await hold_with_jitter(page, 0.9, cursor)
        reorder_btn = page.locator("#lookupResultsContainer .btn-reorder-order").first
        if await reorder_btn.count() > 0:
            await smooth_scroll_locator(page, reorder_btn, cursor, offset_from_top=480.0)
            await move_to_locator(page, reorder_btn, cursor, steps=15, offset_from_top=480.0)
        await tracker.end_anchor(page, cursor, "s4_start")
        tracker.end_scene("scene_4")

        # ==============================================================
        # CẢNH 5: Free Tools, Top Đại Gia, GiftCode & Hướng Dẫn FAQ
        # ==============================================================
        tracker.start_scene("scene_5")
        tracker.start_anchor("s5_tools")
        await open_drawer_and_switch_tab(page, "#tab-tools", cursor)
        await page.locator("#panel-tools.active").wait_for(state="visible", timeout=8000)

        # 1. Tạo Thẻ Khoe Story + 4 skins
        await type_smooth(page, page.locator("#shareCardTargetInput"), TEST_UID, cursor, delay_ms=42)
        await click_smooth(page, page.locator("#btnShareCardFetch"), cursor, steps=15, pause_after=0.4)
        await page.wait_for_function(
            """() => {
                const el = document.getElementById('shareCardStatusHint');
                if (!el) return false;
                const st = el.getAttribute('data-state') || '';
                const hint = (el.innerText || '').toLowerCase();
                return st === 'verified' || st === 'warning' || hint.includes('huongiy');
            }""",
            timeout=15000,
        )
        await hold_with_jitter(page, 0.35, cursor)
        await smooth_scroll_locator(page, page.locator("#shareCardThemeGrid"), cursor, offset_from_top=260.0)
        for skin_key in ("holographic_pearl", "titanium_gold", "sakura_locket", "arena_cyber"):
            skin_btn = page.locator(f'#shareCardThemeGrid button[data-sc-skin="{skin_key}"]')
            if await skin_btn.count() > 0:
                await click_smooth(page, skin_btn, cursor, steps=12, pause_after=0.55, offset_from_top=260.0)
        await hold_with_jitter(page, 0.5, cursor)

        # 4. Tạo Mã QR Cá Nhân
        qr_tab = page.locator('#toolsStudioTabs [data-subtool="qr-studio"]')
        await click_smooth(page, qr_tab, cursor, steps=15, pause_after=0.3, offset_from_top=160.0)
        await page.locator("#toolPaneQr").wait_for(state="visible", timeout=5000)
        await type_smooth(page, page.locator("#toolQrContent"), TARGET_URL, cursor, delay_ms=35)
        await click_smooth(page, page.locator("#btnToolGenQr"), cursor, steps=15, pause_after=0.4)
        await page.locator("#toolQrResult").wait_for(state="visible", timeout=10000)
        await move_to_locator(page, page.locator("#toolQrImg"), cursor, steps=15, offset_from_top=340.0)
        await tracker.end_anchor(page, cursor, "s5_tools")

        tracker.start_anchor("s5_top")
        await open_drawer_and_switch_tab(page, "#tab-top", cursor)
        await page.locator("#panel-top.active").wait_for(state="visible", timeout=8000)
        await hold_with_jitter(page, 0.8, cursor)
        await click_smooth(page, page.locator("#btnLbPeriodAll"), cursor, steps=15, pause_after=0.8)
        await click_smooth(page, page.locator("#btnLbPeriodMonth"), cursor, steps=15, pause_after=0.7)
        await smooth_scroll_locator(page, page.locator(".lb-personal-card"), cursor, offset_from_top=220.0)
        await hold_with_jitter(page, 0.8, cursor)
        await smooth_scroll_locator(page, page.locator("#affiliateHubCard"), cursor, offset_from_top=220.0)
        await tracker.end_anchor(page, cursor, "s5_top")

        tracker.start_anchor("s5_gift_guide")
        await open_drawer_and_switch_tab(page, "#tab-giftcode", cursor)
        await page.locator("#panel-giftcode.active").wait_for(state="visible", timeout=8000)
        await move_to_locator(page, page.locator("#giftCodeInput"), cursor, steps=15, offset_from_top=280.0)
        await hold_with_jitter(page, 1.3, cursor)

        await open_drawer_and_switch_tab(page, "#tab-guide", cursor)
        await page.locator("#panel-guide.active").wait_for(state="visible", timeout=8000)
        faq_section = page.locator("#guideFaqSection")
        await smooth_scroll_locator(page, faq_section, cursor, offset_from_top=140.0)
        first_faq_btn = page.locator("#guideFaqList .guide-faq-trigger").first
        await click_smooth(page, first_faq_btn, cursor, steps=15, pause_after=0.4, offset_from_top=240.0)
        await tracker.end_anchor(page, cursor, "s5_gift_guide")

        tracker.start_anchor("s5_cta")
        support_bar = page.locator("#panel-guide .guide-support-bar")
        if await support_bar.count() > 0 and await support_bar.is_visible():
            await smooth_scroll_locator(page, faq_section, cursor, offset_from_top=120.0)
        await tracker.end_anchor(page, cursor, "s5_cta", explicit_min_sec=2.8)
        tracker.end_scene("scene_5")

        wall_total_sec = round(time.monotonic() - rec_t0, 3)

        await context.close()
        raw_recorded_path = Path(await video.path())
        await browser.close()

    if not raw_recorded_path.exists():
        raise FileNotFoundError(f"Playwright video file missing: {raw_recorded_path}")
    if OUTPUT_WEBM.exists():
        OUTPUT_WEBM.unlink()
    raw_recorded_path.replace(OUTPUT_WEBM)

    # Probe exact WebM dimensions & duration
    probe_cmd = [
        ffprobe_bin,
        "-v",
        "error",
        "-select_streams",
        "v:0",
        "-show_entries",
        "stream=width,height,codec_name:format=duration",
        "-of",
        "json",
        str(OUTPUT_WEBM),
    ]
    probe_res = subprocess.run(probe_cmd, capture_output=True, text=True, check=True)
    probe_data = json.loads(probe_res.stdout)
    stream = (probe_data.get("streams") or [{}])[0]
    fmt = probe_data.get("format") or {}
    webm_duration_sec = round(float(fmt.get("duration") or 0.0), 3)
    width = int(stream.get("width") or 0)
    height = int(stream.get("height") or 0)

    if width != 1920 or height != 1080:
        raise RuntimeError(f"Expected 1920x1080 WebM, got {width}x{height}")

    drift_pct = abs(webm_duration_sec - wall_total_sec) / max(wall_total_sec, 0.001) * 100.0

    result_payload = {
        "variant": "landscape",
        "url": TARGET_URL,
        "resolution": f"{width}x{height}",
        "video_path": str(OUTPUT_WEBM.relative_to(ROOT_DIR)).replace("\\", "/"),
        "trim_start_sec": trim_start_sec,
        "wall_total_sec": wall_total_sec,
        "webm_duration_sec": webm_duration_sec,
        "duration_drift_pct": round(drift_pct, 3),
        "created_order_code": created_order_code,
        "maintenance_notes": maintenance_notes,
        "scenes": [tracker.scenes[k] for k in ("scene_1", "scene_2", "scene_3", "scene_4", "scene_5")],
        "anchors": tracker.anchors,
    }
    TIMESTAMPS_PATH.write_text(json.dumps(result_payload, ensure_ascii=False, indent=2), encoding="utf-8")

    # Extract 3 QA verification frames from the recorded .webm
    qa_points = {
        "check_vietqr.png": (tracker.anchors["s2_vietqr"]["start_sec"] + tracker.anchors["s2_vietqr"]["end_sec"]) / 2.0,
        "check_cart.png": (tracker.anchors["s3_cart"]["start_sec"] + tracker.anchors["s3_cart"]["end_sec"]) / 2.0,
        "check_story.png": tracker.anchors["s5_tools"]["start_sec"] + max(1.0, tracker.anchors["s5_tools"]["duration_sec"] * 0.45),
    }
    for fname, ts in qa_points.items():
        out_png = RAW_DIR / fname
        subprocess.run(
            [ffmpeg_bin, "-y", "-ss", f"{ts:.3f}", "-i", str(OUTPUT_WEBM), "-frames:v", "1", str(out_png)],
            capture_output=True,
            text=True,
            check=True,
        )

    return result_payload


def main() -> int:
    payload = asyncio.run(run_recording())
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
