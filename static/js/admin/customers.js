/* ==========================================================================
   DTH ADMIN - Zalo Customer CRM Module (/admin/customers)
   ========================================================================== */
(function () {
  "use strict";

  const C = window.AdminCore;
  if (!C) return;

  let gCustomers = [];
  let gCustomersByPhone = new Map();
  let gVipTiers = [];
  let gActiveSegment = "all";
  let gSearchTimer = null;
  let gPage = 1;
  let gPerPage = 100;
  let gTotalPages = 1;
  let gFilteredTotal = 0;
  let gFilteredCashTotal = 0;
  let gLoading = false;

  function setText(id, val) {
    const el = document.getElementById(id);
    if (el) el.textContent = val;
  }

  function renderSummary(summary) {
    const s = summary || {};
    const repeatCash = Number(s.repeat_cash_total || 0);
    const allCash = s.all_cash_total !== undefined
      ? Number(s.all_cash_total || 0)
      : gCustomers.reduce((acc, c) => acc + Number(c.total_cash_paid || 0), 0);
    const oneTimeCash = s.one_time_cash_total !== undefined
      ? Number(s.one_time_cash_total || 0)
      : Math.max(0, allCash - repeatCash);
    const allFmt = s.all_cash_total_formatted || C.formatVND(allCash);
    const oneTimeFmt = s.one_time_cash_total_formatted || C.formatVND(oneTimeCash);

    setText("crmStatTotalCustomers", Number(s.total_customers || 0).toLocaleString("vi-VN"));
    setText("crmStatVipCount", Number(s.vip_customers_count || 0).toLocaleString("vi-VN"));
    setText("crmStatRepeatRate", `${Number(s.repeat_rate_pct || 0).toFixed(1)}%`);
    setText("crmStatRepeatCount", `${Number(s.repeat_customers_count || 0).toLocaleString("vi-VN")} khách mua từ 2 đơn`);
    setText("crmStatRepeatCash", s.repeat_cash_total_formatted || C.formatVND(repeatCash));
    setText(
      "crmStatRepeatCashSub",
      oneTimeCash > 0
        ? `Toàn bộ định danh: ${allFmt} (khách 1 đơn: ${oneTimeFmt})`
        : `Toàn bộ định danh: ${allFmt} (100% khách quen)`
    );
  }

  function renderTargetsChipsHtml(targets, maxShow = 3) {
    if (!Array.isArray(targets) || targets.length === 0) {
      return '<span class="text-dim">Chưa có mục tiêu</span>';
    }
    const shown = targets.slice(0, maxShow);
    const extra = targets.length - shown.length;
    const chips = shown
      .map((t) => {
        const typ = String(t.type || "").toLowerCase();
        const val = String(t.value || "");
        const lbl = String(t.label || "");
        let txt = val;
        if (typ === "lq") txt = lbl ? `🎮 ${lbl} (${val})` : `🎮 ${val}`;
        else if (typ === "locket") txt = `💛 @${val.replace(/^@+/, "")}`;
        else if (typ === "mxh") {
          const shortUrl = val.replace(/^https?:\/\/(?:www\.)?/i, "");
          txt = `🔗 ${shortUrl.length > 26 ? shortUrl.slice(0, 24) + "…" : shortUrl}`;
        } else if (typ === "premium") {
          txt = `👑 ${val}`;
        }
        return `<span class="crm-target-chip" title="${C.escapeHtml(val)}">${C.escapeHtml(txt)}</span>`;
      })
      .join("");
    const more = extra > 0 ? `<span class="crm-target-chip is-more">+${extra}</span>` : "";
    return `<div class="crm-target-chips">${chips}${more}</div>`;
  }

  function renderVipPillHtml(c) {
    const pct = Number(c.vip_discount_pct || 0);
    const label = String(c.vip_tier_label || "Thành viên");
    if (c.is_vip_override) {
      return `<span class="crm-vip-pill is-override" title="Đặc cách VIP bởi Admin"><i class="fa-solid fa-crown"></i> ${C.escapeHtml(label)} (-${pct}%)</span>`;
    }
    if (c.is_vip && pct > 0) {
      return `<span class="crm-vip-pill is-vip"><i class="fa-solid fa-gem"></i> ${C.escapeHtml(label)} (-${pct}%)</span>`;
    }
    return `<span class="crm-vip-pill is-standard">${C.escapeHtml(label)}</span>`;
  }

  function getFilteredCustomers() {
    // Lọc/sắp xếp đã làm ở server (endpoint /api/admin/customers) để không phải tải cả nghìn khách về máy.
    const q = (document.getElementById("crmSearchInput")?.value || "").trim();
    const clearBtn = document.getElementById("btnClearCrmFilter");
    if (clearBtn) {
      clearBtn.style.display = gActiveSegment !== "all" || Boolean(q) ? "inline-flex" : "none";
    }
    return gCustomers;
  }

  function renderTable() {
    const tbody = document.getElementById("crmCustomersTableBody");
    if (!tbody) return;
    const q = (document.getElementById("crmSearchInput")?.value || "").trim();
    const filtered = getFilteredCustomers();
    const cashSum = gFilteredCashTotal;

    setText("crmFilteredCount", Number(gFilteredTotal || 0).toLocaleString("vi-VN"));
    setText("crmFilteredCashSum", C.formatVND(cashSum));
    renderPager();
    if (gActiveSegment === "all" && !q) {
      setText("crmFilteredCashLabel", "Tổng thực nạp toàn bộ khách định danh (gồm cả 1 đơn)");
    } else if (gActiveSegment === "repeat" && !q) {
      setText("crmFilteredCashLabel", "Tổng thực nạp Khách Quen (≥ 2 đơn)");
    } else {
      setText("crmFilteredCashLabel", "Tổng thực nạp nhóm lọc");
    }

    if (filtered.length === 0) {
      C.renderEmptyRow(tbody, 7, "Không tìm thấy khách hàng nào khớp bộ lọc.");
      return;
    }

    tbody.innerHTML = filtered
      .map((c) => {
        const phone = String(c.zalo_phone || "");
        const aliasHtml = c.display_alias
          ? `<div class="crm-alias-name">${C.escapeHtml(c.display_alias)}</div>`
          : "";
        const noteHtml = c.admin_note
          ? `<div class="crm-note-preview" title="${C.escapeHtml(c.admin_note)}"><i class="fa-regular fa-note-sticky"></i> ${C.escapeHtml(c.admin_note)}</div>`
          : "";
        const vouchSub = Number(c.total_voucher_used || 0) > 0
          ? `<div class="order-voucher-sub"><i class="fa-solid fa-ticket"></i> Voucher: ${C.escapeHtml(C.formatVND(c.total_voucher_used))}</div>`
          : "";
        const activeVouch = Number(c.active_voucher_balance || 0) > 0
          ? `<div><small class="text-emerald">Đang có mã: ${C.escapeHtml(C.formatVND(c.active_voucher_balance))}</small></div>`
          : "";
        const failedPill = Number(c.failed_orders || 0) > 0
          ? ` <span class="admin-badge badge-red">${c.failed_orders} lỗi</span>`
          : "";

        return `
          <tr data-crm-phone="${C.escapeHtml(phone)}">
            <td data-label="Khách hàng / Zalo">
              ${aliasHtml}
              ${C.zaloCellHtml(phone)}
              ${noteHtml}
            </td>
            <td class="col-nowrap" data-label="Hạng VIP">${renderVipPillHtml(c)}</td>
            <td class="col-nowrap" data-label="Thực nạp & Voucher">
              <strong class="text-gold font-mono">${C.escapeHtml(C.formatVND(c.total_cash_paid || 0))}</strong>
              ${vouchSub}
              ${activeVouch}
            </td>
            <td class="col-nowrap" data-label="Đơn hàng">
              <strong>${Number(c.success_orders || 0)}</strong> <small class="text-dim">/ ${Number(c.total_orders || 0)} đơn</small>
              ${failedPill}
            </td>
            <td data-label="Tài khoản mục tiêu">${renderTargetsChipsHtml(c.targets, 3)}</td>
            <td class="col-nowrap" data-label="Mua gần nhất"><small>${C.escapeHtml(C.formatTimeVN(c.last_order_at) || "—")}</small></td>
            <td class="col-nowrap action-buttons-cell" data-label="Thao tác">
              <div class="action-buttons-cell">
                <button type="button" class="btn-sm btn-secondary" data-action="crm-detail" data-phone="${C.escapeHtml(phone)}" title="Xem hồ sơ 360°">
                  <i class="fa-solid fa-address-card"></i> Hồ sơ
                </button>
                <div class="admin-row-menu-wrap">
                  <button type="button" class="btn-sm btn-secondary admin-more-actions-btn" data-action-menu-trigger aria-haspopup="menu" aria-expanded="false" aria-label="Thao tác khác cho ${C.escapeHtml(phone)}" title="Thao tác khác">
                    <i class="fa-solid fa-ellipsis" aria-hidden="true"></i>
                  </button>
                  <div class="admin-row-menu-panel" role="menu" hidden>
                    <button type="button" class="admin-menu-item" role="menuitem" data-action="crm-vip" data-phone="${C.escapeHtml(phone)}">
                      <i class="fa-solid fa-crown text-gold" aria-hidden="true"></i> <span>Đặc cách VIP</span>
                    </button>
                    <button type="button" class="admin-menu-item is-emerald" role="menuitem" data-action="crm-gift" data-phone="${C.escapeHtml(phone)}">
                      <i class="fa-solid fa-gift" aria-hidden="true"></i> <span>Tặng Voucher &amp; Zalo</span>
                    </button>
                  </div>
                </div>
              </div>
            </td>
          </tr>
        `;
      })
      .join("");
  }

  async function loadCustomers(targetPage) {
    const tbody = document.getElementById("crmCustomersTableBody");
    const btn = document.getElementById("btnReloadCrm");
    if (gLoading) return;
    gLoading = true;
    if (tbody) C.renderSkeletonRows(tbody, 7, 5);
    const origHtml = btn ? btn.innerHTML : "";
    if (btn) {
      btn.disabled = true;
      btn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Đang tải...';
    }
    try {
      const page = Math.max(1, Number(targetPage || gPage || 1));
      const query = buildQuery(page, gPerPage);
      const data = await C.adminFetch(`/api/admin/customers?${query}&t=${Date.now()}`);
      gCustomers = Array.isArray(data.customers) ? data.customers : [];
      gVipTiers = Array.isArray(data.vip_tiers) ? data.vip_tiers : [];
      gPage = Number(data.page || page) || 1;
      gPerPage = Number(data.per_page || gPerPage) || 100;
      gTotalPages = Math.max(1, Number(data.total_pages || 1));
      gFilteredTotal = Number(data.filtered_total || 0);
      gFilteredCashTotal = Number(
        data.filtered_cash_total !== undefined
          ? data.filtered_cash_total
          : gCustomers.reduce((acc, c) => acc + Number(c.total_cash_paid || 0), 0)
      );
      gCustomersByPhone = new Map();
      gCustomers.forEach((c) => {
        if (c && c.zalo_phone) gCustomersByPhone.set(c.zalo_phone, c);
      });
      renderSummary(data.summary || {});
      populateVipModeDropdown();
      renderTable();
    } catch (err) {
      if (!err.isAuthRedirect && tbody) {
        C.renderEmptyRow(tbody, 7, err.message || "Không thể tải danh sách khách hàng CRM.");
      }
    } finally {
      gLoading = false;
      if (btn && btn.isConnected) {
        btn.disabled = false;
        btn.innerHTML = origHtml;
      }
    }
  }

  function populateVipModeDropdown() {
    const sel = document.getElementById("crmVipModeSelect");
    if (!sel) return;
    const tierOptions = gVipTiers
      .map(
        (t) =>
          `<option value="tier:${C.escapeHtml(t.tier || t.name)}:${Number(t.discount_pct || 0)}">Đặc cách: ${C.escapeHtml(t.name || t.tier)} (-${Number(t.discount_pct || 0)}%)</option>`
      )
      .join("");
    sel.innerHTML = `
      <option value="auto">Tự động theo chi tiêu tích lũy</option>
      ${tierOptions}
      <option value="custom">Tùy chỉnh tên hạng &amp; % giảm giá riêng (0% - 50%)</option>
    `;
  }

  async function openCustomerDetailModal(phone) {
    const bodyEl = document.getElementById("crmDetailBody");
    setText("modalCustomerDetailTitle", `Hồ Sơ 360° — ${phone}`);
    if (bodyEl) {
      bodyEl.innerHTML = '<div class="text-center text-muted" style="padding:24px;"><i class="fa-solid fa-spinner fa-spin"></i> Đang tải hồ sơ 360°...</div>';
    }
    C.openModal("modalCustomerDetail");

    try {
      const data = await C.adminFetch(`/api/admin/customers/${encodeURIComponent(phone)}/detail`);
      const c = data.customer || {};
      const orders = Array.isArray(data.orders) ? data.orders : [];
      const vouchers = Array.isArray(data.vouchers) ? data.vouchers : [];

      const ordersHtml = orders.length
        ? orders
            .slice(0, 30)
            .map(
              (o) => `
              <div class="crm-timeline-item">
                <div class="crm-timeline-head">
                  <span><code>#${C.escapeHtml(o.order_id)}</code> • <strong>${C.escapeHtml(o.package_name || o.service_type || "Dịch vụ")}</strong></span>
                  ${C.statusBadgeHtml(o.status)}
                </div>
                <div class="crm-timeline-meta">
                  <span>Thực thu: <strong class="text-gold">${C.escapeHtml(C.formatVND(o.cash_paid_amount ?? o.amount ?? 0))}</strong></span>
                  ${Number(o.voucher_used_amount || 0) > 0 ? `<span class="text-emerald">Voucher: -${C.escapeHtml(C.formatVND(o.voucher_used_amount))}</span>` : ""}
                  <span>Mục tiêu: <code>${C.escapeHtml(o.uid || o.username || o.link || o.code || o.target || "—")}</code></span>
                  <span class="text-dim">${C.escapeHtml(C.formatTimeVN(o.created_time || o.created_at))}</span>
                </div>
              </div>
            `
            )
            .join("")
        : '<div class="text-muted">Chưa có đơn hàng nào.</div>';

      const vouchersHtml = vouchers.length
        ? vouchers
            .map(
              (v) => `
              <div class="crm-timeline-item">
                <div class="crm-timeline-head">
                  <span><code class="voucher-code-pill">${C.escapeHtml(v.code)}</code> • <strong class="text-gold">${C.escapeHtml(C.formatVND(v.remaining_amount ?? v.amount ?? 0))} / ${C.escapeHtml(C.formatVND(v.initial_amount ?? v.amount ?? 0))}</strong></span>
                  <span class="voucher-status-pill ${String(v.status || "").toUpperCase() === "ACTIVE" ? "is-full" : "is-used"}">${C.escapeHtml(v.status === "NOT_ISSUED" ? "Chưa phát hành" : v.status)}</span>
                </div>
                <div class="crm-timeline-meta">
                  <span>${C.escapeHtml(v.note || "Mã hoàn tiền / tri ân")}</span>
                  <span class="text-dim">${C.escapeHtml(C.formatTimeVN(v.created_at))}</span>
                </div>
              </div>
            `
            )
            .join("")
        : '<div class="text-muted">Khách hàng chưa sở hữu mã hoàn tiền nào.</div>';

      if (bodyEl) {
        bodyEl.innerHTML = `
          <div class="order-detail-grid">
            <div class="order-detail-item">
              <span class="order-detail-label">Số Zalo &amp; Hạng VIP</span>
              <div class="order-detail-value" style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
                ${C.zaloCellHtml(phone)} ${renderVipPillHtml(c)}
              </div>
            </div>
            <div class="order-detail-item">
              <span class="order-detail-label">Dòng tiền tích lũy</span>
              <div class="order-detail-value">
                Thực nạp: <strong class="text-gold">${C.escapeHtml(c.total_cash_paid_formatted || C.formatVND(c.total_cash_paid || 0))}</strong>
                • Voucher: <strong class="text-emerald">${C.escapeHtml(c.total_voucher_used_formatted || C.formatVND(c.total_voucher_used || 0))}</strong>
              </div>
            </div>
            <div class="order-detail-item full">
              <span class="order-detail-label">Tài khoản mục tiêu đã mua (${(c.targets || []).length})</span>
              <div class="order-detail-value">${renderTargetsChipsHtml(c.targets || [], 20)}</div>
            </div>
            <div class="order-detail-item full">
              <span class="order-detail-label">Ghi chú nội bộ Admin (lưu nhanh)</span>
              <div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:4px;">
                <input type="text" id="crmInlineNoteInput" class="admin-input" style="flex:1;min-width:200px;" value="${C.escapeHtml(c.admin_note || "")}" placeholder="Nhập ghi chú nội bộ về khách hàng...">
                <button type="button" class="btn-sm btn-accept" id="btnSaveCrmInlineNote" data-phone="${C.escapeHtml(phone)}">
                  <i class="fa-solid fa-floppy-disk"></i> Lưu ghi chú
                </button>
              </div>
            </div>
          </div>

          <div class="section-gap-top">
            <h4 style="margin-bottom:8px;"><i class="fa-solid fa-receipt text-cyan"></i> Lịch sử đơn hàng (${orders.length})</h4>
            <div class="crm-timeline-list">${ordersHtml}</div>
          </div>

          <div class="section-gap-top">
            <h4 style="margin-bottom:8px;"><i class="fa-solid fa-ticket text-emerald"></i> Mã Hoàn Tiền &amp; Quà Tặng (${vouchers.length})</h4>
            <div class="crm-timeline-list">${vouchersHtml}</div>
          </div>
        `;

        document.getElementById("btnSaveCrmInlineNote")?.addEventListener("click", async (ev) => {
          const b = ev.currentTarget;
          const noteVal = (document.getElementById("crmInlineNoteInput")?.value || "").trim();
          b.disabled = true;
          try {
            await C.adminFetch(`/api/admin/customers/${encodeURIComponent(phone)}/vip-override`, {
              method: "POST",
              body: JSON.stringify({ admin_note: noteVal }),
            });
            C.showToast("Đã lưu ghi chú nội bộ khách hàng!", "success");
            await loadCustomers();
          } catch (err) {
            if (!err.isAuthRedirect) C.showToast(err.message || "Không thể lưu ghi chú.", "error");
          } finally {
            b.disabled = false;
          }
        });
      }
    } catch (err) {
      if (bodyEl && !err.isAuthRedirect) {
        bodyEl.innerHTML = `<div class="text-danger">${C.escapeHtml(err.message || "Không thể tải hồ sơ khách hàng.")}</div>`;
      }
    }
  }

  function openVipOverrideModal(phone) {
    const c = gCustomersByPhone.get(phone) || { zalo_phone: phone };
    const phoneInp = document.getElementById("crmVipPhoneInput");
    const aliasInp = document.getElementById("crmVipAliasInput");
    const noteInp = document.getElementById("crmVipAdminNoteInput");
    const modeSel = document.getElementById("crmVipModeSelect");
    const tierInp = document.getElementById("crmVipTierNameInput");
    const pctInp = document.getElementById("crmVipDiscountPctInput");
    const customBox = document.getElementById("crmVipCustomFields");

    if (phoneInp) phoneInp.value = phone;
    setText("crmVipPhoneDisplay", phone);
    setText("crmVipCashDisplay", C.formatVND(c.total_cash_paid || 0));
    if (aliasInp) aliasInp.value = c.display_alias || "";
    if (noteInp) noteInp.value = c.admin_note || "";

    if (c.is_vip_override) {
      if (modeSel) modeSel.value = "custom";
      if (tierInp) tierInp.value = c.vip_override_tier || c.vip_tier_label || "";
      if (pctInp) pctInp.value = c.vip_override_discount_pct ?? c.vip_discount_pct ?? "";
      if (customBox) customBox.hidden = false;
    } else {
      if (modeSel) modeSel.value = "auto";
      if (tierInp) tierInp.value = "";
      if (pctInp) pctInp.value = "";
      if (customBox) customBox.hidden = true;
    }
    C.openModal("modalCustomerVipOverride");
  }

  async function submitVipOverride() {
    const phone = (document.getElementById("crmVipPhoneInput")?.value || "").trim();
    const alias = (document.getElementById("crmVipAliasInput")?.value || "").trim();
    const note = (document.getElementById("crmVipAdminNoteInput")?.value || "").trim();
    const mode = document.getElementById("crmVipModeSelect")?.value || "auto";
    const btn = document.getElementById("btnSaveCrmVipOverride");
    if (!phone) return;

    const payload = { display_alias: alias, admin_note: note };
    if (mode === "auto") {
      payload.clear_override = true;
    } else if (mode.startsWith("tier:")) {
      const parts = mode.split(":");
      payload.vip_override_tier = parts[1] || "VIP";
      payload.vip_override_discount_pct = Number(parts[2] || 0);
    } else {
      const pctVal = Number(document.getElementById("crmVipDiscountPctInput")?.value);
      if (!Number.isInteger(pctVal) || pctVal < 0 || pctVal > 50) {
        C.showToast("% Giảm giá đặc cách phải là số nguyên từ 0 đến 50!", "error");
        return;
      }
      payload.vip_override_tier = (document.getElementById("crmVipTierNameInput")?.value || "").trim() || `VIP Đặc Cách (${pctVal}%)`;
      payload.vip_override_discount_pct = pctVal;
    }

    const origHtml = btn ? btn.innerHTML : "";
    if (btn) {
      btn.disabled = true;
      btn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Đang lưu...';
    }
    try {
      const res = await C.adminFetch(`/api/admin/customers/${encodeURIComponent(phone)}/vip-override`, {
        method: "POST",
        body: JSON.stringify(payload),
      });
      C.closeModal("modalCustomerVipOverride");
      C.showToast(res.msg || "Đã cập nhật đặc cách VIP!", "success");
      await loadCustomers();
    } catch (err) {
      if (!err.isAuthRedirect) C.showToast(err.message || "Không thể lưu đặc cách VIP.", "error");
    } finally {
      if (btn && btn.isConnected) {
        btn.disabled = false;
        btn.innerHTML = origHtml;
      }
    }
  }

  function openGiftVoucherModal(phone) {
    const phoneInp = document.getElementById("crmGiftPhoneInput");
    const amtInp = document.getElementById("crmGiftAmountInput");
    if (phoneInp) phoneInp.value = phone;
    setText("crmGiftPhoneDisplay", phone);
    if (amtInp) amtInp.value = "20000";
    document.querySelectorAll(".btn-crm-gift-preset").forEach((b) => {
      b.classList.toggle("is-selected", b.dataset.amount === "20000");
    });
    C.openModal("modalCustomerGiftVoucher");
    setTimeout(() => amtInp?.focus(), 40);
  }

  async function submitGiftVoucherAndZalo() {
    const phone = (document.getElementById("crmGiftPhoneInput")?.value || "").trim();
    const amt = parseInt(document.getElementById("crmGiftAmountInput")?.value || "0", 10);
    const note = (document.getElementById("crmGiftNoteInput")?.value || "").trim() || "Quà tri ân khách hàng thân thiết DTH Portal";
    const btn = document.getElementById("btnSubmitCrmGiftVoucher");
    if (!phone) return;
    if (!Number.isInteger(amt) || amt < 1000) {
      C.showToast("Mệnh giá voucher tặng phải từ 1.000đ trở lên.", "error");
      return;
    }

    const origHtml = btn ? btn.innerHTML : "";
    if (btn) {
      btn.disabled = true;
      btn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Đang cấp mã...';
    }
    try {
      const res = await C.adminFetch("/api/admin/refund-vouchers", {
        method: "POST",
        body: JSON.stringify({
          amount: amt,
          bound_target: phone,
          note,
        }),
      });
      const vCode = (res.voucher && res.voucher.code) || res.code || "";
      const cObj = gCustomersByPhone.get(phone);
      const greetingName = cObj && cObj.display_alias ? cObj.display_alias : "bạn";
      const thankYouMsg = `🎁 DTH Portal trân trọng gửi tặng ${greetingName} mã Voucher tri ân trị giá ${C.formatVND(amt)}!\n🎟 Mã ưu đãi riêng của bạn: ${vCode}\n👉 Bạn chỉ cần nhập mã này vào ô "Mã giảm giá / Voucher hoàn tiền" khi tạo đơn hoặc thanh toán giỏ hàng để được trừ thẳng ${C.formatVND(amt)} (dùng nhiều lần tới khi hết số dư). Cảm ơn ${greetingName} đã luôn ủng hộ DTH Portal!`;

      if (typeof C.copyText === "function") {
        await C.copyText(thankYouMsg, `Đã tạo mã ${vCode}, copy sẵn tin nhắn tri ân & mở Zalo!`);
      } else {
        C.showToast(`Đã tạo mã tri ân ${vCode}!`, "success");
      }
      C.closeModal("modalCustomerGiftVoucher");
      const digits = phone.replace(/\D+/g, "");
      if (digits) {
        window.open(`https://zalo.me/${encodeURIComponent(digits)}`, "_blank", "noopener,noreferrer");
      }
      await loadCustomers();
    } catch (err) {
      if (!err.isAuthRedirect) C.showToast(err.message || "Không thể tạo mã tri ân.", "error");
    } finally {
      if (btn && btn.isConnected) {
        btn.disabled = false;
        btn.innerHTML = origHtml;
      }
    }
  }

  function renderPager() {
    const bar = document.getElementById("crmPagerBar");
    if (!bar) return;
    const pages = Math.max(1, Number(gTotalPages || 1));
    const page = Math.min(Math.max(1, Number(gPage || 1)), pages);
    gPage = page;
    bar.hidden = pages <= 1 && Number(gFilteredTotal || 0) <= Number(gPerPage || 100);
    setText("crmPageSummary", `Trang ${page}/${pages} · ${Number(gFilteredTotal || 0).toLocaleString("vi-VN")} khách`);
    setText("crmPageLabel", `${page} / ${pages}`);
    const prev = document.getElementById("btnCrmPrevPage");
    const next = document.getElementById("btnCrmNextPage");
    if (prev) prev.disabled = page <= 1;
    if (next) next.disabled = page >= pages;
  }

  function downloadCsvBlob(rows, filename) {
    const header = ["SĐT Zalo", "Biệt danh", "Hạng VIP", "Thực nạp (đ)", "Voucher đã dùng (đ)", "Tổng đơn", "Đơn thành công", "Đơn lỗi", "Mua gần nhất", "Ghi chú"];
    const esc = (v) => `"${String(v == null ? "" : v).replace(/"/g, '""')}"`;
    const lines = [header.map(esc).join(",")];
    rows.forEach((c) => {
      lines.push([
        c.zalo_phone, c.display_alias, c.vip_tier_label, c.total_cash_paid, c.total_voucher_used,
        c.total_orders, c.success_orders, c.failed_orders, c.last_order_at, c.admin_note,
      ].map(esc).join(","));
    });
    const blob = new Blob(["\uFEFF" + lines.join("\n")], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 3000);
  }

  async function exportAllCustomersCsv() {
    const rows = [];
    let page = 1;
    let pages = 1;
    try {
      do {
        const params = buildQuery(page, 500);
        const data = await C.adminFetch(`/api/admin/customers?${params}`);
        const list = Array.isArray(data.customers) ? data.customers : [];
        list.forEach((c) => rows.push(c));
        pages = Math.max(1, Number(data.total_pages || 1));
        page += 1;
      } while (page <= pages && page <= 200);
      if (!rows.length) {
        C.showToast("Không có khách hàng nào để xuất.", "info");
        return;
      }
      downloadCsvBlob(rows, `khach_hang_crm_${Date.now()}.csv`);
      C.showToast(`Đã xuất ${rows.length.toLocaleString("vi-VN")} khách hàng ra CSV!`, "success");
    } catch (err) {
      if (!err.isAuthRedirect) C.showToast(err.message || "Không thể xuất CSV.", "error");
    }
  }

  function buildQuery(page, perPage) {
    const q = (document.getElementById("crmSearchInput")?.value || "").trim();
    const sortBy = document.getElementById("crmSortSelect")?.value || "cash_desc";
    const params = new URLSearchParams();
    params.set("page", String(page || 1));
    params.set("per_page", String(perPage || 100));
    params.set("segment", gActiveSegment || "all");
    params.set("sort", sortBy);
    if (q) params.set("q", q);
    return params.toString();
  }

  function init() {
    document.getElementById("btnReloadCrm")?.addEventListener("click", () => loadCustomers(gPage));

    document.getElementById("crmSegmentPills")?.addEventListener("click", (e) => {
      const pill = e.target.closest("[data-crm-segment]");
      if (!pill) return;
      gActiveSegment = pill.getAttribute("data-crm-segment") || "all";
      document.querySelectorAll("#crmSegmentPills .status-pill").forEach((el) => {
        el.classList.toggle("active", el === pill);
      });
      loadCustomers(1);
    });

    document.getElementById("crmSortSelect")?.addEventListener("change", () => loadCustomers(1));
    document.getElementById("crmSearchInput")?.addEventListener("input", () => {
      clearTimeout(gSearchTimer);
      gSearchTimer = setTimeout(() => loadCustomers(1), 220);
    });

    document.getElementById("btnClearCrmFilter")?.addEventListener("click", () => {
      gActiveSegment = "all";
      const searchEl = document.getElementById("crmSearchInput");
      if (searchEl) searchEl.value = "";
      document.querySelectorAll("#crmSegmentPills .status-pill").forEach((el) => {
        el.classList.toggle("active", el.getAttribute("data-crm-segment") === "all");
      });
      loadCustomers(1);
    });

    document.getElementById("btnCrmPrevPage")?.addEventListener("click", () => {
      if (gPage > 1) loadCustomers(gPage - 1);
    });
    document.getElementById("btnCrmNextPage")?.addEventListener("click", () => {
      if (gPage < gTotalPages) loadCustomers(gPage + 1);
    });
    document.getElementById("btnExportCrmCsv")?.addEventListener("click", (e) => {
      e.stopPropagation();
      e.preventDefault();
      exportAllCustomersCsv();
    }, true);

    document.getElementById("crmVipModeSelect")?.addEventListener("change", (e) => {
      const val = e.target.value;
      const customBox = document.getElementById("crmVipCustomFields");
      if (customBox) customBox.hidden = val !== "custom";
    });

    document.getElementById("crmVipOverrideForm")?.addEventListener("submit", (e) => {
      e.preventDefault();
      submitVipOverride();
    });

    document.querySelectorAll(".btn-crm-gift-preset").forEach((chip) => {
      chip.addEventListener("click", () => {
        const amtInp = document.getElementById("crmGiftAmountInput");
        if (amtInp && chip.dataset.amount) {
          amtInp.value = chip.dataset.amount;
          document.querySelectorAll(".btn-crm-gift-preset").forEach((b) => {
            b.classList.toggle("is-selected", b === chip);
          });
        }
      });
    });

    document.getElementById("crmGiftVoucherForm")?.addEventListener("submit", (e) => {
      e.preventDefault();
      submitGiftVoucherAndZalo();
    });

    document.getElementById("crmCustomersTableBody")?.addEventListener("click", (e) => {
      const btn = e.target.closest("[data-action]");
      if (!btn || btn.disabled) return;
      const act = btn.dataset.action;
      const phone = btn.dataset.phone || "";
      if (!phone) return;
      if (act === "crm-detail") openCustomerDetailModal(phone);
      else if (act === "crm-vip") openVipOverrideModal(phone);
      else if (act === "crm-gift") openGiftVoucherModal(phone);
    });

    C.registerReloadHandler(() => loadCustomers(gPage));
    loadCustomers();
  }

  C.registerPage("customers", init);
})();
