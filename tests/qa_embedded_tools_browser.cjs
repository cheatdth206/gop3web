/** Embedded Studio regression tests on isolated local Flask only.
 * DTH_QA_BASE_URL=http://127.0.0.1:8787 CHROMIUM_PATH=/tmp/dth-chrome/chromium node --test tests/qa_embedded_tools_browser.cjs
 * Routes intercept external requests and all API calls. No real profile, payment, or affiliate data.
 */
const assert=require('node:assert/strict');
const {before,after,test}=require('node:test');
const {chromium}=require('playwright');
const fs=require('node:fs/promises');
const base=new URL(process.env.DTH_QA_BASE_URL||'http://127.0.0.1:8787');
if (!['127.0.0.1','localhost','[::1]'].includes(base.hostname) || !['http:','https:'].includes(base.protocol)) throw Error('Local QA server only');
const png=Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+j0eQAAAAASUVORK5CYII=','base64');
let browser;
before(async()=>{browser=await chromium.launch({headless:true,args:['--no-sandbox'],...(process.env.CHROMIUM_PATH?{executablePath:process.env.CHROMIUM_PATH}:{})});});
after(async()=>{if(browser)await browser.close();});
const fakeFB='https://www.facebook.com/1234567890';
const fakeTik='https://www.tiktok.com/@qa_demo/video/1234567890123';
const fakeRef=base.origin+'/?ref=QA_DEMO';
const pause=ms=>new Promise(r=>setTimeout(r,ms));
async function withPage(tool,body,overrides={}) {
 const ctx=await browser.newContext({viewport:{width:1280,height:937},acceptDownloads:true,serviceWorkers:'block',permissions:['clipboard-read','clipboard-write']});
 const calls=[];
 try {
  await ctx.addInitScript(()=>{window.qaClipboard=[];Object.defineProperty(navigator,'clipboard',{configurable:true,value:{async writeText(v){window.qaClipboard.push(v)},async readText(){return window.qaClipboard.at(-1)||''}}});});
  await ctx.route('**/*',async route=>{
   const u=new URL(route.request().url()), p=u.pathname;
   if(u.hostname==='api.qrserver.com'){
    calls.push({p:'QR_IMAGE',url:u.href});
    return overrides.qrFail ? route.fulfill({status:500,body:'failed'}) : route.fulfill({status:200,contentType:'image/png',headers:{'Access-Control-Allow-Origin':'*'},body:png});
   }
   if(u.origin!==base.origin)return route.abort();
   if(p.startsWith('/api/')){
    let requestData;try{requestData=route.request().postDataJSON();}catch{}
    calls.push({p,url:u.href,body:requestData});
    // A newly added local-only QR generator is safe to exercise with synthetic content.
    if(p==='/api/tools/qr-generate' && !overrides.qrFail) return route.continue();
    if(p==='/api/tools/qr-generate' && overrides.qrFail) return route.fulfill({status:500,contentType:'application/json',body:JSON.stringify({success:false,error:'QA simulated QR failure'})});
    let data={success:false,ok:false,msg:'QA API stub not configured'};
    let status=200;
    if(overrides[p]) {
      const out=await overrides[p](u,requestData);
      data=out.data??out;status=out.status||200;
    } else if(p==='/api/smm/extract-id'){
      if((u.searchParams.get('url')||requestData?.url)===fakeFB)data={ok:true,success:true,object_id:'1234567890',detected_platform:'facebook',link_kind:'profile',canonical_url:fakeFB};
      else {data={ok:false,error:'Liên kết không hợp lệ'};status=400;}
    } else if(p==='/api/tools/tiktok-download'){
      if((u.searchParams.get('url')||requestData?.url)===fakeTik)data={success:true,title:'Video QA giả lập',author:'qa_demo',video_url:base.origin+'/qa-video.mp4',music_url:base.origin+'/qa-audio.mp3',cover:base.origin+'/qa-cover.png'};
      else {data={success:false,msg:'Không tìm thấy video'};status=400;}
    } else if(p==='/api/hotlike/check-uid'){
      data={ok:true,success:true,lookup_available:true,verified:true,player_name:'QA Player',current_hot:12345,uid:u.searchParams.get('uid')};
    } else if(p==='/api/locket/user-info'){
      data={ok:true,success:true,user:{uid:'qa-uid-1',found:true,username:requestData?.username||'qa_demo',display_name:'QA Locket',has_gold:true}};
    } else if(p==='/api/public/affiliate/my-link'){
      data={ok:true,enabled:true,wallet_locked:true,referral_url:fakeRef,ref_code:'QA_DEMO'};
    }
    return route.fulfill({status,contentType:'application/json',body:JSON.stringify(data)});
   }
   if(p==='/qa-video.mp4'||p==='/qa-audio.mp3')return route.fulfill({status:200,contentType:p.endsWith('.mp4')?'video/mp4':'audio/mpeg',body:Buffer.from('synthetic QA test bytes')});
   if(p==='/qa-cover.png')return route.fulfill({status:200,contentType:'image/png',body:png});
   if(!['GET','HEAD'].includes(route.request().method()))return route.abort();
   return route.continue();
  });
  const page=await ctx.newPage(); page.setDefaultTimeout(7000);
  const response=await page.goto(new URL(tool.startsWith('/')?tool:'/?tab=tools&tool='+tool,base).href,{waitUntil:'load',timeout:25000});
  assert.equal(response.status(),200);
  const panes={'story-card':'#toolPaneShareCard','extract-uid':'#toolPaneUid','tiktok-dl':'#toolPaneTiktok','qr-studio':'#toolPaneQr','affiliate':'#toolPaneAffiliate'};
  if(panes[tool]) await page.locator(panes[tool]).waitFor({state:'visible'});
  if(tool==='story-card') await page.waitForFunction(()=>!!window.DthShareCardController?.getState);
  await body(page,calls);
 }finally{await ctx.close();}
}
const count=(calls,path)=>calls.filter(x=>x.p===path).length;
const enable=async(page,sel)=>page.waitForFunction(s=>!document.querySelector(s)?.disabled,sel);
async function download(page,sel,extension){
 const [d]=await Promise.all([page.waitForEvent('download'),page.locator(sel).click({force:true})]);
 assert.ok(d.suggestedFilename().endsWith(extension),d.suggestedFilename());
 assert.ok((await fs.stat(await d.path())).size>0);
 return d;
}
async function submit(page,input,button,value){
 await page.locator(input).fill(value);
 // Form submission through normal browser semantics avoids layout-animation pointer races.
 await page.locator(button).evaluate(btn=>{ if(btn.form?.requestSubmit) btn.form.requestSubmit(btn);else btn.click(); });
}
test('Story Card Hot UID valid result, square conversion and PNG export',{timeout:40000},async()=>{
 await withPage('story-card',async(page,calls)=>{
  await submit(page,'#shareCardTargetInput','#btnShareCardFetch','1234567890123');
  await page.waitForFunction(()=>document.querySelector('#shareCardStatusHint')?.dataset.state==='verified');
  assert.match(await page.locator('#shareCardStatusHint').innerText(),/QA Player/);
  assert.equal(count(calls,'/api/hotlike/check-uid'),1);
  await page.locator('[data-sc-ratio="square"]').click({force:true});
  assert.deepEqual(await page.locator('#shareCardCanvas').evaluate(el=>[el.width,el.height]),[1080,1080]);
  const d=await download(page,'#btnShareCardDownload','.png');
  const bytes=await fs.readFile(await d.path());assert.equal(bytes.readUInt32BE(16),1080);assert.equal(bytes.readUInt32BE(20),1080);
 });
});
test('Story Card Hot UID malformed characters must not be stripped into a trusted lookup',{timeout:40000},async()=>{
 await withPage('story-card',async(page,calls)=>{
  await submit(page,'#shareCardTargetInput','#btnShareCardFetch','abc1234567890');
  await enable(page,'#btnShareCardFetch');
  assert.equal(count(calls,'/api/hotlike/check-uid'),0,'Malformed UID must not invoke lookup');
  assert.notEqual(await page.locator('#shareCardStatusHint').getAttribute('data-state'),'verified');
 });
});
test('Story Card Locket valid result and PNG export',{timeout:40000},async()=>{
 await withPage('story-card',async(page,calls)=>{
  await page.locator('[data-sc-mode="locket"]').click({force:true});
  await submit(page,'#shareCardTargetInput','#btnShareCardFetch','@qa_demo');
  await page.waitForFunction(()=>document.querySelector('#shareCardStatusHint')?.dataset.state==='verified');
  assert.match(await page.locator('#shareCardStatusHint').innerText(),/qa_demo/);
  assert.equal(count(calls,'/api/locket/user-info'),1);
  await download(page,'#btnShareCardDownload','.png');
 });
});
test('Story Card Locket missing real UID is never marked verified',{timeout:40000},async()=>{
 await withPage('story-card',async(page)=>{
  await page.locator('[data-sc-mode="locket"]').click({force:true});
  await submit(page,'#shareCardTargetInput','#btnShareCardFetch','@qa_absent');
  await enable(page,'#btnShareCardFetch');
  assert.notEqual(await page.locator('#shareCardStatusHint').getAttribute('data-state'),'verified','Fallback user without real UID must not be marked verified');
 },{'/api/locket/user-info':()=>({ok:true,success:true,user:{uid:'Không xác định',found:false,username:'qa_absent'}})});
});
test('Embedded UID valid result, copy and transfer CTA',{timeout:40000},async()=>{
 await withPage('extract-uid',async(page,calls)=>{
  await submit(page,'#toolUidInput','#btnToolGetUid',fakeFB);
  await page.locator('#toolUidResult').waitFor({state:'visible'});
  assert.equal(await page.locator('#toolUidVal').innerText(),'1234567890');
  await page.locator('#toolUidResult .btn-copy').click({force:true});
  assert.equal(await page.evaluate(()=>window.qaClipboard.at(-1)),'1234567890');
  assert.equal(count(calls,'/api/smm/extract-id'),1);
  assert.equal(await page.locator('#btnToolUidGoMxh').isVisible(),true);
 });
});
test('Embedded UID blank after successful lookup clears stale result without API call',{timeout:40000},async()=>{
 await withPage('extract-uid',async(page,calls)=>{
  await submit(page,'#toolUidInput','#btnToolGetUid',fakeFB);
  await page.locator('#toolUidResult').waitFor({state:'visible'});
  await submit(page,'#toolUidInput','#btnToolGetUid','');
  assert.equal(count(calls,'/api/smm/extract-id'),1);
  assert.equal(await page.locator('#toolUidResult').isVisible(),false);
 });
});
test('Embedded TikTok valid video/audio result and both downloads',{timeout:40000},async()=>{
 await withPage('tiktok-dl',async(page,calls)=>{
  await submit(page,'#toolTiktokInput','#btnToolGetTiktok',fakeTik);
  await page.locator('#toolTiktokResult').waitFor({state:'visible'});
  assert.match(await page.locator('#toolTiktokTitle').innerText(),/Video QA/);
  await download(page,'#btn-download-video','.mp4');
  await download(page,'#btn-download-audio','.mp3');
  assert.equal(count(calls,'/api/tools/tiktok-download'),1);
 });
});
test('Embedded TikTok blank after a successful lookup clears prior media',{timeout:40000},async()=>{
 await withPage('tiktok-dl',async(page,calls)=>{
  await submit(page,'#toolTiktokInput','#btnToolGetTiktok',fakeTik);
  await page.locator('#toolTiktokResult').waitFor({state:'visible'});
  await submit(page,'#toolTiktokInput','#btnToolGetTiktok','');
  assert.equal(count(calls,'/api/tools/tiktok-download'),1);
  assert.equal(await page.locator('#toolTiktokResult').isVisible(),false);
 });
});
test('Embedded TikTok incomplete success response does not expose broken downloads',{timeout:40000},async()=>{
 await withPage('tiktok-dl',async(page)=>{
  await submit(page,'#toolTiktokInput','#btnToolGetTiktok',fakeTik);
  await enable(page,'#btnToolGetTiktok');
  assert.equal(await page.locator('#toolTiktokResult').isVisible(),false);
 },{'/api/tools/tiktok-download':()=>({success:true,title:'QA malformed',video_url:''})});
});
test('Embedded QR image render, custom colors, download, empty input reset',{timeout:40000},async()=>{
 await withPage('qr-studio',async(page,calls)=>{
  await page.locator('#toolQrColorHex').fill('#112233');
  await page.locator('#toolQrBgColorHex').fill('#EEFEDD');
  await submit(page,'#toolQrContent','#btnToolGenQr','QA_TEST_ONLY');
  await page.locator('#toolQrResult').waitFor({state:'visible'});
  assert.ok(await page.locator('#toolQrImg').evaluate(img=>img.naturalWidth>0));
  assert.equal(count(calls,'QR_IMAGE'),0,'QR data must not be sent to a third party');
  assert.ok((await page.locator('#toolQrImg').getAttribute('src')).startsWith('data:image/png;'));
  await download(page,'#toolQrResult button','.png');
  await submit(page,'#toolQrContent','#btnToolGenQr','');
  assert.equal(await page.locator('#toolQrResult').isVisible(),false);
  assert.equal(await page.locator('#toolQrContent').getAttribute('aria-invalid'),'true');
 });
});
test('Embedded QR failed image load does not show success/result',{timeout:40000},async()=>{
 await withPage('qr-studio',async(page)=>{
  await submit(page,'#toolQrContent','#btnToolGenQr','QA_BAD_IMAGE');
  await enable(page,'#btnToolGenQr');
  assert.equal(await page.locator('#toolQrResult').isVisible(),false);
  assert.equal(await page.locator('#toolQrContent').getAttribute('aria-invalid'),'true');
 },{qrFail:true});
});
test('Embedded Affiliate public referral shows URL but keeps wallet locked; copy works',{timeout:40000},async()=>{
 await withPage('affiliate',async(page,calls)=>{
  await submit(page,'#affiliateZaloInput','#btnAffiliateGetLink','');
  assert.equal(count(calls,'/api/public/affiliate/my-link'),0);
  assert.equal(await page.locator('#affiliateZaloInput').getAttribute('aria-invalid'),'true');
  await submit(page,'#affiliateZaloInput','#btnAffiliateGetLink','0912345678');
  await page.locator('#affiliateHubResult').waitFor({state:'visible'});
  assert.equal(await page.locator('#affiliatePersonalUrl').inputValue(),fakeRef);
  assert.equal(await page.locator('#affiliatePrivateFields').isVisible(),false);
  await page.locator('#btnCopyAffiliateLink').click({force:true});
  assert.equal(await page.evaluate(()=>window.qaClipboard.at(-1)),fakeRef);
 });
});
test('Embedded Affiliate phone edit during pending private lookup must discard previous wallet',{timeout:40000},async()=>{
 let release;
 const gate=new Promise(resolve=>{release=resolve;});
 try {
  await withPage('affiliate',async(page,calls)=>{
   await page.locator('#affiliateZaloInput').fill('0912345678');
   const request=page.waitForRequest(r=>new URL(r.url()).pathname==='/api/public/affiliate/my-link');
   await page.locator('#btnAffiliateGetLink').click({force:true});
   await request;
   await page.locator('#affiliateZaloInput').fill('0981234567');
   release();
   await enable(page,'#btnAffiliateGetLink');
   assert.equal(await page.locator('#affiliatePrivateFields').isVisible(),false);
   assert.equal(await page.locator('#affiliateHubResult').isVisible(),false);
  },{'/api/public/affiliate/my-link':async()=>{await gate;return {ok:true,enabled:true,wallet_locked:false,referral_url:fakeRef,reward_voucher_code:'QA_PRIVATE_VOUCHER',voucher_balance:15000}}});
 } finally { release(); }
});

