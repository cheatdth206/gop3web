/* The Telegram side of the Mini App: signed session, screen areas, Back button, haptics. Everything is optional,
   so an old Telegram client only loses the parts it does not have.
   https://core.telegram.org/bots/webapps */
(function (root) {
  "use strict";

  const LUMI = (root.LUMI = root.LUMI || {});
  const SDK = "https://telegram.org/js/telegram-web-app.js";
  const KEY = "lumi.haptic";

  /** Telegram puts the signed data in the address, so a slow or blocked SDK does not lock the customer out. */
  function initDataFromAddress() {
    const found = new URLSearchParams(root.location.hash.slice(1)).get("tgWebAppData");
    return found || "";
  }

  /** Where the link leads: ``startapp=visit_<code>`` or ``?visit=<code>``. It only names a player; the server decides the rest. */
  function startParam() {
    const web = root.Telegram && root.Telegram.WebApp, query = new URLSearchParams(root.location.search), hash = new URLSearchParams(root.location.hash.slice(1));
    const found = (web && web.initDataUnsafe && web.initDataUnsafe.start_param) || hash.get("tgWebAppStartParam") || query.get("tgWebAppStartParam")
      || new URLSearchParams(initDataFromAddress()).get("start_param") || (query.get("visit") ? `visit_${query.get("visit")}` : "");
    return /^[A-Za-z0-9_-]{1,64}$/.test(found || "") ? found : "";
  }

  function createTelegram() {
    const web = () => (root.Telegram && root.Telegram.WebApp) || null;
    const has = (version) => Boolean(web() && web().isVersionAtLeast && web().isVersionAtLeast(version));
    const handlers = [];
    const layers = [];  // open drawers, the last one is on top
    let started = false, colors = null, quiet = LUMI.recall(KEY) === "off", lastTap = 0, frame = 0;

    const loaded = new Promise((resolve) => {
      if (web()) { resolve(true); return; }
      const script = document.createElement("script");
      script.src = SDK;
      script.async = true;
      script.onload = () => resolve(true);
      script.onerror = () => resolve(false);
      document.head.appendChild(script);
      root.setTimeout(() => resolve(Boolean(web())), 6000);
    });

    function listen(name, run) {
      web().onEvent(name, run);
      handlers.push([name, run]);
    }

    /** Copy Telegram's measurements into CSS, at most once per frame. */
    function measure() {
      root.cancelAnimationFrame(frame);
      frame = root.requestAnimationFrame(() => {
        const app = web(), style = document.documentElement.style;
        const safe = app.safeAreaInset || {}, content = app.contentSafeAreaInset || {};
        style.setProperty("--app-top", `${(safe.top || 0) + (content.top || 0)}px`);
        style.setProperty("--app-bottom", `${(safe.bottom || 0) + (content.bottom || 0)}px`);
        if (app.viewportStableHeight) style.setProperty("--app-height", `${app.viewportStableHeight}px`);
        if (app.viewportHeight) style.setProperty("--app-visible", `${app.viewportHeight}px`);
      });
    }

    function paint() {
      const app = web();
      if (!app || !colors) return;
      if (has("6.9")) { app.setHeaderColor(colors.head); app.setBackgroundColor(colors.page); }
      else if (has("6.1")) { app.setHeaderColor("secondary_bg_color"); app.setBackgroundColor(colors.page); }
      if (has("7.10") && app.setBottomBarColor) app.setBottomBarColor(colors.page);
    }

    const back = () => { if (layers.length) layers[layers.length - 1].close(); };
    function showBack() {
      if (!started || !has("6.1")) return;
      if (layers.length) web().BackButton.show(); else web().BackButton.hide();
    }

    function start() {
      const app = web();
      if (!app || started) return;
      started = true;
      app.ready();
      app.expand();
      if (has("7.7")) app.disableVerticalSwipes();
      for (const name of ["viewportChanged", "safeAreaChanged", "contentSafeAreaChanged"]) listen(name, measure);
      listen("themeChanged", paint);
      if (has("6.1")) app.BackButton.onClick(back);
      measure();
      paint();
      showBack();
    }

    const buzz = (run) => { if (!quiet && has("6.1")) run(web().HapticFeedback); };

    return {
      loaded, start,
      get inside() { return Boolean(this.initData); },
      get initData() { return (web() && web().initData) || initDataFromAddress(); },
      get startParam() { return startParam(); },
      setColors(head, page) { colors = { head, page }; if (started) paint(); },
      /** A layer that the Back button closes before anything under it. */
      push(layer) { layers.push(layer); showBack(); },
      pop(layer) { const i = layers.indexOf(layer); if (i >= 0) layers.splice(i, 1); showBack(); },
      get top() { return layers[layers.length - 1] || null; },
      openBot(url) {
        const app = web();
        if (app && app.openTelegramLink && this.inside) { app.openTelegramLink(url); if (app.close) app.close(); }
        else root.location.href = url;
      },
      /** Telegram's "forward to a friend" screen, or a new tab outside Telegram. */
      share(url, text) {
        const link = `https://t.me/share/url?url=${encodeURIComponent(url)}&text=${encodeURIComponent(text)}`;
        const app = web();
        if (app && app.openTelegramLink && this.inside) app.openTelegramLink(link);
        else root.open(link, "_blank", "noopener");
      },
      /** A page of the shop, in the phone's browser, so the pet stays open behind it. */
      openPage(url) {
        const app = web();
        if (app && app.openLink && this.inside) app.openLink(url);
        else root.open(url, "_blank", "noopener");
      },
      haptic: {
        select: () => buzz((h) => h.selectionChanged()),
        tap: () => buzz((h) => h.impactOccurred("light")),
        soft: () => buzz((h) => h.impactOccurred("soft")),
        stroke() {  // Never one per frame.
          const now = Date.now();
          if (now - lastTap < 220) return;
          lastTap = now;
          buzz((h) => h.impactOccurred("soft"));
        },
        success: () => buzz((h) => h.notificationOccurred("success")),
        error: () => buzz((h) => h.notificationOccurred("error")),
        get off() { return quiet; },
        setOff(value) { quiet = value; LUMI.remember(KEY, quiet ? "off" : "on"); },
      },
      dispose() {
        const app = web();
        root.cancelAnimationFrame(frame);
        if (!started) return;
        for (const [name, run] of handlers) app.offEvent(name, run);
        if (has("6.1")) app.BackButton.offClick(back);
        started = false;
      },
    };
  }

  Object.assign(LUMI, { createTelegram });
})(typeof window === "undefined" ? globalThis : window);
