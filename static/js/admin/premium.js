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

  function getOrdersTbody() {
    return document.getElementById("tbodyOrdersPremium") || document.getElementById("prOrdersTableBody");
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
      const hay = [o.order_id, o.platform, o.platform_name, o.package_name, o.target, o.zalo]
        .map((x) => String(x || "").toLowerCase())
        .join(" ");
      return hay.includes(q);
    });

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
        const logText = [o.note ? `Ghi chú: ${o.note}` : "", deliv ? `Bàn giao: ${deliv}` : ""]
          .filter(Boolean)
          .join(" | ");
        const giftMetaHtml = C.renderGiftMetaHtml(o);

        return `
          <tr data-order-id="${C.escapeHtml(oid)}">
            <td class="col-checkbox" data-label="Chọn"><input type="checkbox" class="order-select-cb order-checkbox" value="${C.escapeHtml(oid)}" data-order-code="${C.escapeHtml(oid)}"></td>
            <td class="col-nowrap" data-label="Mã Đơn"><strong>#${C.escapeHtml(oid)}</strong></td>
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
                ? `<code>${C.escapeHtml(target)}</code> <button type="button" class="code-copy-btn" data-copy-text="${C.escapeHtml(target)}" data-copy-msg="Đã copy tài khoản!"><i class="fa-solid fa-copy"></i></button>`
                : '<span class="text-dim">Không có</span>'
            }${giftMetaHtml}</td>
            <td class="col-nowrap" data-label="Zalo"><code>${C.escapeHtml(o.zalo || "N/A")}</code></td>
            <td class="col-nowrap" data-label="Số Tiền"><strong class="text-gold">${C.escapeHtml(o.amount_formatted || C.formatVND(o.amount || 0))}</strong></td>
            <td class="col-nowrap" data-label="Trạng Thái">${C.statusBadgeHtml(st)}</td>
            <td class="col-nowrap action-buttons-cell" data-label="Thao Tác">
              <div class="action-buttons-cell">
                ${
                  canApprove.has(st)
                    ? `<button type="button" class="btn-sm btn-accept" data-action="approve-order" data-order-code="${C.escapeHtml(oid)}"><i class="fa-solid fa-check"></i> Duyệt</button>`
                    : ""
                }
                <button type="button" class="btn-sm btn-push" data-action="open-delivery" data-order-code="${C.escapeHtml(oid)}"><i class="fa-solid fa-key"></i> Bàn Giao</button>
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
      const data = await C.adminFetch(`/api/admin/orders?service=premium&order_type=${encodeURIComponent(gOrderType)}&t=${Date.now()}`);
      gOrders = Array.isArray(data.orders) ? data.orders : [];
      C.updateOrderTypeCounts("#prOrderTypeTabs", data.counts);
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
    gDelivOid = order.order_id;
    gDelivTarget = order.target || "";

    const setT = (id, v) => {
      const el = document.getElementById(id);
      if (el) el.textContent = v;
    };
    setT("delivModalOid", order.order_id);
    setT("delivModalPlat", order.platform_name || order.platform || "Premium");
    setT("delivModalPkg", order.package_name || "Gói");
    setT("delivModalTarget", order.target || "N/A");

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
    }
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
    badge.style.background = isEnabled ? "rgba(16,185,129,0.2)" : "rgba(239,68,68,0.2)";
    badge.style.color = isEnabled ? "#34d399" : "#f87171";
  }

  function renderPackagesRows(sid, pkgs) {
    const entries = Object.entries(pkgs || {});
    if (entries.length === 0) {
      return '<tr><td colspan="8" class="text-center text-dim" style="padding:14px;">Chưa có gói nào. Bấm "+ Thêm Gói" ở trên.</td></tr>';
    }
    return entries
      .map(([k, pkg]) => {
        const p = pkg || {};
        return `
          <tr data-pkg-id="${C.escapeHtml(k)}">
            <td data-label="Mã Gói"><code>${C.escapeHtml(k)}</code></td>
            <td data-label="Tên Gói"><input type="text" class="admin-input pkg-input-name" value="${C.escapeHtml(p.name || "")}" style="min-width:140px;"></td>
            <td data-label="Thời Hạn"><input type="text" class="admin-input pkg-input-duration" value="${C.escapeHtml(p.duration || "")}" style="width:100px;"></td>
            <td data-label="Ghi Chú"><textarea class="admin-input pkg-input-desc" maxlength="500" rows="2" style="width:170px;">${C.escapeHtml(p.desc || "")}</textarea></td>
            <td data-label="Huy Hiệu"><input type="text" class="admin-input pkg-input-badge" value="${C.escapeHtml(p.badge || "")}" style="width:110px;"></td>
            <td data-label="Giá Bán"><input type="number" class="admin-input pkg-input-price" value="${Number(p.price || 0)}" step="1000" style="width:115px;"></td>
            <td data-label="Kích Hoạt" style="text-align:center;">
              <label class="switch-toggle" style="display:inline-block;">
                <input type="checkbox" class="pkg-input-active" data-svc-id="${C.escapeHtml(sid)}" data-pkg-id="${C.escapeHtml(k)}" ${p.active !== false ? "checked" : ""}>
                <span class="slider round"></span>
              </label>
            </td>
            <td data-label="Thao Tác" style="text-align:center;">
              <button type="button" class="btn-sm btn-delete" data-action="delete-pkg" data-svc-id="${C.escapeHtml(sid)}" data-pkg-id="${C.escapeHtml(k)}"><i class="fa-solid fa-trash"></i></button>
            </td>
          </tr>
        `;
      })
      .join("");
  }

  function renderServices(services) {
    const container = document.getElementById("adminPremiumServicesList");
    if (!container) return;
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
          <div class="admin-service-block" data-service-id="${C.escapeHtml(sid)}" style="margin-bottom:20px;background:var(--admin-card, var(--surface, rgba(15,23,42,0.5)));border:1.5px solid ${C.escapeHtml(color)}44;border-radius:16px;padding:18px;">
            <div style="display:flex;justify-content:space-between;align-items:flex-start;flex-wrap:wrap;gap:12px;margin-bottom:14px;padding-bottom:12px;border-bottom:1px solid var(--admin-border, var(--admin-card-border, rgba(148,163,184,0.2)));">
              <div style="display:flex;align-items:center;gap:10px;flex:1;min-width:260px;">
                <div style="width:40px;height:40px;border-radius:10px;background:${C.escapeHtml(color)}22;color:${C.escapeHtml(color)};display:flex;align-items:center;justify-content:center;font-size:1.2rem;"><i class="${C.escapeHtml(icon)}"></i></div>
                <div style="flex:1;">
                  <div style="display:flex;align-items:center;gap:8px;margin-bottom:4px;">
                    <input type="text" class="admin-input svc-input-name" value="${C.escapeHtml(s.name || sid)}" style="font-weight:700;width:210px;">
                    <code>${C.escapeHtml(sid)}</code>
                  </div>
                  <div style="display:flex;gap:6px;flex-wrap:wrap;">
                    <input type="text" class="admin-input svc-input-badge" value="${C.escapeHtml(s.badge || "")}" placeholder="Huy hiệu" style="width:150px;">
                    <input type="text" class="admin-input svc-input-icon" value="${C.escapeHtml(icon)}" placeholder="Icon class" style="width:150px;">
                    <input type="color" class="svc-input-color" value="${C.escapeHtml(color)}" style="width:32px;height:28px;border:none;border-radius:4px;">
                  </div>
                </div>
              </div>
              <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
                <label class="switch-toggle"><input type="checkbox" class="svc-input-active" data-svc-id="${C.escapeHtml(sid)}" ${s.active !== false ? "checked" : ""}><span class="slider round"></span></label>
                <button type="button" class="btn-sm btn-push" data-action="open-add-pkg" data-svc-id="${C.escapeHtml(sid)}" data-svc-name="${C.escapeHtml(s.name || sid)}"><i class="fa-solid fa-plus"></i> Thêm Gói</button>
                <button type="button" class="btn-sm btn-delete" data-action="delete-svc" data-svc-id="${C.escapeHtml(sid)}"><i class="fa-solid fa-trash"></i> Xóa</button>
              </div>
            </div>
            <div style="display:grid;grid-template-columns:1fr 1fr;gap:10px;margin-bottom:14px;">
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
  }

  async function loadPremiumConfig() {
    try {
      const [cfgRes, premRes] = await Promise.all([
        C.adminFetch(`/api/admin/config?t=${Date.now()}`).catch(() => null),
        C.adminFetch(`/api/premium/services?t=${Date.now()}`).catch(() => null),
      ]);
      const services =
        premRes?.services ||
        cfgRes?.config?.premium_services ||
        {};
      const marketEnabled =
        premRes?.market_enabled !== undefined
          ? premRes.market_enabled !== false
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
    try {
      const data = await C.adminFetch("/api/admin/premium/toggle", {
        method: "POST",
        body: JSON.stringify({ enabled }),
      });
      updateMarketBadge(enabled);
      C.showToast(data.msg || (enabled ? "Đã BẬT Chợ Premium!" : "Đã TẮT Chợ Premium!"), "success");
    } catch (err) {
      if (inputEl) inputEl.checked = !enabled;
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
        body: JSON.stringify({ services, market_enabled: marketEnabled }),
      });
      C.showToast(data.msg || "Đã lưu toàn bộ Chợ Premium thành công!", "success");
      loadPremiumConfig();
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
      loadPremiumConfig();
    } catch (err) {
      if (!err.isAuthRedirect) C.showToast(err.message || "Không thể thêm gói.", "error");
    } finally {
      if (btn) btn.disabled = false;
    }
  }

  function init() {
    C.bindStatusFilterSync({
      selectEl: "filterStatusPremium",
      pillContainer: document.querySelector('[data-filter-group="premium-status"]') || document.getElementById("premiumStatusPills"),
      onChange: renderOrders,
    });

    document.getElementById("searchOrdersPremium")?.addEventListener("input", () => {
      clearTimeout(gSearchTimer);
      gSearchTimer = setTimeout(renderOrders, 200);
    });
    document.getElementById("btnRefreshPremiumOrders")?.addEventListener("click", loadOrders);

    getOrdersTbody()?.addEventListener("click", (e) => {
      const btn = e.target.closest('[data-action="open-delivery"]');
      if (!btn) return;
      openDeliveryModalByOrder(btn.getAttribute("data-order-code"));
    });

    document.getElementById("btnSubmitDelivery")?.addEventListener("click", submitDeliveryInfo);
    document.querySelectorAll("[data-delivery-template]").forEach((btn) => {
      btn.addEventListener("click", () => setDeliveryTemplate(btn.getAttribute("data-delivery-template")));
    });

    document.getElementById("adminMarketToggleInput")?.addEventListener("change", (e) => {
      toggleMarket(e.target.checked, e.target);
    });
    document.getElementById("btnSaveAllPremiumPkgs")?.addEventListener("click", saveAllServices);
    document.getElementById("btnOpenAddServiceModal")?.addEventListener("click", () => C.openModal("modalAddPremiumService"));
    document.getElementById("btnSubmitAddSvc")?.addEventListener("click", submitAddService);
    document.getElementById("btnSubmitAddPkg")?.addEventListener("click", submitAddPackage);

    // Wire close & cancel buttons + backdrop/Escape for all 3 Premium modals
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
    Promise.all([loadOrders(), loadPremiumConfig()]);
  }

  C.registerPage("premium", init);
})();
