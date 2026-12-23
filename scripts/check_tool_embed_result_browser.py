"""Browser regression for nested mobile navigation and dynamic iframe height.
Run against a disposable local Flask server (no real API calls or orders).
CHROMIUM_PATH points to local Chromium, optionally.
"""
from playwright.sync_api import sync_playwright
from urllib.parse import urlparse
import json, os
BASE='http://127.0.0.1:8765'
report={"ok":True,"shadowban_risk_score":12,"risk_level":"low","risk_label":"An toàn — Không có dấu hiệu Shadowban","profile":{"nickname":"QA Test","username":"qa_sample","follower_count":1076},"metrics":{"avg_views":3763,"like_rate_pct":8.5,"view_to_follower_pct":349.72},"verdict_summary":"Dữ liệu QA thử nghiệm. Kết quả dài để kiểm tra iframe.","tiktok_shop_milestone":{"unlocked":True,"progress_pct":100,"current_followers":1076},"monetization_milestone":{"progress_pct":10.8,"current_followers":1076,"estimated_recent_views":75535,"views_progress_pct":75.5,"missing_followers":8924,"missing_views_30d":24465},"recommendations":["QA kiểm tra phần cuối kết quả"]*12}
def route(r):
 p=urlparse(r.request.url)
 if p.hostname not in ('localhost','127.0.0.1'):return r.abort()
 if p.path=='/api/tools/shadowban-check':return r.fulfill(json=report)
 if p.path.startswith('/api/') and r.request.method!='GET':return r.abort()
 return r.continue_()
def check_frame(page, slug, width):
    tab = page.locator(f'#toolsStudioTabs [data-subtool="{slug}"]')
    path = urlparse(tab.get_attribute("data-tool-url")).path
    tab.click()
    page.wait_for_function("""({slug,path}) => {
       const f=document.querySelector('#toolEmbedIframe');
       return f?.dataset.embedSlug===slug && f.contentDocument?.documentElement?.classList.contains('is-embedded') && f.contentWindow.location.pathname===path && f.contentDocument.querySelector('main');
    }""",arg={"slug":"link-check" if slug=="link-doctor" else slug,"path":path},timeout=15000)
    page.wait_for_timeout(300)
    result=page.evaluate("""()=>{const f=document.querySelector('#toolEmbedIframe'),d=f.contentDocument,n=d.querySelector('#dthMobileStickyBar'),m=d.querySelector('main'),win=f.contentWindow;return {height:f.clientHeight,mainBottom:m.getBoundingClientRect().bottom+win.scrollY,nav:n?win.getComputedStyle(n).display:'absent',overflow:d.documentElement.scrollWidth>f.clientWidth+2,cssPadding:win.getComputedStyle(d.body).paddingBottom,parentNav:getComputedStyle(document.querySelector('#dthMobileStickyBar')).display}}""")
    assert result['nav'] in ('absent','none'), (slug,width,result)
    assert result['cssPadding']=='0px', (slug,width,result)
    assert not result['overflow'], (slug,width,result)
    print('PASS EMBED',width,slug,result['nav'])
    return result

if __name__ == '__main__':
  with sync_playwright() as p:
    b=p.chromium.launch(executable_path=os.environ.get('CHROMIUM_PATH'),args=['--no-sandbox','--disable-dev-shm-usage'])
    for width in (390,711,768):
      page=b.new_page(viewport={'width':width,'height':1024 if width>500 else 844},device_scale_factor=1,is_mobile=True,has_touch=True)
      page.route('**/*',route)
      page.goto(BASE+'/?tab=tools&tool=shadowban-check',wait_until='domcontentloaded')
      page.wait_for_function("document.querySelector('#toolEmbedIframe')?.contentDocument?.querySelector('#btnSbCheck') != null")
      page.wait_for_timeout(600)
      page.evaluate("window.DTHTheme?.setTheme('dark')")
      f=page.frame_locator('#toolEmbedIframe')
      f.locator('#sbChannelInput').fill('@qa_sample')
      f.locator('#btnSbCheck').click()
      f.locator('#sbResultSection').wait_for(state='visible')
      page.wait_for_function("""()=>{
        const f=document.querySelector('#toolEmbedIframe'), d=f.contentDocument, r=d.querySelector('#sbResultSection');
        return f.clientHeight+2 >= r.getBoundingClientRect().bottom+f.contentWindow.scrollY;
      }""",timeout=10000)
      result=page.evaluate("""()=>{const frame=document.querySelector('#toolEmbedIframe'),d=frame.contentDocument,n=d.querySelector('#dthMobileStickyBar'),r=d.querySelector('#sbResultSection').getBoundingClientRect();return {height:frame.clientHeight,scrollHeight:d.documentElement.scrollHeight,mainBottom:d.querySelector('main').getBoundingClientRect().bottom,resultBottom:r.bottom,nav:n?frame.contentWindow.getComputedStyle(n).display:'absent',parentNav:getComputedStyle(document.querySelector('#dthMobileStickyBar')).display}}""")
      assert result['nav'] in ('absent','none') and result['parentNav']!='none',result
      assert result['height']+2>=result['resultBottom'],result
      print('PASS DYNAMIC RESULT',width,result)
      if width==711:
        f.locator('#sbMonetizeCard').scroll_into_view_if_needed()
        page.screenshot(path='/tmp/navfix-after.png')
        # The shared fix applies to every previously audited embedded tool.
        slugs=page.locator('#toolsStudioTabs [data-standalone="1"]').evaluate_all('(els)=>els.map(e=>e.dataset.subtool)')
        assert len(slugs)==12,slugs
        for slug in slugs:
          if slug!='shadowban-check':check_frame(page,slug,width)
        page.goto(BASE+'/kiem-tra-shadowban-tiktok',wait_until='domcontentloaded')
        page.wait_for_timeout(300)
        assert page.locator('#dthMobileStickyBar').is_visible(), 'Standalone nav should remain visible'
        print('PASS STANDALONE NAV',width)
      page.close()
    b.close()
