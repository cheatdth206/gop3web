/* Run against an isolated LOCAL Flask server:
 * DTH_QA_BASE_URL=http://127.0.0.1:8878 CHROMIUM_PATH=/tmp/dth-chrome/chromium node --test tests/qa_creator_tools_browser.cjs
 * No upstream service calls: browser intercepts all external URLs and audit/shadow API responses.
 */
"use strict";
const assert = require("node:assert/strict");
const { before, after, test } = require("node:test");
const { chromium } = require("playwright");
const base = new URL(process.env.DTH_QA_BASE_URL || "http://127.0.0.1:8878");
if (!["localhost", "127.0.0.1", "[::1]"].includes(base.hostname)) throw new Error("Local isolated app required.");
let browser;
before(async () => {
  browser = await chromium.launch({ headless: true, ...(process.env.CHROMIUM_PATH ? { executablePath: process.env.CHROMIUM_PATH } : {}), args: ["--no-sandbox", "--disable-dev-shm-usage", "--disable-gpu"] });
});
after(async () => { if (browser) await browser.close(); });

async function withPage(path, fn, clipboardAllowed = false) {
  const ctx = await browser.newContext({viewport:{width:1280,height:937},serviceWorkers:"block"});
  const calls = {audit:[], shadow:[], income:[]};
  try {
    await ctx.addInitScript(allow => {
      window.qaClipboard = "";
      Object.defineProperty(navigator, "clipboard", {value:{writeText: value => {
        if (!allow) return Promise.reject(new Error("QA denied"));
        window.qaClipboard = value;
        return Promise.resolve();
      }}});
      document.execCommand = () => false;
    }, clipboardAllowed);
    await ctx.route("**/*", async route => {
      const u = new URL(route.request().url());
      if (u.origin !== base.origin) return route.abort();
      if (u.pathname === "/qa-creator-embed") {
        const pathValue = u.searchParams.get("path");
        if (!["/cham-diem-kenh-tiktok","/hashtag-xu-huong","/kiem-tra-shadowban-tiktok","/tinh-thu-nhap-kenh"].includes(pathValue)) return route.abort();
        return route.fulfill({status:200,contentType:"text/html",body:'<iframe width="262" height="3000" src="' + pathValue + '"></iframe>'});
      }
      if (u.pathname === "/api/tools/tiktok-channel-audit") {
        const p = route.request().postDataJSON();
        calls.audit.push(p);
        if (p.username === "@bad") return route.fulfill({status:404,json:{ok:false,error:"Not found fixture"}});
        if (p.username === "@slow") await new Promise(resolve=>setTimeout(resolve,500));
        return route.fulfill({status:200,json:{ok:true,health_score:p.username==="@slow"?14:73,grade_code:"good",profile:{username:p.username.replace("@",""),nickname:"QA fixture"},metrics:{},breakdown:{},videos:[]}}).catch(()=>{});
      }
      if (u.pathname === "/api/tools/shadowban-check") {
        const p = route.request().postDataJSON();
        calls.shadow.push(p);
        if (p.username === "@bad" && !p.manual_mode) return route.fulfill({status:404,json:{ok:false,error:"Missing fixture"}});
        return route.fulfill({status:200,json:{ok:true,shadowban_risk_score:17,risk_label:"Fixture",profile:{nickname:"QA"}}});
      }
      if (u.pathname === "/api/tools/channel-income") {
        calls.income.push(route.request().postDataJSON());
        return route.continue(); // pure calculation, no external service / orders
      }
      if (u.pathname.startsWith("/api/")) return route.fulfill({status:200,json:{ok:false}});
      if (route.request().method() !== "GET") return route.abort();
      return route.continue();
    });
    const page = await ctx.newPage();
    page.setDefaultTimeout(10000);
    const errors = [];
    page.on("pageerror", e => errors.push(String(e)));
    const response = await page.goto(new URL(path, base).href, {waitUntil:"load"});
    assert.equal(response.status(),200);
    await fn(page, calls);
    assert.deepEqual(errors, []);
  } finally { await ctx.close(); }
}

test("TikTok audit: empty, fixture score, not found, quick retry race", async () => {
  await withPage("/cham-diem-kenh-tiktok", async (page, calls) => {
    await page.locator("#btnTtAuditSubmit").click();
    assert.match(await page.locator("#ttAuditStatus").innerText(), /Vui lòng nhập/);
    assert.equal(calls.audit.length,0);
    await page.locator("#ttAuditInput").fill("@test");
    await page.locator("#btnTtAuditSubmit").click();
    await page.waitForSelector("#ttAuditResult:not([hidden])");
    assert.equal(await page.locator("#ttScoreValue").textContent(),"73");
    await page.locator("#ttAuditInput").fill("@bad");
    await page.locator("#btnTtAuditSubmit").click();
    await page.waitForFunction(()=>document.getElementById("ttAuditStatus").textContent.includes("Not found"));
    assert.equal(await page.locator("#ttAuditResult").isVisible(),false);
    await page.locator("#ttAuditInput").fill("@slow");
    await page.locator("#btnTtAuditSubmit").click();
    await page.locator("[data-quick-channel='@tiktok']").click();
    await page.waitForTimeout(700);
    assert.equal(await page.locator("#ttScoreValue").textContent(),"73");
    assert.equal(await page.locator("#ttProfileHandle").textContent(),"@tiktok");
  });
});

