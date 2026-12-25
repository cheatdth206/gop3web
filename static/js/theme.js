(() => {
  const STORAGE_KEY = "dth:theme";
  const THEMES = ["light", "dark", "anime-paper"];
  const TOGGLE_SELECTOR = "#btnThemeToggle, #adminThemeToggle, [data-theme-toggle]";

  const ACTION_LABEL = {
    light: "Chuyển sang giao diện sáng",
    dark: "Chuyển sang giao diện tối",
    "anime-paper": "Chuyển sang giao diện giấy Anime",
  };

  const BUTTON_TEXT = {
    light: "Giao diện sáng",
    dark: "Giao diện tối",
    "anime-paper": "Giấy Anime",
  };

  // Icons represent the active theme: sun (light), moon (dark), sakura blossom (anime-paper)
  const ICONS = {
    light:
      '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="4"/><path d="M12 2v2"/><path d="M12 20v2"/><path d="m4.93 4.93 1.41 1.41"/><path d="m17.66 17.66 1.41 1.41"/><path d="M2 12h2"/><path d="M20 12h2"/><path d="m6.34 17.66-1.41 1.41"/><path d="m19.07 4.93-1.41 1.41"/></svg>',
    dark:
      '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 3a6 6 0 0 0 9 9 9 9 0 1 1-9-9Z"/></svg>',
    "anime-paper":
      '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 3c1.8 2 2.4 4.2 0 6.5-2.4-2.3-1.8-4.5 0-6.5Z"/><path d="M20.5 9.5c-1.5 2.2-3.6 3.3-6.5 1.8 1.5-2.8 3.8-3 6.5-1.8Z"/><path d="M17.2 19.6c-2.6-.7-4.4-2.4-3.8-5.6 3.1.5 4.2 2.7 3.8 5.6Z"/><path d="M6.8 19.6c-.4-2.9.7-5.1 3.8-5.6.6 3.2-1.2 4.9-3.8 5.6Z"/><path d="M3.5 9.5c2.7-1.2 5-1 6.5 1.8-2.9 1.5-5 .4-6.5-1.8Z"/><circle cx="12" cy="12" r="1.4" fill="currentColor"/></svg>',
  };

  let listenerBound = false;
  let observerBound = false;
  let isSyncing = false;

  function isValidTheme(value) {
    return value === "light" || value === "dark" || value === "anime-paper";
  }

  function normalizePreference(value) {
    return value === "system" || isValidTheme(value) ? value : "light";
  }

  function normalizeTheme(value) {
    if (value === "system") {
      try { return window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light"; }
      catch { return "light"; }
    }
    if (isValidTheme(value)) return value;
    return "light";
  }

  function getStoredThemeRaw() {
    try {
      const val = localStorage.getItem(STORAGE_KEY);
      return val === "system" || isValidTheme(val) ? val : null;
    } catch {
      return null;
    }
  }

  function getDefaultTheme() {
    // Anime Giay is light by default (A11); never auto-switch to dark without explicit user choice.
    return "light";
  }

  function getSavedTheme() {
    const stored = getStoredThemeRaw();
    return stored || getDefaultTheme();
  }

  function getNextTheme(current) {
    const mode = normalizeTheme(current);
    const idx = THEMES.indexOf(mode);
    return THEMES[(idx + 1) % THEMES.length];
  }

  function getTheme() {
    const root = document.documentElement;
    if (root && root.dataset && isValidTheme(root.dataset.theme)) {
      return root.dataset.theme;
    }
    if (root && root.classList.contains("dark")) {
      return "dark";
    }
    if (document.body && document.body.classList.contains("dark-mode")) {
      return "dark";
    }
    return normalizeTheme(getSavedTheme());
  }

  function saveTheme(theme) {
    try {
      localStorage.setItem(STORAGE_KEY, normalizePreference(theme));
    } catch {
      // Ignore storage errors in restricted browsing contexts
    }
  }

  function resolveThemeBgColor(mode) {
    try {
      const val = getComputedStyle(document.documentElement)
        .getPropertyValue("--color-bg")
        .trim();
      if (val) return val;
    } catch {
      // Fallback below
    }
    if (mode === "dark") return "#111827";
    return mode === "anime-paper" ? "#FFF9EC" : "#FFFFFF";
  }

  function cssColorToHex(cssColor) {
    const raw = String(cssColor || "").trim();
    if (/^#[0-9a-f]{6}$/i.test(raw)) return raw;
    const m = raw.match(/rgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)/i);
    if (!m) return "";
    const toHex = (n) => Math.max(0, Math.min(255, Number(n))).toString(16).padStart(2, "0");
    return `#${toHex(m[1])}${toHex(m[2])}${toHex(m[3])}`;
  }

  function syncThemeColorMeta(theme) {
    const mode = normalizeTheme(theme);
    const bgColor = resolveThemeBgColor(mode);
    let meta = document.querySelector('meta[name="theme-color"]');
    if (!meta && document.head) {
      meta = document.createElement("meta");
      meta.setAttribute("name", "theme-color");
      document.head.appendChild(meta);
    }
    if (meta && bgColor) {
      meta.setAttribute("content", bgColor);
    }
    // Keep Telegram Mini App header/background synced when running inside TMA
    try {
      const tg = window.Telegram && window.Telegram.WebApp;
      const hex = cssColorToHex(bgColor);
      if (tg && hex) {
        if (typeof tg.setHeaderColor === "function") tg.setHeaderColor(hex);
        if (typeof tg.setBackgroundColor === "function") tg.setBackgroundColor(hex);
      }
    } catch {
      // Ignore Telegram WebApp API errors on older clients
    }
  }

  function syncSingleToggleButton(button, mode) {
    const nextMode = getNextTheme(mode);
    const actionLabel = ACTION_LABEL[nextMode];
    const iconSvg = ICONS[mode] || ICONS.light;

    const iconSlot = button.querySelector("[data-theme-icon]");
    const labelSlot = button.querySelector("[data-theme-label]");

    if (iconSlot) {
      iconSlot.innerHTML = iconSvg;
    }
    if (labelSlot) {
      const customText =
        mode === "dark"
          ? labelSlot.dataset.themeLabelDark
          : mode === "anime-paper"
            ? labelSlot.dataset.themeLabelAnime
            : labelSlot.dataset.themeLabelLight;
      labelSlot.textContent = customText || BUTTON_TEXT[mode] || BUTTON_TEXT.light;
    }
    if (!iconSlot && !labelSlot) {
      button.innerHTML = iconSvg;
    }

    button.dataset.themeState = mode;
    button.dataset.themeNext = nextMode;
    button.setAttribute("aria-label", actionLabel);
    button.setAttribute("aria-pressed", String(mode === "dark"));
    button.setAttribute("title", actionLabel);
  }

  function syncToggleButtons(theme) {
    const mode = normalizeTheme(theme);
    const buttons = document.querySelectorAll(TOGGLE_SELECTOR);
    for (let i = 0; i < buttons.length; i += 1) {
      syncSingleToggleButton(buttons[i], mode);
    }
  }

  function emitThemeChange(theme, previous) {
    if (typeof window.CustomEvent !== "function") return;
    window.dispatchEvent(
      new CustomEvent("dth:themechange", {
        detail: {
          theme,
          previous: previous || null,
        },
      })
    );
  }

  function syncBodyClasses(isDark) {
    if (!document.body) return;
    document.body.classList.toggle("dark-mode", isDark);
  }

  function syncLazyAnimePaperStylesheet(mode) {
    try {
      const root = document.documentElement;
      const cssHref = root && root.dataset ? root.dataset.animePaperCss : "";
      if (!cssHref || !document.head) return;
      let link = document.getElementById("dthAnimePaperCss");
      const hasBasePaperCss = Array.from(document.querySelectorAll('link[rel="stylesheet"]')).some(el =>
        el !== link && /\/css\/theme-anime-giay\.css(?:[?#]|$)/.test(el.href || "")
      );
      // Eager links are the base stylesheet on many routes; never disable or
      // duplicate them. Only toggle the optional stylesheet that we own.
      if (hasBasePaperCss) {
        if (link) link.remove();
        return;
      }
      if (mode === "anime-paper") {
        if (!link) {
          link = document.createElement("link");
          link.id = "dthAnimePaperCss";
          link.rel = "stylesheet";
          link.href = cssHref;
          document.head.appendChild(link);
        } else {
          link.disabled = false;
        }
      } else if (link) {
        link.disabled = true;
      }
    } catch {
      // Ignore stylesheet injection errors
    }
  }

  function applyTheme(theme, options) {
    const opts = options || {};
    const root = document.documentElement;
    const isPaperOnly = root.dataset.bentoLight === "1";
    const requestedPref = normalizePreference(theme);
    const pref = opts.preservePreference
      ? normalizePreference(root.dataset.themePref || getSavedTheme())
      : requestedPref;
    const mode = isPaperOnly ? "light" : normalizeTheme(theme);
    const isDark = mode === "dark";
    const previous = root.dataset ? root.dataset.theme : root.getAttribute("data-theme");

    isSyncing = true;
    try {
      if (root.dataset.theme !== mode) {
        root.dataset.theme = mode;
      }
      root.dataset.themePref = pref;
      root.classList.toggle("dark", isDark);
      root.style.colorScheme = isDark ? "dark" : "light";
      syncLazyAnimePaperStylesheet(mode);
      syncBodyClasses(isDark);
      syncThemeColorMeta(mode);
      syncToggleButtons(isPaperOnly ? normalizeTheme(pref) : mode);
    } finally {
      isSyncing = false;
    }

    if (opts.emit !== false && previous && previous !== mode) {
      emitThemeChange(mode, previous);
    } else if (opts.forceEmit) {
      emitThemeChange(mode, previous);
    }

    return mode;
  }

  function setTheme(theme, options) {
    const opts = options || {};
    const mode = applyTheme(theme, {
      animate: Boolean(opts.animate),
      emit: opts.emit,
      forceEmit: Boolean(opts.forceEmit),
    });
    saveTheme(theme);
    // Notify settings widgets even if the effective palette is unchanged (e.g.
    // explicit light -> system while OS is already light).
    if (window.DTHA11yDisplay && typeof window.DTHA11yDisplay.syncControlStates === "function") {
      window.DTHA11yDisplay.syncControlStates();
    }
    return mode;
  }

  function resetTheme() {
    if (document.documentElement.dataset.bentoLight === "1") return applyTheme(getSavedTheme(), { animate: false, emit: false });
    try { localStorage.removeItem(STORAGE_KEY); } catch {}
    return applyTheme(getDefaultTheme(), { animate: false, emit: false });
  }

  function toggleTheme(options) {
    const opts = options || {};
    const current = document.documentElement.dataset.bentoLight === "1" ? getSavedTheme() : getTheme();
    const next = getNextTheme(current);
    return setTheme(next, {
      animate: opts.animate !== false,
      forceEmit: true,
    });
  }

  function handleDocumentClick(event) {
    const target = event.target;
    if (!target || typeof target.closest !== "function") return;
    const button = target.closest(TOGGLE_SELECTOR);
    if (!button) return;
    toggleTheme({ animate: true });
  }

  function handleDocumentKeydown(event) {
    if (event.key !== "Enter" && event.key !== " ") return;
    const target = event.target;
    if (!target || typeof target.closest !== "function") return;
    const toggle = target.closest(TOGGLE_SELECTOR);
    if (!toggle) return;
    if (toggle.tagName === "BUTTON") return; // Native <button> dispatches click on Enter/Space
    event.preventDefault();
    toggleTheme({ animate: true });
  }

  function initThemeObserver() {
    if (observerBound || typeof MutationObserver !== "function") return;
    observerBound = true;
    const root = document.documentElement;
    const observer = new MutationObserver((mutations) => {
      if (isSyncing) return;
      let targetMode = null;
      for (let i = 0; i < mutations.length; i += 1) {
        const m = mutations[i];
        if (m.target === root && m.attributeName === "data-theme") {
          targetMode = normalizeTheme(root.dataset.theme);
          break;
        }
        if (m.target === root && m.attributeName === "class") {
          if (root.dataset.theme === "anime-paper" && !root.classList.contains("dark")) {
            targetMode = "anime-paper";
          } else {
            targetMode = root.classList.contains("dark") ? "dark" : "light";
          }
        }
        if (document.body && m.target === document.body && m.attributeName === "class") {
          if (root.dataset.theme === "anime-paper" && !document.body.classList.contains("dark-mode")) {
            targetMode = "anime-paper";
          } else {
            targetMode = document.body.classList.contains("dark-mode") ? "dark" : "light";
          }
        }
      }
      if (!targetMode) return;
      const isDark = targetMode === "dark";
      const alreadySynced =
        root.dataset.theme === targetMode &&
        root.classList.contains("dark") === isDark &&
        (!document.body || document.body.classList.contains("dark-mode") === isDark);
      if (alreadySynced) return;
      applyTheme(targetMode, { animate: false, emit: true, preservePreference: true });
      observer.takeRecords();
    });
    if (root) {
      observer.observe(root, { attributes: true, attributeFilter: ["data-theme", "class"] });
    }
    if (document.body) {
      observer.observe(document.body, { attributes: true, attributeFilter: ["class"] });
    }
  }

  function initThemeToggle() {
    const mode = getTheme();
    syncBodyClasses(mode === "dark");
    syncThemeColorMeta(mode);
    syncToggleButtons(document.documentElement.dataset.bentoLight === "1" ? getSavedTheme() : mode);

    const buttons = document.querySelectorAll(TOGGLE_SELECTOR);
    for (let i = 0; i < buttons.length; i += 1) {
      buttons[i].dataset.themeBound = "1";
    }

    if (!listenerBound) {
      listenerBound = true;
      document.addEventListener("click", handleDocumentClick);
      document.addEventListener("keydown", handleDocumentKeydown);
    }

    // Follow OS changes only when the user explicitly selected the system preference.
    try {
      const mql = window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)");
      if (mql && typeof mql.addEventListener === "function") {
        mql.addEventListener("change", () => {
          if (getStoredThemeRaw() === "system") {
            applyTheme("system", { animate: false, emit: true });
          }
        });
      }
    } catch {
      // Ignore listener errors
    }

    initThemeObserver();
  }

  // Sync data-theme, colorScheme & meta immediately on script load without transition
  applyTheme(getSavedTheme(), { animate: false, emit: false });

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", initThemeToggle, { once: true });
  } else {
    initThemeToggle();
  }

  window.addEventListener("storage", (event) => {
    if (event.key === STORAGE_KEY || event.key === null) {
      const root = document.documentElement;
      const preference = event.newValue ? normalizePreference(event.newValue) : getDefaultTheme();
      // The fixed paper surface must still remember preference changes made
      // in another tab, without trying to darken the checkout controls.
      root.dataset.themePref = preference;
      applyTheme(preference, { animate: false });
      if (window.DTHA11yDisplay && typeof window.DTHA11yDisplay.syncControlStates === "function") {
        window.DTHA11yDisplay.syncControlStates();
      }
    }
  });

  window.DTHTheme = {
    STORAGE_KEY,
    THEMES,
    getSavedTheme,
    getDefaultTheme,
    getNextTheme,
    getTheme,
    setTheme,
    applyTheme,
    resetTheme,
    toggleTheme,
    syncToggleButtons,
    initThemeToggle,
  };
})();

// Orders remembered on this device: one list, dropped 30 days after it was last updated.
(function () {
  const KEY = "dth_recent_orders_v1";
  const LEGACY_KEYS = ["dth_my_orders", "dth_recent_orders", "dth_user_orders"];
  const TTL_MS = 30 * 24 * 60 * 60 * 1000;
  const MAX_ORDERS = 15;
  // Display choices and the admin's own settings are not customer data.
  const KEEP = /^dth(:theme|_theme|:font-scale|_currency(_v1)?|_utility_.*|_privacy_consent_v1|_admin_.*)$/;

  const codeOf = (order) => String((order && (order.order_code || order.order_id)) || "").trim().toUpperCase();
  const parse = (raw) => {
    try {
      const list = JSON.parse(raw || "[]");
      return Array.isArray(list) ? list.filter(codeOf) : [];
    } catch (_) { return []; }
  };

  function read() {
    try {
      const raw = localStorage.getItem(KEY);
      const legacy = LEGACY_KEYS.map((key) => localStorage.getItem(key)).filter((value) => value !== null);
      const now = Date.now();
      const seen = new Set();
      const orders = [raw, ...legacy].flatMap(parse).filter((order) => {
        const code = codeOf(order);
        if (seen.has(code)) return false;
        seen.add(code);
        // Rows saved before this version have no time: their 30 days start now.
        if (!(order.saved_at > 0 && order.saved_at <= now)) order.saved_at = now;
        return now - order.saved_at < TTL_MS;
      }).slice(0, MAX_ORDERS);
      if (raw !== null || legacy.length) write(orders, raw);
      return orders;
    } catch (_) { return []; }
  }

  function write(orders, current) {
    const next = JSON.stringify(orders.slice(0, MAX_ORDERS));
    if (!orders.length) localStorage.removeItem(KEY);
    else if (next !== current) localStorage.setItem(KEY, next);
    LEGACY_KEYS.forEach((key) => localStorage.removeItem(key));
  }

  window.dthRecentOrders = {
    read,
    save(order) {
      const code = codeOf(order);
      if (!code) return;
      try { write([{ ...order, saved_at: Date.now() }, ...read().filter((row) => codeOf(row) !== code)]); } catch (_) {}
    },
    remove(code) {
      const gone = String(code || "").trim().toUpperCase();
      try { write(read().filter((row) => codeOf(row) !== gone)); } catch (_) {}
    },
    clear() { try { write([]); } catch (_) {} },
  };

  // "Xóa dữ liệu trên thiết bị này": orders, cart, phone, email and caches kept by this browser.
  window.dthClearDeviceData = async function () {
    for (const store of [localStorage, sessionStorage]) {
      Object.keys(store).filter((key) => key.startsWith("dth") && !KEEP.test(key)).forEach((key) => store.removeItem(key));
    }
    const res = await fetch("/api/tra-cuu/clear", { method: "POST" });
    if (!res.ok) throw new Error("lookup session was not cleared");
  };

  read(); // expire and merge old lists even on pages that never show them
})();