test('SEO UID direct page parses valid ID, copies it, rejects result-less success',{timeout:40000},async()=>{
 await withPage('/lay-uid-facebook-tiktok',async(page,calls)=>{
  await submit(page,'#seoExtractUrl','#btnSeoExtractSubmit',fakeFB);
  await page.locator('#btnCopyExtractedId').waitFor({state:'visible'});
  assert.match(await page.locator('#seoExtractResult').innerText(),/1234567890/);
  await page.locator('#btnCopyExtractedId').click({force:true});
  assert.equal(await page.evaluate(()=>window.qaClipboard.at(-1)),'1234567890');
  await submit(page,'#seoExtractUrl','#btnSeoExtractSubmit','');
  assert.equal(await page.locator('#btnCopyExtractedId').count(),0);
  assert.match(await page.locator('#seoExtractResult').innerText(),/nhập/i);
 });
 await withPage('/lay-uid-facebook-tiktok',async(page)=>{
  await submit(page,'#seoExtractUrl','#btnSeoExtractSubmit',fakeFB);
  await enable(page,'#btnSeoExtractSubmit');
  assert.equal(await page.locator('#seoExtractResult .is-safe').count(),0,'Success missing ID must display an error');
 },{'/api/smm/extract-id':()=>({success:true,object_id:''})});
});
test('SEO TikTok direct page parses valid media, clears prior links on blank and incomplete success',{timeout:40000},async()=>{
 await withPage('/tai-video-tiktok-khong-logo',async(page)=>{
  await submit(page,'#seoTiktokUrl','#btnSeoTiktokSubmit',fakeTik);
  await page.waitForFunction(()=>document.querySelector('#seoTiktokResult')?.textContent.includes('Video QA'));
  assert.match(await page.locator('#seoTiktokResult a[href$=".mp4"]').getAttribute('href'),/qa-video/);
  assert.match(await page.locator('#seoTiktokResult a[href$=".mp3"]').getAttribute('href'),/qa-audio/);
  await submit(page,'#seoTiktokUrl','#btnSeoTiktokSubmit','');
  assert.equal(await page.locator('#seoTiktokResult a[href$=".mp4"]').count(),0,'Blank input must clear stale video');
 });
 await withPage('/tai-video-tiktok-khong-logo',async(page)=>{
  await submit(page,'#seoTiktokUrl','#btnSeoTiktokSubmit',fakeTik);
  await enable(page,'#btnSeoTiktokSubmit');
  assert.match(await page.locator('#seoTiktokResult').innerText(),/không|lỗi|thiếu/i);
  assert.equal(await page.locator('#seoTiktokResult a[href$=".mp4"]').count(),0);
 },{'/api/tools/tiktok-download':()=>({success:true,title:'QA malformed',video_url:''})});
});
test('SEO QR direct page local-only generation, download, copy content and empty reset',{timeout:40000},async()=>{
 await withPage('/tao-ma-qr-ca-nhan-doi-mau',async(page,calls)=>{
  await submit(page,'#seoQrContent','#btnSeoQrSubmit','QA_DIRECT_ONLY');
  await page.waitForFunction(()=>{const img=document.querySelector('#seoQrImage');return img&&!img.hidden&&img.naturalWidth>0});
  assert.equal(count(calls,'QR_IMAGE'),0,'QR data must not be sent to a third party');
  assert.ok((await page.locator('#seoQrImage').getAttribute('src')).startsWith('data:image/png;'));
  await download(page,'#btnSeoQrDownload','.png');
  await page.locator('#btnSeoQrCopyLink').click({force:true});
  assert.equal(await page.evaluate(()=>window.qaClipboard.at(-1)),'QA_DIRECT_ONLY');
  await submit(page,'#seoQrContent','#btnSeoQrSubmit','');
  assert.equal(await page.locator('#seoQrImage').isVisible(),false);
  assert.equal(await page.locator('#btnSeoQrDownload').isDisabled(),true);
 });
});
