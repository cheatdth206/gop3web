import os
import time
import base64
import glob
import av
from playwright.sync_api import sync_playwright

OUT_DIR = os.path.dirname(os.path.abspath(__file__))
URL = "https://dth206.vercel.app/"

def inspect_video(path):
    try:
        with av.open(path) as container:
            v = container.streams.video[0]
            dur = float(container.duration / av.time_base) if container.duration else 0.0
            frames = v.frames
            if frames == 0:
                frames = sum(1 for _ in container.decode(video=0))
            print(f"[VIDEO] {os.path.basename(path)}: {v.width}x{v.height}, codec={v.codec_context.name}, avg_rate={v.average_rate}, dur={dur:.3f}s, frames={frames}")
    except Exception as e:
        print(f"[VIDEO ERR] {path}: {e}")

def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)

        # Test 1: Playwright built-in record_video with viewport 540x960, dpr=2, record_video_size 1080x1920
        ctx1 = browser.new_context(
            viewport={"width": 540, "height": 960},
            device_scale_factor=2,
            is_mobile=True,
            has_touch=True,
            locale="vi-VN",
            timezone_id="Asia/Ho_Chi_Minh",
            record_video_dir=OUT_DIR,
            record_video_size={"width": 1080, "height": 1920},
        )
        page1 = ctx1.new_page()
        page1.goto(URL, wait_until="domcontentloaded", timeout=30000)
        page1.wait_for_timeout(1200)
        # Close popup if visible
        try:
            btn = page1.locator(".btn-announcement-close")
            if btn.count() > 0 and btn.first.is_visible(timeout=1500):
                btn.first.click()
                page1.wait_for_timeout(400)
        except Exception:
            pass

        # Scroll slightly & move mouse 1px
        for i in range(6):
            page1.mouse.move(270 + (i % 2), 480 + (i % 2))
            page1.wait_for_timeout(350)

        png_path = os.path.join(OUT_DIR, "smoke_pw.png")
        page1.screenshot(path=png_path)
        vid_obj = page1.video
        ctx1.close()
        vid_path = vid_obj.path() if vid_obj else None
        if vid_path and os.path.exists(vid_path):
            target = os.path.join(OUT_DIR, "smoke_pw.webm")
            if os.path.exists(target):
                os.remove(target)
            os.replace(vid_path, target)
            inspect_video(target)

        # Test 2: CDP Page.startScreencast with viewport 540x960, dpr=2
        ctx2 = browser.new_context(
            viewport={"width": 540, "height": 960},
            device_scale_factor=2,
            is_mobile=True,
            has_touch=True,
            locale="vi-VN",
            timezone_id="Asia/Ho_Chi_Minh",
        )
        page2 = ctx2.new_page()
        cdp = ctx2.new_cdp_session(page2)
        cdp_frames = []

        def on_frame(ev):
            cdp_frames.append((ev.get("metadata", {}).get("timestamp"), ev.get("data")))
            try:
                cdp.send("Page.screencastFrameAck", {"sessionId": ev["sessionId"]})
            except Exception:
                pass

        cdp.on("Page.screencastFrame", on_frame)
        page2.goto(URL, wait_until="domcontentloaded", timeout=30000)
        page2.wait_for_timeout(800)
        try:
            btn = page2.locator(".btn-announcement-close")
            if btn.count() > 0 and btn.first.is_visible(timeout=1500):
                btn.first.click()
                page2.wait_for_timeout(300)
        except Exception:
            pass

        t0 = time.monotonic()
        cdp.send("Page.startScreencast", {
            "format": "png",
            "maxWidth": 1080,
            "maxHeight": 1920,
            "everyNthFrame": 1,
        })
        for i in range(6):
            page2.mouse.move(270 + (i % 2), 480 + (i % 2))
            page2.evaluate(f"window.scrollBy(0, {30 if i % 2 == 0 else -15})")
            page2.wait_for_timeout(350)
        cdp.send("Page.stopScreencast")
        elapsed = time.monotonic() - t0
        print(f"[CDP] captured {len(cdp_frames)} frames in {elapsed:.3f}s")
        if cdp_frames:
            sample_cdp = os.path.join(OUT_DIR, "smoke_cdp_sample.png")
            with open(sample_cdp, "wb") as f:
                f.write(base64.b64decode(cdp_frames[-1][1]))
            # Inspect image dims using av
            with av.open(sample_cdp) as img_c:
                iv = img_c.streams.video[0]
                print(f"[CDP IMG] {iv.width}x{iv.height}")
        ctx2.close()
        browser.close()

    # Check PNG size
    with av.open(os.path.join(OUT_DIR, "smoke_pw.png")) as img_c:
        iv = img_c.streams.video[0]
        print(f"[PW PNG] {iv.width}x{iv.height}")

if __name__ == "__main__":
    main()
