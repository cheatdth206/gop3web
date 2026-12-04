/* ==========================================================================
   DTH ADMIN - Settings, Payment, VIP Tiers, Blacklist & Announcement Module
   ========================================================================== */
(function () {
  "use strict";

  const C = window.AdminCore;
  if (!C) return;

  let gVipTiers = [];

  function setVal(id, val) {
    const el = document.getElementById(id);
    if (el) el.value = val ?? "";
  }

  // ---------- 1. Config & Payment ----------
  async function loadConfig() {
    try {
      const data = await C.adminFetch(`/api/admin/config?t=${Date.now()}`);
      const cfg = data.config || {};
      const pay = cfg.payment || {};
      const tapi = pay.thueapibank || {};
      const tg = cfg.telegram || {};
      const gh = cfg.github || {};
      const an = cfg.autonhanh || {};

      setVal("bankId", pay.bank_id || "970454");
      setVal("bankName", pay.bank_name || "");
      setVal("accountNumber", pay.account_number || "");
      setVal("accountName", pay.account_name || "");
      setVal("thueapiToken", tapi.token || "");
      setVal("thueapiPhone", tapi.phone || "");

      setVal("tgBotToken", tg.bot_token || "");
      setVal("tgChatId", tg.chat_id || "");
      setVal("ghRepo", gh.repo || "");
      setVal("ghToken", gh.token || "");

      if (an.last_balance !== null && an.last_balance !== undefined) {
        const balEl = document.getElementById("balAutoNhanh") || document.getElementById("settingsMotherBalance");
        if (balEl) balEl.textContent = `${Number(an.last_balance).toLocaleString("vi-VN")} Xu`;
      }
      const threshEl = document.getElementById("dashMotherMinBalance") || document.getElementById("settingsMotherMinBalance");
      if (threshEl) {
        threshEl.value = cfg.hotlike_services?.balance_alert_threshold ?? cfg.min_mother_balance ?? 2000;
      }
    } catch (err) {
      if (!err.isAuthRedirect) C.showToast(err.message || "Không thể tải cấu hình hệ thống.", "error");
    }
  }

  async function savePaymentConfig() {
    const btn = document.getElementById("btnSavePaymentConfig");
    const origHtml = btn ? btn.innerHTML : "";
    if (btn) {
      btn.disabled = true;
      btn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Đang lưu...';
    }
    try {
      const data = await C.adminFetch("/api/admin/config/payment", {
        method: "POST",
        body: JSON.stringify({
          bank_id: (document.getElementById("bankId")?.value || "").trim(),
          bank_name: (document.getElementById("bankName")?.value || "").trim(),
          account_number: (document.getElementById("accountNumber")?.value || "").trim(),
          account_name: (document.getElementById("accountName")?.value || "").trim(),
          thueapibank: {
            enabled: true,
            token: (document.getElementById("thueapiToken")?.value || "").trim(),
            phone: (document.getElementById("thueapiPhone")?.value || "").trim(),
          },
        }),
      });
      C.showToast(data.msg || "Lưu thông tin ngân hàng thành công!", "success");
    } catch (err) {
      if (!err.isAuthRedirect) C.showToast(err.message || "Lỗi lưu cấu hình ngân hàng.", "error");
    } finally {
      if (btn && btn.isConnected) {
        btn.disabled = false;
        btn.innerHTML = origHtml;
      }
    }
  }

  // ---------- 2. Unmatched Transactions ----------
  async function loadUnmatchedTransactions() {
    const tbody = document.getElementById("unmatchedTransBody");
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
          const tid = String(item.trans_id || "");
          return `
            <tr data-trans-id="${C.escapeHtml(tid)}">
              <td data-label="Mã GD"><code>${C.escapeHtml(tid)}</code></td>
              <td data-label="Số Tiền"><strong class="text-gold">${C.escapeHtml(item.amount_formatted || C.formatVND(item.amount || 0))}</strong></td>
              <td data-label="Nội Dung">${C.shortLogPreview(item.description || "-", `GD ${tid}`)}</td>
              <td data-label="Thời Gian"><small>${C.escapeHtml(C.formatTimeVN(item.trans_time))}</small></td>
              <td data-label="Mã Đơn Gán">${
                isMatched
                  ? `<span class="admin-status-pill status-completed">Đã gán #${C.escapeHtml(item.matched_order_id)}</span>`
                  : `<input type="text" class="admin-input match-order-input" placeholder="#CS... hoặc #LK..." style="padding:6px 10px;width:100%;">`
              }</td>
              <td data-label="Thao Tác">${
                isMatched
                  ? '<span class="text-dim">—</span>'
                  : `<button type="button" class="btn-sm btn-accept" data-action="match-transaction" data-trans-id="${C.escapeHtml(tid)}"><i class="fa-solid fa-link"></i> Gán Đơn</button>`
              }</td>
            </tr>
          `;
        })
        .join("");
    } catch (err) {
      if (!err.isAuthRedirect) C.renderEmptyRow(tbody, 6, err.message || "Lỗi tải giao dịch chưa khớp.");
    }
  }

  async function matchTransaction(transId, btn) {
    const row = btn.closest("tr");
    const orderId = (row?.querySelector(".match-order-input")?.value || "").trim().toUpperCase();
    if (!orderId) {
      C.showToast("Vui lòng nhập mã đơn hàng cần gán!", "warning");
      return;
    }
    if (!confirm(`Xác nhận gán giao dịch ${transId} vào đơn #${orderId}?`)) return;
    btn.disabled = true;
    try {
      const data = await C.adminFetch("/api/admin/match-transaction", {
        method: "POST",
        body: JSON.stringify({ trans_id: transId, order_id: orderId }),
      });
      C.showToast(data.msg || "Đã gán giao dịch thành công!", "success");
      loadUnmatchedTransactions();
    } catch (err) {
      if (!err.isAuthRedirect) C.showToast(err.message || "Gán giao dịch thất bại.", "error");
    } finally {
      if (btn.isConnected) btn.disabled = false;
    }
  }

  // ---------- 3. Services Toggle ----------
  async function loadServicesToggle() {
    try {
      const data = await C.adminFetch(`/api/admin/services-toggle?t=${Date.now()}`);
      const se = data.services_enabled || {};
      const map = {
        toggleServiceChungSuc: se.chungsuc !== false,
        toggleServiceHotlike: se.hotlike !== false,
        toggleServiceLocket: se.locket !== false,
        toggleServiceMxh: se.mxh !== false,
        toggleServicePremium: se.premium !== false,
      };
      Object.entries(map).forEach(([id, checked]) => {
        const el = document.getElementById(id);
        if (el) el.checked = checked;
      });
    } catch (err) {
      if (!err.isAuthRedirect) C.showToast(err.message || "Không thể tải trạng thái dịch vụ.", "error");
    }
  }

  async function saveServicesToggle() {
    const payload = {
      chungsuc: document.getElementById("toggleServiceChungSuc")?.checked !== false,
      hotlike: document.getElementById("toggleServiceHotlike")?.checked !== false,
      locket: document.getElementById("toggleServiceLocket")?.checked !== false,
      mxh: document.getElementById("toggleServiceMxh")?.checked !== false,
      premium: document.getElementById("toggleServicePremium")?.checked !== false,
    };
    try {
      const data = await C.adminFetch("/api/admin/services-toggle", {
        method: "POST",
        body: JSON.stringify(payload),
      });
      C.showToast(data.msg || "Đã lưu trạng thái bật/tắt dịch vụ!", "success");
    } catch (err) {
      if (!err.isAuthRedirect) C.showToast(err.message || "Lỗi lưu trạng thái dịch vụ.", "error");
    }
  }

  // ---------- 4. VIP Tiers ----------
  function renderVipTiersTable() {
    const tbody = document.getElementById("vipTiersTableBody");
    if (!tbody) return;
    if (!Array.isArray(gVipTiers) || gVipTiers.length === 0) {
      C.renderEmptyRow(tbody, 6, "Chưa có cấu hình hạng VIP.");
      return;
    }
    tbody.innerHTML = gVipTiers
      .map(
        (t, idx) => `
      <tr data-vip-idx="${idx}">
        <td data-label="Mã Hạng"><input type="text" class="admin-input vip-tier-code" value="${C.escapeHtml(t.tier || "SILVER")}"></td>
        <td data-label="Tên Hạng"><input type="text" class="admin-input vip-tier-name" value="${C.escapeHtml(t.name || "")}"></td>
        <td data-label="Chi Tiêu Tối Thiểu"><input type="number" class="admin-input vip-tier-min" value="${Number(t.min_spent || 0)}" min="0" step="10000"></td>
        <td data-label="Giảm Giá (%)"><input type="number" class="admin-input vip-tier-pct" value="${Number(t.discount_pct || 0)}" min="0" max="100" step="1"></td>
        <td data-label="Màu Huy Hiệu"><input type="color" class="vip-tier-color" value="${C.escapeHtml(t.badge_color || "#f59e0b")}"></td>
        <td data-label="Thao Tác"><button type="button" class="btn-sm btn-delete" data-action="remove-vip-row" data-vip-idx="${idx}"><i class="fa-solid fa-trash"></i></button></td>
      </tr>
    `
      )
      .join("");
  }

  async function loadVipTiers() {
    const tbody = document.getElementById("vipTiersTableBody");
    if (tbody) C.renderSkeletonRows(tbody, 6, 3);
    try {
      const data = await C.adminFetch("/api/admin/vip-tiers");
      gVipTiers = Array.isArray(data.vip_tiers) ? data.vip_tiers : [];
      renderVipTiersTable();
    } catch (err) {
      if (!err.isAuthRedirect && tbody) C.renderEmptyRow(tbody, 6, err.message || "Lỗi tải hạng VIP.");
    }
  }

  async function saveVipTiers() {
    const tbody = document.getElementById("vipTiersTableBody");
    if (!tbody) return;
    const rows = Array.from(tbody.querySelectorAll("tr[data-vip-idx]"));
    const vipTiers = rows.map((tr) => ({
      tier: (tr.querySelector(".vip-tier-code")?.value || "SILVER").trim().toUpperCase(),
      name: (tr.querySelector(".vip-tier-name")?.value || "").trim(),
      min_spent: Math.round(Number(tr.querySelector(".vip-tier-min")?.value || 0)),
      discount_pct: Math.round(Number(tr.querySelector(".vip-tier-pct")?.value || 0)),
      badge_color: (tr.querySelector(".vip-tier-color")?.value || "#f59e0b").trim(),
    }));
    try {
      const data = await C.adminFetch("/api/admin/vip-tiers", {
        method: "POST",
        body: JSON.stringify({ vip_tiers: vipTiers }),
      });
      gVipTiers = Array.isArray(data.vip_tiers) ? data.vip_tiers : vipTiers;
      renderVipTiersTable();
      C.showToast(data.msg || "Đã lưu cấu hình hạng VIP!", "success");
    } catch (err) {
      if (!err.isAuthRedirect) C.showToast(err.message || "Lỗi lưu hạng VIP.", "error");
    }
  }

  // ---------- 5. Blacklist ----------
  async function loadBlacklist() {
    const tbody = document.getElementById("blacklistTableBody");
    if (!tbody) return;
    C.renderSkeletonRows(tbody, 5, 3);
    try {
      const data = await C.adminFetch("/api/admin/blacklist");
      const items = Array.isArray(data.blacklist) ? data.blacklist : [];
      if (items.length === 0) {
        C.renderEmptyRow(tbody, 5, "Danh sách đen hiện đang trống.");
        return;
      }
      tbody.innerHTML = items
        .map(
          (item) => `
        <tr data-blacklist-id="${C.escapeHtml(item.id)}">
          <td data-label="Loại"><span class="admin-badge badge-red">${C.escapeHtml(String(item.type || "").toUpperCase())}</span></td>
          <td data-label="Giá Trị"><code>${C.escapeHtml(item.value || "")}</code></td>
          <td data-label="Lý Do">${C.shortLogPreview(item.reason || "-", "Lý do chặn")}</td>
          <td data-label="Thời Gian"><small>${C.escapeHtml(C.formatTimeVN(item.created_at))}</small></td>
          <td data-label="Thao Tác">
            <button type="button" class="btn-sm btn-delete" data-action="delete-blacklist" data-blacklist-id="${C.escapeHtml(item.id)}">
              <i class="fa-solid fa-trash"></i> Gỡ
            </button>
          </td>
        </tr>
      `
        )
        .join("");
    } catch (err) {
      if (!err.isAuthRedirect) C.renderEmptyRow(tbody, 5, err.message || "Lỗi tải danh sách đen.");
    }
  }

  async function addBlacklist() {
    const bType = (document.getElementById("blacklistType")?.value || "phone").trim().toLowerCase();
    const val = (document.getElementById("blacklistValue")?.value || "").trim();
    const reason = (document.getElementById("blacklistReason")?.value || "").trim();
    if (!val) {
      C.showToast("Vui lòng nhập IP / SĐT / UID cần chặn!", "warning");
      return;
    }
    try {
      const data = await C.adminFetch("/api/admin/blacklist", {
        method: "POST",
        body: JSON.stringify({ type: bType, value: val, reason }),
      });
      setVal("blacklistValue", "");
      setVal("blacklistReason", "");
      C.showToast(data.msg || "Đã thêm vào danh sách đen!", "success");
      loadBlacklist();
    } catch (err) {
      if (!err.isAuthRedirect) C.showToast(err.message || "Không thể thêm danh sách đen.", "error");
    }
  }

  async function deleteBlacklist(id) {
    if (!confirm("Xác nhận gỡ mục này khỏi danh sách đen?")) return;
    try {
      const data = await C.adminFetch(`/api/admin/blacklist/${encodeURIComponent(id)}`, {
        method: "DELETE",
      });
      C.showToast(data.msg || "Đã gỡ khỏi danh sách đen!", "success");
      loadBlacklist();
    } catch (err) {
      if (!err.isAuthRedirect) C.showToast(err.message || "Không thể gỡ khỏi danh sách đen.", "error");
    }
  }

  // ---------- 6. Margin Guard & Mother Balance ----------
  async function loadMarginGuard() {
    try {
      const data = await C.adminFetch("/api/admin/margin-guard");
      const mg = data.config || data.margin_guard || data;
      const en = document.getElementById("mgEnabled");
      if (en) en.checked = Boolean(mg.enabled);
      setVal("mgMinMarginPct", mg.min_margin_pct ?? 20);
      const mode = document.getElementById("mgActionMode");
      if (mode) mode.value = mg.action_mode === "auto_pause" ? "auto_pause" : "auto_raise";
      setVal("mgRoundStep", mg.round_step ?? 500);
    } catch (err) {
      if (!err.isAuthRedirect) C.showToast(err.message || "Không thể tải Margin Guard.", "error");
    }
  }

  async function saveMarginGuard() {
    const payload = {
      enabled: Boolean(document.getElementById("mgEnabled")?.checked),
      min_margin_pct: Number(document.getElementById("mgMinMarginPct")?.value ?? 20),
      action_mode: document.getElementById("mgActionMode")?.value === "auto_pause" ? "auto_pause" : "auto_raise",
      round_step: Math.round(Number(document.getElementById("mgRoundStep")?.value ?? 500)),
    };
    try {
      const data = await C.adminFetch("/api/admin/margin-guard", {
        method: "POST",
        body: JSON.stringify(payload),
      });
      C.showToast(data.msg || "Đã lưu cấu hình Chống lỗ ngược!", "success");
    } catch (err) {
      if (!err.isAuthRedirect) C.showToast(err.message || "Lỗi lưu Chống lỗ ngược.", "error");
    }
  }

  async function runMarginGuard() {
    try {
      const data = await C.adminFetch("/api/admin/margin-guard/run", {
        method: "POST",
        body: JSON.stringify({}),
      });
      const box = document.getElementById("mgRunResult");
      if (box) {
        box.style.display = "block";
        box.textContent = data.msg || JSON.stringify(data.result || data);
      }
      C.showToast(data.msg || "Đã chạy kiểm tra Chống lỗ ngược!", "success");
    } catch (err) {
      if (!err.isAuthRedirect) C.showToast(err.message || "Lỗi chạy Chống lỗ ngược.", "error");
    }
  }

  async function refreshMotherBalance() {
    const threshEl = document.getElementById("dashMotherMinBalance") || document.getElementById("settingsMotherMinBalance");
    const threshold = threshEl ? Number(threshEl.value) : undefined;
    try {
      const data = await C.adminFetch("/api/admin/mother-balance/refresh", {
        method: "POST",
        body: JSON.stringify(Number.isFinite(threshold) ? { min_mother_balance: threshold } : {}),
      });
      const balEl = document.getElementById("balAutoNhanh") || document.getElementById("settingsMotherBalance");
      if (balEl && data.balance !== null && data.balance !== undefined) {
        balEl.textContent = `${Number(data.balance).toLocaleString("vi-VN")} Xu`;
      }
      C.showToast(
        data.low_balance
          ? `Cảnh báo: Số dư Web Mẹ (${Number(data.balance).toLocaleString("vi-VN")} Xu) dưới ngưỡng!`
          : `Số dư Web Mẹ: ${Number(data.balance || 0).toLocaleString("vi-VN")} Xu`,
        data.low_balance ? "warning" : "success"
      );
    } catch (err) {
      if (!err.isAuthRedirect) C.showToast(err.message || "Lỗi kiểm tra số dư Web Mẹ.", "error");
    }
  }

  // ---------- 7. Telegram, Password, GitHub, Announcement ----------
  async function saveTelegram() {
    try {
      const data = await C.adminFetch("/api/admin/config/telegram", {
        method: "POST",
        body: JSON.stringify({
          bot_token: (document.getElementById("tgBotToken")?.value || "").trim(),
          chat_id: (document.getElementById("tgChatId")?.value || "").trim(),
          enabled: true,
        }),
      });
      C.showToast(data.msg || "Lưu cấu hình Telegram thành công!", "success");
    } catch (err) {
      if (!err.isAuthRedirect) C.showToast(err.message || "Lỗi lưu Telegram.", "error");
    }
  }

  async function testTelegram() {
    try {
      const data = await C.adminFetch("/api/admin/config/telegram/test", { method: "POST" });
      C.showToast(data.msg || "Đã gửi tin nhắn test Telegram!", "success");
    } catch (err) {
      if (!err.isAuthRedirect) C.showToast(err.message || "Lỗi gửi test Telegram.", "error");
    }
  }

  async function changePassword() {
    const pwd = (document.getElementById("newAdminPassword")?.value || "").trim();
    if (!pwd) {
      C.showToast("Vui lòng nhập mật khẩu mới!", "error");
      return;
    }
    try {
      const data = await C.adminFetch("/api/admin/config/password", {
        method: "POST",
        body: JSON.stringify({ password: pwd }),
      });
      setVal("newAdminPassword", "");
      C.showToast(data.msg || "Đã cập nhật mật khẩu Admin!", "success");
    } catch (err) {
      if (!err.isAuthRedirect) C.showToast(err.message || "Lỗi đổi mật khẩu Admin.", "error");
    }
  }

  async function saveGithubSync() {
    const repo = (document.getElementById("ghRepo")?.value || "").trim();
    const token = (document.getElementById("ghToken")?.value || "").trim();
    const btn = document.getElementById("btnSaveGhConfig");
    const origHtml = btn ? btn.innerHTML : "";
    if (btn) {
      btn.disabled = true;
      btn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Đang đồng bộ...';
    }
    try {
      const data = await C.adminFetch("/api/admin/github-sync", {
        method: "POST",
        body: JSON.stringify({ repo, token, branch: "main", sync_enabled: true }),
      });
      C.showToast(data.msg || "Đã lưu và đồng bộ GitHub!", "success");
    } catch (err) {
      if (!err.isAuthRedirect) C.showToast(err.message || "Lỗi sync GitHub.", "error");
    } finally {
      if (btn && btn.isConnected) {
        btn.disabled = false;
        btn.innerHTML = origHtml;
      }
    }
  }

  async function loadAnnouncement() {
    try {
      const res = await C.adminFetch("/api/admin/announcement");
      const ann = res.data || res.announcement || {};
      const isEnabled = Boolean(ann.enabled);
      const tEl = document.getElementById("togglePopupAnnouncement") || document.getElementById("popup-active");
      if (tEl) tEl.checked = isEnabled;
      const titleEl = document.getElementById("popupTitleInput") || document.getElementById("popup-title");
      if (titleEl) titleEl.value = ann.title || "";
      const contentEl = document.getElementById("popupContentInput") || document.getElementById("popup-content");
      if (contentEl) contentEl.value = ann.content || "";
      const badge = document.getElementById("popupStatusBadge");
      if (badge) badge.textContent = isEnabled ? "ĐANG BẬT" : "ĐÃ TẮT";
    } catch (err) {
      if (!err.isAuthRedirect) C.showToast(err.message || "Không thể tải Popup Thông Báo.", "error");
    }
  }

  async function saveAnnouncement(action = "save") {
    if (action === "clear" && !confirm("Xóa sạch nội dung Popup Thông Báo và tắt hiển thị?")) return;
    const tEl = document.getElementById("togglePopupAnnouncement") || document.getElementById("popup-active");
    const titleEl = document.getElementById("popupTitleInput") || document.getElementById("popup-title");
    const contentEl = document.getElementById("popupContentInput") || document.getElementById("popup-content");

    const payload =
      action === "clear"
        ? { action: "clear" }
        : {
            action: "save",
            enabled: Boolean(tEl?.checked),
            title: titleEl?.value || "",
            content: contentEl?.value || "",
          };
    try {
      const data = await C.adminFetch("/api/admin/announcement", {
        method: "POST",
        body: JSON.stringify(payload),
      });
      C.showToast(data.msg || (action === "clear" ? "Đã xóa Popup!" : "Đã lưu Popup Thông Báo!"), "success");
      loadAnnouncement();
    } catch (err) {
      if (!err.isAuthRedirect) C.showToast(err.message || "Lỗi cập nhật Popup Thông Báo.", "error");
    }
  }

  function reloadAll() {
    return Promise.all([
      loadConfig(),
      loadUnmatchedTransactions(),
      loadServicesToggle(),
      loadVipTiers(),
      loadBlacklist(),
      loadMarginGuard(),
      loadAnnouncement(),
    ]);
  }

  function init() {
    document.getElementById("btnSavePaymentConfig")?.addEventListener("click", savePaymentConfig);
    document.getElementById("paymentConfigForm")?.addEventListener("submit", (e) => {
      e.preventDefault();
      savePaymentConfig();
    });

    document.getElementById("unmatchedTransBody")?.addEventListener("click", (e) => {
      const btn = e.target.closest('[data-action="match-transaction"]');
      if (btn && !btn.disabled) matchTransaction(btn.dataset.transId, btn);
    });

    document.getElementById("btnSaveServicesToggle")?.addEventListener("click", saveServicesToggle);
    ["toggleServiceChungSuc", "toggleServiceHotlike", "toggleServiceLocket", "toggleServiceMxh", "toggleServicePremium"].forEach((id) => {
      document.getElementById(id)?.addEventListener("change", saveServicesToggle);
    });

    document.getElementById("btnAddVipTierRow")?.addEventListener("click", () => {
      gVipTiers.push({ tier: "VIP", name: "Hạng Mới", min_spent: 0, discount_pct: 5, badge_color: "#f59e0b" });
      renderVipTiersTable();
    });
    document.getElementById("btnSaveVipTiers")?.addEventListener("click", saveVipTiers);
    document.getElementById("vipTiersTableBody")?.addEventListener("click", (e) => {
      const btn = e.target.closest('[data-action="remove-vip-row"]');
      if (!btn) return;
      const idx = Number(btn.dataset.vipIdx);
      if (Number.isInteger(idx)) {
        gVipTiers.splice(idx, 1);
        renderVipTiersTable();
      }
    });

    document.getElementById("btnAddBlacklist")?.addEventListener("click", addBlacklist);
    document.getElementById("blacklistForm")?.addEventListener("submit", (e) => {
      e.preventDefault();
      addBlacklist();
    });
    document.getElementById("blacklistTableBody")?.addEventListener("click", (e) => {
      const btn = e.target.closest('[data-action="delete-blacklist"]');
      if (btn) deleteBlacklist(btn.dataset.blacklistId);
    });

    document.getElementById("btnSaveMarginGuard")?.addEventListener("click", saveMarginGuard);
    document.getElementById("btnRunMarginGuard")?.addEventListener("click", runMarginGuard);
    document.getElementById("btnRefreshMotherBalance")?.addEventListener("click", refreshMotherBalance);

    document.getElementById("btnSaveTgConfig")?.addEventListener("click", saveTelegram);
    document.getElementById("btnTestTg")?.addEventListener("click", testTelegram);
    document.getElementById("btnSaveAdminPassword")?.addEventListener("click", changePassword);
    document.getElementById("btnSaveGhConfig")?.addEventListener("click", saveGithubSync);

    document.getElementById("btnSavePopupAnnouncement")?.addEventListener("click", () => saveAnnouncement("save"));
    document.getElementById("btnClearPopupAnnouncement")?.addEventListener("click", () => saveAnnouncement("clear"));
    document.getElementById("btnPreviewPopupAnnouncement")?.addEventListener("click", () => {
      const titleEl = document.getElementById("popupTitleInput") || document.getElementById("popup-title");
      const contentEl = document.getElementById("popupContentInput") || document.getElementById("popup-content");
      const pt = document.getElementById("adminPreviewTitle");
      const pc = document.getElementById("adminPreviewContent");
      if (pt) pt.textContent = titleEl?.value || "THÔNG BÁO";
      if (pc) pc.textContent = contentEl?.value || "";
      C.openModal("modalAdminPopupPreview");
    });

    C.registerReloadHandler(reloadAll);
    reloadAll();
  }

  C.registerPage("settings", init);
})();
