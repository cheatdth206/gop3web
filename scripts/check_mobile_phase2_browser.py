"""Local-only mobile/Desktop public geometry regression. No external network or purchases."""
from playwright.sync_api import sync_playwright
from urllib.parse import urlparse
import json
import os

BASE = "http://127.0.0.1:8765"

def allowed(route):
    url = urlparse(route.request.url)
    if url.hostname not in ("127.0.0.1", "localhost") or route.request.method != "GET":
        return route.abort()
    route.continue_()

def metrics(page):
    return page.evaluate("""() => {
      const r=e=> {const b=e.getBoundingClientRect(); return {left:b.left,right:b.right,width:b.width,top:b.top,bottom:b.bottom,height:b.height}};
      const q=s=>document.querySelector(s);
      const visible=e=>e&&e.getClientRects().length&&getComputedStyle(e).visibility!=='hidden'&&getComputedStyle(e).display!=='none';
      return {width:innerWidth,scroll:document.documentElement.scrollWidth,
        header:r(q('.site-header')), menu:visible(q('#dthMenuToggleBtn'))?r(q('#dthMenuToggleBtn')):null,
        actions:[...document.querySelectorAll('.header-actions > *')].filter(e=>visible(e)&&r(e).width>1&&getComputedStyle(e).position!=='fixed').map(e=>({id:e.id||e.className,rect:r(e)})),
        navCount:document.querySelectorAll('#dthMobileStickyBar').length,obsoleteNav:!!q('#mobileBottomNav'),
        tabs:[...document.querySelectorAll('#dthMobileStickyBar .dth-sticky-btn')].map(e=>e.textContent.trim()),
        visibleNav:!!visible(q('#dthMobileStickyBar')),navTops:[...document.querySelectorAll('#dthMobileStickyBar .dth-sticky-btn')].map(e=>r(e).top),activeTabs:[...document.querySelectorAll('#dthMobileStickyBar .is-active')].map(e=>e.textContent.trim())};
    }""")

with sync_playwright() as p:
    browser=p.chromium.launch(executable_path=os.environ.get("CHROMIUM_PATH","/usr/bin/chromium"),headless=True,args=["--no-sandbox","--disable-dev-shm-usage"])
    for w,h in [(375,812),(711,900),(768,900),(1280,900)]:
        page=browser.new_page(viewport={"width":w,"height":h},locale="en-US",device_scale_factor=1)
        page.route("**/*",allowed)
        errors=[]
        page.on("pageerror",lambda error: errors.append(str(error)))
        for path in ("/","/?tab=locket","/?tab=nap","/?tab=giftcode","/status","/blog","/tra-cuu","/danh-gia","/privacy","/terms","/refund-policy"):
            page.goto(BASE+path,wait_until="domcontentloaded")
            page.wait_for_timeout(180)
            result=metrics(page)
            print(w,path,json.dumps(result,ensure_ascii=False),flush=True)
            assert result["scroll"] <= w+1,(w,path,result)
            assert result["navCount"] == 1 and not result["obsoleteNav"],(path,result)
            assert result["tabs"] == ["Trang chủ","Dịch vụ","Lịch sử","Hỗ trợ","Tài khoản"],result
            assert result["menu"] and result["menu"]["width"]>=38 and result["menu"]["left"]>=0 and result["menu"]["right"]<=w+1,(w,path,result)
            if path in ("/", "/status"):
                menu = page.locator("#dthMenuToggleBtn")
                menu.click()
                page.wait_for_function("document.querySelector('#dthMenuToggleBtn').getAttribute('aria-expanded')==='true'")
                assert page.locator("#dthSideDrawer").get_attribute("aria-hidden")=="false"
                page.locator("#dthDrawerCloseBtn").click()
                page.wait_for_function("document.querySelector('#dthMenuToggleBtn').getAttribute('aria-expanded')==='false'")
                assert page.locator("#dthSideDrawer").get_attribute("aria-hidden")=="true"
            if w<=768:
                assert len(result["actions"]) == 2,(path,result)
                assert all(a["rect"]["right"] <= w+1 for a in result["actions"]),(path,result)
                if result["visibleNav"]:
                    assert len(result["activeTabs"]) == 1,(path,result)
                    assert max(result["navTops"])-min(result["navTops"]) <= 1,(path,result)
            if w==375 and path=="/":
                page.screenshot(path="/tmp/dthub-phase2-mobile.png")
            elif w==1280 and path=="/":
                page.screenshot(path="/tmp/dthub-phase2-desktop.png")
        assert not errors,errors
        page.close()
    browser.close()
