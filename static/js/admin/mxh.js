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
    const link = String(o.claimed_target || o.link || "");
    const pLow = `${o.platform || ""} ${link}`.toLowerCase();
    if (pLow.includes("tiktok")) return '<span class="admin-badge badge-pink"><i class="fa-brands fa-tiktok"></i> TikTok</span>';
    if (pLow.includes("facebook") || pLow.includes("fb.")) return '<span class="admin-badge badge-blue"><i class="fa-brands fa-facebook"></i> Facebook</span>';
    if (pLow.includes("instagram")) return '<span class="admin-badge badge-purple"><i class="fa-brands fa-instagram"></i> Instagram</span>';
    if (pLow.includes("youtube") || pLow.includes("youtu.be")) return '<span class="admin-badge badge-red"><i class="fa-brands fa-youtube"></i> YouTube</span>';
    if (pLow.includes("telegram") || pLow.includes("t.me")) return '<span class="admin-badge badge-blue"><i class="fa-brands fa-telegram"></i> Telegram</span>';
    if (pLow.includes("threads")) return '<span class="admin-badge badge-purple"><i class="fa-brands fa-threads"></i> Threads</span>';
    if (pLow.includes("shopee")) return '<span class="admin-badge badge-yellow"><i class="fa-solid fa-bag-shopping"></i> Shopee</span>';
    if (pLow.includes("twitter") || pLow.includes("x.com")) return '<span class="admin-badge badge-blue"><i class="fa-brands fa-x-twitter"></i> X / Twitter</span>';
    return '<span class="admin-badge badge-blue"><i class="fa-solid fa-share-nodes"></i> MXH</span>';
  }

  function updateFilteredOrdersSummary(filtered, platVal, statusVal, q) {
    const countEl = document.getElementById("mxhFilteredCount");
    const revEl = document.getElementById("mxhFilteredRevenue");
    const qtyEl = document.getElementById("mxhFilteredQuantity");
    const clearBtn = document.getElementById("btnClearMxhFilter");

    let sumRev = 0;
    let sumQty = 0;
    let collected = 0;
    filtered.forEach((o) => {
      sumRev += Number(o.amount || 0);
      if ((o.paid_at || o.bank_trans_id) && !["CANCELLED", "CANCELED", "REFUNDED", "PENDING", "WAITING_PAYMENT", "EXPIRED", "PARTIAL_PAID"].includes(String(o.status || "").toUpperCase())) collected += Number(o.amount || 0);
      sumQty += Number(o.quantity || o.count || 0);
    });

    if (countEl) countEl.textContent = filtered.length.toLocaleString("vi-VN");
    if (revEl) revEl.textContent = C.formatVND(sumRev);
    const cashEl = document.getElementById("mxhFilteredPaid");
    if (cashEl) cashEl.textContent = C.formatVND(collected);
    if (qtyEl) qtyEl.textContent = sumQty.toLocaleString("vi-VN");
    if (clearBtn) {
      const hasFilter = platVal !== "all" || statusVal !== "ALL" || Boolean(q);
      clearBtn.style.display = hasFilter ? "inline-flex" : "none";
    }
  }

  function updateCatalogSummary(filtered) {
    const fCountEl = document.getElementById("mxhCatalogFilteredCount");
    const actCountEl = document.getElementById("mxhCatalogActiveCount");
    const inactCountEl = document.getElementById("mxhCatalogInactiveCount");

    let act = 0;
    let inact = 0;
    filtered.forEach((s) => {
      if (s.active !== false) act += 1;
      else inact += 1;
    });

    if (fCountEl) fCountEl.textContent = filtered.length.toLocaleString("vi-VN");
    if (actCountEl) actCountEl.textContent = act.toLocaleString("vi-VN");
    if (inactCountEl) inactCountEl.textContent = inact.toLocaleString("vi-VN");
  }

  function updateMarginLiveHint() {
    const marginVal = Number(document.getElementById("setTtMargin")?.value || 0);
    const hintEl = document.getElementById("mxhMarginLiveHint");
    if (hintEl && Number.isFinite(marginVal) && marginVal >= 0) {
      const sampleSale = Math.round(10000 * (1 + marginVal / 100));
      const profit = sampleSale - 10000;
      hintEl.textContent = `Ví dụ: Gốc 10.000đ → Bán ${C.formatVND(sampleSale)} (Lãi +${C.formatVND(profit)})`;
    }
    document.querySelectorAll(".btn-quick-margin").forEach((btn) => {
      btn.classList.toggle("is-selected", Number(btn.dataset.margin) === marginVal);
    });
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
        const pLow = `${o.platform || ""} ${o.claimed_target || o.link || ""}`.toLowerCase();
        if (!pLow.includes(platVal)) return false;
      }
      if (!q) return true;
      const hay = [
        o.order_id,
        o.batch_code,
        o.cart_id,
        o.cart_batch_id,
        o.voucher_code,
        o.link,
        o.claimed_target,
        o.zalo,
        o.package_name,
        o.service_name,
        o.tangtim_order_id,
        o.partner_order_id,
      ]
        .map((x) => String(x || "").toLowerCase())
        .join(" ");
      return hay.includes(q);
    });

    updateFilteredOrdersSummary(filtered, platVal, statusVal, q);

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
        const ttId = String(o.tangtim_order_id || o.partner_order_id || "");
        const partnerSid = String(o.tangtim_service_id || o.package_id || o.service_id || "").trim();
        const isDoneOrder = st === "COMPLETED" || st === "SUCCESS" || st === "DONE";
        const isSidInvalidRaw =
          !/^[1-9]\d*$/.test(partnerSid) ||
          /invalid service/i.test(String(o.tangtim_error || o.error_msg || o.cancel_reason || ""));
        // Đơn đã hoàn thành: chỉ hiện nhãn lịch sử trung tính, không báo đỏ.
        const isSidInvalid = isSidInvalidRaw && !isDoneOrder;
        const sidHistoryNote = isSidInvalidRaw && isDoneOrder;
        const partnerSidHtml = `<div style="margin-top:3px;"><small class="text-dim">Service ID đối tác: <code class="${
          isSidInvalid ? "text-red" : "text-cyan"
        }">${partnerSid ? "#" + C.escapeHtml(partnerSid) : "CHƯA CÓ"}</code>${
          isSidInvalid
            ? ' <span class="admin-badge badge-red">Lỗi Service ID</span>'
            : sidHistoryNote
              ? ' <span class="admin-badge badge-gray" title="Đơn hoàn thành trước khi đổi danh mục gói">Lịch sử</span>'
              : ""
        }</small></div>`;
        const rawLog = buildOrderLogText(o);
        const isPendingGiftTarget = link.toUpperCase() === "GIFT_PENDING";
        const linkHtml = link
          ? isPendingGiftTarget
            ? `<code>${C.escapeHtml(link)}</code>`
            : `
              <div style="display:inline-flex;align-items:center;gap:6px;max-width:100%;">
                <a href="${C.escapeHtml(link)}" target="_blank" rel="noopener noreferrer" class="admin-link-truncate" title="${C.escapeHtml(link)}"><i class="fa-solid fa-arrow-up-right-from-square"></i> ${C.escapeHtml(link)}</a>
                <button type="button" class="code-copy-btn" data-copy-text="${C.escapeHtml(link)}" data-copy-msg="Đã sao chép link mục tiêu!" title="Sao chép link"><i class="fa-regular fa-copy"></i></button>
              </div>
            `
          : '<span class="text-dim">Không có link</span>';
        const giftMetaHtml = C.renderGiftMetaHtml(o);
        const ttBadgeHtml = ttId
          ? `
            <div style="display:inline-flex;align-items:center;gap:5px;margin-bottom:3px;">
              <code class="text-cyan">#${C.escapeHtml(ttId)}</code>
              <button type="button" class="code-copy-btn" data-copy-text="${C.escapeHtml(ttId)}" data-copy-msg="Đã sao chép mã TangTim #${C.escapeHtml(ttId)}!" title="Sao chép mã TangTim"><i class="fa-regular fa-copy"></i></button>
            </div>
          `
          : "";

        const hasPayment = Boolean(o.paid_at || o.bank_trans_id);
        const hasProvider = Boolean(o.partner_order_id || o.tangtim_order_id || o.autonhanh_order_id);
        const canRetry = hasPayment && !hasProvider && ["PAID", "FAILED", "MANUAL_REVIEW"].includes(st);
        const canEdit = !hasProvider && ["PENDING", "WAITING_PAYMENT", "PAID", "FAILED", "MANUAL_REVIEW"].includes(st);
        const canDone = hasPayment && ["PAID", "FAILED", "MANUAL_REVIEW", "PROCESSING"].includes(st);
        const pst = String(o.partner_status || "").toUpperCase();
        const showInlineRetryPush =
          canRetry &&
          (pst === "FAILED" || Boolean(o.error_msg || o.tangtim_error || o.partner_push_error || o.needs_sync_verify));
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
            <td data-label="Dịch Vụ">${detectPlatformBadge(o)}<div style="margin-top:4px;"><strong>${C.escapeHtml(o.package_name || o.service_name || "Dịch vụ MXH")}</strong></div>${partnerSidHtml}</td>
            <td class="col-target" data-label="Link / Zalo">
              ${linkHtml}
              <div style="margin-top:4px;">${C.zaloCellHtml(o.zalo)}</div>
              ${giftMetaHtml}
            </td>
            <td class="col-nowrap" data-label="Số Lượng"><strong class="text-cyan">${C.escapeHtml(qty)}</strong></td>
            <td class="col-nowrap" data-label="Số Tiền">${C.orderAmountCellHtml(o)}</td>
            <td class="col-nowrap" data-label="Trạng Thái">${C.statusBadgeHtml(st)}</td>
            <td class="col-nowrap" data-label="Thời Gian"><small>${C.escapeHtml(C.formatTimeVN(o.created_time || o.created_at))}</small></td>
            <td data-label="Log Đối Tác">
              ${ttBadgeHtml}
              <div>${C.shortLogPreview(rawLog, `Log MXH #${oid}`)}</div>
            </td>
            <td class="col-nowrap action-buttons-cell" data-label="Thao Tác">
              <div class="action-buttons-cell">
                <button type="button" class="btn-sm btn-secondary" data-action="view-mxh-order" data-order-code="${C.escapeHtml(oid)}" title="Xem chi tiết đơn"><i class="fa-regular fa-eye"></i></button>
                ${
                  showInlineRetryPush
                    ? isSidInvalid
                      ? `<button type="button" class="btn-sm btn-warning" data-action="view-mxh-order" data-order-code="${C.escapeHtml(oid)}" title="Sửa Service ID đối tác và đẩy lại"><i class="fa-solid fa-rotate-right"></i> Đẩy lại (Sửa ID)</button>`
                      : `<button type="button" class="btn-sm btn-warning" data-action="push-order" data-order-code="${C.escapeHtml(oid)}" title="Đẩy lại đơn sang đối tác"><i class="fa-solid fa-rotate-right"></i> Đẩy lại</button>`
                    : ""
                }
                ${
                  showInlineApprove
                    ? `<button type="button" class="btn-sm btn-accept" data-action="approve-order" data-order-code="${C.escapeHtml(oid)}"><i class="fa-solid fa-check"></i> Duyệt</button>`
                    : showInlineDone
                    ? `<button type="button" class="btn-sm btn-complete" data-action="complete-order" data-order-code="${C.escapeHtml(oid)}"><i class="fa-solid fa-circle-check"></i> Xong</button>`
                    : ""
                }
                <div class="admin-row-menu-wrap">
                  <button type="button" class="btn-sm btn-secondary admin-more-actions-btn" data-action-menu-trigger aria-haspopup="menu" aria-expanded="false" aria-label="Thao tác khác cho đơn #${C.escapeHtml(oid)}" title="Thao tác khác">
                    <i class="fa-solid fa-ellipsis" aria-hidden="true"></i>
                  </button>
                  <div class="admin-row-menu-panel" role="menu" hidden>
                    <button type="button" class="admin-menu-item" role="menuitem" ${canEdit ? "" : "disabled"} data-action="edit-order-target" data-order-code="${C.escapeHtml(oid)}" data-order-target="${C.escapeHtml(link)}" data-target-type="link">
                      <i class="fa-solid fa-pen" aria-hidden="true"></i> <span>Sửa Link</span>
                    </button>
                    <button type="button" class="admin-menu-item" role="menuitem" ${canRetry ? "" : "disabled"} data-action="push-order" data-order-code="${C.escapeHtml(oid)}">
                      <i class="fa-solid fa-paper-plane" aria-hidden="true"></i> <span>Đẩy đơn</span>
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
    const tbody = getOrdersTbody();
    C.clearBulkSelection();
    if (tbody) C.renderSkeletonRows(tbody, 10, 4);
    try {
      const data = await C.adminFetch(`/api/admin/orders?service=mxh&order_type=${encodeURIComponent(gOrderType)}&t=${Date.now()}`);
      gOrders = Array.isArray(data.orders) ? data.orders : [];
      C.updateOrderTypeCounts("#mxhOrderTypeTabs", data.counts);
      C.updateStatusPillCounts("#mxhStatusPills", gOrders);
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
      updateMarginLiveHint();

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
      updateMarginLiveHint();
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
    const subBtn = document.getElementById("btnSubnavCheckTtBal");
    const origHtml = btn ? btn.innerHTML : "";
    if (btn) {
      btn.disabled = true;
      btn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Đang kiểm tra...';
    }
    if (subBtn) subBtn.disabled = true;
    try {
      const data = await C.adminFetch("/api/admin/tangtim/balance");
      const balEl = document.getElementById("balTangTim");
      if (balEl) balEl.textContent = data.balance_formatted || `${data.balance_usd ?? 0}$`;
      C.showToast(`Số dư TangTim: ${data.balance_usd ?? 0}$ (~${data.balance_formatted || "0đ"})`, "success");
    } catch (err) {
      if (!err.isAuthRedirect) C.showToast(err.message || "Không thể lấy số dư TangTim.", "error");
    } finally {
      if (btn && btn.isConnected) {
        btn.disabled = false;
        btn.innerHTML = origHtml;
      }
      if (subBtn && subBtn.isConnected) subBtn.disabled = false;
    }
  }

  function renderConnDiagResult(res) {
    const box = document.getElementById("mxhConnDiagResult");
    if (!box || !res) return;
    const isOk = Boolean(res.ok || res.success);
    const statusText = res.status_code !== null && res.status_code !== undefined ? `HTTP ${res.status_code}` : "HTTP N/A";
    const titlePart = res.title ? ` • Title: <code>${C.escapeHtml(res.title)}</code>` : "";
    const cfPart = (res.cf_mitigated ? ` • cf-mitigated: <code>${C.escapeHtml(res.cf_mitigated)}</code>` : "")
      + (res.server ? ` • Server: <code>${C.escapeHtml(res.server)}</code>` : "")
      + (res.curl_cffi_available === false ? " • <strong>curl_cffi: CHƯA CÀI</strong>" : "");
    const proxyPart = res.via_proxy ? " • Proxy: <strong>BẬT</strong>" : " • Proxy: Trực tiếp";
    const transportPart = res.transport ? ` • Transport: <code>${C.escapeHtml(res.transport)}</code>` : "";
    const latPart = Number.isFinite(Number(res.latency_ms)) ? ` • ${Math.round(Number(res.latency_ms))}ms` : "";
    const badgeCls = isOk ? "badge-emerald" : "badge-red";
    const headline = isOk ? "KẾT NỐI OK" : "KẾT NỐI LỖI";
    box.style.display = "block";
    box.innerHTML = `
      <div style="display:flex;flex-wrap:wrap;align-items:center;gap:8px;margin-bottom:4px;">
        <span class="admin-badge ${badgeCls}">${headline}</span>
        <strong>${C.escapeHtml(statusText)}</strong>
        <span><code>${C.escapeHtml(res.api_url || "")}</code></span>
        <small class="text-dim">${transportPart}${proxyPart}${latPart}${cfPart}${titlePart}</small>
      </div>
      <div style="font-size:0.9rem;">${C.escapeHtml(res.msg || res.error || "")}</div>
    `;
  }

  async function testMxhConnection() {
    const btn = document.getElementById("btnTestMxhConn");
    const origHtml = btn ? btn.innerHTML : "";
    if (btn) {
      btn.disabled = true;
      btn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Đang test...';
    }
    const payload = {
      api_url: (document.getElementById("ttApiUrl")?.value || "").trim(),
      action: "balance",
    };
    const keyVal = (document.getElementById("ttApiKey")?.value || "").trim();
    if (keyVal) payload.api_key = keyVal;

    try {
      const data = await C.adminFetch("/api/admin/mxh/test-connection", {
        method: "POST",
        body: JSON.stringify(payload),
      });
      renderConnDiagResult(data);
      if (data.balance_formatted) {
        const balEl = document.getElementById("balTangTim");
        if (balEl) balEl.textContent = data.balance_formatted;
      }
      C.showToast(data.msg || "Kết nối MXH thành công!", (data.ok || data.success) ? "success" : "error");
    } catch (err) {
      if (err && err.data) renderConnDiagResult(err.data);
      if (!err.isAuthRedirect) C.showToast(err.message || "Test kết nối MXH thất bại.", "error");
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
    updateCatalogSummary(filtered);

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
      updateCatalogSummary(getFilteredServices());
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

  function clearOrderFilters() {
    const platEl = document.getElementById("filterMxhPlatform");
    const statusEl = document.getElementById("filterMxhStatus");
    const searchEl = document.getElementById("searchMxhInput");
    if (platEl) platEl.value = "all";
    if (statusEl) statusEl.value = "all";
    if (searchEl) searchEl.value = "";
    document.querySelectorAll("#mxhStatusPills .status-pill").forEach((pill) => {
      const st = String(pill.getAttribute("data-status") || "").toLowerCase();
      pill.classList.toggle("active", st === "all");
    });
    renderOrders();
  }

  function initPasswordToggles() {
    document.querySelectorAll("#panel-mxh .btn-toggle-pw").forEach((btn) => {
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
      selectEl: "filterMxhStatus",
      pillContainer: document.querySelector('[data-filter-group="mxh-status"]') || document.getElementById("mxhStatusPills"),
      onChange: renderOrders,
    });

    document.getElementById("filterMxhPlatform")?.addEventListener("change", renderOrders);
    document.getElementById("searchMxhInput")?.addEventListener("input", () => {
      clearTimeout(gOrderSearchTimer);
      gOrderSearchTimer = setTimeout(renderOrders, 180);
    });
    document.getElementById("btnClearMxhFilter")?.addEventListener("click", clearOrderFilters);
    document.getElementById("btnRefreshMxhOrders")?.addEventListener("click", loadOrders);

    getOrdersTbody()?.addEventListener("click", (e) => {
      const viewBtn = e.target.closest('[data-action="view-mxh-order"]');
      if (!viewBtn) return;
      openDetailForOrder(viewBtn.getAttribute("data-order-code"));
    });

    document.getElementById("setTtMargin")?.addEventListener("input", updateMarginLiveHint);
    document.querySelectorAll(".btn-quick-margin").forEach((btn) => {
      btn.addEventListener("click", () => {
        const inp = document.getElementById("setTtMargin");
        if (inp) {
          inp.value = btn.dataset.margin || "50";
          updateMarginLiveHint();
          inp.focus();
        }
      });
    });

    document.getElementById("btnSaveMarginPercent")?.addEventListener("click", saveMarginPercent);
    document.getElementById("btnTestMxhConn")?.addEventListener("click", testMxhConnection);
    document.getElementById("btnCheckTangTimBal")?.addEventListener("click", checkTangTimBalance);
    document.getElementById("btnSubnavCheckTtBal")?.addEventListener("click", checkTangTimBalance);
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
      gServiceSearchTimer = setTimeout(renderServicesTable, 180);
    });
    document.getElementById("btnAdminBatchEnableAll")?.addEventListener("click", () => batchToggleMxhServices(true));
    document.getElementById("btnAdminBatchDisableAll")?.addEventListener("click", () => batchToggleMxhServices(false));

    document.getElementById("adminMxhServicesTableBody")?.addEventListener("change", (e) => {
      const cb = e.target.closest(".mxh-service-toggle");
      if (!cb) return;
      toggleMxhService(cb.dataset.serviceId, cb.checked, cb);
    });

    updateMarginLiveHint();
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
