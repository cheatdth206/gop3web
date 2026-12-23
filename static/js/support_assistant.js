/* ==========================================================================
   DTHub 24/7 Support Assistant Widget (Quiet Luxury 2026 — Vanilla ES6)
   - Zero-dependency floating concierge widget across public routes
   - Auto-hidden on /admin*
   - Zero idle polling: fetches live FAQ only on open, AbortController 8s timeout
   - 100% XSS-safe rendering (strict escHtml + URL allowlist, zero raw innerHTML)
   - Connects: GET /api/public/assistant/faq, POST /api/public/assistant,
               POST /api/public/support-tickets (-> /admin/inbox)
   ========================================================================== */
(function (global) {
  "use strict";

  const REQUEST_TIMEOUT_MS = 8000;
  const FAQ_CACHE_TTL_MS = 120000;
  const ORDER_CODE_EXTRACT_RE = /(?:^|[\s(#:,])#([A-Z]{2,6}[A-Z0-9]{4,20})\b|(?:^|[\s(:])([A-Z]{2,6}[A-Z0-9]*\d[A-Z0-9]{2,18})\b/i;
  const ORDER_CODE_GLOBAL_RE = /#([A-Z]{2,6}[A-Z0-9]{4,20})\b|\b([A-Z]{2,6}[A-Z0-9]*\d[A-Z0-9]{2,18})\b/gi;
  const HEX_COLOR_RE = /^[0-9A-F]{6}$/i;

  const CORE_CHIPS = [
    { id: "pricing", label: "Bảng giá dịch vụ", query: "Bảng giá dịch vụ hiện tại", icon: "tag" },
    { id: "locket", label: "Cài Locket Gold", query: "Hướng dẫn cài Locket Gold", icon: "heart" },
    { id: "warranty", label: "Bảo hành & Hoàn tiền", query: "Chính sách bảo hành và hoàn tiền", icon: "shield" },
    { id: "lookup", label: "Tra mã đơn #", query: "", icon: "search" }
  ];

  const state = {
    initialized: false,
    isOpen: false,
    isSending: false,
    isTicketOpen: false,
    isTicketSubmitting: false,
    isFaqExpanded: false,
    faqLoadedAt: 0,
    faqLoading: false,
    faqData: null,
    lastOrderCode: "",
    lastTicketSubject: "",
    lastFocusedEl: null,
    messages: [],
    rafRepositionId: 0
  };

  let dom = null;

  // --------------------------------------------------------------------------
  // Security & Formatting Helpers
  // --------------------------------------------------------------------------
  function escHtml(value) {
    return String(value == null ? "" : value)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function safeHref(rawUrl) {
    const raw = String(rawUrl == null ? "" : rawUrl).trim();
    if (!raw) return "";
    if (raw.startsWith("/") && !raw.startsWith("//")) {
      return raw;
    }
    try {
      const parsed = new URL(raw, global.location ? global.location.origin : "https://dth206.vercel.app");
      const proto = String(parsed.protocol || "").toLowerCase();
      if (proto === "http:" || proto === "https:") {
        return parsed.href;
      }
    } catch (_) {}
    return "";
  }

  function isLikelyHexColor(code) {
    return HEX_COLOR_RE.test(String(code || ""));
  }

  function extractOrderCode(text) {
    const raw = String(text == null ? "" : text).trim();
    if (!raw) return "";
    const match = raw.match(ORDER_CODE_EXTRACT_RE);
    if (!match) return "";
    const candidate = String(match[1] || match[2] || "").trim().toUpperCase();
    if (!candidate || (match[1] && isLikelyHexColor(candidate))) {
      return "";
    }
    return candidate;
  }

  function formatTimeNow() {
    try {
      const now = new Date();
      const hh = String(now.getHours()).padStart(2, "0");
      const mm = String(now.getMinutes()).padStart(2, "0");
      return hh + ":" + mm;
    } catch (_) {
      return "";
    }
  }

  function appendInlineNodes(parent, text) {
    const raw = String(text == null ? "" : text);
    if (!raw) return;
    // Tokenize **bold**, #ORDER_CODE, and http(s):// or /relative links safely using DOM nodes
    const tokenRe = /(\*\*[^*\r\n]{1,140}\*\*|#[A-Z]{2,6}[A-Z0-9]{4,20}\b|\b[A-Z]{2,6}[A-Z0-9]*\d[A-Z0-9]{2,18}\b|https?:\/\/[^\s<>()]+|(?:^|(?<=[\s(]))\/[a-z0-9][a-z0-9\-_/?=&.%#]*)/gi;
    let lastIndex = 0;
    let match;
    while ((match = tokenRe.exec(raw)) !== null) {
      if (match.index > lastIndex) {
        parent.appendChild(document.createTextNode(raw.slice(lastIndex, match.index)));
      }
      const token = match[0];
      if (token.startsWith("**") && token.endsWith("**") && token.length > 4) {
        const strong = document.createElement("strong");
        strong.textContent = token.slice(2, -2);
        parent.appendChild(strong);
      } else if (token.startsWith("http://") || token.startsWith("https://") || token.startsWith("/")) {
        const trailingMatch = token.match(/([.,!?;:)]+)$/);
        const cleanRaw = trailingMatch ? token.slice(0, -trailingMatch[1].length) : token;
        const href = safeHref(cleanRaw);
        if (href) {
          const a = document.createElement("a");
          a.className = "dth-asst-link";
          a.href = href;
          if (href.startsWith("http://") || href.startsWith("https://")) {
            a.target = "_blank";
            a.rel = "noopener noreferrer";
          }
          a.textContent = cleanRaw;
          parent.appendChild(a);
          if (trailingMatch) {
            parent.appendChild(document.createTextNode(trailingMatch[1]));
          }
        } else {
          parent.appendChild(document.createTextNode(token));
        }
      } else {
        const isHash = token.startsWith("#");
        const code = (isHash ? token.slice(1) : token).toUpperCase();
        if (!code || (isHash && isLikelyHexColor(code))) {
          parent.appendChild(document.createTextNode(token));
        } else {
          const btn = document.createElement("button");
          btn.type = "button";
          btn.className = code.startsWith("TKT") ? "dth-asst-order-chip is-ticket" : "dth-asst-order-chip";
          btn.setAttribute("data-order-lookup", code);
          btn.title = "Bấm để xử lý mã #" + code;
          btn.textContent = "#" + code;
          parent.appendChild(btn);
        }
      }
      lastIndex = tokenRe.lastIndex;
    }
    if (lastIndex < raw.length) {
      parent.appendChild(document.createTextNode(raw.slice(lastIndex)));
    }
  }

  function appendKeyValRow(parent, lineText) {
    const clean = String(lineText || "").trim();
    if (!clean) return;
    const row = document.createElement("div");
    row.className = "dth-asst-struct-row";
    const colonIdx = clean.indexOf(": ");
    if (colonIdx > 0 && colonIdx <= 48 && !/^https?:/i.test(clean)) {
      const key = clean.slice(0, colonIdx).trim();
      const val = clean.slice(colonIdx + 2).trim();
      const keyEl = document.createElement("strong");
      keyEl.className = "dth-asst-struct-key";
      appendInlineNodes(keyEl, key + ":");
      const valEl = document.createElement("span");
      valEl.className = "dth-asst-struct-val";
      appendInlineNodes(valEl, val);
      row.appendChild(keyEl);
      row.appendChild(valEl);
    } else {
      appendInlineNodes(row, clean);
    }
    parent.appendChild(row);
  }

  function renderSafeReplyNode(rawText) {
    const frag = document.createDocumentFragment();
    const text = String(rawText == null ? "" : rawText).trim();
    if (!text) return frag;

    if (text.includes("•")) {
      const parts = text.split(/\s*•\s*/).map(function (s) { return s.trim(); }).filter(Boolean);
      let startIdx = 0;
      if (parts.length > 1 && !parts[0].includes("|") && /:\s*$/.test(parts[0])) {
        const lead = document.createElement("p");
        lead.className = "dth-asst-p is-lead";
        appendInlineNodes(lead, parts[0]);
        frag.appendChild(lead);
        startIdx = 1;
      }
      const ul = document.createElement("ul");
      ul.className = "dth-asst-struct-list";
      for (let i = startIdx; i < parts.length; i += 1) {
        const li = document.createElement("li");
        li.className = "dth-asst-struct-item";
        const subRows = parts[i].split(/\s*\|\s*/).map(function (s) { return s.trim(); }).filter(Boolean);
        if (subRows.length > 1) {
          subRows.forEach(function (sr) { appendKeyValRow(li, sr); });
        } else {
          appendKeyValRow(li, parts[i]);
        }
        ul.appendChild(li);
      }
      frag.appendChild(ul);
      return frag;
    }

    if (text.includes("|")) {
      const rows = text.split(/\s*\|\s*/).map(function (s) { return s.trim(); }).filter(Boolean);
      const box = document.createElement("div");
      box.className = "dth-asst-struct-group";
      rows.forEach(function (r) { appendKeyValRow(box, r); });
      frag.appendChild(box);
      return frag;
    }

    const lines = text.split(/\r?\n/);
    lines.forEach(function (line) {
      const trimmed = line.trim();
      if (!trimmed) return;
      const p = document.createElement("p");
      p.className = "dth-asst-p";
      appendInlineNodes(p, trimmed);
      frag.appendChild(p);
    });
    return frag;
  }

  function formatSafeReplyHtml(rawText) {
    const host = document.createElement("div");
    host.appendChild(renderSafeReplyNode(rawText));
    return host.innerHTML;
  }

  function isAdminRoute() {
    try {
      const path = String((global.location && global.location.pathname) || "").toLowerCase();
      if (/^\/admin(?:\/|-|$)/.test(path)) return true;
      if (document.body && (document.body.classList.contains("admin-body") || document.body.dataset.page === "admin")) {
        return true;
      }
      if (document.querySelector('meta[name="dth-no-assistant"][content="1"]')) {
        return true;
      }
    } catch (_) {}
    return false;
  }

  function sanitizePhone(raw) {
    let digits = String(raw == null ? "" : raw).replace(/\D/g, "");
    if (digits.startsWith("84") && digits.length === 11) {
      digits = "0" + digits.slice(2);
    }
    return digits.slice(0, 20);
  }

  function fmtCurrencyVnd(amount) {
    const num = Number(amount);
    if (!Number.isFinite(num) || num <= 0) return "";
    if (global.DTHCurrency && typeof global.DTHCurrency.formatPrice === "function") {
      try {
        return String(global.DTHCurrency.formatPrice(num));
      } catch (_) {}
    }
    return Math.round(num).toLocaleString("vi-VN") + "đ";
  }

  // --------------------------------------------------------------------------
  // Page Context Helpers (Recent orders, Zalo prefill, On-page navigation)
  // --------------------------------------------------------------------------
  function getRecentOrdersFromStorage() {
    const keys = ["dth_my_orders", "dth_recent_orders_v1", "dth_recent_orders"];
    const seen = new Set();
    const out = [];
    try {
      for (let i = 0; i < keys.length; i += 1) {
        const raw = global.localStorage ? global.localStorage.getItem(keys[i]) : null;
        if (!raw) continue;
        const parsed = JSON.parse(raw);
        if (!Array.isArray(parsed)) continue;
        for (let j = 0; j < parsed.length; j += 1) {
          const item = parsed[j];
          if (!item || typeof item !== "object") continue;
          const code = String(item.order_code || item.order_id || "").trim().replace(/^#/, "").toUpperCase();
          if (!code || seen.has(code)) continue;
          seen.add(code);
          out.push({
            order_code: code,
            package_name: String(item.package_name || item.service_label || "Đơn DTHub"),
            status: String(item.status || "")
          });
          if (out.length >= 4) return out;
        }
      }
    } catch (_) {}
    return out;
  }

  function detectContextOrderCode() {
    try {
      const path = String((global.location && global.location.pathname) || "");
      const mPath = path.match(/^\/track\/([A-Za-z0-9_-]{4,64})/i);
      if (mPath && mPath[1]) return mPath[1].toUpperCase();
      const search = String((global.location && global.location.search) || "");
      if (search) {
        const sp = new URLSearchParams(search);
        const qOrder = sp.get("order") || sp.get("order_id") || sp.get("order_code");
        if (qOrder) return String(qOrder).replace(/^#/, "").trim().toUpperCase();
      }
      const lookupInput = document.getElementById("lookupInput");
      if (lookupInput && lookupInput.value) {
        const code = extractOrderCode(lookupInput.value);
        if (code) return code;
      }
    } catch (_) {}
    return state.lastOrderCode || "";
  }

  function detectContextZaloPhone() {
    const ids = ["zaloInput", "mxhZaloInput", "mxhZalo", "hotLikeZalo", "hotlikeZalo", "locketZalo", "cartZaloInput", "vipPhoneInput"];
    for (let i = 0; i < ids.length; i += 1) {
      const el = document.getElementById(ids[i]);
      if (el && el.value) {
        const cleaned = sanitizePhone(el.value);
        if (cleaned.length >= 8) return cleaned;
      }
    }
    return "";
  }

  function canSwitchHomeTab(tabKey) {
    return typeof global.switchTab === "function" && Boolean(document.getElementById("panel-" + tabKey));
  }

  function navigateAction(action) {
    if (!action) return;
    if (action.type === "ticket") {
      openTicketForm(action.order_code || "", action.subject || "");
      return;
    }
    if (action.type === "tab" && action.tab) {
      const tabKey = String(action.tab).trim().toLowerCase();
      if (canSwitchHomeTab(tabKey)) {
        closePanel(false);
        try {
          global.switchTab(tabKey);
          if (tabKey === "lookup" && action.order_code) {
            const lookupInput = document.getElementById("lookupInput");
            if (lookupInput) {
              lookupInput.value = action.order_code;
              lookupInput.dispatchEvent(new Event("input", { bubbles: true }));
            }
            const lookupBtn = document.getElementById("btnLookup") || document.getElementById("lookupBtn");
            if (lookupBtn && typeof lookupBtn.click === "function") {
              lookupBtn.click();
            } else if (typeof global.lookupOrder === "function") {
              global.lookupOrder();
            }
          }
          const targetPanel = document.getElementById("panel-" + tabKey);
          if (targetPanel && typeof targetPanel.scrollIntoView === "function") {
            targetPanel.scrollIntoView({ behavior: "smooth", block: "start" });
          }
        } catch (_) {}
        return;
      }
      const fallbackUrl = tabKey === "lookup"
        ? (action.order_code ? "/track/" + encodeURIComponent(action.order_code) : "/tra-cuu")
        : "/?tab=" + encodeURIComponent(tabKey);
      const safeDest = safeHref(fallbackUrl);
      if (safeDest && global.location) {
        global.location.assign(safeDest);
      }
      return;
    }
    if (action.href) {
      const safeDest = safeHref(action.href);
      if (safeDest && global.location) {
        global.location.assign(safeDest);
      }
    }
  }

  // --------------------------------------------------------------------------
  // Network Helper (AbortController 8s timeout)
  // --------------------------------------------------------------------------
  async function fetchJsonWithTimeout(url, options, timeoutMs) {
    const ms = Number(timeoutMs) > 0 ? Number(timeoutMs) : REQUEST_TIMEOUT_MS;
    const hasAbort = typeof AbortController === "function";
    const ctrl = hasAbort ? new AbortController() : null;
    const timer = ctrl ? setTimeout(function () {
      try { ctrl.abort(); } catch (_) {}
    }, ms) : null;

    const reqOpts = Object.assign({ credentials: "same-origin" }, options || {});
    reqOpts.headers = Object.assign(
      {
        Accept: "application/json",
        "X-Requested-With": "XMLHttpRequest"
      },
      reqOpts.headers || {}
    );
    if (ctrl) {
      reqOpts.signal = ctrl.signal;
    }

    try {
      const res = await fetch(url, reqOpts);
      const data = await res.json().catch(function () { return {}; });
      return { ok: res.ok, status: res.status, data: data };
    } finally {
      if (timer) clearTimeout(timer);
    }
  }

  // --------------------------------------------------------------------------
  // Scoped Quiet Luxury Stylesheet (Works with or without style.css)
  // --------------------------------------------------------------------------
  function injectStyles() {
    if (document.getElementById("dth-assistant-styles")) return;
    const style = document.createElement("style");
    style.id = "dth-assistant-styles";
    style.textContent = [
      ".dth-assistant-launcher, .dth-assistant-panel, .dth-assistant-panel *, .dth-asst-backdrop {",
      "  box-sizing: border-box;",
      "}",
      ".dth-asst-backdrop {",
      "  position: fixed;",
      "  inset: 0;",
      "  z-index: 9540;",
      "  background: rgba(17, 17, 17, 0.42);",
      "  backdrop-filter: blur(2px);",
      "  -webkit-backdrop-filter: blur(2px);",
      "  opacity: 0;",
      "  transition: opacity 0.2s cubic-bezier(.16, 1, .3, 1);",
      "}",
      ".dth-asst-backdrop[hidden] { display: none !important; }",
      ".dth-asst-backdrop.is-visible { opacity: 1; }",
      "#dthAssistantLauncher.dth-assistant-launcher,",
      ".dth-assistant-launcher {",
      "  position: fixed;",
      "  right: 16px;",
      "  bottom: max(16px, env(safe-area-inset-bottom, 16px));",
      "  z-index: 9520;",
      "  display: inline-flex;",
      "  align-items: center;",
      "  justify-content: center;",
      "  gap: 0;",
      "  width: 58px;",
      "  min-width: 58px;",
      "  max-width: 58px;",
      "  height: 58px;",
      "  min-height: 58px;",
      "  padding: 0;",
      "  border-radius: 50%;",
      "  background: var(--primary-bg);",
      "  color: var(--on-primary);",
      "  border: 1.5px solid var(--border-tint-gold);",
      "  font-family: var(--font-sans, -apple-system, BlinkMacSystemFont, \"Segoe UI\", Roboto, sans-serif);",
      "  font-size: 0.78rem;",
      "  font-weight: 600;",
      "  line-height: 1;",
      "  white-space: nowrap;",
      "  box-shadow: var(--shadow-modal);",
      "  cursor: pointer;",
      "  transition: transform 0.2s cubic-bezier(.16, 1, .3, 1), opacity 0.2s cubic-bezier(.16, 1, .3, 1), box-shadow 0.2s cubic-bezier(.16, 1, .3, 1);",
      "}",
      "#dthAssistantLauncher.dth-assistant-launcher:hover { transform: translateY(-2px) scale(1.03); }",
      "#dthAssistantLauncher.dth-assistant-launcher:active { transform: translateY(0) scale(1); }",
      "#dthAssistantLauncher.dth-assistant-launcher.is-panel-open { opacity: 0; pointer-events: none; transform: scale(0.86); }",
      "#dthAssistantLauncher.dth-assistant-launcher > span:not(.dth-asst-launcher-dot),",
      ".dth-assistant-launcher > span:not(.dth-asst-launcher-dot) {",
      "  position: absolute; width: 1px; height: 1px; padding: 0; margin: -1px; overflow: hidden; clip: rect(0, 0, 0, 0); white-space: nowrap; border: 0;",
      "}",
      "#dthAssistantLauncher.dth-assistant-launcher svg { width: 20px; height: 20px; flex-shrink: 0; }",
      ".dth-assistant-launcher:focus-visible,",
      ".dth-assistant-panel button:focus-visible,",
      ".dth-assistant-panel a:focus-visible,",
      ".dth-assistant-panel .dth-asst-field:focus-visible {",
      "  outline: 2px solid var(--brand);",
      "  outline-offset: 2px;",
      "}",
      ".dth-asst-launcher-dot {",
      "  position: absolute;",
      "  top: 4px;",
      "  right: 4px;",
      "  width: 9px;",
      "  height: 9px;",
      "  border-radius: 999px;",
      "  background: var(--success);",
      "  border: 2px solid var(--bg-surface);",
      "  flex-shrink: 0;",
      "}",
      ".dth-assistant-panel {",
      "  position: fixed;",
      "  right: 12px;",
      "  bottom: 84px;",
      "  z-index: 9550;",
      "  width: min(420px, calc(100vw - 24px));",
      "  max-height: min(620px, calc(100dvh - 24px));",
      "  border-radius: 24px;",
      "  background: var(--bg-surface);",
      "  color: var(--text-primary);",
      "  border: 1px solid var(--border-subtle);",
      "  box-shadow: 0 24px 60px -24px rgba(17, 17, 17, 0.35), 0 2px 6px rgba(17, 17, 17, 0.08);",
      "  font-family: var(--font-sans, -apple-system, BlinkMacSystemFont, \"Segoe UI\", Roboto, sans-serif);",
      "  display: flex;",
      "  flex-direction: column;",
      "  overflow: hidden;",
      "  transform-origin: bottom right;",
      "  transition: transform 0.2s cubic-bezier(.16, 1, .3, 1), opacity 0.2s cubic-bezier(.16, 1, .3, 1);",
      "}",
      ".dth-assistant-panel[hidden] { display: none !important; }",
      ".dth-asst-head {",
      "  display: flex;",
      "  align-items: center;",
      "  justify-content: space-between;",
      "  gap: 8px;",
      "  padding: 12px 16px;",
      "  background: var(--bg-surface);",
      "  border-bottom: 1px solid var(--border-subtle);",
      "  flex-shrink: 0;",
      "}",
      ".dth-asst-brand { display: flex; align-items: center; gap: 10px; min-width: 0; flex: 1 1 auto; }",
      ".dth-asst-avatar {",
      "  width: 36px; height: 36px; border-radius: 12px;",
      "  background: var(--bg-tint-gold);",
      "  color: var(--text-tint-gold);",
      "  border: 1px solid var(--border-tint-gold);",
      "  display: inline-flex; align-items: center; justify-content: center; flex-shrink: 0;",
      "}",
      ".dth-asst-title-wrap { min-width: 0; flex: 1 1 auto; }",
      ".dth-asst-title {",
      "  margin: 0; font-size: 16.5px; font-weight: 600; line-height: 1.25;",
      "  color: var(--text-primary); white-space: nowrap; overflow: hidden; text-overflow: ellipsis;",
      "}",
      ".dth-asst-sub {",
      "  display: flex; align-items: center; gap: 6px; margin-top: 2px;",
      "  font-size: 12.5px; font-weight: 500; color: var(--text-muted); min-width: 0;",
      "}",
      ".dth-asst-sub-text { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; min-width: 0; }",
      ".dth-asst-online-dot { width: 7px; height: 7px; border-radius: 999px; background: var(--success); flex-shrink: 0; }",
      ".dth-asst-head-actions { display: flex; align-items: center; gap: 6px; flex-shrink: 0; }",
      ".dth-asst-head-ticket-btn {",
      "  display: inline-flex; align-items: center; justify-content: center; gap: 5px;",
      "  min-height: 44px; padding: 0 12px; border-radius: 999px;",
      "  background: var(--bg-tint-gold); border: 1px solid var(--border-tint-gold); color: var(--text-tint-gold);",
      "  font-family: inherit; font-size: 12.5px; font-weight: 600; cursor: pointer; white-space: nowrap;",
      "  transition: background-color 0.18s ease, transform 0.18s ease;",
      "}",
      ".dth-asst-head-ticket-btn:hover { transform: translateY(-1px); }",
      ".dth-asst-close {",
      "  display: inline-flex; align-items: center; justify-content: center;",
      "  min-width: 44px; min-height: 44px; width: 44px; height: 44px; border-radius: 50%;",
      "  border: 1px solid var(--border-subtle); background: var(--bg-surface); color: var(--text-primary);",
      "  cursor: pointer; transition: background-color 0.18s ease, transform 0.18s ease;",
      "}",
      ".dth-asst-close:hover { background: var(--bg-surface-2); transform: translateY(-1px); }",
      ".dth-asst-close:active { transform: translateY(0); }",
      ".dth-asst-faq-bar {",
      "  padding: 8px 16px; background: var(--bg-surface); border-bottom: 1px solid var(--border-subtle); flex-shrink: 0;",
      "}",
      ".dth-asst-faq-summary-row { display: flex; align-items: center; justify-content: space-between; gap: 8px; min-height: 36px; }",
      ".dth-asst-faq-pills {",
      "  display: flex; flex-wrap: nowrap; align-items: center; gap: 8px; flex: 1 1 auto; min-width: 0;",
      "  overflow-x: auto; scrollbar-width: none; scroll-snap-type: x proximity; padding: 2px 12px 2px 0;",
      "  -webkit-mask-image: linear-gradient(to right, black 0, black calc(100% - 16px), transparent 100%);",
      "  mask-image: linear-gradient(to right, black 0, black calc(100% - 16px), transparent 100%);",
      "}",
      ".dth-asst-faq-pills::-webkit-scrollbar { display: none; }",
      ".dth-asst-price-pill {",
      "  display: inline-flex; align-items: center; gap: 4px; padding: 4px 10px; border-radius: 999px;",
      "  background: var(--bg-surface-2); border: 1px solid var(--border-subtle); color: var(--text-secondary);",
      "  font-size: 12px; font-weight: 600; font-variant-numeric: tabular-nums; white-space: nowrap; flex-shrink: 0; scroll-snap-align: start;",
      "}",
      ".dth-asst-faq-toggle {",
      "  flex-shrink: 0; min-height: 36px; padding: 0 10px; border-radius: 999px;",
      "  border: 1px solid var(--border-subtle); background: var(--bg-surface-2); color: var(--text-primary);",
      "  font-family: inherit; font-size: 12px; font-weight: 600; cursor: pointer; white-space: nowrap;",
      "}",
      ".dth-asst-faq-drawer { margin-top: 8px; max-height: 150px; overflow-y: auto; display: flex; flex-direction: column; gap: 6px; }",
      ".dth-asst-faq-drawer[hidden] { display: none !important; }",
      ".dth-asst-faq-item {",
      "  width: 100%; text-align: left; min-height: 40px; padding: 8px 12px; border-radius: 12px;",
      "  border: 1px solid var(--border-subtle); background: var(--bg-surface-2); color: var(--text-primary);",
      "  font-family: inherit; font-size: 13px; font-weight: 500; cursor: pointer;",
      "}",
      ".dth-asst-chips {",
      "  display: flex; flex-wrap: nowrap; align-items: center; gap: 8px; padding: 8px 16px;",
      "  overflow-x: auto; scrollbar-width: none; scroll-snap-type: x proximity;",
      "  -webkit-mask-image: linear-gradient(to right, transparent 0, black 10px, black calc(100% - 14px), transparent 100%);",
      "  mask-image: linear-gradient(to right, transparent 0, black 10px, black calc(100% - 14px), transparent 100%);",
      "  border-bottom: 1px solid var(--border-subtle); background: var(--bg-surface); flex-shrink: 0;",
      "}",
      ".dth-asst-chips::-webkit-scrollbar { display: none; }",
      ".dth-asst-chip {",
      "  display: inline-flex; align-items: center; gap: 6px; min-height: 36px; padding: 6px 12px;",
      "  border-radius: 999px; border: 1px solid var(--border-subtle); background: var(--bg-surface-2);",
      "  color: var(--text-primary); font-family: inherit; font-size: 13px; font-weight: 600;",
      "  white-space: nowrap; flex-shrink: 0; scroll-snap-align: start; cursor: pointer;",
      "  transition: border-color 0.18s ease, background-color 0.18s ease;",
      "}",
      ".dth-asst-chip:hover { border-color: var(--border-strong); }",
      ".dth-asst-chip svg { width: 14px; height: 14px; flex-shrink: 0; }",
      ".dth-assistant-panel.has-conversation .dth-asst-chips { padding: 6px 16px; }",
      ".dth-assistant-panel.has-conversation .dth-asst-chip { min-height: 32px; padding: 4px 10px; font-size: 12.5px; }",
      ".dth-asst-messages {",
      "  flex: 1 1 auto; min-height: 220px; overflow-y: auto; overscroll-behavior: contain;",
      "  padding: 16px; display: flex; flex-direction: column; gap: 10px; background: var(--bg-canvas);",
      "}",
      ".dth-asst-msg { display: flex; flex-direction: column; gap: 4px; max-width: 86%; }",
      ".dth-asst-msg.is-user { align-self: flex-end; align-items: flex-end; }",
      ".dth-asst-msg.is-bot { align-self: flex-start; align-items: flex-start; }",
      ".dth-asst-bot-row { display: flex; align-items: flex-end; gap: 8px; max-width: 100%; }",
      ".dth-asst-bot-ava {",
      "  width: 28px; height: 28px; border-radius: 999px; flex-shrink: 0;",
      "  background: var(--bg-tint-gold); border: 1px solid var(--border-tint-gold); color: var(--text-tint-gold);",
      "  display: inline-flex; align-items: center; justify-content: center;",
      "}",
      ".dth-asst-bot-ava svg { width: 14px; height: 14px; }",
      ".dth-asst-msg.is-grouped .dth-asst-bot-ava { visibility: hidden; }",
      ".dth-asst-bubble {",
      "  padding: 12px 16px; border-radius: 18px; font-size: 15px; line-height: 1.5;",
      "  word-break: break-word; overflow-wrap: anywhere; max-width: 100%;",
      "}",
      ".dth-asst-msg.is-user .dth-asst-bubble {",
      "  background: var(--primary-bg); color: var(--on-primary); border: 1px solid var(--primary-bg); border-bottom-right-radius: 4px;",
      "}",
      ".dth-asst-msg.is-bot .dth-asst-bubble {",
      "  background: var(--bg-surface); color: var(--text-primary); border: 1px solid var(--border-subtle); border-bottom-left-radius: 4px;",
      "}",
      ".dth-asst-time { font-size: 12px; color: var(--text-muted); margin-top: 2px; padding: 0 4px; }",
      ".dth-asst-p { margin: 0 0 6px; } .dth-asst-p:last-child { margin-bottom: 0; } .dth-asst-p.is-lead { font-weight: 600; }",
      ".dth-asst-struct-list { list-style: none; margin: 4px 0 0; padding: 0; display: flex; flex-direction: column; gap: 8px; }",
      ".dth-asst-struct-item {",
      "  padding: 8px 10px; border-radius: 12px; background: var(--bg-surface-2); border: 1px solid var(--border-subtle);",
      "  display: flex; flex-direction: column; gap: 4px;",
      "}",
      ".dth-asst-struct-group { display: flex; flex-direction: column; gap: 6px; }",
      ".dth-asst-struct-row { display: flex; flex-wrap: wrap; align-items: baseline; justify-content: space-between; gap: 4px 8px; }",
      ".dth-asst-struct-key { font-weight: 600; color: var(--text-primary); }",
      ".dth-asst-struct-val { font-weight: 600; color: var(--text-secondary); }",
      ".dth-asst-link { color: var(--text-tint-gold); text-decoration: underline; overflow-wrap: anywhere; }",
      ".dth-asst-typing-dots { display: inline-flex; align-items: center; gap: 5px; height: 18px; padding: 0 2px; }",
      ".dth-asst-typing-dots span {",
      "  width: 6px; height: 6px; border-radius: 50%; background: var(--text-muted);",
      "  animation: dthAsstDot 1.1s infinite ease-in-out;",
      "}",
      ".dth-asst-typing-dots span:nth-child(2) { animation-delay: 0.16s; }",
      ".dth-asst-typing-dots span:nth-child(3) { animation-delay: 0.32s; }",
      "@keyframes dthAsstDot { 0%, 80%, 100% { opacity: 0.35; transform: scale(0.85); } 40% { opacity: 1; transform: scale(1); } }",
      ".dth-asst-order-chip {",
      "  display: inline-flex; align-items: center; padding: 1px 6px; margin: 0 1px; border-radius: 6px;",
      "  border: 1px solid var(--border-tint-gold); background: var(--bg-tint-gold); color: var(--text-tint-gold);",
      "  font-family: var(--font-mono, ui-monospace, monospace); font-size: 13px; font-weight: 600;",
      "  font-variant-numeric: tabular-nums; cursor: pointer;",
      "}",
      ".dth-asst-order-chip.is-ticket {",
      "  border-color: var(--border-tint-emerald); background: var(--bg-tint-emerald); color: var(--text-tint-emerald);",
      "}",
      ".dth-asst-actions { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 4px; }",
      ".dth-asst-action-btn {",
      "  display: inline-flex; align-items: center; gap: 5px; min-height: 36px; padding: 6px 12px;",
      "  border-radius: 10px; border: 1px solid var(--border-subtle); background: var(--bg-surface);",
      "  color: var(--text-primary); font-family: inherit; font-size: 13px; font-weight: 600; text-decoration: none; cursor: pointer;",
      "}",
      ".dth-asst-action-btn.is-primary { background: var(--primary-bg); color: var(--on-primary); border-color: var(--primary-bg); }",
      ".dth-asst-action-btn.is-escalate { background: var(--bg-tint-gold); border-color: var(--border-tint-gold); color: var(--text-tint-gold); }",
      ".dth-asst-ticket-box {",
      "  padding: 12px 16px; background: var(--bg-surface); border-top: 1px solid var(--border-strong);",
      "  display: flex; flex-direction: column; gap: 8px; max-height: min(320px, 50dvh); overflow-y: auto; flex-shrink: 0;",
      "}",
      ".dth-asst-ticket-box[hidden] { display: none !important; }",
      ".dth-asst-ticket-head { display: flex; align-items: center; justify-content: space-between; gap: 8px; }",
      ".dth-asst-ticket-title { margin: 0; font-size: 14px; font-weight: 600; color: var(--text-primary); }",
      ".dth-asst-ticket-cancel {",
      "  border: none; background: transparent; color: var(--text-muted); font-family: inherit;",
      "  font-size: 13px; font-weight: 600; cursor: pointer; min-height: 36px; padding: 4px 8px;",
      "}",
      ".dth-asst-ticket-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 8px; }",
      ".dth-asst-field {",
      "  width: 100%; padding: 10px 12px; border-radius: 12px; border: 1px solid var(--border-subtle);",
      "  background: var(--bg-input); color: var(--text-primary); font-family: inherit; font-size: max(16px, 1rem); font-weight: 500;",
      "}",
      ".dth-asst-ticket-feedback { font-size: 13px; font-weight: 600; color: var(--text-tint-rose); }",
      ".dth-asst-ticket-feedback[hidden] { display: none !important; }",
      ".dth-asst-ticket-submit {",
      "  width: 100%; min-height: 44px; border: none; border-radius: 12px;",
      "  background: var(--primary-bg); color: var(--on-primary); font-family: inherit; font-size: 14px; font-weight: 600; cursor: pointer;",
      "}",
      ".dth-asst-ticket-submit:disabled { opacity: 0.52; cursor: not-allowed; }",
      ".dth-asst-composer {",
      "  display: flex; align-items: flex-end; gap: 8px;",
      "  margin: 10px 16px max(12px, env(safe-area-inset-bottom, 12px));",
      "  padding: 5px 6px 5px 16px; border-radius: 24px;",
      "  background: var(--bg-surface); border: 1.5px solid var(--border-subtle); flex-shrink: 0;",
      "  transition: border-color 0.18s cubic-bezier(.16, 1, .3, 1), box-shadow 0.18s cubic-bezier(.16, 1, .3, 1);",
      "}",
      ".dth-asst-composer:focus-within {",
      "  border-color: var(--brand);",
      "  box-shadow: 0 0 0 4px var(--bg-tint-gold);",
      "}",
      ".dth-asst-input {",
      "  flex: 1 1 auto; min-width: 0; min-height: 36px; max-height: 96px; padding: 8px 4px;",
      "  border: none; background: transparent; color: var(--text-primary); resize: none;",
      "  font-family: inherit; font-size: max(16px, 1rem); line-height: 1.35; font-weight: 500;",
      "}",
      ".dth-asst-input:focus, .dth-asst-input:focus-visible { outline: none !important; box-shadow: none !important; }",
      ".dth-asst-send {",
      "  width: 44px; min-width: 44px; height: 44px; min-height: 44px; padding: 0; border: none; border-radius: 50%;",
      "  background: var(--bg-surface-2); color: var(--text-muted); opacity: 0.52; cursor: not-allowed;",
      "  display: inline-flex; align-items: center; justify-content: center; flex-shrink: 0;",
      "  transition: background-color 0.18s cubic-bezier(.16, 1, .3, 1), color 0.18s ease, opacity 0.18s ease, transform 0.18s ease;",
      "}",
      ".dth-asst-send.is-ready {",
      "  background: var(--primary-bg); color: var(--on-primary); opacity: 1; cursor: pointer;",
      "}",
      ".dth-asst-send.is-ready:hover { transform: translateY(-1px); }",
      ".dth-asst-send.is-ready:active { transform: translateY(0); }",
      ".dth-asst-order-card {",
      "  margin-top: 6px; padding: 10px 12px; border-radius: 14px; background: var(--bg-surface-2);",
      "  border: 1px solid var(--border-subtle); font-size: 13px; line-height: 1.45; display: flex; flex-direction: column; gap: 4px;",
      "}",
      ".dth-asst-order-card-head { display: flex; align-items: center; justify-content: space-between; gap: 8px; }",
      ".dth-asst-order-status {",
      "  padding: 2px 8px; border-radius: 999px; background: var(--bg-tint-gold); border: 1px solid var(--border-tint-gold);",
      "  color: var(--text-tint-gold); font-size: 11.5px; font-weight: 600; white-space: nowrap;",
      "}",
      ".dth-asst-order-status.is-done {",
      "  background: var(--bg-tint-emerald); border-color: var(--border-tint-emerald); color: var(--text-tint-emerald);",
      "}",
      ".dth-asst-order-progress { width: 100%; height: 6px; border-radius: 999px; background: var(--border-subtle); overflow: hidden; margin: 2px 0; }",
      ".dth-asst-order-progress-fill { height: 100%; border-radius: 999px; background: var(--brand); }",
      ".dth-asst-num { font-variant-numeric: tabular-nums; font-feature-settings: \"tnum\" 1, \"zero\" 0; }",
      ".dth-asst-ticket-card {",
      "  padding: 12px 14px; border-radius: 18px; background: var(--bg-tint-emerald);",
      "  border: 1px solid var(--border-tint-emerald); color: var(--text-primary); font-size: 14px; line-height: 1.45;",
      "}",
      ".dth-asst-ticket-code { font-family: var(--font-mono, ui-monospace, monospace); font-weight: 700; color: var(--text-tint-emerald); }",
      "@media (max-width: 1024px) {",
      "  #dthAssistantLauncher.dth-assistant-launcher, .dth-assistant-launcher {",
      "    width: 56px; min-width: 56px; max-width: 56px; height: 56px; min-height: 56px; padding: 0; border-radius: 50%;",
      "  }",
      "}",
      "@media (max-width: 480px) {",
      "  .dth-assistant-panel {",
      "    left: 0; right: 0; bottom: 0; width: 100%; max-height: 88dvh;",
      "    border-radius: 24px 24px 0 0; border-bottom: none;",
      "    padding-bottom: env(safe-area-inset-bottom, 0px);",
      "  }",
      "  .dth-asst-ticket-grid { grid-template-columns: minmax(0, 1fr); }",
      "}",
      "@media (prefers-reduced-motion: reduce) {",
      "  .dth-assistant-launcher, .dth-assistant-panel, .dth-asst-backdrop, .dth-asst-send, .dth-asst-close, .dth-asst-head-ticket-btn { transition: none !important; }",
      "  .dth-asst-typing-dots span { animation: none !important; opacity: 0.7; }",
      "}"
    ].join("\n");
    (document.head || document.documentElement).appendChild(style);
  }

  // --------------------------------------------------------------------------
  // Zero-Collision Floating Bounds Engine (Event-driven, Zero Idle Polling)
  // --------------------------------------------------------------------------
  function isElementVisible(el) {
    if (!el || el.hidden) return false;
    try {
      const st = global.getComputedStyle(el);
      if (!st || st.display === "none" || st.visibility === "hidden" || Number(st.opacity) === 0) {
        return false;
      }
      const rect = el.getBoundingClientRect();
      return rect.width > 0 && rect.height > 0;
    } catch (_) {
      return false;
    }
  }

  function updateFloatingOffsets() {
    if (!dom || !dom.launcher || !dom.panel) return;
    const vw = global.innerWidth || document.documentElement.clientWidth || 1024;
    const vh = global.innerHeight || document.documentElement.clientHeight || 768;
    const isMobile = vw <= 768;

    let minBottomBar = isMobile ? 16 : 20;
    let launcherBottom = minBottomBar;
    let hasMeasuredFixedBar = false;

    // 1. Always clear full-width bottom bars on mobile (Bottom Nav & Sticky Checkout)
    const bottomBars = document.querySelectorAll(
      "#mobileBottomNav, .mobile-bottom-nav, #mobileStickyCheckoutBar, .dth-mobile-sticky-checkout"
    );
    bottomBars.forEach(function (bar) {
      if (!isElementVisible(bar)) return;
      const rect = bar.getBoundingClientRect();
      if (rect.bottom >= vh - 220 && rect.top < vh) {
        hasMeasuredFixedBar = true;
        const occupied = Math.ceil(vh - rect.top + 12);
        minBottomBar = Math.max(minBottomBar, occupied);
        launcherBottom = Math.max(launcherBottom, occupied);
      }
    });

    // 2. Stack above bottom-right floating buttons (Cart FAB, fixed Zalo/Telegram widgets)
    const rightZoneLeft = Math.max(0, vw - 240);
    const cornerSelectors = [
      "#floatingCartBtn",
      ".dth-cart-fab",
      "[class*='zalo']",
      "[class*='telegram']",
      "a[href*='zalo.me']",
      "a[href*='t.me']"
    ].join(",");
    document.querySelectorAll(cornerSelectors).forEach(function (el) {
      if (el === dom.launcher || dom.panel.contains(el)) return;
      if (!isElementVisible(el)) return;
      try {
        const st = global.getComputedStyle(el);
        if (!st || st.position !== "fixed") return;
        const rect = el.getBoundingClientRect();
        if (rect.right >= rightZoneLeft && rect.top >= vh - 280 && rect.bottom <= vh + 8) {
          hasMeasuredFixedBar = true;
          const occupied = Math.ceil(vh - rect.top + 12);
          launcherBottom = Math.max(launcherBottom, occupied);
        }
      } catch (_) {}
    });

    if (isMobile && !hasMeasuredFixedBar && document.querySelector("#mobileBottomNav, .mobile-bottom-nav")) {
      launcherBottom = Math.max(launcherBottom, 76);
    }

    dom.launcher.style.bottom = hasMeasuredFixedBar
      ? launcherBottom + "px"
      : "calc(" + launcherBottom + "px + env(safe-area-inset-bottom, 0px))";

    // Expose exact vertical offset so AI Consult FAB (#btnOpenAiConsult) stacks cleanly 12px above this launcher
    try {
      const lRectStack = dom.launcher.getBoundingClientRect();
      const lHeightStack = lRectStack && lRectStack.height > 0 ? lRectStack.height : (isMobile ? 44 : 58);
      const fabGapBottom = Math.ceil(launcherBottom + lHeightStack + 12);
      const fabBottomVal = hasMeasuredFixedBar
        ? fabGapBottom + "px"
        : "calc(" + fabGapBottom + "px + env(safe-area-inset-bottom, 0px))";
      document.documentElement.style.setProperty("--dth-ai-fab-bottom", fabBottomVal);
      document.documentElement.style.setProperty("--dth-ai-panel-bottom", (fabGapBottom + 60) + "px");
    } catch (_) {}

    if (!dom.panel.hidden) {
      const isBottomSheet = vw <= 480;
      const vvHeight = (global.visualViewport && global.visualViewport.height) ? Math.floor(global.visualViewport.height) : vh;
      if (isBottomSheet) {
        dom.panel.style.bottom = "0px";
        dom.panel.style.maxHeight = Math.max(280, Math.min(Math.round(vvHeight * 0.88), vvHeight - 12)) + "px";
      } else {
        let panelBottom;
        if (isMobile) {
          panelBottom = Math.max(launcherBottom, minBottomBar);
        } else {
          const lRect = dom.launcher.getBoundingClientRect();
          const lHeight = lRect && lRect.height > 0 ? lRect.height : 58;
          panelBottom = Math.ceil(launcherBottom + lHeight + 12);
        }
        dom.panel.style.bottom = hasMeasuredFixedBar
          ? panelBottom + "px"
          : "calc(" + panelBottom + "px + env(safe-area-inset-bottom, 0px))";
        const maxAvail = Math.max(260, vvHeight - panelBottom - 16);
        dom.panel.style.maxHeight = Math.min(620, maxAvail) + "px";
      }
    }
  }

  function scheduleReposition() {
    if (state.rafRepositionId) return;
    if (typeof global.requestAnimationFrame === "function") {
      state.rafRepositionId = global.requestAnimationFrame(function () {
        state.rafRepositionId = 0;
        updateFloatingOffsets();
      });
    } else {
      updateFloatingOffsets();
    }
  }

  // --------------------------------------------------------------------------
  // UI Construction & Rendering
  // --------------------------------------------------------------------------
  function buildSvgIcon(kind) {
    const svgAttrs = 'width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"';
    if (kind === "headset") {
      return (
        "<svg " + svgAttrs + ">" +
          '<path d="M3 18v-6a9 9 0 0 1 18 0v6"></path>' +
          '<path d="M21 19a2 2 0 0 1-2 2h-1a2 2 0 0 1-2-2v-3a2 2 0 0 1 2-2h3zM3 19a2 2 0 0 0 2 2h1a2 2 0 0 0 2-2v-3a2 2 0 0 0-2-2H3z"></path>' +
        "</svg>"
      );
    }
    if (kind === "close") {
      return "<svg " + svgAttrs + '><path d="M18 6L6 18"></path><path d="M6 6l12 12"></path></svg>';
    }
    if (kind === "send") {
      return "<svg " + svgAttrs + '><path d="M12 19V5"></path><path d="M5 12l7-7 7 7"></path></svg>';
    }
    if (kind === "ticket") {
      return "<svg " + svgAttrs + '><path d="M2 9a3 3 0 0 1 0 6v2a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2v-2a3 3 0 0 1 0-6V7a2 2 0 0 0-2-2H4a2 2 0 0 0-2 2Z"></path><path d="M13 5v2"></path><path d="M13 17v2"></path><path d="M13 11v2"></path></svg>';
    }
    if (kind === "tag") {
      return "<svg " + svgAttrs + '><path d="M12 2H2v10l9.29 9.29c.94.94 2.48.94 3.42 0l6.58-6.58c.94-.94.94-2.48 0-3.42L12 2Z"></path><path d="M7 7h.01"></path></svg>';
    }
    if (kind === "heart") {
      return "<svg " + svgAttrs + '><path d="M19 14c1.49-1.46 3-3.21 3-5.5A5.5 5.5 0 0 0 16.5 3c-1.76 0-3 .5-4.5 2-1.5-1.5-2.74-2-4.5-2A5.5 5.5 0 0 0 2 8.5c0 2.3 1.5 4.05 3 5.5l7 7Z"></path></svg>';
    }
    if (kind === "shield") {
      return "<svg " + svgAttrs + '><path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10Z"></path></svg>';
    }
    if (kind === "search") {
      return "<svg " + svgAttrs + '><circle cx="11" cy="11" r="8"></circle><path d="m21 21-4.3-4.3"></path></svg>';
    }
    return (
      "<svg " + svgAttrs + ">" +
        '<path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"></path>' +
      "</svg>"
    );
  }

  function updateSendButtonState() {
    if (!dom || !dom.sendBtn || !dom.chatInput) return;
    const hasText = String(dom.chatInput.value || "").trim().length > 0;
    const ready = hasText && !state.isSending;
    dom.sendBtn.disabled = !ready;
    dom.sendBtn.setAttribute("aria-disabled", ready ? "false" : "true");
    dom.sendBtn.classList.toggle("is-ready", ready);
  }

  function createDom() {
    const backdrop = document.createElement("div");
    backdrop.id = "dthAssistantBackdrop";
    backdrop.className = "dth-asst-backdrop";
    backdrop.hidden = true;

    const launcher = document.createElement("button");
    launcher.type = "button";
    launcher.id = "dthAssistantLauncher";
    launcher.className = "dth-assistant-launcher";
    launcher.setAttribute("aria-label", "Mở trợ lý DTHub 24/7");
    launcher.setAttribute("title", "Trợ lý DTHub 24/7");
    launcher.setAttribute("aria-expanded", "false");
    launcher.setAttribute("aria-controls", "dthAssistantPanel");
    launcher.setAttribute("aria-haspopup", "dialog");
    launcher.innerHTML =
      buildSvgIcon("headset") +
      "<span>Trợ lý 24/7</span>" +
      '<span class="dth-asst-launcher-dot" aria-hidden="true"></span>';

    const panel = document.createElement("section");
    panel.id = "dthAssistantPanel";
    panel.className = "dth-assistant-panel";
    panel.setAttribute("role", "dialog");
    panel.setAttribute("aria-modal", "true");
    panel.setAttribute("aria-labelledby", "dthAssistantTitle");
    panel.hidden = true;

    panel.innerHTML =
      '<div class="dth-asst-head">' +
        '<div class="dth-asst-brand">' +
          '<div class="dth-asst-avatar" aria-hidden="true">' + buildSvgIcon("headset") + "</div>" +
          '<div class="dth-asst-title-wrap">' +
            '<h2 class="dth-asst-title" id="dthAssistantTitle">Trợ lý DTHub 24/7</h2>' +
            '<div class="dth-asst-sub"><span class="dth-asst-online-dot" aria-hidden="true"></span><span class="dth-asst-sub-text">Trực tuyến 24/7</span></div>' +
          "</div>" +
        "</div>" +
        '<div class="dth-asst-head-actions">' +
          '<button type="button" class="dth-asst-head-ticket-btn" id="dthAsstToggleTicketBtn" aria-expanded="false" aria-label="Gửi Ticket hỗ trợ">' + buildSvgIcon("ticket") + "<span>Ticket</span></button>" +
          '<button type="button" class="dth-asst-close" id="dthAsstCloseBtn" aria-label="Đóng trợ lý">' + buildSvgIcon("close") + "</button>" +
        "</div>" +
      "</div>" +
      '<div class="dth-asst-faq-bar" id="dthAsstFaqBar">' +
        '<div class="dth-asst-faq-summary-row">' +
          '<div class="dth-asst-faq-pills" id="dthAsstPricePills">' +
            '<span class="dth-asst-price-pill">Đang cập nhật bảng giá...</span>' +
          "</div>" +
          '<button type="button" class="dth-asst-faq-toggle" id="dthAsstFaqToggleBtn" aria-expanded="false" hidden>FAQ</button>' +
        "</div>" +
        '<div class="dth-asst-faq-drawer" id="dthAsstFaqDrawer" hidden></div>' +
      "</div>" +
      '<div class="dth-asst-chips" id="dthAsstChips" role="region" aria-label="Gợi ý nhanh 1 chạm">' +
        CORE_CHIPS.map(function (c) {
          const extraClass = c.id === "ticket" ? " is-ticket-chip" : "";
          return (
            '<button type="button" class="dth-asst-chip' + extraClass + '" data-asst-chip="' + escHtml(c.id) + '">' +
              buildSvgIcon(c.icon) +
              "<span>" + escHtml(c.label) + "</span>" +
            "</button>"
          );
        }).join("") +
      "</div>" +
      '<div class="dth-asst-messages" id="dthAsstMessages" role="log" aria-live="polite" aria-relevant="additions"></div>' +
      '<form class="dth-asst-ticket-box" id="dthAsstTicketForm" hidden novalidate>' +
        '<div class="dth-asst-ticket-head">' +
          '<h3 class="dth-asst-ticket-title">Gửi Ticket hỗ trợ trực tiếp cho Admin</h3>' +
          '<button type="button" class="dth-asst-ticket-cancel" id="dthAsstTicketCancelBtn">Đóng</button>' +
        "</div>" +
        '<div class="dth-asst-ticket-grid">' +
          '<input type="tel" class="dth-asst-field" id="dthAsstTicketPhone" inputmode="numeric" maxlength="20" placeholder="SĐT Zalo (VD: 0912345678)" aria-label="Số điện thoại Zalo">' +
          '<input type="text" class="dth-asst-field" id="dthAsstTicketOrder" maxlength="64" placeholder="Mã đơn #... (nếu có)" aria-label="Mã đơn hàng">' +
        "</div>" +
        '<textarea class="dth-asst-field" id="dthAsstTicketBody" rows="3" maxlength="1500" placeholder="Mô tả vấn đề bạn cần Admin hỗ trợ (tối thiểu 4 ký tự)..." aria-label="Nội dung cần hỗ trợ"></textarea>' +
        '<div class="dth-asst-ticket-feedback" id="dthAsstTicketFeedback" role="alert" hidden></div>' +
        '<button type="submit" class="dth-asst-ticket-submit" id="dthAsstTicketSubmitBtn">Gửi phiếu tới Admin</button>' +
      "</form>" +
      '<form class="dth-asst-composer" id="dthAssistantForm" novalidate>' +
        '<textarea class="dth-asst-input" id="dthAssistantInput" rows="1" maxlength="500" autocomplete="off" placeholder="Hỏi giá, Locket hoặc #mã_đơn..." aria-label="Nhập câu hỏi cho trợ lý DTHub"></textarea>' +
        '<button type="submit" class="dth-asst-send" id="dthAssistantSendBtn" aria-label="Gửi tin nhắn" aria-disabled="true" disabled>' + buildSvgIcon("send") + "</button>" +
      "</form>";

    document.body.appendChild(backdrop);
    document.body.appendChild(launcher);
    document.body.appendChild(panel);

    dom = {
      backdrop: backdrop,
      launcher: launcher,
      panel: panel,
      closeBtn: document.getElementById("dthAsstCloseBtn"),
      toggleTicketBtn: document.getElementById("dthAsstToggleTicketBtn"),
      pricePills: document.getElementById("dthAsstPricePills"),
      faqToggleBtn: document.getElementById("dthAsstFaqToggleBtn"),
      faqDrawer: document.getElementById("dthAsstFaqDrawer"),
      chips: document.getElementById("dthAsstChips"),
      messages: document.getElementById("dthAsstMessages"),
      ticketForm: document.getElementById("dthAsstTicketForm"),
      ticketCancelBtn: document.getElementById("dthAsstTicketCancelBtn"),
      ticketPhone: document.getElementById("dthAsstTicketPhone"),
      ticketOrder: document.getElementById("dthAsstTicketOrder"),
      ticketBody: document.getElementById("dthAsstTicketBody"),
      ticketFeedback: document.getElementById("dthAsstTicketFeedback"),
      ticketSubmitBtn: document.getElementById("dthAsstTicketSubmitBtn"),
      chatForm: document.getElementById("dthAssistantForm"),
      chatInput: document.getElementById("dthAssistantInput"),
      sendBtn: document.getElementById("dthAssistantSendBtn")
    };
  }

  function appendUserMessage(text) {
    if (!dom || !dom.messages) return;
    if (dom.panel) dom.panel.classList.add("has-conversation");
    const item = document.createElement("div");
    item.className = "dth-asst-msg is-user";
    const bubble = document.createElement("div");
    bubble.className = "dth-asst-bubble";
    bubble.textContent = String(text || "");
    item.appendChild(bubble);
    const timeText = formatTimeNow();
    if (timeText) {
      const tm = document.createElement("div");
      tm.className = "dth-asst-time";
      tm.textContent = timeText;
      item.appendChild(tm);
    }
    dom.messages.appendChild(item);
    dom.messages.scrollTop = dom.messages.scrollHeight;
  }

  function appendLoadingMessage() {
    if (!dom || !dom.messages) return null;
    const prev = dom.messages.lastElementChild;
    const isGrouped = Boolean(prev && prev.classList && prev.classList.contains("is-bot"));
    const item = document.createElement("div");
    item.className = "dth-asst-msg is-bot is-loading" + (isGrouped ? " is-grouped" : "");
    const row = document.createElement("div");
    row.className = "dth-asst-bot-row";
    const ava = document.createElement("div");
    ava.className = "dth-asst-bot-ava";
    ava.setAttribute("aria-hidden", "true");
    ava.innerHTML = buildSvgIcon("headset");
    const bubble = document.createElement("div");
    bubble.className = "dth-asst-bubble";
    bubble.innerHTML = '<span class="dth-asst-typing-dots" aria-label="Đang trả lời"><span></span><span></span><span></span></span>';
    row.appendChild(ava);
    row.appendChild(bubble);
    item.appendChild(row);
    dom.messages.appendChild(item);
    dom.messages.scrollTop = dom.messages.scrollHeight;
    return item;
  }

  function parseHomeTabFromUrl(rawUrl) {
    const clean = safeHref(rawUrl);
    if (!clean) return null;
    try {
      const origin = (global.location && global.location.origin) || "https://dth206.vercel.app";
      const u = new URL(clean, origin);
      if (u.pathname === "/" && u.searchParams.has("tab")) {
        const tab = String(u.searchParams.get("tab") || "").trim().toLowerCase();
        const q = String(u.searchParams.get("q") || "").trim().replace(/^#/, "").toUpperCase();
        if (tab) return { tab: tab, order_code: q, hasExtraParams: u.searchParams.has("pkg") || u.searchParams.has("service") || u.searchParams.has("platform") };
      }
    } catch (_) {}
    return null;
  }

  function buildSmartActions(payload, rawUserText) {
    const actions = [];
    const seenKeys = new Set();
    const seenLabels = new Set();
    const replyLower = String((payload && payload.reply) || "").toLowerCase();
    const queryLower = String(rawUserText || "").toLowerCase();
    const combined = replyLower + " " + queryLower;
    const summaryOrder = payload && payload.order_summary && payload.order_summary.order_code;
    const orderCode = String(
      summaryOrder ||
      (payload && (payload.order_code || (payload.ticket_prefill && payload.ticket_prefill.order_code))) ||
      extractOrderCode(rawUserText) ||
      extractOrderCode(payload && payload.reply) ||
      ""
    ).trim().toUpperCase();

    function pushAction(key, item) {
      const normLabel = String((item && item.label) || "").trim().toLowerCase();
      if (!normLabel || seenKeys.has(key) || seenLabels.has(normLabel)) return;
      seenKeys.add(key);
      seenLabels.add(normLabel);
      actions.push(item);
    }

    // Explicit API-supplied actions / links (validated strictly)
    const apiLinks = []
      .concat(Array.isArray(payload && payload.actions) ? payload.actions : [])
      .concat(Array.isArray(payload && payload.links) ? payload.links : []);
    let hasApiOrderOrNav = false;
    for (let i = 0; i < apiLinks.length; i += 1) {
      const a = apiLinks[i];
      if (!a || typeof a !== "object") continue;
      const href = safeHref(a.href || a.url);
      if (!href) continue;
      hasApiOrderOrNav = true;
      const tabInfo = parseHomeTabFromUrl(href);
      if (tabInfo && !tabInfo.hasExtraParams && canSwitchHomeTab(tabInfo.tab)) {
        pushAction("tab:" + tabInfo.tab, {
          label: String(a.label || a.title || "Mở ngay"),
          type: "tab",
          tab: tabInfo.tab,
          order_code: tabInfo.order_code || orderCode,
          primary: i === 0 || Boolean(a.primary)
        });
      } else {
        pushAction("api:" + href, {
          label: String(a.label || a.title || "Mở liên kết"),
          type: "link",
          href: href,
          primary: i === 0 || Boolean(a.primary)
        });
      }
    }

    if (payload && payload.cta_url) {
      const ctaHref = safeHref(payload.cta_url);
      if (ctaHref) {
        hasApiOrderOrNav = true;
        pushAction("cta:" + ctaHref, {
          label: String(payload.cta_label || "Đặt đơn ngay"),
          type: "link",
          href: ctaHref,
          primary: true
        });
      }
    }

    if (!hasApiOrderOrNav) {
      if (combined.includes("locket")) {
        pushAction("tab:locket", { label: "Đặt Locket Gold", type: "tab", tab: "locket", primary: true });
        pushAction("tab:guide", { label: "Mở hướng dẫn", type: "tab", tab: "guide" });
      } else if (combined.includes("liên quân") || combined.includes("lien quan") || combined.includes("tăng hot")) {
        pushAction("tab:hotlike", { label: "Đặt Tăng Hot LQ", type: "tab", tab: "hotlike", primary: true });
      } else if (combined.includes("tiktok") || combined.includes("facebook") || combined.includes("mxh") || combined.includes("bảng giá")) {
        pushAction("tab:mxh", { label: "Đặt đơn MXH", type: "tab", tab: "mxh", primary: true });
      }

      if (combined.includes("bảo hành") || combined.includes("hoàn tiền") || combined.includes("refund")) {
        pushAction("api:/refund-policy", { label: "Chính sách hoàn tiền", type: "link", href: "/refund-policy" });
      }

      if (combined.includes("hướng dẫn") || combined.includes("cài")) {
        pushAction("tab:guide", { label: "Mở hướng dẫn", type: "tab", tab: "guide" });
      }
    }

    if (orderCode && !seenKeys.has("tab:lookup") && !seenKeys.has("api:/track/" + orderCode)) {
      pushAction("lookup:" + orderCode, {
        label: "Tra cứu #" + orderCode,
        type: "tab",
        tab: "lookup",
        order_code: orderCode
      });
    } else if (!hasApiOrderOrNav && (combined.includes("tra cứu") || combined.includes("mã đơn"))) {
      pushAction("tab:lookup", { label: "Tra cứu đơn", type: "tab", tab: "lookup" });
    }

    if (!payload || payload.can_escalate_ticket !== false) {
      const prefill = (payload && payload.ticket_prefill && typeof payload.ticket_prefill === "object")
        ? payload.ticket_prefill
        : {};
      pushAction("ticket", {
        label: "Gửi Ticket cho Admin",
        type: "ticket",
        order_code: String(prefill.order_code || orderCode || ""),
        subject: String(prefill.subject || ""),
        escalate: Boolean(payload && payload.can_escalate_ticket)
      });
    }

    return actions.slice(0, 4);
  }

  function renderOrderSummaryCard(summary) {
    if (!summary || typeof summary !== "object" || !summary.order_code) return null;
    const card = document.createElement("div");
    card.className = "dth-asst-order-card";
    const statusUpper = String(summary.status || "").toUpperCase();
    const isDone = Boolean(summary.can_review) || statusUpper === "COMPLETED" || statusUpper === "DONE" || statusUpper === "SUCCESS";
    const progress = Math.max(0, Math.min(100, Number(summary.progress || 0)));
    const amtText = summary.amount ? fmtCurrencyVnd(summary.amount) : String(summary.amount_formatted || "");
    const qty = Number(summary.quantity || 0);
    const delivered = Number(summary.delivered || 0);

    let metaLine = "";
    if (qty > 0) {
      metaLine += "Tiến độ: " + delivered.toLocaleString("vi-VN") + "/" + qty.toLocaleString("vi-VN") + " (" + progress + "%)";
    }
    if (summary.start_count != null) {
      metaLine += (metaLine ? " • " : "") + "Start: " + Number(summary.start_count).toLocaleString("vi-VN");
    }

    card.innerHTML =
      '<div class="dth-asst-order-card-head">' +
        '<strong class="dth-asst-num">#' + escHtml(summary.order_code) + "</strong>" +
        '<span class="dth-asst-order-status' + (isDone ? " is-done" : "") + '">' + escHtml(summary.status_text || statusUpper || "Đang xử lý") + "</span>" +
      "</div>" +
      "<div>" + escHtml(summary.package_name || "Dịch vụ DTHub") + (amtText ? ' • <strong class="dth-asst-num">' + escHtml(amtText) + "</strong>" : "") + "</div>" +
      (qty > 0
        ? '<div class="dth-asst-order-progress" aria-hidden="true"><div class="dth-asst-order-progress-fill" style="width:' + progress + '%"></div></div>'
        : "") +
      (metaLine ? '<div class="dth-asst-num" style="color:var(--text-muted, #5C5850);">' + escHtml(metaLine) + "</div>" : "") +
      (summary.masked_zalo ? '<div class="dth-asst-num" style="color:var(--text-muted, #5C5850);">Zalo: ' + escHtml(summary.masked_zalo) + "</div>" : "");
    return card;
  }

  function appendBotMessage(opts) {
    if (!dom || !dom.messages) return;
    const data = opts || {};
    const prev = dom.messages.lastElementChild;
    const isGrouped = Boolean(prev && prev.classList && prev.classList.contains("is-bot"));
    const item = document.createElement("div");
    item.className = "dth-asst-msg is-bot" + (isGrouped ? " is-grouped" : "");

    if (data.ticketReceipt && data.ticketReceipt.ticket_code) {
      const card = document.createElement("div");
      card.className = "dth-asst-ticket-card";
      const code = String(data.ticketReceipt.ticket_code).replace(/^#/, "");
      card.innerHTML =
        "<div><strong>Đã gửi phiếu hỗ trợ tới Admin (/admin/inbox)</strong></div>" +
        '<div>Mã phiếu: <span class="dth-asst-ticket-code">#' + escHtml(code) + "</span></div>" +
        "<div>" + escHtml(data.ticketReceipt.msg || "Admin sẽ phản hồi qua Zalo/hệ thống sớm nhất.") + "</div>";
      item.appendChild(card);

      const copyBar = document.createElement("div");
      copyBar.className = "dth-asst-actions";
      const copyBtn = document.createElement("button");
      copyBtn.type = "button";
      copyBtn.className = "dth-asst-action-btn";
      copyBtn.textContent = "Sao chép #" + code;
      copyBtn.addEventListener("click", function () {
        copyTextSafe("#" + code, copyBtn, "Đã sao chép ✓");
      });
      copyBar.appendChild(copyBtn);
      item.appendChild(copyBar);
    } else {
      const row = document.createElement("div");
      row.className = "dth-asst-bot-row";
      const ava = document.createElement("div");
      ava.className = "dth-asst-bot-ava";
      ava.setAttribute("aria-hidden", "true");
      ava.innerHTML = buildSvgIcon("headset");
      const bubble = document.createElement("div");
      bubble.className = "dth-asst-bubble";
      bubble.appendChild(renderSafeReplyNode(data.reply || ""));
      row.appendChild(ava);
      row.appendChild(bubble);
      item.appendChild(row);

      const orderCard = renderOrderSummaryCard(data.order_summary);
      if (orderCard) item.appendChild(orderCard);

      const actions = Array.isArray(data.actions) ? data.actions : [];
      if (actions.length > 0) {
        const bar = document.createElement("div");
        bar.className = "dth-asst-actions";
        actions.forEach(function (act) {
          if (act.type === "link" && act.href) {
            const a = document.createElement("a");
            a.className = "dth-asst-action-btn" + (act.primary ? " is-primary" : "");
            a.href = act.href;
            a.target = "_blank";
            a.rel = "noopener noreferrer";
            a.textContent = act.label;
            bar.appendChild(a);
          } else {
            const btn = document.createElement("button");
            btn.type = "button";
            btn.className =
              "dth-asst-action-btn" +
              (act.primary ? " is-primary" : "") +
              (act.escalate ? " is-escalate" : "");
            btn.textContent = act.label;
            btn.addEventListener("click", function () {
              if (act.type === "retry" && act.retryMessage) {
                sendQuestion(act.retryMessage, act.order_code || "");
              } else {
                navigateAction(act);
              }
            });
            bar.appendChild(btn);
          }
        });
        item.appendChild(bar);
      }

      const followChips = Array.isArray(data.quick_chips) ? data.quick_chips : [];
      if (followChips.length > 0) {
        const chipBar = document.createElement("div");
        chipBar.className = "dth-asst-actions";
        followChips.slice(0, 4).forEach(function (c) {
          const label = typeof c === "string" ? c : String((c && (c.label || c.title || c.query)) || "");
          const query = typeof c === "string" ? c : String((c && (c.query || c.message || c.label)) || "");
          if (!label) return;
          const btn = document.createElement("button");
          btn.type = "button";
          btn.className = "dth-asst-action-btn";
          btn.textContent = label;
          btn.addEventListener("click", function () {
            if (/ticket|admin/i.test(label) && !extractOrderCode(query)) {
              openTicketForm("", "");
            } else {
              sendQuestion(query || label);
            }
          });
          chipBar.appendChild(btn);
        });
        if (chipBar.children.length > 0) item.appendChild(chipBar);
      }
    }

    const timeText = formatTimeNow();
    if (timeText) {
      const tm = document.createElement("div");
      tm.className = "dth-asst-time";
      tm.textContent = timeText;
      item.appendChild(tm);
    }

    dom.messages.appendChild(item);
    dom.messages.scrollTop = dom.messages.scrollHeight;
  }

  function copyTextSafe(text, btnEl, successLabel) {
    const val = String(text || "");
    if (!val) return;
    const feedbackText = "Đã sao chép ✓";
    const onDone = function () {
      if (btnEl) {
        const prev = btnEl.dataset.copyPrevText || btnEl.textContent;
        btnEl.dataset.copyPrevText = prev;
        if (btnEl._copyResetTimer) {
          clearTimeout(btnEl._copyResetTimer);
        }
        btnEl.classList.add("is-copied-btn");
        btnEl.textContent = feedbackText;
        btnEl._copyResetTimer = setTimeout(function () {
          btnEl.classList.remove("is-copied-btn");
          btnEl.textContent = prev;
          btnEl._copyResetTimer = null;
        }, 2000);
      }
      if (typeof global.showToast === "function") {
        global.showToast(successLabel || feedbackText, "success");
      }
    };
    const fallbackExecCopy = function () {
      if (!document || !document.body || typeof document.execCommand !== "function") return;
      try {
        const ta = document.createElement("textarea");
        ta.value = val;
        ta.setAttribute("readonly", "");
        ta.style.position = "fixed";
        ta.style.left = "-9999px";
        document.body.appendChild(ta);
        ta.select();
        if (document.execCommand("copy")) onDone();
        ta.remove();
      } catch (_) {}
    };
    if (global.navigator && global.navigator.clipboard && typeof global.navigator.clipboard.writeText === "function") {
      global.navigator.clipboard.writeText(val).then(onDone).catch(fallbackExecCopy);
    } else {
      fallbackExecCopy();
    }
  }

  // --------------------------------------------------------------------------
  // Live FAQ / Pricing Loader (GET /api/public/assistant/faq)
  // --------------------------------------------------------------------------
  function renderFaqData(data) {
    if (!dom || !data || typeof data !== "object") return;
    const pills = [];

    // 1. Primary structured contract from routes/vip_public.py: pricing_summary dict
    const ps = data.pricing_summary && typeof data.pricing_summary === "object" && !Array.isArray(data.pricing_summary)
      ? data.pricing_summary
      : null;
    if (ps) {
      if (Array.isArray(ps.locket) && ps.locket.length > 0) {
        const minLocket = ps.locket.reduce(function (best, cur) {
          return Number(cur.price || 0) > 0 && (!best || Number(cur.price) < Number(best.price || Infinity)) ? cur : best;
        }, null) || ps.locket[0];
        const lp = Number(minLocket.price || 0) > 0 ? fmtCurrencyVnd(minLocket.price) : String(minLocket.price_formatted || "");
        if (lp) pills.push('<span class="dth-asst-price-pill">Locket Gold: từ ' + escHtml(lp) + "</span>");
      }
      if (Array.isArray(ps.hotlike) && ps.hotlike.length > 0) {
        const availHot = ps.hotlike.find(function (r) { return r && r.available !== false && !r.is_maintenance; });
        if (availHot) {
          const hp = Number(availHot.price_per_1k || 0) > 0 ? fmtCurrencyVnd(availHot.price_per_1k) : String(availHot.price_per_1k_formatted || "");
          if (hp) pills.push('<span class="dth-asst-price-pill">Hot LQ: từ ' + escHtml(hp) + "/1K</span>");
        } else {
          pills.push('<span class="dth-asst-price-pill">Hot LQ: Bảo trì</span>');
        }
      }
      if (Array.isArray(ps.mxh_platforms) && ps.mxh_platforms.length > 0) {
        const mp = ps.mxh_platforms[0];
        const mpPrice = Number(mp.from_price_per_1k || 0) > 0 ? fmtCurrencyVnd(mp.from_price_per_1k) : String(mp.from_price_formatted || "");
        if (mpPrice) pills.push('<span class="dth-asst-price-pill">MXH: từ ' + escHtml(mpPrice) + "/1K</span>");
      }
      if (ps.sale_campaign && ps.sale_campaign.active && Number(ps.sale_campaign.discount_percent || 0) > 0) {
        pills.push('<span class="dth-asst-price-pill">Sale -' + escHtml(Math.round(Number(ps.sale_campaign.discount_percent))) + "% MXH</span>");
      }
    }

    // 2. Generic array fallback
    if (pills.length === 0) {
      const pricingList = Array.isArray(data.pricing)
        ? data.pricing
        : (Array.isArray(data.price_summary) ? data.price_summary : (Array.isArray(data.services) ? data.services : []));

      for (let i = 0; i < pricingList.length; i += 1) {
        const p = pricingList[i];
        if (!p || typeof p !== "object") continue;
        const name = String(p.name || p.label || p.service || p.title || "").trim();
        if (!name) continue;
        let priceLabel = String(p.price_label || p.price_formatted || "").trim();
        if (!priceLabel && Number(p.price || p.min_price || 0) > 0) {
          priceLabel = fmtCurrencyVnd(p.price || p.min_price);
        }
        const statusText = p.is_maintenance ? "Bảo trì" : priceLabel;
        pills.push(
          '<span class="dth-asst-price-pill">' +
            escHtml(name) + (statusText ? ": " + escHtml(statusText) : "") +
          "</span>"
        );
        if (pills.length >= 4) break;
      }
    }

    if (dom.pricePills) {
      if (pills.length > 0) {
        dom.pricePills.innerHTML = pills.join("");
      } else {
        dom.pricePills.innerHTML = '<span class="dth-asst-price-pill">Chọn "Bảng giá dịch vụ" để xem giá mới nhất</span>';
      }
    }

    const faqs = Array.isArray(data.faqs) ? data.faqs : [];
    if (dom.faqDrawer && dom.faqToggleBtn) {
      if (faqs.length > 0) {
        dom.faqToggleBtn.hidden = false;
        dom.faqDrawer.innerHTML = faqs.slice(0, 6).map(function (f, idx) {
          const q = String((f && (f.question || f.q || f.title)) || "").trim();
          return (
            '<button type="button" class="dth-asst-faq-item" data-faq-idx="' + idx + '">' +
              escHtml(q || ("Câu hỏi #" + (idx + 1))) +
            "</button>"
          );
        }).join("");
      } else {
        dom.faqToggleBtn.hidden = true;
        dom.faqDrawer.hidden = true;
      }
    }
  }

  async function loadFaqIfNeeded() {
    if (state.faqLoading) return;
    if (state.faqLoadedAt && Date.now() - state.faqLoadedAt < FAQ_CACHE_TTL_MS) return;

    state.faqLoading = true;
    try {
      const res = await fetchJsonWithTimeout("/api/public/assistant/faq", { method: "GET" }, REQUEST_TIMEOUT_MS);
      if (res.ok && res.data && res.data.ok !== false) {
        state.faqData = res.data;
        state.faqLoadedAt = Date.now();
        renderFaqData(res.data);
      } else if (dom && dom.pricePills && !state.faqData) {
        dom.pricePills.innerHTML = '<span class="dth-asst-price-pill">Chọn "Bảng giá dịch vụ" để xem giá mới nhất</span>';
      }
    } catch (_) {
      // Non-fatal: replace stuck loading pill and keep static chips operational
      if (dom && dom.pricePills && !state.faqData) {
        dom.pricePills.innerHTML = '<span class="dth-asst-price-pill">Chọn "Bảng giá dịch vụ" để xem giá mới nhất</span>';
      }
    } finally {
      state.faqLoading = false;
    }
  }

  // --------------------------------------------------------------------------
  // Chat Submission (POST /api/public/assistant)
  // --------------------------------------------------------------------------
  async function sendQuestion(rawMessage, explicitOrderCode, fromComposer) {
    const msg = String(rawMessage == null ? "" : rawMessage).trim();
    if (!msg || state.isSending) return;

    const orderCode = String(explicitOrderCode || extractOrderCode(msg) || "").trim().replace(/^#/, "").toUpperCase();
    if (orderCode) state.lastOrderCode = orderCode;

    state.isSending = true;
    updateSendButtonState();

    appendUserMessage(msg);
    const loadingNode = appendLoadingMessage();

    try {
      const res = await fetchJsonWithTimeout(
        "/api/public/assistant",
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            message: msg,
            order_code: orderCode
          })
        },
        REQUEST_TIMEOUT_MS
      );

      if (loadingNode && loadingNode.parentNode) loadingNode.remove();

      const data = res.data || {};
      if (!res.ok || data.ok === false) {
        if (fromComposer && dom && dom.chatInput && !dom.chatInput.value.trim()) {
          dom.chatInput.value = msg;
        }
        appendBotMessage({
          reply: data.error || data.msg || "Hệ thống đang bận, bạn có thể thử lại hoặc gửi Ticket trực tiếp để Admin hỗ trợ ngay nhé.",
          actions: [{ label: "Thử lại", type: "retry", retryMessage: msg, order_code: orderCode, primary: true }].concat(
            buildSmartActions({ can_escalate_ticket: true, ticket_prefill: { order_code: orderCode } }, msg)
          ).slice(0, 4)
        });
        return;
      }

      if (data.ticket_prefill && data.ticket_prefill.subject) {
        state.lastTicketSubject = String(data.ticket_prefill.subject);
      }

      appendBotMessage({
        reply: data.reply || data.answer || data.msg || "Mình đã ghi nhận yêu cầu của bạn.",
        order_summary: data.order_summary || null,
        quick_chips: Array.isArray(data.quick_chips) ? data.quick_chips : [],
        actions: buildSmartActions(data, msg)
      });
    } catch (err) {
      if (loadingNode && loadingNode.parentNode) loadingNode.remove();
      if (fromComposer && dom && dom.chatInput && !dom.chatInput.value.trim()) {
        dom.chatInput.value = msg;
      }
      const isTimeout = err && err.name === "AbortError";
      appendBotMessage({
        reply: isTimeout
          ? "Kết nối quá thời gian (8s). Bạn vui lòng thử lại hoặc gửi Ticket trực tiếp cho Admin nhé."
          : "Không thể kết nối máy chủ lúc này. Bạn có thể thử lại hoặc gửi Ticket trực tiếp để Admin xử lý ngay.",
        actions: [{ label: "Thử lại", type: "retry", retryMessage: msg, order_code: orderCode, primary: true }].concat(
          buildSmartActions({ can_escalate_ticket: true, ticket_prefill: { order_code: orderCode } }, msg)
        ).slice(0, 4)
      });
    } finally {
      state.isSending = false;
      updateSendButtonState();
    }
  }

  // --------------------------------------------------------------------------
  // Ticket Escalation Form (POST /api/public/support-tickets -> /admin/inbox)
  // --------------------------------------------------------------------------
  function setTicketFeedback(msg, isError) {
    if (!dom || !dom.ticketFeedback) return;
    if (!msg) {
      dom.ticketFeedback.hidden = true;
      dom.ticketFeedback.textContent = "";
      return;
    }
    dom.ticketFeedback.hidden = false;
    dom.ticketFeedback.textContent = String(msg);
    dom.ticketFeedback.style.color = isError
      ? "var(--text-tint-rose, #C62F3D)"
      : "var(--text-tint-emerald, #126B33)";
  }

  function openTicketForm(prefillOrderCode, prefillSubject) {
    if (!dom || !dom.ticketForm) return;
    if (!state.isOpen || (dom.panel && dom.panel.hidden)) {
      openPanel();
    }
    if (dom.faqDrawer && !dom.faqDrawer.hidden) {
      state.isFaqExpanded = false;
      dom.faqDrawer.hidden = true;
      if (dom.faqToggleBtn) dom.faqToggleBtn.setAttribute("aria-expanded", "false");
    }
    state.isTicketOpen = true;
    dom.ticketForm.hidden = false;
    dom.ticketForm.style.display = "flex";
    if (dom.toggleTicketBtn) dom.toggleTicketBtn.setAttribute("aria-expanded", "true");
    setTicketFeedback("", false);

    if (prefillSubject) state.lastTicketSubject = String(prefillSubject);

    const detectedOrder = String(prefillOrderCode || detectContextOrderCode() || "").replace(/^#/, "").toUpperCase();
    if (detectedOrder && dom.ticketOrder && !dom.ticketOrder.value) {
      dom.ticketOrder.value = detectedOrder;
    }
    const detectedPhone = detectContextZaloPhone();
    if (detectedPhone && dom.ticketPhone && !dom.ticketPhone.value) {
      dom.ticketPhone.value = detectedPhone;
    }

    if (typeof dom.ticketForm.scrollIntoView === "function") {
      try {
        const reduced = typeof global.matchMedia === "function" && global.matchMedia("(prefers-reduced-motion: reduce)").matches;
        dom.ticketForm.scrollIntoView({ behavior: reduced ? "auto" : "smooth", block: "nearest" });
      } catch (_) {
        try { dom.ticketForm.scrollIntoView(); } catch (__) {}
      }
    }

    const focusTarget = dom.ticketPhone || dom.ticketBody;
    if (focusTarget && typeof focusTarget.focus === "function") {
      try { focusTarget.focus(); } catch (_) {}
      setTimeout(function () {
        if (dom && !dom.panel.hidden && dom.ticketForm && !dom.ticketForm.hidden) {
          try { focusTarget.focus(); } catch (_) {}
        }
      }, 25);
    }
    scheduleReposition();
  }

  function closeTicketForm() {
    if (!dom || !dom.ticketForm) return;
    state.isTicketOpen = false;
    dom.ticketForm.hidden = true;
    dom.ticketForm.style.display = "";
    if (dom.toggleTicketBtn) dom.toggleTicketBtn.setAttribute("aria-expanded", "false");
    setTicketFeedback("", false);
  }

  async function submitTicketForm(ev) {
    ev.preventDefault();
    if (!dom || state.isTicketSubmitting) return;

    const zaloPhone = sanitizePhone(dom.ticketPhone ? dom.ticketPhone.value : "");
    const orderCode = String(dom.ticketOrder ? dom.ticketOrder.value : "").trim().replace(/^#/, "").toUpperCase();
    const body = String(dom.ticketBody ? dom.ticketBody.value : "").trim();
    const subject = String(state.lastTicketSubject || (orderCode ? "Hỗ trợ đơn #" + orderCode : "Hỗ trợ từ Trợ lý 24/7")).slice(0, 180);

    if (!zaloPhone && !orderCode) {
      setTicketFeedback("Vui lòng nhập SĐT Zalo hoặc Mã đơn hàng để Admin tiện đối chiếu.", true);
      if (dom.ticketPhone) dom.ticketPhone.focus();
      return;
    }
    if (body.length < 4) {
      setTicketFeedback("Vui lòng nhập nội dung cần hỗ trợ (tối thiểu 4 ký tự).", true);
      if (dom.ticketBody) dom.ticketBody.focus();
      return;
    }

    state.isTicketSubmitting = true;
    if (dom.ticketSubmitBtn) {
      dom.ticketSubmitBtn.disabled = true;
      dom.ticketSubmitBtn.textContent = "Đang gửi tới Admin...";
    }
    setTicketFeedback("", false);

    try {
      const res = await fetchJsonWithTimeout(
        "/api/public/support-tickets",
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            zalo_phone: zaloPhone,
            order_code: orderCode,
            subject: subject,
            body: body
          })
        },
        REQUEST_TIMEOUT_MS
      );

      const data = res.data || {};
      if (!res.ok || data.ok === false) {
        setTicketFeedback(data.error || data.msg || "Không thể gửi phiếu hỗ trợ lúc này.", true);
        return;
      }

      const ticketCode = String(
        (data.ticket && data.ticket.ticket_code) ||
        data.ticket_code ||
        extractOrderCode(data.msg) ||
        "TKT"
      ).replace(/^#/, "").toUpperCase();

      if (dom.ticketBody) dom.ticketBody.value = "";
      closeTicketForm();
      appendBotMessage({
        ticketReceipt: {
          ticket_code: ticketCode,
          msg: data.msg || ("Đã tạo phiếu hỗ trợ #" + ticketCode + ". Admin sẽ phản hồi sớm nhất!")
        }
      });
      if (typeof global.showToast === "function") {
        global.showToast("Đã gửi Ticket #" + ticketCode + " tới Admin!", "success");
      }
    } catch (err) {
      const isTimeout = err && err.name === "AbortError";
      setTicketFeedback(
        isTimeout
          ? "Kết nối quá thời gian (8s). Vui lòng thử gửi lại."
          : "Lỗi kết nối mạng khi gửi Ticket. Vui lòng thử lại.",
        true
      );
    } finally {
      state.isTicketSubmitting = false;
      if (dom.ticketSubmitBtn) {
        dom.ticketSubmitBtn.disabled = false;
        dom.ticketSubmitBtn.textContent = "Gửi phiếu tới Admin";
      }
    }
  }

  // --------------------------------------------------------------------------
  // Open / Close, Focus Trap, Escape & Click Outside
  // --------------------------------------------------------------------------
  function getFocusableElements(container) {
    if (!container) return [];
    const selector = 'a[href], button:not([disabled]), input:not([disabled]), textarea:not([disabled]), select:not([disabled]), [tabindex]:not([tabindex="-1"])';
    const nodes = container.querySelectorAll(selector);
    const list = [];
    for (let i = 0; i < nodes.length; i += 1) {
      const el = nodes[i];
      if (el.hidden || (el.closest && el.closest("[hidden]"))) continue;
      try {
        const st = global.getComputedStyle ? global.getComputedStyle(el) : null;
        if (st && (st.display === "none" || st.visibility === "hidden")) continue;
      } catch (_) {}
      list.push(el);
    }
    return list;
  }

  function ensureInitialGreeting() {
    if (!dom || !dom.messages || dom.messages.children.length > 0) return;
    const ctxOrder = detectContextOrderCode();
    const greeting = ctxOrder
      ? "Xin chào! Mình là Trợ lý DTHub 24/7. Bạn muốn kiểm tra tiến độ đơn #" + ctxOrder + ", xem bảng giá dịch vụ, cài Locket Gold hay gửi Ticket tới Admin?"
      : "Xin chào! Mình là Trợ lý DTHub 24/7. Chọn nhanh một chủ đề bên trên hoặc nhập câu hỏi / mã đơn #... nhé.";
    appendBotMessage({
      reply: greeting,
      actions: ctxOrder
        ? [
            { label: "Kiểm tra #" + ctxOrder, type: "tab", tab: "lookup", order_code: ctxOrder, primary: true },
            { label: "Gửi Ticket cho Admin", type: "ticket", order_code: ctxOrder }
          ]
        : []
    });
  }

  function openPanel() {
    if (!dom || state.isOpen) return;
    state.lastFocusedEl = document.activeElement;
    state.isOpen = true;
    dom.panel.hidden = false;
    dom.launcher.setAttribute("aria-expanded", "true");
    dom.launcher.classList.add("is-panel-open");
    if (dom.backdrop) {
      dom.backdrop.hidden = false;
      dom.backdrop.classList.add("is-visible");
    }
    if ((global.innerWidth || 1024) <= 480) {
      state.prevBodyOverflow = document.body.style.overflow;
      document.body.style.overflow = "hidden";
    }

    ensureInitialGreeting();
    updateFloatingOffsets();
    updateSendButtonState();
    loadFaqIfNeeded();

    setTimeout(function () {
      if (dom && !dom.panel.hidden && !state.isTicketOpen && dom.chatInput) {
        dom.chatInput.focus();
      }
    }, 20);
  }

  function closePanel(restoreFocus) {
    if (!dom || !state.isOpen) return;
    state.isOpen = false;
    dom.panel.hidden = true;
    dom.launcher.setAttribute("aria-expanded", "false");
    dom.launcher.classList.remove("is-panel-open");
    if (dom.backdrop) {
      dom.backdrop.classList.remove("is-visible");
      dom.backdrop.hidden = true;
    }
    if (typeof state.prevBodyOverflow === "string") {
      document.body.style.overflow = state.prevBodyOverflow;
      delete state.prevBodyOverflow;
    }

    if (restoreFocus) {
      const target = (state.lastFocusedEl && typeof state.lastFocusedEl.focus === "function" && document.contains(state.lastFocusedEl))
        ? state.lastFocusedEl
        : dom.launcher;
      if (target && typeof target.focus === "function") {
        target.focus();
      }
    }
    state.lastFocusedEl = null;
    scheduleReposition();
  }

  function handleChipClick(chipId) {
    const chip = CORE_CHIPS.find(function (c) { return c.id === chipId; });
    if (!chip) return;

    if (chip.id === "ticket") {
      if (state.isTicketOpen && dom.ticketForm && !dom.ticketForm.hidden) {
        closeTicketForm();
      } else {
        openTicketForm("", "");
      }
      return;
    }

    if (chip.id === "lookup") {
      const ctxOrder = detectContextOrderCode();
      const recent = getRecentOrdersFromStorage();
      if (ctxOrder) {
        sendQuestion("Tra cứu đơn #" + ctxOrder, ctxOrder);
        return;
      }
      if (recent.length > 0) {
        const actions = recent.map(function (o, idx) {
          return {
            label: "Kiểm tra #" + o.order_code,
            type: "tab",
            tab: "lookup",
            order_code: o.order_code,
            primary: idx === 0
          };
        });
        appendBotMessage({
          reply: "Mình thấy các đơn gần đây trên máy bạn (#" + recent.map(function (r) { return r.order_code; }).join(", #") + "). Bấm trực tiếp vào mã đơn hoặc nhập mã đơn #... vào ô chat nhé!",
          actions: actions
        });
      } else {
        appendBotMessage({
          reply: "Hãy nhập mã đơn hàng của bạn (VD: **#TT123456** hoặc **#HL123456**) vào ô bên dưới để mình kiểm tra tiến độ ngay nhé.",
          actions: []
        });
      }
      if (dom && dom.chatInput) {
        if (!dom.chatInput.value.trim()) {
          dom.chatInput.value = "Tra cứu đơn #";
        }
        dom.chatInput.focus();
      }
      return;
    }

    sendQuestion(chip.query);
  }

  function bindEvents() {
    if (!dom) return;

    dom.launcher.addEventListener("click", function () {
      if (state.isOpen) {
        closePanel(true);
      } else {
        openPanel();
      }
    });

    if (dom.closeBtn) {
      dom.closeBtn.addEventListener("click", function () {
        closePanel(true);
      });
    }

    if (dom.toggleTicketBtn) {
      dom.toggleTicketBtn.addEventListener("click", function (ev) {
        if (ev) {
          ev.preventDefault();
          ev.stopPropagation();
        }
        const isTicketVisible = Boolean(state.isTicketOpen && dom.ticketForm && !dom.ticketForm.hidden);
        if (isTicketVisible) {
          closeTicketForm();
        } else {
          openTicketForm("", "");
        }
      });
    }

    if (dom.ticketCancelBtn) {
      dom.ticketCancelBtn.addEventListener("click", function () {
        closeTicketForm();
        if (dom.chatInput) dom.chatInput.focus();
      });
    }

    if (dom.ticketForm) {
      dom.ticketForm.addEventListener("submit", submitTicketForm);
    }

    if (dom.faqToggleBtn && dom.faqDrawer) {
      dom.faqToggleBtn.addEventListener("click", function () {
        state.isFaqExpanded = !state.isFaqExpanded;
        dom.faqDrawer.hidden = !state.isFaqExpanded;
        dom.faqToggleBtn.setAttribute("aria-expanded", state.isFaqExpanded ? "true" : "false");
      });

      dom.faqDrawer.addEventListener("click", function (ev) {
        const btn = ev.target && ev.target.closest ? ev.target.closest("[data-faq-idx]") : null;
        if (!btn) return;
        const idx = parseInt(btn.getAttribute("data-faq-idx"), 10);
        const faqs = state.faqData && Array.isArray(state.faqData.faqs) ? state.faqData.faqs : [];
        const item = faqs[idx];
        if (!item) return;
        const q = String(item.question || item.q || item.title || "").trim();
        const a = String(item.answer || item.a || item.reply || "").trim();
        state.isFaqExpanded = false;
        dom.faqDrawer.hidden = true;
        dom.faqToggleBtn.setAttribute("aria-expanded", "false");
        if (q && a) {
          appendUserMessage(q);
          const actionHref = safeHref(item.action_url || "");
          appendBotMessage({
            reply: a,
            actions: buildSmartActions(
              {
                reply: a,
                actions: actionHref ? [{ label: item.chip || "Mở ngay", url: actionHref }] : []
              },
              q
            )
          });
        } else if (q) {
          sendQuestion(q);
        }
      });
    }

    if (dom.chips) {
      dom.chips.addEventListener("click", function (ev) {
        const btn = ev.target && ev.target.closest ? ev.target.closest("[data-asst-chip]") : null;
        if (!btn) return;
        handleChipClick(btn.getAttribute("data-asst-chip"));
      });
    }

    if (dom.messages) {
      dom.messages.addEventListener("click", function (ev) {
        const orderChip = ev.target && ev.target.closest ? ev.target.closest("[data-order-lookup]") : null;
        if (!orderChip) return;
        const code = String(orderChip.getAttribute("data-order-lookup") || "").trim().toUpperCase();
        if (!code) return;
        if (code.startsWith("TKT")) {
          copyTextSafe("#" + code, orderChip, "Đã sao chép ✓");
        } else {
          sendQuestion("Kiểm tra đơn #" + code, code);
        }
      });
    }

    if (dom.backdrop) {
      dom.backdrop.addEventListener("click", function () {
        closePanel(true);
      });
    }

    if (dom.chatInput) {
      dom.chatInput.addEventListener("input", function () {
        dom.chatInput.style.height = "auto";
        dom.chatInput.style.height = Math.min(96, dom.chatInput.scrollHeight) + "px";
        updateSendButtonState();
      });
      dom.chatInput.addEventListener("keydown", function (ev) {
        if (ev.key === "Enter" && !ev.shiftKey) {
          ev.preventDefault();
          if (dom.chatForm) {
            if (typeof dom.chatForm.requestSubmit === "function") {
              dom.chatForm.requestSubmit();
            } else {
              dom.chatForm.dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
            }
          }
        }
      });
    }

    if (dom.chatForm) {
      dom.chatForm.addEventListener("submit", function (ev) {
        ev.preventDefault();
        if (!dom.chatInput) return;
        const val = dom.chatInput.value.trim();
        if (!val) return;
        dom.chatInput.value = "";
        dom.chatInput.style.height = "auto";
        updateSendButtonState();
        sendQuestion(val, "", true);
      });
    }

    // Focus trap & Escape handling
    document.addEventListener("keydown", function (ev) {
      if (!state.isOpen || !dom || dom.panel.hidden) return;
      if (ev.key === "Escape") {
        ev.preventDefault();
        closePanel(true);
        return;
      }
      if (ev.key === "Tab") {
        const focusables = getFocusableElements(dom.panel);
        if (focusables.length === 0) return;
        const first = focusables[0];
        const last = focusables[focusables.length - 1];
        if (ev.shiftKey) {
          if (document.activeElement === first || !dom.panel.contains(document.activeElement)) {
            ev.preventDefault();
            last.focus();
          }
        } else if (document.activeElement === last || !dom.panel.contains(document.activeElement)) {
          ev.preventDefault();
          first.focus();
        }
      }
    });

    // Click outside closes safely without stealing user focus from target element
    document.addEventListener("click", function (ev) {
      if (!state.isOpen || !dom || dom.panel.hidden) return;
      const target = ev.target;
      if (!target || !document.contains(target)) return;
      if (dom.panel.contains(target) || dom.launcher.contains(target)) return;
      closePanel(false);
    });

    global.addEventListener("resize", scheduleReposition, { passive: true });
    global.addEventListener("orientationchange", scheduleReposition, { passive: true });
    global.addEventListener("load", scheduleReposition, { passive: true });
    if (global.visualViewport) {
      global.visualViewport.addEventListener("resize", function () {
        scheduleReposition();
        if (state.isOpen && dom && dom.messages) {
          dom.messages.scrollTop = dom.messages.scrollHeight;
        }
      }, { passive: true });
    }
    global.addEventListener("dth:currency-changed", function () {
      if (state.faqData) renderFaqData(state.faqData);
    });

    const watchTargets = document.querySelectorAll(
      "#mobileStickyCheckoutBar, .dth-mobile-sticky-checkout, #floatingCartBtn, .dth-cart-fab, #mobileBottomNav, .mobile-bottom-nav"
    );
    if (typeof MutationObserver === "function" && watchTargets.length > 0) {
      const obs = new MutationObserver(scheduleReposition);
      watchTargets.forEach(function (el) {
        const isStickyCheckout = el.id === "mobileStickyCheckoutBar" || el.classList.contains("dth-mobile-sticky-checkout");
        obs.observe(el, isStickyCheckout
          ? { attributes: true, attributeFilter: ["hidden", "style", "class"], childList: true, subtree: true, characterData: true }
          : { attributes: true, attributeFilter: ["hidden", "style", "class"] });
      });
    }
    if (typeof ResizeObserver === "function" && watchTargets.length > 0) {
      const ro = new ResizeObserver(scheduleReposition);
      watchTargets.forEach(function (el) {
        ro.observe(el);
      });
    }
  }

  function init() {
    if (state.initialized) return;
    if (isAdminRoute()) return;
    if (document.getElementById("dthAssistantLauncher")) {
      state.initialized = true;
      return;
    }

    state.initialized = true;
    injectStyles();
    createDom();
    bindEvents();
    updateFloatingOffsets();
  }

  global.DTHAssistant = {
    open: openPanel,
    close: function () { closePanel(true); },
    openTicket: openTicketForm,
    ask: function (msg, orderCode) {
      openPanel();
      return sendQuestion(msg, orderCode);
    },
    escHtml: escHtml,
    extractOrderCode: extractOrderCode,
    renderSafeReplyNode: renderSafeReplyNode,
    reposition: updateFloatingOffsets
  };

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})(window);
