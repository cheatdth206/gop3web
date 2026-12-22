(() => {
  "use strict";

  const SENSITIVE_PARAMS = new Set([
    "token",
    "access_token",
    "refresh_token",
    "id_token",
    "auth",
    "auth_token",
    "secret",
    "api_key",
    "apikey",
    "key",
    "sig",
    "signature",
    "session",
    "session_id",
    "sid",
    "at",
    "code",
    "state",
    "phone",
    "zalo",
    "email",
    "password",
    "otp",
    "tgwebappdata",
    "initdata",
  ]);

  const SENSITIVE_SUBSTRINGS = ["token", "secret", "password", "auth", "cookie", "session"];

  function sanitizeShareUrl(rawUrl) {
    const candidate = String(rawUrl || (window.location && window.location.href) || "").trim();
    if (!candidate) return "";
    try {
      const parsed = new URL(candidate, window.location ? window.location.origin : "https://dth206.vercel.app");
      if (parsed.protocol !== "http:" && parsed.protocol !== "https:") return "";
      const keysToDelete = [];
      parsed.searchParams.forEach((_, key) => {
        const low = String(key || "").trim().toLowerCase();
        if (SENSITIVE_PARAMS.has(low) || SENSITIVE_SUBSTRINGS.some((s) => low.includes(s))) {
          keysToDelete.push(key);
        }
      });
      keysToDelete.forEach((k) => parsed.searchParams.delete(k));
      if (parsed.hash) {
        const hLow = parsed.hash.toLowerCase();
        if (hLow.includes("token=") || hLow.includes("tgwebappdata") || hLow.includes("initdata") || hLow.includes("secret=")) {
          parsed.hash = "";
        }
      }
      return parsed.toString();
    } catch (_) {
      return "";
    }
  }

  function buildTelegramShareUrl(url, text) {
    const cleanUrl = sanitizeShareUrl(url);
    const params = new URLSearchParams();
    params.set("url", cleanUrl);
    if (text) params.set("text", String(text).trim().slice(0, 200));
    return `https://t.me/share/url?${params.toString()}`;
  }

  function buildZaloShareUrl(url, text) {
    const cleanUrl = sanitizeShareUrl(url);
    const params = new URLSearchParams();
    params.set("url", cleanUrl);
    if (text) params.set("text", String(text).trim().slice(0, 200));
    return `https://zalo.me/share?${params.toString()}`;
  }

  let toastTimer = null;
  function showShareToast(message) {
    let el = document.getElementById("dthShareToast");
    if (!el) {
      el = document.createElement("div");
      el.id = "dthShareToast";
      el.className = "dth-share-toast";
      el.setAttribute("role", "status");
      el.setAttribute("aria-live", "polite");
      document.body.appendChild(el);
    }
    el.textContent = message || "Đã copy link";
    el.hidden = false;
    el.classList.add("is-visible");
    if (toastTimer) clearTimeout(toastTimer);
    toastTimer = setTimeout(() => {
      el.classList.remove("is-visible");
      el.hidden = true;
    }, 2200);
  }

  async function copyToClipboard(text) {
    if (navigator.clipboard && typeof navigator.clipboard.writeText === "function") {
      try {
        await navigator.clipboard.writeText(text);
        return true;
      } catch (_) {}
    }
    try {
      const ta = document.createElement("textarea");
      ta.value = text;
      ta.setAttribute("readonly", "");
      ta.style.position = "fixed";
      ta.style.left = "-9999px";
      document.body.appendChild(ta);
      ta.select();
      const ok = document.execCommand && document.execCommand("copy");
      ta.remove();
      return Boolean(ok);
    } catch (_) {
      return false;
    }
  }

  async function share({ title, text, url } = {}) {
    const cleanUrl = sanitizeShareUrl(url);
    const shareTitle = String(title || document.title || "DTHub").trim();
    const shareText = String(text || shareTitle).trim();
    if (!cleanUrl) return { method: "none", ok: false };

    if (navigator && typeof navigator.share === "function") {
      try {
        await navigator.share({ title: shareTitle, text: shareText, url: cleanUrl });
        return { method: "native", ok: true, url: cleanUrl };
      } catch (err) {
        // Silently swallow user cancellation on iOS Safari / Android (AbortError)
        const errName = err && err.name ? String(err.name) : "";
        if (errName === "AbortError") {
          return { method: "native", ok: false, aborted: true, url: cleanUrl };
        }
      }
    }

    const copied = await copyToClipboard(cleanUrl);
    if (copied) {
      showShareToast("Đã copy link");
    }
    return { method: "clipboard", ok: copied, url: cleanUrl };
  }

  function hydrateShareWidgets(root) {
    const scope = root || document;
    scope.querySelectorAll("[data-dth-share-widget]").forEach((widget) => {
      const rawUrl = widget.getAttribute("data-share-url") || "";
      const title = widget.getAttribute("data-share-title") || document.title || "DTHub";
      const text = widget.getAttribute("data-share-text") || title;
      const cleanUrl = sanitizeShareUrl(rawUrl);
      if (cleanUrl) {
        widget.setAttribute("data-share-url", cleanUrl);
      }
      const tgLink = widget.querySelector("[data-dth-share-tg]");
      if (tgLink && cleanUrl) {
        tgLink.setAttribute("href", buildTelegramShareUrl(cleanUrl, text));
      }
      const zaloLink = widget.querySelector("[data-dth-share-zalo]");
      if (zaloLink && cleanUrl) {
        zaloLink.setAttribute("href", buildZaloShareUrl(cleanUrl, text));
      }
    });
  }

  function renderHtml({ title = "", text = "", url = "", label = "Chia sẻ", compact = true } = {}) {
    const cleanUrl = sanitizeShareUrl(url);
    const safeTitle = String(title || "DTHub").replace(/"/g, "&quot;").replace(/</g, "&lt;");
    const safeText = String(text || title || "DTHub").replace(/"/g, "&quot;").replace(/</g, "&lt;");
    const safeUrl = cleanUrl.replace(/"/g, "&quot;");
    const tgHref = buildTelegramShareUrl(cleanUrl, text || title).replace(/"/g, "&quot;");
    const zaloHref = buildZaloShareUrl(cleanUrl, text || title).replace(/"/g, "&quot;");
    return (
      `<div class="dth-share-bar${compact ? " dth-share-bar--compact" : ""}" data-dth-share-widget="1" data-share-title="${safeTitle}" data-share-text="${safeText}" data-share-url="${safeUrl}" role="group" aria-label="Chia sẻ liên kết">` +
        `<button type="button" class="dth-share-btn dth-share-btn--native" data-dth-share-native="1">` +
          `<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="18" cy="5" r="3"></circle><circle cx="6" cy="12" r="3"></circle><circle cx="18" cy="19" r="3"></circle><line x1="8.59" y1="13.51" x2="15.42" y2="17.49"></line><line x1="15.41" y1="6.51" x2="8.59" y2="10.49"></line></svg>` +
          `<span>${String(label).replace(/</g, "&lt;")}</span>` +
        `</button>` +
        `<a href="${tgHref}" target="_blank" rel="noopener noreferrer" class="dth-share-btn dth-share-btn--tg" data-dth-share-tg="1" aria-label="Chia sẻ qua Telegram">Telegram</a>` +
        `<a href="${zaloHref}" target="_blank" rel="noopener noreferrer" class="dth-share-btn dth-share-btn--zalo" data-dth-share-zalo="1" aria-label="Chia sẻ qua Zalo">Zalo</a>` +
      `</div>`
    );
  }

  function initWebShare() {
    if (!document.documentElement.dataset.dthWebShareBound) {
      document.documentElement.dataset.dthWebShareBound = "1";
      document.addEventListener("click", (ev) => {
        const btn = ev.target && ev.target.closest ? ev.target.closest("[data-dth-share-native]") : null;
        if (!btn) return;
        ev.preventDefault();
        const widget = btn.closest("[data-dth-share-widget]");
        share({
          title: widget ? widget.getAttribute("data-share-title") : document.title,
          text: widget ? widget.getAttribute("data-share-text") : document.title,
          url: widget ? widget.getAttribute("data-share-url") : "",
        });
      });
    }
    hydrateShareWidgets(document);
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", initWebShare, { once: true });
  } else {
    initWebShare();
  }

  window.DTHShare = {
    sanitizeShareUrl,
    buildTelegramShareUrl,
    buildZaloShareUrl,
    share,
    hydrate: hydrateShareWidgets,
    renderHtml,
    showToast: showShareToast,
  };
})();
