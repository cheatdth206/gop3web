/* Same-origin tool iframe lifecycle for standalone SEO tools. */
(() => {
  "use strict";
  if (window.parent === window || new URLSearchParams(location.search).get("embed") !== "1") return;
  const root = document.documentElement;
  root.classList.add("is-embedded");
  let lastHeight = 0, pending = 0, theme = new URLSearchParams(location.search).get("theme");
  const slugByKey = { hotlike_check: "hotlike-check", link_doctor: "link-check", link_check: "link-check" };

  function applyTheme(mode) {
    if (mode !== "dark" && mode !== "light") return;
    theme = mode;
    root.dataset.theme = mode;
    root.classList.toggle("dark", mode === "dark");
    root.style.colorScheme = mode;
    if (document.body) document.body.classList.toggle("dark-mode", mode === "dark");
    if (window.DTHTheme?.applyTheme) {
      window.DTHTheme.applyTheme(mode, { animate: false, emit: false });
    }
  }
  function publishHeight(force = false) {
    const body = document.body, main = document.querySelector("main");
    if (!body) return;
    let h = body.getBoundingClientRect().height;
    if (main) {
      const rect = main.getBoundingClientRect();
      h = Math.max(h, rect.bottom + window.scrollY, rect.top + window.scrollY + main.scrollHeight);
    }
    // scrollHeight is at least the viewport; don't get stuck at the previous frame height.
    if (body.scrollHeight !== window.innerHeight) h = Math.max(h, body.scrollHeight);
    h = Math.max(240, Math.ceil(h));
    if (!force && h === lastHeight) return;
    lastHeight = h;
    window.parent.postMessage({ type: "dth-tool-height", height: h, tool: slugByKey[body.dataset.toolKey] || "" }, location.origin);
  }
  function scheduleHeight(force = false) {
    if (pending) {
      if (!force) return;
      cancelAnimationFrame(pending);
    }
    pending = requestAnimationFrame(() => { pending = 0; publishHeight(force); });
  }
  window.addEventListener("message", (event) => {
    if (event.origin !== location.origin || event.source !== window.parent) return;
    if (event.data?.type === "dth-theme-sync") {
      applyTheme(event.data.theme);
      scheduleHeight();
    } else if (event.data?.type === "dth-tool-height-request") {
      scheduleHeight(true);
    }
  });
  function init() {
    applyTheme(theme);
    const main = document.querySelector("main");
    if (typeof ResizeObserver !== "undefined") {
      const observer = new ResizeObserver(() => scheduleHeight());
      if (main) observer.observe(main);
      observer.observe(document.body);
    }
    if (main && typeof MutationObserver !== "undefined") {
      new MutationObserver(() => scheduleHeight()).observe(main, { subtree: true, childList: true, attributes: true, characterData: true, attributeFilter: ["class", "style", "hidden", "open"] });
    }
    // Links to shop/tool pages must open the top-level destination, not a nested storefront.
    document.addEventListener("click", event => {
      if (event.defaultPrevented || event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
      const anchor = event.target.closest?.("a[href]");
      const raw = anchor?.getAttribute("href") || "";
      if (!raw || raw.startsWith("#") || anchor.hasAttribute("download") || anchor.target === "_blank") return;
      try {
        const url = new URL(raw, location.href);
        if (url.origin === location.origin && url.pathname !== location.pathname) anchor.target = "_top";
      } catch (_) {}
    });
    window.addEventListener("load", () => scheduleHeight(true));
    window.addEventListener("resize", () => scheduleHeight());
    document.fonts?.ready.then(() => scheduleHeight());
    scheduleHeight(true);
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init, { once: true });
  else init();
})();
