"""Isolated Chromium baseline for BUG-004/012 (not a production speed test).

Run only in the dedicated local QA runner. Synthetic SQLite and configuration;
browser GET/HEAD to loopback; all other origin/method requests blocked. Actual
Flask templates and checked-in static assets, no partner/payment/Telegram calls.
"""
import json
import os
import shutil
import statistics
import sys
import tempfile
import threading
import time
from collections import Counter
from pathlib import Path
from urllib.parse import urlparse
from unittest.mock import patch

if os.environ.get("DTH_ISOLATED_PERF_QA") != "1":
    raise SystemExit("This benchmark requires the isolated perf QA workflow")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
ARTIFACTS = ROOT / "qa-perf-output"
ARTIFACTS.mkdir(exist_ok=True)

PAGES = ["/?tab=mxh", "/tra-cuu", "/dich-vu/locket-gold", "/blog", "/danh-gia", "/status", "/"]
PATHS = {urlparse(path).path for path in PAGES}
READ_APIS = {
    "/api/public/config", "/api/public/services", "/api/public/recent-history",
    "/api/public/home-feed", "/api/mxh/services", "/api/services",
    "/api/premium/services",
}

OBSERVER = r"""
(() => {
  const metrics = window.__dthPerfQa = {shifts:[],longTasks:[],lcp:null};
  const rect = r => r ? [Math.round(r.x),Math.round(r.y),Math.round(r.width),Math.round(r.height)] : null;
  const label = node => {
    const el = node?.nodeType === 1 ? node : node?.parentElement;
    if (!el) return null;
    return (el.tagName || '').toLowerCase() + (el.id ? '#'+el.id : '') +
      (typeof el.className === 'string' && el.className.trim()
        ? '.'+el.className.trim().split(/\s+/).slice(0,3).join('.') : '');
  };
  const observe = (type,cb) => {
    try { new PerformanceObserver(list=>list.getEntries().forEach(cb)).observe({type,buffered:true}); }
    catch (_) {}
  };
  observe('layout-shift', entry => {if(!entry.hadRecentInput) metrics.shifts.push({
    t:Math.round(entry.startTime),value:entry.value,
    sources:(entry.sources||[]).map(s=>({node:label(s.node),prev:rect(s.previousRect),next:rect(s.currentRect)}))
  });});
  observe('longtask', entry=>metrics.longTasks.push({t:Math.round(entry.startTime),duration:Math.round(entry.duration)}));
  observe('largest-contentful-paint',entry=>metrics.lcp=Math.round(entry.startTime));
})();
"""

MEASURE = r"""
() => {
  const m=window.__dthPerfQa || {shifts:[],longTasks:[]}, shifts=m.shifts;
  let max=0, sum=0, start=-1, previous=-1;
  for(const e of shifts) {
    if(start<0 || e.t-previous>=1000 || e.t-start>=5000) {start=e.t;sum=0}
    sum+=e.value;previous=e.t;max=Math.max(max,sum);
  }
  const nav=performance.getEntriesByType('navigation')[0];
  const byType={};
  for(const r of performance.getEntriesByType('resource')) {
    const path = new URL(r.name,location.href).pathname;
    let kind = /\.css$/i.test(path)?'css':/\.m?js$/i.test(path)?'js':
      /\.(woff2?|ttf|otf)$/i.test(path)?'fonts':/\.(png|jpe?g|gif|svg|webp|avif|ico)$/i.test(path)?'images':'other';
    const b=byType[kind] ||= {count:0,transferBytes:0,decodedBytes:0};
    b.count++;b.transferBytes+=r.transferSize||0;b.decodedBytes+=r.decodedBodySize||0;
  }
  const fcp=performance.getEntriesByName('first-contentful-paint')[0]?.startTime || null;
  const tbtApprox=m.longTasks.filter(e=>fcp===null||e.t+e.duration>=fcp).reduce((sum,e)=>sum+Math.max(0,e.duration-50),0);
  return {
    cls:Number(max.toFixed(4)),shiftCount:shifts.length,
    topShifts:[...shifts].sort((a,b)=>b.value-a.value).slice(0,8),
    ttfbMs:nav?Math.round(nav.responseStart-nav.requestStart):null,
    dclMs:nav?.domContentLoadedEventEnd?Math.round(nav.domContentLoadedEventEnd):null,
    loadMs:nav?.loadEventEnd?Math.round(nav.loadEventEnd):null,
    fcpMs:fcp===null?null:Math.round(fcp),lcpMs:m.lcp,
    longTasks:m.longTasks.length,approxBlockingMs:tbtApprox,
    navigationTransferBytes:nav?.transferSize||0,resources:byType,
    domNodes:document.querySelectorAll('*').length,
    scrollOverflow:document.documentElement.scrollWidth-innerWidth
  };
}
"""


