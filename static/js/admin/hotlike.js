/* ==========================================================================
   DTH ADMIN - Tăng Hot / Hotlike Module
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
    return document.getElementById("hlOrdersTableBody") || document.getElementById("hotlikeOrdersTableBody");
  }

  function getStatusSelect() {
    return document.getElementById("filterHlStatus") || document.getElementById("filterHotlikeStatus");
  }

  function getSearchInput() {
    return document.getElementById("searchHlInput") || document.getElementById("searchHotlikeInput");
  }

  function getHotlikeMotherPrice(service) {
    const raw = service?.mother_price_per_thousand;
    const configured = Number(raw);
    if (raw !== null && raw !== undefined && Number.isFinite(configured) && configured >= 0) {
      return configured;
    }
    const legacyTier = Array.isArray(service?.price_tiers)
      ? service.price_tiers
          .filter((t) => Number(t.quantity) > 0 && Number(t.provider_cost) > 0)
          .sort((a, b) => Number(a.quantity) - Number(b.quantity))[0]
      : null;
    if (!legacyTier) return 0;
    return Math.ceil((Number(legacyTier.provider_cost) * 1000) / Number(legacyTier.quantity));
  }

  function updateLiveTierPreview(prefix, previewId) {
    const box = document.getElementById(previewId);
    if (!box) return;
    const motherCost = Math.max(0, Number(document.getElementById(`hotLike${prefix}MotherPrice`)?.value || 0));
    const markup = Math.max(0, Number(document.getElementById(`hotLike${prefix}Markup`)?.value || 0));
    const minQty = Math.max(2000, Number(document.getElementById(`hotLike${prefix}Minimum`)?.value || 2000));
    if (motherCost <= 0) {
      box.innerHTML = '<span class="text-muted">Nhập giá web mẹ để xem giá bán dự kiến.</span>';
      return;
    }
    const salePer1k = Math.floor((motherCost * markup + 99) / 100);
    const profitPer1k = salePer1k - motherCost;
    const marginPct = salePer1k > 0 ? ((profitPer1k / salePer1k) * 100).toFixed(1) : "0.0";
    const minOrderPrice = Math.ceil((salePer1k * minQty) / 1000);
    const profitTone = profitPer1k >= 0 ? "text-emerald" : "text-danger";
    const sign = profitPer1k >= 0 ? "+" : "";
    box.innerHTML = `
      <span>Giá bán: <strong class="text-gold">${C.formatVND(salePer1k)} / 1k</strong></span>
      <span>•</span>
      <span>Lãi gộp: <strong class="${profitTone}">${sign}${C.formatVND(profitPer1k)} / 1k (${sign}${marginPct}%)</strong></span>
      <span>•</span>
      <span class="text-muted">Đơn tối thiểu (${minQty.toLocaleString("vi-VN")}): <strong>${C.formatVND(minOrderPrice)}</strong></span>
    `;
  }

  function refreshAllTierPreviews() {
    updateLiveTierPreview("Fire", "fireLiveSalePreview");
    updateLiveTierPreview("Moment", "momentLiveSalePreview");
  }

  function buildOrderLogText(o) {
    const parts = [];
    if (o.hotlike_type) parts.push(`Loại: ${o.hotlike_type}`);
    if (o.autonhanh_batch_id || o.partner_order_id) {
      parts.push(`Batch #${o.autonhanh_batch_id || o.partner_order_id}`);
    }
    if (o.autonhanh_status || o.partner_status) {
      parts.push(`Trạng thái: ${o.autonhanh_status || o.partner_status}`);
    }
    if (o.autonhanh_error || o.autonanh_error) parts.push(`Lỗi: ${o.autonhanh_error || o.autonanh_error}`);
    if (o.hotlike_progress && typeof o.hotlike_progress === "object") {
      const hp = o.hotlike_progress;
      if (hp.delivered !== undefined && hp.target !== undefined) {
        parts.push(`Tiến độ: ${hp.delivered}/${hp.target}`);
      }
      if (hp.message) parts.push(hp.message);
    }
    if (o.partner_log) parts.push(String(o.partner_log));
    return parts.join(" | ");
  }

  function renderProgressMiniHtml(o) {
    const hp = o.hotlike_progress;
    if (!hp || typeof hp !== "object") return "";
    const deliv = Number(hp.delivered);
    const target = Number(hp.target || o.quantity || o.count || 0);
    if (!Number.isFinite(deliv) || target <= 0) return "";
    const pct = Math.min(100, Math.max(0, Math.round((deliv / target) * 100)));
    return `
      <div class="hl-progress-mini" title="Đã chạy ${deliv.toLocaleString("vi-VN")} / ${target.toLocaleString("vi-VN")} (${pct}%)">
        <div class="hl-progress-track"><div class="hl-progress-fill" style="width:${pct}%"></div></div>
        <small class="text-dim" style="font-size:0.71rem;">${deliv.toLocaleString("vi-VN")}/${target.toLocaleString("vi-VN")} (${pct}%)</small>
      </div>
    `;
  }

  function updateFilteredSummary(filtered, statusVal, q) {
    const countEl = document.getElementById("hlFilteredCount");
    const revEl = document.getElementById("hlFilteredRevenue");
    const qtyEl = document.getElementById("hlFilteredQuantity");
    const clearBtn = document.getElementById("btnClearHlFilter");

    let sumRev = 0;
    let sumQty = 0;
    filtered.forEach((o) => {
      sumRev += Number(o.amount || 0);
      sumQty += Number(o.quantity || o.count || 0);
    });

    if (countEl) countEl.textContent = filtered.length.toLocaleString("vi-VN");
    if (revEl) revEl.textContent = C.formatVND(sumRev);
    if (qtyEl) qtyEl.textContent = sumQty.toLocaleString("vi-VN");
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

    const statusVal = (getStatusSelect()?.value || "ALL").toUpperCase();
    const q = (getSearchInput()?.value || "").trim().toLowerCase();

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
        o.uid,
        o.claimed_target,
        o.zalo,
        o.package_name,
        o.hotlike_type,
      ]
        .map((x) => String(x || "").toLowerCase())
        .join(" ");
      return hay.includes(q);
    });

    updateFilteredSummary(filtered, statusVal, q);

    if (filtered.length === 0) {
      C.renderEmptyRow(tbody, 10, "Không có đơn Tăng Hot nào khớp bộ lọc.");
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
        const target = String(o.claimed_target || o.code || o.uid || o.target || "");
        const rawLog = buildOrderLogText(o);
        const giftMetaHtml = C.renderGiftMetaHtml(o);
        const progressHtml = renderProgressMiniHtml(o);
        const targetHtml = target
          ? `
            <div style="display:inline-flex;align-items:center;gap:6px;flex-wrap:wrap;">
              <code>${C.escapeHtml(target)}</code>
              <button type="button" class="code-copy-btn" data-copy-text="${C.escapeHtml(target)}" data-copy-msg="Đã sao chép UID ${C.escapeHtml(target)}!" title="Sao chép UID">
                <i class="fa-regular fa-copy"></i>
              </button>
            </div>
          `
          : '<span class="text-dim">N/A</span>';

        const hasPayment = Boolean(o.paid_at || o.bank_trans_id);
        const hasProvider = Boolean(o.partner_order_id || o.tangtim_order_id || o.autonhanh_order_id);
        const canRetry = hasPayment && !hasProvider && ["PAID", "FAILED", "MANUAL_REVIEW"].includes(st);
        const canEdit = !hasProvider && ["PENDING", "WAITING_PAYMENT", "PAID", "FAILED", "MANUAL_REVIEW"].includes(st);
        const canDone = hasPayment && ["PAID", "FAILED", "MANUAL_REVIEW", "PROCESSING"].includes(st);
        const pst = String(o.partner_status || "").toUpperCase();
        const showInlineRetryPush =
          canRetry &&
          (pst === "FAILED" || Boolean(o.error_msg || o.autonhanh_error || o.partner_push_error || o.needs_sync_verify));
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
            <td data-label="Loại Dịch Vụ">
              <strong>${C.escapeHtml(o.package_name || o.hotlike_type || "Tăng Hot")}</strong>
              ${rawLog ? `<div style="margin-top:4px;">${C.shortLogPreview(rawLog, `Log đơn #${oid}`)}</div>` : ""}
            </td>
            <td class="col-target" data-label="UID Mục Tiêu">${targetHtml}${giftMetaHtml}</td>
            <td class="col-nowrap" data-label="Số Lượng">
              <strong class="text-cyan">${Number(o.quantity || o.count || 0).toLocaleString("vi-VN")}</strong>
              ${progressHtml}
            </td>
            <td class="col-nowrap" data-label="Số Zalo">${C.zaloCellHtml(o.zalo)}</td>
            <td class="col-nowrap" data-label="Số Tiền">${C.orderAmountCellHtml(o)}</td>
            <td class="col-nowrap" data-label="Trạng Thái">${C.statusBadgeHtml(st)}</td>
            <td class="col-nowrap" data-label="Thời Gian"><small>${C.escapeHtml(C.formatTimeVN(o.created_time || o.created_at))}</small></td>
            <td class="col-nowrap action-buttons-cell" data-label="Hành Động">
              <div class="action-buttons-cell">
                <button type="button" class="btn-sm btn-secondary" data-action="view-hl-order" data-order-code="${C.escapeHtml(oid)}" title="Xem chi tiết đơn"><i class="fa-regular fa-eye"></i></button>
                ${
                  showInlineRetryPush
                    ? `<button type="button" class="btn-sm btn-warning" data-action="push-order" data-order-code="${C.escapeHtml(oid)}" title="Đẩy lại đơn sang đối tác"><i class="fa-solid fa-rotate-right"></i> Đẩy lại</button>`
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
                    <button type="button" class="admin-menu-item" role="menuitem" ${canEdit ? "" : "disabled"} data-action="edit-order-target" data-order-code="${C.escapeHtml(oid)}" data-order-target="${C.escapeHtml(target)}" data-target-type="uid">
                      <i class="fa-solid fa-pen" aria-hidden="true"></i> <span>Sửa UID</span>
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
    const tbody = getTbody();
    C.clearBulkSelection();
    if (tbody) C.renderSkeletonRows(tbody, 10, 4);
    try {
      const data = await C.adminFetch(`/api/admin/orders?service=hotlike&order_type=${encodeURIComponent(gOrderType)}&t=${Date.now()}`);
      gOrders = Array.isArray(data.orders) ? data.orders : [];
      C.updateOrderTypeCounts("#hlOrderTypeTabs", data.counts);
      C.updateStatusPillCounts("#hotlikeStatusPills", gOrders);
      renderOrders();
      C.refreshSidebarCounts && C.refreshSidebarCounts();
    } catch (err) {
      if (!err.isAuthRedirect && tbody) {
        C.renderEmptyRow(tbody, 10, err.message || "Không thể tải đơn Tăng Hot.");
      }
    }
  }

  function resolveHotlikeEntryState(statusObj, key) {
    const svc = statusObj[key] && typeof statusObj[key] === "object" ? statusObj[key] : {};
    const rawStatus = statusObj[`${key}_status`] ?? svc.status ?? statusObj.status;
    const normStatus = String(rawStatus ?? "").trim().toUpperCase();

    const maintKey = `${key}_maintenance`;
    const maintFlag =
      statusObj[maintKey] !== undefined
        ? statusObj[maintKey]
        : svc.is_maintenance !== undefined
        ? svc.is_maintenance
        : svc.maintenance !== undefined
        ? svc.maintenance
        : statusObj.is_maintenance;
    const availFlag = svc.available;
    const detailMsg = String(
      statusObj[`${key}_reason`] ||
        statusObj[`${key}_message`] ||
        svc.message ||
        svc.reason ||
        statusObj.reason ||
        statusObj.status_error ||
        ""
    ).trim();

    if (normStatus === "UNKNOWN" || normStatus === "ERROR" || normStatus === "COOKIE_EXPIRED") {
      return {
        pillClass: "status-pending",
        text: "Không xác định / Hết cookie",
        detail: detailMsg,
      };
    }

    if (
      maintFlag === true ||
      availFlag === false ||
      normStatus === "MAINTENANCE" ||
      normStatus === "OFF" ||
      normStatus === "DISABLED" ||
      normStatus === "INACTIVE"
    ) {
      return {
        pillClass: "status-failed",
        text: "Đang bảo trì",
        detail: detailMsg,
      };
    }

    if (statusObj.status_error && !["ACTIVE", "OK", "AVAILABLE", "ONLINE", "NORMAL"].includes(normStatus)) {
      return {
        pillClass: "status-pending",
        text: "Không xác định / Hết cookie",
        detail: detailMsg,
      };
    }

    if (
      ["ACTIVE", "OK", "AVAILABLE", "ONLINE", "NORMAL"].includes(normStatus) ||
      maintFlag === false ||
      availFlag === true
    ) {
      return {
        pillClass: "status-completed",
        text: "Hoạt động bình thường",
        detail: detailMsg,
      };
    }

    return {
      pillClass: "status-pending",
      text: "Không xác định / Hết cookie",
      detail: detailMsg,
    };
  }

  function renderStatusBanner(statusObj) {
    const banner =
      document.getElementById("hotlikeStatusBanner") || document.getElementById("hlStatusBanner");
    if (!banner) return;
    if (!statusObj || typeof statusObj !== "object") {
      banner.innerHTML =
        '<span class="admin-status-pill status-pending">Chưa có dữ liệu trạng thái / Không xác định</span>';
      return;
    }

    const entries = [
      { key: "fire", label: "Hot Lửa (Fire)" },
      { key: "moment", label: "Khoảnh Khắc (Moment)" },
    ];

    const badges = entries
      .map(({ key, label }) => {
        const state = resolveHotlikeEntryState(statusObj, key);
        const titleAttr = state.detail ? ` title="${C.escapeHtml(state.detail)}"` : "";
        return `
          <span class="admin-status-pill ${state.pillClass}"${titleAttr}>
            ${C.escapeHtml(label)}: ${C.escapeHtml(state.text)}
          </span>
        `;
      })
      .join("");

    const checkedAt =
      statusObj.checked_at ||
      statusObj.fire_checked_at ||
      statusObj.moment_checked_at ||
      statusObj.updated_at ||
      "";
    const checkedHtml = checkedAt
      ? `<span class="text-dim" style="font-size:0.8rem;margin-left:auto;"><i class="fa-regular fa-clock"></i> Kiểm tra: ${C.escapeHtml(C.formatTimeVN(checkedAt))}</span>`
      : "";

    banner.innerHTML = `${badges}${checkedHtml}`;
  }

  async function refreshHotlikeStatus() {
    const btn =
      document.getElementById("btnRefreshHotlikeStatus") ||
      document.getElementById("btnSyncHotlikeStatus");
    const origHtml = btn ? btn.innerHTML : "";
    if (btn) {
      btn.disabled = true;
      btn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Đang đồng bộ...';
    }
    try {
      const data = await C.adminFetch("/api/admin/hotlike/refresh-status", { method: "POST" });
      renderStatusBanner(data.hotlike_service_status || data);
      C.showToast("Đã đồng bộ trạng thái dịch vụ Tăng Hot từ Web Mẹ!", "success");
    } catch (err) {
      if (!err.isAuthRedirect) C.showToast(err.message || "Lỗi đồng bộ trạng thái Tăng Hot.", "error");
    } finally {
      if (btn && btn.isConnected) {
        btn.disabled = false;
        btn.innerHTML = origHtml || '<i class="fa-solid fa-arrows-rotate"></i> Đồng bộ trạng thái FOLLOWHOT';
      }
    }
  }

  function applyConfigToForm(cfg, statusObj) {
    const an = cfg.autonhanh || {};
    const hotlike = cfg.hotlike_services || {};
    const fire = hotlike.fire || {};
    const moment = hotlike.moment || {};

    const setVal = (id, v) => {
      const el = document.getElementById(id);
      if (el) el.value = v;
    };
    const setChecked = (id, v) => {
      const el = document.getElementById(id);
      if (el) el.checked = Boolean(v);
    };

    setVal("hotlikeAnUsername", an.username || "dth206");
    const pwdEl = document.getElementById("hotlikeAnPassword");
    if (pwdEl) {
      pwdEl.value = "";
      pwdEl.placeholder = an.password_configured ? "•••••••• (Đã lưu)" : "Nhập mật khẩu AutoNhanh";
    }
    const tokEl = document.getElementById("hotlikeAnApiToken");
    if (tokEl) {
      tokEl.value = "";
      tokEl.placeholder = an.api_token_configured ? "•••••••• (Đã lưu)" : "Nhập API Token (autn_...)";
    }

    const balQuick = document.getElementById("hlBalanceQuickText");
    if (balQuick && an.last_balance !== null && an.last_balance !== undefined) {
      balQuick.textContent = `${Number(an.last_balance).toLocaleString("vi-VN")} Xu`;
    }

    setChecked("hotLikeFireEnabled", fire.enabled === true);
    setVal("hotLikeFireMinimum", fire.min_quantity || 2000);
    setVal("hotLikeFireMotherPrice", getHotlikeMotherPrice(fire));
    setVal("hotLikeFireMarkup", fire.markup_percent ?? 200);

    setChecked("hotLikeMomentEnabled", moment.enabled === true);
    setVal("hotLikeMomentMinimum", moment.min_quantity || 2000);
    setVal("hotLikeMomentMotherPrice", getHotlikeMotherPrice(moment));
    setVal("hotLikeMomentMarkup", moment.markup_percent ?? 200);

    setVal("hotLikeBalanceThreshold", hotlike.balance_alert_threshold ?? 2000);
    renderStatusBanner(statusObj || cfg.hotlike_service_status);
    refreshAllTierPreviews();
  }

  async function loadConfig() {
    try {
      const data = await C.adminFetch(`/api/admin/config?t=${Date.now()}`);
      gConfig = data.config || {};
      applyConfigToForm(gConfig, data.hotlike_service_status);
    } catch (err) {
      if (!err.isAuthRedirect) C.showToast(err.message || "Không thể tải cấu hình Tăng Hot.", "error");
    }
  }

  async function saveHotlikeConfig() {
    const form = document.getElementById("hotlikeConfigForm");
    if (form && !form.checkValidity()) {
      form.reportValidity();
      return;
    }

    const hotlikeAnUser = (document.getElementById("hotlikeAnUsername")?.value || "").trim();
    const hotlikeAnPwd = (document.getElementById("hotlikeAnPassword")?.value || "").trim();
    const hotlikeAnToken = (document.getElementById("hotlikeAnApiToken")?.value || "").trim();

    const readService = (prefix) => ({
      enabled: Boolean(document.getElementById(`hotLike${prefix}Enabled`)?.checked),
      min_quantity: Math.round(Number(document.getElementById(`hotLike${prefix}Minimum`)?.value || 2000)),
      mother_price_per_thousand: Math.round(Number(document.getElementById(`hotLike${prefix}MotherPrice`)?.value || 0)),
      markup_percent: Math.round(Number(document.getElementById(`hotLike${prefix}Markup`)?.value || 0)),
    });

    const autonhanhPayload = {
      username: hotlikeAnUser,
      password: hotlikeAnPwd,
    };
    if (hotlikeAnToken) autonhanhPayload.api_token = hotlikeAnToken;

    const payload = {
      autonhanh: autonhanhPayload,
      services: {
        fire: readService("Fire"),
        moment: readService("Moment"),
      },
      balance_alert_threshold: Math.round(Number(document.getElementById("hotLikeBalanceThreshold")?.value || 0)),
    };

    const btn = document.getElementById("btnSaveHotlikeConfig");
    const origHtml = btn ? btn.innerHTML : "";
    if (btn) {
      btn.disabled = true;
      btn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Đang lưu...';
    }

    try {
      const data = await C.adminFetch("/api/admin/hotlike/config", {
        method: "POST",
        body: JSON.stringify(payload),
      });
      const pwdEl = document.getElementById("hotlikeAnPassword");
      if (pwdEl && hotlikeAnPwd) {
        pwdEl.value = "";
        pwdEl.placeholder = "•••••••• (Đã lưu)";
      }
      const tokEl = document.getElementById("hotlikeAnApiToken");
      if (tokEl && hotlikeAnToken) {
        tokEl.value = "";
        tokEl.placeholder = "•••••••• (Đã lưu)";
      }
      C.showToast(data.msg || "Đã lưu cấu hình Tăng Hot.", "success");
    } catch (err) {
      if (!err.isAuthRedirect) C.showToast(err.message || "Không thể lưu cấu hình Tăng Hot.", "error");
    } finally {
      if (btn && btn.isConnected) {
        btn.disabled = false;
        btn.innerHTML = origHtml || '<i class="fa-solid fa-floppy-disk"></i> Lưu Cấu Hình Tăng Hot';
      }
    }
  }

  function applyMarginGuardForm(mg = {}) {
    const en = document.getElementById("mgEnabled");
    const minM = document.getElementById("mgMinMarginPct");
    const mode = document.getElementById("mgActionMode");
    const step = document.getElementById("mgRoundStep");
    if (en) en.checked = Boolean(mg.enabled);
    if (minM) minM.value = mg.min_margin_pct ?? 20;
    if (mode) mode.value = mg.action_mode === "auto_pause" ? "auto_pause" : "auto_raise";
    if (step) step.value = mg.round_step ?? 500;
  }

  async function loadMarginGuard() {
    try {
      const data = await C.adminFetch("/api/admin/margin-guard");
      applyMarginGuardForm(data.config || data.margin_guard || data);
    } catch (err) {
      if (!err.isAuthRedirect) C.showToast(err.message || "Không thể tải cấu hình Chống lỗ ngược.", "error");
    }
  }

  async function saveMarginGuard() {
    const form = document.getElementById("marginGuardForm");
    if (form && !form.checkValidity()) {
      form.reportValidity();
      return;
    }

    const minMarginPct = Number(document.getElementById("mgMinMarginPct")?.value ?? 20);
    const roundStep = Number(document.getElementById("mgRoundStep")?.value ?? 500);
    if (!Number.isFinite(minMarginPct) || minMarginPct < 0 || minMarginPct > 500) {
      C.showToast("Vui lòng nhập % lãi tối thiểu hợp lệ (0 - 500%).", "error");
      return;
    }
    if (!Number.isFinite(roundStep) || roundStep < 100) {
      C.showToast("Vui lòng nhập bước làm tròn VND hợp lệ (>= 100).", "error");
      return;
    }

    const payload = {
      enabled: Boolean(document.getElementById("mgEnabled")?.checked),
      min_margin_pct: minMarginPct,
      action_mode: document.getElementById("mgActionMode")?.value === "auto_pause" ? "auto_pause" : "auto_raise",
      round_step: Math.round(roundStep),
    };

    const btn = document.getElementById("btnSaveMarginGuard");
    const origHtml = btn ? btn.innerHTML : "";
    if (btn) {
      btn.disabled = true;
      btn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Đang lưu...';
    }
    try {
      const data = await C.adminFetch("/api/admin/margin-guard", {
        method: "POST",
        body: JSON.stringify(payload),
      });
      applyMarginGuardForm(data.config || data.margin_guard || payload);
      C.showToast(data.msg || "Đã lưu cấu hình Chống lỗ ngược!", "success");
    } catch (err) {
      if (!err.isAuthRedirect) C.showToast(err.message || "Không thể lưu Chống lỗ ngược.", "error");
    } finally {
      if (btn && btn.isConnected) {
        btn.disabled = false;
        btn.innerHTML = origHtml || '<i class="fa-solid fa-floppy-disk"></i> Lưu cấu hình Chống lỗ ngược';
      }
    }
  }

  function renderMarginGuardResult(data) {
    const box = document.getElementById("mgRunResult");
    if (!box) return;
    box.style.display = "block";
    const result = (data && (data.result || data.summary || data)) || {};
    if (result.skipped || result.enabled === false) {
      box.innerHTML = '<div class="text-dim">Chống lỗ ngược đang tắt. Hãy bật và lưu cấu hình trước khi chạy.</div>';
      return;
    }

    const items = [];
    const resultsMap = result.results && typeof result.results === "object" ? result.results : {};
    Object.entries(resultsMap).forEach(([svcKey, guard]) => {
      if (!guard || !guard.triggered) return;
      items.push({
        service: guard.service_key || guard.service || svcKey,
        paused: Boolean(guard.paused || guard.action === "auto_pause"),
        salePrice: guard.sale_price ?? guard.new_sale_price,
        reason: guard.reason || "",
      });
    });

    if (items.length === 0) {
      box.innerHTML = '<div class="text-emerald"><i class="fa-solid fa-circle-check"></i> Tất cả gói đều đang ở mức lãi an toàn.</div>';
      return;
    }

    box.innerHTML = `
      <div><strong>Đã xử lý ${items.length} gói chạm ngưỡng lỗ:</strong></div>
      <ul class="mg-run-result-list">
        ${items
          .map(
            (i) => `<li class="mg-run-result-item">
              <strong>${C.escapeHtml(i.service)}</strong>
              <span>
                ${i.paused ? '<span class="admin-status-pill status-failed">Tạm khóa gói</span>' : `<span class="admin-status-pill status-completed">Nâng giá → ${C.formatVND(i.salePrice || 0)}</span>`}
                ${i.reason ? `<small class="text-dim"> (${C.escapeHtml(i.reason)})</small>` : ""}
              </span>
            </li>`
          )
          .join("")}
      </ul>
    `;
  }

  async function runMarginGuardNow() {
    const btn = document.getElementById("btnRunMarginGuard");
    const origHtml = btn ? btn.innerHTML : "";
    if (btn) {
      btn.disabled = true;
      btn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Đang kiểm tra...';
    }
    try {
      const data = await C.adminFetch("/api/admin/margin-guard/run", {
        method: "POST",
        body: JSON.stringify({}),
      });
      renderMarginGuardResult(data);
      C.showToast(data.msg || "Đã chạy kiểm tra Chống lỗ ngược!", "success");
      if (data.result?.updated) loadConfig();
    } catch (err) {
      if (!err.isAuthRedirect) C.showToast(err.message || "Không thể chạy Chống lỗ ngược.", "error");
    } finally {
      if (btn && btn.isConnected) {
        btn.disabled = false;
        btn.innerHTML = origHtml || '<i class="fa-solid fa-bolt"></i> Kiểm tra & Áp dụng ngay';
      }
    }
  }

  async function checkAutoNhanhBalance() {
    const btn = document.getElementById("btnTestHotlikeAutoNhanh");
    const quickBtn = document.getElementById("btnQuickCheckHlXu");
    const origHtml = btn ? btn.innerHTML : "";
    if (btn) {
      btn.disabled = true;
      btn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Đang kiểm tra...';
    }
    if (quickBtn) quickBtn.disabled = true;
    try {
      const data = await C.adminFetch("/api/admin/autonhanh/balance");
      const balQuick = document.getElementById("hlBalanceQuickText");
      if (balQuick && data.balance !== null && data.balance !== undefined) {
        balQuick.textContent = `${Number(data.balance).toLocaleString("vi-VN")} Xu`;
      }
      C.showToast(`AutoNhanh sẵn sàng! Số dư: ${Number(data.balance || 0).toLocaleString("vi-VN")} Xu`, "success");
    } catch (err) {
      if (!err.isAuthRedirect) C.showToast(err.message || "Không thể kiểm tra AutoNhanh.", "error");
    } finally {
      if (btn && btn.isConnected) {
        btn.disabled = false;
        btn.innerHTML = origHtml;
      }
      if (quickBtn && quickBtn.isConnected) quickBtn.disabled = false;
    }
  }

  function clearFilters() {
    const searchEl = getSearchInput();
    const statusSel = getStatusSelect();
    if (searchEl) searchEl.value = "";
    if (statusSel) statusSel.value = "all";
    document.querySelectorAll("#hotlikeStatusPills .status-pill").forEach((pill) => {
      const st = String(pill.getAttribute("data-status") || "").toLowerCase();
      pill.classList.toggle("active", st === "all");
    });
    renderOrders();
  }

  function initPasswordToggles() {
    document.querySelectorAll("#panel-hotlike .btn-toggle-pw").forEach((btn) => {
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
      selectEl: getStatusSelect(),
      pillContainer:
        document.getElementById("hotlikeStatusPills") ||
        document.querySelector('[data-filter-group="hotlike-status"]'),
      onChange: renderOrders,
    });

    getSearchInput()?.addEventListener("input", () => {
      clearTimeout(gSearchTimer);
      gSearchTimer = setTimeout(renderOrders, 180);
    });

    document.getElementById("btnClearHlFilter")?.addEventListener("click", clearFilters);

    getTbody()?.addEventListener("click", (e) => {
      const viewBtn = e.target.closest('[data-action="view-hl-order"]');
      if (!viewBtn) return;
      openDetailForOrder(viewBtn.getAttribute("data-order-code"));
    });

    [
      "hotLikeFireMinimum",
      "hotLikeFireMotherPrice",
      "hotLikeFireMarkup",
      "hotLikeMomentMinimum",
      "hotLikeMomentMotherPrice",
      "hotLikeMomentMarkup",
    ].forEach((id) => {
      document.getElementById(id)?.addEventListener("input", refreshAllTierPreviews);
    });

    document.querySelectorAll(".btn-hl-markup-preset").forEach((btn) => {
      btn.addEventListener("click", () => {
        const targetId = btn.getAttribute("data-target");
        const val = btn.getAttribute("data-val");
        const inp = targetId ? document.getElementById(targetId) : null;
        if (inp && val) {
          inp.value = val;
          refreshAllTierPreviews();
        }
      });
    });

    const btnRefreshOrders =
      document.getElementById("btnRefreshHlOrders") ||
      document.getElementById("btnRefreshHotlikeOrders");
    btnRefreshOrders?.addEventListener("click", loadOrders);

    const btnSyncStatus =
      document.getElementById("btnRefreshHotlikeStatus") ||
      document.getElementById("btnSyncHotlikeStatus");
    btnSyncStatus?.addEventListener("click", refreshHotlikeStatus);

    document.getElementById("btnTestHotlikeAutoNhanh")?.addEventListener("click", checkAutoNhanhBalance);
    document.getElementById("btnQuickCheckHlXu")?.addEventListener("click", checkAutoNhanhBalance);

    document.getElementById("hotlikeConfigForm")?.addEventListener("submit", (e) => {
      e.preventDefault();
      saveHotlikeConfig();
    });
    document.getElementById("btnSaveHotlikeConfig")?.addEventListener("click", saveHotlikeConfig);

    document.getElementById("marginGuardForm")?.addEventListener("submit", (e) => {
      e.preventDefault();
      saveMarginGuard();
    });
    document.getElementById("btnSaveMarginGuard")?.addEventListener("click", saveMarginGuard);
    document.getElementById("btnRunMarginGuard")?.addEventListener("click", runMarginGuardNow);

    window.addEventListener("admin:data-refresh", loadOrders);
    document.querySelectorAll("#hlOrderTypeTabs .order-type-tab").forEach((el) => {
      const isActive = String(el.dataset.orderType || "").toLowerCase() === gOrderType;
      el.classList.toggle("active", isActive);
      el.setAttribute("aria-selected", isActive ? "true" : "false");
    });
    C.bindOrderTypeTabs("#hlOrderTypeTabs", (nextType) => {
      gOrderType = nextType;
      loadOrders();
    });
    C.registerOrdersReloader(loadOrders);
    // Chỉ reload danh sách đơn khi Auto-refresh được bật (không lặp gọi config/margin-guard)
    C.registerReloadHandler(() => loadOrders());
    Promise.all([loadOrders(), loadConfig(), loadMarginGuard()]);
  }

  C.registerPage("hotlike", init);
})();
