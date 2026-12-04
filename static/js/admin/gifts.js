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

  function renderOrders() {
    const tbody = getTbody();
    if (!tbody) return;
    C.clearBulkSelection();

    const claimFilter = (document.getElementById("filterGiftClaimStatus")?.value || "ALL").toUpperCase();
    const q = (document.getElementById("searchGiftInput")?.value || "").trim().toLowerCase();

    const filtered = gOrders.filter((o) => {
      const cs = String(o.claim_status || "WAITING_PAYMENT").toUpperCase();
      if (claimFilter !== "ALL" && cs !== claimFilter) return false;
      if (!q) return true;
      const hay = [
        o.order_id,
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

    const pill = document.getElementById("giftTotalCountPill");
    if (pill) pill.textContent = `${filtered.length} đơn quà`;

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
        const wishPreview = wish ? (wish.length > 60 ? `${wish.slice(0, 60)}…` : wish) : "Không có lời chúc";
        const target = String(o.claimed_target || o.username || o.uid || o.code || o.link || o.target || "GIFT_PENDING");
        const giftUrl = o.gift_url || (o.gift_token ? `/gift/${o.gift_token}` : "");

        return `
          <tr data-order-id="${C.escapeHtml(oid)}">
            <td class="col-checkbox" data-label="Chọn"><input type="checkbox" class="order-select-cb order-checkbox" value="${C.escapeHtml(oid)}" data-order-code="${C.escapeHtml(oid)}"></td>
            <td class="col-nowrap" data-label="Mã Đơn">
              <strong>#${C.escapeHtml(oid)}</strong>
              <div style="margin-top:4px;">${C.statusBadgeHtml(st)}</div>
            </td>
            <td data-label="Dịch Vụ &amp; Gói">
              <span class="admin-badge ${svcMeta.cls}">${C.escapeHtml(svcMeta.label)}</span>
              <div style="margin-top:4px;"><strong>${C.escapeHtml(o.package_name || svcMeta.label)}</strong></div>
              ${o.zalo ? `<small class="text-muted">Zalo: <code>${C.escapeHtml(o.zalo)}</code></small>` : ""}
            </td>
            <td class="col-target" data-label="Người Gửi &amp; Lời Chúc">
              <div><strong class="text-pink"><i class="fa-solid fa-user-secret"></i> ${C.escapeHtml(sender)}</strong></div>
              <small class="text-muted" title="${C.escapeHtml(wish)}">${C.escapeHtml(wishPreview)}</small>
            </td>
            <td class="col-nowrap" data-label="Trạng Thái Quà">${C.giftClaimBadgeHtml(o.claim_status)}</td>
            <td class="col-target" data-label="Đích Nhận Quà"><code>${C.escapeHtml(target)}</code></td>
            <td class="col-nowrap" data-label="Số Tiền"><strong class="text-gold">${C.escapeHtml(o.amount_formatted || C.formatVND(o.amount || 0))}</strong></td>
            <td class="col-nowrap" data-label="Thời Gian"><small>${C.escapeHtml(C.formatTimeVN(o.created_time || o.created_at))}</small></td>
            <td class="col-nowrap" data-label="Hành Động">
              <div class="action-buttons-cell">
                ${
                  giftUrl
                    ? `<a href="${C.escapeHtml(giftUrl)}" target="_blank" rel="noopener noreferrer" class="btn-sm btn-secondary" title="Mở link nhận quà"><i class="fa-solid fa-up-right-from-square"></i> Mở link quà</a>`
                    : ""
                }
                ${
                  canApprove.has(st)
                    ? `<button type="button" class="btn-sm btn-accept" data-action="approve-order" data-order-code="${C.escapeHtml(oid)}"><i class="fa-solid fa-check"></i> Duyệt</button>`
                    : ""
                }
                <button type="button" class="btn-sm btn-push" data-action="push-order" data-order-code="${C.escapeHtml(oid)}"><i class="fa-solid fa-paper-plane"></i> Đẩy</button>
                <button type="button" class="btn-sm btn-delete" data-action="delete-order" data-order-code="${C.escapeHtml(oid)}"><i class="fa-solid fa-trash"></i> Xóa</button>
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

  function init() {
    document.getElementById("filterGiftService")?.addEventListener("change", loadOrders);
    document.getElementById("filterGiftClaimStatus")?.addEventListener("change", renderOrders);
    document.getElementById("searchGiftInput")?.addEventListener("input", () => {
      clearTimeout(gSearchTimer);
      gSearchTimer = setTimeout(renderOrders, 200);
    });
    document.getElementById("btnRefreshGiftOrders")?.addEventListener("click", loadOrders);

    window.addEventListener("admin:data-refresh", loadOrders);
    C.registerOrdersReloader(loadOrders);
    C.registerReloadHandler(loadOrders);
    loadOrders();
  }

  C.registerPage("gifts", init);
})();
