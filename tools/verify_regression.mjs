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

const url = process.argv[2] || 'http://127.0.0.1:5000/';
const base = new URL(url).origin;

const APPENDIX_A_IDS = [
  'main-content', 'popupAnnouncementModal', 'announcementModalContent', 'dthTrustBar',
  'dthServicePicker', 'nap', 'dthTopupWizard', 'btnTopupNext1', 'btnTopupBack2',
  'btnTopupNext2', 'btnTopupBack3', 'btnTopupConfirmSubmit', 'topupResultBox',
  'tra-cuu', 'khac', 'mainServiceNav', 'tab-locket', 'tab-mxh', 'tab-premium',
  'tab-top', 'tab-vip', 'tab-giftcode', 'tab-tools', 'tab-guide',
  'utilityStripShell', 'dthBundlesShowcaseMount', 'pasteAutoSwitchBar',
  'panel-locket', 'panel-mxh', 'panel-premium', 'panel-top', 'panel-vip',
  'panel-lookup', 'panel-giftcode', 'panel-tools', 'panel-guide',
  'lookupRecentOrders', 'mobileBottomSheet', 'mobileBottomSheetBackdrop',
  'btnCloseMobileBottomSheet', 'mobileBottomSheetBody', 'mobileBottomSheetTitle',
  'dthMobileStickyBar', 'mobileBottomNav', 'dthSideDrawer', 'dthSideDrawerBackdrop',
  'dthMenuToggleBtn', 'liveTickerToast', 'heroPrimaryCta', 'btnHeaderLookup',
  'headerCartBtn', 'headerNotifWrap', 'headerNotifBtn', 'headerNotifDropdown',
  'btnHeaderLogin', 'btnThemeToggle', 'btnNotifEnablePush', 'btnNotifMarkRead',
  'btnNotifCloseSheet', 'headerNotifChips', 'headerNotifList', 'paymentModal',
  'modalExistingCustomerLocket', 'inAppBrowserWarning', 'btnCloseInAppBanner',
  'drawer-tab-locket', 'drawer-tab-mxh', 'drawer-tab-premium',
  'btnLbPeriodMonth', 'btnLbPeriodAll', 'lhAnnounceBanner'
];