test("Hashtags: all categories, topic filter, actual copy, denied clipboard", async () => {
  await withPage("/hashtag-xu-huong", async page => {
    assert.equal(await page.locator("[data-hashtag-card]:visible").count(),7);
    await page.locator("[data-hashtag-filter]:not([data-hashtag-filter='all'])").first().click();
    assert.equal(await page.locator("[data-hashtag-card]:visible").count(),1);
    const tag=page.locator("[data-copy-tags]:visible").first();
    const value=await tag.getAttribute("data-copy-tags");
    await tag.click();
    await page.waitForFunction(()=>document.getElementById("htCopyFeedback").textContent.includes("Đã sao chép"));
    assert.equal(await page.evaluate(()=>window.qaClipboard), value);
    await page.locator("[data-hashtag-filter='all']").click();
    assert.equal(await page.locator("[data-hashtag-card]:visible").count(),7);
  }, true);
  await withPage("/hashtag-xu-huong", async page => {
    const tag=page.locator("[data-copy-tags]").first();
    await tag.click();
    await page.waitForFunction(()=>document.getElementById("htCopyFeedback").textContent.includes("Không thể sao chép"));
    assert.equal(await tag.innerText(),"Không thể sao chép");
  });
});

test("Shadowban: empty automatic, valid fixture, manual bad input and mode switch", async () => {
  await withPage("/kiem-tra-shadowban-tiktok", async (page,calls) => {
    await page.locator("#btnSbCheck").click();
    assert.equal(calls.shadow.length,0);
    assert.match(await page.locator("#sbStatusBox").innerText(),/Vui lòng nhập/);
    await page.locator("#sbChannelInput").fill("@bad");
    await page.locator("#btnSbCheck").click();
    await page.waitForSelector("#sbFallbackManualBtn");
    await page.locator("#sbFallbackManualBtn").click();
    assert.equal(await page.locator("#sbManualFields").isVisible(),true);
    await page.locator("#btnSbCheckManual").click();
    await page.waitForSelector("#sbResultSection:not([hidden])");
    assert.equal(await page.locator("#sbRiskScore").textContent(),"17");
    const n=calls.shadow.length;
    await page.locator("#sbFollowersInput").fill("-5");
    await page.locator("#btnSbCheckManual").click();
    assert.equal(calls.shadow.length,n);
    assert.equal(await page.locator("#sbResultSection").isVisible(),false);
    assert.match(await page.locator("#sbStatusBox").innerText(),/số nguyên/);
  });
});

test("Income: negative blocked, zero preserved, platform and preset work", async () => {
  await withPage("/tinh-thu-nhap-kenh", async (page,calls) => {
    await page.waitForTimeout(900);
    const n=calls.income.length;
    await page.locator("#incFollowersInput").fill("-1");
    await page.waitForTimeout(750);
    assert.equal(calls.income.length,n);
    assert.equal(await page.locator("#incResultSection").isVisible(),false);
    assert.match(await page.locator("#incStatusBox").innerText(),/số nguyên/);
    await page.locator("#incFollowersInput").fill("1000");
    await page.locator("#incMonthlyViewsInput").fill("0");
    await page.locator("#btnCalcIncome").click();
    await page.waitForTimeout(450);
    assert.equal(calls.income.at(-1).monthly_views,0);
    assert.match(await page.locator("#incRpmMonthlyRange").innerText(),/^0đ\s*[–-]\s*0đ/);
    await page.locator("#incPlatYoutube").click();
    await page.locator("[data-inc-preset='20k']").click();
    assert.equal(await page.locator("#incFollowersInput").inputValue(),"20000");
    assert.match(await page.locator("#incFollowersLabel").innerText(),/Subscribers/);
    assert.equal(await page.locator("#incResultSection").isVisible(),true);
  });
});

test("4 creator tools fit desktop/tablet/mobile and narrow embed", async () => {
  for (const path of ["/cham-diem-kenh-tiktok","/hashtag-xu-huong","/kiem-tra-shadowban-tiktok","/tinh-thu-nhap-kenh"]) {
    await withPage(path, async page => {
      for (const width of [1280,768,390,320]) {
        await page.setViewportSize({width,height:900});
        const measure = await page.evaluate(()=>({width:innerWidth,doc:document.documentElement.scrollWidth,main:document.querySelector("main").scrollWidth,mainWidth:document.querySelector("main").clientWidth}));
        assert.ok(measure.doc<=measure.width+1, path+" document "+JSON.stringify(measure));
        assert.ok(measure.main<=measure.mainWidth+1, path+" main "+JSON.stringify(measure));
      }
      await page.goto(new URL("/qa-creator-embed?path="+path,base).href);
      await page.waitForTimeout(500);
      const child=page.frames()[1];
      const result=await child.evaluate(()=>({width:innerWidth,main:document.querySelector("main").scrollWidth}));
      assert.ok(result.main<=result.width+1,path+" iframe "+JSON.stringify(result));
    });
  }
});
