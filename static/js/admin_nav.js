/* ==========================================================================
   DTHub Admin — Navigation Engine
   1. Sidebar 4 nhóm đóng/mở (ghi nhớ trạng thái, luôn mở nhóm đang xem)
   2. Tabs chuẩn cho mọi trang ([data-adm-tabs] + [data-adm-tab-panel])
   3. Bảng gọn 6 cột trên PC ([data-compact-cols] + th[data-col-secondary])
   4. Bottom nav mobile: badge Đơn Chờ + menu nhanh MXH/Locket
   5. Hàng đợi "Đơn đang chờ — tất cả dịch vụ" trên Tổng Quan
   ========================================================================== */
(function () {
  "use strict";

  const GROUP_STATE_KEY = "dth_admin_sidebar_groups";
  const TAB_STATE_PREFIX = "dth_admin_tab_";

  function safeGet(key) {
    try {
      return localStorage.getItem(key);
    } catch (_) {
      return null;
    }
  }

  function safeSet(key, val) {
    try {
      localStorage.setItem(key, val);
    } catch (_) {}
  }

  // ---------------------------------------------------------------------------
  // 1. Sidebar groups
  // ---------------------------------------------------------------------------
  function readGroupState() {
    try {
      const raw = JSON.parse(safeGet(GROUP_STATE_KEY) || "{}");
      return raw && typeof raw === "object" ? raw : {};
    } catch (_) {
      return {};
    }
  }

  function setGroupOpen(group, open) {
    const btn = group.querySelector(".sidebar-group-toggle");
    const body = group.querySelector(".sidebar-group-body");
    if (!btn || !body) return;
    btn.setAttribute("aria-expanded", open ? "true" : "false");
    body.hidden = !open;
  }

  function syncGroupBadge(group) {
    const badge = group.querySelector("[data-group-badge]");
    if (!badge) return;
    let total = 0;
    group.querySelectorAll(".sidebar-group-body .badge-count, .sidebar-group-body .tab-count").forEach((el) => {
      if (el.hasAttribute("data-subset-badge")) return;
      total += Math.max(0, Math.round(Number(el.getAttribute("data-count") ?? el.textContent) || 0));
    });
    badge.textContent = String(total);
    badge.classList.toggle("is-zero", total <= 0);
  }

  function initSidebarGroups() {
    const groups = Array.from(document.querySelectorAll(".sidebar-group[data-sidebar-group]"));
    if (!groups.length) return;
    const state = readGroupState();

    groups.forEach((group) => {
      const name = group.dataset.sidebarGroup;
      const hasActive = Boolean(group.querySelector(".sidebar-tab.active"));
      const defaultOpen = group.dataset.defaultOpen === "1";
      let open = Object.prototype.hasOwnProperty.call(state, name) ? Boolean(state[name]) : defaultOpen;
      if (hasActive) open = true;
      setGroupOpen(group, open);

      const btn = group.querySelector(".sidebar-group-toggle");
      btn?.addEventListener("click", () => {
        const next = btn.getAttribute("aria-expanded") !== "true";
        setGroupOpen(group, next);
        const st = readGroupState();
        st[name] = next;
        safeSet(GROUP_STATE_KEY, JSON.stringify(st));
      });

      syncGroupBadge(group);
      if (typeof MutationObserver !== "undefined") {
        const mo = new MutationObserver(() => syncGroupBadge(group));
        group.querySelectorAll(".badge-count, .tab-count").forEach((el) => {
          mo.observe(el, { childList: true, characterData: true, subtree: true, attributes: true, attributeFilter: ["data-count"] });
        });
      }
    });

    // Cuộn mục đang xem vào giữa vùng menu (không nhảy cả trang)
    const nav = document.getElementById("adminSidebarNav");
    const activeTab = nav?.querySelector(".sidebar-tab.active");
    if (nav && activeTab) {
      const navRect = nav.getBoundingClientRect();
      const tabRect = activeTab.getBoundingClientRect();
      if (tabRect.bottom > navRect.bottom - 8 || tabRect.top < navRect.top + 8) {
        nav.scrollTop += tabRect.top - navRect.top - nav.clientHeight / 2 + tabRect.height / 2;
      }
    }
  }

  // ---------------------------------------------------------------------------
  // 2. Tabs
  // ---------------------------------------------------------------------------
  const tabControllers = [];

  function panelTabs(panel) {
    return String(panel.dataset.admTabPanel || "")
      .split(/\s+/)
      .map((t) => t.trim())
      .filter(Boolean);
  }

  function createTabController(nav) {
    const key = nav.dataset.admTabs || "page";
    const scope = nav.closest(".admin-panel") || document.getElementById("adminMainContent") || document;
    const buttons = Array.from(nav.querySelectorAll("[data-adm-tab]"));
    if (!buttons.length) return null;
    const names = buttons.map((b) => b.dataset.admTab);

    const getPanels = () =>
      Array.from(scope.querySelectorAll("[data-adm-tab-panel]")).filter((p) => !nav.contains(p));

    function activate(name, opts = {}) {
      if (!names.includes(name)) name = names[0];
      buttons.forEach((btn) => {
        const on = btn.dataset.admTab === name;
        btn.classList.toggle("is-active", on);
        btn.setAttribute("aria-selected", on ? "true" : "false");
        btn.tabIndex = on ? 0 : -1;
      });
      getPanels().forEach((panel) => {
        panel.classList.toggle("adm-tab-hidden", !panelTabs(panel).includes(name));
      });
      nav.dataset.activeTab = name;
      if (opts.persist !== false) safeSet(TAB_STATE_PREFIX + key, name);
      if (opts.updateHash) {
        try {
          history.replaceState(null, "", `${location.pathname}${location.search}#tab-${name}`);
        } catch (_) {}
      }
      if (opts.focus) buttons.find((b) => b.dataset.admTab === name)?.focus();
      window.dispatchEvent(new Event("resize"));
      window.dispatchEvent(new CustomEvent("admin:tab-change", { detail: { key, tab: name } }));
      return name;
    }

    function tabForHash(hash) {
      const raw = String(hash || "").replace(/^#/, "");
      if (!raw) return null;
      if (raw.startsWith("tab-") && names.includes(raw.slice(4))) return { tab: raw.slice(4), target: null };
      let target = null;
      try {
        target = document.getElementById(decodeURIComponent(raw));
      } catch (_) {
        target = document.getElementById(raw);
      }
      if (!target || !scope.contains(target)) return null;
      let node = target.closest("[data-adm-tab-panel]");
      let candidates = null;
      while (node) {
        const list = panelTabs(node).filter((t) => names.includes(t));
        candidates = candidates ? candidates.filter((t) => list.includes(t)) : list;
        node = node.parentElement ? node.parentElement.closest("[data-adm-tab-panel]") : null;
      }
      if (!candidates || !candidates.length) return null;
      return { tab: candidates[0], target };
    }

    function handleHash(scroll) {
      const res = tabForHash(location.hash);
      if (!res) return false;
      activate(res.tab, { persist: true });
      if (scroll && res.target) {
        requestAnimationFrame(() => {
          res.target.scrollIntoView({ behavior: "smooth", block: "start" });
        });
      }
      return true;
    }

    buttons.forEach((btn, idx) => {
      btn.setAttribute("role", "tab");
      btn.addEventListener("click", () => activate(btn.dataset.admTab, { updateHash: true }));
      btn.addEventListener("keydown", (e) => {
        if (e.key !== "ArrowRight" && e.key !== "ArrowLeft" && e.key !== "Home" && e.key !== "End") return;
        e.preventDefault();
        let next = idx;
        if (e.key === "ArrowRight") next = (idx + 1) % buttons.length;
        if (e.key === "ArrowLeft") next = (idx - 1 + buttons.length) % buttons.length;
        if (e.key === "Home") next = 0;
        if (e.key === "End") next = buttons.length - 1;
        activate(buttons[next].dataset.admTab, { updateHash: true, focus: true });
      });
    });
    nav.setAttribute("role", "tablist");

    if (!handleHash(true)) {
      // Thói quen vận hành thống nhất: các trang dịch vụ hằng ngày (có tab "orders" / Đơn hàng)
      // luôn mở mặc định vào tab "Đơn hàng" khi không có hash chỉ định (#tab=pricing, #sec-...).
      if (names.includes("orders")) {
        activate("orders", { persist: false });
      } else {
        const saved = safeGet(TAB_STATE_PREFIX + key);
        activate(saved && names.includes(saved) ? saved : names[0], { persist: false });
      }
    }

    return { key, activate, handleHash };
  }

  function initTabs() {
    document.querySelectorAll("[data-adm-tabs]").forEach((nav) => {
      const ctrl = createTabController(nav);
      if (ctrl) tabControllers.push(ctrl);
    });
    if (tabControllers.length) {
      window.addEventListener("hashchange", () => {
        tabControllers.forEach((c) => c.handleHash(true));
      });
    }
  }

  // ---------------------------------------------------------------------------
  // 3. Compact table columns (PC chỉ giữ 6 cột cốt lõi)
  // ---------------------------------------------------------------------------
  function applyCompactCols(table) {
    const ths = Array.from(table.querySelectorAll("thead th"));
    const secondary = new Set();
    ths.forEach((th, idx) => {
      if (th.hasAttribute("data-col-secondary")) {
        secondary.add(idx);
        th.classList.add("is-col-secondary");
      }
    });
    if (!secondary.size) return;
    table.querySelectorAll("tbody tr").forEach((tr) => {
      Array.from(tr.children).forEach((td, idx) => {
        if (td.tagName !== "TD" || td.hasAttribute("colspan")) return;
        td.classList.toggle("is-col-secondary", secondary.has(idx));
      });
    });
  }

  function initCompactTables() {
    document.querySelectorAll(".admin-table[data-compact-cols]").forEach((table) => {
      applyCompactCols(table);
      const tbody = table.querySelector("tbody");
      if (tbody && typeof MutationObserver !== "undefined") {
        new MutationObserver(() => applyCompactCols(table)).observe(tbody, { childList: true });
      }
      const wrap = table.closest(".admin-table-responsive, .table-responsive") || table;
      if (wrap.previousElementSibling && wrap.previousElementSibling.classList.contains("adm-cols-toolbar")) return;
      const bar = document.createElement("div");
      bar.className = "adm-cols-toolbar";
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "adm-cols-toggle";
      btn.setAttribute("aria-pressed", "false");
      const prefKey = `dth_admin_cols_${table.id || "table"}`;
      const render = (on) => {
        table.classList.toggle("is-show-all-cols", on);
        btn.setAttribute("aria-pressed", on ? "true" : "false");
        btn.innerHTML = on
          ? '<i class="fa-solid fa-compress" aria-hidden="true"></i> Thu gọn 6 cột chính'
          : '<i class="fa-solid fa-table-columns" aria-hidden="true"></i> Hiện đủ cột';
        window.dispatchEvent(new Event("resize"));
      };
      render(safeGet(prefKey) === "1");
      btn.addEventListener("click", () => {
        const next = !table.classList.contains("is-show-all-cols");
        safeSet(prefKey, next ? "1" : "0");
        render(next);
      });
      bar.appendChild(btn);
      wrap.parentNode.insertBefore(bar, wrap);
    });
  }

  // ---------------------------------------------------------------------------
  // 4. Bottom nav mobile
  // ---------------------------------------------------------------------------
  function initBottomNav() {
    const btn = document.getElementById("btnBottomNavServices");
    const pop = document.getElementById("mobileNavServicesPop");
    if (btn && pop) {
      const close = () => {
        pop.hidden = true;
        btn.setAttribute("aria-expanded", "false");
      };
      btn.addEventListener("click", (e) => {
        e.stopPropagation();
        const open = pop.hidden;
        pop.hidden = !open;
        btn.setAttribute("aria-expanded", open ? "true" : "false");
        if (open) pop.querySelector("a")?.focus();
      });
      document.addEventListener("click", (e) => {
        if (!pop.hidden && !pop.contains(e.target) && e.target !== btn) close();
      });
      document.addEventListener("keydown", (e) => {
        if (e.key === "Escape" && !pop.hidden) {
          close();
          btn.focus();
        }
      });
    }

    const src = document.getElementById("topbarPendingCount");
    const dst = document.getElementById("mobileNavPendingBadge");
    if (src && dst) {
      const sync = () => {
        const n = Math.max(0, Math.round(Number(src.textContent) || 0));
        dst.textContent = n > 99 ? "99+" : String(n);
        dst.classList.toggle("is-zero", n <= 0);
      };
      sync();
      if (typeof MutationObserver !== "undefined") {
        new MutationObserver(sync).observe(src, { childList: true, characterData: true, subtree: true });
      }
    }

    // Smoothly switch tab & scroll when tapping Tổng Quan / Đơn Chờ / Dòng Tiền while already on /admin
    const dashNavLinks = Array.from(
      document.querySelectorAll('.admin-mobile-bottom-nav a[href^="/admin#"]')
    );
    function syncMobileDashActive() {
      if (location.pathname !== "/admin" && location.pathname !== "/admin/") return;
      const h = (location.hash || "#tab-now").toLowerCase();
      dashNavLinks.forEach((link) => {
        const linkHash = (link.getAttribute("href") || "").split("#")[1] || "";
        const match =
          (linkHash === "dashpendingqueue" && h === "#dashpendingqueue") ||
          (linkHash === "tab-now" && h !== "#dashpendingqueue");
        link.classList.toggle("active", match);
      });
    }
    dashNavLinks.forEach((link) => {
      link.addEventListener("click", (e) => {
        if (location.pathname !== "/admin" && location.pathname !== "/admin/") return;
        const hashPart = (link.getAttribute("href") || "").split("#")[1];
        if (!hashPart) return;
        e.preventDefault();
        const dashCtrl = tabControllers.find((c) => c.key === "dashboard");
        if (dashCtrl) dashCtrl.activate("now", { persist: true });
        try {
          history.replaceState(null, "", `/admin#${hashPart}`);
        } catch (_) {}
        syncMobileDashActive();
        if (hashPart === "tab-now") {
          window.scrollTo({ top: 0, behavior: "smooth" });
        } else {
          const target = document.getElementById(hashPart);
          if (target) {
            requestAnimationFrame(() => {
              target.scrollIntoView({ behavior: "smooth", block: "start" });
            });
          }
        }
      });
    });
    window.addEventListener("hashchange", syncMobileDashActive);
    syncMobileDashActive();
  }

  // ---------------------------------------------------------------------------
  // 5. Hàng đợi đơn đang chờ — tất cả dịch vụ (Tổng Quan / tab Cần xử lý ngay)
  // ---------------------------------------------------------------------------
  const SERVICE_META = {
    chungsuc: { label: "Chung Sức LQ", icon: "fa-gamepad text-gold", href: "/admin/chungsuc" },
    hotlike: { label: "Tăng Hot", icon: "fa-fire text-warning", href: "/admin/hotlike" },
    locket: { label: "Locket Gold", icon: "fa-heart text-pink", href: "/admin/locket" },
    mxh: { label: "Mạng Xã Hội", icon: "fa-rocket text-cyan", href: "/admin/mxh" },
    premium: { label: "Chợ Premium", icon: "fa-crown text-gold", href: "/admin/premium" },
  };

  const PENDING_PAGE_SIZE = 60;

  function initPendingQueue() {
    const root = document.getElementById("dashPendingQueue");
    const C = window.AdminCore;
    if (!root || !C) return;
    const listEl = root.querySelector("[data-pending-list]");
    const chips = Array.from(root.querySelectorAll("[data-pending-status]"));
    const svcSelect = root.querySelector("[data-pending-service]");
    let current = (chips.find((c) => c.classList.contains("is-active")) || chips[0])?.dataset.pendingStatus || "PAID";
    let lastOrders = [];
    let shown = PENDING_PAGE_SIZE;
    let loadSeq = 0;

    const esc = (v) => (typeof C.escapeHtml === "function" ? C.escapeHtml(v) : String(v ?? ""));

    function render(orders) {
      if (!listEl) return;
      if (!orders.length) {
        listEl.innerHTML = '<div class="adm-pending-empty"><i class="fa-solid fa-mug-hot" aria-hidden="true"></i> Không còn đơn nào ở trạng thái này. Tuyệt vời!</div>';
        return;
      }
      listEl.innerHTML = orders
        .slice(0, shown)
        .map((o, idx) => {
          const meta = SERVICE_META[String(o.service_type || "").toLowerCase()] || { label: o.service_type || "Dịch vụ", icon: "fa-box" };
          const badge = typeof C.statusBadgeHtml === "function" ? C.statusBadgeHtml(o.status) : esc(o.status);
          const amount = typeof C.formatVND === "function" ? C.formatVND(o.amount) : esc(o.amount);
          const time = typeof C.formatTimeVN === "function" ? C.formatTimeVN(o.created_at_ms ?? o.created_at) : esc(o.created_at);
          return `
            <button type="button" class="adm-pending-card" data-pending-idx="${idx}" title="Mở chi tiết đơn #${esc(o.order_id)}">
              <span class="adm-pending-card-top">
                <span class="adm-pending-card-id">#${esc(o.order_id)}</span>
                ${badge}
              </span>
              <span class="adm-pending-card-pkg"><i class="fa-solid ${meta.icon}" aria-hidden="true"></i> ${esc(meta.label)} · ${esc(o.package_name || "")}</span>
              <span class="adm-pending-card-meta"><strong class="tabular-nums">${esc(amount)}</strong><span>${esc(time)}</span></span>
            </button>`;
        })
        .join("");
      if (orders.length > shown) {
        const rest = orders.length - shown;
        listEl.insertAdjacentHTML(
          "beforeend",
          `<button type="button" class="btn-admin-action adm-pending-more" data-pending-more>Xem thêm ${Math.min(rest, PENDING_PAGE_SIZE)} đơn (còn ${rest} đơn)</button>`
        );
      }
    }

    async function load() {
      // A filter picked while an earlier list is still loading wins over it.
      const seq = ++loadSeq;
      const status = current;
      if (listEl) listEl.innerHTML = '<div class="adm-pending-empty"><i class="fa-solid fa-spinner fa-spin" aria-hidden="true"></i> Đang tải đơn...</div>';
      try {
        const svc = svcSelect ? svcSelect.value : "all";
        const params = new URLSearchParams({ service: svc || "all" });
        if (current === "COST_UNKNOWN") {
          // Same period as the "Lãi Ròng" card, so the list has exactly the orders it counts.
          params.set("cost", "unknown");
          params.set("period", document.querySelector("#dashProfitPeriodTabs [data-profit-period].active")?.dataset.profitPeriod || "today");
        } else {
          params.set("status", current);
        }
        const data = await C.adminFetch(`/api/admin/orders?${params.toString()}`);
        if (seq !== loadSeq) return;
        const orders = Array.isArray(data && data.orders) ? data.orders : [];
        lastOrders = orders;
        shown = PENDING_PAGE_SIZE;
        const activeChip = chips.find((c) => c.dataset.pendingStatus === status);
        const cnt = activeChip?.querySelector(".adm-tab-count");
        if (cnt) cnt.textContent = orders.length > 499 ? "500+" : String(orders.length);
        render(orders);
      } catch (err) {
        if (seq !== loadSeq || (err && err.isAuthRedirect)) return;
        if (listEl) listEl.innerHTML = `<div class="adm-pending-empty">Không tải được danh sách đơn: ${esc((err && err.message) || "lỗi kết nối")}</div>`;
      }
    }

    chips.forEach((chip) => {
      chip.addEventListener("click", () => {
        current = chip.dataset.pendingStatus;
        chips.forEach((c) => {
          const on = c === chip;
          c.classList.toggle("is-active", on);
          c.setAttribute("aria-pressed", on ? "true" : "false");
        });
        load();
      });
    });
    svcSelect?.addEventListener("change", load);
    document.getElementById("dashProfitPeriodTabs")?.addEventListener("click", () => {
      if (current === "COST_UNKNOWN") setTimeout(load, 0);
    });
    root.querySelector("[data-pending-reload]")?.addEventListener("click", load);

    listEl?.addEventListener("click", (e) => {
      if (e.target.closest("[data-pending-more]")) {
        const firstNew = shown;
        shown += PENDING_PAGE_SIZE;
        render(lastOrders);
        listEl.querySelector(`[data-pending-idx="${firstNew}"]`)?.focus();
        return;
      }
      const card = e.target.closest("[data-pending-idx]");
      if (!card) return;
      const order = lastOrders[Number(card.dataset.pendingIdx)];
      if (order && typeof C.openOrderDetailModal === "function") C.openOrderDetailModal(order);
    });

    window.addEventListener("admin:data-refresh", () => load());
    load();
  }

  // ---------------------------------------------------------------------------
  function boot() {
    initSidebarGroups();
    initTabs();
    initCompactTables();
    initBottomNav();
    initPendingQueue();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", boot, { once: true });
  } else {
    boot();
  }

  window.AdminNav = {
    activateTab(key, name) {
      const ctrl = tabControllers.find((c) => c.key === key);
      return ctrl ? ctrl.activate(name, { updateHash: true }) : null;
    },
  };
})();
