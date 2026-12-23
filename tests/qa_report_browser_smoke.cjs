/**
 * Browser regressions for the December 2026 storefront QA reports.
 *
 * Start a LOCAL Flask instance with an isolated database, test configuration,
 * and external integrations disabled. Enable Locket, MXH and Premium in the
 * local fixture (no need for real service credentials). Then run:
 *   DTH_QA_BASE_URL=http://127.0.0.1:8765 node --test tests/qa_report_browser_smoke.cjs
 *
 * Requires Node 18+, playwright and Chromium. All API responses are stubbed
 * and external origins blocked; this suite never invokes a payment, changes
 * an order, sends a customer notification or contacts a provider.
 */
"use strict";
const assert = require("node:assert/strict");
const { before, after, test } = require("node:test");
const fs = require("node:fs");
const { chromium } = require("playwright");

const base = new URL(process.env.DTH_QA_BASE_URL || "http://127.0.0.1:8765");
if (!["localhost", "127.0.0.1", "[::1]"].includes(base.hostname) ||
    !["http:", "https:"].includes(base.protocol)) {
  throw new Error("DTH_QA_BASE_URL must point to a local, isolated Flask server.");
}

let browser;
before(async () => {
  const path = process.env.CHROMIUM_PATH ||
    (fs.existsSync("/usr/lib/chromium/chromium") ? "/usr/bin/chromium" : undefined);
  browser = await chromium.launch({
    headless: true,
    ...(path ? { executablePath: path } : {}),
    args: ["--no-sandbox"],
  });
});
after(async () => { if (browser) await browser.close(); });

async function withPage(path, body, options = {}) {
  const ctx = await browser.newContext({
    viewport: { width: 1280, height: 937 },
    serviceWorkers: "block",
  });
  try {
    await ctx.route("**/*", async (route) => {
      const url = new URL(route.request().url());
      if (url.origin !== base.origin) return route.abort();
      if (url.pathname.startsWith("/api/")) {
        const payload = options.api?.[url.pathname] ||
          { ok: false, success: false, message: "Local test: API disabled." };
        return route.fulfill({ status: 200, contentType: "application/json",
          body: JSON.stringify(payload) });
      }
      if (!["GET", "HEAD"].includes(route.request().method())) return route.abort();
      return route.continue();
    });
    if (options.storage) await ctx.addInitScript(function (storage) {
      for (const [key, value] of Object.entries(storage)) localStorage.setItem(key, JSON.stringify(value));
    }, options.storage);
    const page = await ctx.newPage();
    page.setDefaultTimeout(8000);
    const response = await page.goto(new URL(path, base).href, { waitUntil: "load", timeout: 30000 });
    assert.equal(response.status(), 200, `Expected a local page at ${path}`);
    await body(page);
  } finally {
    await ctx.close();
  }
}

async function submitBlank(page, input, button) {
  await page.evaluate(({ input, button }) => {
    const field = document.querySelector(input);
    field.value = "";
    field.dispatchEvent(new Event("input", { bubbles: true }));
    document.querySelector(button).click();
  }, { input, button });
}

test("Blog search: accented and unaccented terms return same results; count is live", { timeout: 45000 }, async () => {
  await withPage("/blog", async (page) => {
    const query = async (word) => {
      await page.locator("#blogSearchInput").fill(word);
      return page.evaluate(() => ({
        cards: Array.from(document.querySelectorAll("#blogToolsGrid .blog-card:not([hidden]), #blogGuidesGrid .blog-card:not([hidden])"))
          .map((el) => el.getAttribute("href")).sort(),
        tools: document.querySelectorAll("#blogToolsGrid .blog-card:not([hidden])").length,
        label: document.querySelector("#blogToolsMatchCount")?.textContent || "",
      }));
    };
    const accented = await query("Liên Quân");
    const unaccented = await query("lien quan");
    assert.ok(accented.cards.length > 0, "Fixture should contain actual Liên Quân content");
    assert.deepEqual(unaccented.cards, accented.cards, "Accent folding should preserve matching content");
    assert.ok(unaccented.label.includes(String(unaccented.tools)), "Rendered tool heading should reflect matching count");
    const empty = await query("wzq_nonexistent_qa");
    assert.equal(empty.cards.length, 0);
    assert.equal(await page.locator("#blogEmptyState").isVisible(), true);
    assert.equal(await page.locator("#blogFeaturedSection").isVisible(), false);
  });
});

test("Standalone QR tool refuses empty text and clears stale image/actions", { timeout: 45000 }, async () => {
  await withPage("/tao-ma-qr-ca-nhan-doi-mau", async (page) => {
    await submitBlank(page, "#seoQrContent", "#btnSeoQrSubmit");
    assert.match(await page.locator("#seoQrNotice").textContent(), /vui lòng nhập/i);
    assert.equal(await page.locator("#seoQrContent").getAttribute("aria-invalid"), "true");
    assert.equal(await page.locator("#seoQrImage").isVisible(), false);
    assert.equal(await page.locator("#btnSeoQrDownload").isDisabled(), true);
    assert.equal(await page.locator("#btnSeoQrCopyLink").isDisabled(), true);
  });
});
test("Standalone UID extractor gives a clear error for empty input", { timeout: 45000 }, async () => {
  await withPage("/lay-uid-facebook-tiktok", async (page) => {
    await submitBlank(page, "#seoExtractUrl", "#btnSeoExtractSubmit");
    assert.equal(await page.locator("#seoExtractResult").isVisible(), true);
    assert.match(await page.locator("#seoExtractResult").textContent(), /nhập.*(liên kết|link)/i);
    assert.equal(await page.locator("#seoExtractUrl").getAttribute("aria-invalid"), "true");
  });
});

