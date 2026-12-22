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

const baseUrl = (process.argv[2] || 'http://127.0.0.1:5000').replace(/\/$/, '');

function parseRgba(str) {
  if (!str) return null;
  if (str.trim().toLowerCase() === 'transparent') return { r: 0, g: 0, b: 0, a: 0 };
  const m = String(str).match(/rgba?\(\s*([\d.]+)\s*[,\s]\s*([\d.]+)\s*[,\s]\s*([\d.]+)(?:\s*[,/]\s*([\d.]+))?\s*\)/i);
  if (!m) return null;
  return {
    r: Number(m[1]),
    g: Number(m[2]),
    b: Number(m[3]),
    a: m[4] === undefined ? 1 : Number(m[4]),
  };
}

function isCleanDarkHoverBg(bgStr) {
  const c = parseRgba(bgStr);
  if (!c) return false;
  if (c.a === 0) return true;
  if (c.a <= 0.15) return true;
  // Opaque white/pale-blue or high-alpha light fill fails
  return false;
}

const chromium = await loadChromium();
const browser = await chromium.launch();

const report = {
  baseUrl,
  check1: {},
  check2: {},
  check3: {},
  allPassed: false,
};

async function runCheck1ForViewport(width, height, isMobile) {
  const key = `${width}x${height}`;
  const ctx = await browser.newContext({
    viewport: { width, height },
    isMobile,
    hasTouch: isMobile,
  });
  const page = await ctx.newPage();
  const errors = [];
  page.on('pageerror', (e) => errors.push(`pageerror: ${String(e)}`));
  page.on('console', (m) => {
    if (m.type() === 'error') errors.push(`console: ${m.text()}`);
  });

  const out = {
    viewport: key,
    step1: {},
    step2Locket: {},
    step2Nap: {},
    step2NapFromTab: {},
    step3Modal: {},
    backToStep1: {},
    deepLinkLocket: {},
    errors: [],
    pass: false,
  };

  try {
    // 1. Fresh landing page (no query/hash)
    await page.goto(`${baseUrl}/`, { waitUntil: 'networkidle' });
    await page.waitForTimeout(800);

    out.step1 = await page.evaluate(() => {
      const vis = (e) => {
        if (!e) return false;
        const s = getComputedStyle(e);
        const r = e.getBoundingClientRect();
        return s.display !== 'none' && s.visibility !== 'hidden' && parseFloat(s.opacity || '1') > 0 && r.width > 0 && r.height > 0;
      };
      const info = (e) => {
        if (!e) return { exists: false, display: null, height: 0, visible: false };
        const s = getComputedStyle(e);
        const r = e.getBoundingClientRect();
        return {
          exists: true,
          display: s.display,
          visibility: s.visibility,
          height: Math.round(r.height),
          width: Math.round(r.width),
          visible: vis(e),
        };
      };

      const step2Bar = info(document.getElementById('lhStep2Bar'));
      const nap = info(document.querySelector('section#nap'));
      const tabNav = info(document.querySelector('nav.service-tabs-nav-shell'));
      const utility = info(document.querySelector('section#utilityStripShell'));
      const panels = [...document.querySelectorAll('section.tab-content-panel')];
      const visiblePanels = panels.filter(vis).map((p) => ({
        id: p.id,
        display: getComputedStyle(p).display,
        h: Math.round(p.getBoundingClientRect().height),
      }));

      const picker = document.getElementById('dthServicePicker');
      const tileEls = picker
        ? [...picker.querySelectorAll('.dth-svc-card, [data-service-card-tab], [data-tab-target], [data-tab]')]
        : [];
      // Deduplicate in case a card matches multiple selectors
      const uniqTiles = [...new Set(tileEls)];
      const tiles = uniqTiles.map((el) => {
        const r = el.getBoundingClientRect();
        return {
          tab: el.getAttribute('data-service-card-tab') || el.getAttribute('data-tab-target') || el.getAttribute('data-tab') || '',
          text: (el.textContent || '').replace(/\s+/g, ' ').trim().slice(0, 60),
          ariaCurrent: el.getAttribute('aria-current'),
          hasActiveCls: el.classList.contains('lh-tile--active'),
          hasSelectedCls: el.classList.contains('is-selected'),
          x: Math.round(r.left),
          y: Math.round(r.top + scrollY),
          w: Math.round(r.width),
          h: Math.round(r.height),
        };
      });

      const activePickerTiles = tiles.filter((t) => t.ariaCurrent === 'true' || t.hasActiveCls || t.hasSelectedCls);
      const heights = tiles.map((t) => t.h);
      const minH = heights.length ? Math.min(...heights) : 0;
      const maxH = heights.length ? Math.max(...heights) : 0;

      // Group rows by y position (within 12px tolerance)
      const rows = [];
      for (const t of tiles) {
        let row = rows.find((rw) => Math.abs(rw.y - t.y) <= 12);
        if (!row) {
          row = { y: t.y, heights: [], tabs: [] };
          rows.push(row);
        }
        row.heights.push(t.h);
        row.tabs.push(t.tab);
      }
      const rowSummary = rows.map((rw) => ({
        y: rw.y,
        count: rw.heights.length,
        minH: Math.min(...rw.heights),
        maxH: Math.max(...rw.heights),
        tabs: rw.tabs,
      }));

      const overflowX = document.documentElement.scrollWidth - window.innerWidth;
      const smallTargetsList = [...document.querySelectorAll('a,button,input,select,textarea,[role="button"]')]
        .filter(vis)
        .filter((e) => {
          const r = e.getBoundingClientRect();
          return r.width < 44 || r.height < 44;
        })
        .map((e) => {
          const r = e.getBoundingClientRect();
          return {
            tag: e.tagName,
            id: e.id || '',
            cls: String(e.className || '').slice(0, 48),
            text: (e.textContent || '').replace(/\s+/g, ' ').trim().slice(0, 30),
            w: Math.round(r.width),
            h: Math.round(r.height),
          };
        });

      return {
        step2OpenClass: document.body.classList.contains('lh-step2-open'),
        step2NapClass: document.body.classList.contains('lh-step2-nap'),
        step3ActiveClass: document.body.classList.contains('lh-step3-active'),
        step2Bar,
        nap,
        tabNav,
        utility,
        totalPanels: panels.length,
        visiblePanels,
        tileCount: tiles.length,
        tiles,
        activePickerTiles,
        tileHeightMin: minH,
        tileHeightMax: maxH,
        tileHeightSpread: maxH - minH,
        rowSummary,
        overflowX,
        smallTargets: smallTargetsList.length,
        smallTargetSamples: smallTargetsList.slice(0, 12),
      };
    });

    // Scroll to bottom and inspect "Công cụ miễn phí nổi bật" for sticky tab bar overlap
    await page.evaluate(() => {
      const h = document.getElementById('headingFeaturedTools');
      if (h) h.scrollIntoView({ behavior: 'instant', block: 'center' });
    });
    await page.waitForTimeout(300);
    const featuredScrollCheck = await page.evaluate(() => {
      const h = document.getElementById('headingFeaturedTools');
      const tabNav = document.querySelector('nav.service-tabs-nav-shell');
      const mainNav = document.getElementById('mainServiceNav');
      const vis = (e) => {
        if (!e) return false;
        const s = getComputedStyle(e);
        const r = e.getBoundingClientRect();
        return s.display !== 'none' && s.visibility !== 'hidden' && r.width > 0 && r.height > 0;
      };
      const hRect = h ? h.getBoundingClientRect() : null;
      const topElAtHeading = hRect
        ? document.elementsFromPoint(hRect.left + Math.min(40, hRect.width / 2), hRect.top + hRect.height / 2)
            .slice(0, 5)
            .map((e) => `${e.tagName}#${e.id || ''}.${String(e.className || '').trim().split(/\s+/).slice(0, 2).join('.')}`)
        : [];
      const anyStickyTabOverlap = topElAtHeading.some((s) => s.includes('service-tabs') || s.includes('mainServiceNav'));
      return {
        headingExists: !!h,
        headingText: h ? h.textContent.replace(/\s+/g, ' ').trim() : null,
        tabNavVisibleOnScroll: vis(tabNav),
        mainNavVisibleOnScroll: vis(mainNav),
        topElAtHeading,
        anyStickyTabOverlap,
      };
    });
    await page.evaluate(() => window.scrollTo(0, document.documentElement.scrollHeight));
    await page.waitForTimeout(250);
    const bottomTabVis = await page.evaluate(() => {
      const tabNav = document.querySelector('nav.service-tabs-nav-shell');
      if (!tabNav) return false;
      const s = getComputedStyle(tabNav);
      const r = tabNav.getBoundingClientRect();
      return s.display !== 'none' && s.visibility !== 'hidden' && r.height > 0 && r.width > 0;
    });
    out.step1.featuredScrollCheck = { ...featuredScrollCheck, tabNavVisibleAtBottom: bottomTabVis };

    // Scroll back to top and capture full-page Step 1 screenshot
    await page.evaluate(() => window.scrollTo(0, 0));
    await page.waitForTimeout(300);
    const step1Shot = `tools/shot-step1-${width}.png`;
    await page.screenshot({ path: step1Shot, fullPage: true });
    out.step1.screenshot = step1Shot;

    // 2. Click Locket Gold tile in #dthServicePicker
    const locketTile = page.locator('#dthServicePicker [data-service-card-tab="locket"]').first();
    await locketTile.scrollIntoViewIfNeeded();
    await locketTile.click();
    await page.waitForTimeout(600);

    out.step2Locket = await page.evaluate(() => {
      const vis = (e) => {
        if (!e) return false;
        const s = getComputedStyle(e);
        const r = e.getBoundingClientRect();
        return s.display !== 'none' && s.visibility !== 'hidden' && parseFloat(s.opacity || '1') > 0 && r.width > 0 && r.height > 0;
      };
      const bar = document.getElementById('lhStep2Bar');
      const backBtn = document.getElementById('lhStep2BackBtn');
      const backR = backBtn ? backBtn.getBoundingClientRect() : { width: 0, height: 0 };
      const s1 = document.querySelector('#lhStep2Bar [data-lh-flow-step="1"]');
      const s2 = document.querySelector('#lhStep2Bar [data-lh-flow-step="2"]');
      const s3 = document.querySelector('#lhStep2Bar [data-lh-flow-step="3"]');
      const tabNav = document.querySelector('nav.service-tabs-nav-shell');
      const nap = document.querySelector('section#nap');
      const visiblePanels = [...document.querySelectorAll('section.tab-content-panel')].filter(vis).map((p) => p.id);
      const locketTileEl = document.querySelector('#dthServicePicker [data-service-card-tab="locket"]');
      return {
        step2OpenClass: document.body.classList.contains('lh-step2-open'),
        step2NapClass: document.body.classList.contains('lh-step2-nap'),
        step2BarVisible: vis(bar),
        step2BarHeight: bar ? Math.round(bar.getBoundingClientRect().height) : 0,
        step1Done: !!s1?.classList.contains('is-done'),
        step2Current: !!s2?.classList.contains('is-current'),
        step3Current: !!s3?.classList.contains('is-current'),
        backBtnVisible: vis(backBtn),
        backBtnW: Math.round(backR.width),
        backBtnH: Math.round(backR.height),
        tabNavVisible: vis(tabNav),
        tabNavHeight: tabNav ? Math.round(tabNav.getBoundingClientRect().height) : 0,
        visiblePanels,
        panelLocketVisible: vis(document.getElementById('panel-locket')),
        napVisible: vis(nap),
        napDisplay: nap ? getComputedStyle(nap).display : null,
        napHeight: nap ? Math.round(nap.getBoundingClientRect().height) : 0,
        locketTileAriaCurrent: locketTileEl?.getAttribute('aria-current'),
        locketTileActiveCls: !!locketTileEl?.classList.contains('lh-tile--active'),
        locketTileSelectedCls: !!locketTileEl?.classList.contains('is-selected'),
        docActiveTab: document.documentElement.getAttribute('data-active-tab'),
        activeTilesNow: [...document.querySelectorAll('#dthServicePicker [data-service-card-tab]')].map((el) => ({
          tab: el.getAttribute('data-service-card-tab'),
          ariaCurrent: el.getAttribute('aria-current'),
          lhActive: el.classList.contains('lh-tile--active'),
          selected: el.classList.contains('is-selected'),
        })),
      };
    });

    if (width === 1440) {
      // Frame #lhStep2Bar + tabs + Locket panel clearly in viewport
      await page.evaluate(() => {
        const bar = document.getElementById('lhStep2Bar');
        const header = document.querySelector('header.site-header');
        const hh = header ? header.getBoundingClientRect().height : 64;
        if (bar) {
          const y = bar.getBoundingClientRect().top + window.scrollY - hh - 12;
          window.scrollTo({ top: Math.max(0, y), behavior: 'instant' });
        }
      });
      await page.waitForTimeout(400);
      const shotStep2 = 'tools/shot-step2-locket-1440.png';
      await page.screenshot({ path: shotStep2, fullPage: false });
      out.step2Locket.screenshot = shotStep2;
    }

    // 3. Click Nạp tiền tile in #dthServicePicker
    const napTile = page.locator('#dthServicePicker [data-service-card-tab="nap"]').first();
    await napTile.scrollIntoViewIfNeeded();
    await napTile.click();
    await page.waitForTimeout(500);

    out.step2Nap = await page.evaluate(() => {
      const vis = (e) => {
        if (!e) return false;
        const s = getComputedStyle(e);
        const r = e.getBoundingClientRect();
        return s.display !== 'none' && s.visibility !== 'hidden' && parseFloat(s.opacity || '1') > 0 && r.width > 0 && r.height > 0;
      };
      const nap = document.querySelector('section#nap');
      const util = document.querySelector('section#utilityStripShell');
      const visiblePanels = [...document.querySelectorAll('section.tab-content-panel')].filter(vis).map((p) => p.id);
      return {
        step2OpenClass: document.body.classList.contains('lh-step2-open'),
        step2NapClass: document.body.classList.contains('lh-step2-nap'),
        napVisible: vis(nap),
        napHeight: nap ? Math.round(nap.getBoundingClientRect().height) : 0,
        visiblePanels,
        utilityVisible: vis(util),
        utilityDisplay: util ? getComputedStyle(util).display : null,
        utilityHeight: util ? Math.round(util.getBoundingClientRect().height) : 0,
      };
    });

    // Also verify clicking #tab-nap directly from tab bar after switching to #tab-locket
    const tabLocket = page.locator('#tab-locket');
    if (await tabLocket.isVisible()) {
      await tabLocket.click();
      await page.waitForTimeout(300);
      const tabNap = page.locator('#tab-nap');
      if (await tabNap.isVisible()) {
        await tabNap.click();
        await page.waitForTimeout(400);
        out.step2NapFromTab = await page.evaluate(() => {
          const vis = (e) => {
            if (!e) return false;
            const s = getComputedStyle(e);
            const r = e.getBoundingClientRect();
            return s.display !== 'none' && s.visibility !== 'hidden' && parseFloat(s.opacity || '1') > 0 && r.width > 0 && r.height > 0;
          };
          const nap = document.querySelector('section#nap');
          const util = document.querySelector('section#utilityStripShell');
          const visiblePanels = [...document.querySelectorAll('section.tab-content-panel')].filter(vis).map((p) => p.id);
          return {
            tested: true,
            step2OpenClass: document.body.classList.contains('lh-step2-open'),
            step2NapClass: document.body.classList.contains('lh-step2-nap'),
            napVisible: vis(nap),
            napHeight: nap ? Math.round(nap.getBoundingClientRect().height) : 0,
            visiblePanels,
            utilityVisible: vis(util),
          };
        });
      }
    }

    // 4. Test Step 3 indicator via #paymentModal
    await page.evaluate(() => {
      const pm = document.getElementById('paymentModal');
      if (pm) {
        pm.hidden = false;
        pm.style.display = 'flex';
        pm.classList.add('active');
        pm.setAttribute('aria-hidden', 'false');
      }
    });
    await page.waitForTimeout(200);
    const step3Opened = await page.evaluate(() => {
      const s2 = document.querySelector('#lhStep2Bar [data-lh-flow-step="2"]');
      const s3 = document.querySelector('#lhStep2Bar [data-lh-flow-step="3"]');
      return {
        step3ActiveClass: document.body.classList.contains('lh-step3-active'),
        step2Done: !!s2?.classList.contains('is-done'),
        step2Current: !!s2?.classList.contains('is-current'),
        step3Current: !!s3?.classList.contains('is-current'),
      };
    });

    await page.evaluate(() => {
      const pm = document.getElementById('paymentModal');
      if (pm) {
        pm.style.display = 'none';
        pm.classList.remove('active');
        pm.setAttribute('aria-hidden', 'true');
      }
    });
    await page.waitForTimeout(200);
    const step3Closed = await page.evaluate(() => {
      const s2 = document.querySelector('#lhStep2Bar [data-lh-flow-step="2"]');
      const s3 = document.querySelector('#lhStep2Bar [data-lh-flow-step="3"]');
      return {
        step3ActiveClass: document.body.classList.contains('lh-step3-active'),
        step2Current: !!s2?.classList.contains('is-current'),
        step3Current: !!s3?.classList.contains('is-current'),
      };
    });
    out.step3Modal = { opened: step3Opened, closed: step3Closed };

    // 5. Click #lhStep2BackBtn ("Đổi dịch vụ")
    const backBtn = page.locator('#lhStep2BackBtn');
    await backBtn.scrollIntoViewIfNeeded();
    await backBtn.click();
    await page.waitForTimeout(500);

    out.backToStep1 = await page.evaluate(() => {
      const vis = (e) => {
        if (!e) return false;
        const s = getComputedStyle(e);
        const r = e.getBoundingClientRect();
        return s.display !== 'none' && s.visibility !== 'hidden' && parseFloat(s.opacity || '1') > 0 && r.width > 0 && r.height > 0;
      };
      const picker = document.getElementById('dthServicePicker');
      const activeTiles = picker
        ? [...new Set(picker.querySelectorAll('.dth-svc-card, [data-service-card-tab], [data-tab-target], [data-tab]'))]
            .filter((el) => el.getAttribute('aria-current') === 'true' || el.classList.contains('lh-tile--active') || el.classList.contains('is-selected'))
            .map((el) => el.getAttribute('data-service-card-tab') || el.textContent.trim().slice(0, 30))
        : [];
      return {
        step2OpenClass: document.body.classList.contains('lh-step2-open'),
        step2NapClass: document.body.classList.contains('lh-step2-nap'),
        step2BarVisible: vis(document.getElementById('lhStep2Bar')),
        napVisible: vis(document.querySelector('section#nap')),
        tabNavVisible: vis(document.querySelector('nav.service-tabs-nav-shell')),
        utilityVisible: vis(document.querySelector('section#utilityStripShell')),
        visiblePanels: [...document.querySelectorAll('section.tab-content-panel')].filter(vis).map((p) => p.id),
        activeTiles,
      };
    });

    // 6. Deep link /?tab=locket in fresh page within same viewport context
    const dlPage = await ctx.newPage();
    dlPage.on('pageerror', (e) => errors.push(`deeplink pageerror: ${String(e)}`));
    dlPage.on('console', (m) => {
      if (m.type() === 'error') errors.push(`deeplink console: ${m.text()}`);
    });
    await dlPage.goto(`${baseUrl}/?tab=locket`, { waitUntil: 'networkidle' });
    await dlPage.waitForTimeout(700);
    out.deepLinkLocket = await dlPage.evaluate(() => {
      const vis = (e) => {
        if (!e) return false;
        const s = getComputedStyle(e);
        const r = e.getBoundingClientRect();
        return s.display !== 'none' && s.visibility !== 'hidden' && parseFloat(s.opacity || '1') > 0 && r.width > 0 && r.height > 0;
      };
      return {
        step2OpenClass: document.body.classList.contains('lh-step2-open'),
        step2NapClass: document.body.classList.contains('lh-step2-nap'),
        step2BarVisible: vis(document.getElementById('lhStep2Bar')),
        tabNavVisible: vis(document.querySelector('nav.service-tabs-nav-shell')),
        panelLocketVisible: vis(document.getElementById('panel-locket')),
        visiblePanels: [...document.querySelectorAll('section.tab-content-panel')].filter(vis).map((p) => p.id),
        napVisible: vis(document.querySelector('section#nap')),
      };
    });
    await dlPage.close();

    out.errors = errors;

    // Evaluate strict pass criteria for this viewport
    const s1 = out.step1;
    const uniformDesktopRows = !isMobile
      ? s1.rowSummary.length === 2 &&
        Math.abs(s1.rowSummary[0].maxH - s1.rowSummary[1].maxH) <= 4 &&
        s1.tileHeightSpread <= 4
      : s1.tileHeightSpread <= 12;

    const s1Pass =
      s1.step2OpenClass === false &&
      !s1.step2Bar.visible &&
      !s1.nap.visible &&
      !s1.tabNav.visible &&
      !s1.utility.visible &&
      s1.visiblePanels.length === 0 &&
      s1.activePickerTiles.length === 0 &&
      s1.tileCount === 6 &&
      uniformDesktopRows &&
      s1.overflowX <= 0 &&
      (!isMobile || s1.smallTargets === 0) &&
      !s1.featuredScrollCheck.tabNavVisibleOnScroll &&
      !s1.featuredScrollCheck.anyStickyTabOverlap &&
      !s1.featuredScrollCheck.tabNavVisibleAtBottom;

    const s2L = out.step2Locket;
    const onlyLocketHighlighted =
      s2L.locketTileAriaCurrent === 'true' &&
      s2L.locketTileActiveCls === true &&
      Array.isArray(s2L.activeTilesNow) &&
      s2L.activeTilesNow.filter((t) => t.tab !== 'locket' && (t.ariaCurrent === 'true' || t.lhActive || t.selected)).length === 0;
    const s2LPass =
      s2L.step2OpenClass === true &&
      s2L.step2NapClass === false &&
      s2L.step2BarVisible &&
      s2L.step1Done &&
      s2L.step2Current &&
      !s2L.step3Current &&
      s2L.backBtnVisible &&
      s2L.backBtnH >= 44 &&
      s2L.tabNavVisible &&
      s2L.panelLocketVisible &&
      s2L.visiblePanels.length === 1 &&
      s2L.visiblePanels[0] === 'panel-locket' &&
      !s2L.napVisible &&
      onlyLocketHighlighted;

    const s2N = out.step2Nap;
    const s2NPass =
      s2N.step2OpenClass === true &&
      s2N.step2NapClass === true &&
      s2N.napVisible &&
      s2N.napHeight > 0 &&
      s2N.visiblePanels.length === 0 &&
      !s2N.utilityVisible;

    const s2NTabPass = !out.step2NapFromTab.tested
      ? true
      : out.step2NapFromTab.step2OpenClass &&
        out.step2NapFromTab.step2NapClass &&
        out.step2NapFromTab.napVisible &&
        out.step2NapFromTab.visiblePanels.length === 0 &&
        !out.step2NapFromTab.utilityVisible;

    const s3Pass =
      out.step3Modal.opened.step3ActiveClass === true &&
      out.step3Modal.opened.step3Current === true &&
      out.step3Modal.closed.step3ActiveClass === false &&
      out.step3Modal.closed.step3Current === false;

    const backPass =
      out.backToStep1.step2OpenClass === false &&
      !out.backToStep1.step2BarVisible &&
      !out.backToStep1.napVisible &&
      !out.backToStep1.tabNavVisible &&
      !out.backToStep1.utilityVisible &&
      out.backToStep1.visiblePanels.length === 0 &&
      out.backToStep1.activeTiles.length === 0;

    const dlPass =
      out.deepLinkLocket.step2OpenClass === true &&
      out.deepLinkLocket.step2NapClass === false &&
      out.deepLinkLocket.panelLocketVisible &&
      out.deepLinkLocket.visiblePanels.length === 1 &&
      out.deepLinkLocket.visiblePanels[0] === 'panel-locket' &&
      !out.deepLinkLocket.napVisible;

    out.subchecks = { s1Pass, s2LPass, s2NPass, s2NTabPass, s3Pass, backPass, dlPass, zeroErrors: errors.length === 0 };
    out.pass = s1Pass && s2LPass && s2NPass && s2NTabPass && s3Pass && backPass && dlPass && errors.length === 0;
  } finally {
    await ctx.close();
  }
  return out;
}

