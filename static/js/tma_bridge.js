(() => {
  "use strict";

  const TELEGRAM_SDK_URL = "https://telegram.org/js/telegram-web-app.js";
  const TMA_FETCH_TIMEOUT_MS = 9000;
  let sdkLoading = false;
  let tmaInitialized = false;
  let tmaAuthRunning = false;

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

  function getLoginNextPath() {
    try {
      const raw = document.body && document.body.dataset ? document.body.dataset.nextPath : "";
      if (raw && raw.startsWith("/") && !raw.startsWith("//")) return raw;
    } catch {}
    return "/tai-khoan";
  }

  async function fetchWithTimeout(url, options, timeoutMs) {
    const ms = Number(timeoutMs) || TMA_FETCH_TIMEOUT_MS;
    if (typeof AbortController !== "function") {
      return fetch(url, options);
    }
    const ctrl = new AbortController();
    const timer = setTimeout(() => ctrl.abort(), ms);
    try {
      return await fetch(url, Object.assign({}, options || {}, { signal: ctrl.signal }));
    } finally {
      clearTimeout(timer);
    }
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
      // Ensure login fallbacks remain visible if Telegram SDK cannot be loaded
      if (!isInsideTma()) {
        toggleZaloVisibility(false);
      }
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

  function toggleZaloVisibility(inTma, options) {
    const opts = options || {};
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
    if (tmaBox && !opts.preserveTmaBox) {
      tmaBox.hidden = !hide;
    }
    document.documentElement.dataset.tma = hide ? "1" : "0";
  }

  function renderTmaStatus(state, message, tg) {
    const tmaBox = document.getElementById("tmaAutoLoginBox");
    if (!tmaBox) return;

    tmaBox.hidden = false;
    tmaBox.textContent = "";

    const msgEl = document.createElement("span");
    msgEl.textContent = message;
    tmaBox.appendChild(msgEl);

    if (state === "loading") {
      tmaBox.className = "dth-auth-alert dth-auth-alert--ok";
      tmaBox.setAttribute("role", "status");
      tmaBox.setAttribute("aria-live", "polite");
      return;
    }

    // Error state: show clear message + Retry button + reveal fallback login methods (Zalo/Email)
    tmaBox.className = "dth-auth-alert";
    tmaBox.setAttribute("role", "alert");
    tmaBox.setAttribute("aria-live", "assertive");

    const actions = document.createElement("div");
    actions.className = "dth-auth-alert-actions";

    const retryBtn = document.createElement("button");
    retryBtn.type = "button";
    retryBtn.id = "btnTmaRetry";
    retryBtn.className = "dth-btn-outline";
    retryBtn.textContent = "Thử lại";
    retryBtn.addEventListener("click", () => {
      const currentTg = tg || getTg();
      if (currentTg && typeof currentTg.initData === "string" && currentTg.initData.length > 10) {
        autoLoginTma(currentTg);
      } else {
        window.location.reload();
      }
    });

    actions.appendChild(retryBtn);
    tmaBox.appendChild(actions);
  }

  async function autoLoginTma(tg) {
    if (tmaAuthRunning) return false;
    tmaAuthRunning = true;
    renderTmaStatus("loading", "Đang xác thực tự động từ Telegram Mini App...", tg);

    try {
      // Check if shared session cookie already authenticated
      const meRes = await fetchWithTimeout(
        "/api/auth/me",
        { credentials: "same-origin" },
        TMA_FETCH_TIMEOUT_MS
      );
      const meData = await meRes.json().catch(() => ({}));
      if (meRes.ok && meData.authenticated) {
        if (window.location.pathname === "/dang-nhap") {
          window.location.replace(getLoginNextPath());
        }
        return true;
      }

      // Send signed initData to server with timeout (NEVER save token to localStorage)
      const res = await fetchWithTimeout(
        "/api/auth/telegram",
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          credentials: "same-origin",
          body: JSON.stringify({ initData: tg.initData }),
        },
        TMA_FETCH_TIMEOUT_MS
      );
      const data = await res.json().catch(() => ({}));
      if (res.ok && data.ok) {
        haptic("success");
        if (window.location.pathname === "/dang-nhap") {
          window.location.replace(getLoginNextPath());
        }
        return true;
      }
      haptic("error");
      const errMsg =
        (data && data.error) ||
        "Không thể xác thực tự động từ Telegram Mini App. Vui lòng thử lại hoặc đăng nhập bằng cách khác bên dưới.";
      toggleZaloVisibility(false, { preserveTmaBox: true });
      renderTmaStatus("error", errMsg, tg);
      return false;
    } catch (err) {
      haptic("error");
      const isTimeout = err && err.name === "AbortError";
      const errMsg = isTimeout
        ? "Xác thực Telegram Mini App quá thời gian phản hồi. Vui lòng thử lại hoặc đăng nhập bằng cách khác bên dưới."
        : "Không thể kết nối máy chủ để xác thực Telegram Mini App. Vui lòng thử lại hoặc đăng nhập bằng cách khác bên dưới.";
      toggleZaloVisibility(false, { preserveTmaBox: true });
      renderTmaStatus("error", errMsg, tg);
      return false;
    } finally {
      tmaAuthRunning = false;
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
    // Only hide Zalo when truly inside TMA with valid initData (never on editable query/hash signals alone)
    toggleZaloVisibility(inTma);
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
    autoLoginTma,
    init,
  };

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init, { once: true });
  } else {
    init();
  }
})();
