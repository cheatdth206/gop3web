((global) => {
  "use strict";

  const VN_PHONE_REGEX = /^0[35789]\d{8}$/;
  const CHECK_CACHE_TTL_MS = 300000; // 5 minutes
  const CHECK_CACHE_PREFIX = "dth_vip_priv_check_v1_";
  const SAVED_ZALO_KEYS = [
    "dth_last_zalo",
    "dth_zalo_phone",
    "dth_zalo",
    "zalo_phone",
  ];
  const ACCENT_SCALE = [
    "stone",
    "bronze",
    "silver",
    "gold",
    "champagne",
    "platinum",
    "obsidian",
    "diamond",
    "sovereign",
  ];
  const SIM_MIN = 20000;
  const SIM_MAX = 2000000;
  const SIM_STEP = 10000;
  const PASS_W = 1080;
  const PASS_H = 1920;
  const PUBLIC_SITE_URL = "https://dth206.vercel.app";
  const FONT_SANS =
    '"Inter", -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif';
  const FONT_MONO =
    '"JetBrains Mono", ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace';

  const TIER_FOIL_PALETTES = {
    iron: { label: "IRON TIER", primary: "#9A958C", bright: "#D4CFC5", glow: "rgba(154,149,140,0.22)", badgeBg: "rgba(154,149,140,0.16)" },
    stone: { label: "IRON TIER", primary: "#9A958C", bright: "#D4CFC5", glow: "rgba(154,149,140,0.22)", badgeBg: "rgba(154,149,140,0.16)" },
    bronze: { label: "BRONZE TIER", primary: "#C88E60", bright: "#ECC09A", glow: "rgba(200,142,96,0.24)", badgeBg: "rgba(200,142,96,0.18)" },
    silver: { label: "SILVER TIER", primary: "#A8B4C4", bright: "#E2E8F0", glow: "rgba(168,180,196,0.24)", badgeBg: "rgba(168,180,196,0.18)" },
    gold: { label: "GOLD TIER", primary: "#C5A059", bright: "#F3DCA2", glow: "rgba(197,160,89,0.28)", badgeBg: "rgba(197,160,89,0.18)" },
    champagne: { label: "CHAMPAGNE GOLD", primary: "#D8B979", bright: "#F8E7B9", glow: "rgba(216,185,121,0.30)", badgeBg: "rgba(216,185,121,0.20)" },
    platinum: { label: "PLATINUM TIER", primary: "#CBD5E1", bright: "#F8FAFC", glow: "rgba(203,213,225,0.28)", badgeBg: "rgba(203,213,225,0.18)" },
    obsidian: { label: "OBSIDIAN TIER", primary: "#D8B979", bright: "#EDE6D6", glow: "rgba(216,185,121,0.26)", badgeBg: "rgba(244,242,236,0.14)" },
    diamond: { label: "DIAMOND TIER", primary: "#93C5FD", bright: "#E0F2FE", glow: "rgba(147,197,253,0.28)", badgeBg: "rgba(147,197,253,0.18)" },
    sovereign: { label: "SOVEREIGN TIER", primary: "#E5C158", bright: "#FFF4C8", glow: "rgba(229,193,88,0.36)", badgeBg: "rgba(229,193,88,0.24)" },
  };

  const COLLECTOR_CARD_SKINS = {
    obsidian: {
      id: "obsidian",
      storyBg: ["#08090C", "#11151E", "#090B0E"],
      cardBg: ["#1D1B17", "#101218", "#211B11"],
      sheenTop: "rgba(255, 245, 210, 0.11)",
      sheenBot: "rgba(216, 185, 121, 0.08)",
      grain: "rgba(255, 255, 255, 0.018)",
      innerRim: "rgba(255, 244, 206, 0.18)",
      inkMain: "#FAF9F6",
      inkSub: "#B8B2A6",
      inkLogoSub: "#A49E92",
      logoBoxFill: "#0D0E12",
      logoBoxText: "#FAF9F6",
      vaultBg: ["rgba(8, 10, 14, 0.92)", "rgba(24, 20, 14, 0.94)"],
      vaultStroke: "rgba(216, 185, 121, 0.34)",
      vaultLabel: "#C5A059",
      pctStops: ["#FFF6CE", "#EAD08C", "#B8903D"],
      tileFill: "rgba(255, 255, 255, 0.04)",
      tileStroke: "rgba(244, 242, 236, 0.14)",
      qrBarFill: "#090B10",
      qrBarBorder: "rgba(216, 185, 121, 0.24)",
      urlPillFill: "rgba(255, 255, 255, 0.06)",
      urlPillStroke: "rgba(216, 185, 121, 0.30)",
      urlText: "#EDD49B",
      statusBg: "rgba(16, 185, 129, 0.16)",
      statusBorder: "rgba(52, 211, 153, 0.52)",
      statusDot: "#34D399",
      statusInk: "#ECFDF5",
      glintInk: "#FFF5D4",
    },
    ivory: {
      id: "ivory",
      storyBg: ["#ECE6DA", "#F5F1E8", "#E5DEC9"],
      cardBg: ["#FFFDF8", "#F7F3EA", "#EFE7D6"],
      sheenTop: "rgba(255, 255, 255, 0.65)",
      sheenBot: "rgba(197, 160, 89, 0.16)",
      grain: "rgba(17, 17, 17, 0.016)",
      innerRim: "rgba(164, 129, 62, 0.28)",
      inkMain: "#161412",
      inkSub: "#5E574C",
      inkLogoSub: "#7A7164",
      logoBoxFill: "#141210",
      logoBoxText: "#FAF9F6",
      vaultBg: ["#F4EFE4", "#EBE3D1"],
      vaultStroke: "rgba(164, 129, 62, 0.42)",
      vaultLabel: "#7A5B1F",
      pctStops: ["#6D4E13", "#A47B2B", "#C59B43"],
      tileFill: "rgba(255, 255, 255, 0.72)",
      tileStroke: "rgba(164, 129, 62, 0.26)",
      qrBarFill: "#EAE2D0",
      qrBarBorder: "rgba(164, 129, 62, 0.30)",
      urlPillFill: "rgba(255, 255, 255, 0.85)",
      urlPillStroke: "rgba(164, 129, 62, 0.36)",
      urlText: "#5B4110",
      statusBg: "rgba(5, 150, 105, 0.12)",
      statusBorder: "rgba(5, 150, 105, 0.40)",
      statusDot: "#059669",
      statusInk: "#065F46",
      glintInk: "#C59B43",
    },
    champagne: {
      id: "champagne",
      storyBg: ["#19140B", "#261E11", "#141008"],
      cardBg: ["#322717", "#1F180E", "#3B2E1A"],
      sheenTop: "rgba(255, 241, 194, 0.18)",
      sheenBot: "rgba(229, 193, 88, 0.12)",
      grain: "rgba(255, 246, 214, 0.02)",
      innerRim: "rgba(248, 231, 185, 0.28)",
      inkMain: "#FFF9EC",
      inkSub: "#D9CCA8",
      inkLogoSub: "#C7B88E",
      logoBoxFill: "#17120A",
      logoBoxText: "#FFF8E7",
      vaultBg: ["rgba(20, 15, 9, 0.82)", "rgba(38, 29, 16, 0.88)"],
      vaultStroke: "rgba(243, 220, 162, 0.45)",
      vaultLabel: "#F3DCA2",
      pctStops: ["#FFF8DC", "#F5DC93", "#D8B979"],
      tileFill: "rgba(255, 246, 218, 0.07)",
      tileStroke: "rgba(243, 220, 162, 0.24)",
      qrBarFill: "#18120A",
      qrBarBorder: "rgba(243, 220, 162, 0.34)",
      urlPillFill: "rgba(255, 248, 220, 0.08)",
      urlPillStroke: "rgba(243, 220, 162, 0.36)",
      urlText: "#F8E7B9",
      statusBg: "rgba(16, 185, 129, 0.18)",
      statusBorder: "rgba(52, 211, 153, 0.56)",
      statusDot: "#34D399",
      statusInk: "#ECFDF5",
      glintInk: "#FFF6D1",
    },
  };

  const state = {
    vipEnabled: true,
    maxDiscountPct: 0,
    tiers: [],
    activePhone: "",
    activeCheck: null,
    simAmount: 500000,
    inFlight: new Map(),
    affiliateCache: new Map(),
    affiliateInFlight: new Map(),
    studioSkin: "obsidian",
    showPhone: true,
    studioCanvas: null,
    studioStatusEl: null,
    studioBound: false,
    currencyBound: false,
  };

  /* ------------------------------------------------------------------------
     Environment & Currency Bridge Helpers
     ------------------------------------------------------------------------ */
  function hasDocument() {
    return (
      typeof document !== "undefined" &&
      Boolean(document) &&
      typeof document.querySelectorAll === "function"
    );
  }

  function normalizeVnPhone(raw) {
    let digits = String(raw || "").replace(/\D/g, "");
    if (digits.startsWith("84") && digits.length >= 10) {
      digits = "0" + digits.slice(2);
    }
    return digits;
  }

  function isValidVnPhone(phone) {
    return VN_PHONE_REGEX.test(String(phone || ""));
  }

  function maskPhoneSafe(phone) {
    const digits = normalizeVnPhone(phone);
    if (digits.length >= 10) {
      return `${digits.slice(0, 3)}****${digits.slice(-3)}`;
    }
    if (digits.length >= 7) {
      return `${digits.slice(0, 3)}****${digits.slice(-2)}`;
    }
    return "••• •••• •••";
  }

  function formatVnd(value) {
    const num = Math.max(0, Math.round(Number(value) || 0));
    return `${num.toString().replace(/\B(?=(\d{3})+(?!\d))/g, ".")}đ`;
  }

  function ensureCurrencyBridge() {
    if (global && global.DTHCurrency && typeof global.DTHCurrency.formatPrice === "function") {
      return global.DTHCurrency;
    }

    const STORAGE_KEY = "dth_currency_v1";
    const LEGACY_KEY = "dth_currency";
    let curCode = "VND";
    let rateVal = 25500;

    try {
      const saved =
        global.localStorage?.getItem(STORAGE_KEY) ||
        global.localStorage?.getItem(LEGACY_KEY);
      if (saved === "USD" || saved === "VND") {
        curCode = saved;
      } else {
        const tz = Intl.DateTimeFormat().resolvedOptions().timeZone || "";
        if (tz && tz !== "Asia/Ho_Chi_Minh" && tz !== "Asia/Saigon") {
          curCode = "USD";
        }
      }
    } catch (_) {}

    function fmt(vndAmount, opts) {
      const o = opts && typeof opts === "object" ? opts : {};
      const c = o.currency ? (String(o.currency).toUpperCase() === "USD" ? "USD" : "VND") : curCode;
      const r = Number(o.rate) >= 1000 ? Number(o.rate) : rateVal;
      const n = Number(vndAmount);
      const safe = Number.isFinite(n) ? n : 0;
      const prefix = o.prefix != null ? String(o.prefix) : (safe < 0 ? "-" : "");
      const suffix = o.suffix != null ? String(o.suffix) : "";
      const abs = Math.abs(safe);
      if (c === "USD") {
        const usd = abs / r;
        if (abs === 0 || !Number.isFinite(usd) || usd <= 0) return prefix + "$0.00" + suffix;
        if (usd < 0.0001) return (prefix === "-" ? "-$0.0001" : "<$0.0001") + suffix;
        const dec = usd < 0.01 ? 4 : 2;
        const parts = usd.toFixed(dec).split(".");
        parts[0] = parts[0].replace(/\B(?=(\d{3})+(?!\d))/g, ",");
        return prefix + "$" + parts[0] + "." + parts[1] + suffix;
      }
      return prefix + formatVnd(abs) + suffix;
    }

    function syncDom(rootEl) {
      if (!hasDocument()) return;
      const root = rootEl && typeof rootEl.querySelectorAll === "function" ? rootEl : document;
      document.querySelectorAll("#headerCurrencySwitch .dth-currency-opt, #headerCurrencySwitch [data-currency], .dth-currency-pill [data-currency]").forEach((btn) => {
        const c = String(btn.getAttribute("data-currency") || btn.textContent || "").toUpperCase().includes("USD") ? "USD" : "VND";
        const active = c === curCode;
        btn.classList.toggle("is-active", active);
        btn.setAttribute("aria-pressed", active ? "true" : "false");
      });
      root.querySelectorAll("[data-vnd]").forEach((el) => {
        const raw = Number(el.getAttribute("data-vnd"));
        if (!Number.isFinite(raw)) return;
        const pre = el.getAttribute("data-vnd-prefix") || el.getAttribute("data-prefix") || "";
        const suf = el.getAttribute("data-vnd-suffix") || el.getAttribute("data-suffix") || "";
        el.textContent = fmt(raw, { prefix: pre, suffix: suf });
      });
    }

    const fallbackStore = {
      STORAGE_KEY,
      DEFAULT_RATE: 25500,
      getCurrency: () => curCode,
      setCurrency: (code, opts) => {
        curCode = String(code || "").toUpperCase() === "USD" ? "USD" : "VND";
        try {
          global.localStorage?.setItem(STORAGE_KEY, curCode);
          global.localStorage?.setItem(LEGACY_KEY, curCode);
        } catch (_) {}
        syncDom(document);
        if (!(opts && opts.silent)) {
          try {
            global.dispatchEvent(new CustomEvent("dth:currency-changed", { detail: { currency: curCode, rate: rateVal } }));
          } catch (_) {}
        }
        return curCode;
      },
      toggle: (opts) => fallbackStore.setCurrency(curCode === "USD" ? "VND" : "USD", opts),
      getRate: () => rateVal,
      formatPrice: fmt,
      applyToRoot: syncDom,
      syncSwitchUI: () => syncDom(document),
    };

    global.DTHCurrency = fallbackStore;

    if (hasDocument()) {
      document.addEventListener("click", (ev) => {
        const opt = ev.target?.closest?.("#headerCurrencySwitch [data-currency], #headerCurrencySwitch .dth-currency-opt");
        if (!opt) return;
        const raw = opt.getAttribute("data-currency") || opt.textContent || "";
        fallbackStore.setCurrency(/usd/i.test(raw) ? "USD" : "VND");
      });
      syncDom(document);
      if (typeof fetch === "function") {
        fetch("/api/public/exchange-rate")
          .then((r) => (r && r.ok ? r.json() : null))
          .then((d) => {
            if (d && Number(d.vnd_per_usd) >= 1000 && Number(d.vnd_per_usd) !== rateVal) {
              rateVal = Number(d.vnd_per_usd);
              syncDom(document);
              try {
                global.dispatchEvent(new CustomEvent("dth:currency-changed", { detail: { currency: curCode, rate: rateVal } }));
              } catch (_) {}
            }
          })
          .catch(() => {});
      }
    }

    return fallbackStore;
  }

  function formatMoney(value, opts) {
    const store = global && global.DTHCurrency;
    if (store && typeof store.formatPrice === "function") {
      return store.formatPrice(value, opts);
    }
    const o = opts && typeof opts === "object" ? opts : {};
    const prefix = o.prefix != null ? String(o.prefix) : "";
    const suffix = o.suffix != null ? String(o.suffix) : "";
    return `${prefix}${formatVnd(value)}${suffix}`;
  }

  function pad2(num) {
    const n = Math.max(0, parseInt(num, 10) || 0);
    return n < 10 ? `0${n}` : String(n);
  }

  function clamp(num, min, max) {
    return Math.min(max, Math.max(min, num));
  }

  function computeDiscountedAmount(baseAmount, discountPct) {
    const amt = Math.max(0, Math.round(Number(baseAmount) || 0));
    const pct = clamp(Math.round(Number(discountPct) || 0), 0, 50);
    if (amt <= 0 || pct <= 0) {
      return { saved: 0, payable: amt };
    }
    const payable = Math.max(1000, Math.ceil((amt * (100 - pct)) / 100));
    const saved = Math.max(0, amt - payable);
    return { saved, payable };
  }

  function showLuxuryToast(message, type) {
    if (typeof global.showToast === "function") {
      try {
        global.showToast(message, type || "success");
        return;
      } catch (_) {}
    }
    if (!hasDocument() || !document.body) return;
    let stack = document.getElementById("vipPrivilegesToastStack");
    if (!stack) {
      stack = document.createElement("div");
      stack.id = "vipPrivilegesToastStack";
      stack.className = "dth-toast-stack";
      stack.setAttribute("aria-live", "polite");
      stack.style.cssText =
        "position:fixed;right:16px;bottom:24px;z-index:9980;display:flex;flex-direction:column;gap:8px;max-width:min(360px,calc(100vw - 32px));pointer-events:none;";
      document.body.appendChild(stack);
    }
    const toast = document.createElement("div");
    toast.setAttribute("role", "status");
    toast.style.cssText =
      "pointer-events:auto;padding:12px 16px;border-radius:14px;background:#161B22;color:#F4F2EC;border:1px solid rgba(216,185,121,0.52);box-shadow:0 16px 36px rgba(0,0,0,0.36);font-size:0.86rem;font-weight:600;display:flex;align-items:center;gap:8px;";
    toast.textContent = String(message || "");
    stack.appendChild(toast);
    setTimeout(() => {
      try { toast.remove(); } catch (_) {}
    }, 3400);
  }

  function pickAccentTier(rawAccent, idx, total) {
    const cleaned = String(rawAccent || "").trim().toLowerCase();
    if (cleaned && ACCENT_SCALE.includes(cleaned)) {
      return cleaned;
    }
    if (total <= 1) return "gold";
    const ratio = idx / Math.max(1, total - 1);
    const paletteIdx = Math.round(ratio * (ACCENT_SCALE.length - 1));
    return ACCENT_SCALE[clamp(paletteIdx, 0, ACCENT_SCALE.length - 1)];
  }

  function normalizeTiersPayload(payload) {
    const src = payload && typeof payload === "object" ? payload : {};
    const vipEnabled = src.vip_enabled !== false;
    const rawList = Array.isArray(src.tiers) ? src.tiers : [];
    const sorted = rawList
      .filter((t) => t && typeof t === "object")
      .map((t) => ({
        tier_index: Number(t.tier_index) || 0,
        tier: String(t.tier || "").trim(),
        name: String(t.name || "VIP").trim() || "VIP",
        min_spent: Math.max(0, parseInt(t.min_spent, 10) || 0),
        discount_pct: clamp(parseInt(t.discount_pct, 10) || 0, 0, 90),
        accent_tier: String(t.accent_tier || "").trim().toLowerCase(),
        badge_color: String(t.badge_color || "").trim(),
      }))
      .sort((a, b) => a.min_spent - b.min_spent);

    const normalized = sorted.map((t, idx) => ({
      tier_index: idx + 1,
      tier: t.tier || `VIP_${idx + 1}`,
      name: t.name,
      min_spent: t.min_spent,
      discount_pct: t.discount_pct,
      accent_tier: pickAccentTier(t.accent_tier, idx, sorted.length),
      badge_color: t.badge_color,
    }));

    const computedMax = normalized.reduce(
      (max, t) => Math.max(max, t.discount_pct),
      0
    );
    const rawMax = Number(src.max_discount_pct);
    const maxDiscountPct =
      Number.isFinite(rawMax) && rawMax >= 0 ? Math.round(rawMax) : computedMax;

    return {
      vipEnabled,
      maxDiscountPct,
      tiers: normalized,
    };
  }

  function normalizeCheckPayload(raw, phoneFallback) {
    const d = raw && typeof raw === "object" ? raw : {};
    const vipEnabled = d.vip_enabled !== false;
    const currentDiscountPct = clamp(
      Number(d.current_discount_pct ?? d.discount_pct ?? d.discount_percent ?? 0) || 0,
      0,
      90
    );
    const currentTierName =
      String(
        d.current_tier_name ??
          d.tier_name ??
          d.tier_label ??
          (currentDiscountPct > 0 ? "VIP DTHub" : "Thành viên DTHub")
      ).trim() || "Thành viên DTHub";

    const nextTierName =
      d.next_tier_name !== undefined && d.next_tier_name !== null
        ? String(d.next_tier_name).trim()
        : d.next_tier
        ? String(d.next_tier).trim()
        : "";

    const nextTierMinSpent = Math.max(
      0,
      Number(d.next_tier_min_spent ?? 0) || 0
    );
    const nextTierDiscountPct = clamp(
      Number(d.next_tier_discount_pct ?? 0) || 0,
      0,
      90
    );
    const amountToNextTier = Math.max(
      0,
      Number(
        d.amount_to_next_tier ?? d.remaining_to_next ?? d.next_tier_needed ?? 0
      ) || 0
    );
    const totalSpent = Math.max(
      0,
      Number(d.total_spent ?? d.spent ?? 0) || 0
    );

    const isMaxTier = Boolean(d.is_max_tier);
    const rawProgress = Number(d.progress_pct);
    let progressPct = Number.isFinite(rawProgress)
      ? clamp(rawProgress, 0, 100)
      : isMaxTier
      ? 100
      : 0;
    if (isMaxTier) progressPct = 100;

    const rawCurIdx = Number(d.current_tier_index);
    const currentTierIndex =
      Number.isFinite(rawCurIdx) && rawCurIdx > 0 ? Math.round(rawCurIdx) : 0;

    const rawNextIdx = Number(d.next_tier_index);
    const nextTierIndex =
      Number.isFinite(rawNextIdx) && rawNextIdx > 0 ? Math.round(rawNextIdx) : 0;

    const maskedPhone =
      String(d.masked_phone || "").trim() || maskPhoneSafe(phoneFallback);

    const accentTier = String(d.accent_tier || "").trim().toLowerCase();

    return {
      ok: d.ok !== false && d.success !== false,
      vipEnabled,
      maskedPhone,
      currentTierName,
      currentDiscountPct,
      nextTierName,
      nextTierMinSpent,
      nextTierDiscountPct,
      amountToNextTier,
      totalSpent,
      progressPct,
      isMaxTier,
      currentTierIndex,
      nextTierIndex,
      accentTier,
    };
  }

  /* ------------------------------------------------------------------------
     Storage: Zalo Phone Prefill & 5-Minute sessionStorage Cache
     ------------------------------------------------------------------------ */
  function readSavedZaloPhone() {
    try {
      const params = new URLSearchParams((global.location && global.location.search) || "");
      const fromUrl = normalizeVnPhone(params.get("phone") || "");
      if (isValidVnPhone(fromUrl)) return fromUrl;
    } catch (_) {}

    try {
      for (let i = 0; i < SAVED_ZALO_KEYS.length; i += 1) {
        const raw = global.localStorage?.getItem(SAVED_ZALO_KEYS[i]);
        const norm = normalizeVnPhone(raw);
        if (isValidVnPhone(norm)) return norm;
      }
      const smartRaw = global.localStorage?.getItem("dth_smart_memory_v1");
      if (smartRaw) {
        const parsed = JSON.parse(smartRaw);
        const list = parsed && Array.isArray(parsed.zalo_phones) ? parsed.zalo_phones : [];
        for (let i = 0; i < list.length; i += 1) {
          const entry = list[i];
          const val = typeof entry === "string" ? entry : entry && entry.value;
          const norm = normalizeVnPhone(val);
          if (isValidVnPhone(norm)) return norm;
        }
      }
    } catch (_) {}
    return "";
  }

  function persistSavedZaloPhone(phone) {
    if (!isValidVnPhone(phone)) return;
    try {
      global.localStorage?.setItem("dth_last_zalo", phone);
    } catch (_) {}
  }

  function readCachedCheck(phone) {
    try {
      const key = `${CHECK_CACHE_PREFIX}${phone}`;
      const raw = global.sessionStorage?.getItem(key);
      if (!raw) return null;
      const parsed = JSON.parse(raw);
      if (
        parsed &&
        Number.isFinite(parsed.ts) &&
        Date.now() - parsed.ts < CHECK_CACHE_TTL_MS &&
        parsed.data
      ) {
        return { data: parsed.data, cachedAt: parsed.ts };
      }
      global.sessionStorage?.removeItem(key);
    } catch (_) {}
    return null;
  }

  function writeCachedCheck(phone, data) {
    try {
      const key = `${CHECK_CACHE_PREFIX}${phone}`;
      global.sessionStorage?.setItem(key, JSON.stringify({ ts: Date.now(), data }));
    } catch (_) {}
  }

  /* ------------------------------------------------------------------------
     Tier Matching Helpers (Active & Next Tier Resolution)
     ------------------------------------------------------------------------ */
  function resolveActiveTierIndices(checkData, tiers) {
    if (!checkData || !Array.isArray(tiers) || tiers.length === 0) {
      return { currentIdx: 0, nextIdx: 0 };
    }

    let currentIdx = checkData.currentTierIndex || 0;
    let nextIdx = checkData.nextTierIndex || 0;

    if (!currentIdx && checkData.currentDiscountPct > 0) {
      const targetName = checkData.currentTierName.toLowerCase();
      const byName = tiers.find((t) => t.name.toLowerCase() === targetName);
      if (byName) {
        currentIdx = byName.tier_index;
      } else {
        const byPct = tiers.find(
          (t) => t.discount_pct === checkData.currentDiscountPct
        );
        if (byPct) currentIdx = byPct.tier_index;
      }
    }

    if (!nextIdx && !checkData.isMaxTier && checkData.nextTierName) {
      const targetNext = checkData.nextTierName.toLowerCase();
      const byName = tiers.find((t) => t.name.toLowerCase() === targetNext);
      if (byName) {
        nextIdx = byName.tier_index;
      } else if (currentIdx > 0 && currentIdx < tiers.length) {
        nextIdx = currentIdx + 1;
      } else if (currentIdx === 0 && tiers.length > 0) {
        nextIdx = 1;
      }
    }

    return { currentIdx, nextIdx };
  }

  /* ------------------------------------------------------------------------
     DOM Elements Cache
     ------------------------------------------------------------------------ */
  const els = {};

  function cacheDom() {
    if (!hasDocument()) return;
    els.disabledNotice = document.getElementById("vipDisabledNotice");
    els.form = document.getElementById("vipCheckForm");
    els.phoneInput = document.getElementById("vipPhoneInput");
    els.pasteBtn = document.querySelector(
      '[data-paste-target="vipPhoneInput"], [data-action="paste"][data-target="vipPhoneInput"], #vipPhonePasteBtn'
    );
    els.clearBtn =
      document.getElementById("vipPhoneClearBtn") ||
      document.querySelector(
        '[data-clear-target="vipPhoneInput"], [data-action="clear"][data-target="vipPhoneInput"]'
      );
    els.clearBtnAutoHide = Boolean(els.clearBtn && els.clearBtn.hidden);
    els.submitBtn = document.getElementById("vipCheckSubmitBtn");
    els.feedback = document.getElementById("vipLookupFeedback");

    els.passCard = document.getElementById("vipPassCard");
    els.passStatusChip = document.getElementById("vipPassStatusChip");
    els.passTierName = document.getElementById("vipPassTierName");
    els.passMaskedPhone = document.getElementById("vipPassMaskedPhone");
    els.passDiscountRate = document.getElementById("vipPassDiscountRate");
    els.passProgressWrap = document.getElementById("vipPassProgressWrap");
    els.passNextText = document.getElementById("vipPassNextText");
    els.passProgressPct = document.getElementById("vipPassProgressPct");
    els.passProgressBar = document.getElementById("vipPassProgressBar");
    els.passProgressFill = document.getElementById("vipPassProgressFill");
    els.passMaxBadge = document.getElementById("vipPassMaxBadge");
    els.passSyncMeta = document.getElementById("vipPassSyncMeta");
    els.passRefreshBtn = document.getElementById("vipPassRefreshBtn");

    els.tierCountLabel = document.getElementById("vipTierCountLabel");
    els.tierGrid = document.getElementById("vipTierMatrixGrid");

    els.simRange = document.getElementById("vipSimRange");
    els.simAmountOutput = document.getElementById("vipSimAmountOutput");
    els.simHighlightText = document.getElementById("vipSimHighlightText");
    els.simList = document.getElementById("vipSimList");
    els.presetBtns = Array.from(
      document.querySelectorAll("#vipSimulatorSection [data-sim-preset]")
    );
    els.sliderScaleSpans = Array.from(
      document.querySelectorAll("#vipSimulatorSection .vip-slider-scale span")
    );
    els.isStandalonePage = Boolean(
      els.form || els.passCard || els.tierGrid || els.simRange
    );
    els.maxPctNodes = els.isStandalonePage
      ? Array.from(document.querySelectorAll("#vipMain .js-vip-max-pct"))
      : [];
  }

  /* ------------------------------------------------------------------------
     Renderers (Standalone /dac-quyen-vip + Currency Sync)
     ------------------------------------------------------------------------ */
  function setLookupFeedback(message, type) {
    if (!els.feedback) return;
    els.feedback.className = "vip-lookup-feedback";
    if (!message) {
      els.feedback.textContent = "";
      return;
    }
    if (type) {
      els.feedback.classList.add(`is-${type}`);
    }
    els.feedback.textContent = message;
  }

  function setLoadingState(loading) {
    if (!els.submitBtn) return;
    els.submitBtn.disabled = Boolean(loading);
    els.submitBtn.classList.toggle("is-loading", Boolean(loading));
    const labelEl = els.submitBtn.querySelector(".vip-submit-label");
    if (labelEl) {
      labelEl.textContent = loading ? "Đang tra cứu" : "Tra cứu";
    }
  }

  function syncClearButtonVisibility() {
    if (!els.clearBtn || !els.phoneInput) return;
    if (els.clearBtnAutoHide) {
      els.clearBtn.hidden = els.phoneInput.value.trim().length === 0;
    }
  }

  function renderGlobalProgramMeta() {
    if (els.disabledNotice) {
      els.disabledNotice.hidden = state.vipEnabled;
    }
    els.maxPctNodes.forEach((node) => {
      node.textContent = `${state.maxDiscountPct}%`;
    });
    if (els.tierCountLabel) {
      els.tierCountLabel.textContent = `${state.tiers.length} mốc đặc quyền`;
    }
  }

  function renderIdlePass() {
    if (!els.passCard) return;
    const firstTier = state.tiers[0] || null;
    els.passCard.dataset.passState = "idle";
    if (els.passStatusChip) els.passStatusChip.textContent = "CHƯA ĐỊNH DANH";
    if (els.passTierName) els.passTierName.textContent = "Thành viên DTHub";
    if (els.passMaskedPhone) els.passMaskedPhone.textContent = "••• •••• •••";
    if (els.passDiscountRate) els.passDiscountRate.textContent = "-0%";
    if (els.passProgressWrap) els.passProgressWrap.hidden = false;
    if (els.passMaxBadge) els.passMaxBadge.hidden = true;
    if (els.passProgressPct) els.passProgressPct.textContent = "0%";
    if (els.passProgressBar) els.passProgressBar.setAttribute("aria-valuenow", "0");
    if (els.passProgressFill) els.passProgressFill.style.width = "0%";
    if (els.passNextText) {
      els.passNextText.textContent = firstTier
        ? `Mốc khởi đầu: ${firstTier.name} (-${firstTier.discount_pct}%) từ ${formatMoney(firstTier.min_spent)}`
        : "Nhập SĐT Zalo để hiển thị tiến độ nâng hạng của bạn";
    }
    if (els.passSyncMeta) {
      els.passSyncMeta.textContent = "Tự động đồng bộ khi thanh toán VietQR";
    }
    if (els.passRefreshBtn) {
      els.passRefreshBtn.hidden = true;
    }
  }

  function renderPassFromCheck(checkData, fromCache) {
    if (!els.passCard || !checkData) {
      renderIdlePass();
      return;
    }

    const isMax = checkData.isMaxTier;
    const hasVip = checkData.currentDiscountPct > 0 || checkData.currentTierIndex > 0;
    els.passCard.dataset.passState = isMax ? "max" : hasVip ? "active" : "standard";

    if (els.passStatusChip) {
      if (!checkData.vipEnabled) {
        els.passStatusChip.textContent = "TẠM BẢO TRÌ";
      } else if (isMax) {
        els.passStatusChip.textContent = "MAX PRIVILEGE";
      } else if (hasVip) {
        els.passStatusChip.textContent = "ĐÃ KÍCH HOẠT";
      } else {
        els.passStatusChip.textContent = "ĐANG TÍCH LŨY";
      }
    }

    if (els.passTierName) {
      els.passTierName.textContent = checkData.currentTierName;
    }
    if (els.passMaskedPhone) {
      els.passMaskedPhone.textContent = checkData.maskedPhone;
    }
    if (els.passDiscountRate) {
      els.passDiscountRate.textContent = `-${checkData.currentDiscountPct}%`;
    }

    const spentEl = document.getElementById("vipPassTotalSpent");
    if (spentEl && checkData.totalSpent > 0) {
      spentEl.setAttribute("data-vnd", String(checkData.totalSpent));
      spentEl.textContent = formatMoney(checkData.totalSpent);
    }

    if (isMax) {
      if (els.passProgressWrap) els.passProgressWrap.hidden = true;
      if (els.passMaxBadge) els.passMaxBadge.hidden = false;
      if (els.passProgressBar) els.passProgressBar.setAttribute("aria-valuenow", "100");
      if (els.passProgressFill) els.passProgressFill.style.width = "100%";
    } else {
      if (els.passMaxBadge) els.passMaxBadge.hidden = true;
      if (els.passProgressWrap) els.passProgressWrap.hidden = false;

      const pctRounded = Math.round(clamp(checkData.progressPct, 0, 100));
      if (els.passProgressPct) els.passProgressPct.textContent = `${pctRounded}%`;
      if (els.passProgressBar) {
        els.passProgressBar.setAttribute("aria-valuenow", String(pctRounded));
      }
      if (els.passProgressFill) {
        els.passProgressFill.style.width = `${pctRounded}%`;
      }
      if (els.passNextText) {
        if (checkData.nextTierName && checkData.amountToNextTier > 0) {
          const nextPctLabel =
            checkData.nextTierDiscountPct > 0
              ? ` (-${checkData.nextTierDiscountPct}%)`
              : "";
          const spentPrefix = checkData.totalSpent > 0
            ? `Đã tích lũy ${formatMoney(checkData.totalSpent)} • `
            : "";
          els.passNextText.textContent = `${spentPrefix}Cần thêm ${formatMoney(
            checkData.amountToNextTier
          )} để mở khóa ${checkData.nextTierName}${nextPctLabel}`;
        } else if (checkData.nextTierName) {
          els.passNextText.textContent = `Mục tiêu tiếp theo: ${checkData.nextTierName}`;
        } else {
          els.passNextText.textContent =
            "Đặt đơn với SĐT Zalo này để bắt đầu tích lũy đặc quyền.";
        }
      }
    }

    if (els.passSyncMeta) {
      els.passSyncMeta.textContent = fromCache
        ? "Đã xác thực • Dữ liệu đồng bộ trong phiên (5 phút)"
        : "Đã xác thực trực tiếp từ hệ thống DTHub";
    }
    if (els.passRefreshBtn) {
      els.passRefreshBtn.hidden = !state.activePhone;
    }
  }

  function buildTierCardEl(tier, matchInfo) {
    const card = document.createElement("article");
    card.className = "vip-tier-card";
    card.dataset.tierIndex = String(tier.tier_index);
    card.dataset.tierCode = tier.tier;
    card.dataset.tierName = tier.name;
    card.dataset.minSpent = String(tier.min_spent);
    card.dataset.discountPct = String(tier.discount_pct);
    card.dataset.accentTier = tier.accent_tier;

    const accentLine = document.createElement("div");
    accentLine.className = "vip-tier-accent-line";
    accentLine.setAttribute("aria-hidden", "true");
    card.appendChild(accentLine);

    const top = document.createElement("div");
    top.className = "vip-tier-card-top";

    const ordinal = document.createElement("span");
    ordinal.className = "vip-tier-ordinal vip-num";
    ordinal.textContent = `MỐC ${pad2(tier.tier_index)}`;
    top.appendChild(ordinal);

    const badge = document.createElement("span");
    badge.className = "vip-tier-badge";
    badge.hidden = true;
    top.appendChild(badge);
    card.appendChild(top);

    const nameEl = document.createElement("h3");
    nameEl.className = "vip-tier-name";
    nameEl.textContent = tier.name;
    card.appendChild(nameEl);

    const rateRow = document.createElement("div");
    rateRow.className = "vip-tier-rate-row";

    const discEl = document.createElement("span");
    discEl.className = "vip-tier-discount vip-num";
    discEl.textContent = `-${tier.discount_pct}%`;
    rateRow.appendChild(discEl);

    const rateCap = document.createElement("span");
    rateCap.className = "vip-tier-rate-caption";
    rateCap.textContent = "trên mỗi đơn hàng";
    rateRow.appendChild(rateCap);
    card.appendChild(rateRow);

    const hairline = document.createElement("div");
    hairline.className = "vip-tier-hairline";
    hairline.setAttribute("aria-hidden", "true");
    card.appendChild(hairline);

    const thresh = document.createElement("div");
    thresh.className = "vip-tier-threshold";

    const threshLbl = document.createElement("span");
    threshLbl.className = "vip-tier-threshold-label";
    threshLbl.textContent = "Tổng tích lũy từ";
    thresh.appendChild(threshLbl);

    const threshVal = document.createElement("span");
    threshVal.className = "vip-tier-threshold-value vip-num";
    threshVal.setAttribute("data-vnd", String(tier.min_spent));
    threshVal.textContent = formatMoney(tier.min_spent);
    thresh.appendChild(threshVal);
    card.appendChild(thresh);

    const statusNote = document.createElement("p");
    statusNote.className = "vip-tier-status-note vip-num";
    statusNote.hidden = true;
    card.appendChild(statusNote);

    if (matchInfo.currentIdx > 0 && tier.tier_index === matchInfo.currentIdx) {
      card.classList.add("is-current-tier");
      badge.textContent = "ĐANG SỞ HỮU";
      badge.hidden = false;
      statusNote.textContent = "Đang tự động áp dụng khi thanh toán VietQR";
      statusNote.hidden = false;
    } else if (matchInfo.nextIdx > 0 && tier.tier_index === matchInfo.nextIdx) {
      card.classList.add("is-next-tier");
      badge.textContent = "MỤC TIÊU TIẾP THEO";
      badge.hidden = false;
      if (state.activeCheck && state.activeCheck.amountToNextTier > 0) {
        statusNote.textContent = `Cần thêm ${formatMoney(
          state.activeCheck.amountToNextTier
        )} để mở khóa`;
        statusNote.hidden = false;
      }
    } else if (matchInfo.currentIdx > 0 && tier.tier_index < matchInfo.currentIdx) {
      card.classList.add("is-unlocked-tier");
      badge.textContent = "ĐÃ VƯỢT QUA";
      badge.hidden = false;
    }

    return card;
  }

  function renderTierMatrix() {
    if (!els.tierGrid) return;
    const matchInfo = resolveActiveTierIndices(state.activeCheck, state.tiers);
    els.tierGrid.dataset.tierCount = String(state.tiers.length);

    const frag = document.createDocumentFragment();
    for (let i = 0; i < state.tiers.length; i += 1) {
      frag.appendChild(buildTierCardEl(state.tiers[i], matchInfo));
    }
    els.tierGrid.textContent = "";
    els.tierGrid.appendChild(frag);
  }

  function updateSliderVisual() {
    if (!els.simRange) return;
    const pct = ((state.simAmount - SIM_MIN) / (SIM_MAX - SIM_MIN)) * 100;
    els.simRange.style.setProperty("--slider-pct", `${clamp(pct, 0, 100)}%`);
    if (els.simAmountOutput) {
      els.simAmountOutput.setAttribute("data-vnd", String(state.simAmount));
      els.simAmountOutput.textContent = formatMoney(state.simAmount);
    }
    els.presetBtns.forEach((btn) => {
      const val = parseInt(btn.dataset.simPreset, 10) || 0;
      const active = val === state.simAmount;
      btn.classList.toggle("is-active", active);
      btn.setAttribute("aria-pressed", String(active));
      if (val > 0) {
        btn.setAttribute("data-vnd", String(val));
        btn.textContent = formatMoney(val);
      }
    });
    const scaleMarks = [20000, 500000, 1000000, 2000000];
    if (els.sliderScaleSpans && els.sliderScaleSpans.length === scaleMarks.length) {
      els.sliderScaleSpans.forEach((sp, i) => {
        sp.setAttribute("data-vnd", String(scaleMarks[i]));
        sp.textContent = formatMoney(scaleMarks[i]);
      });
    }
  }

  function renderSimulatorHighlight() {
    if (!els.simHighlightText) return;
    const amount = state.simAmount;
    if (state.activeCheck && state.activeCheck.currentDiscountPct > 0) {
      const { saved, payable } = computeDiscountedAmount(
        amount,
        state.activeCheck.currentDiscountPct
      );
      els.simHighlightText.textContent = `Với hạng ${
        state.activeCheck.currentTierName
      } (-${state.activeCheck.currentDiscountPct}%), đơn ${formatMoney(
        amount
      )} tiết kiệm ngay ${formatMoney(saved)} — chỉ thanh toán ${formatMoney(payable)}.`;
      return;
    }
    if (state.maxDiscountPct > 0) {
      const { saved, payable } = computeDiscountedAmount(
        amount,
        state.maxDiscountPct
      );
      els.simHighlightText.textContent = `Với đơn ${formatMoney(
        amount
      )}, hạng cao nhất (-${state.maxDiscountPct}%) tiết kiệm ngay ${formatMoney(
        saved
      )} — chỉ thanh toán ${formatMoney(payable)}.`;
      return;
    }
    els.simHighlightText.textContent = `Đang mô phỏng cho đơn hàng ${formatMoney(
      amount
    )}.`;
  }

  function renderSimulatorList() {
    if (!els.simList) return;
    const matchInfo = resolveActiveTierIndices(state.activeCheck, state.tiers);
    updateSliderVisual();
    renderSimulatorHighlight();

    const frag = document.createDocumentFragment();
    for (let i = 0; i < state.tiers.length; i += 1) {
      const tier = state.tiers[i];
      const { saved, payable } = computeDiscountedAmount(
        state.simAmount,
        tier.discount_pct
      );
      const isUserTier =
        matchInfo.currentIdx > 0 && tier.tier_index === matchInfo.currentIdx;

      const row = document.createElement("div");
      row.className = `vip-sim-row${isUserTier ? " is-user-tier" : ""}`;
      row.setAttribute("role", "listitem");
      row.dataset.simTierIndex = String(tier.tier_index);
      row.dataset.simTierName = tier.name;

      // Col 1: Tier Name + Own Tag
      const colTier = document.createElement("div");
      colTier.className = "vip-sim-col-tier";
      const nameSpan = document.createElement("span");
      nameSpan.className = "vip-sim-tier-name";
      nameSpan.textContent = tier.name;
      colTier.appendChild(nameSpan);

      const ownTag = document.createElement("span");
      ownTag.className = "vip-sim-own-tag";
      ownTag.textContent = "ĐANG SỞ HỮU";
      ownTag.hidden = !isUserTier;
      colTier.appendChild(ownTag);
      row.appendChild(colTier);

      // Col 2: Discount Rate
      const colRate = document.createElement("div");
      colRate.className = "vip-sim-col-rate";
      const mRateLbl = document.createElement("span");
      mRateLbl.className = "vip-sim-mobile-label";
      mRateLbl.textContent = "Ưu đãi";
      colRate.appendChild(mRateLbl);
      const ratePill = document.createElement("span");
      ratePill.className = "vip-sim-rate-pill vip-num";
      ratePill.textContent = `-${tier.discount_pct}%`;
      colRate.appendChild(ratePill);
      row.appendChild(colRate);

      // Col 3: Saved Amount
      const colSaved = document.createElement("div");
      colSaved.className = "vip-sim-col-saved";
      const mSavedLbl = document.createElement("span");
      mSavedLbl.className = "vip-sim-mobile-label";
      mSavedLbl.textContent = "Tiết kiệm";
      colSaved.appendChild(mSavedLbl);
      const savedVal = document.createElement("span");
      savedVal.className = "vip-sim-saved-val vip-num";
      savedVal.setAttribute("data-vnd", String(saved));
      savedVal.setAttribute("data-vnd-prefix", "-");
      savedVal.textContent = formatMoney(saved, { prefix: "-" });
      colSaved.appendChild(savedVal);
      row.appendChild(colSaved);

      // Col 4: Final Payable
      const colFinal = document.createElement("div");
      colFinal.className = "vip-sim-col-final";
      const mFinalLbl = document.createElement("span");
      mFinalLbl.className = "vip-sim-mobile-label";
      mFinalLbl.textContent = "Thanh toán";
      colFinal.appendChild(mFinalLbl);
      const finalVal = document.createElement("span");
      finalVal.className = "vip-sim-final-val vip-num";
      finalVal.setAttribute("data-vnd", String(payable));
      finalVal.textContent = formatMoney(payable);
      colFinal.appendChild(finalVal);
      row.appendChild(colFinal);

      frag.appendChild(row);
    }

    els.simList.textContent = "";
    els.simList.appendChild(frag);
  }

  function syncHomeVipCurrencyFallback() {
    if (!hasDocument()) return;
    const panelVip = document.getElementById("panel-vip");
    if (!panelVip) return;

    // Only patch elements inside #panel-vip that don't already have [data-vnd]
    panelVip.querySelectorAll(".home-vip-tier-card").forEach((card) => {
      const minSpent = Number(card.dataset.minSpent || 0);
      const valEl = card.querySelector(".home-vip-tier-threshold-value");
      if (valEl && Number.isFinite(minSpent) && !valEl.hasAttribute("data-vnd")) {
        valEl.setAttribute("data-vnd", String(minSpent));
        valEl.textContent = formatMoney(minSpent);
      }
    });

    panelVip.querySelectorAll(".home-vip-sim-preset").forEach((btn) => {
      const raw = Number(btn.dataset.amount || btn.dataset.simPreset || 0);
      if (Number.isFinite(raw) && raw > 0 && !btn.hasAttribute("data-vnd")) {
        btn.setAttribute("data-vnd", String(raw));
        btn.textContent = formatMoney(raw);
      }
    });

    const simSlider = document.getElementById("homeVipSimSlider");
    const simAmtEl = document.getElementById("homeVipSimAmount");
    const simVal = simSlider ? Number(simSlider.value || 200000) : 200000;
    if (simAmtEl && Number.isFinite(simVal) && !simAmtEl.hasAttribute("data-vnd")) {
      simAmtEl.textContent = formatMoney(simVal);
    }

    const scaleSpans = Array.from(panelVip.querySelectorAll(".home-vip-slider-scale span"));
    const scaleVals = [20000, 500000, 1000000, 2000000];
    if (scaleSpans.length === scaleVals.length) {
      scaleSpans.forEach((sp, i) => {
        if (!sp.hasAttribute("data-vnd")) {
          sp.setAttribute("data-vnd", String(scaleVals[i]));
          sp.textContent = formatMoney(scaleVals[i]);
        }
      });
    }

    panelVip.querySelectorAll(".home-vip-sim-row").forEach((row) => {
      const idx = parseInt(row.dataset.simTierIndex || "0", 10);
      const tierCard = idx > 0 ? panelVip.querySelector(`.home-vip-tier-card[data-tier-index="${idx}"]`) : null;
      const rateEl = row.querySelector(".home-vip-sim-rate-pill, .home-vip-sim-cell-rate");
      const pct = tierCard
        ? parseInt(tierCard.dataset.discountPct || "0", 10)
        : (rateEl ? parseInt(String(rateEl.textContent || "").replace(/\D/g, ""), 10) : NaN);
      if (!Number.isFinite(pct)) return;
      const { saved, payable } = computeDiscountedAmount(simVal, pct);
      const savedEl = row.querySelector(".home-vip-sim-saved-val, .home-vip-sim-cell-saved");
      const finalEl = row.querySelector(".home-vip-sim-final-val, .home-vip-sim-cell-final");
      if (savedEl) savedEl.textContent = formatMoney(saved, { prefix: "-" });
      if (finalEl) finalEl.textContent = formatMoney(payable);
    });

    if (global.DTHCurrency && typeof global.DTHCurrency.applyToRoot === "function") {
      global.DTHCurrency.applyToRoot(panelVip);
    }
  }

  function refreshAllMonetaryViews() {
    if (els.isStandalonePage) {
      renderTierMatrix();
      renderSimulatorList();
      if (state.activeCheck) {
        renderPassFromCheck(state.activeCheck, true);
      } else {
        renderIdlePass();
      }
    }
    syncHomeVipCurrencyFallback();
    if (state.studioCanvas) {
      renderStudioPreviewSafe();
    }
  }

  /* ------------------------------------------------------------------------
     API Calls: Live Tiers Sync & Customer VIP Lookup
     ------------------------------------------------------------------------ */
  function loadBootstrapTiers() {
    if (!hasDocument()) return;
    const scriptEl = document.getElementById("vipTiersBootstrap");
    if (!scriptEl) return;
    try {
      const parsed = JSON.parse(scriptEl.textContent || "{}");
      const norm = normalizeTiersPayload(parsed);
      state.vipEnabled = norm.vipEnabled;
      state.maxDiscountPct = norm.maxDiscountPct;
      state.tiers = norm.tiers;
    } catch (_) {}
  }

  async function syncLiveVipTiers() {
    if (typeof fetch !== "function") return;
    try {
      const res = await fetch("/api/public/vip-tiers", {
        method: "GET",
        credentials: "omit",
        headers: { Accept: "application/json" },
      });
      if (!res.ok) return;
      const data = await res.json();
      if (!data || data.ok === false || !Array.isArray(data.tiers)) return;
      const norm = normalizeTiersPayload(data);
      state.vipEnabled = norm.vipEnabled;
      state.maxDiscountPct = norm.maxDiscountPct;
      state.tiers = norm.tiers;
      renderGlobalProgramMeta();
      renderTierMatrix();
      renderSimulatorList();
      if (state.activeCheck) {
        renderPassFromCheck(state.activeCheck, true);
      } else {
        renderIdlePass();
      }
      renderStudioPreviewSafe();
    } catch (_) {
      // Keep SSR hydrated tiers intact on transient network failure
    }
  }

  async function checkVipByPhone(rawInput, options) {
    const opts = options || {};
    const phone = normalizeVnPhone(rawInput);

    if (!isValidVnPhone(phone)) {
      if (!opts.silent) {
        if (els.phoneInput) els.phoneInput.setAttribute("aria-invalid", "true");
        setLookupFeedback(
          "Vui lòng nhập đúng SĐT Zalo 10 chữ số (đầu 03, 05, 07, 08, 09).",
          "error"
        );
        if (els.phoneInput && opts.focusOnError) {
          els.phoneInput.focus();
        }
      }
      return;
    }

    if (els.phoneInput) {
      els.phoneInput.setAttribute("aria-invalid", "false");
      if (els.phoneInput.value !== phone) {
        els.phoneInput.value = phone;
      }
    }
    syncClearButtonVisibility();
    persistSavedZaloPhone(phone);
    state.activePhone = phone;

    if (!opts.forceFresh) {
      const cached = readCachedCheck(phone);
      if (cached && cached.data) {
        const normalized = normalizeCheckPayload(cached.data, phone);
        state.activeCheck = normalized;
        renderPassFromCheck(normalized, true);
        renderTierMatrix();
        renderSimulatorList();
        renderStudioPreviewSafe();
        triggerStudioAffiliateSync(phone);
        setLookupFeedback(
          normalized.currentDiscountPct > 0
            ? `Đã nhận diện hạng ${normalized.currentTierName} (-${normalized.currentDiscountPct}%) cho SĐT ${normalized.maskedPhone}.`
            : `Đã kết nối SĐT ${normalized.maskedPhone} — hãy tiếp tục tích lũy để mở khóa mốc VIP đầu tiên.`,
          normalized.currentDiscountPct > 0 ? "success" : "info"
        );
        return;
      }
    }

    setLoadingState(true);
    if (!opts.silent) {
      setLookupFeedback("Đang đồng bộ thông tin đặc quyền...", "info");
    }

    try {
      let req = state.inFlight.get(phone);
      if (!req) {
        req = fetch(`/api/vip/check?phone=${encodeURIComponent(phone)}`, {
          method: "GET",
          credentials: "same-origin",
          headers: { Accept: "application/json" },
        })
          .then(async (res) => {
            let body = null;
            try {
              body = await res.json();
            } catch (_) {
              body = null;
            }
            return { status: res.status, ok: res.ok, body };
          })
          .finally(() => {
            state.inFlight.delete(phone);
          });
        state.inFlight.set(phone, req);
      }

      const result = await req;
      if (result.status === 429) {
        setLookupFeedback(
          "Bạn đang tra cứu hơi nhanh — vui lòng đợi khoảng 1 phút rồi thử lại.",
          "error"
        );
        return;
      }
      if (!result.ok || !result.body || result.body.ok === false) {
        const errMsg =
          (result.body && (result.body.error || result.body.message)) ||
          "Không thể tra cứu hạng VIP lúc này. Vui lòng thử lại sau.";
        setLookupFeedback(String(errMsg), "error");
        return;
      }

      writeCachedCheck(phone, result.body);
      const normalized = normalizeCheckPayload(result.body, phone);
      state.activeCheck = normalized;
      renderPassFromCheck(normalized, false);
      renderTierMatrix();
      renderSimulatorList();
      renderStudioPreviewSafe();
      triggerStudioAffiliateSync(phone);

      if (!normalized.vipEnabled) {
        setLookupFeedback(
          "Chương trình VIP đang tạm bảo trì. Dữ liệu tích lũy của bạn vẫn được lưu an toàn.",
          "info"
        );
      } else if (normalized.isMaxTier) {
        setLookupFeedback(
          `Chúc mừng! SĐT ${normalized.maskedPhone} đã mở khóa hạng cao nhất ${normalized.currentTierName} (-${normalized.currentDiscountPct}%).`,
          "success"
        );
      } else if (normalized.currentDiscountPct > 0) {
        setLookupFeedback(
          `Đã xác thực hạng ${normalized.currentTierName} (-${normalized.currentDiscountPct}%) cho SĐT ${normalized.maskedPhone}.`,
          "success"
        );
      } else {
        setLookupFeedback(
          `SĐT ${normalized.maskedPhone} hiện ở hạng Thành viên — tích lũy thêm để mở khóa mốc VIP đầu tiên.`,
          "info"
        );
      }
    } catch (_) {
      setLookupFeedback(
        "Kết nối tạm gián đoạn. Vui lòng kiểm tra mạng và thử lại.",
        "error"
      );
    } finally {
      setLoadingState(false);
    }
  }

  /* ------------------------------------------------------------------------
     Genuine ISO/IEC 18004 QR Matrix Encoder (Versions 2-L / 3-L / 4-L)
     Supports up to 78 UTF-8 bytes with optimal mask selection (0..7)
     ------------------------------------------------------------------------ */
  function buildQrMatrix(text) {
    const str = String(text || PUBLIC_SITE_URL);
    const bytes = [];
    for (let i = 0; i < str.length; i += 1) {
      const c = str.charCodeAt(i);
      if (c < 128) {
        bytes.push(c);
      } else if (c < 2048) {
        bytes.push(0xc0 | (c >> 6), 0x80 | (c & 63));
      } else {
        bytes.push(0xe0 | (c >> 12), 0x80 | ((c >> 6) & 63), 0x80 | (c & 63));
      }
    }

    let spec = null;
    if (bytes.length <= 32) {
      spec = { size: 25, dataCw: 34, ecCw: 10, align: 18 };
    } else if (bytes.length <= 53) {
      spec = { size: 29, dataCw: 55, ecCw: 15, align: 22 };
    } else {
      spec = { size: 33, dataCw: 80, ecCw: 20, align: 26 };
    }

    const SIZE = spec.size;
    const DATA_CW = spec.dataCw;
    const EC_CW = spec.ecCw;
    const payloadBytes = bytes.slice(0, DATA_CW - 2);

    const bits = [];
    const pushBits = (val, len) => {
      for (let i = len - 1; i >= 0; i -= 1) {
        bits.push((val >> i) & 1);
      }
    };
    pushBits(0b0100, 4);
    pushBits(payloadBytes.length, 8);
    for (let i = 0; i < payloadBytes.length; i += 1) {
      pushBits(payloadBytes[i], 8);
    }
    for (let i = 0; i < 4 && bits.length < DATA_CW * 8; i += 1) {
      bits.push(0);
    }
    while (bits.length % 8 !== 0) bits.push(0);

    const data = [];
    for (let i = 0; i < bits.length; i += 8) {
      let v = 0;
      for (let j = 0; j < 8; j += 1) {
        v = (v << 1) | bits[i + j];
      }
      data.push(v);
    }
    const padBytes = [0xec, 0x11];
    let pi = 0;
    while (data.length < DATA_CW) {
      data.push(padBytes[pi & 1]);
      pi += 1;
    }

    const exp = new Uint8Array(512);
    const log = new Uint8Array(256);
    let x = 1;
    for (let i = 0; i < 255; i += 1) {
      exp[i] = x;
      log[x] = i;
      x <<= 1;
      if (x & 0x100) x ^= 0x11d;
    }
    for (let i = 255; i < 512; i += 1) {
      exp[i] = exp[i - 255];
    }
    const gfMul = (a, b) => (a && b ? exp[log[a] + log[b]] : 0);

    let gen = [1];
    for (let i = 0; i < EC_CW; i += 1) {
      const next = new Array(gen.length + 1).fill(0);
      for (let j = 0; j < gen.length; j += 1) {
        next[j] ^= gen[j];
        next[j + 1] ^= gfMul(gen[j], exp[i]);
      }
      gen = next;
    }
    const msg = data.concat(new Array(EC_CW).fill(0));
    for (let i = 0; i < DATA_CW; i += 1) {
      const coef = msg[i];
      if (coef !== 0) {
        for (let j = 0; j < gen.length; j += 1) {
          msg[i + j] ^= gfMul(gen[j], coef);
        }
      }
    }
    const codewords = data.concat(msg.slice(DATA_CW));
    const allBits = [];
    for (let i = 0; i < codewords.length; i += 1) {
      const cw = codewords[i];
      for (let b = 7; b >= 0; b -= 1) {
        allBits.push((cw >> b) & 1);
      }
    }

    const baseGrid = Array.from({ length: SIZE }, () => new Array(SIZE).fill(0));
    const isFunc = Array.from({ length: SIZE }, () => new Array(SIZE).fill(0));
    const setFunc = (r, c, v) => {
      if (r >= 0 && r < SIZE && c >= 0 && c < SIZE) {
        baseGrid[r][c] = v ? 1 : 0;
        isFunc[r][c] = 1;
      }
    };
    const drawFinder = (tr, tc) => {
      for (let dr = -1; dr <= 7; dr += 1) {
        for (let dc = -1; dc <= 7; dc += 1) {
          const inOuter = dr >= 0 && dr <= 6 && dc >= 0 && dc <= 6;
          const dark =
            inOuter &&
            (dr === 0 ||
              dr === 6 ||
              dc === 0 ||
              dc === 6 ||
              (dr >= 2 && dr <= 4 && dc >= 2 && dc <= 4));
          setFunc(tr + dr, tc + dc, dark ? 1 : 0);
        }
      }
    };
    drawFinder(0, 0);
    drawFinder(0, SIZE - 7);
    drawFinder(SIZE - 7, 0);

    for (let dr = -2; dr <= 2; dr += 1) {
      for (let dc = -2; dc <= 2; dc += 1) {
        setFunc(
          spec.align + dr,
          spec.align + dc,
          Math.max(Math.abs(dr), Math.abs(dc)) !== 1 ? 1 : 0
        );
      }
    }

    for (let i = 8; i < SIZE - 8; i += 1) {
      setFunc(6, i, i % 2 === 0 ? 1 : 0);
      setFunc(i, 6, i % 2 === 0 ? 1 : 0);
    }
    setFunc(SIZE - 8, 8, 1);

    const fmtCoords1 = [
      [8, 0], [8, 1], [8, 2], [8, 3], [8, 4], [8, 5], [8, 7], [8, 8],
      [7, 8], [5, 8], [4, 8], [3, 8], [2, 8], [1, 8], [0, 8],
    ];
    const fmtCoords2 = [
      [SIZE - 1, 8], [SIZE - 2, 8], [SIZE - 3, 8], [SIZE - 4, 8],
      [SIZE - 5, 8], [SIZE - 6, 8], [SIZE - 7, 8], [8, SIZE - 8],
      [8, SIZE - 7], [8, SIZE - 6], [8, SIZE - 5], [8, SIZE - 4],
      [8, SIZE - 3], [8, SIZE - 2], [8, SIZE - 1],
    ];
    for (const [r, c] of fmtCoords1.concat(fmtCoords2)) {
      isFunc[r][c] = 1;
    }

    const maskFns = [
      (r, c) => (r + c) % 2 === 0,
      (r) => r % 2 === 0,
      (_r, c) => c % 3 === 0,
      (r, c) => (r + c) % 3 === 0,
      (r, c) => (Math.floor(r / 2) + Math.floor(c / 3)) % 2 === 0,
      (r, c) => ((r * c) % 2) + ((r * c) % 3) === 0,
      (r, c) => (((r * c) % 2) + ((r * c) % 3)) % 2 === 0,
      (r, c) => (((r + c) % 2) + ((r * c) % 3)) % 2 === 0,
    ];

    function formatBch15(maskIdx) {
      const data5 = (0b01 << 3) | maskIdx; // EC Level L = 01
      let d = data5 << 10;
      const poly = 0x537;
      for (let shift = 4; shift >= 0; shift -= 1) {
        if ((d >> (shift + 10)) & 1) {
          d ^= poly << shift;
        }
      }
      return ((data5 << 10) | d) ^ 0x5412;
    }

    function scorePenalty(grid) {
      let score = 0;
      for (let r = 0; r < SIZE; r += 1) {
        let runRow = 1;
        let runCol = 1;
        for (let c = 1; c < SIZE; c += 1) {
          if (grid[r][c] === grid[r][c - 1]) {
            runRow += 1;
            if (runRow === 5) score += 3;
            else if (runRow > 5) score += 1;
          } else {
            runRow = 1;
          }
          if (grid[c][r] === grid[c - 1][r]) {
            runCol += 1;
            if (runCol === 5) score += 3;
            else if (runCol > 5) score += 1;
          } else {
            runCol = 1;
          }
        }
      }
      for (let r = 0; r < SIZE - 1; r += 1) {
        for (let c = 0; c < SIZE - 1; c += 1) {
          const sum = grid[r][c] + grid[r][c + 1] + grid[r + 1][c] + grid[r + 1][c + 1];
          if (sum === 0 || sum === 4) score += 3;
        }
      }
      return score;
    }

    let bestGrid = null;
    let bestScore = Infinity;

    for (let m = 0; m < 8; m += 1) {
      const g = baseGrid.map((row) => row.slice());
      const fn = maskFns[m];
      let bitIdx = 0;
      let upward = true;
      for (let col = SIZE - 1; col >= 1; col -= 2) {
        if (col === 6) col -= 1;
        for (let step = 0; step < SIZE; step += 1) {
          const r = upward ? SIZE - 1 - step : step;
          for (let dc = 0; dc < 2; dc += 1) {
            const c = col - dc;
            if (!isFunc[r][c]) {
              const bit = bitIdx < allBits.length ? allBits[bitIdx] : 0;
              bitIdx += 1;
              g[r][c] = bit ^ (fn(r, c) ? 1 : 0);
            }
          }
        }
        upward = !upward;
      }

      const fmt = formatBch15(m);
      for (let i = 0; i < 15; i += 1) {
        const bit = (fmt >> (14 - i)) & 1;
        const [r1, c1] = fmtCoords1[i];
        const [r2, c2] = fmtCoords2[i];
        g[r1][c1] = bit;
        g[r2][c2] = bit;
      }

      const pen = scorePenalty(g);
      if (pen < bestScore) {
        bestScore = pen;
        bestGrid = g;
      }
    }

    return bestGrid || baseGrid;
  }

  /* ------------------------------------------------------------------------
     VIP Pass Story PNG Studio (1080x1920 Quiet Luxury Obsidian & Gold Foil)
     ------------------------------------------------------------------------ */
  function roundRectPath(ctx, x, y, w, h, r) {
    const rad = Math.max(0, Math.min(r, w / 2, h / 2));
    ctx.beginPath();
    ctx.moveTo(x + rad, y);
    ctx.lineTo(x + w - rad, y);
    ctx.arcTo(x + w, y, x + w, y + rad, rad);
    ctx.lineTo(x + w, y + h - rad);
    ctx.arcTo(x + w, y + h, x + w - rad, y + h, rad);
    ctx.lineTo(x + rad, y + h);
    ctx.arcTo(x, y + h, x, y + h - rad, rad);
    ctx.lineTo(x, y + rad);
    ctx.arcTo(x, y, x + rad, y, rad);
    ctx.closePath();
  }

  function fitCanvasText(ctx, text, maxW, maxPx, minPx, weight, family, hardFloorPx) {
    let size = maxPx;
    const raw = String(text || "").trim() || "DTHub VIP Member";
    ctx.font = `${weight} ${size}px ${family}`;
    while (size > minPx && ctx.measureText(raw).width > maxW) {
      size -= 2;
      ctx.font = `${weight} ${size}px ${family}`;
    }
    const floorPx = Number.isFinite(hardFloorPx) ? Math.min(minPx, hardFloorPx) : minPx;
    while (size > floorPx && ctx.measureText(raw).width > maxW) {
      size -= 2;
      ctx.font = `${weight} ${size}px ${family}`;
    }
    let out = raw;
    if (ctx.measureText(out).width > maxW) {
      while (out.length > 2 && ctx.measureText(`${out}…`).width > maxW) {
        out = out.slice(0, -1);
      }
      out += "…";
    }
    return { text: out, font: `${weight} ${size}px ${family}`, size };
  }

  function drawCornerFlare(ctx, cx, cy, armLen, color) {
    ctx.save();
    const glow = ctx.createRadialGradient(cx, cy, 0, cx, cy, armLen * 1.15);
    glow.addColorStop(0, color);
    glow.addColorStop(0.35, "rgba(255, 245, 200, 0.25)");
    glow.addColorStop(1, "rgba(0, 0, 0, 0)");
    ctx.fillStyle = glow;
    ctx.beginPath();
    ctx.arc(cx, cy, armLen * 1.15, 0, Math.PI * 2);
    ctx.fill();

    ctx.fillStyle = color;
    ctx.beginPath();
    ctx.moveTo(cx, cy - armLen);
    ctx.quadraticCurveTo(cx + 3, cy - 3, cx + armLen, cy);
    ctx.quadraticCurveTo(cx + 3, cy + 3, cx, cy + armLen);
    ctx.quadraticCurveTo(cx - 3, cy + 3, cx - armLen, cy);
    ctx.quadraticCurveTo(cx - 3, cy - 3, cx, cy - armLen);
    ctx.closePath();
    ctx.fill();
    ctx.restore();
  }

  function resolveTierPaletteKey(tierName, accentHint) {
    const hint = String(accentHint || "").trim().toLowerCase();
    if (hint && TIER_FOIL_PALETTES[hint]) return hint;
    const low = String(tierName || "").toLowerCase();
    if (low.includes("sovereign") || low.includes("tối thượng")) return "sovereign";
    if (low.includes("diamond") || low.includes("kim cương")) return "diamond";
    if (low.includes("obsidian") || low.includes("hắc diện")) return "obsidian";
    if (low.includes("platinum") || low.includes("bạch kim")) return "platinum";
    if (low.includes("champagne")) return "champagne";
    if (low.includes("gold") || low.includes("vàng")) return "gold";
    if (low.includes("silver") || low.includes("bạc")) return "silver";
    if (low.includes("bronze") || low.includes("đồng")) return "bronze";
    if (low.includes("iron") || low.includes("sắt") || low.includes("stone")) return "iron";
    return "champagne";
  }

  function resolveVipPassSnapshot() {
    const now = new Date();
    const issuedDate = `${pad2(now.getDate())}/${pad2(now.getMonth() + 1)}/${now.getFullYear()}`;
    const nickInp = hasDocument() ? document.getElementById("vipPassNicknameInput") : null;
    const rawNickname = nickInp ? String(nickInp.value || "").trim() : "";

    let tierName = "Thành viên DTHub";
    let discountPct = 0;
    let maskedPhone = "••• •••• •••";
    let activePhone = state.activePhone || readSavedZaloPhone();
    let accentHint = "";
    let isMax = false;
    let statusLabel = "VERIFIED • ACTIVE";
    let tierOrdinal = "";

    if (els.isStandalonePage && state.activeCheck) {
      const ck = state.activeCheck;
      tierName = ck.currentTierName || tierName;
      discountPct = ck.currentDiscountPct || 0;
      maskedPhone = ck.maskedPhone || maskedPhone;
      accentHint = ck.accentTier || "";
      isMax = Boolean(ck.isMaxTier);
      if (ck.currentTierIndex > 0) {
        tierOrdinal = `MỐC ${pad2(ck.currentTierIndex)}`;
        const matched = state.tiers.find((t) => t.tier_index === ck.currentTierIndex);
        if (matched && !accentHint) accentHint = matched.accent_tier;
      }
      statusLabel = !ck.vipEnabled
        ? "PAUSED • PRESERVED"
        : isMax
        ? "MAX PRIVILEGE • VERIFIED"
        : discountPct > 0
        ? "ACTIVE • VERIFIED"
        : "MEMBER • VERIFIED";
    } else if (hasDocument() && document.getElementById("panel-vip")) {
      const homeCard = document.getElementById("homeVipPassCard");
      const homeTier = document.getElementById("homeVipPassTierName");
      const homeDisc = document.getElementById("homeVipPassDiscount");
      const homePhone = document.getElementById("homeVipPassPhone");
      const homeInput = document.getElementById("homeVipPhoneInput");
      const homeActiveCard = document.querySelector("#homeVipTierGrid .home-vip-tier-card.is-current-tier");

      if (homeTier && homeTier.textContent.trim()) {
        tierName = homeTier.textContent.trim();
      }
      if (homeDisc) {
        const parsedPct = parseInt(String(homeDisc.textContent || "").replace(/\D/g, ""), 10);
        if (Number.isFinite(parsedPct)) discountPct = parsedPct;
      }
      if (homePhone && homePhone.textContent.trim()) {
        maskedPhone = homePhone.textContent.trim();
      }
      if (homeInput && isValidVnPhone(normalizeVnPhone(homeInput.value))) {
        activePhone = normalizeVnPhone(homeInput.value);
      }
      if (homeActiveCard) {
        accentHint = homeActiveCard.dataset.accentTier || "";
        if (homeActiveCard.dataset.tierIndex) {
          tierOrdinal = `MỐC ${pad2(homeActiveCard.dataset.tierIndex)}`;
        }
      }
      const pState = homeCard ? homeCard.dataset.passState : "";
      isMax = pState === "max";
      statusLabel = isMax
        ? "MAX PRIVILEGE • VERIFIED"
        : discountPct > 0 || pState === "active"
        ? "ACTIVE • VERIFIED"
        : "MEMBER • VERIFIED";
    }

    if (isValidVnPhone(activePhone)) {
      maskedPhone = maskPhoneSafe(activePhone);
    } else if (maskedPhone && maskedPhone !== "••• •••• •••") {
      const maskedDigits = normalizeVnPhone(maskedPhone);
      if (isValidVnPhone(maskedDigits) && !/\*/.test(maskedPhone)) {
        maskedPhone = maskPhoneSafe(maskedDigits);
      }
    }

    const nickname =
      rawNickname ||
      (maskedPhone && maskedPhone !== "••• •••• •••"
        ? `VIP ${maskedPhone}`
        : "DTHub VIP Member");

    let originUrl = PUBLIC_SITE_URL;
    try {
      if (
        global.location &&
        /^https?:\/\//i.test(global.location.origin || "") &&
        !/localhost|127\.0\.0\.1/i.test(global.location.origin)
      ) {
        originUrl = global.location.origin.replace(/\/+$/, "");
      }
    } catch (_) {}

    const isPhoneToken = (rawToken) => isValidVnPhone(normalizeVnPhone(rawToken));
    let refCode = "";
    const affCached = activePhone ? state.affiliateCache.get(activePhone) : null;
    if (affCached && affCached.ref_code && !isPhoneToken(affCached.ref_code)) {
      refCode = String(affCached.ref_code).trim().toUpperCase();
    } else if (hasDocument()) {
      const affUrlInp = document.getElementById("affiliatePersonalUrl");
      const rawAffUrl = affUrlInp ? String(affUrlInp.value || "").trim() : "";
      const mRef = rawAffUrl.match(/[?&]ref=([A-Za-z0-9_-]+)/i);
      if (mRef && !isPhoneToken(mRef[1])) {
        refCode = mRef[1].toUpperCase();
      }
    }
    if (!refCode) {
      try {
        const storedRef = global.localStorage?.getItem("dth_affiliate_ref");
        if (storedRef && /^[A-Za-z0-9]{4,16}$/i.test(storedRef.trim()) && !isPhoneToken(storedRef)) {
          refCode = storedRef.trim().toUpperCase();
        }
      } catch (_) {}
    }

    const fallbackMaskedToken =
      isValidVnPhone(activePhone)
        ? maskPhoneSafe(activePhone)
        : (maskedPhone && maskedPhone !== "••• •••• •••" ? maskedPhone : "DTHVIP");
    const safeQrToken = refCode || "DTHVIP";

    let referralUrl = `${originUrl}/?ref=${encodeURIComponent(safeQrToken)}`;
    if (refCode && affCached && affCached.referral_url) {
      const cachedUrl = String(affCached.referral_url).trim();
      const rawParamMatch = cachedUrl.match(/[?&]ref=([^&#]+)/i);
      referralUrl = rawParamMatch && isPhoneToken(decodeURIComponent(rawParamMatch[1]))
        ? `${originUrl}/?ref=${encodeURIComponent(refCode)}`
        : cachedUrl;
    }

    const displayReferralUrl = refCode
      ? referralUrl
      : `${originUrl}/?ref=${fallbackMaskedToken}`;

    const paletteKey = resolveTierPaletteKey(tierName, accentHint);
    return {
      nickname: String(nickname || "DTHub VIP Member").toLocaleUpperCase("vi-VN"),
      tierName,
      tierOrdinal,
      discountPct: clamp(Math.round(discountPct), 0, 90),
      maskedPhone,
      activePhone,
      showPhone: Boolean(state.showPhone),
      statusLabel,
      issuedDate,
      referralUrl,
      displayReferralUrl,
      referralToken: safeQrToken,
      skinKey: COLLECTOR_CARD_SKINS[state.studioSkin] ? state.studioSkin : "obsidian",
      skin: COLLECTOR_CARD_SKINS[state.studioSkin] || COLLECTOR_CARD_SKINS.obsidian,
      paletteKey,
      palette: TIER_FOIL_PALETTES[paletteKey] || TIER_FOIL_PALETTES.champagne,
      isMax,
    };
  }

  function triggerStudioAffiliateSync(phone) {
    const clean = normalizeVnPhone(phone);
    if (!isValidVnPhone(clean) || state.affiliateCache.has(clean)) return;
    resolveAffiliateForPass(clean)
      .then((aff) => {
        if (aff && aff.ref_code) {
          renderStudioPreviewSafe();
        }
      })
      .catch(() => {});
  }

  async function resolveAffiliateForPass(phone) {
    const clean = normalizeVnPhone(phone);
    if (!isValidVnPhone(clean)) return null;
    if (state.affiliateCache.has(clean)) {
      return state.affiliateCache.get(clean);
    }
    if (state.affiliateInFlight.has(clean)) {
      return state.affiliateInFlight.get(clean);
    }
    if (typeof fetch !== "function") return null;

    const reqPromise = (async () => {
      let ctrl = null;
      let timer = null;
      try {
        const opts = {
          method: "POST",
          headers: { "Content-Type": "application/json", Accept: "application/json" },
          body: JSON.stringify({ zalo: clean }),
        };
        if (typeof AbortController === "function") {
          ctrl = new AbortController();
          opts.signal = ctrl.signal;
          timer = setTimeout(() => {
            try { ctrl.abort(); } catch (_) {}
          }, 2200);
        }
        const res = await fetch("/api/public/affiliate/my-link", opts);
        if (!res || !res.ok) return null;
        const data = await res.json().catch(() => null);
        if (data && data.ok && data.ref_code) {
          const cached = {
            ref_code: String(data.ref_code).trim().toUpperCase(),
            referral_url: String(data.referral_url || `${PUBLIC_SITE_URL}/?ref=${data.ref_code}`).trim(),
          };
          state.affiliateCache.set(clean, cached);
          return cached;
        }
      } catch (_) {
      } finally {
        if (timer !== null) clearTimeout(timer);
        state.affiliateInFlight.delete(clean);
      }
      return null;
    })();
    state.affiliateInFlight.set(clean, reqPromise);
    return reqPromise;
  }

  function drawVipPassStoryCanvas(canvasEl, snapshotOverride) {
    const canvas =
      typeof canvasEl === "string" && hasDocument()
        ? document.querySelector(canvasEl)
        : canvasEl;
    if (!canvas || typeof canvas.getContext !== "function") return false;
    if (canvas.width !== PASS_W) canvas.width = PASS_W;
    if (canvas.height !== PASS_H) canvas.height = PASS_H;
    const ctx = canvas.getContext("2d");
    if (!ctx) return false;

    ctx.imageSmoothingEnabled = true;
    ctx.imageSmoothingQuality = "high";

    const snap = snapshotOverride || resolveVipPassSnapshot();
    const pal = snap.palette || TIER_FOIL_PALETTES.champagne;
    const skin = snap.skin || COLLECTOR_CARD_SKINS.obsidian;
    const isIvory = skin.id === "ivory";

    ctx.save();

    // 1. Clean Architectural Story Canvas Backdrop
    const bgGrad = ctx.createLinearGradient(0, 0, PASS_W, PASS_H);
    bgGrad.addColorStop(0, skin.storyBg[0]);
    bgGrad.addColorStop(0.5, skin.storyBg[1]);
    bgGrad.addColorStop(1, skin.storyBg[2]);
    ctx.fillStyle = bgGrad;
    ctx.fillRect(0, 0, PASS_W, PASS_H);

    const bloomTop = ctx.createRadialGradient(220, 260, 20, 220, 260, 700);
    bloomTop.addColorStop(0, pal.glow || "rgba(216,185,121,0.22)");
    bloomTop.addColorStop(1, "rgba(0,0,0,0)");
    ctx.fillStyle = bloomTop;
    ctx.fillRect(0, 0, PASS_W, PASS_H);

    // 2. Unified Luxury Collector Card (920px wide, 56px corners)
    const cardW = 920;
    const cardH = 1560;
    const cardX = (PASS_W - cardW) / 2; // 80
    const cardY = (PASS_H - cardH) / 2; // 180
    const cardR = 56;

    ctx.save();
    ctx.shadowColor = isIvory ? "rgba(20, 17, 12, 0.24)" : "rgba(0, 0, 0, 0.68)";
    ctx.shadowBlur = 64;
    ctx.shadowOffsetY = 28;
    roundRectPath(ctx, cardX, cardY, cardW, cardH, cardR);
    const cardGrad = ctx.createLinearGradient(cardX, cardY, cardX + cardW, cardY + cardH);
    cardGrad.addColorStop(0, skin.cardBg[0]);
    cardGrad.addColorStop(0.48, skin.cardBg[1]);
    cardGrad.addColorStop(1, skin.cardBg[2]);
    ctx.fillStyle = cardGrad;
    ctx.fill();
    ctx.restore();

    // Clip interior for 35° metallic sheen, micro-brushed hairline texture & QR bar
    ctx.save();
    roundRectPath(ctx, cardX, cardY, cardW, cardH, cardR);
    ctx.clip();

    // 35° diagonal metallic sheen band
    ctx.save();
    ctx.translate(PASS_W / 2, PASS_H / 2);
    ctx.rotate((-35 * Math.PI) / 180);
    const bandGrad = ctx.createLinearGradient(0, -680, 0, 680);
    bandGrad.addColorStop(0, "rgba(255, 255, 255, 0)");
    bandGrad.addColorStop(0.32, skin.sheenTop);
    bandGrad.addColorStop(0.50, skin.sheenBot);
    bandGrad.addColorStop(0.68, "rgba(255, 255, 255, 0)");
    bandGrad.addColorStop(1, "rgba(255, 255, 255, 0)");
    ctx.fillStyle = bandGrad;
    ctx.fillRect(-1200, -900, 2400, 1800);
    ctx.restore();

    // Micro-brushed metallic horizontal hairlines
    ctx.fillStyle = skin.grain;
    for (let y = cardY; y < cardY + cardH; y += 4) {
      ctx.fillRect(cardX, y, cardW, 1);
    }

    // Separated Bottom QR Bar inside Card (cardY + cardH - 294 = 1446..1740)
    const qrBarH = 294;
    const qrBarY = cardY + cardH - qrBarH; // 1446
    ctx.fillStyle = skin.qrBarFill;
    ctx.fillRect(cardX, qrBarY, cardW, qrBarH);

    ctx.strokeStyle = skin.qrBarBorder;
    ctx.lineWidth = 1.5;
    ctx.beginPath();
    ctx.moveTo(cardX, qrBarY);
    ctx.lineTo(cardX + cardW, qrBarY);
    ctx.stroke();
    ctx.restore();

    // Double Metallic Border (Outer Foil Rim + Subtle Inset Bevel)
    roundRectPath(ctx, cardX, cardY, cardW, cardH, cardR);
    const borderGrad = ctx.createLinearGradient(cardX, cardY, cardX + cardW, cardY + cardH);
    borderGrad.addColorStop(0, isIvory ? "#C5A059" : pal.primary);
    borderGrad.addColorStop(0.35, isIvory ? "#A4813E" : pal.bright);
    borderGrad.addColorStop(0.7, isIvory ? "#8C6924" : "#A4813E");
    borderGrad.addColorStop(1, isIvory ? "#C5A059" : pal.bright);
    ctx.lineWidth = 3;
    ctx.strokeStyle = borderGrad;
    ctx.stroke();

    roundRectPath(ctx, cardX + 10, cardY + 10, cardW - 20, cardH - 20, cardR - 10);
    ctx.lineWidth = 1.2;
    ctx.strokeStyle = skin.innerRim;
    ctx.stroke();

    // 2 subtle corner specular star flares
    drawCornerFlare(ctx, cardX + 40, cardY + 40, 22, skin.glintInk);
    drawCornerFlare(ctx, cardX + cardW - 40, cardY + cardH - 40, 18, skin.glintInk);

    const innerLeft = cardX + 56; // 136
    const innerRight = cardX + cardW - 56; // 944
    const innerW = innerRight - innerLeft; // 808

    // 3. Top Row: Brand Logo ("D." + "DTHub.") & Active Status Pill
    roundRectPath(ctx, innerLeft, cardY + 54, 68, 68, 18);
    ctx.fillStyle = skin.logoBoxFill;
    ctx.fill();
    ctx.lineWidth = 1.5;
    ctx.strokeStyle = isIvory ? "rgba(164, 129, 62, 0.52)" : "rgba(216, 185, 121, 0.52)";
    ctx.stroke();

    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.fillStyle = skin.logoBoxText;
    ctx.font = `800 36px ${FONT_SANS}`;
    ctx.fillText("D", innerLeft + 29, cardY + 90);
    ctx.fillStyle = "#D8B979";
    ctx.beginPath();
    ctx.arc(innerLeft + 50, cardY + 101, 5.5, 0, Math.PI * 2);
    ctx.fill();

    ctx.textAlign = "left";
    ctx.fillStyle = skin.inkMain;
    ctx.font = `800 34px ${FONT_SANS}`;
    ctx.fillText("DTHub.", innerLeft + 86, cardY + 76);
    ctx.fillStyle = skin.inkLogoSub;
    ctx.font = `600 18px ${FONT_SANS}`;
    ctx.fillText("COLLECTOR PASS", innerLeft + 86, cardY + 108);

    // Emerald Status Pill: ACTIVE • VERIFIED
    const pillDisplayStatus =
      !snap.statusLabel || /ACTIVE/i.test(snap.statusLabel)
        ? "ACTIVE • VERIFIED"
        : snap.statusLabel;
    ctx.font = `700 20px ${FONT_SANS}`;
    const pillW = Math.min(340, ctx.measureText(pillDisplayStatus).width + 58);
    const pillX = innerRight - pillW;
    const pillY = cardY + 61;
    roundRectPath(ctx, pillX, pillY, pillW, 54, 27);
    ctx.fillStyle = skin.statusBg;
    ctx.fill();
    ctx.lineWidth = 1.5;
    ctx.strokeStyle = skin.statusBorder;
    ctx.stroke();

    ctx.fillStyle = skin.statusDot;
    ctx.beginPath();
    ctx.arc(pillX + 25, pillY + 27, 6, 0, Math.PI * 2);
    ctx.fill();
    ctx.textAlign = "left";
    ctx.fillStyle = skin.statusInk;
    ctx.fillText(pillDisplayStatus, pillX + 41, pillY + 28);

    // 4. Mid Section: Tier Emblem Pill, Cardholder Name & Masked Zalo
    const tierPillY = cardY + 162; // 342
    const tierPillH = 74;
    const tierPillLabel = snap.tierOrdinal
      ? `${snap.tierName.toLocaleUpperCase("vi-VN")}  •  ${snap.tierOrdinal}`
      : `${snap.tierName.toLocaleUpperCase("vi-VN")}  •  ${pal.label}`;
    const tierPillFit = fitCanvasText(ctx, tierPillLabel, innerW - 96, 26, 20, "800", FONT_SANS, 18);
    const tPillW = Math.min(innerW, Math.max(320, ctx.measureText(tierPillFit.text).width + 92));
    roundRectPath(ctx, innerLeft, tierPillY, tPillW, tierPillH, 37);
    ctx.fillStyle = isIvory ? "rgba(164, 129, 62, 0.14)" : (pal.badgeBg || "rgba(216, 185, 121, 0.18)");
    ctx.fill();
    ctx.lineWidth = 1.5;
    ctx.strokeStyle = isIvory ? "#A4813E" : pal.primary;
    ctx.stroke();

    const crestCx = innerLeft + 38;
    const crestCy = tierPillY + tierPillH / 2;
    ctx.fillStyle = isIvory ? "#8C6924" : pal.bright;
    ctx.beginPath();
    ctx.moveTo(crestCx, crestCy - 14);
    ctx.lineTo(crestCx + 14, crestCy);
    ctx.lineTo(crestCx, crestCy + 14);
    ctx.lineTo(crestCx - 14, crestCy);
    ctx.closePath();
    ctx.fill();

    ctx.textAlign = "left";
    ctx.fillStyle = isIvory ? "#5D4210" : pal.bright;
    ctx.font = tierPillFit.font;
    ctx.fillText(tierPillFit.text, innerLeft + 68, crestCy + 1);

    // Cardholder Name (52px–64px Bold Uppercase, shrinks gracefully so full name stays intact)
    const memberY = cardY + 292; // 472
    ctx.fillStyle = skin.inkSub;
    ctx.font = `700 20px ${FONT_SANS}`;
    ctx.fillText("CHỦ THẺ  •  CARDHOLDER", innerLeft, memberY);

    const nickFit = fitCanvasText(ctx, snap.nickname, innerW, 64, 52, "800", FONT_SANS, 30);
    ctx.fillStyle = skin.inkMain;
    ctx.font = nickFit.font;
    ctx.fillText(nickFit.text, innerLeft, memberY + 60);

    // ZALO Line (Respects showPhone toggle + Strict middle masking 089****660)
    const zaloText = snap.showPhone
      ? `ZALO: ${snap.maskedPhone}`
      : "ZALO: ĐÃ ẨN BẢO MẬT";
    const zaloFit = fitCanvasText(ctx, zaloText, innerW, 29, 22, "700", FONT_MONO, 20);
    ctx.fillStyle = skin.inkSub;
    ctx.font = zaloFit.font;
    ctx.fillText(zaloFit.text, innerLeft, memberY + 128);

    // 5. Recessed Glassmorphic Hero Discount Box (border-radius 36px)
    const vaultY = cardY + 488; // 668
    const vaultH = 472;
    roundRectPath(ctx, innerLeft, vaultY, innerW, vaultH, 36);
    const vaultGrad = ctx.createLinearGradient(innerLeft, vaultY, innerLeft, vaultY + vaultH);
    vaultGrad.addColorStop(0, skin.vaultBg[0]);
    vaultGrad.addColorStop(1, skin.vaultBg[1]);
    ctx.fillStyle = vaultGrad;
    ctx.fill();
    ctx.lineWidth = 1.6;
    ctx.strokeStyle = skin.vaultStroke;
    ctx.stroke();

    // Inner recessed top rim shadow
    roundRectPath(ctx, innerLeft + 3, vaultY + 3, innerW - 6, vaultH - 6, 33);
    ctx.lineWidth = 1;
    ctx.strokeStyle = isIvory ? "rgba(255, 255, 255, 0.85)" : "rgba(255, 255, 255, 0.06)";
    ctx.stroke();

    ctx.textAlign = "center";
    ctx.fillStyle = skin.vaultLabel;
    ctx.font = `700 24px ${FONT_SANS}`;
    ctx.fillText("CHIẾT KHẤU TRỰC TIẾP TRỌN ĐỜI", PASS_W / 2, vaultY + 76);

    const pctStr = `-${snap.discountPct}%`;
    const pctGrad = ctx.createLinearGradient(PASS_W / 2 - 190, vaultY + 140, PASS_W / 2 + 190, vaultY + 300);
    pctGrad.addColorStop(0, skin.pctStops[0]);
    pctGrad.addColorStop(0.5, skin.pctStops[1]);
    pctGrad.addColorStop(1, skin.pctStops[2]);
    ctx.fillStyle = pctGrad;
    ctx.font = `800 136px ${FONT_SANS}`;
    ctx.fillText(pctStr, PASS_W / 2, vaultY + 236);

    ctx.fillStyle = skin.inkSub;
    ctx.font = `500 24px ${FONT_SANS}`;
    ctx.fillText("Tự động trừ thẳng khi tạo mã VietQR & Giỏ hàng", PASS_W / 2, vaultY + 394);

    // 6. Two Equal Stat Tiles (28px Bold crisp values)
    const metaY = cardY + 1018; // 1198
    const metaH = 166;
    const colW = (innerW - 24) / 2;
    [
      { k: "NGÀY CẤP THẺ", v: snap.issuedDate },
      { k: "BẢO CHỨNG HỆ THỐNG", v: "XÁC THỰC 24/7" },
    ].forEach((item, idx) => {
      const bx = innerLeft + idx * (colW + 24);
      roundRectPath(ctx, bx, metaY, colW, metaH, 24);
      ctx.fillStyle = skin.tileFill;
      ctx.fill();
      ctx.lineWidth = 1.2;
      ctx.strokeStyle = skin.tileStroke;
      ctx.stroke();

      ctx.textAlign = "left";
      ctx.fillStyle = skin.inkSub;
      ctx.font = `700 20px ${FONT_SANS}`;
      ctx.fillText(item.k, bx + 28, metaY + 52);

      const metaValFit = fitCanvasText(ctx, item.v, colW - 56, 28, 22, "800", FONT_MONO, 20);
      ctx.fillStyle = skin.inkMain;
      ctx.font = metaValFit.font;
      ctx.fillText(metaValFit.text, bx + 28, metaY + 108);
    });

    // 7. QR Bar Matrix (156x156 vector QR inside generous pure-white quiet-zone tile)
    const qrMatrixSize = 156;
    const quietPad = 18;
    const qrTileSize = qrMatrixSize + quietPad * 2; // 192
    const qrX = innerLeft;
    const qrY = qrBarY + Math.round((qrBarH - qrTileSize) / 2);

    roundRectPath(ctx, qrX, qrY, qrTileSize, qrTileSize, 20);
    ctx.fillStyle = "#FFFFFF";
    ctx.fill();

    const qrMatrix = buildQrMatrix(snap.referralUrl);
    const n = qrMatrix.length;
    const cell = qrMatrixSize / n;
    const ox = qrX + quietPad;
    const oy = qrY + quietPad;

    ctx.fillStyle = "#111111";
    for (let r = 0; r < n; r += 1) {
      for (let c = 0; c < n; c += 1) {
        if (qrMatrix[r][c]) {
          ctx.fillRect(
            Math.floor(ox + c * cell),
            Math.floor(oy + r * cell),
            Math.ceil(cell),
            Math.ceil(cell)
          );
        }
      }
    }

    const qrTextX = qrX + qrTileSize + 32;
    const qrTextMaxW = innerRight - qrTextX;
    ctx.textAlign = "left";
    ctx.fillStyle = isIvory ? "#7A5B1F" : pal.bright;
    ctx.font = `700 21px ${FONT_SANS}`;
    ctx.fillText("MÃ QR GIỚI THIỆU CÁ NHÂN", qrTextX, qrBarY + 68);

    const refHeadline = fitCanvasText(
      ctx,
      "Quét để nhận ưu đãi thành viên VIP DTHub",
      qrTextMaxW,
      26,
      20,
      "700",
      FONT_SANS,
      18
    );
    ctx.fillStyle = skin.inkMain;
    ctx.font = refHeadline.font;
    ctx.fillText(refHeadline.text, qrTextX, qrBarY + 114);

    const urlDisplay = snap.displayReferralUrl || snap.referralUrl;
    const urlFit = fitCanvasText(ctx, urlDisplay, qrTextMaxW - 28, 22, 14, "700", FONT_MONO, 13);
    roundRectPath(ctx, qrTextX, qrBarY + 148, qrTextMaxW, 56, 14);
    ctx.fillStyle = skin.urlPillFill;
    ctx.fill();
    ctx.lineWidth = 1;
    ctx.strokeStyle = skin.urlPillStroke;
    ctx.stroke();
    ctx.fillStyle = skin.urlText;
    ctx.font = urlFit.font;
    ctx.fillText(urlFit.text, qrTextX + 14, qrBarY + 177);

    ctx.fillStyle = skin.inkSub;
    ctx.font = `500 20px ${FONT_SANS}`;
    ctx.fillText("Cộng gộp Voucher hoàn tiền • Tích lũy trọn đời", qrTextX, qrBarY + 236);

    ctx.restore();
    return true;
  }

  async function waitForStudioFontsReady() {
    try {
      if (hasDocument() && document.fonts && document.fonts.ready) {
        await document.fonts.ready;
      }
    } catch (_) {}
  }

  function renderStudioPreviewSafe() {
    if (!state.studioCanvas) return false;
    return drawVipPassStoryCanvas(state.studioCanvas);
  }

  function copyFallbackText(text) {
    try {
      if (global.navigator && global.navigator.clipboard && typeof global.navigator.clipboard.writeText === "function") {
        return global.navigator.clipboard.writeText(text).then(() => true).catch(() => false);
      }
    } catch (_) {}
    try {
      const ta = document.createElement("textarea");
      ta.value = text;
      ta.setAttribute("readonly", "");
      ta.style.cssText = "position:fixed;opacity:0;pointer-events:none;";
      document.body.appendChild(ta);
      ta.select();
      const ok = document.execCommand("copy");
      ta.remove();
      return Promise.resolve(Boolean(ok));
    } catch (_) {
      return Promise.resolve(false);
    }
  }

  function canvasToPngBlob(canvas) {
    return new Promise((resolve) => {
      if (!canvas || typeof canvas.toBlob !== "function") {
        resolve(null);
        return;
      }
      canvas.toBlob((blob) => resolve(blob || null), "image/png");
    });
  }

  async function downloadVipPassPng() {
    if (!hasDocument()) return false;
    const btn = document.getElementById("btnDownloadVipPass");
    const origHtml = btn ? btn.innerHTML : "";
    if (btn) {
      btn.disabled = true;
      btn.textContent = "Đang xuất ảnh PNG 2K...";
    }
    if (state.studioStatusEl) {
      state.studioStatusEl.textContent = "Đang đồng bộ font & xuất ảnh 2K (1080×1920 PNG)...";
    }

    try {
      await waitForStudioFontsReady();
      const snapInitial = resolveVipPassSnapshot();
      if (isValidVnPhone(snapInitial.activePhone)) {
        await resolveAffiliateForPass(snapInitial.activePhone);
      }

      const canvas = state.studioCanvas || document.createElement("canvas");
      drawVipPassStoryCanvas(canvas);

      const triggerDownload = (href) => {
        const a = document.createElement("a");
        a.href = href;
        a.download = "DTHub-VIP-Collector-Pass.png";
        a.rel = "noopener";
        document.body.appendChild(a);
        a.click();
        a.remove();
      };

      const blob = await canvasToPngBlob(canvas);
      if (blob && typeof URL !== "undefined" && typeof URL.createObjectURL === "function") {
        const objUrl = URL.createObjectURL(blob);
        triggerDownload(objUrl);
        setTimeout(() => {
          try { URL.revokeObjectURL(objUrl); } catch (_) {}
        }, 3000);
      } else if (typeof canvas.toDataURL === "function") {
        triggerDownload(canvas.toDataURL("image/png"));
      }

      if (state.studioStatusEl) {
        state.studioStatusEl.textContent = "Đã tải ảnh DTHub-VIP-Collector-Pass.png (1080×1920 2K).";
      }
      showLuxuryToast("Đã tải Thẻ VIP PNG 2K sắc nét!", "success");
      return true;
    } catch (_) {
      if (state.studioStatusEl) {
        state.studioStatusEl.textContent = "Không thể xuất ảnh lúc này. Vui lòng thử lại.";
      }
      showLuxuryToast("Không thể xuất ảnh Thẻ VIP lúc này.", "error");
      return false;
    } finally {
      if (btn) {
        btn.disabled = false;
        btn.innerHTML = origHtml || "Tải Ảnh PNG 2K";
      }
    }
  }

  async function shareVipPassStory() {
    if (!hasDocument()) return false;
    const btn = document.getElementById("btnShareVipPass");
    const origHtml = btn ? btn.innerHTML : "";
    if (btn) {
      btn.disabled = true;
      btn.textContent = "Đang chuẩn bị...";
    }

    try {
      await waitForStudioFontsReady();
      const snapInitial = resolveVipPassSnapshot();
      if (isValidVnPhone(snapInitial.activePhone)) {
        await resolveAffiliateForPass(snapInitial.activePhone);
      }
      const snap = resolveVipPassSnapshot();
      const canvas = state.studioCanvas || document.createElement("canvas");
      drawVipPassStoryCanvas(canvas);

      const nav = global.navigator;
      if (nav && typeof nav.share === "function") {
        const blob = await canvasToPngBlob(canvas);
        const sharePayload = {
          title: `Thẻ Đặc Quyền ${snap.tierName} • DTHub`,
          text: `Nhận ưu đãi -${snap.discountPct}% trọn đời tại DTHub qua link VIP cá nhân:`,
          url: snap.referralUrl,
        };
        if (blob && typeof File === "function") {
          const file = new File([blob], "DTHub-VIP-Collector-Pass.png", { type: "image/png" });
          if (typeof nav.canShare === "function" && nav.canShare({ files: [file] })) {
            sharePayload.files = [file];
          }
        }
        try {
          await nav.share(sharePayload);
          if (state.studioStatusEl) {
            state.studioStatusEl.textContent = "Đã mở chia sẻ Story & link giới thiệu VIP.";
          }
          showLuxuryToast("Đã chia sẻ Thẻ VIP thành công!", "success");
          return true;
        } catch (err) {
          if (err && err.name === "AbortError") {
            return false;
          }
        }
      }

      const copied = await copyFallbackText(snap.referralUrl);
      if (state.studioStatusEl) {
        state.studioStatusEl.textContent = copied
          ? `Đã sao chép link ref: ${snap.displayReferralUrl || snap.referralUrl}`
          : "Trình duyệt chưa hỗ trợ chia sẻ nhanh — hãy bấm Tải Ảnh PNG 2K.";
      }
      showLuxuryToast(
        copied ? "Đã sao chép link giới thiệu VIP vào bộ nhớ tạm!" : "Hãy bấm Tải Ảnh PNG 2K để đăng Story.",
        copied ? "success" : "info"
      );
      return copied;
    } finally {
      if (btn) {
        btn.disabled = false;
        btn.innerHTML = origHtml || "Chia Sẻ Story";
      }
    }
  }

  function ensureCanvasInContainer(node) {
    if (!node || !hasDocument()) return null;
    if (String(node.tagName || "").toUpperCase() === "CANVAS") {
      node.width = PASS_W;
      node.height = PASS_H;
      return node;
    }
    let inner = node.querySelector("canvas");
    if (!inner) {
      inner = document.createElement("canvas");
      inner.width = PASS_W;
      inner.height = PASS_H;
      inner.style.cssText =
        "width:100%;max-width:240px;height:auto;aspect-ratio:9/16;border-radius:16px;border:1px solid rgba(216,185,121,0.35);display:block;";
      node.appendChild(inner);
    }
    return inner;
  }

  function ensureVipPassStudioStyles() {
    if (!hasDocument() || els.isStandalonePage || document.getElementById("dthVipPassStudioInlineCss")) return;
    const styleEl = document.createElement("style");
    styleEl.id = "dthVipPassStudioInlineCss";
    styleEl.textContent =
      ".dth-vip-pass-studio{" +
        "background:var(--bg-surface,var(--vip-surface-2,#FFFFFF));" +
        "color:var(--text-primary,var(--vip-ink,#111111));" +
        "border:1px solid var(--border-subtle,var(--vip-border,rgba(17,17,17,0.12)));" +
        "border-radius:20px;padding:28px;box-sizing:border-box;" +
        "box-shadow:var(--shadow-bento,var(--vip-shadow-soft,0 8px 24px rgba(17,17,17,0.06)));" +
      "}" +
      ".vip-pass-studio-grid{display:grid;grid-template-columns:minmax(0,1fr) 340px;gap:28px;align-items:center;}" +
      ".vip-pass-studio-controls{display:flex;flex-direction:column;gap:14px;min-width:0;}" +
      ".vip-pass-studio-eyebrow{font-size:.72rem;font-weight:700;letter-spacing:.14em;text-transform:uppercase;color:var(--text-tint-gold,var(--vip-gold-ink,#7A5B1F));line-height:1.3;}" +
      ".vip-pass-studio-title{margin:0;font-size:clamp(1.3rem,2.5vw,1.7rem);font-weight:800;letter-spacing:-.025em;line-height:1.2;color:var(--text-primary,var(--vip-ink,#111111));}" +
      ".vip-pass-studio-desc{margin:0;font-size:.9rem;line-height:1.55;color:var(--text-secondary,var(--vip-ink-secondary,#5C5850));max-width:540px;}" +
      ".vip-pass-nick-wrap{width:100%;max-width:440px;}" +
      ".vip-pass-nick-label,.vip-pass-group-label{display:block;font-size:.82rem;font-weight:600;margin-bottom:6px;color:var(--text-primary,var(--vip-ink,#111111));}" +
      ".vip-pass-nick-input-wrap{position:relative;display:flex;align-items:center;width:100%;}" +
      ".vip-pass-nick-input{width:100%;min-height:44px;padding:10px 76px 10px 14px;border-radius:12px;border:1px solid var(--border-strong,var(--vip-border-strong,rgba(17,17,17,0.18)));background:var(--bg-card,var(--bg-surface-2,var(--vip-surface-1,#F3F1EC)));color:var(--text-primary,var(--vip-ink,#111111));font-size:max(16px,.95rem);box-sizing:border-box;outline:none;}" +
      ".vip-pass-nick-clear{position:absolute;right:8px;top:50%;transform:translateY(-50%);display:inline-flex;align-items:center;justify-content:center;min-height:28px;padding:0 9px;border-radius:8px;border:1px solid var(--border-subtle,rgba(17,17,17,0.12));background:var(--bg-surface,#FFFFFF);color:var(--text-secondary,#5C5850);font-size:.74rem;font-weight:700;cursor:pointer;white-space:nowrap;}" +
      ".vip-pass-nick-clear[hidden]{display:none!important;}" +
      ".vip-pass-skin-group{display:flex;flex-direction:column;}" +
      ".vip-pass-skin-list{display:flex;flex-wrap:wrap;gap:8px;}" +
      ".vip-skin-btn{display:inline-flex;align-items:center;gap:8px;min-height:40px;padding:6px 13px;border-radius:999px;border:1px solid var(--border-subtle,rgba(17,17,17,0.12));background:var(--bg-card,var(--bg-surface-2,#F3F1EC));color:var(--text-primary,#111111);font-size:.81rem;font-weight:600;cursor:pointer;white-space:nowrap;}" +
      ".vip-skin-btn.is-active{border-color:#A4813E;background:rgba(197,160,89,0.14);color:var(--text-tint-gold,#7A5B1F);font-weight:700;box-shadow:0 0 0 1px #A4813E;}" +
      ".vip-skin-swatch{width:14px;height:14px;border-radius:50%;flex-shrink:0;border:1px solid rgba(128,128,128,.35);}" +
      ".vip-skin-swatch.is-obsidian{background:linear-gradient(135deg,#111318 0%,#D8B979 100%);}" +
      ".vip-skin-swatch.is-ivory{background:linear-gradient(135deg,#FAF7EF 0%,#D9CDB3 100%);}" +
      ".vip-skin-swatch.is-champagne{background:linear-gradient(135deg,#3D2E18 0%,#E7C986 100%);}" +
      ".vip-pass-phone-toggle{display:inline-flex;align-items:center;gap:10px;align-self:flex-start;min-height:36px;padding:4px 2px;font-size:.84rem;font-weight:600;color:var(--text-primary,#111111);cursor:pointer;user-select:none;}" +
      ".vip-pass-toggle-input{position:absolute;opacity:0;width:1px;height:1px;pointer-events:none;}" +
      ".vip-pass-switch-ui{position:relative;width:42px;height:24px;border-radius:999px;background:var(--border-strong,rgba(17,17,17,0.22));flex-shrink:0;transition:background-color .16s ease;}" +
      ".vip-pass-switch-ui::after{content:'';position:absolute;top:3px;left:3px;width:18px;height:18px;border-radius:50%;background:#FFFFFF;box-shadow:0 1px 3px rgba(0,0,0,.28);transition:transform .16s ease;}" +
      ".vip-pass-toggle-input:checked+.vip-pass-switch-ui{background:#C5A059;}" +
      ".vip-pass-toggle-input:checked+.vip-pass-switch-ui::after{transform:translateX(18px);}" +
      ".vip-pass-studio-actions{display:flex;flex-wrap:wrap;align-items:center;gap:10px;}" +
      ".vip-pass-download-btn,.vip-pass-share-btn{display:inline-flex;align-items:center;justify-content:center;gap:8px;min-height:46px;padding:0 20px;border-radius:12px;font-weight:700;font-size:.9rem;white-space:nowrap;cursor:pointer;}" +
      ".vip-pass-download-btn{border:1px solid var(--vip-btn-bg,var(--primary-bg,#111111));background:var(--vip-btn-bg,var(--primary-bg,#111111));color:var(--vip-btn-ink,var(--on-primary,#FAF9F6));}" +
      ".vip-pass-share-btn{border:1px solid var(--border-strong,rgba(17,17,17,0.18));background:var(--bg-card,var(--bg-surface-2,#F3F1EC));color:var(--text-primary,#111111);}" +
      ".vip-pass-preview-wrap{display:flex;flex-direction:column;align-items:center;justify-content:center;gap:10px;width:100%;}" +
      ".vip-pass-stage{display:flex;align-items:center;justify-content:center;width:100%;max-width:320px;margin:0 auto;padding:8px;border-radius:24px;background:var(--bg-card,var(--bg-surface-2,#F3F1EC));border:1px solid var(--border-subtle,rgba(17,17,17,0.1));box-shadow:0 24px 48px -16px rgba(15,17,23,.24),0 4px 14px rgba(15,17,23,.08);}" +
      "#vipPassPreviewCanvas{width:100%;max-width:320px;height:auto;aspect-ratio:9/16;border-radius:18px;display:block;margin:0 auto;background:#0B0C10;}" +
      ".vip-pass-preview-status{font-size:.78rem;line-height:1.4;text-align:center;color:var(--text-secondary,var(--vip-ink-secondary,#5C5850));min-height:18px;}" +
      "@media (max-width:860px){" +
        ".dth-vip-pass-studio{padding:20px 16px;}" +
        ".vip-pass-studio-grid{grid-template-columns:minmax(0,1fr);gap:22px;justify-items:center;}" +
        ".vip-pass-studio-controls,.vip-pass-nick-wrap,.vip-pass-studio-actions{width:100%;max-width:100%;}" +
        ".vip-pass-download-btn,.vip-pass-share-btn{flex:1 1 160px;}" +
        ".vip-pass-preview-wrap{max-width:320px;margin:0 auto;}" +
      "}";
    (document.head || document.documentElement).appendChild(styleEl);
  }

  function mountOrBindVipPassStudio() {
    if (!hasDocument()) return null;
    ensureVipPassStudioStyles();

    let studio = document.querySelector(".dth-vip-pass-studio");
    if (!studio) {
      const panelVip = document.getElementById("panel-vip");
      const vipMain = document.getElementById("vipMain");

      if (!panelVip && !vipMain) return null;

      studio = document.createElement("section");
      studio.id = "vipPassStoryStudio";
      studio.className = "dth-vip-pass-studio";
      studio.setAttribute("aria-label", "Tạo và tải Thẻ VIP Chia Sẻ Story");
      studio.innerHTML =
        '<div class="vip-pass-studio-grid">' +
          '<div class="vip-pass-studio-controls">' +
            '<div class="vip-pass-studio-eyebrow">XUẤT THẺ ĐẶC QUYỀN CÁ NHÂN</div>' +
            '<h3 class="vip-pass-studio-title">Tạo &amp; Tải Thẻ VIP Chia Sẻ Story</h3>' +
            '<p class="vip-pass-studio-desc">Thiết kế thẻ kim loại <strong>Collector Card</strong> độ nét 2K (1080×1920) đồng bộ hạng đặc quyền, mức chiết khấu và mã QR giới thiệu ẩn danh.</p>' +
            '<div class="vip-pass-nick-wrap">' +
              '<label for="vipPassNicknameInput" class="vip-pass-nick-label">Tên / Biệt danh in trên thẻ</label>' +
              '<div class="vip-pass-nick-input-wrap">' +
                '<input type="text" id="vipPassNicknameInput" class="vip-pass-nick-input" maxlength="32" placeholder="VD: Minh Khôi, Chủ Kênh DTH..." autocomplete="off">' +
                '<button type="button" id="vipPassNickClearBtn" class="vip-pass-nick-clear" aria-label="Xóa tên hiển thị" hidden>× Xóa</button>' +
              "</div>" +
            "</div>" +
            '<div class="vip-pass-skin-group">' +
              '<span class="vip-pass-group-label">Skin Thẻ</span>' +
              '<div id="vipPassSkinPicker" class="vip-pass-skin-list" role="group" aria-label="Chọn giao diện Skin Thẻ VIP">' +
                '<button type="button" class="vip-skin-btn is-active" data-pass-skin="obsidian" aria-pressed="true"><span class="vip-skin-swatch is-obsidian" aria-hidden="true"></span><span>Obsidian Gold</span></button>' +
                '<button type="button" class="vip-skin-btn" data-pass-skin="ivory" aria-pressed="false"><span class="vip-skin-swatch is-ivory" aria-hidden="true"></span><span>Ivory Pearl</span></button>' +
                '<button type="button" class="vip-skin-btn" data-pass-skin="champagne" aria-pressed="false"><span class="vip-skin-swatch is-champagne" aria-hidden="true"></span><span>Champagne Royal</span></button>' +
              "</div>" +
            "</div>" +
            '<label class="vip-pass-phone-toggle" for="vipPassShowPhoneToggle">' +
              '<input type="checkbox" id="vipPassShowPhoneToggle" class="vip-pass-toggle-input" checked>' +
              '<span class="vip-pass-switch-ui" aria-hidden="true"></span>' +
              '<span class="vip-pass-toggle-text">Ẩn/Hiện SĐT xác thực</span>' +
            "</label>" +
            '<div class="vip-pass-studio-actions">' +
              '<button type="button" id="btnDownloadVipPass" class="vip-pass-download-btn">Tải Ảnh PNG 2K</button>' +
              '<button type="button" id="btnShareVipPass" class="vip-pass-share-btn">Chia Sẻ Story</button>' +
            "</div>" +
          "</div>" +
          '<div class="vip-pass-preview-wrap">' +
            '<div class="vip-pass-stage">' +
              '<canvas id="vipPassPreviewCanvas" width="1080" height="1920" aria-label="Xem trước thẻ DTHub Private Privilege Collector Card"></canvas>' +
            "</div>" +
            '<span id="vipPassStudioStatus" class="vip-pass-preview-status" role="status" aria-live="polite" data-vip-pass-status="1">Sẵn sàng xuất ảnh 2K (1080×1920 PNG)</span>' +
          "</div>" +
        "</div>";

      if (panelVip) {
        const tierGridBlock =
          document.getElementById("homeVipTierGrid")?.closest(".home-vip-block") ||
          document.getElementById("homeVipSimSection");
        if (tierGridBlock) {
          tierGridBlock.insertAdjacentElement("afterend", studio);
        } else {
          panelVip.appendChild(studio);
        }
        studio.style.marginTop = "24px";
      } else if (vipMain) {
        const container = vipMain.querySelector(".vip-container") || vipMain;
        const matrixSec = document.getElementById("vipTierMatrixSection");
        if (matrixSec) {
          matrixSec.insertAdjacentElement("afterend", studio);
        } else {
          container.appendChild(studio);
        }
        studio.style.marginTop = "40px";
      }
    }

    let nickInp = document.getElementById("vipPassNicknameInput");
    if (!nickInp) {
      nickInp = document.createElement("input");
      nickInp.type = "text";
      nickInp.id = "vipPassNicknameInput";
      nickInp.maxLength = 32;
      nickInp.placeholder = "Nhập biệt danh hiển thị trên thẻ...";
      nickInp.style.fontSize = "16px";
      studio.appendChild(nickInp);
    }

    let dlBtn = document.getElementById("btnDownloadVipPass");
    if (!dlBtn) {
      dlBtn = document.createElement("button");
      dlBtn.type = "button";
      dlBtn.id = "btnDownloadVipPass";
      dlBtn.textContent = "📸 Tải Thẻ VIP Chia Sẻ Story";
      studio.appendChild(dlBtn);
    }

    let previewNode =
      document.getElementById("vipPassPreviewCanvas") ||
      studio.querySelector("[data-vip-pass-canvas]") ||
      studio.querySelector("canvas");
    if (!previewNode) {
      previewNode = document.createElement("canvas");
      previewNode.id = "vipPassPreviewCanvas";
      previewNode.width = PASS_W;
      previewNode.height = PASS_H;
      previewNode.style.cssText =
        "width:100%;max-width:220px;height:auto;aspect-ratio:9/16;border-radius:16px;border:1px solid rgba(216,185,121,0.36);display:block;";
      studio.appendChild(previewNode);
    }
    state.studioCanvas = ensureCanvasInContainer(previewNode);
    state.studioStatusEl =
      document.getElementById("vipPassStudioStatus") ||
      studio.querySelector("[data-vip-pass-status]") ||
      null;

    const nickClearBtn = document.getElementById("vipPassNickClearBtn");
    const syncNickClearBtn = () => {
      if (nickClearBtn && nickInp) {
        nickClearBtn.hidden = String(nickInp.value || "").length === 0;
      }
    };
    syncNickClearBtn();

    if (!state.studioBound) {
      state.studioBound = true;
      nickInp.addEventListener("input", () => {
        syncNickClearBtn();
        renderStudioPreviewSafe();
      });
      if (nickClearBtn) {
        nickClearBtn.addEventListener("click", () => {
          nickInp.value = "";
          syncNickClearBtn();
          renderStudioPreviewSafe();
          nickInp.focus();
        });
      }

      const skinPicker = document.getElementById("vipPassSkinPicker");
      if (skinPicker) {
        skinPicker.addEventListener("click", (ev) => {
          const btn = ev.target?.closest?.("[data-pass-skin]");
          if (!btn) return;
          const nextSkin = String(btn.dataset.passSkin || "").trim().toLowerCase();
          if (!COLLECTOR_CARD_SKINS[nextSkin]) return;
          state.studioSkin = nextSkin;
          skinPicker.querySelectorAll("[data-pass-skin]").forEach((el) => {
            const isSel = el.dataset.passSkin === nextSkin;
            el.classList.toggle("is-active", isSel);
            el.setAttribute("aria-pressed", isSel ? "true" : "false");
          });
          renderStudioPreviewSafe();
        });
      }

      const phoneToggle = document.getElementById("vipPassShowPhoneToggle");
      if (phoneToggle) {
        state.showPhone = Boolean(phoneToggle.checked);
        phoneToggle.addEventListener("change", () => {
          state.showPhone = Boolean(phoneToggle.checked);
          renderStudioPreviewSafe();
        });
      }

      dlBtn.addEventListener("click", () => {
        downloadVipPassPng();
      });

      const shareBtn = document.getElementById("btnShareVipPass");
      if (shareBtn) {
        shareBtn.addEventListener("click", () => {
          shareVipPassStory();
        });
      }

      const homeCard = document.getElementById("homeVipPassCard");
      if (homeCard && typeof MutationObserver === "function") {
        new MutationObserver(() => {
          renderStudioPreviewSafe();
          const curSnap = resolveVipPassSnapshot();
          if (isValidVnPhone(curSnap.activePhone)) {
            triggerStudioAffiliateSync(curSnap.activePhone);
          }
        }).observe(homeCard, {
          childList: true,
          subtree: true,
          characterData: true,
          attributes: true,
          attributeFilter: ["data-pass-state"],
        });
      }

      document.addEventListener("click", (ev) => {
        if (ev.target?.closest?.("#tab-vip, [data-open-vip-tab]")) {
          setTimeout(renderStudioPreviewSafe, 80);
        }
        if (ev.target?.closest?.("#panel-vip .home-vip-sim-preset")) {
          setTimeout(() => {
            if (global.DTHCurrency && global.DTHCurrency.getCurrency() === "USD") {
              syncHomeVipCurrencyFallback();
            }
          }, 0);
        }
      });

      const homeSlider = document.getElementById("homeVipSimSlider");
      if (homeSlider) {
        const resyncSlider = () => {
          setTimeout(() => {
            if (global.DTHCurrency && global.DTHCurrency.getCurrency() === "USD") {
              syncHomeVipCurrencyFallback();
            }
          }, 0);
        };
        homeSlider.addEventListener("input", resyncSlider);
        homeSlider.addEventListener("change", resyncSlider);
      }
    }

    renderStudioPreviewSafe();
    waitForStudioFontsReady().then(() => {
      renderStudioPreviewSafe();
    });
    const initialSnap = resolveVipPassSnapshot();
    if (isValidVnPhone(initialSnap.activePhone)) {
      triggerStudioAffiliateSync(initialSnap.activePhone);
    }
    return studio;
  }

  /* ------------------------------------------------------------------------
     Theme-Color Meta Sync & Safe Fallback Toggle
     ------------------------------------------------------------------------ */
  function syncLuxuryThemeColor(mode) {
    if (!hasDocument()) return;
    const isDark = mode === "dark";
    const meta = document.querySelector('meta[name="theme-color"]');
    if (meta) {
      meta.setAttribute("content", isDark ? "#0F1117" : "#FAF9F6");
    }
  }

  function bindThemeSync() {
    if (!hasDocument()) return;
    const initialMode =
      document.documentElement.dataset.theme === "dark" ||
      document.documentElement.classList.contains("dark")
        ? "dark"
        : "light";
    syncLuxuryThemeColor(initialMode);

    global.addEventListener("dth:themechange", (ev) => {
      const next = ev && ev.detail && ev.detail.theme === "dark" ? "dark" : "light";
      syncLuxuryThemeColor(next);
    });

    global.addEventListener("storage", (ev) => {
      if (ev.key === "dth_theme") {
        syncLuxuryThemeColor(ev.newValue === "dark" ? "dark" : "light");
      }
    });

    // Safe fallback only if static/js/theme.js did not load
    const btn = document.getElementById("btnThemeToggle");
    if (btn) {
      btn.addEventListener("click", () => {
        if (global.DTHTheme && typeof global.DTHTheme.toggleTheme === "function") {
          return;
        }
        const root = document.documentElement;
        const next = root.dataset.theme === "dark" ? "light" : "dark";
        const isDark = next === "dark";
        root.dataset.theme = next;
        root.classList.toggle("dark", isDark);
        root.style.colorScheme = next;
        if (document.body) document.body.classList.toggle("dark-mode", isDark);
        try {
          global.localStorage?.setItem("dth_theme", next);
        } catch (_) {}
        syncLuxuryThemeColor(next);
      });
    }
  }

  /* ------------------------------------------------------------------------
     Event Bindings & Boot
     ------------------------------------------------------------------------ */
  function bindEvents() {
    if (els.form) {
      els.form.addEventListener("submit", (ev) => {
        ev.preventDefault();
        checkVipByPhone(els.phoneInput ? els.phoneInput.value : "", {
          forceFresh: false,
          focusOnError: true,
        });
      });
    }

    if (els.phoneInput) {
      els.phoneInput.addEventListener("input", () => {
        els.phoneInput.setAttribute("aria-invalid", "false");
        syncClearButtonVisibility();
      });
    }

    const handleVipPhoneClear = () => {
      if (els.phoneInput) {
        els.phoneInput.value = "";
        els.phoneInput.setAttribute("aria-invalid", "false");
        els.phoneInput.focus();
      }
      state.activePhone = "";
      state.activeCheck = null;
      syncClearButtonVisibility();
      setLookupFeedback("", "");
      renderIdlePass();
      renderTierMatrix();
      renderSimulatorList();
      renderStudioPreviewSafe();
    };

    const handleVipPhonePaste = () => {
      if (!els.phoneInput) return;
      const applyPasted = (rawText) => {
        const trimmed = String(rawText || "").trim();
        if (!trimmed) {
          showLuxuryToast("Bộ nhớ tạm đang trống, vui lòng tự dán SĐT Zalo.", "info");
          els.phoneInput.focus();
          return;
        }
        const digits = normalizeVnPhone(trimmed);
        const finalVal = (digits || trimmed).slice(0, 14);
        els.phoneInput.value = finalVal;
        els.phoneInput.setAttribute("aria-invalid", "false");
        els.phoneInput.dispatchEvent(new Event("input", { bubbles: true }));
        els.phoneInput.dispatchEvent(new Event("change", { bubbles: true }));
        syncClearButtonVisibility();
        showLuxuryToast("Đã dán SĐT Zalo từ bộ nhớ tạm!", "success");
        if (isValidVnPhone(digits)) {
          checkVipByPhone(digits, { forceFresh: false, focusOnError: false });
        } else {
          els.phoneInput.focus();
        }
      };

      if (
        global.navigator &&
        global.navigator.clipboard &&
        typeof global.navigator.clipboard.readText === "function"
      ) {
        global.navigator.clipboard
          .readText()
          .then(applyPasted)
          .catch(() => {
            els.phoneInput.focus();
            showLuxuryToast(
              "Trình duyệt đang chặn đọc Clipboard tự động — hãy nhấn giữ ô nhập để Dán.",
              "info"
            );
          });
      } else {
        els.phoneInput.focus();
        showLuxuryToast("Hãy nhấn giữ ô nhập và chọn Dán (Paste).", "info");
      }
    };

    if (els.form) {
      els.form.addEventListener("click", (ev) => {
        const pasteBtn = ev.target?.closest?.(
          '[data-paste-target="vipPhoneInput"], [data-action="paste"][data-target="vipPhoneInput"], #vipPhonePasteBtn'
        );
        if (pasteBtn) {
          ev.preventDefault();
          handleVipPhonePaste();
          return;
        }
        const clearBtn = ev.target?.closest?.(
          '[data-clear-target="vipPhoneInput"], [data-action="clear"][data-target="vipPhoneInput"], #vipPhoneClearBtn'
        );
        if (clearBtn) {
          ev.preventDefault();
          handleVipPhoneClear();
        }
      });
    } else {
      if (els.pasteBtn) {
        els.pasteBtn.addEventListener("click", (ev) => {
          ev.preventDefault();
          handleVipPhonePaste();
        });
      }
      if (els.clearBtn) {
        els.clearBtn.addEventListener("click", (ev) => {
          ev.preventDefault();
          handleVipPhoneClear();
        });
      }
    }

    if (els.passRefreshBtn) {
      els.passRefreshBtn.addEventListener("click", () => {
        if (state.activePhone) {
          checkVipByPhone(state.activePhone, { forceFresh: true });
        }
      });
    }

    if (els.simRange) {
      const handleSlider = () => {
        const raw = parseInt(els.simRange.value, 10) || SIM_MIN;
        const snapped = clamp(Math.round(raw / SIM_STEP) * SIM_STEP, SIM_MIN, SIM_MAX);
        state.simAmount = snapped;
        renderSimulatorList();
      };
      els.simRange.addEventListener("input", handleSlider);
      els.simRange.addEventListener("change", handleSlider);
    }

    els.presetBtns.forEach((btn) => {
      btn.addEventListener("click", () => {
        const presetVal = clamp(
          parseInt(btn.dataset.simPreset, 10) || 500000,
          SIM_MIN,
          SIM_MAX
        );
        state.simAmount = presetVal;
        if (els.simRange) els.simRange.value = String(presetVal);
        renderSimulatorList();
      });
    });
  }

  function bindCurrencyEvents() {
    if (state.currencyBound || typeof global.addEventListener !== "function") return;
    state.currencyBound = true;
    global.addEventListener("dth:currency-changed", () => {
      setTimeout(refreshAllMonetaryViews, 0);
    });
  }

  function boot() {
    if (!hasDocument()) return;
    ensureCurrencyBridge();
    bindCurrencyEvents();
    cacheDom();

    if (els.isStandalonePage) {
      loadBootstrapTiers();
      renderGlobalProgramMeta();
      updateSliderVisual();
      bindThemeSync();
      bindEvents();

      // Auto-prefill saved Zalo phone from DTHub localStorage & auto-check if valid
      const savedPhone = readSavedZaloPhone();
      if (savedPhone && els.phoneInput) {
        els.phoneInput.value = savedPhone;
        syncClearButtonVisibility();
        checkVipByPhone(savedPhone, { forceFresh: false, silent: false });
      } else {
        syncClearButtonVisibility();
        renderIdlePass();
        renderTierMatrix();
        renderSimulatorList();
      }

      // Live sync tiers in background from /api/public/vip-tiers
      syncLiveVipTiers();
    }

    if (
      els.isStandalonePage ||
      document.getElementById("panel-vip") ||
      document.querySelector(".dth-vip-pass-studio") ||
      document.getElementById("btnDownloadVipPass")
    ) {
      mountOrBindVipPassStudio();
      syncHomeVipCurrencyFallback();
    }
  }

  if (hasDocument()) {
    if (document.readyState === "loading") {
      document.addEventListener("DOMContentLoaded", boot, { once: true });
    } else {
      boot();
    }
  }

  global.DTHVipPrivileges = {
    normalizeVnPhone,
    isValidVnPhone,
    formatVnd,
    formatMoney,
    computeDiscountedAmount,
    buildQrMatrix,
    renderVipPassCanvas: drawVipPassStoryCanvas,
    downloadVipPassPng,
    mountVipPassStudio: mountOrBindVipPassStudio,
  };
})(typeof window !== "undefined" ? window : (typeof globalThis !== "undefined" ? globalThis : this));
