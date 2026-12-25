"""Isolated service picker browser QA; run with synthetic DB and no external network."""
import json
import os
import re
import shutil
from pathlib import Path
from urllib.parse import urlparse
from unittest.mock import patch

from playwright.sync_api import sync_playwright
import app as app_mod
from services import catalog_registry
from services import trust_stats

ARTIFACTS = Path("qa-service-bento-output")
ARTIFACTS.mkdir(exist_ok=True)
URL = "http://dth.test/?view=services#dthServicePicker"
PICKER = "#dthServicePicker .dth-svc-card"


def real_render(hot_state, chungsuc=False, top=True, hot_enabled=True):
    """Use the actual Flask GET rendering, replacing only remote-derived state."""
    flags = {k: True for k in ("locket", "hotlike", "mxh", "premium", "nap", "giftcode")}
    flags.update(chungsuc=chungsuc, top=top, hotlike=hot_enabled)
    maintenance = hot_state == "maintenance"
    hot_status = dict(service_code="FOLLOWHOT", is_maintenance=maintenance,
                      fire_maintenance=maintenance, moment_maintenance=maintenance,
                      partial_maintenance=False, reason="QA isolated maintenance" if maintenance else "",
                      status=hot_state, status_label="Bảo trì" if maintenance else "Đang hoạt động",
                      status_error="")
    service_map = {k: {"enabled": enabled, "is_maintenance": not enabled,
                       "status_state": "OPERATIONAL" if enabled else "MAINTENANCE"}
                   for k, enabled in flags.items()}
    service_map["hotlike"]["is_maintenance"] = maintenance or not hot_enabled
    with patch.object(app_mod.config_manager, "get_popup_announcement", return_value={"enabled": False, "updated_at": "2026-12-25T00:00:00+07:00"}), \
         patch.object(app_mod, "get_services_enabled", return_value=flags), \
         patch.object(app_mod, "_get_public_hotlike_service_status", return_value=hot_status), \
         patch.object(catalog_registry, "get_services_catalog_map", return_value=service_map), \
         patch.object(trust_stats, "get_trust_stats", return_value={
             "orders_processed": 150, "orders_processed_display": "150",
             "avg_processing_display": "5 phút", "support_channel": "Zalo",
             "support_url": "/?view=support#khac", "trust_min_orders": 100,
         }):
        client = app_mod.app.test_client()
        out = {}
        for path in ("/?view=services", "/", "/?tab=locket", "/?view=support"):
            response = client.get(path)
            assert response.status_code == 200, path
            out[path] = response.get_data()
        return out


def attach_routes(page, renders):
    client = app_mod.app.test_client()
    posted = []
    failed_static = []

    def handle(route):
        request = route.request
        url = urlparse(request.url)
        if url.hostname != "dth.test":
            route.abort()
            return
        if request.method != "GET":
            posted.append(url.path)
            route.abort()
            return
        key = url.path + ("?" + url.query if url.query else "")
        if key in renders:
            route.fulfill(status=200, content_type="text/html; charset=utf-8", body=renders[key])
            return
        # Only static assets are needed to exercise real DOM/JS. Do not call
        # API endpoints, make partner requests or create real orders/credits.
        if not url.path.startswith("/static/"):
            route.abort()
            return
        resp = client.get(key)
        if resp.status_code != 200 and url.path.endswith((".css",".js")):
            failed_static.append((url.path, resp.status_code))
        route.fulfill(status=resp.status_code, content_type=resp.content_type, body=resp.get_data())

    page.route("**/*", handle)
    return posted, failed_static


def card_positions(page):
    return page.locator(PICKER).evaluate_all("""els => els.filter(e => getComputedStyle(e).display !== 'none')
      .map(e => { const r=e.getBoundingClientRect(); return {kind:e.dataset.bentoKind,x:Math.round(r.x*10)/10,
        y:Math.round(r.y*10)/10,w:Math.round(r.width*10)/10,h:Math.round(r.height*10)/10,
        bg:getComputedStyle(e).backgroundColor, border:getComputedStyle(e).borderTopWidth,
        shadow:getComputedStyle(e).boxShadow, state:e.dataset.serviceState}; })
      .sort((a,b)=>Math.abs(a.y-b.y)>1?a.y-b.y:a.x-b.x)""")


