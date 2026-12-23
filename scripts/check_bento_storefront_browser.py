"""Read-only local browser regression; payment/receipt display fixtures never create orders."""
import os, sys, threading
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlparse
from werkzeug.serving import make_server
from playwright.sync_api import sync_playwright

sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
with TemporaryDirectory(prefix="dthub-bento-qa-") as tmp:
    os.environ["DATABASE_URL"]=f"sqlite:///{tmp}/qa.sqlite"
    from app import app
    server=make_server("127.0.0.1",0,app,threaded=True)
    threading.Thread(target=server.serve_forever,daemon=True).start()
    base=f"http://127.0.0.1:{server.server_port}"
    try:
        with sync_playwright() as playwright:
            browser=playwright.chromium.launch(executable_path=os.environ.get("CHROMIUM_PATH","/usr/bin/chromium"),headless=True,args=["--no-sandbox","--no-proxy-server"])
            for preference in ("dark","light"):
              for w,h in [(360,800),(375,812),(430,900),(711,900),(768,900),(1440,900)]:
                page=browser.new_page(viewport={"width":w,"height":h},service_workers="block",user_agent=("Mozilla/5.0 (Linux; Android 14; Pixel 7; wv) AppleWebKit/537.36 Version/4.0 Chrome/131.0.0.0 Mobile Safari/537.36" if w==375 else None))
                page.add_init_script("localStorage.setItem('dth:theme', "+repr(preference)+")")
                page.route("**/*",lambda r:r.continue_() if urlparse(r.request.url).hostname=="127.0.0.1" and r.request.method=="GET" else r.abort())
                errors=[];page.on("pageerror",lambda err:errors.append(str(err)))
                page.goto(base+"/",wait_until="domcontentloaded")
                page.locator(".bento-filter").first.wait_for()
                page.wait_for_timeout(250)
                assert page.evaluate("document.documentElement.scrollWidth")<=w+1
                width = page.locator("#main-content").bounding_box()["width"]
                assert (width <= 430 if w<1024 else 1024 <= width <= 1200), (w,width)
                assert page.evaluate("document.documentElement.dataset.theme")=="light"
                assert page.evaluate("localStorage.getItem('dth:theme')")==preference
                assert page.locator(".ct-public-header .brand-title").evaluate("e=>getComputedStyle(e).color")=="rgb(15, 23, 42)"
                assert page.locator("#heroPrimaryCta").is_visible()
                hero=page.locator(".dth-ux-hero").bounding_box()
                art=page.locator(".bento-hero-art").bounding_box()
                title=page.locator(".dth-ux-hero-title").bounding_box()
                assert hero["height"]<400 and abs(art["y"]-title["y"])<100,(w,hero,art,title)
                menu=page.locator("#dthMenuToggleBtn")
                assert menu.is_visible() and page.locator("#btnHeaderCmdPalette").is_visible()
                for control in (menu,page.locator("#btnHeaderCmdPalette"),page.locator("#headerCartBtn")):
                    bounds=control.bounding_box();assert bounds["width"]>=44 and bounds["height"]>=44,(w,bounds)
                assert page.locator("#bentoSiteHeader").evaluate("e=>getComputedStyle(e).backdropFilter")=="none"
                assert page.locator("#heroPrimaryCta").evaluate("e=>getComputedStyle(e).backgroundColor")=="rgb(79, 70, 229)"
                assert page.locator(".bento-cart-count").inner_text()=="0/10"
                if w<1024: assert page.locator(".bento-quick-panel").bounding_box()["y"]<hero["y"]
                assert page.locator("#headerCartBtn").is_visible()
                for selector in ("#dthMenuToggleBtn svg","#btnHeaderCmdPalette svg","#headerCartBtn svg"):
                    assert page.locator(selector).evaluate("e=>getComputedStyle(e).stroke")=="rgb(15, 23, 42)"
                if w>=1024:
                    assert page.locator(".dth-pc-nav").is_visible()
                    assert page.locator("#bentoSiteHeader").bounding_box()["width"]>=1024
                    assert page.locator("#bentoDesktopCurrency").is_visible()
                    # Use the genuine existing currency controls; no new pricing logic.
                    price=page.locator("[data-bento-kind=locket] .dth-svc-card__price")
                    original=price.inner_text()
                    page.locator("#bentoDesktopCurrency [data-currency=USD]").click()
                    page.wait_for_function("(old)=>document.querySelector('[data-bento-kind=locket] .dth-svc-card__price').textContent.trim()!==old.trim()",arg=original)
                    page.locator("#bentoDesktopCurrency [data-currency=VND]").click()
                    page.wait_for_function("(old)=>document.querySelector('[data-bento-kind=locket] .dth-svc-card__price').textContent.trim()===old.trim()",arg=original)
                nav=page.locator("#dthMobileStickyBar")
                assert nav.is_visible()
                assert nav.locator(".dth-sticky-label").all_text_contents()==["Trang chủ","Dịch vụ","Lịch sử","Hỗ trợ","Tài khoản"]
                print(preference,w,"home",page.locator("#main-content").bounding_box(),nav.bounding_box(),flush=True)
                if w in (375,711,1440):page.screenshot(path=f"/tmp/dthub-bento-v2-home-{preference}-{w}.png")
                menu.click();assert menu.get_attribute("aria-expanded")=="true"
                page.locator("#dthDrawerCloseBtn").click();assert menu.get_attribute("aria-expanded")=="false"
                page.locator("[data-bento-filter=locket]").click()
                assert page.locator("#dthServicePicker [data-bento-kind=locket]").is_visible()
                assert not page.locator("#dthServicePicker [data-bento-kind=mxh]").is_visible()
                page.locator("[data-bento-filter=all]").click()
                assert page.locator("#dthServicePicker [data-bento-kind=mxh]").is_visible()
                assert page.locator("#khac").is_visible()
                page.locator("[data-bento-support]").click()
                page.wait_for_function("location.hash==='#khac'")
                page.goto(base+"/?tab=locket",wait_until="domcontentloaded")
                page.locator("#locketUserInput").wait_for()
                assert page.locator("#btnCheckLocketUser").is_visible()
                assert page.locator("#lhStep2Bar .lh-flow-steps").is_visible()
                assert page.evaluate("document.documentElement.scrollWidth")<=w+1
                p0=page.locator(".locket-pkg-item[data-pkg=no_dns]")
                p0.click();assert p0.get_attribute("aria-pressed")=="true"
                if w==375:
                    page.screenshot(path=f"/tmp/dthub-bento-v2-order-{preference}-{w}.png")
                    page.locator("details:has(#locketIsGift) > summary").click()
                    page.locator("#locketIsGift").check()
                    gift=page.locator("#locketGiftFields .bento-gift-choice[data-option=confess]")
                    gift.click()
                    assert page.locator("#locketGiftTheme").input_value()=="confess"
                    assert gift.get_attribute("aria-pressed")=="true"
                    page.locator("#locketIsGift").uncheck()
                # Display-only unpaid fixture; no real QR URL, request, or account values.
                page.evaluate("""() => {
                    const m=document.querySelector('#paymentModal');
                    for(const [id,value] of Object.entries({payModalOrderId:'QA-FIXTURE',payModalAmount:'—',payModalBankName:'Test only',payModalAccNo:'—',payModalAccName:'—',payModalContent:'QA — không thanh toán'}))document.getElementById(id).textContent=value;
                    m.style.display='flex';m.setAttribute('aria-hidden','false');m.classList.add('active');
                }""")
                page.locator("#paymentModal .modal-card").wait_for()
                assert page.locator("#paymentModal .modal-card").bounding_box()["width"]<=min(w,430)+1
                assert page.locator("#payModalContent").is_visible()
                assert page.locator("#btnConfirmPaidNow").is_visible()
                if w==375:page.screenshot(path="/tmp/dthub-bento-payment-fixture.png")
                page.evaluate("""() => {document.querySelector('#paymentModal').style.display='none';window.openReceiptModal({order_id:'QA-FIXTURE',status:'PENDING',package_name:'Test only',amount_formatted:'—'});}""")
                page.wait_for_function("document.querySelector('#receiptCanvas').getAttribute('aria-label')?.includes('CHƯA XÁC NHẬN')")
                if w==375:page.screenshot(path="/tmp/dthub-bento-receipt-fixture.png")
                page.evaluate("""() => {window.closeReceiptModal();window.openReceiptModal({order_id:'QA-FIXTURE',status:'COMPLETED',package_name:'Synthetic fixture — test only',amount_formatted:'—'});}""")
                page.wait_for_function("document.querySelector('#receiptCanvas').getAttribute('aria-label')?.includes('THANH TOÁN THÀNH CÔNG')")
                if w==375:page.screenshot(path="/tmp/dthub-bento-receipt-confirmed-fixture.png")
                assert not errors,errors
                print(preference,w,"order/payment/receipt checked",flush=True)
                page.goto(base+"/tra-cuu",wait_until="domcontentloaded")
                assert page.locator("#lookupOrderCode").is_visible()
                page.locator("#bentoLookupFaq summary").first.click()
                assert page.locator("#bentoLookupFaq details").first.get_attribute("open") is not None
                assert page.evaluate("document.documentElement.dataset.theme")=="light"
                page.goto(base+"/status",wait_until="domcontentloaded")
                page.wait_for_function("(pref)=>document.documentElement.dataset.theme===pref",arg=preference)
                assert page.evaluate("localStorage.getItem('dth:theme')")==preference
                page.close()
            for w in (375,711,1440):
              for scale in ("1.15","1.3"):
                page=browser.new_page(viewport={"width":w,"height":812},service_workers="block")
                page.add_init_script("localStorage.setItem('dth:font-scale', "+repr(scale)+")")
                page.route("**/*",lambda r:r.continue_() if urlparse(r.request.url).hostname=="127.0.0.1" and r.request.method=="GET" else r.abort())
                page.goto(base+"/",wait_until="domcontentloaded");page.locator(".bento-filter").first.wait_for()
                assert page.evaluate("document.documentElement.scrollWidth")<=w+1
                for selector in ("#dthMenuToggleBtn","#heroQuickSearchInput","#headerCartBtn"):
                    box=page.locator(selector).bounding_box();assert box and box["x"]>=0 and box["x"]+box["width"]<=w+1,(w,scale,selector,box)
                print(w,scale,"font scale layout tested",flush=True);page.close()
            browser.close()
    finally:server.shutdown()
