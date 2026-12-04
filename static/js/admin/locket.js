/* ==========================================================================
   DTH ADMIN - Locket Gold Module
   ========================================================================== */
(function () {
  "use strict";

  const C = window.AdminCore;
  if (!C) return;

  const DEFAULT_AVATAR =
    "https://play-lh.googleusercontent.com/eRZLg00mAQGayCrFjDBklPIpW3qFHcmUs8PUQA4z7hVe-cDKMcRqecVHONAIexJGJZM";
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
      const hay = [o.order_id, o.username, o.display_name, o.uid, o.zalo, o.package_name]
        .map((x) => String(x || "").toLowerCase())
        .join(" ");
      return hay.includes(q);
    });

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
        const avatar = o.profile_picture_url || DEFAULT_AVATAR;
        const rawLog = buildOrderLogText(o);
        const giftMetaHtml = C.renderGiftMetaHtml(o);
        const isPendingGiftTarget = user.toUpperCase() === "GIFT_PENDING";

        return `
          <tr data-order-id="${C.escapeHtml(oid)}">
            <td class="col-checkbox" data-label="Chọn"><input type="checkbox" class="order-select-cb order-checkbox" value="${C.escapeHtml(oid)}" data-order-code="${C.escapeHtml(oid)}"></td>
            <td class="col-nowrap" data-label="Mã Đơn"><strong>#${C.escapeHtml(oid)}</strong></td>
            <td class="col-target" data-label="Khách Hàng">
              <div style="display:flex;align-items:center;gap:8px;">
                <img src="${C.escapeHtml(avatar)}" alt="" style="width:32px;height:32px;border-radius:50%;object-fit:cover;border:1.5px solid #ec4899;">
                <div>
                  <strong style="color:#f472b6;">${isPendingGiftTarget ? C.escapeHtml(user) : `@${C.escapeHtml(user || "N/A")}`}</strong>
                  ${o.display_name ? `<br><small class="text-dim">${C.escapeHtml(o.display_name)}</small>` : ""}
                </div>
              </div>
              ${giftMetaHtml}
            </td>
            <td data-label="Gói Đơn"><strong>${C.escapeHtml(o.package_name || "Locket Gold")}</strong></td>
            <td data-label="Log / UID">${C.shortLogPreview(rawLog, `Log Locket #${oid}`)}</td>
            <td class="col-nowrap" data-label="Số Zalo"><code>${C.escapeHtml(o.zalo || "N/A")}</code></td>
            <td class="col-nowrap" data-label="Số Tiền"><strong class="text-gold">${C.escapeHtml(o.amount_formatted || C.formatVND(o.amount || 0))}</strong></td>
            <td class="col-nowrap" data-label="Trạng Thái">${C.statusBadgeHtml(st)}</td>
            <td class="col-nowrap" data-label="Thời Gian"><small>${C.escapeHtml(C.formatTimeVN(o.created_time || o.created_at))}</small></td>
            <td class="col-nowrap action-buttons-cell" data-label="Thao Tác">
              <div class="action-buttons-cell">
                ${
                  canApprove.has(st)
                    ? `<button type="button" class="btn-sm btn-accept" data-action="approve-order" data-order-code="${C.escapeHtml(oid)}"><i class="fa-solid fa-check"></i> Duyệt</button>`
                    : ""
                }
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
      const data = await C.adminFetch(`/api/admin/orders?service=locket&order_type=${encodeURIComponent(gOrderType)}&t=${Date.now()}`);
      gOrders = Array.isArray(data.orders) ? data.orders : [];
      C.updateOrderTypeCounts("#lkOrderTypeTabs", data.counts);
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

  function init() {
    C.bindStatusFilterSync({
      selectEl: "filterLkStatus",
      pillContainer: document.querySelector('[data-filter-group="lk-status"]') || document.getElementById("lkStatusPills"),
      onChange: renderOrders,
    });

    const searchInp = document.getElementById("searchLkInput");
    if (searchInp) {
      searchInp.addEventListener("input", () => {
        clearTimeout(gSearchTimer);
        gSearchTimer = setTimeout(renderOrders, 200);
      });
    }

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
