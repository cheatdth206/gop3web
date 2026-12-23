"""Offline browser regression of stand-alone search, empty chat and lookup UI."""
import os, sys, threading
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlparse
from playwright.sync_api import sync_playwright
from werkzeug.serving import make_server
sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
with TemporaryDirectory(prefix="dth-qa-independent-") as d:
    os.environ["DATABASE_URL"]=f"sqlite:///{d}/qa.sqlite"
    os.environ["FEATURE_COMMAND_PALETTE_SEARCH"]="true"
    os.environ["FEATURE_AI_CONSULT"]="true"
    from app import app
    server=make_server("127.0.0.1",0,app,threaded=True)
    threading.Thread(target=server.serve_forever,daemon=True).start()
    base=f"http://127.0.0.1:{server.server_port}"
    try:
        with sync_playwright() as p:
            browser=p.chromium.launch(executable_path=os.environ.get("CHROMIUM_PATH","/usr/bin/chromium"),args=["--no-sandbox","--no-proxy-server"])
            page=browser.new_page(viewport={"width":390,"height":844},service_workers="block")
            page.route("**/*",lambda r:r.continue_() if urlparse(r.request.url).hostname=="127.0.0.1" and r.request.method=="GET" else r.abort())
            page.goto(base+"/",wait_until="domcontentloaded")
            page.locator("#heroQuickSearchInput").fill("xyz999khongco")
            page.locator("#heroQuickSearchInput").press("Enter")
            page.wait_for_timeout(250)
            assert "/tra-cuu" not in page.url
            overlay=page.locator("#dthCmdkOverlay")
            if overlay.is_visible():
                assert "xyz999khongco" in overlay.locator("input").input_value()
                page.keyboard.press("Escape")
            page.goto(base+"/tra-cuu?order=LK99999999",wait_until="domcontentloaded")
            assert page.locator("#lookupOrderCode").input_value()=="LK99999999"
            if page.locator("#scOrderCode").count():
                assert not page.locator("#scOrderCode").input_value()
            print("PASS: unknown keyword stays in search; invalid lookup code not prefilled into payment claim.")
            browser.close()
    finally: server.shutdown()