def fixture_catalog():
    rows=[]
    # Match public platform counts from reported snapshot, not live prices/IDs.
    for platform,count in (("facebook",86),("tiktok",26),("instagram",7),("telegram",5),
                           ("youtube",5),("twitter",3),("shopee",2)):
        for i in range(count):
            n=100000+len(rows)
            action=("view","like","follow","share","comment")[i%5]
            rows.append({"service_id":str(n),"tangtim_service_id":n,"platform":platform,
                         "action":action,"name":f"{platform.title()} {action.title()} – QA máy chủ {i+1} ~ Tăng đều",
                         "price_per_unit":0.5+(i%25)/10,"min":100,"max":50000,
                         "active":True,"upstream_available":True,
                         "origin":"viet" if i%3==0 else "tay","description":"Synthetic layout fixture only"})
    assert len(rows)==134
    return rows




def run_public_runtime_smoke(browser, origin):
    """Separate from timing: real SW control/offline and all eligible picker rows."""
    from collections import Counter
    from urllib.parse import urlparse

    def attach(ctx):
        blocked=Counter()
        def route(r):
            req=r.request
            u=urlparse(req.url)
            if f"{u.scheme}://{u.netloc}" != origin:
                blocked["external"]+=1
                return r.abort()
            if req.method not in ("GET","HEAD"):
                blocked["non_get"]+=1
                return r.abort()
            return r.continue_()
        ctx.route("**/*",route)
        return blocked

    def sw_smoke():
        # Service worker installed from the actual checked-in /static/sw.js.
        ctx=browser.new_context(viewport={"width":390,"height":844},service_workers="allow")
        try:
            # No Playwright interception for this native SW test. The OS
            # network namespace and WSGI allowlist still block real external
            # traffic and all non-GET/HEAD or private endpoint operations.
            page=ctx.new_page()
            # Observe the real native registration promise; do not replace SW behavior.
            page.add_init_script("""(() => {
              window.__qaSwEvents=[];
              if (!('serviceWorker' in navigator)) return;
              const native=ServiceWorkerContainer.prototype.register;
              ServiceWorkerContainer.prototype.register=function(...args) {
                const promise=native.apply(this,args);
                promise.then(r=>window.__qaSwEvents.push({scope:r.scope}),
                  e=>window.__qaSwEvents.push({error:e.name,message:e.message}));
                return promise;
              };
            })();""")
            response=page.goto(origin+"/",wait_until="load",timeout=30000)
            assert response.status==200
            try:
                # Initial navigation need not have a controller. Wait for native
                # active registration, then reload and demand an actual controller.
                page.wait_for_function("""async () => {
                  const reg=await navigator.serviceWorker?.getRegistration('/');
                  return reg?.active?.state==='activated';
                }""",timeout=45000)
            except Exception:
                print(json.dumps({"sw_diagnostic":page.evaluate("""async () => ({
                  secure:isSecureContext,registering:window.__dthSwRegistering,
                  events:window.__qaSwEvents,
                  registrations:(await navigator.serviceWorker?.getRegistrations()||[]).map(r=>({
                    scope:r.scope,installing:r.installing?.state,waiting:r.waiting?.state,active:r.active?.state
                  })),
                  script:(await fetch('/static/sw.js',{cache:'no-store'})).status
                })""")},ensure_ascii=False),flush=True)
                raise
            page.reload(wait_until="domcontentloaded",timeout=30000)
            try:
                page.wait_for_function("""() => !!navigator.serviceWorker.controller &&
                  navigator.serviceWorker.controller.state==='activated'""",timeout=15000)
            except Exception:
                print(json.dumps({"sw_controller_diagnostic":page.evaluate("""async () => ({
                  url:location.href,readyState:document.readyState,
                  scope:(await navigator.serviceWorker.getRegistration('/'))?.scope,
                  active:(await navigator.serviceWorker.getRegistration('/'))?.active?.state,
                  controller:navigator.serviceWorker.controller?.scriptURL,
                  secure:isSecureContext
                })""")},ensure_ascii=False),flush=True)
                raise
            sw=page.evaluate("""async () => {
              const reg=await navigator.serviceWorker.getRegistration('/');
              const resp=await fetch('/static/sw.js',{cache:'no-store'});
              return {scope:reg.scope,controller:navigator.serviceWorker.controller?.scriptURL,
                status:resp.status,allowed:resp.headers.get('Service-Worker-Allowed'),
                cache:resp.headers.get('Cache-Control')};
            }""")
            assert sw["scope"]==origin+"/" and sw["controller"]==origin+"/static/sw.js"
            assert sw["status"]==200 and sw["allowed"]=="/"
            assert "must-revalidate" in sw["cache"]
            ctx.set_offline(True)
            offline=page.goto(origin+"/offline",wait_until="domcontentloaded",timeout=15000)
            assert offline is not None and offline.status==200 and offline.from_service_worker
            assert page.locator("body").inner_text().strip()
            print(json.dumps({"sw_runtime":sw,"offline_status":offline.status,
                              "offline_from_service_worker":offline.from_service_worker},ensure_ascii=False),flush=True)
        finally:
            ctx.close()

    def picker_smoke():
        # 134 synthetic public rows, same platform counts as observed live.
        ctx=browser.new_context(viewport={"width":390,"height":844},service_workers="block")
        try:
            blocked=attach(ctx)
            page=ctx.new_page()
            response=page.goto(origin+"/?tab=mxh",wait_until="load",timeout=30000)
            assert response.status==200
            page.wait_for_function("""() => typeof gMxhServices !== 'undefined' && gMxhServices.length===134 &&
                !gMxhCatalogLoadError && !!document.querySelector('#mxhServerList .mxh-radio-row')""",timeout=20000)
            observed={}
            for platform,expected in (("facebook",86),("tiktok",26),("instagram",7),("telegram",5),
                                      ("youtube",5),("twitter",3),("shopee",2)):
                page.locator(f'#mxhPlatformFilter [data-platform="{platform}"]').click()
                page.locator('#mxhActionFilter [data-action="all"]').click()
                page.locator('#mxhNeedPresets [data-mxh-group="all"]').click()
                page.wait_for_function("""n => document.querySelectorAll('#mxhServerList .mxh-radio-row[data-service-id]').length===n""",arg=expected,timeout=10000)
                rows=page.locator("#mxhServerList .mxh-radio-row[data-service-id]").evaluate_all(
                    "els=>els.map(x=>x.dataset.serviceId)")
                count=page.locator("#mxhFilteredCount").inner_text()
                assert len(set(rows))==expected and f"{expected} / {expected}" in count
                observed[platform]={"distinct_visible":len(set(rows)),"label":count}
            print(json.dumps({"mxh_runtime":observed,"total":sum(v["distinct_visible"] for v in observed.values())},ensure_ascii=False),flush=True)
            assert sum(v["distinct_visible"] for v in observed.values())==134
        finally:
            ctx.close()

    errors=[]
    for name, test in (("sw",sw_smoke),("picker",picker_smoke)):
        try:
            test()
        except Exception as exc:
            import traceback
            traceback.print_exc()
            errors.append(f"{name}:{type(exc).__name__}")
    assert not errors, ", ".join(errors)


