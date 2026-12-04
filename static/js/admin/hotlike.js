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

  function buildOrderLogText(o) {
    const parts = [];
    if (o.hotlike_type) parts.push(`Loại: ${o.hotlike_type}`);
    if (o.autonhanh_batch_id) parts.push(`Batch #${o.autonhanh_batch_id}`);
    if (o.autonhanh_status) parts.push(`Trạng thái: ${o.autonhanh_status}`);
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
      const hay = [o.order_id, o.code, o.uid, o.zalo, o.package_name, o.hotlike_type]
        .map((x) => String(x || "").toLowerCase())
        .join(" ");
      return hay.includes(q);
    });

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

        return `
          <tr data-order-id="${C.escapeHtml(oid)}">
            <td class="col-checkbox" data-label="Chọn"><input type="checkbox" class="order-select-cb order-checkbox" value="${C.escapeHtml(oid)}" data-order-code="${C.escapeHtml(oid)}"></td>
            <td class="col-nowrap" data-label="Mã Đơn"><strong>#${C.escapeHtml(oid)}</strong></td>
            <td data-label="Loại Dịch Vụ"><strong>${C.escapeHtml(o.package_name || o.hotlike_type || "Tăng Hot")}</strong>${rawLog ? `<div>${C.shortLogPreview(rawLog, `Log đơn #${oid}`)}</div>` : ""}</td>
            <td class="col-target" data-label="Link / UID"><code>${C.escapeHtml(target || "N/A")}</code>${giftMetaHtml}</td>
            <td class="col-nowrap" data-label="Số Lượng"><strong class="text-cyan">${Number(o.quantity || o.count || 0).toLocaleString("vi-VN")}</strong></td>
            <td class="col-nowrap" data-label="Số Zalo"><code>${C.escapeHtml(o.zalo || "N/A")}</code></td>
            <td class="col-nowrap" data-label="Số Tiền"><strong class="text-gold">${C.escapeHtml(o.amount_formatted || C.formatVND(o.amount || 0))}</strong></td>
            <td class="col-nowrap" data-label="Trạng Thái">${C.statusBadgeHtml(st)}</td>
            <td class="col-nowrap" data-label="Thời Gian"><small>${C.escapeHtml(C.formatTimeVN(o.created_time || o.created_at))}</small></td>
            <td class="col-nowrap action-buttons-cell" data-label="Hành Động">
              <div class="action-buttons-cell">
                ${
                  canApprove.has(st)
                    ? `<button type="button" class="btn-sm btn-accept" data-action="approve-order" data-order-code="${C.escapeHtml(oid)}"><i class="fa-solid fa-check"></i> Duyệt</button>`
                    : ""
                }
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
    const tbody = getTbody();
    C.clearBulkSelection();
    if (tbody) C.renderSkeletonRows(tbody, 10, 4);
    try {
      const data = await C.adminFetch(`/api/admin/orders?service=hotlike&order_type=${encodeURIComponent(gOrderType)}&t=${Date.now()}`);
      gOrders = Array.isArray(data.orders) ? data.orders : [];
      C.updateOrderTypeCounts("#hlOrderTypeTabs", data.counts);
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
      { key: "fire", label: "Lửa (Fire)" },
      { key: "moment", label: "Khoảnh Khắc (Moment)" },
    ];

    const badges = entries
      .map(({ key, label }) => {
        const state = resolveHotlikeEntryState(statusObj, key);
        const titleAttr = state.detail ? ` title="${C.escapeHtml(state.detail)}"` : "";
        return `
          <span class="admin-status-pill ${state.pillClass}" style="margin-right:8px;"${titleAttr}>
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
      ? `<span class="text-dim" style="font-size:0.82rem;margin-left:4px;"><i class="fa-regular fa-clock"></i> Kiểm tra lúc: ${C.escapeHtml(C.formatTimeVN(checkedAt))}</span>`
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
        btn.innerHTML = origHtml || '<i class="fa-solid fa-rotate"></i> Đồng bộ ngay';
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
      pwdEl.placeholder = an.password_configured ? "••••••••" : "Nhập mật khẩu AutoNhanh";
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

    const readService = (prefix) => ({
      enabled: Boolean(document.getElementById(`hotLike${prefix}Enabled`)?.checked),
      min_quantity: Math.round(Number(document.getElementById(`hotLike${prefix}Minimum`)?.value || 2000)),
      mother_price_per_thousand: Math.round(Number(document.getElementById(`hotLike${prefix}MotherPrice`)?.value || 0)),
      markup_percent: Math.round(Number(document.getElementById(`hotLike${prefix}Markup`)?.value || 0)),
    });

    const payload = {
      autonhanh: {
        username: hotlikeAnUser,
        password: hotlikeAnPwd,
      },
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
        pwdEl.placeholder = "••••••••";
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
        btn.innerHTML = origHtml || "Lưu cấu hình Chống lỗ ngược";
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
      box.innerHTML = '<div style="color:#34d399;"><i class="fa-solid fa-circle-check"></i> Tất cả gói đều đang ở mức lãi an toàn.</div>';
      return;
    }

    box.innerHTML = `
      <div><strong>Đã xử lý ${items.length} gói chạm ngưỡng lỗ:</strong></div>
      <ul class="mg-run-result-list">
        ${items
          .map(
            (i) => `<li class="mg-run-result-item">
              <strong>${C.escapeHtml(i.service)}</strong> —
              ${i.paused ? '<span class="admin-status-pill status-failed">Tạm khóa gói</span>' : `<span class="admin-status-pill status-completed">Nâng giá → ${C.formatVND(i.salePrice || 0)}</span>`}
              ${i.reason ? `<small class="text-dim"> (${C.escapeHtml(i.reason)})</small>` : ""}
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
        btn.innerHTML = origHtml || "Kiểm tra & Áp dụng ngay";
      }
    }
  }

  async function checkAutoNhanhBalance() {
    const btn = document.getElementById("btnTestHotlikeAutoNhanh");
    const origHtml = btn ? btn.innerHTML : "";
    if (btn) {
      btn.disabled = true;
      btn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Đang kiểm tra...';
    }
    try {
      const data = await C.adminFetch("/api/admin/autonhanh/balance");
      C.showToast(`AutoNhanh sẵn sàng! Số dư: ${Number(data.balance || 0).toLocaleString("vi-VN")} Xu`, "success");
    } catch (err) {
      if (!err.isAuthRedirect) C.showToast(err.message || "Không thể kiểm tra AutoNhanh.", "error");
    } finally {
      if (btn && btn.isConnected) {
        btn.disabled = false;
        btn.innerHTML = origHtml;
      }
    }
  }

  function init() {
    C.bindStatusFilterSync({
      selectEl: getStatusSelect(),
      pillContainer:
        document.querySelector('[data-filter-group="hotlike-status"]') ||
        document.getElementById("hotlikeStatusPills"),
      onChange: renderOrders,
    });

    const searchInp = getSearchInput();
    if (searchInp) {
      searchInp.addEventListener("input", () => {
        clearTimeout(gSearchTimer);
        gSearchTimer = setTimeout(renderOrders, 200);
      });
    }

    const btnRefreshOrders =
      document.getElementById("btnRefreshHlOrders") ||
      document.getElementById("btnRefreshHotlikeOrders");
    if (btnRefreshOrders) btnRefreshOrders.addEventListener("click", loadOrders);

    const btnSyncStatus =
      document.getElementById("btnRefreshHotlikeStatus") ||
      document.getElementById("btnSyncHotlikeStatus");
    if (btnSyncStatus) btnSyncStatus.addEventListener("click", refreshHotlikeStatus);

    const btnTestAn = document.getElementById("btnTestHotlikeAutoNhanh");
    if (btnTestAn) btnTestAn.addEventListener("click", checkAutoNhanhBalance);

    const form = document.getElementById("hotlikeConfigForm");
    if (form) {
      form.addEventListener("submit", (e) => {
        e.preventDefault();
        saveHotlikeConfig();
      });
    }
    const btnSave = document.getElementById("btnSaveHotlikeConfig");
    if (btnSave) btnSave.addEventListener("click", saveHotlikeConfig);

    const mgForm = document.getElementById("marginGuardForm");
    if (mgForm) {
      mgForm.addEventListener("submit", (e) => {
        e.preventDefault();
        saveMarginGuard();
      });
    }
    const btnSaveMg = document.getElementById("btnSaveMarginGuard");
    if (btnSaveMg) btnSaveMg.addEventListener("click", saveMarginGuard);

    const btnRunMg = document.getElementById("btnRunMarginGuard");
    if (btnRunMg) btnRunMg.addEventListener("click", runMarginGuardNow);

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
    C.registerReloadHandler(() => Promise.all([loadOrders(), loadConfig(), loadMarginGuard()]));
    Promise.all([loadOrders(), loadConfig(), loadMarginGuard()]);
  }

  C.registerPage("hotlike", init);
})();
