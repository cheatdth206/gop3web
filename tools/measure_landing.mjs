import { execFileSync } from 'node:child_process';
import { pathToFileURL } from 'node:url';

async function loadChromium() {
  try {
    const mod = await import('playwright');
    if (mod.chromium) return mod.chromium;
    if (mod.default && mod.default.chromium) return mod.default.chromium;
  } catch (_) {}
  const pyOut = execFileSync(
    'python',
    ['-c', 'import playwright, pathlib; print(pathlib.Path(playwright.__file__).parent / "driver" / "package" / "index.mjs")'],
    { encoding: 'utf8' }
  ).trim();
  const mod = await import(pathToFileURL(pyOut).href);
  return mod.chromium || (mod.default && mod.default.chromium);
}

const chromium = await loadChromium();
const url = process.argv[2] || 'http://127.0.0.1:5000/';
const tag = process.argv[3] || '';
const sizes = [[375,812,true],[390,844,true],[768,1024,false],[1440,900,false]];
const JS = () => {
  const vis = e => { const s=getComputedStyle(e), r=e.getBoundingClientRect(); return s.display!=='none' && s.visibility!=='hidden' && r.width>0 && r.height>0; };
  const el = id => document.getElementById(id);
  const H = e => e ? Math.round(e.getBoundingClientRect().height) : null;
  const Y = e => e ? Math.round(e.getBoundingClientRect().top + scrollY) : null;
  const out = { docH: document.documentElement.scrollHeight, overflowX: document.documentElement.scrollWidth - innerWidth };
  out.header = H(document.querySelector('header.site-header'));
  out.hero = H(document.querySelector('.dth-ux-hero'));
  out.trust = H(el('dthTrustBar'));
  out.picker = H(el('dthServicePicker'));
  out.nap = H(el('nap'));
  out.tabnav = H(document.querySelector('.service-tabs-nav-shell'));
  out.utility = H(el('utilityStripShell'));
  out.panelLocket = H(el('panel-locket'));
  out.traCuu = (H(el('tra-cuu'))||0) + (H(el('khac'))||0);
  out.footer = H(document.querySelector('footer.site-footer'));
  out.blocks = [...document.querySelectorAll('main#main-content > *')].map(e=>({t:e.id||e.className?.toString().slice(0,30), y:Y(e), h:H(e)}));
  out.tabs = [...document.querySelectorAll('#mainServiceNav [role="tab"]')].map(e=>({id:e.id,h:H(e),y:Y(e)}));
  out.firstScreenTargets = [...document.querySelectorAll('a,button,input,select,textarea,[role="button"]')].filter(vis).filter(e=>e.getBoundingClientRect().top<innerHeight).length;
  out.smallTargets = [...document.querySelectorAll('a,button,input,select,textarea,[role="button"]')].filter(vis).filter(e=>{const r=e.getBoundingClientRect(); return r.width<44||r.height<44;}).length;
  out.smallTargetSamples = [...document.querySelectorAll('a,button,input,select,textarea,[role="button"]')].filter(vis).filter(e=>{const r=e.getBoundingClientRect(); return r.width<44||r.height<44;}).slice(0,12).map(e=>({tag:e.tagName,id:e.id,cls:String(e.className).slice(0,40),w:Math.round(e.getBoundingClientRect().width),h:Math.round(e.getBoundingClientRect().height)}));
  out.modalVisibleOnLoad = (()=>{ const m=el('popupAnnouncementModal'); return !!(m && vis(m)); })();
  out.visiblePanels = [...document.querySelectorAll('[role="tabpanel"]')].filter(vis).map(e=>e.id);
  out.horizontalOverflowEls = [...document.querySelectorAll('body *')].filter(vis).filter(e=>e.getBoundingClientRect().right > innerWidth + 1).slice(0,8).map(e=>e.tagName+'.'+String(e.className).slice(0,30));
  return out;
};
const b = await chromium.launch();
for (const [w,h,mob] of sizes) {
  const ctx = await b.newContext({ viewport:{width:w,height:h}, isMobile:mob, hasTouch:mob });
  const p = await ctx.newPage();
  const errs=[]; p.on('pageerror', e=>errs.push(String(e))); p.on('console', m=>m.type()==='error'&&errs.push(m.text()));
  await p.goto(url, { waitUntil:'networkidle' });
  await p.waitForTimeout(800);
  const r = await p.evaluate(JS);
  console.log('==== '+w+'x'+h+' ====');
  console.log(JSON.stringify(r, null, 1));
  console.log('console errors:', errs.length, errs.slice(0,5));
  await p.screenshot({ path:`tools/shot-${w}${tag ? '-'+tag : ''}.png`, fullPage:true });
  await ctx.close();
}
await b.close();
