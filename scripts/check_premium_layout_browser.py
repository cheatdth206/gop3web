"""Responsive Premium checkout regression; use only a disposable local Flask server.

Requires Playwright and Chromium. Intercepts order submission and disallows
all external requests. No actual order or payment is created.
"""
import os
from urllib.parse import urlparse
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8765"
SAMPLE = {
    "canva": {
        "name": "Canva", "input_label": "Email nhận bản quyền",
        "features": ["Tính năng thử nghiệm", "Hỗ trợ thử nghiệm"],
        "packages": {
            "one": {"name": "Gói 1 tháng", "duration": "1 tháng", "price": 30000, "desc": "Gói thử nghiệm"},
            "three": {"name": "Gói 3 tháng", "duration": "3 tháng", "price": 80000, "desc": "Gói thử nghiệm"},
        },
    },
    "another": {"name": "Dịch vụ tên dài thử nghiệm", "packages": {"one": {"name": "1 tháng", "price": 50000}}},
}

def assert_actions(page, selector, width):
    row = page.locator(selector)
    row.scroll_into_view_if_needed()
    result = row.evaluate("""e => {
        const r = e.getBoundingClientRect();
        const b = [...e.querySelectorAll(':scope > button')].filter(b=>b.getClientRects().length).map(b => {
            const x=b.getBoundingClientRect();
            const label=b.querySelector('span')?.getBoundingClientRect();
            return {left:x.left,right:x.right,top:x.top,bottom:x.bottom,width:x.width,height:x.height,
                    textFits:!label || (label.left>=x.left-1 && label.right<=x.right+1),
                    hasText:!!b.textContent.trim()};
        });
        return {left:r.left,right:r.right,width:r.width,overflow:e.scrollWidth>e.clientWidth+2,buttons:b};
    }""")
    assert not result["overflow"], result
    assert len(result["buttons"]) == 2, result
    a, b = result["buttons"]
    for btn in (a,b):
        assert btn["width"] >= 100 and btn["height"] >= 44 and btn["textFits"] and btn["hasText"], result
        assert btn["left"] >= result["left"]-1 and btn["right"] <= result["right"]+1 <= width+1, result
    if width <= 899:
        assert a["bottom"] <= b["top"]+1 and abs(a["width"]-b["width"]) <= 2, result
    else:
        assert a["right"] <= b["left"]+1, result
    return result

def check(page, width, theme):
    mocked = []
    def route(r):
        p = urlparse(r.request.url)
        if p.hostname not in ("127.0.0.1","localhost"):
            return r.abort()
        if p.path == "/api/premium/services":
            return r.fulfill(json={"success":True,"market_enabled":True,"services":SAMPLE})
        if p.path == "/api/premium/order" and r.request.method == "POST":
            mocked.append(r.request.post_data_json)
            return r.fulfill(json={"success": True, "order": {
                "order_id":"PRQATEST01", "amount":80000, "qr_url":"/static/img/placeholder-vietqr.svg",
                "service_name":"Canva QA", "content":"PRQATEST01", "expires_at_ms":9999999999999,
                "bank_name":"QA ONLY", "account_number":"TEST", "account_name":"QA ONLY"
            }})
        if p.path == "/api/payment/check/PRQATEST01":
            return r.fulfill(json={"success": True, "status":"PENDING", "paid":False})
        return r.continue_() if r.request.method == "GET" else r.abort()
    page.route("**/*", route)
    page.goto(BASE+"/?tab=premium", wait_until="domcontentloaded")
    page.wait_for_function("typeof renderPremiumPlatforms === 'function'")
    page.wait_for_timeout(1200)
    assert page.locator("#panel-premium").count() == 1, "Enable Premium in the isolated Flask test configuration"
    page.evaluate("""data => {
        gPremiumServices = data; gSelectedPremPlatform = 'canva'; renderPremiumPlatforms();
    }""", SAMPLE)
    page.evaluate("(theme)=>document.documentElement.setAttribute('data-theme',theme)", theme)
    page.locator('#premPackagesGrid [data-pkg-id="three"]').click()
    assert "80" in page.locator("#premSummaryTotal").inner_text()
    result = assert_actions(page, "#premiumOrderForm .dth-order-action-row", width)
    assert not page.locator("#mobileStickyCheckoutBar").is_visible()
    assert not page.locator("#premNoteInput").is_visible()
    assert not page.locator("#premFeaturesList").is_visible()
    page.locator(".premium-optional-details summary").click()
    page.locator("#premNoteInput").fill("QA note")
    page.locator(".premium-optional-details summary").click()
    page.locator(".premium-info-details summary").first.click()
    assert page.locator("#premFeaturesList").is_visible()
    page.locator(".premium-info-details summary").first.click()
    page.locator("#btnToggleVoucher_prem").click()
    assert page.locator("#voucherInput_prem").is_visible()
    page.locator("#btnToggleVoucher_prem").click()
    if width <= 899:
        assert page.locator("#premPlatformFilter").evaluate("e=>e.scrollWidth<=e.clientWidth+2")
    page.locator("#premTargetInput").fill("qa@example.test")
    page.locator("#premZaloInput").fill("0900000000")
    if width==711:
        page.locator("#privacyConsentRow_premium").scroll_into_view_if_needed()
        page.screenshot(path="/tmp/dth-premium-711.png")
    # Test both actions against a mock request, never a real bank/order.
    page.locator("#btnAddPremiumToCart").click()
    assert page.evaluate("getCartItems().some(x=>x.service_type==='premium'&&x.package_id==='three'&&x.amount===80000)")
    # Some add-to-cart configurations open a modal; close it without checkout.
    if page.locator("#cartModal").is_visible():
        page.evaluate("closeCartModal()")
    # Explicit consent must still gate the form.
    page.locator("#btnSubmitPremium").click()
    page.wait_for_timeout(300)
    assert not mocked
    page.locator("#privacyConsentCb_premium").check()
    page.locator("#btnSubmitPremium").click()
    page.locator("#paymentModal").wait_for(state="visible",timeout=10000)
    assert len(mocked)==1 and mocked[0]["package_id"]=="three" and mocked[0]["note"]=="QA note"
    assert "80" in page.locator("#payModalAmount").inner_text()
    page.locator("#btnCloseModal").click()
    print(f"PASS PREMIUM {width}px {theme}: {result}")
    # Verify the common fix on previously affected and nearby checkout rows.
    for tab, target in (("hotlike","#panel-hotlike .dth-order-action-row"),("locket","#locketForm .dth-order-action-row"),("mxh","#mxhForm .dth-order-action-row")):
        page.goto(BASE+"/?tab="+tab,wait_until="domcontentloaded")
        page.wait_for_timeout(450)
        if page.locator(target).is_visible():
            assert_actions(page,target,width)
            print(f"PASS {tab} actions {width}px")
        else:
            print(f"SKIP {tab} actions {width}px: current local config hides form")

if __name__ == "__main__":
    with sync_playwright() as p:
        browser=p.chromium.launch(executable_path=os.environ.get("CHROMIUM_PATH"),args=["--no-sandbox","--disable-dev-shm-usage"],headless=True)
        for width,height in [(320,568),(390,844),(711,1024),(768,1024),(834,1194),(1024,768),(1440,900)]:
            page=browser.new_page(viewport={"width":width,"height":height},device_scale_factor=1,is_mobile=width<900,has_touch=width<900)
            check(page,width,"dark" if width in (320,711,768,1024) else "light")
            page.close()
        browser.close()
