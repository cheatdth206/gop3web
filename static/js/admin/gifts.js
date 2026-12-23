/* ==========================================================================
   DTH ADMIN - Dedicated Gift Orders Management Module (/admin/gifts)
   ========================================================================== */
(function () {
  "use strict";

  const C = window.AdminCore;
  if (!C) return;

  let gOrders = [];
  let gSearchTimer = null;

  const SERVICE_BADGE_MAP = {
    locket: { label: "Locket Gold", cls: "badge-pink" },
    hotlike: { label: "Tăng Hot", cls: "badge-yellow" },
    chungsuc: { label: "Chung Sức", cls: "badge-blue" },
    mxh: { label: "Mạng Xã Hội", cls: "badge-purple" },
    premium: { label: "Chợ Premium", cls: "badge-green" },
  };

  function getTbody() {
    return document.getElementById("giftOrdersTableBody");
  }

  function setText(id, val) {
    const el = document.getElementById(id);
    if (el) el.textContent = val;
  }

  function buildFullGiftUrl(o) {
    const raw = String(o.gift_url || (o.gift_token ? `/gift/${o.gift_token}` : "")).trim();
    if (!raw) return "";
    if (/^https?:\/\//i.test(raw)) return raw;
    return `${window.location.origin}${raw.startsWith("/") ? "" : "/"}${raw}`;
  }

  function buildOrderLogText(o) {
    const parts = [];
    if (o.sender_name) parts.push(`Người gửi: ${o.sender_name}`);
    if (o.wish_message) parts.push(`Lời chúc: ${o.wish_message}`);
    if (o.gift_token) parts.push(`Token quà: ${o.gift_token}`);
    if (o.partner_log) parts.push(String(o.partner_log));
    if (o.grant_log) parts.push(String(o.grant_log));
    return parts.join(" | ");
  }

  function updateOverviewStats() {
    let waiting = 0;
    let ready = 0;
    let claimed = 0;
    let paidRevenue = 0;
    const unpaidStatuses = new Set(["PENDING", "WAITING_PAYMENT", "EXPIRED", "CANCELLED", "CANCELED"]);

    gOrders.forEach((o) => {
      const cs = String(o.claim_status || "WAITING_PAYMENT").toUpperCase();
      if (cs === "READY") ready += 1;
      else if (cs === "CLAIMED") claimed += 1;
      else waiting += 1;

      const st = String(o.status || "PENDING").toUpperCase();
      if (!unpaidStatuses.has(st)) {
        paidRevenue += Number(o.amount || 0);
      }
    });

    setText("giftStatTotal", gOrders.length.toLocaleString("vi-VN"));
    setText("giftStatReady", ready.toLocaleString("vi-VN"));
    setText("giftStatClaimed", claimed.toLocaleString("vi-VN"));
    setText("giftStatRevenue", C.formatVND(paidRevenue));

    setText("giftPillAll", String(gOrders.length));
    setText("giftPillWaiting", String(waiting));
    setText("giftPillReady", String(ready));
    setText("giftPillClaimed", String(claimed));
  }

  function updateFilteredSummary(filtered, hasActiveFilter) {
    const sumRev = filtered.reduce((acc, o) => acc + Number(o.amount || 0), 0);
    setText("giftFilteredCount", filtered.length.toLocaleString("vi-VN"));
    setText("giftFilteredRevenue", C.formatVND(sumRev));
    const pill = document.getElementById("giftTotalCountPill");
    if (pill) pill.textContent = `${filtered.length} đơn quà`;

    const clearBtn = document.getElementById("btnClearGiftFilter");
    if (clearBtn) clearBtn.style.display = hasActiveFilter ? "inline-flex" : "none";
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
      C.openLogModal(`Chi tiết đơn quà #${order.order_id}`, rawLog || JSON.stringify(order, null, 2));
    }
  }

  function renderOrders() {
    const tbody = getTbody();
    if (!tbody) return;
    C.clearBulkSelection();

    updateOverviewStats();

    const claimFilter = (document.getElementById("filterGiftClaimStatus")?.value || "ALL").toUpperCase();
    const payFilter = (document.getElementById("filterGiftPayStatus")?.value || "ALL").toUpperCase();
    const svcVal = (document.getElementById("filterGiftService")?.value || "all").toLowerCase();
    const q = (document.getElementById("searchGiftInput")?.value || "").trim().toLowerCase();

    const filtered = gOrders.filter((o) => {
      const cs = String(o.claim_status || "WAITING_PAYMENT").toUpperCase();
      if (claimFilter !== "ALL" && cs !== claimFilter) return false;

      const st = String(o.status || "PENDING").toUpperCase();
      if (payFilter !== "ALL" && st !== payFilter) return false;

      if (!q) return true;
      const hay = [
        o.order_id,
        o.batch_code,
        o.cart_id,
        o.cart_batch_id,
        o.voucher_code,
        o.service_type,
        o.package_name,
        o.sender_name,
        o.wish_message,
        o.claimed_target,
        o.username,
        o.uid,
        o.link,
        o.zalo,
        o.gift_token,
      ]
        .map((x) => String(x || "").toLowerCase())
        .join(" ");
      return hay.includes(q);
    });

    const hasActiveFilter =
      svcVal !== "all" || claimFilter !== "ALL" || payFilter !== "ALL" || Boolean(q);
    updateFilteredSummary(filtered, hasActiveFilter);

    if (filtered.length === 0) {
      C.renderEmptyRow(tbody, 9, "Không có đơn quà tặng nào khớp bộ lọc.");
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
        const svc = String(o.service_type || "").toLowerCase();
        const svcMeta = SERVICE_BADGE_MAP[svc] || { label: svc || "Dịch vụ", cls: "badge-blue" };
        const sender = String(o.sender_name || "").trim() || "Ẩn danh";
        const wish = String(o.wish_message || "").trim();
        const target = String(
          o.claimed_target || o.username || o.uid || o.code || o.link || o.target || "GIFT_PENDING"
        );
        const isPendingTarget = target.toUpperCase() === "GIFT_PENDING";
        const giftUrl = o.gift_url || (o.gift_token ? `/gift/${o.gift_token}` : "");
        const fullGiftUrl = buildFullGiftUrl(o);

        const targetHtml = isPendingTarget
          ? '<span class="text-dim"><code>Chờ người nhận mở quà</code></span>'
          : `
            <div style="display:inline-flex;align-items:center;gap:6px;flex-wrap:wrap;">
              <code>${C.escapeHtml(target)}</code>
              <button type="button" class="code-copy-btn" data-copy-text="${C.escapeHtml(target)}" data-copy-msg="Đã sao chép đích nhận quà ${C.escapeHtml(target)}!" title="Sao chép đích nhận quà">
                <i class="fa-regular fa-copy"></i>
              </button>
            </div>
          `;

        const wishHtml = wish
          ? `<div class="gift-wish-box">${C.shortLogPreview(wish, `Lời chúc đơn #${oid}`)}</div>`
          : '<small class="text-dim">Không kèm lời chúc</small>';

        return `
          <tr data-order-id="${C.escapeHtml(oid)}">
            <td class="col-checkbox" data-label="Chọn"><input type="checkbox" class="order-select-cb order-checkbox" value="${C.escapeHtml(oid)}" data-order-code="${C.escapeHtml(oid)}"></td>
            <td class="col-nowrap" data-label="Mã Đơn">
              ${C.orderIdCellHtml(oid, o)}
              <div style="margin-top:4px;">${st === "COMPLETED" || st === "DONE" ? '<span class="admin-status-pill status-completed">Hoàn tất</span>' : C.statusBadgeHtml(st)}</div>
            </td>
            <td data-label="Dịch Vụ &amp; Gói">
              <span class="admin-badge ${svcMeta.cls}">${C.escapeHtml(svcMeta.label)}</span>
              <div style="margin-top:4px;"><strong>${C.escapeHtml(o.package_name || svcMeta.label)}</strong></div>
              <div style="margin-top:4px;">${C.zaloCellHtml(o.zalo)}</div>
            </td>
            <td class="col-target" data-label="Người Gửi &amp; Lời Chúc">
              <div><strong class="text-pink"><i class="fa-solid fa-user-secret"></i> ${C.escapeHtml(sender)}</strong></div>
              ${wishHtml}
            </td>
            <td class="col-nowrap" data-label="Trạng Thái Quà">${C.giftClaimBadgeHtml(o.claim_status)}</td>
            <td class="col-target" data-label="Đích Nhận Quà">${targetHtml}</td>
            <td class="col-nowrap" data-label="Số Tiền">${C.orderAmountCellHtml(o)}</td>
            <td class="col-nowrap" data-label="Thời Gian"><small>${C.escapeHtml(C.formatTimeVN(o.created_time || o.created_at))}</small></td>
            <td class="col-nowrap action-buttons-cell" data-label="Hành Động">
              <div class="action-buttons-cell">
                <button type="button" class="btn-sm btn-secondary" data-action="view-gift-order" data-order-code="${C.escapeHtml(oid)}" title="Xem chi tiết đơn quà"><i class="fa-regular fa-eye"></i></button>
                ${
                  fullGiftUrl
                    ? `<button type="button" class="btn-sm btn-push" data-copy-text="${C.escapeHtml(fullGiftUrl)}" data-copy-msg="Đã sao chép Link nhận quà đơn #${C.escapeHtml(oid)}!" title="Sao chép đầy đủ Link nhận quà gửi khách"><i class="fa-regular fa-copy"></i> Copy Link</button>`
                    : ""
                }
                ${
                  giftUrl
                    ? `<a href="${C.escapeHtml(giftUrl)}" target="_blank" rel="noopener noreferrer" class="btn-sm btn-secondary" title="Mở trang hộp quà"><i class="fa-solid fa-up-right-from-square"></i> Mở</a>`
                    : ""
                }
                ${
                  canApprove.has(st)
                    ? `<button type="button" class="btn-sm btn-accept" data-action="approve-order" data-order-code="${C.escapeHtml(oid)}" title="Duyệt thanh toán đơn quà"><i class="fa-solid fa-check"></i> Duyệt</button>`
                    : ""
                }
                <button type="button" class="btn-sm btn-edit" data-action="edit-order-target" data-order-code="${C.escapeHtml(oid)}" data-order-target="${C.escapeHtml(isPendingTarget ? "" : target)}" data-target-type="target" title="Cập nhật đích nhận quà"><i class="fa-solid fa-pen"></i></button>
                <button type="button" class="btn-sm btn-push" data-action="push-order" data-order-code="${C.escapeHtml(oid)}" title="Đẩy xử lý đơn"><i class="fa-solid fa-paper-plane"></i> Đẩy</button>
                <button type="button" class="btn-sm btn-complete" data-action="complete-order" data-order-code="${C.escapeHtml(oid)}" title="Hoàn tất đơn"><i class="fa-solid fa-circle-check"></i></button>
                <button type="button" class="btn-sm btn-delete" data-action="delete-order" data-order-code="${C.escapeHtml(oid)}" title="Xóa đơn"><i class="fa-solid fa-trash"></i></button>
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
    if (tbody) C.renderSkeletonRows(tbody, 9, 4);
    const svc = (document.getElementById("filterGiftService")?.value || "all").toLowerCase();
    try {
      const data = await C.adminFetch(`/api/admin/orders?service=${encodeURIComponent(svc)}&order_type=gift&t=${Date.now()}`);
      gOrders = Array.isArray(data.orders) ? data.orders : [];
      renderOrders();
      if (typeof C.refreshSidebarCounts === "function") C.refreshSidebarCounts();
    } catch (err) {
      if (!err.isAuthRedirect && tbody) {
        C.renderEmptyRow(tbody, 9, err.message || "Không thể tải danh sách đơn quà tặng.");
      }
    }
  }

  function syncClaimPillsFromSelect() {
    const cur = (document.getElementById("filterGiftClaimStatus")?.value || "ALL").toUpperCase();
    document.querySelectorAll("#giftClaimStatusPills .status-pill").forEach((pill) => {
      const val = (pill.getAttribute("data-claim-status") || "ALL").toUpperCase();
      pill.classList.toggle("active", val === cur);
    });
  }

  function clearFilters() {
    const svcSel = document.getElementById("filterGiftService");
    const claimSel = document.getElementById("filterGiftClaimStatus");
    const paySel = document.getElementById("filterGiftPayStatus");
    const searchEl = document.getElementById("searchGiftInput");

    const needReload = svcSel && svcSel.value !== "all";
    if (svcSel) svcSel.value = "all";
    if (claimSel) claimSel.value = "ALL";
    if (paySel) paySel.value = "ALL";
    if (searchEl) searchEl.value = "";
    syncClaimPillsFromSelect();

    if (needReload) loadOrders();
    else renderOrders();
  }

  function init() {
    document.getElementById("filterGiftService")?.addEventListener("change", loadOrders);
    document.getElementById("filterGiftPayStatus")?.addEventListener("change", renderOrders);
    document.getElementById("filterGiftClaimStatus")?.addEventListener("change", () => {
      syncClaimPillsFromSelect();
      renderOrders();
    });

    document.getElementById("giftClaimStatusPills")?.addEventListener("click", (e) => {
      const pill = e.target.closest("[data-claim-status]");
      if (!pill) return;
      const val = pill.getAttribute("data-claim-status") || "ALL";
      const sel = document.getElementById("filterGiftClaimStatus");
      if (sel) sel.value = val;
      syncClaimPillsFromSelect();
      renderOrders();
    });

    document.getElementById("searchGiftInput")?.addEventListener("input", () => {
      clearTimeout(gSearchTimer);
      gSearchTimer = setTimeout(renderOrders, 180);
    });

    document.getElementById("btnClearGiftFilter")?.addEventListener("click", clearFilters);
    document.getElementById("btnRefreshGiftOrders")?.addEventListener("click", loadOrders);

    getTbody()?.addEventListener("click", (e) => {
      const viewBtn = e.target.closest('[data-action="view-gift-order"]');
      if (!viewBtn) return;
      openDetailForOrder(viewBtn.getAttribute("data-order-code"));
    });

    window.addEventListener("admin:data-refresh", loadOrders);
    C.registerOrdersReloader(loadOrders);
    C.registerReloadHandler(loadOrders);
    loadOrders();
  }

  C.registerPage("gifts", init);
})();
