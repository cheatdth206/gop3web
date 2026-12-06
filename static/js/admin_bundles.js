/* ==========================================================================
   DTH ADMIN — Dynamic Bundle Builder (Phase 17A — Track 1B)
   ========================================================================== */
(function (global) {
  "use strict";

  const C = global.AdminCore;
  if (!C) return;

  const SERVICE_META = {
    hotlike: {
      label: "Tăng Hot",
      icon: "fa-fire text-warning",
      defaultPkgId: "fire",
      defaultName: "Tăng Hot Lửa Liên Quân (2.000 hot)",
      defaultQty: 2000,
      defaultPrice: 10000,
      uid_required: true,
      link_required: false,
      username_required: false,
    },
    chungsuc: {
      label: "Chung Sức LQ",
      icon: "fa-gamepad text-gold",
      defaultPkgId: "goi_340",
      defaultName: "Gói 340 Lượt Chung Sức",
      defaultQty: 340,
      defaultPrice: 20000,
      uid_required: true,
      link_required: false,
      username_required: false,
    },
    locket: {
      label: "Locket Gold",
      icon: "fa-heart text-pink",
      defaultPkgId: "with_dns",
      defaultName: "Locket Gold VIP (Có DNS)",
      defaultQty: 1,
      defaultPrice: 30000,
      uid_required: false,
      link_required: false,
      username_required: true,
    },
    mxh: {
      label: "Mạng Xã Hội",
      icon: "fa-rocket text-cyan",
      defaultPkgId: "",
      defaultName: "Gói Tăng Tương Tác MXH",
      defaultQty: 1000,
      defaultPrice: 15000,
      uid_required: false,
      link_required: true,
      username_required: false,
    },
    premium: {
      label: "Chợ Premium",
      icon: "fa-crown text-gold",
      defaultPkgId: "",
      defaultName: "Tài Khoản Premium Chính Chủ",
      defaultQty: 1,
      defaultPrice: 35000,
      uid_required: false,
      link_required: false,
      username_required: true,
    },
  };

  let gCatalog = { hotlike: [], chungsuc: [], locket: [], mxh: [], premium: [] };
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

  function loadSeedCatalog() {
    const seedEl = document.getElementById("bundleCatalogSeed");
    if (!seedEl) return;
    try {
      const parsed = JSON.parse(seedEl.textContent || "{}");
      if (parsed && typeof parsed === "object") {
        gCatalog = {
          hotlike: Array.isArray(parsed.hotlike) ? parsed.hotlike : [],
          chungsuc: Array.isArray(parsed.chungsuc) ? parsed.chungsuc : [],
          locket: Array.isArray(parsed.locket) ? parsed.locket : [],
          mxh: Array.isArray(parsed.mxh) ? parsed.mxh : [],
          premium: Array.isArray(parsed.premium) ? parsed.premium : [],
        };
      }
    } catch (_) {}
  }

  function slugifyVi(raw) {
    return String(raw || "")
      .replace(/đ/g, "d")
      .replace(/Đ/g, "d")
      .normalize("NFKD")
      .replace(/[\u0300-\u036f]/g, "")
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, "-")
      .replace(/-{2,}/g, "-")
      .replace(/^-+|-+$/g, "")
      .slice(0, 80);
  }

  function setText(id, val) {
    const el = document.getElementById(id);
    if (el) el.textContent = val;
  }

  function buildDefaultItem(serviceType) {
    const stype = SERVICE_META[serviceType] ? serviceType : "hotlike";
    const meta = SERVICE_META[stype];
    const presets = gCatalog[stype] || [];
    if (presets.length > 0) {
      const p = presets[0];
      return {
        service_type: stype,
        package_id: String(p.package_id || meta.defaultPkgId),
        package_type: String(p.package_type || ""),
        package_name: String(p.package_name || meta.defaultName),
        quantity: Math.max(1, Number(p.quantity || meta.defaultQty)),
        unit_price: Math.max(0, Number(p.unit_price || meta.defaultPrice)),
        uid_required: Boolean(p.uid_required ?? meta.uid_required),
        link_required: Boolean(p.link_required ?? meta.link_required),
        username_required: Boolean(p.username_required ?? meta.username_required),
      };
    }
    return {
      service_type: stype,
      package_id: meta.defaultPkgId,
      package_type: stype === "hotlike" || stype === "locket" ? meta.defaultPkgId : "",
      package_name: meta.defaultName,
      quantity: meta.defaultQty,
      unit_price: meta.defaultPrice,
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

  function refreshPricingPreview(forceOriginalSync = false) {
    const origInput = document.getElementById("bundleOriginalPrice");
    const promoInput = document.getElementById("bundlePromoPrice");
    const box = document.getElementById("bundleSavingsBox");

    const computedOrig = sumItemsOriginalPrice();
    if (origInput && (forceOriginalSync || !gOriginalManuallyEdited)) {
      origInput.value = String(computedOrig);
    }

    const origVal = Math.max(0, Math.round(Number(origInput?.value || 0)));
    const promoVal = Math.max(0, Math.round(Number(promoInput?.value || 0)));
    const savings = Math.max(0, origVal - promoVal);
    const pct = origVal > 0 && savings > 0 ? Math.min(99, Math.round((savings * 100) / origVal)) : 0;

    setText("bundleSavingsPct", pct > 0 ? `-${pct}%` : "0%");
    if (promoVal > 0 && origVal > 0 && promoVal > origVal) {
      setText("bundleSavingsAmount", "Lưu ý: Giá Combo đang cao hơn giá gốc");
      if (box) {
        box.classList.remove("is-neutral");
        box.classList.add("is-warning");
      }
    } else if (savings > 0) {
      setText("bundleSavingsAmount", `Tiết kiệm: ${C.formatVND(savings)}`);
      if (box) {
        box.classList.remove("is-neutral", "is-warning");
      }
    } else {
      setText("bundleSavingsAmount", "Tiết kiệm: 0đ");
      if (box) {
        box.classList.remove("is-warning");
        box.classList.add("is-neutral");
      }
    }
  }

  function buildPresetOptionsHtml(serviceType, currentPkgId) {
    const presets = gCatalog[serviceType] || [];
    if (!presets.length) {
      return '<option value="">-- Nhập thủ công bên dưới --</option>';
    }
    const opts = ['<option value="">-- Chọn nhanh gói có sẵn --</option>'];
    presets.forEach((p, idx) => {
      const selected = String(p.package_id) === String(currentPkgId) ? " selected" : "";
      const label = `${p.package_name || p.package_id} (${C.formatVND(p.unit_price || 0)})`;
      opts.push(`<option value="${idx}"${selected}>${C.escapeHtml(label)}</option>`);
    });
    return opts.join("");
  }

  function renderEditorItems() {
    const container = document.getElementById("bundleItemsList");
    if (!container) return;

    if (!gEditorItems.length) {
      container.innerHTML =
        '<div class="bundle-items-empty"><i class="fa-solid fa-cubes-stacked"></i> Chưa có dịch vụ nào trong Combo. Bấm nút <strong>Thêm dịch vụ lẻ</strong> ở trên để bắt đầu ghép gói.</div>';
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

        return `
          <div class="bundle-item-card" data-item-index="${idx}">
            <div class="bundle-item-head">
              <div class="bundle-item-badge">
                <span class="bundle-item-idx">#${idx + 1}</span>
                <i class="fa-solid ${meta.icon}"></i>
                <span>${C.escapeHtml(meta.label)}</span>
              </div>
              <div class="bundle-item-tools">
                <button type="button" class="btn-sm btn-secondary js-item-move-up" data-idx="${idx}" ${idx === 0 ? "disabled" : ""} aria-label="Đưa dịch vụ lên trên" title="Lên trên">
                  <i class="fa-solid fa-arrow-up"></i>
                </button>
                <button type="button" class="btn-sm btn-secondary js-item-move-down" data-idx="${idx}" ${idx === gEditorItems.length - 1 ? "disabled" : ""} aria-label="Đưa dịch vụ xuống dưới" title="Xuống dưới">
                  <i class="fa-solid fa-arrow-down"></i>
                </button>
                <button type="button" class="btn-sm btn-delete js-item-remove" data-idx="${idx}" aria-label="Xóa dịch vụ này" title="Xóa khỏi Combo">
                  <i class="fa-solid fa-trash-can"></i>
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
                <label class="bundle-field-label">Chọn nhanh từ danh mục</label>
                <select class="admin-select js-item-preset" data-idx="${idx}">
                  ${buildPresetOptionsHtml(stype, item.package_id)}
                </select>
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
            return `<span class="bundle-svc-pill"><i class="fa-solid ${meta.icon}"></i><span>${C.escapeHtml(it.package_name || meta.label)}${C.escapeHtml(qtyLabel)}</span></span>`;
          })
          .join("");

        const orig = Number(b.original_price || 0);
        const promo = Number(b.promo_price || 0);
        const savAmt = Number(b.savings_amount ?? b.savings ?? Math.max(0, orig - promo));
        const savPct = Number(b.savings_pct ?? b.discount_pct ?? 0);
        const isActive = Boolean(b.is_active);
        const statusHtml = isActive
          ? '<span class="bundle-status-pill is-active"><i class="fa-solid fa-circle-check"></i> Đang bán</span>'
          : '<span class="bundle-status-pill is-inactive"><i class="fa-solid fa-eye-slash"></i> Tạm ẩn</span>';

        const descHtml = b.description
          ? `<div class="bundle-desc-snippet" title="${C.escapeHtml(b.description)}">${C.escapeHtml(b.description)}</div>`
          : "";

        return `
          <tr data-bundle-id="${b.id}">
            <td data-label="Combo">
              <div style="font-weight:700;color:var(--admin-text);">${C.escapeHtml(b.title)}</div>
              <div style="margin-top:4px;">
                <span class="bundle-slug-chip"><i class="fa-solid fa-link"></i> ${C.escapeHtml(b.slug)}</span>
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
              ${
                savAmt > 0
                  ? `<span class="bundle-savings-pill">-${savPct}% (${C.escapeHtml(C.formatVND(savAmt))})</span>`
                  : '<span class="text-muted">0đ</span>'
              }
            </td>
            <td class="col-nowrap" data-label="Trạng thái">
              ${statusHtml}
              <div class="text-muted" style="font-size:0.72rem;margin-top:4px;">Ưu tiên: #${Number(b.sort_order || 0)}</div>
            </td>
            <td class="col-nowrap" data-label="Hành động">
              <div class="bundle-action-row">
                <button type="button" class="btn-sm btn-secondary js-bundle-edit" data-id="${b.id}" title="Chỉnh sửa Combo">
                  <i class="fa-solid fa-pen"></i> Sửa
                </button>
                <button type="button" class="btn-sm btn-secondary js-bundle-toggle" data-id="${b.id}" title="${isActive ? "Tạm ẩn Combo" : "Mở bán lại Combo"}">
                  <i class="fa-solid ${isActive ? "fa-eye-slash text-warning" : "fa-eye text-emerald"}"></i> ${isActive ? "Ẩn" : "Bật"}
                </button>
                <button type="button" class="btn-sm btn-delete js-bundle-delete" data-id="${b.id}" title="Xóa gói Combo">
                  <i class="fa-solid fa-trash-can"></i> Xóa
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
      heading.innerHTML = '<i class="fa-solid fa-wand-magic-sparkles text-gold"></i> Tạo Gói Combo Ưu Đãi Mới';
    }
    if (saveBtn) {
      saveBtn.innerHTML = '<i class="fa-solid fa-floppy-disk"></i> Lưu &amp; Tạo Gói Combo';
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
      heading.innerHTML = '<i class="fa-solid fa-pen-to-square text-cyan"></i> Chỉnh Sửa Gói Combo';
    }
    if (saveBtn) {
      saveBtn.innerHTML = '<i class="fa-solid fa-check"></i> Cập Nhật Gói Combo';
    }

    gEditorItems = (Array.isArray(bundle.items) ? bundle.items : []).map((it) => ({
      service_type: SERVICE_META[it.service_type] ? it.service_type : "hotlike",
      package_id: String(it.package_id || ""),
      package_type: String(it.package_type || ""),
      package_name: String(it.package_name || ""),
      quantity: Math.max(1, Number(it.quantity || 1)),
      unit_price: Math.max(0, Number(it.unit_price || 0)),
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
        gCatalog = {
          hotlike: Array.isArray(data.catalog.hotlike) ? data.catalog.hotlike : gCatalog.hotlike,
          chungsuc: Array.isArray(data.catalog.chungsuc) ? data.catalog.chungsuc : gCatalog.chungsuc,
          locket: Array.isArray(data.catalog.locket) ? data.catalog.locket : gCatalog.locket,
          mxh: Array.isArray(data.catalog.mxh) ? data.catalog.mxh : gCatalog.mxh,
          premium: Array.isArray(data.catalog.premium) ? data.catalog.premium : gCatalog.premium,
        };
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
      btn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Đang lưu...';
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
      btn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Đang xóa...';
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
    document.getElementById("btnReloadBundles")?.addEventListener("click", () => loadBundles());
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
      if (target.classList.contains("js-item-preset")) {
        const pIdx = Number.parseInt(target.value, 10);
        const stype = gEditorItems[idx].service_type;
        const preset = (gCatalog[stype] || [])[pIdx];
        if (preset) {
          gEditorItems[idx] = {
            ...gEditorItems[idx],
            package_id: String(preset.package_id || ""),
            package_type: String(preset.package_type || ""),
            package_name: String(preset.package_name || ""),
            quantity: Math.max(1, Number(preset.quantity || 1)),
            unit_price: Math.max(0, Number(preset.unit_price || 0)),
            uid_required: Boolean(preset.uid_required),
            link_required: Boolean(preset.link_required),
            username_required: Boolean(preset.username_required),
          };
          renderEditorItems();
        }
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

      if (field === "quantity" || field === "unit_price") {
        gEditorItems[idx][field] = Math.max(0, Number(target.value || 0));
        if (field === "unit_price") refreshPricingPreview(false);
      } else {
        gEditorItems[idx][field] = target.value;
      }
    });

    itemsListEl?.addEventListener("click", (ev) => {
      const btn = ev.target.closest("button");
      if (!btn) return;
      const idx = Number.parseInt(btn.dataset.idx ?? "-1", 10);
      if (idx < 0 || idx >= gEditorItems.length) return;

      if (btn.classList.contains("js-item-remove")) {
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
    C.registerReloadHandler(loadBundles);
    loadBundles();
  }

  C.registerPage("bundles", init);
  global.DthAdminBundles = { reload: loadBundles, resetForm };
})(window);
