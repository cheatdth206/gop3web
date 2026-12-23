/* ==========================================================================
   DTH ADMIN - Refund Vouchers Module
   ========================================================================== */
(function () {
  "use strict";

  const C = window.AdminCore;
  if (!C) return;

  let gSearchTimer = null;
  let gVouchersByCode = new Map();
  let gActiveTopupVoucher = null;
  let gSelectedVoucherCodes = new Set();
  let gCurrentFilteredVouchers = [];
  let gPendingDeleteCtx = null;
  let gIsDeletingVoucher = false;
  let gLastVoucherCheckIdx = -1;
  let gGlobalInactiveCount = 0;

  function parseStrictPositiveInt(rawVal) {
    const rawStr = String(rawVal ?? "").trim();
    if (!rawStr || !/^\d+$/.test(rawStr)) return NaN;
    const parsed = Number.parseInt(rawStr, 10);
    return Number.isSafeInteger(parsed) && parsed > 0 ? parsed : NaN;
  }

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
    let totalIssued = 0;
    let usedCount = 0;
    let revokedCount = 0;

    if (stats && typeof stats === "object" && stats.active_count !== undefined) {
      activeCount = Number(stats.active_count || 0);
      activeAmount = Number(stats.active_total_amount ?? stats.active_amount ?? 0);
      usedCount = Number(stats.used_count || 0);
      revokedCount = Number(stats.revoked_count ?? 0);
      if (stats.total_issued_amount !== undefined) {
        totalIssued = Number(stats.total_issued_amount || 0);
      } else if (Array.isArray(vouchers)) {
        vouchers.forEach((v) => {
          totalIssued += Math.max(0, Number(v.initial_amount ?? v.amount ?? 0));
        });
      }
      if (stats.revoked_count === undefined && Array.isArray(vouchers)) {
        vouchers.forEach((v) => {
          if (String(v.status || "").toUpperCase() === "REVOKED") revokedCount += 1;
        });
      }
    } else {
      (vouchers || []).forEach((v) => {
        const st = String(v.status || "").toUpperCase();
        totalIssued += Math.max(0, Number(v.initial_amount ?? v.amount ?? 0));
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
    setText("voucherStatIssuedAmount", `Tổng phát hành gốc: ${C.formatVND(totalIssued)}`);
    setText("voucherStatUsedCount", usedCount.toLocaleString("vi-VN"));
    setText("voucherStatRevokedCount", revokedCount.toLocaleString("vi-VN"));

    let zeroBalActive = 0;
    if (Array.isArray(vouchers)) {
      vouchers.forEach((v) => {
        const st = String(v?.status || "").toUpperCase();
        const rem = Math.max(0, Math.round(Number(v?.remaining_amount ?? v?.amount ?? 0)));
        if (st === "ACTIVE" && rem <= 0) zeroBalActive += 1;
      });
    }
    const inactiveCount = usedCount + revokedCount + zeroBalActive;
    gGlobalInactiveCount = inactiveCount;
    const cleanupBtn = document.getElementById("btnCleanupInactiveVouchers");
    const cleanupLabel = document.getElementById("cleanupInactiveBtnLabel");
    if (cleanupLabel) {
      cleanupLabel.textContent = `Dọn mã cũ (${inactiveCount.toLocaleString("vi-VN")})`;
    }
    if (cleanupBtn) {
      cleanupBtn.disabled = inactiveCount <= 0;
    }
  }

  function getRowCheckboxes() {
    return Array.from(document.querySelectorAll("#vouchersTableBody .voucher-row-cb"));
  }

  function syncVoucherSelectionUI() {
    const bulkBar = document.getElementById("voucherBulkBar");
    const bulkCountEl = document.getElementById("voucherBulkCount");
    const bulkWarnEl = document.getElementById("voucherBulkActiveWarn");
    const selectAllCb = document.getElementById("voucherSelectAllCb");

    const rowCbs = getRowCheckboxes();
    const visibleCodes = new Set(rowCbs.map((cb) => String(cb.value || "").trim().toUpperCase()).filter(Boolean));
    Array.from(gSelectedVoucherCodes).forEach((code) => {
      if (!visibleCodes.has(code) && !gVouchersByCode.has(code)) {
        gSelectedVoucherCodes.delete(code);
      }
    });

    let checkedVisible = 0;
    rowCbs.forEach((cb) => {
      const code = String(cb.value || "").trim().toUpperCase();
      const isChecked = gSelectedVoucherCodes.has(code);
      cb.checked = isChecked;
      if (isChecked) checkedVisible += 1;
      cb.closest("tr")?.classList.toggle("row-selected", isChecked);
    });

    if (selectAllCb) {
      selectAllCb.checked = rowCbs.length > 0 && checkedVisible === rowCbs.length;
      selectAllCb.indeterminate = checkedVisible > 0 && checkedVisible < rowCbs.length;
    }

    const totalSel = gSelectedVoucherCodes.size;
    if (bulkCountEl) bulkCountEl.textContent = totalSel.toLocaleString("vi-VN");
    if (bulkBar) bulkBar.hidden = totalSel === 0;

    if (bulkWarnEl) {
      let activeWithBalCount = 0;
      let activeRemSum = 0;
      gSelectedVoucherCodes.forEach((code) => {
        const v = gVouchersByCode.get(code);
        const st = String(v?.status || "").toUpperCase();
        const rem = Math.max(0, Math.round(Number(v?.remaining_amount ?? v?.amount ?? 0)));
        if (st === "ACTIVE" && rem > 0) {
          activeWithBalCount += 1;
          activeRemSum += rem;
        }
      });
      if (activeWithBalCount > 0) {
        bulkWarnEl.hidden = false;
        bulkWarnEl.innerHTML = `<i class="fa-solid fa-triangle-exclamation"></i> Gồm ${activeWithBalCount} mã còn tiền (${C.escapeHtml(C.formatVND(activeRemSum))})`;
      } else {
        bulkWarnEl.hidden = true;
        bulkWarnEl.textContent = "";
      }
    }
  }

  function clearVoucherSelection() {
    gSelectedVoucherCodes.clear();
    gLastVoucherCheckIdx = -1;
    syncVoucherSelectionUI();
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
    gCurrentFilteredVouchers = Array.isArray(vouchers) ? vouchers : [];
    gLastVoucherCheckIdx = -1;
    if (gCurrentFilteredVouchers.length === 0) {
      C.renderEmptyRow(tbody, 8, "Không có mã hoàn tiền nào phù hợp.");
      syncVoucherSelectionUI();
      return;
    }

    tbody.innerHTML = gCurrentFilteredVouchers
      .map((v) => {
        const code = String(v.code || "");
        const upperCode = code.trim().toUpperCase();
        const isSelected = gSelectedVoucherCodes.has(upperCode);
        const st = String(v.status || "").toUpperCase();
        const remAmt = Math.max(0, Math.round(Number(v.remaining_amount ?? v.amount ?? 0)));
        const initAmt = Math.max(remAmt, Math.round(Number(v.initial_amount ?? v.amount ?? remAmt)));
        const usedAmt = Math.max(0, Math.round(Number(v.used_amount ?? Math.max(0, initAmt - remAmt))));
        const pct = initAmt > 0 ? Math.min(100, Math.max(0, Math.round((remAmt * 100) / initAmt))) : 0;
        const barClass = pct >= 50 ? "is-full" : pct > 0 ? "is-partial" : "is-empty";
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
            if (!h || typeof h !== "object") return "";
            const hType = String(h.type || "").trim().toUpperCase();
            if (hType === "TOPUP") {
              const hAdded = Math.max(0, Math.round(Number(h.amount ?? 0)));
              if (hAdded <= 0) return "";
              const hNote = String(h.note || "").trim();
              const noteHtml = hNote
                ? ` <span class="voucher-topup-note" title="${C.escapeHtml(hNote)}">(${C.escapeHtml(hNote)})</span>`
                : "";
              return `<div class="voucher-usage-item is-topup"><i class="fa-solid fa-circle-plus"></i> <strong>+${C.escapeHtml(C.formatVND(hAdded))}</strong> nạp thêm${noteHtml}</div>`;
            }
            if (hType === "REFUND") {
              const hRef = Math.max(0, Math.round(Number(h.amount ?? h.refunded_amount ?? 0)));
              const hOrder = String(h.order_id || h.order_code || "").trim();
              if (hRef <= 0 && !hOrder) return "";
              return `<div class="voucher-usage-item is-refund"><i class="fa-solid fa-rotate-left"></i> <strong>+${C.escapeHtml(C.formatVND(hRef))}</strong> hoàn số dư${hOrder ? ` (#${C.escapeHtml(hOrder)})` : ""}</div>`;
            }
            const hOrder = String(h.order_id || h.order_code || h.batch_code || "").trim();
            const hDed = Math.max(
              0,
              Math.round(Number(h.deducted_amount ?? h.deducted ?? h.discount ?? h.amount ?? 0))
            );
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
        if (st === "NOT_ISSUED") {
          statusBadgeHtml = C.statusBadgeHtml(st);
        } else if (st === "REVOKED") {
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
          <tr data-voucher-code="${C.escapeHtml(code)}" class="${isSelected ? "row-selected" : ""}">
            <td class="col-checkbox" data-label="Chọn">
              <input type="checkbox" class="voucher-row-cb" value="${C.escapeHtml(code)}" data-remaining="${remAmt}" data-status="${C.escapeHtml(st)}" aria-label="Chọn mã ${C.escapeHtml(code)}" ${isSelected ? "checked" : ""}>
            </td>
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
            <td data-label="Đơn gốc / Lịch sử">${orderCell}</td>
            <td data-label="Ràng Buộc / Ghi Chú">${boundCell}</td>
            <td data-label="Trạng Thái">${statusBadgeHtml}</td>
            <td data-label="Thời Gian">${timeCell}</td>
            <td data-label="Hành động" class="action-buttons-cell">
              <div class="voucher-action-group">
                <button type="button" class="btn-sm btn-secondary" data-action="history-voucher" data-code="${C.escapeHtml(code)}" title="Xem lịch sử biến động số dư mã ${C.escapeHtml(code)}">
                  <i class="fa-solid fa-clock-rotate-left"></i> Lịch sử
                </button>
                <button type="button" class="btn-sm btn-accept" data-action="topup-voucher" data-code="${C.escapeHtml(code)}" title="Nạp thêm tiền vào mã ${C.escapeHtml(code)}">
                  <i class="fa-solid fa-circle-plus"></i> + Nạp thêm
                </button>
                ${
                  st === "ACTIVE"
                    ? `<button type="button" class="btn-sm btn-edit" data-action="revoke-voucher" data-code="${C.escapeHtml(code)}" title="Thu hồi mã ${C.escapeHtml(code)}"><i class="fa-solid fa-ban"></i> Thu hồi</button>`
                    : ""
                }
                <button type="button" class="btn-sm btn-delete" data-action="delete-voucher" data-code="${C.escapeHtml(code)}" data-remaining="${remAmt}" data-status="${C.escapeHtml(st)}" title="Xóa vĩnh viễn mã ${C.escapeHtml(code)}">
                  <i class="fa-solid fa-trash-can"></i> Xóa
                </button>
              </div>
            </td>
          </tr>
        `;
      })
      .join("");
    syncVoucherSelectionUI();
  }

  async function loadVouchers() {
    const tbody = document.getElementById("vouchersTableBody");
    const filterEl = document.getElementById("voucherFilterStatus");
    const searchEl = document.getElementById("voucherSearchInput");
    const reloadBtn = document.getElementById("btnReloadVouchers");

    const statusVal = (filterEl?.value || "ALL").toUpperCase();
    const queryVal = (searchEl?.value || "").trim();

    if (tbody) C.renderSkeletonRows(tbody, 8, 4);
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

      gVouchersByCode = new Map();
      rawItems.forEach((v) => {
        const key = String(v?.code || "").trim().toUpperCase();
        if (key) gVouchersByCode.set(key, v);
      });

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
              .map((h) => [h?.order_id, h?.order_code, h?.batch_code, h?.note, h?.type].filter(Boolean).join(" "))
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
        C.renderEmptyRow(tbody, 8, err.message || "Không thể tải danh sách mã hoàn tiền.");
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

    const amountVal = parseStrictPositiveInt(document.getElementById("voucherAmount")?.value);
    const codeVal = (document.getElementById("voucherCode")?.value || "").trim().toUpperCase();
    const orderCodeVal = (document.getElementById("voucherOrderCode")?.value || "").trim().replace(/^#+/, "").toUpperCase();
    const boundTargetVal = (document.getElementById("voucherBoundTarget")?.value || "").trim();
    const noteVal = (document.getElementById("voucherNote")?.value || "").trim();

    if (!Number.isInteger(amountVal) || amountVal < 1000) {
      C.showToast("Số tiền hoàn phải là số nguyên từ 1.000đ trở lên.", "error");
      return;
    }

    const btn = document.getElementById("btnCreateVoucher");
    const origHtml = btn ? btn.innerHTML : "";
    if (btn) {
      btn.disabled = true;
      btn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Đang tạo...';
    }

    const payload = {
      amount: amountVal,
      code: codeVal,
      order_id: orderCodeVal,
      order_code: orderCodeVal,
      bound_target: boundTargetVal,
      note: noteVal,
    };

    try {
      const data = await C.adminFetch("/api/admin/refund-vouchers", {
        method: "POST",
        body: JSON.stringify(payload),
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
      if (!err.isAuthRedirect && err.status === 409 && codeVal && err.data?.duplicate) {
        const ex = err.data?.existing_voucher || null;
        const exRem = ex ? C.formatVND(ex.remaining_amount ?? ex.amount ?? 0) : "";
        const promptMsg = exRem
          ? `Mã ${codeVal} đã tồn tại (số dư hiện tại: ${exRem}).\nBạn có muốn cộng dồn +${C.formatVND(amountVal)} thẳng vào mã ${codeVal} không?`
          : `Mã ${codeVal} đã tồn tại.\nBạn có muốn cộng dồn +${C.formatVND(amountVal)} thẳng vào mã ${codeVal} không?`;
        if (confirm(promptMsg)) {
          try {
            const topupData = await C.adminFetch("/api/admin/refund-vouchers", {
              method: "POST",
              body: JSON.stringify({ ...payload, topup_if_exists: true }),
            });
            if (form) form.reset();
            updateAmountHint();
            if (topupData.stats) renderSummary(null, topupData.stats);
            C.showToast(topupData.msg || `Đã cộng dồn +${C.formatVND(amountVal)} vào mã ${codeVal}!`, "success");
            await loadVouchers();
            return;
          } catch (topupErr) {
            if (!topupErr.isAuthRedirect) {
              C.showToast(topupErr.message || "Không thể cộng dồn vào mã voucher.", "error");
            }
            return;
          }
        }
      }
      if (!err.isAuthRedirect) C.showToast(err.message || "Không thể tạo mã hoàn tiền.", "error");
    } finally {
      if (btn && btn.isConnected) {
        btn.disabled = false;
        btn.innerHTML = origHtml;
      }
    }
  }

  function getTopupStatusBadgeHtml(st, remAmt) {
    if (st === "NOT_ISSUED") return C.statusBadgeHtml(st);
    if (st === "REVOKED") {
      return '<span class="voucher-status-pill is-revoked">Đã thu hồi</span>';
    }
    if (st === "USED" || remAmt <= 0) {
      return '<span class="voucher-status-pill is-used">Đã dùng hết (0đ)</span>';
    }
    return '<span class="voucher-status-pill is-full">Đang khả dụng</span>';
  }

  function updateTopupPreview() {
    if (!gActiveTopupVoucher) return;
    const amtInp = document.getElementById("topupVoucherAmount");
    const hintEl = document.getElementById("topupAmountLiveHint");
    const newBalEl = document.getElementById("topupVoucherNewBalance");
    const previewBox = document.getElementById("topupVoucherPreviewBox");

    const curRem = Math.max(0, Math.round(Number(gActiveTopupVoucher.remaining_amount ?? gActiveTopupVoucher.amount ?? 0)));
    const curInit = Math.max(curRem, Math.round(Number(gActiveTopupVoucher.initial_amount ?? gActiveTopupVoucher.amount ?? curRem)));

    const added = parseStrictPositiveInt(amtInp?.value);
    const isValidAdd = Number.isInteger(added) && added >= 1000;

    if (hintEl) {
      hintEl.textContent = isValidAdd ? `+${C.formatVND(added)}` : "";
    }

    document.querySelectorAll("#modalTopupVoucher .btn-topup-preset").forEach((chip) => {
      chip.classList.toggle("is-selected", isValidAdd && Number(chip.dataset.amount) === added);
    });

    const nextRem = isValidAdd ? curRem + added : curRem;
    const nextInit = isValidAdd ? curInit + added : curInit;
    if (newBalEl) {
      newBalEl.textContent = `${C.formatVND(nextRem)} / ${C.formatVND(nextInit)}`;
    }
    if (previewBox) {
      previewBox.classList.toggle("has-valid-topup", isValidAdd);
    }
  }

  function openVoucherHistoryModal(code) {
    const cleanCode = String(code || "").trim().toUpperCase();
    const v = gVouchersByCode.get(cleanCode);
    if (!v) {
      C.showToast(`Không tìm thấy thông tin mã voucher ${cleanCode}.`, "error");
      return;
    }

    const st = String(v.status || "ACTIVE").toUpperCase();
    const remAmt = Math.max(0, Math.round(Number(v.remaining_amount ?? v.amount ?? 0)));
    const initAmt = Math.max(remAmt, Math.round(Number(v.initial_amount ?? v.amount ?? remAmt)));
    const history = Array.isArray(v.usage_history) ? v.usage_history : [];

    setText("historyVoucherCodeDisplay", v.code || cleanCode);
    setText("historyVoucherBalanceDisplay", `${C.formatVND(remAmt)} / ${C.formatVND(initAmt)}`);
    const statusEl = document.getElementById("historyVoucherStatusBadge");
    if (statusEl) statusEl.innerHTML = getTopupStatusBadgeHtml(st, remAmt);

    const tbody = document.getElementById("voucherHistoryTableBody");
    if (tbody) {
      const rows = [];
      const topupTotal = history.reduce((acc, h) => {
        const t = String(h?.type || "").toUpperCase();
        return t === "TOPUP" ? acc + Math.max(0, Math.round(Number(h?.amount || 0))) : acc;
      }, 0);
      const baseCreatedAmt = Math.max(0, initAmt - topupTotal);
      rows.push({
        at: v.created_at || "",
        typeBadge: '<span class="voucher-status-pill is-full">Tạo mã</span>',
        deltaHtml: `<span class="voucher-history-delta is-plus">+${C.escapeHtml(C.formatVND(baseCreatedAmt || initAmt))}</span>`,
        afterVal: C.formatVND(baseCreatedAmt || initAmt),
        noteText: [
          v.order_code || v.order_id ? `Đơn gốc #${v.order_code || v.order_id}` : "Cấp phát hành ban đầu",
          v.note || "",
        ]
          .filter(Boolean)
          .join(" • "),
      });

      history.forEach((h) => {
        if (!h || typeof h !== "object") return;
        const hType = String(h.type || "USE").trim().toUpperCase();
        const at = h.at || h.used_at || h.created_at || "";
        const hOrder = String(h.order_id || h.order_code || h.batch_code || "").trim();
        const hNote = String(h.note || h.reason || "").trim();

        if (hType === "TOPUP") {
          const added = Math.max(0, Math.round(Number(h.amount ?? 0)));
          const after = h.remaining_after !== undefined && h.remaining_after !== null
            ? C.formatVND(Number(h.remaining_after))
            : "—";
          rows.push({
            at,
            typeBadge: '<span class="voucher-status-pill is-full">+ Nạp thêm</span>',
            deltaHtml: `<span class="voucher-history-delta is-plus">+${C.escapeHtml(C.formatVND(added))}</span>`,
            afterVal: after,
            noteText: hNote || "Admin cộng thêm số dư",
          });
        } else if (hType === "REFUND") {
          const refAmt = Math.max(0, Math.round(Number(h.amount ?? h.refunded_amount ?? 0)));
          const after = h.remaining_after !== undefined && h.remaining_after !== null
            ? C.formatVND(Number(h.remaining_after))
            : "—";
          rows.push({
            at,
            typeBadge: '<span class="voucher-status-pill is-partial">Hoàn số dư</span>',
            deltaHtml: `<span class="voucher-history-delta is-plus">+${C.escapeHtml(C.formatVND(refAmt))}</span>`,
            afterVal: after,
            noteText: [hOrder ? `Đơn #${hOrder}` : "", hNote].filter(Boolean).join(" • ") || "Hoàn lại số dư đơn hủy",
          });
        } else {
          const ded = Math.max(0, Math.round(Number(h.deducted_amount ?? h.deducted ?? h.discount ?? h.amount ?? 0)));
          const after = h.remaining_after !== undefined && h.remaining_after !== null
            ? C.formatVND(Number(h.remaining_after))
            : "—";
          rows.push({
            at,
            typeBadge: '<span class="voucher-status-pill is-used">Trừ đơn hàng</span>',
            deltaHtml: `<span class="voucher-history-delta is-minus">-${C.escapeHtml(C.formatVND(ded))}</span>`,
            afterVal: after,
            noteText: [hOrder ? `Trừ đơn #${hOrder}` : "Áp dụng thanh toán", hNote].filter(Boolean).join(" • "),
          });
        }
      });

      tbody.innerHTML = rows
        .map(
          (r) => `
          <tr>
            <td class="col-nowrap" data-label="Thời gian"><small>${C.escapeHtml(C.formatTimeVN(r.at))}</small></td>
            <td class="col-nowrap" data-label="Loại giao dịch">${r.typeBadge}</td>
            <td class="col-nowrap font-mono" data-label="Biến động">${r.deltaHtml}</td>
            <td class="col-nowrap font-mono" data-label="Số dư sau GD">${C.escapeHtml(r.afterVal)}</td>
            <td data-label="Ghi chú">${C.escapeHtml(r.noteText || "—")}</td>
          </tr>
        `
        )
        .join("");
    }

    C.openModal("modalVoucherHistory");
  }

  function openTopupModal(code) {
    const cleanCode = String(code || "").trim().toUpperCase();
    const v = gVouchersByCode.get(cleanCode);
    if (!v) {
      C.showToast(`Không tìm thấy thông tin mã voucher ${cleanCode}.`, "error");
      return;
    }
    gActiveTopupVoucher = v;

    const st = String(v.status || "ACTIVE").toUpperCase();
    const curRem = Math.max(0, Math.round(Number(v.remaining_amount ?? v.amount ?? 0)));
    const curInit = Math.max(curRem, Math.round(Number(v.initial_amount ?? v.amount ?? curRem)));

    const codeInp = document.getElementById("topupVoucherCodeInput");
    const amtInp = document.getElementById("topupVoucherAmount");
    const noteInp = document.getElementById("topupVoucherNote");
    const statusBadge = document.getElementById("topupVoucherStatusBadge");
    const reactivateBadge = document.getElementById("topupReactivateBadge");

    if (codeInp) codeInp.value = v.code || cleanCode;
    setText("topupVoucherCodeDisplay", v.code || cleanCode);
    setText("topupVoucherCurrentBalance", `${C.formatVND(curRem)} / ${C.formatVND(curInit)}`);
    if (statusBadge) statusBadge.innerHTML = getTopupStatusBadgeHtml(st, curRem);
    if (reactivateBadge) {
      reactivateBadge.hidden = !(st === "USED" || st === "REVOKED" || curRem <= 0);
    }
    if (amtInp) amtInp.value = "";
    if (noteInp) noteInp.value = "";

    updateTopupPreview();
    C.openModal("modalTopupVoucher");
    setTimeout(() => amtInp?.focus(), 40);
  }

  async function submitTopupVoucher() {
    const code = String(document.getElementById("topupVoucherCodeInput")?.value || "").trim().toUpperCase();
    const amtInp = document.getElementById("topupVoucherAmount");
    const noteInp = document.getElementById("topupVoucherNote");
    const btn = document.getElementById("btnConfirmTopupVoucher");

    if (!code) {
      C.showToast("Thiếu mã voucher cần cộng tiền.", "error");
      return;
    }

    const amountVal = parseStrictPositiveInt(amtInp?.value);
    if (!Number.isInteger(amountVal) || amountVal < 1000) {
      C.showToast("Số tiền cộng thêm phải là số nguyên từ 1.000đ trở lên.", "error");
      amtInp?.focus();
      amtInp?.select();
      return;
    }

    const noteVal = String(noteInp?.value || "").trim();
    const origHtml = btn ? btn.innerHTML : "";
    if (btn) {
      btn.disabled = true;
      btn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Đang cộng tiền...';
    }

    try {
      const data = await C.adminFetch(`/api/admin/refund-vouchers/${encodeURIComponent(code)}/topup`, {
        method: "POST",
        body: JSON.stringify({
          amount: amountVal,
          note: noteVal,
        }),
      });
      C.closeModal("modalTopupVoucher");
      gActiveTopupVoucher = null;
      if (data.stats) {
        renderSummary(null, data.stats);
      }
      C.showToast(data.msg || `Đã cộng thêm +${C.formatVND(amountVal)} vào mã ${code}!`, "success");
      await loadVouchers();
    } catch (err) {
      if (!err.isAuthRedirect) {
        C.showToast(err.message || `Không thể cộng tiền vào mã ${code}.`, "error");
      }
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

  function openVoucherDeleteConfirmModal(ctx) {
    if (!ctx || !ctx.mode) return;
    gPendingDeleteCtx = ctx;

    const titleEl = document.getElementById("voucherDeleteModalTitle");
    const summaryEl = document.getElementById("voucherDeleteSummaryText");
    const warnBox = document.getElementById("voucherDeleteActiveWarning");
    const warnText = document.getElementById("voucherDeleteActiveWarningText");
    const previewEl = document.getElementById("voucherDeleteCodesPreview");
    const confirmBtn = document.getElementById("btnConfirmDeleteVoucher");

    if (confirmBtn) confirmBtn.disabled = false;

    const renderCodeChips = (codes) => {
      if (!previewEl) return;
      if (!Array.isArray(codes) || codes.length === 0) {
        previewEl.hidden = true;
        previewEl.innerHTML = "";
        return;
      }
      const shown = codes.slice(0, 12);
      const moreCount = codes.length - shown.length;
      previewEl.hidden = false;
      previewEl.innerHTML =
        shown.map((c) => `<code class="voucher-code-pill">${C.escapeHtml(c)}</code>`).join("") +
        (moreCount > 0 ? `<span class="voucher-more-chip">+${moreCount} mã khác</span>` : "");
    };

    if (ctx.mode === "single") {
      const code = String(ctx.code || "").trim().toUpperCase();
      const st = String(ctx.status || "").toUpperCase();
      const rem = Math.max(0, Math.round(Number(ctx.remaining || 0)));
      const isRisky = st === "ACTIVE" && rem > 0;
      ctx.isRisky = isRisky;
      ctx.force = isRisky;

      if (titleEl) {
        titleEl.innerHTML = isRisky
          ? '<i class="fa-solid fa-triangle-exclamation text-danger"></i> Xác Nhận Xóa Mã Đang Còn Tiền'
          : '<i class="fa-solid fa-trash-can text-danger"></i> Xóa Vĩnh Viễn Mã Hoàn Tiền';
      }
      if (summaryEl) {
        summaryEl.innerHTML = isRisky
          ? `Bạn đang yêu cầu xóa vĩnh viễn mã hoàn tiền <code class="voucher-code-pill">${C.escapeHtml(code)}</code>.`
          : `Xác nhận xóa vĩnh viễn mã <code class="voucher-code-pill">${C.escapeHtml(code)}</code> (${st === "USED" ? "Đã dùng hết" : st === "REVOKED" ? "Đã thu hồi" : "Số dư 0đ"}) khỏi danh sách?`;
      }
      if (warnBox && warnText) {
        if (isRisky) {
          warnBox.hidden = false;
          warnText.innerHTML = `<strong>⚠️ Cảnh báo:</strong> Mã <strong>${C.escapeHtml(code)}</strong> đang hoạt động và vẫn còn <strong>${C.escapeHtml(C.formatVND(rem))}</strong> chưa sử dụng! Xóa vĩnh viễn sẽ hủy bỏ toàn bộ số dư này và không thể khôi phục.`;
        } else {
          warnBox.hidden = true;
          warnText.textContent = "";
        }
      }
      renderCodeChips([]);
      if (confirmBtn) {
        confirmBtn.innerHTML = isRisky
          ? '<i class="fa-solid fa-trash-can"></i> Xác Nhận Xóa Vĩnh Viễn'
          : '<i class="fa-solid fa-trash-can"></i> Xóa Ngay';
      }
    } else if (ctx.mode === "bulk") {
      const codes = Array.isArray(ctx.codes) ? ctx.codes : [];
      const activeCount = Number(ctx.activeWithBalCount || 0);
      const activeRemSum = Number(ctx.activeRemSum || 0);
      const isRisky = activeCount > 0 && activeRemSum > 0;
      ctx.isRisky = isRisky;
      ctx.force = isRisky;

      if (titleEl) {
        titleEl.innerHTML = `<i class="fa-solid fa-trash-can text-danger"></i> Xóa Hàng Loạt ${codes.length} Mã Voucher`;
      }
      if (summaryEl) {
        summaryEl.innerHTML = `Bạn có chắc muốn xóa vĩnh viễn <strong>${codes.length} mã hoàn tiền</strong> đã chọn khỏi hệ thống?`;
      }
      if (warnBox && warnText) {
        if (isRisky) {
          warnBox.hidden = false;
          warnText.innerHTML = `<strong>⚠️ Cảnh báo:</strong> Trong ${codes.length} mã đã chọn có <strong>${activeCount} mã đang hoạt động</strong> với tổng số dư <strong>${C.escapeHtml(C.formatVND(activeRemSum))}</strong> sẽ bị hủy vĩnh viễn!`;
        } else {
          warnBox.hidden = true;
          warnText.textContent = "";
        }
      }
      renderCodeChips(codes);
      if (confirmBtn) {
        confirmBtn.innerHTML = isRisky
          ? '<i class="fa-solid fa-trash-can"></i> Xác Nhận Xóa Vĩnh Viễn'
          : '<i class="fa-solid fa-trash-can"></i> Xóa Ngay';
      }
    } else if (ctx.mode === "cleanup_inactive") {
      const count = Math.max(0, Number(ctx.inactiveCount || gGlobalInactiveCount || 0));
      ctx.isRisky = false;
      ctx.force = false;
      if (titleEl) {
        titleEl.innerHTML = '<i class="fa-solid fa-broom text-warning"></i> Dọn Sạch Mã Đã Dùng / Đã Thu Hồi';
      }
      if (summaryEl) {
        summaryEl.innerHTML = `Hệ thống sẽ xóa vĩnh viễn <strong>${count.toLocaleString("vi-VN")} mã hoàn tiền</strong> đã dùng hết (<code>USED</code>), đã thu hồi (<code>REVOKED</code>) hoặc còn <code>0đ</code>. Toàn bộ mã <strong>Khả dụng còn số dư</strong> sẽ được giữ nguyên 100%.`;
      }
      if (warnBox && warnText) {
        warnBox.hidden = true;
        warnText.textContent = "";
      }
      renderCodeChips([]);
      if (confirmBtn) {
        confirmBtn.innerHTML = '<i class="fa-solid fa-broom"></i> Dọn Sạch Ngay';
      }
    }

    C.openModal("voucherDeleteConfirmModal");
    setTimeout(() => confirmBtn?.focus(), 40);
  }

  function animateDeletedRows(codes) {
    if (!Array.isArray(codes) || codes.length === 0) return Promise.resolve();
    const targetSet = new Set(codes.map((c) => String(c || "").trim().toUpperCase()));
    const matchedRows = [];
    document.querySelectorAll("#vouchersTableBody tr[data-voucher-code]").forEach((tr) => {
      const c = String(tr.getAttribute("data-voucher-code") || "").trim().toUpperCase();
      if (targetSet.has(c)) {
        tr.classList.add("is-deleting-row");
        matchedRows.push(tr);
      }
    });
    if (matchedRows.length === 0) return Promise.resolve();
    return new Promise((resolve) => setTimeout(resolve, 220));
  }

  async function executePendingVoucherDelete() {
    if (!gPendingDeleteCtx || gIsDeletingVoucher) return;
    const ctx = gPendingDeleteCtx;
    const confirmBtn = document.getElementById("btnConfirmDeleteVoucher");
    const origHtml = confirmBtn ? confirmBtn.innerHTML : "";
    gIsDeletingVoucher = true;

    if (confirmBtn) {
      confirmBtn.disabled = true;
      confirmBtn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Đang xóa...';
    }

    try {
      let data = null;
      let deletedCodes = [];

      if (ctx.mode === "single") {
        const cleanCode = String(ctx.code || "").trim().toUpperCase();
        const url = `/api/admin/refund-vouchers/${encodeURIComponent(cleanCode)}?force=${ctx.force ? "true" : "false"}`;
        data = await C.adminFetch(url, {
          method: "DELETE",
          body: JSON.stringify({ force: Boolean(ctx.force) }),
        });
        deletedCodes = [data.code || cleanCode];
      } else if (ctx.mode === "bulk") {
        data = await C.adminFetch("/api/admin/refund-vouchers/batch-delete", {
          method: "POST",
          body: JSON.stringify({
            codes: ctx.codes,
            force: Boolean(ctx.force),
          }),
        });
        deletedCodes = Array.isArray(data.deleted_codes) ? data.deleted_codes : ctx.codes;
      } else if (ctx.mode === "cleanup_inactive") {
        data = await C.adminFetch("/api/admin/refund-vouchers/batch-delete", {
          method: "POST",
          body: JSON.stringify({ mode: "cleanup_inactive" }),
        });
        deletedCodes = Array.isArray(data.deleted_codes) ? data.deleted_codes : [];
      }

      C.closeModal("voucherDeleteConfirmModal");
      gPendingDeleteCtx = null;

      await animateDeletedRows(deletedCodes);

      deletedCodes.forEach((c) => {
        const key = String(c || "").trim().toUpperCase();
        gSelectedVoucherCodes.delete(key);
        gVouchersByCode.delete(key);
      });

      if (data && data.stats) {
        renderSummary(Array.from(gVouchersByCode.values()), data.stats);
      }
      syncVoucherSelectionUI();
      C.showToast((data && data.msg) || "Đã xóa mã hoàn tiền thành công!", "success");
      await loadVouchers();
    } catch (err) {
      if (!err.isAuthRedirect) {
        if (err.status === 409 && err.data && err.data.need_force) {
          if (ctx.mode === "single") {
            openVoucherDeleteConfirmModal({
              mode: "single",
              code: err.data.code || ctx.code,
              status: "ACTIVE",
              remaining: Number(err.data.remaining_amount ?? ctx.remaining ?? 0),
            });
          } else if (ctx.mode === "bulk") {
            openVoucherDeleteConfirmModal({
              mode: "bulk",
              codes: ctx.codes,
              activeWithBalCount: Number(err.data.active_with_balance_count || 1),
              activeRemSum: Number(err.data.active_total_remaining || 0),
            });
          }
          C.showToast(err.message || "Cần xác nhận xóa vĩnh viễn mã còn số dư.", "warning");
          return;
        }
        C.showToast(err.message || "Không thể xóa mã hoàn tiền.", "error");
      }
    } finally {
      gIsDeletingVoucher = false;
      if (confirmBtn && confirmBtn.isConnected) {
        confirmBtn.disabled = false;
        confirmBtn.innerHTML = origHtml;
      }
    }
  }

  function handleOpenBulkDelete() {
    const codes = Array.from(gSelectedVoucherCodes);
    if (codes.length === 0) {
      C.showToast("Vui lòng chọn ít nhất 1 mã hoàn tiền để xóa.", "warning");
      return;
    }
    let activeWithBalCount = 0;
    let activeRemSum = 0;
    codes.forEach((code) => {
      const v = gVouchersByCode.get(code);
      const st = String(v?.status || "").toUpperCase();
      const rem = Math.max(0, Math.round(Number(v?.remaining_amount ?? v?.amount ?? 0)));
      if (st === "ACTIVE" && rem > 0) {
        activeWithBalCount += 1;
        activeRemSum += rem;
      }
    });
    openVoucherDeleteConfirmModal({
      mode: "bulk",
      codes,
      activeWithBalCount,
      activeRemSum,
    });
  }

  function handleOpenCleanupInactive() {
    if (gGlobalInactiveCount <= 0) {
      C.showToast("Không có mã Đã dùng / Đã thu hồi nào cần dọn.", "info");
      return;
    }
    openVoucherDeleteConfirmModal({
      mode: "cleanup_inactive",
      inactiveCount: gGlobalInactiveCount,
    });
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
    document.getElementById("btnRunPremiumRenewals")?.addEventListener("click", async function () {
      const btn = document.getElementById("btnRunPremiumRenewals");
      if (btn) btn.disabled = true;
      try {
        const res = await fetch("/api/admin/premium-renewals/run", {
          method: "POST",
          headers: { "Content-Type": "application/json", "X-Requested-With": "XMLHttpRequest" },
          body: JSON.stringify({ days_before: 3 })
        });
        const data = await res.json().catch(() => ({}));
        if (!res.ok || data.ok === false) {
          throw new Error(data.error || "Không thể chạy quét nhắc gia hạn Premium.");
        }
        const vCnt = Array.isArray(data.vouchers_created) ? data.vouchers_created.length : Number(data.vouchers_created || 0);
        const msg = `Đã quét đơn Premium sắp hết hạn: gửi ${data.reminded_count ?? data.sent_count ?? 0} thông báo & sinh ${vCnt} mã GH (-10%)!`;
        if (window.showToast) window.showToast(msg, "success");
        else alert(msg);
        await loadVouchers();
      } catch (err) {
        if (window.showToast) window.showToast(err.message || "Lỗi quét gia hạn Premium", "error");
        else alert(err.message || "Lỗi quét gia hạn Premium");
      } finally {
        if (btn) btn.disabled = false;
      }
    });
    document.getElementById("btnCleanupInactiveVouchers")?.addEventListener("click", handleOpenCleanupInactive);
    document.getElementById("btnBulkDeleteVouchers")?.addEventListener("click", handleOpenBulkDelete);
    document.getElementById("btnClearVoucherSelection")?.addEventListener("click", clearVoucherSelection);
    document.getElementById("btnConfirmDeleteVoucher")?.addEventListener("click", executePendingVoucherDelete);

    document.getElementById("voucherSelectAllCb")?.addEventListener("change", (e) => {
      const checked = Boolean(e.target.checked);
      getRowCheckboxes().forEach((cb) => {
        const code = String(cb.value || "").trim().toUpperCase();
        if (!code) return;
        if (checked) gSelectedVoucherCodes.add(code);
        else gSelectedVoucherCodes.delete(code);
      });
      syncVoucherSelectionUI();
    });

    document.addEventListener("keydown", (e) => {
      if (e.key !== "Enter") return;
      const modal = document.getElementById("voucherDeleteConfirmModal");
      if (!modal || (!modal.classList.contains("active") && !modal.classList.contains("show"))) return;
      if (!gPendingDeleteCtx || gPendingDeleteCtx.isRisky || gIsDeletingVoucher) return;
      e.preventDefault();
      executePendingVoucherDelete();
    });

    document.getElementById("topupVoucherAmount")?.addEventListener("input", updateTopupPreview);

    document.querySelectorAll("#modalTopupVoucher .btn-topup-preset").forEach((chip) => {
      chip.addEventListener("click", () => {
        const amtInp = document.getElementById("topupVoucherAmount");
        if (amtInp && chip.dataset.amount) {
          amtInp.value = chip.dataset.amount;
          updateTopupPreview();
          amtInp.focus();
        }
      });
    });

    document.getElementById("voucherTopupForm")?.addEventListener("submit", (e) => {
      e.preventDefault();
      submitTopupVoucher();
    });

    document.getElementById("vouchersTableBody")?.addEventListener("click", (e) => {
      const cb = e.target.closest(".voucher-row-cb");
      if (cb) {
        const allCbs = getRowCheckboxes();
        const curIdx = allCbs.indexOf(cb);
        const targetState = Boolean(cb.checked);
        const code = String(cb.value || "").trim().toUpperCase();
        if (e.shiftKey && gLastVoucherCheckIdx >= 0 && curIdx >= 0 && gLastVoucherCheckIdx !== curIdx) {
          const [start, end] = [Math.min(gLastVoucherCheckIdx, curIdx), Math.max(gLastVoucherCheckIdx, curIdx)];
          for (let i = start; i <= end; i++) {
            const c = String(allCbs[i].value || "").trim().toUpperCase();
            if (!c) continue;
            if (targetState) gSelectedVoucherCodes.add(c);
            else gSelectedVoucherCodes.delete(c);
          }
        } else if (code) {
          if (targetState) gSelectedVoucherCodes.add(code);
          else gSelectedVoucherCodes.delete(code);
        }
        gLastVoucherCheckIdx = curIdx;
        syncVoucherSelectionUI();
        return;
      }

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
      } else if (action === "history-voucher") {
        openVoucherHistoryModal(code);
      } else if (action === "topup-voucher") {
        openTopupModal(code);
      } else if (action === "revoke-voucher") {
        revokeVoucher(code, btn);
      } else if (action === "delete-voucher") {
        const cleanCode = code.trim().toUpperCase();
        const vObj = gVouchersByCode.get(cleanCode);
        const rem = vObj
          ? Math.max(0, Math.round(Number(vObj.remaining_amount ?? vObj.amount ?? 0)))
          : Math.max(0, Math.round(Number(btn.dataset.remaining || 0)));
        const st = String(vObj?.status || btn.dataset.status || "ACTIVE").toUpperCase();
        openVoucherDeleteConfirmModal({
          mode: "single",
          code: cleanCode,
          remaining: rem,
          status: st,
        });
      }
    });

    C.registerReloadHandler(loadVouchers);
    loadVouchers();
  }

  C.registerPage("vouchers", init);
})();
