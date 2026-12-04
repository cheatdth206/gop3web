/* ==========================================================================
   DTH ADMIN - Refund Vouchers Module
   ========================================================================== */
(function () {
  "use strict";

  const C = window.AdminCore;
  if (!C) return;

  let gSearchTimer = null;

  function renderSummary(vouchers, stats) {
    const activeCountEl = document.getElementById("voucherStatActiveCount");
    const activeAmountEl = document.getElementById("voucherStatActiveAmount");
    const usedCountEl = document.getElementById("voucherStatUsedCount");

    let activeCount = 0;
    let activeAmount = 0;
    let usedCount = 0;

    if (stats && typeof stats === "object" && stats.active_count !== undefined) {
      activeCount = Number(stats.active_count || 0);
      activeAmount = Number(stats.active_amount || 0);
      usedCount = Number(stats.used_count || 0);
    } else {
      (vouchers || []).forEach((v) => {
        const st = String(v.status || "").toUpperCase();
        if (st === "ACTIVE") {
          activeCount += 1;
          activeAmount += Number(v.amount || 0);
        } else if (st === "USED") {
          usedCount += 1;
        }
      });
    }

    if (activeCountEl) activeCountEl.textContent = activeCount.toLocaleString("vi-VN");
    if (activeAmountEl) activeAmountEl.textContent = C.formatVND(activeAmount);
    if (usedCountEl) usedCountEl.textContent = usedCount.toLocaleString("vi-VN");
  }

  function renderTable(vouchers) {
    const tbody = document.getElementById("vouchersTableBody");
    if (!tbody) return;
    if (!Array.isArray(vouchers) || vouchers.length === 0) {
      C.renderEmptyRow(tbody, 7, "Không có mã hoàn tiền nào phù hợp.");
      return;
    }

    tbody.innerHTML = vouchers
      .map((v) => {
        const code = String(v.code || "");
        const st = String(v.status || "").toUpperCase();
        const orderCode = String(v.order_id || v.order_code || "");
        const usedOrder = String(v.used_order_id || v.used_order_code || "");
        const boundTarget = String(v.bound_target || v.target || "");
        const note = String(v.note || "");

        const orderCell = orderCode
          ? `<strong>#${C.escapeHtml(orderCode)}</strong>${usedOrder ? `<br><small class="text-dim">Dùng cho #${C.escapeHtml(usedOrder)}</small>` : ""}`
          : usedOrder
          ? `<small class="text-dim">Dùng cho #${C.escapeHtml(usedOrder)}</small>`
          : '<span class="text-dim">Tạo thủ công</span>';

        const boundCell = boundTarget
          ? `<span>${C.escapeHtml(boundTarget)}</span>${note ? `<br><small class="text-dim">${C.escapeHtml(note)}</small>` : ""}`
          : `<span class="text-dim">Không ràng buộc</span>${note ? `<br><small class="text-dim">${C.escapeHtml(note)}</small>` : ""}`;

        const timeCell = `<span>${C.escapeHtml(C.formatTimeVN(v.created_at))}</span>${
          v.used_at ? `<br><small class="text-dim">Dùng: ${C.escapeHtml(C.formatTimeVN(v.used_at))}</small>` : ""
        }`;

        return `
          <tr data-voucher-code="${C.escapeHtml(code)}">
            <td data-label="Mã Voucher">
              <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;">
                <code class="voucher-code-pill">${C.escapeHtml(code)}</code>
                <button type="button" class="btn-sm btn-push" data-action="copy-voucher" data-code="${C.escapeHtml(code)}">
                  <i class="fa-regular fa-copy"></i> Copy
                </button>
              </div>
            </td>
            <td data-label="Giá Trị"><strong class="text-gold">${C.escapeHtml(C.formatVND(v.amount))}</strong></td>
            <td data-label="Đơn Nguồn">${orderCell}</td>
            <td data-label="Ràng Buộc / Ghi Chú">${boundCell}</td>
            <td data-label="Trạng Thái">${C.statusBadgeHtml(st)}</td>
            <td data-label="Thời Gian">${timeCell}</td>
            <td data-label="Thao Tác">
              ${
                st === "ACTIVE"
                  ? `<button type="button" class="btn-sm btn-delete" data-action="revoke-voucher" data-code="${C.escapeHtml(code)}"><i class="fa-solid fa-ban"></i> Thu hồi</button>`
                  : '<span class="text-dim">—</span>'
              }
            </td>
          </tr>
        `;
      })
      .join("");
  }

  async function loadVouchers() {
    const tbody = document.getElementById("vouchersTableBody");
    const filterEl = document.getElementById("voucherFilterStatus");
    const searchEl = document.getElementById("voucherSearchInput");
    const reloadBtn = document.getElementById("btnReloadVouchers");

    const statusVal = (filterEl?.value || "ALL").toUpperCase();
    const queryVal = (searchEl?.value || "").trim();

    if (tbody) C.renderSkeletonRows(tbody, 7, 4);
    const origHtml = reloadBtn ? reloadBtn.innerHTML : "";
    if (reloadBtn) {
      reloadBtn.disabled = true;
      reloadBtn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Đang tải...';
    }

    try {
      const params = new URLSearchParams();
      if (statusVal && statusVal !== "ALL") params.set("status", statusVal);
      if (queryVal) params.set("q", queryVal);
      const url = params.toString() ? `/api/admin/refund-vouchers?${params.toString()}` : "/api/admin/refund-vouchers";

      const data = await C.adminFetch(url);
      const rawItems = Array.isArray(data.vouchers)
        ? data.vouchers
        : Array.isArray(data.items)
        ? data.items
        : Array.isArray(data.data)
        ? data.data
        : [];

      const statsObj = data.stats || data.summary || null;
      if (statsObj || (statusVal === "ALL" && !queryVal)) {
        renderSummary(rawItems, statsObj);
      }

      const qLow = queryVal.toLowerCase();
      const filtered = rawItems.filter((item) => {
        const st = String(item.status || "").toUpperCase();
        if (statusVal !== "ALL" && st !== statusVal) return false;
        if (!qLow) return true;
        const hay = [
          item.code,
          item.order_id,
          item.order_code,
          item.used_order_id,
          item.bound_target,
          item.target,
          item.note,
        ]
          .map((x) => String(x || "").toLowerCase())
          .join(" ");
        return hay.includes(qLow);
      });

      renderTable(filtered);
    } catch (err) {
      if (!err.isAuthRedirect && tbody) {
        C.renderEmptyRow(tbody, 7, err.message || "Không thể tải danh sách mã hoàn tiền.");
      }
    } finally {
      if (reloadBtn && reloadBtn.isConnected) {
        reloadBtn.disabled = false;
        reloadBtn.innerHTML = origHtml;
      }
    }
  }

  async function createVoucher() {
    const form = document.getElementById("voucherCreateForm");
    if (form && !form.checkValidity()) {
      form.reportValidity();
      return;
    }

    const amountVal = Number(document.getElementById("voucherAmount")?.value || 0);
    const codeVal = (document.getElementById("voucherCode")?.value || "").trim().toUpperCase();
    const orderCodeVal = (document.getElementById("voucherOrderCode")?.value || "").trim().toUpperCase();
    const boundTargetVal = (document.getElementById("voucherBoundTarget")?.value || "").trim();
    const noteVal = (document.getElementById("voucherNote")?.value || "").trim();

    if (!Number.isFinite(amountVal) || amountVal < 1000) {
      C.showToast("Số tiền hoàn phải từ 1.000đ trở lên.", "error");
      return;
    }

    const btn = document.getElementById("btnCreateVoucher");
    const origHtml = btn ? btn.innerHTML : "";
    if (btn) {
      btn.disabled = true;
      btn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Đang tạo...';
    }

    try {
      const data = await C.adminFetch("/api/admin/refund-vouchers", {
        method: "POST",
        body: JSON.stringify({
          amount: Math.round(amountVal),
          code: codeVal,
          order_id: orderCodeVal,
          order_code: orderCodeVal,
          bound_target: boundTargetVal,
          note: noteVal,
        }),
      });
      if (form) form.reset();
      const createdCode = data.voucher?.code || data.code || codeVal;
      C.showToast(
        data.msg || (createdCode ? `Đã tạo mã hoàn tiền ${createdCode}!` : "Đã tạo mã hoàn tiền!"),
        "success"
      );
      await loadVouchers();
    } catch (err) {
      if (!err.isAuthRedirect) C.showToast(err.message || "Không thể tạo mã hoàn tiền.", "error");
    } finally {
      if (btn && btn.isConnected) {
        btn.disabled = false;
        btn.innerHTML = origHtml;
      }
    }
  }

  async function revokeVoucher(code, btn) {
    if (!confirm(`Bạn có chắc muốn thu hồi mã hoàn tiền ${code}?`)) return;
    const origHtml = btn ? btn.innerHTML : "";
    if (btn) {
      btn.disabled = true;
      btn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i>';
    }
    try {
      const data = await C.adminFetch(`/api/admin/refund-vouchers/${encodeURIComponent(code)}/revoke`, {
        method: "POST",
        body: JSON.stringify({ code }),
      });
      C.showToast(data.msg || `Đã thu hồi mã ${code}.`, "success");
      await loadVouchers();
    } catch (err) {
      if (!err.isAuthRedirect) C.showToast(err.message || `Không thể thu hồi mã ${code}.`, "error");
    } finally {
      if (btn && btn.isConnected) {
        btn.disabled = false;
        btn.innerHTML = origHtml;
      }
    }
  }

  function init() {
    C.bindStatusFilterSync({
      selectEl: "voucherFilterStatus",
      pillContainer:
        document.querySelector('[data-filter-group="voucher-status"]') ||
        document.getElementById("voucherStatusPills"),
      onChange: loadVouchers,
    });

    document.getElementById("voucherCreateForm")?.addEventListener("submit", (e) => {
      e.preventDefault();
      createVoucher();
    });

    const searchInp = document.getElementById("voucherSearchInput");
    if (searchInp) {
      searchInp.addEventListener("input", () => {
        clearTimeout(gSearchTimer);
        gSearchTimer = setTimeout(loadVouchers, 250);
      });
      searchInp.addEventListener("keydown", (e) => {
        if (e.key === "Enter") {
          e.preventDefault();
          clearTimeout(gSearchTimer);
          loadVouchers();
        }
      });
    }

    document.getElementById("btnReloadVouchers")?.addEventListener("click", loadVouchers);

    document.getElementById("vouchersTableBody")?.addEventListener("click", (e) => {
      const btn = e.target.closest("[data-action]");
      if (!btn || btn.disabled) return;
      const action = btn.dataset.action;
      const code = btn.dataset.code || "";
      if (!code) return;
      if (action === "copy-voucher") C.copyText(code, `Đã sao chép mã ${code}`);
      else if (action === "revoke-voucher") revokeVoucher(code, btn);
    });

    C.registerReloadHandler(loadVouchers);
    loadVouchers();
  }

  C.registerPage("vouchers", init);
})();
