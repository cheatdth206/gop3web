"""Local storefront A/B test. Run from checkout root with CHROMIUM_PATH.
Fixture switches on search and AI, uses disposable SQLite, blocks all outbound
provider requests, and permits browser loopback GET only. TEST_LAZY=1 enables
first-intent regression after the optimized build. Network is simulated, not
field Core Web Vitals; sizes are Python gzip of local resources.
"""
import sys,os,tempfile,threading,time,json,gzip,re
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit
from unittest.mock import patch
from werkzeug.serving import make_server
from playwright.sync_api import sync_playwright
root=Path.cwd();sys.path.insert(0,str(root))
tmp=tempfile.TemporaryDirectory()
os.environ["DATABASE_URL"]="sqlite:///"+tmp.name+"/qa.sqlite"
# Block outbound provider HTTP from backend. Browser likewise permits only loopback GET.
guard=patch("requests.sessions.Session.request",side_effect=RuntimeError("External provider call blocked in local performance fixture"))
guard.start()
os.environ["FEATURE_COMMAND_PALETTE_SEARCH"]="true"
os.environ["FEATURE_AI_PACKAGE_CONSULTANT"]="true"
from app import app
class Parser(HTMLParser):
 def __init__(self):super().__init__();self.assets=[];self.nodes=0;self.no=0
 def handle_starttag(self,tag,attrs):
  a=dict(attrs);self.nodes+=1
  if tag=="noscript":self.no+=1
  if not self.no and tag=="link" and a.get("rel")=="stylesheet":self.assets.append(("async_css" if a.get("media")=="print" else "blocking_css",a.get("href","")))
  if not self.no and tag=="script" and a.get("src"):self.assets.append(("js",a["src"]))
 def handle_endtag(self,t):
  if t=="noscript":self.no=max(0,self.no-1)
with app.test_client() as c:
 response=c.get("/"); data=response.data; p=Parser();p.feed(data.decode()); assert response.status_code==200
 metrics={"html_raw":len(data),"html_gzip":len(gzip.compress(data)),"source_nodes":p.nodes}
 for typ in ("blocking_css","async_css","js"):
  urls=list(dict.fromkeys(url for kind,url in p.assets if kind==typ)); fs=[root/urlsplit(url).path.lstrip("/") for url in urls if url.startswith("/static/")]
  metrics[typ]={"links":len([1 for k,u in p.assets if k==typ]),"unique":len(urls),"local_raw":sum(x.stat().st_size for x in fs if x.is_file()),"local_gzip":sum(len(gzip.compress(x.read_bytes())) for x in fs if x.is_file())}
 print("METRICS", json.dumps(metrics),flush=True)
srv=make_server("127.0.0.1",0,app,threaded=True);threading.Thread(target=srv.serve_forever,daemon=True).start();base="http://127.0.0.1:"+str(srv.server_port)
try:
 with sync_playwright() as pl:
  browser=pl.chromium.launch(executable_path=os.environ.get("CHROMIUM_PATH","/tmp/chromium"),headless=True,args=["--no-sandbox","--no-proxy-server","--disable-dev-shm-usage"])
  page=browser.new_page(viewport={"width":390,"height":844},device_scale_factor=2,is_mobile=True,service_workers="block")
  page.route("**/*",lambda r:r.continue_() if urlsplit(r.request.url).hostname=="127.0.0.1" and r.request.method=="GET" else r.abort())
  loaded=[];page.on("request",lambda request: loaded.append(urlsplit(request.url).path));errors=[];page.on("pageerror",lambda e:errors.append(str(e)))
  page.add_init_script("""window.__perf={lcp:0,cls:0,long:0};new PerformanceObserver(l=>{for(const x of l.getEntries())__perf.lcp=x.startTime}).observe({type:"largest-contentful-paint",buffered:true});new PerformanceObserver(l=>{for(const x of l.getEntries())if(!x.hadRecentInput)__perf.cls+=x.value}).observe({type:"layout-shift",buffered:true});new PerformanceObserver(l=>{for(const x of l.getEntries())__perf.long+=Math.max(0,x.duration-50)}).observe({type:"longtask",buffered:true})""")
  session=page.context.new_cdp_session(page);session.send("Network.enable");session.send("Network.emulateNetworkConditions",{"offline":False,"latency":150,"downloadThroughput":200000,"uploadThroughput":93750});session.send("Emulation.setCPUThrottlingRate",{"rate":4})
  page.goto(base+"/",wait_until="load",timeout=90000);page.wait_for_timeout(2000)
  info=page.evaluate("""()=>({...__perf,nodes:document.querySelectorAll('*').length,scrollWidth:document.documentElement.scrollWidth,header:!!document.querySelector('#bentoSiteHeader'),filters:document.querySelectorAll('[data-bento-filter]').length,nav:document.querySelectorAll('#bentoDesktopNav').length,trust:!!document.querySelector('#dthTrustBar')})""")
  print("BROWSER",json.dumps(info),"PAGEERRORS",len(errors),flush=True)
  page.locator("[data-bento-filter=locket]").click(timeout=10000);assert page.locator("[data-bento-kind=locket]").is_visible() and not page.locator("[data-bento-kind=mxh]").is_visible()
  page.locator("[data-bento-filter=all]").click();assert page.locator("[data-bento-kind=mxh]").is_visible()
  print("FILTER PASS",flush=True)
  if os.environ.get("TEST_LAZY") == "1":
   assert "/static/js/command_palette.js" not in loaded and "/static/js/search_index.js" not in loaded and "/static/js/ai_consult.js" not in loaded
   page.keyboard.press("Control+k");page.locator("#dthCmdkInput").wait_for(timeout=15000);page.locator("#dthCmdkInput").fill("locket")
   assert page.locator("#dthCmdkResults").inner_text().lower().find("locket")>=0
   page.keyboard.press("Escape");assert not page.locator("#dthCmdkOverlay").is_visible()
   page.locator("#btnHeaderCmdPalette").click();page.locator("#dthCmdkInput").wait_for();page.keyboard.press("Escape")
   page.locator("#btnOpenAiConsult").click();page.locator("#aiConsultPanel").wait_for(timeout=15000)
   assert page.locator("#aiConsultInput").is_visible()
   page.locator("#btnCloseAiConsult").click()
   assert not page.locator("#aiConsultPanel").is_visible()
   print("LAZY first shortcut, search, repeat open, AI panel and close PASS",flush=True)
  browser.close()
finally:srv.shutdown();guard.stop();tmp.cleanup()
