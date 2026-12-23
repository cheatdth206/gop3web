#!/usr/bin/env python3
"""Optional UI regression smoke test. pip install playwright; playwright install chromium.
Run from repository root: python scripts/verify_mobile_native.py.
Tests only a local SQLite app and intercepts every payment POST with a non-payment QR.
Set DTH_CHROMIUM to an existing Chromium executable; DTH_UI_ARTIFACTS for screenshots.
"""
import os,sys,json,threading,io,base64,tempfile
from pathlib import Path
sys.path.insert(0,os.getcwd())
workspace=tempfile.TemporaryDirectory(prefix='dth-native-ui-')
artifacts=Path(os.environ.get('DTH_UI_ARTIFACTS',workspace.name));artifacts.mkdir(parents=True,exist_ok=True)
os.environ.update(DATABASE_URL='sqlite:///'+str(Path(workspace.name)/'test.db'),FEATURE_COMMAND_PALETTE_SEARCH='true',FEATURE_A11Y_THEME_AND_FONT_SCALE='true',FEATURE_AI_PACKAGE_CONSULTANT='true')
import app as m
from werkzeug.serving import make_server
from playwright.sync_api import sync_playwright
import qrcode
cfg=json.load(open('config.example.json'))
cfg['services_enabled'].update({'premium':True,'mxh':True,'locket':True,'top':True})
m.load_config=lambda:cfg
m.get_services_enabled=lambda fallback=None: {k:True for k in ['chungsuc','hotlike','locket','mxh','premium','top']}
import models
db=models.SessionLocal()
for row in db.query(models.ServiceConfig).all():
 row.is_active=True; row.status_state='OPERATIONAL'
