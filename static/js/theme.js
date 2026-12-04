(() => {
  const STORAGE_KEY = "dth_theme";
  const THEME_COLORS = {
    light: "#f8fafc",
    dark: "#09090b",
  };

  const ICONS = {
    sun: '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="4"/><path d="M12 2v2"/><path d="M12 20v2"/><path d="m4.93 4.93 1.41 1.41"/><path d="m17.66 17.66 1.41 1.41"/><path d="M2 12h2"/><path d="M20 12h2"/><path d="m6.34 17.66-1.41 1.41"/><path d="m19.07 4.93-1.41 1.41"/></svg>',
    moon: '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 3a6 6 0 0 0 9 9 9 9 0 1 1-9-9Z"/></svg>',
  };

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

  function saveTheme(theme) {
    try {
      localStorage.setItem(STORAGE_KEY, normalizeTheme(theme));
    } catch {
      // Ignore storage errors in restricted browsing contexts
    }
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

  function syncToggleButton(theme) {
    const button = document.getElementById("btnThemeToggle");
    if (!button) return;

    const isDark = normalizeTheme(theme) === "dark";
    const label = isDark ? "Chuyển sang chế độ sáng" : "Chuyển sang chế độ tối";

    button.innerHTML = isDark ? ICONS.sun : ICONS.moon;
    button.setAttribute("aria-label", label);
    button.setAttribute("aria-pressed", String(isDark));
    button.setAttribute("title", label);
  }

  function applyTheme(theme) {
    const mode = normalizeTheme(theme);
    document.documentElement.setAttribute("data-theme", mode);
    syncThemeColorMeta(mode);
    syncToggleButton(mode);
    return mode;
  }

  function toggleTheme() {
    const current = normalizeTheme(document.documentElement.getAttribute("data-theme"));
    const next = current === "dark" ? "light" : "dark";
    applyTheme(next);
    saveTheme(next);
    return next;
  }

  function initThemeToggle() {
    applyTheme(getSavedTheme());

    const button = document.getElementById("btnThemeToggle");
    if (!button || button.dataset.themeBound === "1") return;

    button.dataset.themeBound = "1";
    button.addEventListener("click", toggleTheme);
  }

  // Sync data-theme & meta immediately on script load
  applyTheme(getSavedTheme());

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", initThemeToggle, { once: true });
  } else {
    initThemeToggle();
  }

  window.addEventListener("storage", (event) => {
    if (event.key === STORAGE_KEY) {
      applyTheme(normalizeTheme(event.newValue));
    }
  });

  window.DTHTheme = {
    getSavedTheme,
    applyTheme,
    toggleTheme,
  };
})();
