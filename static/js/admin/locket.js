/* ==========================================================================
   DTH ADMIN - Locket Gold Module
   ========================================================================== */
(function () {
  "use strict";

  const C = window.AdminCore;
  if (!C) return;

  const DEFAULT_AVATAR = "/static/favicon.svg";
  let gOrders = [];
  let gSearchTimer = null;
  let gOrderType = "normal";

  function getTbody() {
    return document.getElementById("lkOrdersTableBody");
  }

  function buildOrderLogText(o) {
    const parts = [];
    if (o.uid) parts.push(`UID: ${o.uid}`);
    if (o.grant_log) parts.push(String(o.grant_log));
    if (o.partner_log) parts.push(String(o.partner_log));
    if (o.cancel_reason) parts.push(`Lý do hủy: ${o.cancel_reason}`);
    return parts.join(" | ");
  }

  function updatePriceHints() {
    const pNo = Number(document.getElementById("locketPriceNoDns")?.value || 0);
    const pWith = Number(document.getElementById("locketPriceWithDns")?.value || 0);
    const hNo = document.getElementById("lkHintNoDns");
    const hWith = document.getElementById("lkHintWithDns");
    if (hNo) hNo.textContent = `Hiển thị khách: ${C.formatVND(pNo)}`;
    if (hWith) {
      const diff = pWith - pNo;
      hWith.textContent =
        diff > 0
          ? `Hiển thị khách: ${C.formatVND(pWith)} (Chênh +${C.formatVND(diff)} so với gói cơ bản)`
          : `Hiển thị khách: ${C.formatVND(pWith)}`;
    }
  }

  function updateFilteredSummary(filtered, statusVal, q) {
    const countEl = document.getElementById("lkFilteredCount");
    const revEl = document.getElementById("lkFilteredRevenue");
    const dnsEl = document.getElementById("lkFilteredDnsCount");
    const clearBtn = document.getElementById("btnClearLkFilter");

    let sumRev = 0;
    let dnsCount = 0;
    filtered.forEach((o) => {
      sumRev += Number(o.amount || 0);
      const pkgType = String(o.package_type || "").trim().toLowerCase();
      const pkgStr = `${pkgType} ${o.package_id || ""} ${o.package_name || ""}`.toLowerCase();
      if (
        pkgType === "no_dns" ||
        pkgStr.includes("no_dns") ||
        pkgStr.includes("không giữ") ||
        pkgStr.includes("khong giu")
      ) {
        return;
      }
      if (
        pkgType === "with_dns" ||
        pkgStr.includes("with_dns") ||
        pkgStr.includes("giữ gold") ||
        pkgStr.includes("vĩnh viễn")
      ) {
        dnsCount += 1;
      }
    });

    if (countEl) countEl.textContent = filtered.length.toLocaleString("vi-VN");
    if (revEl) revEl.textContent = C.formatVND(sumRev);
    if (dnsEl) dnsEl.textContent = dnsCount.toLocaleString("vi-VN");
    if (clearBtn) {
      clearBtn.style.display = statusVal !== "ALL" || Boolean(q) ? "inline-flex" : "none";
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

    const statusVal = (document.getElementById("filterLkStatus")?.value || "ALL").toUpperCase();
    const q = (document.getElementById("searchLkInput")?.value || "").trim().toLowerCase();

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
        o.username,
        o.claimed_target,
        o.display_name,
        o.uid,
        o.zalo,
        o.package_name,
        o.gift_token,
        o.gift_url,
        o.gift_full_url,
        o.sender_name,
      ]
        .map((x) => String(x || "").toLowerCase())
        .join(" ");
      return hay.includes(q);
    });

    updateFilteredSummary(filtered, statusVal, q);

    if (filtered.length === 0) {
      C.renderEmptyRow(tbody, 10, "Không có đơn Locket Gold nào khớp bộ lọc.");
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
        const user = String(o.claimed_target || o.username || o.target || "");
        const uidStr = String(o.uid || "");
        const avatar = o.profile_picture_url || DEFAULT_AVATAR;
        const rawLog = buildOrderLogText(o);
        const giftMetaHtml = C.renderGiftMetaHtml(o);
        const fullGiftUrl =
          typeof C.buildFullGiftUrl === "function"
            ? C.buildFullGiftUrl(o)
            : String(o.gift_full_url || o.gift_url || (o.gift_token ? `/gift/${o.gift_token}` : "")).trim();
        const isPendingGiftTarget =
          user.toUpperCase() === "GIFT_PENDING" || (Boolean(o.is_gift) && !user);

        const uidQuickHtml = uidStr
          ? `
            <div style="display:inline-flex;align-items:center;gap:5px;margin-bottom:3px;">
              <code class="font-mono" style="font-size:0.75rem;">${C.escapeHtml(uidStr)}</code>
              <button type="button" class="code-copy-btn" data-copy-text="${C.escapeHtml(uidStr)}" data-copy-msg="Đã sao chép UID ${C.escapeHtml(uidStr)}!" title="Sao chép UID Locket">
                <i class="fa-regular fa-copy"></i>
              </button>
            </div>
          `
          : "";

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
            <td class="col-target" data-label="Khách Hàng">
              <div class="lk-user-cell">
                <img src="${C.escapeHtml(avatar)}" alt="" class="lk-avatar-img" loading="lazy" onerror="this.onerror=null;this.src='/static/favicon.svg';">
                <div style="min-width:0;">
                  <div style="display:inline-flex;align-items:center;gap:5px;flex-wrap:wrap;">
                    ${
                      isPendingGiftTarget
                        ? '<span class="text-dim">Chờ người nhận mở quà</span>'
                        : `<strong class="text-pink font-semibold">@${C.escapeHtml(user || "N/A")}</strong>`
                    }
                    ${
                      user && !isPendingGiftTarget
                        ? `<button type="button" class="code-copy-btn" data-copy-text="${C.escapeHtml(user)}" data-copy-msg="Đã sao chép username @${C.escapeHtml(user)}!" title="Sao chép Username"><i class="fa-regular fa-copy"></i></button>`
                        : ""
                    }
                  </div>
                  ${o.display_name ? `<br><small class="text-dim">${C.escapeHtml(o.display_name)}</small>` : ""}
                </div>
              </div>
              ${giftMetaHtml}
            </td>
            <td data-label="Gói Đơn"><strong>${C.escapeHtml(o.package_name || "Locket Gold")}</strong></td>
            <td data-label="Log / UID">
              ${uidQuickHtml}
              <div>${C.shortLogPreview(rawLog, `Log Locket #${oid}`)}</div>
            </td>
            <td class="col-nowrap" data-label="Số Zalo">${C.zaloCellHtml(o.zalo)}</td>
            <td class="col-nowrap" data-label="Số Tiền">${C.orderAmountCellHtml(o)}</td>
            <td class="col-nowrap" data-label="Trạng Thái">${C.statusBadgeHtml(st)}</td>
            <td class="col-nowrap" data-label="Thời Gian"><small>${C.escapeHtml(C.formatTimeVN(o.created_time || o.created_at))}</small></td>
            <td class="col-nowrap action-buttons-cell" data-label="Thao Tác">
              <div class="action-buttons-cell">
                <button type="button" class="btn-sm btn-secondary" data-action="view-lk-order" data-order-code="${C.escapeHtml(oid)}" title="Xem chi tiết đơn"><i class="fa-regular fa-eye"></i></button>
                ${
                  showInlineApprove
                    ? `<button type="button" class="btn-sm btn-accept" data-action="approve-order" data-order-code="${C.escapeHtml(oid)}" title="Duyệt & Kích hoạt Gold"><i class="fa-solid fa-check"></i> Duyệt</button>`
                    : showInlineDone
                    ? `<button type="button" class="btn-sm btn-complete" data-action="complete-order" data-order-code="${C.escapeHtml(oid)}"><i class="fa-solid fa-circle-check"></i> Xong</button>`
                    : ""
                }
                <div class="admin-row-menu-wrap">
                  <button type="button" class="btn-sm btn-secondary admin-more-actions-btn" data-action-menu-trigger aria-haspopup="menu" aria-expanded="false" aria-label="Thao tác khác cho đơn #${C.escapeHtml(oid)}" title="Thao tác khác">
                    <i class="fa-solid fa-ellipsis" aria-hidden="true"></i>
                  </button>
                  <div class="admin-row-menu-panel" role="menu" hidden>
                    ${
                      o.is_gift && fullGiftUrl
                        ? `<button type="button" class="admin-menu-item" role="menuitem" data-copy-text="${C.escapeHtml(fullGiftUrl)}" data-copy-msg="Đã sao chép link quà tặng!" data-copied-label="Đã copy!">
                             <i class="fa-regular fa-copy" aria-hidden="true"></i> <span>Copy link quà</span>
                           </button>
                           <a href="${C.escapeHtml(fullGiftUrl)}" target="_blank" rel="noopener noreferrer" class="admin-menu-item" role="menuitem">
                             <i class="fa-solid fa-gift" aria-hidden="true"></i> <span>Mở hộp quà</span>
                           </a>
                           <div class="admin-menu-divider" role="separator"></div>`
                        : ""
                    }
                    <button type="button" class="admin-menu-item" role="menuitem" ${canEdit ? "" : "disabled"} data-action="edit-order-target" data-order-code="${C.escapeHtml(oid)}" data-order-target="${C.escapeHtml(isPendingGiftTarget ? "" : user)}" data-target-type="username">
                      <i class="fa-solid fa-pen" aria-hidden="true"></i> <span>Sửa Username</span>
                    </button>
                    <button type="button" class="admin-menu-item" role="menuitem" ${canRetry ? "" : "disabled"} data-action="push-order" data-order-code="${C.escapeHtml(oid)}">
                      <i class="fa-solid fa-bolt" aria-hidden="true"></i> <span>Cấp lại Gold</span>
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
      const data = await C.adminFetch(`/api/admin/orders?service=locket&order_type=${encodeURIComponent(gOrderType)}&t=${Date.now()}`);
      gOrders = Array.isArray(data.orders) ? data.orders : [];
      C.updateOrderTypeCounts("#lkOrderTypeTabs", data.counts);
      C.updateStatusPillCounts("#lkStatusPills", gOrders);
      renderOrders();
      C.refreshSidebarCounts && C.refreshSidebarCounts();
    } catch (err) {
      if (!err.isAuthRedirect && tbody) {
        C.renderEmptyRow(tbody, 10, err.message || "Không thể tải đơn Locket Gold.");
      }
    }
  }

  async function saveLocketPrices() {
    const pNo = parseInt(document.getElementById("locketPriceNoDns")?.value || "10000", 10) || 10000;
    const pWith = parseInt(document.getElementById("locketPriceWithDns")?.value || "30000", 10) || 30000;
    const btn = document.getElementById("btnSaveLocketPrices");
    const origHtml = btn ? btn.innerHTML : "";
    if (btn) {
      btn.disabled = true;
      btn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Đang lưu...';
    }
    try {
      await C.adminFetch("/api/admin/price", {
        method: "POST",
        body: JSON.stringify({ package_id: "no_dns", price: pNo }),
      });
      const res2 = await C.adminFetch("/api/admin/price", {
        method: "POST",
        body: JSON.stringify({ package_id: "with_dns", price: pWith }),
      });
      updatePriceHints();
      C.showToast(res2.msg || "Đã lưu bảng giá Locket Gold!", "success");
    } catch (err) {
      if (!err.isAuthRedirect) C.showToast(err.message || "Lỗi lưu bảng giá Locket.", "error");
    } finally {
      if (btn && btn.isConnected) {
        btn.disabled = false;
        btn.innerHTML = origHtml;
      }
    }
  }

  async function handleLocketLogin(e) {
    if (e) e.preventDefault();
    const email = (document.getElementById("locket_login_email")?.value || "").trim();
    const password = (document.getElementById("locket_login_pwd")?.value || "").trim();
    if (!email || !password) {
      C.showToast("Vui lòng nhập Email và Mật khẩu Locket!", "error");
      return;
    }
    const btn = document.getElementById("btn_locket_login");
    const origHtml = btn ? btn.innerHTML : "";
    if (btn) {
      btn.disabled = true;
      btn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Đang đăng nhập...';
    }
    try {
      const data = await C.adminFetch("/api/admin/locket/login", {
        method: "POST",
        body: JSON.stringify({ email, password }),
      });
      C.showToast(data.msg || "Đăng nhập Locket thành công!", "success");
    } catch (err) {
      if (!err.isAuthRedirect) C.showToast(err.message || "Đăng nhập Locket thất bại.", "error");
    } finally {
      if (btn && btn.isConnected) {
        btn.disabled = false;
        btn.innerHTML = origHtml;
      }
    }
  }

  async function handleImportRaw() {
    const rawEl = document.getElementById("locket_raw_input");
    const raw = (rawEl?.value || "").trim();
    if (!raw) {
      C.showToast("Vui lòng dán gói tin HTTP Catcher / Shadowrocket vào ô!", "error");
      return;
    }
    const btn = document.getElementById("btnImportLocketRaw");
    const origHtml = btn ? btn.innerHTML : "";
    if (btn) {
      btn.disabled = true;
      btn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Đang bóc tách...';
    }
    try {
      const data = await C.adminFetch("/api/admin/tokens/import-locket-raw", {
        method: "POST",
        body: JSON.stringify({ text: raw }),
      });
      if (rawEl) rawEl.value = "";
      C.showToast(data.msg || "Đã bóc tách và lưu cấu hình tra cứu Locket thành công!", "success");
    } catch (err) {
      if (!err.isAuthRedirect) C.showToast(err.message || "Bóc tách thất bại.", "error");
    } finally {
      if (btn && btn.isConnected) {
        btn.disabled = false;
        btn.innerHTML = origHtml;
      }
    }
  }

  async function loadConfig() {
    try {
      const data = await C.adminFetch(`/api/admin/config?t=${Date.now()}`);
      const cfg = data.config || {};
      const prices = cfg.locket_packages || cfg.prices || {};
      const pNo = document.getElementById("locketPriceNoDns");
      const pWith = document.getElementById("locketPriceWithDns");
      if (pNo && prices.no_dns?.price !== undefined) pNo.value = prices.no_dns.price;
      if (pWith && prices.with_dns?.price !== undefined) pWith.value = prices.with_dns.price;
      updatePriceHints();
    } catch (err) {
      if (!err.isAuthRedirect) C.showToast(err.message || "Không thể tải cấu hình Locket.", "error");
    }
  }

  async function copyShadowModuleUrl() {
    const inputEl = document.getElementById("locketShadowModuleUrl");
    const val = (inputEl?.value || "").trim();
    if (!val) {
      C.showToast("Không tìm thấy link Module Shadowrocket.", "warning");
      return;
    }
    try {
      if (navigator.clipboard && typeof navigator.clipboard.writeText === "function") {
        await navigator.clipboard.writeText(val);
      } else {
        throw new Error("Clipboard API unavailable");
      }
      C.showToast("Đã sao chép link Module Shadowrocket!", "success");
    } catch (_) {
      try {
        const ta = document.createElement("textarea");
        ta.value = val;
        ta.style.cssText = "position:fixed;top:-9999px;left:-9999px;opacity:0;";
        document.body.appendChild(ta);
        ta.select();
        document.execCommand("copy");
        ta.remove();
        C.showToast("Đã sao chép link Module Shadowrocket!", "success");
      } catch (err) {
        C.showToast("Không thể sao chép: " + (err?.message || "Lỗi trình duyệt"), "error");
      }
    }
  }

  function clearFilters() {
    const searchEl = document.getElementById("searchLkInput");
    const statusSel = document.getElementById("filterLkStatus");
    if (searchEl) searchEl.value = "";
    if (statusSel) statusSel.value = "all";
    document.querySelectorAll("#lkStatusPills .status-pill").forEach((pill) => {
      const st = String(pill.getAttribute("data-status") || "").toLowerCase();
      pill.classList.toggle("active", st === "all");
    });
    renderOrders();
  }

  function initPasswordToggles() {
    document.querySelectorAll("#panel-locket .btn-toggle-pw").forEach((btn) => {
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

    C.bindStatusFilterSync({
      selectEl: "filterLkStatus",
      pillContainer: document.querySelector('[data-filter-group="lk-status"]') || document.getElementById("lkStatusPills"),
      onChange: renderOrders,
    });

    const searchInp = document.getElementById("searchLkInput");
    if (searchInp) {
      searchInp.addEventListener("input", () => {
        clearTimeout(gSearchTimer);
        gSearchTimer = setTimeout(renderOrders, 180);
      });
    }

    document.getElementById("btnClearLkFilter")?.addEventListener("click", clearFilters);

    getTbody()?.addEventListener("click", (e) => {
      const viewBtn = e.target.closest('[data-action="view-lk-order"]');
      if (!viewBtn) return;
      openDetailForOrder(viewBtn.getAttribute("data-order-code"));
    });

    document.getElementById("locketPriceNoDns")?.addEventListener("input", updatePriceHints);
    document.getElementById("locketPriceWithDns")?.addEventListener("input", updatePriceHints);

    document.getElementById("btnRefreshLkOrders")?.addEventListener("click", loadOrders);
    document.getElementById("btnSaveLocketPrices")?.addEventListener("click", saveLocketPrices);
    document.getElementById("btnCopyShadowModuleUrl")?.addEventListener("click", copyShadowModuleUrl);
    document.getElementById("btn_locket_login")?.addEventListener("click", handleLocketLogin);
    document.getElementById("btnImportLocketRaw")?.addEventListener("click", handleImportRaw);

    window.addEventListener("admin:data-refresh", loadOrders);
    document.querySelectorAll("#lkOrderTypeTabs .order-type-tab").forEach((el) => {
      const isActive = String(el.dataset.orderType || "").toLowerCase() === gOrderType;
      el.classList.toggle("active", isActive);
      el.setAttribute("aria-selected", isActive ? "true" : "false");
    });
    C.bindOrderTypeTabs("#lkOrderTypeTabs", (nextType) => {
      gOrderType = nextType;
      loadOrders();
    });
    C.registerOrdersReloader(loadOrders);
    C.registerReloadHandler(() => Promise.all([loadOrders(), loadConfig()]));
    Promise.all([loadOrders(), loadConfig()]);
  }

  C.registerPage("locket", init);
})();
