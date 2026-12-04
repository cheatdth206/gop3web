/* ==========================================================================
   DTH ADMIN - Mạng Xã Hội (MXH / TangTim) Module
   ========================================================================== */
(function () {
  "use strict";

  const C = window.AdminCore;
  if (!C) return;

  let gOrders = [];
  let gServices = [];
  let gOrderSearchTimer = null;
  let gServiceSearchTimer = null;
  let gOrderType = "normal";

  function getOrdersTbody() {
    return document.getElementById("mxhOrdersTableBody");
  }

  function buildOrderLogText(o) {
    const parts = [];
    if (o.tangtim_order_id) parts.push(`TangTim Order #${o.tangtim_order_id}`);
    if (o.partner_order_id) parts.push(`Partner #${o.partner_order_id}`);
    if (o.start_count !== undefined && o.start_count !== null) parts.push(`Start: ${o.start_count}`);
    if (o.partner_log) parts.push(String(o.partner_log));
    if (o.cancel_reason) parts.push(`Lý do hủy: ${o.cancel_reason}`);
    return parts.join(" | ");
  }

  function detectPlatformBadge(o) {
    const link = String(o.link || "");
    const pLow = `${o.platform || ""} ${link}`.toLowerCase();
    if (pLow.includes("tiktok")) return '<span class="admin-badge badge-pink"><i class="fa-brands fa-tiktok"></i> TikTok</span>';
    if (pLow.includes("facebook") || pLow.includes("fb.")) return '<span class="admin-badge badge-blue"><i class="fa-brands fa-facebook"></i> Facebook</span>';
    if (pLow.includes("instagram")) return '<span class="admin-badge badge-purple"><i class="fa-brands fa-instagram"></i> Instagram</span>';
    if (pLow.includes("youtube") || pLow.includes("youtu.be")) return '<span class="admin-badge badge-red"><i class="fa-brands fa-youtube"></i> YouTube</span>';
    return '<span class="admin-badge badge-blue"><i class="fa-solid fa-share-nodes"></i> MXH</span>';
  }

  function renderOrders() {
    const tbody = getOrdersTbody();
    if (!tbody) return;
    C.clearBulkSelection();

    const platVal = (document.getElementById("filterMxhPlatform")?.value || "all").toLowerCase();
    const statusVal = (document.getElementById("filterMxhStatus")?.value || "ALL").toUpperCase();
    const q = (document.getElementById("searchMxhInput")?.value || "").trim().toLowerCase();

    const filtered = gOrders.filter((o) => {
      const st = String(o.status || "PENDING").toUpperCase();
      if (statusVal !== "ALL" && st !== statusVal) return false;
      if (platVal !== "all") {
        const pLow = `${o.platform || ""} ${o.link || ""}`.toLowerCase();
        if (!pLow.includes(platVal)) return false;
      }
      if (!q) return true;
      const hay = [o.order_id, o.link, o.zalo, o.package_name, o.service_name, o.tangtim_order_id]
        .map((x) => String(x || "").toLowerCase())
        .join(" ");
      return hay.includes(q);
    });

    if (filtered.length === 0) {
      C.renderEmptyRow(tbody, 10, "Không có đơn MXH nào khớp bộ lọc.");
      return;
    }

    const canApprove = new Set([
      "PENDING",
      "WAITING_PAYMENT",
      "EXPIRED",
      "MANUAL_REVIEW",
      "FAILED",
      "PARTIAL_PAID",
    ]);

    tbody.innerHTML = filtered
      .map((o) => {
        const oid = String(o.order_id || "");
        const st = String(o.status || "PENDING").toUpperCase();
        const link = String(o.claimed_target || o.link || o.target || "");
        const qty = o.quantity ? Number(o.quantity).toLocaleString("vi-VN") : String(o.count || "-");
        const rawLog = buildOrderLogText(o);
        const isPendingGiftTarget = link.toUpperCase() === "GIFT_PENDING";
        const linkHtml = link
          ? (isPendingGiftTarget
              ? `<code>${C.escapeHtml(link)}</code>`
              : `<a href="${C.escapeHtml(link)}" target="_blank" rel="noopener noreferrer" class="admin-link-truncate" title="${C.escapeHtml(link)}"><i class="fa-solid fa-arrow-up-right-from-square"></i> ${C.escapeHtml(link)}</a>`)
          : '<span class="text-dim">Không có link</span>';
        const giftMetaHtml = C.renderGiftMetaHtml(o);

        return `
          <tr data-order-id="${C.escapeHtml(oid)}">
            <td class="col-checkbox" data-label="Chọn"><input type="checkbox" class="order-select-cb order-checkbox" value="${C.escapeHtml(oid)}" data-order-code="${C.escapeHtml(oid)}"></td>
            <td class="col-nowrap" data-label="Mã Đơn"><strong>#${C.escapeHtml(oid)}</strong></td>
            <td data-label="Dịch Vụ">${detectPlatformBadge(o)}<br><strong>${C.escapeHtml(o.package_name || o.service_name || "Dịch vụ MXH")}</strong></td>
            <td class="col-target" data-label="Link / Zalo">${linkHtml}<br><small class="text-dim">Zalo: ${C.escapeHtml(o.zalo || "N/A")}</small>${giftMetaHtml}</td>
            <td class="col-nowrap" data-label="Số Lượng"><strong class="text-cyan">${C.escapeHtml(qty)}</strong></td>
            <td class="col-nowrap" data-label="Số Tiền"><strong class="text-gold">${C.escapeHtml(o.amount_formatted || C.formatVND(o.amount || 0))}</strong></td>
            <td class="col-nowrap" data-label="Trạng Thái">${C.statusBadgeHtml(st)}</td>
            <td class="col-nowrap" data-label="Thời Gian"><small>${C.escapeHtml(C.formatTimeVN(o.created_time || o.created_at))}</small></td>
            <td data-label="Log Đối Tác">${C.shortLogPreview(rawLog, `Log MXH #${oid}`)}</td>
            <td class="col-nowrap action-buttons-cell" data-label="Thao Tác">
              <div class="action-buttons-cell">
                ${
                  canApprove.has(st)
                    ? `<button type="button" class="btn-sm btn-accept" data-action="approve-order" data-order-code="${C.escapeHtml(oid)}"><i class="fa-solid fa-check"></i> Duyệt</button>`
                    : ""
                }
                <button type="button" class="btn-sm btn-edit" data-action="edit-order-target" data-order-code="${C.escapeHtml(oid)}" data-order-target="${C.escapeHtml(link)}" data-target-type="link"><i class="fa-solid fa-pen"></i> Sửa</button>
                <button type="button" class="btn-sm btn-push" data-action="push-order" data-order-code="${C.escapeHtml(oid)}"><i class="fa-solid fa-paper-plane"></i> Đẩy</button>
                <button type="button" class="btn-sm btn-complete" data-action="complete-order" data-order-code="${C.escapeHtml(oid)}"><i class="fa-solid fa-circle-check"></i> Xong</button>
                <button type="button" class="btn-sm btn-delete" data-action="delete-order" data-order-code="${C.escapeHtml(oid)}"><i class="fa-solid fa-trash"></i> Xóa</button>
              </div>
            </td>
          </tr>
        `;
      })
      .join("");
  }

  async function loadOrders() {
    const tbody = getOrdersTbody();
    C.clearBulkSelection();
    if (tbody) C.renderSkeletonRows(tbody, 10, 4);
    try {
      const data = await C.adminFetch(`/api/admin/orders?service=mxh&order_type=${encodeURIComponent(gOrderType)}&t=${Date.now()}`);
      gOrders = Array.isArray(data.orders) ? data.orders : [];
      C.updateOrderTypeCounts("#mxhOrderTypeTabs", data.counts);
      renderOrders();
      C.refreshSidebarCounts && C.refreshSidebarCounts();
    } catch (err) {
      if (!err.isAuthRedirect && tbody) {
        C.renderEmptyRow(tbody, 10, err.message || "Không thể tải danh sách đơn MXH.");
      }
    }
  }

  async function loadConfig() {
    try {
      const data = await C.adminFetch(`/api/admin/config?t=${Date.now()}`);
      const cfg = data.config || {};
      const tt = cfg.tangtim || {};
      const sale = cfg.sale_campaign || {};

      const keyInp = document.getElementById("ttApiKey");
      if (keyInp) {
        keyInp.value = "";
        keyInp.placeholder = tt.api_key_configured
          ? "Đã lưu — nhập API Key mới để thay đổi"
          : "Nhập TangTim API Key";
      }
      const urlInp = document.getElementById("ttApiUrl");
      if (urlInp) urlInp.value = tt.api_url || "https://tangtim.vn/api/v2";

      const margin = tt.margin_percent !== undefined ? tt.margin_percent : 50;
      const marginInp = document.getElementById("setTtMargin");
      if (marginInp) marginInp.value = margin;
      const badgeMargin = document.getElementById("badgeCurrentMargin");
      if (badgeMargin) badgeMargin.textContent = `Hiện tại: +${margin}%`;

      const saleEnabledEl = document.getElementById("saleEnabled");
      if (saleEnabledEl) saleEnabledEl.value = String(sale.enabled !== false);
      const salePctEl = document.getElementById("salePercent");
      if (salePctEl) salePctEl.value = sale.discount_percent || 25;
      const saleDurEl = document.getElementById("saleDurationDays");
      if (saleDurEl) saleDurEl.value = sale.duration_days || 5;
    } catch (err) {
      if (!err.isAuthRedirect) C.showToast(err.message || "Không thể tải cấu hình MXH.", "error");
    }
  }

  async function saveMarginPercent() {
    const inp = document.getElementById("setTtMargin");
    const marginVal = parseFloat(inp ? inp.value : "50");
    if (!Number.isFinite(marginVal) || marginVal < 0) {
      C.showToast("Vui lòng nhập tỷ lệ % hợp lệ (>= 0)!", "error");
      return;
    }
    const btn = document.getElementById("btnSaveMarginPercent");
    const origHtml = btn ? btn.innerHTML : "";
    if (btn) {
      btn.disabled = true;
      btn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Đang tính lại giá...';
    }
    try {
      const data = await C.adminFetch("/api/admin/margin", {
        method: "POST",
        body: JSON.stringify({ margin_percent: marginVal }),
      });
      const badge = document.getElementById("badgeCurrentMargin");
      if (badge) badge.textContent = `Hiện tại: +${marginVal}%`;
      C.showToast(data.msg || `Đã cập nhật tỷ lệ lãi +${marginVal}%!`, "success");
      loadServices();
    } catch (err) {
      if (!err.isAuthRedirect) C.showToast(err.message || "Lỗi cập nhật tỷ lệ %.", "error");
    } finally {
      if (btn && btn.isConnected) {
        btn.disabled = false;
        btn.innerHTML = origHtml;
      }
    }
  }

  async function checkTangTimBalance() {
    const btn = document.getElementById("btnCheckTangTimBal");
    const origHtml = btn ? btn.innerHTML : "";
    if (btn) {
      btn.disabled = true;
      btn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Đang kiểm tra...';
    }
    try {
      const data = await C.adminFetch("/api/admin/tangtim/balance");
      const balEl = document.getElementById("balTangTim");
      if (balEl && data.balance_formatted) balEl.textContent = data.balance_formatted;
      C.showToast(`Số dư TangTim: ${data.balance_usd ?? 0}$ (~${data.balance_formatted || "0đ"})`, "success");
    } catch (err) {
      if (!err.isAuthRedirect) C.showToast(err.message || "Không thể lấy số dư TangTim.", "error");
    } finally {
      if (btn && btn.isConnected) {
        btn.disabled = false;
        btn.innerHTML = origHtml;
      }
    }
  }

  async function syncMaintenance() {
    const btn = document.getElementById("btnSyncMaintenance");
    const origHtml = btn ? btn.innerHTML : "";
    if (btn) {
      btn.disabled = true;
      btn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Đang quét...';
    }
    try {
      const data = await C.adminFetch("/api/admin/tangtim/sync-maintenance", { method: "POST" });
      C.showToast(data.msg || "Đã quét trạng thái bảo trì!", "success");
      loadServices();
    } catch (err) {
      if (!err.isAuthRedirect) C.showToast(err.message || "Lỗi quét bảo trì.", "error");
    } finally {
      if (btn && btn.isConnected) {
        btn.disabled = false;
        btn.innerHTML = origHtml;
      }
    }
  }

  async function syncMxhServices() {
    const btn = document.getElementById("btnSyncMxhServices");
    const origHtml = btn ? btn.innerHTML : "";
    if (btn) {
      btn.disabled = true;
      btn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Đang đồng bộ...';
    }
    try {
      const data = await C.adminFetch("/api/admin/mxh/sync-services", { method: "POST" });
      C.showToast(data.msg || "Đồng bộ danh mục TangTim thành công!", "success");
      loadServices();
    } catch (err) {
      if (!err.isAuthRedirect) C.showToast(err.message || "Lỗi đồng bộ dịch vụ MXH.", "error");
    } finally {
      if (btn && btn.isConnected) {
        btn.disabled = false;
        btn.innerHTML = origHtml;
      }
    }
  }

  async function saveMxhConfig() {
    const key = (document.getElementById("ttApiKey")?.value || "").trim();
    const url = (document.getElementById("ttApiUrl")?.value || "").trim() || "https://tangtim.vn/api/v2";
    const saleEnabled = document.getElementById("saleEnabled")?.value === "true";
    const salePercent = parseFloat(document.getElementById("salePercent")?.value || "25") || 25;
    const durationDays = parseInt(document.getElementById("saleDurationDays")?.value || "5", 10) || 5;
    const now = Date.now() / 1000;

    const tangtim = { api_url: url };
    if (key) tangtim.api_key = key;

    const payload = {
      tangtim,
      sale_campaign: {
        enabled: saleEnabled,
        discount_percent: salePercent,
        duration_days: durationDays,
        start_time: now,
        end_time: now + durationDays * 86400,
      },
    };

    const btn = document.getElementById("btnSaveMxhConfig");
    const origHtml = btn ? btn.innerHTML : "";
    if (btn) {
      btn.disabled = true;
      btn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Đang lưu...';
    }
    try {
      const data = await C.adminFetch("/api/admin/mxh/config", {
        method: "POST",
        body: JSON.stringify(payload),
      });
      const keyInp = document.getElementById("ttApiKey");
      if (keyInp) {
        keyInp.value = "";
        keyInp.placeholder = "Đã lưu — nhập API Key mới để thay đổi";
      }
      C.showToast(data.msg || "Lưu cấu hình MXH & Flash Sale thành công!", "success");
    } catch (err) {
      if (!err.isAuthRedirect) C.showToast(err.message || "Không thể lưu cấu hình MXH.", "error");
    } finally {
      if (btn && btn.isConnected) {
        btn.disabled = false;
        btn.innerHTML = origHtml;
      }
    }
  }

  function getFilteredServices() {
    const plat = (document.getElementById("adminMxhPlatformFilter")?.value || "all").toLowerCase();
    const orig = (document.getElementById("adminMxhOriginFilter")?.value || "all").toLowerCase();
    const status = (document.getElementById("adminMxhStatusFilter")?.value || "all").toLowerCase();
    const query = (document.getElementById("adminMxhSearchInput")?.value || "").trim().toLowerCase();

    return gServices.filter((s) => {
      if (plat !== "all" && String(s.platform || "").toLowerCase() !== plat) return false;
      if (orig !== "all" && String(s.origin || "tay").toLowerCase() !== orig) return false;
      if (status !== "all") {
        const isActive = s.active !== false;
        if (status === "active" && !isActive) return false;
        if (status === "inactive" && isActive) return false;
      }
      if (query) {
        const hay = [s.id, s.service_id, s.name, s.category].map((x) => String(x || "").toLowerCase()).join(" ");
        if (!hay.includes(query)) return false;
      }
      return true;
    });
  }

  function renderServicesTable() {
    const tbody = document.getElementById("adminMxhServicesTableBody");
    if (!tbody) return;
    const filtered = getFilteredServices();
    if (filtered.length === 0) {
      C.renderEmptyRow(tbody, 7, "Không tìm thấy dịch vụ MXH nào khớp bộ lọc.");
      return;
    }

    tbody.innerHTML = filtered
      .map((s) => {
        const sid = String(s.service_id || s.id || "");
        const isActive = s.active !== false;
        const isViet = s.origin === "viet";
        const origBadge = isViet
          ? '<span class="admin-badge badge-red">Việt</span>'
          : '<span class="admin-badge badge-blue">Tây</span>';
        const minQ = Number(s.min || 1000).toLocaleString("vi-VN");
        const maxQ = Number(s.max || 1000000).toLocaleString("vi-VN");
        const priceText = s.price_formatted || `${Number(s.price_per_unit || 0).toLocaleString("vi-VN")}đ`;

        return `
          <tr data-service-id="${C.escapeHtml(sid)}">
            <td data-label="ID"><code class="font-mono">#${C.escapeHtml(sid)}</code></td>
            <td data-label="Tên Dịch Vụ"><strong>${C.escapeHtml(s.name || "")}</strong><br><small class="text-dim">${C.escapeHtml(s.category || "")}</small></td>
            <td data-label="Nền Tảng"><span class="admin-badge badge-blue">${C.escapeHtml(s.platform || "Other")}</span></td>
            <td data-label="Nguồn">${origBadge}</td>
            <td data-label="Giá Bán"><strong class="text-gold">${C.escapeHtml(priceText)}</strong></td>
            <td data-label="Min - Max"><small>${minQ} - ${maxQ}</small></td>
            <td data-label="Trạng Thái" style="text-align:center;">
              <label class="switch-toggle" style="display:inline-block;">
                <input type="checkbox" class="mxh-service-toggle" data-service-id="${C.escapeHtml(sid)}" ${isActive ? "checked" : ""}>
                <span class="slider round"></span>
              </label>
            </td>
          </tr>
        `;
      })
      .join("");
  }

  async function loadServices() {
    const tbody = document.getElementById("adminMxhServicesTableBody");
    if (tbody) C.renderSkeletonRows(tbody, 7, 4);
    try {
      const data = await C.adminFetch("/api/admin/mxh/services");
      gServices = Array.isArray(data.services) ? data.services : [];
      const countEl = document.getElementById("mxhTotalServicesCount");
      if (countEl) countEl.textContent = String(gServices.length);
      renderServicesTable();
    } catch (err) {
      if (!err.isAuthRedirect && tbody) {
        C.renderEmptyRow(tbody, 7, err.message || "Không thể tải danh sách dịch vụ MXH.");
      }
    }
  }

  async function toggleMxhService(serviceId, makeActive, checkboxEl) {
    try {
      await C.adminFetch(`/api/admin/mxh/service/${encodeURIComponent(serviceId)}/toggle-active`, {
        method: "POST",
        body: JSON.stringify({ active: makeActive }),
      });
      const item = gServices.find((x) => String(x.service_id || x.id) === String(serviceId));
      if (item) item.active = makeActive;
      C.showToast(makeActive ? `Đã BẬT gói #${serviceId}` : `Đã TẮT gói #${serviceId}`, "success");
    } catch (err) {
      if (checkboxEl) checkboxEl.checked = !makeActive;
      if (!err.isAuthRedirect) C.showToast(err.message || "Lỗi cập nhật dịch vụ.", "error");
    }
  }

  async function batchToggleMxhServices(makeActive) {
    const filtered = getFilteredServices();
    if (filtered.length === 0) {
      C.showToast("Không có dịch vụ nào đang được lọc!", "warning");
      return;
    }
    const sids = filtered.map((s) => String(s.service_id || s.id));
    if (!confirm(`Bạn có chắc muốn ${makeActive ? "BẬT" : "TẮT"} ${sids.length} gói dịch vụ đang lọc?`)) {
      return;
    }
    try {
      const data = await C.adminFetch("/api/admin/mxh/services/batch-toggle", {
        method: "POST",
        body: JSON.stringify({ service_ids: sids, active: makeActive }),
      });
      filtered.forEach((s) => {
        s.active = makeActive;
      });
      renderServicesTable();
      C.showToast(data.msg || "Đã cập nhật hàng loạt thành công!", "success");
    } catch (err) {
      if (!err.isAuthRedirect) C.showToast(err.message || "Lỗi cập nhật hàng loạt.", "error");
    }
  }

  function init() {
    C.bindStatusFilterSync({
      selectEl: "filterMxhStatus",
      pillContainer: document.querySelector('[data-filter-group="mxh-status"]') || document.getElementById("mxhStatusPills"),
      onChange: renderOrders,
    });

    document.getElementById("filterMxhPlatform")?.addEventListener("change", renderOrders);
    document.getElementById("searchMxhInput")?.addEventListener("input", () => {
      clearTimeout(gOrderSearchTimer);
      gOrderSearchTimer = setTimeout(renderOrders, 200);
    });
    document.getElementById("btnRefreshMxhOrders")?.addEventListener("click", loadOrders);

    document.querySelectorAll(".btn-quick-margin").forEach((btn) => {
      btn.addEventListener("click", () => {
        const inp = document.getElementById("setTtMargin");
        if (inp) {
          inp.value = btn.dataset.margin || "50";
          inp.focus();
        }
      });
    });

    document.getElementById("btnSaveMarginPercent")?.addEventListener("click", saveMarginPercent);
    document.getElementById("btnCheckTangTimBal")?.addEventListener("click", checkTangTimBalance);
    document.getElementById("btnSyncMaintenance")?.addEventListener("click", syncMaintenance);
    document.getElementById("btnSyncMxhServices")?.addEventListener("click", syncMxhServices);
    document.getElementById("btnSaveMxhConfig")?.addEventListener("click", saveMxhConfig);
    document.getElementById("mxhConfigForm")?.addEventListener("submit", (e) => {
      e.preventDefault();
      saveMxhConfig();
    });

    document.getElementById("adminMxhPlatformFilter")?.addEventListener("change", renderServicesTable);
    document.getElementById("adminMxhOriginFilter")?.addEventListener("change", renderServicesTable);
    document.getElementById("adminMxhStatusFilter")?.addEventListener("change", renderServicesTable);
    document.getElementById("adminMxhSearchInput")?.addEventListener("input", () => {
      clearTimeout(gServiceSearchTimer);
      gServiceSearchTimer = setTimeout(renderServicesTable, 200);
    });
    document.getElementById("btnAdminBatchEnableAll")?.addEventListener("click", () => batchToggleMxhServices(true));
    document.getElementById("btnAdminBatchDisableAll")?.addEventListener("click", () => batchToggleMxhServices(false));

    document.getElementById("adminMxhServicesTableBody")?.addEventListener("change", (e) => {
      const cb = e.target.closest(".mxh-service-toggle");
      if (!cb) return;
      toggleMxhService(cb.dataset.serviceId, cb.checked, cb);
    });

    window.addEventListener("admin:data-refresh", loadOrders);
    document.querySelectorAll("#mxhOrderTypeTabs .order-type-tab").forEach((el) => {
      const isActive = String(el.dataset.orderType || "").toLowerCase() === gOrderType;
      el.classList.toggle("active", isActive);
      el.setAttribute("aria-selected", isActive ? "true" : "false");
    });
    C.bindOrderTypeTabs("#mxhOrderTypeTabs", (nextType) => {
      gOrderType = nextType;
      loadOrders();
    });
    C.registerOrdersReloader(loadOrders);
    C.registerReloadHandler(() => Promise.all([loadOrders(), loadConfig(), loadServices()]));
    Promise.all([loadOrders(), loadConfig(), loadServices()]);
  }

  C.registerPage("mxh", init);
})();
