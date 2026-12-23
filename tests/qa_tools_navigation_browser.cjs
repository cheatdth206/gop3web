/* Optional Playwright regression on an isolated local Flask/SQLite server.
 * DTH_TEST_ORIGIN=http://127.0.0.1:8769 DTH_CHROMIUM=/path/to/chromium node tests/qa_tools_navigation_browser.cjs
 * Requests outside localhost and API requests are blocked/mocked. No real actions.
 */
const assert = require("node:assert/strict");
const { chromium } = require("playwright");
const origin = new URL(process.env.DTH_TEST_ORIGIN || "http://127.0.0.1:8769");
assert(["127.0.0.1", "localhost", "::1"].includes(origin.hostname), "Isolated localhost only");
const builtins = {
  "story-card": "toolPaneShareCard", "extract-uid": "toolPaneUid", "tiktok-dl": "toolPaneTiktok",
  "qr-studio": "toolPaneQr", "affiliate": "toolPaneAffiliate",
};
async function run() {
  const browser = await chromium.launch({
    ...(process.env.DTH_CHROMIUM ? { executablePath: process.env.DTH_CHROMIUM } : {}),
    args: ["--no-sandbox", "--disable-dev-shm-usage"],
  });
  try {
    for (const width of [320, 390, 711, 768, 1024, 1440]) {
      const page = await browser.newPage({ viewport: { width, height: 900 }, reducedMotion: "reduce" });
      await page.route("**/*", route => {
        const url = new URL(route.request().url());
        if (url.origin !== origin.origin) return route.abort();
        if (url.pathname.startsWith("/api/")) return route.fulfill({ json: { ok: false, status: "QA_MOCK" } });
        return route.continue();
      });
      await page.goto(origin.origin + "/?tab=tools&tool=story-card", { waitUntil: "domcontentloaded" });
      await page.waitForFunction(() => typeof window.switchFreeToolTab === "function");
      const tabs = await page.locator("#toolsStudioTabs [data-subtool]").evaluateAll(elements =>
        elements.map(el => ({ slug: el.dataset.subtool, href: el.getAttribute("href") })));
      assert.equal(tabs.length, 17);
      // Start with another tool then reselect the Story Card after lazy chunks load.
      tabs.push(tabs.shift());
      for (const { slug, href } of tabs) {
        await page.locator('#toolsStudioTabs [data-subtool="' + slug + '"]').click({ timeout: 15000 });
        const pane = builtins[slug] || "toolPaneEmbed";
        await page.locator("#" + pane).waitFor({ state: "visible" });
        const active = await page.locator("#toolsStudioTabs [aria-selected=true]").getAttribute("data-subtool");
        assert.equal(active, slug);
        const visible = await page.locator(".tool-content-pane").evaluateAll(nodes =>
          nodes.filter(el => el.getClientRects().length).map(el => el.id));
        assert.deepEqual(visible, [pane]);
        const overflow = await page.evaluate(() => document.documentElement.scrollWidth > innerWidth + 1);
        assert.equal(overflow, false);
        if (!builtins[slug]) {
          await page.waitForFunction(({ href }) => {
            const frame = document.querySelector("#toolEmbedIframe");
            const doc = frame?.contentDocument;
            if (!doc?.documentElement || frame.contentWindow.location.pathname !== href) return false;
            return doc.documentElement.classList.contains("is-embedded") && frame.clientHeight + 2 >= doc.documentElement.scrollHeight;
          }, { href }, { timeout: 15000 });
          assert.equal(await page.locator("#toolEmbedIframe").evaluate(frame =>
            frame.contentDocument.documentElement.scrollWidth > frame.clientWidth + 1), false);
        }
      }
      for (const category of ["affiliate", "lienquan", "mxh_uid", "locket_photo", "all"]) {
        await page.locator('#toolsStudioFilterChips [data-tool-cat="' + category + '"]').click();
        await page.waitForFunction(() => {
          const visible = [...document.querySelectorAll("#toolsStudioTabs [data-subtool]")].filter(el => !el.hidden);
          return visible.every((el, index) => el.querySelector("[data-tool-number]").textContent === (index + 1) + ".")
            && visible.filter(el => el.getAttribute("aria-selected") === "true").length === 1;
        });
      }
      await page.locator("#toolsStudioTabs [aria-selected=true]").focus();
      await page.keyboard.press("End");
      assert.equal(await page.locator("#toolsStudioTabs [aria-selected=true]").getAttribute("data-subtool"), "link-doctor");
      await page.waitForFunction(() => document.querySelector("#toolEmbedIframe")?.contentDocument?.documentElement?.classList.contains("is-embedded"));
      for (const theme of ["dark", "light"]) {
        await page.evaluate(theme => window.DTHTheme.setTheme(theme), theme);
        await page.waitForFunction(theme =>
          document.querySelector("#toolEmbedIframe")?.contentDocument?.documentElement?.dataset.theme === theme, theme);
      }
      await page.close();
      console.log("PASS", width, "17 tabs + 5 categories + keyboard + theme sync");
    }
  } finally {
    await browser.close();
  }
}
run().catch(error => { console.error(error); process.exitCode = 1; });
