/* ==========================================================================
   DTH PORTAL ADMIN — FIREWALL STUDIO & SMART PRICING ADVISOR (Phase 17A)
   Exports:
     - window.DthPricingAdvisor = { loadInto(containerEl, options) }
     - window.DthFirewallQuick  = { quickBlock({ rule_type, value, duration, duration_hours, reason }) }
   ========================================================================== */
(function (global) {
  "use strict";

  function escHtml(value) {
    if (typeof global.escapeHtml === "function") {
      return global.escapeHtml(value);
    }
    return String(value ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function fmtVnd(amount) {
    if (typeof global.formatVND === "function") {
      return global.formatVND(amount);
    }
    const num = Number(amount || 0);
    if (!Number.isFinite(num)) return "0đ";
    return Math.round(num).toLocaleString("vi-VN") + "đ";
  }

  function toast(msg, type) {
    if (typeof global.showToast === "function") {
      global.showToast(msg, type || "info");
    }
  }

  async function apiRequest(url, options) {
    if (typeof global.adminFetch === "function") {
      return global.adminFetch(url, options || {});
    }
    if (["POST", "PUT", "PATCH", "DELETE"].includes(String((options || {}).method || "GET").toUpperCase())) {
      throw new Error("Hãy tải lại trang quản trị để xác thực yêu cầu.");
    }
    const opts = Object.assign({ credentials: "include" }, options || {});
    const headers = new Headers(opts.headers || {});
    if (!headers.has("X-Requested-With")) {
      headers.set("X-Requested-With", "XMLHttpRequest");
    }
    if (typeof opts.body === "string" && !headers.has("Content-Type")) {
      headers.set("Content-Type", "application/json");
    }
    try {
      const tok = (global.sessionStorage && global.sessionStorage.getItem("dth_admin_token")) || "";
      if (tok && !headers.has("X-Admin-Token")) {
        headers.set("X-Admin-Token", tok);
      }
    } catch (_) {}
    opts.headers = headers;
    const res = await fetch(url, opts);
    const data = await res.json().catch(function () {
      return {};
    });
    if (!res.ok) {
      const err = new Error(data.error || data.msg || data.message || ("Lỗi máy chủ (" + res.status + ")"));
      err.status = res.status;
      throw err;
    }
    return data;
  }

  /* ------------------------------------------------------------------------
     1. REUSABLE EXPORT: window.DthFirewallQuick
     ------------------------------------------------------------------------ */
  async function quickBlock(params) {
    const payload = params && typeof params === "object" ? params : {};
    const ruleType = String(payload.rule_type || "").trim().toLowerCase();
    const value = String(payload.value || "").trim();
    const reason = String(payload.reason || "").trim();
    const duration = payload.duration || "24h";

    if (!ruleType || !value) {
      const msg = "Thiếu loại đối tượng hoặc giá trị cần chặn.";
      toast(msg, "error");
      return { ok: false, error: msg };
    }

    const bodyObj = {
      rule_type: ruleType,
      value: value,
      reason: reason,
      duration: duration,
    };
    if (payload.duration_hours !== undefined && payload.duration_hours !== null && payload.duration_hours !== "") {
      bodyObj.duration_hours = payload.duration_hours;
    }

    try {
      const data = await apiRequest("/api/admin/firewall/quick-block", {
        method: "POST",
        body: JSON.stringify(bodyObj),
      });
      toast(data.msg || "Đã thêm vào Tường Lửa chống spam.", "success");
      return { ok: true, rule: data.rule || null, data: data };
    } catch (err) {
      const errMsg = (err && err.message) || "Không thể thêm quy tắc tường lửa.";
      toast(errMsg, "error");
      return { ok: false, error: errMsg };
    }
  }

  /* ------------------------------------------------------------------------
     2. REUSABLE EXPORT: window.DthPricingAdvisor
     ------------------------------------------------------------------------ */
  function ensurePricingAdvisorStyles() {
    if (document.getElementById("dthPricingAdvisorStyles") || document.getElementById("panel-firewall")) {
      return;
    }
    const style = document.createElement("style");
    style.id = "dthPricingAdvisorStyles";
    style.textContent = [
      ".pa-widget-card{background:var(--admin-card);border:1px solid var(--admin-border);border-radius:var(--radius-card);padding:18px;max-width:100%;overflow-x:clip;font-family:var(--font-sans);color:var(--admin-text);}",
      ".pa-header{display:flex;flex-wrap:wrap;align-items:flex-start;justify-content:space-between;gap:12px;margin-bottom:14px;}",
      ".pa-controls{display:flex;flex-wrap:wrap;align-items:center;gap:8px;}",
      ".pa-summary-grid{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:10px;margin-bottom:16px;}",
      ".pa-kpi-box{border:1px solid var(--admin-border);background:var(--admin-surface-elevated);border-radius:var(--radius-control);padding:10px 12px;min-width:0;}",
      ".pa-kpi-label{display:block;font-size:0.75rem;color:var(--admin-muted);margin-bottom:4px;}",
      '.pa-kpi-val{display:block;font-family:var(--font-mono);font-size:1.05rem;font-weight:700;color:var(--admin-text);font-variant-numeric:tabular-nums;font-feature-settings:"tnum" 1,"zero" 0;}',
      '.fw-sub-meta{display:block;font-size:0.76rem;color:var(--admin-muted);margin-top:2px;font-variant-numeric:tabular-nums;font-feature-settings:"tnum" 1,"zero" 0;}',
      ".pa-columns{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px;}",
      ".pa-group-box{border:1px solid var(--admin-border);border-radius:var(--radius-control);padding:14px;background:var(--admin-surface);min-width:0;}",
      ".pa-group-title{display:flex;align-items:center;justify-content:space-between;gap:8px;margin:0 0 12px 0;font-size:0.92rem;font-weight:700;color:var(--admin-text);}",
      ".pa-rec-list{display:flex;flex-direction:column;gap:10px;}",
      ".pa-rec-item{border:1px solid var(--admin-border);background:var(--admin-surface-elevated);border-radius:var(--radius-control);padding:12px;min-width:0;}",
      ".pa-rec-top{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:6px;margin-bottom:6px;}",
      ".pa-rec-name{font-weight:700;font-size:0.88rem;color:var(--admin-text);word-break:break-word;}",
      '.pa-delta-pill{display:inline-flex;align-items:center;gap:4px;padding:2px 8px;border-radius:var(--radius-badge);font-family:var(--font-mono);font-size:0.74rem;font-weight:700;font-variant-numeric:tabular-nums;font-feature-settings:"tnum" 1,"zero" 0;border:1px solid transparent;}',
      ".pa-delta-down{color:var(--status-pending);background:var(--status-pending-bg);border-color:var(--status-pending-border);}",
      ".pa-delta-up{color:var(--status-completed);background:var(--status-completed-bg);border-color:var(--status-completed-border);}",
      '.pa-rec-metrics{display:flex;flex-wrap:wrap;gap:8px 14px;font-size:0.78rem;color:var(--admin-text-secondary);margin-bottom:6px;font-variant-numeric:tabular-nums;font-feature-settings:"tnum" 1,"zero" 0;}',
      ".pa-rec-reason{margin:0;font-size:0.8rem;line-height:1.45;color:var(--admin-muted);}",
      ".pa-empty-box{border:1px dashed var(--admin-border-strong);border-radius:var(--radius-control);padding:18px 14px;text-align:center;color:var(--admin-muted);font-size:0.84rem;background:var(--admin-surface-elevated);}",
      "@media(max-width:960px){.pa-summary-grid{grid-template-columns:repeat(2,minmax(0,1fr));}.pa-columns{grid-template-columns:minmax(0,1fr);}}",
      "@media(max-width:640px){.pa-summary-grid{grid-template-columns:minmax(0,1fr);}.pa-widget-card{padding:14px;}}",
    ].join("");
    document.head.appendChild(style);
  }

  function renderAdvisorRecCard(rec) {
    const isLower = rec.action_type === "lower_hook";
    const pct = Number(rec.suggested_change_pct || 0);
    const pctLabel = (pct > 0 ? "+" : "") + pct + "%";
    const deltaClass = isLower ? "pa-delta-down" : "pa-delta-up";
    const deltaIcon = isLower ? "fa-arrow-trend-down" : "fa-arrow-trend-up";
    const marginStr =
      rec.margin_pct === null || rec.margin_pct === undefined
        ? "Biên lãi: —"
        : "Biên lãi: " + escHtml(rec.margin_pct) + "%";
    const viewsHtml =
      Number(rec.tab_views || 0) > 0
        ? '<span><i class="fa-regular fa-eye"></i> ' + escHtml(rec.tab_views) + " lượt xem</span>"
        : "";
    const priceMoveHtml =
      Number(rec.current_avg_price || 0) > 0 && Number(rec.suggested_price || 0) > 0
        ? "<span>" +
          escHtml(rec.current_avg_price_formatted || fmtVnd(rec.current_avg_price)) +
          ' <i class="fa-solid fa-arrow-right"></i> <strong>' +
          escHtml(rec.suggested_price_formatted || fmtVnd(rec.suggested_price)) +
          "</strong></span>"
        : "";

    return (
      '<article class="pa-rec-item">' +
      '<div class="pa-rec-top">' +
      '<span class="pa-rec-name">' +
      escHtml(rec.package_name || rec.service_label || "Gói dịch vụ") +
      "</span>" +
      '<span class="pa-delta-pill ' +
      deltaClass +
      '"><i class="fa-solid ' +
      deltaIcon +
      '"></i> ' +
      escHtml(pctLabel) +
      "</span>" +
      "</div>" +
      '<div class="pa-rec-metrics">' +
      "<span>Chốt: <strong>" +
      escHtml(rec.paid_orders) +
      "/" +
      escHtml(rec.initiated_orders) +
      "</strong> (" +
      escHtml(rec.conversion_rate) +
      "%)</span>" +
      "<span>" +
      marginStr +
      "</span>" +
      priceMoveHtml +
      viewsHtml +
      (rec.estimated_profit_delta_formatted
        ? '<span class="text-emerald"><strong>' + escHtml(rec.estimated_profit_delta_formatted) + "</strong></span>"
        : "") +
      "</div>" +
      '<p class="pa-rec-reason">' +
      escHtml(rec.reason || rec.action_hint || "") +
      "</p>" +
      "</article>"
    );
  }

  function renderPricingAdvisorInto(containerEl, data, activeDays, onReload) {
    const summary = (data && data.summary_metrics) || {};
    const recs = Array.isArray(data && data.recommendations) ? data.recommendations : [];
    const lowerRecs = recs.filter(function (r) {
      return r.action_type === "lower_hook";
    });
    const raiseRecs = recs.filter(function (r) {
      return r.action_type === "raise_margin";
    });

    const lowerHtml = lowerRecs.length
      ? '<div class="pa-rec-list">' + lowerRecs.map(renderAdvisorRecCard).join("") + "</div>"
      : '<div class="pa-empty-box"><i class="fa-solid fa-circle-check text-emerald"></i> Chưa phát hiện gói nào cần hạ giá mồi trong ' +
        escHtml(activeDays) +
        " ngày qua.</div>";

    const raiseHtml = raiseRecs.length
      ? '<div class="pa-rec-list">' + raiseRecs.map(renderAdvisorRecCard).join("") + "</div>"
      : '<div class="pa-empty-box"><i class="fa-solid fa-scale-balanced text-cyan"></i> Chưa đủ gói chốt mạnh để gợi ý nhích biên lãi trong ' +
        escHtml(activeDays) +
        " ngày qua.</div>";

    containerEl.innerHTML =
      '<div class="pa-widget-card">' +
      '<div class="pa-header">' +
      "<div>" +
      '<h3 style="margin:0 0 4px 0;"><i class="fa-solid fa-chart-line text-cyan"></i> Cố Vấn Tối Ưu Giá Thông Minh (' +
      escHtml(data.window_days || activeDays) +
      " ngày)</h3>" +
      '<p class="card-subtitle" style="margin:0;">Đối chiếu tỷ lệ chốt đơn, biên lãi và lượt xem tab để phân loại gói cần hạ giá mồi hoặc nhích nhẹ biên lãi.</p>' +
      "</div>" +
      '<div class="pa-controls">' +
      '<div class="status-pills-row" role="tablist" aria-label="Khung thời gian phân tích">' +
      [7, 14, 30]
        .map(function (d) {
          return (
            '<button type="button" class="status-pill js-pa-window' +
            (Number(activeDays) === d ? " active" : "") +
            '" data-days="' +
            d +
            '">' +
            d +
            " ngày</button>"
          );
        })
        .join("") +
      "</div>" +
      '<button type="button" class="btn-admin-action btn-sm js-pa-refresh" title="Phân tích lại"><i class="fa-solid fa-rotate"></i> Cập nhật</button>' +
      "</div>" +
      "</div>" +
      '<div class="pa-summary-grid">' +
      '<div class="pa-kpi-box"><span class="pa-kpi-label">Tỷ lệ chốt tổng</span><strong class="pa-kpi-val text-cyan">' +
      escHtml(summary.overall_conversion_rate ?? 0) +
      "%</strong><small class=\"fw-sub-meta\">" +
      escHtml(summary.total_orders_paid ?? 0) +
      " / " +
      escHtml(summary.total_orders_initiated ?? 0) +
      " đơn</small></div>" +
      '<div class="pa-kpi-box"><span class="pa-kpi-label">Biên lãi trung bình</span><strong class="pa-kpi-val text-emerald">' +
      escHtml(summary.overall_margin_pct ?? 0) +
      '%</strong><small class="fw-sub-meta">Lãi gộp: ' +
      escHtml(summary.total_profit_formatted || fmtVnd(summary.total_profit || 0)) +
      "</small></div>" +
      '<div class="pa-kpi-box"><span class="pa-kpi-label">Gói đã phân tích</span><strong class="pa-kpi-val">' +
      escHtml(data.analyzed_packages ?? 0) +
      '</strong><small class="fw-sub-meta">Lượt xem: ' +
      escHtml(summary.total_pageviews ?? 0) +
      "</small></div>" +
      '<div class="pa-kpi-box"><span class="pa-kpi-label">Ước tính tăng lãi</span><strong class="pa-kpi-val text-gold">+' +
      escHtml(summary.estimated_profit_uplift_formatted || fmtVnd(summary.estimated_profit_uplift || 0)) +
      '</strong><small class="fw-sub-meta">Cập nhật: ' +
      escHtml(data.generated_at || "vừa xong") +
      "</small></div>" +
      "</div>" +
      '<div class="pa-columns">' +
      '<div class="pa-group-box">' +
      '<h4 class="pa-group-title"><span><i class="fa-solid fa-arrow-trend-down text-gold"></i> Hạ Giá Mồi Kích Chốt (5%–10%)</span><span class="pa-delta-pill pa-delta-down">' +
      lowerRecs.length +
      " gợi ý</span></h4>" +
      lowerHtml +
      "</div>" +
      '<div class="pa-group-box">' +
      '<h4 class="pa-group-title"><span><i class="fa-solid fa-arrow-trend-up text-emerald"></i> Nhích Giá Tăng Biên Lãi (5%–8%)</span><span class="pa-delta-pill pa-delta-up">' +
      raiseRecs.length +
      " gợi ý</span></h4>" +
      raiseHtml +
      "</div>" +
      "</div>" +
      "</div>";

    containerEl.querySelectorAll(".js-pa-window").forEach(function (btn) {
      btn.addEventListener("click", function () {
        const nextDays = Number(btn.getAttribute("data-days") || 7);
        onReload(nextDays);
      });
    });
    const refreshBtn = containerEl.querySelector(".js-pa-refresh");
    if (refreshBtn) {
      refreshBtn.addEventListener("click", function () {
        onReload(activeDays);
      });
    }
  }

  const gAdvisorInFlight = new Map();

  async function loadPricingAdvisorInto(containerEl, options) {
    const el =
      typeof containerEl === "string"
        ? document.querySelector(containerEl)
        : containerEl;
    if (!el) return null;
    ensurePricingAdvisorStyles();

    const opts = options && typeof options === "object" ? options : {};
    const days = Math.max(1, Math.min(90, Number(opts.days || 7) || 7));
    if (gAdvisorInFlight.has(days)) return gAdvisorInFlight.get(days);

    el.innerHTML =
      '<div class="pa-widget-card"><div class="pa-empty-box"><i class="fa-solid fa-spinner fa-spin"></i> Đang phân tích dữ liệu giá &amp; tỷ lệ chốt (' +
      escHtml(days) +
      " ngày)...</div></div>";

    const req = (async () => {
    try {
      const data = await apiRequest("/api/admin/pricing-advisor?days=" + encodeURIComponent(days));
      renderPricingAdvisorInto(el, data, days, function (nextDays) {
        loadPricingAdvisorInto(el, { days: nextDays });
      });
      return data;
    } catch (err) {
      el.innerHTML =
        '<div class="pa-widget-card"><div class="pa-empty-box text-danger"><i class="fa-solid fa-triangle-exclamation"></i> ' +
        escHtml((err && err.message) || "Không thể tải Cố Vấn Giá.") +
        "</div></div>";
      return null;
    } finally {
      gAdvisorInFlight.delete(days);
    }
    })();
    gAdvisorInFlight.set(days, req);
    return req;
  }

  /* ------------------------------------------------------------------------
     3. /admin/firewall PAGE CONTROLLER
     ------------------------------------------------------------------------ */
  const PLACEHOLDERS = {
    ip: "VD: 113.160.12.34 hoặc 113.160.12.0/24",
    phone: "VD: 0912345678 hoặc +84 912 345 678",
    target: "VD: https://tiktok.com/@user, @locketuser hoặc UID Liên Quân",
  };

  function typeBadgeHtml(ruleType) {
    const rt = String(ruleType || "").toLowerCase();
    if (rt === "ip") {
      return '<span class="fw-type-badge fw-type-ip"><i class="fa-solid fa-network-wired"></i> IP</span>';
    }
    if (rt === "phone") {
      return '<span class="fw-type-badge fw-type-phone"><i class="fa-solid fa-phone-slash"></i> SĐT</span>';
    }
    return '<span class="fw-type-badge fw-type-target"><i class="fa-solid fa-link-slash"></i> Target</span>';
  }

  function statusBadgeHtml(rule) {
    if (!rule.is_active) {
      return '<span class="fw-status-badge fw-status-inactive"><i class="fa-solid fa-pause"></i> Đã tắt</span>';
    }
    if (rule.is_expired) {
      return '<span class="fw-status-badge fw-status-expired"><i class="fa-regular fa-clock"></i> Hết hạn</span>';
    }
    return '<span class="fw-status-badge fw-status-active"><i class="fa-solid fa-shield-halved"></i> Đang chặn</span>';
  }

  function initFirewallPage() {
    const panel = document.getElementById("panel-firewall");
    if (!panel || panel.dataset.fwBound === "1") return;
    panel.dataset.fwBound = "1";

    const state = {
      ruleType: "all",
      status: "all",
      q: "",
      searchTimer: null,
    };

    const form = document.getElementById("firewallCreateForm");
    const typeSelect = document.getElementById("fwRuleType");
    const valueInput = document.getElementById("fwRuleValue");
    const durationInput = document.getElementById("fwRuleDuration");
    const reasonInput = document.getElementById("fwRuleReason");
    const submitBtn = document.getElementById("btnAddFirewallRule");
    const searchInput = document.getElementById("fwSearchInput");
    const reloadBtn = document.getElementById("btnReloadFirewall");
    const tbody = document.getElementById("firewallRulesTableBody");

    function updateCounters(counts) {
      const c = counts || {};
      const byType = c.by_type || {};
      const setTxt = function (id, val) {
        const el = document.getElementById(id);
        if (el) el.textContent = String(val ?? 0);
      };
      setTxt("fwStatActive", c.active || 0);
      setTxt("fwStatPermanent", c.permanent || 0);
      setTxt("fwStatTemp", c.temp_24h || 0);
      setTxt("fwStatTotal", c.total || 0);
      const subEl = document.getElementById("fwStatByType");
      if (subEl) {
        subEl.textContent =
          "IP: " +
          (byType.ip || 0) +
          " • SĐT: " +
          (byType.phone || 0) +
          " • Target: " +
          (byType.target || 0);
      }
    }

    function renderRows(rules) {
      if (!tbody) return;
      if (!Array.isArray(rules) || rules.length === 0) {
        tbody.innerHTML =
          '<tr><td colspan="7" class="fw-empty-cell" data-label="Kết quả" style="text-align:center;padding:28px;color:var(--admin-muted);">' +
          '<i class="fa-solid fa-shield-check text-emerald"></i> Chưa có quy tắc tường lửa nào khớp bộ lọc.' +
          "</td></tr>";
        return;
      }

      tbody.innerHTML = rules
        .map(function (rule) {
          const expiryText = rule.is_permanent
            ? '<span class="text-gold"><i class="fa-solid fa-infinity"></i> Vĩnh viễn</span>'
            : escHtml(rule.expires_at || "—");
          const toggleLabel = rule.is_active ? "Tắt" : "Bật";
          const toggleIcon = rule.is_active ? "fa-power-off text-warning" : "fa-play text-emerald";
          return (
            '<tr data-rule-id="' +
            escHtml(rule.id) +
            '">' +
            '<td class="col-nowrap" data-label="Loại">' +
            typeBadgeHtml(rule.rule_type) +
            "</td>" +
            '<td data-label="Giá trị chặn">' +
            '<span class="fw-value-cell"><code class="font-mono">' +
            escHtml(rule.value) +
            "</code>" +
            '<button type="button" class="fw-copy-btn js-fw-copy" data-copy="' +
            escHtml(rule.value) +
            '" title="Sao chép giá trị" aria-label="Sao chép giá trị"><i class="fa-regular fa-copy"></i></button></span>' +
            "</td>" +
            '<td data-label="Lý do">' +
            escHtml(rule.reason || "—") +
            "</td>" +
            '<td class="col-nowrap" data-label="Thời hạn">' +
            expiryText +
            "</td>" +
            '<td class="col-nowrap" data-label="Trạng thái">' +
            statusBadgeHtml(rule) +
            "</td>" +
            '<td class="col-nowrap tabular-nums" data-label="Ngày tạo">' +
            escHtml(rule.created_at || "—") +
            "</td>" +
            '<td class="col-nowrap" data-label="Thao tác">' +
            '<div class="fw-row-actions">' +
            (rule.source === "legacy_blacklist" ? '<span class="text-muted">Chặn cũ</span>' :
            '<button type="button" class="btn-admin-action btn-sm js-fw-toggle" data-id="' +
            escHtml(rule.id) +
            '"><i class="fa-solid ' +
            toggleIcon +
            '"></i> ' +
            toggleLabel +
            "</button>") +
            '<button type="button" class="btn-admin-danger btn-sm js-fw-delete" data-id="' +
            escHtml(rule.id) +
            '"><i class="fa-solid fa-trash-can"></i> Xóa</button>' +
            "</div>" +
            "</td>" +
            "</tr>"
          );
        })
        .join("");
    }

    async function loadRules() {
      const qs = new URLSearchParams();
      if (state.ruleType && state.ruleType !== "all") qs.set("rule_type", state.ruleType);
      if (state.status && state.status !== "all") qs.set("status", state.status);
      if (state.q) qs.set("q", state.q);
      try {
        const data = await apiRequest("/api/admin/firewall?" + qs.toString());
        updateCounters(data.counts);
        renderRows(data.rules);
      } catch (err) {
        if (tbody) {
          tbody.innerHTML =
            '<tr><td colspan="7" class="fw-empty-cell text-danger" data-label="Lỗi" style="text-align:center;padding:24px;">' +
            '<i class="fa-solid fa-triangle-exclamation"></i> ' +
            escHtml((err && err.message) || "Không thể tải dữ liệu tường lửa.") +
            "</td></tr>";
        }
      }
    }

    if (typeSelect && valueInput) {
      typeSelect.addEventListener("change", function () {
        valueInput.placeholder = PLACEHOLDERS[typeSelect.value] || PLACEHOLDERS.ip;
      });
    }

    document.querySelectorAll("#fwDurationButtons .fw-dur-btn").forEach(function (btn) {
      btn.addEventListener("click", function () {
        document.querySelectorAll("#fwDurationButtons .fw-dur-btn").forEach(function (b) {
          b.classList.remove("active");
        });
        btn.classList.add("active");
        if (durationInput) {
          durationInput.value = btn.getAttribute("data-duration") || "24h";
        }
      });
    });

    panel.querySelectorAll(".fw-preset-chip").forEach(function (chip) {
      chip.addEventListener("click", function () {
        if (reasonInput) {
          reasonInput.value = chip.getAttribute("data-reason") || "";
          reasonInput.focus();
        }
      });
    });

    if (form) {
      form.addEventListener("submit", async function (ev) {
        ev.preventDefault();
        const ruleType = typeSelect ? typeSelect.value : "ip";
        const val = valueInput ? valueInput.value.trim() : "";
        const duration = durationInput ? durationInput.value : "24h";
        const reason = reasonInput ? reasonInput.value.trim() : "";
        if (!val) {
          toast("Vui lòng nhập IP, SĐT Zalo hoặc UID/Link cần chặn.", "warning");
          if (valueInput) valueInput.focus();
          return;
        }
        if (submitBtn) submitBtn.disabled = true;
        try {
          const data = await apiRequest("/api/admin/firewall", {
            method: "POST",
            body: JSON.stringify({
              rule_type: ruleType,
              value: val,
              duration: duration,
              reason: reason,
            }),
          });
          toast(data.msg || "Đã thêm quy tắc chặn thành công.", "success");
          if (valueInput) valueInput.value = "";
          if (reasonInput) reasonInput.value = "";
          await loadRules();
        } catch (err) {
          toast((err && err.message) || "Không thể lưu quy tắc tường lửa.", "error");
        } finally {
          if (submitBtn) submitBtn.disabled = false;
        }
      });
    }

    document.querySelectorAll("#fwTypePills .status-pill").forEach(function (pill) {
      pill.addEventListener("click", function () {
        document.querySelectorAll("#fwTypePills .status-pill").forEach(function (p) {
          p.classList.remove("active");
        });
        pill.classList.add("active");
        state.ruleType = pill.getAttribute("data-rule-type") || "all";
        loadRules();
      });
    });

    document.querySelectorAll("#fwStatusPills .status-pill").forEach(function (pill) {
      pill.addEventListener("click", function () {
        document.querySelectorAll("#fwStatusPills .status-pill").forEach(function (p) {
          p.classList.remove("active");
        });
        pill.classList.add("active");
        state.status = pill.getAttribute("data-status") || "all";
        loadRules();
      });
    });

    if (searchInput) {
      searchInput.addEventListener("input", function () {
        clearTimeout(state.searchTimer);
        state.searchTimer = setTimeout(function () {
          state.q = searchInput.value.trim();
          loadRules();
        }, 220);
      });
    }

    if (reloadBtn) {
      reloadBtn.addEventListener("click", function () {
        loadRules();
      });
    }

    if (tbody) {
      tbody.addEventListener("click", async function (ev) {
        const copyBtn = ev.target.closest(".js-fw-copy");
        if (copyBtn) {
          const txt = copyBtn.getAttribute("data-copy") || "";
          if (typeof global.copyText === "function") {
            global.copyText(txt, "Đã sao chép: " + txt);
          } else if (navigator.clipboard && navigator.clipboard.writeText) {
            navigator.clipboard.writeText(txt).then(function () {
              toast("Đã sao chép: " + txt, "success");
            });
          }
          return;
        }

        const toggleBtn = ev.target.closest(".js-fw-toggle");
        if (toggleBtn) {
          const rid = toggleBtn.getAttribute("data-id");
          if (!rid) return;
          toggleBtn.disabled = true;
          try {
            const data = await apiRequest("/api/admin/firewall/" + encodeURIComponent(rid) + "/toggle", {
              method: "POST",
            });
            toast(data.msg || "Đã cập nhật trạng thái quy tắc.", "success");
            await loadRules();
          } catch (err) {
            toast((err && err.message) || "Lỗi khi bật/tắt quy tắc.", "error");
            toggleBtn.disabled = false;
          }
          return;
        }

        const delBtn = ev.target.closest(".js-fw-delete");
        if (delBtn) {
          const rid = delBtn.getAttribute("data-id");
          if (!rid) return;
          if (!window.confirm("Xác nhận xóa vĩnh viễn quy tắc tường lửa này?")) return;
          delBtn.disabled = true;
          try {
            const endpoint = rid.startsWith("legacy:") ? "/api/admin/blacklist/" + encodeURIComponent(rid.slice(7)) : "/api/admin/firewall/" + encodeURIComponent(rid);
            const data = await apiRequest(endpoint, {
              method: "DELETE",
            });
            toast(data.msg || "Đã xóa quy tắc.", "success");
            await loadRules();
          } catch (err) {
            toast((err && err.message) || "Lỗi khi xóa quy tắc.", "error");
            delBtn.disabled = false;
          }
        }
      });
    }

    if (global.AdminCore && typeof global.AdminCore.registerReloadHandler === "function") {
      global.AdminCore.registerReloadHandler(loadRules);
    }

    loadRules();

    const advisorMount = document.getElementById("firewallPricingAdvisorMount");
    if (advisorMount) {
      loadPricingAdvisorInto(advisorMount, { days: 7 });
    }
  }

  global.DthPricingAdvisor = {
    loadInto: loadPricingAdvisorInto,
  };
  global.DthFirewallQuick = {
    quickBlock: quickBlock,
  };

  if (global.AdminCore && typeof global.AdminCore.registerPage === "function") {
    global.AdminCore.registerPage("firewall", initFirewallPage);
  } else if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", initFirewallPage);
  } else {
    initFirewallPage();
  }
})(window);
