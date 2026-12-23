(() => {
  "use strict";

  const DISMISS_KEY = "dth_pwa_install_dismissed_until";
  const DISMISS_DAYS = 7;
  const DISMISS_TTL_MS = DISMISS_DAYS * 24 * 60 * 60 * 1000;

  let deferredPrompt = null;

  function isStandalone() {
    try {
      return Boolean(
        (window.matchMedia && window.matchMedia("(display-mode: standalone)").matches) ||
          window.navigator.standalone === true
      );
    } catch (_) {
      return false;
    }
  }

  function isIos() {
    try {
      const ua = window.navigator.userAgent || "";
      if (/iPad|iPhone|iPod/i.test(ua)) return true;
      // iPadOS 13+ reports Macintosh with touch points
      return navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1;
    } catch (_) {
      return false;
    }
  }

  function isDismissed() {
    try {
      const raw = window.localStorage.getItem(DISMISS_KEY);
      if (!raw) return false;
      const until = Number(raw);
      if (!Number.isFinite(until)) return false;
      if (until > Date.now()) return true;
      window.localStorage.removeItem(DISMISS_KEY);
      return false;
    } catch (_) {
      return false;
    }
  }

  function dismissForSevenDays(days) {
    const ttlDays = Number.isFinite(Number(days)) && Number(days) > 0 ? Number(days) : DISMISS_DAYS;
    const until = Date.now() + ttlDays * 24 * 60 * 60 * 1000;
    try {
      window.localStorage.setItem(DISMISS_KEY, String(until));
    } catch (_) {}
    return until;
  }

  function clearDismiss() {
    try {
      window.localStorage.removeItem(DISMISS_KEY);
    } catch (_) {}
  }

  function initInstallAppWidget() {
    if (window.location.pathname.startsWith("/admin")) return;
    const banner = document.getElementById("dthInstallAppBanner");
    if (!banner || banner.dataset.pwaInstallBound === "1") return;
    banner.dataset.pwaInstallBound = "1";

    const descEl = document.getElementById("dthInstallAppDesc");
    const iosGuideEl = document.getElementById("dthInstallIosGuide");
    const triggerBtn = document.getElementById("dthInstallAppTrigger");
    const dismissBtn = document.getElementById("dthInstallAppDismiss");
    const dismissDays = Number(banner.getAttribute("data-dismiss-days")) || DISMISS_DAYS;

    // Header offset follows the actual rendered banner, including wrapped iOS
    // instructions, accessibility font size and a temporarily hidden banner.
    const syncBannerHeight = () => {
      const height = banner.hidden ? 0 : Math.ceil(banner.getBoundingClientRect().height);
      document.documentElement.style.setProperty("--pwa-banner-height", `${height}px`);
    };
    if (typeof ResizeObserver === "function") {
      const observer = new ResizeObserver(syncBannerHeight);
      observer.observe(banner);
    }
    window.addEventListener("resize", syncBannerHeight);

    const hideBanner = () => {
      banner.hidden = true;
      banner.classList.remove("is-visible");
      document.documentElement.classList.remove("dth-install-banner-open");
      syncBannerHeight();
    };

    const showChromiumBanner = () => {
      if (isStandalone() || isDismissed() || !deferredPrompt) return;
      banner.dataset.installPlatform = "chromium";
      if (descEl) {
        descEl.textContent = "Mở nhanh từ màn hình chính, trải nghiệm mượt hơn trên di động.";
      }
      if (iosGuideEl) iosGuideEl.hidden = true;
      if (triggerBtn) triggerBtn.hidden = false;
      banner.hidden = false;
      banner.classList.add("is-visible");
      document.documentElement.classList.add("dth-install-banner-open");
      syncBannerHeight();
    };

    const showIosBanner = () => {
      if (isStandalone() || isDismissed()) return;
      banner.dataset.installPlatform = "ios";
      if (descEl) {
        descEl.textContent = "Trên iPhone/iPad: mở Safari rồi làm theo bước bên dưới.";
      }
      if (iosGuideEl) iosGuideEl.hidden = false;
      if (triggerBtn) triggerBtn.hidden = true;
      banner.hidden = false;
      banner.classList.add("is-visible");
      document.documentElement.classList.add("dth-install-banner-open");
      syncBannerHeight();
    };

    if (dismissBtn) {
      dismissBtn.addEventListener("click", () => {
        dismissForSevenDays(dismissDays);
        hideBanner();
      });
    }

    if (triggerBtn) {
      triggerBtn.addEventListener("click", async () => {
        if (!deferredPrompt) return;
        const promptEvent = deferredPrompt;
        deferredPrompt = null;
        window.__dthDeferredInstallPrompt = null;
        try {
          promptEvent.prompt();
          const choice = await promptEvent.userChoice;
          if (!choice || choice.outcome !== "accepted") {
            dismissForSevenDays(dismissDays);
          }
        } catch (_) {}
        hideBanner();
      });
    }

    // Hide automatically if app transitions to standalone or finishes installing
    if (window.matchMedia) {
      try {
        const mq = window.matchMedia("(display-mode: standalone)");
        const onDisplayModeChange = (ev) => {
          if (ev.matches) hideBanner();
        };
        if (typeof mq.addEventListener === "function") {
          mq.addEventListener("change", onDisplayModeChange);
        } else if (typeof mq.addListener === "function") {
          mq.addListener(onDisplayModeChange);
        }
      } catch (_) {}
    }

    window.addEventListener("appinstalled", () => {
      deferredPrompt = null;
      window.__dthDeferredInstallPrompt = null;
      hideBanner();
    });

    if (isStandalone() || isDismissed()) {
      hideBanner();
      return;
    }

    // iOS does not fire beforeinstallprompt -> show explicit Vietnamese Safari install guide
    if (isIos()) {
      showIosBanner();
      return;
    }

    // Pick up early beforeinstallprompt captured by lazy_loader.js or ux_upgrade.js
    if (window.__dthDeferredInstallPrompt) {
      deferredPrompt = window.__dthDeferredInstallPrompt;
      window.__dthDeferredInstallPrompt = null;
      showChromiumBanner();
    }

    window.addEventListener("beforeinstallprompt", (event) => {
      event.preventDefault();
      deferredPrompt = event;
      showChromiumBanner();
    });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", initInstallAppWidget, { once: true });
  } else {
    initInstallAppWidget();
  }

  window.DTHInstallApp = {
    DISMISS_KEY,
    DISMISS_DAYS,
    DISMISS_TTL_MS,
    isStandalone,
    isIos,
    isDismissed,
    dismissForSevenDays,
    clearDismiss,
  };
})();
