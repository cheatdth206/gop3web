/* ==========================================================================
   DTH ADMIN — Shared Orders Table Enhancement: 1-Click Quick Firewall Block
   Works seamlessly across /admin/chungsuc, /hotlike, /locket, /mxh, /premium
   ========================================================================== */
(function (global) {
  "use strict";

  function escHtml(v) {
    return String(v ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function ensureQuickBlockStyles() {
    if (document.getElementById("dthQuickFwStyles")) return;
    const style = document.createElement("style");
    style.id = "dthQuickFwStyles";
    style.textContent = [
      ".dth-qfw-backdrop{position:fixed;inset:0;z-index:1280;display:flex;align-items:center;justify-content:center;padding:14px;background:var(--admin-backdrop-bg,rgba(2,6,23,0.68));}",
      ".dth-qfw-backdrop[hidden]{display:none !important;}",
      ".dth-qfw-box{width:100%;max-width:440px;max-height:calc(100dvh - 28px);overflow-y:auto;border-radius:var(--radius-card,16px);background:var(--admin-surface,#FFFFFF);border:1px solid var(--admin-border-strong,#27253A);box-shadow:var(--admin-modal-shadow,0 12px 0 -2px rgba(39,37,58,.12));color:var(--admin-text,#14121F);}",
      ".dth-qfw-head{display:flex;align-items:center;justify-content:space-between;gap:10px;padding:14px 18px;border-bottom:1px solid var(--admin-border,#E5E2F2);}",
      ".dth-qfw-head h3{margin:0;font-size:0.98rem;display:flex;align-items:center;gap:8px;color:var(--admin-text);}",
      ".dth-qfw-body{padding:16px 18px;display:flex;flex-direction:column;gap:12px;}",
      ".dth-qfw-pills{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px;}",
      ".dth-qfw-pill{padding:9px 10px;border-radius:10px;border:1px solid var(--admin-border,#E5E2F2);background:var(--admin-surface-elevated,#F4F2FB);color:var(--admin-text);font-family:inherit;font-size:0.82rem;font-weight:700;cursor:pointer;display:inline-flex;align-items:center;justify-content:center;gap:6px;}",
      ".dth-qfw-pill.is-active{background:var(--admin-primary-btn-bg,#6459DB);border-color:var(--admin-primary-btn-bg,#6459DB);color:var(--admin-on-primary,#FFFFFF);}",
      ".dth-qfw-pill:disabled{opacity:0.45;cursor:not-allowed;}",
      ".dth-qfw-foot{display:flex;flex-wrap:wrap;justify-content:flex-end;gap:8px;padding:12px 18px 16px;border-top:1px solid var(--admin-border,#E5E2F2);background:var(--admin-surface-elevated,#F4F2FB);}",
      ".btn-quick-fw{background:var(--status-failed-bg,#FDECEC);border:1px solid var(--status-failed-border,#F3C4C4);color:var(--status-failed,#C02424);font-weight:700;}",
      ".btn-quick-fw:hover{background:#C02424;border-color:#C02424;color:#FFFFFF;}",
      "@media(max-width:640px){.dth-qfw-foot{flex-direction:column-reverse;align-items:stretch;}.dth-qfw-foot>button{width:100%;justify-content:center;}}",
    ].join("");
    document.head.appendChild(style);
  }

  function extractRowFirewallMeta(tr) {
    if (!tr) return { orderCode: "", phone: "", target: "" };
    const orderCode = String(
      tr.getAttribute("data-order-id") ||
      tr.querySelector("[data-order-code]")?.getAttribute("data-order-code") ||
      ""
    ).trim();

    let phone = String(
      tr.querySelector("[data-order-zalo]")?.getAttribute("data-order-zalo") || ""
    ).trim();
    if (!phone) {
      const zaloTd = tr.querySelector('td[data-label*="Zalo"], td[data-label*="SĐT"]');
      const copyBtn = zaloTd ? zaloTd.querySelector("[data-copy-text]") : null;
      const rawZ = copyBtn ? copyBtn.getAttribute("data-copy-text") : (zaloTd ? zaloTd.textContent : "");
      const m = String(rawZ || "").replace(/[^\d+]/g, "").match(/(?:\+?84|0)[35789]\d{8}/);
      if (m) phone = m[0];
    }

    let target = String(
      tr.querySelector('[data-action="edit-order-target"]')?.getAttribute("data-order-target") ||
      tr.querySelector("[data-order-target]")?.getAttribute("data-order-target") ||
      ""
    ).trim();
    if (!target) {
      const targetTd = tr.querySelector("td.col-target");
      const copyEl = targetTd ? targetTd.querySelector("[data-copy-text]") : null;
      const codeEl = targetTd ? targetTd.querySelector("code, a[href]") : null;
      target = String(
        (copyEl && copyEl.getAttribute("data-copy-text")) ||
        (codeEl && (codeEl.getAttribute("href") || codeEl.textContent)) ||
        ""
      ).trim();
    }

    return { orderCode, phone, target };
  }

  function extractRowOrderStatus(tr) {
    if (!tr) return "";
    const explicit = tr.getAttribute("data-order-status");
    if (explicit) return String(explicit).trim().toUpperCase();
    const pill = tr.querySelector(".admin-status-pill, .status-badge, td[data-label='Trạng Thái']");
    return String((pill && pill.textContent) || "").trim().toUpperCase();
  }

  function resolveRowActionContainer(tr) {
    if (!tr) return null;
    return (
      tr.querySelector(".admin-row-menu-panel") ||
      tr.querySelector("div.action-buttons-cell") ||
      tr.querySelector("td.action-buttons-cell") ||
      tr.querySelector('td[data-label="Hành Động"]') ||
      tr.querySelector('td[data-label="Thao Tác"]')
    );
  }

  function injectOrderStatusButtonsIntoRow(tr) {
    if (!tr || !tr.matches("tr[data-order-id]")) return;
    const actionWrap = resolveRowActionContainer(tr);
    if (!actionWrap) return;
    const isMenu = actionWrap.classList.contains("admin-row-menu-panel");

    const orderCode = String(
      tr.getAttribute("data-order-id") ||
      tr.querySelector("[data-order-code]")?.getAttribute("data-order-code") ||
      ""
    ).trim();
    if (!orderCode) return;

    const st = extractRowOrderStatus(tr);
    const canCancel = !["COMPLETED", "DONE", "SUCCESS", "CANCELLED", "CANCELED", "REFUNDED"].includes(st);
    const canRefund = tr.getAttribute("data-order-paid") === "1" && !["PENDING", "WAITING_PAYMENT", "EXPIRED", "REFUNDED", "DISPATCHING"].includes(st);

    const existingCancel = actionWrap.querySelector('[data-action="cancel-order"]');
    if (!canCancel && existingCancel) {
      existingCancel.remove();
    } else if (canCancel && !existingCancel) {
      const cancelBtn = document.createElement("button");
      cancelBtn.type = "button";
      cancelBtn.className = isMenu
        ? "admin-menu-item is-warning js-order-cancel-btn"
        : "btn-sm btn-cancel js-order-cancel-btn";
      if (isMenu) cancelBtn.setAttribute("role", "menuitem");
      cancelBtn.setAttribute("data-action", "cancel-order");
      cancelBtn.setAttribute("data-order-code", orderCode);
      cancelBtn.title = `Hủy đơn hàng #${orderCode} (CANCELLED)`;
      cancelBtn.innerHTML = '<i class="fa-solid fa-ban" aria-hidden="true"></i> <span>Hủy đơn</span>';
      const anchor = actionWrap.querySelector('.admin-menu-divider, [data-action="delete-order"], .js-quick-fw-block');
      if (anchor) actionWrap.insertBefore(cancelBtn, anchor);
      else actionWrap.appendChild(cancelBtn);
    }

    const existingRefund = actionWrap.querySelector('[data-action="refund-order"]');
    if (!canRefund && existingRefund) {
      existingRefund.remove();
    } else if (canRefund && !existingRefund) {
      const refundBtn = document.createElement("button");
      refundBtn.type = "button";
      refundBtn.className = isMenu
        ? "admin-menu-item is-pink js-order-refund-btn"
        : "btn-sm btn-refund js-order-refund-btn";
      if (isMenu) refundBtn.setAttribute("role", "menuitem");
      refundBtn.setAttribute("data-action", "refund-order");
      refundBtn.setAttribute("data-order-code", orderCode);
      refundBtn.title = `Đánh dấu hoàn tiền đơn #${orderCode} (REFUNDED)`;
      refundBtn.innerHTML = '<i class="fa-solid fa-rotate-left" aria-hidden="true"></i> <span>Hoàn tiền</span>';
      const anchor = actionWrap.querySelector('.admin-menu-divider, [data-action="delete-order"], .js-quick-fw-block');
      if (anchor) actionWrap.insertBefore(refundBtn, anchor);
      else actionWrap.appendChild(refundBtn);
    }
  }

  function injectQuickBlockButtonIntoRow(tr) {
    if (!tr || !tr.matches("tr[data-order-id]")) return;
    const actionWrap = resolveRowActionContainer(tr);
    if (!actionWrap) return;
    if (actionWrap.querySelector(".js-quick-fw-block")) return;
    const isMenu = actionWrap.classList.contains("admin-row-menu-panel");

    const meta = extractRowFirewallMeta(tr);
    if (!meta.phone && !meta.target) return;

    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = isMenu
      ? "admin-menu-item is-danger js-quick-fw-block"
      : "btn-sm btn-quick-fw js-quick-fw-block";
    if (isMenu) btn.setAttribute("role", "menuitem");
    btn.setAttribute("data-fw-order", meta.orderCode);
    btn.setAttribute("data-fw-phone", meta.phone);
    btn.setAttribute("data-fw-target", meta.target);
    btn.title = "Chặn nhanh SĐT Zalo hoặc Target của đơn này trên Tường Lửa";
    btn.innerHTML = '<i class="fa-solid fa-shield-halved" aria-hidden="true"></i> <span>Chặn nhanh</span>';
    const anchor = isMenu ? actionWrap.querySelector('[data-action="delete-order"]') : null;
    if (anchor) actionWrap.insertBefore(btn, anchor);
    else actionWrap.appendChild(btn);
  }

  function scanOrderTables() {
    document.querySelectorAll(".admin-table tbody tr[data-order-id]").forEach((tr) => {
      injectOrderStatusButtonsIntoRow(tr);
      injectQuickBlockButtonIntoRow(tr);
    });
  }

  let gModalEl = null;
  let gReturnFocus = null;

  function closeQuickFirewallModal() {
    if (!gModalEl) return;
    gModalEl.hidden = true;
    if (gReturnFocus && typeof gReturnFocus.focus === "function" && gReturnFocus.isConnected) {
      try { gReturnFocus.focus(); } catch (_) {}
    }
    gReturnFocus = null;
  }

  function ensureQuickFirewallModal() {
    if (gModalEl) return gModalEl;
    ensureQuickBlockStyles();
    const el = document.createElement("div");
    el.id = "dthQuickFirewallModal";
    el.className = "dth-qfw-backdrop";
    el.hidden = true;
    el.setAttribute("role", "dialog");
    el.setAttribute("aria-modal", "true");
    el.setAttribute("aria-labelledby", "dthQfwTitle");
    el.innerHTML =
      '<div class="dth-qfw-box">' +
        '<div class="dth-qfw-head">' +
          '<h3 id="dthQfwTitle"><i class="fa-solid fa-shield-halved text-danger" aria-hidden="true"></i> Chặn Nhanh Tường Lửa Spam</h3>' +
          '<button type="button" class="modal-close-btn" id="btnCloseQfwModal" aria-label="Đóng"><i class="fa-solid fa-xmark" aria-hidden="true"></i></button>' +
        "</div>" +
        '<form id="dthQfwForm" novalidate>' +
          '<div class="dth-qfw-body">' +
            '<div>' +
              '<label style="display:block;font-size:0.78rem;font-weight:700;color:var(--admin-muted);margin-bottom:6px;">Chọn đối tượng cần chặn</label>' +
              '<div class="dth-qfw-pills">' +
                '<button type="button" class="dth-qfw-pill is-active" data-qfw-type="phone"><i class="fa-solid fa-phone-slash" aria-hidden="true"></i> SĐT Zalo</button>' +
                '<button type="button" class="dth-qfw-pill" data-qfw-type="target"><i class="fa-solid fa-link-slash" aria-hidden="true"></i> UID / Link đích</button>' +
              "</div>" +
            "</div>" +
            '<div>' +
              '<label for="dthQfwValue" style="display:block;font-size:0.78rem;font-weight:700;color:var(--admin-muted);margin-bottom:4px;">Giá trị chặn</label>' +
              '<input type="text" id="dthQfwValue" class="admin-input font-mono" autocomplete="off" required>' +
            "</div>" +
            '<div>' +
              '<label style="display:block;font-size:0.78rem;font-weight:700;color:var(--admin-muted);margin-bottom:6px;">Thời hạn chặn</label>' +
              '<div class="dth-qfw-pills">' +
                '<button type="button" class="dth-qfw-pill is-active" data-qfw-dur="24h"><i class="fa-regular fa-clock" aria-hidden="true"></i> Tạm khóa 24 giờ</button>' +
                '<button type="button" class="dth-qfw-pill" data-qfw-dur="permanent"><i class="fa-solid fa-infinity" aria-hidden="true"></i> Chặn vĩnh viễn</button>' +
              "</div>" +
            "</div>" +
            '<div>' +
              '<label for="dthQfwReason" style="display:block;font-size:0.78rem;font-weight:700;color:var(--admin-muted);margin-bottom:4px;">Lý do chặn (tùy chọn)</label>' +
              '<input type="text" id="dthQfwReason" class="admin-input" maxlength="200" placeholder="VD: Spam đơn ảo không thanh toán">' +
            "</div>" +
          "</div>" +
          '<div class="dth-qfw-foot">' +
            '<button type="button" class="btn-admin-secondary" id="btnCancelQfwModal">Hủy</button>' +
            '<button type="submit" class="btn-admin-danger" id="btnSubmitQfwModal"><i class="fa-solid fa-shield-halved" aria-hidden="true"></i> Xác Nhận Chặn</button>' +
          "</div>" +
        "</form>" +
      "</div>";
    document.body.appendChild(el);
    gModalEl = el;

    el.addEventListener("click", (e) => {
      if (e.target === el) closeQuickFirewallModal();
    });
    el.querySelector("#btnCloseQfwModal")?.addEventListener("click", closeQuickFirewallModal);
    el.querySelector("#btnCancelQfwModal")?.addEventListener("click", closeQuickFirewallModal);
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && gModalEl && !gModalEl.hidden) {
        e.preventDefault();
        closeQuickFirewallModal();
      }
    });
    return el;
  }

  function openQuickFirewallModal(meta, triggerBtn) {
    const modal = ensureQuickFirewallModal();
    gReturnFocus = triggerBtn || document.activeElement;

    const valInput = modal.querySelector("#dthQfwValue");
    const reasonInput = modal.querySelector("#dthQfwReason");
    const typeBtns = Array.from(modal.querySelectorAll("[data-qfw-type]"));
    const durBtns = Array.from(modal.querySelectorAll("[data-qfw-dur]"));
    const form = modal.querySelector("#dthQfwForm");
    const submitBtn = modal.querySelector("#btnSubmitQfwModal");

    let activeType = meta.phone ? "phone" : "target";
    let activeDuration = "24h";

    const syncType = (nextType) => {
      activeType = nextType;
      typeBtns.forEach((b) => {
        const t = b.getAttribute("data-qfw-type");
        b.classList.toggle("is-active", t === activeType);
        b.disabled = (t === "phone" && !meta.phone) || (t === "target" && !meta.target);
      });
      if (valInput) {
        valInput.value = activeType === "phone" ? (meta.phone || "") : (meta.target || "");
      }
    };

    const syncDur = (nextDur) => {
      activeDuration = nextDur;
      durBtns.forEach((b) => b.classList.toggle("is-active", b.getAttribute("data-qfw-dur") === activeDuration));
    };

    typeBtns.forEach((b) => {
      b.onclick = () => {
        if (!b.disabled) syncType(b.getAttribute("data-qfw-type"));
      };
    });
    durBtns.forEach((b) => {
      b.onclick = () => syncDur(b.getAttribute("data-qfw-dur"));
    });

    syncType(activeType);
    syncDur("24h");
    if (reasonInput) {
      reasonInput.value = meta.orderCode ? `Chặn nhanh từ đơn #${meta.orderCode}` : "Spam đơn ảo";
    }

    form.onsubmit = async (e) => {
      e.preventDefault();
      const val = String(valInput?.value || "").trim();
      const reason = String(reasonInput?.value || "").trim();
      if (!val) {
        if (global.AdminCore) global.AdminCore.showToast("Vui lòng nhập giá trị cần chặn.", "warning");
        return;
      }
      if (!global.DthFirewallQuick || typeof global.DthFirewallQuick.quickBlock !== "function") {
        if (global.AdminCore) global.AdminCore.showToast("Mô-đun Tường Lửa chưa sẵn sàng.", "error");
        return;
      }
      const origHtml = submitBtn ? submitBtn.innerHTML : "";
      if (submitBtn) {
        submitBtn.disabled = true;
        submitBtn.innerHTML = '<i class="fa-solid fa-spinner fa-spin" aria-hidden="true"></i> Đang chặn...';
      }
      try {
        const res = await global.DthFirewallQuick.quickBlock({
          rule_type: activeType,
          value: val,
          duration: activeDuration,
          reason: reason,
        });
        if (res && res.ok) {
          closeQuickFirewallModal();
        }
      } finally {
        if (submitBtn && submitBtn.isConnected) {
          submitBtn.disabled = false;
          submitBtn.innerHTML = origHtml;
        }
      }
    };

    modal.hidden = false;
    setTimeout(() => {
      try { valInput?.focus(); } catch (_) {}
    }, 20);
  }

  let gQuickFwInitialized = false;

  function initOrdersQuickFirewall() {
    if (gQuickFwInitialized || global.__dthOrdersCommonInitialized) return;
    gQuickFwInitialized = true;
    global.__dthOrdersCommonInitialized = true;
    ensureQuickBlockStyles();
    scanOrderTables();

    const observer = new MutationObserver(() => {
      scanOrderTables();
    });
    document.querySelectorAll(".admin-table tbody").forEach((tbody) => {
      observer.observe(tbody, { childList: true });
    });

    document.addEventListener("click", (e) => {
      const btn = e.target.closest(".js-quick-fw-block");
      if (!btn) return;
      e.preventDefault();
      const meta = {
        orderCode: String(btn.getAttribute("data-fw-order") || "").trim(),
        phone: String(btn.getAttribute("data-fw-phone") || "").trim(),
        target: String(btn.getAttribute("data-fw-target") || "").trim(),
      };
      openQuickFirewallModal(meta, btn);
    });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", initOrdersQuickFirewall);
  } else {
    initOrdersQuickFirewall();
  }

  global.DthOrdersCommon = {
    scanOrderTables,
    openQuickFirewallModal,
    escHtml,
  };
})(window);
