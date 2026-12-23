"""Isolated browser QA: mocked read-only quote, no live payment requests."""
import os
import sys
import threading
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlparse

from playwright.sync_api import sync_playwright
from werkzeug.serving import make_server

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
with TemporaryDirectory(prefix="dthub-qa-front-") as tmp:
    os.environ["DATABASE_URL"] = f"sqlite:///{tmp}/qa.sqlite"
    os.environ["FEATURE_COMMAND_PALETTE_SEARCH"] = "true"
    from app import app
    server = make_server("127.0.0.1", 0, app, threaded=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_port}"
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(executable_path=os.environ.get("CHROMIUM_PATH", "/usr/bin/chromium"), headless=True, args=["--no-sandbox", "--no-proxy-server"])
            context = browser.new_context(viewport={"width": 390, "height": 844}, service_workers="block")
            state = {"eligible": True, "quotes": 0}
            def route(r):
                req = r.request
                u = urlparse(req.url)
                if u.hostname != "127.0.0.1":
                    return r.abort()
                if u.path == "/api/cart/quote":
                    state["quotes"] += 1
                    posted = req.post_data_json
                    assert posted["items"] == [{"service_type": "locket", "package_id": "no_dns", "quantity": 1}]
                    row = {"index": 0, "eligible": state["eligible"], "amount": 14000 if state["eligible"] else None, "reason": "Bảo trì"}
                    return r.fulfill(json={"ok":True, "items":[row], "total_amount": row["amount"]})
                return r.continue_() if req.method == "GET" else r.abort()
            context.route("**/*", route)
            page = context.new_page()
            page.goto(base + "/", wait_until="domcontentloaded")
            page.wait_for_function("typeof window.openCartModal === 'function'")
            search = page.locator("#heroQuickSearchInput")
            search.fill("xyz999khongco")
            search.press("Enter")
            page.wait_for_timeout(200)
            assert "/tra-cuu" not in page.url
            if page.locator("#dthCmdkOverlay").is_visible():
                page.keyboard.press("Escape")
            page.evaluate("""() => {localStorage.setItem('dth_cart_items', JSON.stringify([{id:'fixture-a',service_type:'locket',package_id:'no_dns',quantity:1,title:'Locket QA',raw_amount:10000,amount:10000,target:'NEVER_TRANSMIT'}])); window.openCartModal();}""")
            page.wait_for_function("document.querySelector('#cartModalTotal').getAttribute('data-vnd') === '14000'")
            assert page.locator("#btnCheckoutCartBatch").is_enabled()
            assert state["quotes"] >= 1
            state["eligible"] = False
            page.evaluate("() => ensureFreshCartQuote({force:true})")
            assert page.locator("#btnCheckoutCartBatch").is_disabled()
            assert "không còn khả dụng" in page.locator(".dth-cart-quote-status").inner_text()
            other = context.new_page()
            other.goto(base + "/", wait_until="domcontentloaded")
            other.evaluate("localStorage.setItem('dth_cart_items','[]')")
            page.wait_for_function("document.querySelector('#cartModalCount').textContent === '0'")
            browser.close()
        print("PASS: unknown search stays local; quote strips target; updated amount; maintenance blocks checkout; cross-tab cart sync")
    finally:
        server.shutdown()
