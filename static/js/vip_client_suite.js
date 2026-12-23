/* ==========================================================================
   DTHub VIP Client Suite (Vanilla ES6, Zero External Dependencies)
   1. Live Social Proof Preview ("Trước -> Sau khi chạy" + TikTok 1k LIVE badge)
   2. Smart URL Privacy Sanitizer (strip _t, _r, igsh, mibextid, si, utm_*, ...)
   3. Verified VietQR Buyer Reviews + Reward Voucher (3%–5%) 1-Tap Copy
   4. Centralized Multi-Currency Store (window.DTHCurrency — VNĐ <-> USD)
   5. Smart Posting Window Advisor (5 niches, VN golden hours + 15m seeding tip)
   6. 1-Tap Spec Clone ("Dùng lại cấu hình này cho link mới")
   ========================================================================== */
(function (global) {
  "use strict";

  const CURRENCY_STORAGE_KEY = "dth_currency_v1";
  const LEGACY_CURRENCY_KEY = "dth_currency";
  const DEFAULT_VND_PER_USD = 25500;

  const TRACKING_EXACT = new Set([
    "_t", "_r", "is_from_webapp", "sender_device", "sender_web_id",
    "igsh", "igshid", "mibextid", "si", "share_app_id", "fbclid",
    "tt_from", "share_link_id", "checksum", "sec_uid", "u_code",
    "timestamp", "user_id"
  ]);

  const POSTING_NICHES = [
    {
      id: "game",
      label: "Game / Liên Quân",
      hours: "11:45–13:15 • 19:30–22:30 (GMT+7)",
      tip: "Trong 15 phút đầu sau khi đăng highlight, kéo trước 100–300 Tim + 1.000 View mồi để đẩy video vượt vòng 200 view và ăn đề xuất tệp game thủ."
    },
    {
      id: "fashion",
      label: "Thời trang / Beauty",
      hours: "12:00–13:30 • 20:00–22:00 (GMT+7)",
      tip: "Ưu tiên đăng trước giờ nghỉ trưa/tối 10 phút, thả sẵn 3–5 bình luận hỏi mã sản phẩm/size trong 15 phút đầu để tăng thời gian đọc comment."
    },
    {
      id: "food",
      label: "Ẩm thực / Review",
      hours: "11:00–12:30 • 17:30–19:30 (GMT+7)",
      tip: "Khung giờ cận bữa trưa & tối có tỷ lệ lưu (Save) cao gấp 2 lần. Bơm nhẹ Tim + Lưu video ngay 10–15 phút đầu để kích thuật toán địa phương."
    },
    {
      id: "locket",
      label: "Locket / Đời sống",
      hours: "07:30–08:45 • 21:00–23:15 (GMT+7)",
      tip: "Gen Z lướt Story & Locket mạnh nhất lúc mới ngủ dậy và trước khi ngủ. Chốt khung ảnh sắc nét, giữ nhịp tương tác đều 4–5 bài/tuần."
    },
    {
      id: "shop",
      label: "Bán hàng / Affiliate",
      hours: "12:15–13:45 • 19:00–21:30 (GMT+7)",
      tip: "Đảm bảo kênh đạt tối thiểu 1.000 Follow để mở LIVE & Giỏ Hàng TikTok Shop. Seeding Tim/Comment chốt đơn tự nhiên trong 15 phút đầu khi lên clip gắn giỏ."
    }
  ];

  let vndPerUsd = DEFAULT_VND_PER_USD;
  let activeCurrency = "VND";
  let rateFetchedOnce = false;
  let rateInFlight = null;
  let currencyListenersBound = false;
  let cachedPrefillOrderCode = "";
  let reviewFetchHooked = false;

  function hasDocument() {
    return typeof document !== "undefined" && Boolean(document) && typeof document.querySelectorAll === "function";
  }

  function getStorage() {
    try {
      if (global && global.localStorage && typeof global.localStorage.getItem === "function") {
        return global.localStorage;
      }
    } catch (_) {}
    try {
      if (typeof localStorage !== "undefined" && localStorage && typeof localStorage.getItem === "function") {
        return localStorage;
      }
    } catch (_) {}
    return null;
  }

  function escHtml(s) {
    return String(s == null ? "" : s)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function fmtNum(n) {
    const num = Number(n || 0);
    if (!Number.isFinite(num)) return "0";
    return Math.round(num).toString().replace(/\B(?=(\d{3})+(?!\d))/g, ".");
  }

  function showToastSafe(msg, type) {
    if (typeof global.showToast === "function") {
      try {
        global.showToast(msg, type || "info");
        return;
      } catch (_) {}
    }
  }

  async function fetchWithTimeout(url, options, timeoutMs) {
    if (typeof fetch !== "function") {
      throw new Error("fetch_unavailable");
    }
    const ms = Math.max(500, Number(timeoutMs) || 5500);
    const opts = Object.assign({}, options || {});
    let ctrl = null;
    let timer = null;
    if (!opts.signal && typeof AbortController === "function") {
      ctrl = new AbortController();
      opts.signal = ctrl.signal;
      timer = setTimeout(function () {
        try { ctrl.abort(); } catch (_) {}
      }, ms);
    }
    try {
      return await fetch(url, opts);
    } finally {
      if (timer !== null) clearTimeout(timer);
    }
  }

  async function copyTextSafe(text) {
    const str = String(text || "").trim();
    if (!str) return false;
    try {
      if (typeof navigator !== "undefined" && navigator.clipboard && typeof navigator.clipboard.writeText === "function") {
        await navigator.clipboard.writeText(str);
        return true;
      }
    } catch (_) {}
    if (hasDocument() && document.body && typeof document.execCommand === "function") {
      try {
        const ta = document.createElement("textarea");
        ta.value = str;
        ta.setAttribute("readonly", "");
        ta.style.position = "fixed";
        ta.style.left = "-9999px";
        document.body.appendChild(ta);
        ta.select();
        const ok = document.execCommand("copy");
        ta.remove();
        return Boolean(ok);
      } catch (_) {}
    }
    return false;
  }

  // --------------------------------------------------------------------------
  // FEATURE 4: Centralized Multi-Currency Store (window.DTHCurrency)
  // --------------------------------------------------------------------------
  function normalizeCurrencyCode(code) {
    return String(code || "").trim().toUpperCase() === "USD" ? "USD" : "VND";
  }

  function detectInitialCurrency() {
    const storage = getStorage();
    if (storage) {
      try {
        const saved = storage.getItem(CURRENCY_STORAGE_KEY) || storage.getItem(LEGACY_CURRENCY_KEY);
        if (saved === "USD" || saved === "VND") {
          return saved;
        }
      } catch (_) {}
    }
    // Currency follows an explicit choice only, never the browser locale/timezone.
    return "VND";
  }

  function formatVndCore(absVnd) {
    if (absVnd === 0) return "0đ";
    if (absVnd > 0 && absVnd < 100 && !Number.isInteger(absVnd)) {
      const rounded = Math.round((absVnd + Number.EPSILON) * 100) / 100;
      if (Number.isInteger(rounded)) {
        return rounded.toString().replace(/\B(?=(\d{3})+(?!\d))/g, ".") + "đ";
      }
      return rounded.toFixed(2).replace(/\.?0+$/, "") + "đ";
    }
    const intVal = Math.round(absVnd);
    return intVal.toString().replace(/\B(?=(\d{3})+(?!\d))/g, ".") + "đ";
  }

  function formatUsdCore(absVnd, rate, opts) {
    if (absVnd === 0) return "$0.00";
    const usd = absVnd / rate;
    if (!Number.isFinite(usd) || usd <= 0) return "$0.00";

    const explicitDec = opts && opts.decimals !== undefined && opts.decimals !== null ? Number(opts.decimals) : NaN;
    if (Number.isFinite(explicitDec)) {
      const dec = Math.max(0, Math.min(6, Math.round(explicitDec)));
      const parts = usd.toFixed(dec).split(".");
      parts[0] = parts[0].replace(/\B(?=(\d{3})+(?!\d))/g, ",");
      return "$" + (parts.length > 1 ? parts[0] + "." + parts[1] : parts[0]);
    }

    if (usd < 0.0001) {
      return "<$0.0001";
    }
    if (usd < 0.01) {
      return "$" + usd.toFixed(4);
    }
    const parts = usd.toFixed(2).split(".");
    parts[0] = parts[0].replace(/\B(?=(\d{3})+(?!\d))/g, ",");
    return "$" + parts[0] + "." + parts[1];
  }

  function formatPrice(vndAmount, options) {
    const opts = options && typeof options === "object" ? options : {};
    const cur = opts.currency ? normalizeCurrencyCode(opts.currency) : activeCurrency;
    const rateNum = Number(opts.rate);
    const rate = Number.isFinite(rateNum) && rateNum >= 1000 ? rateNum : vndPerUsd;
    const rawNum = Number(vndAmount);
    const safeNum = Number.isFinite(rawNum) ? rawNum : 0;
    const isNeg = safeNum < 0;
    const absVnd = Math.abs(safeNum);
    const rawPrefix = opts.prefix != null ? String(opts.prefix) : "";
    const suffix = opts.suffix != null ? String(opts.suffix) : "";
    const signPrefix = rawPrefix || (isNeg ? "-" : "");

    const body = cur === "USD" ? formatUsdCore(absVnd, rate, opts) : formatVndCore(absVnd);
    if (body.startsWith("<") && signPrefix === "-") {
      return "-" + body.slice(1) + suffix;
    }
    return signPrefix + body + suffix;
  }

  function extractInlineAffixesFromElement(el) {
    if (!el || !el.dataset) return { prefix: "", suffix: "" };
    const attrPrefix = el.getAttribute("data-vnd-prefix") ?? el.getAttribute("data-prefix");
    const attrSuffix = el.getAttribute("data-vnd-suffix") ?? el.getAttribute("data-suffix") ?? el.getAttribute("data-price-suffix");

    if (el.dataset.dthVndAffixParsed !== "1") {
      el.dataset.dthVndAffixParsed = "1";
      let parsedPrefix = "";
      let parsedSuffix = "";
      const txt = String(el.textContent || "");
      const m = txt.match(/^([^\d]*?)(\d[\d.,]*\s*(?:đ|vnđ|vnd))(.*)$/i);
      if (m) {
        parsedPrefix = m[1] || "";
        parsedSuffix = m[3] || "";
      }
      el.dataset.dthVndParsedPrefix = parsedPrefix;
      el.dataset.dthVndParsedSuffix = parsedSuffix;
    }

    return {
      prefix: attrPrefix !== null ? attrPrefix : (el.dataset.dthVndParsedPrefix || ""),
      suffix: attrSuffix !== null ? attrSuffix : (el.dataset.dthVndParsedSuffix || "")
    };
  }

  function applyToRoot(rootEl) {
    if (!hasDocument()) return 0;
    const root = rootEl && typeof rootEl.querySelectorAll === "function" ? rootEl : document;
    const nodes = [];
    if (root !== document && typeof root.matches === "function" && root.matches("[data-vnd]")) {
      nodes.push(root);
    }
    root.querySelectorAll("[data-vnd]").forEach(function (node) {
      nodes.push(node);
    });

    let updated = 0;
    nodes.forEach(function (el) {
      if (!el || el.tagName === "INPUT" || el.tagName === "TEXTAREA" || el.tagName === "SELECT") return;
      const rawVnd = el.getAttribute("data-vnd");
      if (rawVnd === null || rawVnd === "") return;
      const numVnd = Number(String(rawVnd).replace(/\s+/g, ""));
      if (!Number.isFinite(numVnd)) return;

      const affixes = extractInlineAffixesFromElement(el);
      const rawDecimals = el.getAttribute("data-vnd-decimals");
      const decimals = rawDecimals !== null && rawDecimals !== "" ? Number(rawDecimals) : undefined;
      const formatted = formatPrice(numVnd, {
        prefix: affixes.prefix,
        suffix: affixes.suffix,
        decimals: decimals
      });
      if (el.textContent !== formatted) {
        el.textContent = formatted;
      }
      if (el.dataset) {
        el.dataset.dthCurrencyRendered = activeCurrency;
        el.dataset.dthRateRendered = String(vndPerUsd);
      }
      updated += 1;
    });
    return updated;
  }

  function syncSwitchUI() {
    if (!hasDocument()) return;
    const cur = activeCurrency;

    document.querySelectorAll("#headerCurrencySwitch .dth-currency-opt, #headerCurrencySwitch [data-currency], [data-currency-switch] [data-currency], .dth-currency-pill [data-currency]").forEach(function (btn) {
      const code = normalizeCurrencyCode(btn.getAttribute("data-currency") || btn.textContent);
      const active = code === cur;
      btn.classList.toggle("is-active", active);
      btn.setAttribute("aria-pressed", active ? "true" : "false");
    });

    const headerPill = document.getElementById("headerCurrencySwitch");
    if (headerPill && !headerPill.querySelector("[data-currency], .dth-currency-opt")) {
      headerPill.classList.toggle("is-usd", cur === "USD");
      headerPill.setAttribute("aria-pressed", cur === "USD" ? "true" : "false");
    }

    document.querySelectorAll(".vip-currency-btn[data-cur]").forEach(function (btn) {
      const code = normalizeCurrencyCode(btn.getAttribute("data-cur"));
      const active = code === cur;
      btn.classList.toggle("is-active", active);
      btn.setAttribute("aria-pressed", active ? "true" : "false");
    });
  }

  function dispatchCurrencyChanged() {
    const detail = { currency: activeCurrency, rate: vndPerUsd };
    try {
      const CustomEventCtor =
        (global && typeof global.CustomEvent === "function" && global.CustomEvent) ||
        (typeof CustomEvent === "function" && CustomEvent) ||
        null;
      let evt = null;
      if (CustomEventCtor) {
        evt = new CustomEventCtor("dth:currency-changed", { detail: detail });
      } else if (hasDocument() && typeof document.createEvent === "function") {
        evt = document.createEvent("CustomEvent");
        evt.initCustomEvent("dth:currency-changed", false, false, detail);
      } else {
        evt = { type: "dth:currency-changed", detail: detail };
      }
      if (global && typeof global.dispatchEvent === "function") {
        global.dispatchEvent(evt);
      }
    } catch (_) {}
  }

  function setCurrency(code, opts) {
    const options = opts && typeof opts === "object" ? opts : {};
    const next = normalizeCurrencyCode(code);
    activeCurrency = next;

    if (options.persist !== false) {
      const storage = getStorage();
      if (storage) {
        try {
          storage.setItem(CURRENCY_STORAGE_KEY, next);
          storage.setItem(LEGACY_CURRENCY_KEY, next);
        } catch (_) {}
      }
    }

    syncSwitchUI();
    applyToRoot(options.root || (hasDocument() ? document : null));
    applyCurrencyAnnotations();

    if (!options.silent) {
      dispatchCurrencyChanged();
    }
    return activeCurrency;
  }

  function toggleCurrency(opts) {
    return setCurrency(activeCurrency === "USD" ? "VND" : "USD", opts);
  }

  function setRate(nextRate, opts) {
    const num = Number(nextRate);
    if (!Number.isFinite(num) || num < 1000) return vndPerUsd;
    const changed = num !== vndPerUsd;
    vndPerUsd = num;
    if (changed) {
      applyToRoot(hasDocument() ? document : null);
      applyCurrencyAnnotations();
      if (!(opts && opts.silent)) {
        dispatchCurrencyChanged();
      }
    }
    return vndPerUsd;
  }

  async function refreshRate() {
    if (typeof fetch !== "function") return vndPerUsd;
    if (rateInFlight) return rateInFlight;
    rateInFlight = fetchWithTimeout("/api/public/exchange-rate", {
      method: "GET",
      headers: { Accept: "application/json" }
    }, 5500)
      .then(function (r) {
        if (!r || !r.ok) return null;
        return r.json().catch(function () { return null; });
      })
      .then(function (d) {
        rateFetchedOnce = true;
        if (d && d.vnd_per_usd) {
          const parsed = Number(d.vnd_per_usd);
          if (Number.isFinite(parsed) && parsed >= 1000 && parsed !== vndPerUsd) {
            vndPerUsd = parsed;
            applyToRoot(hasDocument() ? document : null);
            applyCurrencyAnnotations();
            dispatchCurrencyChanged();
          }
        }
        return vndPerUsd;
      })
      .catch(function () {
        return vndPerUsd;
      })
      .finally(function () {
        rateInFlight = null;
      });
    return rateInFlight;
  }

  function parseVndAmount(txt) {
    const m = String(txt || "").match(/(\d{1,3}(?:[.,]\d{3})+|\d{4,})\s*(?:đ|vnđ|vnd)/i);
    if (!m) return 0;
    const digits = m[1].replace(/[.,]/g, "");
    return parseInt(digits, 10) || 0;
  }

  function applyCurrencyAnnotations() {
    if (!hasDocument()) return;
    document.querySelectorAll(".vip-usd-hint").forEach(function (el) { el.remove(); });
    if (activeCurrency !== "USD") return;

    const selectors = [
      ".price", ".pkg-price", ".bundle-price", ".dth-bundle-promo-price", ".dth-bundle-orig-price", ".server-price",
      "#mxhTotalPrice", "#hotlikeTotalPrice", "#locketTotalPrice",
      "#chungsucTotalPrice", "#cartTotalAmount", "[data-vnd-price]"
    ];
    document.querySelectorAll(selectors.join(",")).forEach(function (el) {
      if (!el || el.querySelector(".vip-usd-hint")) return;
      if (el.hasAttribute("data-vnd") || el.hasAttribute("data-currency-managed")) return;
      if (typeof el.closest === "function" && el.closest("[data-vnd], [data-currency-managed]")) return;
      const txt = String(el.textContent || "");
      if (txt.includes("$")) return;
      const rawAttr = el.getAttribute("data-vnd-price");
      const vnd = rawAttr ? parseInt(rawAttr, 10) : parseVndAmount(txt);
      if (vnd >= 1000) {
        const span = document.createElement("span");
        span.className = "vip-usd-hint";
        span.textContent = "(~" + formatPrice(vnd, { currency: "USD" }) + ")";
        el.appendChild(span);
      }
    });
  }

  function bindCurrencyDelegation() {
    if (!hasDocument() || currencyListenersBound) return;
    currencyListenersBound = true;

    document.addEventListener("click", function (ev) {
      const target = ev.target;
      if (!target || typeof target.closest !== "function") return;
      const opt = target.closest(
        "#headerCurrencySwitch [data-currency], #headerCurrencySwitch .dth-currency-opt, [data-currency-switch] [data-currency], .dth-currency-pill [data-currency], #vipCurrencyToggle [data-cur]"
      );
      if (opt) {
        const rawCode = opt.getAttribute("data-currency") || opt.getAttribute("data-cur") || opt.textContent;
        setCurrency(/usd/i.test(String(rawCode || "")) ? "USD" : "VND");
        return;
      }
      const pill = target.closest("#headerCurrencySwitch");
      if (pill && !pill.querySelector("[data-currency], .dth-currency-opt")) {
        toggleCurrency();
      }
    });

    if (global && typeof global.addEventListener === "function") {
      global.addEventListener("storage", function (ev) {
        if (!ev) return;
        if (ev.key === CURRENCY_STORAGE_KEY || ev.key === LEGACY_CURRENCY_KEY) {
          const val = ev.newValue;
          if (val === "VND" || val === "USD") {
            setCurrency(val, { persist: false });
          }
        }
      });
    }
  }

  function initMultiCurrencyToggle() {
    if (!hasDocument()) return;
    bindCurrencyDelegation();

    const isAdminPath =
      typeof global.location !== "undefined" &&
      global.location &&
      String(global.location.pathname || "").startsWith("/admin");

    if (!isAdminPath && !document.getElementById("headerCurrencySwitch") && !document.getElementById("vipCurrencyToggle")) {
      const themeBtn = document.getElementById("btnThemeToggle");
      if (themeBtn && !document.body?.classList.contains("vip-body")) {
        const toggle = document.createElement("div");
        toggle.id = "headerCurrencySwitch";
        toggle.className = "dth-currency-pill vip-currency-toggle";
        toggle.setAttribute("role", "group");
        toggle.setAttribute("aria-label", "Chuyển đổi tiền tệ tham khảo VNĐ hoặc USD");
        toggle.innerHTML =
          '<button type="button" class="dth-currency-opt vip-currency-btn' + (activeCurrency === "VND" ? " is-active" : "") + '" data-currency="VND" aria-pressed="' + (activeCurrency === "VND" ? "true" : "false") + '">VNĐ</button>' +
          '<button type="button" class="dth-currency-opt vip-currency-btn' + (activeCurrency === "USD" ? " is-active" : "") + '" data-currency="USD" aria-pressed="' + (activeCurrency === "USD" ? "true" : "false") + '">USD</button>';
        themeBtn.insertAdjacentElement("beforebegin", toggle);
      }
    }

    syncSwitchUI();
    applyToRoot(document);
    if (!rateFetchedOnce) {
      refreshRate();
    }
    setTimeout(function () {
      applyToRoot(document);
      applyCurrencyAnnotations();
    }, 350);
  }

  activeCurrency = detectInitialCurrency();

  const DTHCurrency = {
    STORAGE_KEY: CURRENCY_STORAGE_KEY,
    DEFAULT_RATE: DEFAULT_VND_PER_USD,
    getCurrency: function () { return activeCurrency; },
    setCurrency: setCurrency,
    toggle: toggleCurrency,
    getRate: function () { return vndPerUsd; },
    setRate: setRate,
    refreshRate: refreshRate,
    convert: function (vndAmount, rateOverride) {
      const r = Number(rateOverride);
      const effectiveRate = Number.isFinite(r) && r >= 1000 ? r : vndPerUsd;
      const n = Number(vndAmount || 0);
      return Number.isFinite(n) ? n / effectiveRate : 0;
    },
    formatPrice: formatPrice,
    applyToRoot: applyToRoot,
    syncSwitchUI: syncSwitchUI
  };

  global.DTHCurrency = DTHCurrency;
  if (typeof globalThis !== "undefined" && globalThis !== global) {
    try {
      if (!globalThis.DTHCurrency) globalThis.DTHCurrency = DTHCurrency;
    } catch (_) {}
  }

  // --------------------------------------------------------------------------
  // FEATURE 2: Smart URL Privacy Sanitizer
  // --------------------------------------------------------------------------
  function sanitizeTrackingUrl(raw) {
    const val = String(raw || "").trim();
    if (!val || !/^https?:\/\//i.test(val)) {
      return { cleaned: val, removedCount: 0 };
    }
    try {
      const u = new URL(val);
      let removed = 0;
      const toDelete = [];
      u.searchParams.forEach(function (_v, k) {
        const kl = String(k || "").toLowerCase();
        if (TRACKING_EXACT.has(kl) || kl.startsWith("utm_")) {
          toDelete.push(k);
        }
      });
      toDelete.forEach(function (k) {
        u.searchParams.delete(k);
        removed += 1;
      });
      if (removed === 0) return { cleaned: val, removedCount: 0 };
      return { cleaned: u.toString(), removedCount: removed };
    } catch (_) {
      return { cleaned: val, removedCount: 0 };
    }
  }

  function initPrivacyUrlSanitizer() {
    if (!hasDocument()) return;
    const targetIds = ["mxhLinkInput", "locketUserInput", "locketUsername", "locketLinkInput"];
    targetIds.forEach(function (id) {
      const input = document.getElementById(id);
      if (!input || input.dataset.vipSanitizerBound === "1") return;
      input.dataset.vipSanitizerBound = "1";

      let pill = document.getElementById(id + "_privacyPill");
      if (!pill) {
        pill = document.createElement("div");
        pill.id = id + "_privacyPill";
        pill.className = "vip-privacy-pill";
        pill.setAttribute("role", "status");
        pill.setAttribute("aria-live", "polite");
        pill.hidden = true;
        const pillHost =
          (id === "mxhLinkInput" && input.closest(".mxh-link-qty-row")) ||
          input.closest(".dth-input-wrap") ||
          input;
        pillHost.insertAdjacentElement("afterend", pill);
      }

      const runClean = function () {
        const res = sanitizeTrackingUrl(input.value);
        if (res.removedCount > 0) {
          input.value = res.cleaned;
          pill.innerHTML =
            '<i class="fa-solid fa-shield-halved" aria-hidden="true"></i> ' +
            "<span>Đã lọc mã theo dõi ẩn danh (" + escHtml(res.removedCount) + " tham số)</span>";
          pill.hidden = false;
        }
      };

      input.addEventListener("paste", function () {
        setTimeout(runClean, 25);
      });
      input.addEventListener("blur", runClean);
      input.addEventListener("change", runClean);
    });
  }

  // --------------------------------------------------------------------------
  // FEATURE 1: Live Social Proof Preview ("Trước -> Sau khi chạy")
  // --------------------------------------------------------------------------
  function normalizeMetricText(raw) {
    return String(raw || "")
      .normalize("NFD")
      .replace(/[\u0300-\u036f]/g, "")
      .replace(/đ/g, "d")
      .replace(/Đ/g, "D")
      .toLowerCase()
      .trim();
  }

  function matchMetricFromNormalizedText(norm) {
    if (!norm) return null;
    if (
      norm.includes("theo doi") ||
      /(?:^|[^a-z0-9])(?:follow(?:er|ers)?|sub(?:s|scribe|scriber|scribers)?)(?:$|[^a-z0-9])/.test(norm)
    ) {
      return { key: "follow", unit: "Follower", isFollow: true };
    }
    if (
      norm === "xem" ||
      norm.includes("luot xem") ||
      norm.includes("tang xem") ||
      norm.includes("mat xem") ||
      norm.includes("nguoi xem") ||
      norm.includes("xem video") ||
      norm.includes("xem clip") ||
      norm.includes("xem live") ||
      norm.includes("xem story") ||
      norm.includes("xem tin") ||
      /(?:^|[^a-z0-9])(?:view(?:s|ers?)?)(?:$|[^a-z0-9])/.test(norm)
    ) {
      return { key: "view", unit: "Lượt xem", isFollow: false };
    }
    if (
      norm.includes("binh luan") ||
      /(?:^|[^a-z0-9])(?:comment(?:s)?|cmt)(?:$|[^a-z0-9])/.test(norm)
    ) {
      return { key: "comment", unit: "Bình luận", isFollow: false };
    }
    if (
      norm.includes("chia se") ||
      /(?:^|[^a-z0-9])(?:share(?:s)?|save(?:s|d)?)(?:$|[^a-z0-9])/.test(norm)
    ) {
      return { key: "share", unit: "Lượt chia sẻ", isFollow: false };
    }
    return null;
  }

  function resolveSocialProofMetric(serviceName, serviceType, explicitType) {
    // Priority: explicit package target type > selected UI group/action > package name keywords (last resort)
    const exp = normalizeMetricText(explicitType);
    if (exp === "profile" || exp === "follow") {
      return { key: "follow", unit: "Follower", isFollow: true };
    }
    const normType = normalizeMetricText(serviceType);
    if (normType && normType !== "all") {
      const fromType = matchMetricFromNormalizedText(normType);
      if (fromType) return fromType;
    }
    if (exp === "post" || exp === "video" || exp === "post_or_video") {
      return { key: "like", unit: "Tim / Like", isFollow: false };
    }

    const normName = normalizeMetricText(serviceName);
    const fromName = matchMetricFromNormalizedText(normName);
    if (fromName) return fromName;

    return { key: "like", unit: "Tim / Like", isFollow: false };
  }

  function resolveMxhFullWidthAnchor(qtyInput) {
    if (!qtyInput) return document.getElementById("mxhQtyControlWrap");
    const controlWrap =
      qtyInput.closest("#mxhQtyControlWrap, .dth-qty-control-group") ||
      document.getElementById("mxhQtyControlWrap");
    if (controlWrap) return controlWrap;
    const twoColRow = qtyInput.closest(".mxh-link-qty-row");
    if (twoColRow) return twoColRow;
    return qtyInput.closest(".form-group") || qtyInput.parentElement;
  }

  function initLiveSocialProofPreview() {
    if (!hasDocument()) return;
    const qtyInput = document.getElementById("mxhQtyInput") || document.getElementById("mxhQuantity");
    const linkInput = document.getElementById("mxhLinkInput");
    if (!qtyInput || !linkInput) return;

    const anchor = resolveMxhFullWidthAnchor(qtyInput);
    let box = document.getElementById("vipSocialProofPreview");
    if (!box) {
      box = document.createElement("div");
      box.id = "vipSocialProofPreview";
      box.className = "vip-social-proof-box";
      box.setAttribute("aria-live", "polite");
      if (anchor) anchor.insertAdjacentElement("afterend", box);
    } else if (
      anchor &&
      (box.closest("#mxhQtyControlWrap, .mxh-link-qty-row, .mxh-link-group, .mxh-qty-group") ||
        box.parentElement !== anchor.parentElement)
    ) {
      anchor.insertAdjacentElement("afterend", box);
    }

    let lastSelectionDetail = null;

    function readSelectedMxhContext() {
      const selectedRadioName =
        document.querySelector("#mxhServerList .mxh-radio-row.is-selected .mxh-radio-name") ||
        document.querySelector('#mxhServerList .mxh-radio-row[aria-checked="true"] .mxh-radio-name') ||
        document.querySelector(".mxh-server-card.selected, .mxh-server-card.active");
      const selectedRadioRow =
        document.querySelector("#mxhServerList .mxh-radio-row.is-selected") ||
        document.querySelector('#mxhServerList .mxh-radio-row[aria-checked="true"]');
      const rowAction = selectedRadioRow ? String(selectedRadioRow.getAttribute("data-action") || "").trim() : "";
      const catalogSelect = document.getElementById("mxhCatalogSelect") || document.getElementById("mxhServiceSelect");
      const checkedOpt =
        catalogSelect && catalogSelect.selectedIndex >= 0
          ? catalogSelect.options[catalogSelect.selectedIndex]
          : null;
      const checkedOptText = checkedOpt && checkedOpt.value ? String(checkedOpt.textContent || "").trim() : "";
      const summaryNameText = String(document.getElementById("mxhSummaryName")?.textContent || "").trim();
      const activeActionPill = document.querySelector("#mxhActionFilter .action-pill.active");
      const pillAction = activeActionPill ? String(activeActionPill.getAttribute("data-action") || "").trim() : "";

      const detailName = lastSelectionDetail ? String(lastSelectionDetail.name || "").trim() : "";
      const detailAction = lastSelectionDetail ? String(lastSelectionDetail.action || "").trim() : "";
      const detailCategory = lastSelectionDetail ? String(lastSelectionDetail.category || "").trim() : "";

      const primaryName =
        detailName ||
        (selectedRadioName ? String(selectedRadioName.textContent || "").trim() : "") ||
        summaryNameText ||
        checkedOptText ||
        String(document.getElementById("mxhCategoryTitle")?.textContent || "").trim();

      const serviceTypeParts = [
        pillAction && pillAction !== "all" ? pillAction : "",
        detailAction,
        rowAction && rowAction !== "all" ? rowAction : "",
        detailCategory
      ].filter(Boolean);

      /* global gMxhSelectedService */
      const selectedSvc =
        typeof gMxhSelectedService !== "undefined" && gMxhSelectedService && typeof gMxhSelectedService === "object"
          ? gMxhSelectedService
          : null;
      const explicitType = selectedSvc
        ? String(selectedSvc.target_type || selectedSvc.targetType || selectedSvc.link_type || selectedSvc.linkType || selectedSvc.category_type || selectedSvc.categoryType || "")
        : "";

      return {
        serviceName: primaryName,
        serviceType: serviceTypeParts[0] || "",
        explicitType: explicitType
      };
    }

    function renderPreview() {
      const rawQty = String(qtyInput.value || "").trim();
      const qty = /^\d+$/.test(rawQty) ? Number(rawQty) : NaN;
      const min = Math.max(1, Number(qtyInput.min) || 1);
      const max = Number(qtyInput.max) || 10000000;
      if (!Number.isSafeInteger(qty) || qty < min || qty > max || qtyInput.getAttribute("aria-invalid") === "true") {
        box.hidden = true;
        box.replaceChildren();
        return;
      }
      box.hidden = false;
      const ctx = readSelectedMxhContext();
      const metric = resolveSocialProofMetric(ctx.serviceName, ctx.serviceType, ctx.explicitType);
      const numOrNull = function (v) {
        return typeof v === "number" && Number.isFinite(v) && v >= 0 ? Math.round(v) : null;
      };
      // Only REAL scanned numbers are used — never fake defaults (old 45 / 120 removed)
      const beforeVal = metric.isFollow
        ? numOrNull(window.gMxhDetectedFollowerCount)
        : (metric.key === "like" ? numOrNull(window.gMxhDetectedLikeCount) : null);
      const hasRealBase = beforeVal !== null;
      const afterVal = hasRealBase ? beforeVal + qty : qty;
      const showLiveUnlock = metric.isFollow && hasRealBase && afterVal >= 1000;
      const liveTag = showLiveUnlock
        ? '<span class="vip-live-unlock-badge"><i class="fa-solid fa-lock-open" aria-hidden="true"></i> Mở LIVE &amp; Giỏ Hàng</span>'
        : "";

      const beforeLabelHtml = hasRealBase
        ? '<span class="vip-sp-inline-label">Trước: <strong class="vip-sp-inline-num">' + escHtml(fmtNum(beforeVal)) + "</strong></span>"
        : '<span class="vip-sp-inline-label">Trước: <strong class="vip-sp-inline-num">' + (metric.isFollow ? "—" : "Đang ẩn / --") + "</strong></span>";
      const afterLabelHtml = hasRealBase
        ? '<span class="vip-sp-inline-label is-after">Sau: <strong class="vip-sp-inline-num">' + escHtml(fmtNum(afterVal)) + " " + escHtml(metric.unit) + "</strong></span>"
        : '<span class="vip-sp-inline-label is-after">Dự kiến cộng: <strong class="vip-sp-inline-num">+' + escHtml(fmtNum(qty)) + " " + escHtml(metric.unit) + "</strong></span>";

      box.innerHTML =
        '<div class="vip-sp-line">' +
          '<span class="vip-sp-inline-icon" aria-hidden="true"><i class="fa-solid fa-chart-line"></i></span>' +
          beforeLabelHtml +
          '<span class="vip-sp-inline-arrow" aria-hidden="true">&rarr;</span>' +
          afterLabelHtml +
          (hasRealBase ? '<span class="vip-sp-delta">(+' + escHtml(fmtNum(qty)) + ")</span>" : "") +
          liveTag +
        "</div>";
    }

    if (box.dataset.vipPreviewBound !== "1") {
      box.dataset.vipPreviewBound = "1";

      qtyInput.addEventListener("input", renderPreview);
      qtyInput.addEventListener("change", renderPreview);

      const qtySlider = document.getElementById("mxhQtySlider");
      if (qtySlider) {
        qtySlider.addEventListener("input", renderPreview);
        qtySlider.addEventListener("change", renderPreview);
      }

      const catalogSelect = document.getElementById("mxhCatalogSelect") || document.getElementById("mxhServiceSelect");
      if (catalogSelect) {
        catalogSelect.addEventListener("change", function () {
          lastSelectionDetail = null;
          setTimeout(renderPreview, 20);
        });
      }

      const cmtInput = document.getElementById("mxhCommentsInput");
      if (cmtInput) {
        cmtInput.addEventListener("input", function () {
          setTimeout(renderPreview, 20);
        });
      }

      document.addEventListener("dth:mxh-updated", function (ev) {
        if (ev && ev.detail && typeof ev.detail === "object") {
          lastSelectionDetail = ev.detail;
        }
        renderPreview();
      });

      document.addEventListener("dth:mxh-link-profile-updated", function () {
        renderPreview();
      });

      document.addEventListener("click", function (ev) {
        if (!ev.target || !ev.target.closest) return;
        if (
          ev.target.closest(
            ".mxh-radio-row, .mxh-server-card, .mxh-cat-btn, .mxh-platform-btn, .platform-pill, .action-pill, .origin-pill, .dth-mxh-preset-card"
          )
        ) {
          lastSelectionDetail = null;
          setTimeout(renderPreview, 40);
        } else if (ev.target.closest(".qty-preset-btn, .mxh-qty-chip, .dth-qty-chip")) {
          setTimeout(renderPreview, 40);
        }
      });

      if (typeof MutationObserver !== "undefined") {
        const summaryNameEl = document.getElementById("mxhSummaryName");
        const summaryQtyEl = document.getElementById("mxhSummaryQty");
        const obs = new MutationObserver(function () {
          renderPreview();
        });
        if (summaryNameEl) obs.observe(summaryNameEl, { childList: true, characterData: true, subtree: true });
        if (summaryQtyEl) obs.observe(summaryQtyEl, { childList: true, characterData: true, subtree: true });
      }
    }

    renderPreview();
  }

  // --------------------------------------------------------------------------
  // FEATURE 5: Smart Posting Window Advisor (5 Niches — Collapsible <details>)
  // --------------------------------------------------------------------------
  function initPostingWindowAdvisor() {
    if (!hasDocument()) return;
    const qtyInput = document.getElementById("mxhQtyInput") || document.getElementById("mxhQuantity");
    const anchor =
      document.getElementById("vipSocialProofPreview") ||
      resolveMxhFullWidthAnchor(qtyInput);
    if (!anchor) return;
    const existingWrap = document.getElementById("vipPostingAdvisor");
    if (existingWrap) {
      if (
        existingWrap.closest("#mxhQtyControlWrap, .mxh-link-qty-row, .mxh-link-group, .mxh-qty-group") ||
        existingWrap.parentElement !== anchor.parentElement
      ) {
        anchor.insertAdjacentElement("afterend", existingWrap);
      }
      return;
    }

    const wrap = document.createElement("details");
    wrap.id = "vipPostingAdvisor";
    wrap.className = "vip-posting-advisor";
    wrap.innerHTML =
      '<summary class="vip-pa-summary">' +
        '<span class="vip-pa-title">🕒 Khung Giờ Vàng Đăng Bài &amp; Mẹo Seeding 15 Phút Đầu</span>' +
        '<span class="vip-pa-summary-meta">' +
          '<span class="vip-pa-tz">GMT+7</span>' +
          '<i class="fa-solid fa-chevron-down vip-pa-chevron" aria-hidden="true"></i>' +
        "</span>" +
      "</summary>" +
      '<div class="vip-pa-content">' +
        '<div class="vip-pa-chips" role="group" aria-label="Chọn lĩnh vực nội dung">' +
          POSTING_NICHES.map(function (n, idx) {
            return (
              '<button type="button" class="vip-pa-chip' + (idx === 0 ? " active" : "") + '" data-niche="' + escHtml(n.id) + '" aria-pressed="' + (idx === 0 ? "true" : "false") + '">' +
                escHtml(n.label) +
              "</button>"
            );
          }).join("") +
        "</div>" +
        '<div class="vip-pa-body" id="vipPostingAdvisorBody"></div>' +
      "</div>";

    anchor.insertAdjacentElement("afterend", wrap);

    function renderNiche(nicheId) {
      const item = POSTING_NICHES.find(function (n) { return n.id === nicheId; }) || POSTING_NICHES[0];
      const body = document.getElementById("vipPostingAdvisorBody");
      if (!body) return;
      body.innerHTML =
        '<div class="vip-pa-card">' +
          '<strong><i class="fa-solid fa-sun" aria-hidden="true"></i> Khung giờ vàng đề xuất</strong>' +
          "<p>" + escHtml(item.hours) + "</p>" +
        "</div>" +
        '<div class="vip-pa-card">' +
          '<strong><i class="fa-solid fa-bolt" aria-hidden="true"></i> Chiến thuật 15 phút đầu</strong>' +
          "<p>" + escHtml(item.tip) + "</p>" +
        "</div>";
    }

    wrap.addEventListener("click", function (ev) {
      const btn = ev.target && ev.target.closest ? ev.target.closest(".vip-pa-chip") : null;
      if (!btn) return;
      wrap.querySelectorAll(".vip-pa-chip").forEach(function (b) {
        b.classList.remove("active");
        b.setAttribute("aria-pressed", "false");
      });
      btn.classList.add("active");
      btn.setAttribute("aria-pressed", "true");
      renderNiche(btn.getAttribute("data-niche"));
    });
    renderNiche("game");
  }

  // --------------------------------------------------------------------------
  // FEATURE 6: 1-Tap Spec Clone ("Dùng lại cấu hình này cho link mới")
  // --------------------------------------------------------------------------
  function cloneOrderSpec(spec) {
    if (!spec || typeof spec !== "object" || !hasDocument()) return;
    const svc = String(spec.service_type || "mxh").toLowerCase();
    const tabBtn =
      document.querySelector('[data-tab="' + svc + '"]') ||
      document.querySelector("#tab-" + svc) ||
      document.querySelector('[onclick*="\'' + svc + '\'"]');
    if (tabBtn && typeof tabBtn.click === "function") {
      tabBtn.click();
    } else if (typeof global.switchTab === "function") {
      global.switchTab(svc);
    } else if (typeof global.switchServiceTab === "function") {
      global.switchServiceTab(svc);
    }

    setTimeout(function () {
      const qty = parseInt(spec.quantity || 0, 10);
      if (svc === "mxh") {
        const qEl = document.getElementById("mxhQtyInput") || document.getElementById("mxhQuantity");
        if (qEl && qty > 0) {
          qEl.value = String(qty);
          qEl.dispatchEvent(new Event("input", { bubbles: true }));
        }
        const zEl = document.getElementById("mxhZaloInput") || document.getElementById("mxhZalo");
        if (zEl && spec.zalo) zEl.value = spec.zalo;
        const linkEl = document.getElementById("mxhLinkInput");
        if (linkEl) {
          linkEl.value = "";
          linkEl.scrollIntoView({ behavior: "smooth", block: "center" });
          linkEl.focus();
        }
      } else if (svc === "hotlike") {
        const uidEl =
          document.getElementById("hotLikeUid") ||
          document.getElementById("hotlikeUidInput") ||
          document.getElementById("hotlikeUid");
        if (uidEl) {
          uidEl.value = "";
          uidEl.scrollIntoView({ behavior: "smooth", block: "center" });
          uidEl.focus();
        }
      } else if (svc === "locket") {
        const lkEl =
          document.getElementById("locketUserInput") ||
          document.getElementById("locketUsername");
        if (lkEl) {
          lkEl.value = "";
          lkEl.scrollIntoView({ behavior: "smooth", block: "center" });
          lkEl.focus();
        }
      }
      showToastSafe("Đã nạp cấu hình cũ — hãy dán link / UID mới vào ô nhập!", "success");
    }, 180);
  }

  function enhanceLookupAndRecentOrderCards() {
    if (!hasDocument()) return;
    const cards = document.querySelectorAll(".lookup-order-card, [data-order-card]");
    cards.forEach(function (card) {
      if (card.dataset.vipEnhanced === "1") return;
      card.dataset.vipEnhanced = "1";
      const orderCode = card.getAttribute("data-order-code") || "";
      const svcType = card.getAttribute("data-service-type") || "mxh";
      const qty = card.getAttribute("data-quantity") || "";
      const zalo = card.getAttribute("data-zalo") || "";
      const status = (card.getAttribute("data-status") || "").toUpperCase();

      const actionsBar = document.createElement("div");
      actionsBar.style.cssText = "display:flex;flex-wrap:wrap;gap:8px;margin-top:10px;";

      const cloneBtn = document.createElement("button");
      cloneBtn.type = "button";
      cloneBtn.className = "vip-clone-btn";
      cloneBtn.innerHTML = '<i class="fa-solid fa-bolt" aria-hidden="true"></i> Dùng lại cấu hình này cho link mới';
      cloneBtn.addEventListener("click", function () {
        cloneOrderSpec({ service_type: svcType, quantity: qty, zalo: zalo });
      });
      actionsBar.appendChild(cloneBtn);

      if (status === "COMPLETED" && orderCode) {
        const revBtn = document.createElement("button");
        revBtn.type = "button";
        revBtn.className = "vip-verify-review-btn";
        revBtn.innerHTML = '<i class="fa-solid fa-certificate" aria-hidden="true"></i> Gửi đánh giá xác thực';
        revBtn.addEventListener("click", function () {
          openVerifiedReviewModal(orderCode);
        });
        actionsBar.appendChild(revBtn);
      }

      card.appendChild(actionsBar);
    });
  }

  // --------------------------------------------------------------------------
  // FEATURE 3: Verified VietQR Buyer Reviews + Reward Voucher (3%-5%)
  // --------------------------------------------------------------------------
  function normalizePrefillOrderCode(raw) {
    return String(raw || "").replace(/^#+/, "").trim().toUpperCase();
  }

  function resolvePrefillOrderCode() {
    if (!hasDocument()) return "";
    let fromUrl = "";
    try {
      const search = (global.location && global.location.search) || "";
      const params = new URLSearchParams(search);
      fromUrl = normalizePrefillOrderCode(params.get("order") || params.get("order_id") || params.get("order_code") || "");
    } catch (_) {}

    if (fromUrl) {
      cachedPrefillOrderCode = fromUrl;
      return fromUrl;
    }

    const attrTargets = [
      document.getElementById("reviewSubmitForm"),
      document.getElementById("revOrderId"),
      document.getElementById("vipVerifiedReviewForm"),
      document.getElementById("vipRevOrderCode"),
      document.querySelector("[data-prefill-order]"),
      document.body
    ];
    for (let i = 0; i < attrTargets.length; i += 1) {
      const el = attrTargets[i];
      if (!el || typeof el.getAttribute !== "function") continue;
      const val = normalizePrefillOrderCode(el.getAttribute("data-prefill-order"));
      if (val) {
        cachedPrefillOrderCode = val;
        return val;
      }
    }
    return cachedPrefillOrderCode;
  }

  function applyPrefillOrderToReviewForms() {
    if (!hasDocument()) return;
    const code = resolvePrefillOrderCode();
    if (!code) return;
    ["revOrderId", "vipRevOrderCode"].forEach(function (id) {
      const inp = document.getElementById(id);
      if (inp && !String(inp.value || "").trim()) {
        inp.value = code;
      }
    });
  }

  function normalizeRewardVoucherPayload(data) {
    if (!data || typeof data !== "object") return null;
    const rv = data.reward_voucher && typeof data.reward_voucher === "object"
      ? data.reward_voucher
      : (data.reward_voucher_code
        ? { code: data.reward_voucher_code, amount: data.reward_amount || 0, pct: data.reward_pct || 0 }
        : null);
    if (!rv) return null;
    const code = String(rv.code || "").trim().toUpperCase();
    if (!code) return null;
    const amount = Math.max(0, Number(rv.amount || 0) || 0);
    const pct = Math.max(0, Number(rv.pct || 0) || 0);
    return {
      code: code,
      amount: amount,
      pct: pct,
      alreadyIssued: Boolean(rv.already_issued)
    };
  }

  function buildRewardVoucherCardEl(rewardVoucher) {
    const rv = normalizeRewardVoucherPayload({ reward_voucher: rewardVoucher });
    if (!rv) return null;

    const card = document.createElement("div");
    card.className = "vip-reward-voucher-box";
    card.setAttribute("data-reward-voucher-code", rv.code);
    card.style.cssText =
      "margin-top:10px;padding:14px 16px;border-radius:14px;" +
      "background:var(--vip-gold-soft, rgba(197,160,89,0.12));" +
      "border:1px solid var(--vip-gold-border, rgba(197,160,89,0.36));" +
      "color:var(--vip-ink, #111111);";

    const pctLabel = rv.pct > 0 ? escHtml(rv.pct) + "%" : "3%–5%";
    const amountHtml = rv.amount > 0
      ? ' • Trị giá <strong class="vip-num" data-vnd="' + escHtml(rv.amount) + '">' + escHtml(formatPrice(rv.amount)) + "</strong>"
      : "";

    card.innerHTML =
      '<div style="display:flex;align-items:center;gap:8px;font-weight:800;font-size:0.92rem;color:var(--vip-gold-dark, #7A5B1F);margin-bottom:6px;">' +
        '<i class="fa-solid fa-gift" aria-hidden="true"></i>' +
        "<span>Chúc mừng! Bạn nhận ngay Mã Voucher Thưởng " + pctLabel + "</span>" +
      "</div>" +
      '<p style="margin:0 0 10px;font-size:0.84rem;line-height:1.45;color:var(--vip-ink-sub, #5C5850);">' +
        (rv.alreadyIssued ? "Mã thưởng đã được cấp cho đơn hàng này" : "Dành riêng cho đánh giá xác thực của bạn") +
        amountHtml +
        " cho đơn tiếp theo." +
      "</p>" +
      '<div style="display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:8px;">' +
        '<code class="vip-num" style="padding:7px 12px;border-radius:10px;background:var(--vip-surface, #ffffff);border:1px solid var(--vip-gold-border, rgba(197,160,89,0.36));font-weight:800;font-size:0.98rem;letter-spacing:0.06em;color:var(--vip-ink, #111111);">' +
          escHtml(rv.code) +
        "</code>" +
        '<button type="button" class="vip-verify-review-btn dth-copy-voucher-btn" data-copy-voucher="' + escHtml(rv.code) + '">' +
          '<i class="fa-regular fa-copy" aria-hidden="true"></i> <span>Sao chép mã</span>' +
        "</button>" +
      "</div>";

    const copyBtn = card.querySelector("[data-copy-voucher]");
    if (copyBtn) {
      const originalHtml = copyBtn.innerHTML;
      let revertTimer = null;
      copyBtn.addEventListener("click", async function () {
        const ok = await copyTextSafe(rv.code);
        if (revertTimer !== null) {
          clearTimeout(revertTimer);
        }
        copyBtn.classList.add("is-copied-btn");
        copyBtn.innerHTML = '<i class="fa-solid fa-check" aria-hidden="true"></i> <span>Đã sao chép ✓</span>';
        showToastSafe(ok ? "Đã sao chép mã voucher " + rv.code : "Mã voucher: " + rv.code, "success");
        revertTimer = setTimeout(function () {
          copyBtn.classList.remove("is-copied-btn");
          copyBtn.innerHTML = originalHtml;
          revertTimer = null;
        }, 2000);
      });
    }
    return card;
  }

  function renderRewardVoucherIntoContainer(containerEl, rewardVoucher) {
    if (!hasDocument() || !containerEl) return null;
    const rv = normalizeRewardVoucherPayload({ reward_voucher: rewardVoucher });
    if (!rv) return null;
    if (String(containerEl.textContent || "").includes(rv.code)) {
      return containerEl.querySelector("[data-reward-voucher-code]") || null;
    }
    const existing = containerEl.querySelector(".vip-reward-voucher-box");
    if (existing) existing.remove();
    const card = buildRewardVoucherCardEl(rv);
    if (!card) return null;
    containerEl.hidden = false;
    containerEl.appendChild(card);
    return card;
  }

  function hookPageReviewSubmissionReward() {
    if (!hasDocument() || reviewFetchHooked || typeof global.fetch !== "function") return;
    if (!document.getElementById("reviewSubmitForm")) return;
    reviewFetchHooked = true;

    const nativeFetch = global.fetch;
    global.fetch = function (input, init) {
      const urlStr = typeof input === "string"
        ? input
        : (input && typeof input.url === "string" ? input.url : "");
      const method = String((init && init.method) || (input && input.method) || "GET").toUpperCase();
      const promise = nativeFetch.apply(this, arguments);

      if (method === "POST" && /\/api\/public\/(?:verified-)?reviews\b/i.test(urlStr)) {
        promise.then(function (res) {
          if (!res || !res.ok || typeof res.clone !== "function") return;
          res.clone().json().then(function (data) {
            const rv = normalizeRewardVoucherPayload(data);
            if (!rv) return;
            setTimeout(function () {
              const fb = document.getElementById("reviewSubmitFeedback");
              const form = document.getElementById("reviewSubmitForm");
              const host = fb || form;
              if (!host) return;
              if (String(host.textContent || "").includes(rv.code)) return;
              renderRewardVoucherIntoContainer(host, rv);
            }, 90);
          }).catch(function () {});
        }).catch(function () {});
      }
      return promise;
    };
  }

  function ensureVerifiedReviewModal() {
    if (!hasDocument()) return null;
    let modal = document.getElementById("vipVerifiedReviewModal");
    if (modal) return modal;

    modal = document.createElement("div");
    modal.id = "vipVerifiedReviewModal";
    modal.className = "vip-modal-backdrop";
    modal.hidden = true;
    modal.setAttribute("role", "dialog");
    modal.setAttribute("aria-modal", "true");
    modal.setAttribute("aria-labelledby", "vipRevModalTitle");
    modal.innerHTML =
      '<div class="vip-modal-card">' +
        '<div class="vip-modal-head">' +
          '<h3 id="vipRevModalTitle"><i class="fa-solid fa-certificate" aria-hidden="true"></i> Đánh Giá Xác Thực VietQR</h3>' +
          '<button type="button" class="vip-modal-close" id="vipRevCloseBtn" aria-label="Đóng"><i class="fa-solid fa-xmark"></i></button>' +
        "</div>" +
        '<form id="vipVerifiedReviewForm">' +
          '<div class="vip-field">' +
            '<label for="vipRevOrderCode">Mã đơn hàng đã HOÀN TẤT</label>' +
            '<input id="vipRevOrderCode" type="text" placeholder="VD: TT123456 hoặc HL123456" required>' +
          "</div>" +
          '<div class="vip-field">' +
            '<label for="vipRevZaloLast4">4 số cuối SĐT Zalo đặt đơn (xác minh chính chủ)</label>' +
            '<input id="vipRevZaloLast4" type="text" maxlength="4" inputmode="numeric" placeholder="VD: 8899" required>' +
          "</div>" +
          '<div class="vip-field">' +
            "<label>Mức độ hài lòng (1–5 sao)</label>" +
            '<div class="vip-stars-row" id="vipRevStarsRow">' +
              [1, 2, 3, 4, 5].map(function (s) {
                return '<button type="button" class="vip-star-btn' + (s === 5 ? " active" : "") + '" data-star="' + s + '">' + s + "★</button>";
              }).join("") +
            "</div>" +
          "</div>" +
          '<div class="vip-field">' +
            '<label for="vipRevComment">Nhận xét thực tế của bạn</label>' +
            '<textarea id="vipRevComment" rows="3" maxlength="600" placeholder="Tốc độ chạy đơn, chất lượng hỗ trợ..." required></textarea>' +
          "</div>" +
          '<div id="vipRevFeedback" style="font-size:0.82rem;margin-bottom:10px;"></div>' +
          '<div id="vipRevRewardMount"></div>' +
          '<button type="submit" class="vip-submit-gold">Gửi Đánh Giá Xác Thực</button>' +
        "</form>" +
      "</div>";

    document.body.appendChild(modal);

    let selectedRating = 5;
    modal.querySelector("#vipRevCloseBtn").addEventListener("click", function () { modal.hidden = true; });
    modal.addEventListener("click", function (ev) { if (ev.target === modal) modal.hidden = true; });
    document.addEventListener("keydown", function (ev) {
      if (ev.key === "Escape" && !modal.hidden) modal.hidden = true;
    });
    modal.querySelector("#vipRevStarsRow").addEventListener("click", function (ev) {
      const b = ev.target && ev.target.closest ? ev.target.closest(".vip-star-btn") : null;
      if (!b) return;
      selectedRating = parseInt(b.getAttribute("data-star"), 10) || 5;
      modal.querySelectorAll(".vip-star-btn").forEach(function (btn) {
        btn.classList.toggle("active", parseInt(btn.getAttribute("data-star"), 10) === selectedRating);
      });
    });

    modal.querySelector("#vipVerifiedReviewForm").addEventListener("submit", async function (ev) {
      ev.preventDefault();
      const fb = modal.querySelector("#vipRevFeedback");
      const rewardMount = modal.querySelector("#vipRevRewardMount");
      if (rewardMount) rewardMount.innerHTML = "";
      fb.textContent = "Đang xác thực mã đơn hàng trên hệ thống...";
      fb.style.color = "var(--vip-ink-sub)";
      try {
        const res = await fetchWithTimeout("/api/public/verified-reviews", {
          method: "POST",
          headers: { "Content-Type": "application/json", "X-Requested-With": "XMLHttpRequest" },
          body: JSON.stringify({
            order_code: modal.querySelector("#vipRevOrderCode").value.trim(),
            zalo_last4: modal.querySelector("#vipRevZaloLast4").value.trim(),
            rating: selectedRating,
            comment: modal.querySelector("#vipRevComment").value.trim()
          })
        }, 8000);
        const data = await res.json().catch(function () { return {}; });
        if (!res.ok || !data.ok) {
          fb.textContent = data.error || data.msg || "Không thể gửi đánh giá lúc này.";
          fb.style.color = "var(--text-tint-danger, #C62F3D)";
          return;
        }
        fb.textContent = data.msg || "Đã lưu đánh giá xác thực!";
        fb.style.color = "var(--vip-green)";
        loadVerifiedReviewsOnPage();

        const rv = normalizeRewardVoucherPayload(data);
        if (rv && rewardMount) {
          renderRewardVoucherIntoContainer(rewardMount, rv);
        } else {
          setTimeout(function () { modal.hidden = true; }, 1200);
        }
      } catch (_) {
        fb.textContent = "Lỗi kết nối mạng. Vui lòng thử lại.";
        fb.style.color = "var(--text-tint-danger, #C62F3D)";
      }
    });

    return modal;
  }

  function openVerifiedReviewModal(prefillOrderCode) {
    if (!hasDocument()) return;
    const modal = ensureVerifiedReviewModal();
    if (!modal) return;
    const input = modal.querySelector("#vipRevOrderCode");
    const fb = modal.querySelector("#vipRevFeedback");
    const rewardMount = modal.querySelector("#vipRevRewardMount");
    if (fb) fb.textContent = "";
    if (rewardMount) rewardMount.innerHTML = "";
    const code = normalizePrefillOrderCode(prefillOrderCode) || resolvePrefillOrderCode();
    if (input && code) input.value = code;
    modal.hidden = false;
  }

  function buildCommunityBadgeHtml(badge) {
    const label = typeof badge === "string"
      ? badge
      : (badge && (badge.label || badge.name || badge.title) ? String(badge.label || badge.name || badge.title) : "");
    const key = typeof badge === "object" && badge ? String(badge.key || badge.id || "").toLowerCase() : label.toLowerCase();
    if (!label) return "";
    let cls = "dth-community-badge";
    if (key.includes("expert") || label.toLowerCase().includes("chuyên gia")) {
      cls += " is-expert";
    } else if (key.includes("ambassador") || label.toLowerCase().includes("đại sứ")) {
      cls += " is-ambassador";
    }
    return '<span class="' + cls + '">' + escHtml(label) + "</span>";
  }

  function loadVerifiedReviewsOnPage() {
    if (!hasDocument()) return;
    const container = document.getElementById("vipVerifiedReviewsList");
    if (!container || typeof fetch !== "function") return;
    fetchWithTimeout("/api/public/verified-reviews?limit=30", { method: "GET" }, 6000)
      .then(function (r) { return r.json(); })
      .then(function (data) {
        if (!data || !data.ok) return;
        const list = Array.isArray(data.reviews) ? data.reviews : [];
        if (list.length === 0) {
          container.innerHTML =
            '<p style="color:var(--vip-ink-sub);font-size:0.88rem;margin:0;">Chưa có đánh giá xác thực VietQR nào. Khách có đơn HOÀN TẤT hãy bấm nút trên để mở hàng nhé!</p>';
          return;
        }
        container.innerHTML = list.map(function (r) {
          const stars = "★".repeat(Math.max(1, Math.min(5, Number(r.rating || 5))));
          const badges = Array.isArray(r.badges) ? r.badges : (r.badge ? [r.badge] : []);
          const badgesHtml = badges.map(buildCommunityBadgeHtml).filter(Boolean).join(" ");
          return (
            '<article class="review-verified-card" style="padding:14px 16px;border-radius:14px;background:var(--vip-surface);border:1px solid var(--vip-border);margin-bottom:10px;">' +
              '<div style="display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:8px;margin-bottom:8px;">' +
                '<div style="display:flex;align-items:center;flex-wrap:wrap;gap:6px;">' +
                  '<span class="vip-verified-badge"><i class="fa-solid fa-circle-check" aria-hidden="true"></i> ' + escHtml(r.verified_badge) + "</span>" +
                  badgesHtml +
                "</div>" +
                '<span style="color:var(--vip-gold-dark);font-weight:700;letter-spacing:1px;">' + escHtml(stars) + "</span>" +
              "</div>" +
              '<p style="margin:0 0 8px;font-size:0.9rem;line-height:1.5;color:var(--vip-ink);">' + escHtml(r.comment) + "</p>" +
              '<div style="display:flex;justify-content:space-between;font-size:0.76rem;color:var(--vip-ink-sub);">' +
                "<span>Người mua: <strong>" + escHtml(r.masked_buyer || "Khách DTHub") + "</strong></span>" +
                "<span>" + escHtml(r.created_at || "") + "</span>" +
              "</div>" +
            "</article>"
          );
        }).join("");
      })
      .catch(function () {});
  }

  function ensureVipPassEngineOnHome() {
    if (!hasDocument()) return;
    if (!document.getElementById("panel-vip")) return;
    if (global.DTHVipPrivileges) return;
    if (document.querySelector('script[src*="vip_privileges.js"]')) return;
    if (!document.head) return;

    const selfScript = document.querySelector('script[src*="vip_client_suite.js"]');
    const verMatch = selfScript ? String(selfScript.getAttribute("src") || "").match(/[?&]v=([^&]+)/) : null;
    const sc = document.createElement("script");
    sc.src = "/static/js/vip_privileges.js" + (verMatch ? "?v=" + encodeURIComponent(verMatch[1]) : "");
    sc.defer = true;
    document.head.appendChild(sc);
  }

  function initAll() {
    if (!hasDocument()) return;
    initPrivacyUrlSanitizer();
    initLiveSocialProofPreview();
    initPostingWindowAdvisor();
    initMultiCurrencyToggle();
    enhanceLookupAndRecentOrderCards();
    applyPrefillOrderToReviewForms();
    hookPageReviewSubmissionReward();
    loadVerifiedReviewsOnPage();
    ensureVipPassEngineOnHome();

    const openRevBtn = document.getElementById("btnOpenVerifiedReviewModal");
    if (openRevBtn) {
      openRevBtn.addEventListener("click", function () { openVerifiedReviewModal(""); });
    }

    // Re-enhance dynamically rendered lookup order cards
    const lookupHost =
      document.getElementById("lookupResultsContainer") ||
      document.getElementById("lookupResultContainer") ||
      document.getElementById("lookupOrdersList");
    if (lookupHost && typeof MutationObserver !== "undefined") {
      new MutationObserver(function () {
        enhanceLookupAndRecentOrderCards();
        applyToRoot(lookupHost);
        applyCurrencyAnnotations();
      }).observe(lookupHost, { childList: true, subtree: true });
    }
  }

  const suiteApi = {
    sanitizeTrackingUrl: sanitizeTrackingUrl,
    resolveSocialProofMetric: resolveSocialProofMetric,
    cloneOrderSpec: cloneOrderSpec,
    openVerifiedReviewModal: openVerifiedReviewModal,
    applyCurrencyAnnotations: applyCurrencyAnnotations,
    renderReviewRewardVoucher: renderRewardVoucherIntoContainer,
    applyPrefillOrderToReviewForms: applyPrefillOrderToReviewForms,
    currency: DTHCurrency
  };

  global.DthVipClient = suiteApi;
  global.DTHVipSuite = suiteApi;

  if (hasDocument()) {
    if (document.readyState === "loading") {
      document.addEventListener("DOMContentLoaded", initAll);
    } else {
      initAll();
    }
  }
})(typeof window !== "undefined" ? window : (typeof globalThis !== "undefined" ? globalThis : this));
