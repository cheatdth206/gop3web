/* ==========================================================================
   DTHub Admin VIP Operations JS (Cluster 4 & 5)
   - Unified Support Inbox (/admin/inbox)
   - Neon DB Health & 90-Day Safe Cleanup (/admin/db-health)
   - Dashboard Executive Brief & Luxury KPI Card buttons
   ========================================================================== */
(function () {
  "use strict";

  const CSRF_HDRS = {
    "Content-Type": "application/json",
    "X-Requested-With": "XMLHttpRequest"
  };

  function esc(s) {
    return String(s == null ? "" : s)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  // --------------------------------------------------------------------------
  // 11. UNIFIED SUPPORT INBOX
  // --------------------------------------------------------------------------
  function initAdminInbox() {
    const listEl = document.getElementById("inboxTicketsList");
    if (!listEl) return;

    const statusSel = document.getElementById("inboxStatusFilter");
    const sourceSel = document.getElementById("inboxSourceFilter");
    const searchInput = document.getElementById("inboxSearchInput");
    const refreshBtn = document.getElementById("btnInboxRefresh");
    const threadEl = document.getElementById("inboxMessagesThread");
    const titleEl = document.getElementById("inboxActiveTitle");
    const metaEl = document.getElementById("inboxActiveMeta");
    const ctxEl = document.getElementById("inboxCustomerContext");
    const replyForm = document.getElementById("inboxReplyForm");
    const replyBody = document.getElementById("inboxReplyBody");
    const replyFb = document.getElementById("inboxReplyFeedback");
    const closeBtn = document.getElementById("btnInboxMarkClosed");
    const openBadge = document.getElementById("inboxOpenBadge");

    let activeTicketId = null;

    async function loadTickets() {
      const qs = new URLSearchParams();
      if (statusSel && statusSel.value) qs.set("status", statusSel.value);
      if (sourceSel && sourceSel.value) qs.set("source", sourceSel.value);
      if (searchInput && searchInput.value.trim()) qs.set("q", searchInput.value.trim());

      try {
        const r = await fetch("/api/admin/inbox/tickets?" + qs.toString());
        const d = await r.json();
        if (!d.ok) return;
        if (openBadge) openBadge.textContent = (d.open_count || 0) + " OPEN";
        const rows = d.tickets || [];
        if (!rows.length) {
          listEl.innerHTML = '<p class="text-muted" style="font-size:0.84rem;">Không có phiếu hỗ trợ nào khớp bộ lọc.</p>';
          return;
        }
        listEl.innerHTML = rows.map(function (t) {
          const stCls = String(t.status || "OPEN").toLowerCase();
          const srcLabel = t.source === "telegram" ? "Telegram" : "Web";
          return (
            '<button type="button" class="inbox-item' + (t.id === activeTicketId ? " active" : "") + '" data-ticket-id="' + t.id + '">' +
              '<div style="display:flex;justify-content:space-between;align-items:center;gap:6px;margin-bottom:4px;">' +
                "<strong>#" + esc(t.ticket_code) + "</strong>" +
                '<span class="inbox-pill ' + esc(stCls) + '">' + esc(t.status) + "</span>" +
              "</div>" +
              '<div style="font-size:0.84rem;font-weight:600;margin-bottom:3px;">' + esc(t.subject || "(Không tiêu đề)") + "</div>" +
              '<div style="font-size:0.74rem;opacity:0.72;">' + esc(srcLabel) + (t.zalo_phone ? " • " + esc(t.zalo_phone) : "") + (t.order_code ? " • #" + esc(t.order_code) : "") + "</div>" +
            "</button>"
          );
        }).join("");
      } catch (_) {}
    }

    async function openTicket(tid) {
      activeTicketId = tid;
      listEl.querySelectorAll(".inbox-item").forEach(function (el) {
        el.classList.toggle("active", Number(el.getAttribute("data-ticket-id")) === Number(tid));
      });
      try {
        const r = await fetch("/api/admin/inbox/tickets/" + tid);
        const d = await r.json();
        if (!d.ok) return;
        const t = d.ticket;
        if (titleEl) titleEl.textContent = "#" + t.ticket_code + " — " + (t.subject || "Hỗ trợ khách hàng");
        if (metaEl) metaEl.textContent = "Nguồn: " + t.source + " • Trạng thái: " + t.status + (t.zalo_phone ? " • Zalo: " + t.zalo_phone : "") + (t.telegram_chat_id ? " • Tele ID: " + t.telegram_chat_id : "");
        if (replyForm) replyForm.hidden = false;
        if (closeBtn) closeBtn.hidden = t.status === "CLOSED";

        const msgs = d.messages || [];
        if (threadEl) {
          threadEl.innerHTML = msgs.map(function (m) {
            return (
              '<div class="inbox-bubble ' + esc(m.sender) + '">' +
                '<div style="font-size:0.72rem;font-weight:700;opacity:0.75;margin-bottom:4px;">' +
                  (m.sender === "admin" ? "Admin DTHub" : "Khách hàng") + " • " + esc(m.created_at || "") +
                "</div>" +
                "<div>" + esc(m.body) + "</div>" +
              "</div>"
            );
          }).join("");
          threadEl.scrollTop = threadEl.scrollHeight;
        }

        if (ctxEl) {
          const prof = d.customer_profile || {};
          const orders = prof.orders || [];
          const txs = prof.bank_transactions || [];
          let html = '<div class="inbox-ctx-card"><strong>Thông tin khách</strong><div>Zalo: ' + esc(prof.zalo_phone || "Chưa có") + "</div><div>Tele Chat ID: " + esc(prof.telegram_chat_id || "—") + "</div></div>";
          html += '<div class="inbox-ctx-card"><strong>Đơn hàng gần đây (' + orders.length + ")</strong>";
          if (!orders.length) {
            html += '<div style="opacity:0.7;margin-top:4px;">Chưa tìm thấy đơn khớp.</div>';
          } else {
            orders.forEach(function (o) {
              html += '<div style="margin-top:6px;padding-top:6px;border-top:1px solid rgba(255,255,255,0.08);"><strong>#' + esc(o.order_id) + "</strong> (" + esc(o.status) + ")<br>" + esc(o.package_name) + " — <strong>" + esc(o.amount_formatted) + "</strong></div>";
            });
          }
          html += "</div>";
          html += '<div class="inbox-ctx-card"><strong>Giao dịch Bank (' + txs.length + ")</strong>";
          if (!txs.length) {
            html += '<div style="opacity:0.7;margin-top:4px;">Chưa có giao dịch đối soát.</div>';
          } else {
            txs.forEach(function (tx) {
              html += '<div style="margin-top:6px;padding-top:6px;border-top:1px solid rgba(255,255,255,0.08);"><code>' + esc(tx.trans_id) + "</code> • " + Number(tx.amount || 0).toLocaleString("vi-VN") + "đ</div>";
            });
          }
          html += "</div>";
          ctxEl.innerHTML = html;
        }
      } catch (_) {}
    }

    listEl.addEventListener("click", function (ev) {
      const btn = ev.target && ev.target.closest ? ev.target.closest("[data-ticket-id]") : null;
      if (btn) openTicket(Number(btn.getAttribute("data-ticket-id")));
    });

    if (replyForm) {
      replyForm.addEventListener("submit", async function (ev) {
        ev.preventDefault();
        if (!activeTicketId || !replyBody) return;
        const text = replyBody.value.trim();
        if (!text) return;
        if (replyFb) replyFb.textContent = "Đang gửi phản hồi...";
        try {
          const r = await fetch("/api/admin/inbox/tickets/" + activeTicketId + "/reply", {
            method: "POST",
            headers: CSRF_HDRS,
            body: JSON.stringify({ body: text })
          });
          const d = await r.json();
          if (!r.ok || !d.ok) {
            if (replyFb) replyFb.textContent = d.error || "Lỗi khi gửi phản hồi.";
            return;
          }
          replyBody.value = "";
          if (replyFb) {
            replyFb.textContent = d.telegram_pushed
              ? "Đã lưu và đẩy thẳng tin nhắn về Telegram @huonglyai_bot của khách!"
              : "Đã lưu phản hồi thành công!";
          }
          await openTicket(activeTicketId);
          await loadTickets();
        } catch (_) {
          if (replyFb) replyFb.textContent = "Lỗi kết nối máy chủ.";
        }
      });
    }

    if (closeBtn) {
      closeBtn.addEventListener("click", async function () {
        if (!activeTicketId) return;
        await fetch("/api/admin/inbox/tickets/" + activeTicketId + "/status", {
          method: "POST",
          headers: CSRF_HDRS,
          body: JSON.stringify({ status: "CLOSED" })
        });
        await openTicket(activeTicketId);
        await loadTickets();
      });
    }

    if (statusSel) statusSel.addEventListener("change", loadTickets);
    if (sourceSel) sourceSel.addEventListener("change", loadTickets);
    if (searchInput) searchInput.addEventListener("input", loadTickets);
    if (refreshBtn) refreshBtn.addEventListener("click", loadTickets);
    loadTickets();
  }

  // --------------------------------------------------------------------------
  // 12. NEON DB HEALTH & SAFE 90-DAY CLEANUP
  // --------------------------------------------------------------------------
  function initDbHealth() {
    const tbody = document.getElementById("dbhTablesBody");
    if (!tbody) return;

    const totalEl = document.getElementById("dbhTotalMb");
    const barEl = document.getElementById("dbhUsageBar");
    const dialectEl = document.getElementById("dbhDialectMeta");
    const cleanableEl = document.getElementById("dbhCleanableTotal");
    const cleanupBtn = document.getElementById("btnRunSafeCleanup");
    const refreshBtn = document.getElementById("btnRefreshDbHealth");
    const resultEl = document.getElementById("dbhCleanupResult");
    const abuseBody = document.getElementById("dbhAbuseBody");

    async function loadStats() {
      try {
        const r = await fetch("/api/admin/db-health/stats");
        const d = await r.json();
        if (!d.ok) return;
        if (totalEl) totalEl.textContent = d.total_mb + " MB / " + d.cap_mb + " MB (" + d.usage_pct + "%)";
        if (barEl) barEl.style.width = Math.min(100, d.usage_pct) + "%";
        if (dialectEl) dialectEl.textContent = "Engine: " + d.dialect + " • Trạng thái: " + d.status_level.toUpperCase();
        if (cleanableEl) cleanableEl.textContent = String((d.cleanable && d.cleanable.total_cleanable_rows) || 0);
        tbody.innerHTML = (d.tables || []).map(function (t) {
          return "<tr><td><code>" + esc(t.table) + "</code></td><td>" + Number(t.rows || 0).toLocaleString("vi-VN") + "</td><td>" + esc(t.size_mb) + " MB</td></tr>";
        }).join("");
      } catch (_) {}

      try {
        const ra = await fetch("/api/admin/vip/abuse-logs?limit=30");
        const da = await ra.json();
        if (da.ok && abuseBody) {
          const logs = da.logs || [];
          abuseBody.innerHTML = logs.length
            ? logs.map(function (l) {
                return "<tr><td>" + esc(l.created_at) + "</td><td><code>" + esc(l.signal_type) + "</code></td><td>" + esc(l.ip_address || l.phone) + "</td><td>" + esc(l.detail) + "</td><td>" + (l.blocked ? "BLOCKED" : "LOG") + "</td></tr>";
              }).join("")
            : '<tr><td colspan="5">Chưa ghi nhận tín hiệu gian lận nào.</td></tr>';
        }
      } catch (_) {}
    }

    if (cleanupBtn) {
      cleanupBtn.addEventListener("click", async function () {
        cleanupBtn.disabled = true;
        if (resultEl) resultEl.textContent = "Đang dọn nháp & log cũ > 90 ngày (bảo toàn 100% đơn hàng & giao dịch)...";
        try {
          const r = await fetch("/api/admin/db-health/cleanup", { method: "POST", headers: CSRF_HDRS, body: "{}" });
          const d = await r.json();
          if (resultEl) resultEl.textContent = d.msg || d.error || "Hoàn tất dọn dẹp.";
          await loadStats();
        } catch (_) {
          if (resultEl) resultEl.textContent = "Lỗi kết nối khi dọn dẹp.";
        } finally {
          cleanupBtn.disabled = false;
        }
      });
    }
    if (refreshBtn) refreshBtn.addEventListener("click", loadStats);
    loadStats();
  }

  // --------------------------------------------------------------------------
  // 13 & 14. DASHBOARD EXECUTIVE REPORT & KPI CARD BUTTONS
  // --------------------------------------------------------------------------
  function initDashboardVipButtons() {
    const btnReport = document.getElementById("btnDashSendExecReport");
    const btnKpi = document.getElementById("btnDashSendKpiCard");

    if (btnReport) {
      btnReport.addEventListener("click", async function () {
        btnReport.disabled = true;
        try {
          const r = await fetch("/api/admin/vip/send-report", { method: "POST", headers: CSRF_HDRS, body: "{}" });
          const d = await r.json();
          alert(d.ok ? "Đã gửi Báo Cáo Điều Hành (/report) qua Telegram Admin!" : (d.error || "Gửi báo cáo thất bại."));
        } finally {
          btnReport.disabled = false;
        }
      });
    }
    if (btnKpi) {
      btnKpi.addEventListener("click", async function () {
        btnKpi.disabled = true;
        try {
          const r = await fetch("/api/admin/vip/send-kpi-card", { method: "POST", headers: CSRF_HDRS, body: "{}" });
          const d = await r.json();
          alert(d.ok ? "Đã xuất & gửi Thẻ Ảnh KPI 1080×1350 qua Telegram Admin!" : (d.error || "Xuất ảnh KPI thất bại."));
        } finally {
          btnKpi.disabled = false;
        }
      });
    }
  }

  document.addEventListener("DOMContentLoaded", function () {
    initAdminInbox();
    initDbHealth();
    initDashboardVipButtons();
  });
})();
