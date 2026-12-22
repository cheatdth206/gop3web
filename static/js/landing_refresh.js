/* DTHub Landing Refresh — zero-dependency, event-delegated storefront behaviors */
(() => {
  "use strict";
  if (location.pathname.startsWith("/admin") || window.__dthLandingRefreshInit) return;
  window.__dthLandingRefreshInit = true;

  const BAN_KEY = "dth_announce_ban_ts";
  const BAN_TTL = 86400000;
  const BURST_SEL = "#heroPrimaryCta,.lh-btn--primary,.submit-btn,.btn-primary,#btnTopupNext1,#btnTopupConfirmSubmit";
  const FOOTER_ACC_SEL = "details.ct-footer-col,details.lh-footer-acc";
  const NAP_TRIGGER_SEL = '[data-service-card-tab="nap"],[data-tab-target="nap"],[data-tab="nap"],#tab-nap,#drawer-tab-nap,a[href="#nap"]';
  const doc = document;
  const $ = (id) => doc.getElementById(id);
  const mm = window.matchMedia ? (q) => window.matchMedia(q) : null;
  const mqDesk = mm && mm("(min-width: 768px)");
  const mqFooterDesk = mm && mm("(min-width: 1024px)");
  const mqRed = mm && mm("(prefers-reduced-motion: reduce)");
  const isDesk = () => (mqDesk ? mqDesk.matches : innerWidth >= 768);
  const isFooterDesk = () => (mqFooterDesk ? mqFooterDesk.matches : innerWidth >= 1024);
  const obs = (el, fn, attrs, sub) => el && typeof MutationObserver === "function" &&
    new MutationObserver(fn).observe(el, { attributes: true, subtree: !!sub, attributeFilter: attrs });
  const tabKey = (el) => (el.getAttribute("data-service-card-tab") || el.getAttribute("data-tab-target") || el.getAttribute("data-tab") || "").trim().toLowerCase();

  let lastBurst = 0;
  let activeBurst = null;
  let burstTimer = 0;

  function hideModal(m) {
    if (!m) return;
    m.style.display = "none";
    m.classList.remove("active", "lh-modal-open");
    m.setAttribute("aria-hidden", "true");
  }

  function openModal() {
    const m = $("popupAnnouncementModal");
    if (!m) return;
    try { if (typeof window.initPopupAnnouncementModalControls === "function") window.initPopupAnnouncementModalControls(); } catch (_) {}
    m.style.display = "flex";
    m.classList.add("active", "lh-modal-open");
    m.setAttribute("aria-hidden", "false");
    try { m.querySelector(".btn-announcement-close,.modal-close-btn")?.focus(); } catch (_) {}
  }

  function initAnnounce() {
    const m = $("popupAnnouncementModal");
    if (m) {
      hideModal(m);
      obs(m, () => {
        if (m.style.display === "none") {
          m.classList.remove("active", "lh-modal-open");
          m.setAttribute("aria-hidden", "true");
        }
      }, ["style"]);
    }
    const ban = $("lhAnnounceBanner");
    if (!ban) return;
    const c = $("announcementModalContent");
    const hasText = !!(c && c.textContent && c.textContent.trim());
    const enabled = !(window.dthPopupAnnouncement && window.dthPopupAnnouncement.enabled === false);
    let ts = 0;
    try { ts = Number(localStorage.getItem(BAN_KEY) || 0) || 0; } catch (_) {}
    ban.hidden = !(hasText && enabled && !(ts > 0 && Date.now() - ts < BAN_TTL));
  }

  function syncPicker() {
    const picker = $("dthServicePicker");
    if (!picker) return;
    const nav = $("mainServiceNav");
    const t = nav && nav.querySelector('[role="tab"][aria-selected="true"],.service-tab-btn.active');
    let key = t ? (t.getAttribute("data-tab") || String(t.id || "").replace(/^tab-/, "")).trim().toLowerCase() : "";
    if (!key) key = (doc.documentElement.getAttribute("data-active-tab") || doc.body?.getAttribute("data-active-tab") || "").trim().toLowerCase();
    if (!key) {
      const sel = picker.querySelector(".dth-svc-card.is-selected");
      if (sel) key = tabKey(sel);
    }
    picker.querySelectorAll("[data-service-card-tab],[data-tab-target],[data-tab],.dth-svc-card").forEach((el) => {
      const on = !!(key && tabKey(el) === key);
      el.classList.toggle("lh-tile--active", on);
      if (on) { if (el.getAttribute("aria-current") !== "true") el.setAttribute("aria-current", "true"); }
      else if (el.hasAttribute("aria-current")) el.removeAttribute("aria-current");
    });
  }

  function closeDrawer() {
    try { if (typeof window.closeDthSideDrawer === "function") window.closeDthSideDrawer(false); } catch (_) {}
    const d = $("dthSideDrawer");
    if (d && d.classList.contains("is-open")) {
      d.classList.remove("is-open");
      d.setAttribute("aria-hidden", "true");
      $("dthSideDrawerBackdrop")?.classList.remove("is-open");
      $("dthMenuToggleBtn")?.setAttribute("aria-expanded", "false");
      doc.body?.classList.remove("dth-drawer-open");
    }
  }

  function ensureNapVisible() {
    const nap = $("nap");
    if (!nap) return;
    if (nap.hidden) nap.hidden = false;
    if (nap.style.display === "none") nap.style.removeProperty("display");
    if (nap.getAttribute("aria-hidden") === "true") nap.removeAttribute("aria-hidden");
  }

  function ensureOneActivePanel() {
    const panels = doc.querySelectorAll('.tab-content-panel[role="tabpanel"]');
    if (!panels.length) return;
    for (let i = 0; i < panels.length; i += 1) {
      const p = panels[i];
      if (p.classList.contains("active") && !p.hidden && p.style.display !== "none") return;
    }
    const navTab = $("mainServiceNav")?.querySelector('[role="tab"][data-tab]:not([data-tab="nap"])');
    const fallbackKey = navTab?.getAttribute("data-tab") || String(panels[0].id || "").replace(/^panel-/, "");
    if (fallbackKey && typeof window.__dthOrigSwitchTab === "function") {
      try { window.__dthOrigSwitchTab(fallbackKey); } catch (_) {}
      return;
    }
    const first = panels[0];
    first.hidden = false;
    first.classList.add("active");
    first.style.setProperty("display", "block", "important");
    first.setAttribute("aria-hidden", "false");
  }

  function scrollToNap() {
    const nap = $("nap");
    if (!nap) return;
    ensureNapVisible();
    ensureOneActivePanel();
    try {
      nap.scrollIntoView({ behavior: mqRed && mqRed.matches ? "auto" : "smooth", block: "start" });
    } catch (_) {
      try { nap.scrollIntoView(); } catch (__) {}
    }
    setTimeout(() => {
      try { $("topupAmountInput")?.focus({ preventScroll: true }); } catch (_) {}
    }, 180);
  }

  function wrapSwitchTabForNap() {
    if (typeof window.switchTab !== "function" || window.__dthOrigSwitchTab) return;
    const orig = window.switchTab;
    window.__dthOrigSwitchTab = orig;
    window.switchTab = function (tabId) {
      if (String(tabId || "").trim().toLowerCase() === "nap" && $("nap")) {
        scrollToNap();
        return;
      }
      const res = orig.apply(this, arguments);
      ensureNapVisible();
      return res;
    };
  }

  function syncNotifHost() {
    const wrap = $("headerNotifWrap");
    const btn = $("headerNotifBtn");
    const drop = $("headerNotifDropdown");
    if (!wrap || !drop) return;
    if (!isDesk() && !drop.hidden) {
      wrap.style.setProperty("display", "contents", "important");
      if (btn) btn.style.setProperty("display", "none", "important");
    } else {
      wrap.style.removeProperty("display");
      if (btn) btn.style.removeProperty("display");
    }
  }

  function syncSheet() {
    if (!doc.body) return;
    const s = $("mobileBottomSheet");
    const open = !!(s && !s.hidden && s.getAttribute("aria-hidden") !== "true" && s.style.display !== "none" && !s.classList.contains("hidden"));
    doc.body.classList.toggle("lh-sheet-open", open);
  }

  function syncFooter() {
    const accs = doc.querySelectorAll(FOOTER_ACC_SEL);
    if (!accs.length) return;
    const desk = isFooterDesk();
    accs.forEach((d, i) => {
      d.dataset.ctUserToggled = "1";
      if (desk) { if (!d.open) d.open = true; }
      else if (d.dataset.lhUserToggled !== "1") {
        const want = i === 0;
        if (d.open !== want) d.open = want;
      }
    });
  }

  function spawnBurst(btn, ev) {
    if (!doc.body || btn.disabled || (mqRed && mqRed.matches)) return;
    const now = Date.now();
    if (now - lastBurst < 120) return;
    lastBurst = now;
    if (burstTimer) { clearTimeout(burstTimer); burstTimer = 0; }
    if (activeBurst && activeBurst.parentNode) activeBurst.parentNode.removeChild(activeBurst);

    let x = ev.clientX || 0;
    let y = ev.clientY || 0;
    if (!x && !y && btn.getBoundingClientRect) {
      const r = btn.getBoundingClientRect();
      x = r.left + r.width / 2;
      y = r.top + r.height / 2;
    }
    const box = doc.createElement("span");
    box.className = "lh-burst";
    box.setAttribute("aria-hidden", "true");
    box.style.cssText = `position:fixed;left:${Math.round(x)}px;top:${Math.round(y)}px;pointer-events:none;z-index:90`;
    box.innerHTML = '<span class="lh-burst-ring"></span>' + '<span class="lh-burst-shard"></span>'.repeat(5);
    doc.body.appendChild(box);
    activeBurst = box;
    burstTimer = setTimeout(() => {
      if (box.parentNode) box.parentNode.removeChild(box);
      if (activeBurst === box) activeBurst = null;
      burstTimer = 0;
    }, 420);
  }

  function onClickCapture(ev) {
    const t = ev.target;
    if (!t || typeof t.closest !== "function") return;
    const napTrig = t.closest(NAP_TRIGGER_SEL);
    if (napTrig && $("nap")) {
      ev.preventDefault();
      ev.stopImmediatePropagation();
      if (napTrig.closest("#dthSideDrawer")) closeDrawer();
      if (napTrig.closest("#mobileBottomSheet")) {
        try { if (typeof window.closeMobileBottomSheet === "function") window.closeMobileBottomSheet(); } catch (_) {}
      }
      if (napTrig.matches && napTrig.matches(BURST_SEL)) spawnBurst(napTrig, ev);
      scrollToNap();
    }
  }

  function onClick(ev) {
    const t = ev.target;
    if (!t || typeof t.closest !== "function") return;
    if (t.closest("[data-lh-close-announce]")) {
      ev.preventDefault();
      const ban = $("lhAnnounceBanner");
      if (ban) ban.hidden = true;
      try { localStorage.setItem(BAN_KEY, String(Date.now())); } catch (_) {}
      return;
    }
    if (t.closest("[data-lh-open-announce]")) { ev.preventDefault(); openModal(); return; }
    const proxy = t.closest("[data-lh-proxy-click]");
    if (proxy) {
      ev.preventDefault();
      ev.stopPropagation();
      const sel = (proxy.getAttribute("data-lh-proxy-click") || "").trim();
      closeDrawer();
      if (sel) setTimeout(() => { try { doc.querySelector(sel)?.click(); } catch (_) {} }, 0);
      return;
    }
    const sum = t.closest("details.ct-footer-col > summary,details.lh-footer-acc > summary");
    if (sum && sum.parentElement) {
      const det = sum.parentElement;
      if (isFooterDesk()) {
        ev.preventDefault();
        det.open = true;
      } else {
        det.dataset.lhUserToggled = "1";
        if (ev.defaultPrevented) det.open = !det.open;
      }
      return;
    }
    if (t.id === "popupAnnouncementModal") {
      try { if (typeof window.closePopupAnnouncement === "function") window.closePopupAnnouncement(); } catch (_) {}
      hideModal(t);
      return;
    }
    const btn = t.closest(BURST_SEL);
    if (btn) spawnBurst(btn, ev);
  }

  function onKeydown(ev) {
    if (ev.key !== "Escape") return;
    const m = $("popupAnnouncementModal");
    if (m && m.classList.contains("lh-modal-open")) {
      try { if (typeof window.closePopupAnnouncement === "function") window.closePopupAnnouncement(); } catch (_) {}
      hideModal(m);
    }
  }

  function init() {
    initAnnounce();
    ensureNapVisible();
    wrapSwitchTabForNap();
    obs($("nap"), ensureNapVisible, ["style", "hidden", "aria-hidden"]);
    syncPicker();
    obs($("mainServiceNav"), syncPicker, ["aria-selected", "class"], true);
    obs(doc.documentElement, syncPicker, ["data-active-tab"]);
    syncSheet();
    obs($("mobileBottomSheet"), syncSheet, ["hidden", "class", "style", "aria-hidden"]);
    syncNotifHost();
    obs($("headerNotifDropdown"), syncNotifHost, ["hidden"]);
    syncFooter();
    const onResize = () => { syncFooter(); syncNotifHost(); };
    if (mqDesk) (mqDesk.addEventListener ? mqDesk.addEventListener("change", syncNotifHost) : mqDesk.addListener?.(syncNotifHost));
    if (mqFooterDesk) (mqFooterDesk.addEventListener ? mqFooterDesk.addEventListener("change", syncFooter) : mqFooterDesk.addListener?.(syncFooter));
    addEventListener("resize", onResize, { passive: true });
    doc.addEventListener("click", onClickCapture, true);
    doc.addEventListener("click", onClick);
    doc.addEventListener("keydown", onKeydown);
  }

  if (doc.readyState === "loading") doc.addEventListener("DOMContentLoaded", init, { once: true });
  else {
    init();
    if (doc.readyState !== "complete") {
      doc.addEventListener("DOMContentLoaded", () => { syncFooter(); ensureNapVisible(); ensureOneActivePanel(); wrapSwitchTabForNap(); }, { once: true });
    }
  }
})();
