/* DTHub Landing Refresh */
(() => {
  "use strict";
  if (location.pathname.startsWith("/admin") || window.__dthLandingRefreshInit) return;
  window.__dthLandingRefreshInit = true;

  const BAN = "dth_announce_ban_ts", S2 = "lh-step2-open", S2N = "lh-step2-nap", S3 = "lh-step3-active";
  const BURST = "#heroPrimaryCta,.lh-btn--primary,.submit-btn,.btn-primary,#btnTopupNext1,#btnTopupConfirmSubmit";
  const TILE = "[data-service-card-tab],[data-tab-target],[data-tab],.dth-svc-card";
  const NAP = '[data-service-card-tab="nap"],[data-tab-target="nap"],[data-tab="nap"],#tab-nap,#drawer-tab-nap,a[href="#nap"],a[href="/#nap"]';
  const TAB_RE = /^(hotlike|chungsuc|locket|mxh|premium|nap|top|vip|giftcode|lookup|tools|guide)$/;
  const doc = document, $ = (id) => doc.getElementById(id);
  const mqR = window.matchMedia?.("(prefers-reduced-motion: reduce)");
  // A MediaQueryList answers without the forced layout that reading innerWidth causes.
  const mqM = window.matchMedia?.("(max-width: 768px)");
  const isD = () => mqM ? !mqM.matches : innerWidth > 768, isFD = isD;
  const isLand = () => !!(doc.body?.classList.contains("lh-landing-body") || doc.body?.dataset.lhRefresh === "1");
  const obs = (el, fn, attrs, sub) => el && typeof MutationObserver === "function" && new MutationObserver(fn).observe(el, { attributes: true, subtree: !!sub, attributeFilter: attrs });
  const tKey = (el) => (el.getAttribute("data-service-card-tab") || el.getAttribute("data-tab-target") || el.getAttribute("data-tab") || (el.getAttribute("onclick") || "").match(/'(\w+)'/)?.[1] || "").trim().toLowerCase();
  const nTab = (r) => { const s = String(r || "").trim().toLowerCase().replace(/^#/, ""); if (!s) return ""; const k = typeof window.normalizeTabKey === "function" ? window.normalizeTabKey(s) : s; return TAB_RE.test(k) ? k : ""; };
  const clearPanels = () => doc.querySelectorAll(".tab-content-panel").forEach((p) => p.style.removeProperty("display"));
  const resetStep1 = () => { doc.body?.classList.remove(S2, S2N, S3); clearPanels(); syncPicker(); try { window.syncMobileStickyCheckout?.(); } catch (_) {} };
  const getUrlTab = () => {
    if (typeof window.__dthInitialUrlTarget === "string") return nTab(window.__dthInitialUrlTarget);
    const sp = new URLSearchParams(location.search);
    return (sp.get("giftcode") || sp.get("gc")) ? "giftcode" : (nTab(sp.get("tab")) || nTab(location.hash));
  };
  const go = (el) => { if (el) try { el.scrollIntoView({ behavior: mqR?.matches ? "auto" : "smooth", block: "start" }); } catch (_) {} };
  let lastB = 0, curB = null, bT = 0, inSw = false;

  const hideM = (m) => { if (!m) return; m.style.display = "none"; m.classList.remove("active", "lh-modal-open"); m.setAttribute("aria-hidden", "true"); };
  const closeAnn = () => { try { window.closePopupAnnouncement?.(); } catch (_) {} hideM($("popupAnnouncementModal")); };
  const openM = () => { const m = $("popupAnnouncementModal"); if (!m) return; try { window.initPopupAnnouncementModalControls?.(); } catch (_) {} m.style.display = "flex"; m.classList.add("active", "lh-modal-open"); m.setAttribute("aria-hidden", "false"); try { m.querySelector(".btn-announcement-close,.modal-close-btn")?.focus(); } catch (_) {} };
  const closeDr = () => { try { window.closeDthSideDrawer?.(false); } catch (_) {} $("dthSideDrawer")?.classList.remove("is-open"); $("dthSideDrawerBackdrop")?.classList.remove("is-open"); doc.body?.classList.remove("dth-drawer-open"); };
  const showNap = () => { const n = $("nap"); if (!n) return; n.hidden = false; if (n.style.display === "none") n.style.removeProperty("display"); n.removeAttribute("aria-hidden"); };

  function initAnn() {
    const m = $("popupAnnouncementModal");
    if (m) { hideM(m); obs(m, () => { if (m.style.display === "none") hideM(m); }, ["style"]); }
    const b = $("lhAnnounceBanner");
    if (!b) return;
    let ts = 0;
    try { ts = Number(localStorage.getItem(BAN) || 0) || 0; } catch (_) {}
    // Shown by the server and hidden inline when dismissed; keep both in agreement.
    b.hidden = !($("announcementModalContent")?.textContent?.trim() && window.dthPopupAnnouncement?.enabled !== false && !(ts > 0 && Date.now() - ts < 86400000));
  }

  function syncPicker(exp) {
    const p = $("dthServicePicker");
    if (!p) return;
    const open = !isLand() || doc.body.classList.contains(S2);
    const homeNav = doc.querySelector("#dthMobileStickyBar.dth-native-home-nav");
    if (homeNav && isLand()) {
      homeNav.querySelectorAll("a").forEach(a => {
        const section = doc.body.dataset.homeSection;
        const selected = a.getAttribute("aria-label") === ((open && (nTab(exp) === "guide" || doc.documentElement.dataset.activeTab === "guide")) || section === "support" ? "Hỗ trợ" : open || section === "services" ? "Dịch vụ" : "Trang chủ");
        a.classList.toggle("is-active", selected);
        if (selected) a.setAttribute("aria-current", "page");
        else a.removeAttribute("aria-current");
      });
    }
    let key = open ? (nTab(exp) || (doc.body.classList.contains(S2N) ? "nap" : "")) : "";
    if (open && !key) {
      const t = $("mainServiceNav")?.querySelector('[role="tab"][aria-selected="true"],.service-tab-btn.active');
      key = nTab(t ? (t.getAttribute("data-tab") || String(t.id || "").replace(/^tab-/, "")) : doc.documentElement.getAttribute("data-active-tab"));
    }
    doc.body.classList.toggle("lh-non-checkout-step", ["giftcode","top","tools","guide","nap"].includes(key));
    p.querySelectorAll(TILE).forEach((el) => {
      const on = open && !el.classList.contains("is-maintenance") && el.getAttribute("data-service-state") !== "maintenance" && !!(key && nTab(tKey(el)) === key);
      el.classList.toggle("lh-tile--active", on);
      el.classList.toggle("is-selected", on);
      if (on) el.setAttribute("aria-current", "true"); else el.removeAttribute("aria-current");
    });
    // Keep the active service chip in view without moving the vertical page.
    if (open && !isD()) {
      const row = p.querySelector(".dth-svc-grid");
      const active = row?.querySelector(".lh-tile--active");
      if (row && active) {
        const left = active.getBoundingClientRect().left - row.getBoundingClientRect().left + row.scrollLeft;
        if (left < row.scrollLeft || left + active.offsetWidth > row.scrollLeft + row.clientWidth) {
          row.scrollLeft = Math.max(0, left - (row.clientWidth - active.offsetWidth) / 2);
        }
      }
    }
  }

  function syncStep3() {
    const pm = $("paymentModal");
    const on = !!(pm && !pm.hidden && pm.getAttribute("aria-hidden") !== "true" && pm.style.display !== "none" && (pm.classList.contains("active") || pm.style.display));
    doc.body?.classList.toggle(S3, on);
    const s2 = doc.querySelector('#lhStep2Bar [data-lh-flow-step="2"]'), s3 = doc.querySelector('#lhStep2Bar [data-lh-flow-step="3"]');
    if (s2) { s2.classList.toggle("is-done", on); s2.classList.toggle("is-current", !on); }
    s3?.classList.toggle("is-current", on);
  }

  function openStep2(tabName, opts) {
    if (!doc.body) return;
    const o = opts || {}, key = nTab(tabName) || "hotlike";
    // Bare home does not block on this panel-only stylesheet. Activate it
    // immediately on explicit MXH navigation, even before the window load.
    if (key === "mxh") {
      const mxhStyle = doc.querySelector("link[data-mxh-deferred]");
      if (mxhStyle) mxhStyle.media = "all";
    }
    if (doc.body.dataset.homeSection) {
      delete doc.body.dataset.homeSection;
      try { const u = new URL(location.href); u.searchParams.delete("view"); u.searchParams.delete("filter"); if (["#khac","#dthServicePicker"].includes(u.hash)) u.hash = ""; history.replaceState({}, "", u); } catch (_) {}
    }
    if (key === "lookup") {
      window.location.href = "/tra-cuu";
      return;
    }
    const isNap = key === "nap" && !!$("nap");
    doc.body.classList.add(S2);
    doc.body.classList.toggle(S2N, isNap);
    if (isNap) {
      showNap();
      clearPanels();
      [doc.documentElement, doc.body].forEach((e) => e.setAttribute("data-active-tab", "nap"));
      $("mainServiceNav")?.querySelectorAll('[role="tab"][data-tab],.service-tab-btn').forEach((b) => {
        const on = nTab(b.getAttribute("data-tab") || String(b.id || "").replace(/^tab-/, "")) === "nap";
        b.classList.toggle("active", on); b.setAttribute("aria-selected", String(on));
      });
      syncPicker("nap");
      try { window.syncMobileStickyCheckout?.(); const u = new URL(location.href); u.searchParams.set("tab", "nap"); history?.replaceState?.({}, "", u.toString()); } catch (_) {}
      if (o.scroll !== false) { go((!isD() && $("dthServicePicker")) || $("lhStep2Bar") || $("nap")); if (isD()) setTimeout(() => $("topupAmountInput")?.focus?.({ preventScroll: true }), 180); }
      return;
    }
    if (!o.skipSwitch && !inSw && typeof window.__dthOrigSwitchTab === "function") {
      inSw = true; window.__dthSuppressTabTopScroll = true;
      try { window.__dthOrigSwitchTab(key); } finally { window.__dthSuppressTabTopScroll = false; inSw = false; }
    }
    syncPicker(key);
    try { window.initStorefrontBoostKit?.(); } catch (_) {}
    if (o.scroll !== false) go((!isD() && $("dthServicePicker")) || $("lhStep2Bar") || $("mainServiceNav"));
  }

  const toHomeUrl = (st) => {
    try {
      const u = new URL(location.href);
      "view filter tab topic platform action tool subtool giftcode gc cart".split(" ").forEach((p) => u.searchParams.delete(p));
      if (u.hash) u.hash = "";
      u.pathname = "/";
      history?.replaceState?.(st, "", u.pathname + u.search + u.hash);
    } catch (_) {}
  };

  function closeStep2() {
    showHomeSection("services", true);
  }

  function wrapSw() {
    if (typeof window.switchTab !== "function" || window.__dthOrigSwitchTab) return;
    const orig = window.switchTab;
    window.__dthOrigSwitchTab = orig;
    window.switchTab = function (id) {
      if (!isLand() || inSw) return orig.apply(this, arguments);
      if (window.__dthBootSwitching) {
        const r = orig.apply(this, arguments);
        if (!getUrlTab()) resetStep1();
        return r;
      }
      const k = nTab(id);
      return k ? openStep2(k, { scroll: !window.__dthSuppressNextStep2Scroll }) : orig.apply(this, arguments);
    };
  }

  const syncNotif = () => {
    const w = $("headerNotifWrap"), b = $("headerNotifBtn"), d = $("headerNotifDropdown");
    if (!w || !d) return;
    if (!isD() && !d.hidden) { w.style.setProperty("display", "contents", "important"); b?.style.setProperty("display", "none", "important"); }
    else { w.style.removeProperty("display"); b?.style.removeProperty("display"); }
  };
  const syncSheet = () => { const s = $("mobileBottomSheet"); doc.body?.classList.toggle("lh-sheet-open", !!(s && !s.hidden && s.getAttribute("aria-hidden") !== "true" && s.style.display !== "none" && !s.classList.contains("hidden"))); };
  const syncFoot = () => { const dk = isFD(); doc.querySelectorAll("details.ct-footer-col,details.lh-footer-acc").forEach((d, i) => { d.dataset.ctUserToggled = "1"; if (dk) d.open = true; else if (d.dataset.lhUserToggled !== "1") d.open = false; }); };
  function compactSupplementaryInfo() {
    if (isD()) return;
    doc.querySelectorAll("details.lh-panel-prose-details").forEach(d => {
      if (d.dataset.nativeGuideInitialized === "1") return;
      d.dataset.nativeGuideInitialized = "1";
      d.open = false;
    });
  }

  function burst(btn, ev) {
    if (!doc.body || btn.disabled || mqR?.matches) return;
    const now = Date.now();
    if (now - lastB < 120) return;
    lastB = now; clearTimeout(bT); curB?.remove();
    const r = !ev?.clientX && !ev?.clientY ? btn.getBoundingClientRect?.() : null;
    const x = r ? r.left + r.width / 2 : (ev?.clientX || 0), y = r ? r.top + r.height / 2 : (ev?.clientY || 0);
    const box = doc.createElement("span");
    box.className = "lh-burst"; box.setAttribute("aria-hidden", "true");
    box.style.cssText = `position:fixed;left:${Math.round(x)}px;top:${Math.round(y)}px;pointer-events:none;z-index:90`;
    box.innerHTML = '<span class="lh-burst-ring"></span>' + '<span class="lh-burst-shard"></span>'.repeat(5);
    doc.body.appendChild(box); curB = box;
    bT = setTimeout(() => { box.remove(); curB = null; }, 420);
  }

  function onCap(ev) {
    const t = ev.target;
    if (!t?.closest || !isLand()) return;
    const stop = () => { ev.preventDefault(); ev.stopImmediatePropagation(); };
    const sectionLink = t.closest("[data-nav-services],[data-bento-support]");
    if (sectionLink && sectionLink.closest("#dthMobileStickyBar")) {
      stop();
      const section = sectionLink.hasAttribute("data-nav-services") ? "services" : "support";
      showHomeSection(section, true);
      return;
    }
    const cta = t.closest("#heroPrimaryCta");
    if (cta) {
      const h = (cta.getAttribute("href") || "").trim();
      if (h === "#nap" || h === "/#nap") { stop(); burst(cta, ev); openStep2("nap"); return; }
      if (h === "#dthServicePicker" || h === "/#dthServicePicker" || h === "/?view=services#dthServicePicker") { stop(); burst(cta, ev); showHomeSection("services", true); return; }
    }
    const tile = t.closest(TILE);
    if (tile && tile.closest("#dthServicePicker")) {
      if (t.closest("a[href]") || tile.classList.contains("is-maintenance") || tile.getAttribute("data-service-state") === "maintenance") return;
      const k = nTab(tKey(tile));
      if (k) { stop(); burst(tile, ev); openStep2(k); return; }
    }
    const nt = t.closest(NAP);
    if (nt && $("nap")) {
      stop();
      if (nt.closest("#dthSideDrawer")) closeDr();
      if (nt.closest("#mobileBottomSheet")) { try { window.closeMobileBottomSheet?.(); } catch (_) {} }
      if (nt.matches?.(BURST)) burst(nt, ev);
      openStep2("nap");
    }
  }

  function onClk(ev) {
    const t = ev.target;
    if (!t?.closest) return;
    if (t.closest("#lhStep2BackBtn")) { ev.preventDefault(); closeStep2(); return; }
    if (t.closest("[data-lh-close-announce]")) { ev.preventDefault(); const b = $("lhAnnounceBanner"); if (b) b.hidden = true; try { localStorage.setItem(BAN, String(Date.now())); } catch (_) {} return; }
    if (t.closest("[data-lh-open-announce]")) { ev.preventDefault(); openM(); return; }
    const px = t.closest("[data-lh-proxy-click]");
    if (px) { ev.preventDefault(); ev.stopPropagation(); const s = (px.getAttribute("data-lh-proxy-click") || "").trim(); closeDr(); if (s) setTimeout(() => { try { doc.querySelector(s)?.click(); } catch (_) {} }, 0); return; }
    const sum = t.closest("details.ct-footer-col > summary,details.lh-footer-acc > summary");
    if (sum?.parentElement) { const det = sum.parentElement; if (isFD()) { ev.preventDefault(); det.open = true; } else { det.dataset.lhUserToggled = "1"; if (ev.defaultPrevented) det.open = !det.open; } return; }
    if (t.id === "popupAnnouncementModal") { closeAnn(); return; }
    const btn = t.closest(BURST);
    if (btn) burst(btn, ev);
  }

  // Explicit service/support destinations survive a cross-page navigation, PWA
  // launch and back/forward; the view is not just a hash that can lose scroll.
  function showHomeSection(section, push) {
    const target = section === "support" ? $("khac") : $("dthServicePicker");
    if (!target) return;
    doc.body.dataset.homeSection = section;
    resetStep1();
    if (push) {
      const u = new URL(location.origin + "/");
      u.searchParams.set("view", section);
      u.hash = section === "support" ? "khac" : "dthServicePicker";
      history.pushState({}, "", u);
    }
    requestAnimationFrame(() => target.scrollIntoView({block:"start",behavior:"instant"}));
    syncPicker();
    doc.dispatchEvent(new CustomEvent("dth-home-section", {detail: section}));
  }
  window.dthShowHomeSection = showHomeSection;
  function requestedHomeSection() {
    const p = new URLSearchParams(location.search);
    if (p.get("tab") || p.get("cart") || p.get("giftcode") || p.get("gc")) return "";
    const v = p.get("view");
    return v === "support" || location.hash === "#khac" ? "support" :
      v === "services" || location.hash === "#dthServicePicker" ? "services" : "";
  }

  function init() {
    initAnn(); showNap(); wrapSw();
    if (isLand()) {
      const spInit = new URLSearchParams(location.search);
      const wantOpenCart = spInit.get("cart") === "open";
      const it = getUrlTab();
      if (it === "lookup") {
        window.location.replace("/tra-cuu");
        return;
      }
      if (it) {
        // Only open Step 2 when customer explicitly requested ?tab=<service>
        // bootstrapApp() may already have switched to this tab; do not load and lay it out twice.
        const booted = doc.documentElement.getAttribute("data-active-tab") === it && $("panel-" + it)?.getAttribute("aria-hidden") === "false";
        openStep2(it, { scroll: false, skipSwitch: booted });
      } else {
        // Home is distinct from the service catalogue.
        const section = requestedHomeSection();
        if (section) showHomeSection(section, false);
        else {
          doc.body.dataset.homeSection = "home";
          resetStep1();
          if (location.pathname === "/home" || wantOpenCart) toHomeUrl(null);
        }
      }
      if (wantOpenCart) {
        setTimeout(() => {
          try { window.openCartModal?.(); } catch (_) {}
        }, 80);
      }
      syncStep3();
      obs($("paymentModal"), syncStep3, ["style", "class", "aria-hidden", "hidden"]);
      addEventListener("popstate", () => {
        const section = requestedHomeSection();
        if (section) showHomeSection(section, false);
        else if (!new URLSearchParams(location.search).get("tab")) {doc.body.dataset.homeSection = "home";resetStep1();}
      });
      addEventListener("hashchange", () => {
        const h = location.hash;
        if (h === "#dthServicePicker" || h === "#khac") { if (!new URLSearchParams(location.search).get("tab")) showHomeSection(h === "#khac" ? "support" : "services", false); return; }
        const k = /^#tool-/i.test(h) ? "tools" : nTab(h);
        if (k === "lookup") { window.location.href = "/tra-cuu"; return; }
        if (k) openStep2(k);
      });
    }

    // Hero Quick Search: service keyword -> tab, info keyword -> page, real order code/phone -> /tra-cuu
    const heroSearchForm = $("heroQuickSearchForm");
    const heroSearchInput = $("heroQuickSearchInput");
    if (heroSearchForm && heroSearchInput && !heroSearchForm.dataset.bound) {
      heroSearchForm.dataset.bound = "1";
      heroSearchInput.addEventListener("paste", (event) => {
        const pasted = (event.clipboardData?.getData("text") || "").trim();
        if (!/^https?:\/\//i.test(pasted)) return;
        let host = "";
        try { host = new URL(pasted).hostname.toLowerCase(); } catch (_) { return; }
        if (["locket.cam","locket.link"].some(d => host === d || host.endsWith("." + d)) || window.detectMxhPlatformFromUrl?.(pasted)) {
          event.preventDefault(); heroSearchInput.value = pasted; heroSearchForm.requestSubmit();
        }
      });
      heroSearchForm.addEventListener("submit", (ev) => {
        ev.preventDefault();
        const q = String(heroSearchInput.value || "").trim();
        const oldFeedback = $("heroQuickSearchFeedback");
        if (oldFeedback) oldFeedback.textContent = "";
        if (!q) return;
        const ql = q.toLowerCase().replace(/đ/g, "d").normalize("NFD").replace(/[\u0300-\u036f]/g, "");
        if (/^https?:\/\//i.test(q)) {
          let host = "";
          try { host = new URL(q).hostname.toLowerCase(); } catch (_) {}
          const isLocket = ["locket.cam","locket.link"].some(d => host === d || host.endsWith("." + d));
          if (isLocket) {
            location.href = "/?tab=locket&prefill=" + encodeURIComponent(q.split("?")[0].split("#")[0]);
            return;
          }
          const platform = window.detectMxhPlatformFromUrl?.(q);
          if (platform) {
            const clean = window.extractCleanUrlClient?.(q, platform) || q;
            location.href = "/?tab=mxh&platform=" + encodeURIComponent(platform) + "&prefill=" + encodeURIComponent(clean);
            return;
          }
        }
        const kwMap = [
          [/\b(locket|lcoket|gold|dns|shadowrocket)\b/, "locket"],
          [/\b(chung\s*suc|cs)\b/, "chungsuc"],
          [/\b(hot|lien\s*quan|lq|like\s*lq)\b/, "hotlike"],
          [/\b(premium|canva|spotify|netflix|chatgpt|capcut)\b/, "premium"],
          [/\b(nap|vietqr|zalopay|vi)\b/, "nap"],
          [/\b(gift|qua|giftcode|code)\b/, "giftcode"],
          [/\b(top|xep\s*hang|dai\s*gia)\b/, "top"],
          [/\b(tiktok|facebook|instagram|follow|tim|view|like|sub|mxh|threads|youtube)\b/, "mxh"],
          [/\b(cong\s*cu|uid|affiliate|hoa\s*hong|shadowban|qr)\b/, "tools"],
        ];
        for (const [re, tabKey] of kwMap) {
          if (re.test(ql)) {
            openStep2(tabKey, { scroll: true });
            return;
          }
        }
        const PV = window.DTHPublicValidation;
        const info = PV?.findInfoShortcut(q);
        if (info) { location.href = info.url; return; }
        const order = PV?.parseOrderCode(q);
        if (order?.certain || PV?.isVietnamMobile(q, { rejectJunk: true })) {
          location.href = "/tra-cuu?order=" + encodeURIComponent(order?.code || q);
          return;
        }
        const overlay = $("dthCmdkOverlay") || doc.querySelector(".dth-cmdk-overlay");
        if (window.DTHCmdK?.open && overlay) {
          window.DTHCmdK.open(q);
        } else {
          let feedback = $("heroQuickSearchFeedback");
          if (!feedback) {
            feedback = doc.createElement("p");
            feedback.id = "heroQuickSearchFeedback";
            feedback.setAttribute("role", "status");
            feedback.setAttribute("aria-live", "polite");
            feedback.className = "dth-restock-feedback is-err";
            heroSearchForm.insertAdjacentElement("afterend", feedback);
          }
          feedback.textContent = "Không tìm thấy dịch vụ phù hợp. Thử Locket, TikTok, Liên Quân hoặc Premium.";
          if (order) {
            const link = doc.createElement("a");
            link.href = "/tra-cuu?order=" + encodeURIComponent(order.code);
            link.textContent = " Tra cứu đơn #" + order.code;
            feedback.appendChild(link);
          }
        }
      });
    }

    // 17 Free Tools Category Filter Chips
    const chipWrap = $("toolsStudioFilterChips");
    if (chipWrap && !chipWrap.dataset.bound) {
      chipWrap.dataset.bound = "1";
      chipWrap.addEventListener("click", (ev) => {
        const btn = ev.target && ev.target.closest ? ev.target.closest("[data-tool-cat]") : null;
        if (!btn) return;
        const cat = btn.getAttribute("data-tool-cat") || "all";
        chipWrap.querySelectorAll("[data-tool-cat]").forEach((b) => {
          const active = b === btn;
          b.classList.toggle("is-active", active);
          b.setAttribute("aria-pressed", active ? "true" : "false");
        });
        const pills = [...doc.querySelectorAll("#toolsStudioTabs [data-tool-cat]")];
        pills.forEach((pill) => {
          const show = cat === "all" || pill.getAttribute("data-tool-cat") === cat;
          pill.hidden = !show;
        });
        const shown = pills.filter((pill) => !pill.hidden);
        const active = shown.find((pill) => pill.getAttribute("aria-selected") === "true");
        if (!active && shown.length && typeof window.switchFreeToolTab === "function") {
          window.switchFreeToolTab(shown[0].dataset.subtool, { triggerEl: shown[0], userInitiated: true, scrollPill: true, syncUrl: true });
        }
      });
    }
    obs($("nap"), showNap, ["style", "hidden", "aria-hidden"]);
    syncPicker();
    try { window.refreshAllCurrencyDisplays?.(); } catch (_) {}
    obs($("mainServiceNav"), () => syncPicker(), ["aria-selected", "class"], true);
    obs(doc.documentElement, () => syncPicker(), ["data-active-tab"]);
    syncSheet(); obs($("mobileBottomSheet"), syncSheet, ["hidden", "class", "style", "aria-hidden"]);
    syncNotif(); obs($("headerNotifDropdown"), syncNotif, ["hidden"]);
    syncFoot(); compactSupplementaryInfo();
    // Keep horizontal scroll right-edge fade hint accurate on MXH pill bars
    ["mxhPlatformFilter", "mxhActionFilter"].forEach((id) => {
      const el = $(id);
      if (!el || el.dataset.fadeBound === "1") return;
      el.dataset.fadeBound = "1";
      const upd = () => el.classList.toggle("is-at-end", el.scrollWidth <= el.clientWidth + 2 || el.scrollLeft + el.clientWidth >= el.scrollWidth - 4);
      upd();
      el.addEventListener("scroll", upd, { passive: true });
      addEventListener("resize", upd, { passive: true });
    });
    addEventListener("resize", () => { syncFoot(); compactSupplementaryInfo(); syncNotif(); }, { passive: true });
    doc.addEventListener("click", onCap, true); doc.addEventListener("click", onClk);
    doc.addEventListener("keydown", (ev) => { if (ev.key === "Escape" && $("popupAnnouncementModal")?.classList.contains("lh-modal-open")) closeAnn(); });
  }

  window.openStep2 = openStep2; window.closeStep2 = closeStep2;
  if (doc.readyState === "loading") doc.addEventListener("DOMContentLoaded", init, { once: true });
  else { init(); if (doc.readyState !== "complete") doc.addEventListener("DOMContentLoaded", () => { wrapSw(); syncPicker(); syncFoot(); compactSupplementaryInfo(); }, { once: true }); }
})();
