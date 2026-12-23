"""Local isolated read-only browser matrix; no production or provider traffic."""
import json,os,sys,threading,time
from datetime import timedelta
from xml.etree import ElementTree
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlparse
from unittest.mock import patch
from werkzeug.serving import make_server
from playwright.sync_api import sync_playwright
sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
with TemporaryDirectory(prefix="dth-responsive-") as tmp:
 os.environ["DATABASE_URL"]=f"sqlite:///{tmp}/qa.sqlite"
 for flag in ("FEATURE_OFFLINE_CUSTOMER_HANDBOOK","FEATURE_AI_BUDGET_COMBO_BUILDER","FEATURE_AI_SALES_CAPTION_TOOL"):os.environ[flag]="1"
 from app import app
 import requests
 import models
 from services.auth_session import upsert_auth_user, issue_session
 from services.auth_providers import AuthIdentity
 from flask import make_response, request as freq
 app.config["TESTING"]=True
 with app.test_request_context("/"):
  db=models.SessionLocal()
  try:
   user=upsert_auth_user(db,AuthIdentity(provider="zalo",external_id="bento-qa-fixture",display_name="Bento QA"))
   response=make_response("ok")
   issue_session(db,response,user,provider="zalo",req=freq)
   now=models.now_gmt7()
   db.add(models.Order(order_id="LKQA000001",service_type="locket",package_name="Gói kiểm thử",amount=10000,status="PENDING",zalo="0900000000",token="fixture-dth-bento",expires_at=now+timedelta(minutes=10),user_id=user.id))
   db.add(models.PayForMeLink(token="bento-pay-fixture-000001",order_code="LKQA000001",sender_alias="QA",expires_at=now+timedelta(minutes=10)))
   db.add(models.GiftLink(gift_token="bento-gift-fixture-0001",order_code="LKQA000001",service_code="locket",package_name="Gói kiểm thử",quantity=1,sender_name="QA",wish_message="Kiểm thử giao diện",card_theme="birthday",claim_status="READY"))
   db.commit()
   customer_name,customer_value=response.headers["Set-Cookie"].split(";",1)[0].split("=",1)
  finally:db.close()
 with app.test_client() as client:
  with client.session_transaction() as sess:
   sess.update(is_admin=True,admin_logged_in=True,admin_role="owner",admin_username="bento_qa",admin_expires_at=time.time()+3600,admin_2fa_passed=True)
  admin_cookie=client.get_cookie(app.config.get("SESSION_COOKIE_NAME","session"))
  sitemap=client.get("/sitemap.xml").data
 try:
  sitemap_paths=[urlparse(e.text).path for e in ElementTree.fromstring(sitemap).iter() if e.tag.endswith("loc") and e.text]
 except ElementTree.ParseError:sitemap_paths=[]

 server=make_server("127.0.0.1",0,app,threaded=True)
 threading.Thread(target=server.serve_forever,daemon=True).start()
 base=f"http://127.0.0.1:{server.server_port}"
 routes=["/","/?tab=locket","/?tab=mxh","/dac-quyen-vip","/blog","/danh-gia","/status","/dang-nhap","/tra-cuu","/goi-y-combo","/so-tay","/viet-caption-ai","/tai-video-tiktok-khong-logo","/dich-vu/locket-gold","/privacy","/admin/login","/nonexistent-bento-check"]
 routes += ["/tai-khoan","/gift/bento-gift-fixture-0001","/pay/bento-pay-fixture-000001","/admin"]
 if os.environ.get("BENTO_SITEMAP"): routes=list(dict.fromkeys(routes+sitemap_paths+["/admin/settings","/admin/mxh","/admin/locket","/admin/hotlike","/admin/premium","/admin/vouchers","/admin/reviews","/admin/stock-vault","/admin/customers"]))
 if os.environ.get("BENTO_HOME_ONLY"): routes=["/"]
 if os.environ.get("BENTO_GATED_ONLY"):routes=["/","/goi-y-combo","/so-tay","/viet-caption-ai"]
 try:
  with patch.object(requests.sessions.Session,"request",side_effect=requests.ConnectionError("Offline QA")),sync_playwright() as pw:
   browser=pw.chromium.launch(executable_path=os.environ.get("CHROMIUM_PATH","/usr/bin/chromium"),args=["--no-sandbox","--no-proxy-server","--disable-dev-shm-usage"])
   sizes=[(360,800),(390,844),(430,932),(717,512),(820,1180),(1024,768),(1440,900)]
   if os.environ.get("BENTO_SITEMAP"):sizes=[(390,844),(1440,900)]
   for w,h in sizes:
    ctx=browser.new_context(viewport={"width":w,"height":h},service_workers="block")
    ctx.add_init_script("localStorage.setItem('dth:theme','light')")
    ctx.route("**/*",lambda r:r.continue_() if urlparse(r.request.url).hostname=="127.0.0.1" and r.request.method=="GET" else r.abort())
    page=ctx.new_page(); errors=[];page.on("pageerror",lambda err:errors.append(str(err)))
    for path in routes:
     errors.clear()
     try:
      if path=="/tai-khoan":ctx.add_cookies([{"name":customer_name,"value":customer_value,"domain":"127.0.0.1","path":"/"}])
      if path.startswith("/admin") and path!="/admin/login":ctx.add_cookies([{"name":admin_cookie.key,"value":admin_cookie.value,"domain":"127.0.0.1","path":"/"}])
      res=page.goto(base+path,wait_until="domcontentloaded",timeout=12000);page.wait_for_timeout(150)
      info=page.evaluate("""() => {
      const rect=sel=>{const e=document.querySelector(sel);if(!e)return null;let c=getComputedStyle(e),r=e.getBoundingClientRect();return {x:r.x,y:r.y,w:r.width,h:r.height,bottom:r.bottom,display:c.display,position:c.position,cols:c.gridTemplateColumns,z:c.zIndex}};
      return {sheet:[...document.styleSheets].some(s=>s.href?.includes('/css/bento_brutal.css')),width:document.documentElement.scrollWidth,geom:{header:rect('header.ct-public-header.site-header'),dock:rect('#dthMobileStickyBar'),nav:rect('.dth-pc-nav'),main:rect('#main-content'),intro:rect('.bento-intro'),grid:rect('#dthServicePicker .dth-svc-grid'),speed:rect('#dthSpeedDialRoot'),search:rect('#heroQuickSearchForm'),filter:rect('.bento-filters')}}
      }""")
      print(json.dumps(dict(w=w,h=h,path=path,status=res.status,errors=errors,info=info),ensure_ascii=False),flush=True)
      if path=="/":page.screenshot(path=f"/tmp/bento-responsive-{w}.png")
     except Exception as exc:print(json.dumps(dict(w=w,h=h,path=path,error=str(exc)[:300])),flush=True)
    ctx.close()
   browser.close()
 finally:server.shutdown()