test("Subpage shell: cart count and unread notifications match current browser storage", { timeout: 45000 }, async () => {
  await withPage("/status", async (page) => {
    await page.waitForFunction(() => document.querySelector("#headerCartBadge")?.textContent === "2");
    await page.waitForFunction(() => document.querySelector("#headerNotifBadge")?.textContent === "1");
    assert.equal(await page.locator("#headerCartBadge").evaluate(e => e.hidden), false);
    assert.equal(await page.locator("#headerNotifBadge").evaluate(e => e.hidden), false);
  }, {
    storage: {
      dth_cart_items: [{ service_type: "mxh", service_id: "test-a" }, { service_type: "mxh", service_id: "test-b" }],
      dth_notif_read_ids_v1: ["test-read"],
    },
    api: { "/api/public/notifications": { items: [
      {id: "test-read", title: "QA read"}, {id: "test-unread", title: "QA unread"}
    ] } },
  });
});

test("Top-up rejects a negative, decimal or exponent instead of silently reinterpreting money", { timeout: 45000 }, async () => {
  await withPage("/?tab=nap", async (page) => {
    const next = async (value) => page.evaluate((value) => {
      const field = document.querySelector("#topupAmountInput");
      field.value = value;
      field.dispatchEvent(new Event("input", { bubbles: true }));
      document.querySelector("#btnTopupNext1").click();
      return {
        first: !document.querySelector('[data-wizard-pane="1"]').hidden,
        error: document.querySelector("#topupWizardError").textContent,
      };
    }, value);
    for (const value of ["-50000", "15000.5", "1e4", "9999", "50000001"]) {
      const state = await next(value);
      assert.equal(state.first, true, `Invalid amount advanced: ${value}`);
      assert.ok(state.error.trim(), `Error missing for ${value}`);
    }
    const valid = await next("15001");
    assert.equal(valid.first, false, "Decimal-free amount in allowed range should advance without payment");
  });
});

test("New first-time buyer has not consented; an explicit checkbox change is remembered", { timeout: 45000 }, async () => {
  await withPage("/?tab=locket", async (page) => {
    await page.waitForFunction(() => typeof window.ensurePrivacyConsentForOrder === "function");
    const initialState = await page.evaluate(() => ({
      initial: document.querySelector("#privacyConsentCb_locket").checked,
      initialStorage: localStorage.getItem("dth_privacy_consent_v1"),
      blocked: !window.ensurePrivacyConsentForOrder("locket"),
    }));
    // Real browser click: consent must not be synthesized by a script.
    await page.locator("#privacyConsentCb_locket").click({ force: true });
    const state = await page.evaluate(() => {
      const allowed = window.ensurePrivacyConsentForOrder("locket");
      const record = JSON.parse(localStorage.getItem("dth_privacy_consent_v1") || "null");
      return { allowed, record };
    });
    assert.equal(initialState.initial, false);
    assert.equal(initialState.initialStorage, null, "No synthesized consent record before an action");
    assert.equal(initialState.blocked, true);
    assert.equal(state.allowed, true);
    assert.equal(state.record?.accepted, true);
    assert.equal(state.record?.source, "explicit_checkbox");
    assert.ok(Date.parse(state.record?.accepted_at));
  });
});

test("Storefront validators reject malformed quantity, Premium email and unverified Locket profile", { timeout: 45000 }, async () => {
  await withPage("/?tab=premium", async (page) => {
    await page.waitForFunction(() => typeof window.parsePositiveWholeNumber === "function");
    const checks = await page.evaluate(() => ({
      invalid: ["-50", "1000.5", "1e3", "1,000.5", "", "0", "1000abc", "9007199254740993"]
        .map(window.parsePositiveWholeNumber),
      valid: window.parsePositiveWholeNumber("1000"),
      premiumBad: window.validatePremiumTarget("abc@", { input_label: "Email" }),
      premiumNoEmail: window.validatePremiumTarget("abc", { input_label: "Email" }),
      premiumGood: window.validatePremiumTarget("qa@example.test", { input_label: "Email" }),
      falseLocket: window.hasVerifiedLocketProfile({ uid: "Không xác định", username: "qa_invalid" }, "qa_invalid"),
      staleLocket: window.hasVerifiedLocketProfile({ uid: "10001", username: "qa_old" }, "qa_new"),
      goodLocket: window.hasVerifiedLocketProfile({ uid: "10001", username: "qa_user" }, "qa_user"),
    }));
    assert.deepEqual(checks.invalid, Array(8).fill(null));
    assert.equal(checks.valid, 1000);
    assert.equal(checks.premiumBad, false);
    assert.equal(checks.premiumNoEmail, false);
    assert.equal(checks.premiumGood, true);
    assert.equal(checks.falseLocket, false);
    assert.equal(checks.staleLocket, false);
    assert.equal(checks.goodLocket, true);
    assert.equal(await page.locator("#btnAddPremiumToCart").count(), 1, "Enable the Premium service in the isolated test fixture; the enabled form must offer a cart CTA");
  });
});