function parseRgb(str) {
  const m = String(str || '').match(/rgba?\(\s*([\d.]+)\s*,\s*([\d.]+)\s*,\s*([\d.]+)/i);
  if (!m) return null;
  return [Number(m[1]), Number(m[2]), Number(m[3])];
}
function relLum([r, g, b]) {
  const f = (c) => {
    const s = c / 255;
    return s <= 0.03928 ? s / 12.92 : Math.pow((s + 0.055) / 1.055, 2.4);
  };
  return 0.2126 * f(r) + 0.7152 * f(g) + 0.722 * f(b);
}
function contrastRatio(c1, c2) {
  const a = parseRgb(c1), b = parseRgb(c2);
  if (!a || !b) return null;
  const l1 = relLum(a), l2 = relLum(b);
  return Number(((Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05)).toFixed(2));
}

const chromium = await loadChromium();
const browser = await chromium.launch();
const report = { results: {}, metrics: {}, consoleErrors: {} };
const rec = (id, pass, detail) => {
  report.results[id] = { pass: Boolean(pass), detail };
};

try {
  // === MOBILE 375x812 ===
  const ctxMob = await browser.newContext({ viewport: { width: 375, height: 812 }, isMobile: true, hasTouch: true });
  const p = await ctxMob.newPage();
  const mobErrs = [];
  let ignoreSynthetic404 = false;
  p.on('pageerror', (e) => mobErrs.push('pageerror: ' + String(e)));
  p.on('console', (m) => {
    if (m.type() === 'error') {
      const txt = m.text();
      if (ignoreSynthetic404 && txt.includes('404')) return;
      mobErrs.push('console: ' + txt);
    }
  });

  // Intercept destructive external/order-creation POSTs just in case (never create real paid orders)
  await p.route('**/api/**/create*', (route) => route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ success: false, message: 'QA dry-run intercepted' }) }));

  await p.goto(url, { waitUntil: 'networkidle' });
  await p.waitForTimeout(800);

  // Baseline 375 DOM/layout/F16/F18/F22/F23 snapshot
  const m375 = await p.evaluate((ids) => {
    const vis = (e) => {
      if (!e) return false;
      const s = getComputedStyle(e), r = e.getBoundingClientRect();
      return s.display !== 'none' && s.visibility !== 'hidden' && parseFloat(s.opacity || '1') > 0 && r.width > 0 && r.height > 0;
    };
    const H = (e) => (e ? Math.round(e.getBoundingClientRect().height) : null);
    const Y = (e) => (e ? Math.round(e.getBoundingClientRect().top + scrollY) : null);
    const el = (id) => document.getElementById(id);

    const missingIds = ids.filter((id) => !el(id));
    const dupIds = [];
    const seen = new Set();
    document.querySelectorAll('[id]').forEach((n) => {
      if (seen.has(n.id)) dupIds.push(n.id);
      seen.add(n.id);
    });

    const headerEl = document.querySelector('header.site-header');
    const heroEl = document.querySelector('.dth-ux-hero');
    const heroAside = document.querySelector('.dth-ux-hero-aside');
    const bannerEl = el('lhAnnounceBanner');
    const modalEl = el('popupAnnouncementModal');
    const trustEl = el('dthTrustBar');
    const pickerEl = el('dthServicePicker');
    const napEl = el('nap');
    const tabShell = document.querySelector('.service-tabs-nav-shell');
    const utilEl = el('utilityStripShell');
    const groupsEl = document.querySelector('.dth-service-groups');
    const stepsEl = document.querySelector('#headingHowToOrder')?.closest('section');
    const toolsEl = document.querySelector('#headingFeaturedTools')?.closest('section');
    const footerEl = document.querySelector('footer.site-footer');
    const stickyBar = el('dthMobileStickyBar');

    const mainChildren = [...document.querySelectorAll('main#main-content > *')].map((n) => ({
      id: n.id || '',
      cls: String(n.className || '').slice(0, 40),
      y: Y(n),
      h: H(n),
      vis: vis(n),
      textLen: (n.textContent || '').trim().length,
      pos: getComputedStyle(n).position,
    }));
    const emptyDeadBlocks = mainChildren.filter((c) => c.vis && c.pos !== 'fixed' && c.h > 24 && c.textLen === 0);

    const smallFontInputs = [...document.querySelectorAll('input, select, textarea')]
      .filter((e) => vis(e) && !['checkbox', 'radio', 'range', 'hidden'].includes(e.type))
      .map((e) => ({ id: e.id, type: e.type, fs: parseFloat(getComputedStyle(e).fontSize) }))
      .filter((x) => x.fs < 16);

    const clickables = [...document.querySelectorAll('a,button,input,select,textarea,[role="button"]')].filter(vis);
    const strictSmallTargets = clickables.filter((e) => {
      const r = e.getBoundingClientRect();
      return r.width < 44 || r.height < 44;
    }).map((e) => ({
      tag: e.tagName,
      id: e.id || '',
      cls: String(e.className || '').slice(0, 40),
      w: Number(e.getBoundingClientRect().width.toFixed(1)),
      h: Number(e.getBoundingClientRect().height.toFixed(1)),
    }));

    const tabs = [...document.querySelectorAll('#mainServiceNav [role="tab"]')].map((e) => ({
      id: e.id,
      h: Math.round(e.getBoundingClientRect().height),
      y: Y(e),
      selected: e.getAttribute('aria-selected'),
    }));

    // Instant scroll to bottom to check sticky bar vs footer overlap
    window.scrollTo({ top: document.documentElement.scrollHeight, behavior: 'instant' });
    const footerRectBot = footerEl ? footerEl.getBoundingClientRect() : null;
    const stickyRectBot = stickyBar && vis(stickyBar) ? stickyBar.getBoundingClientRect() : null;
    window.scrollTo({ top: 0, behavior: 'instant' });

    const stickyBtns = stickyBar ? [...stickyBar.querySelectorAll('a,button')].filter(vis).map((b) => ({
      text: (b.textContent || '').trim().slice(0, 15),
      w: Math.round(b.getBoundingClientRect().width),
      h: Math.round(b.getBoundingClientRect().height),
    })) : [];

    const footerBg = footerEl ? getComputedStyle(footerEl).backgroundColor : null;
    const footerTextEl = footerEl ? (footerEl.querySelector('.footer-desc, .site-legal-meta, .footer-bottom') || footerEl) : null;
    const footerLinkEl = footerEl ? footerEl.querySelector('a') : null;

    const hotlikeGapDiag = (() => {
      const ph = el('panel-hotlike');
      if (!ph) return null;
      const phR = ph.getBoundingClientRect();
      const children = [...ph.querySelectorAll(':scope > *, :scope .order-grid > *')].filter(vis).map((c) => ({
        cls: String(c.className).slice(0, 35),
        top: Math.round(c.getBoundingClientRect().top - phR.top),
        bottom: Math.round(c.getBoundingClientRect().bottom - phR.top),
        h: Math.round(c.getBoundingClientRect().height),
        padB: getComputedStyle(c).paddingBottom,
        marB: getComputedStyle(c).marginBottom,
      }));
      return { phH: Math.round(phR.height), phPadB: getComputedStyle(ph).paddingBottom, children };
    })();

    return {
      docH: document.documentElement.scrollHeight,
      overflowX: document.documentElement.scrollWidth - innerWidth,
      hotlikeGapDiag,
      missingIds,
      dupIds,
      hasLbShellClass: Boolean(document.querySelector('.lb-shell')),
      banner: { exists: Boolean(bannerEl), vis: vis(bannerEl), h: H(bannerEl) },
      modalVisibleOnLoad: vis(modalEl),
      visiblePanels: [...document.querySelectorAll('[role="tabpanel"]')].filter(vis).map((n) => n.id),
      header: {
        h: H(headerEl),
        lookupVis: vis(el('btnHeaderLookup')),
        themeVis: vis(el('btnThemeToggle')),
        notifVis: vis(el('headerNotifWrap')),
        loginVis: vis(el('btnHeaderLogin')),
        cartVis: vis(el('headerCartBtn')),
        menuVis: vis(el('dthMenuToggleBtn')),
      },
      heights: {
        header: H(headerEl),
        hero: H(heroEl),
        heroAside: H(heroAside),
        trust: H(trustEl),
        picker: H(pickerEl),
        nap: H(napEl),
        tabnav: H(tabShell),
        utility: H(utilEl),
        panelHotlike: H(el('panel-hotlike')),
        groups: H(groupsEl),
        steps: H(stepsEl),
        tools: H(toolsEl),
        footer: H(footerEl),
        stickyBar: H(stickyBar),
      },
      tabs,
      smallFontInputs,
      strictSmallTargetsCount: strictSmallTargets.length,
      strictSmallTargets: strictSmallTargets.slice(0, 12),
      emptyDeadBlocks,
      stickyBarCheck: {
        count: stickyBtns.length,
        allGe44: stickyBtns.length === 5 && stickyBtns.every((b) => b.w >= 44 && b.h >= 44),
        footerBottomAtEnd: footerRectBot ? Math.round(footerRectBot.bottom) : null,
        stickyTop: stickyRectBot ? Math.round(stickyRectBot.top) : null,
        footerCovered: Boolean(footerRectBot && stickyRectBot && footerRectBot.bottom > stickyRectBot.top + 2),
      },
      footerStyle: {
        h: H(footerEl),
        bg: footerBg,
        textColor: footerTextEl ? getComputedStyle(footerTextEl).color : null,
        linkColor: footerLinkEl ? getComputedStyle(footerLinkEl).color : null,
        openDetailsCount: footerEl ? footerEl.querySelectorAll('details[open]').length : 0,
      },
      scrollMargins: ['dthServicePicker', 'nap', 'khac', 'panel-locket', 'panel-hotlike'].map((id) => ({
        id,
        smt: el(id) ? getComputedStyle(el(id)).scrollMarginTop : null,
      })),
    };
  }, APPENDIX_A_IDS);
  report.metrics.m375 = m375;

  // --- F1: Announcement banner + modal open ABOVE sticky bar + close + Esc + 24h persist ---
  try {
    await p.click('[data-lh-open-announce]', { timeout: 3000 });
    await p.waitForTimeout(200);
    const openDiag = await p.evaluate(() => {
      const m = document.getElementById('popupAnnouncementModal');
      const btn = m?.querySelector('.btn-announcement-close');
      const r = btn?.getBoundingClientRect();
      const topEl = r ? document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2) : null;
      return {
        opened: m ? getComputedStyle(m).display !== 'none' : false,
        modalZ: m ? getComputedStyle(m).zIndex : null,
        mainZ: getComputedStyle(document.getElementById('main-content')).zIndex,
        topElOnBtn: topEl ? (topEl.closest('#popupAnnouncementModal') ? 'INSIDE_MODAL' : (topEl.tagName + '#' + topEl.id)) : null,
      };
    });
    let closeBtnErr = null;
    try {
      await p.click('#popupAnnouncementModal .btn-announcement-close', { timeout: 3000 });
    } catch (e) {
      closeBtnErr = String(e.message || e).split('\n')[0];
      await p.evaluate(() => { window.closePopupAnnouncement?.(); });
    }
    await p.waitForTimeout(200);
    const closedAfterBtn = await p.evaluate(() => getComputedStyle(document.getElementById('popupAnnouncementModal')).display === 'none');
    await p.click('[data-lh-open-announce]', { timeout: 2500 });
    await p.waitForTimeout(150);
    await p.keyboard.press('Escape');
    await p.waitForTimeout(150);
    const closedAfterEsc = await p.evaluate(() => getComputedStyle(document.getElementById('popupAnnouncementModal')).display === 'none');
    await p.click('[data-lh-close-announce]', { timeout: 2500 });
    await p.waitForTimeout(150);
    const dismissed = await p.evaluate(() => ({
      hidden: document.getElementById('lhAnnounceBanner')?.hidden,
      ts: localStorage.getItem('dth_announce_ban_ts'),
    }));
    await p.reload({ waitUntil: 'networkidle' });
    await p.waitForTimeout(400);
    const afterReload = await p.evaluate(() => ({
      bannerHidden: document.getElementById('lhAnnounceBanner')?.hidden,
      modalHidden: getComputedStyle(document.getElementById('popupAnnouncementModal')).display === 'none',
    }));
    await p.evaluate(() => { localStorage.removeItem('dth_announce_ban_ts'); });
    rec('F1', !m375.modalVisibleOnLoad && m375.banner.vis && m375.banner.h <= 48 && openDiag.opened && openDiag.topElOnBtn === 'INSIDE_MODAL' && !closeBtnErr && closedAfterBtn && closedAfterEsc && dismissed.hidden && Boolean(dismissed.ts) && afterReload.bannerHidden && afterReload.modalHidden, { bannerH: m375.banner.h, openDiag, closeBtnErr, closedAfterBtn, closedAfterEsc, dismissed, afterReload });
  } catch (e) {
    rec('F1', false, { err: String(e).split('\n')[0] });
  }

  // --- F2: Tab switch (#tab-locket / #tab-mxh / premium note) -> strictly 1 tabpanel visible + aria-selected ---
  await p.click('#tab-locket', { timeout: 3000 });
  await p.waitForTimeout(250);
  const f2Locket = await p.evaluate(() => {
    const vis = (e) => e && getComputedStyle(e).display !== 'none' && e.getBoundingClientRect().height > 0;
    return {
      panelLocketH: Math.round(document.getElementById('panel-locket')?.getBoundingClientRect().height || 0),
      docHWithLocket: document.documentElement.scrollHeight,
      visPanels: [...document.querySelectorAll('[role="tabpanel"]')].filter(vis).map((e) => e.id),
      selLocket: document.getElementById('tab-locket')?.getAttribute('aria-selected'),
      selHotlike: document.getElementById('tab-hotlike')?.getAttribute('aria-selected'),
      locketSmallInputs: [...(document.getElementById('panel-locket')?.querySelectorAll('input,select,textarea') || [])]
        .filter((e) => vis(e) && !['checkbox', 'radio', 'range', 'hidden'].includes(e.type))
        .filter((e) => parseFloat(getComputedStyle(e).fontSize) < 16).map((e) => e.id),
      locketSmallTargets: [...(document.getElementById('panel-locket')?.querySelectorAll('a,button,input,select,textarea,[role="button"]') || [])]
        .filter(vis).filter((e) => { const r = e.getBoundingClientRect(); return r.width < 44 || r.height < 44; }).length,
    };
  });
  report.metrics.m375Locket = f2Locket;

  await p.click('#tab-mxh', { timeout: 3000 });
  await p.waitForTimeout(250);
  const f2Mxh = await p.evaluate(() => {
    const vis = (e) => e && getComputedStyle(e).display !== 'none' && e.getBoundingClientRect().height > 0;
    return {
      panelMxhH: Math.round(document.getElementById('panel-mxh')?.getBoundingClientRect().height || 0),
      visPanels: [...document.querySelectorAll('[role="tabpanel"]')].filter(vis).map((e) => e.id),
      selMxh: document.getElementById('tab-mxh')?.getAttribute('aria-selected'),
      selLocket: document.getElementById('tab-locket')?.getAttribute('aria-selected'),
      hasTabPremium: Boolean(document.getElementById('tab-premium')),
      hasPremMaint: Boolean(document.getElementById('panel-premium-maintenance')),
    };
  });
  rec('F2', f2Locket.visPanels.length === 1 && f2Locket.visPanels[0] === 'panel-locket' && f2Locket.selLocket === 'true' && f2Locket.selHotlike === 'false' && f2Mxh.visPanels.length === 1 && f2Mxh.visPanels[0] === 'panel-mxh' && f2Mxh.selMxh === 'true' && f2Mxh.selLocket === 'false', { f2Locket, f2Mxh });

  // --- F3: Drawer sub-tabs (#tab-top, #tab-vip, #tab-giftcode, #tab-tools, #tab-guide) ---
  const f3Results = {};
  for (const sub of ['top', 'vip', 'giftcode', 'tools', 'guide']) {
    try {
      await p.click('#dthMenuToggleBtn', { timeout: 2500 });
      await p.waitForTimeout(200);
      await p.click('#tab-' + sub, { timeout: 2500 });
      await p.waitForTimeout(250);
      f3Results[sub] = await p.evaluate((k) => {
        const pnl = document.getElementById('panel-' + k);
        const drw = document.getElementById('dthSideDrawer');
        return {
          panelVis: Boolean(pnl && getComputedStyle(pnl).display !== 'none' && pnl.getBoundingClientRect().height > 0),
          drawerClosed: !drw?.classList.contains('is-open'),
          overflowX: document.documentElement.scrollWidth - innerWidth,
        };
      }, sub);
    } catch (e) {
      f3Results[sub] = { err: String(e).split('\n')[0] };
    }
  }
  rec('F3', Object.values(f3Results).every((r) => r.panelVis && r.drawerClosed && r.overflowX === 0), f3Results);

  // Switch back to hotlike before testing F4
  await p.evaluate(() => { window.switchTab?.('hotlike'); });
  await p.waitForTimeout(200);

  // --- F4: Standalone #nap wizard (visible, presets, manual input clears active chip, Next1/Back2/Next2/Step3) ---
  const f4State = await p.evaluate(() => {
    const nap = document.getElementById('nap');
    const wiz = document.getElementById('dthTopupWizard');
    const input = document.getElementById('topupAmountInput');
    const chip50 = nap?.querySelector('[data-amount="50000"]');
    const activePane = () => {
      const n = [...(wiz?.querySelectorAll('[data-wizard-pane]') || [])].find((x) => !x.hidden);
      return n ? n.getAttribute('data-wizard-pane') : null;
    };
    const napH = nap ? Math.round(nap.getBoundingClientRect().height) : 0;
    const pkr = document.getElementById('dthServicePicker');
    const nav = document.querySelector('.service-tabs-nav-shell');
    const orderOk = Boolean(pkr && nap && nav && pkr.getBoundingClientRect().top < nap.getBoundingClientRect().top && nap.getBoundingClientRect().top < nav.getBoundingClientRect().top);

    chip50?.click();
    const afterChipVal = input?.value;
    const chipPressed = chip50?.getAttribute('aria-pressed');

    if (input) {
      input.value = '75000';
      input.dispatchEvent(new Event('input', { bubbles: true }));
    }
    const chipClearedOnManual = chip50?.getAttribute('aria-pressed') === 'false';

    document.getElementById('btnTopupNext1')?.click();
    const paneAfterNext1 = activePane();
    document.getElementById('btnTopupBack2')?.click();
    const paneAfterBack2 = activePane();
    document.getElementById('btnTopupNext1')?.click();
    document.getElementById('btnTopupNext2')?.click();
    const paneAfterNext2 = activePane();
    const summaryAmt = document.getElementById('topupSummaryAmount')?.textContent?.trim() || '';
    const confirmBtnExists = Boolean(document.getElementById('btnTopupConfirmSubmit'));
    document.getElementById('btnTopupBack3')?.click();
    document.getElementById('btnTopupBack2')?.click();
    return { napH, orderOk, afterChipVal, chipPressed, chipClearedOnManual, paneAfterNext1, paneAfterBack2, paneAfterNext2, summaryAmt, confirmBtnExists };
  });
  rec('F4', f4State.napH > 0 && f4State.napH <= 380 && f4State.orderOk && f4State.afterChipVal === '50000' && f4State.chipPressed === 'true' && f4State.chipClearedOnManual && f4State.paneAfterNext1 === '2' && f4State.paneAfterBack2 === '1' && f4State.paneAfterNext2 === '3' && f4State.summaryAmt.includes('75') && f4State.confirmBtnExists, f4State);

  // --- F5: Locket panel -> username + select package + total price updates + form/modal wired ---
  await p.click('#tab-locket', { timeout: 2500 });
  await p.waitForTimeout(250);
  const f5State = await p.evaluate(() => {
    const inp = document.getElementById('locketUserInput');
    if (inp) {
      inp.value = 'dth206';
      inp.dispatchEvent(new Event('input', { bubbles: true }));
    }
    const pkgs = [...document.querySelectorAll('#panel-locket input[name="locketPkg"], #panel-locket .package-card, #panel-locket .locket-pkg-card')];
    const totalBefore = document.getElementById('locketSummaryTotal')?.textContent?.trim() || '';
    if (pkgs.length > 1) pkgs[1].click();
    else if (pkgs.length === 1) pkgs[0].click();
    const totalAfter = document.getElementById('locketSummaryTotal')?.textContent?.trim() || '';
    const targetTxt = document.getElementById('locketSummaryTarget')?.textContent?.trim() || '';
    const formExists = Boolean(document.getElementById('locketForm'));
    const paymentModalExists = Boolean(document.getElementById('paymentModal'));
    const submitBtn = document.querySelector('#panel-locket button[type="submit"], #panel-locket .btn-primary-gradient');
    return { pkgCount: pkgs.length, totalBefore, totalAfter, targetTxt, formExists, paymentModalExists, submitBtnWired: Boolean(submitBtn) };
  });
  rec('F5', f5State.formExists && f5State.paymentModalExists && f5State.submitBtnWired && f5State.totalAfter.length > 0, f5State);

  // --- F6: MXH panel -> platform select + action filter + link + qty -> price updates ---
  await p.click('#tab-mxh', { timeout: 2500 });
  await p.waitForTimeout(300);
  const f6State = await p.evaluate(async () => {
    const platBtns = [...document.querySelectorAll('#mxhPlatformFilter button')];
    if (platBtns.length > 1) platBtns[1].click();
    await new Promise((r) => setTimeout(r, 150));
    const actBtns = [...document.querySelectorAll('#mxhActionFilter button')];
    if (actBtns.length > 0) actBtns[0].click();
    await new Promise((r) => setTimeout(r, 150));
    const linkEl = document.getElementById('mxhLinkInput');
    const qtyEl = document.getElementById('mxhQtyInput');
    if (linkEl) { linkEl.value = 'https://www.tiktok.com/@dth206'; linkEl.dispatchEvent(new Event('input', { bubbles: true })); }
    if (qtyEl) { qtyEl.value = '500'; qtyEl.dispatchEvent(new Event('input', { bubbles: true })); qtyEl.dispatchEvent(new Event('change', { bubbles: true })); }
    await new Promise((r) => setTimeout(r, 150));
    const total = document.getElementById('mxhSummaryTotal')?.textContent?.trim() || '';
    const srvCount = document.querySelectorAll('#mxhServerList .mxh-server-item, #mxhServerList button, #mxhCatalogSelect option').length;
    return { platCount: platBtns.length, actCount: actBtns.length, srvCount, total };
  });
  rec('F6', f6State.platCount > 0 && f6State.srvCount > 0 && f6State.total.length > 0, f6State);

  // --- F7: Chợ Premium (packages/duration OR maintenance state accurately reported per H16) ---
  const f7State = await p.evaluate(() => {
    const prem = document.getElementById('panel-premium');
    const maint = document.getElementById('panel-premium-maintenance');
    const pickerPrem = document.querySelector('#dthServicePicker [data-service-card-tab="premium"], #dthServicePicker .dth-svc-card.is-maintenance');
    return {
      mode: prem ? 'active' : (maint ? 'maintenance_db' : 'absent'),
      maintNoticePresent: Boolean(maint),
      pickerMaintenanceCard: Boolean(pickerPrem),
    };
  });
  rec('F7', f7State.mode === 'active' || (f7State.mode === 'maintenance_db' && f7State.pickerMaintenanceCard), f7State);

  // --- F8: Cart -> #headerCartBtn opens cart modal/drawer cleanly ---
  await p.click('#headerCartBtn', { timeout: 2500 });
  await p.waitForTimeout(250);
  const f8State = await p.evaluate(() => {
    const badge = document.querySelector('#headerCartBtn .dth-cart-badge, #headerCartBadge, #cartBadge');
    const cartModal = document.querySelector('#cartModal, #dthCartModal, #cartDrawer, .cart-modal');
    const vis = cartModal && getComputedStyle(cartModal).display !== 'none' && !cartModal.hidden;
    // Close cart modal
    const closeBtn = cartModal?.querySelector('.modal-close-btn, [data-close-modal], button[aria-label*="Đóng"], button[onclick*="closeCart"]');
    if (closeBtn) closeBtn.click();
    else if (typeof window.closeCartModal === 'function') window.closeCartModal();
    return { badgePresent: Boolean(badge), cartModalFound: Boolean(cartModal), opened: Boolean(vis) };
  });
  await p.waitForTimeout(150);
  rec('F8', f8State.cartModalFound && f8State.opened, f8State);

  // --- F9: Order lookup (#panel-lookup) ---
  await p.evaluate(() => { window.switchTab?.('lookup'); });
  await p.waitForTimeout(250);
  const f9State = await p.evaluate(async () => {
    const inp = document.getElementById('lookupInput');
    const form = document.getElementById('lookupSearchForm');
    const recent = document.getElementById('lookupRecentOrders');
    if (inp) { inp.value = 'TTQA00000'; inp.dispatchEvent(new Event('input', { bubbles: true })); }
    if (form) form.dispatchEvent(new Event('submit', { bubbles: true, cancelable: true }));
    await new Promise((r) => setTimeout(r, 400));
    const resText = document.getElementById('lookupResultsContainer')?.textContent?.trim().slice(0, 80) || '';
    return { hasInput: Boolean(inp), hasForm: Boolean(form), hasRecent: Boolean(recent), resText };
  });
  rec('F9', f9State.hasInput && f9State.hasForm && f9State.hasRecent, f9State);

  // --- F10: GiftCode (#panel-giftcode) ---
  await p.evaluate(() => { window.switchTab?.('giftcode'); });
  await p.waitForTimeout(250);
  await p.fill('#giftCodeInput', 'QATEST000');
  ignoreSynthetic404 = true;
  const f10ClickRes = await p.evaluate(async () => {
    const inp = document.getElementById('giftCodeInput');
    const form = inp?.closest('form') || document.getElementById('panel-giftcode');
    const vis = (e) => e && getComputedStyle(e).display !== 'none' && e.getBoundingClientRect().height > 0;
    const btn = [...(form?.querySelectorAll('button') || [])].find((b) => vis(b) && (b.type === 'submit' || /kiểm|nhận|check|áp|xác|tìm/i.test(b.textContent || '') || b.getAttribute('onclick')));
    if (btn) btn.click();
    else if (form && form.tagName === 'FORM') form.dispatchEvent(new Event('submit', { bubbles: true, cancelable: true }));
    await new Promise((r) => setTimeout(r, 450));
    const alert = document.getElementById('giftCodeStatusAlert');
    return {
      btnText: btn ? btn.textContent.trim().slice(0, 30) : null,
      inputVal: inp?.value,
      alertText: alert?.textContent?.trim().slice(0, 80) || '',
      alertVis: Boolean(alert && getComputedStyle(alert).display !== 'none' && (alert.textContent || '').trim().length > 0),
    };
  });
  ignoreSynthetic404 = false;
  rec('F10', Boolean(f10ClickRes.btnText) && f10ClickRes.inputVal === 'QATEST000' && f10ClickRes.alertVis, f10ClickRes);

  // --- F11: Tools (#panel-tools) -> switch sub-tabs, select theme, PNG download button wired ---
  await p.evaluate(() => { window.switchTab?.('tools'); });
  await p.waitForTimeout(250);
  const f11State = await p.evaluate(async () => {
    const tabBtns = [...document.querySelectorAll('#toolsStudioTabs [role="tab"], #toolsStudioTabs .btn-tool-tab')];
    const switched = [];
    for (const b of tabBtns.slice(0, 3)) {
      b.click();
      await new Promise((r) => setTimeout(r, 100));
      switched.push(b.textContent.trim().slice(0, 24));
    }
    if (tabBtns[0]) tabBtns[0].click();
    await new Promise((r) => setTimeout(r, 150));
    const themes = [...document.querySelectorAll('#shareCardThemeGrid button, #shareCardThemeGrid .sc-theme-card')];
    if (themes.length > 1) themes[1].click();
    await new Promise((r) => setTimeout(r, 120));
    const dlBtn = document.querySelector('#toolPaneShareCard button[id*="Download"], #toolPaneShareCard button[onclick*="Download"], #toolPaneShareCard button[onclick*="download"], #btnShareCardDownload, #panel-tools button[aria-label*="PNG"], #panel-tools button:has(.fa-download)');
    const dlByText = [...document.querySelectorAll('#toolPaneShareCard button')].find((b) => /tải|png|download/i.test(b.textContent || ''));
    return {
      subTabCount: tabBtns.length,
      switched,
      themeCount: themes.length,
      activeTheme: document.getElementById('shareCardActiveThemeName')?.textContent?.trim() || '',
      pngBtnWired: Boolean(dlBtn || dlByText),
    };
  });
  rec('F11', f11State.subTabCount >= 3 && f11State.themeCount >= 1 && f11State.pngBtnWired, f11State);

  // --- F12: VIP (#panel-vip) ---
  await p.evaluate(() => { window.switchTab?.('vip'); });
  await p.waitForTimeout(250);
  const f12State = await p.evaluate(async () => {
    const pnl = document.getElementById('panel-vip');
    const inp = pnl?.querySelector('input[type="tel"], input[type="text"]');
    const btn = pnl?.querySelector('button[type="submit"], button[onclick*="Vip"], button[onclick*="vip"], .btn-primary-gradient, button');
    if (inp) { inp.value = '0912345678'; inp.dispatchEvent(new Event('input', { bubbles: true })); }
    if (btn) btn.click();
    await new Promise((r) => setTimeout(r, 350));
    return {
      panelVis: Boolean(pnl && getComputedStyle(pnl).display !== 'none'),
      hasInput: Boolean(inp),
      hasAction: Boolean(btn),
      textLen: (pnl?.textContent || '').trim().length,
    };
  });
  rec('F12', f12State.panelVis && f12State.hasInput && f12State.hasAction && f12State.textLen > 100, f12State);

  // --- F13: Top đại gia (#panel-top) -> toggle #btnLbPeriodMonth / #btnLbPeriodAll ---
  await p.evaluate(() => { window.switchTab?.('top'); });
  await p.waitForTimeout(300);
  const f13State = await p.evaluate(async () => {
    const mBtn = document.getElementById('btnLbPeriodMonth');
    const aBtn = document.getElementById('btnLbPeriodAll');
    aBtn?.click();
    await new Promise((r) => setTimeout(r, 250));
    const allActive = aBtn?.classList.contains('active') || aBtn?.getAttribute('aria-pressed') === 'true' || aBtn?.getAttribute('aria-selected') === 'true';
    mBtn?.click();
    await new Promise((r) => setTimeout(r, 250));
    const monthActive = mBtn?.classList.contains('active') || mBtn?.getAttribute('aria-pressed') === 'true' || mBtn?.getAttribute('aria-selected') === 'true';
    return {
      hasShell: Boolean(document.querySelector('#panel-top .lb-shell')),
      allActive,
      monthActive,
      overflowX: document.documentElement.scrollWidth - innerWidth,
    };
  });
  rec('F13', f13State.hasShell && (f13State.allActive || f13State.monthActive) && f13State.overflowX === 0, f13State);

  // Switch back to hotlike
  await p.evaluate(() => { window.switchTab?.('hotlike'); });
  await p.waitForTimeout(200);

  // --- F14: Hero CTA & #nap scroll without header cover + active tabpanel intact ---
  const f14State = await p.evaluate(async () => {
    const vis = (e) => e && getComputedStyle(e).display !== 'none' && e.getBoundingClientRect().height > 0;
    const napTile = document.querySelector('#dthServicePicker [data-service-card-tab="nap"]');
    napTile?.click();
    await new Promise((r) => setTimeout(r, 250));
    const visPanelsAfterNap = [...document.querySelectorAll('[role="tabpanel"]')].filter(vis).map((e) => e.id);
    const napTop = Math.round(document.getElementById('nap')?.getBoundingClientRect().top || 0);
    const smtOk = ['dthServicePicker', 'nap', 'panel-locket', 'panel-hotlike'].every((id) => parseInt(getComputedStyle(document.getElementById(id)).scrollMarginTop, 10) >= 100);
    return { visPanelsAfterNap, napTop, smtOk };
  });
  rec('F14', f14State.smtOk && f14State.visPanelsAfterNap.length === 1, f14State);

  // --- F15: Service picker 6 tiles navigate + aria-current="true" sync ---
  const f15State = await p.evaluate(async () => {
    const tiles = [...document.querySelectorAll('#dthServicePicker .dth-svc-card')];
    const locketTile = document.querySelector('#dthServicePicker [data-service-card-tab="locket"]');
    locketTile?.click();
    await new Promise((r) => setTimeout(r, 200));
    const locketCurrent = locketTile?.getAttribute('aria-current') === 'true';
    const mxhTab = document.getElementById('tab-mxh');
    mxhTab?.click();
    await new Promise((r) => setTimeout(r, 200));
    const mxhCurrent = document.querySelector('#dthServicePicker [data-service-card-tab="mxh"]')?.getAttribute('aria-current') === 'true';
    const locketCleared = locketTile?.getAttribute('aria-current') !== 'true';
    window.switchTab?.('hotlike');
    return { tileCount: tiles.length, locketCurrent, mxhCurrent, locketCleared };
  });
  rec('F15', f15State.tileCount === 6 && f15State.locketCurrent && f15State.mxhCurrent && f15State.locketCleared, f15State);

  // --- F16: Mobile header (#btnHeaderLogin visible!) + Drawer open/Escape/proxy buttons ---
  await p.click('#dthMenuToggleBtn', { timeout: 2500 });
  await p.waitForTimeout(200);
  const drawerOpened = await p.evaluate(() => document.getElementById('dthSideDrawer')?.classList.contains('is-open'));
  await p.keyboard.press('Escape');
  await p.waitForTimeout(200);
  const drawerClosedEsc = await p.evaluate(() => !document.getElementById('dthSideDrawer')?.classList.contains('is-open'));
  await p.click('#dthMenuToggleBtn', { timeout: 2500 });
  await p.waitForTimeout(200);
  await p.click('[data-lh-proxy-click="#headerNotifBtn"]', { timeout: 2500 });
  await p.waitForTimeout(250);
  const proxyNotif = await p.evaluate(() => {
    const dd = document.getElementById('headerNotifDropdown');
    const drw = document.getElementById('dthSideDrawer');
    const ok = Boolean(dd && getComputedStyle(dd).display !== 'none' && dd.getBoundingClientRect().height > 0 && !drw?.classList.contains('is-open'));
    document.getElementById('btnNotifCloseSheet')?.click();
    return ok;
  });
  await p.waitForTimeout(150);
  rec('F16', m375.header.h <= 56 && m375.header.loginVis && m375.header.cartVis && m375.header.menuVis && !m375.header.lookupVis && !m375.header.themeVis && drawerOpened && drawerClosedEsc && proxyNotif, { header: m375.header, drawerOpened, drawerClosedEsc, proxyNotif });

  // --- F17: Bottom sheet #mobileBottomSheet open/close + body.lh-sheet-open hides toast ---
  const f17State = await p.evaluate(async () => {
    const sheet = document.getElementById('mobileBottomSheet');
    const toast = document.getElementById('liveTickerToast');
    window.openMobileBottomSheet?.('services');
    await new Promise((r) => setTimeout(r, 120));
    const sheetVis = Boolean(sheet && !sheet.hidden && getComputedStyle(sheet).display !== 'none');
    const hasBodyCls = document.body.classList.contains('lh-sheet-open');
    const toastHidden = toast ? (getComputedStyle(toast).display === 'none' || getComputedStyle(toast).visibility === 'hidden' || parseFloat(getComputedStyle(toast).opacity) === 0) : true;
    window.closeMobileBottomSheet?.();
    await new Promise((r) => setTimeout(r, 120));
    const sheetClosed = Boolean(sheet && (sheet.hidden || getComputedStyle(sheet).display === 'none'));
    const clsRemoved = !document.body.classList.contains('lh-sheet-open');
    return { sheetVis, hasBodyCls, toastHidden, sheetClosed, clsRemoved };
  });
  rec('F17', f17State.sheetVis && f17State.hasBodyCls && f17State.toastHidden && f17State.sheetClosed && f17State.clsRemoved, f17State);

  // --- F18: Mobile bottom bar 5 buttons >= 44px + does NOT cover footer + footer contrast & height ---
  const fTextCR = contrastRatio(m375.footerStyle.textColor, m375.footerStyle.bg);
  const fLinkCR = contrastRatio(m375.footerStyle.linkColor, m375.footerStyle.bg);
  rec('F18', m375.stickyBarCheck.allGe44 && !m375.stickyBarCheck.footerCovered && m375.footerStyle.h <= 340 && (fTextCR === null || fTextCR >= 4.5) && (fLinkCR === null || fLinkCR >= 4.5), { stickyBarCheck: m375.stickyBarCheck, footerStyle: m375.footerStyle, fTextCR, fLinkCR });

  // --- F19: #liveTickerToast positioning above mobile sticky bar ---
  const f19State = await p.evaluate(() => {
    const toast = document.getElementById('liveTickerToast');
    const bar = document.getElementById('dthMobileStickyBar');
    if (!toast) return { ok: true, missing: true };
    const s = getComputedStyle(toast);
    const barH = bar ? Math.round(bar.getBoundingClientRect().height) : 0;
    const bottomPx = parseFloat(s.bottom || '0');
    return { bottomPx, barH, z: s.zIndex, maxH: s.maxHeight };
  });
  rec('F19', f19State.missing || f19State.bottomPx >= f19State.barH, f19State);

  // --- F22: Zero visible inputs < 16px on mobile 375px ---
  rec('F22', m375.smallFontInputs.length === 0 && f2Locket.locketSmallInputs.length === 0, { defaultSmallInputs: m375.smallFontInputs, locketSmallInputs: f2Locket.locketSmallInputs });

  // --- F23: Appendix A IDs + M10 dead space + smallTargets === 0 ---
  const expectedMaintOnly = m375.missingIds.every((id) => ['tab-premium', 'panel-premium', 'drawer-tab-premium'].includes(id));
  rec('F23', m375.dupIds.length === 0 && expectedMaintOnly && m375.hasLbShellClass && m375.emptyDeadBlocks.length === 0 && m375.strictSmallTargetsCount === 0, { missingIds: m375.missingIds, dupIds: m375.dupIds, hasLbShellClass: m375.hasLbShellClass, emptyDeadBlocks: m375.emptyDeadBlocks, strictSmallTargetsCount: m375.strictSmallTargetsCount, strictSmallTargets: m375.strictSmallTargets });

  // --- F24: Reload preserves localStorage + light-only lock under data-theme="dark" + manga click burst ---
  await p.evaluate(() => {
    localStorage.setItem('dth:theme', 'light');
    localStorage.setItem('dth_announcement_seen_version', 'qa_v1');
  });
  await p.reload({ waitUntil: 'networkidle' });
  await p.waitForTimeout(400);
  const f24State = await p.evaluate(async () => {
    const themeVal = localStorage.getItem('dth:theme');
    const seenVal = localStorage.getItem('dth_announcement_seen_version');
    document.documentElement.setAttribute('data-theme', 'dark');
    const bgDarkAttr = getComputedStyle(document.body).backgroundColor;
    document.documentElement.setAttribute('data-theme', 'light');
    const btn = document.getElementById('heroPrimaryCta');
    const r = btn?.getBoundingClientRect();
    btn?.dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true, clientX: (r?.left || 50) + 10, clientY: (r?.top || 50) + 10 }));
    await new Promise((res) => setTimeout(res, 60));
    const burstSpawned = Boolean(document.querySelector('.lh-burst'));
    await new Promise((res) => setTimeout(res, 500));
    const burstCleaned = !document.querySelector('.lh-burst');
    return { themeVal, seenVal, bgDarkAttr, burstSpawned, burstCleaned };
  });
  const bgLum = parseRgb(f24State.bgDarkAttr) ? relLum(parseRgb(f24State.bgDarkAttr)) : 0;
  rec('F24', f24State.themeVal === 'light' && f24State.seenVal === 'qa_v1' && bgLum > 0.7 && f24State.burstSpawned && f24State.burstCleaned, { ...f24State, bgLum: Number(bgLum.toFixed(2)) });

  // Snapshot clean console errors BEFORE synthetic Break-UI 404 image injection
  const mobErrsClean = [...mobErrs];

  // Break-UI stress test at 375x812
  const breakUi375 = await p.evaluate(() => {
    const title = document.querySelector('.dth-ux-hero-title');
    if (title) title.textContent = 'Siêu Dịch Vụ Nạp Tiền & Nâng Cấp Locket Gold Liên Quân Tự Động 24/7 Không Giới Hạn Ký Tự Dài';
    const price = document.getElementById('hotLikeSummaryPrice');
    if (price) price.textContent = '1.234.567.890đ';
    const trustOrders = document.getElementById('trustOrdersCount');
    if (trustOrders) trustOrders.textContent = '1.234.567.890đ';
    const svc = document.getElementById('hotLikeSummaryService');
    if (svc) svc.textContent = 'ORD-20261222-ULTRA-LONG-CODE-9999999999999999999999';
    const img = document.createElement('img');
    img.src = '/static/does-not-exist-404.png';
    img.alt = 'Broken fallback test';
    img.width = 48;
    img.height = 48;
    document.querySelector('#dthServicePicker')?.appendChild(img);
    return { overflowX: document.documentElement.scrollWidth - innerWidth };
  });

  report.consoleErrors.mobile375 = mobErrsClean;
  await ctxMob.close();

  // === DESKTOP 1440x900 ===
  const ctxDesk = await browser.newContext({ viewport: { width: 1440, height: 900 }, isMobile: false, hasTouch: false });
  const pd = await ctxDesk.newPage();
  const deskErrs = [];
  pd.on('pageerror', (e) => deskErrs.push('pageerror: ' + String(e)));
  pd.on('console', (m) => { if (m.type() === 'error') deskErrs.push('console: ' + m.text()); });

  await pd.goto(url, { waitUntil: 'networkidle' });
  await pd.waitForTimeout(800);

  const d1440 = await pd.evaluate(() => {
    const vis = (e) => e && getComputedStyle(e).display !== 'none' && getComputedStyle(e).visibility !== 'hidden' && e.getBoundingClientRect().width > 0 && e.getBoundingClientRect().height > 0;
    const H = (e) => (e ? Math.round(e.getBoundingClientRect().height) : null);
    const el = (id) => document.getElementById(id);
    const stepsEl = document.querySelector('#headingHowToOrder')?.closest('section');
    const toolsEl = document.querySelector('#headingFeaturedTools')?.closest('section');
    const groupsEl = document.querySelector('.dth-service-groups');
    const footerEl = document.querySelector('footer.site-footer');
    const bullets = document.querySelector('.dth-ux-hero-bullets');
    const hotlikeGapDiag = (() => {
      const ph = el('panel-hotlike');
      if (!ph) return null;
      const phR = ph.getBoundingClientRect();
      const children = [...ph.querySelectorAll(':scope > *, :scope .order-grid > *')].filter(vis).map((c) => ({
        cls: String(c.className).slice(0, 35),
        top: Math.round(c.getBoundingClientRect().top - phR.top),
        bottom: Math.round(c.getBoundingClientRect().bottom - phR.top),
        h: Math.round(c.getBoundingClientRect().height),
        padB: getComputedStyle(c).paddingBottom,
        marB: getComputedStyle(c).marginBottom,
      }));
      return { phH: Math.round(phR.height), phPadB: getComputedStyle(ph).paddingBottom, children };
    })();

    return {
      docH: document.documentElement.scrollHeight,
      overflowX: document.documentElement.scrollWidth - innerWidth,
      hotlikeGapDiag,
      headerH: H(document.querySelector('header.site-header')),
      themeBtnVis: vis(el('btnThemeToggle')),
      stickyBarVis: vis(el('dthMobileStickyBar')),
      bannerH: H(el('lhAnnounceBanner')),
      heroH: H(document.querySelector('.dth-ux-hero')),
      bulletsClipped: bullets ? bullets.scrollWidth > bullets.clientWidth + 1 : false,
      trustH: H(el('dthTrustBar')),
      pickerH: H(el('dthServicePicker')),
      napH: H(el('nap')),
      tabnavH: H(document.querySelector('.service-tabs-nav-shell')),
      tabs: [...document.querySelectorAll('#mainServiceNav [role="tab"]')].map((e) => ({ id: e.id, h: Math.round(e.getBoundingClientRect().height) })),
      utilityH: H(el('utilityStripShell')),
      panelHotlikeH: H(el('panel-hotlike')),
      groupsH: H(groupsEl),
      stepsH: H(stepsEl),
      toolsH: H(toolsEl),
      footerH: H(footerEl),
      footerOpenCols: footerEl ? footerEl.querySelectorAll('details[open]').length : 0,
    };
  });

  await pd.click('#tab-locket', { timeout: 2500 });
  await pd.waitForTimeout(250);
  const dLocket = await pd.evaluate(() => ({
    panelLocketH: Math.round(document.getElementById('panel-locket')?.getBoundingClientRect().height || 0),
    docHWithLocket: document.documentElement.scrollHeight,
    overflowX: document.documentElement.scrollWidth - innerWidth,
  }));

  const routeChecks = {};
  for (const rpath of ['/status', '/tra-cuu', '/dang-nhap', '/admin/login']) {
    const r = await pd.goto(base + rpath, { waitUntil: 'domcontentloaded' });
    await pd.waitForTimeout(250);
    const ov = await pd.evaluate(() => ({
      overflowX: document.documentElement.scrollWidth - innerWidth,
      bodyBg: getComputedStyle(document.body).backgroundColor,
    }));
    routeChecks[rpath] = { status: r?.status(), ...ov };
  }

  report.metrics.d1440 = { ...d1440, ...dLocket };
  report.metrics.breakUi375 = breakUi375;
  report.metrics.routeChecks = routeChecks;
  report.consoleErrors.desktop1440 = deskErrs;

  // --- F20: Zero overflowX across 375/1440 + Break-UI + secondary routes ---
  const routesOk = Object.values(routeChecks).every((r) => r.status === 200 && r.overflowX === 0);
  rec('F20', m375.overflowX === 0 && d1440.overflowX === 0 && dLocket.overflowX === 0 && breakUi375.overflowX === 0 && routesOk, { mobOv: m375.overflowX, deskOv: d1440.overflowX, breakUi375, routesOk, routeChecks });

  // --- F21: 0 console errors & 0 pageerrors ---
  rec('F21', mobErrsClean.length === 0 && deskErrs.length === 0, { mobErrs: mobErrsClean, deskErrs });

  await ctxDesk.close();
} finally {
  await browser.close();
}

console.log(JSON.stringify(report, null, 2));
