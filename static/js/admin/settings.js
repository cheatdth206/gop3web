/* ==========================================================================
   DTH ADMIN - Settings, Payment, VIP Tiers, Blacklist & Announcement Module
   ========================================================================== */
(function () {
  "use strict";

  const C = window.AdminCore;
  if (!C) return;

  let gVipTiers = [];
  let gVipEnabled = true;
  let gBlacklistItems = [];
  let gBlacklistTimer = null;
  let gPartnerTopup = {
    autonhanh: { bank_bin: "", account_no: "", account_name: "", transfer_memo: "", topup_amount_vnd: 100000, qr_image_url: "" },
    tangtim: { bank_bin: "", account_no: "", account_name: "", transfer_memo: "", topup_amount_vnd: 100000, qr_image_url: "" },
  };
  let gCurrentTopupPartner = "autonhanh";
  let gReloadAllPromise = null;
  let gSettingsInited = false;
  let isReloadingSettings = false;

  function runWithReloadGuard(fn) {
    const prev = isReloadingSettings;
    isReloadingSettings = true;
    try {
      return fn();
    } finally {
      isReloadingSettings = prev;
    }
  }

  function setVal(id, val) {
    const el = document.getElementById(id);
    if (el) el.value = val ?? "";
  }

  function isMaskedBankSecret(val) {
    const s = String(val || "").trim();
    if (!s) return false;
    return s.includes("••") || s.includes("****") || /^[•*]+$/.test(s);
  }

  function renderBankApiStatus(statusObj, payCfg) {
    const st = (statusObj && typeof statusObj === "object") ? statusObj : {};
    const pay = (payCfg && typeof payCfg === "object") ? payCfg : {};
    const tapi = (pay.thueapibank && typeof pay.thueapibank === "object") ? pay.thueapibank : {};

    const fallbackMasked = String(pay.bank_api_key || tapi.token || pay.thueapibank_token || "").trim();
    const configured = st.configured !== undefined ? Boolean(st.configured) : Boolean(fallbackMasked);
    const source = String(st.source || (fallbackMasked ? "settings" : "")).trim();
    const maskedKey = String(st.masked_key || (fallbackMasked ? (isMaskedBankSecret(fallbackMasked) ? fallbackMasked : `••••••••${fallbackMasked.slice(-4)}`) : "")).trim();
    const lastScan = String(st.last_scan_at || "").trim();

    const badge = document.getElementById("bankApiStatusBadge");
    if (badge) {
      if (configured) {
        const label = source === "settings" ? "Đã cấu hình (Settings)" : "Đã cấu hình (ENV)";
        badge.className = "badge badge-success";
        badge.style.background = "var(--status-completed-bg)";
        badge.style.color = "var(--status-completed)";
        badge.style.border = "1px solid var(--status-completed-border)";
        badge.innerHTML = `<i class="fa-solid fa-circle-check" aria-hidden="true"></i> ${C.escapeHtml(label)}`;
      } else {
        badge.className = "badge badge-warning";
        badge.style.background = "var(--status-pending-bg)";
        badge.style.color = "var(--status-pending)";
        badge.style.border = "1px solid var(--status-pending-border)";
        badge.innerHTML = '<i class="fa-solid fa-triangle-exclamation" aria-hidden="true"></i> Chưa cấu hình';
      }
    }

    const maskedEl = document.getElementById("bankApiMaskedPreview");
    if (maskedEl) maskedEl.textContent = maskedKey || "Chưa thiết lập";

    const sourceEl = document.getElementById("bankApiSourceHint");
    if (sourceEl) sourceEl.textContent = source ? `(${source})` : "";

    const lastScanEl = document.getElementById("bankApiLastScanVal");
    if (lastScanEl) lastScanEl.textContent = lastScan || "Chưa quét trong phiên này";

    const tokenInput = document.getElementById("thueapiToken");
    if (tokenInput) {
      tokenInput.value = "";
      tokenInput.placeholder = maskedKey
        ? `${maskedKey} — để trống để giữ nguyên khóa cũ`
        : "Dán API Key Thuê Bank mới...";
    }
  }

  // ---------- 1. Config & Payment ----------
  function applyConfigData(data) {
    const cfg = (data && data.config) ? data.config : (data || {});
    const pay = cfg.payment || {};
    const tapi = pay.thueapibank || {};
    const tg = cfg.telegram || {};
    const gh = cfg.github || {};
    const an = cfg.autonhanh || {};

    setVal("bankId", pay.bank_id || "970454");
    setVal("bankName", pay.bank_name || "");
    setVal("accountNumber", pay.account_number || "");
    setVal("accountName", pay.account_name || "");
    setVal("thueapiToken", "");
    setVal("thueapiPhone", tapi.phone || "");
    renderBankApiStatus(data && data.bank_api_status ? data.bank_api_status : null, pay);

    setVal("tgChatId", tg.chat_id || "");
    setVal("ghRepo", gh.repo || "");
    setVal("ghToken", gh.token || "");

    const tt = cfg.tangtim || {};
    if (an.last_balance !== null && an.last_balance !== undefined) {
      const balText = `${Number(an.last_balance).toLocaleString("vi-VN")} Xu`;
      ["balAutoNhanh", "settingsMotherBalance"].forEach((id) => {
        const el = document.getElementById(id);
        if (el) el.textContent = balText;
      });
    }
    if (tt.last_balance_vnd !== null && tt.last_balance_vnd !== undefined) {
      const ttText = C.formatVND(tt.last_balance_vnd);
      ["balTangTim", "settingsTangTimBalance"].forEach((id) => {
        const el = document.getElementById(id);
        if (el) el.textContent = ttText;
      });
    }
    const threshEl = document.getElementById("dashMotherMinBalance") || document.getElementById("settingsMotherMinBalance");
    if (threshEl) {
      threshEl.value = cfg.hotlike_services?.balance_alert_threshold ?? cfg.min_mother_balance ?? 2000;
    }
    const ttThreshEl = document.getElementById("dashTangTimMinBalance");
    if (ttThreshEl) {
      ttThreshEl.value = tt.balance_alert_threshold ?? cfg.min_tangtim_balance ?? 50000;
    }
    const alertToggleEl = document.getElementById("toggleLowBalanceAlerts");
    if (alertToggleEl) {
      alertToggleEl.checked = cfg.low_balance_alert_enabled !== false;
    }
  }

  async function loadConfig(preloadedData) {
    try {
      const data = preloadedData || await C.adminFetch(`/api/admin/config?t=${Date.now()}`);
      applyConfigData(data);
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
      const rawTokenInput = (document.getElementById("thueapiToken")?.value || "").trim();
      const safeNewToken = isMaskedBankSecret(rawTokenInput) ? "" : rawTokenInput;
      const payload = {
        bank_id: (document.getElementById("bankId")?.value || "").trim(),
        bank_name: (document.getElementById("bankName")?.value || "").trim(),
        account_number: (document.getElementById("accountNumber")?.value || "").trim(),
        account_name: (document.getElementById("accountName")?.value || "").trim(),
        thueapibank: {
          enabled: true,
          token: safeNewToken,
          phone: (document.getElementById("thueapiPhone")?.value || "").trim(),
        },
      };
      if (safeNewToken) {
        payload.bank_api_key = safeNewToken;
      }
      const data = await C.adminFetch("/api/admin/config/payment", {
        method: "POST",
        body: JSON.stringify(payload),
      });
      setVal("thueapiToken", "");
      if (data && data.bank_api_status) {
        renderBankApiStatus(data.bank_api_status, null);
      } else if (safeNewToken) {
        const masked = safeNewToken.length <= 4 ? "••••••••" : `••••••••${safeNewToken.slice(-4)}`;
        renderBankApiStatus({ configured: true, source: "settings", masked_key: masked }, null);
      }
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

  async function testBankConnection() {
    const btn = document.getElementById("btnTestBankConnection");
    const box = document.getElementById("bankTestConnResult");
    const origHtml = btn ? btn.innerHTML : "";
    if (btn) {
      btn.disabled = true;
      btn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Đang kiểm tra...';
    }
    if (box) {
      box.style.display = "block";
      box.style.padding = "10px 12px";
      box.style.borderRadius = "8px";
      box.style.border = "1px solid var(--admin-card-border)";
      box.style.background = "var(--admin-surface-soft)";
      box.style.color = "var(--admin-text-secondary)";
      box.textContent = "Đang kiểm tra kết nối chỉ đọc tới Bank API...";
    }
    try {
      const data = await C.adminFetch("/api/admin/bank/test-connection", { method: "POST" });
      if (box) {
        box.style.background = "var(--status-completed-bg)";
        box.style.borderColor = "var(--status-completed-border)";
        box.style.color = "var(--status-completed)";
        box.innerHTML = `<i class="fa-solid fa-circle-check" aria-hidden="true"></i> ${C.escapeHtml(data.msg || "Kết nối Bank API thành công!")}`;
      }
      C.showToast(data.msg || "Kết nối Bank API thành công!", "success");
    } catch (err) {
      if (err && err.isAuthRedirect) return;
      const errMsg = (err && err.message) || "Kiểm tra kết nối Bank API thất bại.";
      if (box) {
        box.style.background = "var(--status-failed-bg, #fef2f2)";
        box.style.borderColor = "var(--status-failed-border, #fecaca)";
        box.style.color = "var(--status-failed, #991b1b)";
        box.innerHTML = `<i class="fa-solid fa-triangle-exclamation" aria-hidden="true"></i> ${C.escapeHtml(errMsg)}`;
      }
      C.showToast(errMsg, "error");
    } finally {
      if (btn && btn.isConnected) {
        btn.disabled = false;
        btn.innerHTML = origHtml;
      }
    }
  }

  // ---------- 2. Services Toggle & Display Order ----------
  function refreshServicesOrderRanks() {
    const grid = document.getElementById("homepageServicesGrid");
    if (!grid) return;
    const items = Array.from(grid.querySelectorAll(".service-toggle-item[data-service-key]"));
    items.forEach((item, idx) => {
      const rankEl = item.querySelector("[data-svc-rank]");
      if (rankEl) rankEl.textContent = `#${idx + 1}`;
      const upBtn = item.querySelector('[data-svc-move="up"]');
      const downBtn = item.querySelector('[data-svc-move="down"]');
      if (upBtn) upBtn.disabled = idx === 0;
      if (downBtn) downBtn.disabled = idx === items.length - 1;
    });
  }

  function collectServicesOrder() {
    const grid = document.getElementById("homepageServicesGrid");
    if (!grid) return null;
    const keys = Array.from(grid.querySelectorAll(".service-toggle-item[data-service-key]"))
      .map((el) => (el.dataset.serviceKey || "").trim())
      .filter(Boolean);
    return keys.length ? keys : null;
  }

  function applyServicesToggleData(data) {
    runWithReloadGuard(() => {
      const se = (data && (data.services_enabled || data.flags))
        ? (data.services_enabled || data.flags)
        : (data || {});
      const map = {
        toggleServiceChungSuc: se.chungsuc !== false,
        toggleServiceHotlike: se.hotlike !== false,
        toggleServiceLocket: se.locket !== false,
        toggleServiceMxh: se.mxh !== false,
        toggleServicePremium: se.premium !== false,
        toggleServiceTop: se.top !== false,
      };
      Object.entries(map).forEach(([id, checked]) => {
        const el = document.getElementById(id);
        if (el) el.checked = checked;
      });

      const grid = document.getElementById("homepageServicesGrid");
      const order = Array.isArray(data && data.services_order) ? data.services_order : null;
      if (grid && order && order.length) {
        order.forEach((key) => {
          const item = grid.querySelector(`.service-toggle-item[data-service-key="${key}"]`);
          if (item) grid.appendChild(item);
        });
      }
      refreshServicesOrderRanks();
      if (grid) { grid.hidden = false; grid.setAttribute("aria-busy", "false"); }
      const skeleton = document.getElementById("homepageServicesLoading");
      if (skeleton) skeleton.hidden = true;
      const save = document.getElementById("btnSaveServicesToggle");
      if (save) save.disabled = false;
    });
  }

  async function loadServicesToggle(preloadedData) {
    try {
      const data = preloadedData || await C.adminFetch(`/api/admin/services-toggle?t=${Date.now()}`);
      applyServicesToggleData(data);
    } catch (err) {
      if (!err.isAuthRedirect) C.showToast(err.message || "Không thể tải trạng thái dịch vụ.", "error");
    }
  }

  async function saveServicesToggle() {
    if (isReloadingSettings) return;
    const payload = {
      chungsuc: document.getElementById("toggleServiceChungSuc")?.checked !== false,
      hotlike: document.getElementById("toggleServiceHotlike")?.checked !== false,
      locket: document.getElementById("toggleServiceLocket")?.checked !== false,
      mxh: document.getElementById("toggleServiceMxh")?.checked !== false,
      premium: document.getElementById("toggleServicePremium")?.checked !== false,
      top: document.getElementById("toggleServiceTop")?.checked !== false,
    };
    const order = collectServicesOrder();
    if (order) payload.services_order = order;
    try {
      const data = await C.adminFetch("/api/admin/services-toggle", {
        method: "POST",
        body: JSON.stringify(payload),
      });
      if (data && Array.isArray(data.services_order)) {
        applyServicesToggleData({ services_enabled: data.services_enabled || payload, services_order: data.services_order });
      }
      C.showToast(data.msg || "Đã lưu bố cục & trạng thái dịch vụ!", "success");
    } catch (err) {
      if (!err.isAuthRedirect) C.showToast(err.message || "Lỗi lưu trạng thái dịch vụ.", "error");
    }
  }

  // ---------- 4. VIP Tiers ----------
  function updateVipStatusBadge(enabled) {
    const badge = document.getElementById("vipStatusBadge");
    if (!badge) return;
    const isOn = enabled !== false;
    badge.textContent = isOn ? "ĐANG BẬT" : "ĐÃ TẮT";
    badge.className = `badge-status ${isOn ? "badge-green" : "badge-red"}`;
  }

  function syncVipDomToState() {
    const container = document.getElementById("vipTiersEditor") || document.getElementById("vipTiersTableBody");
    if (!container) return;
    const rows = Array.from(container.querySelectorAll(".vip-tier-row, tr[data-vip-idx]"));
    if (rows.length === 0) {
      if (container.querySelector(".vip-empty-state, .admin-empty-row")) {
        gVipTiers = [];
      }
      return;
    }
    gVipTiers = rows.map((row, idx) => {
      const origIdx = Number(row.dataset.vipIdx);
      const existing = (Number.isInteger(origIdx) ? gVipTiers[origIdx] : gVipTiers[idx]) || {};
      const rawPct = row.querySelector(".vip-tier-pct")?.value ?? existing.discount_pct ?? 0;
      const pctNum = Math.round(Number(rawPct) || 0);
      const rawMin = row.querySelector(".vip-tier-min")?.value ?? existing.min_spent ?? 0;
      const minNum = Math.round(Number(rawMin) || 0);
      return {
        tier: (row.querySelector(".vip-tier-code")?.value || existing.tier || (pctNum >= 10 ? "GOLD" : "SILVER")).trim().toUpperCase(),
        name: row.querySelector(".vip-tier-name")?.value ?? existing.name ?? "",
        min_spent: minNum,
        discount_pct: pctNum,
        badge_color: (row.querySelector(".vip-tier-color")?.value || existing.badge_color || (pctNum >= 10 ? "#f59e0b" : "#94a3b8")).trim(),
      };
    });
  }

  function renderVipTiersTable() {
    const editor = document.getElementById("vipTiersEditor");
    const tbody = document.getElementById("vipTiersTableBody");
    const enabledToggle = document.getElementById("vipEnabledToggle");
    const isEnabled = gVipEnabled !== false;
    if (enabledToggle) enabledToggle.checked = isEnabled;
    updateVipStatusBadge(isEnabled);

    if (editor) {
      if (!Array.isArray(gVipTiers) || gVipTiers.length === 0) {
        editor.innerHTML = '<div class="text-muted vip-empty-state" style="padding:12px;">Chưa có mốc VIP nào. Bấm "+ Thêm mốc VIP" để tạo mới.</div>';
        return;
      }
      editor.innerHTML = gVipTiers
        .map(
          (t, idx) => `
        <div class="vip-tier-row" data-vip-idx="${idx}">
          <div class="vip-field">
            <span class="vip-field-label">Tên hạng VIP</span>
            <input type="text" class="admin-input vip-tier-name" value="${C.escapeHtml(t.name || "")}" placeholder="Tên hạng (VD: VIP Bạc)" required>
          </div>
          <div class="vip-field">
            <span class="vip-field-label">Chi tiêu tối thiểu (VNĐ)</span>
            <input type="number" class="admin-input vip-tier-min" value="${Number(t.min_spent ?? 0)}" min="0" step="10000" placeholder="Chi tiêu tối thiểu">
          </div>
          <div class="vip-field">
            <span class="vip-field-label">% Giảm giá (0-50%)</span>
            <input type="number" class="admin-input vip-tier-pct" value="${Number(t.discount_pct ?? 0)}" min="0" max="50" step="1" placeholder="% giảm">
          </div>
          <div class="vip-field vip-field-action">
            <span class="vip-field-label">Thao tác</span>
            <button type="button" class="btn-sm btn-delete" data-action="remove-vip-row" data-remove-idx="${idx}" title="Xóa mốc VIP"><i class="fa-solid fa-trash"></i> Xóa</button>
          </div>
        </div>
      `
        )
        .join("");
      return;
    }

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
        <td data-label="Chi Tiêu Tối Thiểu"><input type="number" class="admin-input vip-tier-min" value="${Number(t.min_spent ?? 0)}" min="0" step="10000"></td>
        <td data-label="Giảm Giá (%)"><input type="number" class="admin-input vip-tier-pct" value="${Number(t.discount_pct ?? 0)}" min="0" max="50" step="1"></td>
        <td data-label="Màu Huy Hiệu"><input type="color" class="vip-tier-color" value="${C.escapeHtml(t.badge_color || "#f59e0b")}"></td>
        <td data-label="Thao Tác"><button type="button" class="btn-sm btn-delete" data-action="remove-vip-row" data-remove-idx="${idx}"><i class="fa-solid fa-trash"></i></button></td>
      </tr>
    `
      )
      .join("");
  }

  function applyVipTiersData(data) {
    runWithReloadGuard(() => {
      const d = data || {};
      gVipEnabled = d.vip_enabled !== false;
      gVipTiers = Array.isArray(d.vip_tiers) ? d.vip_tiers : [];
      if (d.leaderboard_excluded_phones !== undefined) {
        const list = Array.isArray(d.leaderboard_excluded_phones)
          ? d.leaderboard_excluded_phones
          : String(d.leaderboard_excluded_phones || "")
              .split(/[,;\n\r]+/)
              .map((x) => x.trim())
              .filter(Boolean);
        setVal("leaderboardExcludedPhones", list.join(", "));
      }
      renderVipTiersTable();
    });
  }

  async function loadVipTiers(preloadedData) {
    const tbody = document.getElementById("vipTiersTableBody");
    if (preloadedData) {
      applyVipTiersData(preloadedData);
      return;
    }
    if (tbody) C.renderSkeletonRows(tbody, 6, 3);
    try {
      const data = await C.adminFetch("/api/admin/vip-tiers");
      applyVipTiersData(data);
    } catch (err) {
      if (!err.isAuthRedirect && tbody) C.renderEmptyRow(tbody, 6, err.message || "Lỗi tải hạng VIP.");
    }
  }

  async function saveVipTiers() {
    const container = document.getElementById("vipTiersEditor") || document.getElementById("vipTiersTableBody");
    if (!container) return;

    container.querySelectorAll(".is-invalid").forEach((el) => el.classList.remove("is-invalid"));
    const rows = Array.from(container.querySelectorAll(".vip-tier-row, tr[data-vip-idx]"));
    if (rows.length === 0) {
      C.showToast("Vui lòng thêm ít nhất 1 mốc VIP trước khi lưu!", "warning");
      return;
    }

    const vipTiers = [];
    for (let idx = 0; idx < rows.length; idx++) {
      const row = rows[idx];
      const nameInput = row.querySelector(".vip-tier-name");
      const minInput = row.querySelector(".vip-tier-min");
      const pctInput = row.querySelector(".vip-tier-pct");

      const name = (nameInput?.value || "").trim();
      if (!name) {
        nameInput?.classList.add("is-invalid");
        nameInput?.focus();
        C.showToast(`Tên hạng VIP ở mục #${idx + 1} không được để trống!`, "error");
        return;
      }

      const rawMin = String(minInput?.value ?? "").trim();
      const minSpent = rawMin === "" ? NaN : Number(rawMin);
      if (!Number.isFinite(minSpent) || !Number.isInteger(minSpent) || minSpent < 0) {
        minInput?.classList.add("is-invalid");
        minInput?.focus();
        C.showToast(`Chi tiêu tối thiểu ở mục #${idx + 1} phải là số nguyên >= 0!`, "error");
        return;
      }

      const rawPct = String(pctInput?.value ?? "").trim();
      const pct = rawPct === "" ? NaN : Number(rawPct);
      if (!Number.isFinite(pct) || !Number.isInteger(pct) || pct < 0 || pct > 50) {
        pctInput?.classList.add("is-invalid");
        pctInput?.focus();
        C.showToast(`% Giảm giá ở mục #${idx + 1} phải là số nguyên từ 0 đến 50!`, "error");
        return;
      }

      const existing = gVipTiers[Number(row.dataset.vipIdx)] || gVipTiers[idx] || {};
      vipTiers.push({
        tier: (row.querySelector(".vip-tier-code")?.value || existing.tier || (pct >= 10 ? "GOLD" : "SILVER")).trim().toUpperCase(),
        name,
        min_spent: minSpent,
        discount_pct: pct,
        badge_color: (row.querySelector(".vip-tier-color")?.value || existing.badge_color || (pct >= 10 ? "#f59e0b" : "#94a3b8")).trim(),
      });
    }

    const vipEnabled = document.getElementById("vipEnabledToggle")
      ? Boolean(document.getElementById("vipEnabledToggle").checked)
      : true;

    const excludedPhonesRaw = String(document.getElementById("leaderboardExcludedPhones")?.value || "").trim();
    const excludedPhones = excludedPhonesRaw
      ? excludedPhonesRaw
          .split(/[,;\n\r]+/)
          .map((x) => x.trim())
          .filter(Boolean)
      : [];

    const btn = document.getElementById("btnSaveVipTiers");
    const origHtml = btn ? btn.innerHTML : "";
    if (btn) {
      btn.disabled = true;
      btn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Đang lưu...';
    }
    try {
      const data = await C.adminFetch("/api/admin/vip-tiers", {
        method: "POST",
        body: JSON.stringify({
          vip_enabled: vipEnabled,
          vip_tiers: vipTiers,
          leaderboard_excluded_phones: excludedPhones,
        }),
      });
      gVipEnabled = data.vip_enabled !== false;
      gVipTiers = Array.isArray(data.vip_tiers) ? data.vip_tiers : vipTiers;
      if (Array.isArray(data.leaderboard_excluded_phones)) {
        setVal("leaderboardExcludedPhones", data.leaderboard_excluded_phones.join(", "));
      }
      renderVipTiersTable();
      C.showToast(data.msg || "Đã lưu cấu hình hạng VIP!", "success");
    } catch (err) {
      if (!err.isAuthRedirect) C.showToast(err.message || "Lỗi lưu hạng VIP.", "error");
    } finally {
      if (btn && btn.isConnected) {
        btn.disabled = false;
        btn.innerHTML = origHtml;
      }
    }
  }

  // ---------- 4C. Affiliate Program Settings & Leaderboard ----------
  function updateAffiliateStatusBadge(enabled) {
    const badge = document.getElementById("affStatusBadge");
    if (!badge) return;
    const isOn = enabled !== false;
    badge.textContent = isOn ? "ĐANG BẬT" : "ĐÃ TẮT";
    badge.className = `badge-status ${isOn ? "badge-green" : "badge-red"}`;
  }

  function applyAffiliateConfig(rawCfg) {
    if (!rawCfg || typeof rawCfg !== "object") return;
    runWithReloadGuard(() => {
      const enabled = rawCfg.enabled !== false;
      const toggleEl = document.getElementById("affEnabledToggle");
      if (toggleEl) toggleEl.checked = enabled;
      updateAffiliateStatusBadge(enabled);
      if (rawCfg.default_commission_pct !== undefined && rawCfg.default_commission_pct !== null) {
        setVal("affDefaultCommissionPct", rawCfg.default_commission_pct);
      }
      if (rawCfg.min_order_cash_amount !== undefined && rawCfg.min_order_cash_amount !== null) {
        setVal("affMinOrderCashAmount", rawCfg.min_order_cash_amount);
      }
    });
  }

  function renderAffiliateLeaderboard(rows) {
    const tbody = document.getElementById("adminAffiliateLeaderboardBody");
    if (!tbody) return;
    if (!Array.isArray(rows) || rows.length === 0) {
      C.renderEmptyRow(tbody, 7, "Chưa có tài khoản giới thiệu nào phát sinh dữ liệu.");
      return;
    }
    tbody.innerHTML = rows
      .map((item, idx) => {
        const refCode = C.escapeHtml(item.ref_code || "---");
        const zalo = C.escapeHtml(item.zalo_phone || item.zalo || item.referrer_zalo || "---");
        const vCode = item.reward_voucher_code
          ? `<code>${C.escapeHtml(item.reward_voucher_code)}</code>`
          : '<span class="text-muted">Chưa có</span>';
        const clicks = Number(item.clicks_count || 0).toLocaleString("vi-VN");
        const orders = Number(item.referred_orders_count || 0).toLocaleString("vi-VN");
        const earned = C.formatVND(item.total_commission_earned || 0);
        return `
          <tr>
            <td data-label="Hạng"><strong>#${idx + 1}</strong></td>
            <td data-label="Mã Giới Thiệu"><code>${refCode}</code></td>
            <td data-label="SĐT Zalo CTV" class="font-mono">${zalo}</td>
            <td data-label="Ví Voucher">${vCode}</td>
            <td data-label="Lượt Click">${C.escapeHtml(clicks)}</td>
            <td data-label="Đơn Thành Công">${C.escapeHtml(orders)}</td>
            <td data-label="Tổng Hoa Hồng"><strong class="text-green">${C.escapeHtml(earned)}</strong></td>
          </tr>
        `;
      })
      .join("");
  }

  function applyAffiliateStatsData(data) {
    if (!data || typeof data !== "object") return;
    const cfgObj = data.config && typeof data.config === "object"
      ? data.config
      : (data.affiliate && typeof data.affiliate === "object" ? data.affiliate : (data.default_commission_pct !== undefined ? data : null));
    if (cfgObj) applyAffiliateConfig(cfgObj);

    const summary = (data.summary && typeof data.summary === "object")
      ? data.summary
      : ((data.stats && typeof data.stats === "object") ? data.stats : data);

    const rows = Array.isArray(data.top_referrers)
      ? data.top_referrers
      : Array.isArray(data.leaderboard)
        ? data.leaderboard
        : Array.isArray(data.referrers)
          ? data.referrers
          : Array.isArray(data.accounts)
            ? data.accounts
            : Array.isArray(summary.top_referrers)
              ? summary.top_referrers
              : [];

    const totalAccounts = summary.total_accounts ?? summary.accounts_count ?? rows.length;
    const totalClicks = summary.total_clicks ?? rows.reduce((acc, r) => acc + (Number(r.clicks_count) || 0), 0);
    const totalOrders = summary.total_referred_orders ?? summary.total_orders ?? rows.reduce((acc, r) => acc + (Number(r.referred_orders_count) || 0), 0);
    const totalCommission = summary.total_commission_earned ?? summary.total_commission ?? rows.reduce((acc, r) => acc + (Number(r.total_commission_earned) || 0), 0);

    const setTxt = (id, val) => {
      const el = document.getElementById(id);
      if (el) el.textContent = val;
    };
    setTxt("affSumAccounts", Number(totalAccounts || 0).toLocaleString("vi-VN"));
    setTxt("affSumClicks", Number(totalClicks || 0).toLocaleString("vi-VN"));
    setTxt("affSumOrders", Number(totalOrders || 0).toLocaleString("vi-VN"));
    setTxt("affSumCommission", C.formatVND(totalCommission || 0));

    renderAffiliateLeaderboard(rows);
  }

  async function loadAffiliateStats(preloadedData) {
    const tbody = document.getElementById("adminAffiliateLeaderboardBody");
    if (preloadedData) {
      applyAffiliateStatsData(preloadedData);
      return;
    }
    if (tbody) C.renderSkeletonRows(tbody, 7, 3);
    try {
      const data = await C.adminFetch(`/api/admin/affiliate/stats?t=${Date.now()}`);
      applyAffiliateStatsData(data);
    } catch (err) {
      if (!err.isAuthRedirect && tbody) {
        C.renderEmptyRow(tbody, 7, err.message || "Không thể tải thống kê Affiliate.");
      }
    }
  }

  async function saveAffiliateConfig() {
    if (isReloadingSettings) return;
    const enabled = document.getElementById("affEnabledToggle")?.checked !== false;
    const rawPct = Number(document.getElementById("affDefaultCommissionPct")?.value);
    const rawMinCash = Number(document.getElementById("affMinOrderCashAmount")?.value);

    if (!Number.isFinite(rawPct) || rawPct < 1 || rawPct > 30) {
      C.showToast("Tỷ lệ hoa hồng phải nằm trong khoảng 1% đến 30%!", "error");
      document.getElementById("affDefaultCommissionPct")?.focus();
      return;
    }
    if (!Number.isFinite(rawMinCash) || rawMinCash < 0) {
      C.showToast("Đơn tiền mặt tối thiểu phải lớn hơn hoặc bằng 0đ!", "error");
      document.getElementById("affMinOrderCashAmount")?.focus();
      return;
    }

    const btn = document.getElementById("btnSaveAffiliateConfig");
    const origHtml = btn ? btn.innerHTML : "";
    if (btn) {
      btn.disabled = true;
      btn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Đang lưu...';
    }
    try {
      const data = await C.adminFetch("/api/admin/affiliate/config", {
        method: "POST",
        body: JSON.stringify({
          enabled,
          default_commission_pct: Math.round(rawPct * 100) / 100,
          min_order_cash_amount: Math.round(rawMinCash),
        }),
      });
      applyAffiliateConfig(data.affiliate || data.config || {
        enabled,
        default_commission_pct: rawPct,
        min_order_cash_amount: Math.round(rawMinCash),
      });
      C.showToast(data.msg || "Đã lưu cấu hình Affiliate!", "success");
    } catch (err) {
      if (!err.isAuthRedirect) C.showToast(err.message || "Lỗi lưu cấu hình Affiliate.", "error");
    } finally {
      if (btn && btn.isConnected) {
        btn.disabled = false;
        btn.innerHTML = origHtml;
      }
    }
  }

  // ---------- 4D. Phase 3 Telegram Shop Settings (USDT Rate, Binance Pay ID, Referral %) ----------
  function applyTgShopSettingsData(data) {
    const s = (data && (data.tg_shop_settings || data.settings))
      ? (data.tg_shop_settings || data.settings)
      : (data || {});
    if (s.exchange_rate_usdt !== undefined && s.exchange_rate_usdt !== null) {
      setVal("tgShopExchangeRateUsdt", s.exchange_rate_usdt);
    }
    if (s.binance_pay_id !== undefined && s.binance_pay_id !== null) {
      setVal("tgShopBinancePayId", s.binance_pay_id);
    }
    if (s.referral_percent !== undefined && s.referral_percent !== null) {
      setVal("tgShopReferralPercent", s.referral_percent);
    }
  }

  async function loadTgShopSettings(preloadedData) {
    if (preloadedData) {
      applyTgShopSettingsData(preloadedData);
      return;
    }
    try {
      const data = await C.adminFetch(`/api/admin/config/tg-shop?t=${Date.now()}`);
      applyTgShopSettingsData(data);
    } catch (err) {
      if (!err.isAuthRedirect) C.showToast(err.message || "Không thể tải cấu hình USDT & Telegram Shop.", "error");
    }
  }

  async function saveTgShopSettings() {
    if (isReloadingSettings) return;
    const rawRate = Number(document.getElementById("tgShopExchangeRateUsdt")?.value);
    const payId = (document.getElementById("tgShopBinancePayId")?.value || "").trim();
    const rawRef = Number(document.getElementById("tgShopReferralPercent")?.value);

    if (!Number.isFinite(rawRate) || rawRate < 1000 || rawRate > 1000000) {
      C.showToast("Tỷ giá USDT phải nằm trong khoảng 1.000 đến 1.000.000 VNĐ!", "error");
      document.getElementById("tgShopExchangeRateUsdt")?.focus();
      return;
    }
    if (!Number.isFinite(rawRef) || rawRef < 0 || rawRef > 50) {
      C.showToast("Tỷ lệ hoa hồng giới thiệu phải nằm trong khoảng 0% đến 50%!", "error");
      document.getElementById("tgShopReferralPercent")?.focus();
      return;
    }

    const btn = document.getElementById("btnSaveTgShopSettings");
    const origHtml = btn ? btn.innerHTML : "";
    if (btn) {
      btn.disabled = true;
      btn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Đang lưu...';
    }
    try {
      const data = await C.adminFetch("/api/admin/config/tg-shop", {
        method: "POST",
        body: JSON.stringify({
          exchange_rate_usdt: Math.round(rawRate),
          binance_pay_id: payId,
          referral_percent: Math.round(rawRef * 100) / 100,
        }),
      });
      applyTgShopSettingsData(data);
      C.showToast(data.msg || "Đã lưu cấu hình USDT & Telegram Shop!", "success");
    } catch (err) {
      if (!err.isAuthRedirect) C.showToast(err.message || "Lỗi lưu cấu hình Telegram Shop.", "error");
    } finally {
      if (btn && btn.isConnected) {
        btn.disabled = false;
        btn.innerHTML = origHtml;
      }
    }
  }

  // ---------- 4B. Partner Topup QR ----------
  function fillPartnerTopupFields(partner) {
    gCurrentTopupPartner = partner === "tangtim" ? "tangtim" : "autonhanh";
    const p = gPartnerTopup[gCurrentTopupPartner] || {};
    setVal("topupBankBin", p.bank_bin || "");
    setVal("topupAccountNo", p.account_no || "");
    setVal("topupAccountName", p.account_name || "");
    setVal("topupTransferMemo", p.transfer_memo || "");
    setVal("topupAmountVnd", p.topup_amount_vnd ?? 100000);
    setVal("topupQrImageUrl", p.qr_image_url || "");
  }

  function readCurrentTopupFieldsIntoState() {
    gPartnerTopup[gCurrentTopupPartner] = {
      bank_bin: (document.getElementById("topupBankBin")?.value || "").trim(),
      account_no: (document.getElementById("topupAccountNo")?.value || "").trim(),
      account_name: (document.getElementById("topupAccountName")?.value || "").trim(),
      transfer_memo: (document.getElementById("topupTransferMemo")?.value || "").trim(),
      topup_amount_vnd: Math.max(0, Math.round(Number(document.getElementById("topupAmountVnd")?.value || 100000))),
      qr_image_url: (document.getElementById("topupQrImageUrl")?.value || "").trim(),
    };
  }

  function applyPartnerTopupData(data) {
    const pt = data && data.partner_topup ? data.partner_topup : data;
    if (pt && typeof pt === "object") {
      gPartnerTopup = {
        autonhanh: { ...gPartnerTopup.autonhanh, ...(pt.autonhanh || {}) },
        tangtim: { ...gPartnerTopup.tangtim, ...(pt.tangtim || {}) },
      };
    }
    const sel = document.getElementById("topupPartnerSelect");
    fillPartnerTopupFields(sel ? sel.value : "autonhanh");
  }

  async function loadPartnerTopup(preloadedData) {
    try {
      const data = preloadedData || await C.adminFetch(`/api/admin/partner-topup?t=${Date.now()}`);
      applyPartnerTopupData(data);
    } catch (err) {
      if (!err.isAuthRedirect) C.showToast(err.message || "Không thể tải cấu hình QR nạp.", "error");
    }
  }

  async function savePartnerTopup() {
    readCurrentTopupFieldsIntoState();
    const btn = document.getElementById("btnSavePartnerTopup");
    const origHtml = btn ? btn.innerHTML : "";
    if (btn) {
      btn.disabled = true;
      btn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Đang lưu...';
    }
    try {
      const data = await C.adminFetch("/api/admin/partner-topup", {
        method: "POST",
        body: JSON.stringify({ partner_topup: gPartnerTopup }),
      });
      if (data.partner_topup) gPartnerTopup = data.partner_topup;
      C.showToast(data.msg || "Đã lưu cấu hình QR nạp tiền web mẹ!", "success");
    } catch (err) {
      if (!err.isAuthRedirect) C.showToast(err.message || "Lỗi lưu cấu hình QR nạp.", "error");
    } finally {
      if (btn && btn.isConnected) {
        btn.disabled = false;
        btn.innerHTML = origHtml;
      }
    }
  }

  async function testPartnerTopupQr() {
    readCurrentTopupFieldsIntoState();
    const btn = document.getElementById("btnTestPartnerTopupQr");
    const origHtml = btn ? btn.innerHTML : "";
    if (btn) {
      btn.disabled = true;
      btn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Đang gửi...';
    }
    try {
      const cur = gPartnerTopup[gCurrentTopupPartner] || {};
      const data = await C.adminFetch("/api/admin/partner-topup/test-qr", {
        method: "POST",
        body: JSON.stringify({ partner: gCurrentTopupPartner, ...cur }),
      });
      C.showToast(data.msg || "Đã gửi thử ảnh QR nạp về Telegram!", "success");
    } catch (err) {
      if (!err.isAuthRedirect) C.showToast(err.message || "Gửi thử QR thất bại.", "error");
    } finally {
      if (btn && btn.isConnected) {
        btn.disabled = false;
        btn.innerHTML = origHtml;
      }
    }
  }

  // ---------- 5. Blacklist ----------
  function renderBlacklistTable() {
    const tbody = document.getElementById("blacklistTableBody");
    if (!tbody) return;

    const countBadge = document.getElementById("blacklistCountBadge");
    if (countBadge) countBadge.textContent = `${gBlacklistItems.length} mục`;

    const q = (document.getElementById("blacklistSearchInput")?.value || "").trim().toLowerCase();
    const filtered = gBlacklistItems.filter((item) => {
      if (!q) return true;
      return [item.type, item.value, item.reason]
        .map((x) => String(x || "").toLowerCase())
        .join(" ")
        .includes(q);
    });

    if (filtered.length === 0) {
      C.renderEmptyRow(
        tbody,
        5,
        gBlacklistItems.length === 0
          ? "Danh sách đen hiện đang trống."
          : "Không có mục nào trong Blacklist khớp từ khóa."
      );
      return;
    }

    tbody.innerHTML = filtered
      .map(
        (item) => `
      <tr data-blacklist-id="${C.escapeHtml(item.id)}">
        <td data-label="Loại"><span class="admin-badge badge-red">${C.escapeHtml(String(item.type || "").toUpperCase())}</span></td>
        <td data-label="Giá Trị">
          <div style="display:inline-flex;align-items:center;gap:6px;flex-wrap:wrap;">
            <code>${C.escapeHtml(item.value || "")}</code>
            <button type="button" class="code-copy-btn" data-copy-text="${C.escapeHtml(item.value || "")}" data-copy-msg="Đã sao chép ${C.escapeHtml(item.value || "")}!" title="Sao chép giá trị">
              <i class="fa-regular fa-copy"></i>
            </button>
          </div>
        </td>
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
  }

  function applyBlacklistData(data) {
    const list = Array.isArray(data) ? data : (data && Array.isArray(data.blacklist) ? data.blacklist : []);
    gBlacklistItems = list;
    renderBlacklistTable();
  }

  async function loadBlacklist(preloadedData) {
    const tbody = document.getElementById("blacklistTableBody");
    if (!tbody) return;
    if (preloadedData) {
      applyBlacklistData(preloadedData);
      return;
    }
    C.renderSkeletonRows(tbody, 5, 3);
    try {
      const data = await C.adminFetch("/api/admin/blacklist");
      applyBlacklistData(data);
    } catch (err) {
      if (!err.isAuthRedirect) C.renderEmptyRow(tbody, 5, err.message || "Lỗi tải danh sách đen.");
    }
  }

  async function addBlacklist() {
    const typeEl = document.getElementById("blType") || document.getElementById("blacklistType");
    const valEl = document.getElementById("blValue") || document.getElementById("blacklistValue");
    const reasonEl = document.getElementById("blReason") || document.getElementById("blacklistReason");
    const bType = (typeEl?.value || "phone").trim().toLowerCase();
    const val = (valEl?.value || "").trim();
    const reason = (reasonEl?.value || "").trim();
    if (!val) {
      C.showToast("Vui lòng nhập IP / SĐT / UID cần chặn!", "warning");
      valEl?.focus();
      return;
    }
    const btn = document.getElementById("btnAddBlacklist");
    const origHtml = btn ? btn.innerHTML : "";
    if (btn) {
      btn.disabled = true;
      btn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Đang thêm...';
    }
    try {
      const data = await C.adminFetch("/api/admin/blacklist", {
        method: "POST",
        body: JSON.stringify({ type: bType, value: val, reason }),
      });
      if (valEl) valEl.value = "";
      if (reasonEl) reasonEl.value = "";
      C.showToast(data.msg || "Đã thêm vào danh sách đen!", "success");
      loadBlacklist();
    } catch (err) {
      if (!err.isAuthRedirect) C.showToast(err.message || "Không thể thêm danh sách đen.", "error");
    } finally {
      if (btn && btn.isConnected) {
        btn.disabled = false;
        btn.innerHTML = origHtml;
      }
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
  function applyMarginGuardData(data) {
    const mg = (data && (data.config || data.margin_guard)) || data || {};
    const en = document.getElementById("mgEnabled");
    if (en) en.checked = Boolean(mg.enabled);
    setVal("mgMinMarginPct", mg.min_margin_pct ?? 20);
    const mode = document.getElementById("mgActionMode");
    if (mode) mode.value = mg.action_mode === "auto_pause" ? "auto_pause" : "auto_raise";
    setVal("mgRoundStep", mg.round_step ?? 500);
  }

  async function loadMarginGuard(preloadedData) {
    try {
      const data = preloadedData || await C.adminFetch("/api/admin/margin-guard");
      applyMarginGuardData(data);
    } catch (err) {
      if (!err.isAuthRedirect) C.showToast(err.message || "Không thể tải Margin Guard.", "error");
    }
  }

  async function saveMarginGuard() {
    const btn = document.getElementById("btnSaveMarginGuard");
    const origHtml = btn ? btn.innerHTML : "";
    if (btn) {
      btn.disabled = true;
      btn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Đang lưu...';
    }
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
    } finally {
      if (btn && btn.isConnected) {
        btn.disabled = false;
        btn.innerHTML = origHtml;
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
      box.innerHTML = '<div class="text-emerald"><i class="fa-solid fa-circle-check"></i> Tất cả gói đều đang ở mức lãi an toàn.</div>';
      return;
    }

    box.innerHTML = `
      <div><strong>Đã xử lý ${items.length} gói chạm ngưỡng lỗ:</strong></div>
      <ul class="mg-run-result-list">
        ${items
          .map(
            (i) => `<li class="mg-run-result-item">
              <strong>${C.escapeHtml(i.service)}</strong>
              <span>
                ${i.paused ? '<span class="admin-status-pill status-failed">Tạm khóa gói</span>' : `<span class="admin-status-pill status-completed">Nâng giá → ${C.formatVND(i.salePrice || 0)}</span>`}
                ${i.reason ? `<small class="text-dim"> (${C.escapeHtml(i.reason)})</small>` : ""}
              </span>
            </li>`
          )
          .join("")}
      </ul>
    `;
  }

  async function runMarginGuard() {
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
    } catch (err) {
      if (!err.isAuthRedirect) C.showToast(err.message || "Lỗi chạy Chống lỗ ngược.", "error");
    } finally {
      if (btn && btn.isConnected) {
        btn.disabled = false;
        btn.innerHTML = origHtml;
      }
    }
  }

  async function refreshMotherBalance(partner = "autonhanh") {
    const isTt = partner === "tangtim";
    const btn = document.getElementById(isTt ? "btnRefreshTangTimBalance" : "btnRefreshMotherBalance");
    const origHtml = btn ? btn.innerHTML : "";
    if (btn) {
      btn.disabled = true;
      btn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Đang kiểm tra...';
    }
    const threshEl = document.getElementById("dashMotherMinBalance") || document.getElementById("settingsMotherMinBalance");
    const ttThreshEl = document.getElementById("dashTangTimMinBalance");
    const alertToggleEl = document.getElementById("toggleLowBalanceAlerts");
    const threshold = threshEl ? Number(threshEl.value) : undefined;
    const ttThreshold = ttThreshEl ? Number(ttThreshEl.value) : undefined;
    const payload = {
      partner: isTt ? "tangtim" : "autonhanh",
      low_balance_alert_enabled: alertToggleEl ? Boolean(alertToggleEl.checked) : true,
    };
    if (Number.isFinite(threshold)) payload.min_mother_balance = threshold;
    if (Number.isFinite(ttThreshold)) payload.min_tangtim_balance = ttThreshold;
    try {
      const data = await C.adminFetch("/api/admin/mother-balance/refresh", {
        method: "POST",
        body: JSON.stringify(payload),
      });
      if (isTt) {
        if (data.balance !== null && data.balance !== undefined) {
          const ttText = C.formatVND(data.balance);
          ["balTangTim", "settingsTangTimBalance"].forEach((id) => {
            const el = document.getElementById(id);
            if (el) el.textContent = ttText;
          });
        }
        C.showToast(
          data.low_balance
            ? `Cảnh báo: Số dư TangTim (${C.formatVND(data.balance || 0)}) dưới ngưỡng!`
            : `Số dư TangTim: ${C.formatVND(data.balance || 0)}`,
          data.low_balance ? "warning" : "success"
        );
      } else {
        if (data.balance !== null && data.balance !== undefined) {
          const balText = `${Number(data.balance).toLocaleString("vi-VN")} Xu`;
          ["balAutoNhanh", "settingsMotherBalance"].forEach((id) => {
            const el = document.getElementById(id);
            if (el) el.textContent = balText;
          });
        }
        C.showToast(
          data.low_balance
            ? `Cảnh báo: Số dư AutoNhanh (${Number(data.balance).toLocaleString("vi-VN")} Xu) dưới ngưỡng!`
            : `Số dư AutoNhanh: ${Number(data.balance || 0).toLocaleString("vi-VN")} Xu`,
          data.low_balance ? "warning" : "success"
        );
      }
    } catch (err) {
      if (!err.isAuthRedirect) C.showToast(err.message || "Lỗi kiểm tra số dư Web Mẹ.", "error");
    } finally {
      if (btn && btn.isConnected) {
        btn.disabled = false;
        btn.innerHTML = origHtml;
      }
    }
  }

  // ---------- 7. Telegram, Password, GitHub, Announcement ----------
  async function saveTelegram() {
    const btn = document.getElementById("btnSaveTgConfig");
    const origHtml = btn ? btn.innerHTML : "";
    if (btn) {
      btn.disabled = true;
      btn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Đang lưu...';
    }
    try {
      const data = await C.adminFetch("/api/admin/config/telegram", {
        method: "POST",
        body: JSON.stringify({
          chat_id: (document.getElementById("tgChatId")?.value || "").trim(),
          enabled: true,
        }),
      });
      C.showToast(data.msg || "Lưu cấu hình Telegram thành công!", "success");
    } catch (err) {
      if (!err.isAuthRedirect) C.showToast(err.message || "Lỗi lưu Telegram.", "error");
    } finally {
      if (btn && btn.isConnected) {
        btn.disabled = false;
        btn.innerHTML = origHtml;
      }
    }
  }

  async function testTelegram() {
    const btn = document.getElementById("btnTestTg");
    const origHtml = btn ? btn.innerHTML : "";
    if (btn) {
      btn.disabled = true;
      btn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Đang gửi...';
    }
    try {
      const data = await C.adminFetch("/api/admin/config/telegram/test", { method: "POST" });
      C.showToast(data.msg || "Đã gửi tin nhắn test Telegram!", "success");
    } catch (err) {
      if (!err.isAuthRedirect) C.showToast(err.message || "Lỗi gửi test Telegram.", "error");
    } finally {
      if (btn && btn.isConnected) {
        btn.disabled = false;
        btn.innerHTML = origHtml;
      }
    }
  }

  function renderTelegramWebhookStatus(data) {
    const info = data || {};
    const badgeEl = document.getElementById("tgWebhookStatusBadge");
    const urlEl = document.getElementById("tgWebhookUrlText");

    if (badgeEl) {
      if (!info.token_configured) {
        badgeEl.className = "badge badge-yellow";
        badgeEl.textContent = "Chưa có Bot Token";
      } else if (info.active && info.matches_current_host) {
        badgeEl.className = "badge badge-green";
        badgeEl.textContent = "Đang hoạt động • Bảo mật Secret";
      } else if (info.active && !info.matches_current_host) {
        badgeEl.className = "badge badge-yellow";
        badgeEl.textContent = "Đang trỏ domain khác";
      } else {
        badgeEl.className = "badge";
        badgeEl.textContent = "Chưa kích hoạt Webhook";
      }
    }

    if (urlEl) {
      const webhookUrl = info.url || info.webhook_url || "";
      const rawUser = (info.bot_username || "").trim();
      const botHandle = rawUser ? (rawUser.startsWith("@") ? rawUser : `@${rawUser}`) : "";
      const pendingCount = Number(info.pending_update_count ?? 0);
      const hasSecret = info.secret_configured ?? info.has_secret ?? info.has_secret_token ?? info.secret_enabled;
      const secretText =
        hasSecret === true
          ? "Secret Token: Đã bật"
          : hasSecret === false
            ? "Secret Token: Chưa bật"
            : `Secret Token: ${info.active ? "Đang áp dụng" : "Chờ kích hoạt"}`;

      const parts = [
        `URL: ${C.escapeHtml(webhookUrl || "Chưa thiết lập")}`,
        botHandle ? `Bot: ${C.escapeHtml(botHandle)}` : null,
        C.escapeHtml(secretText),
        `Pending: ${Number.isFinite(pendingCount) ? pendingCount : 0}`,
      ].filter(Boolean);

      let html = `<div>${parts.join(" &bull; ")}</div>`;
      if (info.last_error_message) {
        html += `<div class="text-danger" style="margin-top: 4px;"><i class="fa-solid fa-triangle-exclamation"></i> Cảnh báo Telegram: ${C.escapeHtml(info.last_error_message)}</div>`;
      }
      urlEl.innerHTML = html;
    }
  }

  function renderCustomerBotStatus(info) {
    const data = (info && typeof info === "object") ? info : {};
    const applyBadge = (id, ok) => {
      const el = document.getElementById(id);
      if (!el) return;
      el.textContent = ok ? "Đã cấu hình" : "Chưa cấu hình";
      el.className = `badge-status ${ok ? "badge-green" : "badge-red"}`;
    };
    applyBadge("customerBotOverallBadge", Boolean(data.configured));
    applyBadge("customerBotTokenBadge", Boolean(data.has_token));
    applyBadge("customerBotSecretBadge", Boolean(data.has_webhook_secret));
    const webhookPath = String(data.webhook_path || "/api/telegram/customer-webhook").trim();
    const fullUrl = webhookPath.startsWith("http")
      ? webhookPath
      : `https://dth206.vercel.app${webhookPath.startsWith("/") ? webhookPath : `/${webhookPath}`}`;
    const urlInp = document.getElementById("customerBotWebhookUrl");
    if (urlInp) urlInp.value = fullUrl;
  }

  async function loadTelegramWebhookStatus() {
    const checkBtn = document.getElementById("btnCheckTgWebhookStatus");
    const checkIcon = checkBtn ? checkBtn.querySelector("i") : null;
    if (checkBtn) checkBtn.disabled = true;
    if (checkIcon) checkIcon.classList.add("fa-spin");

    try {
      const data = await C.adminFetch(`/api/admin/telegram/webhook-status?t=${Date.now()}`);
      renderTelegramWebhookStatus(data || {});
    } catch (err) {
      if (!err.isAuthRedirect) {
        const badgeEl = document.getElementById("tgWebhookStatusBadge");
        const urlEl = document.getElementById("tgWebhookUrlText");
        if (badgeEl) {
          badgeEl.className = "badge badge-yellow";
          badgeEl.textContent = "Không thể kiểm tra";
        }
        if (urlEl) {
          urlEl.innerHTML = `<span class="text-danger">${C.escapeHtml(err.message || "Không thể tải trạng thái Webhook Telegram.")}</span>`;
        }
      }
    } finally {
      if (checkBtn && checkBtn.isConnected) checkBtn.disabled = false;
      if (checkIcon && checkIcon.isConnected) checkIcon.classList.remove("fa-spin");
    }
  }

  async function setupTelegramWebhook() {
    const btn = document.getElementById("btnSetupTgWebhook");
    const origHtml = btn ? btn.innerHTML : "";
    if (btn) {
      btn.disabled = true;
      btn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Đang đăng ký Webhook & Menu Lệnh...';
    }
    try {
      const data = await C.adminFetch("/api/admin/telegram/setup-webhook", { method: "POST" });
      C.showToast(data.msg || "Đã kích hoạt Bot Điều Hành 2 Chiều thành công!", "success");
      await loadTelegramWebhookStatus();
    } catch (err) {
      if (!err.isAuthRedirect) {
        C.showToast(err.message || "Lỗi kích hoạt Bot Điều Hành 2 Chiều.", "error");
      }
    } finally {
      if (btn && btn.isConnected) {
        btn.disabled = false;
        btn.innerHTML = origHtml;
      }
    }
  }

  async function changePassword() {
    const pwd = (document.getElementById("newAdminPassword")?.value || "").trim();
    if (!pwd) {
      C.showToast("Vui lòng nhập mật khẩu mới!", "error");
      return;
    }
    const btn = document.getElementById("btnSaveAdminPassword");
    const origHtml = btn ? btn.innerHTML : "";
    if (btn) {
      btn.disabled = true;
      btn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Đang lưu...';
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
    } finally {
      if (btn && btn.isConnected) {
        btn.disabled = false;
        btn.innerHTML = origHtml;
      }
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
      const payload = { repo, branch: "main", sync_enabled: true };
      if (token) payload.token = token;
      const data = await C.adminFetch("/api/admin/github-sync", {
        method: "POST",
        body: JSON.stringify(payload),
      });
      if (data && data.repo) {
        setVal("ghRepo", data.repo);
      }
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

  function updatePopupCharCount() {
    const contentEl = document.getElementById("popupContentInput") || document.getElementById("popup-content");
    const countEl = document.getElementById("popupCharCount");
    if (countEl && contentEl) {
      countEl.textContent = `${contentEl.value.length.toLocaleString("vi-VN")} ký tự`;
    }
  }

  function applyAnnouncementData(res) {
    const ann = (res && (res.data || res.announcement)) ? (res.data || res.announcement) : (res || {});
    const isEnabled = Boolean(ann.enabled);
    const titleVal = String(ann.title ?? "");
    const contentVal = String(ann.content ?? "");
    const tEl = document.getElementById("togglePopupAnnouncement");
    const pActiveEl = document.getElementById("popup-active");
    if (tEl) tEl.checked = isEnabled;
    if (pActiveEl) pActiveEl.checked = isEnabled;
    const titleInput = document.getElementById("popupTitleInput");
    const titleMirror = document.getElementById("popup-title");
    if (titleInput) titleInput.value = titleVal;
    if (titleMirror) titleMirror.value = titleVal;
    const contentInput = document.getElementById("popupContentInput");
    const contentMirror = document.getElementById("popup-content");
    if (contentInput) contentInput.value = contentVal;
    if (contentMirror) contentMirror.value = contentVal;
    const badge = document.getElementById("popupStatusBadge");
    if (badge) {
      badge.textContent = isEnabled ? "ĐANG BẬT" : "ĐÃ TẮT";
      badge.className = `badge-status ${isEnabled ? "badge-green" : "badge-red"}`;
    }
    const updatedEl = document.getElementById("popupLastUpdated");
    const updatedTs = ann.updated_at || ann.last_updated || ann.updated_time || "";
    if (updatedEl) {
      updatedEl.textContent = updatedTs ? C.formatTimeVN(updatedTs) : "Chưa cập nhật";
      updatedEl.dataset.updatedAt = String(updatedTs);
      if (updatedTs) updatedEl.title = String(updatedTs);
    }
    const pTitle = document.getElementById("panelLivePreviewTitle");
    const pContent = document.getElementById("panelLivePreviewContent");
    if (pTitle) pTitle.textContent = titleVal || "THÔNG BÁO TỪ HỆ THỐNG";
    if (pContent) pContent.textContent = contentVal || "Chưa có nội dung thông báo.";
    updatePopupCharCount();
  }

  async function loadAnnouncement(preloadedData) {
    try {
      const res = preloadedData || await C.adminFetch("/api/admin/announcement", { cache: "no-store" });
      applyAnnouncementData(res);
    } catch (err) {
      if (!err.isAuthRedirect) C.showToast(err.message || "Không thể tải Popup Thông Báo.", "error");
    }
  }

  async function saveAnnouncement(action = "save") {
    if (action === "clear" && !confirm("Xóa sạch nội dung Popup Thông Báo và tắt hiển thị?")) return;
    const tEl = document.getElementById("togglePopupAnnouncement") || document.getElementById("popup-active");
    const titleEl = document.getElementById("popupTitleInput") || document.getElementById("popup-title");
    const contentEl = document.getElementById("popupContentInput") || document.getElementById("popup-content");

    const trimmedContent = String(contentEl?.value || "").trim();
    if (action === "save" && Boolean(tEl?.checked) && !trimmedContent) {
      if (tEl) tEl.checked = false;
      const pActiveEl = document.getElementById("popup-active");
      if (pActiveEl) pActiveEl.checked = false;
      const badge = document.getElementById("popupStatusBadge");
      if (badge) {
        badge.textContent = "ĐÃ TẮT";
        badge.className = "badge-status badge-red";
      }
      C.showToast("Không thể bật Popup khi nội dung đang để trống (0 ký tự). Vui lòng nhập nội dung thông báo trước!", "warning");
      contentEl?.focus();
      return;
    }

    const btn =
      action === "clear"
        ? document.getElementById("btnClearPopupAnnouncement")
        : document.getElementById("btnSavePopupAnnouncement");
    const origHtml = btn ? btn.innerHTML : "";
    if (btn) {
      btn.disabled = true;
      btn.innerHTML =
        action === "clear"
          ? '<i class="fa-solid fa-spinner fa-spin" aria-hidden="true"></i> Đang xóa...'
          : '<i class="fa-solid fa-spinner fa-spin" aria-hidden="true"></i> Đang lưu...';
    }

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
        cache: "no-store",
        body: JSON.stringify(payload),
      });
      C.showToast(data.msg || (action === "clear" ? "Đã xóa Popup!" : "Đã lưu Popup Thông Báo!"), "success");
      if (data && (data.data || data.announcement || data.updated_at !== undefined)) {
        applyAnnouncementData(data);
      } else {
        await loadAnnouncement();
      }
    } catch (err) {
      if (!err.isAuthRedirect) C.showToast(err.message || "Lỗi cập nhật Popup Thông Báo.", "error");
    } finally {
      if (btn && btn.isConnected) {
        btn.disabled = false;
        btn.innerHTML = origHtml;
      }
    }
  }

  function initScrollSpy() {
    const nav = document.getElementById("settingsQuickNav");
    if (!nav || !("IntersectionObserver" in window)) return;
    const pills = Array.from(nav.querySelectorAll(".settings-quick-pill"));
    const sectionMap = new Map();

    pills.forEach((pill) => {
      const href = pill.getAttribute("href") || "";
      if (!href.startsWith("#")) return;
      const target = document.getElementById(href.slice(1));
      if (target) sectionMap.set(target, pill);

      pill.addEventListener("click", () => {
        pills.forEach((p) => p.classList.toggle("is-active", p === pill));
      });
    });

    const observer = new IntersectionObserver(
      (entries) => {
        const visible = entries.find((en) => en.isIntersecting);
        if (!visible) return;
        const activePill = sectionMap.get(visible.target);
        if (activePill) {
          pills.forEach((p) => p.classList.toggle("is-active", p === activePill));
        }
      },
      { rootMargin: "-18% 0px -68% 0px", threshold: 0.05 }
    );

    sectionMap.forEach((_, secEl) => observer.observe(secEl));
  }

  function reloadAll() {
    if (gReloadAllPromise) return gReloadAllPromise;
    gReloadAllPromise = (async () => {
      isReloadingSettings = true;
      try {
        const boot = await C.adminFetch("/api/admin/settings-bundle", { timeoutMs: 20000 });
        if (boot && typeof boot === "object") {
          const fallbacks = [];

          if (boot.config !== undefined) applyConfigData({ config: boot.config, bank_api_status: boot.bank_api_status });
          else {
            if (boot.bank_api_status !== undefined) renderBankApiStatus(boot.bank_api_status, null);
            fallbacks.push(loadConfig());
          }

          if (boot.partner_topup !== undefined) applyPartnerTopupData({ partner_topup: boot.partner_topup });
          else fallbacks.push(loadPartnerTopup());

          const svcFlags = boot.services_enabled || boot.flags;
          const svcOrder = boot.services_order || boot.config?.services_order;
          if (svcFlags !== undefined) applyServicesToggleData({ services_enabled: svcFlags, services_order: svcOrder });
          else fallbacks.push(loadServicesToggle());

          if (boot.vip_tiers !== undefined || boot.vip_enabled !== undefined || boot.leaderboard_excluded_phones !== undefined) {
            const vipPayload = (boot.vip_tiers && !Array.isArray(boot.vip_tiers) && typeof boot.vip_tiers === "object")
              ? {
                  ...boot.vip_tiers,
                  leaderboard_excluded_phones:
                    boot.leaderboard_excluded_phones ??
                    boot.vip_tiers.leaderboard_excluded_phones ??
                    boot.config?.leaderboard_excluded_phones,
                }
              : {
                  vip_enabled: boot.vip_enabled,
                  vip_tiers: boot.vip_tiers,
                  leaderboard_excluded_phones:
                    boot.leaderboard_excluded_phones ?? boot.config?.leaderboard_excluded_phones,
                };
            applyVipTiersData(vipPayload);
          } else {
            fallbacks.push(loadVipTiers());
          }

          if (boot.blacklist !== undefined) applyBlacklistData(boot.blacklist);
          else fallbacks.push(loadBlacklist());

          if (boot.margin_guard !== undefined) applyMarginGuardData(boot.margin_guard);
          else fallbacks.push(loadMarginGuard());

          if (boot.announcement !== undefined) applyAnnouncementData(boot.announcement);
          else fallbacks.push(loadAnnouncement());

          if (boot.telegram_webhook !== undefined) {
            renderTelegramWebhookStatus(boot.telegram_webhook || {});
          } else {
            fallbacks.push(loadTelegramWebhookStatus());
          }

          if (boot.customer_bot_status !== undefined) {
            renderCustomerBotStatus(boot.customer_bot_status || {});
          }

          if (boot.tg_shop_settings !== undefined) {
            applyTgShopSettingsData(boot.tg_shop_settings);
          } else {
            fallbacks.push(loadTgShopSettings());
          }

          if (boot.affiliate_stats !== undefined || (boot.affiliate && (boot.affiliate.top_referrers || boot.affiliate.leaderboard || boot.affiliate.summary))) {
            if (boot.affiliate) applyAffiliateConfig(boot.affiliate.config || boot.affiliate);
            applyAffiliateStatsData(boot.affiliate_stats || boot.affiliate);
          } else {
            if (boot.affiliate || boot.config?.affiliate) {
              applyAffiliateConfig(boot.affiliate || boot.config?.affiliate);
            }
            fallbacks.push(loadAffiliateStats());
          }

          if (fallbacks.length > 0) await Promise.all(fallbacks);
          return;
        }
      } catch (err) {
        if (err && err.isAuthRedirect) return;
      }

      await Promise.all([
        loadConfig(),
        loadPartnerTopup(),
        loadServicesToggle(),
        loadVipTiers(),
        loadAffiliateStats(),
        loadTgShopSettings(),
        loadBlacklist(),
        loadMarginGuard(),
        loadAnnouncement(),
        loadTelegramWebhookStatus(),
      ]);
    })().finally(() => {
      isReloadingSettings = false;
      gReloadAllPromise = null;
    });
    return gReloadAllPromise;
  }

  function init() {
    if (gSettingsInited) return;
    gSettingsInited = true;
    initScrollSpy();

    document.querySelectorAll(".btn-toggle-pw").forEach((btn) => {
      btn.addEventListener("click", () => {
        const inp = document.getElementById(btn.dataset.target);
        if (!inp) return;
        const isPw = inp.type === "password";
        inp.type = isPw ? "text" : "password";
        const icon = btn.querySelector("i");
        if (icon) icon.className = isPw ? "fa-regular fa-eye-slash" : "fa-regular fa-eye";
      });
    });

    document.getElementById("btnCopySettingsBankAcc")?.addEventListener("click", () => {
      const val = (document.getElementById("accountNumber")?.value || "").trim();
      if (val) C.copyText(val, `Đã sao chép STK ${val}!`);
    });

    document.getElementById("btnCopyTgChatId")?.addEventListener("click", () => {
      const val = (document.getElementById("tgChatId")?.value || "").trim();
      if (val) C.copyText(val, `Đã sao chép Telegram Chat ID ${val}!`);
    });

    document.getElementById("btnCopyCustomerBotWebhook")?.addEventListener("click", () => {
      const val = (document.getElementById("customerBotWebhookUrl")?.value || "").trim();
      if (val) C.copyText(val, "Đã sao chép Customer Bot Webhook URL!");
    });

    document.getElementById("btnCopyCustomerBotCurl")?.addEventListener("click", () => {
      const val = (document.getElementById("customerBotSetWebhookCmd")?.value || "").trim();
      if (val) C.copyText(val, "Đã sao chép mẫu lệnh setWebhook!");
    });

    document.querySelectorAll(".btn-bin-chip").forEach((chip) => {
      chip.addEventListener("click", () => {
        const binInp = document.getElementById("topupBankBin");
        if (binInp && chip.dataset.bin) {
          binInp.value = chip.dataset.bin;
          binInp.focus();
        }
      });
    });

    document.getElementById("topupPartnerSelect")?.addEventListener("change", (e) => {
      if (isReloadingSettings) return;
      readCurrentTopupFieldsIntoState();
      fillPartnerTopupFields(e.target.value);
    });
    document.getElementById("btnSavePartnerTopup")?.addEventListener("click", savePartnerTopup);
    document.getElementById("btnTestPartnerTopupQr")?.addEventListener("click", testPartnerTopupQr);

    document.getElementById("paymentConfigForm")?.addEventListener("submit", (e) => {
      e.preventDefault();
      savePaymentConfig();
    });
    document.getElementById("btnTestBankConnection")?.addEventListener("click", testBankConnection);

    document.getElementById("btnSaveServicesToggle")?.addEventListener("click", saveServicesToggle);
    ["toggleServiceChungSuc", "toggleServiceHotlike", "toggleServiceLocket", "toggleServiceMxh", "toggleServicePremium", "toggleServiceTop"].forEach((id) => {
      document.getElementById(id)?.addEventListener("change", () => {
        if (isReloadingSettings) return;
        saveServicesToggle();
      });
    });
    document.getElementById("homepageServicesGrid")?.addEventListener("click", (e) => {
      const btn = e.target.closest("[data-svc-move]");
      if (!btn) return;
      const item = btn.closest(".service-toggle-item[data-service-key]");
      const grid = document.getElementById("homepageServicesGrid");
      if (!item || !grid) return;
      if (btn.dataset.svcMove === "up" && item.previousElementSibling) {
        grid.insertBefore(item, item.previousElementSibling);
      } else if (btn.dataset.svcMove === "down" && item.nextElementSibling) {
        grid.insertBefore(item.nextElementSibling, item);
      } else {
        return;
      }
      refreshServicesOrderRanks();
      saveServicesToggle();
    });
    refreshServicesOrderRanks();

    document.getElementById("btnAddVipTierRow")?.addEventListener("click", () => {
      syncVipDomToState();
      const maxSpent = gVipTiers.reduce((m, t) => Math.max(m, Number(t.min_spent) || 0), 0);
      const maxPct = gVipTiers.reduce((m, t) => Math.max(m, Number(t.discount_pct) || 0), 0);
      const nextMin = gVipTiers.length === 0 ? 100000 : maxSpent + 200000;
      const nextPct = gVipTiers.length === 0 ? 5 : Math.min(50, maxPct + 3);
      gVipTiers.push({
        tier: nextPct >= 10 ? "GOLD" : "SILVER",
        name: `VIP Mốc ${gVipTiers.length + 1}`,
        min_spent: nextMin,
        discount_pct: nextPct,
        badge_color: nextPct >= 10 ? "#f59e0b" : "#94a3b8",
      });
      renderVipTiersTable();
      const editor = document.getElementById("vipTiersEditor") || document.getElementById("vipTiersTableBody");
      const nameInputs = editor ? editor.querySelectorAll(".vip-tier-name") : [];
      const lastInput = nameInputs[nameInputs.length - 1];
      if (lastInput) {
        lastInput.focus();
        lastInput.select();
      }
    });

    document.getElementById("vipEnabledToggle")?.addEventListener("change", (e) => {
      if (isReloadingSettings) return;
      gVipEnabled = Boolean(e.target.checked);
      updateVipStatusBadge(gVipEnabled);
      syncVipDomToState();
      if (gVipTiers.length > 0) {
        saveVipTiers();
      }
    });

    document.getElementById("vipTiersForm")?.addEventListener("submit", (e) => {
      e.preventDefault();
      saveVipTiers();
    });

    document.getElementById("affiliateConfigForm")?.addEventListener("submit", (e) => {
      e.preventDefault();
      saveAffiliateConfig();
    });
    document.getElementById("tgShopSettingsForm")?.addEventListener("submit", (e) => {
      e.preventDefault();
      saveTgShopSettings();
    });
    document.getElementById("btnCopyBinancePayId")?.addEventListener("click", () => {
      const val = (document.getElementById("tgShopBinancePayId")?.value || "").trim();
      if (val) C.copyText(val, `Đã sao chép Binance Pay ID ${val}!`);
    });
    document.getElementById("affEnabledToggle")?.addEventListener("change", (e) => {
      if (isReloadingSettings) return;
      updateAffiliateStatusBadge(Boolean(e.target.checked));
      saveAffiliateConfig();
    });
    document.getElementById("btnRefreshAffiliateStats")?.addEventListener("click", () => loadAffiliateStats());

    const handleVipRemove = (e) => {
      const btn = e.target.closest('[data-action="remove-vip-row"]');
      if (!btn) return;
      const idxStr = btn.dataset.removeIdx ?? btn.dataset.vipIdx ?? btn.closest(".vip-tier-row, tr")?.dataset.vipIdx;
      const idx = Number(idxStr);
      if (Number.isInteger(idx) && idx >= 0) {
        syncVipDomToState();
        if (idx < gVipTiers.length) {
          gVipTiers.splice(idx, 1);
          renderVipTiersTable();
        }
      }
    };
    document.getElementById("vipTiersEditor")?.addEventListener("click", handleVipRemove);
    document.getElementById("vipTiersTableBody")?.addEventListener("click", handleVipRemove);

    const syncLivePopupPreview = () => {
      const rawTitle = document.getElementById("popupTitleInput")?.value ?? "";
      const rawContent = document.getElementById("popupContentInput")?.value ?? "";
      const titleMirror = document.getElementById("popup-title");
      const contentMirror = document.getElementById("popup-content");
      if (titleMirror) titleMirror.value = rawTitle;
      if (contentMirror) contentMirror.value = rawContent;
      const pt = document.getElementById("panelLivePreviewTitle");
      const pc = document.getElementById("panelLivePreviewContent");
      if (pt) pt.textContent = rawTitle || "THÔNG BÁO TỪ HỆ THỐNG";
      if (pc) pc.textContent = rawContent || "Chưa có nội dung thông báo.";
      updatePopupCharCount();
    };
    document.getElementById("popupTitleInput")?.addEventListener("input", syncLivePopupPreview);
    document.getElementById("popupContentInput")?.addEventListener("input", syncLivePopupPreview);
    document.getElementById("togglePopupAnnouncement")?.addEventListener("change", (e) => {
      if (isReloadingSettings) return;
      const contentEl = document.getElementById("popupContentInput") || document.getElementById("popup-content");
      let isChecked = Boolean(e.target.checked);
      if (isChecked && !String(contentEl?.value || "").trim()) {
        e.target.checked = false;
        isChecked = false;
        C.showToast("Vui lòng nhập Nội Dung Popup trước khi bật trạng thái ĐANG BẬT!", "warning");
        contentEl?.focus();
      }
      const pActiveEl = document.getElementById("popup-active");
      if (pActiveEl) pActiveEl.checked = isChecked;
      const badge = document.getElementById("popupStatusBadge");
      if (badge) {
        badge.textContent = isChecked ? "ĐANG BẬT" : "ĐÃ TẮT";
        badge.className = `badge-status ${isChecked ? "badge-green" : "badge-red"}`;
      }
    });

    document.getElementById("blacklistForm")?.addEventListener("submit", (e) => {
      e.preventDefault();
      addBlacklist();
    });
    document.getElementById("blacklistSearchInput")?.addEventListener("input", () => {
      clearTimeout(gBlacklistTimer);
      gBlacklistTimer = setTimeout(renderBlacklistTable, 160);
    });
    document.getElementById("blacklistTableBody")?.addEventListener("click", (e) => {
      const btn = e.target.closest('[data-action="delete-blacklist"]');
      if (btn) deleteBlacklist(btn.dataset.blacklistId);
    });

    document.getElementById("marginGuardForm")?.addEventListener("submit", (e) => {
      e.preventDefault();
      saveMarginGuard();
    });
    document.getElementById("btnRunMarginGuard")?.addEventListener("click", runMarginGuard);
    document.getElementById("btnRefreshMotherBalance")?.addEventListener("click", () => refreshMotherBalance("autonhanh"));
    document.getElementById("btnRefreshTangTimBalance")?.addEventListener("click", () => refreshMotherBalance("tangtim"));

    document.getElementById("telegramConfigForm")?.addEventListener("submit", (e) => {
      e.preventDefault();
      saveTelegram();
    });
    document.getElementById("btnTestTg")?.addEventListener("click", testTelegram);
    document.getElementById("btnSetupTgWebhook")?.addEventListener("click", setupTelegramWebhook);
    document.getElementById("btnCheckTgWebhookStatus")?.addEventListener("click", loadTelegramWebhookStatus);
    document.getElementById("btnSaveAdminPassword")?.addEventListener("click", changePassword);
    document.getElementById("btnSaveGhConfig")?.addEventListener("click", saveGithubSync);

    document.getElementById("popupAnnouncementForm")?.addEventListener("submit", (e) => {
      e.preventDefault();
      saveAnnouncement("save");
    });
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

    ["btnCloseAdminPopupPreview", "btnCloseAdminPopupPreviewFooter"].forEach((id) => {
      document.getElementById(id)?.addEventListener("click", () => C.closeModal("modalAdminPopupPreview"));
    });
    const previewModal = document.getElementById("modalAdminPopupPreview");
    previewModal?.addEventListener("click", (e) => {
      if (e.target === previewModal) C.closeModal(previewModal);
    });

    // Trang cấu hình chỉ tải 1 lần khi mở trang hoặc khi Admin chủ động bấm làm mới
    // (không chạy auto-polling qua đêm và không ghi đè form khi Admin đang gõ).
    reloadAll();
  }

  // Module dùng chung cho các trang đã tách cấu hình về "một nơi duy nhất":
  // settings (5 tab) · homepage (Bật/tắt dịch vụ + Popup) · firewall (Blacklist) · telegram_broadcast (Bot Admin)
  C.registerPage(["settings", "homepage", "firewall", "telegram_broadcast"], init);
})();
