"""Regression for local isolated DTHub server at 127.0.0.1:8765.
Use synthetic DB/keys; block server network and stop real payment/provider calls.
This browser permits only loopback GETs; payment modal uses synthetic fixture.
Set CHROMIUM_PATH to the local Chromium binary."""
from playwright.sync_api import sync_playwright
from urllib.parse import urlparse
import json, os
base='http://127.0.0.1:8765'
with sync_playwright() as p:
 b=p.chromium.launch(executable_path=os.environ.get("CHROMIUM_PATH","/tmp/chromium"),args=['--no-sandbox','--disable-dev-shm-usage'],headless=True)
 for w,h in [(390,844),(711,995)]:
  c=b.new_context(viewport={'width':w,'height':h},service_workers='block',has_touch=True,is_mobile=True)
  c.add_init_script("if(!localStorage.getItem('dth:theme'))localStorage.setItem('dth:theme','light')")
  c.route('**/*',lambda r:r.continue_() if urlparse(r.request.url).hostname=='127.0.0.1' and r.request.method=='GET' else r.abort())
  pg=c.new_page();errs=[];pg.on('pageerror',lambda e:errs.append(str(e)))
  pg.goto(base+'/',wait_until='load')
  pg.locator('#dthMenuToggleBtn').click()
  dark=pg.locator('#dthSideDrawer [data-a11y-theme-opt="dark"]')
  dark.click();pg.wait_for_function("document.documentElement.dataset.theme==='dark'")
  pg.locator('#dthDrawerCloseBtn').click();pg.wait_for_timeout(200)
  assert pg.locator('html').get_attribute('data-theme')=='dark';pg.screenshot(path=f'/tmp/dth-auth-switch-{w}.png')
  pg.locator('#dthMobileStickyBar [aria-label="Tài khoản"]').click();pg.wait_for_function("document.documentElement.dataset.theme==='dark'")
  assert pg.locator('#magicEmailInput').is_visible()
  data=pg.evaluate("""() => {let el=document.querySelector('.dth-login-card'),f=document.querySelector('#magicEmailInput');return [getComputedStyle(el).backgroundColor,getComputedStyle(f).backgroundColor,getComputedStyle(f).color]}""")
  assert data[0]!='rgb(255, 255, 255)',data
  pg.screenshot(path=f'/tmp/dth-auth-login-final-{w}.png')
  # empty input validation only, no POST.
  pg.locator('#btnMagicLinkSubmit').click();pg.wait_for_timeout(150)
  pg.locator('#dthMobileStickyBar [aria-label="Dịch vụ"]').click();pg.wait_for_function("document.body.dataset.homeSection==='services'")
  assert pg.locator('#dthServicePicker').is_visible() and not pg.locator('.bento-intro').is_visible()
  pg.locator('#dthMobileStickyBar [aria-label="Hỗ trợ"]').click();pg.wait_for_function("document.body.dataset.homeSection==='support'")
  assert pg.locator('#khac').is_visible()
  pg.locator('#khac a[href="/?tab=guide"]').click();pg.wait_for_function("document.querySelector('#panel-guide')?.classList.contains('active')")
  assert not pg.locator('#lhStep2Bar .lh-flow-steps').is_visible()
  pg.goto(base+'/?tab=locket',wait_until='load')
  pg.evaluate("""() => openPaymentModal({order_id:'LKQA0001',qr_url:'/static/img/placeholder-vietqr.svg',amount:30000,service_name:'QA',expires_at_ms:Date.now()+900000,content:'LKQA0001',bank_bin:'970454',bank_id:'970454',bank_name:'QA BANK',account_number:'QA00000001',account_name:'QA TEST ONLY',status:'PENDING'})""")
  pg.wait_for_timeout(220)
  qr=pg.locator('#paymentModal .modal-card').evaluate("e=>[getComputedStyle(e).backgroundColor,getComputedStyle(e).color]")
  assert qr[0]=='rgb(255, 255, 255)',qr
  pg.screenshot(path=f'/tmp/dth-auth-qr-dark-{w}.png')
  pg.locator('#btnCloseModal').click()
  print('TARGET PASS',w,data,qr,errs,flush=True)
  assert not errs
  c.close()
 b.close()