def visible_kinds(page):
    return [v["kind"] for v in card_positions(page)]


def verify_geometry(page, width, all_cards):
    rects = card_positions(page)
    expected = ["locket", "hotlike", "mxh", "premium", "nap", "giftcode", "top", "tools"]
    assert [v["kind"] for v in rects] == expected, (width, rects)
    by = {r["kind"]: r for r in rects}
    for a,b in (("locket","hotlike"),("premium","nap"),("giftcode","top")):
        assert abs(by[a]["y"]-by[b]["y"]) <= 1, (width,a,b,rects)
        assert abs(by[a]["w"]-by[b]["w"]) <= 2, (width,a,b)
        assert by[a]["x"] + by[a]["w"] < by[b]["x"], (width,a,b)
    for wide in ("mxh", "tools"):
        assert abs(by[wide]["x"]-by["locket"]["x"]) <= 2, (width,wide)
        assert by[wide]["w"] > by["locket"]["w"]*2, (width,wide)
    for card in rects:
        assert card["border"] == "2px", (width,card)
        assert re.search(r"\b4px 4px 0px\b", card["shadow"]), (width,card)
        assert card["x"] >= 0 and card["x"]+card["w"]+4 <= width+1, (width,card)
    assert by["hotlike"]["bg"] == "rgb(255, 228, 230)", by["hotlike"]
    assert by["locket"]["bg"] == "rgb(254, 240, 138)", by["locket"]
    assert by["mxh"]["bg"] == by["tools"]["bg"] == "rgb(237, 233, 254)", (by["mxh"],by["tools"])
    assert by["giftcode"]["bg"] == "rgb(220, 252, 231)", by["giftcode"]
    assert by["hotlike"]["state"]=="maintenance"
    assert page.locator(f'{PICKER}[data-bento-kind="hotlike"] .dth-svc-card__maint-link').inner_text()=="Báo khi mở lại"
    assert page.locator(f'{PICKER}[data-bento-kind="locket"] .dth-svc-card__price').get_attribute("data-vnd") is not None
    assert re.search(r"\d+\s+Công cụ Free", page.locator(f'{PICKER}[data-bento-kind="tools"] .dth-svc-card__title').inner_text())
    assert page.locator(f'{PICKER}[data-bento-kind="tools"]').get_attribute("href")=="/blog"
    stickers = page.locator(PICKER).evaluate_all("""els => els.filter(e => getComputedStyle(e).display !== 'none').map(e => {
      const art=e.querySelector('.dth-service-sticker'), chip=e.querySelector('.dth-chip'), title=e.querySelector('.dth-svc-card__title');
      if (!art) return {kind:e.dataset.bentoKind,missing:true};
      const b=art.getBoundingClientRect(), c=chip.getBoundingClientRect(), t=title.getBoundingClientRect(), card=e.getBoundingClientRect();
      const visible=[...e.querySelectorAll('.dth-svc-card__ico i,.dth-svc-card__ico svg')].filter(n=>getComputedStyle(n).display!=='none'&&n.getBoundingClientRect().width>0);
      const colors=[...new Set([...art.querySelectorAll('[fill]')].map(n=>n.getAttribute('fill')).filter(v=>v.startsWith('#')))];
      return {kind:e.dataset.bentoKind, art:art.dataset.stickerKind, width:b.width, height:b.height,
        visible:visible.length, chosen:visible[0]===art, aria:art.getAttribute('aria-hidden'), colors,
        inCard:b.left>=card.left && b.right<=card.right && b.top>=card.top && b.bottom<=card.bottom,
        noOverlap:b.right<=c.left+1 && b.bottom<=t.top+1};
    })""")
    assert len(stickers)==len(expected)
    for sticker in stickers:
        assert sticker.get("art")==sticker["kind"] and sticker["visible"]==1 and sticker["chosen"],(width,sticker)
        assert sticker["aria"]=="true" and len(sticker["colors"])>=4,(width,sticker)
        assert sticker["width"]>= (36 if width<360 else 44) and abs(sticker["height"]-sticker["width"])<1,(width,sticker)
        assert sticker["inCard"] and sticker["noOverlap"],(width,sticker)
    print(json.dumps({"sticker_width":width,"art":stickers},ensure_ascii=False),flush=True)
    metrics = page.evaluate("""() => {
      const head = document.querySelector('#bentoSiteHeader');
      const nodes=['.dth-service-header-star','.dth-service-header-title','.bento-auto-pill','#dthMenuToggleBtn'];
      const bounds=nodes.map(s=>{const e=head.querySelector(s);if(!e)return [s,null];const r=e.getBoundingClientRect();return [s,{left:r.left,right:r.right,width:r.width,display:getComputedStyle(e).display}];});
      const trust=[...document.querySelectorAll('#dthTrustBar .dth-trust-item')].map(e=>{const r=e.getBoundingClientRect();return {x:r.x,y:r.y,w:r.width,txt:e.innerText};});
      const dock=document.querySelector('#dthMobileStickyBar');const r=dock.getBoundingClientRect();
      const card=head.querySelector('.header-container'), cr=card.getBoundingClientRect(), cs=getComputedStyle(card);
      const hidden=['#btnHeaderCmdPalette','#headerCartBtn','#btnOpenAiConsult'].map(s=>{const e=head.querySelector(s);return !!e&&!e.getBoundingClientRect().width;});
      const headerCard={left:cr.left,right:cr.right,border:cs.borderTopWidth,shadow:cs.boxShadow,title:head.querySelector('.dth-service-header-title').innerText,pill:head.querySelector('.bento-auto-pill').innerText,hidden,menuDot:getComputedStyle(head.querySelector('#dthMenuToggleBtn'),'::after').content};
      return {vw:innerWidth,scrollWidth:document.documentElement.scrollWidth,bodyWidth:document.body.scrollWidth,bounds,headerCard,trust,dock:{display:getComputedStyle(dock).display,bottom:r.bottom,top:r.top,active:dock.querySelector('[aria-current="page"]')?.innerText,items:dock.querySelectorAll('a').length}};
    }""")
    assert metrics["scrollWidth"] <= width and metrics["bodyWidth"] <= width,(width,metrics)
    for name, bound in metrics["bounds"]:
        assert bound and bound["width"]>0 and bound["left"]>=-1 and bound["right"]<=width+1,(width,name,metrics)
    for (_, a), (_, b) in zip(metrics["bounds"], metrics["bounds"][1:]):
        assert a["right"]<=b["left"]+1,(width,metrics)
    header = metrics["headerCard"]
    assert header["title"]=="DTH" and header["pill"]=="24/7 AUTO",(width,header)
    assert header["border"]=="2px" and re.search(r"\b5px 6px 0px\b",header["shadow"]),(width,header)
    assert header["left"]>0 and header["right"]+5<=width and all(header["hidden"]),(width,header)
    assert header["menuDot"] not in ("none","normal"),(width,header)
    assert all(abs(item["y"]-metrics["trust"][0]["y"])<2 for item in metrics["trust"]),(width,metrics["trust"])
    trust = " ".join(i["txt"] for i in metrics["trust"])
    assert "VietQR 24/7" in trust and "Không cần mật khẩu" in trust and "Zalo & Telegram" in trust and "150" not in trust,(width,trust)
    assert metrics["dock"]["display"]=="grid" and metrics["dock"]["items"]==5 and metrics["dock"]["active"]=="Dịch vụ",metrics["dock"]
    print(json.dumps({"width":width,"cards":rects,"overflow":metrics["scrollWidth"]-width,"header":metrics["bounds"],"trust":metrics["trust"],"dock":metrics["dock"]},ensure_ascii=False),flush=True)


