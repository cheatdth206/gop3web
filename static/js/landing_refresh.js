/* DTHub Landing Refresh — zero-dependency, event-delegated storefront behaviors */
(() => {
  "use strict";
  if (location.pathname.startsWith("/admin") || window.__dthLandingRefreshInit) return;
  window.__dthLandingRefreshInit = true;

  const BAN_KEY = "dth_announce_ban_ts";
  const BAN_TTL = 86400000;
  const BURST_SEL = "#heroPrimaryCta,.lh-btn--primary,.submit-btn,.btn-primary,#btnTopupNext1,#btnTopupConfirmSubmit";
  const doc = document;
  const $ = (id) => doc.getElementById(id);
  const mm = window.matchMedia ? (q) => window.matchMedia(q) : null;
  const mqDesk = mm && mm("(min-width: 768px)");
  const mqRed = mm && mm("(prefers-reduced-motion: reduce)");
  const isDesk = () => (mqDesk ? mqDesk.matches : innerWidth >= 768);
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
    const accs = doc.querySelectorAll("details.lh-footer-acc");
    if (!accs.length) return;
    const desk = isDesk();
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
    const sum = t.closest("details.lh-footer-acc > summary");
    if (sum && sum.parentElement) {
      if (isDesk()) { ev.preventDefault(); sum.parentElement.open = true; }
      else sum.parentElement.dataset.lhUserToggled = "1";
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
    syncPicker();
    obs($("mainServiceNav"), syncPicker, ["aria-selected", "class"], true);
    obs(doc.documentElement, syncPicker, ["data-active-tab"]);
    syncSheet();
    obs($("mobileBottomSheet"), syncSheet, ["hidden", "class", "style", "aria-hidden"]);
    syncNotifHost();
    obs($("headerNotifDropdown"), syncNotifHost, ["hidden"]);
    syncFooter();
    const onResize = () => { syncFooter(); syncNotifHost(); };
    if (mqDesk) (mqDesk.addEventListener ? mqDesk.addEventListener("change", onResize) : mqDesk.addListener?.(onResize));
    else addEventListener("resize", onResize, { passive: true });
    doc.addEventListener("click", onClick);
    doc.addEventListener("keydown", onKeydown);
  }

  if (doc.readyState === "loading") doc.addEventListener("DOMContentLoaded", init, { once: true });
  else {
    init();
    if (doc.readyState !== "complete") doc.addEventListener("DOMContentLoaded", syncFooter, { once: true });
  }
})();
