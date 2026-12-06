(() => {
  const STORAGE_KEY = "dth_theme";
  const TRANSITION_CLASS = "dth-theme-transition";
  const TRANSITION_STYLE_ID = "dth-theme-transition-style";
  const TRANSITION_DURATION_MS = 260;
  const TOGGLE_SELECTOR = "#btnThemeToggle, #adminThemeToggle, [data-theme-toggle]";

  const THEME_COLORS = {
    light: "#FFFFFF",
    dark: "#141310",
  };

  const ICONS = {
    sun: '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="4"/><path d="M12 2v2"/><path d="M12 20v2"/><path d="m4.93 4.93 1.41 1.41"/><path d="m17.66 17.66 1.41 1.41"/><path d="M2 12h2"/><path d="M20 12h2"/><path d="m6.34 17.66-1.41 1.41"/><path d="m19.07 4.93-1.41 1.41"/></svg>',
    moon: '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 3a6 6 0 0 0 9 9 9 9 0 1 1-9-9Z"/></svg>',
  };

  let transitionTimer = null;
  let listenerBound = false;
  let observerBound = false;
  let isSyncing = false;

  function normalizeTheme(value) {
    return value === "dark" ? "dark" : "light";
  }

  function getSavedTheme() {
    try {
      return normalizeTheme(localStorage.getItem(STORAGE_KEY));
    } catch {
      return "light";
    }
  }

  function getTheme() {
    const root = document.documentElement;
    if (root && root.dataset && root.dataset.theme) {
      return normalizeTheme(root.dataset.theme);
    }
    if (root && root.classList.contains("dark")) {
      return "dark";
    }
    if (document.body && document.body.classList.contains("dark-mode")) {
      return "dark";
    }
    return getSavedTheme();
  }

  function saveTheme(theme) {
    try {
      localStorage.setItem(STORAGE_KEY, normalizeTheme(theme));
    } catch {
      // Ignore storage errors in restricted browsing contexts
    }
  }

  function ensureTransitionStyles() {
    if (!document.head || document.getElementById(TRANSITION_STYLE_ID)) return;
    const style = document.createElement("style");
    style.id = TRANSITION_STYLE_ID;
    style.textContent = [
      "@media (prefers-reduced-motion: no-preference) {",
      `  html.${TRANSITION_CLASS},`,
      `  html.${TRANSITION_CLASS} *,`,
      `  html.${TRANSITION_CLASS} *::before,`,
      `  html.${TRANSITION_CLASS} *::after {`,
      `    transition: background-color ${TRANSITION_DURATION_MS}ms cubic-bezier(0.22, 1, 0.36, 1),`,
      `                color ${TRANSITION_DURATION_MS}ms cubic-bezier(0.22, 1, 0.36, 1),`,
      `                border-color ${TRANSITION_DURATION_MS}ms cubic-bezier(0.22, 1, 0.36, 1),`,
      `                box-shadow ${TRANSITION_DURATION_MS}ms cubic-bezier(0.22, 1, 0.36, 1) !important;`,
      "  }",
      "}",
    ].join("\n");
    document.head.appendChild(style);
  }

  function runSmoothTransition() {
    // Instant crisp Light/Dark switching (no sluggish 260ms universal transition lag)
  }

  function syncThemeColorMeta(theme) {
    const mode = normalizeTheme(theme);
    let meta = document.querySelector('meta[name="theme-color"]');
    if (!meta && document.head) {
      meta = document.createElement("meta");
      meta.setAttribute("name", "theme-color");
      document.head.appendChild(meta);
    }
    if (meta) {
      meta.setAttribute("content", THEME_COLORS[mode]);
    }
  }

  function syncSingleToggleButton(button, mode) {
    const isDark = mode === "dark";
    const actionLabel = isDark ? "Chuyển sang giao diện sáng" : "Chuyển sang giao diện tối";
    const actionButtonText = isDark ? "☀️ Giao diện sáng" : "🌙 Giao diện tối";

    const iconSlot = button.querySelector("[data-theme-icon]");
    const labelSlot = button.querySelector("[data-theme-label]");

    if (iconSlot) {
      iconSlot.innerHTML = isDark ? ICONS.sun : ICONS.moon;
    }
    if (labelSlot) {
      const customText = isDark
        ? labelSlot.dataset.themeLabelDark
        : labelSlot.dataset.themeLabelLight;
      labelSlot.textContent = customText || actionButtonText;
    }
    if (!iconSlot && !labelSlot) {
      button.innerHTML = isDark ? ICONS.sun : ICONS.moon;
    }

    button.dataset.themeState = mode;
    button.setAttribute("aria-label", actionLabel);
    button.setAttribute("aria-pressed", String(isDark));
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

  function applyTheme(theme, options) {
    const opts = options || {};
    const mode = normalizeTheme(theme);
    const isDark = mode === "dark";
    const root = document.documentElement;
    const previous = root.dataset ? root.dataset.theme : root.getAttribute("data-theme");

    if (opts.animate) {
      runSmoothTransition();
    }

    isSyncing = true;
    try {
      if (root.dataset.theme !== mode) {
        root.dataset.theme = mode;
      }
      root.classList.toggle("dark", isDark);
      root.style.colorScheme = mode;
      syncBodyClasses(isDark);
      syncThemeColorMeta(mode);
      syncToggleButtons(mode);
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
    saveTheme(mode);
    return mode;
  }

  function toggleTheme(options) {
    const opts = options || {};
    const current = getTheme();
    const next = current === "dark" ? "light" : "dark";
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
          targetMode = root.classList.contains("dark") ? "dark" : "light";
        }
        if (document.body && m.target === document.body && m.attributeName === "class") {
          targetMode = document.body.classList.contains("dark-mode") ? "dark" : "light";
        }
      }
      if (!targetMode) return;
      const isDark = targetMode === "dark";
      const alreadySynced =
        root.dataset.theme === targetMode &&
        root.classList.contains("dark") === isDark &&
        (!document.body || document.body.classList.contains("dark-mode") === isDark);
      if (alreadySynced) return;
      applyTheme(targetMode, { animate: false, emit: true });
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
    syncToggleButtons(mode);

    const buttons = document.querySelectorAll(TOGGLE_SELECTOR);
    for (let i = 0; i < buttons.length; i += 1) {
      buttons[i].dataset.themeBound = "1";
    }

    if (!listenerBound) {
      listenerBound = true;
      document.addEventListener("click", handleDocumentClick);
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
    if (event.key === STORAGE_KEY) {
      applyTheme(normalizeTheme(event.newValue), { animate: false });
    }
  });

  window.DTHTheme = {
    STORAGE_KEY,
    THEME_COLORS,
    getSavedTheme,
    getTheme,
    setTheme,
    applyTheme,
    toggleTheme,
    syncToggleButtons,
    initThemeToggle,
  };
})();