async function runCheck2PrivacyPurge() {
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 } });
  const page = await ctx.newPage();
  const errors = [];
  const logoutCalls = [];

  page.on('pageerror', (e) => errors.push(`pageerror: ${String(e)}`));
  page.on('console', (m) => {
    if (m.type() === 'error') errors.push(`console: ${m.text()}`);
  });
  page.on('response', (res) => {
    if (res.url().includes('/api/auth/logout')) {
      logoutCalls.push({
        method: res.request().method(),
        url: res.url(),
        status: res.status(),
      });
    }
  });

  const out = {
    seeded: {},
    secToolsAutoOpen: false,
    immediateAfterPurge: {},
    reloadPrivacy: {},
    returnHomeWait1500: {},
    reloadHomeWait1000: {},
    secondPurgeClick: {},
    logoutCalls,
    errors,
    pass: false,
  };

  try {
    // 1. Seed realistic data on /
    await page.goto(`${baseUrl}/`, { waitUntil: 'networkidle' });
    await page.waitForTimeout(600);

    out.seeded = await page.evaluate(() => {
      const lsData = {
        dth_last_zalo: '0912345678',
        dth_customer_zalo: '0912345678',
        dth_recent_orders: JSON.stringify([{ code: 'LK998877', service: 'locket', ts: Date.now() }]),
        dth_cart: JSON.stringify([{ id: 'locket_vip', qty: 1 }]),
        dth_smart_targets_v1: JSON.stringify({ locket: ['testuser'] }),
        dth_privacy_consent_v1: JSON.stringify({ accepted: true, ts: Date.now() }),
        dth_vid: 'vid_seed_001',
        dth_sid: 'sid_seed_002',
        'dth:theme': 'dark',
        dth_theme: 'dark',
        dth_announce_ban_ts: String(Date.now()),
      };
      for (const [k, v] of Object.entries(lsData)) localStorage.setItem(k, v);
      sessionStorage.setItem('dth_test_s', 'session_val_1');
      sessionStorage.setItem('dth_visit_sent_session', '1');
      document.cookie = 'dth_test_cookie=123; path=/';
      return {
        lsLen: localStorage.length,
        lsKeys: Object.keys(localStorage).sort(),
        ssLen: sessionStorage.length,
        ssKeys: Object.keys(sessionStorage).sort(),
        hasTestCookie: document.cookie.includes('dth_test_cookie='),
      };
    });

    // 2. Navigate to /privacy#sec-tools
    await page.goto(`${baseUrl}/privacy#sec-tools`, { waitUntil: 'networkidle' });
    await page.waitForTimeout(500);

    out.secToolsAutoOpen = await page.evaluate(() => {
      const el = document.getElementById('sec-tools');
      return !!(el && el.open === true);
    });

    // 3. Click #btnClearLocalPrivacyData
    const btn = page.locator('#btnClearLocalPrivacyData');
    await btn.scrollIntoViewIfNeeded();
    await btn.click();
    await page.waitForTimeout(1000);

    out.immediateAfterPurge = await page.evaluate(() => {
      const st = document.getElementById('clearLocalPrivacyStatus');
      const btnEl = document.getElementById('btnClearLocalPrivacyData');
      const s = st ? getComputedStyle(st) : null;
      const r = st ? st.getBoundingClientRect() : { height: 0 };
      return {
        lsLen: localStorage.length,
        lsKeys: Object.keys(localStorage).sort(),
        ssLen: sessionStorage.length,
        ssKeys: Object.keys(sessionStorage).sort(),
        cookieStr: document.cookie,
        hasTestCookie: document.cookie.includes('dth_test_cookie='),
        btnDisabled: !!btnEl?.disabled,
        statusHiddenAttr: st ? st.hidden : null,
        statusVisible: !!(st && !st.hidden && s.display !== 'none' && r.height > 0),
        statusText: st ? st.textContent.replace(/\s+/g, ' ').trim() : '',
      };
    });
    // Wait up to 3s more if still disabled/pending to detect hang vs slow resolution
    if (!out.immediateAfterPurge.statusVisible) {
      await page.waitForTimeout(3000);
      out.afterExtra3sWait = await page.evaluate(async () => {
        const st = document.getElementById('clearLocalPrivacyStatus');
        const btnEl = document.getElementById('btnClearLocalPrivacyData');
        let swState = null;
        try {
          const p = navigator.serviceWorker?.getRegistrations?.();
          const r = await Promise.race([p, new Promise((res) => setTimeout(() => res('SW_TIMEOUT_500MS'), 500))]);
          swState = Array.isArray(r) ? `regs=${r.length}` : String(r);
        } catch (e) { swState = String(e); }
        return {
          btnDisabled: !!btnEl?.disabled,
          statusHiddenAttr: st ? st.hidden : null,
          statusText: st ? st.textContent.replace(/\s+/g, ' ').trim() : '',
          swState,
        };
      });
    }
    const ctxCookies = await ctx.cookies();
    out.immediateAfterPurge.ctxTestCookieGone = !ctxCookies.some((c) => c.name === 'dth_test_cookie');

    // 4. Reload /privacy
    await page.reload({ waitUntil: 'networkidle' });
    await page.waitForTimeout(800);
    out.reloadPrivacy = await page.evaluate(() => ({
      lsLen: localStorage.length,
      lsKeys: Object.keys(localStorage).sort(),
      ssLen: sessionStorage.length,
      ssKeys: Object.keys(sessionStorage).sort(),
    }));

    // 5. Navigate back to / and wait 1500ms
    await page.goto(`${baseUrl}/`, { waitUntil: 'networkidle' });
    await page.waitForTimeout(1500);
    out.returnHomeWait1500 = await page.evaluate(() => ({
      lsLen: localStorage.length,
      lsKeys: Object.keys(localStorage).sort(),
      ssLen: sessionStorage.length,
      ssKeys: Object.keys(sessionStorage).sort(),
    }));

    // 6. Reload / and wait 1000ms
    await page.reload({ waitUntil: 'networkidle' });
    await page.waitForTimeout(1000);
    out.reloadHomeWait1000 = await page.evaluate(() => ({
      lsLen: localStorage.length,
      lsKeys: Object.keys(localStorage).sort(),
      ssLen: sessionStorage.length,
      ssKeys: Object.keys(sessionStorage).sort(),
    }));

    // 7. Navigate back to /privacy#sec-tools and click purge a 2nd time
    await page.goto(`${baseUrl}/privacy#sec-tools`, { waitUntil: 'networkidle' });
    await page.waitForTimeout(500);
    out.beforeSecondPurge = await page.evaluate(async () => {
      let cacheKeys = [];
      try { if (window.caches?.keys) cacheKeys = await window.caches.keys(); } catch (_) {}
      let idbNames = [];
      try { if (indexedDB?.databases) idbNames = (await indexedDB.databases()).map((d) => d?.name); } catch (_) {}
      return {
        lsLen: localStorage.length,
        lsKeys: Object.keys(localStorage).sort(),
        ssLen: sessionStorage.length,
        ssKeys: Object.keys(sessionStorage).sort(),
        cookieStr: document.cookie,
        cacheKeys,
        idbNames,
      };
    });
    const btn2 = page.locator('#btnClearLocalPrivacyData');
    await btn2.scrollIntoViewIfNeeded();
    await btn2.click();
    await page.waitForTimeout(800);

    out.secondPurgeClick = await page.evaluate(() => {
      const st = document.getElementById('clearLocalPrivacyStatus');
      const s = st ? getComputedStyle(st) : null;
      const r = st ? st.getBoundingClientRect() : { height: 0 };
      const text = st ? st.textContent.replace(/\s+/g, ' ').trim() : '';
      return {
        lsLen: localStorage.length,
        lsKeys: Object.keys(localStorage).sort(),
        ssLen: sessionStorage.length,
        ssKeys: Object.keys(sessionStorage).sort(),
        statusVisible: !!(st && !st.hidden && s.display !== 'none' && r.height > 0),
        statusText: text,
        reportsZero: /không còn|0\s*(mục|dữ liệu|khóa|key)/i.test(text),
      };
    });

    const hasPostLogout200 = logoutCalls.some((c) => c.method === 'POST' && c.status === 200);
    out.subchecks = {
      secToolsAutoOpen: out.secToolsAutoOpen,
      immediateLsZero: out.immediateAfterPurge.lsLen === 0,
      immediateSsZero: out.immediateAfterPurge.ssLen === 0,
      cookieGone: !out.immediateAfterPurge.hasTestCookie && out.immediateAfterPurge.ctxTestCookieGone,
      postLogout200: hasPostLogout200,
      statusVisible: out.immediateAfterPurge.statusVisible && out.immediateAfterPurge.statusText.length > 0,
      reloadPrivacyClean: out.reloadPrivacy.lsLen === 0 && out.reloadPrivacy.ssLen === 0,
      homeWait1500Clean: out.returnHomeWait1500.lsLen === 0 && out.returnHomeWait1500.ssLen === 0,
      homeReload1000Clean: out.reloadHomeWait1000.lsLen === 0 && out.reloadHomeWait1000.ssLen === 0,
      secondClickZero: out.secondPurgeClick.lsLen === 0 && out.secondPurgeClick.ssLen === 0 && out.secondPurgeClick.reportsZero,
      zeroErrors: errors.length === 0,
    };
    out.pass = Object.values(out.subchecks).every(Boolean);
  } finally {
    await ctx.close();
  }
  return out;
}

