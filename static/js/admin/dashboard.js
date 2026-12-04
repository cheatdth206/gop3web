/* ==========================================================================
   DTH ADMIN - Dashboard Module
   ========================================================================== */
(function () {
  "use strict";

  const C = window.AdminCore;
  if (!C) return;

  function setText(ids, value) {
    const list = Array.isArray(ids) ? ids : [ids];
    for (const id of list) {
      const el = document.getElementById(id);
      if (el) el.textContent = value;
    }
  }

  function setVal(ids, value) {
    const list = Array.isArray(ids) ? ids : [ids];
    for (const id of list) {
      const el = document.getElementById(id);
      if (el) el.value = value;
    }
  }

  async function loadStats() {
    try {
      const data = await C.adminFetch("/api/admin/stats");
      const counts = data.counts || {};
      const statusCounts = data.status_counts || {};
      const revByType = data.rev_by_type || {};
      const profit = data.profit_summary || {};
      const todayP = profit.today || {};
      const monthP = profit.month || {};
      const mother = data.mother_balance || {};

      setText(["statTotalRev", "dashTotalRevenue"], data.total_revenue_formatted || C.formatVND(data.total_revenue));
      setText(["statTodayRev", "dashTodayRevenue"], data.today_revenue_formatted || C.formatVND(data.today_revenue));
      setText(["statTotalOrders", "dashTotalOrders"], String(counts.all ?? data.total_orders ?? 0));
      setText(["statPendingOrders", "dashPendingOrders"], String(statusCounts.PENDING ?? 0));

      setText(["statTodayCost", "dashTodayCost"], C.formatVND(todayP.cost || 0));
      setText(["statMonthCost", "dashMonthCost"], C.formatVND(monthP.cost || 0));
      setText(["statMonthRev", "dashMonthRevenue"], C.formatVND(monthP.revenue || 0));

      setText(["statTodayProfit", "dashTodayProfit"], todayP.profit_formatted || C.formatVND(todayP.profit || 0));
      const monthProfitFormatted = monthP.profit_formatted || C.formatVND(monthP.profit || 0);
      const monthEl = document.getElementById("statMonthProfit");
      if (monthEl) monthEl.textContent = `Tháng này: ${monthProfitFormatted}`;
      const dashMonthEl = document.getElementById("dashMonthProfit");
      if (dashMonthEl) dashMonthEl.textContent = monthProfitFormatted;

      // Breakdown by service
      setText("bdCsOrders", `${counts.chungsuc || 0} đơn`);
      setText("bdCsRev", C.formatVND(revByType.chungsuc || 0));
      setText("bdLkOrders", `${counts.locket || 0} đơn`);
      setText("bdLkRev", C.formatVND(revByType.locket || 0));
      setText("bdMxhOrders", `${counts.mxh || 0} đơn`);
      setText("bdMxhRev", C.formatVND(revByType.mxh || 0));
      setText("bdPrOrders", `${counts.premium || 0} đơn`);
      setText("bdPrRev", C.formatVND(revByType.premium || 0));
      setText("bdHlOrders", `${counts.hotlike || 0} đơn`);
      setText("bdHlRev", C.formatVND(revByType.hotlike || 0));

      // Sidebar badges if rendered
      setText("badgeCountCs", String(counts.chungsuc || 0));
      setText("badgeCountHl", String(counts.hotlike || 0));
      setText("badgeCountLk", String(counts.locket || 0));
      setText("badgeCountMxh", String(counts.mxh || 0));
      setText("badgeCountPr", String(counts.premium || 0));
      setText("badgeCountGifts", String(counts.gifts ?? counts.gift ?? 0));

      if (mother.balance !== null && mother.balance !== undefined) {
        setText(["balAutoNhanh", "dashMotherBalance"], `${Number(mother.balance).toLocaleString("vi-VN")} Xu`);
      }
      if (mother.threshold !== undefined) {
        setVal(["dashMotherMinBalance", "motherMinBalanceInput"], mother.threshold);
      }
      if (mother.last_check_time) {
        setText(["dashMotherLastCheck", "balAutoNhanhNote"], `Cập nhật: ${C.formatTimeVN(mother.last_check_time)}`);
      }
    } catch (err) {
      if (!err.isAuthRedirect) C.showToast(err.message || "Không thể tải thống kê.", "error");
    }
  }

  async function refreshMotherBalance() {
    const btn = document.getElementById("btnRefreshMotherBalance");
    const threshEl =
      document.getElementById("dashMotherMinBalance") ||
      document.getElementById("motherMinBalanceInput");
    const origHtml = btn ? btn.innerHTML : "";
    if (btn) {
      btn.disabled = true;
      btn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Đang kiểm tra...';
    }

    try {
      const thresholdRaw = threshEl ? Number(threshEl.value) : NaN;
      const body = Number.isFinite(thresholdRaw) ? { min_mother_balance: thresholdRaw } : {};
      const data = await C.adminFetch("/api/admin/mother-balance/refresh", {
        method: "POST",
        body: JSON.stringify(body),
      });

      if (data.balance !== null && data.balance !== undefined) {
        setText(["balAutoNhanh", "dashMotherBalance"], `${Number(data.balance).toLocaleString("vi-VN")} Xu`);
      }
      setText(["dashMotherLastCheck", "balAutoNhanhNote"], `Cập nhật: ${C.formatTimeVN(Date.now())}`);
      C.showToast(
        data.low_balance
          ? `Cảnh báo: Số dư Web Mẹ (${Number(data.balance).toLocaleString("vi-VN")} Xu) dưới ngưỡng ${Number(data.threshold || 0).toLocaleString("vi-VN")} Xu!`
          : `Số dư Web Mẹ ổn định: ${Number(data.balance || 0).toLocaleString("vi-VN")} Xu`,
        data.low_balance ? "warning" : "success"
      );
    } catch (err) {
      if (!err.isAuthRedirect) C.showToast(err.message || "Không thể làm mới số dư Web Mẹ.", "error");
    } finally {
      if (btn && btn.isConnected) {
        btn.disabled = false;
        btn.innerHTML = origHtml || "Làm mới & Kiểm tra";
      }
    }
  }

  function getUnmatchedTbody() {
    return document.getElementById("unmatchedTransBody") || document.getElementById("dashUnmatchedBody");
  }

  async function loadUnmatchedTransactions() {
    const tbody = getUnmatchedTbody();
    if (!tbody) return;
    C.renderSkeletonRows(tbody, 6, 3);

    try {
      const data = await C.adminFetch("/api/admin/unmatched-transactions");
      const items = Array.isArray(data.transactions) ? data.transactions : [];
      if (items.length === 0) {
        C.renderEmptyRow(tbody, 6, "Không có giao dịch nào chưa khớp lệnh.");
        return;
      }

      tbody.innerHTML = items
        .map((item) => {
          const isMatched = String(item.status || "").toUpperCase() === "MATCHED";
          const transId = String(item.trans_id || "");
          const amountText = item.amount_formatted || C.formatVND(item.amount || 0);
          return `
            <tr data-trans-id="${C.escapeHtml(transId)}">
              <td data-label="Mã GD"><code class="font-mono">${C.escapeHtml(transId)}</code></td>
              <td data-label="Số Tiền"><strong class="text-gold">${C.escapeHtml(amountText)}</strong></td>
              <td data-label="Nội Dung">${C.shortLogPreview(item.description || "-", `Nội dung GD ${transId}`)}</td>
              <td data-label="Thời Gian"><small>${C.escapeHtml(C.formatTimeVN(item.trans_time))}</small></td>
              <td data-label="Mã Đơn Gán">
                ${
                  isMatched
                    ? `<span class="admin-status-pill status-completed">Đã gán #${C.escapeHtml(item.matched_order_id)}</span>`
                    : `<input type="text" class="admin-input match-order-input" id="assign_order_${C.escapeHtml(transId)}" placeholder="#CS... hoặc #LK..." style="padding:6px 10px;font-size:0.82rem;width:100%;">`
                }
              </td>
              <td data-label="Thao Tác">
                ${
                  isMatched
                    ? '<span class="text-dim">—</span>'
                    : `<button type="button" class="btn-sm btn-accept" data-action="match-transaction" data-trans-id="${C.escapeHtml(transId)}"><i class="fa-solid fa-link"></i> Gán Đơn</button>`
                }
              </td>
            </tr>
          `;
        })
        .join("");
    } catch (err) {
      if (!err.isAuthRedirect) {
        C.renderEmptyRow(tbody, 6, err.message || "Không thể tải danh sách giao dịch chưa khớp.");
      }
    }
  }

  async function matchTransaction(transId, triggerBtn) {
    const row = triggerBtn?.closest("tr");
    const input =
      (row && row.querySelector(".match-order-input")) ||
      document.getElementById(`assign_order_${transId}`);
    const orderId = String(input?.value || "").trim().toUpperCase();
    if (!orderId) {
      C.showToast("Vui lòng nhập mã đơn hàng cần gán (#CS..., #LK..., #MXH...)", "warning");
      input?.focus();
      return;
    }
    if (!confirm(`Xác nhận gán giao dịch ${transId} vào đơn #${orderId} và kích hoạt xử lý?`)) return;

    const origHtml = triggerBtn ? triggerBtn.innerHTML : "";
    if (triggerBtn) {
      triggerBtn.disabled = true;
      triggerBtn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Đang gán...';
    }

    try {
      const data = await C.adminFetch("/api/admin/match-transaction", {
        method: "POST",
        body: JSON.stringify({ trans_id: transId, order_id: orderId }),
      });
      C.showToast(data.msg || `Đã gán giao dịch ${transId} vào đơn #${orderId}!`, "success");
      await Promise.all([loadUnmatchedTransactions(), loadStats()]);
    } catch (err) {
      if (!err.isAuthRedirect) C.showToast(err.message || "Gán giao dịch thất bại.", "error");
    } finally {
      if (triggerBtn && triggerBtn.isConnected) {
        triggerBtn.disabled = false;
        triggerBtn.innerHTML = origHtml;
      }
    }
  }

  async function refreshUnmatchedWithButton(triggerBtn) {
    const btn = triggerBtn || document.getElementById("btnRefreshUnmatchedTrans") || document.getElementById("btnRefreshUnmatched");
    const origHtml = btn ? btn.innerHTML : "";
    if (btn) {
      btn.disabled = true;
      btn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Đang tải...';
    }
    try {
      await loadUnmatchedTransactions();
    } finally {
      if (btn && btn.isConnected) {
        btn.disabled = false;
        btn.innerHTML = origHtml;
      }
    }
  }

  function refreshAll() {
    return Promise.all([loadStats(), loadUnmatchedTransactions()]);
  }

  function init() {
    const btnMother = document.getElementById("btnRefreshMotherBalance");
    if (btnMother) btnMother.addEventListener("click", refreshMotherBalance);

    ["btnRefreshUnmatchedTrans", "btnRefreshUnmatched"].forEach((id) => {
      const btn = document.getElementById(id);
      if (btn) btn.addEventListener("click", () => refreshUnmatchedWithButton(btn));
    });

    const tbody = getUnmatchedTbody();
    if (tbody) {
      tbody.addEventListener("click", (e) => {
        const btn = e.target.closest('[data-action="match-transaction"]');
        if (!btn || btn.disabled) return;
        const tid = btn.getAttribute("data-trans-id");
        if (tid) matchTransaction(tid, btn);
      });
    }

    window.addEventListener("admin:data-refresh", refreshAll);
    C.registerReloadHandler(refreshAll);
    refreshAll();
  }

  C.registerPage("dashboard", init);
})();
