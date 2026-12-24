(() => {
  "use strict";

  const CHECKLIST_KEY = "dth:handbook-checklist";
  const DEFAULT_CACHE_NAME = "dthub-handbook-20261224-ui15";

  let toastTimer = null;

  function showToast(message, isError = false) {
    const el = document.getElementById("handbookToast");
    if (!el) return;
    el.textContent = message;
    el.classList.toggle("is-error", Boolean(isError));
    el.hidden = false;
    if (toastTimer) clearTimeout(toastTimer);
    toastTimer = setTimeout(() => {
      el.hidden = true;
    }, 3600);
  }

  function syncOfflineBadge() {
    const badge = document.getElementById("handbookOfflineBadge");
    if (!badge) return;
    const offline = typeof navigator !== "undefined" && navigator.onLine === false;
    badge.hidden = !offline;
  }

  function collectUrlsToCache(rootEl) {
    const urls = new Set(["/so-tay", "/offline"]);
    if (rootEl) {
      try {
        const parsed = JSON.parse(rootEl.getAttribute("data-handbook-urls") || "[]");
        if (Array.isArray(parsed)) {
          parsed.forEach((u) => {
            if (typeof u === "string" && u.startsWith("/")) urls.add(u);
          });
        }
      } catch (_) {}
    }

    // Include exact same-origin stylesheets, scripts, icons and images currently on the page
    const origin = window.location ? window.location.origin : "";
    const addSameOrigin = (rawUrl) => {
      if (!rawUrl || !origin) return;
      try {
        const u = new URL(rawUrl, origin);
        if (u.origin === origin && u.pathname.startsWith("/")) {
          urls.add(u.pathname + u.search);
        }
      } catch (_) {}
    };

    document.querySelectorAll('link[rel="stylesheet"], link[rel="preload"][as="font"], link[rel="apple-touch-icon"]').forEach((node) => {
      addSameOrigin(node.getAttribute("href"));
    });
    document.querySelectorAll("script[src]").forEach((node) => {
      addSameOrigin(node.getAttribute("src"));
    });
    document.querySelectorAll("img[src]").forEach((node) => {
      addSameOrigin(node.getAttribute("src"));
    });
    if (window.location && window.location.pathname.startsWith("/so-tay")) {
      urls.add(window.location.pathname);
    }
    return Array.from(urls);
  }

  async function refreshCacheStatus(cacheName) {
    const statusEl = document.getElementById("handbookCacheStatus");
    if (!statusEl) return false;
    if (typeof window === "undefined" || !("caches" in window)) {
      statusEl.textContent = "Trình duyệt chưa hỗ trợ lưu offline thủ công";
      statusEl.classList.remove("is-saved");
      return false;
    }
    try {
      const cache = await window.caches.open(cacheName);
      const hit = await cache.match("/so-tay");
      const keys = await cache.keys();
      if (hit) {
        statusEl.textContent = `Đã lưu ngoại tuyến (${keys.length} tệp sẵn sàng)`;
        statusEl.classList.add("is-saved");
        return true;
      }
      statusEl.textContent = "Chưa lưu ngoại tuyến — bấm nút để lưu về máy";
      statusEl.classList.remove("is-saved");
      return false;
    } catch (_) {
      statusEl.textContent = "Không thể kiểm tra bộ nhớ ngoại tuyến";
      statusEl.classList.remove("is-saved");
      return false;
    }
  }

  async function saveHandbookOffline(rootEl) {
    const btn = document.getElementById("btnSaveHandbookOffline");
    const cacheName = (rootEl && rootEl.getAttribute("data-handbook-cache")) || DEFAULT_CACHE_NAME;

    if (typeof window === "undefined" || !("caches" in window)) {
      showToast("Trình duyệt hiện tại không hỗ trợ Cache API để lưu offline.", true);
      return { ok: false, count: 0 };
    }

    if (btn) btn.disabled = true;
    const urls = collectUrlsToCache(rootEl);

    try {
      const cache = await window.caches.open(cacheName);
      await cache.addAll(urls);
      await refreshCacheStatus(cacheName);
      showToast(`Đã lưu sổ tay (${urls.length} tệp & ảnh minh họa) để xem khi không có mạng.`);
      return { ok: true, count: urls.length, cacheName };
    } catch (_) {
      const offlineMsg = navigator.onLine === false
        ? "Bạn đang mất mạng — hãy bật kết nối rồi bấm lưu lại sổ tay."
        : "Chưa thể lưu đủ toàn bộ tệp sổ tay, vui lòng thử lại.";
      showToast(offlineMsg, true);
      await refreshCacheStatus(cacheName);
      return { ok: false, count: 0, cacheName };
    } finally {
      if (btn) btn.disabled = false;
    }
  }

  function initChecklist() {
    const boxes = Array.from(document.querySelectorAll("[data-hb-check-id]"));
    if (!boxes.length) return;
    const progressEl = document.getElementById("hbChecklistProgress");
    const resetBtn = document.getElementById("btnResetChecklist");

    const loadState = () => {
      try {
        const raw = window.localStorage.getItem(CHECKLIST_KEY);
        const parsed = raw ? JSON.parse(raw) : {};
        return parsed && typeof parsed === "object" ? parsed : {};
      } catch (_) {
        return {};
      }
    };

    const saveState = (state) => {
      try {
        window.localStorage.setItem(CHECKLIST_KEY, JSON.stringify(state));
      } catch (_) {}
    };

    const updateProgress = () => {
      const checked = boxes.filter((b) => b.checked).length;
      if (progressEl) {
        progressEl.textContent = `Đã kiểm tra ${checked}/${boxes.length} mục`;
      }
    };

    const state = loadState();
    boxes.forEach((box) => {
      const id = box.getAttribute("data-hb-check-id");
      if (id && state[id]) box.checked = true;
      box.addEventListener("change", () => {
        const cur = loadState();
        if (id) cur[id] = box.checked;
        saveState(cur);
        updateProgress();
      });
    });

    if (resetBtn) {
      resetBtn.addEventListener("click", () => {
        boxes.forEach((b) => { b.checked = false; });
        saveState({});
        updateProgress();
      });
    }

    updateProgress();
  }

  function initHandbookOffline() {
    const rootEl = document.querySelector("[data-handbook-root]");
    if (!rootEl || rootEl.dataset.hbBound === "1") return;
    rootEl.dataset.hbBound = "1";

    const cacheName = rootEl.getAttribute("data-handbook-cache") || DEFAULT_CACHE_NAME;

    syncOfflineBadge();
    window.addEventListener("online", syncOfflineBadge);
    window.addEventListener("offline", syncOfflineBadge);

    refreshCacheStatus(cacheName);
    initChecklist();

    const btn = document.getElementById("btnSaveHandbookOffline");
    if (btn) {
      btn.addEventListener("click", () => {
        saveHandbookOffline(rootEl);
      });
    }
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", initHandbookOffline, { once: true });
  } else {
    initHandbookOffline();
  }

  window.DTHHandbookOffline = {
    DEFAULT_CACHE_NAME,
    syncOfflineBadge,
    collectUrlsToCache,
    refreshCacheStatus,
    saveHandbookOffline,
  };
})();
