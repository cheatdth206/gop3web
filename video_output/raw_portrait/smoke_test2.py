import os
import time
import base64
import av
from playwright.sync_api import sync_playwright

OUT_DIR = os.path.dirname(os.path.abspath(__file__))
URL = "https://dth206.vercel.app/"

def save_first_and_last(webm_path, prefix):
    with av.open(webm_path) as c:
        v = c.streams.video[0]
        dur = float(c.duration / av.time_base) if c.duration else 0.0
        frames = list(c.decode(video=0))
        print(f"[{prefix}] video: {v.width}x{v.height}, codec={v.codec_context.name}, dur={dur:.3f}s, frames={len(frames)}")
        if frames:
            out_png = os.path.join(OUT_DIR, f"{prefix}_frame.png")
            frames[-1].to_image().save(out_png)
            print(f"[{prefix}] saved {out_png}")

def main():
    with sync_playwright() as p:
        # Test A: record_video_size = 540x960 with dpr=2
        b1 = p.chromium.launch(headless=True)
        c1 = b1.new_context(
            viewport={"width": 540, "height": 960},
            device_scale_factor=2,
            is_mobile=True,
            has_touch=True,
            locale="vi-VN",
            timezone_id="Asia/Ho_Chi_Minh",
            record_video_dir=OUT_DIR,
            record_video_size={"width": 540, "height": 960},
        )
        p1 = c1.new_page()
        p1.goto(URL, wait_until="domcontentloaded", timeout=30000)
        p1.wait_for_timeout(800)
        try:
            btn = p1.locator(".btn-announcement-close")
            if btn.count() > 0 and btn.first.is_visible(timeout=1200):
                btn.first.click()
                p1.wait_for_timeout(300)
        except Exception:
            pass
        for i in range(4):
            p1.mouse.move(270 + (i % 2), 480 + (i % 2))
            p1.wait_for_timeout(300)
        v1 = p1.video
        c1.close()
        b1.close()
        if v1:
            t1 = os.path.join(OUT_DIR, "smoke_540.webm")
            if os.path.exists(t1): os.remove(t1)
            os.replace(v1.path(), t1)
            save_first_and_last(t1, "smoke_540")

        # Test B: launch with --force-device-scale-factor=2 and test record_video 1080x1920 + CDP screencast
        b2 = p.chromium.launch(headless=True, args=["--force-device-scale-factor=2"])
        c2 = b2.new_context(
            viewport={"width": 540, "height": 960},
            device_scale_factor=2,
            is_mobile=True,
            has_touch=True,
            locale="vi-VN",
            timezone_id="Asia/Ho_Chi_Minh",
            record_video_dir=OUT_DIR,
            record_video_size={"width": 1080, "height": 1920},
        )
        p2 = c2.new_page()
        cdp = c2.new_cdp_session(p2)
        cdp_frames = []
        def on_f(ev):
            cdp_frames.append(ev.get("data"))
            try:
                cdp.send("Page.screencastFrameAck", {"sessionId": ev["sessionId"]})
            except Exception:
                pass
        cdp.on("Page.screencastFrame", on_f)
        p2.goto(URL, wait_until="domcontentloaded", timeout=30000)
        p2.wait_for_timeout(800)
        try:
            btn = p2.locator(".btn-announcement-close")
            if btn.count() > 0 and btn.first.is_visible(timeout=1200):
                btn.first.click()
                p2.wait_for_timeout(300)
        except Exception:
            pass
        cdp.send("Page.startScreencast", {"format": "png", "maxWidth": 1080, "maxHeight": 1920, "everyNthFrame": 1})
        for i in range(4):
            p2.mouse.move(270 + (i % 2), 480 + (i % 2))
            p2.wait_for_timeout(300)
        cdp.send("Page.stopScreencast")
        if cdp_frames:
            out_cdp = os.path.join(OUT_DIR, "smoke_fdpr2_cdp.png")
            with open(out_cdp, "wb") as f:
                f.write(base64.b64decode(cdp_frames[-1]))
            with av.open(out_cdp) as ic:
                iv = ic.streams.video[0]
                print(f"[fdpr2 CDP] {len(cdp_frames)} frames, size={iv.width}x{iv.height}")
        v2 = p2.video
        c2.close()
        b2.close()
        if v2:
            t2 = os.path.join(OUT_DIR, "smoke_fdpr2_1080.webm")
            if os.path.exists(t2): os.remove(t2)
            os.replace(v2.path(), t2)
            save_first_and_last(t2, "smoke_fdpr2_1080")

if __name__ == "__main__":
    main()
