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
    if (["POST", "PUT", "PATCH", "DELETE"].includes(String((opts || {}).method || "GET").toUpperCase())) {
      throw new Error("Hãy tải lại trang quản trị để xác thực yêu cầu.");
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
  // 11. UNIFIED SUPPORT INBOX (WAVE 5: REAL-TIME 8S LIVE SYNC + ZERO FLICKER)
  // --------------------------------------------------------------------------
  function initAdminInbox() {
    const listEl = document.getElementById("inboxTicketsList") || document.getElementById("inboxTicketList");
    if (!listEl || listEl.dataset.vipBound === "1") return;
    listEl.dataset.vipBound = "1";

    const LIVE_SYNC_INTERVAL_MS = 8000;
    const LIVE_IDLE_LIMIT_MS = 5 * 60 * 1000; // 300000ms

    const statusSel = document.getElementById("inboxStatusFilter");
    const statusChipsRoot = document.getElementById("inboxStatusChips");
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
    const needsReplyBadge = document.getElementById("inboxNeedsReplyBadge");
    const liveIndicatorEl = document.getElementById("inboxLiveIndicator");
    const liveStatusTextEl = document.getElementById("inboxLiveStatusText");

    let page = 1;
    const prevPageBtn = document.getElementById("inboxPagePrev");
    const nextPageBtn = document.getElementById("inboxPageNext");
    const pageLabel = document.getElementById("inboxPageLabel");
    let activeTicketId = null;
    let renderedThreadTicketId = null;
    let renderedMessageKeys = new Set();
    let activeHeaderSig = "";
    let activeContextSig = "";
    let searchTimer = null;
    let listReqSeq = 0;
    let openReqSeq = 0;
    let isLiveSyncing = false;
    let liveTimer = null;
    let lastActivityAt = Date.now();
    let lastProgrammaticScrollAt = 0;
    let wasPausedByIdle = false;
    let initialAutoOpenDone = false;
    let broadenedForQueryTicket = false;
    let hasInitializedList = false;

    const knownTicketMeta = new Map();
    const draftsByTicket = new Map();

    let pendingQueryTicket = "";
    try {
      pendingQueryTicket = String(new URLSearchParams(window.location.search).get("ticket") || "").trim();
    } catch (_) {}

    function isOnInboxPage() {
      const root =
        document.getElementById("inboxTicketsList") ||
        document.getElementById("inboxTicketList") ||
        document.getElementById("panel-inbox");
      return Boolean(root && root.isConnected);
    }

    function syncSidebarInboxBadge(openCount) {
      const num = Math.max(0, Math.round(Number(openCount) || 0));
      if (window.AdminCore && typeof window.AdminCore.updateInboxBadgeCount === "function") {
        window.AdminCore.updateInboxBadgeCount(num);
        return;
      }
      const badge = document.getElementById("badgeCountInbox");
      if (badge) {
        badge.textContent = String(num);
        badge.classList.toggle("has-unread", num > 0);
      }
    }

    function isAlertSoundOn() {
      if (window.AdminCore && typeof window.AdminCore.isAlertSoundEnabled === "function") {
        return window.AdminCore.isAlertSoundEnabled();
      }
      try {
        return localStorage.getItem("dth_admin_alert_sound") === "1";
      } catch (_) {
        return false;
      }
    }

    function playGentleNotifyBeep() {
      if (!isAlertSoundOn()) return;
      if (window.AdminCore && typeof window.AdminCore.playNotifyBeep === "function") {
        window.AdminCore.playNotifyBeep();
      }
    }

    function formatTimeLabel(val) {
      if (val === null || val === undefined || val === "") return "";
      const raw = String(val).trim();
      if (!raw) return "";
      if (window.AdminCore && typeof window.AdminCore.formatTimeVN === "function") {
        const formatted = window.AdminCore.formatTimeVN(val);
        return formatted === "-" ? "" : formatted;
      }
      return raw;
    }

    function formatMoney(amount, formatted) {
      const preset = String(formatted || "").trim();
      if (preset) return preset;
      if (window.AdminCore && typeof window.AdminCore.formatVND === "function") {
        return window.AdminCore.formatVND(amount);
      }
      return Math.round(Number(amount || 0)).toLocaleString("vi-VN") + "đ";
    }

    function isTicketNeedsReply(t) {
      if (!t || typeof t !== "object") return false;
      if (typeof t.needs_reply === "boolean") return t.needs_reply;
      const st = String(t.status || "").toUpperCase();
      const lastSender = String(t.last_message_sender || "").toLowerCase();
      return st === "OPEN" && lastSender !== "admin";
    }

    function truncateSnippet(raw, maxLen) {
      const clean = String(raw || "").replace(/\s+/g, " ").trim();
      if (!clean) return "";
      const limit = maxLen || 100;
      return clean.length > limit ? clean.slice(0, limit - 1) + "…" : clean;
    }

    function getMessageKey(m, idx) {
      if (m && m.id !== undefined && m.id !== null && m.id !== "") {
        return "id:" + String(m.id);
      }
      return (
        "idx:" +
        String(idx) +
        "|" +
        String((m && m.sender) || "") +
        "|" +
        String((m && m.created_at) || "") +
        "|" +
        String((m && m.body) || "")
      );
    }

    function setReplyFeedback(msg, kind) {
      if (!replyFb) return;
      replyFb.textContent = msg || "";
      replyFb.className = "inbox-reply-feedback" + (kind ? " is-" + kind : "");
    }

    function syncStatusChips(val) {
      if (!statusChipsRoot) return;
      const norm = String(val || "").toUpperCase();
      statusChipsRoot.querySelectorAll("[data-inbox-status]").forEach(function (btn) {
        const bVal = String(btn.getAttribute("data-inbox-status") || "").toUpperCase();
        const isActive = bVal === norm;
        btn.classList.toggle("active", isActive);
        btn.setAttribute("aria-pressed", isActive ? "true" : "false");
      });
    }

    function updateLiveIndicator(state) {
      if (!liveIndicatorEl) return;
      const isPaused = state !== "live";
      liveIndicatorEl.classList.toggle("is-paused", isPaused);
      if (liveStatusTextEl) {
        if (state === "idle") {
          liveStatusTextEl.textContent = "Tạm nghỉ (>5p)";
        } else if (state === "hidden") {
          liveStatusTextEl.textContent = "Tạm dừng (ẩn tab)";
        } else {
          liveStatusTextEl.textContent = "Trực tiếp (8s)";
        }
      }
    }

    function scrollThreadToBottom(smooth) {
      if (!threadEl) return;
      const applyScroll = function () {
        if (!threadEl.isConnected) return;
        lastProgrammaticScrollAt = Date.now();
        if (smooth && typeof threadEl.scrollTo === "function") {
          try {
            threadEl.scrollTo({ top: threadEl.scrollHeight, behavior: "smooth" });
            return;
          } catch (_) {}
        }
        threadEl.scrollTop = threadEl.scrollHeight;
      };
      applyScroll();
      if (typeof window.requestAnimationFrame === "function") {
        window.requestAnimationFrame(applyScroll);
      }
    }

    function orderStatusClass(status) {
      const st = String(status || "PENDING").trim().toUpperCase();
      if (st === "COMPLETED" || st === "DONE" || st === "ACTIVE") return "is-completed";
      if (st === "PROCESSING" || st === "PAID" || st === "USED") return "is-processing";
      if (["FAILED", "ERROR", "CANCELLED", "CANCELED", "REFUNDED", "EXPIRED", "REVOKED"].indexOf(st) !== -1) return "is-failed";
      return "is-pending";
    }

    function buildTicketItemInnerHtml(t, needsReply) {
      const stUpper = String(t.status || "OPEN").toUpperCase();
      const stCls = stUpper.toLowerCase();
      const isTg = String(t.source || "").toLowerCase() === "telegram";
      const srcLabel = isTg ? "Telegram" : "Web";
      const srcIcon = isTg ? "fa-brands fa-telegram" : "fa-solid fa-globe";

      const lastSender = String(t.last_message_sender || "").toLowerCase();
      const rawSnippet = truncateSnippet(t.last_message_body, 96);
      const previewPrefix = rawSnippet ? (lastSender === "admin" ? "Admin: " : "") : "";
      const previewHtml = rawSnippet
        ? '<div class="inbox-item-preview">' +
            (previewPrefix ? '<span class="inbox-preview-sender">' + esc(previewPrefix) + "</span>" : "") +
            esc(rawSnippet) +
          "</div>"
        : "";

      const lastTime = formatTimeLabel(t.last_message_at || t.updated_at || t.created_at);
      const hasMsgCount = t.message_count !== undefined && t.message_count !== null && t.message_count !== "";
      const msgCountNum = hasMsgCount ? Math.max(0, Math.round(Number(t.message_count) || 0)) : null;

      const metaParts = [];
      if (t.zalo_phone) metaParts.push(esc(t.zalo_phone));
      if (t.order_code) metaParts.push("#" + esc(t.order_code));

      return (
        '<div class="inbox-item-head">' +
          '<div class="inbox-item-code-wrap">' +
            '<strong class="inbox-ticket-code tabular-nums">#' + esc(t.ticket_code) + "</strong>" +
            '<span class="inbox-source-tag ' + (isTg ? "is-telegram" : "is-web") + '"><i class="' + srcIcon + '" aria-hidden="true"></i> ' + esc(srcLabel) + "</span>" +
          "</div>" +
          '<div class="inbox-item-badges">' +
            (needsReply ? '<span class="inbox-badge-needs-reply"><i class="fa-solid fa-bolt" aria-hidden="true"></i> CHỜ TRẢ LỜI</span>' : "") +
            '<span class="inbox-pill ' + esc(stCls) + '">' + esc(stUpper) + "</span>" +
          "</div>" +
        "</div>" +
        '<div class="inbox-item-subject">' + esc(t.subject || "(Không tiêu đề)") + "</div>" +
        previewHtml +
        '<div class="inbox-item-foot">' +
          '<span class="inbox-item-meta">' +
            (metaParts.length ? metaParts.join(" • ") : "Khách hỗ trợ") +
            (lastTime ? ' <span class="inbox-item-time tabular-nums">• ' + esc(lastTime) + "</span>" : "") +
          "</span>" +
          (msgCountNum !== null
            ? '<span class="inbox-msg-count tabular-nums">' + esc(msgCountNum) + " tin</span>"
            : "") +
        "</div>"
      );
    }

    function reconcileTicketList(rows) {
      const prevScrollTop = listEl.scrollTop;
      listEl.querySelectorAll('.inbox-loading-state, [data-loading="1"]').forEach(function (el) {
        el.remove();
      });
      if (!rows.length) {
        const emptyEl = listEl.querySelector(".inbox-empty-state");
        if (
          !emptyEl ||
          emptyEl.classList.contains("text-danger") ||
          listEl.querySelector(".inbox-item") ||
          listEl.children.length !== 1
        ) {
          listEl.innerHTML = '<p class="inbox-empty-state">Không có phiếu hỗ trợ nào khớp bộ lọc.</p>';
        }
        return;
      }

      // Remove any non-item placeholder nodes cleanly
      Array.from(listEl.children).forEach(function (child) {
        if (!child.classList || !child.classList.contains("inbox-item")) {
          child.remove();
        }
      });

      const existingMap = new Map();
      listEl.querySelectorAll("button.inbox-item[data-ticket-id]").forEach(function (el) {
        existingMap.set(String(el.getAttribute("data-ticket-id")), el);
      });

      const seenIds = new Set();
      rows.forEach(function (t, idx) {
        const idStr = String(t.id);
        seenIds.add(idStr);
        const needsReply = isTicketNeedsReply(t);
        const isActive = activeTicketId !== null && Number(t.id) === Number(activeTicketId);
        const sig = [
          t.ticket_code || "",
          t.status || "",
          t.subject || "",
          t.source || "",
          t.zalo_phone || "",
          t.order_code || "",
          t.last_message_body || "",
          t.last_message_sender || "",
          t.last_message_at || t.updated_at || "",
          t.message_count != null ? String(t.message_count) : "",
          needsReply ? "1" : "0",
          isActive ? "1" : "0",
        ].join("|");

        let btn = existingMap.get(idStr);
        if (!btn) {
          btn = document.createElement("button");
          btn.type = "button";
        }
        if (btn.dataset.renderSig !== sig) {
          btn.className = "inbox-item" + (isActive ? " active" : "") + (needsReply ? " needs-reply" : "");
          btn.setAttribute("data-ticket-id", idStr);
          btn.setAttribute("data-ticket-code", String(t.ticket_code || ""));
          btn.setAttribute("aria-current", isActive ? "true" : "false");
          btn.innerHTML = buildTicketItemInnerHtml(t, needsReply);
          btn.dataset.renderSig = sig;
        }
        const targetPos = listEl.children[idx] || null;
        if (targetPos !== btn) {
          listEl.insertBefore(btn, targetPos);
        }
      });

      existingMap.forEach(function (el, idStr) {
        if (!seenIds.has(idStr)) {
          el.remove();
        }
      });

      if (prevScrollTop > 0) {
        lastProgrammaticScrollAt = Date.now();
        listEl.scrollTop = prevScrollTop;
      }
    }

    function syncActiveItemHighlight(tid) {
      listEl.querySelectorAll("button.inbox-item[data-ticket-id]").forEach(function (el) {
        const isNowActive = Number(el.getAttribute("data-ticket-id")) === Number(tid);
        const wasActive = el.classList.contains("active");
        if (isNowActive !== wasActive) {
          el.classList.toggle("active", isNowActive);
          el.setAttribute("aria-current", isNowActive ? "true" : "false");
          if (el.dataset.renderSig) {
            el.dataset.renderSig = el.dataset.renderSig.slice(0, -1) + (isNowActive ? "1" : "0");
          }
        }
      });
    }

    function createMessageBubbleEl(m, opts) {
      const isAdmin = String((m && m.sender) || "").toLowerCase() === "admin";
      const div = document.createElement("div");
      div.className =
        "inbox-bubble " +
        (isAdmin ? "admin" : "customer") +
        (opts && opts.isNew ? " is-new" : "");
      if (m && m.id !== undefined && m.id !== null) {
        div.setAttribute("data-msg-id", String(m.id));
      }
      const timeTxt = formatTimeLabel(m && m.created_at);
      div.innerHTML =
        '<div class="inbox-bubble-meta">' +
          '<span class="inbox-bubble-sender">' + (isAdmin ? "Admin DTHub" : "Khách hàng") + "</span>" +
          (timeTxt ? '<span class="inbox-bubble-time tabular-nums">' + esc(timeTxt) + "</span>" : "") +
        "</div>" +
        '<div class="inbox-bubble-body">' + esc((m && m.body) || "") + "</div>";
      return div;
    }

    function renderTicketHeader(t) {
      const stUpper = String(t.status || "OPEN").toUpperCase();
      const hdrSig = [t.id, t.ticket_code, t.subject, t.source, stUpper, t.zalo_phone, t.telegram_chat_id, t.order_code].join("|");
      if (hdrSig === activeHeaderSig) return;
      activeHeaderSig = hdrSig;

      if (titleEl) {
        titleEl.textContent = "#" + t.ticket_code + " — " + (t.subject || "Hỗ trợ khách hàng");
      }
      if (metaEl) {
        const parts = [
          "Nguồn: " + (String(t.source || "").toLowerCase() === "telegram" ? "Telegram (@huonglyai_bot)" : "Web"),
          "Trạng thái: " + stUpper,
        ];
        if (t.zalo_phone) parts.push("Zalo: " + t.zalo_phone);
        if (t.telegram_chat_id) parts.push("Tele ID: " + t.telegram_chat_id);
        if (t.order_code) parts.push("Đơn: #" + t.order_code);
        metaEl.textContent = parts.join(" • ");
      }
      if (replyForm) replyForm.hidden = false;
      if (closeBtn) closeBtn.hidden = stUpper === "CLOSED";
    }

    function renderCustomerContext(prof, ticket) {
      if (!ctxEl) return;
      const safeProf = prof || {};
      const orders = Array.isArray(safeProf.orders) ? safeProf.orders : [];
      const txs = Array.isArray(safeProf.bank_transactions) ? safeProf.bank_transactions : [];
      const ctxSig = JSON.stringify({
        zalo: safeProf.zalo_phone || "",
        tg: safeProf.telegram_chat_id || "",
        oc: (ticket && ticket.order_code) || "",
        orders: orders,
        txs: txs,
      });
      if (ctxSig === activeContextSig) return;
      activeContextSig = ctxSig;

      let totalOrderAmt = 0;
      let paidOrderCount = 0;
      orders.forEach(function (o) {
        const amt = Number(o.amount || 0);
        if (Number.isFinite(amt) && amt > 0) totalOrderAmt += amt;
        const st = String(o.status || "").toUpperCase();
        if (["COMPLETED", "DONE", "PAID", "PROCESSING"].indexOf(st) !== -1) paidOrderCount += 1;
      });

      const zaloDisplay = safeProf.zalo_phone
        ? (window.AdminCore && typeof window.AdminCore.zaloCellHtml === "function"
            ? window.AdminCore.zaloCellHtml(safeProf.zalo_phone)
            : '<strong class="tabular-nums">' + esc(safeProf.zalo_phone) + "</strong>")
        : '<span class="inbox-ctx-muted">Chưa có</span>';

      const tgDisplay = safeProf.telegram_chat_id
        ? '<code class="tabular-nums">' + esc(safeProf.telegram_chat_id) + "</code>"
        : '<span class="inbox-ctx-muted">—</span>';

      let html =
        '<div class="inbox-ctx-card">' +
          '<div class="inbox-ctx-heading"><strong>Thông tin khách hàng</strong></div>' +
          '<div class="inbox-ctx-kv"><span>Zalo</span><div>' + zaloDisplay + "</div></div>" +
          '<div class="inbox-ctx-kv"><span>Tele Chat ID</span><div>' + tgDisplay + "</div></div>" +
          (ticket && ticket.order_code
            ? '<div class="inbox-ctx-kv"><span>Mã đơn gắn kèm</span><code class="tabular-nums">#' + esc(ticket.order_code) + "</code></div>"
            : "") +
          '<div class="inbox-ctx-stats">' +
            '<div class="inbox-ctx-stat">' +
              '<span class="inbox-ctx-stat-label">Đơn khớp</span>' +
              '<strong class="inbox-ctx-stat-val tabular-nums">' + esc(orders.length) + "</strong>" +
            "</div>" +
            '<div class="inbox-ctx-stat">' +
              '<span class="inbox-ctx-stat-label">Đã TT / Xử lý</span>' +
              '<strong class="inbox-ctx-stat-val tabular-nums">' + esc(paidOrderCount) + "</strong>" +
            "</div>" +
            '<div class="inbox-ctx-stat inbox-ctx-stat-wide">' +
              '<span class="inbox-ctx-stat-label">Tổng giá trị đơn</span>' +
              '<strong class="inbox-ctx-stat-val inbox-amount tabular-nums">' + esc(formatMoney(totalOrderAmt, "")) + "</strong>" +
            "</div>" +
          "</div>" +
        "</div>";

      html +=
        '<div class="inbox-ctx-card">' +
          '<div class="inbox-ctx-heading"><strong>Đơn hàng gần đây</strong><span class="inbox-ctx-count tabular-nums">' + esc(orders.length) + "</span></div>";
      if (!orders.length) {
        html += '<div class="inbox-ctx-muted">Chưa tìm thấy đơn hàng khớp khách này.</div>';
      } else {
        orders.forEach(function (o) {
          const stUpper = String(o.status || "PENDING").toUpperCase();
          html +=
            '<div class="inbox-ctx-row">' +
              '<div class="inbox-ctx-row-top">' +
                '<strong class="inbox-ctx-order-id tabular-nums">#' + esc(o.order_id) + "</strong>" +
                '<span class="inbox-order-status ' + orderStatusClass(stUpper) + '">' + esc(stUpper) + "</span>" +
              "</div>" +
              '<div class="inbox-ctx-row-sub">' + esc(o.package_name || o.service_type || "Dịch vụ") + "</div>" +
              '<div class="inbox-ctx-row-foot">' +
                '<strong class="inbox-amount tabular-nums">' + esc(formatMoney(o.amount, o.amount_formatted)) + "</strong>" +
                (o.created_at ? '<span class="inbox-ctx-time tabular-nums">' + esc(formatTimeLabel(o.created_at)) + "</span>" : "") +
              "</div>" +
            "</div>";
        });
      }
      html += "</div>";

      html +=
        '<div class="inbox-ctx-card">' +
          '<div class="inbox-ctx-heading"><strong>Giao dịch Bank đối soát</strong><span class="inbox-ctx-count tabular-nums">' + esc(txs.length) + "</span></div>";
      if (!txs.length) {
        html += '<div class="inbox-ctx-muted">Chưa có giao dịch ngân hàng đối soát.</div>';
      } else {
        txs.forEach(function (tx) {
          html +=
            '<div class="inbox-ctx-row">' +
              '<div class="inbox-ctx-row-top">' +
                '<code class="tabular-nums">' + esc(tx.trans_id) + "</code>" +
                '<strong class="inbox-amount is-emerald tabular-nums">' + esc(formatMoney(tx.amount, "")) + "</strong>" +
              "</div>" +
              (tx.matched_order_id || tx.description
                ? '<div class="inbox-ctx-row-sub">' +
                    (tx.matched_order_id ? "Khớp #" + esc(tx.matched_order_id) : "") +
                    (tx.matched_order_id && tx.description ? " • " : "") +
                    (tx.description ? esc(truncateSnippet(tx.description, 80)) : "") +
                  "</div>"
                : "") +
            "</div>";
        });
      }
      html += "</div>";

      ctxEl.innerHTML = html;
    }

    async function loadTickets(opts) {
      const options = opts || {};
      const isLiveSync = Boolean(options.isLiveSync);
      const isInitial = Boolean(options.isInitial);
      const reqId = ++listReqSeq;

      const qs = new URLSearchParams();
      qs.set("page", String(page));
      if (statusSel && statusSel.value) qs.set("status", statusSel.value);
      if (sourceSel && sourceSel.value) qs.set("source", sourceSel.value);
      if (searchInput && searchInput.value.trim()) qs.set("q", searchInput.value.trim());

      try {
        const d = await vipFetch("/api/admin/inbox/tickets?" + qs.toString());
        if (reqId !== listReqSeq) return { ok: false, stale: true, hasNewCustomerMsg: false };
        if (!d || d.ok === false) {
          if (!isLiveSync) {
            listEl.innerHTML = '<p class="text-danger inbox-empty-state">' + esc((d && (d.error || d.msg)) || "Không thể tải danh sách phiếu.") + "</p>";
          }
          return { ok: false, hasNewCustomerMsg: false };
        }

        const openCount = Math.max(0, Math.round(Number(d.open_count || 0)));
        const rows = Array.isArray(d.tickets) ? d.tickets : [];
        if (prevPageBtn) prevPageBtn.disabled = page <= 1;
        if (nextPageBtn) nextPageBtn.disabled = !d.has_more;
        if (pageLabel) pageLabel.textContent = "Trang " + page + " · " + (Number(d.total) || rows.length) + " phiếu";
        const needsReplyCount =
          typeof d.needs_reply_count === "number"
            ? Math.max(0, Math.round(d.needs_reply_count))
            : rows.filter(isTicketNeedsReply).length;

        if (openBadge) openBadge.textContent = openCount + " OPEN";
        if (needsReplyBadge) {
          needsReplyBadge.textContent = needsReplyCount + " CHỜ TRẢ LỜI";
          needsReplyBadge.hidden = needsReplyCount <= 0;
        }
        syncSidebarInboxBadge(openCount);

        let hasNewCustomerMsg = false;
        rows.forEach(function (t) {
          const tid = Number(t.id);
          const prev = knownTicketMeta.get(tid);
          const msgCount = t.message_count != null ? Number(t.message_count) : null;
          const lastAt = String(t.last_message_at || t.updated_at || "");
          const lastBody = String(t.last_message_body || "");
          const lastSender = String(t.last_message_sender || "").toLowerCase();
          const needsRep = isTicketNeedsReply(t);

          if (hasInitializedList && isLiveSync) {
            if (!prev) {
              if (needsRep || lastSender === "customer") {
                hasNewCustomerMsg = true;
              }
            } else {
              const countIncreased = msgCount !== null && prev.message_count !== null && msgCount > prev.message_count;
              const contentChanged = (lastAt && lastAt !== prev.last_message_at) || (lastBody && lastBody !== prev.last_message_body);
              if ((countIncreased || contentChanged) && (lastSender === "customer" || (lastSender === "" && needsRep))) {
                hasNewCustomerMsg = true;
              }
            }
          }

          knownTicketMeta.set(tid, {
            message_count: msgCount,
            last_message_at: lastAt,
            last_message_body: lastBody,
            last_message_sender: lastSender,
            needs_reply: needsRep,
          });
        });
        hasInitializedList = true;

        reconcileTicketList(rows);

        // Initial auto-open logic (?ticket=<code_or_id> or first ticket)
        if (!isLiveSync && !initialAutoOpenDone) {
          if (pendingQueryTicket) {
            const targetNorm = pendingQueryTicket.toUpperCase();
            const found = rows.find(function (t) {
              return String(t.id) === pendingQueryTicket || String(t.ticket_code || "").toUpperCase() === targetNorm;
            });
            if (found) {
              initialAutoOpenDone = true;
              pendingQueryTicket = "";
              await openTicket(found.id, { isLiveSync: false });
            } else if (!broadenedForQueryTicket && statusSel && statusSel.value !== "") {
              broadenedForQueryTicket = true;
              statusSel.value = "";
              syncStatusChips("");
              return loadTickets({ isLiveSync: false, isInitial: true });
            } else if (/^\d+$/.test(pendingQueryTicket)) {
              const numericTid = Number(pendingQueryTicket);
              initialAutoOpenDone = true;
              pendingQueryTicket = "";
              await openTicket(numericTid, { isLiveSync: false });
            } else {
              let fallbackOpened = false;
              try {
                const lookupRes = await vipFetch("/api/admin/inbox/tickets?q=" + encodeURIComponent(pendingQueryTicket) + "&limit=10");
                const lookupRows = (lookupRes && Array.isArray(lookupRes.tickets)) ? lookupRes.tickets : [];
                const exactHit = lookupRows.find(function (t) {
                  return String(t.id) === pendingQueryTicket || String(t.ticket_code || "").toUpperCase() === targetNorm;
                }) || lookupRows[0];
                if (exactHit && exactHit.id) {
                  initialAutoOpenDone = true;
                  pendingQueryTicket = "";
                  fallbackOpened = true;
                  await openTicket(exactHit.id, { isLiveSync: false });
                }
              } catch (_) {}
              if (!fallbackOpened) {
                initialAutoOpenDone = true;
                pendingQueryTicket = "";
                if (rows.length > 0) {
                  await openTicket(rows[0].id, { isLiveSync: false });
                }
              }
            }
          } else if (activeTicketId === null && rows.length > 0) {
            initialAutoOpenDone = true;
            await openTicket(rows[0].id, { isLiveSync: false });
          } else if (isInitial && rows.length === 0) {
            initialAutoOpenDone = true;
          }
        }

        return { ok: true, rows: rows, hasNewCustomerMsg: hasNewCustomerMsg };
      } catch (err) {
        if (err && err.isAuthRedirect) return { ok: false, hasNewCustomerMsg: false };
        if (!isLiveSync) {
          listEl.innerHTML = '<p class="text-danger inbox-empty-state">' + esc((err && err.message) || "Không thể tải danh sách phiếu.") + "</p>";
        }
        return { ok: false, hasNewCustomerMsg: false };
      }
    }

    async function openTicket(tid, opts) {
      const options = opts || {};
      const isLiveSync = Boolean(options.isLiveSync);
      const numericTid = Number(tid);
      if (!numericTid || Number.isNaN(numericTid)) return { ok: false, hasNewCustomerMsg: false };

      const isSameTicket = activeTicketId !== null && Number(activeTicketId) === numericTid;

      // Save & restore unsent draft only when switching to a different ticket
      if (!isSameTicket) {
        if (activeTicketId !== null && replyBody) {
          draftsByTicket.set(Number(activeTicketId), replyBody.value);
        }
        activeTicketId = numericTid;
        activeHeaderSig = "";
        activeContextSig = "";
        setReplyFeedback("", "");
        if (replyBody) {
          replyBody.value = draftsByTicket.get(numericTid) || "";
        }
      }

      syncActiveItemHighlight(numericTid);
      const reqId = ++openReqSeq;

      try {
        const d = await vipFetch("/api/admin/inbox/tickets/" + encodeURIComponent(numericTid));
        if (Number(activeTicketId) !== numericTid) return { ok: false, stale: true, hasNewCustomerMsg: false };
        if (!isLiveSync && reqId !== openReqSeq) return { ok: false, stale: true, hasNewCustomerMsg: false };

        if (!d || d.ok === false || !d.ticket) {
          if (!isLiveSync) {
            setReplyFeedback((d && (d.error || d.msg)) || "Không thể tải chi tiết phiếu.", "error");
          }
          return { ok: false, hasNewCustomerMsg: false };
        }

        const t = d.ticket;
        renderTicketHeader(t);

        const msgs = Array.isArray(d.messages) ? d.messages : [];
        let hasNewCustomerMsg = false;

        if (threadEl) {
          const canAppendIncrementally = isLiveSync && Number(renderedThreadTicketId) === numericTid;
          if (canAppendIncrementally) {
            const newMsgs = [];
            msgs.forEach(function (m, idx) {
              const key = getMessageKey(m, idx);
              if (!renderedMessageKeys.has(key)) {
                renderedMessageKeys.add(key);
                newMsgs.push(m);
              }
            });
            if (newMsgs.length > 0) {
              const placeholder = threadEl.querySelector(".inbox-empty-state");
              if (placeholder) placeholder.remove();
              const frag = document.createDocumentFragment();
              newMsgs.forEach(function (m) {
                if (String((m && m.sender) || "").toLowerCase() !== "admin") {
                  hasNewCustomerMsg = true;
                }
                frag.appendChild(createMessageBubbleEl(m, { isNew: true }));
              });
              threadEl.appendChild(frag);
              scrollThreadToBottom(true);
            }
          } else {
            renderedThreadTicketId = numericTid;
            renderedMessageKeys = new Set();
            threadEl.innerHTML = "";
            if (!msgs.length) {
              threadEl.innerHTML = '<p class="inbox-empty-state">Chưa có tin nhắn nào trong phiếu này.</p>';
            } else {
              const frag = document.createDocumentFragment();
              msgs.forEach(function (m, idx) {
                renderedMessageKeys.add(getMessageKey(m, idx));
                frag.appendChild(createMessageBubbleEl(m, { isNew: false }));
              });
              threadEl.appendChild(frag);
            }
            scrollThreadToBottom(false);
          }
        }

        renderCustomerContext(d.customer_profile || {}, t);
        return { ok: true, hasNewCustomerMsg: hasNewCustomerMsg };
      } catch (err) {
        if (err && err.isAuthRedirect) return { ok: false, hasNewCustomerMsg: false };
        if (!isLiveSync) {
          notify((err && err.message) || "Không thể mở chi tiết phiếu hỗ trợ.", "error");
        }
        return { ok: false, hasNewCustomerMsg: false };
      }
    }

    async function runLiveSyncTick(opts) {
      if (!isOnInboxPage()) {
        if (liveTimer) {
          clearInterval(liveTimer);
          liveTimer = null;
        }
        return;
      }
      if (document.hidden) {
        updateLiveIndicator("hidden");
        return;
      }
      const force = Boolean(opts && opts.force);
      const idleMs = Date.now() - lastActivityAt;
      if (!force && idleMs > LIVE_IDLE_LIMIT_MS) {
        wasPausedByIdle = true;
        updateLiveIndicator("idle");
        return;
      }
      if (isLiveSyncing) return;
      isLiveSyncing = true;
      updateLiveIndicator("live");
      try {
        const listRes = await loadTickets({ isLiveSync: true });
        let threadHasNewCustomer = false;
        if (activeTicketId !== null) {
          const threadRes = await openTicket(activeTicketId, { isLiveSync: true });
          threadHasNewCustomer = Boolean(threadRes && threadRes.hasNewCustomerMsg);
        }
        const listHasNewCustomer = Boolean(listRes && listRes.hasNewCustomerMsg);
        if (threadHasNewCustomer || listHasNewCustomer) {
          playGentleNotifyBeep();
        }
      } finally {
        isLiveSyncing = false;
      }
    }

    function onUserActivity(ev) {
      if (ev && ev.type === "scroll" && (Date.now() - lastProgrammaticScrollAt) < 400) {
        return;
      }
      lastActivityAt = Date.now();
      if (wasPausedByIdle && !document.hidden && isOnInboxPage()) {
        wasPausedByIdle = false;
        updateLiveIndicator("live");
        runLiveSyncTick({ force: true });
      }
    }

    ["pointerdown", "keydown", "scroll", "touchstart", "input"].forEach(function (evt) {
      document.addEventListener(evt, onUserActivity, { passive: true, capture: evt === "scroll" });
    });

    document.addEventListener("visibilitychange", function () {
      if (!isOnInboxPage()) return;
      if (document.hidden) {
        updateLiveIndicator("hidden");
      } else {
        lastActivityAt = Date.now();
        wasPausedByIdle = false;
        updateLiveIndicator("live");
        runLiveSyncTick({ force: true });
      }
    });

    window.addEventListener("pagehide", function () {
      if (liveTimer) {
        clearInterval(liveTimer);
        liveTimer = null;
      }
    });

    listEl.addEventListener("click", function (ev) {
      const btn = ev.target && ev.target.closest ? ev.target.closest("[data-ticket-id]") : null;
      if (btn) openTicket(Number(btn.getAttribute("data-ticket-id")), { isLiveSync: false });
    });

    if (replyBody) {
      replyBody.addEventListener("input", function () {
        if (activeTicketId !== null) {
          draftsByTicket.set(Number(activeTicketId), replyBody.value);
        }
      });
      replyBody.addEventListener("keydown", function (ev) {
        if ((ev.ctrlKey || ev.metaKey) && ev.key === "Enter" && replyForm) {
          ev.preventDefault();
          if (typeof replyForm.requestSubmit === "function") {
            replyForm.requestSubmit();
          } else {
            replyForm.dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
          }
        }
      });
    }

    if (replyForm) {
      replyForm.addEventListener("submit", async function (ev) {
        ev.preventDefault();
        if (!activeTicketId || !replyBody) return;
        const text = replyBody.value.trim();
        if (!text) return;
        const targetTid = Number(activeTicketId);
        const sendBtn = document.getElementById("btnInboxSendReply");
        if (sendBtn) sendBtn.disabled = true;
        setReplyFeedback("Đang gửi phản hồi...", "info");
        try {
          const d = await vipFetch("/api/admin/inbox/tickets/" + encodeURIComponent(targetTid) + "/reply", {
            method: "POST",
            body: JSON.stringify({ body: text }),
          });
          if (!d || d.ok === false) {
            setReplyFeedback((d && (d.error || d.msg)) || "Lỗi khi gửi phản hồi.", "error");
            return;
          }
          replyBody.value = "";
          draftsByTicket.delete(targetTid);

          if (d.ticket && Number(activeTicketId) === targetTid) {
            renderTicketHeader(d.ticket);
          }
          if (d.message && threadEl && Number(activeTicketId) === targetTid) {
            const msgKey = getMessageKey(d.message, renderedMessageKeys.size);
            if (!renderedMessageKeys.has(msgKey)) {
              renderedMessageKeys.add(msgKey);
              const placeholder = threadEl.querySelector(".inbox-empty-state");
              if (placeholder) placeholder.remove();
              threadEl.appendChild(createMessageBubbleEl(d.message, { isNew: true }));
              scrollThreadToBottom(true);
            }
          }

          if (d.telegram_pushed) {
            setReplyFeedback("Đã lưu và đẩy thẳng tin nhắn về Telegram @huonglyai_bot của khách!", "success");
          } else if (d.telegram_error) {
            setReplyFeedback("Đã lưu phản hồi trên web (cảnh báo gửi Telegram: " + d.telegram_error + ").", "warning");
          } else {
            setReplyFeedback("Đã lưu phản hồi thành công!", "success");
          }

          await loadTickets({ isLiveSync: true });
        } catch (err) {
          if (err && err.isAuthRedirect) return;
          setReplyFeedback((err && err.message) || "Lỗi kết nối máy chủ.", "error");
        } finally {
          if (sendBtn) sendBtn.disabled = false;
        }
      });
    }

    if (closeBtn) {
      closeBtn.addEventListener("click", async function () {
        if (!activeTicketId) return;
        const targetTid = Number(activeTicketId);
        closeBtn.disabled = true;
        try {
          const d = await vipFetch("/api/admin/inbox/tickets/" + encodeURIComponent(targetTid) + "/status", {
            method: "POST",
            body: JSON.stringify({ status: "CLOSED" }),
          });
          if (d && d.ok === false) {
            notify(d.error || d.msg || "Không thể đóng phiếu hỗ trợ.", "error");
            return;
          }
          notify("Đã đóng phiếu hỗ trợ.", "success");
          if (d && d.ticket) {
            renderTicketHeader(d.ticket);
          }
          await openTicket(targetTid, { isLiveSync: true });
          await loadTickets({ isLiveSync: true });
        } catch (err) {
          if (err && err.isAuthRedirect) return;
          notify((err && err.message) || "Không thể đóng phiếu hỗ trợ.", "error");
        } finally {
          closeBtn.disabled = false;
        }
      });
    }

    if (prevPageBtn) prevPageBtn.addEventListener("click", () => { if (page > 1) { page--; loadTickets({ isLiveSync: false }); } });
    if (nextPageBtn) nextPageBtn.addEventListener("click", () => { page++; loadTickets({ isLiveSync: false }); });
    if (statusSel) {
      syncStatusChips(statusSel.value);
      statusSel.addEventListener("change", function () {
        syncStatusChips(statusSel.value);
        page = 1;
        loadTickets({ isLiveSync: false });
      });
    }
    if (statusChipsRoot) {
      statusChipsRoot.addEventListener("click", function (ev) {
        const chip = ev.target && ev.target.closest ? ev.target.closest("[data-inbox-status]") : null;
        if (!chip) return;
        const nextVal = chip.getAttribute("data-inbox-status") || "";
        if (statusSel) statusSel.value = nextVal;
        syncStatusChips(nextVal);
        page = 1;
        loadTickets({ isLiveSync: false });
      });
    }
    if (sourceSel) {
      sourceSel.addEventListener("change", function () {
        page = 1;
        loadTickets({ isLiveSync: false });
      });
    }
    if (searchInput) {
      searchInput.addEventListener("input", function () {
        clearTimeout(searchTimer);
        searchTimer = setTimeout(function () {
          page = 1;
          loadTickets({ isLiveSync: false });
        }, 250);
      });
    }
    if (refreshBtn) {
      refreshBtn.addEventListener("click", async function () {
        lastActivityAt = Date.now();
        wasPausedByIdle = false;
        updateLiveIndicator("live");
        const icon = refreshBtn.querySelector("i");
        if (icon) icon.classList.add("fa-spin");
        try {
          await loadTickets({ isLiveSync: false });
          if (activeTicketId !== null) {
            await openTicket(activeTicketId, { isLiveSync: true });
          }
        } finally {
          if (icon) setTimeout(function () { icon.classList.remove("fa-spin"); }, 260);
        }
      });
    }

    if (window.AdminCore && typeof window.AdminCore.registerReloadHandler === "function") {
      window.AdminCore.registerReloadHandler(async function () {
        lastActivityAt = Date.now();
        wasPausedByIdle = false;
        updateLiveIndicator("live");
        await loadTickets({ isLiveSync: false });
        if (activeTicketId !== null) {
          await openTicket(activeTicketId, { isLiveSync: true });
        }
      });
    }

    updateLiveIndicator("live");
    loadTickets({ isLiveSync: false, isInitial: true });
    liveTimer = window.setInterval(function () {
      if (document.hidden) return;
      runLiveSyncTick({ force: false });
    }, LIVE_SYNC_INTERVAL_MS);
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