async function runCheck3Footer() {
  const routes = ['/', '/privacy'];
  const viewports = [
    { w: 1440, h: 900, isMobile: false, maxFooterH: 280 },
    { w: 375, h: 812, isMobile: true, maxFooterH: 340 },
  ];

  const out = { cases: {}, screenshot: null, pass: false };
  const targetLinks = [
    'Tên Kí Tự Liên Quân',
    'Dịch vụ Mạng Xã Hội',
    'Chính sách Quyền riêng tư',
  ];

  for (const vp of viewports) {
    for (const route of routes) {
      const caseKey = `${vp.w}x${vp.h}:${route}`;
      const ctx = await browser.newContext({
        viewport: { width: vp.w, height: vp.h },
        isMobile: vp.isMobile,
        hasTouch: vp.isMobile,
      });
      const page = await ctx.newPage();
      const errors = [];
      page.on('pageerror', (e) => errors.push(`pageerror: ${String(e)}`));
      page.on('console', (m) => {
        if (m.type() === 'error') errors.push(`console: ${m.text()}`);
      });

      const cRes = {
        route,
        viewport: `${vp.w}x${vp.h}`,
        footerHeight: 0,
        maxAllowedHeight: vp.maxFooterH,
        heightPass: false,
        columnsVerticalCheck: null,
        hovers: {},
        errors,
        pass: false,
      };

      try {
        await page.goto(`${baseUrl}${route}`, { waitUntil: 'networkidle' });
        await page.waitForTimeout(600);

        const footer = page.locator('footer.site-footer');
        await footer.scrollIntoViewIfNeeded();
        await page.waitForTimeout(300);

        const footerMetrics = await page.evaluate(() => {
          const f = document.querySelector('footer.site-footer');
          if (!f) return null;
          const fr = f.getBoundingClientRect();
          const cols = [...f.querySelectorAll('.ct-footer-col')].map((col, idx) => {
            const title = col.querySelector('summary')?.textContent?.replace(/\s+/g, ' ').trim() || `col-${idx}`;
            const links = [...col.querySelectorAll('.ct-footer-link-list a')].map((a) => {
              const r = a.getBoundingClientRect();
              return {
                text: a.textContent.replace(/\s+/g, ' ').trim(),
                top: Math.round(r.top),
                left: Math.round(r.left),
                w: Math.round(r.width),
                h: Math.round(r.height),
              };
            });
            const sideBySidePairs = [];
            for (let i = 0; i < links.length; i++) {
              for (let j = i + 1; j < links.length; j++) {
                if (links[i].h > 0 && links[j].h > 0 && Math.abs(links[i].top - links[j].top) < 6) {
                  sideBySidePairs.push([links[i].text, links[j].text]);
                }
              }
            }
            return { title, open: col.open, linkCount: links.length, sideBySidePairs };
          });
          return {
            height: Math.round(fr.height),
            width: Math.round(fr.width),
            bg: getComputedStyle(f).backgroundColor,
            cols,
          };
        });

        cRes.footerHeight = footerMetrics ? footerMetrics.height : 0;
        cRes.footerBg = footerMetrics ? footerMetrics.bg : null;
        cRes.heightPass = cRes.footerHeight > 0 && cRes.footerHeight <= vp.maxFooterH;
        cRes.columnsVerticalCheck = footerMetrics
          ? {
              colCount: footerMetrics.cols.length,
              cols: footerMetrics.cols,
              anySideBySide: footerMetrics.cols.some((c) => c.sideBySidePairs.length > 0),
            }
          : null;

        if (!vp.isMobile) {
          // Test hover on all 3 target links
          for (const label of targetLinks) {
            const linkLoc = footer.locator('a', { hasText: label }).first();
            await linkLoc.scrollIntoViewIfNeeded();
            await linkLoc.hover();
            await page.waitForTimeout(250);

            const styles = await linkLoc.evaluate((el) => {
              const s = getComputedStyle(el);
              return {
                text: el.textContent.replace(/\s+/g, ' ').trim(),
                backgroundColor: s.backgroundColor,
                color: s.color,
                textDecorationLine: s.textDecorationLine,
                textDecoration: s.textDecoration,
                outlineColor: s.outlineColor,
              };
            });

            const bgOk = isCleanDarkHoverBg(styles.backgroundColor);
            const colorOk = styles.color === 'rgb(255, 255, 255)';
            const underlineOk = String(styles.textDecorationLine || '').includes('underline');
            cRes.hovers[label] = {
              ...styles,
              bgOk,
              colorOk,
              underlineOk,
              pass: bgOk && colorOk && underlineOk,
            };
          }

          // Re-hover "Tên Kí Tự Liên Quân" on / 1440x900 and capture closeup screenshot of footer
          if (route === '/') {
            const heroHoverLink = footer.locator('a', { hasText: 'Tên Kí Tự Liên Quân' }).first();
            await page.evaluate(() => window.scrollTo(0, document.documentElement.scrollHeight));
            await page.waitForTimeout(200);
            await heroHoverLink.hover();
            await page.waitForTimeout(300);

            const fBox = await footer.boundingBox();
            const shotPath = 'tools/shot-footer-hover-1440.png';
            if (fBox) {
              const vpInfo = await page.evaluate(() => ({
                vw: window.innerWidth,
                vh: window.innerHeight,
              }));
              const relX = Math.max(0, Math.floor(fBox.x));
              const relY = Math.max(0, Math.floor(fBox.y));
              const clipW = Math.min(vpInfo.vw - relX, Math.ceil(fBox.width));
              const clipH = Math.min(vpInfo.vh - relY, Math.ceil(fBox.height));
              await page.screenshot({
                path: shotPath,
                clip: { x: relX, y: relY, width: clipW, height: clipH },
              });
            } else {
              await footer.screenshot({ path: shotPath });
            }
            out.screenshot = shotPath;
          }
        }

        const hoversPass = vp.isMobile ? true : Object.values(cRes.hovers).every((h) => h.pass);
        const verticalPass = vp.isMobile ? true : !cRes.columnsVerticalCheck?.anySideBySide;
        cRes.pass = cRes.heightPass && hoversPass && verticalPass && errors.length === 0;
      } finally {
        await ctx.close();
      }
      out.cases[caseKey] = cRes;
    }
  }

  out.pass = Object.values(out.cases).every((c) => c.pass);
  return out;
}

const onlyArg = process.argv.find((a) => a.startsWith('--only='))?.split('=')[1] || '';
try {
  if (!onlyArg || onlyArg === 'check1') {
    report.check1['375x812'] = await runCheck1ForViewport(375, 812, true);
    report.check1['1440x900'] = await runCheck1ForViewport(1440, 900, false);
    report.check1.pass = report.check1['375x812'].pass && report.check1['1440x900'].pass;
  }

  if (!onlyArg || onlyArg === 'check2') {
    report.check2 = await runCheck2PrivacyPurge();
  }
  if (!onlyArg || onlyArg === 'check3') {
    report.check3 = await runCheck3Footer();
  }

  report.allPassed = (!onlyArg ? (report.check1.pass && report.check2.pass && report.check3.pass) : Boolean(report[onlyArg]?.pass));
  console.log(JSON.stringify(report, null, 2));
} finally {
  await browser.close();
}

if (!report.allPassed) {
  process.exitCode = 1;
}
