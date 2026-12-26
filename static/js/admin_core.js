/* ==========================================================================
   DTH ADMIN CORE — Shared Fetch, Modals, Command Palette, Shortcuts & Actions
   ========================================================================== */
(function (global) {
  "use strict";

  const PAGE_REGISTRY = {};
  const IN_FLIGHT_APPROVES = new Set();
  const IN_FLIGHT_DELETES = new Set();
  const IN_FLIGHT_STATUS_UPDATES = new Set();
  const selectedOrders = new Set();
  const COPY_FEEDBACK_TIMERS = new WeakMap();
  const AUTO_REFRESH_KEY = "dth_admin_autorefresh";
  const SIDEBAR_COLLAPSE_KEY = "dth_admin_sidebar_collapsed";
  const ALERT_SOUND_KEY = "dth_admin_alert_sound";
  const ADMIN_TOKEN_KEY = "dth_admin_token";
  const SIDEBAR_COUNTS_CACHE_KEY = "dth_admin_sidebar_counts";
  let adminCookieCsrf = "";
  let adminCsrfLoad = null;

  function getAdminToken() {
    try {
      return String(sessionStorage.getItem(ADMIN_TOKEN_KEY) || "").trim();
    } catch (_) {
      return "";
    }
  }

  function setAdminToken(token) {
    adminCookieCsrf = "";
    adminCsrfLoad = null;
    try {
      const val = String(token || "").trim();
      if (val) sessionStorage.setItem(ADMIN_TOKEN_KEY, val);
    } catch (_) {}
  }

  function clearAdminToken() {
    adminCookieCsrf = "";
    adminCsrfLoad = null;
    try {
      sessionStorage.removeItem(ADMIN_TOKEN_KEY);
      sessionStorage.removeItem(SIDEBAR_COUNTS_CACHE_KEY);
    } catch (_) {}
  }

  function readCachedSidebarCounts() {
    try {
      const raw = sessionStorage.getItem(SIDEBAR_COUNTS_CACHE_KEY);
      if (!raw) return null;
      const parsed = JSON.parse(raw);
      return parsed && typeof parsed === "object" ? parsed : null;
    } catch (_) {
      return null;
    }
  }

  function writeCachedSidebarCounts(partial) {
    if (!partial || typeof partial !== "object") return;
    try {
      const prev = readCachedSidebarCounts() || {};
      const next = { ...prev, ...partial, ts: Date.now() };
      sessionStorage.setItem(SIDEBAR_COUNTS_CACHE_KEY, JSON.stringify(next));
    } catch (_) {}
  }

  function applySidebarCountsToDom(cached) {
    if (!cached || typeof cached !== "object") return;
    const map = [
      ["badgeCountCs", cached.chungsuc],
      ["badgeCountHl", cached.hotlike],
      ["badgeCountLk", cached.locket],
      ["badgeCountMxh", cached.mxh],
      ["badgeCountPr", cached.premium],
      ["badgeCountGifts", cached.gifts],
    ];
    map.forEach(([id, val]) => {
      if (val === undefined || val === null) return;
      const el = document.getElementById(id);
      if (el) {
        const num = Math.max(0, Math.round(Number(val) || 0));
        el.textContent = String(num);
        if (typeof el.setAttribute === "function") el.setAttribute("data-count", String(num));
        if (el.classList && typeof el.classList.toggle === "function") el.classList.toggle("is-zero", num <= 0);
      }
    });
    if (cached.inbox_open !== undefined && cached.inbox_open !== null) {
      const inboxNum = Math.max(0, Math.round(Number(cached.inbox_open) || 0));
      const inboxEl = document.getElementById("badgeCountInbox");
      if (inboxEl) {
        inboxEl.textContent = String(inboxNum);
        if (typeof inboxEl.setAttribute === "function") inboxEl.setAttribute("data-count", String(inboxNum));
        if (inboxEl.classList && typeof inboxEl.classList.toggle === "function") {
          inboxEl.classList.toggle("is-zero", inboxNum <= 0);
          inboxEl.classList.toggle("has-unread", inboxNum > 0);
        }
      }
    }
    if (cached.pending !== undefined && cached.pending !== null) {
      const pendingNum = Math.max(0, Math.round(Number(cached.pending) || 0));
      const pendingBadge = document.getElementById("topbarPendingBadge");
      const pendingCountEl = document.getElementById("topbarPendingCount");
      if (pendingCountEl) pendingCountEl.textContent = String(pendingNum);
      if (pendingBadge) pendingBadge.classList.toggle("has-pending", pendingNum > 0);
    }
  }

  function hydrateSidebarCountsFromCache() {
    applySidebarCountsToDom(readCachedSidebarCounts());
  }

  function hydrateAdminTokenFromUrl() {
    try {
      const curPath = String(window.location.pathname || "");
      if (curPath !== "/admin" && !curPath.startsWith("/admin/")) return;
      const urlObj = new URL(window.location.href);
      const at = String(urlObj.searchParams.get("at") || "").trim();
      if (at) {
        urlObj.searchParams.delete("at");
        const qs = urlObj.searchParams.toString();
        const cleanUrl = urlObj.pathname + (qs ? `?${qs}` : "") + urlObj.hash;
        window.history.replaceState(null, "", cleanUrl);
      }
    } catch (_) {}
  }

  function isInternalAdminPath(pathname) {
    const p = String(pathname || "");
    if (!p) return false;
    if (p === "/admin/login") return false;
    return (
      p === "/admin" ||
      p.startsWith("/admin/") ||
      p === "/api/admin/export-csv" ||
      p === "/api/admin/vip/kpi-card.png" ||
      p.startsWith("/api/admin/stock-vault/")
    );
  }

  function inferAdminDownloadFilename(pathname) {
    const p = String(pathname || "");
    if (p === "/api/admin/export-csv") return "dth_orders.csv";
    if (p === "/api/admin/vip/kpi-card.png") return "dthub_kpi_card.png";
    const svMatch = p.match(/^\/api\/admin\/stock-vault\/products\/([^/]+)\/export\/?$/);
    if (svMatch && svMatch[1]) {
      return `stock_product_${svMatch[1]}.txt`;
    }
    const seg = p.split("/").filter(Boolean).pop();
    return seg || "download";
  }

  function appendAdminTokenToUrl(rawHref) {
    return String(rawHref || "").trim();
  }

  function initTelegramWebApp() {
    try {
      const tg = window.Telegram && window.Telegram.WebApp;
      if (!tg) return;
      if (typeof tg.ready === "function") tg.ready();
      if (typeof tg.expand === "function") tg.expand();
    } catch (_) {}
  }

  let ordersReloadCallback = null;
  let isBulkActionRunning = false;
  let gRedirecting = false;
  let gReloadHandler = null;
  let gToastSeq = 0;
  let gLastCheckedIndex = -1;
  let gAutoRefreshTimer = null;
  let gLastHumanActivityAt = Date.now();
  let gHumanActivityBound = false;
  let gCmdSelectedIndex = 0;
  let gLastPendingCount = null;
  let gSidebarCountsPromise = null;
  let gSidebarCountsData = null;
  let gSidebarCountsLastTs = 0;
  let gBadgeCountsPromise = null;
  let gBadgeCountsData = null;
  let gBadgeCountsLastTs = 0;
  const SIDEBAR_COUNTS_THROTTLE_MS = 4000;
  const BADGE_COUNTS_THROTTLE_MS = 60000;
  const AUTO_REFRESH_IDLE_LIMIT_MS = 5 * 60 * 1000; // Tự ngắt Auto sau 5 phút không thao tác
  const NON_REALTIME_ADMIN_PAGES = new Set([
    "settings",
    "vouchers",
    "customers",
    "giftcodes",
    "seo",
    "bundles",
    "firewall",
    "inbox",
    "db_health",
    "telegram_broadcast",
    "stock_vault",
  ]);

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

  function playNotifyBeep() {
    try {
      const Ctx = window.AudioContext || window.webkitAudioContext;
      if (!Ctx) return;
      const ctx = new Ctx();
      const playTone = (freq, start, dur) => {
        const osc = ctx.createOscillator();
        const gain = ctx.createGain();
        osc.type = "sine";
        osc.frequency.setValueAtTime(freq, ctx.currentTime + start);
        gain.gain.setValueAtTime(0.001, ctx.currentTime + start);
        gain.gain.linearRampToValueAtTime(0.16, ctx.currentTime + start + 0.02);
        gain.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + start + dur);
        osc.connect(gain);
        gain.connect(ctx.destination);
        osc.start(ctx.currentTime + start);
        osc.stop(ctx.currentTime + start + dur);
      };
      playTone(659.25, 0, 0.2);
      playTone(987.77, 0.1, 0.35);
    } catch (_) {}
  }

  function isAlertSoundEnabled() {
    try {
      return localStorage.getItem(ALERT_SOUND_KEY) === "1";
    } catch (_) {
      return false;
    }
  }

  function ensureToastContainer() {
    let container = document.getElementById("adminToastContainer");
    if (!container) {
      container = document.createElement("div");
      container.id = "adminToastContainer";
      container.className = "admin-toast-container toast-container";
      document.body.appendChild(container);
    }
    return container;
  }

  function showToast(msg, type = "info") {
    const container = ensureToastContainer();
    const toast = document.createElement("div");
    const kind = ["success", "error", "warning", "info"].includes(type) ? type : "info";
    toast.className = `admin-toast admin-toast-${kind}`;
    toast.setAttribute("role", "status");
    toast.dataset.toastId = String(++gToastSeq);

    let icon = '<i class="fa-solid fa-circle-info text-blue"></i>';
    if (kind === "success") icon = '<i class="fa-solid fa-circle-check text-emerald"></i>';
    else if (kind === "error") icon = '<i class="fa-solid fa-circle-xmark text-danger"></i>';
    else if (kind === "warning") icon = '<i class="fa-solid fa-triangle-exclamation text-warning"></i>';

    toast.innerHTML = `
      ${icon}
      <span style="flex:1;line-height:1.4;">${escapeHtml(msg)}</span>
      <button type="button" aria-label="Đóng thông báo" style="background:transparent;border:none;color:var(--admin-muted);padding:2px 4px;cursor:pointer;font-size:1rem;line-height:1;">&times;</button>
    `;
    toast.querySelector("button")?.addEventListener("click", () => toast.remove());
    container.appendChild(toast);

    setTimeout(() => {
      if (!toast.isConnected) return;
      toast.style.transition = "opacity 0.22s ease, transform 0.22s ease";
      toast.style.opacity = "0";
      toast.style.transform = "translateX(20px)";
      setTimeout(() => toast.remove(), 240);
    }, 3200);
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

  async function ensureAdminCookieCsrf() {
    if (adminCookieCsrf) return adminCookieCsrf;
    if (!adminCsrfLoad) {
      adminCsrfLoad = adminFetch("/api/admin/check-auth").then((data) => {
        adminCookieCsrf = String(data.csrf_token || "");
        return adminCookieCsrf;
      }).finally(() => { adminCsrfLoad = null; });
    }
    return adminCsrfLoad;
  }

  async function adminFetch(url, options = {}) {
    const method = String(options.method || "GET").toUpperCase();
    const isWrite = ["POST", "PUT", "PATCH", "DELETE"].includes(method);
    const requestUrl = new URL(url, window.location.origin);
    if (requestUrl.origin !== window.location.origin) {
      throw new Error("Không thể gửi yêu cầu quản trị sang tên miền khác.");
    }
    const csrf = isWrite ? await ensureAdminCookieCsrf() : "";
    const timeoutMs = Number(options.timeoutMs) > 0 ? Number(options.timeoutMs) : 12000;
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), timeoutMs);

    const fetchOpts = { cache: "no-store", ...options };
    delete fetchOpts.timeoutMs;
    fetchOpts.credentials = "include";

    const headers = new Headers(options.headers || {});
    const adminToken = getAdminToken();
    if (adminToken && !headers.has("X-Admin-Token")) {
      headers.set("X-Admin-Token", adminToken);
    }
    if (csrf && !headers.has("X-Admin-CSRF")) {
      headers.set("X-Admin-CSRF", csrf);
    }
    if (!headers.has("X-Requested-With")) {
      headers.set("X-Requested-With", "XMLHttpRequest");
    }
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
      clearAdminToken();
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
      const parseErr = new Error(`HTTP ${res.status}: ${stripped || jsonParseErr.message}`);
      parseErr.status = res.status;
      parseErr.rawText = rawText;
      throw parseErr;
    }

    if (!data || typeof data !== "object") {
      const typeErr = new Error(`HTTP ${res.status}: Phản hồi JSON rỗng hoặc sai cấu trúc (${typeof data}).`);
      typeErr.status = res.status;
      throw typeErr;
    }

    if (res.status === 403 && isWrite) adminCookieCsrf = "";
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
    el.innerHTML = Array.from({ length: count })
      .map(() => {
        const tds = Array.from({ length: colCount })
          .map(() => `<td><span class="admin-skeleton-bar"></span></td>`)
          .join("");
        return `<tr class="admin-skeleton-row">${tds}</tr>`;
      })
      .join("");
  }

  function renderEmptyRow(tbody, cols = 6, msg = "Không có dữ liệu phù hợp.") {
    const el = resolveEl(tbody);
    if (!el) return;
    el.innerHTML = `<tr class="admin-empty-row"><td colspan="${Math.max(1, Number(cols) || 6)}" class="text-center" style="padding:28px 16px;color:var(--admin-muted);"><i class="fa-regular fa-folder-open" style="margin-right:6px;"></i>${escapeHtml(msg)}</td></tr>`;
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
    const shared = document.getElementById("adminLogModal");
    if (shared) return shared;

    let modal = document.getElementById("logModal");
    if (modal) return modal;

    modal = document.createElement("div");
    modal.id = "logModal";
    modal.className = "modal-backdrop";
    modal.innerHTML = `
      <div class="modal-card">
        <div class="modal-header">
          <h3 id="logModalTitle"><i class="fa-solid fa-terminal text-cyan"></i> Chi tiết log</h3>
          <button type="button" class="modal-close-btn" data-close-modal="logModal" aria-label="Đóng">&times;</button>
        </div>
        <pre id="logModalBody" class="admin-log-pre"></pre>
      </div>
    `;
    document.body.appendChild(modal);
    return modal;
  }

  function openLogModal(title, logText) {
    const modal = ensureLogModal();
    const titleEl =
      modal.querySelector("#adminLogModalTitle") ||
      modal.querySelector("#logModalTitle") ||
      modal.querySelector("h3");
    const bodyEl =
      modal.querySelector("#adminLogModalContent") ||
      modal.querySelector("#logModalBody") ||
      modal.querySelector("pre");

    if (titleEl) titleEl.textContent = title || "Chi tiết log";
    if (bodyEl) bodyEl.textContent = logText || "(Không có nội dung log)";
    openModal(modal);

    if (isMxhOrder && bodyEl) {
      const sidInput = document.getElementById("modalMxhOverrideSid");
      const liveSelect = document.getElementById("modalMxhLiveServiceSelect");
      const btnLoadLive = document.getElementById("btnLoadLiveTangtimServices");
      const btnRetrySid = document.getElementById("btnModalMxhRetryWithSid");

      if (btnLoadLive && liveSelect) {
        btnLoadLive.addEventListener("click", async () => {
          const origHtml = btnLoadLive.innerHTML;
          btnLoadLive.disabled = true;
          btnLoadLive.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Đang tải...';
          try {
            const res = await adminFetch("/api/admin/mxh/services?live=1");
            const svcs = Array.isArray(res.services) ? res.services : [];
            if (!svcs.length) {
              showToast(res.live_error || "Không có dịch vụ TangTim nào.", "warning");
              return;
            }
            liveSelect.innerHTML =
              '<option value="">-- Chọn Service ID từ TangTim (' + escapeHtml(res.source || "live") + ') --</option>' +
              svcs
                .map((s) => {
                  const sId = String(s.service || s.service_id || s.id || "").trim();
                  const sName = String(s.name || "").trim();
                  const sRate = s.rate !== undefined && s.rate !== null ? ` • rate $${s.rate}` : "";
                  const selected = sId === String(sidInput?.value || "").trim() ? " selected" : "";
                  return `<option value="${escapeHtml(sId)}"${selected}>#${escapeHtml(sId)} — ${escapeHtml(sName)}${escapeHtml(sRate)}</option>`;
                })
                .join("");
            liveSelect.style.display = "block";
            if (res.live_error) {
              showToast(`Đang dùng danh mục cache: ${res.live_error}`, "warning");
            }
          } catch (err) {
            if (!err.isAuthRedirect) showToast(err.message || "Không thể tải danh sách TangTim live.", "error");
          } finally {
            btnLoadLive.disabled = false;
            btnLoadLive.innerHTML = origHtml;
          }
        });
      }

      if (liveSelect && sidInput) {
        liveSelect.addEventListener("change", () => {
          if (liveSelect.value) {
            sidInput.value = liveSelect.value;
          }
        });
      }

      if (btnRetrySid && sidInput) {
        btnRetrySid.addEventListener("click", async () => {
          const chosenSid = String(sidInput.value || "").trim();
          if (!/^[1-9]\d*$/.test(chosenSid)) {
            showToast("Service ID đối tác phải là số nguyên dương hợp lệ trên TangTim.", "error");
            sidInput.focus();
            return;
          }
          const ok = await pushOrder(oid, btnRetrySid, chosenSid);
          if (ok) {
            closeModal(modal);
          }
        });
      }
    }
  }

  function extractCartBatchId(orderCode, orderObj = null) {
    const explicit = String(
      (orderObj && (orderObj.cart_id || orderObj.batch_code)) || ""
    ).trim().toUpperCase();
    if (explicit && explicit.startsWith("CART")) return explicit;
    const oid = String(orderCode || (orderObj && (orderObj.order_id || orderObj.order_code)) || "").trim().toUpperCase();
    const m = oid.match(/^(CART[A-Z0-9]+)-\d+$/i);
    return m ? m[1].toUpperCase() : "";
  }

  function diagnosePartnerErrorHtml(rawLog) {
    const text = String(rawLog ?? "").trim();
    if (!text) return "";
    const low = text.toLowerCase();
    const isLowBalance =
      low.includes("not enough balance") ||
      low.includes("insufficient") ||
      low.includes("không đủ số dư") ||
      low.includes("hết xu") ||
      (low.includes("thiếu") && low.includes("xu"));
    if (isLowBalance) {
      return '<div class="diag-badge diag-badge-danger"><i class="fa-solid fa-wallet"></i> ⚠️ Hết số dư web mẹ (Nạp ví rồi bấm Đẩy lại)</div>';
    }
    const isWafBlocked =
      low.includes("http 403") ||
      low.includes("cloudflare") ||
      low.includes("just a moment") ||
      low.includes("forbidden");
    if (isWafBlocked) {
      return '<div class="diag-badge diag-badge-danger"><i class="fa-solid fa-shield-halved"></i> 🛡️ Bị Cloudflare/WAF chặn (HTTP 403 — Kiểm tra API URL / MXH_PROXY_URL)</div>';
    }
    const isTimeout =
      low.includes("read timed out") ||
      low.includes("connecttimeout") ||
      low.includes("timed out") ||
      low.includes("hết thời gian chờ");
    if (isTimeout) {
      return '<div class="diag-badge diag-badge-warning"><i class="fa-solid fa-clock"></i> ⏱️ Web mẹ phản hồi chậm (Bấm Đẩy lại)</div>';
    }
    return "";
  }

  function orderAmountCellHtml(order) {
    if (!order || typeof order !== "object") {
      return '<strong class="text-gold">0đ</strong>';
    }
    const cashAmt = Math.max(0, Math.round(Number(order.amount || 0)));
    const cashFmt = order.amount_formatted || formatVND(cashAmt);
    const vCode = String(order.voucher_code || "").trim();
    const vDisc = Math.max(0, Math.round(Number(order.voucher_discount || 0)));
    const origAmt = Math.max(
      cashAmt + vDisc,
      Math.round(Number(order.item_amount || 0))
    );
    const origLine =
      vDisc > 0 && origAmt > cashAmt
        ? `<small class="order-orig-amount-sub">${escapeHtml(formatVND(origAmt))}</small>`
        : "";
    const voucherLine =
      vDisc > 0 || vCode
        ? `<div class="order-voucher-sub"><small class="text-emerald"><i class="fa-solid fa-ticket"></i> Voucher${vDisc > 0 ? ` -${escapeHtml(formatVND(vDisc))}` : ""}${vCode ? ` (${escapeHtml(vCode)})` : ""}</small></div>`
        : "";
    return `<strong class="text-gold">${escapeHtml(cashFmt)}</strong>${origLine}${voucherLine}`;
  }

  function openOrderDetailModal(order, extraLog = "") {
    const modal = document.getElementById("adminOrderDetailModal");
    if (!modal || !order) return;
    const oid = String(order.order_id || order.order_code || "").trim();
    const cartId = extractCartBatchId(oid, order);
    const st = String(order.status || "PENDING").toUpperCase();
    const isGift = Boolean(order.is_gift);
    const giftClaimStatus = order.claim_status || order.gift_status || "WAITING_PAYMENT";
    const fullGiftUrl = isGift ? buildFullGiftUrl(order) : "";
    const giftClaimedAt = String(order.gift_claimed_at || "").trim();
    const giftSender = String(order.sender_name || "").trim();
    const giftWish = String(order.wish_message || "").trim();
    const rawGiftClaimedTarget = String(order.claimed_target || "").trim();
    const giftClaimedTarget =
      rawGiftClaimedTarget && rawGiftClaimedTarget.toUpperCase() !== "GIFT_PENDING" ? rawGiftClaimedTarget : "";
    const rawTarget = String(
      order.claimed_target || order.username || order.code || order.uid || order.link || order.target || "N/A"
    );
    const isPendingGiftTarget =
      isGift && (!rawTarget || rawTarget === "N/A" || rawTarget.toUpperCase() === "GIFT_PENDING");
    const target = isPendingGiftTarget ? "" : rawTarget;
    const titleEl = document.getElementById("orderDetailTitle");
    const bodyEl = document.getElementById("orderDetailBody");
    const footerEl = document.getElementById("orderDetailFooter");

    if (titleEl) {
      titleEl.innerHTML = `<i class="fa-solid fa-receipt text-cyan"></i> <span>Chi Tiết Đơn #${escapeHtml(oid)}</span>${
        isGift
          ? ` <span class="gift-badge"><i class="fa-solid fa-gift"></i> Gift 3D</span> ${giftClaimBadgeHtml(giftClaimStatus)}`
          : ""
      }`;
    }

    const hasPayment = Boolean(order.paid_at || order.bank_trans_id);
    const hasProvider = Boolean(order.partner_order_id || order.tangtim_order_id || order.autonhanh_order_id);
    const canRetry = hasPayment && !hasProvider && ["PAID", "FAILED", "MANUAL_REVIEW"].includes(st);
    const canApprove = canRetry && ["FAILED", "MANUAL_REVIEW"].includes(st);
    const canIssueVoucher = hasPayment && ["FAILED", "MANUAL_REVIEW", "PAID"].includes(st);
    const canCancel = !new Set(["COMPLETED", "DONE", "SUCCESS", "CANCELLED", "CANCELED", "REFUNDED"]).has(st);
    const canMarkRefunded = hasPayment && !["PENDING", "WAITING_PAYMENT", "EXPIRED", "REFUNDED", "DISPATCHING"].includes(st);
    const combinedLog = String(extraLog || order.partner_push_error || order.partner_log || order.error_log || order.error_msg || order.cancel_reason || "").trim();
    const diagHtml = diagnosePartnerErrorHtml(combinedLog);
    const refundAmt = Math.max(
      Math.round(Number(order.item_amount || 0)),
      Math.round(Number(order.amount || 0)) + Math.round(Number(order.voucher_discount || 0)),
      Math.round(Number(order.amount || 0))
    );
    const cartCanApprove = Boolean(cartId && !["COMPLETED", "DONE", "CANCELLED", "CANCELED", "REFUNDED"].includes(st));
    const cartChipHtml = cartId
      ? `<button type="button" class="admin-badge badge-purple cart-batch-chip" data-filter-cart="${escapeHtml(cartId)}" data-close-modal="adminOrderDetailModal" title="Lọc toàn bộ đơn trong giỏ #${escapeHtml(cartId)}"><i class="fa-solid fa-cart-shopping"></i> Giỏ #${escapeHtml(cartId)}</button>${
          cartCanApprove
            ? `<button type="button" class="admin-badge btn-approve-cart-chip" data-approve-cart="${escapeHtml(cartId)}" data-close-modal="adminOrderDetailModal" title="Duyệt &amp; đẩy toàn bộ món trong giỏ #${escapeHtml(cartId)} trong 1 request">⚡ Duyệt Cả Giỏ #${escapeHtml(cartId)}</button>`
            : ""
        }`
      : "";
    const lookupHref = `/?tab=lookup&q=${encodeURIComponent(cartId || oid)}`;
    const giftDetailBoxHtml = isGift
      ? `<div class="order-detail-item full order-detail-gift-box">
           <span class="order-detail-label">Thông Tin Quà Tặng (Gift 3D)</span>
           <div class="order-detail-gift-head">
             <div class="order-detail-gift-title">
               <span class="gift-badge"><i class="fa-solid fa-gift"></i> Gift 3D</span>
               ${giftClaimBadgeHtml(giftClaimStatus)}
             </div>
             ${
               giftClaimedAt
                 ? `<span class="order-detail-gift-time"><i class="fa-regular fa-clock"></i> Đã mở: ${escapeHtml(giftClaimedAt)}</span>`
                 : ""
             }
           </div>
           ${
             fullGiftUrl
               ? `<div class="order-detail-gift-url-row">
                    <a href="${escapeHtml(fullGiftUrl)}" target="_blank" rel="noopener noreferrer" class="order-detail-gift-url" title="Mở hộp quà: ${escapeHtml(fullGiftUrl)}">${escapeHtml(fullGiftUrl)}</a>
                    <div class="order-detail-gift-actions">
                      <button type="button" class="btn-sm btn-push" data-copy-text="${escapeHtml(fullGiftUrl)}" data-copy-msg="Đã sao chép link quà tặng!" data-copied-label="Đã sao chép!"><i class="fa-regular fa-copy"></i> Copy link quà</button>
                      <a href="${escapeHtml(fullGiftUrl)}" target="_blank" rel="noopener noreferrer" class="btn-sm btn-secondary"><i class="fa-solid fa-up-right-from-square"></i> Mở hộp quà</a>
                    </div>
                  </div>`
               : `<div class="order-detail-gift-empty text-dim">Chưa có link quà tặng cho đơn này.</div>`
           }
           ${
             giftSender || giftWish || giftClaimedTarget
               ? `<div class="order-detail-gift-meta">
                    ${giftSender ? `<div class="order-detail-gift-meta-row"><span class="gift-meta-k">Người gửi:</span> <strong>${escapeHtml(giftSender)}</strong></div>` : ""}
                    ${giftWish ? `<div class="order-detail-gift-meta-row"><span class="gift-meta-k">Lời chúc:</span> <span>${escapeHtml(giftWish)}</span></div>` : ""}
                    ${giftClaimedTarget ? `<div class="order-detail-gift-meta-row"><span class="gift-meta-k">Đích đã nhận:</span> <code>${escapeHtml(giftClaimedTarget)}</code></div>` : ""}
                  </div>`
               : ""
           }
         </div>`
      : "";

    const isMxhOrder = String(order.service_type || "").toLowerCase() === "mxh" || oid.startsWith("TT");
    const isDoneMxhOrder = st === "COMPLETED" || st === "SUCCESS" || st === "DONE";
    const currentPartnerSid = String(order.tangtim_service_id || order.package_id || order.service_id || "").trim();
    const isPartnerSidInvalidRaw = isMxhOrder && (!/^[1-9]\d*$/.test(currentPartnerSid) || /invalid service/i.test(String(order.tangtim_error || order.error_msg || order.cancel_reason || "")));
    const isPartnerSidInvalid = isPartnerSidInvalidRaw && !isDoneMxhOrder;
    const mxhSidHistory = isPartnerSidInvalidRaw && isDoneMxhOrder;
    const mxhPartnerSidItemHtml = isMxhOrder
      ? `<div class="order-detail-item">
           <span class="order-detail-label">Service ID đối tác (TangTim)</span>
           <div class="order-detail-value">
             <code class="${isPartnerSidInvalid ? "text-red" : "text-cyan"}" id="detailMxhPartnerSid">${currentPartnerSid ? "#" + escapeHtml(currentPartnerSid) : "CHƯA GẮN"}</code>
             ${
               isPartnerSidInvalid
                 ? '<span class="admin-badge badge-red" style="margin-left:6px;">Cần sửa Service ID</span>'
                 : mxhSidHistory
                   ? '<span class="admin-badge badge-gray" style="margin-left:6px;" title="Đơn hoàn thành trước khi đổi danh mục gói">Lịch sử</span>'
                   : ""
             }
           </div>
         </div>`
      : "";
    const mxhRetryOverrideHtml = isMxhOrder && canRetry
      ? `<div class="order-detail-item full" id="mxhRetryOverrideBox" style="background:rgba(56,189,248,0.06);border:1px solid rgba(56,189,248,0.22);border-radius:10px;padding:10px 12px;">
           <span class="order-detail-label" style="margin-bottom:6px;display:block;">Đẩy lại với Service ID đối tác (cứu đơn lỗi Invalid service)</span>
           <div style="display:flex;flex-wrap:wrap;gap:8px;align-items:center;">
             <input type="text" id="modalMxhOverrideSid" class="admin-input" style="flex:1;min-width:160px;" value="${escapeHtml(currentPartnerSid)}" placeholder="Nhập Service ID số trên TangTim (vd: 1234)">
             <button type="button" id="btnLoadLiveTangtimServices" class="btn-admin-action"><i class="fa-solid fa-cloud-arrow-down"></i> Tải DS TangTim Live</button>
             <button type="button" id="btnModalMxhRetryWithSid" class="btn-admin-primary"><i class="fa-solid fa-rotate-right"></i> Đẩy lại với ID này</button>
           </div>
           <select id="modalMxhLiveServiceSelect" class="admin-select" style="display:none;margin-top:8px;width:100%;"></select>
         </div>`
      : "";

    if (bodyEl) {
      bodyEl.innerHTML = `
        <div class="order-detail-grid">
          <div class="order-detail-item">
            <span class="order-detail-label">Mã Đơn &amp; Trạng Thái</span>
            <div class="order-detail-value" style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
              <code class="font-mono">#${escapeHtml(oid)}</code>
              ${statusBadgeHtml(st)}
              ${cartChipHtml}
            </div>
          </div>
          <div class="order-detail-item">
            <span class="order-detail-label">Số Tiền &amp; Voucher</span>
            <div class="order-detail-value">${orderAmountCellHtml(order)}</div>
          </div>
          <div class="order-detail-item">
            <span class="order-detail-label">Dịch Vụ / Gói</span>
            <div class="order-detail-value">${escapeHtml(order.package_name || order.service_name || order.service_type || "Dịch vụ")}</div>
          </div>
          ${mxhPartnerSidItemHtml}
          <div class="order-detail-item">
            <span class="order-detail-label">Số Zalo Khách</span>
            <div class="order-detail-value">${zaloCellHtml(order.zalo)}</div>
          </div>
          ${mxhRetryOverrideHtml}
          <div class="order-detail-item full">
            <span class="order-detail-label">Mục Tiêu / UID / Link</span>
            <div class="order-detail-value" style="display:flex;align-items:center;justify-content:space-between;gap:8px;">
              ${
                isPendingGiftTarget
                  ? `<span class="text-dim">Chờ người nhận mở quà</span>`
                  : `<code style="word-break:break-all;">${escapeHtml(target)}</code>
                     <button type="button" class="btn-sm btn-push" data-copy-text="${escapeHtml(target)}" data-copy-msg="Đã sao chép mục tiêu!">Copy</button>`
              }
            </div>
          </div>
          ${giftDetailBoxHtml}
          <div class="order-detail-item">
            <span class="order-detail-label">Tạo Lúc</span>
            <div class="order-detail-value">${escapeHtml(formatTimeVN(order.created_time || order.created_at))}</div>
          </div>
          <div class="order-detail-item">
            <span class="order-detail-label">Thanh Toán / Hoàn Thành</span>
            <div class="order-detail-value">${escapeHtml(formatTimeVN(order.completed_at || order.paid_at))}</div>
          </div>
          ${
            combinedLog
              ? `<div class="order-detail-item full">
                  <span class="order-detail-label">Nhật Ký Đối Tác / Chẩn Đoán Nhanh</span>
                  ${diagHtml}
                  <pre class="admin-log-pre" style="margin:4px 0 0;max-height:140px;">${escapeHtml(combinedLog)}</pre>
                </div>`
              : ""
          }
        </div>
      `;
    }

    if (footerEl) {
      footerEl.innerHTML = `
        <a href="${lookupHref}" target="_blank" rel="noopener noreferrer" class="btn-admin-action">
          <i class="fa-solid fa-arrow-up-right-from-square"></i> Trang Theo Dõi
        </a>
        ${
          canIssueVoucher
            ? `<button type="button" class="btn-admin-action" data-action="issue-order-voucher" data-order-code="${escapeHtml(oid)}" data-order-amount="${refundAmt}" data-order-zalo="${escapeHtml(order.zalo || "")}" title="Tạo mã voucher hoàn tiền cho đơn #${escapeHtml(oid)}"><i class="fa-solid fa-ticket text-emerald"></i> 🎫 Cấp Voucher Hoàn Tiền</button>`
            : ""
        }
        ${
          canApprove
            ? `<button type="button" class="btn-admin-primary" data-action="approve-order" data-order-code="${escapeHtml(oid)}" data-close-modal="adminOrderDetailModal"><i class="fa-solid fa-check"></i> Duyệt Đơn</button>`
            : ""
        }
        <button type="button" class="btn-admin-action" ${canRetry ? "" : "disabled"} data-action="push-order" data-order-code="${escapeHtml(oid)}"><i class="fa-solid fa-paper-plane"></i> Đẩy Web Mẹ</button>
        ${
          canCancel
            ? `<button type="button" class="btn-admin-action btn-cancel-order" data-action="cancel-order" data-order-code="${escapeHtml(oid)}" data-close-modal="adminOrderDetailModal"><i class="fa-solid fa-ban text-warning"></i> Hủy đơn</button>`
            : ""
        }
        ${
          canMarkRefunded
            ? `<button type="button" class="btn-admin-action btn-refund-order" data-action="refund-order" data-order-code="${escapeHtml(oid)}" data-close-modal="adminOrderDetailModal"><i class="fa-solid fa-rotate-left text-pink"></i> Đánh dấu Hoàn tiền</button>`
            : ""
        }
        <button type="button" class="btn-admin-secondary" data-close-modal="adminOrderDetailModal">Đóng</button>
      `;
    }

    openModal(modal);

    if (isMxhOrder && bodyEl) {
      const sidInput = document.getElementById("modalMxhOverrideSid");
      const liveSelect = document.getElementById("modalMxhLiveServiceSelect");
      const btnLoadLive = document.getElementById("btnLoadLiveTangtimServices");
      const btnRetrySid = document.getElementById("btnModalMxhRetryWithSid");

      if (btnLoadLive && liveSelect) {
        btnLoadLive.addEventListener("click", async () => {
          const origHtml = btnLoadLive.innerHTML;
          btnLoadLive.disabled = true;
          btnLoadLive.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Đang tải...';
          try {
            const res = await adminFetch("/api/admin/mxh/services?live=1");
            const svcs = Array.isArray(res.services) ? res.services : [];
            if (!svcs.length) {
              showToast(res.live_error || "Không có dịch vụ TangTim nào.", "warning");
              return;
            }
            liveSelect.innerHTML =
              '<option value="">-- Chọn Service ID từ TangTim (' + escapeHtml(res.source || "live") + ') --</option>' +
              svcs
                .map((s) => {
                  const sId = String(s.service || s.service_id || s.id || "").trim();
                  const sName = String(s.name || "").trim();
                  const sRate = s.rate !== undefined && s.rate !== null ? ` • rate $${s.rate}` : "";
                  const selected = sId === String(sidInput?.value || "").trim() ? " selected" : "";
                  return `<option value="${escapeHtml(sId)}"${selected}>#${escapeHtml(sId)} — ${escapeHtml(sName)}${escapeHtml(sRate)}</option>`;
                })
                .join("");
            liveSelect.style.display = "block";
            if (res.live_error) {
              showToast(`Đang dùng danh mục cache: ${res.live_error}`, "warning");
            }
          } catch (err) {
            if (!err.isAuthRedirect) showToast(err.message || "Không thể tải danh sách TangTim live.", "error");
          } finally {
            btnLoadLive.disabled = false;
            btnLoadLive.innerHTML = origHtml;
          }
        });
      }

      if (liveSelect && sidInput) {
        liveSelect.addEventListener("change", () => {
          if (liveSelect.value) {
            sidInput.value = liveSelect.value;
          }
        });
      }

      if (btnRetrySid && sidInput) {
        btnRetrySid.addEventListener("click", async () => {
          const chosenSid = String(sidInput.value || "").trim();
          if (!/^[1-9]\d*$/.test(chosenSid)) {
            showToast("Service ID đối tác phải là số nguyên dương hợp lệ trên TangTim.", "error");
            sidInput.focus();
            return;
          }
          const ok = await pushOrder(oid, btnRetrySid, chosenSid);
          if (ok) {
            closeModal(modal);
          }
        });
      }
    }
  }

  function exportTableToCsv(tableSelector, filename = "export.csv") {
    const table = typeof tableSelector === "string" ? document.querySelector(tableSelector) : tableSelector;
    if (!table) {
      showToast("Không tìm thấy bảng dữ liệu để xuất CSV.", "warning");
      return;
    }
    const rows = Array.from(table.querySelectorAll("tr"));
    const csvLines = [];
    rows.forEach((tr) => {
      if (tr.classList.contains("admin-empty-row") || tr.classList.contains("admin-skeleton-row")) return;
      const cells = Array.from(tr.querySelectorAll("th, td")).filter(
        (c) => !c.classList.contains("col-checkbox") && !c.classList.contains("action-buttons-cell") && c.getAttribute("data-label") !== "Hành Động" && c.getAttribute("data-label") !== "Thao Tác"
      );
      if (!cells.length) return;
      const line = cells
        .map((c) => {
          const text = String(c.innerText || c.textContent || "").replace(/\s+/g, " ").trim();
          return `"${text.replace(/"/g, '""')}"`;
        })
        .join(",");
      csvLines.push(line);
    });
    if (csvLines.length <= 1) {
      showToast("Không có dòng dữ liệu nào đang hiển thị để xuất.", "warning");
      return;
    }
    const blob = new Blob(["\uFEFF" + csvLines.join("\n")], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
    showToast(`Đã xuất ${csvLines.length - 1} dòng ra ${filename}!`, "success");
  }

  async function downloadAdminFile(rawUrl, fallbackFilename = "download", triggerEl = null) {
    const targetUrl = String(rawUrl || "").trim();
    if (!targetUrl) return false;
    const origHtml = triggerEl ? triggerEl.innerHTML : "";
    if (triggerEl && triggerEl.dataset.downloading === "1") return false;
    if (triggerEl) {
      triggerEl.dataset.downloading = "1";
      triggerEl.classList.add("is-loading");
    }

    const token = getAdminToken();
    const headers = { "X-Requested-With": "XMLHttpRequest" };
    if (token) {
      headers["X-Admin-Token"] = token;
    }

    const controller = typeof AbortController !== "undefined" ? new AbortController() : null;
    const timer = controller ? setTimeout(() => controller.abort(), 20000) : null;

    try {
      const res = await fetch(targetUrl, {
        method: "GET",
        credentials: "include",
        cache: "no-store",
        headers,
        signal: controller ? controller.signal : undefined,
      });
      if (timer) clearTimeout(timer);

      if (res.status === 401) {
        clearAdminToken();
        if (!gRedirecting) {
          gRedirecting = true;
          showToast("Phiên đăng nhập Admin đã hết hạn. Đang chuyển về trang đăng nhập...", "warning");
          setTimeout(() => {
            window.location.href = "/admin/login";
          }, 250);
        }
        return false;
      }

      if (!res.ok) {
        let errMsg = `Tải file thất bại (HTTP ${res.status}).`;
        try {
          const errData = await res.json();
          errMsg = errData.error || errData.msg || errMsg;
        } catch (_) {}
        showToast(errMsg, "error");
        return false;
      }

      const blob = await res.blob();
      const cd = String(res.headers.get("Content-Disposition") || "");
      const fnMatch = cd.match(/filename\*?=(?:UTF-8''|")?([^";\r\n]+)"?/i);
      let resolvedFilename = fallbackFilename;
      if (fnMatch && fnMatch[1]) {
        const rawFn = fnMatch[1].trim().replace(/^["']|["']$/g, "");
        try {
          resolvedFilename = decodeURIComponent(rawFn);
        } catch (_) {
          resolvedFilename = rawFn;
        }
      }

      const blobUrl = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = blobUrl;
      link.download = resolvedFilename;
      link.rel = "noopener";
      document.body.appendChild(link);
      link.click();
      link.remove();
      setTimeout(() => URL.revokeObjectURL(blobUrl), 3000);
      showToast(`Đã tải xuống ${resolvedFilename}!`, "success");
      return true;
    } catch (err) {
      if (timer) clearTimeout(timer);
      const errMsg =
        err && err.name === "AbortError"
          ? "Hết thời gian chờ tải tệp xuống."
          : (err && err.message) || "Không thể tải tệp lúc này.";
      showToast(errMsg, "error");
      return false;
    } finally {
      if (triggerEl && triggerEl.isConnected) {
        delete triggerEl.dataset.downloading;
        triggerEl.classList.remove("is-loading");
        if (origHtml && triggerEl.innerHTML !== origHtml) {
          triggerEl.innerHTML = origHtml;
        }
      }
    }
  }

  function statusBadgeHtml(status) {
    const st = String(status || "PENDING").trim().toUpperCase();
    let cls = "status-pending";
    if (st === "COMPLETED" || st === "DONE" || st === "ACTIVE") cls = "status-completed";
    else if (st === "PROCESSING" || st === "PAID" || st === "USED") cls = "status-processing";
    else if (st === "REFUNDED") cls = "status-refunded";
    else if (["FAILED", "ERROR", "CANCELLED", "CANCELED", "EXPIRED", "REVOKED"].includes(st)) cls = "status-failed";
    return `<span class="admin-status-pill ${cls}">${escapeHtml(st)}</span>`;
  }

  function orderIdCellHtml(orderCode, orderObj = null) {
    const oid = String(orderCode || "").trim();
    if (!oid) return '<span class="text-dim">—</span>';
    const cartId = extractCartBatchId(oid, orderObj);
    const trackHref = `/?tab=lookup&q=${encodeURIComponent(cartId || oid)}`;
    const ordSt = String((orderObj && orderObj.status) || "").trim().toUpperCase();
    const canQuickApproveCart = Boolean(cartId && !["COMPLETED", "DONE", "CANCELLED", "CANCELED", "REFUNDED"].includes(ordSt));
    const cartBadgeHtml = cartId
      ? `<div class="cart-batch-chip-row">
           <button type="button" class="admin-badge badge-purple cart-batch-chip" data-filter-cart="${escapeHtml(cartId)}" title="Bấm để lọc toàn bộ các món thuộc giỏ #${escapeHtml(cartId)}"><i class="fa-solid fa-cart-shopping"></i> Giỏ #${escapeHtml(cartId)}</button>
           ${
             canQuickApproveCart
               ? `<button type="button" class="admin-badge btn-approve-cart-chip" data-approve-cart="${escapeHtml(cartId)}" title="Duyệt &amp; đẩy toàn bộ các món thuộc giỏ #${escapeHtml(cartId)} chỉ bằng 1 cú nhấp">⚡ Duyệt Cả Giỏ #${escapeHtml(cartId)}</button>`
               : ""
           }
         </div>`
      : "";
    return `
      <div class="order-code-chip">
        <button type="button" class="chip-copy-trigger" data-copy-text="${escapeHtml(oid)}" data-copy-msg="Đã sao chép mã đơn #${escapeHtml(oid)}!" title="Bấm để sao chép mã đơn">
          <span>#${escapeHtml(oid)}</span>
          <i class="fa-regular fa-copy" style="font-size:0.7rem;opacity:0.7;"></i>
        </button>
        <a href="${trackHref}" target="_blank" rel="noopener noreferrer" class="copy-mini-btn" title="Mở trang tra cứu đơn của khách">
          <i class="fa-solid fa-arrow-up-right-from-square"></i>
        </a>
      </div>
      ${cartBadgeHtml}
    `;
  }

  function zaloCellHtml(zalo) {
    const raw = String(zalo || "").trim();
    if (!raw || raw === "N/A") return '<span class="text-dim">N/A</span>';
    const digits = raw.replace(/\D/g, "");
    const zaloHref = digits.length >= 8 ? `https://zalo.me/${encodeURIComponent(digits)}` : "";
    return `
      <div class="zalo-chip">
        <button type="button" class="chip-copy-trigger" data-copy-text="${escapeHtml(raw)}" data-copy-msg="Đã sao chép SĐT Zalo ${escapeHtml(raw)}!" title="Bấm để sao chép số Zalo">
          <span>${escapeHtml(raw)}</span>
        </button>
        ${
          zaloHref
            ? `<a href="${zaloHref}" target="_blank" rel="noopener noreferrer" class="zalo-open-link" title="Nhắn Zalo ngay cho khách"><i class="fa-solid fa-comment-dots"></i></a>`
            : ""
        }
      </div>
    `;
  }

  function shortLogPreview(rawLog, title = "Chi tiết log") {
    const text = String(rawLog ?? "").trim();
    if (!text || text === "-") {
      return '<span class="text-dim">—</span>';
    }
    const diagHtml = diagnosePartnerErrorHtml(text);
    const singleLine = text.replace(/\s+/g, " ").trim();
    const preview = singleLine.length > 42 ? `${singleLine.slice(0, 42)}…` : singleLine;
    return `
      ${diagHtml}
      <div class="log-cell" style="display:flex;align-items:center;gap:6px;max-width:240px;">
        <span class="log-line" title="${escapeHtml(singleLine)}">${escapeHtml(preview)}</span>
        <button type="button" class="btn-sm btn-push" data-action="view-log" data-log-title="${escapeHtml(title)}" data-log-text="${escapeHtml(text)}" style="flex-shrink:0;">Log</button>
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
      document.getElementById("btnDashQuickScanBank"),
    ].filter((b, idx, arr) => b && arr.indexOf(b) === idx);

    const originals = buttons.map((b) => ({ el: b, html: b.innerHTML, disabled: b.disabled }));
    buttons.forEach((b) => {
      b.disabled = true;
      b.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> <span>Đang quét...</span>';
    });

    try {
      const data = await adminFetch("/api/admin/check-bank", { method: "POST" });
      const fetched = Number(data.fetched_count ?? data.count ?? 0);
      const saved = Number(data.new_saved_count ?? 0);
      const latestHint = data.latest_tx_time_formatted ? ` (Mới nhất: ${data.latest_tx_time_formatted})` : "";
      if (Array.isArray(data.matched) && data.matched.length > 0) {
        if (isAlertSoundEnabled()) playNotifyBeep();
        showToast(
          `Khớp ${data.matched.length} đơn (${data.matched.join(", ")}) • Bank trả ${fetched} GD, lưu mới ${saved}${latestHint}`,
          "success"
        );
      } else {
        showToast(
          data.msg || `Đã quét Bank (${fetched} GD, lưu mới ${saved} GD)${latestHint}. Chưa có đơn mới khớp.`,
          "info"
        );
      }
      emitRefresh("bank-scan", { data });
      refreshSidebarCounts({ force: true });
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

  async function syncAllMxhOrders(triggerBtn = null) {
    const origHtml = triggerBtn ? triggerBtn.innerHTML : "";
    if (triggerBtn) {
      triggerBtn.disabled = true;
      triggerBtn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> <span>Đang đồng bộ...</span>';
    }
    try {
      const data = await adminFetch("/api/admin/orders/sync-all", { method: "POST" });
      showToast(data.msg || "Đã đồng bộ tiến độ các đơn MXH!", "success");
      emitRefresh("sync-all-orders", { data });
      return data;
    } catch (err) {
      if (!err.isAuthRedirect) showToast(err.message || "Không thể đồng bộ đơn MXH.", "error");
      return null;
    } finally {
      if (triggerBtn && triggerBtn.isConnected) {
        triggerBtn.disabled = false;
        triggerBtn.innerHTML = origHtml;
      }
    }
  }

  async function approveOrder(orderCode, triggerBtn = null) {
    const cleanCode = String(orderCode || "").trim().toUpperCase();
    if (!cleanCode || IN_FLIGHT_APPROVES.has(cleanCode)) return false;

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
      btn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i>';
    }

    try {
      const data = await adminFetch("/api/admin/order/approve", {
        method: "POST",
        body: JSON.stringify({ order_id: cleanCode, order_code: cleanCode }),
      });
      showToast(
        data.msg || `Đã duyệt đơn #${cleanCode}.`,
        data.partner_warning ? "warning" : "success"
      );
      emitRefresh("approve-order", { orderCode: cleanCode, data });
      refreshSidebarCounts({ force: true });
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
    if (!cleanCode || IN_FLIGHT_DELETES.has(cleanCode)) return false;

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
      refreshSidebarCounts({ force: true });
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

  async function pushOrder(orderCode, triggerBtn = null, overrideServiceId = null) {
    const cleanCode = String(orderCode || "").trim().toUpperCase();
    if (!cleanCode) return false;
    const origHtml = triggerBtn ? triggerBtn.innerHTML : "";
    if (triggerBtn) {
      triggerBtn.disabled = true;
      triggerBtn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i>';
    }
    try {
      const payload = { order_id: cleanCode };
      const cleanOverride = String(overrideServiceId || "").trim();
      if (cleanOverride) {
        payload.override_service_id = cleanOverride;
      }
      const data = await adminFetch("/api/admin/order/push", {
        method: "POST",
        body: JSON.stringify(payload),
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
    if (!cleanCode || !confirm("Đánh dấu hoàn thành đơn #" + cleanCode + "?")) return false;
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
      refreshSidebarCounts({ force: true });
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

  async function updateOrderStatusAction(orderCode, targetStatus, triggerBtn = null, confirmMsg = "") {
    const cleanCode = String(orderCode || "").trim().toUpperCase();
    const nextStatus = String(targetStatus || "").trim().toUpperCase();
    const flightKey = `${cleanCode}:${nextStatus}`;
    if (!cleanCode || !nextStatus || IN_FLIGHT_STATUS_UPDATES.has(flightKey)) return false;

    if (confirmMsg && !confirm(confirmMsg)) {
      return false;
    }

    const origHtml = triggerBtn ? triggerBtn.innerHTML : "";
    IN_FLIGHT_STATUS_UPDATES.add(flightKey);
    if (triggerBtn) {
      triggerBtn.disabled = true;
      triggerBtn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i>';
    }

    try {
      const data = await adminFetch("/api/admin/order/update-status", {
        method: "POST",
        body: JSON.stringify({ order_id: cleanCode, order_code: cleanCode, status: nextStatus }),
      });
      const vr =
        data && data.voucher_restored && Number(data.voucher_restored.amount || 0) > 0
          ? data.voucher_restored
          : null;
      let toastMsg =
        (data && data.msg) ||
        (nextStatus === "CANCELLED"
          ? `Đã hủy đơn #${cleanCode} (CANCELLED).`
          : `Đã đánh dấu hoàn tiền đơn #${cleanCode} (REFUNDED).`);
      if (vr && !String(toastMsg).toLowerCase().includes("voucher")) {
        const vCode = vr.code ? ` ${vr.code}` : "";
        const rem =
          vr.remaining_after !== undefined && vr.remaining_after !== null
            ? ` (còn ${formatVND(vr.remaining_after)})`
            : "";
        toastMsg += ` Đã hoàn ${formatVND(vr.amount)} về voucher${vCode}${rem}.`;
      }
      showToast(toastMsg, "success");
      emitRefresh(nextStatus === "CANCELLED" ? "cancel-order" : "refund-order", {
        orderCode: cleanCode,
        status: nextStatus,
        data,
      });
      refreshSidebarCounts({ force: true });
      return true;
    } catch (err) {
      if (!err.isAuthRedirect) {
        showToast(err.message || `Không thể cập nhật đơn #${cleanCode} sang ${nextStatus}.`, "error");
      }
      return false;
    } finally {
      IN_FLIGHT_STATUS_UPDATES.delete(flightKey);
      if (triggerBtn && triggerBtn.isConnected) {
        triggerBtn.disabled = false;
        triggerBtn.innerHTML = origHtml;
      }
    }
  }

  async function cancelOrder(orderCode, triggerBtn = null) {
    const cleanCode = String(orderCode || "").trim().toUpperCase();
    if (!cleanCode) return false;
    return updateOrderStatusAction(
      cleanCode,
      "CANCELLED",
      triggerBtn,
      `Xác nhận HỦY đơn hàng #${cleanCode} (CANCELLED)?\nNếu đơn có áp voucher hoàn tiền, hệ thống sẽ tự hoàn số dư về mã voucher của khách.`
    );
  }

  async function markOrderRefunded(orderCode, triggerBtn = null) {
    const cleanCode = String(orderCode || "").trim().toUpperCase();
    if (!cleanCode) return false;
    return updateOrderStatusAction(
      cleanCode,
      "REFUNDED",
      triggerBtn,
      `Xác nhận đánh dấu HOÀN TIỀN đơn hàng #${cleanCode} (REFUNDED)?\nNếu đơn có áp voucher chưa hoàn tất, số dư voucher sẽ được hoàn lại tương ứng.`
    );
  }

  async function editOrderTarget(orderCode, currentVal = "", type = "code") {
    const cleanCode = String(orderCode || "").trim().toUpperCase();
    if (!cleanCode) return false;
    const label = type === "code" ? "mã mời / mục tiêu đơn hàng" : "link / target đơn hàng";
    const nextVal = prompt(`Sửa ${label} cho đơn #${cleanCode}:`, currentVal || "");
    if (nextVal === null) return false;
    const trimmed = nextVal.trim();
    if (!trimmed) {
      showToast(`Vui lòng nhập ${label} mới!`, "warning");
      return false;
    }
    try {
      const data = await adminFetch("/api/admin/order/update-target", {
        method: "POST",
        body: JSON.stringify({ order_id: cleanCode, target: trimmed, new_target: trimmed }),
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

  function syncRowHighlight(cb) {
    const tr = cb?.closest("tr");
    if (tr) tr.classList.toggle("row-selected", Boolean(cb.checked));
  }

  function syncBulkBar() {
    const countEl = document.getElementById("bulkSelectedCount");
    if (countEl) countEl.textContent = String(selectedOrders.size);
    const bar = document.getElementById("bulkOrderBar");
    if (bar) bar.hidden = selectedOrders.size === 0;
  }

  function clearBulkSelection() {
    selectedOrders.clear();
    gLastCheckedIndex = -1;
    const selectAll = document.getElementById("selectAllOrders");
    if (selectAll) selectAll.checked = false;
    getRowCheckboxes().forEach((cb) => {
      cb.checked = false;
      syncRowHighlight(cb);
    });
    syncBulkBar();
  }

  function updateInboxBadgeCount(count) {
    const num = Math.max(0, Math.round(Number(count) || 0));
    const el = document.getElementById("badgeCountInbox");
    if (el) {
      el.textContent = String(num);
      if (typeof el.setAttribute === "function") el.setAttribute("data-count", String(num));
      if (el.classList && typeof el.classList.toggle === "function") {
        el.classList.toggle("is-zero", num <= 0);
        el.classList.toggle("has-unread", num > 0);
      }
      el.setAttribute(
        "aria-label",
        num > 0 ? `${num} phiếu hỗ trợ đang mở` : "Không có phiếu hỗ trợ đang mở"
      );
    }
    for (const statsData of [gSidebarCountsData, gBadgeCountsData]) {
      if (statsData && typeof statsData === "object") {
        if (!statsData.counts || typeof statsData.counts !== "object") {
          statsData.counts = {};
        }
        statsData.counts.inbox_open = num;
        statsData.counts.support_open = num;
      }
    }
    writeCachedSidebarCounts({ inbox_open: num });
    return num;
  }

  function renderSharedAdminBadges(data) {
    const c = (data && data.counts) || {};
    const stCounts = (data && data.status_counts) || {};
    const setB = (id, val) => {
      const el = document.getElementById(id);
      if (el && val !== undefined && val !== null) {
        const num = Math.max(0, Math.round(Number(val) || 0));
        el.textContent = String(num);
        if (typeof el.setAttribute === "function") el.setAttribute("data-count", String(num));
        if (el.classList && typeof el.classList.toggle === "function") el.classList.toggle("is-zero", num <= 0);
      }
    };
    setB("badgeCountCs", c.chungsuc ?? 0);
    setB("badgeCountHl", c.hotlike ?? 0);
    setB("badgeCountLk", c.locket ?? 0);
    setB("badgeCountMxh", c.mxh ?? 0);
    setB("badgeCountPr", c.premium ?? 0);
    setB("badgeCountGifts", c.gifts ?? c.gift ?? 0);
    updateInboxBadgeCount(c.inbox_open ?? c.support_open ?? 0);

    const pendingNum = Number(stCounts.PENDING ?? 0);
    if (gLastPendingCount !== null && pendingNum > gLastPendingCount && isAlertSoundEnabled()) {
      playNotifyBeep();
      showToast(`Có ${pendingNum - gLastPendingCount} đơn chờ thanh toán mới!`, "info");
    }
    gLastPendingCount = pendingNum;

    const pendingBadge = document.getElementById("topbarPendingBadge");
    const pendingCountEl = document.getElementById("topbarPendingCount");
    if (pendingCountEl) pendingCountEl.textContent = String(pendingNum);
    if (pendingBadge) pendingBadge.classList.toggle("has-pending", pendingNum > 0);
    writeCachedSidebarCounts({
      chungsuc: c.chungsuc ?? 0,
      hotlike: c.hotlike ?? 0,
      locket: c.locket ?? 0,
      mxh: c.mxh ?? 0,
      premium: c.premium ?? 0,
      gifts: c.gifts ?? c.gift ?? 0,
      inbox_open: c.inbox_open ?? c.support_open ?? 0,
      pending: pendingNum,
    });
  }

  async function fetchAdminStatsShared(maxAgeMsOrOptions = SIDEBAR_COUNTS_THROTTLE_MS) {
    let force = false;
    let maxAgeMs = SIDEBAR_COUNTS_THROTTLE_MS;
    let trafficMonth = "";
    if (typeof maxAgeMsOrOptions === "number" && Number.isFinite(maxAgeMsOrOptions)) {
      maxAgeMs = Math.max(0, maxAgeMsOrOptions);
      force = maxAgeMs === 0;
    } else if (maxAgeMsOrOptions && typeof maxAgeMsOrOptions === "object") {
      force = Boolean(maxAgeMsOrOptions.force);
      if (typeof maxAgeMsOrOptions.maxAgeMs === "number") {
        maxAgeMs = Math.max(0, maxAgeMsOrOptions.maxAgeMs);
      }
      if (typeof maxAgeMsOrOptions.trafficMonth === "string") {
        trafficMonth = maxAgeMsOrOptions.trafficMonth.trim();
      }
    }

    if (trafficMonth) {
      const qs = new URLSearchParams({ traffic_month: trafficMonth, t: String(Date.now()) });
      const data = await adminFetch(`/api/admin/stats?${qs.toString()}`);
      gSidebarCountsData = data;
      gSidebarCountsLastTs = Date.now();
      if (data && data.counts) {
        const c = data.counts;
        const stCounts = data.status_counts || {};
        const cachedPayload = {
          chungsuc: c.chungsuc ?? 0,
          hotlike: c.hotlike ?? 0,
          locket: c.locket ?? 0,
          mxh: c.mxh ?? 0,
          premium: c.premium ?? 0,
          gifts: c.gifts ?? c.gift ?? 0,
          inbox_open: c.inbox_open ?? c.support_open ?? 0,
        };
        if (stCounts.PENDING !== undefined) {
          cachedPayload.pending = Math.max(0, Math.round(Number(stCounts.PENDING) || 0));
        }
        writeCachedSidebarCounts(cachedPayload);
        updateInboxBadgeCount(cachedPayload.inbox_open);
      }
      return data;
    }

    if (!force && getActiveAdminPage() === "settings") {
      return gSidebarCountsData;
    }

    if (gSidebarCountsPromise) {
      return gSidebarCountsPromise;
    }
    if (!force && gSidebarCountsData && gSidebarCountsLastTs > 0 && (Date.now() - gSidebarCountsLastTs) < maxAgeMs) {
      return gSidebarCountsData;
    }

    gSidebarCountsPromise = (async () => {
      try {
        const data = await adminFetch(`/api/admin/stats?t=${Date.now()}`);
        gSidebarCountsData = data;
        renderSharedAdminBadges(data);
        gSidebarCountsLastTs = Date.now();
        return data;
      } catch (err) {
        if (err && err.isAuthRedirect) throw err;
        return gSidebarCountsData;
      }
    })().finally(() => {
      gSidebarCountsPromise = null;
    });

    return gSidebarCountsPromise;
  }

  async function refreshSidebarCounts(options = {}) {
    const active = getActiveAdminPage();
    // Dashboard consumers continue sharing the complete stats request and all financial data.
    if (!active || active === "dashboard" || options?.trafficMonth) {
      return fetchAdminStatsShared(options);
    }
    const opts = typeof options === "number"
      ? { maxAgeMs: Math.max(0, options), force: options === 0 }
      : (options || {});
    const maxAgeMs = Number.isFinite(opts.maxAgeMs) ? Math.max(0, opts.maxAgeMs) : BADGE_COUNTS_THROTTLE_MS;
    if (!opts.force && active === "settings") return gBadgeCountsData;
    if (gBadgeCountsPromise) return gBadgeCountsPromise;
    if (!opts.force && gBadgeCountsData && Date.now() - gBadgeCountsLastTs < maxAgeMs) {
      return gBadgeCountsData;
    }
    gBadgeCountsPromise = (async () => {
      try {
        const data = await adminFetch("/api/admin/stats?view=badges");
        if (!data || !data.counts || !data.status_counts) return gBadgeCountsData;
        gBadgeCountsData = data;
        gBadgeCountsLastTs = Date.now();
        renderSharedAdminBadges(data);
        return data;
      } catch (err) {
        if (err && err.isAuthRedirect) throw err;
        return gBadgeCountsData;
      }
    })().finally(() => {
      gBadgeCountsPromise = null;
    });
    return gBadgeCountsPromise;
  }

  function setBulkProgress(pct, label = "") {
    const wrap = document.getElementById("bulkProgressWrap");
    const fill = document.getElementById("bulkProgressFill");
    const txt = document.getElementById("bulkProgressText");
    if (!wrap) return;
    if (pct === null || pct === undefined) {
      wrap.hidden = true;
      if (fill) fill.style.width = "0%";
      if (txt) txt.textContent = "0%";
      return;
    }
    const clamped = Math.min(100, Math.max(0, Math.round(Number(pct) || 0)));
    wrap.hidden = false;
    if (fill) fill.style.width = `${clamped}%`;
    if (txt) txt.textContent = label || `${clamped}%`;
  }

  async function runBulkOrderAction(action) {
    const act = String(action || "").trim().toLowerCase();
    if (!["push", "delete", "approve", "complete"].includes(act)) return false;
    if (isBulkActionRunning) return false;

    const orderIds = Array.from(selectedOrders).filter(Boolean);
    if (orderIds.length === 0) {
      showToast("Vui lòng chọn ít nhất 1 đơn hàng.", "warning");
      syncBulkBar();
      return false;
    }

    const confirmMap = {
      delete: `Bạn có chắc chắn muốn XÓA VĨNH VIỄN ${orderIds.length} đơn hàng đã chọn?\nHành động này không thể hoàn tác.`,
      push: `Xác nhận ĐẨY HÀNG LOẠT ${orderIds.length} đơn hàng đã chọn qua đối tác xử lý?`,
      approve: `Xác nhận DUYỆT HÀNG LOẠT ${orderIds.length} đơn hàng đã chọn?`,
      complete: `Xác nhận đánh dấu HOÀN TẤT (COMPLETED) cho ${orderIds.length} đơn hàng đã chọn?`,
    };
    if (!confirm(confirmMap[act])) {
      return false;
    }

    const bar = document.getElementById("bulkOrderBar");
    const barButtons = bar ? Array.from(bar.querySelectorAll("button")) : [];
    isBulkActionRunning = true;
    barButtons.forEach((btn) => {
      btn.disabled = true;
    });

    try {
      setBulkProgress(35, `Đang xử lý ${orderIds.length} đơn (1 request)...`);
      const data = await adminFetch("/api/admin/orders/batch-action", {
        method: "POST",
        body: JSON.stringify({
          action: act,
          order_ids: orderIds,
          order_codes: orderIds,
        }),
      });
      setBulkProgress(100, "100%");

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
            const id = item.order_id || item.order_code || item.id || item.code || "";
            const reason = item.error || item.msg || item.reason || "";
            return id ? (reason ? `${id} (${reason})` : id) : reason;
          }
          return "";
        })
        .filter(Boolean);

      const actionLabel = ({ delete: "xóa", approve: "duyệt", complete: "hoàn tất", push: "đẩy" }[act] || "xử lý");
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
      refreshSidebarCounts({ force: true });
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
      setTimeout(() => setBulkProgress(null), 500);
      barButtons.forEach((btn) => {
        if (btn && btn.isConnected) btn.disabled = false;
      });
    }
  }

  function updateStatusPillCounts(pillContainer, orders) {
    const pillsRoot = resolveEl(pillContainer);
    if (!pillsRoot || !Array.isArray(orders)) return;
    const counts = { ALL: orders.length };
    orders.forEach((o) => {
      const st = String(o.status || "PENDING").trim().toUpperCase();
      counts[st] = (counts[st] || 0) + 1;
    });
    pillsRoot.querySelectorAll("[data-status]").forEach((btn) => {
      const key = String(btn.dataset.status || "ALL").trim().toUpperCase();
      let badge = btn.querySelector(".pill-count");
      if (!badge) {
        badge = document.createElement("span");
        badge.className = "pill-count tabular-nums";
        btn.appendChild(badge);
      }
      badge.textContent = String(counts[key] ?? 0);
    });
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
        const nextStatus = btn.dataset.status || "all";
        if (sel) {
          const matchOpt = Array.from(sel.options).find(
            (opt) => opt.value.toUpperCase() === String(nextStatus).toUpperCase()
          );
          sel.value = matchOpt ? matchOpt.value : nextStatus;
        }
        setActivePill(nextStatus);
        if (typeof onChange === "function") onChange(nextStatus);
      });
    });

    if (sel) setActivePill(sel.value);
  }

  // ---------- Auto-Refresh (Default OFF + 5-min Human Idle Auto-Shutoff) ----------
  function bindHumanActivityTracker() {
    if (gHumanActivityBound) return;
    gHumanActivityBound = true;
    const markActive = () => {
      gLastHumanActivityAt = Date.now();
    };
    ["pointerdown", "keydown", "scroll", "touchstart"].forEach((evt) => {
      window.addEventListener(evt, markActive, { passive: true });
    });
    document.addEventListener("visibilitychange", () => {
      if (document.hidden && gAutoRefreshTimer) {
        clearInterval(gAutoRefreshTimer);
        gAutoRefreshTimer = null;
        try {
          localStorage.setItem(AUTO_REFRESH_KEY, "0");
        } catch (_) {}
        syncAutoRefreshUI(false);
        showToast(
          "Đã tự động tạm dừng làm mới tự động do không có thao tác để tiết kiệm tài nguyên Vercel",
          "info"
        );
      } else if (!document.hidden) {
        gLastHumanActivityAt = Date.now();
      }
    });
  }

  function syncAutoRefreshUI(enabled) {
    const btn = document.getElementById("btnAutoRefreshToggle");
    const label = document.getElementById("autoRefreshLabel");
    const isNonRealtime = NON_REALTIME_ADMIN_PAGES.has(getActiveAdminPage());
    if (btn) {
      btn.classList.toggle("is-active", Boolean(enabled) && !isNonRealtime);
      btn.title = isNonRealtime
        ? "Trang cấu hình/quản trị tắt tự động làm mới định kỳ để tiết kiệm CPU Vercel"
        : "Bật/Tắt tự động làm mới định kỳ (tự ngắt sau 5 phút không thao tác)";
    }
    if (label) {
      label.textContent = Boolean(enabled) && !isNonRealtime ? "Auto: BẬT" : "Auto: TẮT";
    }
  }

  function setAutoRefresh(enabled, notify = false) {
    if (gAutoRefreshTimer) {
      clearInterval(gAutoRefreshTimer);
      gAutoRefreshTimer = null;
    }

    const activePage = getActiveAdminPage();
    if (enabled && NON_REALTIME_ADMIN_PAGES.has(activePage)) {
      try {
        localStorage.setItem(AUTO_REFRESH_KEY, "0");
      } catch (_) {}
      syncAutoRefreshUI(false);
      if (notify) {
        showToast(
          "Trang cấu hình/quản trị không tự động làm mới định kỳ để tiết kiệm tài nguyên Vercel.",
          "info"
        );
      }
      return;
    }

    const nextState = Boolean(enabled);
    try {
      localStorage.setItem(AUTO_REFRESH_KEY, nextState ? "1" : "0");
    } catch (_) {}
    syncAutoRefreshUI(nextState);

    if (nextState) {
      bindHumanActivityTracker();
      gLastHumanActivityAt = Date.now();
      gAutoRefreshTimer = setInterval(() => {
        if (NON_REALTIME_ADMIN_PAGES.has(getActiveAdminPage())) {
          setAutoRefresh(false, false);
          return;
        }
        const idleMs = Date.now() - gLastHumanActivityAt;
        if (document.hidden || idleMs > AUTO_REFRESH_IDLE_LIMIT_MS) {
          clearInterval(gAutoRefreshTimer);
          gAutoRefreshTimer = null;
          try {
            localStorage.setItem(AUTO_REFRESH_KEY, "0");
          } catch (_) {}
          syncAutoRefreshUI(false);
          showToast(
            "Đã tự động tạm dừng làm mới tự động do không có thao tác để tiết kiệm tài nguyên Vercel",
            "info"
          );
          return;
        }
        if (selectedOrders.size > 0) return;
        refreshSidebarCounts();
        if (typeof gReloadHandler === "function") {
          gReloadHandler();
        }
      }, 60000);
    }
    if (notify) {
      showToast(
        nextState
          ? "Đã bật làm mới tự động (tự động ngắt sau 5 phút không thao tác hoặc khi ẩn tab)."
          : "Đã tắt làm mới tự động.",
        "info"
      );
    }
  }

  // ---------- Alert Sound Toggle ----------
  function syncAlertSoundUI(enabled) {
    const btn = document.getElementById("btnAlertSoundToggle");
    if (!btn) return;
    btn.classList.toggle("is-active", enabled);
    const icon = btn.querySelector("i");
    if (icon) icon.className = enabled ? "fa-solid fa-bell" : "fa-solid fa-bell-slash";
    btn.title = enabled ? "Chuông báo đơn mới: ĐANG BẬT" : "Chuông báo đơn mới: ĐANG TẮT";
  }

  function toggleAlertSound() {
    const next = !isAlertSoundEnabled();
    try {
      localStorage.setItem(ALERT_SOUND_KEY, next ? "1" : "0");
    } catch (_) {}
    syncAlertSoundUI(next);
    if (next) playNotifyBeep();
    showToast(next ? "Đã bật chuông báo khi có đơn mới!" : "Đã tắt chuông báo.", "info");
  }

  // ---------- Desktop Sidebar Collapse ----------
  // Up to this width the menu is a drawer (same number as the CSS) and "collapsed" means nothing: the narrow
  // state used to win over "open" there, so the dimmed backdrop came up without any menu.
  const drawerMode = window.matchMedia("(max-width: 1024px)");

  function showSidebarCollapsed(collapsed) {
    document.documentElement.classList.remove("sidebar-collapsed-init");
    document.getElementById("adminLayout")?.classList.toggle("sidebar-collapsed", Boolean(collapsed) && !drawerMode.matches);
  }

  function savedSidebarCollapsed() {
    try {
      return localStorage.getItem(SIDEBAR_COLLAPSE_KEY) === "1";
    } catch (_) {
      return false;
    }
  }

  function setSidebarCollapsed(collapsed) {
    showSidebarCollapsed(collapsed);
    try {
      localStorage.setItem(SIDEBAR_COLLAPSE_KEY, collapsed ? "1" : "0");
    } catch (_) {}
  }

  function toggleSidebarCollapsed() {
    const layout = document.getElementById("adminLayout");
    if (!layout) return;
    setSidebarCollapsed(!layout.classList.contains("sidebar-collapsed"));
  }

  // ---------- Command Palette (Ctrl + K) ----------
  function getCommandItems() {
    return [
      { label: "Bảng Điều Khiển Tổng Quan", tag: "Trang", icon: "fa-solid fa-chart-pie", href: "/admin" },
      { label: "Tất Cả Đơn Hàng", tag: "Vận hành", icon: "fa-solid fa-list-check text-cyan", href: "/admin/orders" },
      { label: "Dòng Tiền & Đối Soát Ngân Hàng", tag: "Tài chính", icon: "fa-solid fa-money-bill-transfer text-emerald", href: "/admin/cashflow" },
      { label: "Đơn & Cấu Hình Chung Sức Liên Quân", tag: "Dịch vụ", icon: "fa-solid fa-gamepad text-gold", href: "/admin/chungsuc" },
      { label: "Đơn & Cấu Hình Tăng Hot (FollowHot)", tag: "Dịch vụ", icon: "fa-solid fa-fire text-warning", href: "/admin/hotlike" },
      { label: "Đơn & Cấu Hình Locket Gold iOS", tag: "Dịch vụ", icon: "fa-solid fa-heart text-pink", href: "/admin/locket" },
      { label: "Đơn & Danh Mục Mạng Xã Hội (TangTim)", tag: "Dịch vụ", icon: "fa-solid fa-rocket text-cyan", href: "/admin/mxh" },
      { label: "Đơn & Kho Chợ Dịch Vụ Premium", tag: "Dịch vụ", icon: "fa-solid fa-crown text-gold", href: "/admin/premium" },
      { label: "Kho Tài Khoản 24/7 (Stock Vault)", tag: "Kho số", icon: "fa-solid fa-boxes-stacked text-emerald", href: "/admin/stock-vault" },
      { label: "Quản Lý Đơn Quà Tặng Ẩn Danh", tag: "Đơn quà", icon: "fa-solid fa-gift text-pink", href: "/admin/gifts" },
      { label: "Quản Lý Mã Quà Tặng (GiftCode SLL)", tag: "Khuyến mãi", icon: "fa-solid fa-gifts text-pink", href: "/admin/giftcodes" },
      { label: "Hồ Sơ Khách Hàng Thân Thiết (CRM / VIP)", tag: "CRM", icon: "fa-solid fa-users-viewfinder text-cyan", href: "/admin/customers" },
      { label: "Hộp Thư Hỗ Trợ Hợp Nhất (Web + Telegram)", tag: "Hỗ trợ", icon: "fa-solid fa-inbox text-gold", href: "/admin/inbox" },
      { label: "Quản Lý Mã Hoàn Tiền (Refund Vouchers)", tag: "Tài chính", icon: "fa-solid fa-ticket text-emerald", href: "/admin/vouchers" },
      { label: "SEO & Bài Viết (GSC, IndexNow, Viết Bài SEO)", tag: "Marketing", icon: "fa-solid fa-magnifying-glass-chart text-cyan", href: "/admin/seo" },
      { label: "Bố Cục Trang Chủ & Popup (Bật/tắt dịch vụ)", tag: "Marketing", icon: "fa-solid fa-table-columns text-blue", href: "/admin/homepage" },
      { label: "Combo Ưu Đãi", tag: "Marketing", icon: "fa-solid fa-layer-group text-gold", href: "/admin/bundles" },
      { label: "Phát Tin Telegram & Cấu Hình Bot / Webhook", tag: "Marketing", icon: "fa-solid fa-bullhorn text-cyan", href: "/admin/telegram-broadcast" },
      { label: "Đánh Giá Có Ảnh", tag: "Khách hàng", icon: "fa-solid fa-star text-gold", href: "/admin/reviews" },
      { label: "Tường Lửa & Blacklist UID / IP / SĐT", tag: "An toàn", icon: "fa-solid fa-shield-halved text-danger", href: "/admin/firewall" },
      { label: "Sức Khỏe Database", tag: "Hệ thống", icon: "fa-solid fa-database text-emerald", href: "/admin/db-health" },
      { label: "Cài Đặt Cốt Lõi (Ngân hàng, Ví Web Mẹ, VIP, Mật khẩu)", tag: "Hệ thống", icon: "fa-solid fa-gears", href: "/admin/settings" },
      { label: "Đơn Đang Chờ — Tất Cả Dịch Vụ", tag: "Vận hành", icon: "fa-regular fa-clock text-warning", href: "/admin#dashPendingQueue" },
      { label: "Phân Tích & Tối Ưu (Biểu đồ, Ma trận, Cố vấn giá)", tag: "Vận hành", icon: "fa-solid fa-chart-line text-cyan", href: "/admin#tab-analysis" },
      { label: "Quét Giao Dịch Ngân Hàng Ngay", tag: "Thao tác", icon: "fa-solid fa-building-columns text-emerald", run: () => triggerBankScan() },
      { label: "Đồng Bộ Tất Cả Đơn MXH Từ Web Mẹ", tag: "Thao tác", icon: "fa-solid fa-arrows-rotate text-cyan", run: () => syncAllMxhOrders() },
      { label: "Xuất Bảng Đang Lọc Ra CSV", tag: "Báo cáo", icon: "fa-solid fa-table text-blue", run: () => exportTableToCsv(".admin-table", `dth_${getActiveAdminPage() || "data"}_${Date.now()}.csv`) },
      { label: "Xuất Toàn Bộ Đơn Hàng Ra File CSV", tag: "Báo cáo", icon: "fa-solid fa-file-csv text-emerald", run: () => downloadAdminFile("/api/admin/export-csv", "dth_orders.csv") },
      { label: "Bật / Tắt Chuông Báo Đơn Mới", tag: "Tiện ích", icon: "fa-solid fa-bell text-gold", run: () => toggleAlertSound() },
      { label: "Thu Gọn / Mở Rộng Thanh Menu", tag: "Giao diện", icon: "fa-solid fa-bars-staggered", run: () => toggleSidebarCollapsed() },
      {
        label: "Chuyển Đổi Giao Diện Sáng / Tối",
        tag: "Giao diện",
        icon: "fa-solid fa-circle-half-stroke",
        run: () => window.DTHTheme && window.DTHTheme.toggleTheme(),
      },
      { label: "Mở Trang Khách Hàng (Tab mới)", tag: "Liên kết", icon: "fa-solid fa-arrow-up-right-from-square", external: "/" },
    ];
  }

  function initCommandPalette() {
    const modal = document.getElementById("adminCmdPalette");
    const input = document.getElementById("cmdPaletteInput");
    const listEl = document.getElementById("cmdPaletteList");
    const trigger = document.getElementById("btnOpenCmdPalette");
    if (!modal || !input || !listEl) return;

    let filteredItems = [];

    const executeItem = (item) => {
      if (!item) return;
      closeModal(modal);
      if (typeof item.run === "function") {
        item.run();
      } else if (item.external) {
        window.open(item.external, "_blank", "noopener");
      } else if (item.href) {
        window.location.href = item.href;
      }
    };

    const renderItems = () => {
      const q = input.value.trim().toLowerCase();
      filteredItems = getCommandItems().filter(
        (it) => !q || `${it.label} ${it.tag}`.toLowerCase().includes(q)
      );
      if (gCmdSelectedIndex >= filteredItems.length) gCmdSelectedIndex = 0;

      if (filteredItems.length === 0) {
        listEl.innerHTML = '<div class="text-center text-muted" style="padding:20px;">Không tìm thấy lệnh phù hợp.</div>';
        return;
      }

      listEl.innerHTML = filteredItems
        .map(
          (it, idx) => `
          <button type="button" class="cmd-item ${idx === gCmdSelectedIndex ? "is-selected" : ""}" data-cmd-idx="${idx}">
            <span class="cmd-item-left">
              <i class="${it.icon}"></i>
              <span>${escapeHtml(it.label)}</span>
            </span>
            <span class="cmd-item-tag">${escapeHtml(it.tag)}</span>
          </button>
        `
        )
        .join("");
    };

    const openPalette = () => {
      input.value = "";
      gCmdSelectedIndex = 0;
      renderItems();
      openModal(modal);
      setTimeout(() => input.focus(), 30);
    };

    trigger?.addEventListener("click", openPalette);
    input.addEventListener("input", () => {
      gCmdSelectedIndex = 0;
      renderItems();
    });

    input.addEventListener("keydown", (e) => {
      if (e.key === "ArrowDown") {
        e.preventDefault();
        if (filteredItems.length) {
          gCmdSelectedIndex = (gCmdSelectedIndex + 1) % filteredItems.length;
          renderItems();
        }
      } else if (e.key === "ArrowUp") {
        e.preventDefault();
        if (filteredItems.length) {
          gCmdSelectedIndex = (gCmdSelectedIndex - 1 + filteredItems.length) % filteredItems.length;
          renderItems();
        }
      } else if (e.key === "Enter") {
        e.preventDefault();
        executeItem(filteredItems[gCmdSelectedIndex]);
      }
    });

    listEl.addEventListener("click", (e) => {
      const btn = e.target.closest("[data-cmd-idx]");
      if (!btn) return;
      executeItem(filteredItems[Number(btn.dataset.cmdIdx)]);
    });

    document.addEventListener("keydown", (e) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        if (modal.classList.contains("active")) closeModal(modal);
        else openPalette();
        return;
      }

      const inInput = ["INPUT", "TEXTAREA", "SELECT"].includes(document.activeElement?.tagName || "");
      if (inInput || e.ctrlKey || e.metaKey || e.altKey) return;

      if (e.key === "/") {
        const searchInp = document.querySelector(
          ".orders-filter-bar input[type='text'], #unmatchedSearchInput"
        );
        if (searchInp && searchInp.offsetParent !== null) {
          e.preventDefault();
          searchInp.focus();
          searchInp.select();
        }
      } else if (e.key.toLowerCase() === "r") {
        const reloadBtn = document.getElementById("btnReloadPage");
        if (reloadBtn) {
          e.preventDefault();
          reloadBtn.click();
        }
      } else if (e.key === "[") {
        if (!drawerMode.matches) {
          e.preventDefault();
          toggleSidebarCollapsed();
        }
      }
    });
  }

  function initSidebarDrawer() {
    const sidebar = document.getElementById("adminSidebar");
    const backdrop = document.getElementById("sidebarBackdrop");
    const btnToggle = document.getElementById("btnSidebarToggle");
    const btnBottomMenu = document.getElementById("btnBottomNavMenu");
    const btnClose = document.getElementById("btnSidebarClose");
    const btnDesktopCollapse = document.getElementById("btnDesktopCollapse");

    showSidebarCollapsed(savedSidebarCollapsed());

    btnDesktopCollapse?.addEventListener("click", toggleSidebarCollapsed);

    const openDrawer = () => {
      if (sidebar) sidebar.classList.add("open", "mobile-open", "active");
      if (backdrop) {
        backdrop.classList.add("open", "active", "show");
        backdrop.style.display = "block";
      }
      document.body.style.overflow = "hidden";
    };

    const closeDrawer = () => {
      if (sidebar) sidebar.classList.remove("open", "mobile-open", "active", "sidebar-open");
      if (backdrop) {
        backdrop.classList.remove("open", "active", "show");
        backdrop.style.display = "";
      }
      document.body.classList.remove("sidebar-open");
      document.documentElement.classList.remove("sidebar-open");
      document.getElementById("adminLayout")?.classList.remove("sidebar-open");
      document.body.style.overflow = "";
    };

    btnToggle?.addEventListener("click", openDrawer);
    btnBottomMenu?.addEventListener("click", openDrawer);
    btnClose?.addEventListener("click", closeDrawer);
    backdrop?.addEventListener("click", closeDrawer);

    // Turning an iPad switches between the drawer and the fixed menu.
    drawerMode.addEventListener("change", () => {
      closeDrawer();
      showSidebarCollapsed(savedSidebarCollapsed());
    });

    sidebar?.querySelectorAll("a.sidebar-tab, button.sidebar-tab").forEach((item) => {
      item.addEventListener("click", () => {
        if (drawerMode.matches) closeDrawer();
      });
    });

    document.addEventListener("keydown", (e) => {
      if (e.key !== "Escape") return;
      closeDrawer();
      document
        .querySelectorAll(".modal-backdrop.active, .modal-backdrop.show")
        .forEach((m) => closeModal(m));
    });
  }

  async function performAdminLogout(btn) {
    if (btn) btn.disabled = true;
    gRedirecting = true;
    try {
      await adminFetch("/api/admin/logout", { method: "POST" });
      clearAdminToken();
      window.location.replace("/admin/login?logged_out=1");
    } catch (err) {
      if (err && err.status === 401) {
        // Server already considers this credential invalid.
        clearAdminToken();
        window.location.replace("/admin/login?logged_out=1");
        return;
      }
      gRedirecting = false;
      if (btn) btn.disabled = false;
      showToast(err.message || "Chưa thể đăng xuất. Vui lòng thử lại.", "error");
    }
  }

  async function performAdminLogoutAll(btn) {
    if (!window.confirm("Đăng xuất mọi phiên quản trị trên tất cả thiết bị, gồm cả phiên này?")) return;
    btn.disabled = true;
    try {
      await adminFetch("/api/admin/logout-all", { method: "POST" });
      gRedirecting = true;
      clearAdminToken();
      window.location.replace("/admin/login?logged_out=1");
    } catch (err) {
      btn.disabled = false;
      if (!err.isAuthRedirect) showToast(err.message || "Chưa thể đăng xuất mọi phiên. Vui lòng thử lại.", "error");
    }
  }

  function initGlobalButtons() {
    const logoutAllBtn = document.getElementById("btnAdminLogoutAll");
    if (logoutAllBtn && logoutAllBtn.dataset.bound !== "1") {
      logoutAllBtn.dataset.bound = "1";
      logoutAllBtn.addEventListener("click", () => performAdminLogoutAll(logoutAllBtn));
    }
    const logoutBtns = [
      document.getElementById("btnAdminLogout"),
      ...Array.from(document.querySelectorAll(".js-admin-logout")),
    ].filter(Boolean);

    logoutBtns.forEach((btn) => {
      if (btn.dataset.bound === "1") return;
      btn.dataset.bound = "1";
      btn.addEventListener("click", () => performAdminLogout(btn));
    });

    ["btnQuickScanBank", "btnTopScanBank", "btnDashQuickScanBank"].forEach((id) => {
      const btn = document.getElementById(id);
      if (btn && btn.dataset.bound !== "1") {
        btn.dataset.bound = "1";
        btn.addEventListener("click", () => triggerBankScan(btn));
      }
    });

    const btnSyncMxhAll = document.getElementById("btnDashSyncAllMxh");
    if (btnSyncMxhAll && btnSyncMxhAll.dataset.bound !== "1") {
      btnSyncMxhAll.dataset.bound = "1";
      btnSyncMxhAll.addEventListener("click", () => syncAllMxhOrders(btnSyncMxhAll));
    }

    const btnReload = document.getElementById("btnReloadPage");
    if (btnReload && btnReload.dataset.bound !== "1") {
      btnReload.dataset.bound = "1";
      btnReload.addEventListener("click", async () => {
        refreshSidebarCounts({ force: true });
        if (typeof gReloadHandler === "function") {
          const icon = btnReload.querySelector("i");
          icon?.classList.add("fa-spin");
          try {
            await gReloadHandler();
            showToast("Đã làm mới dữ liệu!", "success");
          } finally {
            setTimeout(() => icon?.classList.remove("fa-spin"), 300);
          }
        } else {
          window.location.href = window.location.pathname + window.location.search;
        }
      });
    }

    const btnAlert = document.getElementById("btnAlertSoundToggle");
    if (btnAlert && btnAlert.dataset.bound !== "1") {
      btnAlert.dataset.bound = "1";
      syncAlertSoundUI(isAlertSoundEnabled());
      btnAlert.addEventListener("click", toggleAlertSound);
    }

    const btnAuto = document.getElementById("btnAutoRefreshToggle");
    if (btnAuto && btnAuto.dataset.bound !== "1") {
      btnAuto.dataset.bound = "1";
      // Mặc định luôn TẮT Auto mỗi khi tải lại trang / mở phiên mới (không tự khôi phục từ localStorage)
      bindHumanActivityTracker();
      setAutoRefresh(false, false);
      btnAuto.addEventListener("click", () => {
        const isCurrentlyOn = Boolean(gAutoRefreshTimer);
        setAutoRefresh(!isCurrentlyOn, true);
      });
    }

    const btnCopyLog = document.getElementById("btnCopyAdminLog");
    if (btnCopyLog && btnCopyLog.dataset.bound !== "1") {
      btnCopyLog.dataset.bound = "1";
      btnCopyLog.addEventListener("click", () => {
        const text = document.getElementById("adminLogModalContent")?.textContent || "";
        copyText(text, "Đã sao chép toàn bộ nội dung Log!");
      });
    }

    document.getElementById("btnBulkClear")?.addEventListener("click", () => clearBulkSelection());
  }

  function closeAllRowActionMenus(exceptPanel = null) {
    document.querySelectorAll(".admin-row-menu-panel:not([hidden])").forEach((panel) => {
      if (exceptPanel && panel === exceptPanel) return;
      panel.hidden = true;
      const wrap = panel.closest(".admin-row-menu-wrap");
      const trig = wrap ? wrap.querySelector("[data-action-menu-trigger]") : null;
      if (trig) trig.setAttribute("aria-expanded", "false");
    });
  }

  function openRowActionMenu(triggerEl) {
    if (!triggerEl) return;
    const wrap = triggerEl.closest(".admin-row-menu-wrap");
    const panel = wrap ? wrap.querySelector(".admin-row-menu-panel") : null;
    if (!panel) return;

    const wasOpen = !panel.hidden;
    closeAllRowActionMenus();
    if (wasOpen) return;

    panel.style.visibility = "hidden";
    panel.hidden = false;

    const rect = triggerEl.getBoundingClientRect();
    const vw = window.innerWidth || document.documentElement.clientWidth || 1280;
    const vh = window.innerHeight || document.documentElement.clientHeight || 720;
    const panelW = panel.offsetWidth || 190;
    const panelH = panel.offsetHeight || 160;

    let left = rect.right - panelW;
    if (left < 8) left = 8;
    if (left + panelW > vw - 8) left = Math.max(8, vw - panelW - 8);

    let top = rect.bottom + 4;
    if (top + panelH > vh - 8 && rect.top - panelH - 4 >= 8) {
      top = rect.top - panelH - 4;
    }

    panel.style.left = `${Math.round(left)}px`;
    panel.style.top = `${Math.round(top)}px`;
    panel.style.visibility = "";
    triggerEl.setAttribute("aria-expanded", "true");
  }

  function initDelegatedEvents() {
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape") closeAllRowActionMenus();
    });
    window.addEventListener("resize", () => closeAllRowActionMenus(), { passive: true });
    document.addEventListener(
      "scroll",
      (e) => {
        if (e.target && e.target.closest && e.target.closest(".admin-row-menu-panel")) return;
        closeAllRowActionMenus();
      },
      { passive: true, capture: true }
    );

    document.addEventListener("click", (e) => {
      const menuTrigger = e.target.closest?.("[data-action-menu-trigger]");
      if (menuTrigger) {
        e.preventDefault();
        openRowActionMenu(menuTrigger);
        return;
      }

      if (e.target.closest?.(".admin-row-menu-panel")) {
        const clickedMenuBtn = e.target.closest("button, a");
        if (clickedMenuBtn) {
          closeAllRowActionMenus();
        }
      } else {
        closeAllRowActionMenus();
      }
      const clickedCb = e.target.closest?.(".order-select-cb, .order-checkbox");
      if (clickedCb) {
        const allCbs = getRowCheckboxes();
        const currentIdx = allCbs.indexOf(clickedCb);
        if (e.shiftKey && gLastCheckedIndex >= 0 && currentIdx >= 0 && gLastCheckedIndex !== currentIdx) {
          const [start, end] = [Math.min(gLastCheckedIndex, currentIdx), Math.max(gLastCheckedIndex, currentIdx)];
          const targetState = clickedCb.checked;
          for (let i = start; i <= end; i++) {
            const cbItem = allCbs[i];
            cbItem.checked = targetState;
            const cCode = getCheckboxOrderCode(cbItem);
            if (cCode) {
              if (targetState) selectedOrders.add(cCode);
              else selectedOrders.delete(cCode);
            }
            syncRowHighlight(cbItem);
          }
          syncBulkBar();
        }
        gLastCheckedIndex = currentIdx;
        return;
      }

      const closeBtn = e.target.closest("[data-close-modal]");
      if (closeBtn && !closeBtn.hasAttribute("data-action")) {
        e.preventDefault();
        closeModal(closeBtn.getAttribute("data-close-modal"));
        return;
      }

      if (e.target.classList && e.target.classList.contains("modal-backdrop")) {
        closeModal(e.target);
        return;
      }

      const exportBtn = e.target.closest("[data-export-table]");
      if (exportBtn) {
        e.preventDefault();
        exportTableToCsv(
          exportBtn.getAttribute("data-export-table"),
          exportBtn.getAttribute("data-export-filename") || "export.csv"
        );
        return;
      }

      const adminDownloadEl = e.target.closest("[data-admin-download]");
      if (adminDownloadEl) {
        e.preventDefault();
        const dlHref = adminDownloadEl.getAttribute("href") || adminDownloadEl.getAttribute("data-download-url") || "";
        const dlName = adminDownloadEl.getAttribute("data-admin-download") || "download";
        if (dlHref) {
          downloadAdminFile(dlHref, dlName, adminDownloadEl);
        }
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
        const textToCopy = copyBtn.getAttribute("data-copy-text") || "";
        const copyMsg = copyBtn.getAttribute("data-copy-msg") || "Đã sao chép!";
        const copiedLabel = copyBtn.getAttribute("data-copied-label");
        copyText(textToCopy, copyMsg).then((ok) => {
          if (!ok || !copiedLabel || !copyBtn.isConnected) return;
          if (!Object.prototype.hasOwnProperty.call(copyBtn.dataset, "copyOrigHtml")) {
            copyBtn.dataset.copyOrigHtml = copyBtn.innerHTML;
          }
          const prevTimer = COPY_FEEDBACK_TIMERS.get(copyBtn);
          if (prevTimer) clearTimeout(prevTimer);
          copyBtn.classList.add("is-copied");
          copyBtn.innerHTML = `<i class="fa-solid fa-check"></i> ${escapeHtml(copiedLabel)}`;
          const tid = setTimeout(() => {
            COPY_FEEDBACK_TIMERS.delete(copyBtn);
            if (!copyBtn.isConnected) return;
            if (Object.prototype.hasOwnProperty.call(copyBtn.dataset, "copyOrigHtml")) {
              copyBtn.innerHTML = copyBtn.dataset.copyOrigHtml;
              delete copyBtn.dataset.copyOrigHtml;
            }
            copyBtn.classList.remove("is-copied");
          }, 1800);
          COPY_FEEDBACK_TIMERS.set(copyBtn, tid);
        });
        return;
      }

      const approveBtn = e.target.closest('[data-action="approve-order"]');
      if (approveBtn) {
        e.preventDefault();
        const code = approveBtn.getAttribute("data-order-code");
        const modalToClose = approveBtn.getAttribute("data-close-modal");
        if (code && !approveBtn.disabled) {
          approveOrder(code, approveBtn).then((ok) => {
            if (ok && modalToClose) closeModal(modalToClose);
          });
        }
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

      const cancelBtn = e.target.closest('[data-action="cancel-order"]');
      if (cancelBtn) {
        e.preventDefault();
        const code = cancelBtn.getAttribute("data-order-code");
        const modalToClose = cancelBtn.getAttribute("data-close-modal");
        if (code && !cancelBtn.disabled) {
          cancelOrder(code, cancelBtn).then((ok) => {
            if (ok && modalToClose) closeModal(modalToClose);
          });
        }
        return;
      }

      const refundBtn = e.target.closest('[data-action="refund-order"]');
      if (refundBtn) {
        e.preventDefault();
        const code = refundBtn.getAttribute("data-order-code");
        const modalToClose = refundBtn.getAttribute("data-close-modal");
        if (code && !refundBtn.disabled) {
          markOrderRefunded(code, refundBtn).then((ok) => {
            if (ok && modalToClose) closeModal(modalToClose);
          });
        }
        return;
      }

      const approveCartBtn = e.target.closest("[data-approve-cart]");
      if (approveCartBtn) {
        e.preventDefault();
        const cartCode = String(approveCartBtn.getAttribute("data-approve-cart") || "").trim().toUpperCase();
        const modalToClose = approveCartBtn.getAttribute("data-close-modal");
        if (!cartCode || approveCartBtn.disabled) return;
        if (!confirm(`Xác nhận DUYỆT & ĐẨY toàn bộ các món trong giỏ #${cartCode} chỉ bằng 1 yêu cầu?`)) {
          return;
        }
        const origHtml = approveCartBtn.innerHTML;
        approveCartBtn.disabled = true;
        approveCartBtn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Đang duyệt cả giỏ...';
        adminFetch("/api/admin/orders/batch-action", {
          method: "POST",
          body: JSON.stringify({ action: "approve", batch_code: cartCode }),
        })
          .then(async (data) => {
            const okCnt = typeof data.success_count === "number" ? data.success_count : (Array.isArray(data.succeeded) ? data.succeeded.length : 0);
            const failCnt = typeof data.failed_count === "number" ? data.failed_count : (Array.isArray(data.failed) ? data.failed.length : 0);
            showToast(
              data.msg || `Đã duyệt ${okCnt} đơn trong giỏ #${cartCode}${failCnt ? `, lỗi ${failCnt} đơn` : "!"}`,
              failCnt > 0 ? "warning" : "success"
            );
            if (modalToClose) closeModal(modalToClose);
            refreshSidebarCounts({ force: true });
            if (typeof ordersReloadCallback === "function") {
              await ordersReloadCallback();
            } else {
              emitRefresh("bulk-approve-cart", { batch_code: cartCode });
            }
          })
          .catch((err) => {
            if (err && err.isAuthRedirect) return;
            showToast(err?.message || `Không thể duyệt giỏ #${cartCode}`, "error");
          })
          .finally(() => {
            approveCartBtn.disabled = false;
            approveCartBtn.innerHTML = origHtml;
          });
        return;
      }

      const filterCartBtn = e.target.closest("[data-filter-cart]");
      if (filterCartBtn) {
        e.preventDefault();
        const cartCode = String(filterCartBtn.getAttribute("data-filter-cart") || "").trim().toUpperCase();
        const modalToClose = filterCartBtn.getAttribute("data-close-modal");
        if (modalToClose) closeModal(modalToClose);
        if (cartCode) {
          const searchEl =
            document.querySelector(
              "#searchCsInput, #searchHlInput, #searchHotlikeInput, #searchLkInput, #searchMxhInput, #searchOrdersPremium, #searchGiftInput, .orders-filter-bar input[type='text']"
            );
          if (searchEl) {
            searchEl.value = cartCode;
            searchEl.dispatchEvent(new Event("input", { bubbles: true }));
            searchEl.focus();
            showToast(`Đang lọc toàn bộ món trong giỏ #${cartCode}`, "info");
          } else {
            copyText(cartCode, `Đã sao chép mã giỏ #${cartCode}!`);
          }
        }
        return;
      }

      const bulkActionBtn = e.target.closest("[data-bulk-action]");
      if (bulkActionBtn) {
        e.preventDefault();
        const bAct = bulkActionBtn.getAttribute("data-bulk-action");
        if (bAct && !bulkActionBtn.disabled) runBulkOrderAction(bAct);
        return;
      }

      const issueVoucherBtn = e.target.closest('[data-action="issue-order-voucher"]');
      if (issueVoucherBtn) {
        e.preventDefault();
        const oid = String(issueVoucherBtn.getAttribute("data-order-code") || "").trim();
        const amt = Math.max(1000, Math.round(Number(issueVoucherBtn.getAttribute("data-order-amount") || 0)));
        const zalo = String(issueVoucherBtn.getAttribute("data-order-zalo") || "").trim();
        if (!oid || issueVoucherBtn.disabled) return;
        const origHtml = issueVoucherBtn.innerHTML;
        issueVoucherBtn.disabled = true;
        issueVoucherBtn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Đang cấp mã...';
        adminFetch("/api/admin/refund-vouchers", {
          method: "POST",
          body: JSON.stringify({
            amount: amt,
            order_code: oid,
            bound_target: zalo || undefined,
            note: `Hoàn tiền đơn #${oid}`,
          }),
        })
          .then((res) => {
            const vCode = (res.voucher && res.voucher.code) || res.code || "";
            if (vCode) {
              copyText(vCode, `Đã cấp & sao chép mã hoàn tiền ${vCode} (${formatVND(amt)})!`);
            } else {
              showToast(res.msg || "Đã cấp mã hoàn tiền thành công!", "success");
            }
          })
          .catch((err) => {
            if (!err.isAuthRedirect) showToast(err.message || "Không thể cấp mã hoàn tiền.", "error");
          })
          .finally(() => {
            if (issueVoucherBtn && issueVoucherBtn.isConnected) {
              issueVoucherBtn.disabled = false;
              issueVoucherBtn.innerHTML = origHtml;
            }
          });
        return;
      }

      const editBtn = e.target.closest('[data-action="edit-order-target"]');
      if (editBtn) {
        e.preventDefault();
        const code = editBtn.getAttribute("data-order-code");
        const val = editBtn.getAttribute("data-order-target") || "";
        const type = editBtn.getAttribute("data-target-type") || "code";
        if (code) editOrderTarget(code, val, type);
        return;
      }

      if (!e.defaultPrevented && !e.metaKey && !e.ctrlKey && !e.shiftKey && !e.altKey && e.button === 0) {
        const navLink = e.target.closest?.("a[href]");
        if (navLink) {
          const rawHref = navLink.getAttribute("href") || "";
          if (rawHref && !rawHref.startsWith("#") && !rawHref.startsWith("javascript:")) {
            try {
              const parsed = new URL(rawHref, window.location.origin);
              if (
                parsed.origin === window.location.origin &&
                (parsed.pathname.startsWith("/api/admin/") || isInternalAdminPath(parsed.pathname)) &&
                parsed.pathname.startsWith("/api/admin/")
              ) {
                e.preventDefault();
                const fallbackName =
                  navLink.getAttribute("download") ||
                  navLink.getAttribute("data-admin-download") ||
                  inferAdminDownloadFilename(parsed.pathname);
                downloadAdminFile(parsed.pathname + parsed.search, fallbackName, navLink);
                return;
              }
            } catch (_) {}
          }
        }
      }
    });

    document.addEventListener("change", (e) => {
      const target = e.target;
      if (!target) return;

      if (target.id === "selectAllOrders") {
        const checked = Boolean(target.checked);
        getRowCheckboxes().forEach((cb) => {
          cb.checked = checked;
          syncRowHighlight(cb);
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
        syncRowHighlight(cb);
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
    const entries = PAGE_REGISTRY[pageName];
    if (!Array.isArray(entries)) return;
    entries.forEach((entry) => {
      if (!entry || entry.initialized) return;
      entry.initialized = true;
      try {
        entry.initFn();
      } catch (err) {
        console.error(`[AdminCore] Init trang "${pageName}" lỗi:`, err);
      }
    });
  }

  // Một trang có thể đăng ký nhiều module (VD: /admin/firewall dùng cả Tường lửa + Blacklist từ settings.js)
  function registerPage(pageName, initFn) {
    if (!pageName || typeof initFn !== "function") return;
    const names = Array.isArray(pageName) ? pageName : [pageName];
    names.forEach((name) => {
      if (!name) return;
      if (!Array.isArray(PAGE_REGISTRY[name])) PAGE_REGISTRY[name] = [];
      if (PAGE_REGISTRY[name].some((entry) => entry.initFn === initFn)) return;
      PAGE_REGISTRY[name].push({ initFn, initialized: false });
      if (document.readyState !== "loading") {
        runActivePage(name);
      }
    });
  }

  function registerReloadHandler(fn) {
    gReloadHandler = typeof fn === "function" ? fn : null;
  }

  function buildFullGiftUrl(order) {
    if (!order || typeof order !== "object") return "";
    const tok = String(order.gift_token || "").trim();
    const raw = String(order.gift_full_url || order.gift_url || (tok ? `/gift/${tok}` : "")).trim();
    if (!raw || /^(?:javascript|data|vbscript):/i.test(raw)) return "";
    if (/^https?:\/\//i.test(raw)) return raw;
    const origin =
      typeof window !== "undefined" && window.location && window.location.origin
        ? window.location.origin
        : "";
    if (!origin) return raw;
    return `${origin}${raw.startsWith("/") ? "" : "/"}${raw}`;
  }

  function giftClaimBadgeHtml(claimStatus) {
    const cs = String(claimStatus || "WAITING_PAYMENT").trim().toUpperCase();
    if (cs === "CLAIMED") {
      return '<span class="gift-claim-pill gift-claimed"><i class="fa-solid fa-circle-check"></i> Đã mở quà</span>';
    }
    if (cs === "READY" || cs === "WAITING_CLAIM") {
      return '<span class="gift-claim-pill gift-ready"><i class="fa-solid fa-gift"></i> Chờ mở quà</span>';
    }
    return '<span class="gift-claim-pill gift-waiting"><i class="fa-solid fa-clock"></i> Chờ thanh toán</span>';
  }

  function renderGiftMetaHtml(o) {
    if (!o || !o.is_gift) return "";
    const fullGiftUrl = buildFullGiftUrl(o);
    let shortGiftLabel = String(
      o.gift_url || (o.gift_token ? `/gift/${String(o.gift_token).trim()}` : "")
    ).trim();
    if (!shortGiftLabel && fullGiftUrl) {
      shortGiftLabel = fullGiftUrl.replace(/^https?:\/\/[^/]+/i, "") || fullGiftUrl;
    }
    const claimStatus = o.claim_status || o.gift_status;
    const claimedAt = String(o.gift_claimed_at || "").trim();
    const sender = String(o.sender_name || "").trim();
    const wish = String(o.wish_message || "").trim();
    const rawClaimed = String(o.claimed_target || "").trim();
    const claimed = rawClaimed && rawClaimed.toUpperCase() !== "GIFT_PENDING" ? rawClaimed : "";
    const wishShort = wish.length > 42 ? `${wish.slice(0, 42)}…` : wish;
    return `
      <div class="gift-meta-preview">
        <div class="gift-meta-badges">
          <span class="gift-badge"><i class="fa-solid fa-gift"></i> Gift 3D</span>
          ${giftClaimBadgeHtml(claimStatus)}
          ${claimedAt ? `<span class="gift-claimed-time" title="Thời gian mở quà">${escapeHtml(claimedAt)}</span>` : ""}
        </div>
        ${
          fullGiftUrl
            ? `<div class="gift-link-inline">
                 <a href="${escapeHtml(fullGiftUrl)}" target="_blank" rel="noopener noreferrer" class="gift-link-anchor" title="Mở hộp quà: ${escapeHtml(fullGiftUrl)}"><i class="fa-solid fa-up-right-from-square" aria-hidden="true"></i><span>${escapeHtml(shortGiftLabel || fullGiftUrl)}</span></a>
                 <button type="button" class="btn-copy-gift-mini" data-copy-text="${escapeHtml(fullGiftUrl)}" data-copy-msg="Đã sao chép link quà tặng!" data-copied-label="Đã copy!">Copy link quà</button>
               </div>`
            : ""
        }
        ${sender ? `<small class="text-muted">Người gửi: <strong>${escapeHtml(sender)}</strong></small>` : ""}
        ${wishShort ? `<small class="text-muted" title="${escapeHtml(wish)}">Lời chúc: <em>${escapeHtml(wishShort)}</em></small>` : ""}
        ${claimed ? `<small class="text-green">Đích đã nhận: <code>${escapeHtml(claimed)}</code></small>` : ""}
      </div>
    `;
  }

  function bindOrderTypeTabs(containerSelector, onChange) {
    const wrap =
      typeof containerSelector === "string"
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
    const wrap =
      typeof containerSelector === "string"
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

  let gBooted = false;

  function boot() {
    if (gBooted) return;
    gBooted = true;
    hydrateAdminTokenFromUrl();
    initTelegramWebApp();
    initSidebarDrawer();
    initGlobalButtons();
    initCommandPalette();
    initDelegatedEvents();
    hydrateSidebarCountsFromCache();
    const active = getActiveAdminPage();
    if (active && PAGE_REGISTRY[active]) {
      runActivePage(active);
    }
    if (active && active !== "login" && active !== "settings" && active !== "homepage") {
      refreshSidebarCounts();
    }
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", boot);
  } else {
    boot();
  }

  const AdminCore = {
    adminFetch,
    getAdminToken,
    setAdminToken,
    clearAdminToken,
    appendAdminTokenToUrl,
    escapeHtml,
    formatVND,
    formatTimeVN,
    copyText,
    showToast,
    playNotifyBeep,
    isAlertSoundEnabled,
    updateInboxBadgeCount,
    setInboxBadgeCount: updateInboxBadgeCount,
    renderSkeletonRows,
    renderEmptyRow,
    openLogModal,
    openOrderDetailModal,
    exportTableToCsv,
    downloadAdminFile,
    openModal,
    closeModal,
    triggerBankScan,
    syncAllMxhOrders,
    approveOrder,
    deleteOrder,
    pushOrder,
    markOrderComplete,
    cancelOrder,
    markOrderRefunded,
    editOrderTarget,
    isInternalAdminPath,
    statusBadgeHtml,
    orderIdCellHtml,
    orderAmountCellHtml,
    extractCartBatchId,
    diagnosePartnerErrorHtml,
    zaloCellHtml,
    buildFullGiftUrl,
    giftClaimBadgeHtml,
    renderGiftMetaHtml,
    bindOrderTypeTabs,
    updateOrderTypeCounts,
    updateStatusPillCounts,
    shortLogPreview,
    bindStatusFilterSync,
    registerPage,
    registerReloadHandler,
    registerOrdersReloader,
    clearBulkSelection,
    syncBulkBar,
    runBulkOrderAction,
    fetchAdminStatsShared,
    refreshSidebarCounts,
    getSharedStats: fetchAdminStatsShared,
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
  global.openOrderDetailModal = openOrderDetailModal;
  global.openModal = openModal;
  global.closeModal = closeModal;
  global.triggerBankScan = triggerBankScan;
  global.approveOrder = approveOrder;
  global.acceptOrder = approveOrder;
  global.deleteOrder = deleteOrder;
  global.pushOrder = pushOrder;
  global.markComplete = markOrderComplete;
  global.cancelOrder = cancelOrder;
  global.markOrderRefunded = markOrderRefunded;
  global.adminEditTarget = editOrderTarget;
  global.statusBadgeHtml = statusBadgeHtml;
  global.shortLogPreview = shortLogPreview;
  global.runBulkOrderAction = runBulkOrderAction;
})(window);
