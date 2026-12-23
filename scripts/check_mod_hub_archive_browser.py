"""Local-browser regression for generic archive UX; no game content or external requests."""
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlparse
from zipfile import ZipFile
import os, sys, threading
from playwright.sync_api import sync_playwright
from werkzeug.serving import make_server

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
def zip_bytes(path):
    out=BytesIO()
    with ZipFile(out,"w") as archive:
        archive.writestr(path,"Generic text document")
    return out.getvalue()

with TemporaryDirectory(prefix="modhub-qa-") as tmp:
    os.environ["DATABASE_URL"]=f"sqlite:///{tmp}/qa.sqlite"
    from app import app
    server=make_server("127.0.0.1",0,app,threaded=True)
    threading.Thread(target=server.serve_forever,daemon=True).start()
    try:
        with sync_playwright() as p:
            browser=p.chromium.launch(executable_path=os.environ.get("CHROMIUM_PATH","/usr/bin/chromium"),headless=True,args=["--no-sandbox","--no-proxy-server"])
            for width,height in [(375,812),(1280,900)]:
                page=browser.new_page(viewport={"width":width,"height":height})
                page.route("**/*",lambda route: route.continue_() if urlparse(route.request.url).hostname in ("127.0.0.1","localhost") and route.request.method=="GET" else route.abort())
                errors=[]
                page.on("pageerror",lambda error: errors.append(str(error)))
                base=f"http://127.0.0.1:{server.server_port}"
                for view in ["catalog","mods","merge","patch","files","settings"]:
                    page.goto(base+"/mod-aov#/"+view,wait_until="domcontentloaded")
                    page.locator("#view-"+view).wait_for(state="visible")
                    assert page.evaluate("document.documentElement.scrollWidth")<=width
                page.goto(base+"/mod-aov#/files",wait_until="domcontentloaded")
                picker=page.locator("#mhFilesPickerInput")
                picker.set_input_files({"name":"valid.zip","mimeType":"application/zip","buffer":zip_bytes("docs/example.txt")})
                page.locator("#mhFilesLoadedWrap").wait_for(state="visible")
                assert page.locator("#mhFilesPkgName").inner_text()=="valid.zip"
                picker.set_input_files({"name":"invalid.zip","mimeType":"application/zip","buffer":b"not zip"})
                page.locator("#mhFilesLoadedWrap").wait_for(state="hidden")
                page.locator("#mhToastContainer .is-error").first.wait_for(state="visible")
                assert page.locator("#mhFilesDropzone").is_visible()
                picker.set_input_files({"name":"unsafe.zip","mimeType":"application/zip","buffer":zip_bytes("../escape.txt")})
                page.wait_for_timeout(300)
                assert not page.locator("#mhFilesLoadedWrap").is_visible()
                assert "đường dẫn không an toàn" in page.locator("#mhToastContainer").inner_text()
                picker.set_input_files({"name":"second.zip","mimeType":"application/zip","buffer":zip_bytes("new.txt")})
                page.locator("#mhFilesLoadedWrap").wait_for(state="visible")
                assert page.locator("#mhFilesPkgName").inner_text()=="second.zip"
                assert not errors,errors
                print(width,"6 route views, valid/invalid/unsafe archive and recovery passed",flush=True)
                page.close()
            browser.close()
    finally:
        server.shutdown()
