"""Isolated admin browser regression: only synthetic credentials and mocked Telegram SDK."""
import os
import sys
import json
import hmac
import hashlib
import time
import threading
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlencode, urlparse, quote
from werkzeug.serving import make_server
from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
PASSWORD = "QA-local-only"
TOKEN = "111:QA_TEST_ONLY"
ADMIN_ID = 123456
SDK = "https://telegram.org/js/telegram-web-app.js"

def init_data():
    values = {"auth_date": str(int(time.time())), "user": json.dumps({"id": ADMIN_ID})}
    message = "\n".join(f"{k}={values[k]}" for k in sorted(values))
    secret = hmac.new(b"WebAppData", TOKEN.encode(), hashlib.sha256).digest()
    values["hash"] = hmac.new(secret, message.encode(), hashlib.sha256).hexdigest()
    return urlencode(values)

with TemporaryDirectory(prefix="dth-admin-qa-") as tmp:
    os.environ.update(DATABASE_URL=f"sqlite:///{tmp}/qa.sqlite", ADMIN_PASSWORD=PASSWORD,
                      TELEGRAM_BOT_TOKEN=TOKEN, TELEGRAM_ADMIN_CHAT_ID=str(ADMIN_ID))
    from app import app
    server = make_server("127.0.0.1", 0, app, threaded=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_port}"
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(executable_path=os.environ.get("CHROMIUM_PATH", "/usr/bin/chromium"),
                                                  headless=True, args=["--no-sandbox", "--no-proxy-server"])
            for size, mode in [((375, 812), "standalone"), ((1280, 800), "standalone"), ((375, 812), "blocked"), ((375, 812), "delayed"), ((375, 812), "verified"), ((375, 812), "signed-fragment")]:
                page = browser.new_page(viewport={"width": size[0], "height": size[1]}, service_workers="block")
                sdk_requests, errors = [], []
                pending = []
                page.on("pageerror", lambda err: errors.append(str(err)))
                def route_request(route):
                    if route.request.url == SDK:
                        sdk_requests.append(route.request.url)
                        if mode == "verified":
                            route.fulfill(content_type="application/javascript", body="window.Telegram={WebApp:{initData:"+json.dumps(init_data())+",ready(){},expand(){}}};")
                        elif mode == "delayed" and len(sdk_requests) == 1:
                            pending.append(route)  # wait until login screen is demonstrably usable
                        else:
                            route.abort()
                    elif urlparse(route.request.url).hostname == "127.0.0.1":
                        route.continue_()
                    else:
                        route.abort()
                page.route("**/*", route_request)
                fragment = "" if mode == "standalone" else "#tgWebAppVersion=7.0"
                if mode == "signed-fragment": fragment += "&tgWebAppData=" + quote(init_data(), safe="")
                page.goto(base + "/admin/login" + fragment, wait_until="domcontentloaded")
                if mode in ("verified", "signed-fragment"):
                    page.wait_for_url("**/admin", wait_until="domcontentloaded", timeout=10000)
                else:
                    page.locator("#adminLoginForm").wait_for()
                    assert page.locator("#adminPassword").is_visible()
                    assert page.locator("#loginButton").is_enabled()
                    page.locator("#adminPassword").fill(PASSWORD)
                    if mode == "delayed":
                        assert pending, "expected SDK request to be deliberately delayed"
                        pending.pop().abort()
                    page.locator("#loginButton").click()
                    page.wait_for_url("**/admin", wait_until="domcontentloaded", timeout=10000)
                page.locator("#adminLayout").wait_for()
                if mode == "standalone":
                    assert not sdk_requests, "ordinary page unexpectedly requested Telegram SDK"
                assert not errors, errors
                print(size, mode, "login + dashboard OK", flush=True)
                page.close()
            browser.close()
    finally:
        server.shutdown()
