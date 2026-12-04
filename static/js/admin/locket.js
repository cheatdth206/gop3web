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
                ${
                  user && !isPendingGiftTarget
                    ? `<button type="button" class="btn-sm btn-reup-gold" data-action="reup-gold" data-username="${C.escapeHtml(user)}" data-order-code="${C.escapeHtml(oid)}"><i class="fa-solid fa-rotate-right"></i> Lên Lại Gold</button>
                       <button type="button" class="btn-sm btn-accept" data-action="quick-grant" data-username="${C.escapeHtml(user)}" data-order-code="${C.escapeHtml(oid)}"><i class="fa-solid fa-crown"></i> Kích Hoạt</button>`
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

  async function reupGold(username, oid, btn) {
    if (!confirm(`Xác nhận LÊN LẠI GOLD VIP cho @${username} (Đơn #${oid})?`)) return;
    const origHtml = btn ? btn.innerHTML : "";
    if (btn) {
      btn.disabled = true;
      btn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i>';
    }
    try {
      const data = await C.adminFetch("/api/admin/locket/reup-gold", {
        method: "POST",
        body: JSON.stringify({ username, order_id: oid }),
      });
      C.showToast(data.msg || `Đã lên lại Gold cho @${username}!`, "success");
      loadOrders();
    } catch (err) {
      if (!err.isAuthRedirect) C.showToast(err.message || "Lỗi lên lại Gold.", "error");
    } finally {
      if (btn && btn.isConnected) {
        btn.disabled = false;
        btn.innerHTML = origHtml;
      }
    }
  }

  async function quickGrantGold(username, oid, btn) {
    if (!confirm(`Xác nhận kích hoạt Gold ngay cho @${username}?`)) return;
    const origHtml = btn ? btn.innerHTML : "";
    if (btn) {
      btn.disabled = true;
      btn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i>';
    }
    try {
      const data = await C.adminFetch("/api/admin/locket/manual-grant", {
        method: "POST",
        body: JSON.stringify({ username, order_id: oid }),
      });
      C.showToast(data.msg || `Đã kích hoạt Gold cho @${username}!`, "success");
      loadOrders();
    } catch (err) {
      if (!err.isAuthRedirect) C.showToast(err.message || "Kích hoạt Gold thất bại.", "error");
    } finally {
      if (btn && btn.isConnected) {
        btn.disabled = false;
        btn.innerHTML = origHtml;
      }
    }
  }

  async function handleManualGrantGold() {
    const inp = document.getElementById("manualLocketUser");
    const username = (inp?.value || "").trim();
    if (!username) {
      C.showToast("Vui lòng nhập Username Locket!", "error");
      inp?.focus();
      return;
    }
    const btn = document.getElementById("btnManualGrantGold");
    const origHtml = btn ? btn.innerHTML : "";
    if (btn) {
      btn.disabled = true;
      btn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Đang kích hoạt...';
    }
    try {
      const data = await C.adminFetch("/api/admin/locket/manual-grant", {
        method: "POST",
        body: JSON.stringify({ username }),
      });
      C.showToast(data.msg || `Đã kích hoạt Gold cho @${username}!`, "success");
      if (inp) inp.value = "";
    } catch (err) {
      if (!err.isAuthRedirect) C.showToast(err.message || "Lỗi kích hoạt Gold.", "error");
    } finally {
      if (btn && btn.isConnected) {
        btn.disabled = false;
        btn.innerHTML = origHtml;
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

  function autoParseSmartRawToken(raw) {
    if (!raw || !raw.trim()) return;
    const text = raw.trim();
    let fetchToken = "";
    let appTrans = "";
    let transId = "";
    let prodId = "";
    let rcBearer = "";

    const mFt = text.match(/["']fetch_token["']\s*[:=]\s*["']([A-Za-z0-9_\-\.\r\n\s]+)["']/i);
    if (mFt) fetchToken = mFt[1].replace(/[\s\r\n]+/g, "");

    const mAt = text.match(/["']app_transaction["']\s*[:=]\s*["']([A-Za-z0-9_\-\.\r\n\s]+)["']/i);
    if (mAt) appTrans = mAt[1].replace(/[\s\r\n]+/g, "");

    const mTi = text.match(/["']?transaction_id["']?\s*[:=]\s*["']?([0-9]+)["']?/i);
    if (mTi) transId = mTi[1];

    const mPi = text.match(/["']?product_id["']?\s*[:=]\s*["']([A-Za-z0-9_\-\.]+)["']/i);
    if (mPi) prodId = mPi[1];

    const mBearer = text.match(/[Aa]uthorization:\s*(Bearer\s+appl_[A-Za-z0-9_]+)/i);
    if (mBearer) rcBearer = mBearer[1].trim();

    if (!fetchToken || !appTrans) {
      try {
        const jsonMatch = text.match(/(\{[\s\S]*\})/);
        if (jsonMatch) {
          const sanitized = jsonMatch[1].replace(/"([^"\\]*(?:\\.[^"\\]*)*)"/g, (_, str) => {
            return '"' + str.replace(/[\r\n\t]+/g, "") + '"';
          });
          const obj = JSON.parse(sanitized);
          if (obj && typeof obj === "object") {
            if (!fetchToken && obj.fetch_token) fetchToken = String(obj.fetch_token).replace(/[\s\r\n]+/g, "");
            if (!appTrans && obj.app_transaction) appTrans = String(obj.app_transaction).replace(/[\s\r\n]+/g, "");
            if (!transId && obj.transaction_id) transId = String(obj.transaction_id);
            if (!prodId && obj.product_id) prodId = String(obj.product_id);
          }
        }
      } catch (_) {}
    }

    if (!fetchToken || !appTrans) {
      const cleanOneLine = text.replace(/[\s\r\n]+/g, "");
      const jwts = cleanOneLine.match(/eyJ[A-Za-z0-9_\-]+\.eyJ[A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]+/g) || [];
      if (jwts.length >= 2) {
        if (!fetchToken) fetchToken = jwts[0];
        if (!appTrans) appTrans = jwts[1];
      } else if (jwts.length === 1 && !fetchToken) {
        fetchToken = jwts[0];
      }
    }

    if (fetchToken) {
      const fEl = document.getElementById("newTokenFetch");
      if (fEl) fEl.value = fetchToken;
      const b = document.getElementById("badgeFetchStatus");
      if (b) b.innerHTML = `<span style="color:#34d399;font-weight:700;"><i class="fa-solid fa-check"></i> Đã bóc tách (${fetchToken.length} ký tự)</span>`;
    }
    if (appTrans) {
      const aEl = document.getElementById("newTokenAppTrans");
      if (aEl) aEl.value = appTrans;
      const b = document.getElementById("badgeAppTransStatus");
      if (b) b.innerHTML = `<span style="color:#34d399;font-weight:700;"><i class="fa-solid fa-check"></i> Đã bóc tách (${appTrans.length} ký tự)</span>`;
    }
    if (transId) {
      const tEl = document.getElementById("newTokenTransId");
      if (tEl) tEl.value = transId;
    }
    if (prodId) {
      const pEl = document.getElementById("newTokenProductId");
      if (pEl) pEl.value = prodId;
    }
    if (rcBearer) {
      const rEl = document.getElementById("locketRevenueCatBearer");
      if (rEl) rEl.value = rcBearer;
    }

    const nameInput = document.getElementById("newTokenName");
    if (nameInput && (!nameInput.value || nameInput.value.startsWith("Token StoreKit"))) {
      nameInput.value = `Token StoreKit 2 (${prodId || "1 Tháng"} - #${transId || "VIP"})`;
    }

    const statusBox = document.getElementById("smartParseStatus");
    if (statusBox) {
      statusBox.style.display = "block";
      if (fetchToken && appTrans) {
        statusBox.style.background = "rgba(16,185,129,0.15)";
        statusBox.style.color = "#34d399";
        statusBox.style.border = "1px solid rgba(16,185,129,0.35)";
        statusBox.innerHTML = `<i class="fa-solid fa-circle-check"></i> <strong>Bóc tách thành công!</strong> Fetch (${fetchToken.length} ký tự) & AppTrans (${appTrans.length} ký tự).`;
      } else if (fetchToken || appTrans) {
        statusBox.style.background = "rgba(234,179,8,0.15)";
        statusBox.style.color = "#fde047";
        statusBox.style.border = "1px solid rgba(234,179,8,0.35)";
        statusBox.innerHTML = '<i class="fa-solid fa-circle-info"></i> Đã nhận diện được 1 Token. Vui lòng kiểm tra trường còn lại.';
      } else {
        statusBox.style.background = "rgba(239,68,68,0.15)";
        statusBox.style.color = "#f87171";
        statusBox.style.border = "1px solid rgba(239,68,68,0.35)";
        statusBox.innerHTML = '<i class="fa-solid fa-triangle-exclamation"></i> Không thể nhận diện Token từ nội dung đã dán.';
      }
    }
  }

  async function loadTokens() {
    const tbody = document.getElementById("locketTokensTableBody");
    if (!tbody) return;
    C.renderSkeletonRows(tbody, 5, 3);
    try {
      const data = await C.adminFetch("/api/admin/locket/tokens");
      const tokens = Array.isArray(data.tokens) ? data.tokens : [];
      if (tokens.length === 0) {
        C.renderEmptyRow(tbody, 5, "Chưa có bộ token StoreKit 2 nào trong hệ thống.");
        return;
      }

      tbody.innerHTML = tokens
        .map((t) => {
          const tid = String(t.id || "");
          return `
            <tr data-token-id="${C.escapeHtml(tid)}">
              <td data-label="Tên Token"><strong>${C.escapeHtml(t.name)}</strong><br><small class="text-dim">ID: ${C.escapeHtml(tid)}</small></td>
              <td data-label="Product ID"><code>${C.escapeHtml(t.product_id || "-")}</code></td>
              <td data-label="Thời Hạn">${C.escapeHtml(t.days_text || t.status_text || "-")}</td>
              <td data-label="Trạng Thái">${t.active ? '<span class="admin-badge badge-green">Hoạt Động</span>' : '<span class="admin-badge badge-red">Tắt</span>'}</td>
              <td data-label="Thao Tác">
                <div class="action-buttons-cell">
                  <button type="button" class="btn-sm btn-push" data-action="test-token" data-token-id="${C.escapeHtml(tid)}"><i class="fa-solid fa-vial"></i> Test</button>
                  <button type="button" class="btn-sm btn-accept" data-action="toggle-token" data-token-id="${C.escapeHtml(tid)}"><i class="fa-solid fa-power-off"></i></button>
                  <button type="button" class="btn-sm btn-delete" data-action="delete-token" data-token-id="${C.escapeHtml(tid)}"><i class="fa-solid fa-trash"></i></button>
                </div>
              </td>
            </tr>
          `;
        })
        .join("");
    } catch (err) {
      if (!err.isAuthRedirect) C.renderEmptyRow(tbody, 5, err.message || "Lỗi tải danh sách token.");
    }
  }

  async function handleAddToken() {
    const rawInput = document.getElementById("smartRawInput");
    if (rawInput && rawInput.value.trim()) autoParseSmartRawToken(rawInput.value);

    const name = (document.getElementById("newTokenName")?.value || "").trim();
    const fetchToken = (document.getElementById("newTokenFetch")?.value || "").trim();
    const appTrans = (document.getElementById("newTokenAppTrans")?.value || "").trim();
    const transId = (document.getElementById("newTokenTransId")?.value || "570002518164026").trim();
    const prodId = (document.getElementById("newTokenProductId")?.value || "locket_199_1m").trim();
    const rawText = (rawInput?.value || "").trim();

    if (!fetchToken && !rawText) {
      C.showToast("Vui lòng dán nội dung Token hoặc Request vào ô bóc tách!", "error");
      return;
    }

    const btn = document.getElementById("btnSaveNewToken");
    const origHtml = btn ? btn.innerHTML : "";
    if (btn) {
      btn.disabled = true;
      btn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Đang lưu...';
    }
    try {
      const data = await C.adminFetch("/api/admin/locket/tokens/add", {
        method: "POST",
        body: JSON.stringify({
          name: name || "Token mới (StoreKit 2)",
          fetch_token: fetchToken,
          app_transaction: appTrans,
          transaction_id: transId,
          product_id: prodId,
          raw: rawText,
        }),
      });
      C.showToast(data.msg || "Thêm và kích hoạt token thành công!", "success");
      C.closeModal("addTokenModal");
      if (rawInput) rawInput.value = "";
      ["newTokenName", "newTokenFetch", "newTokenAppTrans"].forEach((id) => {
        const el = document.getElementById(id);
        if (el) el.value = "";
      });
      const statusBox = document.getElementById("smartParseStatus");
      if (statusBox) statusBox.style.display = "none";
      loadTokens();
    } catch (err) {
      if (!err.isAuthRedirect) C.showToast(err.message || "Không thể thêm token.", "error");
    } finally {
      if (btn && btn.isConnected) {
        btn.disabled = false;
        btn.innerHTML = origHtml;
      }
    }
  }

  async function handleSaveAdvanced() {
    const rc = (document.getElementById("locketRevenueCatBearer")?.value || "").trim();
    const fb = (document.getElementById("locketFirebaseAppCheck")?.value || "").trim();
    const lb = (document.getElementById("adv_locket_bearer")?.value || "").trim();
    try {
      const data = await C.adminFetch("/api/admin/locket/tokens/advanced", {
        method: "POST",
        body: JSON.stringify({
          revenuecat_bearer: rc,
          firebase_appcheck: fb,
          locket_bearer: lb,
        }),
      });
      C.showToast(data.msg || "Lưu Advanced Tokens thành công!", "success");
    } catch (err) {
      if (!err.isAuthRedirect) C.showToast(err.message || "Lỗi lưu Advanced Tokens.", "error");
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
      if (data.token && document.getElementById("adv_locket_bearer")) {
        document.getElementById("adv_locket_bearer").value = data.token;
      }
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
      if (data.locket_bearer && document.getElementById("adv_locket_bearer")) {
        document.getElementById("adv_locket_bearer").value = data.locket_bearer;
      }
      if (data.firebase_appcheck && document.getElementById("locketFirebaseAppCheck")) {
        document.getElementById("locketFirebaseAppCheck").value = data.firebase_appcheck;
      }
      if (rawEl) rawEl.value = "";
      C.showToast(data.msg || "Đã bóc tách và lưu Token Locket thành công!", "success");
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
      const apiTokens = cfg.api_tokens || {};
      const rcEl = document.getElementById("locketRevenueCatBearer");
      const fbEl = document.getElementById("locketFirebaseAppCheck");
      const lbEl = document.getElementById("adv_locket_bearer");
      if (rcEl) rcEl.value = apiTokens.revenuecat_bearer || "";
      if (fbEl) fbEl.value = apiTokens.firebase_appcheck || "";
      if (lbEl) lbEl.value = apiTokens.locket_bearer || "";

      const prices = cfg.locket_packages || cfg.prices || {};
      const pNo = document.getElementById("locketPriceNoDns");
      const pWith = document.getElementById("locketPriceWithDns");
      if (pNo && prices.no_dns?.price !== undefined) pNo.value = prices.no_dns.price;
      if (pWith && prices.with_dns?.price !== undefined) pWith.value = prices.with_dns.price;
    } catch (err) {
      if (!err.isAuthRedirect) C.showToast(err.message || "Không thể tải cấu hình Locket.", "error");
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
    document.getElementById("btnManualGrantGold")?.addEventListener("click", handleManualGrantGold);
    document.getElementById("btnSaveLocketPrices")?.addEventListener("click", saveLocketPrices);
    document.getElementById("btnAddTokenSetModalBtn")?.addEventListener("click", () => C.openModal("addTokenModal"));
    document.getElementById("btnSaveNewToken")?.addEventListener("click", handleAddToken);
    document.getElementById("btnSaveLocketAdvanced")?.addEventListener("click", handleSaveAdvanced);
    document.getElementById("btn_locket_login")?.addEventListener("click", handleLocketLogin);
    document.getElementById("btnImportLocketRaw")?.addEventListener("click", handleImportRaw);

    const rawInput = document.getElementById("smartRawInput");
    if (rawInput) rawInput.addEventListener("input", () => autoParseSmartRawToken(rawInput.value));

    document.getElementById("btnPasteRawToken")?.addEventListener("click", async () => {
      try {
        const text = await navigator.clipboard.readText();
        if (text && rawInput) {
          rawInput.value = text;
          autoParseSmartRawToken(text);
          C.showToast("Đã dán và tự động bóc tách token!", "success");
        }
      } catch (_) {
        rawInput?.focus();
      }
    });

    getTbody()?.addEventListener("click", (e) => {
      const btn = e.target.closest("[data-action]");
      if (!btn || btn.disabled) return;
      const action = btn.dataset.action;
      const user = btn.dataset.username || "";
      const oid = btn.dataset.orderCode || "";
      if (action === "reup-gold" && user) reupGold(user, oid, btn);
      else if (action === "quick-grant" && user) quickGrantGold(user, oid, btn);
    });

    document.getElementById("locketTokensTableBody")?.addEventListener("click", async (e) => {
      const btn = e.target.closest("[data-action]");
      if (!btn || btn.disabled) return;
      const tid = btn.dataset.tokenId;
      const action = btn.dataset.action;
      if (!tid) return;

      if (action === "test-token") {
        try {
          const data = await C.adminFetch("/api/admin/locket/tokens/test", {
            method: "POST",
            body: JSON.stringify({ id: tid }),
          });
          C.showToast(data.msg || "Token hợp lệ và hoạt động tốt!", "success");
        } catch (err) {
          if (!err.isAuthRedirect) C.showToast(err.message || "Token lỗi.", "error");
        }
      } else if (action === "toggle-token") {
        try {
          await C.adminFetch("/api/admin/locket/tokens/toggle", {
            method: "POST",
            body: JSON.stringify({ id: tid }),
          });
          C.showToast("Đã thay đổi trạng thái token!", "success");
          loadTokens();
        } catch (err) {
          if (!err.isAuthRedirect) C.showToast(err.message || "Lỗi cập nhật token.", "error");
        }
      } else if (action === "delete-token") {
        if (!confirm("Bạn có chắc chắn muốn XÓA bộ token này?")) return;
        try {
          await C.adminFetch("/api/admin/locket/tokens/delete", {
            method: "POST",
            body: JSON.stringify({ id: tid }),
          });
          C.showToast("Đã xóa token!", "success");
          loadTokens();
        } catch (err) {
          if (!err.isAuthRedirect) C.showToast(err.message || "Lỗi xóa token.", "error");
        }
      }
    });

    window.openAddTokenModal = () => C.openModal("addTokenModal");
    window.closeAddTokenModal = () => C.closeModal("addTokenModal");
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
    C.registerReloadHandler(() => Promise.all([loadOrders(), loadConfig(), loadTokens()]));
    Promise.all([loadOrders(), loadConfig(), loadTokens()]);
  }

  C.registerPage("locket", init);
})();
