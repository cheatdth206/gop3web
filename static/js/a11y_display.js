(() => {
  "use strict";

  const THEME_KEY = "dth:theme";
  const SCALE_KEY = "dth:font-scale";
  const ALLOWED_THEMES = new Set(["system", "light", "dark"]);
  const ALLOWED_SCALES = ["1", "1.15", "1.3"];

  function parseHexRgb(hex) {
    const clean = String(hex || "").trim().replace(/^#/, "");
    if (!/^[0-9a-f]{6}$/i.test(clean)) return null;
    return [
      parseInt(clean.slice(0, 2), 16),
      parseInt(clean.slice(2, 4), 16),
      parseInt(clean.slice(4, 6), 16),
    ];
  }

  function relativeLuminance(rgb) {
    const lin = rgb.map((v) => {
      const c = v / 255;
      return c <= 0.03928 ? c / 12.92 : Math.pow((c + 0.055) / 1.055, 2.4);
    });
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2];
  }

  function contrastRatio(fgHex, bgHex) {
    const fg = parseHexRgb(fgHex);
    const bg = parseHexRgb(bgHex);
    if (!fg || !bg) return 0;
    const l1 = relativeLuminance(fg);
    const l2 = relativeLuminance(bg);
    return Number(((Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05)).toFixed(2));
  }

  function auditThemeContrast() {
    const darkPairs = [
      { label: "Dark text / canvas", fg: "#EDEAFF", bg: "#191640" },
      { label: "Dark text / surface", fg: "#EDEAFF", bg: "#221E4A" },
      { label: "Dark body / surface", fg: "#D6D1F7", bg: "#221E4A" },
      { label: "Dark muted / surface", fg: "#ABA4D8", bg: "#221E4A" },
      { label: "Dark faint / surface", fg: "#A49DD1", bg: "#221E4A" },
      { label: "Dark brand / surface", fg: "#8D83FF", bg: "#221E4A" },
      { label: "Dark success / surface", fg: "#4ADE80", bg: "#221E4A" },
      { label: "Dark warning / surface", fg: "#FBBF24", bg: "#221E4A" },
      { label: "Dark danger / surface", fg: "#FCA5A5", bg: "#221E4A" },
    ];
    const lightPairs = [
      { label: "Light text / paper", fg: "#14121F", bg: "#FBFAFF" },
      { label: "Light body / surface", fg: "#3C3856", bg: "#FFFFFF" },
      { label: "Light muted / surface", fg: "#6B6787", bg: "#FFFFFF" },
      { label: "Light faint / surface", fg: "#646080", bg: "#FFFFFF" },
      { label: "Light brand-ink / surface", fg: "#5246C4", bg: "#FFFFFF" },
    ];
    return [...darkPairs, ...lightPairs].map((p) => {
      const ratio = contrastRatio(p.fg, p.bg);
      return { ...p, ratio, passAA: ratio >= 4.5 };
    });
  }

  function isSystemDark() {
    return Boolean(window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches);
  }

  function getThemePreference() {
    try {
      const saved = window.localStorage.getItem(THEME_KEY);
      if (saved && ALLOWED_THEMES.has(saved)) return saved;
    } catch (_) {}
    return "light";
  }

  function resolveEffectiveTheme(pref) {
    const p = ALLOWED_THEMES.has(pref) ? pref : "light";
    if (p === "system") return isSystemDark() ? "dark" : "light";
    return p;
  }

  function applyTheme(pref, { persist = true } = {}) {
    const cleanPref = ALLOWED_THEMES.has(pref) ? pref : "light";
    const root = document.documentElement;
    const effective = root.dataset.bentoLight === "1" ? "light" : resolveEffectiveTheme(cleanPref);
    const isDark = effective === "dark";
    root.dataset.theme = effective;
    root.dataset.themePref = cleanPref;
    root.classList.toggle("dark", isDark);
    root.style.colorScheme = isDark ? "dark" : "light";
    const meta = document.querySelector('meta[name="theme-color"]');
    if (meta) meta.setAttribute("content", isDark ? "#111827" : "#FFFFFF");
    if (persist && root.dataset.bentoLight !== "1") {
      try {
        window.localStorage.setItem(THEME_KEY, cleanPref);
      } catch (_) {}
    }
    syncControlStates();
    return { pref: cleanPref, effective };
  }

  function getFontScale() {
    try {
      const raw = window.localStorage.getItem(SCALE_KEY);
      if (ALLOWED_SCALES.includes(raw)) return raw;
    } catch (_) {}
    return "1";
  }

  function applyFontScale(scale, { persist = true } = {}) {
    const clean = ALLOWED_SCALES.includes(String(scale)) ? String(scale) : "1";
    const pct = String(Math.round(Number(clean) * 100));
    const root = document.documentElement;
    root.style.setProperty("--font-scale", clean);
    root.dataset.fontScale = pct;
    if (persist) {
      try {
        window.localStorage.setItem(SCALE_KEY, clean);
      } catch (_) {}
    }
    syncControlStates();
    const fb = document.getElementById("a11yDisplayFeedback");
    if (fb && persist) {
      fb.hidden = false;
      fb.textContent = `Đã áp dụng cỡ chữ ${pct}% trên toàn bộ trang.`;
    }
    return { scale: clean, pct };
  }

  function cycleFontScale() {
    const cur = getFontScale();
    const idx = ALLOWED_SCALES.indexOf(cur);
    const next = ALLOWED_SCALES[(idx + 1) % ALLOWED_SCALES.length];
    return applyFontScale(next, { persist: true });
  }

  function syncControlStates() {
    const pref = getThemePreference();
    const scale = getFontScale();
    const pct = String(Math.round(Number(scale) * 100));

    document.querySelectorAll("[data-a11y-theme-opt]").forEach((btn) => {
      const active = btn.getAttribute("data-a11y-theme-opt") === pref;
      btn.classList.toggle("is-active", active);
      btn.setAttribute("aria-pressed", active ? "true" : "false");
    });

    document.querySelectorAll("[data-font-scale-opt]").forEach((btn) => {
      const active = btn.getAttribute("data-font-scale-opt") === scale;
      btn.classList.toggle("is-active", active);
      btn.setAttribute("aria-pressed", active ? "true" : "false");
    });

    const headerBtn = document.getElementById("btnHeaderFontScale");
    if (headerBtn) {
      headerBtn.setAttribute("aria-label", `Đổi cỡ chữ lớn (hiện tại ${pct}%)`);
      headerBtn.setAttribute("title", `Cỡ chữ: ${pct}% (bấm để đổi 100% / 115% / 130%)`);
      const lbl = headerBtn.querySelector("[data-font-scale-badge]");
      if (lbl) lbl.textContent = pct === "100" ? "A+" : `${pct}%`;
    }
  }

  function initA11yDisplay() {
    if (document.documentElement.dataset.dthA11yBound === "1") return;
    document.documentElement.dataset.dthA11yBound = "1";

    applyTheme(getThemePreference(), { persist: false });
    applyFontScale(getFontScale(), { persist: false });

    // React dynamically when OS theme changes if user selected "system"
    if (window.matchMedia) {
      try {
        const mq = window.matchMedia("(prefers-color-scheme: dark)");
        const onSysChange = () => {
          if (getThemePreference() === "system") {
            applyTheme("system", { persist: false });
          }
        };
        if (typeof mq.addEventListener === "function") mq.addEventListener("change", onSysChange);
        else if (typeof mq.addListener === "function") mq.addListener(onSysChange);
      } catch (_) {}
    }

    document.addEventListener("click", (ev) => {
      const target = ev.target && ev.target.closest
        ? ev.target.closest("#btnHeaderFontScale, [data-font-scale-opt], [data-a11y-theme-opt]")
        : null;
      if (!target) return;
      ev.preventDefault();
      if (target.id === "btnHeaderFontScale") {
        cycleFontScale();
        return;
      }
      if (target.hasAttribute("data-font-scale-opt")) {
        applyFontScale(target.getAttribute("data-font-scale-opt"), { persist: true });
        return;
      }
      if (target.hasAttribute("data-a11y-theme-opt")) {
        applyTheme(target.getAttribute("data-a11y-theme-opt"), { persist: true });
      }
    });

    // Dev-mode WCAG AA contrast audit log
    const host = (window.location && window.location.hostname) || "";
    if (host === "localhost" || host === "127.0.0.1" || window.__DTH_DEV_A11Y_LOG) {
      try {
        const report = auditThemeContrast();
        const failed = report.filter((r) => !r.passAA);
        console.info(`[DTHub A11y Contrast] ${report.length - failed.length}/${report.length} pairs pass WCAG AA (>= 4.5:1)`, report);
      } catch (_) {}
    }
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", initA11yDisplay, { once: true });
  } else {
    initA11yDisplay();
  }

  window.DTHA11yDisplay = {
    THEME_KEY,
    SCALE_KEY,
    ALLOWED_SCALES,
    contrastRatio,
    auditThemeContrast,
    getThemePreference,
    resolveEffectiveTheme,
    setTheme: (pref) => applyTheme(pref, { persist: true }),
    getFontScale,
    setFontScale: (s) => applyFontScale(s, { persist: true }),
    cycleFontScale,
  };
})();
