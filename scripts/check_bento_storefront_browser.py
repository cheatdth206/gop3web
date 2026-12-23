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
            for w,h in [(360,800),(375,812),(430,900),(711,900),(1280,900)]:
                page=browser.new_page(viewport={"width":w,"height":h},service_workers="block")
                page.route("**/*",lambda r:r.continue_() if urlparse(r.request.url).hostname=="127.0.0.1" and r.request.method=="GET" else r.abort())
                errors=[];page.on("pageerror",lambda err:errors.append(str(err)))
                page.goto(base+"/",wait_until="domcontentloaded")
                page.locator(".bento-filter").first.wait_for()
                page.wait_for_timeout(250)
                assert page.evaluate("document.documentElement.scrollWidth")<=w+1
                assert page.locator("#main-content").bounding_box()["width"]<=430
                menu=page.locator("#dthMenuToggleBtn")
                assert menu.is_visible() and page.locator("#btnHeaderCmdPalette").is_visible()
                assert page.locator("#headerCartBtn").is_visible()
                nav=page.locator("#dthMobileStickyBar")
                assert nav.is_visible()
                assert nav.locator(".dth-sticky-label").all_text_contents()==["Trang chủ","Dịch vụ","Lịch sử","Hỗ trợ","Tài khoản"]
                print(w,"home",page.locator("#main-content").bounding_box(),nav.bounding_box(),flush=True)
                if w in (375,1280):page.screenshot(path=f"/tmp/dthub-bento-home-{w}.png")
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
                if w in (375,1280):page.screenshot(path=f"/tmp/dthub-bento-order-{w}.png")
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
                print(w,"order/payment/receipt checked",flush=True)
                page.close()
            browser.close()
    finally:server.shutdown()
