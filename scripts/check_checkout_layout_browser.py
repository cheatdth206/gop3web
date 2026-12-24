"""Browser regression for checkout; run only against an isolated local Flask server.
Requires Playwright + Chromium. Start the app with a disposable SQLite DATABASE_URL.
Optional CHROMIUM_PATH points to a local Chromium binary. No external requests,
real orders or transfers are permitted by this script.
"""
from playwright.sync_api import sync_playwright
from urllib.parse import urlparse
import json, os
BASE='http://127.0.0.1:8765'
def setup(page):
    page.route('**/*', lambda r: r.continue_() if urlparse(r.request.url).hostname in ('127.0.0.1','localhost') and r.request.method == "GET" else r.abort())
    page.on('pageerror',lambda exc: print('PAGEERROR',exc))
    # Mock status polling for synthetic order; never create a real order.
    page.route('**/api/payment/check/**', lambda r:r.fulfill(status=200,content_type='application/json',body='{"success":true,"status":"PENDING","paid":false}'))
def check_layout(page,w,h):
    page.goto(BASE+'/?tab=locket',wait_until='domcontentloaded')
    page.wait_for_function('typeof window.openPaymentModal === "function"')
    page.wait_for_timeout(500)
    page.evaluate("document.documentElement.setAttribute('data-theme','dark')")
    page.evaluate("""() => window.openPaymentModal({order_id:'LKQATEST01',qr_url:'/static/img/placeholder-vietqr.svg',amount:30000,service_name:'Giữ Gold (Vĩnh Viễn)',expires_at_ms:Date.now()+900000,content:'LKQATEST01',bank_name:'Ngân hàng thử nghiệm',account_number:'TEST123456789',account_name:'QA TEST ONLY'})""")
    page.wait_for_timeout(350)
    result=page.evaluate("""() => {
      const sel=s=>document.querySelector(s), rect=s=>{const r=sel(s).getBoundingClientRect();return {x:r.x,y:r.y,w:r.width,h:r.height,b:r.bottom}};
      const b=sel('#paymentModal .modal-body'), q=rect('.qr-code-wrapper'), d=rect('#paymentModal .bank-details-box'), f=rect('#paymentModal .modal-footer'), m=rect('#paymentModal .modal-card'), qr=rect('#qrImage');
      return {q,d,f,m,qr,columns:getComputedStyle(b).gridTemplateColumns,body:rect('#paymentModal .modal-body'),overflow:b.scrollWidth>b.clientWidth+2,scrollable:b.scrollHeight>b.clientHeight,amount:sel('#payModalAmount').textContent,btn:document.elementFromPoint(f.x+f.w/2,f.y+f.h/2)?.closest('#btnConfirmPaidNow')!==null}
    }""")
    print('PAY',w,h,json.dumps(result,ensure_ascii=False))
    assert not result['overflow'],result
    assert result['q']['x']>=result['m']['x'] and result['qr']['w']>=160
    assert abs(result['qr']['w']-result['qr']['h'])<2
    assert result['qr']['b'] <= result['body']['b']+1 or result['scrollable'], result
    assert result['body']['b'] <= result['f']['y']+1 and result['f']['b'] <= h+1
    assert '30' in result['amount']
    if w<640: assert abs(result['q']['x']-result['d']['x'])<2 and abs(result['q']['w']-result['d']['w'])<2
    else: assert abs(result['q']['y']-result['d']['y'])<2
    if w==768: page.screenshot(path='/tmp/dth-qr-768.png')
    page.locator('#paymentModal .modal-body').evaluate('(e)=>e.scrollTop=e.scrollHeight')
    assert page.locator('#btnConfirmPaidNow').is_visible()
    page.locator('#btnCloseModal').click()
    assert not page.locator('#paymentModal').is_visible()
