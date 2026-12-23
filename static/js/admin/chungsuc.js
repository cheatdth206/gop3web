/* ==========================================================================
   DTH ADMIN - Chung Sức Module
   ========================================================================== */
(function () {
  "use strict";

  const C = window.AdminCore;
  if (!C) return;

  const PACK_MULTIPLIER_HINTS = {
    ruong_1: 1,
    ruong_2: 4,
    ruong_ss: 4,
    full_3_ruong: 9,
    san_sss_700: 27,
    goi_1k2_sss: 32,
  };
  const DEFAULT_TURNS_PER_PACK = 38;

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
    if (o.autonhanh_batch_id || o.partner_order_id) {
      parts.push(`Batch #${o.autonhanh_batch_id || o.partner_order_id}`);
    }
    if (o.autonhanh_status || o.partner_status) {
      parts.push(`Đối tác: ${o.autonhanh_status || o.partner_status}`);
    }
    if (o.autonhanh_error) parts.push(`Lỗi: ${o.autonhanh_error}`);
    if (o.partner_log) parts.push(String(o.partner_log));
    if (o.cancel_reason) parts.push(`Lý do hủy: ${o.cancel_reason}`);
    return parts.join(" | ");
  }

  function updateFilteredSummary(filtered, statusVal, q) {
    const countEl = document.getElementById("csFilteredCount");
    const revEl = document.getElementById("csFilteredRevenue");
    const turnsEl = document.getElementById("csFilteredTurns");
    const clearBtn = document.getElementById("btnClearCsFilter");

    let sumRev = 0;
    let sumTurns = 0;
    filtered.forEach((o) => {
      sumRev += Number(o.amount || 0);
      sumTurns += Number(o.quantity || 0);
    });

    if (countEl) countEl.textContent = filtered.length.toLocaleString("vi-VN");
    if (revEl) revEl.textContent = C.formatVND(sumRev);
    if (turnsEl) turnsEl.textContent = sumTurns.toLocaleString("vi-VN");
    if (clearBtn) {
      const hasActiveFilter = statusVal !== "ALL" || Boolean(q);
      clearBtn.style.display = hasActiveFilter ? "inline-flex" : "none";
    }
  }

  function openDetailForOrder(orderCode) {
    const order = gOrders.find(
      (x) => String(x.order_id || "").toUpperCase() === String(orderCode || "").toUpperCase()
    );
    if (!order) return;
    const rawLog = buildOrderLogText(order);
    if (typeof C.openOrderDetailModal === "function") {
      C.openOrderDetailModal(order, rawLog);
    } else if (typeof C.openLogModal === "function") {
      C.openLogModal(`Chi tiết đơn #${order.order_id}`, rawLog || JSON.stringify(order, null, 2));
    }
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
      const hay = [
        o.order_id,
        o.batch_code,
        o.cart_id,
        o.cart_batch_id,
        o.voucher_code,
        o.code,
        o.claimed_target,
        o.zalo,
        o.package_name,
        o.autonhanh_batch_id,
        o.partner_order_id,
      ]
        .map((x) => String(x || "").toLowerCase())
        .join(" ");
      return hay.includes(q);
    });

    updateFilteredSummary(filtered, statusVal, q);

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
          ? `
            <div style="display:inline-flex;align-items:center;gap:6px;flex-wrap:wrap;">
              <code class="text-gold">${C.escapeHtml(targetVal)}</code>
              <button type="button" class="code-copy-btn" data-copy-text="${C.escapeHtml(targetVal)}" data-copy-msg="Đã sao chép mã mời ${C.escapeHtml(targetVal)}!" title="Sao chép mã mời">
                <i class="fa-regular fa-copy"></i>
              </button>
            </div>
          `
          : '<span class="text-dim">Không có</span>';
        const giftMetaHtml = C.renderGiftMetaHtml(o);

        const hasPayment = Boolean(o.paid_at || o.bank_trans_id);
        const hasProvider = Boolean(o.partner_order_id || o.tangtim_order_id || o.autonhanh_order_id);
        const canRetry = hasPayment && !hasProvider && ["PAID", "FAILED", "MANUAL_REVIEW"].includes(st);
        const canEdit = !hasProvider && ["PENDING", "WAITING_PAYMENT", "PAID", "FAILED", "MANUAL_REVIEW"].includes(st);
        const canDone = hasPayment && ["PAID", "FAILED", "MANUAL_REVIEW", "PROCESSING"].includes(st);
        const showInlineApprove = canRetry && canApprove.has(st);
        const showInlineDone = !showInlineApprove && canDone;
        const canIssueVoucher = hasPayment && ["FAILED", "MANUAL_REVIEW", "PAID"].includes(st);
        const refundAmt = Math.max(
          Math.round(Number(o.item_amount || 0)),
          Math.round(Number(o.amount || 0)) + Math.round(Number(o.voucher_discount || 0)),
          Math.round(Number(o.amount || 0))
        );

        return `
          <tr data-order-id="${C.escapeHtml(oid)}" data-order-status="${C.escapeHtml(st)}" data-order-paid="${hasPayment ? "1" : "0"}">
            <td class="col-checkbox" data-label="Chọn"><input type="checkbox" class="order-select-cb order-checkbox" value="${C.escapeHtml(oid)}" data-order-code="${C.escapeHtml(oid)}"></td>
            <td class="col-nowrap" data-label="Mã Đơn">${C.orderIdCellHtml(oid, o)}</td>
            <td class="col-target" data-label="Mã Mời">${codeHtml}${giftMetaHtml}</td>
            <td data-label="Gói Đơn">
              <strong>${C.escapeHtml(o.package_name || "Buff Lượt LQ")}</strong>
              ${o.quantity ? `<div><small class="text-cyan">${Number(o.quantity).toLocaleString("vi-VN")} lượt</small></div>` : ""}
            </td>
            <td class="col-nowrap" data-label="Số Zalo">${C.zaloCellHtml(o.zalo)}</td>
            <td class="col-nowrap" data-label="Số Tiền">${C.orderAmountCellHtml(o)}</td>
            <td class="col-nowrap" data-label="Trạng Thái">${C.statusBadgeHtml(st)}</td>
            <td class="col-nowrap" data-label="Thời Gian"><small>${C.escapeHtml(C.formatTimeVN(o.created_time || o.created_at))}</small></td>
            <td data-label="Log Đối Tác">${C.shortLogPreview(rawLog, `Log đơn #${oid}`)}</td>
            <td class="col-nowrap action-buttons-cell" data-label="Thao Tác">
              <div class="action-buttons-cell">
                <button type="button" class="btn-sm btn-secondary" data-action="view-cs-order" data-order-code="${C.escapeHtml(oid)}" title="Xem chi tiết đơn"><i class="fa-regular fa-eye"></i></button>
                ${
                  (["PAID", "FAILED", "MANUAL_REVIEW"].includes(st) && (String(o.partner_status || "").toUpperCase() === "FAILED" || Boolean(o.error_msg || o.autonhanh_error || o.partner_push_error || o.needs_sync_verify)))
                    ? `<button type="button" class="btn-sm btn-warning" data-action="push-order" data-order-code="${C.escapeHtml(oid)}" title="Đẩy lại đơn sang đối tác"><i class="fa-solid fa-rotate-right"></i> Đẩy lại</button>`
                    : ""
                }
                ${
                  showInlineApprove
                    ? `<button type="button" class="btn-sm btn-accept" data-action="approve-order" data-order-code="${C.escapeHtml(oid)}" title="Duyệt & Đẩy"><i class="fa-solid fa-check"></i> Duyệt</button>`
                    : showInlineDone
                    ? `<button type="button" class="btn-sm btn-complete" data-action="complete-order" data-order-code="${C.escapeHtml(oid)}" title="Hoàn thành"><i class="fa-solid fa-circle-check"></i> Xong</button>`
                    : ""
                }
                <div class="admin-row-menu-wrap">
                  <button type="button" class="btn-sm btn-secondary admin-more-actions-btn" data-action-menu-trigger aria-haspopup="menu" aria-expanded="false" aria-label="Thao tác khác cho đơn #${C.escapeHtml(oid)}" title="Thao tác khác">
                    <i class="fa-solid fa-ellipsis" aria-hidden="true"></i>
                  </button>
                  <div class="admin-row-menu-panel" role="menu" hidden>
                    <button type="button" class="admin-menu-item" role="menuitem" ${canEdit ? "" : "disabled"} data-action="edit-order-target" data-order-code="${C.escapeHtml(oid)}" data-order-target="${C.escapeHtml(code || targetVal)}" data-target-type="code">
                      <i class="fa-solid fa-pen" aria-hidden="true"></i> <span>Sửa mã mời</span>
                    </button>
                    <button type="button" class="admin-menu-item" role="menuitem" ${canRetry ? "" : "disabled"} data-action="push-order" data-order-code="${C.escapeHtml(oid)}">
                      <i class="fa-solid fa-paper-plane" aria-hidden="true"></i> <span>Đẩy AutoNhanh</span>
                    </button>
                    ${
                      canDone && !showInlineDone
                        ? `<button type="button" class="admin-menu-item is-emerald" role="menuitem" data-action="complete-order" data-order-code="${C.escapeHtml(oid)}"><i class="fa-solid fa-circle-check" aria-hidden="true"></i> <span>Hoàn thành</span></button>`
                        : ""
                    }
                    ${
                      canIssueVoucher
                        ? `<button type="button" class="admin-menu-item is-emerald" role="menuitem" data-action="issue-order-voucher" data-order-code="${C.escapeHtml(oid)}" data-order-amount="${refundAmt}" data-order-zalo="${C.escapeHtml(o.zalo || "")}"><i class="fa-solid fa-ticket" aria-hidden="true"></i> <span>Cấp Voucher</span></button>`
                        : ""
                    }
                    <div class="admin-menu-divider" role="separator"></div>
                    <button type="button" class="admin-menu-item is-danger" role="menuitem" data-action="delete-order" data-order-code="${C.escapeHtml(oid)}">
                      <i class="fa-solid fa-trash" aria-hidden="true"></i> <span>Xóa đơn</span>
                    </button>
                  </div>
                </div>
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
      C.updateStatusPillCounts("#csStatusPills", gOrders);
      renderOrders();
      C.refreshSidebarCounts && C.refreshSidebarCounts();
    } catch (err) {
      if (!err.isAuthRedirect && tbody) {
        C.renderEmptyRow(tbody, 10, err.message || "Không thể tải danh sách đơn Chung Sức.");
      }
    }
  }

  function updatePackageHints() {
    const xuPerPack = Number(document.getElementById("anPriceXu")?.value || 760);
    document.querySelectorAll(".pkg-edit-row[data-pkg-key]").forEach((row) => {
      const key = row.getAttribute("data-pkg-key") || "";
      const priceVal = Number(row.querySelector(".cs-price-input")?.value || 0);
      const turnsVal = Number(row.querySelector(".cs-turns-input")?.value || 0);
      const hintEl = row.querySelector(".pkg-live-hint");
      if (!hintEl) return;

      const pkgObj = (gConfig.chungsuc_packages && gConfig.chungsuc_packages[key]) || {};
      const turnsPerPack = Math.max(1, Number(pkgObj.turns_per_pack || DEFAULT_TURNS_PER_PACK));
      const minPacks = Math.max(1, Number(pkgObj.min_packs || 4));
      let packs = 0;
      if (key === "goi_tuy_chon") {
        packs = turnsVal > 0 ? Math.max(minPacks, Math.ceil(turnsVal / turnsPerPack)) : minPacks;
      } else if (turnsVal > 0) {
        // Khớp 100% với công thức autonhanh_calculate_packs ở backend (1 gói AutoNhanh = 38 lượt: 150->4, 340->9, 1000->27, 1200->32)
        packs = Math.max(1, Math.ceil(turnsVal / turnsPerPack));
      } else {
        packs = PACK_MULTIPLIER_HINTS[key] || Number(pkgObj.packs || 0);
      }
      const effPrice = key === "goi_tuy_chon" && priceVal <= 0
        ? Number(pkgObj.price_per_pack || 2222) * packs
        : priceVal;
      const parts = [`Hiển thị: ${C.formatVND(effPrice)}`];
      if (turnsVal > 0) parts.push(`${turnsVal.toLocaleString("vi-VN")} lượt`);
      if (packs && xuPerPack > 0) {
        const xuCost = packs * xuPerPack;
        const unitLabel = key === "goi_tuy_chon" ? `${packs} gói tối thiểu` : `${packs} gói (~${turnsPerPack} lượt/gói)`;
        parts.push(`Tiêu tốn: ~${xuCost.toLocaleString("vi-VN")} Xu (${unitLabel})`);
        if (effPrice > 0) {
          const estProfit = effPrice - xuCost;
          const sign = estProfit >= 0 ? "+" : "";
          parts.push(`Lãi dự kiến: ${sign}${C.formatVND(estProfit)}`);
        }
      }
      hintEl.textContent = parts.join(" • ");
    });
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
        const turnsNum = Number(p.turns || 0);
        const legacyIdHint =
          key === "san_sss_700" && turnsNum > 0 && turnsNum !== 700
            ? `<span class="badge-status badge-blue" style="font-size:11px;" title="Mã định danh giữ cố định để tương thích đơn cũ, số lượt thực chạy theo ô Lượt buff (${turnsNum.toLocaleString("vi-VN")} lượt)">ID lịch sử • chạy ${turnsNum.toLocaleString("vi-VN")} lượt</span>`
            : "";
        return `
          <div class="pkg-edit-row" data-pkg-key="${C.escapeHtml(key)}">
            <div class="pkg-edit-info">
              <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
                <strong>${C.escapeHtml(p.name || key)}</strong>
                <code>${C.escapeHtml(key)}</code>
                ${legacyIdHint}
              </div>
              <small class="text-muted pkg-live-hint" style="display:block;margin-top:4px;"></small>
            </div>
            <div class="pkg-edit-inputs">
              <label>Giá (VNĐ):</label>
              <input type="number" class="admin-input cs-price-input" data-id="${C.escapeHtml(key)}" value="${Number(p.price || 0)}" min="0" step="500">
              <label>Lượt buff:</label>
              <input type="number" class="admin-input cs-turns-input" data-id="${C.escapeHtml(key)}" value="${turnsNum}" min="0" step="1">
            </div>
          </div>
        `;
      })
      .join("");

    updatePackageHints();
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
      const balQuick = document.getElementById("csBalanceQuickText");

      if (userEl) userEl.value = an.username || "";
      if (pwdEl) {
        pwdEl.value = "";
        pwdEl.placeholder = an.password_configured ? "•••••••• (Đã lưu)" : "Nhập mật khẩu AutoNhanh";
      }
      if (xuEl) xuEl.value = an.price_per_pack_xu || 760;
      if (balQuick && an.last_balance !== null && an.last_balance !== undefined) {
        balQuick.textContent = `${Number(an.last_balance).toLocaleString("vi-VN")} Xu`;
      }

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

      const pkgs = structuredClone
        ? structuredClone(gConfig.chungsuc_packages || {})
        : JSON.parse(JSON.stringify(gConfig.chungsuc_packages || {}));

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
        pwdEl.placeholder = "•••••••• (Đã lưu)";
      }
      updatePackageHints();
      C.showToast(data.msg || "Đã lưu cấu hình Chung Sức thành công!", "success");
    } catch (err) {
      if (!err.isAuthRedirect) C.showToast(err.message || "Lỗi lưu cấu hình Chung Sức.", "error");
    } finally {
      if (btn && btn.isConnected) {
        btn.disabled = false;
        btn.innerHTML = origHtml || '<i class="fa-solid fa-floppy-disk"></i> Lưu Cấu Hình Chung Sức';
      }
    }
  }

  async function checkAutoNhanhBalance() {
    const btn = document.getElementById("btnTestAutoNhanh");
    const quickBtn = document.getElementById("btnQuickCheckCsXu");
    const origHtml = btn ? btn.innerHTML : "";
    if (btn) {
      btn.disabled = true;
      btn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Đang kết nối...';
    }
    if (quickBtn) quickBtn.disabled = true;
    try {
      const data = await C.adminFetch("/api/admin/autonhanh/balance");
      const bal = data.balance;
      const balQuick = document.getElementById("csBalanceQuickText");
      if (bal !== null && bal !== undefined) {
        if (balQuick) balQuick.textContent = `${Number(bal).toLocaleString("vi-VN")} Xu`;
        C.showToast(`AutoNhanh sẵn sàng! Số dư: ${Number(bal).toLocaleString("vi-VN")} Xu`, "success");
      } else {
        C.showToast(data.msg || "Đã kết nối AutoNhanh.", "info");
      }
    } catch (err) {
      if (!err.isAuthRedirect) C.showToast(err.message || "Không thể kiểm tra số dư AutoNhanh.", "error");
    } finally {
      if (btn && btn.isConnected) {
        btn.disabled = false;
        btn.innerHTML = origHtml || '<i class="fa-solid fa-key text-gold"></i> Đăng Nhập & Kiểm Tra Xu';
      }
      if (quickBtn && quickBtn.isConnected) quickBtn.disabled = false;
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

  function clearFilters() {
    const searchEl = document.getElementById("searchCsInput");
    const statusSel = document.getElementById("filterCsStatus");
    if (searchEl) searchEl.value = "";
    if (statusSel) statusSel.value = "all";
    document.querySelectorAll("#csStatusPills .status-pill").forEach((pill) => {
      const st = String(pill.getAttribute("data-status") || "").toLowerCase();
      pill.classList.toggle("active", st === "all");
    });
    renderOrders();
  }

  function initPasswordToggles() {
    document.querySelectorAll("#panel-chungsuc .btn-toggle-pw").forEach((btn) => {
      if (btn.dataset.bound === "1") return;
      btn.dataset.bound = "1";
      btn.addEventListener("click", () => {
        const inp = document.getElementById(btn.dataset.target);
        if (!inp) return;
        const isPw = inp.type === "password";
        inp.type = isPw ? "text" : "password";
        const icon = btn.querySelector("i");
        if (icon) icon.className = isPw ? "fa-regular fa-eye-slash" : "fa-regular fa-eye";
      });
    });
  }

  function init() {
    initPasswordToggles();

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
      pillContainer: document.getElementById("csStatusPills") || document.querySelector(".status-pills-row"),
      onChange: renderOrders,
    });

    document.getElementById("searchCsInput")?.addEventListener("input", () => {
      clearTimeout(gSearchTimer);
      gSearchTimer = setTimeout(renderOrders, 180);
    });

    document.getElementById("btnClearCsFilter")?.addEventListener("click", clearFilters);
    document.getElementById("btnRefreshCsOrders")?.addEventListener("click", loadOrders);

    getTbody()?.addEventListener("click", (e) => {
      const viewBtn = e.target.closest('[data-action="view-cs-order"]');
      if (!viewBtn) return;
      openDetailForOrder(viewBtn.getAttribute("data-order-code"));
    });

    document.getElementById("csConfigForm")?.addEventListener("submit", (e) => {
      e.preventDefault();
      saveConfig();
    });

    document.getElementById("csPackagesEditor")?.addEventListener("input", updatePackageHints);
    document.getElementById("anPriceXu")?.addEventListener("input", updatePackageHints);

    document.getElementById("btnTestAutoNhanh")?.addEventListener("click", checkAutoNhanhBalance);
    document.getElementById("btnQuickCheckCsXu")?.addEventListener("click", checkAutoNhanhBalance);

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
