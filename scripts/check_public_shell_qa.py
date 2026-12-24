"""Offline synthetic browser regression for public shell, typography, and overflow."""
import json
import os
import sys
import threading
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlparse
from unittest.mock import patch
from werkzeug.serving import make_server
from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
with TemporaryDirectory(prefix="dth-public-shell-qa-") as tmp, patch(
    "requests.sessions.Session.request", side_effect=RuntimeError("Offline QA: external HTTP disabled")
):
    os.environ["DTH_PAYMENT_DEFAULTS_JSON"] = json.dumps({
        "bank_id": "970454", "bank_name": "QA BANK", "account_number": "QA000000000001",
        "account_name": "QA TEST", "display_name": "QA", "phone": "0900000000",
    })
    os.environ["DATABASE_URL"] = f"sqlite:///{tmp}/qa.sqlite"
    for flag in ("OFFLINE_CUSTOMER_HANDBOOK", "A11Y_THEME_AND_FONT_SCALE",
                 "AI_PACKAGE_CONSULTANT", "COMMAND_PALETTE_SEARCH", "MOBILE_BOTTOM_NAV_APP_STYLE",
                 "AI_SEO_BLOG_GENERATOR", "CAMPAIGN_LANDING_PAGES", "AFFILIATE_TWO_TIER",
                 "CTV_REFERRAL_CODES", "MONTHLY_BESTSELLERS", "SHORT_LINKS_QR_PRINT",
                 "SIGNED_INVOICES", "ORDER_CONFIRMATION_GATE"):
        os.environ["FEATURE_" + flag] = "1"
    from app import app
    import models
    from flask import make_response, request
    from models_growth_security import (
        BlogPost, LandingPage, ShortLink, CtvCode, CommissionRecord, ensure_growth_security_tables,
    )
    from services.auth_session import upsert_auth_user, issue_session
    from services.auth_providers import AuthIdentity
    from services.security_ops import create_order_confirmation_token

    app.config["TESTING"] = True
    ensure_growth_security_tables()
    with app.test_request_context("/"):
        db = models.SessionLocal()
        try:
            user = upsert_auth_user(db, AuthIdentity(provider="zalo", external_id="qa-shell", display_name="QA"))
            response = make_response("ok")
            issue_session(db, response, user, provider="zalo", req=request)
            db.add_all([
                BlogPost(slug="qa-shell", service_slug="locket-gold", title="QA blog", status="published", content_md="## Bài viết QA\nNội dung kiểm thử"),
                LandingPage(slug="qa-shell", service_slug="locket-gold", headline="QA landing", bullets_json='["Dữ liệu kiểm thử"]', faq_json='[{"q":"QA?","a":"Dữ liệu thử"}]'),
                ShortLink(code="QASHELL", service_slug="locket-gold", target_path="/?tab=locket"),
                CtvCode(code="QASHELL", owner_name="QA", owner_user_id=str(user.id)),
                CommissionRecord(order_id="LKQA000001", user_id=str(user.id), amount=5000, rate=10.0),
                models.Order(order_id="LKQA000001", service_type="locket", package_name="QA", amount=10000, status="pending", zalo="0900000000", token="qa-shell-synthetic", user_id=user.id),
                models.Order(order_id="LKQA000002", service_type="locket", package_name="QA completed", amount=10000, status="completed", zalo="0900000000", token="qa-shell-synthetic-completed", user_id=user.id),
            ])
            db.commit()
            name, value = response.headers["Set-Cookie"].split(";",1)[0].split("=",1)
        finally:
            db.close()
    confirm_path = create_order_confirmation_token("LKQA000001")["confirm_path"]
    assert confirm_path.startswith("/xac-nhan-don/")
    server = make_server("127.0.0.1", 0, app, threaded=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_port}"
    routes = [
        "/affiliate", "/affiliate/ma-cua-toi", "/bang-xep-hang", "/verify",
        "/blog/qa-shell", "/lp/qa-shell", confirm_path, "/in-ma",
        "/cham-diem-kenh-tiktok", "/so-tay", "/dang-nhap",
        "/mod-aov", "/blog", "/danh-gia", "/status", "/dac-quyen-vip",
        "/tra-cuu", "/privacy", "/terms", "/refund-policy", "/dich-vu/locket-gold",
        "/kiem-tra-shadowban-tiktok", "/tinh-thu-nhap-kenh",
        "/tao-khung-avatar", "/hashtag-xu-huong", "/tao-bio-mien-phi",
        "/tai-video-tiktok-khong-logo", "/tao-ten-ki-tu-dac-biet-lien-quan",
        "/pk-do-hot-lien-quan", "/tao-gop-quy",
    ]
    failures = []
    checks = 0
    route_filter = os.environ.get("QA_PUBLIC_ROUTE_FILTER")
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(executable_path=os.environ.get("CHROMIUM_PATH", "/tmp/chromium"), args=["--no-sandbox","--no-proxy-server","--disable-dev-shm-usage"])
            for theme, scale in [("light","1"),("dark","1.3"),("anime-paper","1.15")]:
                for width, height in [(320,568),(360,800),(390,844),(430,932),(820,1180),(1440,900)]:
                    ctx = browser.new_context(viewport={"width":width,"height":height}, service_workers="block")
                    ctx.add_init_script("localStorage.setItem('dth:theme',"+json.dumps(theme)+");localStorage.setItem('dth:font-scale',"+json.dumps(scale)+")")
                    ctx.route("**/*", lambda r:r.continue_() if urlparse(r.request.url).hostname=="127.0.0.1" and r.request.method=="GET" else r.abort())
                    page = ctx.new_page()
                    errors=[]
                    page.on("pageerror",lambda e:errors.append(str(e)))
                    for path in routes if route_filter or (width==390 and theme=="light") else routes[:11]:
                        if route_filter and route_filter not in path: continue
                        errors.clear()
                        if path in ("/affiliate","/affiliate/ma-cua-toi"):
                            ctx.add_cookies([{"name":name,"value":value,"domain":"127.0.0.1","path":"/"}])
                        else:
                            ctx.clear_cookies()
                        resp = page.goto(base+path,wait_until="load",timeout=15000)
                        page.wait_for_timeout(120)
                        data=page.evaluate("""() => {
                          let d=document.querySelector('#dthMobileStickyBar'), f=document.querySelector('footer.site-footer');
                          let root=document.documentElement, b=document.body;
                          window.scrollTo({top:Math.max(root.scrollHeight,b.scrollHeight),behavior:"instant"});
                          return {w:root.scrollWidth,bodyW:b.scrollWidth,innerW:innerWidth,theme:root.dataset.theme,
                            scale:root.dataset.fontScale,header:!!document.querySelector('header.ct-public-header'),
                            footer:!!f,dock:d?getComputedStyle(d).display:'missing',
                            dockBottom:d?.getBoundingClientRect().bottom,
                            footerEnd:f?.getBoundingClientRect().bottom,
                            dockTop:d?.getBoundingClientRect().top,
                            css:[...document.querySelectorAll('link[rel="stylesheet"]')].filter(e=>e.href.includes('/css/layout_shell.css')).length,
                            pad:getComputedStyle(b).paddingBottom,
                            offenders:[...document.querySelectorAll('main *')].filter(e=>{let r=e.getBoundingClientRect();return r.width>0 && r.right>innerWidth+2 && !e.closest('.table-scroll,.blog-table-wrap')}).map(e=>e.className).slice(0,6)};
                        }""")
                        # Private fixtures only. Never print real links or customer data.
                        print(json.dumps({"path":"/xac-nhan-don/fixture" if path==confirm_path else path,"theme":theme,"scale":scale,"width":width,"status":resp.status,"data":data,"errors":errors},ensure_ascii=False),flush=True)
                        checks += 1
                        problems = []
                        if resp.status != 200: problems.append("HTTP " + str(resp.status))
                        if errors: problems.append("JS errors")
                        if not data["header"] or not data["footer"]: problems.append("shell missing")
                        if data["css"] != 1: problems.append("layout CSS count")
                        if data["w"] > width or data["bodyW"] > width: problems.append("horizontal overflow")
                        if path in routes[:11]:
                            if path in routes[:8] and (data["theme"] != theme or data["scale"] != str(round(float(scale)*100))): problems.append("theme or font scale")
                            if path == "/so-tay" and data["offenders"]: problems.append("handbook overflow")
                            if path == "/cham-diem-kenh-tiktok" and data["offenders"]: problems.append("tool content overflow")
                            if path == "/dang-nhap" and width < 768 and data["footerEnd"] > data["dockTop"] + 1: problems.append("dock obscures footer")
                            if width >= 768 and data["dock"] != "none": problems.append("desktop dock displayed")
                            if width < 768 and (data["dock"] == "none" or data["dockBottom"] is None or abs(data["dockBottom"] - height) > 2): problems.append("mobile dock misplaced")
                        if path == "/in-ma":
                            page.emulate_media(media="print")
                            if page.locator("header.ct-public-header").is_visible() or page.locator("#dthMobileStickyBar").is_visible() or not page.locator(".sheet").first.is_visible():
                                problems.append("print shell hiding")
                            page.emulate_media(media="screen")
                        if problems: failures.append({"path":"/xac-nhan-don/fixture" if path==confirm_path else path,"width":width,"theme":theme,"problems":problems})
                    ctx.close()
            browser.close()
            print(json.dumps({"checks": checks, "failures": failures}, ensure_ascii=False),flush=True)
            assert not failures, failures
    finally:
        server.shutdown()
