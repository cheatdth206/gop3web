"""Isolated browser verification for admin responsive layout. No production calls or data."""
from pathlib import Path
from tempfile import TemporaryDirectory
import os, sys, threading, time
from urllib.parse import urlparse
from playwright.sync_api import sync_playwright
from werkzeug.serving import make_server

root=Path(__file__).resolve().parent.parent
sys.path.insert(0,str(root))

with TemporaryDirectory(prefix="dthub-admin-qa-") as tmp:
    os.environ["DATABASE_URL"]=f"sqlite:///{tmp}/qa.sqlite"
    import app as app_mod
    app=app_mod.app
    app.config["TESTING"]=True
    with app.test_client() as client:
        with client.session_transaction() as s:
            s["is_admin"]=True
            s["admin_logged_in"]=True
            s["admin_role"]="owner"
            s["admin_username"]="local_qa"
            s["admin_expires_at"]=time.time()+3600
            s["admin_2fa_passed"]=True
        cookie=client.get_cookie(app.config.get("SESSION_COOKIE_NAME","session"))
    server=make_server("127.0.0.1",0,app,threaded=True)
    threading.Thread(target=server.serve_forever,daemon=True).start()
    base=f"http://127.0.0.1:{server.server_port}"
    try:
        with sync_playwright() as p:
            browser=p.chromium.launch(executable_path=os.environ.get("CHROMIUM_PATH","/usr/bin/chromium"),headless=True,args=["--no-sandbox","--disable-dev-shm-usage"])
            for width,height in [(375,812),(1280,900)]:
                ctx=browser.new_context(viewport={"width":width,"height":height})
                ctx.add_cookies([{"name":cookie.key,"value":cookie.value,"domain":"127.0.0.1","path":"/"}])
                page=ctx.new_page()
                page.route("**/*",lambda route: route.continue_() if urlparse(route.request.url).hostname in ("127.0.0.1","localhost") and route.request.method=="GET" else route.abort())
                errors=[]
                page.on("pageerror",lambda err: errors.append(str(err)))
                for path in ["/admin","/admin/gifts","/admin/stock-vault","/admin/stock-vault?tab=tg_orders","/admin/customers","/admin/homepage","/admin/firewall","/admin/giftcodes","/admin/vouchers","/admin/seo","/admin/telegram-broadcast","/admin/qr-cards","/admin/db-health"]:
                    page.goto(base+path,wait_until="domcontentloaded")
                    page.wait_for_timeout(400)
                    assert "/admin/login" not in page.url,(path,page.url)
                    result=page.evaluate("""() => ({scroll:document.documentElement.scrollWidth, viewport:innerWidth, wide:[...document.querySelectorAll('.admin-wide-data')].filter(e=>e.getClientRects().length).map(e=>({scroll:e.scrollWidth,client:e.clientWidth,style:getComputedStyle(e).overflowX,last:e.querySelector('th:last-child')?.getBoundingClientRect().right})), active:[...document.querySelectorAll('.sidebar-tab.active')].map(e=>e.getAttribute('href'))})""")
                    print(width,path,result,flush=True)
                    assert result["scroll"]<=width+2,(path,result)
                    for table in result["wide"]:
                        assert table["style"] in ("auto","scroll"),table
                        assert table["scroll"]>=table["client"],table
                    if path.startswith("/admin/stock-vault"):
                        assert result["active"]==["/admin/stock-vault"],result
                        shared = page.locator('.sidebar-tab[href="/admin/stock-vault"]')
                        assert shared.count()==1 and shared.inner_text().strip()=="Kho Tài Khoản & Đơn Telegram"
                        assert shared.get_attribute("aria-current")=="page"
                        assert page.locator('.sidebar-tab[href="/admin/stock-vault?tab=tg_orders"]').count()==0
                        expected_tab = "tg_orders" if "tg_orders" in path else "products"
                        page.wait_for_function("(tab)=>document.querySelector('#svTab-'+tab).classList.contains('active')", arg=expected_tab)
                        other_tab = "products" if expected_tab=="tg_orders" else "tg_orders"
                        page.locator('[data-sv-tab="'+other_tab+'"]').click()
                        page.wait_for_function("(tab)=>document.querySelector('#svTab-'+tab).classList.contains('active')", arg=other_tab)
                        assert shared.get_attribute("aria-current")=="page"
                    if path=="/admin/firewall":
                        assert page.locator("#firewallCreateForm").count()==1 and page.locator("#blacklistForm").count()==0
                    if path=="/admin" and width==1280:
                        page.screenshot(path="/tmp/dthub-phase3-dashboard.png")
                assert not errors,errors
                ctx.close()
            browser.close()
    finally:
        server.shutdown()
