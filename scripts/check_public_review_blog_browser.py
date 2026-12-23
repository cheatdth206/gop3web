"""Local-only blog category and verified-review UI filtering regression."""
import os,sys,threading
from tempfile import TemporaryDirectory
from pathlib import Path
from urllib.parse import urlparse
from playwright.sync_api import sync_playwright
from werkzeug.serving import make_server

sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
with TemporaryDirectory(prefix="dthub-review-qa-") as temp:
    os.environ["DATABASE_URL"]=f"sqlite:///{temp}/qa.sqlite"
    from app import app
    server=make_server("127.0.0.1",0,app,threaded=True)
    threading.Thread(target=server.serve_forever,daemon=True).start()
    base=f"http://127.0.0.1:{server.server_port}"
    try:
        with sync_playwright() as p:
            browser=p.chromium.launch(executable_path=os.environ.get("CHROMIUM_PATH","/usr/bin/chromium"),headless=True,args=["--no-sandbox","--no-proxy-server"])
            for width,height in [(375,812),(1280,900)]:
                page=browser.new_page(viewport={"width":width,"height":height},service_workers="block")
                page.route("**/*",lambda route:route.continue_() if urlparse(route.request.url).hostname=="127.0.0.1" and route.request.method=="GET" else route.abort())
                errors=[]
                page.on("pageerror",lambda error:errors.append(str(error)))
                page.goto(base+"/blog",wait_until="domcontentloaded")
                assert page.locator("#blogToolsSection").is_visible()
                def filter_blog(category):
                    btn=page.locator(f"#blogFilterBar [data-filter='{category}']")
                    if btn.is_visible(): btn.click()
                    else:
                        page.locator("#btnBlogFilterSheet").click()
                        page.locator(f"#blogFilterSheetList [data-filter='{category}']").click()
                filter_blog("mxh")
                assert not page.locator("#blogToolsSection").is_visible()
                filter_blog("all")
                assert page.locator("#blogToolsSection").is_visible()
                assert page.locator("#blogToolsGrid .blog-card:visible").count()>0
                assert page.locator("#blogGuidesGrid .blog-card:visible").count()>0
                filter_blog("tool")
                assert page.locator("#blogToolsSection").is_visible()
                page.goto(base+"/danh-gia",wait_until="domcontentloaded")
                assert page.locator("#reviewListFilters").is_visible()
                # Artificial DOM objects explicitly labeled as test fixtures; no reviews sent or stored.
                page.evaluate("""()=>{
                    const grid=document.querySelector('#reviewsGrid');
                    grid.replaceChildren();
                    for(const [label,rating] of [['QA Fixture A',5],['QA Fixture B',3],['QA Fixture A',3]]){
                        const card=document.createElement('article');
                        card.className='review-verified-card';
                        const service=document.createElement('div');service.className='review-service-row';
                        const badge=document.createElement('span');badge.className='seo-badge';badge.textContent=label;service.append(badge);
                        const star=document.createElement('div');star.className='review-stars';star.setAttribute('aria-label',rating+' trên 5 sao');
                        card.append(service,star);grid.append(card);
                    }
                }""")
                page.locator("#reviewServiceFilter option[value='QA Fixture A']").wait_for(state="attached")
                page.locator("#reviewServiceFilter").select_option("QA Fixture A")
                assert page.locator("#reviewsGrid .review-verified-card:visible").count()==2
                page.locator("#reviewRatingFilter").select_option("5")
                assert page.locator("#reviewsGrid .review-verified-card:visible").count()==1
                page.locator("#reviewRatingFilter").select_option("1")
                assert page.locator("#reviewsGrid .review-verified-card:visible").count()==0
                assert "Không có đánh giá phù hợp" in page.locator("#reviewFilterResult").inner_text()
                page.locator(".review-filter-write-btn").click()
                assert page.evaluate("location.hash")== "#reviewSubmitForm"
                assert page.evaluate("document.documentElement.scrollWidth")<=width+1
                assert not errors,errors
                print(width,"blog all/tool/category and review service+stars+write passed",flush=True)
                page.close()
            browser.close()
    finally:
        server.shutdown()
