/* ==========================================================================
   DTH ADMIN CORE - Shared Fetch, Modals, Toasts, Order Actions & Navigation
   ========================================================================== */
(function (global) {
  "use strict";

  const PAGE_REGISTRY = {};
  const IN_FLIGHT_APPROVES = new Set();
  const IN_FLIGHT_DELETES = new Set();
  const selectedOrders = new Set();
  let ordersReloadCallback = null;
  let isBulkActionRunning = false;
  let gRedirecting = false;
  let gReloadHandler = null;
  let gToastSeq = 0;

  function escapeHtml(value) {
    return String(value ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function formatVND(amount) {
    const num = Number(amount || 0);
    if (!Number.isFinite(num)) return "0đ";
    return `${Math.round(num).toLocaleString("vi-VN")}đ`;
  }

  function formatTimeVN(value) {
    if (value === null || value === undefined || value === "") return "-";
    if (typeof value === "number" && Number.isFinite(value)) {
      const ms = value < 1e12 ? value * 1000 : value;
      return new Date(ms).toLocaleString("vi-VN", {
        timeZone: "Asia/Ho_Chi_Minh",
        hour12: false,
      });
    }
    const raw = String(value).trim();
    if (!raw) return "-";
    if (/^\d+(\.\d+)?$/.test(raw)) {
      const n = Number(raw);
      const ms = n < 1e12 ? n * 1000 : n;
      return new Date(ms).toLocaleString("vi-VN", {
        timeZone: "Asia/Ho_Chi_Minh",
        hour12: false,
      });
    }
    const parsed = Date.parse(raw);
    if (!Number.isNaN(parsed) && /[-T:]/.test(raw) && !/^\d{2}:\d{2}\s+\d{2}\/\d{2}/.test(raw)) {
      return new Date(parsed).toLocaleString("vi-VN", {
        timeZone: "Asia/Ho_Chi_Minh",
        hour12: false,
      });
    }
    return raw;
  }

  function ensureToastContainer() {
    let container = document.getElementById("adminToastContainer");
    if (!container) {
      container = document.createElement("div");
      container.id = "adminToastContainer";
      container.style.cssText =
        "position:fixed;bottom:20px;right:20px;z-index:99999;display:flex;flex-direction:column;gap:8px;max-width:380px;pointer-events:none;";
      document.body.appendChild(container);
    }
    return container;
  }

  function showToast(msg, type = "info") {
    const container = ensureToastContainer();
    const toast = document.createElement("div");
    const kind = ["success", "error", "warning", "info"].includes(type) ? type : "info";
    toast.className = `admin-toast admin-toast-${kind}`;
    toast.style.pointerEvents = "auto";
    toast.setAttribute("role", "status");
    toast.dataset.toastId = String(++gToastSeq);

    let icon = '<i class="fa-solid fa-circle-info" style="color:#60a5fa;"></i>';
    if (kind === "success") icon = '<i class="fa-solid fa-circle-check" style="color:#10b981;"></i>';
    else if (kind === "error") icon = '<i class="fa-solid fa-circle-xmark" style="color:#ef4444;"></i>';
    else if (kind === "warning") icon = '<i class="fa-solid fa-triangle-exclamation" style="color:#f59e0b;"></i>';

    toast.innerHTML = `${icon}<span style="flex:1;line-height:1.4;">${escapeHtml(msg)}</span>`;
    container.appendChild(toast);

    setTimeout(() => {
      toast.style.transition = "opacity 0.25s ease, transform 0.25s ease";
      toast.style.opacity = "0";
      toast.style.transform = "translateX(24px)";
      setTimeout(() => toast.remove(), 260);
    }, 3000);
  }

  async function copyText(text, msg = "Đã sao chép!") {
    const val = String(text ?? "");
    if (!val) {
      showToast("Không có nội dung để sao chép.", "warning");
      return false;
    }
    try {
      if (navigator.clipboard && typeof navigator.clipboard.writeText === "function") {
        await navigator.clipboard.writeText(val);
      } else {
        throw new Error("Clipboard API unavailable");
      }
      showToast(msg, "success");
      return true;
    } catch (_) {
      try {
        const ta = document.createElement("textarea");
        ta.value = val;
        ta.style.cssText = "position:fixed;top:-9999px;left:-9999px;opacity:0;";
        document.body.appendChild(ta);
        ta.select();
        document.execCommand("copy");
        ta.remove();
        showToast(msg, "success");
        return true;
      } catch (err) {
        showToast("Không thể sao chép: " + (err.message || "Lỗi trình duyệt"), "error");
        return false;
      }
    }
  }

  async function adminFetch(url, options = {}) {
    const timeoutMs = Number(options.timeoutMs) > 0 ? Number(options.timeoutMs) : 12000;
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), timeoutMs);

    const fetchOpts = { ...options };
    delete fetchOpts.timeoutMs;
    fetchOpts.credentials = "same-origin";

    const headers = new Headers(options.headers || {});
    if (typeof fetchOpts.body === "string" && !headers.has("Content-Type")) {
      headers.set("Content-Type", "application/json");
    }
    fetchOpts.headers = headers;

    if (options.signal) {
      options.signal.addEventListener("abort", () => controller.abort(), { once: true });
    }
    fetchOpts.signal = controller.signal;

    let res;
    try {
      res = await fetch(url, fetchOpts);
    } catch (err) {
      clearTimeout(timer);
      if (err && err.name === "AbortError") {
        throw new Error(`Hết thời gian chờ phản hồi (${Math.round(timeoutMs / 1000)}s) khi gọi ${url}.`);
      }
      throw new Error(`Lỗi kết nối mạng: ${err?.message || "Không thể kết nối máy chủ"}`);
    }
    clearTimeout(timer);

    const rawText = await res.text();
    let data = null;
    let jsonParseErr = null;
    if (rawText && rawText.trim()) {
      try {
        data = JSON.parse(rawText);
      } catch (err) {
        jsonParseErr = err;
      }
    } else {
      data = {};
    }

    if (res.status === 401 || (data && data.need_login)) {
      if (!gRedirecting) {
        gRedirecting = true;
        showToast("Phiên đăng nhập Admin đã hết hạn. Đang chuyển về trang đăng nhập...", "warning");
        setTimeout(() => {
          window.location.href = "/admin/login";
        }, 250);
      }
      const authErr = new Error((data && (data.error || data.msg)) || "Phiên đăng nhập đã hết hạn (401).");
      authErr.status = 401;
      authErr.isAuthRedirect = true;
      throw authErr;
    }

    if (jsonParseErr) {
      const stripped = rawText.replace(/<[^>]+>/g, " ").replace(/\s+/g, " ").trim().slice(0, 220);
      const parseErr = new Error(
        `HTTP ${res.status}: ${stripped || jsonParseErr.message}`
      );
      parseErr.status = res.status;
      parseErr.rawText = rawText;
      throw parseErr;
    }

    if (!data || typeof data !== "object") {
      const typeErr = new Error(`HTTP ${res.status}: Phản hồi JSON rỗng hoặc sai cấu trúc (${typeof data}).`);
      typeErr.status = res.status;
      throw typeErr;
    }

    if (!res.ok || data.ok === false || data.success === false) {
      const serverMsg =
        data.error ||
        data.msg ||
        data.message ||
        `HTTP ${res.status} ${res.statusText || ""}`.trim();
      const apiErr = new Error(serverMsg);
      apiErr.status = res.status;
      apiErr.data = data;
      throw apiErr;
    }

    return data;
  }

  function resolveEl(target) {
    if (!target) return null;
    return typeof target === "string" ? document.getElementById(target) : target;
  }

  function renderSkeletonRows(tbody, cols = 6, rows = 4) {
    const el = resolveEl(tbody);
    if (!el) return;
    const count = Math.max(1, Number(rows) || 4);
    const colCount = Math.max(1, Number(cols) || 6);
    const html = Array.from({ length: count })
      .map(() => {
        const tds = Array.from({ length: colCount })
          .map(
            () =>
              `<td><span class="admin-skeleton-bar" style="display:block;height:14px;width:100%;border-radius:6px;background:rgba(148,163,184,0.16);"></span></td>`
          )
          .join("");
        return `<tr class="admin-skeleton-row">${tds}</tr>`;
      })
      .join("");
    el.innerHTML = html;
  }

  function renderEmptyRow(tbody, cols = 6, msg = "Không có dữ liệu phù hợp.") {
    const el = resolveEl(tbody);
    if (!el) return;
    el.innerHTML = `<tr class="admin-empty-row"><td colspan="${Math.max(1, Number(cols) || 6)}" class="text-center" style="padding:24px;color:var(--admin-muted);">${escapeHtml(msg)}</td></tr>`;
  }

  function openModal(id) {
    const modal = resolveEl(id);
    if (!modal) return;
    modal.style.setProperty("display", "flex", "important");
    modal.classList.add("active", "show");
  }

  function closeModal(id) {
    const modal = resolveEl(id);
    if (!modal) return;
    modal.style.setProperty("display", "none", "important");
    modal.classList.remove("active", "show");
  }

  function ensureLogModal() {
    let modal = document.getElementById("logModal");
    if (modal) return modal;

    modal = document.createElement("div");
    modal.id = "logModal";
    modal.className = "modal-backdrop";
    modal.style.cssText =
      "display:none;position:fixed;inset:0;z-index:9990;background:rgba(2,6,23,0.75);backdrop-filter:blur(4px);align-items:center;justify-content:center;padding:16px;";
    modal.innerHTML = `
      <div class="modal-card" style="width:100%;max-width:680px;background:#0f172a;border:1px solid rgba(148,163,184,0.22);border-radius:16px;padding:20px;box-shadow:0 24px 48px rgba(0,0,0,0.55);color:#f8fafc;">
        <div style="display:flex;align-items:center;justify-content:space-between;gap:12px;margin-bottom:14px;border-bottom:1px solid rgba(255,255,255,0.08);padding-bottom:10px;">
          <h3 id="logModalTitle" style="margin:0;font-size:1rem;font-weight:700;color:#38bdf8;">Chi tiết log</h3>
          <button type="button" class="btn-sm btn-delete" data-close-modal="logModal" aria-label="Đóng">
            <i class="fa-solid fa-xmark"></i> Đóng
          </button>
        </div>
        <pre id="logModalBody" style="margin:0;max-height:60vh;overflow:auto;background:rgba(2,6,23,0.8);border:1px solid rgba(255,255,255,0.08);border-radius:10px;padding:14px;font-size:0.82rem;line-height:1.5;color:#e2e8f0;white-space:pre-wrap;word-break:break-word;"></pre>
      </div>
    `;
    document.body.appendChild(modal);
    return modal;
  }

  function openLogModal(title, logText) {
    const modal = ensureLogModal();
    const titleEl =
      modal.querySelector("#logModalTitle") ||
      modal.querySelector(".modal-title") ||
      modal.querySelector("h3");
    const bodyEl =
      modal.querySelector("#logModalBody") ||
      modal.querySelector("#logModalContent") ||
      modal.querySelector("pre");

    if (titleEl) titleEl.textContent = title || "Chi tiết log";
    if (bodyEl) bodyEl.textContent = logText || "(Không có nội dung log)";
    openModal(modal);
  }

  function statusBadgeHtml(status) {
    const st = String(status || "PENDING").trim().toUpperCase();
    let cls = "status-pending";
    if (st === "COMPLETED" || st === "DONE" || st === "ACTIVE") cls = "status-completed";
    else if (st === "PROCESSING" || st === "PAID" || st === "USED") cls = "status-processing";
    else if (["FAILED", "ERROR", "CANCELLED", "EXPIRED", "REVOKED"].includes(st)) cls = "status-failed";
    return `<span class="admin-status-pill ${cls}">${escapeHtml(st)}</span>`;
  }

  function shortLogPreview(rawLog, title = "Chi tiết log") {
    const text = String(rawLog ?? "").trim();
    if (!text || text === "-") {
      return '<span class="text-dim">-</span>';
    }
    const singleLine = text.replace(/\s+/g, " ").trim();
    const preview = singleLine.length > 44 ? `${singleLine.slice(0, 44)}...` : singleLine;
    return `
      <div class="log-preview-row" style="display:flex;align-items:center;gap:6px;max-width:240px;">
        <span class="log-preview-text" style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap;flex:1;min-width:0;" title="${escapeHtml(singleLine)}">${escapeHtml(preview)}</span>
        <button type="button" class="btn-sm btn-push" data-action="view-log" data-log-title="${escapeHtml(title)}" data-log-text="${escapeHtml(text)}" style="flex-shrink:0;">Xem log</button>
      </div>
    `;
  }

  function emitRefresh(source, detail = {}) {
    window.dispatchEvent(new CustomEvent("admin:data-refresh", { detail: { source, ...detail } }));
  }

  async function triggerBankScan(triggerBtn = null) {
    const buttons = [
      triggerBtn,
      document.getElementById("btnQuickScanBank"),
      document.getElementById("btnTopScanBank"),
    ].filter((b, idx, arr) => b && arr.indexOf(b) === idx);

    const originals = buttons.map((b) => ({ el: b, html: b.innerHTML, disabled: b.disabled }));
    buttons.forEach((b) => {
      b.disabled = true;
      b.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Đang quét...';
    });

    try {
      const data = await adminFetch("/api/admin/check-bank", { method: "POST" });
      if (Array.isArray(data.matched) && data.matched.length > 0) {
        showToast(`Khớp thành công ${data.matched.length} đơn: ${data.matched.join(", ")}`, "success");
      } else {
        showToast(data.msg || "Đã quét ngân hàng. Chưa có giao dịch mới khớp.", "info");
      }
      emitRefresh("bank-scan", { data });
      return data;
    } catch (err) {
      if (!err.isAuthRedirect) showToast(err.message || "Lỗi quét ngân hàng.", "error");
      return null;
    } finally {
      originals.forEach(({ el, html, disabled }) => {
        if (el && el.isConnected) {
          el.disabled = disabled;
          el.innerHTML = html;
        }
      });
    }
  }

  async function approveOrder(orderCode, triggerBtn = null) {
    const cleanCode = String(orderCode || "").trim().toUpperCase();
    if (!cleanCode) return false;
    if (IN_FLIGHT_APPROVES.has(cleanCode)) return false;

    if (!confirm(`Xác nhận DUYỆT đơn hàng #${cleanCode} và tự động đẩy qua đối tác xử lý?`)) {
      return false;
    }

    const btn =
      triggerBtn ||
      document.querySelector(`[data-action="approve-order"][data-order-code="${cleanCode}"]`);
    const origHtml = btn ? btn.innerHTML : "";
    IN_FLIGHT_APPROVES.add(cleanCode);
    if (btn) {
      btn.disabled = true;
      btn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Đang duyệt...';
    }

    try {
      const data = await adminFetch("/api/admin/order/accept", {
        method: "POST",
        body: JSON.stringify({ order_id: cleanCode, order_code: cleanCode }),
      });
      showToast(
        data.msg || `Đã duyệt đơn #${cleanCode}.`,
        data.partner_warning ? "warning" : "success"
      );
      emitRefresh("approve-order", { orderCode: cleanCode, data });
      return true;
    } catch (err) {
      if (!err.isAuthRedirect) showToast(err.message || `Không thể duyệt đơn #${cleanCode}.`, "error");
      return false;
    } finally {
      IN_FLIGHT_APPROVES.delete(cleanCode);
      if (btn && btn.isConnected) {
        btn.disabled = false;
        btn.innerHTML = origHtml || '<i class="fa-solid fa-check"></i> Duyệt';
      }
    }
  }

  async function deleteOrder(orderCode, triggerBtn = null) {
    const cleanCode = String(orderCode || "").trim().toUpperCase();
    if (!cleanCode) return false;
    if (IN_FLIGHT_DELETES.has(cleanCode)) return false;

    if (
      !confirm(
        `Bạn có chắc chắn muốn XÓA VĨNH VIỄN đơn hàng #${cleanCode}?\nHành động này không thể hoàn tác.`
      )
    ) {
      return false;
    }

    const btn =
      triggerBtn ||
      document.querySelector(`[data-action="delete-order"][data-order-code="${cleanCode}"]`);
    const origHtml = btn ? btn.innerHTML : "";
    IN_FLIGHT_DELETES.add(cleanCode);
    if (btn) {
      btn.disabled = true;
      btn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i>';
    }

    try {
      const data = await adminFetch("/api/admin/order/delete", {
        method: "POST",
        body: JSON.stringify({ order_id: cleanCode }),
      });
      const row =
        document.querySelector(`tr[data-order-id="${cleanCode}"]`) ||
        document.querySelector(`tr[data-order-id="${orderCode}"]`);
      if (row) row.remove();
      if (selectedOrders.delete(cleanCode) || selectedOrders.delete(orderCode)) {
        syncBulkBar();
      }
      showToast(data.msg || `Đã xóa vĩnh viễn đơn #${cleanCode}.`, "success");
      emitRefresh("delete-order", { orderCode: cleanCode, data });
      return true;
    } catch (err) {
      if (!err.isAuthRedirect) showToast(err.message || `Không thể xóa đơn #${cleanCode}.`, "error");
      return false;
    } finally {
      IN_FLIGHT_DELETES.delete(cleanCode);
      if (btn && btn.isConnected) {
        btn.disabled = false;
        btn.innerHTML = origHtml || '<i class="fa-solid fa-trash"></i> Xóa';
      }
    }
  }

  async function pushOrder(orderCode, triggerBtn = null) {
    const cleanCode = String(orderCode || "").trim().toUpperCase();
    if (!cleanCode) return false;
    const origHtml = triggerBtn ? triggerBtn.innerHTML : "";
    if (triggerBtn) {
      triggerBtn.disabled = true;
      triggerBtn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Đang đẩy...';
    }
    try {
      const data = await adminFetch("/api/admin/order/push", {
        method: "POST",
        body: JSON.stringify({ order_id: cleanCode }),
      });
      showToast(data.msg || `Đã đẩy đơn #${cleanCode} thành công!`, "success");
      emitRefresh("push-order", { orderCode: cleanCode, data });
      return true;
    } catch (err) {
      if (!err.isAuthRedirect) showToast(err.message || `Lỗi đẩy đơn #${cleanCode}.`, "error");
      return false;
    } finally {
      if (triggerBtn && triggerBtn.isConnected) {
        triggerBtn.disabled = false;
        triggerBtn.innerHTML = origHtml;
      }
    }
  }

  async function markOrderComplete(orderCode, triggerBtn = null) {
    const cleanCode = String(orderCode || "").trim().toUpperCase();
    if (!cleanCode) return false;
    const origHtml = triggerBtn ? triggerBtn.innerHTML : "";
    if (triggerBtn) {
      triggerBtn.disabled = true;
      triggerBtn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i>';
    }
    try {
      const data = await adminFetch("/api/admin/order/update-status", {
        method: "POST",
        body: JSON.stringify({ order_id: cleanCode, status: "COMPLETED" }),
      });
      showToast(data.msg || `Đã đánh dấu hoàn thành đơn #${cleanCode}.`, "success");
      emitRefresh("complete-order", { orderCode: cleanCode, data });
      return true;
    } catch (err) {
      if (!err.isAuthRedirect) showToast(err.message || `Lỗi cập nhật đơn #${cleanCode}.`, "error");
      return false;
    } finally {
      if (triggerBtn && triggerBtn.isConnected) {
        triggerBtn.disabled = false;
        triggerBtn.innerHTML = origHtml;
      }
    }
  }

  async function editOrderTarget(orderCode, currentVal = "", type = "code") {
    const cleanCode = String(orderCode || "").trim().toUpperCase();
    if (!cleanCode) return false;
    const label = type === "code" ? "mã mời Liên Quân" : "link / target đơn hàng";
    const nextVal = prompt(`Sửa ${label} cho đơn #${cleanCode}:`, currentVal || "");
    if (nextVal === null) return false;
    const trimmed = nextVal.trim();
    if (!trimmed) {
      showToast(`Vui lòng nhập ${label} mới!`, "warning");
      return false;
    }
    try {
      const data = await adminFetch("/api/order/update-target", {
        method: "POST",
        body: JSON.stringify({ order_id: cleanCode, new_target: trimmed }),
      });
      showToast(data.msg || `Đã cập nhật ${label} cho #${cleanCode}.`, "success");
      emitRefresh("edit-target", { orderCode: cleanCode, data });
      return true;
    } catch (err) {
      if (!err.isAuthRedirect) showToast(err.message || "Cập nhật thất bại.", "error");
      return false;
    }
  }

  function registerOrdersReloader(fn) {
    ordersReloadCallback = typeof fn === "function" ? fn : null;
  }

  function getRowCheckboxes() {
    return Array.from(document.querySelectorAll(".order-select-cb, .order-checkbox"));
  }

  function getCheckboxOrderCode(cb) {
    if (!cb) return "";
    return String(cb.getAttribute("data-order-code") || cb.value || "").trim();
  }

  function syncBulkBar() {
    const countEl = document.getElementById("bulkSelectedCount");
    if (countEl) countEl.textContent = String(selectedOrders.size);
    const bar = document.getElementById("bulkOrderBar");
    if (bar) bar.hidden = selectedOrders.size === 0;
  }

  function clearBulkSelection() {
    selectedOrders.clear();
    const selectAll = document.getElementById("selectAllOrders");
    if (selectAll) selectAll.checked = false;
    getRowCheckboxes().forEach((cb) => {
      cb.checked = false;
    });
    syncBulkBar();
  }

  async function refreshSidebarCounts() {
    try {
      const data = await adminFetch(`/api/admin/stats?t=${Date.now()}`);
      const c = (data && data.counts) || {};
      const setB = (id, val) => {
        const el = document.getElementById(id);
        if (el && val !== undefined && val !== null) el.textContent = String(val);
      };
      setB("badgeCountCs", c.chungsuc ?? 0);
      setB("badgeCountHl", c.hotlike ?? 0);
      setB("badgeCountLk", c.locket ?? 0);
      setB("badgeCountMxh", c.mxh ?? 0);
      setB("badgeCountPr", c.premium ?? 0);
      setB("badgeCountGifts", c.gifts ?? c.gift ?? 0);
    } catch (_) {
      // Ignore silent sidebar refresh errors
    }
  }

  async function runBulkOrderAction(action) {
    const act = String(action || "").trim().toLowerCase();
    if (act !== "push" && act !== "delete") return false;
    if (isBulkActionRunning) return false;

    const orderIds = Array.from(selectedOrders).filter(Boolean);
    if (orderIds.length === 0) {
      showToast("Vui lòng chọn ít nhất 1 đơn hàng.", "warning");
      syncBulkBar();
      return false;
    }

    const confirmMsg =
      act === "delete"
        ? `Bạn có chắc chắn muốn XÓA VĨNH VIỄN ${orderIds.length} đơn hàng đã chọn?\nHành động này không thể hoàn tác.`
        : `Xác nhận ĐẨY HÀNG LOẠT ${orderIds.length} đơn hàng đã chọn qua đối tác xử lý?`;
    if (!confirm(confirmMsg)) {
      return false;
    }

    const bar = document.getElementById("bulkOrderBar");
    const barButtons = bar ? Array.from(bar.querySelectorAll("button")) : [];
    isBulkActionRunning = true;
    barButtons.forEach((btn) => {
      btn.disabled = true;
    });

    try {
      const endpoint = act === "delete" ? "/api/admin/orders/bulk-delete" : "/api/admin/orders/bulk";
      const bodyPayload =
        act === "delete"
          ? { order_codes: orderIds, order_ids: orderIds }
          : { action: act, order_codes: orderIds };
      const data = await adminFetch(endpoint, {
        method: "POST",
        body: JSON.stringify(bodyPayload),
      });

      const failedList = Array.isArray(data.failed) ? data.failed : [];
      const failCount =
        typeof data.failed_count === "number" ? data.failed_count : failedList.length;
      const okCount =
        typeof data.success_count === "number"
          ? data.success_count
          : Array.isArray(data.succeeded)
          ? data.succeeded.length
          : typeof data.deleted_count === "number"
          ? data.deleted_count
          : typeof data.pushed_count === "number"
          ? data.pushed_count
          : typeof data.count === "number"
          ? data.count
          : Math.max(0, orderIds.length - failCount);

      const failedItems = failedList
        .map((item) => {
          if (typeof item === "string") return item;
          if (item && typeof item === "object") {
            const id = item.order_id || item.id || item.code || "";
            const reason = item.error || item.msg || item.reason || "";
            return id ? (reason ? `${id} (${reason})` : id) : reason;
          }
          return "";
        })
        .filter(Boolean);

      const actionLabel = act === "delete" ? "xóa" : "đẩy";
      const totalFailed = failCount || failedItems.length;
      let toastMsg = `Đã ${actionLabel} thành công ${okCount} đơn, lỗi ${totalFailed} đơn.`;
      if (failedItems.length > 0) {
        const preview =
          failedItems.length > 5
            ? `${failedItems.slice(0, 5).join(", ")} (+${failedItems.length - 5} đơn khác)`
            : failedItems.join(", ");
        toastMsg = `Đã ${actionLabel} thành công ${okCount} đơn, lỗi ${totalFailed} đơn: ${preview}`;
      }
      showToast(toastMsg, totalFailed > 0 ? "warning" : "success");

      clearBulkSelection();
      refreshSidebarCounts();
      if (typeof ordersReloadCallback === "function") {
        await ordersReloadCallback();
      } else {
        emitRefresh(`bulk-${act}`, { orderIds, data });
      }
      return true;
    } catch (err) {
      if (!err.isAuthRedirect) {
        showToast(err.message || "Lỗi xử lý hàng loạt đơn hàng.", "error");
      }
      return false;
    } finally {
      isBulkActionRunning = false;
      barButtons.forEach((btn) => {
        if (btn && btn.isConnected) btn.disabled = false;
      });
    }
  }

  function bindStatusFilterSync({ selectEl, pillContainer, onChange }) {
    const sel = resolveEl(selectEl);
    const pillsRoot = resolveEl(pillContainer);
    const pills = pillsRoot
      ? Array.from(pillsRoot.querySelectorAll("[data-status]"))
      : [];

    const setActivePill = (val) => {
      const norm = String(val || "ALL").toUpperCase();
      pills.forEach((btn) => {
        const bVal = String(btn.dataset.status || "ALL").toUpperCase();
        btn.classList.toggle("active", bVal === norm);
      });
    };

    if (sel && sel.dataset.boundSync !== "1") {
      sel.dataset.boundSync = "1";
      sel.addEventListener("change", () => {
        setActivePill(sel.value);
        if (typeof onChange === "function") onChange(sel.value);
      });
    }

    pills.forEach((btn) => {
      if (btn.dataset.boundSync === "1") return;
      btn.dataset.boundSync = "1";
      btn.addEventListener("click", () => {
        const nextStatus = btn.dataset.status || "ALL";
        if (sel) sel.value = nextStatus;
        setActivePill(nextStatus);
        if (typeof onChange === "function") onChange(nextStatus);
      });
    });

    if (sel) setActivePill(sel.value);
  }

  function initSidebarDrawer() {
    const sidebar = document.getElementById("adminSidebar");
    const backdrop = document.getElementById("sidebarBackdrop");
    const btnToggle = document.getElementById("btnSidebarToggle");
    const btnBottomMenu = document.getElementById("btnBottomNavMenu");
    const btnClose = document.getElementById("btnSidebarClose");

    const openDrawer = () => {
      if (sidebar) sidebar.classList.add("open", "active");
      if (backdrop) {
        backdrop.classList.add("open", "active", "show");
        backdrop.style.display = "block";
      }
      document.body.style.overflow = "hidden";
    };

    const closeDrawer = () => {
      if (sidebar) sidebar.classList.remove("open", "active");
      if (backdrop) {
        backdrop.classList.remove("open", "active", "show");
        backdrop.style.display = "";
      }
      document.body.style.overflow = "";
    };

    if (btnToggle) btnToggle.addEventListener("click", openDrawer);
    if (btnBottomMenu) btnBottomMenu.addEventListener("click", openDrawer);
    if (btnClose) btnClose.addEventListener("click", closeDrawer);
    if (backdrop) backdrop.addEventListener("click", closeDrawer);

    if (sidebar) {
      sidebar.querySelectorAll("a.sidebar-tab, button.sidebar-tab").forEach((item) => {
        item.addEventListener("click", () => {
          if (window.innerWidth < 1024) closeDrawer();
        });
      });
    }

    document.addEventListener("keydown", (e) => {
      if (e.key !== "Escape") return;
      closeDrawer();
      document.querySelectorAll(".modal-backdrop.active, .modal-backdrop.show, #logModal.active").forEach((m) => {
        closeModal(m);
      });
    });
  }

  function initGlobalButtons() {
    const btnLogout = document.getElementById("btnAdminLogout");
    if (btnLogout && btnLogout.dataset.bound !== "1") {
      btnLogout.dataset.bound = "1";
      btnLogout.addEventListener("click", async () => {
        btnLogout.disabled = true;
        try {
          await adminFetch("/api/admin/logout", { method: "POST" });
        } catch (_) {
          // Proceed to login redirect regardless
        } finally {
          window.location.href = "/admin/login";
        }
      });
    }

    ["btnQuickScanBank", "btnTopScanBank"].forEach((id) => {
      const btn = document.getElementById(id);
      if (btn && btn.dataset.bound !== "1") {
        btn.dataset.bound = "1";
        btn.addEventListener("click", () => triggerBankScan(btn));
      }
    });

    const btnReload = document.getElementById("btnReloadPage");
    if (btnReload && btnReload.dataset.bound !== "1") {
      btnReload.dataset.bound = "1";
      btnReload.addEventListener("click", () => {
        if (typeof gReloadHandler === "function") {
          gReloadHandler();
        } else {
          window.location.reload();
        }
      });
    }

    const btnBulkPush = document.getElementById("btnBulkPush");
    if (btnBulkPush && btnBulkPush.dataset.bound !== "1") {
      btnBulkPush.dataset.bound = "1";
      btnBulkPush.addEventListener("click", () => runBulkOrderAction("push"));
    }

    const btnBulkDelete = document.getElementById("btnBulkDelete");
    if (btnBulkDelete && btnBulkDelete.dataset.bound !== "1") {
      btnBulkDelete.dataset.bound = "1";
      btnBulkDelete.addEventListener("click", () => runBulkOrderAction("delete"));
    }

    const btnBulkClear = document.getElementById("btnBulkClear");
    if (btnBulkClear && btnBulkClear.dataset.bound !== "1") {
      btnBulkClear.dataset.bound = "1";
      btnBulkClear.addEventListener("click", () => clearBulkSelection());
    }
  }

  function initDelegatedEvents() {
    document.addEventListener("click", (e) => {
      const closeBtn = e.target.closest("[data-close-modal]");
      if (closeBtn) {
        e.preventDefault();
        closeModal(closeBtn.getAttribute("data-close-modal"));
        return;
      }

      if (e.target.classList && e.target.classList.contains("modal-backdrop")) {
        closeModal(e.target);
        return;
      }

      const logBtn = e.target.closest('[data-action="view-log"]');
      if (logBtn) {
        e.preventDefault();
        openLogModal(
          logBtn.getAttribute("data-log-title") || "Chi tiết log",
          logBtn.getAttribute("data-log-text") || ""
        );
        return;
      }

      const copyBtn = e.target.closest("[data-copy-text]");
      if (copyBtn) {
        e.preventDefault();
        copyText(
          copyBtn.getAttribute("data-copy-text") || "",
          copyBtn.getAttribute("data-copy-msg") || "Đã sao chép!"
        );
        return;
      }

      const approveBtn = e.target.closest('[data-action="approve-order"]');
      if (approveBtn) {
        e.preventDefault();
        const code = approveBtn.getAttribute("data-order-code");
        if (code && !approveBtn.disabled) approveOrder(code, approveBtn);
        return;
      }

      const deleteBtn = e.target.closest('[data-action="delete-order"]');
      if (deleteBtn) {
        e.preventDefault();
        const code = deleteBtn.getAttribute("data-order-code");
        if (code && !deleteBtn.disabled) deleteOrder(code, deleteBtn);
        return;
      }

      const pushBtn = e.target.closest('[data-action="push-order"]');
      if (pushBtn) {
        e.preventDefault();
        const code = pushBtn.getAttribute("data-order-code");
        if (code && !pushBtn.disabled) pushOrder(code, pushBtn);
        return;
      }

      const completeBtn = e.target.closest('[data-action="complete-order"]');
      if (completeBtn) {
        e.preventDefault();
        const code = completeBtn.getAttribute("data-order-code");
        if (code && !completeBtn.disabled) markOrderComplete(code, completeBtn);
        return;
      }

      const editBtn = e.target.closest('[data-action="edit-order-target"]');
      if (editBtn) {
        e.preventDefault();
        const code = editBtn.getAttribute("data-order-code");
        const val = editBtn.getAttribute("data-order-target") || "";
        const type = editBtn.getAttribute("data-target-type") || "code";
        if (code) editOrderTarget(code, val, type);
      }
    });

    document.addEventListener("change", (e) => {
      const target = e.target;
      if (!target) return;

      if (target.id === "selectAllOrders") {
        const checked = Boolean(target.checked);
        getRowCheckboxes().forEach((cb) => {
          cb.checked = checked;
          const code = getCheckboxOrderCode(cb);
          if (!code) return;
          if (checked) selectedOrders.add(code);
          else selectedOrders.delete(code);
        });
        syncBulkBar();
        return;
      }

      const cb = target.closest ? target.closest(".order-select-cb, .order-checkbox") : null;
      if (cb) {
        const code = getCheckboxOrderCode(cb);
        if (code) {
          if (cb.checked) selectedOrders.add(code);
          else selectedOrders.delete(code);
        }
        const selectAll = document.getElementById("selectAllOrders");
        if (selectAll) {
          const allCbs = getRowCheckboxes();
          selectAll.checked = allCbs.length > 0 && allCbs.every((item) => item.checked);
        }
        syncBulkBar();
      }
    });
  }

  function getActiveAdminPage() {
    return document.getElementById("adminLayout")?.dataset?.adminPage || "";
  }

  function runActivePage(pageName) {
    const active = getActiveAdminPage();
    if (!active || active !== pageName) return;
    const entry = PAGE_REGISTRY[pageName];
    if (!entry || entry.initialized) return;
    entry.initialized = true;
    entry.initFn();
  }

  function registerPage(pageName, initFn) {
    if (!pageName || typeof initFn !== "function") return;
    PAGE_REGISTRY[pageName] = { initFn, initialized: false };
    if (document.readyState !== "loading") {
      runActivePage(pageName);
    }
  }

  function registerReloadHandler(fn) {
    gReloadHandler = typeof fn === "function" ? fn : null;
  }

  function boot() {
    initSidebarDrawer();
    initGlobalButtons();
    initDelegatedEvents();
    const active = getActiveAdminPage();
    if (active && PAGE_REGISTRY[active]) {
      runActivePage(active);
    }
    if (active && active !== "login") {
      refreshSidebarCounts();
    }
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", boot);
  } else {
    boot();
  }

  function giftClaimBadgeHtml(claimStatus) {
    const cs = String(claimStatus || "WAITING_PAYMENT").trim().toUpperCase();
    if (cs === "CLAIMED") {
      return '<span class="gift-claim-pill gift-claimed"><i class="fa-solid fa-circle-check"></i> Đã nhận quà</span>';
    }
    if (cs === "READY") {
      return '<span class="gift-claim-pill gift-ready"><i class="fa-solid fa-gift"></i> Sẵn sàng nhận quà</span>';
    }
    return '<span class="gift-claim-pill gift-waiting"><i class="fa-solid fa-clock"></i> Chờ thanh toán</span>';
  }

  function renderGiftMetaHtml(o) {
    if (!o || !o.is_gift) return "";
    const sender = String(o.sender_name || "").trim();
    const wish = String(o.wish_message || "").trim();
    const claimed = String(o.claimed_target || "").trim();
    const wishShort = wish.length > 42 ? `${wish.slice(0, 42)}…` : wish;
    return `
      <div class="gift-meta-preview">
        <div class="gift-meta-badges">
          <span class="gift-badge"><i class="fa-solid fa-gift"></i> Quà tặng</span>
          ${giftClaimBadgeHtml(o.claim_status)}
        </div>
        ${sender ? `<small class="text-muted">Người gửi: <strong>${escapeHtml(sender)}</strong></small>` : ""}
        ${wishShort ? `<small class="text-muted" title="${escapeHtml(wish)}">Lời chúc: <em>${escapeHtml(wishShort)}</em></small>` : ""}
        ${claimed ? `<small class="text-green">Đích đã nhận: <code>${escapeHtml(claimed)}</code></small>` : ""}
      </div>
    `;
  }

  function bindOrderTypeTabs(containerSelector, onChange) {
    const wrap = typeof containerSelector === "string"
      ? document.querySelector(containerSelector)
      : containerSelector;
    if (!wrap) return;
    wrap.addEventListener("click", (e) => {
      const btn = e.target.closest(".order-type-tab");
      if (!btn) return;
      const nextType = String(btn.dataset.orderType || "all").toLowerCase();
      wrap.querySelectorAll(".order-type-tab").forEach((el) => {
        const isActive = el === btn;
        el.classList.toggle("active", isActive);
        el.setAttribute("aria-selected", isActive ? "true" : "false");
      });
      clearBulkSelection();
      if (typeof onChange === "function") onChange(nextType);
    });
  }

  function updateOrderTypeCounts(containerSelector, counts) {
    const wrap = typeof containerSelector === "string"
      ? document.querySelector(containerSelector)
      : containerSelector;
    if (!wrap || !counts || typeof counts !== "object") return;
    ["all", "normal", "gift"].forEach((key) => {
      const badge = wrap.querySelector(`.order-type-tab[data-order-type="${key}"] .tab-count`);
      if (badge && counts[key] !== undefined && counts[key] !== null) {
        badge.textContent = String(counts[key]);
      }
    });
  }

  const AdminCore = {
    adminFetch,
    escapeHtml,
    formatVND,
    formatTimeVN,
    copyText,
    showToast,
    renderSkeletonRows,
    renderEmptyRow,
    openLogModal,
    openModal,
    closeModal,
    triggerBankScan,
    approveOrder,
    deleteOrder,
    pushOrder,
    markOrderComplete,
    editOrderTarget,
    statusBadgeHtml,
    giftClaimBadgeHtml,
    renderGiftMetaHtml,
    bindOrderTypeTabs,
    updateOrderTypeCounts,
    shortLogPreview,
    bindStatusFilterSync,
    registerPage,
    registerReloadHandler,
    registerOrdersReloader,
    clearBulkSelection,
    syncBulkBar,
    runBulkOrderAction,
    refreshSidebarCounts,
    getActiveAdminPage,
  };

  global.AdminCore = AdminCore;
  global.adminFetch = adminFetch;
  global.escapeHtml = escapeHtml;
  global.formatVND = formatVND;
  global.formatTimeVN = formatTimeVN;
  global.copyText = copyText;
  global.copyToClipboard = copyText;
  global.showToast = showToast;
  global.renderSkeletonRows = renderSkeletonRows;
  global.renderEmptyRow = renderEmptyRow;
  global.openLogModal = openLogModal;
  global.openModal = openModal;
  global.closeModal = closeModal;
  global.triggerBankScan = triggerBankScan;
  global.approveOrder = approveOrder;
  global.acceptOrder = approveOrder;
  global.deleteOrder = deleteOrder;
  global.pushOrder = pushOrder;
  global.markComplete = markOrderComplete;
  global.adminEditTarget = editOrderTarget;
  global.statusBadgeHtml = statusBadgeHtml;
  global.shortLogPreview = shortLogPreview;
  global.runBulkOrderAction = runBulkOrderAction;
})(window);
