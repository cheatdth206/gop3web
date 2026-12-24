"""Regression for QA BUG-001/007 using a fresh SQLite DB and offline browser."""
import os
import json
import sys
import threading
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlparse, parse_qs
from unittest.mock import patch

import requests
from playwright.sync_api import sync_playwright
from werkzeug.serving import make_server

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

PAGES = {
    "backup": "backup",
    "blog": "blog",
    "affiliate": "affiliate",
    "ctv": "ctv",
    "landing-pages": "landing_pages",
    "leads": "leads",
    "short-links": "short_links",
    "audit": "audit",
    "reviews": "reviews",
    "qr-cards": "qr_cards",
}

def main():
    with TemporaryDirectory(prefix="dth-admin-pages-qa-") as temp:
        os.environ.update(
            DATABASE_URL=f"sqlite:///{temp}/qa.sqlite",
            BACKUP_DIR=f"{temp}/private_backups",
            ADMIN_PASSWORD="qa-local-only",
            SECRET_KEY="qa-local-secret-only",
            HMAC_SECRET_KEY="qa-local-hmac-only",
            FEATURE_ADMIN_QR_CARDS="1",
            FEATURE_AI_SEO_BLOG_GENERATOR="1",
            DTH_PAYMENT_DEFAULTS_JSON=json.dumps({"bank_id":"QA","bank_name":"QA BANK","account_number":"QA000000000001","account_name":"QA TEST","display_name":"QA","phone":"0900000000"}),
        )
        # Mock before loading application; no production or external request.
        with patch.object(requests.sessions.Session, "request", side_effect=requests.ConnectionError("Offline QA")):
            from app import app
            import models
            from models_growth_security import (
                BlogPost, CommissionRecord, CtvCode, LandingPage, MarketingLead,
                ShortLink, AdminAuditLog, ensure_growth_security_tables,
            )
            from routes import marketing_blog
            app.config.update(TESTING=True)
            ensure_growth_security_tables()
            db = models.SessionLocal()
            try:
                db.add_all([
                    BlogPost(service_slug="locket-gold", title="QA blog draft", slug="qa-blog-draft"),
                    CommissionRecord(order_id="QA001", user_id="qa-fixture", amount=5000),
                    CtvCode(code="QATEST1", owner_name="QA CTV"),
                    LandingPage(slug="qa-landing-test", service_slug="locket-gold", headline="QA landing"),
                    MarketingLead(contact_type="email", contact="qa@example.invalid", name="QA lead"),
                    ShortLink(code="QALINK",service_slug="locket-gold",target_path="/"),
                    AdminAuditLog(action="qa", entity="test", entity_id="qa001", after_json=json.dumps({"test":"x"*450})),
                ])
                db.commit()
            finally:
                db.close()

            def fake_generate(slug, admin_key="admin"):
                db = models.SessionLocal()
                try:
                    row = BlogPost(service_slug=slug, title="QA blog generated", slug="qa-blog-generated")
                    db.add(row)
                    db.commit()
                    return {"ok": True, "post": {"id":row.id}},201
                finally:
                    db.close()

            with app.test_client() as client:
                for route in PAGES:
                    res=client.get("/admin/"+route+"?qa=1")
                    assert res.status_code==302, (route,res.status_code)
                    assert parse_qs(urlparse(res.location).query)["next"]==["/admin/"+route+"?qa=1"], route
                assert client.post("/api/admin/ctv",json={}).status_code==401
                assert client.get("/api/admin/audit").status_code==403
                with client.session_transaction() as sess:
                    sess.update(is_admin=True,admin_logged_in=True,admin_role="owner",admin_username="qa",admin_expires_at=time.time()+3600,admin_2fa_passed=True)
                cookie=client.get_cookie(app.config.get("SESSION_COOKIE_NAME","session"))
                assert client.post("/api/admin/ctv",headers={"Origin":"http://localhost","User-Agent":"Mozilla/5.0"},json={"owner_name":"must not create"}).status_code==403
                assert client.post("/api/admin/ctv",headers={"Origin":"https://external.example.invalid","X-Requested-With":"XMLHttpRequest","User-Agent":"Mozilla/5.0"},json={"owner_name":"must not create"}).status_code==403
                print("10 redirects + API unauthorized + two CSRF negative checks PASS",flush=True)

            server=make_server("127.0.0.1",0,app,threaded=True)
            threading.Thread(target=server.serve_forever,daemon=True).start()
            base=f"http://127.0.0.1:{server.server_port}"
            try:
                with patch.object(marketing_blog,"generate_blog_draft_for_service",side_effect=fake_generate), sync_playwright() as pw:
                    browser=pw.chromium.launch(executable_path=os.environ.get("CHROMIUM_PATH","/tmp/chromium"),headless=True,args=["--no-sandbox","--no-proxy-server","--disable-dev-shm-usage"])
                    ctx=browser.new_context(viewport={"width":390,"height":844},service_workers="block")
                    ctx.add_cookies([{"name":cookie.key,"value":cookie.value,"url":base}])
                    requests_seen=[]
                    injected=False
                    permitted_writes = ("/api/admin/backup","/api/admin/blog/","/api/admin/affiliate/","/api/admin/ctv","/api/admin/landing-pages","/api/admin/leads/","/api/admin/short-links")
                    def intercept(route):
                        req=route.request
                        path=urlparse(req.url).path
                        if not req.url.startswith(base+"/"):
                            route.abort()
                            return
                        if req.method not in ("GET","HEAD"):
                            assert path.startswith(permitted_writes),(path,req.method)
                            requests_seen.append((req.method,path,req.headers.get("x-requested-with")))
                            if injected:
                                route.fulfill(status=403,content_type="application/json",body='{"ok":false,"error":"QA simulated rejection"}')
                                return
                        route.continue_()
                    ctx.route("**/*",intercept)
                    page=ctx.new_page()
                    errors=[]
                    page.on("pageerror",lambda exc: errors.append(str(exc)))
                    page.on("dialog", lambda dlg: dlg.accept())
                    for theme in ("light","dark"):
                        page.add_init_script(f"localStorage.setItem('dth:theme', {json.dumps(theme)});")
                        for width in (320,390,1440):
                            page.set_viewport_size({"width":width,"height":844})
                            for route, label in PAGES.items():
                                res=page.goto(base+"/admin/"+route,wait_until="load")
                                assert res.status==200,(route,res.status)
                                page.locator("#adminLayout").wait_for()
                                assert page.locator('#adminLayout').get_attribute('data-admin-page')==label,(route,label)
                                assert page.locator('#adminSidebar a[aria-current="page"]').get_attribute("href")=="/admin/"+route
                                assert page.locator(".js-admin-logout").count()>=1
                                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"),(route,theme,width,page.evaluate("document.documentElement.scrollWidth"))
                                assert page.evaluate("document.documentElement.dataset.theme") == theme,(route,theme)
                                if route not in ("reviews","qr-cards"):
                                    assert page.locator(".admin-standalone-table").count()==1
                                    assert page.locator(".admin-standalone-table").evaluate("el=>el.scrollWidth>=el.clientWidth")
                            print(f"10 pages × {theme} {width}px PASS",flush=True)
                    assert not errors,errors

                    def go(path):
                        page.goto(base+"/admin/"+path,wait_until="load")

                    # Verification: every failed mutation leaves the page/forms intact,
                    # with a visible alert, and still attaches the CSRF header.
                    injected=True
                    go("ctv")
                    page.locator('[name="owner_name"]').fill("QA preserved input")
                    before=page.url
                    page.locator("#ctvForm button[type=submit]").click()
                    page.locator("#adminStandaloneStatus[data-kind=error]").wait_for()
                    assert page.locator('[name="owner_name"]').input_value()=="QA preserved input"
                    assert page.url==before
                    assert page.locator("#adminStandaloneStatus").inner_text()=="QA simulated rejection"
                    assert page.locator("#ctvForm button[type=submit]").is_enabled()
                    print("403 preserves form + visible error PASS",flush=True)
                    injected=False

                    # Verify the actual browser-origin 14 mutation paths on isolated QA DB.
                    def click(selector, url_part):
                        with page.expect_navigation(wait_until="load"), page.expect_response(lambda r: url_part in r.url and r.request.method not in ("GET","HEAD")) as info:
                            page.locator(selector).first.click()
                        resp=info.value
                        # A reload happens only after adminFetch parses and confirms ok=true.
                        assert resp.status in (200,201), (url_part,resp.status)
                        page.locator("#adminStandaloneStatus").wait_for(state="hidden")
                        print(resp.request.method,url_part,resp.status,"PASS",flush=True)
                    go("backup")
                    click("#btnBackup","/api/admin/backup")
                    assert page.locator(".admin-standalone-table a[href*='/download']").count()>=1
                    go("blog")
                    click("#genBtn","/api/admin/blog/generate")
                    click("button[onclick^='publishPost']", "/publish")
                    click("button[onclick^='delPost']", "/api/admin/blog/posts/")
                    go("affiliate")
                    click("#ruleForm button[type=submit]","/api/admin/affiliate/rules")
                    click("button[onclick^='setSt']", "/status")
                    go("ctv")
                    page.locator('[name="owner_name"]').fill("QA CTV generated")
                    page.locator('[name="code"]').fill("QAABC12")
                    click("#ctvForm button[type=submit]", "/api/admin/ctv")
                    click("button[onclick^='toggleCtv']", "/toggle")
                    go("landing-pages")
                    page.locator('[name="slug"]').fill("qa-generated-landing")
                    page.locator('[name="headline"]').fill("QA generated")
                    click("#lpForm button[type=submit]", "/api/admin/landing-pages")
                    click("button[onclick^='dupLp']", "/duplicate")
                    click("button[onclick^='delLp']", "/api/admin/landing-pages/")
                    go("leads")
                    click("button[onclick^='updLead']", "/api/admin/leads/")
                    go("short-links")
                    click("#slForm button[type=submit]", "/api/admin/short-links")
                    click("button[onclick^='delSl']", "/api/admin/short-links/")
                    assert len(requests_seen)==15,requests_seen
                    assert all(header=="XMLHttpRequest" for _,_,header in requests_seen),requests_seen
                    assert not errors, errors
                    browser.close()
                    print("14 actual local mutations + 1 injected 403 + CSRF header assertions PASS",flush=True)
            finally:
                server.shutdown()

if __name__ == "__main__":
    main()