def run():
    app_mod.app.config.update(TESTING=True)
    renders=real_render("maintenance")
    # Exercise feature gating as well as the positive drawer proxy path.
    with patch.dict(os.environ, {"FEATURE_AI_PACKAGE_CONSULTANT": "false"}):
        no_ai=real_render("maintenance")["/?view=services"].decode()
    assert 'id="btnOpenAiConsult"' not in no_ai
    assert 'data-lh-proxy-click="#btnOpenAiConsult"' not in no_ai
    assert 'id="btnOpenAiConsult"' in renders["/?view=services"].decode()
    disabled=real_render("active",hot_enabled=False)["/?view=services"].decode()
    assert 'data-bento-kind="hotlike" data-service-state="maintenance"' in disabled
    executable=shutil.which("google-chrome") or shutil.which("chromium") or shutil.which("chromium-browser")
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=executable, args=["--no-sandbox"])
        for width in (390,320,375,430,820,1440):
            ctx=browser.new_context(viewport={"width":width,"height":900},service_workers="block")
            page=ctx.new_page()
            page.add_init_script("""try{localStorage.setItem('dth:theme','light');localStorage.setItem('dth:font-scale','1')}catch(e){}""")
            posted,failed=attach_routes(page,renders)
            page.goto(URL,wait_until="domcontentloaded",timeout=60000)
            page.wait_for_function("typeof switchTab === 'function' && document.querySelector('[data-bento-kind=hotlike]').dataset.maintBound === '1'",timeout=20000)
            page.evaluate("window.scrollTo(0,0)")
            if width in (390,1440):
                page.screenshot(path=str(ARTIFACTS/f"service-{width}.png"),full_page=False)
            verify_geometry(page,width,renders)
            if width in (390,1440):
                page.locator("#dthServicePicker .dth-svc-grid").screenshot(path=str(ARTIFACTS/f"service-stickers-{width}.png"))
            if width==390:
                filters=page.locator("#dthServicePicker .bento-service-filters")
                for group, expected in (("locket",["locket"]),("game",["hotlike"]),("mxh",["mxh"]),("all",["locket","hotlike","mxh","premium","nap","giftcode","top","tools"])):
                    filters.locator(f'[data-bento-filter="{group}"]').click()
                    assert visible_kinds(page)==expected,(group,visible_kinds(page))
                    assert filters.locator(f'[data-bento-filter="{group}"]').get_attribute("aria-pressed")=="true"
                page.locator(f'{PICKER}[data-bento-kind="hotlike"] .dth-svc-card__maint-link').click()
                page.locator("#dthMaintAlertModal").wait_for(state="visible")
                assert page.locator("#dthMaintContactInput").is_visible()
                page.evaluate("closeModal('dthMaintAlertModal')")
                page.evaluate("saveCartItems([{service_type:'locket',package_id:'qa-display-only'}])")
                page.wait_for_function("document.querySelector('.bento-cart-count').textContent === '1/10'")
                page.locator("#dthMenuToggleBtn").click()
                drawer = page.locator("#dthSideDrawer")
                drawer.locator("[data-lh-proxy-click='#headerCartBtn']").wait_for(state="visible")
                assert drawer.locator("[data-dth-drawer-cart-count]").inner_text()=="1/10"
                page.evaluate("saveCartItems([])")
                page.wait_for_function("document.querySelector('[data-dth-drawer-cart-count]').textContent === '0/10'")
                drawer.locator("[data-lh-proxy-click='#headerCartBtn']").click()
                page.locator("#cartModal").wait_for(state="visible")
                page.evaluate("closeCartModal()")
                page.locator("#dthMenuToggleBtn").click()
                drawer.locator("[data-lh-proxy-click='#btnHeaderCmdPalette']").click()
                page.locator("#dthCmdkOverlay").wait_for(state="visible")
                page.keyboard.press("Escape")
                page.locator("#dthCmdkOverlay").wait_for(state="hidden")
                page.locator("#dthMenuToggleBtn").click()
                drawer.locator("[data-lh-proxy-click='#btnOpenAiConsult']").click()
                page.locator("#aiConsultPanel").wait_for(state="visible")
                page.locator("#btnCloseAiConsult").click()
                page.locator("#aiConsultPanel").wait_for(state="hidden")
                page.locator(f'{PICKER}[data-bento-kind="locket"]').click()
                page.wait_for_function("document.body.classList.contains('lh-step2-open') && document.querySelector('#panel-locket').classList.contains('active')")
                assert page.locator("#dthServicePicker .dth-svc-grid").evaluate("e=>getComputedStyle(e).display")=="flex"
                assert not page.locator("#dthTrustBar").is_visible()
                assert not page.locator(".dth-service-header-star").is_visible()
                assert page.locator("#headerCartBtn").is_visible()
                assert not page.locator(f'{PICKER}[data-bento-kind="locket"] .dth-service-sticker').is_visible()
                page.locator("#lhStep2BackBtn").click()
                page.wait_for_function("!document.body.classList.contains('lh-step2-open')")
                assert page.locator("#dthMobileStickyBar [data-nav-services]").is_visible()
                assert page.locator(f'{PICKER}[data-bento-kind="locket"] .dth-service-sticker').is_visible()
            assert not failed,failed
            # Independently hard-blocked by route; no payment/order API request may be attempted.
            assert not any(re.search(r"checkout|create-order|/order/create|/locket/order|/mxh/order|/payment",p) for p in posted),posted
            ctx.close()
        fixture=real_render("active",chungsuc=True,top=False,hot_enabled=True)
        ctx=browser.new_context(viewport={"width":390,"height":844},service_workers="block")
        page=ctx.new_page()
        attach_routes(page,fixture)
        page.goto(URL,wait_until="domcontentloaded")
        page.wait_for_function("typeof switchTab === 'function'")
        assert visible_kinds(page)==["locket","hotlike","mxh","premium","nap","giftcode","chungsuc","tools"],visible_kinds(page)
        assert page.locator(f'{PICKER}[data-bento-kind="hotlike"]').get_attribute("data-service-state")=="active"
        page.locator('#dthServicePicker [data-bento-filter="game"]').click()
        assert visible_kinds(page)==["hotlike","chungsuc"],visible_kinds(page)
        assert page.locator(f'{PICKER}[data-bento-kind="chungsuc"] .dth-service-sticker').is_visible()
        page.locator('#dthServicePicker [data-bento-filter="all"]').click()
        page.evaluate("localStorage.setItem('dth:font-scale','1.3')")
        page.reload(wait_until="domcontentloaded")
        assert page.locator("html").get_attribute("data-font-scale")=="130"
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
        assert len({v["w"] for v in card_positions(page)})==1
        page.evaluate("localStorage.setItem('dth:font-scale','1');localStorage.setItem('dth:theme','dark')")
        page.reload(wait_until="domcontentloaded")
        assert page.locator("html").get_attribute("data-theme")=="dark"
        assert not page.locator("#dthTrustBar .dth-service-commit-value").first.is_visible()
        assert not page.locator(".dth-service-header-star").is_visible()
        assert page.locator("#headerCartBtn").is_visible()
        assert not page.locator(f'{PICKER}[data-bento-kind="locket"] .dth-service-sticker').is_visible()
        assert page.locator("#trustOrdersCount").is_visible()
        page.evaluate("localStorage.setItem('dth:theme','anime-paper')")
        page.reload(wait_until="domcontentloaded")
        assert page.locator("html").get_attribute("data-theme")=="anime-paper"
        assert not page.locator("#dthTrustBar .dth-service-commit-value").first.is_visible()
        assert not page.locator(".dth-service-header-star").is_visible()
        assert page.locator("#headerCartBtn").is_visible()
        assert not page.locator(f'{PICKER}[data-bento-kind="locket"] .dth-service-sticker').is_visible()
        page.goto("http://dth.test/",wait_until="domcontentloaded")
        assert page.locator("body").get_attribute("data-home-section")=="home"
        assert not page.locator("#dthServicePicker").is_visible()
        assert not page.locator(".dth-service-header-star").is_visible()
        assert not page.locator(".dth-service-header-title").is_visible()
        assert not page.locator(".dth-service-extra-actions").is_visible()
        ctx.close()
        browser.close()
    print("PASS: six viewports; colorful individually scoped stickers, one visible icon per card, no label/status overlap; actual filters, maintenance modal, actual local cart count/modal, real step2/back, data-driven optional service, dark/anime/home scoping.",flush=True)


if __name__=="__main__":
    run()
