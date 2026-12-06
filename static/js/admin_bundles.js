/* ==========================================================================
   DTH ADMIN — Dynamic Bundle Builder V2 (Searchable 4-Category Service Picker + Fix -99%)
   ========================================================================== */
(function (global) {
  "use strict";

  const C = global.AdminCore;
  if (!C) return;

  const SERVICE_META = {
    hotlike: {
      label: "Tăng Hot",
      catalogKey: "hot",
      icon: "fa-fire text-warning",
      defaultPkgId: "fire",
      defaultName: "Tăng Hot Lửa Liên Quân (2.000 hot)",
      defaultQty: 2000,
      defaultPrice: 10000,
      pricePer: 1000,
      uid_required: true,
      link_required: false,
      username_required: false,
    },
    chungsuc: {
      label: "Chung Sức LQ",
      catalogKey: "hot",
      icon: "fa-gamepad text-gold",
      defaultPkgId: "goi_340",
      defaultName: "Gói 340 Lượt Chung Sức",
      defaultQty: 340,
      defaultPrice: 20000,
      pricePer: 1,
      uid_required: true,
      link_required: false,
      username_required: false,
    },
    locket: {
      label: "Locket Gold",
      catalogKey: "locket",
      icon: "fa-heart text-pink",
      defaultPkgId: "with_dns",
      defaultName: "Locket Gold VIP (Có DNS)",
      defaultQty: 1,
      defaultPrice: 30000,
      pricePer: 1,
      uid_required: false,
      link_required: false,
      username_required: true,
    },
    mxh: {
      label: "Mạng Xã Hội",
      catalogKey: "mxh",
      icon: "fa-rocket text-cyan",
      defaultPkgId: "",
      defaultName: "Gói Tăng Tương Tác MXH",
      defaultQty: 1000,
      defaultPrice: 15000,
      pricePer: 1000,
      uid_required: false,
      link_required: true,
      username_required: false,
    },
    premium: {
      label: "Chợ Premium",
      catalogKey: "premium",
      icon: "fa-crown text-gold",
      defaultPkgId: "",
      defaultName: "Tài Khoản Premium Chính Chủ",
      defaultQty: 1,
      defaultPrice: 35000,
      pricePer: 1,
      uid_required: false,
      link_required: false,
      username_required: true,
    },
  };

  const CATEGORY_LABELS = {
    hot: "Tăng Hot & Chung Sức Liên Quân",
    locket: "Locket Gold VIP",
    premium: "Chợ Tài Khoản Premium",
    mxh: "Mạng Xã Hội (TikTok, Facebook, IG, YouTube, Threads...)",
  };

  const MXH_PLATFORM_CHIPS = [
    { key: "all", label: "Tất cả" },
    { key: "tiktok", label: "TikTok" },
    { key: "facebook", label: "Facebook" },
    { key: "instagram", label: "Instagram" },
    { key: "youtube", label: "YouTube" },
    { key: "threads", label: "Threads" },
    { key: "other", label: "Khác" },
  ];

  const PICKER_PAGE_SIZE = 80;

  // Unified 4-category catalog store (hot, locket, premium, mxh)
  let gUnifiedCatalog = { hot: [], locket: [], premium: [], mxh: [] };
  let gCatalogLoadedFromApi = false;
  let gCatalogFetchPromise = null;

  let gBundles = [];
  let gBundlesById = new Map();
  let gEditorItems = [];
  let gEditingId = null;
  let gSlugManuallyEdited = false;
  let gOriginalManuallyEdited = false;
  let gFilterStatus = "all";
  let gSearchQuery = "";
  let gSearchTimer = null;
  let gPendingDeleteBundle = null;

  // Searchable Service Picker Modal state
  let gPickerOpen = false;
  let gPickerTargetItemIdx = -1;
  let gPickerCategory = "hot";
  let gPickerPlatform = "all";
  let gPickerQuery = "";
  let gPickerVisibleLimit = PICKER_PAGE_SIZE;
  let gPickerCurrentFiltered = [];
  let gPickerTriggerEl = null;

  function normalizeSearchVi(raw) {
    return String(raw || "")
      .replace(/đ/g, "d")
      .replace(/Đ/g, "d")
      .normalize("NFKD")
      .replace(/[\u0300-\u036f]/g, "")
      .toLowerCase()
      .replace(/\s+/g, " ")
      .trim();
  }

  function slugifyVi(raw) {
    return normalizeSearchVi(raw)
      .replace(/[^a-z0-9]+/g, "-")
      .replace(/-{2,}/g, "-")
      .replace(/^-+|-+$/g, "")
      .slice(0, 80);
  }

  function setText(id, val) {
    const el = document.getElementById(id);
    if (el) el.textContent = val;
  }

  function serviceTypeToCatalogCategory(serviceType) {
    const s = String(serviceType || "").trim().toLowerCase();
    if (s === "hot" || s === "hotlike" || s === "chungsuc") return "hot";
    if (s === "locket") return "locket";
    if (s === "premium") return "premium";
    return "mxh";
  }

  function normalizePlatformBucket(rawPlat, fallbackName) {
    const hay = normalizeSearchVi(`${rawPlat || ""} ${fallbackName || ""}`);
    if (hay.includes("tiktok") || hay.includes("tik tok") || hay.includes("douyin")) return "tiktok";
    if (hay.includes("facebook") || hay.includes("fanpage") || /\bfb\b/.test(hay)) return "facebook";
    if (hay.includes("instagram") || hay.includes("insta") || /\big\b/.test(hay)) return "instagram";
    if (hay.includes("youtube") || hay.includes("ytb") || hay.includes("shorts")) return "youtube";
    if (hay.includes("threads")) return "threads";
    return "other";
  }

  function inferPricePer(rawItem, category) {
    const explicit = Number(rawItem.price_per || 0);
    if (Number.isFinite(explicit) && explicit >= 1) return Math.round(explicit);
    if (category === "mxh") return 1000;
    const stype = String(rawItem.service_type || "").toLowerCase();
    if (stype === "hotlike" && Number(rawItem.min_qty || rawItem.quantity || 0) >= 1000) {
      return Number(rawItem.quantity || 1000) >= 1000 && Number(rawItem.unit_price || 0) > 0
        ? Math.round(Number(rawItem.quantity || 1000))
        : 1000;
    }
    return 1;
  }

  function inferInputType(rawItem, category) {
    const dt = String(rawItem.default_input_type || "").trim().toLowerCase();
    if (dt === "uid" || dt === "link" || dt === "username") return dt;
    if (rawItem.uid_required) return "uid";
    if (rawItem.link_required) return "link";
    if (rawItem.username_required) return "username";
    if (category === "hot") return "uid";
    if (category === "mxh") return "link";
    return "username";
  }

  function calcLineRetailPrice(ratePrice, pricePer, qty) {
    const rate = Math.max(0, Number(ratePrice || 0));
    const per = Math.max(1, Number(pricePer || 1));
    const q = Math.max(1, Number(qty || 1));
    if (per >= 1000) {
      return Math.max(0, Math.round((rate * q) / per));
    }
    return Math.max(0, Math.round(rate * q));
  }

  function normalizeCatalogEntry(rawItem, category) {
    if (!rawItem || typeof rawItem !== "object") return null;
    const pkgId = String(rawItem.package_id ?? rawItem.id ?? "").trim();
    const rawName = String(rawItem.name || rawItem.package_name || pkgId || "Gói dịch vụ").trim();
    const platform = String(rawItem.platform || "").trim();
    const subCategory = String(rawItem.category || rawItem.action || "").trim();
    const pricePer = inferPricePer(rawItem, category);
    const unitPrice = Math.max(0, Math.round(Number(rawItem.unit_price ?? rawItem.price ?? 0)));
    const rawMin = Math.max(1, Math.round(Number(rawItem.min_qty ?? rawItem.min_quantity ?? rawItem.quantity ?? (pricePer >= 1000 ? 1000 : 1))));
    const rawMax = Math.max(rawMin, Math.round(Number(rawItem.max_qty ?? rawItem.max_quantity ?? Math.max(rawMin, 1000000))));
    const defaultQty = Math.max(
      rawMin,
      Math.round(Number(rawItem.default_qty ?? rawItem.quantity ?? rawMin))
    );
    const inputType = inferInputType(rawItem, category);
    const svcTypeRaw = String(rawItem.service_type || "").trim().toLowerCase();
    let serviceType = svcTypeRaw;
    if (!SERVICE_META[serviceType]) {
      if (category === "hot") serviceType = pkgId.startsWith("goi_") ? "chungsuc" : "hotlike";
      else if (category === "locket") serviceType = "locket";
      else if (category === "premium") serviceType = "premium";
      else serviceType = "mxh";
    }

    const platformBucket = category === "mxh"
      ? normalizePlatformBucket(platform, rawName)
      : category;

    const fullLabel = String(rawItem.full_label || "").trim();
    const searchHay = normalizeSearchVi(
      [rawName, pkgId, `#${pkgId}`, platform, subCategory, fullLabel, serviceType].join(" ")
    );

    return {
      category_key: category,
      service_type: serviceType,
      package_id: pkgId,
      package_type: String(rawItem.package_type || "").trim(),
      name: rawName,
      full_label: fullLabel,
      platform: platform || (category === "hot" ? "Liên Quân" : (category === "locket" ? "Locket" : (category === "premium" ? "Premium" : "MXH"))),
      platform_bucket: platformBucket,
      sub_category: subCategory,
      unit_price: unitPrice,
      price_per: pricePer,
      min_qty: rawMin,
      max_qty: rawMax,
      default_qty: defaultQty,
      default_input_type: inputType,
      _searchHay: searchHay,
    };
  }

  function ingestCatalogPayload(payload) {
    if (!payload || typeof payload !== "object") return;
    const cats = (payload.categories && typeof payload.categories === "object") ? payload.categories : payload;

    const hotRaw = Array.isArray(cats.hot)
      ? cats.hot
      : [
          ...(Array.isArray(cats.hotlike) ? cats.hotlike : []),
          ...(Array.isArray(cats.chungsuc) ? cats.chungsuc : []),
        ];
    const locketRaw = Array.isArray(cats.locket) ? cats.locket : [];
    const premiumRaw = Array.isArray(cats.premium) ? cats.premium : [];
    const mxhRaw = Array.isArray(cats.mxh) ? cats.mxh : [];

    const mapList = (list, catKey) => list.map((it) => normalizeCatalogEntry(it, catKey)).filter(Boolean);

    const nextHot = mapList(hotRaw, "hot");
    const nextLocket = mapList(locketRaw, "locket");
    const nextPremium = mapList(premiumRaw, "premium");
    const nextMxh = mapList(mxhRaw, "mxh");

    if (nextHot.length || !gUnifiedCatalog.hot.length) gUnifiedCatalog.hot = nextHot;
    if (nextLocket.length || !gUnifiedCatalog.locket.length) gUnifiedCatalog.locket = nextLocket;
    if (nextPremium.length || !gUnifiedCatalog.premium.length) gUnifiedCatalog.premium = nextPremium;
    if (nextMxh.length || !gUnifiedCatalog.mxh.length) gUnifiedCatalog.mxh = nextMxh;
  }

  function loadSeedCatalog() {
    const seedEl = document.getElementById("bundleCatalogSeed");
    if (!seedEl) return;
    try {
      const parsed = JSON.parse(seedEl.textContent || "{}");
      ingestCatalogPayload(parsed);
    } catch (_) {}
  }

  async function ensureUnifiedCatalogLoaded(force = false) {
    if (gCatalogLoadedFromApi && !force) return gUnifiedCatalog;
    if (gCatalogFetchPromise && !force) return gCatalogFetchPromise;
    gCatalogFetchPromise = (async () => {
      try {
        const data = await C.adminFetch("/api/admin/bundles/catalog");
        if (data && typeof data === "object") {
          ingestCatalogPayload(data);
          gCatalogLoadedFromApi = true;
        }
      } catch (err) {
        if (err && err.isAuthRedirect) throw err;
        // Fallback silently to seed catalog if endpoint temporarily unreachable
      } finally {
        gCatalogFetchPromise = null;
      }
      return gUnifiedCatalog;
    })();
    return gCatalogFetchPromise;
  }

  function buildDefaultItem(serviceType) {
    const stype = SERVICE_META[serviceType] ? serviceType : "hotlike";
    const meta = SERVICE_META[stype];
    const catKey = serviceTypeToCatalogCategory(stype);
    const list = gUnifiedCatalog[catKey] || [];
    const matching = list.find((it) => it.service_type === stype) || list[0];
    if (matching) {
      const qty = matching.default_qty || matching.min_qty || meta.defaultQty;
      const linePrice = calcLineRetailPrice(matching.unit_price, matching.price_per, qty);
      return {
        service_type: stype,
        package_id: matching.package_id || meta.defaultPkgId,
        package_type: matching.package_type || "",
        package_name: matching.name || meta.defaultName,
        quantity: qty,
        unit_price: linePrice,
        _rate_price: matching.unit_price,
        _price_per: matching.price_per,
        uid_required: matching.default_input_type === "uid",
        link_required: matching.default_input_type === "link",
        username_required: matching.default_input_type === "username",
      };
    }
    return {
      service_type: stype,
      package_id: meta.defaultPkgId,
      package_type: stype === "hotlike" || stype === "locket" ? meta.defaultPkgId : "",
      package_name: meta.defaultName,
      quantity: meta.defaultQty,
      unit_price: meta.defaultPrice,
      _rate_price: null,
      _price_per: meta.pricePer || 1,
      uid_required: meta.uid_required,
      link_required: meta.link_required,
      username_required: meta.username_required,
    };
  }

  function sumItemsOriginalPrice() {
    return gEditorItems.reduce((acc, item) => {
      const val = Number(item.unit_price || 0);
      return acc + (Number.isFinite(val) && val > 0 ? Math.round(val) : 0);
    }, 0);
  }

  // ==========================================================================
  // FIX -99%: ACCURATE 3-STATE SAVINGS PREVIEW (neutral / positive / warning)
  // ==========================================================================
  function refreshPricingPreview(forceOriginalSync = false) {
    const origInput = document.getElementById("bundleOriginalPrice");
    const promoInput = document.getElementById("bundlePromoPrice");
    const box = document.getElementById("bundleSavingsBox");
    const pill = document.getElementById("bundleSavingsPct");

    const computedOrig = sumItemsOriginalPrice();
    if (origInput && (forceOriginalSync || !gOriginalManuallyEdited)) {
      origInput.value = String(computedOrig);
    }

    const origVal = Math.max(0, Math.round(Number(origInput?.value || 0)));
    const promoRaw = String(promoInput?.value ?? "").trim();
    const promoVal = promoRaw === "" ? 0 : Math.round(Number(promoRaw));

    const applyStateClass = (stateClass) => {
      [box, pill].forEach((el) => {
        if (!el) return;
        el.classList.remove("is-neutral", "is-positive", "is-warning");
        el.classList.add(stateClass);
      });
    };

    // Case 1: Promo price empty or <= 0 -> NEVER show -99% or -100%!
    if (!promoRaw || !Number.isFinite(promoVal) || promoVal <= 0) {
      applyStateClass("is-neutral");
      setText("bundleSavingsPct", "Nhập giá bán để tính tiết kiệm");
      setText("bundleSavingsAmount", origVal > 0 ? `Tổng giá lẻ gốc: ${C.formatVND(origVal)}` : "Chưa có tổng giá lẻ gốc");
      return;
    }

    // Case 2: Valid discount (0 < promo < orig)
    if (origVal > 0 && promoVal < origVal) {
      const savings = origVal - promoVal;
      const pct = Math.max(1, Math.min(99, Math.round((savings * 100) / origVal)));
      applyStateClass("is-positive");
      setText("bundleSavingsPct", `Tiết kiệm ${pct}% (${C.formatVND(savings)})`);
      setText("bundleSavingsAmount", `Giảm từ ${C.formatVND(origVal)} còn ${C.formatVND(promoVal)}`);
      return;
    }

    // Case 3: Promo >= Original (and original > 0) -> soft amber warning
    if (origVal > 0 && promoVal >= origVal) {
      applyStateClass("is-warning");
      setText("bundleSavingsPct", "Giá Combo chưa rẻ hơn tổng giá lẻ");
      setText("bundleSavingsAmount", `Gợi ý đặt giá bán thấp hơn ${C.formatVND(origVal)}`);
      return;
    }

    // Fallback: Original is 0 while promo > 0
    applyStateClass("is-neutral");
    setText("bundleSavingsPct", "Nhập giá bán để tính tiết kiệm");
    setText("bundleSavingsAmount", "Chưa có tổng giá gốc để so sánh");
  }

  // ==========================================================================
  // EDITOR ITEM CARDS (REPLACES LEGACY <select> WITH PICKER MODAL BUTTON)
  // ==========================================================================
  function renderEditorItems() {
    const container = document.getElementById("bundleItemsList");
    if (!container) return;

    if (!gEditorItems.length) {
      container.innerHTML =
        '<div class="bundle-items-empty"><i class="fa-solid fa-cubes-stacked" aria-hidden="true"></i> Chưa có dịch vụ nào trong Combo. Bấm nút <strong>Thêm dịch vụ lẻ</strong> ở trên để bắt đầu ghép gói.</div>';
      refreshPricingPreview(false);
      return;
    }

    container.innerHTML = gEditorItems
      .map((item, idx) => {
        const stype = SERVICE_META[item.service_type] ? item.service_type : "hotlike";
        const meta = SERVICE_META[stype];
        const serviceOptions = Object.keys(SERVICE_META)
          .map((k) => {
            const sel = k === stype ? " selected" : "";
            return `<option value="${k}"${sel}>${C.escapeHtml(SERVICE_META[k].label)}</option>`;
          })
          .join("");

        const pickedHint = item.package_id
          ? `#${item.package_id}`
          : "Chưa chọn";

        return `
          <div class="bundle-item-card" data-item-index="${idx}">
            <div class="bundle-item-head">
              <div class="bundle-item-badge">
                <span class="bundle-item-idx">#${idx + 1}</span>
                <i class="fa-solid ${meta.icon}" aria-hidden="true"></i>
                <span>${C.escapeHtml(meta.label)}</span>
              </div>
              <div class="bundle-item-tools">
                <button type="button" class="btn-sm btn-secondary js-item-move-up" data-idx="${idx}" ${idx === 0 ? "disabled" : ""} aria-label="Đưa dịch vụ lên trên" title="Lên trên">
                  <i class="fa-solid fa-arrow-up" aria-hidden="true"></i>
                </button>
                <button type="button" class="btn-sm btn-secondary js-item-move-down" data-idx="${idx}" ${idx === gEditorItems.length - 1 ? "disabled" : ""} aria-label="Đưa dịch vụ xuống dưới" title="Xuống dưới">
                  <i class="fa-solid fa-arrow-down" aria-hidden="true"></i>
                </button>
                <button type="button" class="btn-sm btn-delete js-item-remove" data-idx="${idx}" aria-label="Xóa dịch vụ này" title="Xóa khỏi Combo">
                  <i class="fa-solid fa-trash-can" aria-hidden="true"></i>
                </button>
              </div>
            </div>

            <div class="bundle-item-grid">
              <div class="bundle-col-3">
                <label class="bundle-field-label">Loại dịch vụ</label>
                <select class="admin-select js-item-service" data-idx="${idx}">
                  ${serviceOptions}
                </select>
              </div>
              <div class="bundle-col-5">
                <label class="bundle-field-label">Danh mục dịch vụ</label>
                <button type="button" class="btn-bundle-pick-svc js-open-picker" data-idx="${idx}">
                  <span class="btn-bundle-pick-svc-label">
                    <i class="fa-solid fa-magnifying-glass text-cyan" aria-hidden="true"></i>
                    <span>Chọn gói từ danh mục</span>
                  </span>
                  <span class="bundle-slug-chip">${C.escapeHtml(pickedHint)}</span>
                </button>
              </div>
              <div class="bundle-col-4">
                <label class="bundle-field-label">Mã gói (package_id)</label>
                <input type="text" class="admin-input font-mono js-item-field" data-idx="${idx}" data-field="package_id" value="${C.escapeHtml(item.package_id || "")}" maxlength="80" placeholder="VD: fire / with_dns / 123">
              </div>

              <div class="bundle-col-6">
                <label class="bundle-field-label">Tên hiển thị trong Combo</label>
                <input type="text" class="admin-input js-item-field" data-idx="${idx}" data-field="package_name" value="${C.escapeHtml(item.package_name || "")}" maxlength="160" placeholder="Tên gói hiển thị cho khách">
              </div>
              <div class="bundle-col-3">
                <label class="bundle-field-label">Số lượng</label>
                <input type="number" class="admin-input tabular-nums js-item-field" data-idx="${idx}" data-field="quantity" value="${C.escapeHtml(item.quantity ?? 1)}" min="1" step="1">
              </div>
              <div class="bundle-col-3">
                <label class="bundle-field-label">Giá lẻ gốc (VNĐ)</label>
                <input type="number" class="admin-input tabular-nums js-item-field" data-idx="${idx}" data-field="unit_price" value="${C.escapeHtml(item.unit_price ?? 0)}" min="0" step="1000">
              </div>
            </div>

            <div class="bundle-req-flags">
              <span><strong>Yêu cầu khách nhập:</strong></span>
              <label class="bundle-req-check">
                <input type="checkbox" class="js-item-flag" data-idx="${idx}" data-field="uid_required" ${item.uid_required ? "checked" : ""}>
                <span>UID / Mã mời</span>
              </label>
              <label class="bundle-req-check">
                <input type="checkbox" class="js-item-flag" data-idx="${idx}" data-field="link_required" ${item.link_required ? "checked" : ""}>
                <span>Link bài viết / Video</span>
              </label>
              <label class="bundle-req-check">
                <input type="checkbox" class="js-item-flag" data-idx="${idx}" data-field="username_required" ${item.username_required ? "checked" : ""}>
                <span>Username / Email</span>
              </label>
            </div>
          </div>
        `;
      })
      .join("");

    refreshPricingPreview(false);
  }

  // ==========================================================================
  // SEARCHABLE SERVICE PICKER MODAL (60FPS FILTERING FOR 1,000+ PACKAGES)
  // ==========================================================================
  function renderPickerPlatformChips() {
    const wrap = document.getElementById("bundlePickerPlatforms");
    if (!wrap) return;
    if (gPickerCategory !== "mxh") {
      wrap.hidden = true;
      wrap.innerHTML = "";
      return;
    }

    const mxhList = gUnifiedCatalog.mxh || [];
    const counts = { all: mxhList.length, tiktok: 0, facebook: 0, instagram: 0, youtube: 0, threads: 0, other: 0 };
    mxhList.forEach((it) => {
      const b = it.platform_bucket || "other";
      if (Object.prototype.hasOwnProperty.call(counts, b)) counts[b] += 1;
      else counts.other += 1;
    });

    wrap.hidden = false;
    wrap.innerHTML = MXH_PLATFORM_CHIPS.map((chip) => {
      const isAct = gPickerPlatform === chip.key;
      const cnt = counts[chip.key] || 0;
      return `
        <button type="button" class="bundle-picker-chip${isAct ? " is-active" : ""}" data-picker-platform="${chip.key}" role="tab" aria-selected="${isAct ? "true" : "false"}">
          <span>${C.escapeHtml(chip.label)}</span>
          <span class="tabular-nums" style="opacity:0.8;">(${cnt})</span>
        </button>
      `;
    }).join("");
  }

  function filterPickerItems() {
    const source = gUnifiedCatalog[gPickerCategory] || [];
    const tokens = normalizeSearchVi(gPickerQuery).split(" ").filter(Boolean);

    gPickerCurrentFiltered = source.filter((item) => {
      if (gPickerCategory === "mxh" && gPickerPlatform !== "all") {
        if (item.platform_bucket !== gPickerPlatform) return false;
      }
      if (!tokens.length) return true;
      for (let i = 0; i < tokens.length; i++) {
        if (!item._searchHay.includes(tokens[i])) return false;
      }
      return true;
    });

    renderPickerList();
  }

  function renderPickerList() {
    const listEl = document.getElementById("bundlePickerList");
    const countEl = document.getElementById("bundlePickerCount");
    if (!listEl) return;

    const total = gPickerCurrentFiltered.length;
    if (countEl) {
      countEl.textContent = `${total.toLocaleString("vi-VN")} gói`;
    }

    if (!total) {
      listEl.innerHTML = `
        <div class="bundle-items-empty" style="margin: 8px 0;">
          <i class="fa-solid fa-magnifying-glass" aria-hidden="true"></i>
          Không tìm thấy gói nào khớp với từ khóa hiện tại. Thử gõ từ khóa ngắn hơn hoặc đổi nền tảng!
        </div>
      `;
      return;
    }

    const slice = gPickerCurrentFiltered.slice(0, gPickerVisibleLimit);
    const currentItem = gEditorItems[gPickerTargetItemIdx] || {};
    const currentPkgId = String(currentItem.package_id || "");

    const rowsHtml = slice
      .map((item, idx) => {
        const isSelected = Boolean(currentPkgId && item.package_id === currentPkgId);
        const badgeParts = [item.platform, item.sub_category, item.package_id ? `#${item.package_id}` : ""].filter(Boolean);
        const badgeLine = badgeParts.join(" • ");
        const priceSuffix = item.price_per >= 1000 ? `/ ${item.price_per.toLocaleString("vi-VN")}` : "/ gói";
        const qtyRange = item.price_per >= 1000
          ? `SL: ${item.min_qty.toLocaleString("vi-VN")} – ${item.max_qty.toLocaleString("vi-VN")}`
          : `Mặc định: ×${item.default_qty.toLocaleString("vi-VN")}`;

        return `
          <button type="button" class="bundle-picker-item${isSelected ? " is-selected" : ""}" data-picker-idx="${idx}" role="option" aria-selected="${isSelected ? "true" : "false"}">
            <div class="bundle-picker-meta">
              <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;">
                <span class="bundle-slug-chip">${C.escapeHtml(badgeLine)}</span>
                <small>${C.escapeHtml(qtyRange)}</small>
              </div>
              <strong>${C.escapeHtml(item.name)}</strong>
            </div>
            <div class="bundle-picker-price tabular-nums">
              <span>${C.escapeHtml(C.formatVND(item.unit_price))}</span>
              <small>${C.escapeHtml(priceSuffix)}</small>
            </div>
          </button>
        `;
      })
      .join("");

    const moreHtml = total > gPickerVisibleLimit
      ? `<button type="button" class="btn-admin-secondary bundle-picker-loadmore js-picker-load-more">
           <i class="fa-solid fa-angles-down" aria-hidden="true"></i>
           Hiển thị thêm (${Math.min(PICKER_PAGE_SIZE, total - gPickerVisibleLimit)} / còn ${(total - gPickerVisibleLimit).toLocaleString("vi-VN")} gói)
         </button>`
      : "";

    listEl.innerHTML = rowsHtml + moreHtml;
  }

  async function openServicePickerModal(itemIdx, triggerBtn) {
    const item = gEditorItems[itemIdx];
    if (!item) return;

    gPickerOpen = true;
    gPickerTargetItemIdx = itemIdx;
    gPickerTriggerEl = triggerBtn || null;
    gPickerCategory = serviceTypeToCatalogCategory(item.service_type);
    gPickerPlatform = "all";
    gPickerQuery = "";
    gPickerVisibleLimit = PICKER_PAGE_SIZE;

    const modal = document.getElementById("bundleServicePickerModal");
    const searchInp = document.getElementById("bundlePickerSearchInput");
    const listEl = document.getElementById("bundlePickerList");
    if (!modal) return;

    setText("bundlePickerCategoryTitle", `Chọn gói: ${CATEGORY_LABELS[gPickerCategory] || "Danh mục"}`);
    if (searchInp) searchInp.value = "";
    modal.hidden = false;
    document.body.style.overflow = "hidden";

    if (!gCatalogLoadedFromApi && !(gUnifiedCatalog[gPickerCategory] || []).length && listEl) {
      listEl.innerHTML = '<div class="bundle-items-empty"><i class="fa-solid fa-spinner fa-spin" aria-hidden="true"></i> Đang tải danh mục dịch vụ...</div>';
    }

    renderPickerPlatformChips();
    filterPickerItems();
    setTimeout(() => searchInp?.focus(), 40);

    if (!gCatalogLoadedFromApi) {
      await ensureUnifiedCatalogLoaded(false);
      if (gPickerOpen) {
        renderPickerPlatformChips();
        filterPickerItems();
      }
    }
  }

  function closeServicePickerModal() {
    const modal = document.getElementById("bundleServicePickerModal");
    if (modal) modal.hidden = true;
    document.body.style.overflow = "";
    gPickerOpen = false;
    gPickerTargetItemIdx = -1;
    if (gPickerTriggerEl && gPickerTriggerEl.isConnected) {
      try {
        gPickerTriggerEl.focus();
      } catch (_) {}
    }
    gPickerTriggerEl = null;
  }

  function applyPickedService(catalogEntry) {
    const idx = gPickerTargetItemIdx;
    if (idx < 0 || idx >= gEditorItems.length || !catalogEntry) return;

    const defaultQty = Math.max(1, Number(catalogEntry.default_qty || catalogEntry.min_qty || 1));
    const computedPrice = calcLineRetailPrice(catalogEntry.unit_price, catalogEntry.price_per, defaultQty);
    const inputType = catalogEntry.default_input_type;

    gEditorItems[idx] = {
      ...gEditorItems[idx],
      service_type: SERVICE_META[catalogEntry.service_type] ? catalogEntry.service_type : gEditorItems[idx].service_type,
      package_id: catalogEntry.package_id,
      package_type: catalogEntry.package_type || "",
      package_name: catalogEntry.name,
      quantity: defaultQty,
      unit_price: computedPrice,
      _rate_price: catalogEntry.unit_price,
      _price_per: catalogEntry.price_per,
      uid_required: inputType === "uid",
      link_required: inputType === "link",
      username_required: inputType === "username",
    };

    closeServicePickerModal();
    renderEditorItems();
    refreshPricingPreview(!gOriginalManuallyEdited);
    C.showToast(`Đã chọn: ${catalogEntry.name}`, "success");
  }

  // ==========================================================================
  // STATS, TABLE & CRUD
  // ==========================================================================
  function renderStats(stats) {
    if (!stats || typeof stats !== "object") return;
    setText("bundleStatTotal", Number(stats.total || 0).toLocaleString("vi-VN"));
    setText("bundleStatActive", Number(stats.active || 0).toLocaleString("vi-VN"));
    setText("bundleStatInactive", Number(stats.inactive || 0).toLocaleString("vi-VN"));
    setText("bundleStatAvgDiscount", `${Number(stats.avg_discount_pct || 0)}%`);
  }

  function renderTable() {
    const tbody = document.getElementById("bundlesTableBody");
    if (!tbody) return;

    if (!gBundles.length) {
      C.renderEmptyRow(tbody, 7, "Chưa có gói Combo nào phù hợp bộ lọc.");
      return;
    }

    tbody.innerHTML = gBundles
      .map((b) => {
        const items = Array.isArray(b.items) ? b.items : [];
        const itemsHtml = items
          .map((it) => {
            const meta = SERVICE_META[it.service_type] || { label: it.service_type || "Dịch vụ", icon: "fa-cube" };
            const qtyLabel = Number(it.quantity || 1) > 1 ? ` ×${Number(it.quantity).toLocaleString("vi-VN")}` : "";
            return `<span class="bundle-svc-pill"><i class="fa-solid ${meta.icon}" aria-hidden="true"></i><span>${C.escapeHtml(it.package_name || meta.label)}${C.escapeHtml(qtyLabel)}</span></span>`;
          })
          .join("");

        const orig = Number(b.original_price || 0);
        const promo = Number(b.promo_price || 0);
        const savAmt = orig > 0 && promo > 0 && promo < orig
          ? (Number(b.savings_amount ?? b.savings ?? (orig - promo)))
          : 0;
        const savPct = savAmt > 0 && orig > 0
          ? Math.max(1, Math.min(99, Number(b.savings_pct ?? b.discount_pct ?? Math.round((savAmt * 100) / orig))))
          : 0;
        const isActive = Boolean(b.is_active);
        const statusHtml = isActive
          ? '<span class="bundle-status-pill is-active"><i class="fa-solid fa-circle-check" aria-hidden="true"></i> Đang bán</span>'
          : '<span class="bundle-status-pill is-inactive"><i class="fa-solid fa-eye-slash" aria-hidden="true"></i> Tạm ẩn</span>';

        const descHtml = b.description
          ? `<div class="bundle-desc-snippet" title="${C.escapeHtml(b.description)}">${C.escapeHtml(b.description)}</div>`
          : "";

        let savingsCellHtml = '<span class="bundle-savings-pill is-neutral">0đ</span>';
        if (savAmt > 0 && savPct > 0) {
          savingsCellHtml = `<span class="bundle-savings-pill is-positive">Tiết kiệm ${savPct}% (${C.escapeHtml(C.formatVND(savAmt))})</span>`;
        } else if (orig > 0 && promo >= orig) {
          savingsCellHtml = '<span class="bundle-savings-pill is-warning">Chưa giảm giá</span>';
        }

        return `
          <tr data-bundle-id="${b.id}">
            <td data-label="Combo">
              <div style="font-weight:700;color:var(--admin-text);">${C.escapeHtml(b.title)}</div>
              <div style="margin-top:4px;">
                <span class="bundle-slug-chip"><i class="fa-solid fa-link" aria-hidden="true"></i> ${C.escapeHtml(b.slug)}</span>
              </div>
              ${descHtml}
            </td>
            <td data-label="Dịch vụ trong gói">
              <div class="bundle-svc-pills">${itemsHtml || '<span class="text-muted">Trống</span>'}</div>
            </td>
            <td class="col-nowrap" data-label="Giá gốc">
              <span class="bundle-price-orig">${C.escapeHtml(C.formatVND(orig))}</span>
            </td>
            <td class="col-nowrap" data-label="Giá Combo">
              <span class="bundle-price-promo">${C.escapeHtml(C.formatVND(promo))}</span>
            </td>
            <td class="col-nowrap" data-label="Tiết kiệm">
              ${savingsCellHtml}
            </td>
            <td class="col-nowrap" data-label="Trạng thái">
              ${statusHtml}
              <div class="text-muted" style="font-size:0.72rem;margin-top:4px;">Ưu tiên: #${Number(b.sort_order || 0)}</div>
            </td>
            <td class="col-nowrap" data-label="Hành động">
              <div class="bundle-action-row">
                <button type="button" class="btn-sm btn-secondary js-bundle-edit" data-id="${b.id}" title="Chỉnh sửa Combo">
                  <i class="fa-solid fa-pen" aria-hidden="true"></i> Sửa
                </button>
                <button type="button" class="btn-sm btn-secondary js-bundle-toggle" data-id="${b.id}" title="${isActive ? "Tạm ẩn Combo" : "Mở bán lại Combo"}">
                  <i class="fa-solid ${isActive ? "fa-eye-slash text-warning" : "fa-eye text-emerald"}" aria-hidden="true"></i> ${isActive ? "Ẩn" : "Bật"}
                </button>
                <button type="button" class="btn-sm btn-delete js-bundle-delete" data-id="${b.id}" title="Xóa gói Combo">
                  <i class="fa-solid fa-trash-can" aria-hidden="true"></i> Xóa
                </button>
              </div>
            </td>
          </tr>
        `;
      })
      .join("");
  }

  function resetForm(seedDefaults = true) {
    gEditingId = null;
    gSlugManuallyEdited = false;
    gOriginalManuallyEdited = false;

    const editIdEl = document.getElementById("bundleEditId");
    const titleEl = document.getElementById("bundleTitle");
    const slugEl = document.getElementById("bundleSlug");
    const sortEl = document.getElementById("bundleSortOrder");
    const descEl = document.getElementById("bundleDescription");
    const activeEl = document.getElementById("bundleIsActive");
    const origEl = document.getElementById("bundleOriginalPrice");
    const promoEl = document.getElementById("bundlePromoPrice");
    const banner = document.getElementById("bundleEditBanner");
    const heading = document.getElementById("bundleFormHeading");
    const saveBtn = document.getElementById("btnSaveBundle");

    if (editIdEl) editIdEl.value = "";
    if (titleEl) titleEl.value = "";
    if (slugEl) slugEl.value = "";
    if (sortEl) sortEl.value = "0";
    if (descEl) descEl.value = "";
    if (activeEl) activeEl.checked = true;
    if (origEl) origEl.value = "0";
    if (promoEl) promoEl.value = "";
    if (banner) banner.hidden = true;
    if (heading) {
      heading.innerHTML = '<i class="fa-solid fa-wand-magic-sparkles text-gold" aria-hidden="true"></i> Tạo Gói Combo Ưu Đãi Mới';
    }
    if (saveBtn) {
      saveBtn.innerHTML = '<i class="fa-solid fa-floppy-disk" aria-hidden="true"></i> Lưu &amp; Tạo Gói Combo';
    }

    gEditorItems = seedDefaults ? [buildDefaultItem("hotlike"), buildDefaultItem("locket")] : [];
    renderEditorItems();
    refreshPricingPreview(true);
  }

  function populateFormForEdit(bundle) {
    if (!bundle) return;
    gEditingId = Number(bundle.id);
    gSlugManuallyEdited = true;
    gOriginalManuallyEdited = true;

    const editIdEl = document.getElementById("bundleEditId");
    const titleEl = document.getElementById("bundleTitle");
    const slugEl = document.getElementById("bundleSlug");
    const sortEl = document.getElementById("bundleSortOrder");
    const descEl = document.getElementById("bundleDescription");
    const activeEl = document.getElementById("bundleIsActive");
    const origEl = document.getElementById("bundleOriginalPrice");
    const promoEl = document.getElementById("bundlePromoPrice");
    const banner = document.getElementById("bundleEditBanner");
    const heading = document.getElementById("bundleFormHeading");
    const saveBtn = document.getElementById("btnSaveBundle");

    if (editIdEl) editIdEl.value = String(bundle.id);
    if (titleEl) titleEl.value = String(bundle.title || "");
    if (slugEl) slugEl.value = String(bundle.slug || "");
    if (sortEl) sortEl.value = String(bundle.sort_order ?? 0);
    if (descEl) descEl.value = String(bundle.description || "");
    if (activeEl) activeEl.checked = Boolean(bundle.is_active);
    if (origEl) origEl.value = String(bundle.original_price ?? 0);
    if (promoEl) promoEl.value = String(bundle.promo_price ?? "");

    setText("bundleEditBannerTitle", `${bundle.title} (${bundle.slug})`);
    if (banner) banner.hidden = false;
    if (heading) {
      heading.innerHTML = '<i class="fa-solid fa-pen-to-square text-cyan" aria-hidden="true"></i> Chỉnh Sửa Gói Combo';
    }
    if (saveBtn) {
      saveBtn.innerHTML = '<i class="fa-solid fa-check" aria-hidden="true"></i> Cập Nhật Gói Combo';
    }

    gEditorItems = (Array.isArray(bundle.items) ? bundle.items : []).map((it) => ({
      service_type: SERVICE_META[it.service_type] ? it.service_type : "hotlike",
      package_id: String(it.package_id || ""),
      package_type: String(it.package_type || ""),
      package_name: String(it.package_name || ""),
      quantity: Math.max(1, Number(it.quantity || 1)),
      unit_price: Math.max(0, Number(it.unit_price || 0)),
      _rate_price: null,
      _price_per: 1,
      uid_required: Boolean(it.uid_required),
      link_required: Boolean(it.link_required),
      username_required: Boolean(it.username_required),
    }));
    renderEditorItems();
    refreshPricingPreview(false);
    document.getElementById("bundleEditorCard")?.scrollIntoView({ behavior: "smooth", block: "start" });
  }

  async function loadBundles() {
    const tbody = document.getElementById("bundlesTableBody");
    if (tbody && !gBundles.length) {
      C.renderSkeletonRows(tbody, 7, 3);
    }
    try {
      const qs = new URLSearchParams();
      if (gFilterStatus && gFilterStatus !== "all") qs.set("status", gFilterStatus);
      if (gSearchQuery) qs.set("q", gSearchQuery);
      const url = `/api/admin/bundles${qs.toString() ? `?${qs.toString()}` : ""}`;
      const data = await C.adminFetch(url);
      if (data.catalog && typeof data.catalog === "object") {
        ingestCatalogPayload(data.catalog);
      }
      gBundles = Array.isArray(data.bundles) ? data.bundles : [];
      gBundlesById = new Map(gBundles.map((b) => [Number(b.id), b]));
      renderStats(data.stats);
      renderTable();
    } catch (err) {
      if (!err.isAuthRedirect) {
        C.showToast(err.message || "Không thể tải danh sách gói Combo.", "error");
        if (tbody) C.renderEmptyRow(tbody, 7, "Không thể tải dữ liệu gói Combo.");
      }
    }
  }

  async function handleSaveBundle(ev) {
    ev.preventDefault();
    const title = String(document.getElementById("bundleTitle")?.value || "").trim();
    const slugRaw = String(document.getElementById("bundleSlug")?.value || "").trim();
    const slug = slugifyVi(slugRaw || title);
    const description = String(document.getElementById("bundleDescription")?.value || "").trim();
    const sortOrder = Number.parseInt(document.getElementById("bundleSortOrder")?.value || "0", 10) || 0;
    const isActive = Boolean(document.getElementById("bundleIsActive")?.checked);
    const originalPrice = Math.max(0, Math.round(Number(document.getElementById("bundleOriginalPrice")?.value || 0)));
    const promoPrice = Math.max(0, Math.round(Number(document.getElementById("bundlePromoPrice")?.value || 0)));

    if (!title) {
      C.showToast("Vui lòng nhập tên gói Combo.", "warning");
      document.getElementById("bundleTitle")?.focus();
      return;
    }
    if (!slug) {
      C.showToast("Vui lòng nhập slug hợp lệ cho gói Combo.", "warning");
      document.getElementById("bundleSlug")?.focus();
      return;
    }
    if (!gEditorItems.length) {
      C.showToast("Combo phải có ít nhất 1 dịch vụ lẻ.", "warning");
      return;
    }
    if (promoPrice <= 0) {
      C.showToast("Giá bán Combo ưu đãi phải lớn hơn 0đ.", "warning");
      document.getElementById("bundlePromoPrice")?.focus();
      return;
    }

    const payload = {
      title,
      slug,
      description,
      sort_order: sortOrder,
      is_active: isActive,
      original_price: originalPrice || sumItemsOriginalPrice() || promoPrice,
      promo_price: promoPrice,
      items: gEditorItems.map((it) => ({
        service_type: it.service_type,
        package_id: String(it.package_id || "").trim(),
        package_type: String(it.package_type || "").trim(),
        package_name: String(it.package_name || "").trim(),
        quantity: Math.max(1, Math.round(Number(it.quantity || 1))),
        unit_price: Math.max(0, Math.round(Number(it.unit_price || 0))),
        uid_required: Boolean(it.uid_required),
        link_required: Boolean(it.link_required),
        username_required: Boolean(it.username_required),
      })),
    };

    const btn = document.getElementById("btnSaveBundle");
    const origHtml = btn ? btn.innerHTML : "";
    if (btn) {
      btn.disabled = true;
      btn.innerHTML = '<i class="fa-solid fa-spinner fa-spin" aria-hidden="true"></i> Đang lưu...';
    }

    try {
      const isEdit = Number.isInteger(gEditingId) && gEditingId > 0;
      const url = isEdit ? `/api/admin/bundles/${gEditingId}` : "/api/admin/bundles";
      const method = isEdit ? "PUT" : "POST";
      const data = await C.adminFetch(url, {
        method,
        body: JSON.stringify(payload),
      });
      C.showToast(data.msg || (isEdit ? "Đã cập nhật Combo!" : "Đã tạo gói Combo mới!"), "success");
      resetForm(true);
      await loadBundles();
    } catch (err) {
      if (!err.isAuthRedirect) {
        C.showToast(err.message || "Không thể lưu gói Combo.", "error");
      }
    } finally {
      if (btn && btn.isConnected) {
        btn.disabled = false;
        btn.innerHTML = origHtml;
      }
    }
  }

  async function handleToggleBundle(bundleId) {
    try {
      const data = await C.adminFetch(`/api/admin/bundles/${bundleId}/toggle`, {
        method: "POST",
        body: JSON.stringify({}),
      });
      C.showToast(data.msg || "Đã cập nhật trạng thái Combo.", "success");
      await loadBundles();
    } catch (err) {
      if (!err.isAuthRedirect) {
        C.showToast(err.message || "Không thể đổi trạng thái Combo.", "error");
      }
    }
  }

  function openDeleteModal(bundle) {
    gPendingDeleteBundle = bundle;
    setText("bundleDeleteTargetName", bundle ? `${bundle.title} (${bundle.slug})` : "");
    C.openModal("bundleDeleteModal");
  }

  async function confirmDeleteBundle() {
    if (!gPendingDeleteBundle) return;
    const targetId = Number(gPendingDeleteBundle.id);
    const btn = document.getElementById("btnConfirmDeleteBundle");
    const origHtml = btn ? btn.innerHTML : "";
    if (btn) {
      btn.disabled = true;
      btn.innerHTML = '<i class="fa-solid fa-spinner fa-spin" aria-hidden="true"></i> Đang xóa...';
    }
    try {
      const data = await C.adminFetch(`/api/admin/bundles/${targetId}`, {
        method: "DELETE",
      });
      C.closeModal("bundleDeleteModal");
      C.showToast(data.msg || "Đã xóa gói Combo.", "success");
      if (gEditingId === targetId) {
        resetForm(true);
      }
      gPendingDeleteBundle = null;
      await loadBundles();
    } catch (err) {
      if (!err.isAuthRedirect) {
        C.showToast(err.message || "Không thể xóa gói Combo.", "error");
      }
    } finally {
      if (btn && btn.isConnected) {
        btn.disabled = false;
        btn.innerHTML = origHtml;
      }
    }
  }

  function bindEvents() {
    const titleEl = document.getElementById("bundleTitle");
    const slugEl = document.getElementById("bundleSlug");
    const origEl = document.getElementById("bundleOriginalPrice");
    const promoEl = document.getElementById("bundlePromoPrice");
    const formEl = document.getElementById("bundleBuilderForm");
    const itemsListEl = document.getElementById("bundleItemsList");
    const tableBodyEl = document.getElementById("bundlesTableBody");
    const pickerModalEl = document.getElementById("bundleServicePickerModal");
    const pickerSearchEl = document.getElementById("bundlePickerSearchInput");
    const pickerPlatformsEl = document.getElementById("bundlePickerPlatforms");
    const pickerListEl = document.getElementById("bundlePickerList");

    titleEl?.addEventListener("input", () => {
      if (!gSlugManuallyEdited && slugEl) {
        slugEl.value = slugifyVi(titleEl.value);
      }
    });
    slugEl?.addEventListener("input", () => {
      gSlugManuallyEdited = Boolean(slugEl.value.trim());
    });
    origEl?.addEventListener("input", () => {
      gOriginalManuallyEdited = true;
      refreshPricingPreview(false);
    });
    promoEl?.addEventListener("input", () => refreshPricingPreview(false));

    document.getElementById("btnRecalcOriginalPrice")?.addEventListener("click", () => {
      gOriginalManuallyEdited = false;
      refreshPricingPreview(true);
    });
    document.getElementById("btnResetBundleForm")?.addEventListener("click", () => resetForm(true));
    document.getElementById("btnCancelEditBundle")?.addEventListener("click", () => resetForm(true));
    document.getElementById("btnReloadBundles")?.addEventListener("click", () => {
      ensureUnifiedCatalogLoaded(true);
      loadBundles();
    });
    document.getElementById("btnConfirmDeleteBundle")?.addEventListener("click", confirmDeleteBundle);

    document.querySelectorAll(".btn-bundle-add-svc").forEach((btn) => {
      btn.addEventListener("click", () => {
        if (gEditorItems.length >= 10) {
          C.showToast("Mỗi Combo chỉ hỗ trợ tối đa 10 dịch vụ.", "warning");
          return;
        }
        gEditorItems.push(buildDefaultItem(btn.dataset.addService));
        renderEditorItems();
      });
    });

    itemsListEl?.addEventListener("change", (ev) => {
      const target = ev.target;
      const idx = Number.parseInt(target?.dataset?.idx ?? "-1", 10);
      if (idx < 0 || idx >= gEditorItems.length) return;

      if (target.classList.contains("js-item-service")) {
        gEditorItems[idx] = buildDefaultItem(target.value);
        renderEditorItems();
        return;
      }
      if (target.classList.contains("js-item-flag")) {
        const field = target.dataset.field;
        if (field) gEditorItems[idx][field] = Boolean(target.checked);
      }
    });

    itemsListEl?.addEventListener("input", (ev) => {
      const target = ev.target;
      if (!target || !target.classList.contains("js-item-field")) return;
      const idx = Number.parseInt(target.dataset.idx ?? "-1", 10);
      const field = target.dataset.field;
      if (idx < 0 || idx >= gEditorItems.length || !field) return;

      if (field === "quantity") {
        const nextQty = Math.max(0, Number(target.value || 0));
        gEditorItems[idx].quantity = nextQty;
        if (
          gEditorItems[idx]._rate_price !== null &&
          gEditorItems[idx]._rate_price !== undefined &&
          nextQty > 0
        ) {
          const recalc = calcLineRetailPrice(
            gEditorItems[idx]._rate_price,
            gEditorItems[idx]._price_per || 1,
            nextQty
          );
          gEditorItems[idx].unit_price = recalc;
          const card = target.closest(".bundle-item-card");
          const priceInp = card ? card.querySelector('input[data-field="unit_price"]') : null;
          if (priceInp) priceInp.value = String(recalc);
          refreshPricingPreview(false);
        }
      } else if (field === "unit_price") {
        gEditorItems[idx].unit_price = Math.max(0, Number(target.value || 0));
        // Manual price override disables auto-recalc on subsequent edits unless repicked
        gEditorItems[idx]._rate_price = null;
        refreshPricingPreview(false);
      } else {
        gEditorItems[idx][field] = target.value;
      }
    });

    itemsListEl?.addEventListener("click", (ev) => {
      const btn = ev.target.closest("button");
      if (!btn) return;
      const idx = Number.parseInt(btn.dataset.idx ?? "-1", 10);
      if (idx < 0 || idx >= gEditorItems.length) return;

      if (btn.classList.contains("js-open-picker")) {
        openServicePickerModal(idx, btn);
      } else if (btn.classList.contains("js-item-remove")) {
        gEditorItems.splice(idx, 1);
        renderEditorItems();
      } else if (btn.classList.contains("js-item-move-up") && idx > 0) {
        const tmp = gEditorItems[idx - 1];
        gEditorItems[idx - 1] = gEditorItems[idx];
        gEditorItems[idx] = tmp;
        renderEditorItems();
      } else if (btn.classList.contains("js-item-move-down") && idx < gEditorItems.length - 1) {
        const tmp = gEditorItems[idx + 1];
        gEditorItems[idx + 1] = gEditorItems[idx];
        gEditorItems[idx] = tmp;
        renderEditorItems();
      }
    });

    // Picker Modal Interactions
    pickerModalEl?.addEventListener("click", (ev) => {
      if (ev.target.closest("[data-picker-close='1']")) {
        closeServicePickerModal();
      }
    });

    document.addEventListener("keydown", (ev) => {
      if (ev.key === "Escape" && gPickerOpen) {
        ev.preventDefault();
        closeServicePickerModal();
      }
    });

    pickerSearchEl?.addEventListener("input", (ev) => {
      gPickerQuery = String(ev.target.value || "");
      gPickerVisibleLimit = PICKER_PAGE_SIZE;
      filterPickerItems();
    });

    pickerPlatformsEl?.addEventListener("click", (ev) => {
      const chip = ev.target.closest(".bundle-picker-chip[data-picker-platform]");
      if (!chip) return;
      gPickerPlatform = chip.getAttribute("data-picker-platform") || "all";
      gPickerVisibleLimit = PICKER_PAGE_SIZE;
      renderPickerPlatformChips();
      filterPickerItems();
    });

    pickerListEl?.addEventListener("click", (ev) => {
      const loadMoreBtn = ev.target.closest(".js-picker-load-more");
      if (loadMoreBtn) {
        gPickerVisibleLimit += PICKER_PAGE_SIZE;
        renderPickerList();
        return;
      }
      const itemBtn = ev.target.closest(".bundle-picker-item[data-picker-idx]");
      if (!itemBtn) return;
      const pickedIdx = Number.parseInt(itemBtn.getAttribute("data-picker-idx") || "-1", 10);
      if (pickedIdx >= 0 && pickedIdx < gPickerCurrentFiltered.length) {
        applyPickedService(gPickerCurrentFiltered[pickedIdx]);
      }
    });

    formEl?.addEventListener("submit", handleSaveBundle);

    document.getElementById("bundleStatusPills")?.addEventListener("click", (ev) => {
      const pill = ev.target.closest(".status-pill");
      if (!pill) return;
      gFilterStatus = String(pill.dataset.status || "all");
      document.querySelectorAll("#bundleStatusPills .status-pill").forEach((el) => {
        el.classList.toggle("active", el === pill);
      });
      loadBundles();
    });

    document.getElementById("bundleSearchInput")?.addEventListener("input", (ev) => {
      gSearchQuery = String(ev.target.value || "").trim();
      clearTimeout(gSearchTimer);
      gSearchTimer = setTimeout(() => loadBundles(), 240);
    });

    tableBodyEl?.addEventListener("click", (ev) => {
      const btn = ev.target.closest("button");
      if (!btn) return;
      const id = Number.parseInt(btn.dataset.id ?? "0", 10);
      if (!id) return;
      const bundle = gBundlesById.get(id);
      if (btn.classList.contains("js-bundle-edit")) {
        populateFormForEdit(bundle);
      } else if (btn.classList.contains("js-bundle-toggle")) {
        handleToggleBundle(id);
      } else if (btn.classList.contains("js-bundle-delete")) {
        openDeleteModal(bundle);
      }
    });
  }

  function init() {
    loadSeedCatalog();
    bindEvents();
    resetForm(true);
    C.registerReloadHandler(() => {
      ensureUnifiedCatalogLoaded(true);
      return loadBundles();
    });
    ensureUnifiedCatalogLoaded(false);
    loadBundles();
  }

  C.registerPage("bundles", init);
  global.DthAdminBundles = {
    reload: loadBundles,
    resetForm,
    openPicker: openServicePickerModal,
    closePicker: closeServicePickerModal,
    refreshPricingPreview,
  };
})(window);
