/* ==========================================================================
   DTH ADMIN - Dashboard Module
   ========================================================================== */
(function () {
  "use strict";

  const C = window.AdminCore;
  if (!C) return;

  let gUnmatchedItems = [];
  let gUnmatchedSearchTimer = null;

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

  function extractSuggestedOrderCode(item) {
    if (!item || typeof item !== "object") return "";
    const direct = String(item.matched_order_id || "").trim().toUpperCase();
    if (direct) return direct;
    const desc = String(item.description || "").toUpperCase();
    const match = desc.match(/\b((?:CART|CS|LK|TT|PR|HL)[A-Z0-9]{4,12})\b/);
    return match ? match[1] : "";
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

      const totalRevFormatted = data.total_revenue_formatted || C.formatVND(data.total_revenue);
      const statTotalRevEl = document.getElementById("statTotalRev");
      if (statTotalRevEl) statTotalRevEl.textContent = `Tổng: ${totalRevFormatted}`;
      setText("dashTotalRevenue", totalRevFormatted);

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

      // Sidebar & Topbar badges
      setText("badgeCountCs", String(counts.chungsuc || 0));
      setText("badgeCountHl", String(counts.hotlike || 0));
      setText("badgeCountLk", String(counts.locket || 0));
      setText("badgeCountMxh", String(counts.mxh || 0));
      setText("badgeCountPr", String(counts.premium || 0));
      setText("badgeCountGifts", String(counts.gifts ?? counts.gift ?? 0));

      const pendingCount = Number(statusCounts.PENDING ?? 0);
      const topbarPendingBadge = document.getElementById("topbarPendingBadge");
      const topbarPendingCount = document.getElementById("topbarPendingCount");
      if (topbarPendingCount) topbarPendingCount.textContent = String(pendingCount);
      if (topbarPendingBadge) topbarPendingBadge.classList.toggle("has-pending", pendingCount > 0);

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
        btn.innerHTML = origHtml || '<i class="fa-solid fa-arrows-rotate"></i> Kiểm tra';
      }
    }
  }

  async function checkTangTimQuick() {
    const el = document.getElementById("balTangTim");
    if (!el || el.dataset.loading === "1") return;
    el.dataset.loading = "1";
    const prev = el.textContent;
    el.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i>';
    try {
      const data = await C.adminFetch("/api/admin/tangtim/balance");
      el.textContent = data.balance_formatted || `${data.balance_usd ?? 0}$`;
      C.showToast(`Số dư TangTim: ${el.textContent}`, "success");
    } catch (err) {
      el.textContent = prev || "-";
      if (!err.isAuthRedirect) C.showToast(err.message || "Không thể kiểm tra số dư TangTim.", "error");
    } finally {
      delete el.dataset.loading;
    }
  }

  function getUnmatchedTbody() {
    return document.getElementById("unmatchedTransBody") || document.getElementById("dashUnmatchedBody");
  }

  function renderUnmatchedRows() {
    const tbody = getUnmatchedTbody();
    if (!tbody) return;

    const q = (document.getElementById("unmatchedSearchInput")?.value || "").trim().toLowerCase();
    const filtered = gUnmatchedItems.filter((item) => {
      if (!q) return true;
      const hay = [
        item.trans_id,
        item.amount,
        item.amount_formatted,
        item.description,
        item.matched_order_id,
      ]
        .map((v) => String(v ?? "").toLowerCase())
        .join(" ");
      return hay.includes(q);
    });

    if (filtered.length === 0) {
      C.renderEmptyRow(
        tbody,
        6,
        gUnmatchedItems.length === 0
          ? "Không có giao dịch nào chưa khớp lệnh."
          : "Không có giao dịch nào khớp từ khóa lọc."
      );
      return;
    }

    tbody.innerHTML = filtered
      .map((item) => {
        const isMatched = String(item.status || "").toUpperCase() === "MATCHED";
        const transId = String(item.trans_id || "");
        const amountText = item.amount_formatted || C.formatVND(item.amount || 0);
        const suggestedCode = !isMatched ? extractSuggestedOrderCode(item) : "";

        return `
          <tr data-trans-id="${C.escapeHtml(transId)}">
            <td class="col-nowrap" data-label="Mã GD">
              <button type="button" class="chip-copy-trigger" data-copy-text="${C.escapeHtml(transId)}" data-copy-msg="Đã sao chép mã GD ${C.escapeHtml(transId)}!" title="Sao chép mã giao dịch">
                <span>${C.escapeHtml(transId)}</span>
                <i class="fa-regular fa-copy" style="font-size:0.7rem;opacity:0.7;"></i>
              </button>
            </td>
            <td class="col-nowrap" data-label="Số Tiền"><strong class="text-gold">${C.escapeHtml(amountText)}</strong></td>
            <td data-label="Nội Dung">${C.shortLogPreview(item.description || "-", `Nội dung GD ${transId}`)}</td>
            <td class="col-nowrap" data-label="Thời Gian"><small>${C.escapeHtml(C.formatTimeVN(item.trans_time))}</small></td>
            <td data-label="Mã Đơn Gán">
              ${
                isMatched
                  ? `<span class="admin-status-pill status-completed"><i class="fa-solid fa-circle-check"></i> Đã gán #${C.escapeHtml(item.matched_order_id)}</span>`
                  : `
                    <div style="display:flex;flex-direction:column;gap:5px;min-width:165px;">
                      <input type="text" class="admin-input admin-input-sm match-order-input" id="assign_order_${C.escapeHtml(transId)}" data-trans-id="${C.escapeHtml(transId)}" value="${C.escapeHtml(item.matched_order_id || "")}" placeholder="Nhập mã (VD: CS...)" autocomplete="off">
                      ${
                        suggestedCode && !item.matched_order_id
                          ? `<button type="button" class="copy-mini-btn" data-action="fill-suggested-order" data-trans-id="${C.escapeHtml(transId)}" data-suggested="${C.escapeHtml(suggestedCode)}" style="align-self:flex-start;"><i class="fa-solid fa-wand-magic-sparkles text-blue"></i> Điền #${C.escapeHtml(suggestedCode)}</button>`
                          : ""
                      }
                    </div>
                  `
              }
            </td>
            <td class="col-nowrap" data-label="Thao Tác">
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
  }

  async function loadUnmatchedTransactions() {
    const tbody = getUnmatchedTbody();
    if (!tbody) return;
    C.renderSkeletonRows(tbody, 6, 3);

    try {
      const data = await C.adminFetch("/api/admin/unmatched-transactions");
      gUnmatchedItems = Array.isArray(data.transactions) ? data.transactions : [];
      renderUnmatchedRows();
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
    const orderId = String(input?.value || "").trim().replace(/^#+/, "").toUpperCase();
    if (!orderId) {
      C.showToast("Vui lòng nhập mã đơn hàng cần gán (CS..., HL..., LK..., TT..., PR...)", "warning");
      input?.focus();
      return;
    }
    if (!confirm(`Xác nhận gán giao dịch ${transId} vào đơn #${orderId} và kích hoạt xử lý tự động?`)) return;

    const btn =
      triggerBtn ||
      row?.querySelector(`[data-action="match-transaction"][data-trans-id="${transId}"]`);
    const origHtml = btn ? btn.innerHTML : "";
    if (btn) {
      btn.disabled = true;
      btn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Đang gán...';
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
      if (btn && btn.isConnected) {
        btn.disabled = false;
        btn.innerHTML = origHtml;
      }
    }
  }

  async function refreshUnmatchedWithButton(triggerBtn) {
    const btn =
      triggerBtn ||
      document.getElementById("btnRefreshUnmatchedTrans") ||
      document.getElementById("btnRefreshUnmatched");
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
    document.getElementById("btnRefreshMotherBalance")?.addEventListener("click", refreshMotherBalance);

    const balTtEl = document.getElementById("balTangTim");
    if (balTtEl) {
      balTtEl.style.cursor = "pointer";
      balTtEl.title = "Bấm để kiểm tra số dư TangTim trực tiếp";
      balTtEl.addEventListener("click", checkTangTimQuick);
    }

    ["btnRefreshUnmatchedTrans", "btnRefreshUnmatched"].forEach((id) => {
      const btn = document.getElementById(id);
      if (btn) btn.addEventListener("click", () => refreshUnmatchedWithButton(btn));
    });

    const searchUnmatched = document.getElementById("unmatchedSearchInput");
    if (searchUnmatched) {
      searchUnmatched.addEventListener("input", () => {
        clearTimeout(gUnmatchedSearchTimer);
        gUnmatchedSearchTimer = setTimeout(renderUnmatchedRows, 150);
      });
    }

    const tbody = getUnmatchedTbody();
    if (tbody) {
      tbody.addEventListener("click", (e) => {
        const fillBtn = e.target.closest('[data-action="fill-suggested-order"]');
        if (fillBtn) {
          const tid = fillBtn.getAttribute("data-trans-id");
          const code = fillBtn.getAttribute("data-suggested") || "";
          const inp = document.getElementById(`assign_order_${tid}`);
          if (inp) {
            inp.value = code;
            inp.focus();
          }
          return;
        }

        const btn = e.target.closest('[data-action="match-transaction"]');
        if (!btn || btn.disabled) return;
        const tid = btn.getAttribute("data-trans-id");
        if (tid) matchTransaction(tid, btn);
      });

      tbody.addEventListener("keydown", (e) => {
        if (e.key !== "Enter") return;
        const inp = e.target.closest(".match-order-input");
        if (!inp) return;
        e.preventDefault();
        const tid = inp.getAttribute("data-trans-id");
        if (tid) matchTransaction(tid, null);
      });
    }

    window.addEventListener("admin:data-refresh", refreshAll);
    C.registerReloadHandler(refreshAll);
    refreshAll();
  }

  C.registerPage("dashboard", init);
})();
