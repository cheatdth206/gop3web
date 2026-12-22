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
  'btnLbPeriodMonth', 'btnLbPeriodAll', 'lb-shell', 'lhAnnounceBanner'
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
  return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b);
}
function contrastRatio(c1, c2) {
  const a = parseRgb(c1), b = parseRgb(c2);
  if (!a || !b) return null;
  const l1 = relLum(a), l2 = relLum(b);
  return Number(((Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05)).toFixed(2));
}

const chromium = await loadChromium();
const browser = await chromium.launch();
const report = { results: {}, details: {}, consoleErrors: {} };
const rec = (id, pass, detail) => {
  report.results[id] = { pass: Boolean(pass), detail };
};

try {
  let mobErrsClean = [];
  // === MOBILE 375x812 CONTEXT ===
  const ctxMob = await browser.newContext({ viewport: { width: 375, height: 812 }, isMobile: true, hasTouch: true });
  const p = await ctxMob.newPage();
  const mobErrs = [];
  p.on('pageerror', (e) => mobErrs.push('pageerror: ' + String(e)));
  p.on('console', (m) => { if (m.type() === 'error') mobErrs.push('console: ' + m.text()); });

  await p.goto(url, { waitUntil: 'networkidle' });
  await p.waitForTimeout(800);

  // Deep DOM & layout inspection at 375x812
  const m375 = await p.evaluate((ids) => {
    const vis = (e) => {
      if (!e) return false;
      const s = getComputedStyle(e), r = e.getBoundingClientRect();
      return s.display !== 'none' && s.visibility !== 'hidden' && parseFloat(s.opacity || '1') > 0 && r.width > 0 && r.height > 0;
    };
    const H = (e) => (e ? Math.round(e.getBoundingClientRect().height) : null);
    const Y = (e) => (e ? Math.round(e.getBoundingClientRect().top + scrollY) : null);
    const el = (id) => document.getElementById(id);

    const missingIds = ids.filter((id) => !document.getElementById(id));
    const dupIds = [];
    const seen = new Set();
    document.querySelectorAll('[id]').forEach((n) => {
      if (seen.has(n.id)) dupIds.push(n.id);
      seen.add(n.id);
    });

    const headerEl = document.querySelector('header.site-header');
    const heroEl = document.querySelector('.dth-ux-hero');
    const heroAside = document.querySelector('.dth-ux-hero-aside');
    const h1Count = document.querySelectorAll('h1').length;
    const h1El = document.querySelector('h1');
    const h1Lines = h1El ? Math.round(h1El.getBoundingClientRect().height / (parseFloat(getComputedStyle(h1El).lineHeight) || 32)) : 0;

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

    // Exact order inside main#main-content
    const mainChildren = [...document.querySelectorAll('main#main-content > *')].map((n) => ({
      tag: n.tagName,
      id: n.id || '',
      cls: String(n.className || '').slice(0, 45),
      y: Y(n),
      h: H(n),
      vis: vis(n),
      textLen: (n.textContent || '').trim().length,
    }));

    // M10 empty dead-space blocks > 24px
    const emptyDeadBlocks = mainChildren.filter((c) => c.vis && c.h > 24 && c.textLen === 0 && !c.id.includes('Modal'));

    // Section gaps check
    const visibleFlowBlocks = mainChildren.filter((c) => c.vis && c.h > 0 && getComputedStyle(document.querySelector('main#main-content').children[mainChildren.indexOf(c)]).position !== 'fixed');

    // F22 inputs font-size < 16px on mobile
    const smallFontInputs = [...document.querySelectorAll('input, select, textarea')]
      .filter((e) => vis(e) && !['checkbox', 'radio', 'range', 'hidden'].includes(e.type))
      .map((e) => ({ id: e.id, type: e.type, fs: parseFloat(getComputedStyle(e).fontSize) }))
      .filter((x) => x.fs < 16);

    // smallTargets detailed
    const clickables = [...document.querySelectorAll('a,button,input,select,textarea,[role="button"]')].filter(vis);
    const smallTargets = clickables.filter((e) => {
      const r = e.getBoundingClientRect();
      return r.width < 43.5 || r.height < 43.5;
    }).map((e) => ({
      tag: e.tagName,
      type: e.type || '',
      id: e.id || '',
      cls: String(e.className || '').slice(0, 40),
      text: (e.textContent || '').trim().slice(0, 30),
      w: Math.round(e.getBoundingClientRect().width),
      h: Math.round(e.getBoundingClientRect().height),
    }));

    // Exact strict <44 check matching measure_landing.mjs
    const strictSmallTargets = clickables.filter((e) => {
      const r = e.getBoundingClientRect();
      return r.width < 44 || r.height < 44;
    }).map((e) => ({
      tag: e.tagName,
      type: e.type || '',
      id: e.id || '',
      cls: String(e.className || '').slice(0, 40),
      text: (e.textContent || '').trim().slice(0, 30),
      w: Number(e.getBoundingClientRect().width.toFixed(1)),
      h: Number(e.getBoundingClientRect().height.toFixed(1)),
    }));

    // Tabs check
    const tabs = [...document.querySelectorAll('#mainServiceNav [role="tab"]')].map((e) => ({
      id: e.id,
      h: Math.round(e.getBoundingClientRect().height),
      y: Y(e),
      selected: e.getAttribute('aria-selected'),
    }));

    // Header mobile items visibility
    const headerChecks = {
      height: H(headerEl),
      lookupVis: vis(el('btnHeaderLookup')),
      themeVis: vis(el('btnThemeToggle')),
      notifVis: vis(el('headerNotifWrap')),
      loginVis: vis(el('btnHeaderLogin')),
      cartVis: vis(el('headerCartBtn')),
      menuVis: vis(el('dthMenuToggleBtn')),
      headerActionWrap: (() => {
        const ha = document.querySelector('header.site-header .header-container');
        return ha ? Math.round(ha.getBoundingClientRect().height) : null;
      })(),
    };

    // Scroll margin top check
    const scrollMargins = ['dthServicePicker', 'nap', 'khac', 'panel-locket', 'panel-hotlike'].map((id) => ({
      id,
      smt: el(id) ? getComputedStyle(el(id)).scrollMarginTop : null,
    }));

    // Footer colors & contrast samples
    const footerBg = footerEl ? getComputedStyle(footerEl).backgroundColor : null;
    const footerBorderTop = footerEl ? getComputedStyle(footerEl).borderTop : null;
    const footerTextEl = footerEl ? (footerEl.querySelector('p, .ct-footer-desc, .ct-footer-copy, small') || footerEl) : null;
    const footerLinkEl = footerEl ? footerEl.querySelector('a') : null;
    const footerTextColor = footerTextEl ? getComputedStyle(footerTextEl).color : null;
    const footerLinkColor = footerLinkEl ? getComputedStyle(footerLinkEl).color : null;

    // Sticky bar vs footer bottom check (instant scroll to bottom)
    window.scrollTo({ top: document.documentElement.scrollHeight, behavior: 'instant' });
    const footerRectBot = footerEl ? footerEl.getBoundingClientRect() : null;
    const stickyRectBot = stickyBar && vis(stickyBar) ? stickyBar.getBoundingClientRect() : null;
    const bodyPadBot = parseFloat(getComputedStyle(document.body).paddingBottom || '0');
    window.scrollTo({ top: 0, behavior: 'instant' });

    // Sticky bar buttons >= 44x44
    const stickyBtnsSmall = stickyBar ? [...stickyBar.querySelectorAll('a,button')].filter(vis).filter((b) => {
      const r = b.getBoundingClientRect();
      return r.width < 44 || r.height < 44;
    }).length : 0;

    // Z-index & stacking diagnostics + footer height culprit
    const zDiag = ['header.site-header', 'main#main-content', '#popupAnnouncementModal', '#dthMobileStickyBar', '#dthSideDrawer', '#mobileBottomSheet', '#liveTickerToast', '#dthAssistantLauncher', 'footer.site-footer'].map((sel) => {
      const n = document.querySelector(sel);
      if (!n) return { sel, missing: true };
      const s = getComputedStyle(n);
      return { sel, pos: s.position, z: s.zIndex, cv: s.contentVisibility, cis: s.containIntrinsicSize, minH: s.minHeight, h: Math.round(n.getBoundingClientRect().height), display: s.display };
    });
    const footerChildrenH = footerEl ? [...footerEl.children].map((c) => ({ cls: String(c.className).slice(0, 35), h: Math.round(c.getBoundingClientRect().height), minH: getComputedStyle(c).minHeight })) : [];

    return {
      docH: document.documentElement.scrollHeight,
      overflowX: document.documentElement.scrollWidth - innerWidth,
      zDiag,
      footerChildrenH,
      missingIds,
      dupIds,
      h1Count,
      h1Lines,
      headerChecks,
      banner: {
        exists: Boolean(bannerEl),
        vis: vis(bannerEl),
        hiddenAttr: bannerEl ? bannerEl.hidden : null,
        h: H(bannerEl),
        pos: bannerEl ? getComputedStyle(bannerEl).position : null,
      },
      modalVisibleOnLoad: vis(modalEl),
      heights: {
        header: H(headerEl),
        hero: H(heroEl),
        heroAside: H(heroAside),
        trust: H(trustEl),
        picker: H(pickerEl),
        nap: H(napEl),
        tabnav: H(tabShell),
        tabnavCV: tabShell ? getComputedStyle(tabShell).contentVisibility : null,
        utility: H(utilEl),
        groups: H(groupsEl),
        traCuuPlusKhac: (H(el('tra-cuu')) || 0) + (H(el('khac')) || 0),
        khac: H(el('khac')),
        steps: H(stepsEl),
        tools: H(toolsEl),
        footer: H(footerEl),
        stickyBar: H(stickyBar),
      },
      orderY: {
        hero: Y(heroEl),
        trust: Y(trustEl),
        picker: Y(pickerEl),
        nap: Y(napEl),
        tabnav: Y(tabShell),
        utility: Y(utilEl),
        groups: Y(groupsEl),
        steps: Y(stepsEl),
        tools: Y(toolsEl),
      },
      tabs,
      smallFontInputs,
      smallTargetsCount: smallTargets.length,
      strictSmallTargetsCount: strictSmallTargets.length,
      strictSmallTargets: strictSmallTargets.slice(0, 20),
      emptyDeadBlocks,
      scrollMargins,
      footerStyle: {
        bg: footerBg,
        borderTop: footerBorderTop,
        textColor: footerTextColor,
        linkColor: footerLinkColor,
        footerCoveredBySticky: Boolean(footerRectBot && stickyRectBot && footerRectBot.bottom > stickyRectBot.top + 1),
        footerBottom: footerRectBot ? Math.round(footerRectBot.bottom) : null,
        stickyTop: stickyRectBot ? Math.round(stickyRectBot.top) : null,
        bodyPadBot,
        stickyBtnsSmall,
      },
      visiblePanels: [...document.querySelectorAll('[role="tabpanel"]')].filter(vis).map((n) => n.id),
    };
  }, APPENDIX_A_IDS);

  report.details.m375 = m375;

  // F1: Announcement banner + modal open/close + 24h dismiss persistence
  let f1Detail = {};
  if (m375.banner.vis && !m375.modalVisibleOnLoad) {
    try {
      await p.click('[data-lh-open-announce]', { timeout: 3000 });
      await p.waitForTimeout(200);
      const modalOpenDiag = await p.evaluate(() => {
        const m = document.getElementById('popupAnnouncementModal');
        const btn = m?.querySelector('.btn-announcement-close');
        const bar = document.getElementById('dthMobileStickyBar');
        const btnR = btn?.getBoundingClientRect();
        const topElAtBtn = btnR ? document.elementFromPoint(btnR.left + btnR.width / 2, btnR.top + btnR.height / 2) : null;
        return {
          opened: m ? getComputedStyle(m).display !== 'none' : false,
          modalZ: m ? getComputedStyle(m).zIndex : null,
          barZ: bar ? getComputedStyle(bar).zIndex : null,
          btnRect: btnR ? { top: Math.round(btnR.top), bottom: Math.round(btnR.bottom) } : null,
          topElAtBtn: topElAtBtn ? (topElAtBtn.tagName + '#' + topElAtBtn.id + '.' + String(topElAtBtn.className).slice(0, 30)) : null,
        };
      });
      let btnClickErr = null;
      try {
        await p.click('#popupAnnouncementModal .btn-announcement-close', { timeout: 2500 });
      } catch (e) {
        btnClickErr = String(e.message || e).split('\n')[0];
        // Fallback close via JS so subsequent tests can proceed cleanly
        await p.evaluate(() => { if (typeof window.closePopupAnnouncement === 'function') window.closePopupAnnouncement(); });
      }
      await p.waitForTimeout(200);
      const closedAfterBtn = await p.evaluate(() => {
        const m = document.getElementById('popupAnnouncementModal');
        return m ? getComputedStyle(m).display === 'none' : true;
      });
      await p.click('[data-lh-open-announce]', { timeout: 2500 });
      await p.waitForTimeout(150);
      await p.keyboard.press('Escape');
      await p.waitForTimeout(150);
      const closedAfterEsc = await p.evaluate(() => {
        const m = document.getElementById('popupAnnouncementModal');
        return m ? getComputedStyle(m).display === 'none' : true;
      });
      if (!closedAfterEsc) {
        await p.evaluate(() => { if (typeof window.closePopupAnnouncement === 'function') window.closePopupAnnouncement(); });
      }
      await p.click('[data-lh-close-announce]', { timeout: 2500 });
      await p.waitForTimeout(150);
      const afterDismiss = await p.evaluate(() => ({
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
      f1Detail = { bannerH: m375.banner.h, modalOpenDiag, btnClickErr, closedAfterBtn, closedAfterEsc, afterDismiss, afterReload };
      rec('F1', !m375.modalVisibleOnLoad && m375.banner.vis && m375.banner.h <= 48 && modalOpenDiag.opened && !btnClickErr && closedAfterBtn && closedAfterEsc && afterDismiss.hidden && Boolean(afterDismiss.ts) && afterReload.bannerHidden && afterReload.modalHidden, f1Detail);
    } catch (e) {
      rec('F1', false, { err: String(e) });
    }
  } else {
    rec('F1', false, { modalVisibleOnLoad: m375.modalVisibleOnLoad, banner: m375.banner });
  }

  // F2: Header mobile
  rec('F2', m375.headerChecks.height <= 60 && !m375.headerChecks.lookupVis && !m375.headerChecks.themeVis && !m375.headerChecks.notifVis && m375.headerChecks.loginVis && m375.headerChecks.cartVis && m375.headerChecks.menuVis, m375.headerChecks);

  // F3: Side drawer + proxy buttons
  try {
    await p.click('#dthMenuToggleBtn', { timeout: 3000 });
    await p.waitForTimeout(250);
    const drawerOpenState = await p.evaluate(() => {
      const d = document.getElementById('dthSideDrawer');
      const proxies = [...document.querySelectorAll('[data-lh-proxy-click]')].map((b) => b.getAttribute('data-lh-proxy-click'));
      return { open: d?.classList.contains('is-open'), proxies };
    });
    let notifOpenedFromDrawer = null;
    if (drawerOpenState.proxies.includes('#headerNotifBtn')) {
      await p.click('[data-lh-proxy-click="#headerNotifBtn"]', { timeout: 3000 });
      await p.waitForTimeout(300);
      notifOpenedFromDrawer = await p.evaluate(() => {
        const dd = document.getElementById('headerNotifDropdown');
        const d = document.getElementById('dthSideDrawer');
        const ddVis = dd && getComputedStyle(dd).display !== 'none' && dd.getBoundingClientRect().height > 0;
        return { drawerClosed: !d?.classList.contains('is-open'), ddVis: Boolean(ddVis) };
      });
      await p.evaluate(() => {
        const closeBtn = document.getElementById('btnNotifCloseSheet');
        if (closeBtn) closeBtn.click();
      });
      await p.waitForTimeout(200);
    }
    rec('F3', drawerOpenState.open && drawerOpenState.proxies.includes('#btnHeaderLookup') && drawerOpenState.proxies.includes('#headerNotifBtn') && Boolean(notifOpenedFromDrawer && notifOpenedFromDrawer.drawerClosed && notifOpenedFromDrawer.ddVis), { drawerOpenState, notifOpenedFromDrawer });
  } catch (e) {
    rec('F3', false, { err: String(e).split('\n')[0] });
  }

  // F4: Hero mobile
  rec('F4', m375.h1Count === 1 && m375.h1Lines <= 3 && m375.heights.hero <= 440 && (m375.heights.heroAside === null || m375.heights.heroAside <= 52), { h1Count: m375.h1Count, h1Lines: m375.h1Lines, heroH: m375.heights.hero, heroAsideH: m375.heights.heroAside });

  // F5: Trust bar mobile
  rec('F5', m375.heights.trust > 0 && m375.heights.trust <= 84, { trustH: m375.heights.trust });

  // F7: Standalone Topup Wizard (#nap)
  const f7State = await p.evaluate(() => {
    const nap = document.getElementById('nap');
    const wizard = document.getElementById('dthTopupWizard');
    const chip50 = nap?.querySelector('[data-amount="50000"]');
    const optDetails = nap?.querySelector('details.lh-opt-details');
    if (chip50) chip50.click();
    const pressed = chip50?.getAttribute('aria-pressed');
    const inputVal = document.getElementById('topupAmountInput')?.value || '';
    const activePane = () => {
      const pActive = [...(wizard?.querySelectorAll('[data-wizard-pane]') || [])].find((n) => !n.hidden);
      return pActive ? pActive.getAttribute('data-wizard-pane') : null;
    };
    document.getElementById('btnTopupNext1')?.click();
    const stepAfterNext1 = activePane();
    document.getElementById('btnTopupNext2')?.click();
    const stepAfterNext2 = activePane();
    document.getElementById('btnTopupBack3')?.click();
    const stepAfterBack3 = activePane();
    document.getElementById('btnTopupBack2')?.click();
    const stepAfterBack2 = activePane();
    return {
      napH: nap ? Math.round(nap.getBoundingClientRect().height) : 0,
      orderOk: m_order(),
      hasOptDetails: Boolean(optDetails),
      pressed,
      inputVal,
      stepAfterNext1,
      stepAfterNext2,
      stepAfterBack3,
      stepAfterBack2,
    };
    function m_order() {
      const pkr = document.getElementById('dthServicePicker');
      const nav = document.querySelector('.service-tabs-nav-shell');
      if (!pkr || !nap || !nav) return false;
      const py = pkr.getBoundingClientRect().top, ny = nap.getBoundingClientRect().top, ty = nav.getBoundingClientRect().top;
      return py < ny && ny < ty;
    }
  });
  rec('F7', f7State.napH > 0 && f7State.napH <= 380 && f7State.orderOk && f7State.pressed === 'true' && f7State.stepAfterNext1 === '2' && f7State.stepAfterNext2 === '3' && f7State.stepAfterBack3 === '2' && f7State.stepAfterBack2 === '1', f7State);

  // F6, F8, F10, F15: Service Picker -> Tab Switch -> Active #panel-locket -> Picker sync
  await p.click('#tab-locket');
  await p.waitForTimeout(300);
  const locketMob = await p.evaluate(() => {
    const vis = (e) => e && getComputedStyle(e).display !== 'none' && e.getBoundingClientRect().height > 0;
    const pl = document.getElementById('panel-locket');
    const pickerLocket = document.querySelector('#dthServicePicker [data-service="locket"], #dthServicePicker [data-tab="locket"], #dthServicePicker .lh-tile--active');
    const activeTiles = [...document.querySelectorAll('#dthServicePicker [aria-current="true"]')].map((e) => (e.getAttribute('data-service-card-tab') || e.textContent.replace(/\s+/g, ' ').trim()).slice(0, 40));
    const visPanels = [...document.querySelectorAll('[role="tabpanel"]')].filter(vis).map((e) => e.id);
    const locketSmallInputs = pl ? [...pl.querySelectorAll('input,select,textarea')].filter((e) => vis(e) && !['checkbox', 'radio', 'range', 'hidden'].includes(e.type)).map((e) => ({ id: e.id, fs: parseFloat(getComputedStyle(e).fontSize) })).filter((x) => x.fs < 16) : [];
    const locketSmallTargets = pl ? [...pl.querySelectorAll('a,button,input,select,textarea,[role="button"]')].filter(vis).filter((e) => { const r = e.getBoundingClientRect(); return r.width < 44 || r.height < 44; }).map((e) => ({ tag: e.tagName, id: e.id, cls: String(e.className).slice(0, 30), w: Math.round(e.getBoundingClientRect().width), h: Math.round(e.getBoundingClientRect().height) })) : [];
    return {
      panelLocketH: pl ? Math.round(pl.getBoundingClientRect().height) : 0,
      docHWithLocket: document.documentElement.scrollHeight,
      overflowX: document.documentElement.scrollWidth - innerWidth,
      tabLocketSelected: document.getElementById('tab-locket')?.getAttribute('aria-selected'),
      pickerHasActive: Boolean(pickerLocket),
      activeTiles,
      visPanels,
      locketSmallInputs,
      locketSmallTargets: locketSmallTargets.slice(0, 10),
    };
  });

  // Also test clicking MXH tab via tab bar and checking sync + overflow
  await p.click('#tab-mxh');
  await p.waitForTimeout(250);
  const mxhMob = await p.evaluate(() => {
    const vis = (e) => e && getComputedStyle(e).display !== 'none' && e.getBoundingClientRect().height > 0;
    return {
      panelMxhH: Math.round(document.getElementById('panel-mxh')?.getBoundingClientRect().height || 0),
      overflowX: document.documentElement.scrollWidth - innerWidth,
      activeTiles: [...document.querySelectorAll('#dthServicePicker [aria-current="true"]')].map((e) => (e.getAttribute('data-service-card-tab') || e.textContent.replace(/\s+/g, ' ').trim()).slice(0, 40)),
      visPanels: [...document.querySelectorAll('[role="tabpanel"]')].filter(vis).map((e) => e.id),
    };
  });

  // Test Panel Top (leaderboard) & Panel VIP on mobile
  const secondaryPanelsMob = await p.evaluate(() => {
    const out = {};
    for (const tab of ['top', 'vip', 'lookup', 'giftcode', 'tools', 'guide']) {
      if (typeof window.switchTab === 'function') window.switchTab(tab);
      const pnl = document.getElementById('panel-' + tab);
      out[tab] = {
        h: pnl ? Math.round(pnl.getBoundingClientRect().height) : null,
        overflowX: document.documentElement.scrollWidth - innerWidth,
      };
    }
    if (typeof window.switchTab === 'function') window.switchTab('hotlike');
    return out;
  });

  rec('F6', m375.heights.picker > 0 && m375.heights.picker <= 420 && locketMob.activeTiles.some((t) => t.toLowerCase().includes('locket')), { pickerH: m375.heights.picker, activeTilesOnLocket: locketMob.activeTiles });
  const tabsAll48 = m375.tabs.length > 0 && m375.tabs.every((t) => t.h === 48);
  rec('F8', m375.heights.tabnav <= 56 && tabsAll48 && m375.heights.tabnavCV !== 'auto', { tabnavH: m375.heights.tabnav, cv: m375.heights.tabnavCV, tabs: m375.tabs });
  rec('F9', m375.heights.utility > 0 && m375.heights.utility <= 48, { utilityH: m375.heights.utility });
  rec('F10', locketMob.panelLocketH > 0 && locketMob.panelLocketH <= 900 && locketMob.overflowX === 0 && locketMob.locketSmallInputs.length === 0, locketMob);
  rec('F11', mxhMob.panelMxhH > 0 && mxhMob.overflowX === 0 && m375.overflowX === 0, { mxhMob, hotlikeOverflow: m375.overflowX });
  rec('F12', Object.values(secondaryPanelsMob).every((v) => v.overflowX === 0), secondaryPanelsMob);
  rec('F13', m375.heights.groups > 0 && m375.heights.groups <= 300, { groupsH: m375.heights.groups, khacH: m375.heights.khac, traCuuPlusKhac: m375.heights.traCuuPlusKhac });
  rec('F14', m375.heights.steps > 0 && m375.heights.steps <= 300 && m375.heights.tools > 0 && m375.heights.tools <= 320, { stepsH: m375.heights.steps, toolsH: m375.heights.tools });
  rec('F15', locketMob.activeTiles.some((t) => t.toLowerCase().includes('locket')) && mxhMob.activeTiles.some((t) => t.toLowerCase().includes('mạng xã hội') || t.toLowerCase().includes('mxh')), { locketTiles: locketMob.activeTiles, mxhTiles: mxhMob.activeTiles });
  rec('F16', m375.heights.stickyBar >= 52 && m375.heights.stickyBar <= 68 && !m375.footerStyle.footerCoveredBySticky && m375.footerStyle.stickyBtnsSmall === 0, m375.footerStyle);

  // F17: Bottom sheet <-> Toast collision guard
  const f17State = await p.evaluate(async () => {
    const sheet = document.getElementById('mobileBottomSheet');
    const toast = document.getElementById('liveTickerToast');
    if (!sheet) return { ok: false, reason: 'no sheet' };
    if (typeof window.openMobileBottomSheet === 'function') {
      window.openMobileBottomSheet('services');
    } else {
      sheet.hidden = false;
      sheet.classList.add('is-open');
      sheet.setAttribute('aria-hidden', 'false');
    }
    await new Promise((r) => setTimeout(r, 120));
    const hasBodyCls = document.body.classList.contains('lh-sheet-open');
    const toastHiddenWhileOpen = toast ? (getComputedStyle(toast).display === 'none' || getComputedStyle(toast).visibility === 'hidden' || parseFloat(getComputedStyle(toast).opacity) === 0) : true;
    if (typeof window.closeMobileBottomSheet === 'function') {
      window.closeMobileBottomSheet();
    } else {
      sheet.hidden = true;
      sheet.classList.remove('is-open');
      sheet.setAttribute('aria-hidden', 'true');
    }
    await new Promise((r) => setTimeout(r, 120));
    const removedBodyCls = !document.body.classList.contains('lh-sheet-open');
    return { hasBodyCls, toastHiddenWhileOpen, removedBodyCls };
  });
  rec('F17', f17State.hasBodyCls && f17State.toastHiddenWhileOpen && f17State.removedBodyCls, f17State);

  // F18: Footer contrast & mobile height
  const footerTextCR = contrastRatio(m375.footerStyle.textColor, m375.footerStyle.bg);
  const footerLinkCR = contrastRatio(m375.footerStyle.linkColor, m375.footerStyle.bg);
  rec('F18', m375.heights.footer > 0 && m375.heights.footer <= 340 && (footerTextCR === null || footerTextCR >= 4.5) && (footerLinkCR === null || footerLinkCR >= 4.5), { footerH: m375.heights.footer, bg: m375.footerStyle.bg, borderTop: m375.footerStyle.borderTop, textCR: footerTextCR, linkCR: footerLinkCR });

  // F19: Toast & FAB non-overlap check on 375px
  const f19State = await p.evaluate(() => {
    const fab = document.getElementById('dthAssistantLauncher');
    const bar = document.getElementById('dthMobileStickyBar');
    const fabR = fab ? fab.getBoundingClientRect() : null;
    const barR = bar ? bar.getBoundingClientRect() : null;
    const fabOverlapsBar = Boolean(fabR && barR && fabR.width > 0 && fabR.bottom > barR.top + 1);
    return {
      fabRect: fabR ? { x: Math.round(fabR.x), y: Math.round(fabR.y), w: Math.round(fabR.width), h: Math.round(fabR.height), bottom: Math.round(fabR.bottom) } : null,
      barTop: barR ? Math.round(barR.top) : null,
      fabOverlapsBar,
    };
  });
  rec('F19', !f19State.fabOverlapsBar, f19State);

  // F20: Manga click burst micro-effect
  const f20State = await p.evaluate(async () => {
    const btn = document.getElementById('heroPrimaryCta');
    if (!btn) return { ok: false };
    const r = btn.getBoundingClientRect();
    btn.dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true, clientX: r.left + r.width / 2, clientY: r.top + r.height / 2 }));
    await new Promise((res) => setTimeout(res, 60));
    const burstNow = document.querySelector('.lh-burst');
    const attrs = burstNow ? { ariaHidden: burstNow.getAttribute('aria-hidden'), pe: getComputedStyle(burstNow).pointerEvents, shards: burstNow.querySelectorAll('.lh-burst-shard').length } : null;
    await new Promise((res) => setTimeout(res, 500));
    const burstAfter = document.querySelector('.lh-burst');
    return { spawned: Boolean(burstNow), attrs, cleanedUp: !burstAfter };
  });
  rec('F20', f20State.spawned && f20State.attrs?.ariaHidden === 'true' && f20State.attrs?.pe === 'none' && f20State.cleanedUp, f20State);

  // F21: Light-only storefront lock when data-theme="dark"
  const f21State = await p.evaluate(() => {
    const prev = document.documentElement.getAttribute('data-theme');
    document.documentElement.setAttribute('data-theme', 'dark');
    const bodyBg = getComputedStyle(document.body).backgroundColor;
    const bodyColor = getComputedStyle(document.body).color;
    const heroBg = getComputedStyle(document.querySelector('.dth-ux-hero')).backgroundColor;
    if (prev === null) document.documentElement.removeAttribute('data-theme');
    else document.documentElement.setAttribute('data-theme', prev);
    return { bodyBg, bodyColor, heroBg };
  });
  const bodyLum = parseRgb(f21State.bodyBg) ? relLum(parseRgb(f21State.bodyBg)) : 0;
  const heroLum = parseRgb(f21State.heroBg) ? relLum(parseRgb(f21State.heroBg)) : 0;
  rec('F21', bodyLum > 0.7 && heroLum > 0.7, { ...f21State, bodyLum: Number(bodyLum.toFixed(2)), heroLum: Number(heroLum.toFixed(2)) });

  // F22: Mobile input font-size >= 16px
  rec('F22', m375.smallFontInputs.length === 0, { smallFontInputs: m375.smallFontInputs });

  // F23: smallTargets === 0 + M10 empty dead blocks + scroll-margin-top
  const smtOk = m375.scrollMargins.every((x) => !x.smt || parseInt(x.smt, 10) >= 80);
  rec('F23', m375.strictSmallTargetsCount === 0 && m375.emptyDeadBlocks.length === 0 && smtOk, { strictSmallTargetsCount: m375.strictSmallTargetsCount, strictSmallTargets: m375.strictSmallTargets, emptyDeadBlocks: m375.emptyDeadBlocks, scrollMargins: m375.scrollMargins });

  // Snapshot console errors BEFORE synthetic Break-UI 404 image injection
  mobErrsClean = [...mobErrs];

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

  // === DESKTOP 1440x900 CONTEXT ===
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
    const tabs = [...document.querySelectorAll('#mainServiceNav [role="tab"]')].map((e) => ({ id: e.id, h: Math.round(e.getBoundingClientRect().height) }));
    const stepsEl = document.querySelector('#headingHowToOrder')?.closest('section');
    const toolsEl = document.querySelector('#headingFeaturedTools')?.closest('section');
    const groupsEl = document.querySelector('.dth-service-groups');
    const footerEl = document.querySelector('footer.site-footer');
    // Z-index & stacking diagnostics + footer height culprit
    const zDiag = ['header.site-header', 'main#main-content', '#popupAnnouncementModal', '#dthMobileStickyBar', '#dthSideDrawer', '#mobileBottomSheet', '#liveTickerToast', '#dthAssistantLauncher', 'footer.site-footer'].map((sel) => {
      const n = document.querySelector(sel);
      if (!n) return { sel, missing: true };
      const s = getComputedStyle(n);
      return { sel, pos: s.position, z: s.zIndex, cv: s.contentVisibility, cis: s.containIntrinsicSize, minH: s.minHeight, h: Math.round(n.getBoundingClientRect().height), display: s.display };
    });
    const footerChildrenH = footerEl ? [...footerEl.children].map((c) => ({ cls: String(c.className).slice(0, 35), h: Math.round(c.getBoundingClientRect().height), minH: getComputedStyle(c).minHeight })) : [];

    return {
      docH: document.documentElement.scrollHeight,
      overflowX: document.documentElement.scrollWidth - innerWidth,
      zDiag,
      footerChildrenH,
      headerH: H(document.querySelector('header.site-header')),
      themeBtnVis: vis(el('btnThemeToggle')),
      stickyBarVis: vis(el('dthMobileStickyBar')),
      bannerH: H(el('lhAnnounceBanner')),
      bannerVis: vis(el('lhAnnounceBanner')),
      modalVisibleOnLoad: vis(el('popupAnnouncementModal')),
      heroH: H(document.querySelector('.dth-ux-hero')),
      heroAsideH: H(document.querySelector('.dth-ux-hero-aside')),
      trustH: H(el('dthTrustBar')),
      pickerH: H(el('dthServicePicker')),
      napH: H(el('nap')),
      tabnavH: H(document.querySelector('.service-tabs-nav-shell')),
      tabs,
      utilityH: H(el('utilityStripShell')),
      groupsH: H(groupsEl),
      stepsH: H(stepsEl),
      toolsH: H(toolsEl),
      footerH: H(document.querySelector('footer.site-footer')),
    };
  });

  await pd.click('#tab-locket');
  await pd.waitForTimeout(300);
  const dLocket = await pd.evaluate(() => ({
    panelLocketH: Math.round(document.getElementById('panel-locket')?.getBoundingClientRect().height || 0),
    docHWithLocket: document.documentElement.scrollHeight,
    overflowX: document.documentElement.scrollWidth - innerWidth,
  }));

  // Secondary routes sanity check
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

  report.details.d1440 = { ...d1440, ...dLocket };
  report.details.breakUi375 = breakUi375;
  report.details.routeChecks = routeChecks;
  report.consoleErrors.desktop1440 = deskErrs;

  // F24: Zero console errors + Break-UI + Secondary routes
  const routesOk = Object.values(routeChecks).every((r) => r.status === 200 && r.overflowX === 0);
  rec('F24', mobErrsClean.length === 0 && deskErrs.length === 0 && breakUi375.overflowX === 0 && d1440.overflowX === 0 && routesOk, { mobErrs: mobErrsClean, deskErrs, breakUi375, routesOk, routeChecks });

  await ctxDesk.close();
} finally {
  await browser.close();
}

console.log(JSON.stringify(report, null, 2));
