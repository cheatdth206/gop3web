/* ==========================================================================
   DTH ADMIN - GiftCode Campaign & Multi-Service Builder Module
   ========================================================================== */
(function () {
  "use strict";

  const C = window.AdminCore;
  if (!C) return;

  let gCampaigns = [];
  let gCatalog = { hotlike: [], chungsuc: [], locket: [], mxh: [], premium: [] };
  let gStatusFilter = "ALL";
  let gCreateMode = "single";
  let gSelectedIds = new Set();
  let gSearchTimer = null;
  let gActiveRedemptionGcId = null;

  const SVC_LABELS = {
    hotlike: { icon: "🔥", label: "Tăng Hot LQ" },
    locket: { icon: "💛", label: "Locket Gold" },
    mxh: { icon: "🚀", label: "Mạng Xã Hội" },
    chungsuc: { icon: "🎮", label: "Chung Sức LQ" },
    premium: { icon: "👑", label: "Chợ Premium" },
  };

  function buildShareUrl(code) {
    return `${window.location.origin}/?giftcode=${encodeURIComponent(code)}`;
  }

  function updateSummaryKPIs(summary = {}) {
    const set = (id, val) => {
      const el = document.getElementById(id);
      if (el) el.textContent = Number(val || 0).toLocaleString("vi-VN");
    };
    set("gcStatActive", summary.active_campaigns);
    set("gcStatRemaining", summary.total_remaining_uses);
    set("gcStatUsed", summary.total_redemptions);
    set("gcStatClosed", summary.closed_campaigns);
  }

  function syncBulkStrip() {
    const strip = document.getElementById("gcBulkStrip");
    const cntEl = document.getElementById("gcSelectedCount");
    const selAll = document.getElementById("gcSelectAllCb");
    if (cntEl) cntEl.textContent = String(gSelectedIds.size);
    if (strip) {
      strip.hidden = gSelectedIds.size === 0;
      strip.style.display = gSelectedIds.size === 0 ? "none" : "";
    }
    if (selAll) {
      const cbs = Array.from(document.querySelectorAll(".gc-row-cb"));
      selAll.checked = cbs.length > 0 && cbs.every((c) => c.checked);
    }
  }

  function statusPillHtml(gc) {
    const sc = String(gc.status_code || "ACTIVE").toUpperCase();
    let cls = "status-completed";
    if (sc === "EXHAUSTED") cls = "status-pending";
    else if (sc === "PAUSED" || sc === "EXPIRED") cls = "status-failed";
    return `<span class="admin-status-pill ${cls}">${C.escapeHtml(gc.status_label || sc)}</span>`;
  }

  function renderTable() {
    const tbody = document.getElementById("giftCodesTableBody");
    if (!tbody) return;

    const q = String(document.getElementById("gcSearchInput")?.value || "").trim().toLowerCase();
    const filtered = gCampaigns.filter((gc) => {
      if (gStatusFilter === "ACTIVE" && gc.status_code !== "ACTIVE") return false;
      if (gStatusFilter === "EXHAUSTED" && gc.status_code !== "EXHAUSTED") return false;
      if (gStatusFilter === "PAUSED" && !["PAUSED", "EXPIRED"].includes(gc.status_code)) return false;
      if (!q) return true;
      const hay = [
        gc.code,
        gc.title,
        gc.note,
        ...(gc.rewards || []).map((r) => `${r.service_type} ${r.package_name} ${r.custom_label}`),
      ]
        .join(" ")
        .toLowerCase();
      return hay.includes(q);
    });

    if (!filtered.length) {
      tbody.innerHTML = '<tr><td colspan="6" class="text-center text-muted" data-label="Trạng thái">Chưa có mã GiftCode nào phù hợp bộ lọc.</td></tr>';
      syncBulkStrip();
      return;
    }

    tbody.innerHTML = filtered
      .map((gc) => {
        const checked = gSelectedIds.has(gc.id) ? "checked" : "";
        const maxU = Math.max(1, Number(gc.max_uses || 0));
        const usedU = Number(gc.used_count || 0);
        const remU = Number(gc.remaining_uses || 0);
        const pct = Math.min(100, Math.round((usedU * 100) / maxU));
        const shareUrl = buildShareUrl(gc.code);

        const chips = (gc.rewards || [])
          .map((r) => {
            const meta = SVC_LABELS[r.service_type] || { icon: "🎁", label: r.service_type };
            const qTxt = Number(r.quantity || 1) > 1 ? ` ×${Number(r.quantity).toLocaleString("vi-VN")}` : "";
            return `<span class="gc-svc-chip">${meta.icon} ${C.escapeHtml(r.custom_label || r.package_name)}${C.escapeHtml(qTxt)}</span>`;
          })
          .join("");

        const modeTag = gc.reward_mode === "ALL_SERVICES" ? "🎁 Combo tất cả" : "✨ Chọn 1";
        const lockTags = [
          gc.one_per_ip ? "1 IP" : "",
          gc.one_per_target ? "1 UID" : "",
          gc.is_restricted ? `🔒 ${gc.allowed_targets_count} người chỉ định` : "🌐 Công khai",
        ]
          .filter(Boolean)
          .join(" • ");

        return `
          <tr data-gc-id="${gc.id}">
            <td data-label="Chọn"><input type="checkbox" class="gc-row-cb" value="${gc.id}" ${checked} aria-label="Chọn ${C.escapeHtml(gc.code)}"></td>
            <td data-label="Mã GiftCode & Link">
              <div class="gc-code-cell">
                <code class="voucher-code-pill">${C.escapeHtml(gc.code)}</code>
                <button type="button" class="copy-mini-btn" data-copy-text="${C.escapeHtml(gc.code)}" data-copy-msg="Đã copy mã ${C.escapeHtml(gc.code)}!" title="Copy mã">
                  <i class="fa-regular fa-copy"></i>
                </button>
                <button type="button" class="copy-mini-btn" data-copy-text="${C.escapeHtml(shareUrl)}" data-copy-msg="Đã copy link nhận quà ${C.escapeHtml(gc.code)}!" title="Copy Link Nhận Quà">
                  <i class="fa-solid fa-link text-cyan"></i>
                </button>
              </div>
              <div class="gc-row-title">${C.escapeHtml(gc.title)}</div>
              <small class="text-dim">${C.escapeHtml(modeTag)} • ${C.escapeHtml(lockTags)}</small>
            </td>
            <td data-label="Dịch Vụ Được Tặng">
              <div class="gc-service-chips">${chips || '<span class="text-dim">—</span>'}</div>
            </td>
            <td data-label="Tiến Độ & Cộng/Trừ Lượt">
              <div class="gc-usage-meta font-mono">
                <strong>${usedU.toLocaleString("vi-VN")} / ${Number(gc.max_uses || 0).toLocaleString("vi-VN")}</strong>
                <span class="text-emerald">(Còn ${remU.toLocaleString("vi-VN")})</span>
              </div>
              <div class="gc-mini-bar"><div class="gc-mini-bar-fill" style="width:${pct}%;"></div></div>
              <div class="gc-adjust-strip">
                <button type="button" class="btn-gc-step is-minus" data-quick-adjust="${gc.id}" data-delta="-10" title="Trừ 10 lượt">-10</button>
                <button type="button" class="btn-gc-step is-minus" data-quick-adjust="${gc.id}" data-delta="-1" title="Trừ 1 lượt">-1</button>
                <button type="button" class="btn-gc-step is-plus" data-quick-adjust="${gc.id}" data-delta="1" title="Cộng 1 lượt">+1</button>
                <button type="button" class="btn-gc-step is-plus" data-quick-adjust="${gc.id}" data-delta="10" title="Cộng 10 lượt">+10</button>
                <button type="button" class="btn-gc-step" data-open-adjust="${gc.id}" title="Nhập số cộng/trừ tuỳ chỉnh"><i class="fa-solid fa-sliders"></i></button>
              </div>
            </td>
            <td data-label="Trạng Thái">
              ${statusPillHtml(gc)}
              ${gc.expires_at ? `<div class="text-dim" style="font-size:0.72rem;margin-top:4px;">HSD: ${C.escapeHtml(gc.expires_at)}</div>` : ""}
            </td>
            <td data-label="Thao Tác" class="col-nowrap">
              <div class="inline-action-row">
                <button type="button" class="btn-sm btn-push" data-open-redemptions="${gc.id}" title="Xem danh sách người đã nhận & quản lý IP">
                  <i class="fa-solid fa-users"></i> ${usedU}
                </button>
                <button type="button" class="btn-sm btn-secondary" data-edit-gc="${gc.id}" title="Sửa dịch vụ / cài đặt">
                  <i class="fa-solid fa-pen"></i>
                </button>
                <button type="button" class="btn-sm btn-secondary" data-toggle-gc="${gc.id}" title="${gc.is_active ? "Tạm khóa mã" : "Mở lại mã"}">
                  <i class="fa-solid ${gc.is_active ? "fa-pause text-warning" : "fa-play text-emerald"}"></i>
                </button>
                <button type="button" class="btn-sm btn-danger" data-delete-gc="${gc.id}" title="Xóa GiftCode">
                  <i class="fa-solid fa-trash"></i>
                </button>
              </div>
            </td>
          </tr>
        `;
      })
      .join("");
    syncBulkStrip();
  }

  async function loadGiftCodes() {
    try {
      const data = await C.adminFetch("/api/admin/giftcodes");
      gCampaigns = Array.isArray(data.giftcodes) ? data.giftcodes : [];
      if (data.catalog && typeof data.catalog === "object") {
        gCatalog = data.catalog;
      }
      updateSummaryKPIs(data.summary || {});
      renderTable();
    } catch (err) {
      if (!err.isAuthRedirect) C.showToast(err.message || "Không thể tải danh sách GiftCode.", "error");
    }
  }

  // ---------- Dynamic Multi-Service Reward Builder ----------
  function buildPackageOptionsHtml(serviceType, selectedPkgId, searchQuery = "") {
    const list = Array.isArray(gCatalog[serviceType]) ? gCatalog[serviceType] : [];
    const q = String(searchQuery || "").trim().toLowerCase();
    const filtered = q
      ? list.filter((p) => `${p.package_id} ${p.package_name}`.toLowerCase().includes(q))
      : list;
    const opts = filtered
      .slice(0, 80)
      .map((p) => {
        const sel = String(p.package_id) === String(selectedPkgId) ? "selected" : "";
        return `<option value="${C.escapeHtml(p.package_id)}" data-default-qty="${Number(p.default_quantity || 1)}" data-pkg-name="${C.escapeHtml(p.package_name)}" ${sel}>${C.escapeHtml(p.package_name)}</option>`;
      })
      .join("");
    const customSelected = selectedPkgId && !filtered.some((p) => String(p.package_id) === String(selectedPkgId));
    return (
      opts +
      (customSelected
        ? `<option value="${C.escapeHtml(selectedPkgId)}" selected>${C.escapeHtml(selectedPkgId)}</option>`
        : "") +
      (!filtered.length ? '<option value="custom">Gói tuỳ chỉnh</option>' : "")
    );
  }

  function addRewardBuilderRow(prefill = {}) {
    const container = document.getElementById("gcBuilderRows");
    if (!container) return;
    const st = String(prefill.service_type || "hotlike").toLowerCase();
    const firstPkg = (gCatalog[st] || [])[0] || { package_id: "fire", package_name: "Hot Lửa Liên Quân", default_quantity: 2000 };
    const pkgId = prefill.package_id || firstPkg.package_id || "";
    const qty = Number(prefill.quantity || firstPkg.default_quantity || 1);
    const label = prefill.custom_label || prefill.package_name || firstPkg.package_name || "";

    const row = document.createElement("div");
    row.className = "gc-builder-row";
    row.dataset.itemId = prefill.item_id || "";
    row.innerHTML = `
      <select class="admin-select gc-b-svc" aria-label="Loại dịch vụ">
        <option value="hotlike" ${st === "hotlike" ? "selected" : ""}>🔥 Tăng Hot LQ</option>
        <option value="locket" ${st === "locket" ? "selected" : ""}>💛 Locket Gold</option>
        <option value="mxh" ${st === "mxh" ? "selected" : ""}>🚀 Mạng Xã Hội</option>
        <option value="chungsuc" ${st === "chungsuc" ? "selected" : ""}>🎮 Chung Sức LQ</option>
        <option value="premium" ${st === "premium" ? "selected" : ""}>👑 Chợ Premium</option>
      </select>
      <div class="gc-b-pkg-wrap">
        <input type="text" class="admin-input admin-input-sm gc-b-pkg-search" placeholder="Lọc nhanh gói MXH/ID..." ${st === "mxh" ? "" : "hidden"}>
        <select class="admin-select gc-b-pkg" aria-label="Chọn gói dịch vụ">
          ${buildPackageOptionsHtml(st, pkgId)}
        </select>
      </div>
      <input type="number" class="admin-input font-mono gc-b-qty" min="1" value="${qty}" title="Số lượng tặng (VD: 2000 hot / 1000 view)" placeholder="SL">
      <input type="text" class="admin-input gc-b-label" value="${C.escapeHtml(label)}" placeholder="Nhãn hiển thị cho khách...">
      <button type="button" class="btn-sm btn-danger gc-b-remove" title="Xóa dòng dịch vụ này"><i class="fa-solid fa-xmark"></i></button>
    `;

    const svcSel = row.querySelector(".gc-b-svc");
    const pkgSearch = row.querySelector(".gc-b-pkg-search");
    const pkgSel = row.querySelector(".gc-b-pkg");
    const qtyInp = row.querySelector(".gc-b-qty");
    const lblInp = row.querySelector(".gc-b-label");

    const syncDefaultsFromSelectedPkg = () => {
      const opt = pkgSel.options[pkgSel.selectedIndex];
      if (!opt) return;
      const defQty = Number(opt.getAttribute("data-default-qty") || 1);
      const pName = opt.getAttribute("data-pkg-name") || opt.textContent || "";
      if (qtyInp) qtyInp.value = defQty;
      if (lblInp) lblInp.value = pName;
    };

    svcSel.addEventListener("change", () => {
      const nextSvc = svcSel.value;
      pkgSearch.hidden = nextSvc !== "mxh";
      pkgSearch.value = "";
      pkgSel.innerHTML = buildPackageOptionsHtml(nextSvc, "");
      syncDefaultsFromSelectedPkg();
    });

    pkgSearch.addEventListener("input", () => {
      pkgSel.innerHTML = buildPackageOptionsHtml(svcSel.value, pkgSel.value, pkgSearch.value);
    });

    pkgSel.addEventListener("change", syncDefaultsFromSelectedPkg);
    row.querySelector(".gc-b-remove").addEventListener("click", () => {
      if (container.querySelectorAll(".gc-builder-row").length <= 1) {
        C.showToast("GiftCode cần ít nhất 1 dịch vụ tặng!", "warning");
        return;
      }
      row.remove();
    });

    container.appendChild(row);
  }

  function collectBuilderRewards() {
    const rows = Array.from(document.querySelectorAll("#gcBuilderRows .gc-builder-row"));
    return rows.map((row, idx) => {
      const st = row.querySelector(".gc-b-svc")?.value || "hotlike";
      const pkgSel = row.querySelector(".gc-b-pkg");
      const opt = pkgSel && pkgSel.options[pkgSel.selectedIndex];
      const pkgId = pkgSel?.value || "";
      const pkgName = (opt && (opt.getAttribute("data-pkg-name") || opt.textContent)) || pkgId;
      const qty = Math.max(1, Math.round(Number(row.querySelector(".gc-b-qty")?.value || 1)));
      const label = String(row.querySelector(".gc-b-label")?.value || "").trim() || pkgName;
      return {
        item_id: row.dataset.itemId || `rw_${idx + 1}_${Date.now().toString(36)}`,
        service_type: st,
        package_id: pkgId,
        package_name: pkgName,
        quantity: qty,
        custom_label: label,
      };
    });
  }

  function setCreateMode(mode) {
    gCreateMode = mode === "batch" ? "batch" : "single";
    document.querySelectorAll("#gcCreateModeTabs [data-gc-mode]").forEach((b) => {
      b.classList.toggle("active", b.getAttribute("data-gc-mode") === gCreateMode);
    });
    const singleRow = document.getElementById("gcSingleCodeRow");
    const batchRow = document.getElementById("gcBatchCodeRow");
    if (singleRow) {
      singleRow.hidden = gCreateMode === "batch";
      singleRow.style.display = gCreateMode === "batch" ? "none" : "";
    }
    if (batchRow) {
      batchRow.hidden = gCreateMode !== "batch";
      batchRow.style.display = gCreateMode !== "batch" ? "none" : "";
    }
  }

  function openEditorModal(editGc = null) {
    const isEdit = Boolean(editGc);
    const editIdEl = document.getElementById("gcEditIdInput");
    if (editIdEl) editIdEl.value = isEdit ? String(editGc.id) : "";
    const titleEl = document.getElementById("modalGcEditorTitle");
    if (titleEl) {
      titleEl.innerHTML = isEdit
        ? `<i class="fa-solid fa-pen text-cyan"></i> Sửa GiftCode <code>${C.escapeHtml(editGc.code)}</code>`
        : '<i class="fa-solid fa-gifts text-pink"></i> Tạo GiftCode Quà Tặng Mới';
    }

    const modeTabs = document.getElementById("gcCreateModeTabs");
    if (modeTabs) {
      modeTabs.hidden = isEdit;
      modeTabs.style.display = isEdit ? "none" : "";
    }
    const batchBox = document.getElementById("gcBatchCreatedBox");
    if (batchBox) {
      batchBox.hidden = true;
      batchBox.style.display = "none";
    }

    setCreateMode("single");
    const codeInp = document.getElementById("gcCodeInput");
    if (codeInp) {
      codeInp.value = isEdit ? editGc.code : "";
      codeInp.disabled = isEdit;
    }
    const genBtn = document.getElementById("btnGenRandomGcCode");
    if (genBtn) genBtn.disabled = isEdit;

    const setVal = (id, v) => { const el = document.getElementById(id); if (el) el.value = v; };
    const setChk = (id, v) => { const el = document.getElementById(id); if (el) el.checked = v; };
    setVal("gcMaxUsesInput", isEdit ? editGc.max_uses : 50);
    setVal("gcTitleInput", isEdit ? editGc.title : "Quà Tặng Tri Ân Cuối Tuần DTHub");
    setVal("gcRewardModeSelect", isEdit ? editGc.reward_mode : "CHOOSE_ONE");
    setChk("gcOnePerIpCheck", isEdit ? Boolean(editGc.one_per_ip) : true);
    setChk("gcOnePerTargetCheck", isEdit ? Boolean(editGc.one_per_target) : true);
    setChk("gcAutoFulfillCheck", isEdit ? Boolean(editGc.auto_fulfill) : true);
    setVal("gcExpiresAtInput", isEdit ? (editGc.expires_at_iso || "") : "");
    setVal("gcNoteInput", isEdit ? (editGc.note || "") : "");
    setVal("gcAllowedTargetsInput", isEdit
      ? (Array.isArray(editGc.allowed_targets) ? editGc.allowed_targets.join("\n") : "")
      : "");

    const rowsEl = document.getElementById("gcBuilderRows");
    if (rowsEl) rowsEl.innerHTML = "";
    if (isEdit && Array.isArray(editGc.rewards) && editGc.rewards.length) {
      editGc.rewards.forEach((rw) => addRewardBuilderRow(rw));
    } else {
      addRewardBuilderRow({ service_type: "hotlike", package_id: "fire", quantity: 2000, custom_label: "Tặng 2.000 Hot Lửa Liên Quân" });
    }

    C.openModal("modalGiftCodeEditor");
  }

  async function saveEditorForm(e) {
    e.preventDefault();
    const editId = String(document.getElementById("gcEditIdInput")?.value || "").trim();
    const rewards = collectBuilderRewards();
    if (!rewards.length) {
      C.showToast("Vui lòng thêm ít nhất 1 dịch vụ tặng!", "warning");
      return;
    }

    const payload = {
      title: document.getElementById("gcTitleInput")?.value?.trim() || "Quà Tặng Từ DTHub",
      reward_mode: document.getElementById("gcRewardModeSelect")?.value || "CHOOSE_ONE",
      rewards,
      one_per_ip: Boolean(document.getElementById("gcOnePerIpCheck")?.checked),
      one_per_target: Boolean(document.getElementById("gcOnePerTargetCheck")?.checked),
      auto_fulfill: Boolean(document.getElementById("gcAutoFulfillCheck")?.checked),
      expires_at: document.getElementById("gcExpiresAtInput")?.value || "",
      note: document.getElementById("gcNoteInput")?.value?.trim() || "",
      allowed_targets: document.getElementById("gcAllowedTargetsInput")?.value || "",
    };

    if (editId) {
      payload.max_uses = Number(document.getElementById("gcMaxUsesInput")?.value || 1);
    } else if (gCreateMode === "batch") {
      payload.mode = "batch";
      payload.prefix = document.getElementById("gcBatchPrefixInput")?.value?.trim() || "EVENT-";
      payload.batch_count = Number(document.getElementById("gcBatchCountInput")?.value || 10);
      payload.max_uses = Number(document.getElementById("gcBatchMaxUsesInput")?.value || 1);
    } else {
      payload.mode = "single";
      payload.code = document.getElementById("gcCodeInput")?.value?.trim().toUpperCase() || "";
      payload.max_uses = Number(document.getElementById("gcMaxUsesInput")?.value || 50);
    }

    const btn = document.getElementById("btnSaveGiftCode");
    const orig = btn ? btn.innerHTML : "";
    if (btn) {
      btn.disabled = true;
      btn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Đang lưu...';
    }
    try {
      const url = editId ? `/api/admin/giftcodes/${editId}` : "/api/admin/giftcodes";
      const method = editId ? "PUT" : "POST";
      const data = await C.adminFetch(url, { method, body: JSON.stringify(payload) });
      C.showToast(data.msg || "Đã lưu GiftCode thành công!", "success");
      await loadGiftCodes();

      if (!editId && data.mode === "batch" && Array.isArray(data.created_codes) && data.created_codes.length) {
        const box = document.getElementById("gcBatchCreatedBox");
        const ta = document.getElementById("gcBatchCreatedTextarea");
        if (ta) ta.value = data.created_codes.join("\n");
        if (box) {
          box.hidden = false;
          box.style.display = "";
        }
      } else {
        C.closeModal("modalGiftCodeEditor");
      }
    } catch (err) {
      if (!err.isAuthRedirect) C.showToast(err.message || "Không thể lưu GiftCode.", "error");
    } finally {
      if (btn) {
        btn.disabled = false;
        btn.innerHTML = orig;
      }
    }
  }

  // ---------- Quick & Custom Adjust Uses ----------
  async function adjustUses(gcId, body) {
    try {
      const data = await C.adminFetch(`/api/admin/giftcodes/${gcId}/adjust-uses`, {
        method: "POST",
        body: JSON.stringify(body),
      });
      C.showToast(data.msg || "Đã cập nhật số lượt dùng!", "success");
      await loadGiftCodes();
      return true;
    } catch (err) {
      if (!err.isAuthRedirect) C.showToast(err.message || "Không thể điều chỉnh lượt dùng.", "error");
      return false;
    }
  }

  function openAdjustUsesModal(gc) {
    const idEl = document.getElementById("gcAdjustIdInput");
    const codeEl = document.getElementById("gcAdjustCodeDisplay");
    const statsEl = document.getElementById("gcAdjustStatsDisplay");
    const deltaEl = document.getElementById("gcAdjustDeltaInput");
    if (idEl) idEl.value = String(gc.id);
    if (codeEl) codeEl.textContent = gc.code;
    if (statsEl) statsEl.textContent = `${gc.used_count} / ${gc.max_uses} (Còn ${gc.remaining_uses} suất)`;
    if (deltaEl) deltaEl.value = "10";
    C.openModal("modalAdjustUses");
  }

  // ---------- Redemptions & Allowed Targets Modal ----------
  async function openRedemptionsModal(gcId) {
    gActiveRedemptionGcId = gcId;
    const body = document.getElementById("gcRedemptionsModalBody");
    if (body) body.innerHTML = '<div class="text-center text-muted" style="padding:20px;">Đang tải danh sách người đã nhận...</div>';
    C.openModal("modalGiftCodeRedemptions");

    try {
      const data = await C.adminFetch(`/api/admin/giftcodes/${gcId}/redemptions`);
      const gc = data.giftcode || {};
      const reds = Array.isArray(data.redemptions) ? data.redemptions : [];
      const allowed = Array.isArray(gc.allowed_targets) ? gc.allowed_targets : [];

      const rowsHtml = reds.length
        ? reds
            .map((r) => {
              const oids = (r.created_order_ids || []).map((id) => `<code>#${C.escapeHtml(id)}</code>`).join(", ") || "—";
              const rws = (r.selected_rewards || []).map((x) => C.escapeHtml(x.custom_label || x.package_name || "")).join(", ");
              return `
                <tr>
                  <td data-label="Địa chỉ IP"><code class="font-mono">${C.escapeHtml(r.client_ip)}</code></td>
                  <td data-label="SĐT Zalo">${C.escapeHtml(r.zalo_phone || "—")}</td>
                  <td data-label="Mục tiêu nhận"><code style="word-break:break-all;">${C.escapeHtml(r.targets_summary || "—")}</code></td>
                  <td data-label="Quà & Mã đơn">
                    <div>${rws || "—"}</div>
                    <small>${oids}</small>
                  </td>
                  <td data-label="Thời gian" class="col-nowrap">${C.escapeHtml(r.redeemed_at || "")}</td>
                  <td data-label="Gỡ IP">
                    <button type="button" class="btn-sm btn-danger" data-remove-redemption="${r.id}" data-gc-id="${gc.id}" title="Gỡ lượt IP này để khách nhận lại">
                      <i class="fa-solid fa-trash"></i> Gỡ lượt IP
                    </button>
                  </td>
                </tr>
              `;
            })
            .join("")
        : '<tr><td colspan="6" class="text-center text-muted">Chưa có khách hàng nào nhận GiftCode này.</td></tr>';

      body.innerHTML = `
        <div class="topup-voucher-summary" style="margin-bottom:14px;">
          <div class="topup-summary-row">
            <span class="topup-summary-label">Mã GiftCode: <code class="voucher-code-pill">${C.escapeHtml(gc.code)}</code></span>
            <strong class="font-mono">Đã nhận: ${gc.used_count} / ${gc.max_uses} (Còn ${gc.remaining_uses} suất)</strong>
          </div>
        </div>

        <div class="gc-whitelist-box">
          <label for="gcAppendAllowedInput"><strong><i class="fa-solid fa-user-plus text-emerald"></i> Thêm thêm người vào danh sách được nhận (${allowed.length} người hiện tại)</strong></label>
          <div class="gc-whitelist-row">
            <input type="text" id="gcAppendAllowedInput" class="admin-input" placeholder="Nhập thêm SĐT Zalo hoặc UID cách nhau dấu phẩy...">
            <button type="button" class="btn-admin-primary btn-sm" id="btnAppendAllowedTargets" data-gc-id="${gc.id}">
              <i class="fa-solid fa-plus"></i> Thêm vào danh sách
            </button>
          </div>
          ${allowed.length ? `<div class="gc-allowed-tags">${allowed.slice(0, 20).map((t) => `<span class="gc-svc-chip">${C.escapeHtml(t)}</span>`).join("")}${allowed.length > 20 ? `<span class="text-dim">+${allowed.length - 20} người khác</span>` : ""}</div>` : '<small class="text-dim">Hiện đang mở công khai cho mọi khách (chỉ giới hạn IP/Mục tiêu).</small>'}
        </div>

        <div class="admin-table-responsive table-responsive" style="margin-top:14px;">
          <table class="admin-table">
            <thead>
              <tr>
                <th>Địa Chỉ IP</th>
                <th>SĐT Zalo</th>
                <th>UID / Link Nhận</th>
                <th>Gói Quà &amp; Mã Đơn</th>
                <th>Thời Gian</th>
                <th>Gỡ Lượt IP</th>
              </tr>
            </thead>
            <tbody>${rowsHtml}</tbody>
          </table>
        </div>
      `;
    } catch (err) {
      if (body) body.innerHTML = `<div class="text-danger text-center" style="padding:20px;">${C.escapeHtml(err.message || "Không thể tải danh sách.")}</div>`;
    }
  }

  function init() {
    document.getElementById("btnOpenCreateGiftCode")?.addEventListener("click", () => openEditorModal(null));
    document.getElementById("btnReloadGiftCodes")?.addEventListener("click", loadGiftCodes);
    document.getElementById("btnAddRewardRow")?.addEventListener("click", () => addRewardBuilderRow());
    document.getElementById("gcEditorForm")?.addEventListener("submit", saveEditorForm);

    document.getElementById("btnGenRandomGcCode")?.addEventListener("click", () => {
      const rnd = Math.random().toString(36).slice(2, 8).toUpperCase();
      const inp = document.getElementById("gcCodeInput");
      if (inp) inp.value = `DTH${rnd}`;
    });

    document.getElementById("btnCopyBatchCodes")?.addEventListener("click", () => {
      const txt = document.getElementById("gcBatchCreatedTextarea")?.value || "";
      if (txt) C.copyText(txt, "Đã sao chép toàn bộ danh sách GiftCode!");
    });

    document.getElementById("gcCreateModeTabs")?.addEventListener("click", (e) => {
      const b = e.target.closest("[data-gc-mode]");
      if (b) setCreateMode(b.getAttribute("data-gc-mode"));
    });

    document.getElementById("gcStatusFilterPills")?.addEventListener("click", (e) => {
      const p = e.target.closest("[data-gc-status]");
      if (!p) return;
      gStatusFilter = p.getAttribute("data-gc-status") || "ALL";
      document.querySelectorAll("#gcStatusFilterPills .status-pill").forEach((el) => el.classList.toggle("active", el === p));
      renderTable();
    });

    document.getElementById("gcSearchInput")?.addEventListener("input", () => {
      clearTimeout(gSearchTimer);
      gSearchTimer = setTimeout(renderTable, 150);
    });

    document.getElementById("gcSelectAllCb")?.addEventListener("change", (e) => {
      const checked = Boolean(e.target.checked);
      document.querySelectorAll(".gc-row-cb").forEach((cb) => {
        cb.checked = checked;
        const id = Number(cb.value);
        if (checked) gSelectedIds.add(id);
        else gSelectedIds.delete(id);
      });
      syncBulkStrip();
    });

    document.getElementById("btnClearGcSelection")?.addEventListener("click", () => {
      gSelectedIds.clear();
      document.querySelectorAll(".gc-row-cb").forEach((cb) => { cb.checked = false; });
      syncBulkStrip();
    });

    document.getElementById("btnBatchDeleteGiftCodes")?.addEventListener("click", async () => {
      const ids = Array.from(gSelectedIds);
      if (!ids.length) return;
      if (!confirm(`Xác nhận xóa vĩnh viễn ${ids.length} mã GiftCode đã chọn? (Đơn #GC đã tạo vẫn được giữ nguyên trong lịch sử).`)) return;
      try {
        const data = await C.adminFetch("/api/admin/giftcodes/batch-delete", {
          method: "POST",
          body: JSON.stringify({ ids }),
        });
        gSelectedIds.clear();
        C.showToast(data.msg || "Đã xóa hàng loạt GiftCode!", "success");
        await loadGiftCodes();
      } catch (err) {
        if (!err.isAuthRedirect) C.showToast(err.message || "Xóa hàng loạt thất bại.", "error");
      }
    });

    // Adjust Uses Modal Events
    document.querySelectorAll(".btn-gc-delta-preset").forEach((btn) => {
      btn.addEventListener("click", () => {
        const inp = document.getElementById("gcAdjustDeltaInput");
        if (inp) inp.value = btn.getAttribute("data-delta") || "10";
      });
    });

    document.getElementById("gcAdjustUsesForm")?.addEventListener("submit", async (e) => {
      e.preventDefault();
      const id = Number(document.getElementById("gcAdjustIdInput")?.value || 0);
      const delta = Number(document.getElementById("gcAdjustDeltaInput")?.value || 0);
      if (!id || !Number.isFinite(delta) || delta === 0) {
        C.showToast("Vui lòng nhập số lượt cộng hoặc trừ khác 0.", "warning");
        return;
      }
      if (await adjustUses(id, { delta: Math.round(delta) })) {
        C.closeModal("modalAdjustUses");
      }
    });

    document.getElementById("btnCloseGcRemainingNow")?.addEventListener("click", async () => {
      const id = Number(document.getElementById("gcAdjustIdInput")?.value || 0);
      if (!id || !confirm("Đưa số lượt còn lại của mã này về 0 ngay lập tức?")) return;
      if (await adjustUses(id, { close_remaining: true })) {
        C.closeModal("modalAdjustUses");
      }
    });

    // Delegated Table Events
    const tbody = document.getElementById("giftCodesTableBody");
    tbody?.addEventListener("change", (e) => {
      const cb = e.target.closest(".gc-row-cb");
      if (!cb) return;
      const id = Number(cb.value);
      if (cb.checked) gSelectedIds.add(id);
      else gSelectedIds.delete(id);
      syncBulkStrip();
    });

    tbody?.addEventListener("click", async (e) => {
      const quickAdj = e.target.closest("[data-quick-adjust]");
      if (quickAdj) {
        const id = Number(quickAdj.getAttribute("data-quick-adjust"));
        const delta = Number(quickAdj.getAttribute("data-delta"));
        quickAdj.disabled = true;
        await adjustUses(id, { delta });
        quickAdj.disabled = false;
        return;
      }

      const openAdj = e.target.closest("[data-open-adjust]");
      if (openAdj) {
        const gc = gCampaigns.find((x) => x.id === Number(openAdj.getAttribute("data-open-adjust")));
        if (gc) openAdjustUsesModal(gc);
        return;
      }

      const openReds = e.target.closest("[data-open-redemptions]");
      if (openReds) {
        openRedemptionsModal(Number(openReds.getAttribute("data-open-redemptions")));
        return;
      }

      const editBtn = e.target.closest("[data-edit-gc]");
      if (editBtn) {
        const gc = gCampaigns.find((x) => x.id === Number(editBtn.getAttribute("data-edit-gc")));
        if (gc) openEditorModal(gc);
        return;
      }

      const toggleBtn = e.target.closest("[data-toggle-gc]");
      if (toggleBtn) {
        const id = Number(toggleBtn.getAttribute("data-toggle-gc"));
        try {
          const data = await C.adminFetch(`/api/admin/giftcodes/${id}/toggle`, { method: "POST" });
          C.showToast(data.msg || "Đã đổi trạng thái!", "success");
          await loadGiftCodes();
        } catch (err) {
          if (!err.isAuthRedirect) C.showToast(err.message || "Thao tác thất bại.", "error");
        }
        return;
      }

      const delBtn = e.target.closest("[data-delete-gc]");
      if (delBtn) {
        const id = Number(delBtn.getAttribute("data-delete-gc"));
        const gc = gCampaigns.find((x) => x.id === id);
        if (!confirm(`Xác nhận xóa GiftCode ${gc ? gc.code : id}?`)) return;
        try {
          const data = await C.adminFetch(`/api/admin/giftcodes/${id}`, { method: "DELETE" });
          gSelectedIds.delete(id);
          C.showToast(data.msg || "Đã xóa GiftCode!", "success");
          await loadGiftCodes();
        } catch (err) {
          if (!err.isAuthRedirect) C.showToast(err.message || "Không thể xóa GiftCode.", "error");
        }
      }
    });

    // Delegated Redemptions Modal Events
    document.getElementById("gcRedemptionsModalBody")?.addEventListener("click", async (e) => {
      const remBtn = e.target.closest("[data-remove-redemption]");
      if (remBtn) {
        const rid = Number(remBtn.getAttribute("data-remove-redemption"));
        const gcId = Number(remBtn.getAttribute("data-gc-id") || gActiveRedemptionGcId);
        if (!confirm("Gỡ lượt nhận của IP này để khách có thể nhận lại GiftCode?")) return;
        try {
          const data = await C.adminFetch(`/api/admin/giftcodes/${gcId}/redemptions/${rid}`, { method: "DELETE" });
          C.showToast(data.msg || "Đã gỡ lượt IP!", "success");
          await Promise.all([loadGiftCodes(), openRedemptionsModal(gcId)]);
        } catch (err) {
          if (!err.isAuthRedirect) C.showToast(err.message || "Không thể gỡ lượt IP.", "error");
        }
        return;
      }

      const appBtn = e.target.closest("#btnAppendAllowedTargets");
      if (appBtn) {
        const gcId = Number(appBtn.getAttribute("data-gc-id") || gActiveRedemptionGcId);
        const inp = document.getElementById("gcAppendAllowedInput");
        const val = String(inp?.value || "").trim();
        if (!val) {
          C.showToast("Vui lòng nhập ít nhất 1 SĐT Zalo hoặc UID cần thêm!", "warning");
          return;
        }
        try {
          const data = await C.adminFetch(`/api/admin/giftcodes/${gcId}/allowed-targets`, {
            method: "POST",
            body: JSON.stringify({ mode: "append", targets: val }),
          });
          C.showToast(data.msg || "Đã thêm người nhận!", "success");
          await Promise.all([loadGiftCodes(), openRedemptionsModal(gcId)]);
        } catch (err) {
          if (!err.isAuthRedirect) C.showToast(err.message || "Không thể cập nhật danh sách.", "error");
        }
      }
    });

    C.registerReloadHandler(loadGiftCodes);
    loadGiftCodes();
  }

  C.registerPage("giftcodes", init);
})();