def run(tmp):
    os.environ["DATABASE_URL"] = f"sqlite:///{tmp}/perf.sqlite"
    os.environ["SESSION_SECRET"] = "isolated-perf-qa-session-secret-not-production"
    os.environ["SECRET_KEY"] = "isolated-perf-qa-secret-not-production"
    os.environ["DTH_PAYMENT_DEFAULTS_JSON"] = json.dumps({
        "bank_id":"970454","bank_name":"QA TEST","account_number":"QA0000000000001",
        "account_name":"QA TEST","display_name":"QA TEST","phone":"0900000000"})
    os.environ["FEATURE_COMMAND_PALETTE_SEARCH"]="true"

    from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeout
    from werkzeug.serving import make_server, WSGIRequestHandler
    from sqlalchemy import event
    import requests
    import app as app_mod
    import models

    app_mod.app.config.update(TESTING=True)
    cfg=app_mod._apply_config_defaults({
        "site_name":"DTHub","services":fixture_catalog(),
        "featured_packages":[],"services_enabled":{k:True for k in ("locket","hotlike","chungsuc","mxh","premium","nap","giftcode","top")},
        "locket_packages":{"with_dns":{"name":"QA Gold DNS","price":30000},
                           "no_dns":{"name":"QA Gold cơ bản","price":10000}},
        "premium_services":{},
    })
    hot_status={"service_code":"FOLLOWHOT","is_maintenance":False,"fire_maintenance":False,
                "moment_maintenance":False,"partial_maintenance":False,"reason":"",
                "status":"active","status_label":"Đang hoạt động","status_error":""}
    # Guard every HTTP path before Flask and return harmless fixture errors for
    # all non-allowlisted APIs. No real order/credit/notification endpoints run.
    blocked=Counter()
    def guarded(environ,start_response):
        method=environ.get("REQUEST_METHOD")
        path=environ.get("PATH_INFO","")
        if method not in ("GET","HEAD"):
            blocked["non_get_server"]+=1
            start_response("405 Method Not Allowed",[("Content-Type","application/json")])
            return [b'{"ok":false,"success":false}']
        if (path in PATHS or path.startswith("/static/") or path in READ_APIS
                or path in ("/manifest.webmanifest","/manifest.json","/offline","/so-tay")
                or path.startswith("/so-tay/")):
            return app_mod.app(environ,start_response)
        if path.startswith("/api/"):
            blocked["stubbed_api"]+=1
            payload=b'{"ok":false,"success":false,"msg":"Synthetic QA API disabled","items":[]}'
            start_response("200 OK",[("Content-Type","application/json"),("Content-Length",str(len(payload)))])
            return [payload]
        start_response("404 Not Found",[("Content-Type","text/plain")])
        return [b"QA path not enabled"]

    class QuietHandler(WSGIRequestHandler):
        def log_request(self,*args,**kwargs):
            pass

    def no_http(*args,**kwargs):
        raise AssertionError("External Python HTTP disabled in perf QA")

    with patch.object(app_mod,"load_config",return_value=cfg), \
         patch.object(app_mod.config_manager,"load_config",return_value=cfg), \
         patch.object(app_mod.config_manager,"get_popup_announcement",return_value={"enabled":False,"updated_at":"2026-12-25T00:00:00+07:00"}), \
         patch.object(app_mod,"_get_public_hotlike_service_status",return_value=hot_status), \
         patch.object(requests.sessions.Session,"request",no_http):
        # Independent server-side probe (not production TTFB): count repeated SQL.
        counts=Counter()
        def before_execute(conn,cursor,statement,parameters,context,executemany):
            counts["queries"]+=1
            if models.ServiceConfig.__tablename__.lower() in statement.lower():
                counts["service_config_queries"]+=1
        event.listen(models.engine,"before_cursor_execute",before_execute)
        try:
            local=app_mod.app.test_client()
            local.get("/")  # warm up route/template/DB
            counts.clear()
            t0=time.perf_counter()
            resp=local.get("/")
            assert resp.status_code==200
            print(json.dumps({"server_probe":{"warm_flask_ms":round((time.perf_counter()-t0)*1000,1),
                "sql":dict(counts),"html_bytes":len(resp.get_data())}},ensure_ascii=False),flush=True)
        finally:
            event.remove(models.engine,"before_cursor_execute",before_execute)

        server=make_server("127.0.0.1",0,guarded,threaded=True,request_handler=QuietHandler)
        thread=threading.Thread(target=server.serve_forever,daemon=True)
        thread.start()
        origin=f"http://127.0.0.1:{server.server_port}"
        records=[]
        runtime_errors=[]
        try:
            with sync_playwright() as pw:
                chrome=(os.environ.get("CHROMIUM_PATH") or shutil.which("google-chrome")
                        or shutil.which("chromium") or shutil.which("chromium-browser"))
                opts={"headless":True,"args":["--no-sandbox","--no-proxy-server","--disable-background-networking"]}
                if chrome:
                    opts["executable_path"]=chrome
                browser=pw.chromium.launch(**opts)
                try:
                    # Six affected routes once, homepage three times for median.
                    # If a route is slow, capture the timeout clearly rather than inventing zeros.
                    for run_no,path in enumerate(PAGES+["/","/"],1):
                        ctx=browser.new_context(viewport={"width":390,"height":844},device_scale_factor=1,
                                                 is_mobile=True,has_touch=True,service_workers="block")
                        blocked_page=Counter()
                        def route(r):
                            request=r.request
                            u=urlparse(request.url)
                            if f"{u.scheme}://{u.netloc}" != origin:
                                blocked_page["external"]+=1
                                return r.abort()
                            if request.method not in ("GET","HEAD"):
                                blocked_page["non_get"]+=1
                                return r.abort()
                            return r.continue_()
                        ctx.route("**/*",route)
                        ctx.add_init_script(OBSERVER)
                        page=ctx.new_page()
                        cdp=ctx.new_cdp_session(page)
                        cdp.send("Network.enable")
                        cdp.send("Network.setCacheDisabled",{"cacheDisabled":True})
                        cdp.send("Network.emulateNetworkConditions",{
                            "offline":False,"latency":150,"downloadThroughput":200000,
                            "uploadThroughput":93750,"connectionType":"cellular4g"})
                        cdp.send("Emulation.setCPUThrottlingRate",{"rate":4})
                        timed_out=False
                        status=None
                        try:
                            response=page.goto(origin+path,wait_until="load",timeout=35000)
                            status=response.status if response else None
                            page.wait_for_timeout(3000)
                        except PlaywrightTimeout:
                            timed_out=True
                        metrics=page.evaluate(MEASURE)
                        result={"path":path,"run":run_no,"status":status,"timed_out":timed_out,
                                "blocked":dict(blocked_page),**metrics}
                        records.append(result)
                        print(json.dumps(result,ensure_ascii=False),flush=True)
                        if run_no <= len(PAGES) and status == 200:
                            tag = ("home" if path == "/" else path.removeprefix("/").replace("?tab=", "tab-").replace("/", "-"))
                            page.screenshot(path=str(ARTIFACTS / f"{tag}.png"), full_page=False, timeout=10000)
                        ctx.close()
                    if os.environ.get("DTH_PERF_RUNTIME_SMOKE") == "1":
                        try:
                            run_public_runtime_smoke(browser,origin)
                        except Exception as exc:
                            import traceback
                            traceback.print_exc()
                            runtime_errors.append(type(exc).__name__)
                finally:
                    browser.close()
        finally:
            server.shutdown()
            thread.join(timeout=2)
        homes=[r for r in records if r["path"]=="/" and r["status"]==200 and not r["timed_out"]]
        summary={}
        for key in ("ttfbMs","dclMs","loadMs","fcpMs","lcpMs","cls","longTasks","approxBlockingMs"):
            vals=[r[key] for r in homes if r.get(key) is not None]
            summary[key]=statistics.median(vals) if vals else None
        baseline_cls={"/?tab=mxh":0.5535,"/tra-cuu":0.1313,"/dich-vu/locket-gold":0.0002,
                      "/blog":0.2009,"/danh-gia":0.0227,"/status":0.0163,"/":0.0005}
        latest_cls={r["path"]:r["cls"] for r in records if r["path"]!="/"}
        latest_cls["/"]=summary["cls"]
        comparison={path:{"before":before,"after":latest_cls.get(path),
            "delta":round(latest_cls[path]-before,4) if latest_cls.get(path) is not None else None,
            "within_target":latest_cls.get(path) is not None and latest_cls[path]<0.1}
            for path,before in baseline_cls.items()}
        baseline_home={"dclMs":4579,"loadMs":4634,"lcpMs":1968}
        compare_home={key:{"before":before,"after":summary.get(key),
            "delta":summary[key]-before if summary.get(key) is not None else None}
            for key,before in baseline_home.items()}
        print(json.dumps({"baseline_run":51701094757,"baseline_source":"970cd45c548b732e7b84dc4d375efdc7c9c99906",
            "compare_cls":comparison,"compare_home_ms":compare_home,"runtime_errors":runtime_errors},ensure_ascii=False),flush=True)
        (ARTIFACTS / "after.json").write_text(json.dumps({"records":records,"home_median":summary,
            "home_valid_runs":len(homes),"server_guard":dict(blocked),"compare_cls":comparison,
            "compare_home_ms":compare_home,"runtime_errors":runtime_errors},ensure_ascii=False,indent=2),encoding="utf-8")
        print(json.dumps({"home_median":summary,"home_valid_runs":len(homes),
            "server_guard":dict(blocked),"conditions":{"viewport":"390x844","cpuThrottle":4,
            "latencyMs":150,"downloadBps":200000,"uploadBps":93750,"cache":"disabled","serviceWorkers":"blocked",
            "thirdParty":"blocked","database":"synthetic SQLite","clsWindow":"max 5s/1s-gap"},
            "limitations":"Local synthetic baseline, no real provider/API/production response timings; blocked external assets may alter layout and transfer metrics."},ensure_ascii=False),flush=True)
        assert blocked.get("non_get_server",0)==0
        assert len(records)==9 and all(r["status"]==200 and not r["timed_out"] for r in records), "One or more benchmark navigations failed or timed out; inspect results."
        assert not runtime_errors, "Separate SW/picker runtime smoke failed; inspect exact error above."


if __name__=="__main__":
    with tempfile.TemporaryDirectory(prefix="dth-perf-qa-") as directory:
        run(directory)