db.commit();db.close()
server=make_server('127.0.0.1',0,m.app,threaded=True)
threading.Thread(target=server.serve_forever,daemon=True).start()
out=io.BytesIO();qrcode.make('DTHUB-LOCAL-TEST-NOT-A-PAYMENT').save(out,format='PNG')
qr='data:image/png;base64,'+base64.b64encode(out.getvalue()).decode()
base=f'http://127.0.0.1:{server.server_port}'
with sync_playwright() as p:
 b=p.chromium.launch(executable_path=os.environ.get('DTH_CHROMIUM') or None,args=['--no-sandbox','--disable-dev-shm-usage'])
 for w,h,theme in [(320,700,'dark'),(375,812,'light'),(390,844,'dark'),(712,1024,'dark'),(712,1024,'light'),(768,1024,'dark')]:
  c=b.new_context(viewport={'width':w,'height':h},is_mobile=True,has_touch=True,color_scheme='dark',service_workers='block',device_scale_factor=1)
  c.add_init_script("localStorage.setItem('dth:theme', "+json.dumps(theme)+");")
  quotes=[]
  def route(r):
   if not r.request.url.startswith(base):return r.abort()
   if '/api/topup/quote' in r.request.url and r.request.method=='POST':
    quotes.append(r.request.post_data_json)
    return r.fulfill(json={'ok':True,'quote':{'ref_code':'NAPTEST123','qr_url':qr,'amount_formatted':'200.000đ','method_label':'Chuyển khoản ngân hàng nội địa'}})
   if r.request.method not in ('GET','HEAD'):return r.abort()
   return r.continue_()
  c.route('**/*',route)
  page=c.new_page()
  errors=[]
  page.on('pageerror',lambda e:errors.append(str(e)))
  try:
   page.goto(base+'/',wait_until='domcontentloaded',timeout=20000);page.wait_for_timeout(700)
   if page.locator('#popupAnnouncementModal').is_visible():page.evaluate("window.closePopupAnnouncement?.()")
   data=page.evaluate("""()=>{const hero=document.querySelector('.dth-ux-hero'),h=getComputedStyle(hero),b=document.querySelector('#dthSpeedDialRoot'),q=b.getBoundingClientRect(), nav=document.querySelector('#dthMobileStickyBar');return {theme:document.documentElement.dataset.theme, width:innerWidth,scroll:document.documentElement.scrollWidth,heroBorder:h.borderTopWidth,heroBackground:h.backgroundColor,chat:q.width,chatVisible:getComputedStyle(b).visibility,chatHeader:!!b.closest('header'),nav:nav.querySelectorAll('a').length}}""")
   print(w,theme,'HOME',data,flush=True)
   assert data['width']==data['scroll'] and data['theme']==theme and data['heroBorder']=='0px'
   assert data['chatHeader'] and data['chat']>0 and data['chatVisible']=='visible' and data['nav']==3
   page.screenshot(path=str(artifacts / f'dth-{w}-{theme}-home.png'))
   assert page.locator('#btnOpenAiConsult').is_visible()
   assert page.locator('#btnSpeedDialHumanSupport').count()==0
   assert page.locator('#dthAssistantLauncher').count()==0
   page.locator('#btnOpenAiConsult').click(timeout=3000)
   assert page.locator('#aiConsultPanel').is_visible()
   page.locator('#btnCloseAiConsult').click(timeout=3000)
   print(w,theme,'AI direct open PASS',flush=True)
   page.goto(base+'/?tab=locket',wait_until='domcontentloaded');page.wait_for_timeout(500)
   assert page.locator('#panel-locket').is_visible()
   assert page.locator('#mobileStickyCheckoutBar').is_visible()
   assert not page.locator('#dthMobileStickyBar').is_visible()
   page.locator('#utilityStripToggle').click()
   page.screenshot(path=str(artifacts / f'dth-{w}-{theme}-locket.png'))
   page.locator('#utilityStripToggle').click()
   page.locator('#panel-locket .dth-summary-tier-meta').scroll_into_view_if_needed()
   page.screenshot(path=str(artifacts / f'dth-{w}-{theme}-footer.png'))
   page.goto(base+'/?tab=nap',wait_until='domcontentloaded');page.wait_for_timeout(500)
   page.locator('[data-amount="200000"]').click();page.locator('#btnTopupNext1').click()
   page.locator('input[name="topupMethod"][value="bank"]').check()
   page.locator('#btnTopupNext2').click()
   page.screenshot(path=str(artifacts / f'dth-{w}-{theme}-confirm.png'))
   page.locator('#btnTopupConfirmSubmit').click()
   page.locator('#topupResultBox').wait_for(state='visible')
   page.wait_for_timeout(600)
   result=page.evaluate("""()=>{let box=document.querySelector('#topupResultBox').getBoundingClientRect(),qr=document.querySelector('.dth-topup-qr').getBoundingClientRect();return {width:innerWidth,scroll:document.documentElement.scrollWidth,delta:Math.abs((box.left+box.width/2)-(qr.left+qr.width/2)),confirm:!!document.querySelector('#btnTopupConfirmSubmit').getClientRects().length,steps:!!document.querySelector('#dthTopupWizard .dth-wizard-steps').getClientRects().length,href:document.querySelector('#topupResultBox .dth-btn-primary').getAttribute('href'),qrWidth:qr.width,qrHeight:qr.height}}""")
   print(w,theme,'QUOTE',result,quotes,flush=True)
   assert result['width']==result['scroll'] and result['delta']<2 and not result['confirm'] and not result['steps'] and result['qrWidth']>100 and result['href']=='/tra-cuu?order=NAPTEST123'
   assert len(quotes)==1 and quotes[0]['amount']==200000
   page.screenshot(path=str(artifacts / f'dth-{w}-{theme}-quote.png'))
   page.locator('#btnTopupNewQuote').click()
   assert page.locator('#topupAmountInput').is_visible() and not page.locator('#topupResultBox').is_visible()
   print(w,theme,'RESET PASS',flush=True)
   if errors: print('PAGEERRORS',errors[:3],flush=True)
  except Exception as e:
   print('FAIL',w,theme,repr(e),flush=True);page.screenshot(path=str(artifacts / f'dth-{w}-{theme}-failure.png'));raise
  c.close()
 # Default when OS dark and no stored preference.
 c=b.new_context(viewport={'width':375,'height':812},color_scheme='dark',service_workers='block')
 page=c.new_page();page.route('**/*',lambda r:r.continue_() if r.request.url.startswith(base) and r.request.method=='GET' else r.abort())
 page.goto(base+'/',wait_until='domcontentloaded');page.wait_for_timeout(500);print('DEFAULT WITH DARK OS',page.evaluate('document.documentElement.dataset.theme'),flush=True)
 assert page.evaluate('document.documentElement.dataset.theme')=='light'
 b.close()
 server.shutdown()
