(() => {
  "use strict";

  const TELEGRAM_SDK_URL = "https://telegram.org/js/telegram-web-app.js";
  let sdkLoading = false;
  let tmaInitialized = false;

  function rgbToHex(cssColor) {
    const raw = String(cssColor || "").trim();
    if (/^#[0-9a-f]{6}$/i.test(raw)) return raw;
    const m = raw.match(/rgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)/i);
    if (!m) return "";
    const toHex = (n) => Math.max(0, Math.min(255, Number(n))).toString(16).padStart(2, "0");
    return `#${toHex(m[1])}${toHex(m[2])}${toHex(m[3])}`;
  }

  function getTg() {
    return window.Telegram && window.Telegram.WebApp ? window.Telegram.WebApp : null;
  }

  function hasTelegramWebViewSignal() {
    try {
      const tg = getTg();
      if (tg && typeof tg.initData === "string" && tg.initData.length > 10) return true;
      const hashAndQuery = `${window.location.hash || ""}&${window.location.search || ""}`;
      if (/(?:^|[#&?])tgWebApp(?:Data|Version|Platform)=/i.test(hashAndQuery)) return true;
      if (typeof window.TelegramWebviewProxy !== "undefined") return true;
      if (window.external && typeof window.external.notify === "function") return true;
    } catch {}
    return false;
  }

  function isInsideTma() {
    const tg = getTg();
    return Boolean(tg && typeof tg.initData === "string" && tg.initData.length > 10);
  }

  function ensureTelegramSdkThenInit() {
    if (getTg() || sdkLoading) return;
    sdkLoading = true;
    const s = document.createElement("script");
    s.src = TELEGRAM_SDK_URL;
    s.async = true;
    s.onload = () => {
      sdkLoading = false;
      // Apply Telegram themeParams default if user has not saved an explicit override (Item A3)
      try {
        if (!localStorage.getItem("dth:theme") && window.DTHTheme && typeof window.DTHTheme.applyTheme === "function") {
          window.DTHTheme.applyTheme(window.DTHTheme.getSavedTheme(), { emit: false });
        }
      } catch {}
      init();
    };
    s.onerror = () => {
      sdkLoading = false;
    };
    document.head.appendChild(s);
  }

  function syncTelegramChromeColors() {
    const tg = getTg();
    if (!tg) return;
    let hex = "";
    try {
      hex = rgbToHex(getComputedStyle(document.documentElement).getPropertyValue("--color-bg"));
      if (!hex && document.body) hex = rgbToHex(getComputedStyle(document.body).backgroundColor);
    } catch {}
    if (!hex) return;
    try {
      if (typeof tg.setHeaderColor === "function") tg.setHeaderColor(hex);
      if (typeof tg.setBackgroundColor === "function") tg.setBackgroundColor(hex);
    } catch {
      // Older Telegram clients may reject custom hex colors
    }
  }

  function haptic(kind) {
    const tg = getTg();
    if (!tg || !tg.HapticFeedback) return;
    try {
      if (kind === "success" || kind === "error" || kind === "warning") {
        tg.HapticFeedback.notificationOccurred(kind);
      } else {
        tg.HapticFeedback.impactOccurred("light");
      }
    } catch {
      // Ignore unsupported haptic API
    }
  }

  function toggleZaloVisibility(inTma) {
    const zaloOnlySelectors = ["#zaloLoginBlock", "#btnZaloLogin", "[data-zalo-only]", 'a[href^="/dang-nhap"]'];
    const hide = Boolean(inTma);
    zaloOnlySelectors.forEach((sel) => {
      document.querySelectorAll(sel).forEach((el) => {
        el.hidden = hide;
        if (hide) {
          el.style.display = "none";
        } else {
          el.style.removeProperty("display");
        }
      });
    });
    const tmaBox = document.getElementById("tmaAutoLoginBox");
    if (tmaBox && hide) tmaBox.hidden = false;
    document.documentElement.dataset.tma = hide ? "1" : "0";
  }

  async function autoLoginTma(tg) {
    try {
      // Check if shared session cookie already authenticated
      const meRes = await fetch("/api/auth/me", { credentials: "same-origin" });
      const meData = await meRes.json().catch(() => ({}));
      if (meRes.ok && meData.authenticated) {
        if (window.location.pathname === "/dang-nhap") {
          window.location.replace("/tai-khoan");
        }
        return true;
      }

      // Send signed initData to server (NEVER save token to localStorage)
      const res = await fetch("/api/auth/telegram", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        credentials: "same-origin",
        body: JSON.stringify({ initData: tg.initData }),
      });
      const data = await res.json().catch(() => ({}));
      if (res.ok && data.ok) {
        haptic("success");
        if (window.location.pathname === "/dang-nhap") {
          window.location.replace("/tai-khoan");
        }
        return true;
      }
      haptic("error");
      return false;
    } catch {
      return false;
    }
  }

  function wireMainAndBackButtons(tg) {
    // Wire Telegram MainButton to primary CTA on current page
    const mainCta =
      document.getElementById("btnLookupSubmit") ||
      document.getElementById("btnTopupConfirmSubmit") ||
      document.getElementById("heroPrimaryCta");

    if (tg.MainButton && mainCta) {
      try {
        tg.MainButton.setText((mainCta.textContent || "Tiếp tục").trim().slice(0, 32));
        tg.MainButton.onClick(() => {
          haptic("impact");
          mainCta.click();
        });
        tg.MainButton.show();
      } catch {
        // Ignore if MainButton unavailable
      }
    }

    // Wire Telegram BackButton for multi-step wizard (#dthTopupWizard) or non-home pages
    if (tg.BackButton) {
      const syncBack = () => {
        const step2 = document.querySelector('#dthTopupWizard [data-wizard-pane="2"]:not([hidden])');
        const step3 = document.querySelector('#dthTopupWizard [data-wizard-pane="3"]:not([hidden])');
        const shouldShow = Boolean(step2 || step3 || window.location.pathname !== "/");
        try {
          if (shouldShow) tg.BackButton.show();
          else tg.BackButton.hide();
        } catch {}
      };
      try {
        tg.BackButton.onClick(() => {
          const step3 = document.querySelector('#dthTopupWizard [data-wizard-pane="3"]:not([hidden])');
          const step2 = document.querySelector('#dthTopupWizard [data-wizard-pane="2"]:not([hidden])');
          if (step3) {
            document.getElementById("btnTopupBack3")?.click();
            syncBack();
          } else if (step2) {
            document.getElementById("btnTopupBack2")?.click();
            syncBack();
          } else if (window.history.length > 1) {
            window.history.back();
          } else {
            window.location.href = "/";
          }
        });
      } catch {}
      document.addEventListener("click", () => setTimeout(syncBack, 50));
      syncBack();
    }
  }

  function init() {
    const hasSignal = hasTelegramWebViewSignal();
    const inTma = isInsideTma();
    toggleZaloVisibility(inTma || hasSignal);
    if (!inTma) {
      if (hasSignal && !getTg()) {
        ensureTelegramSdkThenInit();
      }
      return;
    }
    if (tmaInitialized) return;
    tmaInitialized = true;

    const tg = getTg();
    try {
      if (typeof tg.ready === "function") tg.ready();
      if (typeof tg.expand === "function") tg.expand();
      if (typeof tg.disableVerticalSwipes === "function") tg.disableVerticalSwipes();
    } catch {
      // Ignore client version differences
    }

    const activeTheme = document.documentElement.dataset.theme || "light";
    syncTelegramChromeColors(activeTheme);
    window.addEventListener("dth:themechange", (e) => {
      syncTelegramChromeColors(e && e.detail ? e.detail.theme : document.documentElement.dataset.theme);
    });

    wireMainAndBackButtons(tg);
    autoLoginTma(tg);
  }

  window.DTHTelegram = {
    isInsideTma,
    hasTelegramWebViewSignal,
    syncTelegramChromeColors,
    haptic,
    init,
  };

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init, { once: true });
  } else {
    init();
  }
})();
