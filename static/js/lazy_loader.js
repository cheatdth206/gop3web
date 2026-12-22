(() => {
  "use strict";

  const loadedScripts = new Map();
  const prefetchedRoutes = new Set();

  // Capture early beforeinstallprompt before pwa_push.js lazy chunk loads (Item G4)
  window.addEventListener("beforeinstallprompt", (event) => {
    event.preventDefault();
    window.__dthDeferredInstallPrompt = event;
  });

  function loadScript(src) {
    if (!src) return Promise.resolve();
    if (loadedScripts.has(src)) return loadedScripts.get(src);
    const p = new Promise((resolve, reject) => {
      const s = document.createElement("script");
      s.src = src;
      s.async = false;
      s.defer = true;
      s.onload = () => resolve(src);
      s.onerror = () => reject(new Error("Failed to load " + src));
      document.body.appendChild(s);
    });
    loadedScripts.set(src, p);
    return p;
  }

  function loadSequential(list) {
    return list.reduce((chain, src) => chain.then(() => loadScript(src)), Promise.resolve());
  }

  function withVersion(path, ver) {
    if (!ver) return path;
    return path + (path.includes("?") ? "&" : "?") + "v=" + encodeURIComponent(ver);
  }

  // H6: Smart hover/viewport route prefetching (respects Save-Data & slow 2G connections)
  function canPrefetch() {
    const conn = navigator.connection || navigator.mozConnection || navigator.webkitConnection;
    if (conn && (conn.saveData || conn.effectiveType === "slow-2g" || conn.effectiveType === "2g")) {
      return false;
    }
    return true;
  }

  function prefetchRoute(href) {
    if (!canPrefetch() || !href || prefetchedRoutes.has(href)) return;
    if (!href.startsWith("/") || href.startsWith("//") || href.startsWith("/admin") || href.startsWith("/api/")) return;
    prefetchedRoutes.add(href);
    const link = document.createElement("link");
    link.rel = "prefetch";
    link.as = "document";
    link.href = href;
    document.head.appendChild(link);
  }

  function bindPrefetchLinks() {
    const IMPORTANT_ROUTES = ["/tra-cuu", "/danh-gia", "/dang-nhap", "/track"];
    const links = Array.from(document.querySelectorAll("a[href]")).filter((a) => {
      const href = a.getAttribute("href") || "";
      return IMPORTANT_ROUTES.some((r) => href === r || href.startsWith(r + "?"));
    });

    links.forEach((a) => {
      const trigger = () => prefetchRoute(a.getAttribute("href"));
      a.addEventListener("mouseenter", trigger, { once: true, passive: true });
      a.addEventListener("touchstart", trigger, { once: true, passive: true });
      a.addEventListener("focusin", trigger, { once: true, passive: true });
    });

    // Defer viewport IntersectionObserver prefetch until user scrolls/interacts after load (protects initial LCP)
    if ("IntersectionObserver" in window && links.length) {
      let ioBound = false;
      const startViewportPrefetch = () => {
        if (ioBound) return;
        ioBound = true;
        const io = new IntersectionObserver(
          (entries) => {
            entries.forEach((entry) => {
              if (entry.isIntersecting) {
                prefetchRoute(entry.target.getAttribute("href"));
                io.unobserve(entry.target);
              }
            });
          },
          { rootMargin: "120px" }
        );
        links.forEach((a) => io.observe(a));
      };
      window.addEventListener("pointerdown", startViewportPrefetch, { once: true, passive: true });
      window.addEventListener("keydown", startViewportPrefetch, { once: true, passive: true });
      window.addEventListener("wheel", startViewportPrefetch, { once: true, passive: true });
      window.addEventListener("touchstart", startViewportPrefetch, { once: true, passive: true });
    }
  }

  // H2: Dynamic lazy-loading of heavy secondary feature chunks (ShareCard, VIP, Support, Seeding, Clipboard, PWA, TMA)
  function initLazyChunks() {
    const cfg = window.__DTH_LAZY_CFG || {};
    const ver = cfg.v || "";

    // Conditionally load TMA bridge ONLY when inside Telegram Mini App (including fresh #tgWebAppData launch)
    try {
      const tg = window.Telegram && window.Telegram.WebApp;
      const hashAndQuery = `${window.location.hash || ""}&${window.location.search || ""}`;
      const hasTmaSignal =
        Boolean(tg && tg.initData && String(tg.initData).length > 10) ||
        /(?:^|[#&?])tgWebApp(?:Data|Version|Platform)=/i.test(hashAndQuery) ||
        typeof window.TelegramWebviewProxy !== "undefined";
      if (hasTmaSignal) {
        loadScript(withVersion("/static/js/tma_bridge.js", ver)).catch(() => {});
      }
    } catch {}

    let shareCardPromise = null;
    function ensureShareCard() {
      if (!shareCardPromise) {
        shareCardPromise = loadSequential([
          withVersion("/static/js/share_card_themes.js", ver),
          withVersion("/static/js/share_card_renderer.js", ver),
          withVersion("/static/js/share_card_controller.js", ver),
        ]).catch(() => {});
      }
      return shareCardPromise;
    }

    let idleLoaded = false;
    function loadDeferredFeatureChunks() {
      if (idleLoaded) return;
      idleLoaded = true;
      const chunks = Array.isArray(cfg.chunks) ? cfg.chunks : [];
      chunks.forEach((p) => {
        loadScript(withVersion(p, ver)).catch(() => {});
      });
    }

    // Load Share Card chunk on demand when user interacts with Share Card or Tools/VIP/Receipt controls
    document.addEventListener(
      "click",
      (e) => {
        const el = e.target && e.target.closest ? e.target.closest("[data-share-card], .btn-share-card, #tab-vip, #tab-tools, #tab-mxh, #utilityStripToggle") : null;
        if (el) {
          ensureShareCard();
          loadDeferredFeatureChunks();
        }
      },
      { passive: true }
    );

    // Load remaining secondary chunks on first real user interaction or after post-load quiet window (protects LCP/TBT)
    const onFirstIntent = () => {
      loadDeferredFeatureChunks();
      window.removeEventListener("pointerdown", onFirstIntent);
      window.removeEventListener("keydown", onFirstIntent);
      window.removeEventListener("touchstart", onFirstIntent);
      window.removeEventListener("wheel", onFirstIntent);
    };
    window.addEventListener("pointerdown", onFirstIntent, { once: true, passive: true });
    window.addEventListener("keydown", onFirstIntent, { once: true, passive: true });
    window.addEventListener("touchstart", onFirstIntent, { once: true, passive: true });
    window.addEventListener("wheel", onFirstIntent, { once: true, passive: true });

    const scheduleIdleLoad = () => {
      setTimeout(() => {
        if (typeof window.requestIdleCallback === "function") {
          window.requestIdleCallback(loadDeferredFeatureChunks, { timeout: 4000 });
        } else {
          loadDeferredFeatureChunks();
        }
      }, 3200);
    };
    if (document.readyState === "complete") {
      scheduleIdleLoad();
    } else {
      window.addEventListener("load", scheduleIdleLoad, { once: true });
    }

    window.DTHLazy = {
      loadScript,
      ensureShareCard,
      loadDeferredFeatureChunks,
      prefetchRoute,
    };
  }

  function init() {
    bindPrefetchLinks();
    initLazyChunks();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init, { once: true });
  } else {
    init();
  }
})();
