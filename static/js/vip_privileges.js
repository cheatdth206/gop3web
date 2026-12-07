(() => {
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

  const state = {
    vipEnabled: true,
    maxDiscountPct: 0,
    tiers: [],
    activePhone: "",
    activeCheck: null,
    simAmount: 500000,
    inFlight: new Map(),
  };

  /* ------------------------------------------------------------------------
     Helpers
     ------------------------------------------------------------------------ */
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
      progressPct,
      isMaxTier,
      currentTierIndex,
      nextTierIndex,
    };
  }

  /* ------------------------------------------------------------------------
     Storage: Zalo Phone Prefill & 5-Minute sessionStorage Cache
     ------------------------------------------------------------------------ */
  function readSavedZaloPhone() {
    try {
      const params = new URLSearchParams(window.location.search || "");
      const fromUrl = normalizeVnPhone(params.get("phone") || "");
      if (isValidVnPhone(fromUrl)) return fromUrl;
    } catch (_) {}

    try {
      for (let i = 0; i < SAVED_ZALO_KEYS.length; i += 1) {
        const raw = localStorage.getItem(SAVED_ZALO_KEYS[i]);
        const norm = normalizeVnPhone(raw);
        if (isValidVnPhone(norm)) return norm;
      }
      const smartRaw = localStorage.getItem("dth_smart_memory_v1");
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
      localStorage.setItem("dth_last_zalo", phone);
    } catch (_) {}
  }

  function readCachedCheck(phone) {
    try {
      const key = `${CHECK_CACHE_PREFIX}${phone}`;
      const raw = sessionStorage.getItem(key);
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
      sessionStorage.removeItem(key);
    } catch (_) {}
    return null;
  }

  function writeCachedCheck(phone, data) {
    try {
      const key = `${CHECK_CACHE_PREFIX}${phone}`;
      sessionStorage.setItem(key, JSON.stringify({ ts: Date.now(), data }));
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
    els.disabledNotice = document.getElementById("vipDisabledNotice");
    els.form = document.getElementById("vipCheckForm");
    els.phoneInput = document.getElementById("vipPhoneInput");
    els.clearBtn = document.getElementById("vipPhoneClearBtn");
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
    els.presetBtns = Array.from(document.querySelectorAll("[data-sim-preset]"));
    els.maxPctNodes = Array.from(document.querySelectorAll(".js-vip-max-pct"));
  }

  /* ------------------------------------------------------------------------
     Renderers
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
    els.clearBtn.hidden = els.phoneInput.value.trim().length === 0;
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
        ? `Mốc khởi đầu: ${firstTier.name} (-${firstTier.discount_pct}%) từ ${formatVnd(firstTier.min_spent)}`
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
          els.passNextText.textContent = `Cần thêm ${formatVnd(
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
    threshVal.textContent = formatVnd(tier.min_spent);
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
        statusNote.textContent = `Cần thêm ${formatVnd(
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
      els.simAmountOutput.textContent = formatVnd(state.simAmount);
    }
    els.presetBtns.forEach((btn) => {
      const val = parseInt(btn.dataset.simPreset, 10) || 0;
      const active = val === state.simAmount;
      btn.classList.toggle("is-active", active);
      btn.setAttribute("aria-pressed", String(active));
    });
  }

  function renderSimulatorHighlight(matchInfo) {
    if (!els.simHighlightText) return;
    const amount = state.simAmount;
    if (state.activeCheck && state.activeCheck.currentDiscountPct > 0) {
      const { saved, payable } = computeDiscountedAmount(
        amount,
        state.activeCheck.currentDiscountPct
      );
      els.simHighlightText.textContent = `Với hạng ${
        state.activeCheck.currentTierName
      } (-${state.activeCheck.currentDiscountPct}%), đơn ${formatVnd(
        amount
      )} tiết kiệm ngay ${formatVnd(saved)} — chỉ thanh toán ${formatVnd(payable)}.`;
      return;
    }
    if (state.maxDiscountPct > 0) {
      const { saved, payable } = computeDiscountedAmount(
        amount,
        state.maxDiscountPct
      );
      els.simHighlightText.textContent = `Với đơn ${formatVnd(
        amount
      )}, hạng cao nhất (-${state.maxDiscountPct}%) tiết kiệm ngay ${formatVnd(
        saved
      )} — chỉ thanh toán ${formatVnd(payable)}.`;
      return;
    }
    els.simHighlightText.textContent = `Đang mô phỏng cho đơn hàng ${formatVnd(
      amount
    )}.`;
  }

  function renderSimulatorList() {
    if (!els.simList) return;
    const matchInfo = resolveActiveTierIndices(state.activeCheck, state.tiers);
    updateSliderVisual();
    renderSimulatorHighlight(matchInfo);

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
      savedVal.textContent = `-${formatVnd(saved)}`;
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
      finalVal.textContent = formatVnd(payable);
      colFinal.appendChild(finalVal);
      row.appendChild(colFinal);

      frag.appendChild(row);
    }

    els.simList.textContent = "";
    els.simList.appendChild(frag);
  }

  /* ------------------------------------------------------------------------
     API Calls: Live Tiers Sync & Customer VIP Lookup
     ------------------------------------------------------------------------ */
  function loadBootstrapTiers() {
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
     Theme-Color Meta Sync & Safe Fallback Toggle
     ------------------------------------------------------------------------ */
  function syncLuxuryThemeColor(mode) {
    const isDark = mode === "dark";
    const meta = document.querySelector('meta[name="theme-color"]');
    if (meta) {
      meta.setAttribute("content", isDark ? "#0B0B0B" : "#FAF9F6");
    }
  }

  function bindThemeSync() {
    const initialMode =
      document.documentElement.dataset.theme === "dark" ||
      document.documentElement.classList.contains("dark")
        ? "dark"
        : "light";
    syncLuxuryThemeColor(initialMode);

    window.addEventListener("dth:themechange", (ev) => {
      const next = ev && ev.detail && ev.detail.theme === "dark" ? "dark" : "light";
      syncLuxuryThemeColor(next);
    });

    window.addEventListener("storage", (ev) => {
      if (ev.key === "dth_theme") {
        syncLuxuryThemeColor(ev.newValue === "dark" ? "dark" : "light");
      }
    });

    // Safe fallback only if static/js/theme.js did not load
    const btn = document.getElementById("btnThemeToggle");
    if (btn) {
      btn.addEventListener("click", () => {
        if (window.DTHTheme && typeof window.DTHTheme.toggleTheme === "function") {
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
          localStorage.setItem("dth_theme", next);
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

    if (els.clearBtn) {
      els.clearBtn.addEventListener("click", () => {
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
      });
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

  function boot() {
    cacheDom();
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
    }

    // Live sync tiers in background from /api/public/vip-tiers
    syncLiveVipTiers();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", boot, { once: true });
  } else {
    boot();
  }

  window.DTHVipPrivileges = {
    normalizeVnPhone,
    isValidVnPhone,
    formatVnd,
    computeDiscountedAmount,
  };
})();
