/* ==========================================================================
   DTHub Admin VIP Operations JS (Cluster 4 & 5)
   - Unified Support Inbox (/admin/inbox)
   - Neon DB Health & 90-Day Safe Cleanup (/admin/db-health)
   - Dashboard Executive Brief & Luxury KPI Card buttons
   ========================================================================== */
(function () {
  "use strict";

  function esc(s) {
    return String(s == null ? "" : s)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function notify(msg, type) {
    if (typeof window.showToast === "function") {
      window.showToast(msg, type || "info");
    } else if (window.AdminCore && typeof window.AdminCore.showToast === "function") {
      window.AdminCore.showToast(msg, type || "info");
    } else {
      window.alert(msg);
    }
  }

  async function vipFetch(url, options) {
    const opts = Object.assign({ credentials: "include" }, options || {});
    if (typeof window.adminFetch === "function") {
      return window.adminFetch(url, opts);
    }
    const headers = new Headers(opts.headers || {});
    if (!headers.has("X-Requested-With")) {
      headers.set("X-Requested-With", "XMLHttpRequest");
    }
    if (typeof opts.body === "string" && !headers.has("Content-Type")) {
      headers.set("Content-Type", "application/json");
    }
    try {
      const tok = (window.sessionStorage && window.sessionStorage.getItem("dth_admin_token")) || "";
      if (tok && !headers.has("X-Admin-Token")) {
        headers.set("X-Admin-Token", tok);
      }
    } catch (_) {}
    opts.headers = headers;
    const res = await fetch(url, opts);
    const data = await res.json().catch(function () { return {}; });
    if (!res.ok) {
      const err = new Error(data.error || data.msg || data.message || ("HTTP " + res.status));
      err.status = res.status;
      throw err;
    }
    return data;
  }

  // --------------------------------------------------------------------------
  // 11. UNIFIED SUPPORT INBOX
  // --------------------------------------------------------------------------
  function initAdminInbox() {
    const listEl = document.getElementById("inboxTicketsList");
    if (!listEl || listEl.dataset.vipBound === "1") return;
    listEl.dataset.vipBound = "1";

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
    let searchTimer = null;

    async function loadTickets() {
      const qs = new URLSearchParams();
      if (statusSel && statusSel.value) qs.set("status", statusSel.value);
      if (sourceSel && sourceSel.value) qs.set("source", sourceSel.value);
      if (searchInput && searchInput.value.trim()) qs.set("q", searchInput.value.trim());

      try {
        const d = await vipFetch("/api/admin/inbox/tickets?" + qs.toString());
        if (!d || d.ok === false) {
          listEl.innerHTML = '<p class="text-danger" style="font-size:0.84rem;">' + esc((d && (d.error || d.msg)) || "Không thể tải danh sách phiếu.") + "</p>";
          return;
        }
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
            '<button type="button" class="inbox-item' + (t.id === activeTicketId ? " active" : "") + '" data-ticket-id="' + esc(t.id) + '">' +
              '<div style="display:flex;justify-content:space-between;align-items:center;gap:6px;margin-bottom:4px;">' +
                '<strong class="tabular-nums">#' + esc(t.ticket_code) + "</strong>" +
                '<span class="inbox-pill ' + esc(stCls) + '">' + esc(t.status) + "</span>" +
              "</div>" +
              '<div style="font-size:0.84rem;font-weight:600;margin-bottom:3px;">' + esc(t.subject || "(Không tiêu đề)") + "</div>" +
              '<div style="font-size:0.74rem;color:var(--admin-muted);">' + esc(srcLabel) + (t.zalo_phone ? " • " + esc(t.zalo_phone) : "") + (t.order_code ? " • #" + esc(t.order_code) : "") + "</div>" +
            "</button>"
          );
        }).join("");
      } catch (err) {
        if (err && err.isAuthRedirect) return;
        listEl.innerHTML = '<p class="text-danger" style="font-size:0.84rem;">' + esc((err && err.message) || "Không thể tải danh sách phiếu.") + "</p>";
      }
    }

    async function openTicket(tid) {
      activeTicketId = tid;
      listEl.querySelectorAll(".inbox-item").forEach(function (el) {
        el.classList.toggle("active", Number(el.getAttribute("data-ticket-id")) === Number(tid));
      });
      try {
        const d = await vipFetch("/api/admin/inbox/tickets/" + encodeURIComponent(tid));
        if (!d || d.ok === false || !d.ticket) {
          if (replyFb) replyFb.textContent = (d && (d.error || d.msg)) || "Không thể tải chi tiết phiếu.";
          return;
        }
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
                '<div style="font-size:0.72rem;font-weight:700;color:var(--admin-muted);margin-bottom:4px;">' +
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
            html += '<div style="color:var(--admin-muted);margin-top:4px;">Chưa tìm thấy đơn khớp.</div>';
          } else {
            orders.forEach(function (o) {
              html += '<div style="margin-top:6px;padding-top:6px;border-top:1px solid var(--admin-border);"><strong>#' + esc(o.order_id) + "</strong> (" + esc(o.status) + ")<br>" + esc(o.package_name) + ' — <strong class="tabular-nums">' + esc(o.amount_formatted) + "</strong></div>";
            });
          }
          html += "</div>";
          html += '<div class="inbox-ctx-card"><strong>Giao dịch Bank (' + txs.length + ")</strong>";
          if (!txs.length) {
            html += '<div style="color:var(--admin-muted);margin-top:4px;">Chưa có giao dịch đối soát.</div>';
          } else {
            txs.forEach(function (tx) {
              html += '<div style="margin-top:6px;padding-top:6px;border-top:1px solid var(--admin-border);"><code>' + esc(tx.trans_id) + '</code> • <span class="tabular-nums">' + Number(tx.amount || 0).toLocaleString("vi-VN") + "đ</span></div>";
            });
          }
          html += "</div>";
          ctxEl.innerHTML = html;
        }
      } catch (err) {
        if (err && err.isAuthRedirect) return;
        notify((err && err.message) || "Không thể mở chi tiết phiếu hỗ trợ.", "error");
      }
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
        const sendBtn = document.getElementById("btnInboxSendReply");
        if (sendBtn) sendBtn.disabled = true;
        if (replyFb) replyFb.textContent = "Đang gửi phản hồi...";
        try {
          const d = await vipFetch("/api/admin/inbox/tickets/" + encodeURIComponent(activeTicketId) + "/reply", {
            method: "POST",
            body: JSON.stringify({ body: text })
          });
          if (!d || d.ok === false) {
            if (replyFb) replyFb.textContent = (d && (d.error || d.msg)) || "Lỗi khi gửi phản hồi.";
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
        } catch (err) {
          if (err && err.isAuthRedirect) return;
          if (replyFb) replyFb.textContent = (err && err.message) || "Lỗi kết nối máy chủ.";
        } finally {
          if (sendBtn) sendBtn.disabled = false;
        }
      });
    }

    if (closeBtn) {
      closeBtn.addEventListener("click", async function () {
        if (!activeTicketId) return;
        closeBtn.disabled = true;
        try {
          const d = await vipFetch("/api/admin/inbox/tickets/" + encodeURIComponent(activeTicketId) + "/status", {
            method: "POST",
            body: JSON.stringify({ status: "CLOSED" })
          });
          if (d && d.ok === false) {
            notify(d.error || d.msg || "Không thể đóng phiếu hỗ trợ.", "error");
            return;
          }
          notify("Đã đóng phiếu hỗ trợ.", "success");
          await openTicket(activeTicketId);
          await loadTickets();
        } catch (err) {
          if (err && err.isAuthRedirect) return;
          notify((err && err.message) || "Không thể đóng phiếu hỗ trợ.", "error");
        } finally {
          closeBtn.disabled = false;
        }
      });
    }

    if (statusSel) statusSel.addEventListener("change", loadTickets);
    if (sourceSel) sourceSel.addEventListener("change", loadTickets);
    if (searchInput) {
      searchInput.addEventListener("input", function () {
        clearTimeout(searchTimer);
        searchTimer = setTimeout(loadTickets, 250);
      });
    }
    if (refreshBtn) refreshBtn.addEventListener("click", loadTickets);
    loadTickets();
  }

  // --------------------------------------------------------------------------
  // 12. NEON DB HEALTH & SAFE 90-DAY CLEANUP
  // --------------------------------------------------------------------------
  function initDbHealth() {
    const tbody = document.getElementById("dbhTablesBody");
    if (!tbody || tbody.dataset.vipBound === "1") return;
    tbody.dataset.vipBound = "1";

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
        const d = await vipFetch("/api/admin/db-health/stats");
        if (!d || d.ok === false) {
          tbody.innerHTML = '<tr><td colspan="3" class="text-danger">' + esc((d && (d.error || d.msg)) || "Không thể tải thông số DB.") + "</td></tr>";
        } else {
          if (totalEl) totalEl.textContent = d.total_mb + " MB / " + d.cap_mb + " MB (" + d.usage_pct + "%)";
          if (barEl) barEl.style.width = Math.min(100, Number(d.usage_pct || 0)) + "%";
          if (dialectEl) dialectEl.textContent = "Engine: " + (d.dialect || "unknown") + " • Trạng thái: " + String(d.status_level || "ok").toUpperCase();
          if (cleanableEl) cleanableEl.textContent = String((d.cleanable && d.cleanable.total_cleanable_rows) || 0);
          tbody.innerHTML = (d.tables || []).map(function (t) {
            return '<tr><td><code>' + esc(t.table) + '</code></td><td class="tabular-nums">' + Number(t.rows || 0).toLocaleString("vi-VN") + '</td><td class="tabular-nums">' + esc(t.size_mb) + " MB</td></tr>";
          }).join("") || '<tr><td colspan="3" class="text-muted">Chưa có dữ liệu bảng.</td></tr>';
        }
      } catch (err) {
        if (!(err && err.isAuthRedirect)) {
          tbody.innerHTML = '<tr><td colspan="3" class="text-danger">' + esc((err && err.message) || "Không thể đo kích thước DB.") + "</td></tr>";
        }
      }

      if (abuseBody) {
        try {
          const da = await vipFetch("/api/admin/vip/abuse-logs?limit=30");
          if (da && da.ok !== false) {
            const logs = da.logs || [];
            abuseBody.innerHTML = logs.length
              ? logs.map(function (l) {
                  return '<tr><td class="tabular-nums">' + esc(l.created_at) + "</td><td><code>" + esc(l.signal_type) + "</code></td><td>" + esc(l.ip_address || l.phone) + "</td><td>" + esc(l.detail) + "</td><td>" + (l.blocked ? "BLOCKED" : "LOG") + "</td></tr>";
                }).join("")
              : '<tr><td colspan="5" class="text-muted">Chưa ghi nhận tín hiệu gian lận nào.</td></tr>';
          }
        } catch (err) {
          if (!(err && err.isAuthRedirect)) {
            abuseBody.innerHTML = '<tr><td colspan="5" class="text-danger">' + esc((err && err.message) || "Không thể tải nhật ký chống gian lận.") + "</td></tr>";
          }
        }
      }
    }

    if (cleanupBtn) {
      cleanupBtn.addEventListener("click", async function () {
        cleanupBtn.disabled = true;
        if (resultEl) resultEl.textContent = "Đang dọn nháp & log cũ > 90 ngày (bảo toàn 100% đơn hàng & giao dịch)...";
        try {
          const d = await vipFetch("/api/admin/db-health/cleanup", { method: "POST", body: "{}" });
          const msg = d.msg || d.error || "Hoàn tất dọn dẹp.";
          if (resultEl) resultEl.textContent = msg;
          notify(msg, d.ok === false ? "error" : "success");
          await loadStats();
        } catch (err) {
          if (err && err.isAuthRedirect) return;
          const errMsg = (err && err.message) || "Lỗi kết nối khi dọn dẹp.";
          if (resultEl) resultEl.textContent = errMsg;
          notify(errMsg, "error");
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

    if (btnReport && btnReport.dataset.vipBound !== "1") {
      btnReport.dataset.vipBound = "1";
      btnReport.addEventListener("click", async function () {
        btnReport.disabled = true;
        try {
          const d = await vipFetch("/api/admin/vip/send-report", { method: "POST", body: "{}" });
          if (d && d.ok !== false) {
            notify(d.msg || "Đã gửi Báo Cáo Điều Hành (/report) qua Telegram Admin!", "success");
          } else {
            notify((d && (d.error || d.msg)) || "Gửi báo cáo thất bại.", "error");
          }
        } catch (err) {
          if (!(err && err.isAuthRedirect)) {
            notify((err && err.message) || "Gửi báo cáo thất bại.", "error");
          }
        } finally {
          btnReport.disabled = false;
        }
      });
    }
    if (btnKpi && btnKpi.dataset.vipBound !== "1") {
      btnKpi.dataset.vipBound = "1";
      btnKpi.addEventListener("click", async function () {
        btnKpi.disabled = true;
        try {
          const d = await vipFetch("/api/admin/vip/send-kpi-card", { method: "POST", body: "{}" });
          if (d && d.ok !== false) {
            notify(d.msg || "Đã xuất & gửi Thẻ Ảnh KPI 1080×1350 qua Telegram Admin!", "success");
          } else {
            notify((d && (d.error || d.msg)) || "Xuất ảnh KPI thất bại.", "error");
          }
        } catch (err) {
          if (!(err && err.isAuthRedirect)) {
            notify((err && err.message) || "Xuất ảnh KPI thất bại.", "error");
          }
        } finally {
          btnKpi.disabled = false;
        }
      });
    }
  }

  function bootVipOps() {
    initAdminInbox();
    initDbHealth();
    initDashboardVipButtons();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", bootVipOps);
  } else {
    bootVipOps();
  }
})();
