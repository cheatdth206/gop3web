(() => {
  "use strict";
  let loading;
  const getWebApp = () => window.Telegram?.WebApp || null;
  function getInitData() {
    const data = getWebApp()?.initData;
    if (typeof data === "string" && data.trim()) return data.trim();
    try {
      // Telegram provides signed initData in the launch fragment. It can be
      // verified server-side without waiting for the SDK or trusting user data.
      return new URLSearchParams(location.hash.slice(1)).get("tgWebAppData") || "";
    } catch (_) { return ""; }
  }
  function hasSignal() {
    try {
      return Boolean(getWebApp()?.initData ||
        /(?:^|[#?&])tgWebApp(?:Data|Version|Platform)=/i.test(location.hash + "&" + location.search) ||
        window.TelegramWebviewProxy ||
        (window.external && typeof window.external.notify === "function") ||
        sessionStorage.getItem("dth_admin_telegram_context") === "1" ||
        (window.parent !== window && new URL(document.referrer).origin === "https://web.telegram.org"));
    } catch (_) { return false; }
  }
  function ready() {
    const app = getWebApp();
    try { app?.ready?.(); app?.expand?.(); } catch (_) {}
    return app;
  }
  function load() {
    if (getWebApp()) return Promise.resolve(ready());
    if (!hasSignal()) return Promise.resolve(null);
    try { sessionStorage.setItem("dth_admin_telegram_context", "1"); } catch (_) {}
    if (!loading) loading = new Promise(resolve => {
      const script = document.createElement("script");
      script.src = "https://telegram.org/js/telegram-web-app.js";
      script.async = true;
      const timeout = setTimeout(() => resolve(null), 5000);
      script.onload = () => { clearTimeout(timeout); resolve(ready()); };
      script.onerror = () => { clearTimeout(timeout); resolve(null); };
      document.head.appendChild(script);
    });
    return loading;
  }
  window.DTHAdminTelegram = { load, getWebApp, getInitData };
})();