def check_form(page,w):
    page.goto(BASE+'/?tab=locket',wait_until='domcontentloaded')
    page.wait_for_function('typeof window.openPaymentModal === "function"')
    page.wait_for_timeout(900)
    page.evaluate("document.documentElement.setAttribute('data-theme','dark')")
    # Use isolated sample profile, do not query real customer.
    page.evaluate("""() => renderLocketUserPreview({username:'qa_sample',display_name:'Tài khoản QA thử nghiệm',uid:'TESTUID123456789012345678901234567890',profile_picture_url:'/static/img/placeholder-locket.svg',has_gold:false})""")
    page.locator('.locket-pkg-item[data-pkg=no_dns]').click()
    assert page.locator('.locket-pkg-item[data-pkg=no_dns]').get_attribute('aria-pressed')=='true'
    page.locator('.locket-pkg-item[data-pkg=with_dns]').press('Enter')
    assert page.locator('.locket-pkg-item[data-pkg=with_dns]').get_attribute('aria-pressed')=='true'
    assert page.locator('#btnSubmitLocket').is_visible(), 'inline pay hidden'
    assert not page.locator('#mobileStickyCheckoutBar').is_visible()
    if w==768:
        page.locator('#locketForm').scroll_into_view_if_needed()
        page.screenshot(path='/tmp/dth-locket-768.png')
    page.goto(BASE+'/?tab=mxh',wait_until='domcontentloaded')
    page.wait_for_function('typeof renderMxhSmartPicker === "function"')
    page.wait_for_timeout(800)
    page.evaluate("document.documentElement.setAttribute('data-theme','dark')")
    page.evaluate("""() => {
      gMxhServices=[
      {service_id:'101',name:'Tim Việt tốc độ nhanh',platform:'tiktok',action:'like',category:'TikTok Like',rate:500,min:100,max:10000,price_per_unit:0.5},
      {service_id:'102',name:'View Video VIP',platform:'tiktok',action:'view',category:'TikTok View',rate:100,min:100,max:10000,price_per_unit:0.1},
      {service_id:'103',name:'Tim Tây',platform:'tiktok',action:'like',category:'TikTok Like',rate:250,min:100,max:10000,price_per_unit:0.25}];
      gMxhLastFilteredServices=gMxhServices;gMxhSelectedService=gMxhServices[0];gMxhPickerSearch='';renderMxhSmartPicker();initMxhSmartPicker();
    }""")
    page.locator('#mxhPickerSearchInput').wait_for(state='visible')
    rows=page.locator('#mxhServerList .mxh-radio-row')
    initial=rows.evaluate_all('(rs)=>rs.map(r=>[r.querySelector(".mxh-radio-code").textContent,r.dataset.serviceId])')
    assert initial==[['S1','102'],['S2','103'],['S3','101']],initial
    page.locator('#mxhPickerSearchInput').fill('S2')
    assert rows.count()==1 and rows.first.get_attribute('data-service-id')==initial[1][1]
    assert rows.first.locator('.mxh-radio-code').inner_text()=='S2'
    page.locator('#mxhPickerSearchInput').fill('viet nhanh')
    assert rows.count()==1 and rows.first.get_attribute('data-service-id')=='101'
    page.locator('#mxhPickerSearchInput').fill('khong ton tai xyz')
    assert rows.count()==0 and '0 / 3' in page.locator('#mxhPickerResultCount').inner_text()
    page.locator('#btnClearMxhPickerSearch').click()
    assert rows.count()==3
    assert page.locator('#btnSubmitMXH').is_visible(), 'inline pay hidden'
    assert not page.locator('#mobileStickyCheckoutBar').is_visible()
    if w<900:
      assert page.locator('#mxhPlatformFilter').evaluate('(e)=>e.scrollWidth <= e.clientWidth + 2')
      assert page.locator('#mxhActionFilter').evaluate('(e)=>e.scrollWidth <= e.clientWidth + 2')
    if w==768:
      page.locator('#mxhPlatformFilter').scroll_into_view_if_needed()
      page.screenshot(path='/tmp/dth-mxh-768.png')
    print('FORMS',w,'PASS', initial)
with sync_playwright() as p:
  browser=p.chromium.launch(executable_path=os.environ.get('CHROMIUM_PATH'),args=['--no-sandbox','--disable-dev-shm-usage'],headless=True)
  for w,h in [(320,568),(390,844),(768,1024),(834,1194),(1024,768),(1440,900)]:
    page=browser.new_page(viewport={'width':w,'height':h},device_scale_factor=1,is_mobile=w<900,has_touch=w<900)
    setup(page)
    check_layout(page,w,h)
    if w in (390,768,1024): check_form(page,w)
    page.close()
  browser.close()
