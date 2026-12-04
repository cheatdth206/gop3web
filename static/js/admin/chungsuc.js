/* ==========================================================================
   DTH ADMIN - Chung Sức Module
   ========================================================================== */
(function () {
  "use strict";

  const C = window.AdminCore;
  if (!C) return;

  let gOrders = [];
  let gConfig = {};
  let gSearchTimer = null;
  let gOrderType = "normal";

  function getTbody() {
    return document.getElementById("csOrdersTableBody");
  }

  function getStatusFilter() {
    return (document.getElementById("filterCsStatus")?.value || "ALL").toUpperCase();
  }

  function getSearchQuery() {
    return (document.getElementById("searchCsInput")?.value || "").trim().toLowerCase();
  }

  function buildOrderLogText(o) {
    const parts = [];
    if (o.autonhanh_batch_id) parts.push(`AutoNhanh Batch #${o.autonhanh_batch_id}`);
    if (o.autonhanh_status) parts.push(`Trạng thái đối tác: ${o.autonhanh_status}`);
    if (o.autonhanh_error) parts.push(`Lỗi: ${o.autonhanh_error}`);
    if (o.partner_log) parts.push(String(o.partner_log));
    if (o.cancel_reason) parts.push(`Lý do hủy: ${o.cancel_reason}`);
    return parts.join(" | ");
  }

  function renderOrders() {
    const tbody = getTbody();
    if (!tbody) return;
    C.clearBulkSelection();

    const statusVal = getStatusFilter();
    const q = getSearchQuery();

    const filtered = gOrders.filter((o) => {
      const st = String(o.status || "PENDING").toUpperCase();
      if (statusVal !== "ALL" && st !== statusVal) return false;
      if (!q) return true;
      const hay = [o.order_id, o.code, o.zalo, o.package_name, o.autonhanh_batch_id]
        .map((x) => String(x || "").toLowerCase())
        .join(" ");
      return hay.includes(q);
    });

    if (filtered.length === 0) {
      C.renderEmptyRow(tbody, 10, "Không có đơn Chung Sức nào khớp bộ lọc.");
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
        const code = String(o.code || "");
        const rawLog = buildOrderLogText(o);
        const targetVal = String(o.claimed_target || o.code || o.target || "");
        const codeHtml = targetVal
          ? `<code style="color:#facc15;">${C.escapeHtml(targetVal)}</code> <button type="button" class="code-copy-btn" data-copy-text="${C.escapeHtml(targetVal)}" data-copy-msg="Đã copy mã mời!"><i class="fa-solid fa-copy"></i></button>`
          : '<span class="text-dim">Không có</span>';
        const giftMetaHtml = C.renderGiftMetaHtml(o);

        return `
          <tr data-order-id="${C.escapeHtml(oid)}">
            <td class="col-checkbox" data-label="Chọn"><input type="checkbox" class="order-select-cb order-checkbox" value="${C.escapeHtml(oid)}" data-order-code="${C.escapeHtml(oid)}"></td>
            <td class="col-nowrap" data-label="Mã Đơn"><strong>#${C.escapeHtml(oid)}</strong></td>
            <td class="col-target" data-label="Mã Mời">${codeHtml}${giftMetaHtml}</td>
            <td data-label="Gói Đơn"><strong>${C.escapeHtml(o.package_name || "Buff Lượt LQ")}</strong></td>
            <td class="col-nowrap" data-label="Số Zalo"><code>${C.escapeHtml(o.zalo || "N/A")}</code></td>
            <td class="col-nowrap" data-label="Số Tiền"><strong class="text-gold">${C.escapeHtml(o.amount_formatted || C.formatVND(o.amount || 0))}</strong></td>
            <td class="col-nowrap" data-label="Trạng Thái">${C.statusBadgeHtml(st)}</td>
            <td class="col-nowrap" data-label="Thời Gian"><small>${C.escapeHtml(C.formatTimeVN(o.created_time || o.created_at))}</small></td>
            <td data-label="Log Đối Tác">${C.shortLogPreview(rawLog, `Log đơn #${oid}`)}</td>
            <td class="col-nowrap action-buttons-cell" data-label="Thao Tác">
              <div class="action-buttons-cell">
                ${
                  canApprove.has(st)
                    ? `<button type="button" class="btn-sm btn-accept" data-action="approve-order" data-order-code="${C.escapeHtml(oid)}" title="Duyệt & Đẩy"><i class="fa-solid fa-check"></i> Duyệt</button>`
                    : ""
                }
                <button type="button" class="btn-sm btn-edit" data-action="edit-order-target" data-order-code="${C.escapeHtml(oid)}" data-order-target="${C.escapeHtml(code)}" data-target-type="code" title="Sửa mã mời"><i class="fa-solid fa-pen"></i> Sửa</button>
                <button type="button" class="btn-sm btn-push" data-action="push-order" data-order-code="${C.escapeHtml(oid)}" title="Đẩy đơn AutoNhanh"><i class="fa-solid fa-paper-plane"></i> Đẩy</button>
                <button type="button" class="btn-sm btn-complete" data-action="complete-order" data-order-code="${C.escapeHtml(oid)}" title="Hoàn thành"><i class="fa-solid fa-circle-check"></i> Xong</button>
                <button type="button" class="btn-sm btn-delete" data-action="delete-order" data-order-code="${C.escapeHtml(oid)}" title="Xóa đơn"><i class="fa-solid fa-trash"></i> Xóa</button>
              </div>
            </td>
          </tr>
        `;
      })
      .join("");
  }

  async function loadOrders() {
    const tbody = getTbody();
    C.clearBulkSelection();
    if (tbody) C.renderSkeletonRows(tbody, 10, 4);
    try {
      const data = await C.adminFetch(`/api/admin/orders?service=chungsuc&order_type=${encodeURIComponent(gOrderType)}&t=${Date.now()}`);
      gOrders = Array.isArray(data.orders) ? data.orders : [];
      C.updateOrderTypeCounts("#csOrderTypeTabs", data.counts);
      renderOrders();
      C.refreshSidebarCounts && C.refreshSidebarCounts();
    } catch (err) {
      if (!err.isAuthRedirect && tbody) {
        C.renderEmptyRow(tbody, 10, err.message || "Không thể tải danh sách đơn Chung Sức.");
      }
    }
  }

  function renderCsPackagesEditor(pkgs) {
    const container = document.getElementById("csPackagesEditor");
    if (!container) return;
    const entries = Object.entries(pkgs || {});
    if (entries.length === 0) {
      container.innerHTML = '<div class="text-dim" style="padding:12px;">Chưa có gói Chung Sức nào.</div>';
      return;
    }

    container.innerHTML = entries
      .map(([key, pkg]) => {
        const p = pkg || {};
        return `
          <div class="pkg-edit-row" data-pkg-key="${C.escapeHtml(key)}">
            <div class="pkg-edit-info">
              <strong>${C.escapeHtml(p.name || key)}</strong> <code>(${C.escapeHtml(key)})</code>
            </div>
            <div class="pkg-edit-inputs">
              <label>Giá (VNĐ):</label>
              <input type="number" class="admin-input cs-price-input" data-id="${C.escapeHtml(key)}" value="${Number(p.price || 0)}" min="0" step="500">
              <label>Lượt buff:</label>
              <input type="number" class="admin-input cs-turns-input" data-id="${C.escapeHtml(key)}" value="${Number(p.turns || 0)}" min="0" step="1">
            </div>
          </div>
        `;
      })
      .join("");
  }

  async function loadConfig() {
    try {
      const data = await C.adminFetch(`/api/admin/config?t=${Date.now()}`);
      const cfg = data.config || {};
      gConfig = cfg;

      const an = cfg.autonhanh || {};
      const userEl = document.getElementById("anUsername");
      const pwdEl = document.getElementById("anPassword");
      const xuEl = document.getElementById("anPriceXu");

      if (userEl) userEl.value = an.username || "";
      if (pwdEl) {
        pwdEl.value = "";
        pwdEl.placeholder = an.password_configured ? "••••••••" : "Nhập mật khẩu AutoNhanh";
      }
      if (xuEl) xuEl.value = an.price_per_pack_xu || 760;

      renderCsPackagesEditor(cfg.chungsuc_packages || {});
    } catch (err) {
      if (!err.isAuthRedirect) C.showToast(err.message || "Không thể tải cấu hình Chung Sức.", "error");
    }
  }

  async function saveConfig() {
    const btn = document.getElementById("btnSaveCsConfig");
    const origHtml = btn ? btn.innerHTML : "";
    if (btn) {
      btn.disabled = true;
      btn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Đang lưu...';
    }

    try {
      const user = (document.getElementById("anUsername")?.value || "").trim();
      const pwd = (document.getElementById("anPassword")?.value || "").trim();
      const priceXu = parseInt(document.getElementById("anPriceXu")?.value || "760", 10) || 760;

      const pkgs = structuredClone ? structuredClone(gConfig.chungsuc_packages || {}) : JSON.parse(JSON.stringify(gConfig.chungsuc_packages || {}));
      document.querySelectorAll(".cs-price-input").forEach((inp) => {
        const id = inp.dataset.id;
        if (pkgs[id]) {
          const val = parseInt(inp.value || "0", 10) || 0;
          pkgs[id].price = val;
          pkgs[id].price_formatted = C.formatVND(val);
        }
      });
      document.querySelectorAll(".cs-turns-input").forEach((inp) => {
        const id = inp.dataset.id;
        if (pkgs[id]) pkgs[id].turns = parseInt(inp.value || "0", 10) || 0;
      });

      const autonhanh = { username: user, price_per_pack_xu: priceXu };
      if (pwd) autonhanh.password = pwd;

      const data = await C.adminFetch("/api/admin/chungsuc/config", {
        method: "POST",
        body: JSON.stringify({ packages: pkgs, autonhanh }),
      });

      gConfig.chungsuc_packages = pkgs;
      const pwdEl = document.getElementById("anPassword");
      if (pwdEl && pwd) {
        pwdEl.value = "";
        pwdEl.placeholder = "••••••••";
      }
      C.showToast(data.msg || "Đã lưu cấu hình Chung Sức thành công!", "success");
    } catch (err) {
      if (!err.isAuthRedirect) C.showToast(err.message || "Lỗi lưu cấu hình Chung Sức.", "error");
    } finally {
      if (btn && btn.isConnected) {
        btn.disabled = false;
        btn.innerHTML = origHtml || '<i class="fa-solid fa-floppy-disk"></i> Lưu Cấu Hình';
      }
    }
  }

  async function checkAutoNhanhBalance() {
    const btn = document.getElementById("btnTestAutoNhanh");
    const origHtml = btn ? btn.innerHTML : "";
    if (btn) {
      btn.disabled = true;
      btn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Đang kết nối...';
    }
    try {
      const data = await C.adminFetch("/api/admin/autonhanh/balance");
      const bal = data.balance;
      if (bal !== null && bal !== undefined) {
        C.showToast(`AutoNhanh sẵn sàng! Số dư: ${Number(bal).toLocaleString("vi-VN")} Xu`, "success");
      } else {
        C.showToast(data.msg || "Đã kết nối AutoNhanh.", "info");
      }
    } catch (err) {
      if (!err.isAuthRedirect) C.showToast(err.message || "Không thể kiểm tra số dư AutoNhanh.", "error");
    } finally {
      if (btn && btn.isConnected) {
        btn.disabled = false;
        btn.innerHTML = origHtml || '<i class="fa-solid fa-key"></i> Kiểm Tra Số Dư Xu';
      }
    }
  }

  async function adjustPercent(pct) {
    const actionText = pct > 0 ? `tăng +${pct}%` : `giảm ${pct}%`;
    if (!confirm(`Bạn có chắc muốn ${actionText} giá tất cả gói Chung Sức?`)) return;
    try {
      const data = await C.adminFetch("/api/admin/chungsuc/adjust-percent", {
        method: "POST",
        body: JSON.stringify({ percent: pct }),
      });
      C.showToast(data.msg || "Đã cập nhật giá gói Chung Sức!", "success");
      if (data.packages) {
        gConfig.chungsuc_packages = data.packages;
        renderCsPackagesEditor(data.packages);
      }
    } catch (err) {
      if (!err.isAuthRedirect) C.showToast(err.message || "Lỗi điều chỉnh % giá.", "error");
    }
  }

  function init() {
    document.querySelectorAll("#csOrderTypeTabs .order-type-tab").forEach((el) => {
      const isActive = String(el.dataset.orderType || "").toLowerCase() === gOrderType;
      el.classList.toggle("active", isActive);
      el.setAttribute("aria-selected", isActive ? "true" : "false");
    });

    C.bindOrderTypeTabs("#csOrderTypeTabs", (nextType) => {
      gOrderType = nextType;
      loadOrders();
    });

    C.bindStatusFilterSync({
      selectEl: "filterCsStatus",
      pillContainer: document.querySelector(".status-pills-row") || document.querySelector('[data-filter-group="cs-status"]') || document.getElementById("csStatusPills"),
      onChange: renderOrders,
    });

    const searchInp = document.getElementById("searchCsInput");
    if (searchInp) {
      searchInp.addEventListener("input", () => {
        clearTimeout(gSearchTimer);
        gSearchTimer = setTimeout(renderOrders, 200);
      });
    }

    const btnRefresh = document.getElementById("btnRefreshCsOrders");
    if (btnRefresh) btnRefresh.addEventListener("click", loadOrders);

    const form = document.getElementById("csConfigForm");
    if (form) {
      form.addEventListener("submit", (e) => {
        e.preventDefault();
        saveConfig();
      });
    }

    const btnSave = document.getElementById("btnSaveCsConfig");
    if (btnSave) btnSave.addEventListener("click", saveConfig);

    const btnTest = document.getElementById("btnTestAutoNhanh");
    if (btnTest) btnTest.addEventListener("click", checkAutoNhanhBalance);

    document.querySelectorAll(".btn-cs-adjust").forEach((btn) => {
      btn.addEventListener("click", () => {
        const pct = parseFloat(btn.dataset.pct || "0");
        if (Number.isFinite(pct) && pct !== 0) adjustPercent(pct);
      });
    });

    window.addEventListener("admin:data-refresh", loadOrders);
    C.registerOrdersReloader(loadOrders);
    C.registerReloadHandler(() => Promise.all([loadOrders(), loadConfig()]));
    Promise.all([loadOrders(), loadConfig()]);
  }

  C.registerPage("chungsuc", init);
})();
