/* ==========================================================================
   DTH ADMIN - Chợ Premium Module
   ========================================================================== */
(function () {
  "use strict";

  const C = window.AdminCore;
  if (!C) return;

  let gOrders = [];
  let gServicesCfg = {};
  let gSearchTimer = null;
  let gDelivOid = null;
  let gDelivTarget = "";
  let gOrderType = "normal";
  let gAddSvcIdTouched = false;

  function clearStorefrontServiceCaches() {
    try {
      sessionStorage.removeItem("dth_premium_services");
      sessionStorage.removeItem("dth_premium_services_ts");
      sessionStorage.removeItem("dth_mxh_services");
      sessionStorage.removeItem("dth_mxh_services_ts");
    } catch (_) {}
  }

  function getOrdersTbody() {
    return document.getElementById("tbodyOrdersPremium") || document.getElementById("prOrdersTableBody");
  }

  function slugifyServiceId(str) {
    return String(str || "")
      .normalize("NFD")
      .replace(/[\u0300-\u036f]/g, "")
      .replace(/đ/gi, "d")
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, "")
      .slice(0, 28);
  }

  function buildOrderLogText(o) {
    return [
      o.note ? `Ghi chú: ${o.note}` : "",
      o.delivery_info ? `Bàn giao: ${o.delivery_info}` : "",
      o.cancel_reason ? `Lý do hủy: ${o.cancel_reason}` : "",
    ]
      .filter(Boolean)
      .join(" | ");
  }

  function updateFilteredSummary(filtered, statusVal, q) {
    const countEl = document.getElementById("prFilteredCount");
    const revEl = document.getElementById("prFilteredRevenue");
    const delivEl = document.getElementById("prFilteredDeliveredCount");
    const clearBtn = document.getElementById("btnClearPrFilter");

    let sumRev = 0;
    let delivCount = 0;
    filtered.forEach((o) => {
      sumRev += Number(o.amount || 0);
      if (String(o.delivery_info || "").trim()) delivCount += 1;
    });

    if (countEl) countEl.textContent = filtered.length.toLocaleString("vi-VN");
    if (revEl) revEl.textContent = C.formatVND(sumRev);
    if (delivEl) delivEl.textContent = delivCount.toLocaleString("vi-VN");
    if (clearBtn) {
      clearBtn.style.display = statusVal !== "ALL" || Boolean(q) ? "inline-flex" : "none";
    }
  }

  function updateCatalogSummaryPill(services) {
    const pill = document.getElementById("prCatalogSummaryPill");
    if (!pill) return;
    const entries = Object.values(services || {});
    let activeSvc = 0;
    let totalPkgs = 0;
    entries.forEach((s) => {
      if (s && s.active !== false) activeSvc += 1;
      totalPkgs += Object.keys((s && s.packages) || {}).length;
    });
    pill.innerHTML = `<i class="fa-solid fa-boxes-stacked text-gold"></i> ${activeSvc}/${entries.length} dịch vụ bật • ${totalPkgs} gói`;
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

    const statusVal = (document.getElementById("filterStatusPremium")?.value || "ALL").toUpperCase();
    const q = (document.getElementById("searchOrdersPremium")?.value || "").trim().toLowerCase();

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
        o.platform,
        o.platform_name,
        o.package_name,
        o.claimed_target,
        o.target,
        o.zalo,
        o.delivery_info,
      ]
        .map((x) => String(x || "").toLowerCase())
        .join(" ");
      return hay.includes(q);
    });

    updateFilteredSummary(filtered, statusVal, q);

    if (filtered.length === 0) {
      C.renderEmptyRow(tbody, 10, "Không có đơn Chợ Premium nào khớp bộ lọc.");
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
        const plat = String(o.platform || "").toLowerCase();
        const svcCfg = gServicesCfg[plat] || {};
        const pName = svcCfg.name || o.platform_name || plat.toUpperCase() || "Premium";
        const target = String(o.claimed_target || o.target || "");
        const deliv = String(o.delivery_info || "");
        const logText = buildOrderLogText(o);
        const giftMetaHtml = C.renderGiftMetaHtml(o);

        const hasPayment = Boolean(o.paid_at || o.bank_trans_id);
        const hasProvider = Boolean(o.partner_order_id || o.tangtim_order_id || o.autonhanh_order_id);
        const canRetry = hasPayment && !hasProvider && ["PAID", "FAILED", "MANUAL_REVIEW"].includes(st);
        const canEdit = !hasProvider && ["PENDING", "WAITING_PAYMENT", "PAID", "FAILED", "MANUAL_REVIEW"].includes(st);
        const showInlineApprove = canRetry && canApprove.has(st);
        const canDeliver = hasPayment && ["PAID", "FAILED", "MANUAL_REVIEW", "PROCESSING"].includes(st);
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
            <td class="col-nowrap" data-label="Thời Gian"><small>${C.escapeHtml(C.formatTimeVN(o.created_time || o.created_at))}</small></td>
            <td data-label="Dịch Vụ"><span class="admin-badge badge-blue">${C.escapeHtml(pName)}</span></td>
            <td data-label="Gói Mua"><strong>${C.escapeHtml(o.package_name || "-")}</strong>${o.duration ? `<br><small class="text-cyan">${C.escapeHtml(o.duration)}</small>` : ""}${
              deliv
                ? `<div style="margin-top:3px;"><span class="text-green" style="font-weight:700;font-size:0.76rem;"><i class="fa-solid fa-circle-check"></i> Đã cấp</span> ${C.shortLogPreview(logText, `Bàn giao #${oid}`)}</div>`
                : logText
                ? `<div style="margin-top:3px;">${C.shortLogPreview(logText, `Ghi chú #${oid}`)}</div>`
                : ""
            }</td>
            <td class="col-target" data-label="Tài Khoản / Email">${
              target
                ? `<div style="display:inline-flex;align-items:center;gap:6px;flex-wrap:wrap;"><code>${C.escapeHtml(target)}</code><button type="button" class="code-copy-btn" data-copy-text="${C.escapeHtml(target)}" data-copy-msg="Đã sao chép tài khoản ${C.escapeHtml(target)}!" title="Sao chép tài khoản"><i class="fa-regular fa-copy"></i></button></div>`
                : '<span class="text-dim">Không có</span>'
            }${giftMetaHtml}</td>
            <td class="col-nowrap" data-label="Zalo">${C.zaloCellHtml(o.zalo)}</td>
            <td class="col-nowrap" data-label="Số Tiền">${C.orderAmountCellHtml(o)}</td>
            <td class="col-nowrap" data-label="Trạng Thái">${C.statusBadgeHtml(st)}</td>
            <td class="col-nowrap action-buttons-cell" data-label="Thao Tác">
              <div class="action-buttons-cell">
                <button type="button" class="btn-sm btn-secondary" data-action="view-pr-order" data-order-code="${C.escapeHtml(oid)}" title="Xem chi tiết đơn"><i class="fa-regular fa-eye"></i></button>
                ${
                  showInlineApprove
                    ? `<button type="button" class="btn-sm btn-accept" data-action="approve-order" data-order-code="${C.escapeHtml(oid)}"><i class="fa-solid fa-check"></i> Duyệt</button>`
                    : `<button type="button" class="btn-sm btn-push" ${canDeliver ? "" : "disabled"} data-action="open-delivery" data-order-code="${C.escapeHtml(oid)}"><i class="fa-solid fa-key"></i> Giao</button>`
                }
                <div class="admin-row-menu-wrap">
                  <button type="button" class="btn-sm btn-secondary admin-more-actions-btn" data-action-menu-trigger aria-haspopup="menu" aria-expanded="false" aria-label="Thao tác khác cho đơn #${C.escapeHtml(oid)}" title="Thao tác khác">
                    <i class="fa-solid fa-ellipsis" aria-hidden="true"></i>
                  </button>
                  <div class="admin-row-menu-panel" role="menu" hidden>
                    <button type="button" class="admin-menu-item" role="menuitem" ${canEdit ? "" : "disabled"} data-action="edit-order-target" data-order-code="${C.escapeHtml(oid)}" data-order-target="${C.escapeHtml(target)}" data-target-type="target">
                      <i class="fa-solid fa-pen" aria-hidden="true"></i> <span>Sửa tài khoản</span>
                    </button>
                    ${
                      showInlineApprove
                        ? `<button type="button" class="admin-menu-item" role="menuitem" ${canDeliver ? "" : "disabled"} data-action="open-delivery" data-order-code="${C.escapeHtml(oid)}"><i class="fa-solid fa-key" aria-hidden="true"></i> <span>Bàn Giao</span></button>`
                        : ""
                    }
                    <button type="button" class="admin-menu-item is-emerald" role="menuitem" ${canDeliver ? "" : "disabled"} data-action="complete-order" data-order-code="${C.escapeHtml(oid)}">
                      <i class="fa-solid fa-circle-check" aria-hidden="true"></i> <span>Hoàn thành</span>
                    </button>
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
      const data = await C.adminFetch(`/api/admin/orders?service=premium&order_type=${encodeURIComponent(gOrderType)}&t=${Date.now()}`);
      gOrders = Array.isArray(data.orders) ? data.orders : [];
      C.updateOrderTypeCounts("#prOrderTypeTabs", data.counts);
      C.updateStatusPillCounts("#premiumStatusPills", gOrders);
      renderOrders();
      C.refreshSidebarCounts && C.refreshSidebarCounts();
    } catch (err) {
      if (!err.isAuthRedirect && tbody) {
        C.renderEmptyRow(tbody, 10, err.message || "Không thể tải đơn Chợ Premium.");
      }
    }
  }

  function openDeliveryModalByOrder(oid) {
    const order = gOrders.find((o) => String(o.order_id || "").toUpperCase() === String(oid).toUpperCase());
    if (!order) return;
    const effectiveTarget = order.claimed_target || order.target || "";
    gDelivOid = order.order_id;
    gDelivTarget = effectiveTarget;

    const setT = (id, v) => {
      const el = document.getElementById(id);
      if (el) el.textContent = v;
    };
    setT("delivModalOid", `#${order.order_id}`);
    setT("delivModalPlat", order.platform_name || order.platform || "Premium");
    setT("delivModalPkg", order.package_name || "Gói");
    setT("delivModalTarget", effectiveTarget || "N/A");

    const contentEl = document.getElementById("delivModalContent");
    if (contentEl) contentEl.value = order.delivery_info || "";
    C.openModal("modalDeliveryInfo");
  }

  function setDeliveryTemplate(type) {
    const target = gDelivTarget || "email_cua_ban@gmail.com";
    const textarea = document.getElementById("delivModalContent");
    if (!textarea) return;
    if (type === "yt") {
      textarea.value = `Đã gửi lời mời YouTube Premium vào Gmail: ${target}\nBạn mở Gmail, chọn thư mời từ Google Family và nhấn "Chấp nhận lời mời" để kích hoạt trọn gói.`;
    } else if (type === "sp") {
      textarea.value = `Đã gia hạn Spotify Premium thành công cho: ${target}\nBạn mở app Spotify để sử dụng ngay.`;
    } else if (type === "nf") {
      textarea.value = `Tài khoản Netflix: ${target}\nProfile riêng: Khách Hàng\nBảo hành 1 đổi 1 suốt thời gian sử dụng.`;
    } else if (type === "cgpt") {
      textarea.value = `Đã nâng cấp ChatGPT Plus chính chủ cho tài khoản: ${target}\nBạn đăng xuất và đăng nhập lại trên chatgpt.com để cập nhật quyền lợi GPT-4o.`;
    } else if (type === "canva") {
      textarea.value = `Đã gửi lời mời tham gia nhóm Canva Pro vào Email: ${target}\nBạn kiểm tra hộp thư đến, bấm "Tham gia nhóm" để sử dụng đầy đủ tính năng Pro.`;
    }
    textarea.focus();
  }

  async function submitDeliveryInfo() {
    if (!gDelivOid) return;
    const content = (document.getElementById("delivModalContent")?.value || "").trim();
    if (!content && !confirm("Bạn chưa nhập nội dung bàn giao. Vẫn xác nhận hoàn tất đơn?")) return;

    const btn = document.getElementById("btnSubmitDelivery");
    const origHtml = btn ? btn.innerHTML : "";
    if (btn) {
      btn.disabled = true;
      btn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Đang gửi...';
    }
    try {
      const data = await C.adminFetch("/api/admin/order/delivery-info", {
        method: "POST",
        body: JSON.stringify({
          order_id: gDelivOid,
          delivery_info: content,
          status: "COMPLETED",
        }),
      });
      C.showToast(data.msg || `Đã bàn giao đơn #${gDelivOid}!`, "success");
      C.closeModal("modalDeliveryInfo");
      gDelivOid = null;
      gDelivTarget = "";
      loadOrders();
    } catch (err) {
      if (!err.isAuthRedirect) C.showToast(err.message || "Lỗi bàn giao tài khoản.", "error");
    } finally {
      if (btn && btn.isConnected) {
        btn.disabled = false;
        btn.innerHTML = origHtml;
      }
    }
  }

  function updateMarketBadge(isEnabled) {
    const badge = document.getElementById("adminMarketStatusBadge");
    if (!badge) return;
    badge.textContent = isEnabled ? "ĐANG BẬT" : "ĐANG TẮT";
    badge.style.background = "";
    badge.style.color = "";
    badge.className = "badge-status " + (isEnabled ? "badge-green" : "badge-red");
  }

  function detectPkgIdDurationMismatch(pkgKey, pkgName, pkgDuration) {
    const idMatch = String(pkgKey || "").toLowerCase().match(/(?:^|[_-])(\d+)\s*(m|thang|y|nam|d|ngay)$/);
    if (!idMatch) return "";
    const idNum = parseInt(idMatch[1], 10);
    const idUnitRaw = idMatch[2];
    const idUnit = (idUnitRaw === "y" || idUnitRaw === "nam") ? "năm" : ((idUnitRaw === "d" || idUnitRaw === "ngay") ? "ngày" : "tháng");
    const combined = `${pkgName || ""} ${pkgDuration || ""}`.toLowerCase();
    const durMatch = combined.match(/(\d+)\s*(tháng|thang|năm|nam|ngày|ngay)/i);
    if (!durMatch) return "";
    const txtNum = parseInt(durMatch[1], 10);
    const txtUnitRaw = durMatch[2].toLowerCase();
    const txtUnit = txtUnitRaw.startsWith("n") && !txtUnitRaw.startsWith("ng") ? "năm" : (txtUnitRaw.startsWith("ng") ? "ngày" : "tháng");
    if (idNum !== txtNum || idUnit !== txtUnit) {
      return `Mã "${pkgKey}" (${idNum} ${idUnit}) đang lệch với Tên/Thời hạn (${txtNum} ${txtUnit})`;
    }
    return "";
  }

  function renderPackagesRows(sid, pkgs) {
    const entries = Object.entries(pkgs || {});
    if (entries.length === 0) {
      return '<tr><td colspan="8" class="text-center text-dim" style="padding:14px;">Chưa có gói nào. Bấm "+ Thêm Gói" ở trên.</td></tr>';
    }
    return entries
      .map(([k, pkg]) => {
        const p = pkg || {};
        const mismatchWarn = detectPkgIdDurationMismatch(k, p.name, p.duration);
        return `
          <tr data-pkg-id="${C.escapeHtml(k)}">
            <td data-label="Mã Gói" class="pr-col-code">
              <code>${C.escapeHtml(k)}</code>
              ${mismatchWarn ? `<div class="pr-pkg-mismatch-hint" title="${C.escapeHtml(mismatchWarn)}"><i class="fa-solid fa-triangle-exclamation"></i> Lệch mã vs thời hạn</div>` : ""}
            </td>
            <td data-label="Tên Gói" class="pr-col-name"><input type="text" class="admin-input pkg-input-name" value="${C.escapeHtml(p.name || "")}"></td>
            <td data-label="Thời Hạn" class="pr-col-dur"><input type="text" class="admin-input pkg-input-duration" value="${C.escapeHtml(p.duration || "")}"></td>
            <td data-label="Ghi Chú" class="pr-col-desc"><textarea class="admin-input pkg-input-desc" maxlength="500" rows="2">${C.escapeHtml(p.desc || "")}</textarea></td>
            <td data-label="Huy Hiệu" class="pr-col-badge"><input type="text" class="admin-input pkg-input-badge" value="${C.escapeHtml(p.badge || "")}"></td>
            <td data-label="Giá Bán" class="pr-col-price"><input type="number" class="admin-input pkg-input-price" value="${Number(p.price || 0)}" step="1000"></td>
            <td data-label="Kích Hoạt" class="pr-col-toggle" style="text-align:center;">
              <label class="switch-toggle" style="display:inline-block;">
                <input type="checkbox" class="pkg-input-active" data-svc-id="${C.escapeHtml(sid)}" data-pkg-id="${C.escapeHtml(k)}" ${p.active !== false ? "checked" : ""}>
                <span class="slider round"></span>
              </label>
            </td>
            <td data-label="Thao Tác" class="pr-col-del" style="text-align:center;">
              <button type="button" class="btn-sm btn-delete" data-action="delete-pkg" data-svc-id="${C.escapeHtml(sid)}" data-pkg-id="${C.escapeHtml(k)}" title="Xóa gói ${C.escapeHtml(k)}" aria-label="Xóa gói ${C.escapeHtml(k)}"><i class="fa-solid fa-trash"></i></button>
            </td>
          </tr>
        `;
      })
      .join("");
  }

  function filterCatalogBlocks() {
    const q = (document.getElementById("searchPremiumCatalogInput")?.value || "").trim().toLowerCase();
    document.querySelectorAll("#adminPremiumServicesList .admin-service-block").forEach((block) => {
      if (!q) {
        block.style.display = "";
        return;
      }
      const sid = (block.dataset.serviceId || "").toLowerCase();
      const sName = (block.querySelector(".svc-input-name")?.value || "").toLowerCase();
      const sTag = (block.querySelector(".svc-input-tagline")?.value || "").toLowerCase();
      const matched = sid.includes(q) || sName.includes(q) || sTag.includes(q);
      block.style.display = matched ? "" : "none";
    });
  }

  function renderServices(services) {
    const container = document.getElementById("adminPremiumServicesList");
    if (!container) return;
    updateCatalogSummaryPill(services);
    const entries = Object.entries(services || {});
    if (entries.length === 0) {
      container.innerHTML = '<div class="text-center text-dim" style="padding:32px;">Chưa có dịch vụ Chợ Premium nào.</div>';
      return;
    }

    container.innerHTML = entries
      .map(([sid, svc]) => {
        const s = svc || {};
        const color = s.color || "#2563eb";
        const icon = s.icon || "fa-solid fa-gem";
        return `
          <div class="admin-service-block" data-service-id="${C.escapeHtml(sid)}" style="margin-bottom:20px;background:var(--admin-card);border:1.5px solid ${C.escapeHtml(color)}44;border-radius:16px;padding:18px;">
            <div style="display:flex;justify-content:space-between;align-items:flex-start;flex-wrap:wrap;gap:12px;margin-bottom:14px;padding-bottom:12px;border-bottom:1px solid var(--admin-border);">
              <div style="display:flex;align-items:center;gap:10px;flex:1;min-width:0;max-width:100%;">
                <div style="width:40px;height:40px;flex-shrink:0;border-radius:10px;background:${C.escapeHtml(color)}22;color:${C.escapeHtml(color)};display:flex;align-items:center;justify-content:center;font-size:1.2rem;"><i class="${C.escapeHtml(icon)}"></i></div>
                <div style="flex:1;min-width:0;">
                  <div style="display:flex;align-items:center;flex-wrap:wrap;gap:8px;margin-bottom:4px;">
                    <input type="text" class="admin-input svc-input-name" value="${C.escapeHtml(s.name || sid)}" style="font-weight:700;width:210px;max-width:100%;">
                    <code>${C.escapeHtml(sid)}</code>
                  </div>
                  <div style="display:flex;gap:6px;flex-wrap:wrap;">
                    <input type="text" class="admin-input svc-input-badge" value="${C.escapeHtml(s.badge || "")}" placeholder="Huy hiệu" style="width:155px;max-width:100%;">
                    <input type="text" class="admin-input svc-input-icon" value="${C.escapeHtml(icon)}" placeholder="Icon class" style="width:205px;max-width:100%;">
                    <input type="color" class="svc-input-color" value="${C.escapeHtml(color)}" aria-label="Màu dịch vụ" style="width:32px;height:28px;border:1px solid var(--admin-border-strong);background:var(--admin-input-bg);padding:2px;border-radius:6px;">
                  </div>
                </div>
              </div>
              <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
                <label class="switch-toggle"><input type="checkbox" class="svc-input-active" data-svc-id="${C.escapeHtml(sid)}" ${s.active !== false ? "checked" : ""}><span class="slider round"></span></label>
                <button type="button" class="btn-sm btn-push" data-action="open-add-pkg" data-svc-id="${C.escapeHtml(sid)}" data-svc-name="${C.escapeHtml(s.name || sid)}"><i class="fa-solid fa-plus"></i> Thêm Gói</button>
                <button type="button" class="btn-sm btn-delete" data-action="delete-svc" data-svc-id="${C.escapeHtml(sid)}"><i class="fa-solid fa-trash"></i> Xóa</button>
              </div>
            </div>
            <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:10px;margin-bottom:14px;">
              <input type="text" class="admin-input svc-input-tagline" value="${C.escapeHtml(s.tagline || "")}" placeholder="Khẩu hiệu (Tagline)">
              <input type="text" class="admin-input svc-input-label" value="${C.escapeHtml(s.input_label || "Tài khoản / Email")}" placeholder="Nhãn input khách hàng">
            </div>
            <div class="admin-table-responsive table-responsive">
              <table class="admin-table">
                <thead><tr><th>Mã Gói</th><th>Tên Gói</th><th>Thời Hạn</th><th>Ghi Chú</th><th>Huy Hiệu</th><th>Giá Bán</th><th>Bật</th><th>Xóa</th></tr></thead>
                <tbody class="svc-packages-tbody">${renderPackagesRows(sid, s.packages || {})}</tbody>
              </table>
            </div>
          </div>
        `;
      })
      .join("");

    filterCatalogBlocks();
  }

  async function loadPremiumConfig() {
    try {
      const [cfgRes, premRes] = await Promise.all([
        C.adminFetch("/api/admin/config", { cache: "no-store" }).catch(() => null),
        C.adminFetch("/api/premium/services?fresh=1", { cache: "no-store" }).catch(() => null),
      ]);
      const services =
        premRes?.services ||
        cfgRes?.config?.premium_services ||
        {};
      const marketEnabled =
        premRes && premRes.market_enabled !== undefined && premRes.market_enabled !== null
          ? Boolean(premRes.market_enabled)
          : cfgRes?.config?.market_enabled !== false;

      gServicesCfg = services;
      const toggle = document.getElementById("adminMarketToggleInput");
      if (toggle) toggle.checked = marketEnabled;
      updateMarketBadge(marketEnabled);
      renderServices(services);
    } catch (err) {
      if (!err.isAuthRedirect) C.showToast(err.message || "Không thể tải cấu hình Chợ Premium.", "error");
    }
  }

  async function toggleMarket(enabled, inputEl) {
    if (inputEl) inputEl.disabled = true;
    const desired = Boolean(enabled);
    try {
      const data = await C.adminFetch("/api/admin/premium/toggle", {
        method: "POST",
        body: JSON.stringify({ enabled: desired, market_enabled: desired }),
      });
      const serverEnabled =
        data.market_enabled !== undefined
          ? Boolean(data.market_enabled)
          : (data.enabled !== undefined ? Boolean(data.enabled) : desired);
      if (inputEl) inputEl.checked = serverEnabled;
      updateMarketBadge(serverEnabled);
      clearStorefrontServiceCaches();
      C.showToast(data.msg || (serverEnabled ? "Đã BẬT Chợ Premium!" : "Đã TẮT Chợ Premium!"), "success");
    } catch (err) {
      if (inputEl) inputEl.checked = !desired;
      if (!err.isAuthRedirect) C.showToast(err.message || "Lỗi cập nhật Chợ Premium.", "error");
    } finally {
      if (inputEl) inputEl.disabled = false;
    }
  }

  async function saveAllServices() {
    const container = document.getElementById("adminPremiumServicesList");
    if (!container) return;
    const btn = document.getElementById("btnSaveAllPremiumPkgs");
    const origHtml = btn ? btn.innerHTML : "";
    if (btn) {
      btn.disabled = true;
      btn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Đang lưu...';
    }
    try {
      const services = {};
      container.querySelectorAll(".admin-service-block").forEach((block) => {
        const sid = block.dataset.serviceId;
        if (!sid) return;
        const oldSvc = gServicesCfg[sid] || {};
        const pkgs = {};
        block.querySelectorAll(".svc-packages-tbody tr[data-pkg-id]").forEach((tr) => {
          const pkgId = tr.dataset.pkgId;
          const pPrice = Number(tr.querySelector(".pkg-input-price")?.value || 0);
          pkgs[pkgId] = {
            id: pkgId,
            name: tr.querySelector(".pkg-input-name")?.value.trim() || "",
            duration: tr.querySelector(".pkg-input-duration")?.value.trim() || "1 Tháng",
            desc: tr.querySelector(".pkg-input-desc")?.value.trim() || "",
            badge: tr.querySelector(".pkg-input-badge")?.value.trim() || "",
            price: pPrice,
            price_formatted: C.formatVND(pPrice),
            active: tr.querySelector(".pkg-input-active")?.checked !== false,
          };
        });

        services[sid] = {
          ...oldSvc,
          id: sid,
          name: block.querySelector(".svc-input-name")?.value.trim() || sid,
          badge: block.querySelector(".svc-input-badge")?.value.trim() || "",
          icon: block.querySelector(".svc-input-icon")?.value.trim() || "fa-solid fa-gem",
          color: block.querySelector(".svc-input-color")?.value.trim() || "#2563eb",
          active: block.querySelector(".svc-input-active")?.checked !== false,
          tagline: block.querySelector(".svc-input-tagline")?.value.trim() || "",
          input_label: block.querySelector(".svc-input-label")?.value.trim() || "Email / Tài khoản nhận",
          packages: pkgs,
        };
      });

      const marketEnabled = document.getElementById("adminMarketToggleInput")?.checked !== false;
      const data = await C.adminFetch("/api/admin/premium/save-all", {
        method: "POST",
        body: JSON.stringify({ services, enabled: marketEnabled, market_enabled: marketEnabled }),
      });
      gServicesCfg = (data.services && typeof data.services === "object") ? data.services : services;
      const serverEnabled =
        data.market_enabled !== undefined
          ? Boolean(data.market_enabled)
          : (data.enabled !== undefined ? Boolean(data.enabled) : marketEnabled);
      const toggle = document.getElementById("adminMarketToggleInput");
      if (toggle) toggle.checked = serverEnabled;
      updateMarketBadge(serverEnabled);
      clearStorefrontServiceCaches();
      renderServices(gServicesCfg);
      C.showToast(data.msg || "Đã lưu toàn bộ Chợ Premium thành công!", "success");
    } catch (err) {
      if (!err.isAuthRedirect) C.showToast(err.message || "Lỗi lưu Chợ Premium.", "error");
    } finally {
      if (btn && btn.isConnected) {
        btn.disabled = false;
        btn.innerHTML = origHtml;
      }
    }
  }

  async function submitAddService() {
    const sid = (document.getElementById("addSvcId")?.value || "").trim().toLowerCase();
    const name = (document.getElementById("addSvcName")?.value || "").trim();
    if (!sid || !name) {
      C.showToast("Vui lòng nhập Mã ID và Tên dịch vụ!", "error");
      return;
    }
    const btn = document.getElementById("btnSubmitAddSvc");
    if (btn) btn.disabled = true;
    try {
      const data = await C.adminFetch("/api/admin/premium/service/add", {
        method: "POST",
        body: JSON.stringify({
          id: sid,
          name,
          icon: (document.getElementById("addSvcIcon")?.value || "").trim(),
          color: (document.getElementById("addSvcColor")?.value || "").trim(),
          badge: (document.getElementById("addSvcBadge")?.value || "").trim(),
          tagline: (document.getElementById("addSvcTagline")?.value || "").trim(),
          input_label: (document.getElementById("addSvcInputLabel")?.value || "").trim(),
          guide_note: (document.getElementById("addSvcGuideNote")?.value || "").trim(),
          first_pkg_name: (document.getElementById("addSvcPkgName")?.value || "").trim(),
          first_pkg_duration: (document.getElementById("addSvcPkgDuration")?.value || "").trim(),
          first_pkg_price: parseInt(document.getElementById("addSvcPkgPrice")?.value || "0", 10) || 0,
        }),
      });
      C.showToast(data.msg || `Đã thêm dịch vụ "${name}"!`, "success");
      C.closeModal("modalAddPremiumService");
      gAddSvcIdTouched = false;
      clearStorefrontServiceCaches();
      loadPremiumConfig();
    } catch (err) {
      if (!err.isAuthRedirect) C.showToast(err.message || "Không thể thêm dịch vụ.", "error");
    } finally {
      if (btn) btn.disabled = false;
    }
  }

  async function submitAddPackage() {
    const sid = (document.getElementById("addPkgTargetSvcId")?.value || "").trim();
    const pkgId = (document.getElementById("addPkgId")?.value || "").trim();
    const name = (document.getElementById("addPkgName")?.value || "").trim();
    const price = Number(document.getElementById("addPkgPrice")?.value || 0);
    if (!sid || !pkgId || !name || !Number.isInteger(price) || price <= 0) {
      C.showToast("Vui lòng điền đủ Mã gói, Tên gói và Giá (>0)!", "error");
      return;
    }
    const btn = document.getElementById("btnSubmitAddPkg");
    if (btn) btn.disabled = true;
    try {
      const data = await C.adminFetch("/api/admin/premium/package/add", {
        method: "POST",
        body: JSON.stringify({
          service_id: sid,
          id: pkgId,
          name,
          duration: (document.getElementById("addPkgDuration")?.value || "").trim(),
          price,
          badge: (document.getElementById("addPkgBadge")?.value || "").trim(),
          desc: (document.getElementById("addPkgDesc")?.value || "").trim(),
        }),
      });
      C.showToast(data.msg || `Đã thêm gói "${name}"!`, "success");
      C.closeModal("modalAddPremiumPackage");
      clearStorefrontServiceCaches();
      loadPremiumConfig();
    } catch (err) {
      if (!err.isAuthRedirect) C.showToast(err.message || "Không thể thêm gói.", "error");
    } finally {
      if (btn) btn.disabled = false;
    }
  }

  function clearOrderFilters() {
    const searchEl = document.getElementById("searchOrdersPremium");
    const statusEl = document.getElementById("filterStatusPremium");
    if (searchEl) searchEl.value = "";
    if (statusEl) statusEl.value = "all";
    document.querySelectorAll("#premiumStatusPills .status-pill").forEach((pill) => {
      const st = String(pill.getAttribute("data-status") || "").toLowerCase();
      pill.classList.toggle("active", st === "all");
    });
    renderOrders();
  }

  function initColorAndSlugSync() {
    const picker = document.getElementById("addSvcColorPicker");
    const hexInp = document.getElementById("addSvcColor");
    picker?.addEventListener("input", () => {
      if (hexInp) hexInp.value = picker.value;
    });
    hexInp?.addEventListener("input", () => {
      const val = hexInp.value.trim();
      if (/^#[0-9a-fA-F]{6}$/.test(val) && picker) picker.value = val;
    });

    const nameInp = document.getElementById("addSvcName");
    const idInp = document.getElementById("addSvcId");
    idInp?.addEventListener("input", () => {
      gAddSvcIdTouched = Boolean(idInp.value.trim());
    });
    nameInp?.addEventListener("input", () => {
      if (!gAddSvcIdTouched && idInp) {
        idInp.value = slugifyServiceId(nameInp.value);
      }
    });
  }

  function init() {
    initColorAndSlugSync();

    C.bindStatusFilterSync({
      selectEl: "filterStatusPremium",
      pillContainer: document.querySelector('[data-filter-group="premium-status"]') || document.getElementById("premiumStatusPills"),
      onChange: renderOrders,
    });

    document.getElementById("searchOrdersPremium")?.addEventListener("input", () => {
      clearTimeout(gSearchTimer);
      gSearchTimer = setTimeout(renderOrders, 180);
    });
    document.getElementById("btnClearPrFilter")?.addEventListener("click", clearOrderFilters);
    document.getElementById("btnRefreshPremiumOrders")?.addEventListener("click", loadOrders);
    document.getElementById("searchPremiumCatalogInput")?.addEventListener("input", filterCatalogBlocks);

    getOrdersTbody()?.addEventListener("click", (e) => {
      const viewBtn = e.target.closest('[data-action="view-pr-order"]');
      if (viewBtn) {
        openDetailForOrder(viewBtn.getAttribute("data-order-code"));
        return;
      }
      const btn = e.target.closest('[data-action="open-delivery"]');
      if (!btn) return;
      openDeliveryModalByOrder(btn.getAttribute("data-order-code"));
    });

    document.getElementById("btnSubmitDelivery")?.addEventListener("click", submitDeliveryInfo);
    document.querySelectorAll("[data-delivery-template], .btn-delivery-tpl").forEach((btn) => {
      btn.addEventListener("click", () => {
        const tpl = btn.getAttribute("data-delivery-template") || btn.getAttribute("data-tpl");
        if (tpl) setDeliveryTemplate(tpl);
      });
    });

    document.getElementById("adminMarketToggleInput")?.addEventListener("change", (e) => {
      toggleMarket(e.target.checked, e.target);
    });
    document.getElementById("btnSaveAllPremiumPkgs")?.addEventListener("click", saveAllServices);
    document.getElementById("btnOpenAddServiceModal")?.addEventListener("click", () => {
      gAddSvcIdTouched = Boolean(document.getElementById("addSvcId")?.value.trim());
      C.openModal("modalAddPremiumService");
    });
    document.getElementById("btnSubmitAddSvc")?.addEventListener("click", submitAddService);
    document.getElementById("btnSubmitAddPkg")?.addEventListener("click", submitAddPackage);

    [
      ["btnCloseAddServiceModal", "modalAddPremiumService"],
      ["btnCancelAddServiceModal", "modalAddPremiumService"],
      ["btnCloseAddPackageModal", "modalAddPremiumPackage"],
      ["btnCancelAddPackageModal", "modalAddPremiumPackage"],
      ["btnCloseDeliveryModal", "modalDeliveryInfo"],
      ["btnCancelDeliveryModal", "modalDeliveryInfo"],
    ].forEach(([btnId, modalId]) => {
      document.getElementById(btnId)?.addEventListener("click", () => C.closeModal(modalId));
    });

    ["modalAddPremiumService", "modalAddPremiumPackage", "modalDeliveryInfo"].forEach((modalId) => {
      const modalEl = document.getElementById(modalId);
      modalEl?.addEventListener("click", (e) => {
        if (e.target === modalEl) C.closeModal(modalEl);
      });
    });

    document.addEventListener("keydown", (e) => {
      if (e.key !== "Escape") return;
      ["modalAddPremiumService", "modalAddPremiumPackage", "modalDeliveryInfo"].forEach((modalId) => {
        const modalEl = document.getElementById(modalId);
        if (modalEl && (modalEl.classList.contains("active") || modalEl.classList.contains("show"))) {
          C.closeModal(modalEl);
        }
      });
    });

    const svcList = document.getElementById("adminPremiumServicesList");
    if (svcList) {
      svcList.addEventListener("change", async (e) => {
        const svcToggle = e.target.closest(".svc-input-active");
        if (svcToggle) {
          const sid = svcToggle.dataset.svcId;
          try {
            await C.adminFetch("/api/admin/premium/service/toggle", {
              method: "POST",
              body: JSON.stringify({ id: sid, active: svcToggle.checked }),
            });
            if (gServicesCfg[sid]) gServicesCfg[sid].active = svcToggle.checked;
            updateCatalogSummaryPill(gServicesCfg);
            clearStorefrontServiceCaches();
            C.showToast(svcToggle.checked ? "Đã BẬT dịch vụ!" : "Đã TẮT dịch vụ!", "success");
          } catch (err) {
            svcToggle.checked = !svcToggle.checked;
            if (!err.isAuthRedirect) C.showToast(err.message || "Lỗi cập nhật dịch vụ.", "error");
          }
          return;
        }
        const pkgToggle = e.target.closest(".pkg-input-active");
        if (pkgToggle) {
          const sid = pkgToggle.dataset.svcId;
          const pid = pkgToggle.dataset.pkgId;
          try {
            await C.adminFetch("/api/admin/premium/package/toggle", {
              method: "POST",
              body: JSON.stringify({ service_id: sid, package_id: pid, active: pkgToggle.checked }),
            });
            if (gServicesCfg[sid]?.packages?.[pid]) {
              gServicesCfg[sid].packages[pid].active = pkgToggle.checked;
            }
            clearStorefrontServiceCaches();
            C.showToast(pkgToggle.checked ? "Đã BẬT gói!" : "Đã TẮT gói!", "success");
          } catch (err) {
            pkgToggle.checked = !pkgToggle.checked;
            if (!err.isAuthRedirect) C.showToast(err.message || "Lỗi cập nhật gói.", "error");
          }
        }
      });

      svcList.addEventListener("click", async (e) => {
        const btn = e.target.closest("[data-action]");
        if (!btn) return;
        const action = btn.dataset.action;
        const sid = btn.dataset.svcId;
        const pid = btn.dataset.pkgId;

        if (action === "open-add-pkg") {
          const idEl = document.getElementById("addPkgTargetSvcId");
          const nameEl = document.getElementById("addPkgTargetSvcName");
          const pkgIdEl = document.getElementById("addPkgId");
          if (idEl) idEl.value = sid || "";
          if (nameEl) nameEl.textContent = btn.dataset.svcName || sid || "";
          if (pkgIdEl) pkgIdEl.value = `${sid || ""}_`;
          C.openModal("modalAddPremiumPackage");
        } else if (action === "delete-svc" && sid) {
          if (!confirm(`Xóa toàn bộ dịch vụ "${sid}" và các gói đi kèm?`)) return;
          try {
            await C.adminFetch("/api/admin/premium/service/delete", {
              method: "POST",
              body: JSON.stringify({ id: sid }),
            });
            C.showToast(`Đã xóa dịch vụ "${sid}".`, "success");
            clearStorefrontServiceCaches();
            loadPremiumConfig();
          } catch (err) {
            if (!err.isAuthRedirect) C.showToast(err.message || "Lỗi xóa dịch vụ.", "error");
          }
        } else if (action === "delete-pkg" && sid && pid) {
          if (!confirm(`Xóa gói "${pid}" khỏi dịch vụ "${sid}"?`)) return;
          try {
            await C.adminFetch("/api/admin/premium/package/delete", {
              method: "POST",
              body: JSON.stringify({ service_id: sid, package_id: pid }),
            });
            C.showToast(`Đã xóa gói "${pid}".`, "success");
            clearStorefrontServiceCaches();
            loadPremiumConfig();
          } catch (err) {
            if (!err.isAuthRedirect) C.showToast(err.message || "Lỗi xóa gói.", "error");
          }
        }
      });
    }

    window.setDeliveryTemplate = setDeliveryTemplate;
    window.closeDeliveryModal = () => C.closeModal("modalDeliveryInfo");
    window.openAddServiceModal = () => C.openModal("modalAddPremiumService");
    window.closeAddServiceModal = () => C.closeModal("modalAddPremiumService");
    window.closeAddPackageModal = () => C.closeModal("modalAddPremiumPackage");
    window.addEventListener("admin:data-refresh", loadOrders);
    document.querySelectorAll("#prOrderTypeTabs .order-type-tab").forEach((el) => {
      const isActive = String(el.dataset.orderType || "").toLowerCase() === gOrderType;
      el.classList.toggle("active", isActive);
      el.setAttribute("aria-selected", isActive ? "true" : "false");
    });
    C.bindOrderTypeTabs("#prOrderTypeTabs", (nextType) => {
      gOrderType = nextType;
      loadOrders();
    });
    C.registerOrdersReloader(loadOrders);
    C.registerReloadHandler(() => Promise.all([loadOrders(), loadPremiumConfig()]));

    // Skeleton chuyển tab ngắn tránh nháy khung trống trên /admin/premium
    const tabNav = document.querySelector('[data-adm-tabs="premium"]');
    if (tabNav) {
      tabNav.addEventListener("click", (ev) => {
        const btn = ev.target && ev.target.closest("[data-adm-tab]");
        if (!btn) return;
        const targetTab = btn.getAttribute("data-adm-tab");
        const panel = targetTab ? document.querySelector(`[data-adm-tab-panel="${targetTab}"]`) : null;
        if (!panel || panel.dataset.skeletonReady === "1") return;
        const skel = document.createElement("div");
        skel.className = "adm-premium-skeleton";
        skel.setAttribute("aria-hidden", "true");
        skel.innerHTML =
          '<div class="adm-premium-skeleton-bar" style="width:42%"></div>' +
          '<div class="adm-premium-skeleton-bar" style="width:88%"></div>' +
          '<div class="adm-premium-skeleton-bar" style="width:68%"></div>';
        panel.prepend(skel);
        setTimeout(() => {
          skel.remove();
          panel.dataset.skeletonReady = "1";
        }, 160);
      });
    }

    Promise.all([loadOrders(), loadPremiumConfig()]);
  }

  C.registerPage("premium", init);
})();