test("MXH cart recognizes equivalent service and target without merging distinct services", { timeout: 45000 }, async () => {
  await withPage("/?tab=mxh", async (page) => {
    await page.waitForFunction(() => typeof window.findDuplicateCartRows === "function");
    const duplicates = await page.evaluate(() => {
      const seed = { service_type: "mxh", service_id: "qa-1", link: "https://example.test/qa", quantity: 1000 };
      const rows = [
        seed,
        { ...seed, link: "https://example.test/qa/", quantity: 2000 },
        { ...seed, service_id: "qa-2" },
        { ...seed, link: "https://example.test/other" },
      ];
      return Array.from(window.findDuplicateCartRows(rows)).sort();
    });
    assert.deepEqual(duplicates, [0, 1]);
  });
});

test("Public mobile-phone validator accepts Vietnamese +84 formatting and rejects malformed input", { timeout: 45000 }, async () => {
  await withPage("/status", async (page) => {
    await page.waitForFunction(() => !!window.DTHPublicValidation);
    const checks = await page.evaluate(() => {
      const { normalizeVietnamMobile: norm, isVietnamMobile: valid } = window.DTHPublicValidation;
      return {
        local: norm("0912 345 678"), intl: norm("+84 912 345 678"),
        invalid: ["abc0912345678", "123", "0212345678", "+01 234 5678"].map(valid),
      };
    });
    assert.equal(checks.local, "0912345678");
    assert.equal(checks.intl, "0912345678");
    assert.deepEqual(checks.invalid, [false, false, false, false]);
  });
});

test("Legal tabs retain readable active icons", { timeout: 45000 }, async () => {
  await withPage("/privacy", async (page) => {
    const check = () => page.evaluate(() => {
      const active = document.querySelector(".legal-doc-tab.is-active");
      const style = getComputedStyle(active);
      const icon = getComputedStyle(active.querySelector("i"));
      const text = getComputedStyle(active.querySelector("span"));
      const rgb = (color) => color.match(/[0-9.]+/g).slice(0, 3).map(Number);
      const luma = (color) => rgb(color).map(x => {
        x /= 255; return x <= 0.04045 ? x / 12.92 : ((x + 0.055) / 1.055) ** 2.4;
      }).reduce((sum, c, i) => sum + c * [0.2126, 0.7152, 0.0722][i], 0);
      const a = luma(icon.color), b = luma(style.backgroundColor);
      return { icon: icon.color, text: text.color, contrast: (Math.max(a,b) + .05) / (Math.min(a,b) + .05) };
    });
    for (const pathname of ["/privacy", "/terms", "/refund-policy"]) {
      if (pathname !== "/privacy") await page.goto(new URL(pathname, base).href, { waitUntil: "load" });
      const colors = await check();
      assert.equal(colors.icon, colors.text, `Icon should inherit selected tab color on ${pathname}`);
      assert.ok(colors.contrast >= 4.5, `Low active icon contrast ${colors.contrast} on ${pathname}`);
    }
  });
});

test("Cart modal is opaque, above storefront content and locks background scrolling", { timeout: 45000 }, async () => {
  await withPage("/?tab=locket", async (page) => {
    await page.waitForFunction(() => typeof window.openCartModal === "function");
    await page.evaluate(() => window.openCartModal());
    await page.locator("#cartModal .modal-card").waitFor({state: "visible"});
    // Wait for the entry animation rather than mistaking its initial opacity for a stacking bug.
    await page.waitForFunction(() => Number(getComputedStyle(document.querySelector("#cartModal .modal-card")).opacity) === 1);
    const metrics = await page.evaluate(() => {
      const card = document.querySelector("#cartModal .modal-card");
      const b = card.getBoundingClientRect();
      const style = getComputedStyle(card);
      const bg = style.backgroundColor;
      const alpha = bg.startsWith("rgba(") ? Number(bg.match(/[0-9.]+/g)[3]) : 1;
      const hit = document.elementFromPoint(b.left + b.width / 2, b.top + Math.min(30, b.height / 2));
      return { alpha, opacity: Number(style.opacity), inside: card.contains(hit),
        locked: ["hidden", "clip"].includes(getComputedStyle(document.documentElement).overflowY) ||
          ["hidden", "clip"].includes(getComputedStyle(document.body).overflowY) };
    });
    assert.equal(metrics.alpha, 1);
    assert.equal(metrics.opacity, 1);
    assert.equal(metrics.inside, true, "Storefront badges must not render above active modal");
    assert.equal(metrics.locked, true);
    await page.evaluate(() => window.closeCartModal());
  });
});
