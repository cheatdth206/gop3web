/* ==========================================================================
   DTH ADMIN — DIGITAL STOCK VAULT & TELEGRAM WALLET (/admin/stock-vault)
   Uses window.adminFetch, AdminCore modals/toasts, 0 hardcoded colors.
   ========================================================================== */
(function (global) {
  "use strict";

  let gCategories = [];
  let gProducts = [];
  let gUsers = [];
  let gActiveTab = "products";

  const $ = (id) => document.getElementById(id);
  const esc = (v) => (global.escapeHtml ? global.escapeHtml(v) : String(v ?? ""));
  const fmtVnd = (v) => (global.formatVND ? global.formatVND(v) : `${Math.round(Number(v || 0)).toLocaleString("vi-VN")}đ`);
  const toast = (msg, type = "info") => (global.showToast ? global.showToast(msg, type) : alert(msg));

  function switchTab(tabKey) {
    gActiveTab = tabKey || "products";
    document.querySelectorAll("#svTabPills .status-pill").forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.svTab === gActiveTab);
    });
    document.querySelectorAll(".sv-tab-pane").forEach((pane) => {
      pane.classList.toggle("active", pane.id === `svTab-${gActiveTab}`);
    });
    if (gActiveTab === "tg_orders") loadTgOrders();
    if (gActiveTab === "preorders") loadPreorders();
    if (gActiveTab === "usdt") loadUsdtDeposits();
    if (gActiveTab === "users") loadUsers();
  }

  function populateCategorySelects() {
    const prodCatSel = $("svProdCatId");
    if (prodCatSel) {
      prodCatSel.innerHTML = gCategories
        .map((c) => `<option value="${c.id}">#${c.id} — ${esc(c.name_vi)}</option>`)
        .join("");
    }
    const impProdSel = $("svImportProductSelect");
    if (impProdSel) {
      const prevVal = impProdSel.value;
      if (!gProducts.length) {
        impProdSel.innerHTML = `<option value="">-- Chưa có sản phẩm --</option>`;
      } else {
        impProdSel.innerHTML = gProducts
          .map(
            (p) =>
              `<option value="${p.id}">#${p.id} — ${esc(p.name_vi)} (Tồn: ${p.stock} | ${fmtVnd(p.price_vnd)})</option>`
          )
          .join("");
        if (prevVal && gProducts.some((p) => String(p.id) === String(prevVal))) {
          impProdSel.value = prevVal;
        } else {
          impProdSel.selectedIndex = 0;
        }
      }
    }
  }

  function renderOverview(data) {
    const st = data.stats || {};
    if ($("svStatAvail")) $("svStatAvail").textContent = String(st.available_stock_count ?? 0);
    if ($("svStatSoldSub")) $("svStatSoldSub").textContent = `Đã bán: ${st.sold_stock_count ?? 0} mục`;
    if ($("svStatProds")) $("svStatProds").textContent = String(st.products_count ?? 0);
    if ($("svStatCatsSub")) $("svStatCatsSub").textContent = `${st.categories_count ?? 0} danh mục`;
    if ($("svStatPending")) {
      $("svStatPending").textContent = `${st.pending_preorders_count ?? 0} / ${st.pending_usdt_count ?? 0}`;
    }
    if ($("svStatWalletTotal")) $("svStatWalletTotal").textContent = fmtVnd(st.total_wallet_balance_vnd || 0);
    if ($("svStatUsersSub")) {
      $("svStatUsersSub").textContent = `${st.wallet_users_count ?? 0} người dùng • ${st.partners_count ?? 0} đại lý`;
    }

    const cfg = data.settings || {};
    if ($("svSetRateUsdt")) $("svSetRateUsdt").value = String(cfg.exchange_rate_usdt ?? 25500);
    if ($("svSetBinancePayId")) $("svSetBinancePayId").value = String(cfg.binance_pay_id ?? "");
    if ($("svSetRefPct")) $("svSetRefPct").value = String(cfg.referral_percent ?? 5);

    gCategories = Array.isArray(data.categories) ? data.categories : [];
    gProducts = Array.isArray(data.products) ? data.products : [];
    populateCategorySelects();
    renderCategoriesTable();
    renderProductsTable();
  }

  function renderCategoriesTable() {
    const tbody = $("svCategoriesBody");
    if (!tbody) return;
    if (!gCategories.length) {
      global.renderEmptyRow(tbody, 8, "Chưa có danh mục nào.");
      return;
    }
    tbody.innerHTML = gCategories
      .map((c) => {
        const stBadge = c.is_active
          ? `<span class="admin-badge badge-completed">Đang bán</span>`
          : `<span class="admin-badge badge-cancelled">Đang ẩn</span>`;
        return `
          <tr>
            <td class="font-mono">#${c.id}</td>
            <td><strong>${esc(c.name_vi)}</strong></td>
            <td>${esc(c.name_en)}</td>
            <td>${esc(c.name_zh)}</td>
            <td class="tabular-nums">${c.sort_order}</td>
            <td class="tabular-nums">${c.product_count ?? 0} SP / <strong>${c.total_stock ?? 0}</strong> tồn</td>
            <td>${stBadge}</td>
            <td>
              <div class="sv-actions-inline">
                <button type="button" class="btn-sm btn-push" data-sv-edit-cat="${c.id}"><i class="fa-solid fa-pen"></i> Sửa</button>
                <button type="button" class="btn-sm btn-delete" data-sv-del-cat="${c.id}"><i class="fa-solid fa-trash"></i></button>
              </div>
            </td>
          </tr>
        `;
      })
      .join("");
  }

  function renderProductsTable() {
    const tbody = $("svProductsBody");
    if (!tbody) return;
    if (!gProducts.length) {
      global.renderEmptyRow(tbody, 8, "Chưa có sản phẩm kho số nào. Bấm 'Thêm Sản Phẩm' để bắt đầu.");
      return;
    }
    const catMap = {};
    gCategories.forEach((c) => {
      catMap[c.id] = c.name_vi;
    });
    tbody.innerHTML = gProducts
      .map((p) => {
        const stBadge = p.is_active
          ? `<span class="admin-badge badge-completed">Đang bán</span>`
          : `<span class="admin-badge badge-cancelled">Tạm ẩn</span>`;
        const stockCls = Number(p.stock || 0) > 0 ? "text-emerald" : "text-danger";
        return `
          <tr>
            <td class="font-mono">#${p.id}</td>
            <td>
              <strong>${esc(p.name_vi)}</strong>
              ${p.premium_service_key ? `<div><span class="admin-badge badge-completed font-mono" title="Tự động nhả tài khoản cho Chợ Premium">🔗 Premium: ${esc(p.premium_service_key)}</span></div>` : ""}
              <small class="sv-sub-note">${esc(p.warranty_desc || "")}</small>
            </td>
            <td>${esc(catMap[p.category_id] || `#${p.category_id}`)}</td>
            <td class="col-nowrap">
              <strong class="text-gold tabular-nums">${fmtVnd(p.price_vnd)}</strong>
              <small class="sv-sub-note tabular-nums">≈ $${Number(p.price_usdt || 0).toFixed(2)} USDT</small>
            </td>
            <td class="tabular-nums"><strong class="${stockCls}">${p.stock ?? 0}</strong></td>
            <td class="tabular-nums">${p.sold_count ?? 0}</td>
            <td>${stBadge}</td>
            <td>
              <div class="sv-actions-inline">
                <button type="button" class="btn-sm btn-push" data-sv-focus-import="${p.id}" title="Chọn để nạp kho"><i class="fa-solid fa-upload"></i> Nạp</button>
                <button type="button" class="btn-sm btn-secondary" data-sv-export-prod="${p.id}" title="Tải tồn kho .txt"><i class="fa-solid fa-download"></i> .txt</button>
                <button type="button" class="btn-sm btn-push" data-sv-edit-prod="${p.id}" title="Chỉnh sửa"><i class="fa-solid fa-pen"></i></button>
                <button type="button" class="btn-sm btn-delete" data-sv-del-prod="${p.id}" title="Xóa"><i class="fa-solid fa-trash"></i></button>
              </div>
            </td>
          </tr>
        `;
      })
      .join("");
  }

  async function loadOverview() {
    try {
      const data = await global.adminFetch("/api/admin/stock-vault/overview");
      renderOverview(data);
    } catch (err) {
      toast(`Không thể tải dữ liệu kho số: ${err.message}`, "error");
    }
  }

  async function loadTgOrders() {
    const tbody = $("svTgOrdersBody");
    if (!tbody) return;
    tbody.innerHTML = `<tr><td colspan="8" class="text-center text-muted">Đang tải danh sách đơn Telegram...</td></tr>`;
    const status = $("svTgOrderFilter")?.value || "ALL";
    const q = ($("svTgOrderSearch")?.value || "").trim();
    const params = new URLSearchParams({ status, q, limit: "120" });
    try {
      const data = await global.adminFetch(`/api/admin/stock-vault/telegram-orders?${params.toString()}`);
      const st = data.stats || {};
      if ($("svTgStatTotal")) $("svTgStatTotal").textContent = String(st.total || 0);
      if ($("svTgStatWaiting")) $("svTgStatWaiting").textContent = String(st.paid_waiting || 0);
      if ($("svTgStatCompleted")) $("svTgStatCompleted").textContent = String(st.completed || 0);
      if ($("svTgStatRevenue")) $("svTgStatRevenue").textContent = fmtVnd(st.revenue_vnd || 0);
      const rows = data.orders || [];
      if (!rows.length) {
        tbody.innerHTML = `<tr><td colspan="8" class="text-center text-muted">Chưa có đơn mua qua Telegram khớp bộ lọc.</td></tr>`;
        return;
      }
      tbody.innerHTML = rows
        .map((o) => {
          const stUp = String(o.status || "").toUpperCase();
          let badge = `<span class="badge badge-gray">${esc(stUp)}</span>`;
          if (stUp === "COMPLETED" || stUp === "DONE" || stUp === "SUCCESS") {
            badge = `<span class="badge badge-success">Hoàn tất</span>`;
          } else if (stUp === "PAID" || stUp === "PROCESSING") {
            badge = `<span class="badge badge-warning">Chờ giao</span>`;
          } else if (stUp === "CANCELLED" || stUp === "EXPIRED") {
            badge = `<span class="badge badge-gray">${o.tg_refunded ? "Đã hoàn ví" : "Đã hủy"}</span>`;
          } else if (stUp === "FAILED") {
            badge = `<span class="badge badge-danger">Lỗi</span>`;
          } else {
            badge = `<span class="badge badge-info">Chờ TT</span>`;
          }
          const modeTxt = o.fulfillment_mode === "manual_admin_dm" ? "Giao tay @dth260106" : "Tự giao kho";
          const canComplete = ["PAID", "PROCESSING"].includes(stUp);
          const canRefund = ["PAID", "PROCESSING", "FAILED", "COMPLETED", "DONE", "SUCCESS"].includes(stUp) && !o.tg_refunded && !!o.tg_chat_id;
          return `
            <tr>
              <td class="font-mono col-nowrap"><strong>#${esc(o.order_id)}</strong></td>
              <td>
                <strong>${esc(o.package_name)}</strong> × ${esc(o.quantity)}
                ${o.delivery_info ? `<div class="text-muted" style="font-size:0.78rem;margin-top:2px;">📝 ${esc(o.delivery_info)}</div>` : ""}
              </td>
              <td class="font-mono col-nowrap">
                ${o.tg_chat_id ? `<code>${esc(o.tg_chat_id)}</code>` : `<span class="text-muted">—</span>`}
                ${o.zalo ? `<div class="text-muted" style="font-size:0.76rem;">Zalo: ${esc(o.zalo)}</div>` : ""}
              </td>
              <td class="col-nowrap tabular-nums"><strong>${fmtVnd(o.amount)}</strong></td>
              <td><span class="text-muted" style="font-size:0.8rem;">${esc(modeTxt)}</span></td>
              <td>${badge}</td>
              <td class="col-nowrap" style="font-size:0.8rem;">${esc(o.created_at || "—")}</td>
              <td class="col-nowrap">
                <div style="display:flex;gap:6px;flex-wrap:nowrap;">
                  ${canComplete ? `<button type="button" class="btn-admin-primary btn-xs" data-sv-tg-done="${esc(o.order_id)}">✅ Đã giao</button>` : ""}
                  ${canRefund ? `<button type="button" class="btn-admin-danger btn-xs" data-sv-tg-refund="${esc(o.order_id)}">↩️ Hoàn ví</button>` : ""}
                </div>
              </td>
            </tr>
          `;
        })
        .join("");
    } catch (err) {
      tbody.innerHTML = `<tr><td colspan="8" class="text-center text-danger">Lỗi tải đơn Telegram: ${esc(err.message)}</td></tr>`;
    }
  }

  async function loadPreorders() {
    const tbody = $("svPreordersBody");
    if (!tbody) return;
    const status = $("svPreorderFilter")?.value || "";
    const qs = status ? `?status=${encodeURIComponent(status)}` : "";
    try {
      const data = await global.adminFetch(`/api/admin/stock-vault/preorders${qs}`);
      const rows = data.preorders || [];
      if (!rows.length) {
        global.renderEmptyRow(tbody, 8, "Không có đơn đặt trước nào.");
        return;
      }
      tbody.innerHTML = rows
        .map((po) => {
          const isPending = po.status === "preorder_pending";
          const stCls = isPending ? "badge-pending" : po.status === "fulfilled" ? "badge-completed" : "badge-cancelled";
          return `
            <tr>
              <td><code class="font-mono">${esc(po.preorder_code)}</code></td>
              <td><code class="font-mono">${esc(po.chat_id)}</code></td>
              <td>${esc(po.product_name)}</td>
              <td class="tabular-nums">${po.quantity}</td>
              <td class="text-gold tabular-nums"><strong>${fmtVnd(po.total_paid_vnd)}</strong></td>
              <td><span class="admin-badge ${stCls}">${esc(po.status)}</span></td>
              <td class="col-nowrap">${esc(po.created_at || "-")}</td>
              <td>
                ${
                  isPending
                    ? `<button type="button" class="btn-sm btn-delete" data-sv-cancel-po="${esc(po.preorder_code)}"><i class="fa-solid fa-rotate-left"></i> Hủy &amp; Hoàn</button>`
                    : `<span class="text-muted">—</span>`
                }
              </td>
            </tr>
          `;
        })
        .join("");
    } catch (err) {
      toast(`Lỗi tải đơn đặt trước: ${err.message}`, "error");
    }
  }

  async function loadUsdtDeposits() {
    const tbody = $("svUsdtBody");
    if (!tbody) return;
    const status = $("svUsdtFilter")?.value ?? "pending";
    const qs = status ? `?status=${encodeURIComponent(status)}` : "";
    try {
      const data = await global.adminFetch(`/api/admin/stock-vault/usdt-deposits${qs}`);
      const rows = data.deposits || [];
      if (!rows.length) {
        global.renderEmptyRow(tbody, 8, "Không có phiếu nạp Binance USDT nào.");
        return;
      }
      tbody.innerHTML = rows
        .map((tx) => {
          const isPending = tx.status === "pending";
          const stCls = isPending ? "badge-pending" : tx.status === "completed" ? "badge-completed" : "badge-failed";
          return `
            <tr>
              <td><code class="font-mono">${esc(tx.tx_code)}</code></td>
              <td><code class="font-mono">${esc(tx.chat_id)}</code></td>
              <td class="tabular-nums"><strong>${Number(tx.amount_usdt || 0)} USDT</strong></td>
              <td class="text-gold tabular-nums"><strong>${fmtVnd(tx.amount_vnd)}</strong></td>
              <td>${esc(tx.note || tx.gateway_tx_id || "")}</td>
              <td><span class="admin-badge ${stCls}">${esc(tx.status)}</span></td>
              <td class="col-nowrap">${esc(tx.created_at || "-")}</td>
              <td>
                ${
                  isPending
                    ? `<div class="sv-actions-inline">
                        <button type="button" class="btn-sm btn-approve" data-sv-usdt-approve="${esc(tx.tx_code)}"><i class="fa-solid fa-check"></i> Duyệt</button>
                        <button type="button" class="btn-sm btn-delete" data-sv-usdt-reject="${esc(tx.tx_code)}"><i class="fa-solid fa-xmark"></i> Từ chối</button>
                      </div>`
                    : `<span class="text-muted">—</span>`
                }
              </td>
            </tr>
          `;
        })
        .join("");
    } catch (err) {
      toast(`Lỗi tải phiếu USDT: ${err.message}`, "error");
    }
  }

  async function loadUsers() {
    const tbody = $("svUsersBody");
    if (!tbody) return;
    const q = ($("svUserSearch")?.value || "").trim();
    const qs = q ? `?q=${encodeURIComponent(q)}` : "";
    try {
      const data = await global.adminFetch(`/api/admin/stock-vault/users${qs}`);
      gUsers = data.users || [];
      if (!gUsers.length) {
        global.renderEmptyRow(tbody, 7, "Chưa có người dùng ví Telegram nào.");
        return;
      }
      tbody.innerHTML = gUsers
        .map((u) => {
          const ptnBadge = u.is_partner
            ? `<span class="admin-badge badge-completed">Partner -${u.partner_discount_pct}%</span>`
            : `<span class="admin-badge badge-neutral">Thường</span>`;
          const banBadge = u.is_banned
            ? `<span class="admin-badge badge-failed">Đã khóa</span>`
            : `<span class="admin-badge badge-completed">Hoạt động</span>`;
          return `
            <tr>
              <td><code class="font-mono">${esc(u.chat_id)}</code></td>
              <td>
                <strong>${esc(u.full_name || u.username || "User")}</strong>
                <small class="sv-sub-note">${u.username ? `@${esc(u.username)}` : ""} ${u.zalo_phone ? `• ${esc(u.zalo_phone)}` : ""}</small>
              </td>
              <td class="text-gold tabular-nums"><strong>${fmtVnd(u.balance_vnd)}</strong></td>
              <td class="tabular-nums">
                ${fmtVnd(u.total_deposited_vnd)}
                <small class="sv-sub-note">Ref: ${fmtVnd(u.referral_earned_vnd)}</small>
              </td>
              <td>${ptnBadge}</td>
              <td>${banBadge}</td>
              <td>
                <div class="sv-actions-inline">
                  <button type="button" class="btn-sm btn-push" data-sv-open-wal="${esc(u.chat_id)}"><i class="fa-solid fa-wallet"></i> +/- Ví</button>
                  <button type="button" class="btn-sm btn-secondary" data-sv-open-ptn="${esc(u.chat_id)}"><i class="fa-solid fa-handshake"></i> Đại lý</button>
                  <button type="button" class="btn-sm ${u.is_banned ? "btn-approve" : "btn-delete"}" data-sv-toggle-ban="${esc(u.chat_id)}" data-sv-banned="${u.is_banned ? "1" : "0"}">
                    ${u.is_banned ? "Mở khóa" : "Khóa"}
                  </button>
                </div>
              </td>
            </tr>
          `;
        })
        .join("");
    } catch (err) {
      toast(`Lỗi tải danh sách user: ${err.message}`, "error");
    }
  }

  async function handleBulkImport() {
    const prodId = $("svImportProductSelect")?.value;
    const textVal = $("svImportTextarea")?.value || "";
    const acquisitionCost = $("svImportCostVnd")?.value || "";
    if (acquisitionCost && (!/^\d+$/.test(acquisitionCost) || Number(acquisitionCost) > 500000000)) {
      toast("Giá vốn phải là số nguyên VNĐ không âm.", "warning");
      return;
    }
    const fileInput = $("svImportFile");
    const fileObj = fileInput && fileInput.files && fileInput.files[0] ? fileInput.files[0] : null;
    if (!prodId) {
      toast("Vui lòng chọn sản phẩm cần nạp kho.", "warning");
      return;
    }
    if (!textVal.trim() && !fileObj) {
      toast("Vui lòng dán danh sách tài khoản hoặc chọn file .txt.", "warning");
      return;
    }
    const btn = $("btnSvBulkImport");
    if (btn) btn.disabled = true;
    try {
      let data;
      if (fileObj) {
        const fd = new FormData();
        fd.append("file", fileObj);
        fd.append("acquisition_cost_vnd", acquisitionCost);
        if (textVal.trim()) fd.append("items_text", textVal);
        data = await global.adminFetch(`/api/admin/stock-vault/products/${encodeURIComponent(prodId)}/import`, {
          method: "POST",
          body: fd,
        });
      } else {
        data = await global.adminFetch(`/api/admin/stock-vault/products/${encodeURIComponent(prodId)}/import`, {
          method: "POST",
          body: JSON.stringify({ items_text: textVal, acquisition_cost_vnd: acquisitionCost }),
        });
      }
      const box = $("svImportResult");
      if (box) {
        box.hidden = false;
        box.innerHTML =
          `✅ <strong>Nạp kho thành công (#${esc(data.product_id)} — ${esc(data.product_name)}):</strong> ` +
          `Thêm mới <strong>${data.added}</strong> • Bỏ qua trùng <strong>${data.skipped_duplicates}</strong> • ` +
          `Tự giao FIFO Pre-order: <strong>${data.fifo_fulfilled_count || 0}</strong> đơn • Tồn kho mới: <strong>${data.available_stock}</strong>`;
      }
      if ($("svImportTextarea")) $("svImportTextarea").value = "";
      if (fileInput) fileInput.value = "";
      toast(`Đã nạp ${data.added} item mới (bỏ qua ${data.skipped_duplicates} trùng).`, "success");
      await loadOverview();
    } catch (err) {
      toast(`Lỗi nạp kho: ${err.message}`, "error");
    } finally {
      if (btn) btn.disabled = false;
    }
  }

  function openCategoryModal(cat = null) {
    $("svCatId").value = cat ? String(cat.id) : "";
    $("svCatModalTitle").textContent = cat ? `Sửa Danh Mục #${cat.id}` : "Thêm Danh Mục Mới";
    $("svCatNameVi").value = cat ? cat.name_vi || "" : "";
    $("svCatNameEn").value = cat ? cat.name_en || "" : "";
    $("svCatNameZh").value = cat ? cat.name_zh || "" : "";
    $("svCatSort").value = cat ? String(cat.sort_order ?? 10) : "10";
    $("svCatActive").checked = cat ? Boolean(cat.is_active) : true;
    global.openModal("svCategoryModal");
  }

  function openProductModal(prod = null) {
    populateCategorySelects();
    $("svProdId").value = prod ? String(prod.id) : "";
    $("svProdModalTitle").textContent = prod ? `Sửa Sản Phẩm #${prod.id}` : "Thêm Sản Phẩm Kho Số";
    if (prod && $("svProdCatId")) $("svProdCatId").value = String(prod.category_id);
    $("svProdNameVi").value = prod ? prod.name_vi || "" : "";
    $("svProdNameEn").value = prod ? prod.name_en || "" : "";
    $("svProdNameZh").value = prod ? prod.name_zh || "" : "";
    $("svProdPrice").value = prod ? String(prod.price_vnd ?? 0) : "";
    $("svProdSort").value = prod ? String(prod.sort_order ?? 10) : "10";
    if ($("svProdPremKey")) $("svProdPremKey").value = prod ? prod.premium_service_key || "" : "";
    $("svProdWarranty").value = prod ? prod.warranty_desc || "" : "Bảo hành theo quy định DTHub";
    $("svProdActive").checked = prod ? Boolean(prod.is_active) : true;
    global.openModal("svProductModal");
  }

  async function saveCategoryForm() {
    const id = $("svCatId").value.trim();
    const payload = {
      name_vi: $("svCatNameVi").value.trim(),
      name_en: $("svCatNameEn").value.trim(),
      name_zh: $("svCatNameZh").value.trim(),
      sort_order: Number($("svCatSort").value || 10),
      is_active: $("svCatActive").checked,
    };
    try {
      const url = id ? `/api/admin/stock-vault/categories/${encodeURIComponent(id)}` : "/api/admin/stock-vault/categories";
      await global.adminFetch(url, { method: id ? "PUT" : "POST", body: JSON.stringify(payload) });
      global.closeModal("svCategoryModal");
      toast(id ? "Đã cập nhật danh mục!" : "Đã tạo danh mục mới!", "success");
      await loadOverview();
    } catch (err) {
      toast(`Lỗi lưu danh mục: ${err.message}`, "error");
    }
  }

  async function saveProductForm() {
    const id = $("svProdId").value.trim();
    const payload = {
      category_id: Number($("svProdCatId").value || 0),
      name_vi: $("svProdNameVi").value.trim(),
      name_en: $("svProdNameEn").value.trim(),
      name_zh: $("svProdNameZh").value.trim(),
      price_vnd: Number($("svProdPrice").value || 0),
      sort_order: Number($("svProdSort").value || 10),
      premium_service_key: ($("svProdPremKey")?.value || "").trim().toLowerCase(),
      warranty_desc: $("svProdWarranty").value.trim(),
      is_active: $("svProdActive").checked,
    };
    try {
      const url = id ? `/api/admin/stock-vault/products/${encodeURIComponent(id)}` : "/api/admin/stock-vault/products";
      await global.adminFetch(url, { method: id ? "PUT" : "POST", body: JSON.stringify(payload) });
      global.closeModal("svProductModal");
      toast(id ? "Đã cập nhật sản phẩm!" : "Đã thêm sản phẩm mới!", "success");
      await loadOverview();
    } catch (err) {
      toast(`Lỗi lưu sản phẩm: ${err.message}`, "error");
    }
  }

  async function saveWalletAdjust() {
    const cid = $("svWalChatId").value.trim();
    const delta = parseInt($("svWalDelta").value, 10);
    const reason = $("svWalReason").value.trim();
    if (!cid || !Number.isFinite(delta) || delta === 0) {
      toast("Vui lòng nhập số tiền cộng/trừ khác 0.", "warning");
      return;
    }
    try {
      const data = await global.adminFetch(`/api/admin/stock-vault/users/${encodeURIComponent(cid)}/wallet`, {
        method: "POST",
        body: JSON.stringify({ delta_vnd: delta, reason }),
      });
      global.closeModal("svWalletModal");
      toast(`Đã cập nhật ví ${cid} — Số dư mới: ${fmtVnd(data.balance_after_vnd)}`, "success");
      await Promise.all([loadOverview(), loadUsers()]);
    } catch (err) {
      toast(`Lỗi điều chỉnh ví: ${err.message}`, "error");
    }
  }

  async function savePartnerConfig() {
    const cid = $("svPtnChatId").value.trim();
    const isPartner = $("svPtnEnabled").checked;
    const disc = Number($("svPtnDiscount").value || 0);
    try {
      await global.adminFetch(`/api/admin/stock-vault/users/${encodeURIComponent(cid)}/partner`, {
        method: "POST",
        body: JSON.stringify({ is_partner: isPartner, partner_discount_pct: disc }),
      });
      global.closeModal("svPartnerModal");
      toast(`Đã cập nhật cấu hình Đại lý cho ${cid}!`, "success");
      await Promise.all([loadOverview(), loadUsers()]);
    } catch (err) {
      toast(`Lỗi cập nhật đại lý: ${err.message}`, "error");
    }
  }

  async function saveSettingsForm() {
    try {
      await global.adminFetch("/api/admin/stock-vault/settings", {
        method: "POST",
        body: JSON.stringify({
          exchange_rate_usdt: Number($("svSetRateUsdt").value || 25500),
          binance_pay_id: $("svSetBinancePayId").value.trim(),
          referral_percent: Number($("svSetRefPct").value || 5),
        }),
      });
      toast("Đã lưu cấu hình Tỷ giá / Binance Pay / Hoa hồng!", "success");
      await loadOverview();
    } catch (err) {
      toast(`Lỗi lưu cấu hình: ${err.message}`, "error");
    }
  }

  function exportProductStock(prodId) {
    const url = `/api/admin/stock-vault/products/${encodeURIComponent(prodId)}/export`;
    if (global.AdminCore && typeof global.AdminCore.downloadAdminFile === "function") {
      global.AdminCore.downloadAdminFile(url, `stock_product_${prodId}.txt`);
      return;
    }
    window.open(url, "_blank", "noopener");
  }

  function bindEvents() {
    $("svTabPills")?.addEventListener("click", (e) => {
      const btn = e.target.closest("[data-sv-tab]");
      if (btn) switchTab(btn.dataset.svTab);
    });
    $("btnSvRefreshAll")?.addEventListener("click", () => {
      loadOverview();
      if (gActiveTab === "tg_orders") loadTgOrders();
      if (gActiveTab === "preorders") loadPreorders();
      if (gActiveTab === "usdt") loadUsdtDeposits();
      if (gActiveTab === "users") loadUsers();
    });
    $("svTgOrderFilter")?.addEventListener("change", loadTgOrders);
    $("btnSvSearchTgOrders")?.addEventListener("click", loadTgOrders);
    $("svTgOrderSearch")?.addEventListener("keydown", (e) => {
      if (e.key === "Enter") {
        e.preventDefault();
        loadTgOrders();
      }
    });
    $("svBulkImportForm")?.addEventListener("submit", (e) => {
      e.preventDefault();
      handleBulkImport();
    });
    $("btnSvOpenCreateCategory")?.addEventListener("click", () => openCategoryModal(null));
    $("btnSvSyncPremium")?.addEventListener("click", async () => {
      const btn = $("btnSvSyncPremium");
      if (btn) btn.disabled = true;
      try {
        const data = await global.adminFetch("/api/admin/stock-vault/sync-premium", {
          method: "POST",
        });
        toast(data.msg || "Đã đồng bộ 1:1 từ Chợ Premium!", "success");
        await loadOverview();
      } catch (err) {
        toast(`Lỗi đồng bộ Chợ Premium: ${err.message}`, "error");
      } finally {
        if (btn) btn.disabled = false;
      }
    });
    $("btnSvOpenCreateProduct")?.addEventListener("click", () => openProductModal(null));
    $("svCategoryForm")?.addEventListener("submit", (e) => {
      e.preventDefault();
      saveCategoryForm();
    });
    $("svProductForm")?.addEventListener("submit", (e) => {
      e.preventDefault();
      saveProductForm();
    });
    $("svWalletForm")?.addEventListener("submit", (e) => {
      e.preventDefault();
      saveWalletAdjust();
    });
    $("svPartnerForm")?.addEventListener("submit", (e) => {
      e.preventDefault();
      savePartnerConfig();
    });
    $("svSettingsForm")?.addEventListener("submit", (e) => {
      e.preventDefault();
      saveSettingsForm();
    });
    $("svPreorderFilter")?.addEventListener("change", loadPreorders);
    $("svUsdtFilter")?.addEventListener("change", loadUsdtDeposits);
    $("btnSvSearchUsers")?.addEventListener("click", loadUsers);
    $("svUserSearch")?.addEventListener("keydown", (e) => {
      if (e.key === "Enter") {
        e.preventDefault();
        loadUsers();
      }
    });

    const panel = $("panel-stock-vault");
    panel?.addEventListener("click", async (e) => {
      const btnEditCat = e.target.closest("[data-sv-edit-cat]");
      if (btnEditCat) {
        const c = gCategories.find((x) => String(x.id) === String(btnEditCat.dataset.svEditCat));
        if (c) openCategoryModal(c);
        return;
      }
      const btnDelCat = e.target.closest("[data-sv-del-cat]");
      if (btnDelCat) {
        const id = btnDelCat.dataset.svDelCat;
        if (!confirm(`Xóa danh mục #${id}?`)) return;
        try {
          await global.adminFetch(`/api/admin/stock-vault/categories/${encodeURIComponent(id)}`, { method: "DELETE" });
          toast("Đã xóa danh mục!", "success");
          await loadOverview();
        } catch (err) {
          toast(err.message, "error");
        }
        return;
      }
      const btnFocusImp = e.target.closest("[data-sv-focus-import]");
      if (btnFocusImp) {
        if ($("svImportProductSelect")) $("svImportProductSelect").value = btnFocusImp.dataset.svFocusImport;
        $("svImportTextarea")?.focus();
        return;
      }
      const btnExport = e.target.closest("[data-sv-export-prod]");
      if (btnExport) {
        exportProductStock(btnExport.dataset.svExportProd);
        return;
      }
      const btnEditProd = e.target.closest("[data-sv-edit-prod]");
      if (btnEditProd) {
        const p = gProducts.find((x) => String(x.id) === String(btnEditProd.dataset.svEditProd));
        if (p) openProductModal(p);
        return;
      }
      const btnDelProd = e.target.closest("[data-sv-del-prod]");
      if (btnDelProd) {
        const id = btnDelProd.dataset.svDelProd;
        if (!confirm(`Xóa sản phẩm #${id}?`)) return;
        try {
          await global.adminFetch(`/api/admin/stock-vault/products/${encodeURIComponent(id)}`, { method: "DELETE" });
          toast("Đã xóa / ẩn sản phẩm!", "success");
          await loadOverview();
        } catch (err) {
          toast(err.message, "error");
        }
        return;
      }
      const btnCanPo = e.target.closest("[data-sv-cancel-po]");
      if (btnCanPo) {
        const code = btnCanPo.dataset.svCancelPo;
        if (!confirm(`Hủy đơn đặt trước ${code} và hoàn 100% tiền về ví khách?`)) return;
        try {
          await global.adminFetch(`/api/admin/stock-vault/preorders/${encodeURIComponent(code)}/cancel`, { method: "POST" });
          toast(`Đã hủy & hoàn tiền đơn ${code}!`, "success");
          await Promise.all([loadOverview(), loadPreorders()]);
        } catch (err) {
          toast(err.message, "error");
        }
        return;
      }
      const btnUsdtAp = e.target.closest("[data-sv-usdt-approve]");
      if (btnUsdtAp) {
        const code = btnUsdtAp.dataset.svUsdtApprove;
        if (!confirm(`Duyệt nạp Binance USDT phiếu ${code}?`)) return;
        try {
          const data = await global.adminFetch(`/api/admin/stock-vault/usdt-deposits/${encodeURIComponent(code)}/approve`, { method: "POST" });
          toast(`Đã duyệt +${fmtVnd(data.credited_vnd)} cho ${data.chat_id}!`, "success");
          await Promise.all([loadOverview(), loadUsdtDeposits()]);
        } catch (err) {
          toast(err.message, "error");
        }
        return;
      }
      const btnUsdtRj = e.target.closest("[data-sv-usdt-reject]");
      if (btnUsdtRj) {
        const code = btnUsdtRj.dataset.svUsdtReject;
        const reason = prompt(`Lý do từ chối phiếu ${code}:`, "Chưa nhận được USDT hoặc sai Order ID");
        if (reason === null) return;
        try {
          await global.adminFetch(`/api/admin/stock-vault/usdt-deposits/${encodeURIComponent(code)}/reject`, {
            method: "POST",
            body: JSON.stringify({ reason }),
          });
          toast(`Đã từ chối phiếu ${code}.`, "warning");
          await Promise.all([loadOverview(), loadUsdtDeposits()]);
        } catch (err) {
          toast(err.message, "error");
        }
        return;
      }
      const btnWal = e.target.closest("[data-sv-open-wal]");
      if (btnWal) {
        const cid = btnWal.dataset.svOpenWal;
        $("svWalChatId").value = cid;
        $("svWalChatDisp").textContent = cid;
        $("svWalDelta").value = "";
        $("svWalReason").value = "";
        global.openModal("svWalletModal");
        return;
      }
      const btnPtn = e.target.closest("[data-sv-open-ptn]");
      if (btnPtn) {
        const cid = btnPtn.dataset.svOpenPtn;
        const u = gUsers.find((x) => String(x.chat_id) === String(cid));
        $("svPtnChatId").value = cid;
        $("svPtnChatDisp").textContent = cid;
        $("svPtnEnabled").checked = Boolean(u && u.is_partner);
        $("svPtnDiscount").value = String(u ? u.partner_discount_pct || 0 : 0);
        global.openModal("svPartnerModal");
        return;
      }
      const btnTgDone = e.target.closest("[data-sv-tg-done]");
      if (btnTgDone) {
        const oid = btnTgDone.dataset.svTgDone;
        const note = prompt(`Ghi chú bàn giao cho đơn #${oid} (để trống nếu đã gửi trực tiếp qua @dth260106):`, "") ?? null;
        if (note === null) return;
        try {
          const data = await global.adminFetch(`/api/admin/stock-vault/telegram-orders/${encodeURIComponent(oid)}/complete`, {
            method: "POST",
            body: JSON.stringify({ delivery_info: note }),
          });
          toast(data.msg || `Đã hoàn tất đơn #${oid}!`, "success");
          await loadTgOrders();
        } catch (err) {
          toast(`Lỗi cập nhật đơn #${oid}: ${err.message}`, "error");
        }
        return;
      }
      const btnTgRef = e.target.closest("[data-sv-tg-refund]");
      if (btnTgRef) {
        const oid = btnTgRef.dataset.svTgRefund;
        if (!confirm(`Hủy & hoàn 100% tiền về ví Telegram khách cho đơn #${oid}?`)) return;
        const reason = prompt("Lý do hoàn tiền:", "Admin hoàn tiền đơn Telegram") ?? "Admin hoàn tiền đơn Telegram";
        try {
          const data = await global.adminFetch(`/api/admin/stock-vault/telegram-orders/${encodeURIComponent(oid)}/refund`, {
            method: "POST",
            body: JSON.stringify({ reason }),
          });
          toast(data.msg || `Đã hoàn tiền đơn #${oid}!`, "success");
          await loadTgOrders();
        } catch (err) {
          toast(`Lỗi hoàn tiền đơn #${oid}: ${err.message}`, "error");
        }
        return;
      }
      const btnBan = e.target.closest("[data-sv-toggle-ban]");
      if (btnBan) {
        const cid = btnBan.dataset.svToggleBan;
        const nextBan = btnBan.dataset.svBanned !== "1";
        if (!confirm(`${nextBan ? "Khóa (Ban)" : "Mở khóa (Unban)"} user ${cid}?`)) return;
        try {
          await global.adminFetch(`/api/admin/stock-vault/users/${encodeURIComponent(cid)}/ban`, {
            method: "POST",
            body: JSON.stringify({ is_banned: nextBan }),
          });
          toast(`Đã ${nextBan ? "khóa" : "mở khóa"} user ${cid}!`, "success");
          await loadUsers();
        } catch (err) {
          toast(err.message, "error");
        }
      }
    });
  }

  function initStockVaultPage() {
    bindEvents();
    if (global.AdminCore && typeof global.AdminCore.registerReloadHandler === "function") {
      global.AdminCore.registerReloadHandler(loadOverview);
    }
    loadOverview();
    try {
      const qs = new URLSearchParams(window.location.search || "");
      const reqTab = (qs.get("tab") || "").trim();
      if (reqTab && document.getElementById(`svTab-${reqTab}`)) {
        switchTab(reqTab);
      }
    } catch (_) {}
  }

  if (global.AdminCore && typeof global.AdminCore.registerPage === "function") {
    global.AdminCore.registerPage("stock_vault", initStockVaultPage);
  } else if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", initStockVaultPage);
  } else {
    initStockVaultPage();
  }
})(window);
