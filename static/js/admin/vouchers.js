/* ==========================================================================
   DTH ADMIN - Refund Vouchers Module
   ========================================================================== */
(function () {
  "use strict";

  const C = window.AdminCore;
  if (!C) return;

  let gSearchTimer = null;

  function setText(id, val) {
    const el = document.getElementById(id);
    if (el) el.textContent = val;
  }

  function generateRandomVoucherCode() {
    const chars = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789";
    let suffix = "";
    for (let i = 0; i < 6; i++) {
      suffix += chars.charAt(Math.floor(Math.random() * chars.length));
    }
    return `RF${suffix}`;
  }

  function updateAmountHint() {
    const inp = document.getElementById("voucherAmount");
    const hint = document.getElementById("voucherAmountLiveHint");
    const val = Number(inp?.value || 0);
    if (hint) {
      hint.textContent = val >= 1000 ? C.formatVND(val) : "";
    }
    document.querySelectorAll(".btn-voucher-preset").forEach((btn) => {
      btn.classList.toggle("is-selected", Number(btn.dataset.amount) === val);
    });
  }

  function renderSummary(vouchers, stats) {
    let activeCount = 0;
    let activeAmount = 0;
    let usedCount = 0;
    let revokedCount = 0;

    if (stats && typeof stats === "object" && stats.active_count !== undefined) {
      activeCount = Number(stats.active_count || 0);
      activeAmount = Number(stats.active_total_amount ?? stats.active_amount ?? 0);
      usedCount = Number(stats.used_count || 0);
      revokedCount = Number(stats.revoked_count ?? 0);
      if (stats.revoked_count === undefined && Array.isArray(vouchers)) {
        vouchers.forEach((v) => {
          if (String(v.status || "").toUpperCase() === "REVOKED") revokedCount += 1;
        });
      }
    } else {
      (vouchers || []).forEach((v) => {
        const st = String(v.status || "").toUpperCase();
        if (st === "ACTIVE") {
          activeCount += 1;
          activeAmount += Number(v.remaining_amount ?? v.amount ?? 0);
        } else if (st === "USED") {
          usedCount += 1;
        } else if (st === "REVOKED") {
          revokedCount += 1;
        }
      });
    }

    setText("voucherStatActiveCount", activeCount.toLocaleString("vi-VN"));
    setText("voucherStatActiveAmount", C.formatVND(activeAmount));
    setText("voucherStatUsedCount", usedCount.toLocaleString("vi-VN"));
    setText("voucherStatRevokedCount", revokedCount.toLocaleString("vi-VN"));
  }

  function updateFilteredSummary(filtered, statusVal, queryVal) {
    const sumAmount = filtered.reduce((acc, v) => acc + Number(v.remaining_amount ?? v.amount ?? 0), 0);
    setText("voucherFilteredCount", filtered.length.toLocaleString("vi-VN"));
    setText("voucherFilteredSum", C.formatVND(sumAmount));
    const clearBtn = document.getElementById("btnClearVoucherFilter");
    if (clearBtn) {
      clearBtn.style.display = statusVal !== "ALL" || Boolean(queryVal) ? "inline-flex" : "none";
    }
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
        const remAmt = Math.max(0, Math.round(Number(v.remaining_amount ?? v.amount ?? 0)));
        const initAmt = Math.max(remAmt, Math.round(Number(v.initial_amount ?? v.amount ?? remAmt)));
        const usedAmt = Math.max(0, Math.round(Number(v.used_amount ?? Math.max(0, initAmt - remAmt))));
        const pct = initAmt > 0 ? Math.min(100, Math.max(0, Math.round((remAmt * 100) / initAmt))) : 0;
        const barClass = pct === 100 ? "is-full" : pct > 0 ? "is-partial" : "is-empty";
        const history = Array.isArray(v.usage_history) ? v.usage_history : [];

        const remFormatted = C.formatVND(remAmt);
        const initFormatted = C.formatVND(initAmt);
        const usedFormatted = C.formatVND(usedAmt);
        const orderCode = String(v.order_id || v.order_code || "");
        const usedOrder = String(v.used_order_id || v.used_order_code || "");
        const boundTarget = String(v.bound_target || v.target || "");
        const note = String(v.note || "");

        const historyItemsHtml = history
          .map((h) => {
            const hOrder = String(h?.order_id || h?.order_code || h?.batch_code || "").trim();
            const hDed = Math.max(0, Math.round(Number(h?.deducted ?? h?.discount ?? h?.amount ?? 0)));
            if (!hOrder && hDed <= 0) return "";
            const orderLabel = hOrder ? `#${C.escapeHtml(hOrder)}` : "Đơn hàng";
            const dedLabel = hDed > 0 ? ` (-${C.escapeHtml(C.formatVND(hDed))})` : "";
            return `<div class="voucher-usage-item">Đã dùng cho: <strong>${orderLabel}</strong>${dedLabel}</div>`;
          })
          .filter(Boolean)
          .join("");

        const usageListHtml = historyItemsHtml
          ? `<div class="voucher-usage-list">${historyItemsHtml}</div>`
          : usedOrder
          ? `<div class="voucher-usage-list"><div class="voucher-usage-item">Đã dùng cho: <strong>#${C.escapeHtml(usedOrder)}</strong></div></div>`
          : "";

        const orderCell = orderCode
          ? `${C.orderIdCellHtml(orderCode)}${usageListHtml}`
          : usageListHtml
          ? usageListHtml
          : '<span class="text-dim">Tạo thủ công</span>';

        const boundCell = boundTarget
          ? `<code>${C.escapeHtml(boundTarget)}</code>${note ? `<br><small class="text-dim">${C.escapeHtml(note)}</small>` : ""}`
          : `<span class="text-dim">Không ràng buộc</span>${note ? `<br><small class="text-dim">${C.escapeHtml(note)}</small>` : ""}`;

        let statusBadgeHtml = "";
        if (st === "REVOKED") {
          statusBadgeHtml = '<span class="voucher-status-pill is-revoked">Đã thu hồi</span>';
        } else if (st === "USED" || remAmt <= 0) {
          statusBadgeHtml = '<span class="voucher-status-pill is-used">Đã dùng hết (0đ)</span>';
        } else if (st === "ACTIVE" && usedAmt > 0) {
          statusBadgeHtml = `<span class="voucher-status-pill is-partial">Đang dùng dở (Còn ${C.escapeHtml(remFormatted)})</span>`;
        } else if (st === "ACTIVE" && usedAmt === 0) {
          statusBadgeHtml = '<span class="voucher-status-pill is-full">Khả dụng 100%</span>';
        } else {
          statusBadgeHtml = C.statusBadgeHtml(st);
        }

        const timeCell = `<small>${C.escapeHtml(C.formatTimeVN(v.created_at))}</small>${
          v.used_at ? `<br><small class="text-dim">Dùng: ${C.escapeHtml(C.formatTimeVN(v.used_at))}</small>` : ""
        }`;

        return `
          <tr data-voucher-code="${C.escapeHtml(code)}">
            <td data-label="Mã Voucher">
              <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;">
                <code class="voucher-code-pill">${C.escapeHtml(code)}</code>
                <button type="button" class="btn-sm btn-push" data-action="copy-voucher" data-code="${C.escapeHtml(code)}" title="Sao chép mã voucher">
                  <i class="fa-regular fa-copy"></i> Copy
                </button>
                <button type="button" class="btn-sm btn-secondary" data-action="copy-voucher-msg" data-code="${C.escapeHtml(code)}" data-amount="${C.escapeHtml(remFormatted)}" data-remaining="${C.escapeHtml(remFormatted)}" data-initial="${C.escapeHtml(initFormatted)}" title="Sao chép mẫu tin nhắn hoàn tiền gửi khách">
                  <i class="fa-regular fa-comment-dots"></i> Mẫu gửi khách
                </button>
              </div>
            </td>
            <td data-label="Giá Trị">
              <div class="voucher-balance-ratio font-mono">${C.escapeHtml(remFormatted)} / ${C.escapeHtml(initFormatted)}</div>
              <div class="voucher-mini-bar"><div class="voucher-mini-fill ${barClass}" style="width: ${pct}%;"></div></div>
              <div class="voucher-used-caption">Đã dùng: ${C.escapeHtml(usedFormatted)}</div>
            </td>
            <td data-label="Đơn Nguồn">${orderCell}</td>
            <td data-label="Ràng Buộc / Ghi Chú">${boundCell}</td>
            <td data-label="Trạng Thái">${statusBadgeHtml}</td>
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
      if (statusVal === "ALL" && !queryVal && typeof C.updateStatusPillCounts === "function") {
        C.updateStatusPillCounts("#voucherStatusPills", rawItems);
      }

      const qLow = queryVal.toLowerCase();
      const filtered = rawItems.filter((item) => {
        const st = String(item.status || "").toUpperCase();
        if (statusVal !== "ALL" && st !== statusVal) return false;
        if (!qLow) return true;
        const histCodes = Array.isArray(item.usage_history)
          ? item.usage_history
              .map((h) => [h?.order_id, h?.order_code, h?.batch_code].filter(Boolean).join(" "))
              .join(" ")
          : "";
        const hay = [
          item.code,
          item.order_id,
          item.order_code,
          item.used_order_id,
          histCodes,
          item.bound_target,
          item.target,
          item.note,
        ]
          .map((x) => String(x || "").toLowerCase())
          .join(" ");
        return hay.includes(qLow);
      });

      updateFilteredSummary(filtered, statusVal, queryVal);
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
    const orderCodeVal = (document.getElementById("voucherOrderCode")?.value || "").trim().replace(/^#+/, "").toUpperCase();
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
      updateAmountHint();
      const createdCode = data.voucher?.code || data.code || codeVal;
      if (createdCode && typeof C.copyText === "function") {
        C.copyText(createdCode, `Đã tạo & sao chép mã hoàn tiền ${createdCode}!`);
      } else {
        C.showToast(
          data.msg || (createdCode ? `Đã tạo mã hoàn tiền ${createdCode}!` : "Đã tạo mã hoàn tiền!"),
          "success"
        );
      }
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

  function clearFilters() {
    const filterEl = document.getElementById("voucherFilterStatus");
    const searchEl = document.getElementById("voucherSearchInput");
    if (filterEl) filterEl.value = "ALL";
    if (searchEl) searchEl.value = "";
    document.querySelectorAll("#voucherStatusPills .status-pill").forEach((pill) => {
      const st = String(pill.getAttribute("data-status") || "").toUpperCase();
      pill.classList.toggle("active", st === "ALL");
    });
    loadVouchers();
  }

  function init() {
    C.bindStatusFilterSync({
      selectEl: "voucherFilterStatus",
      pillContainer:
        document.querySelector('[data-filter-group="voucher-status"]') ||
        document.getElementById("voucherStatusPills"),
      onChange: loadVouchers,
    });

    document.getElementById("voucherAmount")?.addEventListener("input", updateAmountHint);

    document.querySelectorAll(".btn-voucher-preset").forEach((btn) => {
      btn.addEventListener("click", () => {
        const amtInp = document.getElementById("voucherAmount");
        if (amtInp && btn.dataset.amount) {
          amtInp.value = btn.dataset.amount;
          updateAmountHint();
          amtInp.focus();
        }
      });
    });

    document.querySelectorAll(".btn-voucher-note-preset").forEach((btn) => {
      btn.addEventListener("click", () => {
        const noteInp = document.getElementById("voucherNote");
        if (noteInp && btn.dataset.note) {
          noteInp.value = btn.dataset.note;
          noteInp.focus();
        }
      });
    });

    document.getElementById("btnGenRandomVoucherCode")?.addEventListener("click", () => {
      const codeInp = document.getElementById("voucherCode");
      if (codeInp) {
        codeInp.value = generateRandomVoucherCode();
        codeInp.focus();
      }
    });

    document.getElementById("voucherCreateForm")?.addEventListener("submit", (e) => {
      e.preventDefault();
      createVoucher();
    });

    const searchInp = document.getElementById("voucherSearchInput");
    if (searchInp) {
      searchInp.addEventListener("input", () => {
        clearTimeout(gSearchTimer);
        gSearchTimer = setTimeout(loadVouchers, 220);
      });
      searchInp.addEventListener("keydown", (e) => {
        if (e.key === "Enter") {
          e.preventDefault();
          clearTimeout(gSearchTimer);
          loadVouchers();
        }
      });
    }

    document.getElementById("btnClearVoucherFilter")?.addEventListener("click", clearFilters);
    document.getElementById("btnReloadVouchers")?.addEventListener("click", loadVouchers);

    document.getElementById("vouchersTableBody")?.addEventListener("click", (e) => {
      const btn = e.target.closest("[data-action]");
      if (!btn || btn.disabled) return;
      const action = btn.dataset.action;
      const code = btn.dataset.code || "";
      if (!code) return;
      if (action === "copy-voucher") {
        C.copyText(code, `Đã sao chép mã ${code}`);
      } else if (action === "copy-voucher-msg") {
        const rem = btn.dataset.remaining || btn.dataset.amount || "";
        const init = btn.dataset.initial || rem;
        const balText = init && init !== rem ? `${rem} / ${init}` : rem;
        const msg = `Mã hoàn tiền DTH của bạn là: ${code} (Số dư khả dụng: ${balText}). Bạn nhập mã này vào ô "Mã giảm giá / Voucher hoàn tiền" khi tạo đơn để được trừ tiền trực tiếp — mã có thể dùng nhiều lần cho đến khi hết số dư nhé!`;
        C.copyText(msg, `Đã sao chép mẫu tin nhắn gửi khách (${code})!`);
      } else if (action === "revoke-voucher") {
        revokeVoucher(code, btn);
      }
    });

    C.registerReloadHandler(loadVouchers);
    loadVouchers();
  }

  C.registerPage("vouchers", init);
})();
