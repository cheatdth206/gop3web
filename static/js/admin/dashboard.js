/* ==========================================================================
   DTH ADMIN - Dashboard Module
   ========================================================================== */
(function () {
  "use strict";

  const C = window.AdminCore;
  if (!C) return;

  let gUnmatchedItems = [];
  let gUnmatchedSearchTimer = null;
  let gUnmatchedFilter = "ALL";
  let gLastStatsPayload = null;
  let gActiveProfitPeriod = "today";
  let gActiveTrafficRange = "30d";
  let gActiveSourceScope = "month";
  let gSelectedTrafficMonth = "";

  function setText(ids, value) {
    const list = Array.isArray(ids) ? ids : [ids];
    for (const id of list) {
      const el = document.getElementById(id);
      if (el) el.textContent = value;
    }
  }

  function setVal(ids, value) {
    const list = Array.isArray(ids) ? ids : [ids];
    for (const id of list) {
      const el = document.getElementById(id);
      if (el) el.value = value;
    }
  }

  function formatMarginBadge(elId, profitVal, revVal, prefixLabel) {
    const el = document.getElementById(elId);
    if (!el) return;
    const rev = Number(revVal || 0);
    const prof = Number(profitVal || 0);
    if (rev <= 0) {
      el.textContent = `${prefixLabel}: 0%`;
      el.classList.remove("is-negative");
      return;
    }
    const pct = (prof / rev) * 100;
    const sign = pct < 0 ? "" : "+";
    el.textContent = `${prefixLabel}: ${sign}${pct.toFixed(1)}%`;
    el.classList.toggle("is-negative", pct < 0);
  }

  function updateBreakdownShare(prefix, revVal, orderCount, totalRevSum) {
    const rev = Math.max(0, Number(revVal || 0));
    const orders = Math.max(0, Number(orderCount || 0));
    const pct = totalRevSum > 0 ? (rev / totalRevSum) * 100 : 0;
    const avg = orders > 0 ? Math.round(rev / orders) : 0;

    const barEl = document.getElementById(`bd${prefix}Bar`);
    if (barEl) barEl.style.width = `${Math.min(100, Math.max(0, pct)).toFixed(1)}%`;

    const shareEl = document.getElementById(`bd${prefix}Share`);
    if (shareEl) shareEl.textContent = `${pct.toFixed(1)}% tỷ trọng`;

    const avgEl = document.getElementById(`bd${prefix}Avg`);
    if (avgEl) avgEl.textContent = `TB: ${C.formatVND(avg)}`;
  }

  function updateSyncTimestamp() {
    const el = document.getElementById("dashLastUpdatedText");
    if (!el) return;
    const now = new Date();
    const hh = String(now.getHours()).padStart(2, "0");
    const mm = String(now.getMinutes()).padStart(2, "0");
    const ss = String(now.getSeconds()).padStart(2, "0");
    el.textContent = `Cập nhật: ${hh}:${mm}:${ss}`;
  }

  function extractSuggestedOrderCode(item) {
    if (!item || typeof item !== "object") return "";
    const direct = String(item.matched_order_id || "").trim().toUpperCase();
    if (direct) return direct;
    const desc = String(item.description || "").toUpperCase();
    const match = desc.match(/\b((?:CART|CS|LK|TT|PR|HL)[A-Z0-9]{4,12})\b/);
    return match ? match[1] : "";
  }

  function renderProfitPeriodView(data, periodKey) {
    if (!data || typeof data !== "object") return;
    const period = ["today", "month", "all_time"].includes(periodKey) ? periodKey : "today";
    gActiveProfitPeriod = period;

    document.querySelectorAll("#dashProfitPeriodTabs [data-profit-period]").forEach((btn) => {
      const active = btn.getAttribute("data-profit-period") === period;
      btn.classList.toggle("active", active);
      btn.setAttribute("aria-selected", active ? "true" : "false");
    });

    const profit = data.profit_summary || {};
    const bucket = profit[period] || profit.today || {};
    const monthP = profit.month || {};

    const cashRev = Number(bucket.cash_revenue ?? bucket.revenue ?? 0);
    const vouchRev = Number(bucket.voucher_revenue ?? 0);
    const grossRev = Number(bucket.gross_revenue ?? (cashRev + vouchRev));
    const costVal = Number(bucket.cost ?? 0);
    const netProfit = Number(bucket.real_net_profit ?? bucket.profit ?? (cashRev - costVal));
    const marginPct = Number.isFinite(Number(bucket.profit_margin_pct))
      ? Number(bucket.profit_margin_pct)
      : (grossRev > 0 ? Number(((netProfit * 100) / grossRev).toFixed(1)) : 0);
    const paidOrders = Number(bucket.paid_orders || 0);
    const vouchOrders = Number(bucket.voucher_orders_count || 0);

    setText(["statCashRev", "statTodayRev", "dashTodayRevenue"], bucket.cash_revenue_formatted || C.formatVND(cashRev));
    setText("statGrossRev", bucket.gross_revenue_formatted || C.formatVND(grossRev));
    setText("statVoucherRev", bucket.voucher_revenue_formatted || C.formatVND(vouchRev));
    setText("statVoucherOrdersBadge", `${vouchOrders.toLocaleString("vi-VN")} đơn áp mã`);

    const profitSign = netProfit > 0 ? "+" : "";
    const profitText = `${profitSign}${C.formatVND(netProfit)}`;
    const profitEl = document.getElementById("statTodayProfit");
    if (profitEl) {
      profitEl.textContent = profitText;
      profitEl.classList.toggle("text-danger", netProfit < 0);
      profitEl.classList.toggle("text-green", netProfit >= 0);
    }
    setText("dashTodayProfit", profitText);
    setText(["statTodayCost", "dashTodayCost"], bucket.cost_formatted || C.formatVND(costVal));
    setText(["statMonthCost", "dashMonthCost"], monthP.cost_formatted || C.formatVND(monthP.cost || 0));
    setText(["statMonthRev", "dashMonthRevenue"], monthP.cash_revenue_formatted || C.formatVND(monthP.cash_revenue ?? monthP.revenue ?? 0));

    const monthProfitVal = Number(monthP.real_net_profit ?? monthP.profit ?? 0);
    const monthEl = document.getElementById("statMonthProfit");
    if (monthEl) monthEl.textContent = `Tháng này: ${monthProfitVal > 0 ? "+" : ""}${C.formatVND(monthProfitVal)}`;

    const avgOrderVal = paidOrders > 0 ? Math.round(grossRev / paidOrders) : 0;
    setText("statAvgOrderBadge", `TB: ${C.formatVND(avgOrderVal)}/đơn`);

    const marginBadge = document.getElementById("statTodayMarginPct");
    if (marginBadge) {
      marginBadge.textContent = `Biên lãi: ${marginPct > 0 ? "+" : ""}${marginPct.toFixed(1)}%`;
      marginBadge.classList.toggle("is-negative", marginPct < 0);
    }
    formatMarginBadge("statMonthMarginPct", monthProfitVal, monthP.gross_revenue ?? monthP.revenue ?? 0, "Lãi tháng");

    // 5-Service Profitability Matrix
    const svcMap = bucket.by_service || {};
    const svcDefs = [
      { key: "chungsuc", prefix: "Cs" },
      { key: "hotlike", prefix: "Hl" },
      { key: "locket", prefix: "Lk" },
      { key: "mxh", prefix: "Mxh" },
      { key: "premium", prefix: "Pr" },
    ];
    svcDefs.forEach(({ key, prefix }) => {
      const s = svcMap[key] || {};
      const sOrders = Number(s.orders || 0);
      const sCash = Number(s.cash_revenue || 0);
      const sCost = Number(s.cost || 0);
      const sGross = Number(s.gross_revenue || sCash);
      const sProfit = Number(s.real_net_profit ?? (sCash - sCost));
      const sMargin = Number.isFinite(Number(s.profit_margin_pct))
        ? Number(s.profit_margin_pct)
        : (sGross > 0 ? Number(((sProfit * 100) / sGross).toFixed(1)) : 0);
      const sAvg = sOrders > 0 ? Math.round(sGross / sOrders) : 0;

      setText(`bd${prefix}Orders`, `${sOrders.toLocaleString("vi-VN")} đơn`);
      setText(`bd${prefix}Rev`, C.formatVND(sCash));
      setText(`bd${prefix}Cost`, C.formatVND(sCost));

      const pEl = document.getElementById(`bd${prefix}Profit`);
      if (pEl) {
        pEl.textContent = `${sProfit > 0 ? "+" : ""}${C.formatVND(sProfit)}`;
        pEl.classList.toggle("text-danger", sProfit < 0);
        pEl.classList.toggle("text-emerald", sProfit >= 0);
      }

      const barEl = document.getElementById(`bd${prefix}Bar`);
      if (barEl) {
        barEl.style.width = `${Math.min(100, Math.max(0, sMargin)).toFixed(1)}%`;
      }
      setText(`bd${prefix}Share`, `Biên lãi: ${sMargin > 0 ? "+" : ""}${sMargin.toFixed(1)}%`);
      setText(`bd${prefix}Avg`, `TB: ${C.formatVND(sAvg)}`);

      const topBadge = document.getElementById(`bd${prefix}TopBadge`);
      if (topBadge) topBadge.hidden = !Boolean(s.is_top_profit);
      const cardEl = document.querySelector(`.breakdown-box[data-profit-service="${key}"]`);
      if (cardEl) cardEl.classList.toggle("is-top-profit", Boolean(s.is_top_profit));
    });
  }

  function renderWalletWatchdogState(data) {
    const mother = data.mother_balance || {};
    const tangtim = data.tangtim_balance || {};
    const alerts = [];

    if (mother.balance !== null && mother.balance !== undefined) {
      setText(["balAutoNhanh", "dashMotherBalance"], `${Number(mother.balance).toLocaleString("vi-VN")} Xu`);
    }
    if (mother.threshold !== undefined) {
      setVal(["dashMotherMinBalance", "motherMinBalanceInput"], mother.threshold);
    }
    if (mother.last_check_time) {
      setText(["dashMotherLastCheck", "balAutoNhanhNote"], `Cập nhật: ${C.formatTimeVN(mother.last_check_time)}`);
    }
    const anLow = Boolean(
      mother.low_balance ||
      (mother.balance !== null && mother.balance !== undefined && mother.threshold !== undefined && Number(mother.balance) < Number(mother.threshold))
    );
    const anPill = document.getElementById("anWalletStatusPill");
    if (anPill) {
      if (mother.balance === null || mother.balance === undefined) {
        anPill.textContent = "Chưa kiểm tra";
        anPill.className = "partner-wallet-status-pill";
      } else if (anLow) {
        anPill.textContent = "⚠️ Dưới ngưỡng";
        anPill.className = "partner-wallet-status-pill is-low";
      } else {
        anPill.textContent = "✅ Ổn định";
        anPill.className = "partner-wallet-status-pill is-ok";
      }
    }
    document.getElementById("walletBoxAutoNhanh")?.classList.toggle("is-low", anLow);
    if (anLow) {
      alerts.push(`AutoNhanh còn ${Number(mother.balance).toLocaleString("vi-VN")} Xu (ngưỡng ${Number(mother.threshold || 0).toLocaleString("vi-VN")} Xu)`);
    }

    if (tangtim.balance !== null && tangtim.balance !== undefined) {
      setText("balTangTim", C.formatVND(tangtim.balance));
    }
    if (tangtim.threshold !== undefined) {
      setVal("dashTangTimMinBalance", tangtim.threshold);
    }
    if (tangtim.last_check_time) {
      setText("balTangTimNote", `Cập nhật: ${C.formatTimeVN(tangtim.last_check_time)}`);
    }
    const ttLow = Boolean(
      tangtim.low_balance ||
      (tangtim.balance !== null && tangtim.balance !== undefined && tangtim.threshold !== undefined && Number(tangtim.balance) < Number(tangtim.threshold))
    );
    const ttPill = document.getElementById("ttWalletStatusPill");
    if (ttPill) {
      if (tangtim.balance === null || tangtim.balance === undefined) {
        ttPill.textContent = "Chưa kiểm tra";
        ttPill.className = "partner-wallet-status-pill";
      } else if (ttLow) {
        ttPill.textContent = "⚠️ Dưới ngưỡng";
        ttPill.className = "partner-wallet-status-pill is-low";
      } else {
        ttPill.textContent = "✅ Ổn định";
        ttPill.className = "partner-wallet-status-pill is-ok";
      }
    }
    document.getElementById("walletBoxTangTim")?.classList.toggle("is-low", ttLow);
    if (ttLow) {
      alerts.push(`TangTim còn ${C.formatVND(tangtim.balance)} (ngưỡng ${C.formatVND(tangtim.threshold || 50000)})`);
    }

    const banner = document.getElementById("dashLowBalanceBanner");
    const bannerText = document.getElementById("dashLowBalanceBannerText");
    if (banner && bannerText) {
      if (alerts.length > 0) {
        banner.hidden = false;
        bannerText.innerHTML = `<strong>⚠️ Cảnh báo cạn vốn Web Mẹ:</strong> ${alerts.map((a) => C.escapeHtml(a)).join(" • ")}. Vui lòng nạp vốn ngay để tránh kẹt đơn!`;
      } else {
        banner.hidden = true;
      }
    }
  }

  function formatTrafficTooltipLine(pt) {
    if (!pt) return "Rê chuột hoặc chạm vào từng cột để xem chi tiết ngày";
    const u = Number(pt.unique || 0).toLocaleString("vi-VN");
    const v = Number(pt.views || 0).toLocaleString("vi-VN");
    const o = Number(pt.paid_orders || 0).toLocaleString("vi-VN");
    const tag = pt.is_today ? " (Hôm nay)" : (pt.is_peak ? " (Cao điểm)" : "");
    return `Ngày ${pt.label}${tag} • ${u} người truy cập • ${v} lượt xem • ${o} đơn thành công`;
  }

  function renderTrafficAnalytics(data) {
    const tr = (data && data.traffic) || {};
    const m = tr.monthly || {};
    const todayInfo = tr.today || {};

    const onlineNow = Number(tr.online_now || 0);
    const monthUnique = Number(m.month_true_unique || 0);
    const rolling30dUnique = Number(m.rolling_30d_unique || 0);
    const todayUnique = Number(todayInfo.unique || 0);
    const monthViews = Number(m.month_views || 0);
    const growthPct = Number(m.prev_month_growth_pct || 0);
    const monthLabel = String(m.month_label || "Tháng hiện tại");

    // 1. Prominent Top Monthly Visitors Hero Card + Online Now
    setText("statOnlineNow", onlineNow.toLocaleString("vi-VN"));
    setText("statMonthUniqueVisitors", monthUnique.toLocaleString("vi-VN"));
    setText("statRolling30dUnique", rolling30dUnique.toLocaleString("vi-VN"));
    setText("statTodayUnique", todayUnique.toLocaleString("vi-VN"));
    setText("statMonthViews", monthViews.toLocaleString("vi-VN"));
    setText("trafficSelectedMonthLabel", monthLabel);

    const growthEl = document.getElementById("statMonthGrowthBadge");
    if (growthEl) {
      const sign = growthPct > 0 ? "+" : "";
      growthEl.textContent = `${sign}${growthPct.toFixed(1)}% so với tháng trước`;
      growthEl.classList.toggle("is-up", growthPct > 0);
      growthEl.classList.toggle("is-down", growthPct < 0);
    }

    // 2. Historical Month Selector (populate cleanly without resetting user's choice)
    const monthSel = document.getElementById("trafficMonthSelect");
    if (monthSel && Array.isArray(m.available_months) && m.available_months.length > 0) {
      const activeYm = String(m.selected_month || gSelectedTrafficMonth || m.available_months[0]);
      const currentOptions = Array.from(monthSel.options).map((o) => o.value).join(",");
      const nextOptions = m.available_months.join(",");
      if (currentOptions !== nextOptions) {
        monthSel.innerHTML = m.available_months
          .map((ym) => {
            const parts = String(ym).split("-");
            const lbl = parts.length === 2 ? `Tháng ${parts[1]}/${parts[0]}` : ym;
            return `<option value="${C.escapeHtml(ym)}">${C.escapeHtml(lbl)}</option>`;
          })
          .join("");
      }
      monthSel.value = activeYm;
    }

    // Sync active range pills
    document.querySelectorAll("#dashTrafficRangeTabs [data-traffic-range]").forEach((btn) => {
      const active = btn.getAttribute("data-traffic-range") === gActiveTrafficRange;
      btn.classList.toggle("active", active);
      btn.setAttribute("aria-selected", active ? "true" : "false");
    });

    // 3. 4 Monthly Deep Sub-Metrics (adapt avg/peak/conversion cleanly to 30d vs month)
    const is30d = gActiveTrafficRange === "30d";
    const avgVal = is30d ? Number(m.avg_daily_30d ?? m.avg_daily_visitors ?? 0) : Number(m.avg_daily_visitors || 0);
    setText("trMetricAvgDaily", `${avgVal.toLocaleString("vi-VN")} khách`);
    setText("trMetricAvgSub", is30d ? "trung bình 30 ngày gần nhất" : `trung bình ngày trong ${monthLabel}`);

    const peakObj = is30d ? (m.peak_day_30d || m.peak_day || {}) : (m.peak_day || {});
    if (peakObj && Number(peakObj.unique || 0) > 0) {
      setText("trMetricPeakDay", `${Number(peakObj.unique).toLocaleString("vi-VN")} khách`);
      setText("trMetricPeakSub", `Ngày ${peakObj.label} • ${Number(peakObj.views || 0).toLocaleString("vi-VN")} lượt xem`);
    } else {
      setText("trMetricPeakDay", "0 khách");
      setText("trMetricPeakSub", "Chưa có dữ liệu đỉnh");
    }

    const retPct = Number(m.returning_visitors_pct || 0);
    const retCount = Number(m.returning_visitors_count || 0);
    setText("trMetricReturningPct", `${retPct.toFixed(1)}%`);
    setText("trMetricReturningSub", `${retCount.toLocaleString("vi-VN")} khách vào từ 2 ngày trở lên`);

    const convRate = is30d
      ? Number(m.rolling_30d_conversion_rate ?? m.month_conversion_rate ?? 0)
      : Number(m.month_conversion_rate || 0);
    const convOrders = is30d ? Number(m.rolling_30d_paid_orders ?? m.month_paid_orders ?? 0) : Number(m.month_paid_orders || 0);
    const convVisitors = is30d ? rolling30dUnique : monthUnique;
    setText("trMetricConversionRate", `${convRate.toFixed(1)}%`);
    setText(
      "trMetricConversionSub",
      `${convOrders.toLocaleString("vi-VN")} đơn đã thanh toán / ${convVisitors.toLocaleString("vi-VN")} khách`
    );

    // 4. Pure CSS Flexbox Bar Chart (30d / Month / 7d)
    const chartEl = document.getElementById("traffic30dChart");
    const tooltipEl = document.getElementById("trafficChartTooltip");
    if (chartEl) {
      let series = [];
      if (gActiveTrafficRange === "month" && Array.isArray(m.selected_month_days)) {
        series = m.selected_month_days;
      } else if (gActiveTrafficRange === "7d" && Array.isArray(m.last_30_days)) {
        series = m.last_30_days.slice(-7);
      } else if (Array.isArray(m.last_30_days)) {
        series = m.last_30_days;
      }

      if (!series.length) {
        chartEl.innerHTML = '<div class="traffic-chart-empty">Chưa có dữ liệu lưu lượng cho khung thời gian này.</div>';
      } else {
        const maxVal = Math.max(1, ...series.map((d) => Number(d.unique || 0)));
        const n = series.length;
        const tickStep = n <= 7 ? 1 : (n <= 15 ? 2 : 5);
        chartEl.classList.toggle("is-compact-7d", n <= 7);

        chartEl.innerHTML = series
          .map((pt, idx) => {
            const u = Number(pt.unique || 0);
            const pctH = u > 0 ? Math.max(6, Math.round((u * 100) / maxVal)) : 2;
            const showTick = idx === 0 || idx === n - 1 || idx % tickStep === 0;
            const cls = [
              "traffic-bar-col",
              pt.is_peak ? "is-peak" : "",
              pt.is_today ? "is-today" : "",
              pt.is_future ? "is-future" : "",
              u === 0 ? "is-zero" : "",
            ]
              .filter(Boolean)
              .join(" ");
            const tip = formatTrafficTooltipLine(pt);
            const directVal = (pt.is_peak || pt.is_today || n <= 7) && u > 0 ? `<span class="traffic-bar-val">${u}</span>` : "";
            return `
              <button type="button" class="${cls}" data-bar-idx="${idx}" data-tip="${C.escapeHtml(tip)}" aria-label="${C.escapeHtml(tip)}" title="${C.escapeHtml(tip)}">
                <span class="traffic-bar-track">
                  ${directVal}
                  <span class="traffic-bar-fill" style="height:${pctH}%;"></span>
                </span>
                <span class="traffic-bar-tick${showTick ? "" : " is-hidden"}">${C.escapeHtml(pt.label || "")}</span>
              </button>
            `;
          })
          .join("");

        const defaultHighlight = series.find((d) => d.is_today) || series.find((d) => d.is_peak) || series[series.length - 1];
        if (tooltipEl) {
          tooltipEl.textContent = formatTrafficTooltipLine(defaultHighlight);
        }
      }
    }

    // 5. Traffic Sources (1 Month vs Today)
    document.querySelectorAll("#dashTrafficSourceTabs [data-source-scope]").forEach((btn) => {
      const active = btn.getAttribute("data-source-scope") === gActiveSourceScope;
      btn.classList.toggle("active", active);
      btn.setAttribute("aria-selected", active ? "true" : "false");
    });

    const srcListEl = document.getElementById("trafficSourcesList");
    if (srcListEl) {
      let srcArr = [];
      if (gActiveSourceScope === "today") {
        srcArr = Array.isArray(m.sources_today) ? m.sources_today : [];
      } else if (gActiveTrafficRange === "month") {
        srcArr = Array.isArray(m.sources_month) ? m.sources_month : [];
      } else {
        srcArr = Array.isArray(m.sources_30d) ? m.sources_30d : [];
      }

      const totalSrc = srcArr.reduce((acc, it) => acc + Number(it.count || 0), 0);
      if (!srcArr.length) {
        srcListEl.innerHTML = '<div class="text-muted" style="font-size:0.82rem;">Chưa có dữ liệu nguồn truy cập.</div>';
      } else {
        srcListEl.innerHTML = srcArr
          .map((item) => {
            const cnt = Number(item.count || 0);
            const pct = Number(item.pct || 0);
            const barW = totalSrc > 0 && cnt > 0 ? Math.max(3, pct) : 0;
            return `
              <div class="traffic-source-row" data-source-key="${C.escapeHtml(item.key || "direct")}">
                <div class="traffic-source-head">
                  <span class="traffic-source-name">
                    <span class="traffic-source-emoji" aria-hidden="true">${C.escapeHtml(item.emoji || "🌐")}</span>
                    ${C.escapeHtml(item.label || item.name || "Trực tiếp")}
                  </span>
                  <span class="traffic-source-meta font-mono">
                    <strong>${cnt.toLocaleString("vi-VN")}</strong>
                    <span class="text-muted">(${pct.toFixed(1)}%)</span>
                  </span>
                </div>
                <div class="traffic-source-track">
                  <div class="traffic-source-fill src-fill-${C.escapeHtml(item.key || "direct")}" style="width:${Math.min(100, barW).toFixed(1)}%;"></div>
                </div>
              </div>
            `;
          })
          .join("");
      }
    }

    // 6. Top Viewed Services & Mobile/Desktop Ratio
    const devObj = gActiveTrafficRange === "month" ? (m.device_split_month || m.device_split_30d || {}) : (m.device_split_30d || {});
    setText(
      "trafficDeviceSplit",
      `📱 ${Number(devObj.mobile_pct || 0).toFixed(0)}% • 💻 ${Number(devObj.desktop_pct || 0).toFixed(0)}%`
    );

    const tabsEl = document.getElementById("trafficTopTabsList");
    if (tabsEl) {
      const topTabs =
        gActiveTrafficRange === "month"
          ? (Array.isArray(m.top_tabs_month) ? m.top_tabs_month : [])
          : (Array.isArray(m.top_tabs_30d) ? m.top_tabs_30d : []);
      if (!topTabs.length) {
        tabsEl.innerHTML = '<div class="text-muted" style="font-size:0.82rem;">Chưa có dữ liệu lượt xem theo dịch vụ trong khung này.</div>';
      } else {
        tabsEl.innerHTML = topTabs
          .slice(0, 6)
          .map((t, idx) => {
            const views = Number(t.views || 0);
            const pct = Number(t.pct || 0);
            return `
              <div class="traffic-tab-row">
                <div class="traffic-source-head">
                  <span class="traffic-tab-name">
                    <span class="traffic-rank-pill">#${idx + 1}</span>
                    ${C.escapeHtml(t.label || t.key || "Dịch vụ")}
                  </span>
                  <span class="traffic-source-meta font-mono">
                    <strong>${views.toLocaleString("vi-VN")}</strong>
                    <span class="text-muted">lượt (${pct.toFixed(1)}%)</span>
                  </span>
                </div>
                <div class="traffic-source-track">
                  <div class="traffic-source-fill src-fill-tab" style="width:${Math.min(100, Math.max(4, pct)).toFixed(1)}%;"></div>
                </div>
              </div>
            `;
          })
          .join("");
      }
    }
  }

  async function loadStats(options = {}) {
    try {
      const reqOpts = { ...options };
      if (gSelectedTrafficMonth) {
        reqOpts.trafficMonth = gSelectedTrafficMonth;
      }
      const data = typeof C.getSharedStats === "function"
        ? await C.getSharedStats(reqOpts)
        : await C.refreshSidebarCounts(reqOpts);
      if (!data || typeof data !== "object") return;
      gLastStatsPayload = data;
      const counts = data.counts || {};
      const statusCounts = data.status_counts || {};

      const totalRevRaw = Number(data.total_revenue || 0);
      const totalOrdersNum = Number(counts.all ?? data.total_orders ?? 0);
      const totalRevFormatted = data.total_revenue_formatted || C.formatVND(totalRevRaw);

      const statTotalRevEl = document.getElementById("statTotalRev");
      if (statTotalRevEl) statTotalRevEl.textContent = `Tổng: ${totalRevFormatted}`;
      setText("dashTotalRevenue", totalRevFormatted);
      setText(["statTotalOrders", "dashTotalOrders"], String(totalOrdersNum));
      setText(["statPendingOrders", "dashPendingOrders"], String(statusCounts.PENDING ?? 0));

      renderTrafficAnalytics(data);
      renderProfitPeriodView(data, gActiveProfitPeriod);
      renderWalletWatchdogState(data);

      // Sidebar & Topbar badges
      setText("badgeCountCs", String(counts.chungsuc || 0));
      setText("badgeCountHl", String(counts.hotlike || 0));
      setText("badgeCountLk", String(counts.locket || 0));
      setText("badgeCountMxh", String(counts.mxh || 0));
      setText("badgeCountPr", String(counts.premium || 0));
      setText("badgeCountGifts", String(counts.gifts ?? counts.gift ?? 0));

      const pendingCount = Number(statusCounts.PENDING ?? 0);
      const topbarPendingBadge = document.getElementById("topbarPendingBadge");
      const topbarPendingCount = document.getElementById("topbarPendingCount");
      if (topbarPendingCount) topbarPendingCount.textContent = String(pendingCount);
      if (topbarPendingBadge) topbarPendingBadge.classList.toggle("has-pending", pendingCount > 0);

      updateSyncTimestamp();
    } catch (err) {
      if (!err.isAuthRedirect) C.showToast(err.message || "Không thể tải thống kê.", "error");
    }
  }

  async function refreshMotherBalance() {
    const btn = document.getElementById("btnRefreshMotherBalance");
    const threshEl =
      document.getElementById("dashMotherMinBalance") ||
      document.getElementById("motherMinBalanceInput");
    const origHtml = btn ? btn.innerHTML : "";
    if (btn) {
      btn.disabled = true;
      btn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Đang kiểm tra...';
    }

    try {
      const thresholdRaw = threshEl ? Number(threshEl.value) : NaN;
      const body = Number.isFinite(thresholdRaw) ? { min_mother_balance: thresholdRaw } : {};
      const data = await C.adminFetch("/api/admin/mother-balance/refresh", {
        method: "POST",
        body: JSON.stringify(body),
      });

      if (data.balance !== null && data.balance !== undefined) {
        setText(["balAutoNhanh", "dashMotherBalance"], `${Number(data.balance).toLocaleString("vi-VN")} Xu`);
      }
      setText(["dashMotherLastCheck", "balAutoNhanhNote"], `Cập nhật: ${C.formatTimeVN(Date.now())}`);
      C.showToast(
        data.low_balance
          ? `Cảnh báo: Số dư Web Mẹ (${Number(data.balance).toLocaleString("vi-VN")} Xu) dưới ngưỡng ${Number(data.threshold || 0).toLocaleString("vi-VN")} Xu!`
          : `Số dư Web Mẹ ổn định: ${Number(data.balance || 0).toLocaleString("vi-VN")} Xu`,
        data.low_balance ? "warning" : "success"
      );
    } catch (err) {
      if (!err.isAuthRedirect) C.showToast(err.message || "Không thể làm mới số dư Web Mẹ.", "error");
    } finally {
      if (btn && btn.isConnected) {
        btn.disabled = false;
        btn.innerHTML = origHtml || '<i class="fa-solid fa-arrows-rotate"></i> Kiểm tra';
      }
    }
  }

  async function checkTangTimQuick() {
    const el = document.getElementById("balTangTim");
    const quickBtn = document.getElementById("btnQuickCheckTangTim");
    const threshEl = document.getElementById("dashTangTimMinBalance");
    if (!el || el.dataset.loading === "1") return;
    el.dataset.loading = "1";
    const prev = el.textContent;
    el.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i>';
    if (quickBtn) quickBtn.disabled = true;
    try {
      const ttThresh = threshEl ? Number(threshEl.value) : NaN;
      const data = await C.adminFetch("/api/admin/mother-balance/refresh", {
        method: "POST",
        body: JSON.stringify({
          partner: "tangtim",
          ...(Number.isFinite(ttThresh) ? { min_tangtim_balance: ttThresh } : {}),
        }),
      });
      const balVnd = data.balance ?? data.balance_vnd;
      el.textContent = balVnd !== null && balVnd !== undefined
        ? C.formatVND(balVnd)
        : (data.balance_formatted || `${data.balance_usd ?? 0}$`);
      setText("balTangTimNote", `Cập nhật: ${C.formatTimeVN(Date.now())}`);
      if (gLastStatsPayload) {
        gLastStatsPayload.tangtim_balance = {
          ...(gLastStatsPayload.tangtim_balance || {}),
          balance: balVnd,
          threshold: data.threshold ?? ttThresh,
          low_balance: Boolean(data.low_balance),
          last_check_time: new Date().toISOString(),
        };
        renderWalletWatchdogState(gLastStatsPayload);
      }
      C.showToast(
        data.low_balance
          ? `Cảnh báo: Số dư TangTim (${el.textContent}) dưới ngưỡng ${C.formatVND(data.threshold || ttThresh || 50000)}!`
          : `Số dư TangTim: ${el.textContent}`,
        data.low_balance ? "warning" : "success"
      );
    } catch (err) {
      el.textContent = prev || "-";
      if (!err.isAuthRedirect) C.showToast(err.message || "Không thể kiểm tra số dư TangTim.", "error");
    } finally {
      delete el.dataset.loading;
      if (quickBtn) quickBtn.disabled = false;
    }
  }

  function getUnmatchedTbody() {
    return document.getElementById("unmatchedTransBody") || document.getElementById("dashUnmatchedBody");
  }

  function updateUnmatchedCounters() {
    let pending = 0;
    let matched = 0;
    gUnmatchedItems.forEach((item) => {
      if (String(item.status || "").toUpperCase() === "MATCHED") matched += 1;
      else pending += 1;
    });

    setText("unmatchedCountAll", String(gUnmatchedItems.length));
    setText("unmatchedCountPending", String(pending));
    setText("unmatchedCountMatched", String(matched));

    const badgeEl = document.getElementById("unmatchedCountBadge");
    if (badgeEl) {
      badgeEl.textContent = pending > 0 ? `${pending} chờ gán` : "Tất cả đã khớp";
      badgeEl.classList.toggle("is-clean", pending === 0);
    }
  }

  function renderUnmatchedRows() {
    const tbody = getUnmatchedTbody();
    if (!tbody) return;

    updateUnmatchedCounters();

    const q = (document.getElementById("unmatchedSearchInput")?.value || "").trim().toLowerCase();
    const filtered = gUnmatchedItems.filter((item) => {
      const isMatched = String(item.status || "").toUpperCase() === "MATCHED";
      if (gUnmatchedFilter === "UNMATCHED" && isMatched) return false;
      if (gUnmatchedFilter === "MATCHED" && !isMatched) return false;

      if (!q) return true;
      const hay = [
        item.trans_id,
        item.amount,
        item.amount_formatted,
        item.description,
        item.matched_order_id,
      ]
        .map((v) => String(v ?? "").toLowerCase())
        .join(" ");
      return hay.includes(q);
    });

    if (filtered.length === 0) {
      C.renderEmptyRow(
        tbody,
        6,
        gUnmatchedItems.length === 0
          ? "Không có giao dịch nào chưa khớp lệnh."
          : "Không có giao dịch nào khớp bộ lọc hiện tại."
      );
      return;
    }

    tbody.innerHTML = filtered
      .map((item) => {
        const isMatched = String(item.status || "").toUpperCase() === "MATCHED";
        const transId = String(item.trans_id || "");
        const amountText = item.amount_formatted || C.formatVND(item.amount || 0);
        const suggestedCode = !isMatched ? extractSuggestedOrderCode(item) : "";

        return `
          <tr data-trans-id="${C.escapeHtml(transId)}">
            <td class="col-nowrap" data-label="Mã GD">
              <button type="button" class="chip-copy-trigger" data-copy-text="${C.escapeHtml(transId)}" data-copy-msg="Đã sao chép mã GD ${C.escapeHtml(transId)}!" title="Sao chép mã giao dịch">
                <span>${C.escapeHtml(transId)}</span>
                <i class="fa-regular fa-copy" style="font-size:0.7rem;opacity:0.7;"></i>
              </button>
            </td>
            <td class="col-nowrap" data-label="Số Tiền"><strong class="text-gold">${C.escapeHtml(amountText)}</strong></td>
            <td data-label="Nội Dung">${C.shortLogPreview(item.description || "-", `Nội dung GD ${transId}`)}</td>
            <td class="col-nowrap" data-label="Thời Gian"><small>${C.escapeHtml(C.formatTimeVN(item.trans_time))}</small></td>
            <td data-label="Mã Đơn Gán">
              ${
                isMatched
                  ? `<span class="admin-status-pill status-completed"><i class="fa-solid fa-circle-check"></i> Đã gán #${C.escapeHtml(item.matched_order_id)}</span>`
                  : `
                    <div style="display:flex;flex-direction:column;gap:5px;min-width:175px;">
                      <input type="text" class="admin-input admin-input-sm match-order-input" id="assign_order_${C.escapeHtml(transId)}" data-trans-id="${C.escapeHtml(transId)}" value="${C.escapeHtml(item.matched_order_id || "")}" placeholder="Nhập mã (VD: CS...)" autocomplete="off">
                      ${
                        suggestedCode && !item.matched_order_id
                          ? `
                            <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;">
                              <button type="button" class="copy-mini-btn" data-action="fill-suggested-order" data-trans-id="${C.escapeHtml(transId)}" data-suggested="${C.escapeHtml(suggestedCode)}" title="Điền mã gợi ý vào ô"><i class="fa-solid fa-wand-magic-sparkles text-blue"></i> Điền #${C.escapeHtml(suggestedCode)}</button>
                              <button type="button" class="copy-mini-btn text-emerald" data-action="quick-match-order" data-trans-id="${C.escapeHtml(transId)}" data-suggested="${C.escapeHtml(suggestedCode)}" title="Điền và gán ngay vào đơn #${C.escapeHtml(suggestedCode)}"><i class="fa-solid fa-bolt"></i> Gán ngay</button>
                            </div>
                          `
                          : ""
                      }
                    </div>
                  `
              }
            </td>
            <td class="col-nowrap" data-label="Thao Tác">
              ${
                isMatched
                  ? '<span class="text-dim">—</span>'
                  : `<button type="button" class="btn-sm btn-accept" data-action="match-transaction" data-trans-id="${C.escapeHtml(transId)}"><i class="fa-solid fa-link"></i> Gán Đơn</button>`
              }
            </td>
          </tr>
        `;
      })
      .join("");
  }

  async function loadUnmatchedTransactions() {
    const tbody = getUnmatchedTbody();
    if (!tbody) return;
    C.renderSkeletonRows(tbody, 6, 3);

    try {
      const data = await C.adminFetch("/api/admin/unmatched-transactions");
      gUnmatchedItems = Array.isArray(data.transactions) ? data.transactions : [];
      renderUnmatchedRows();
    } catch (err) {
      if (!err.isAuthRedirect) {
        C.renderEmptyRow(tbody, 6, err.message || "Không thể tải danh sách giao dịch chưa khớp.");
      }
    }
  }

  async function matchTransaction(transId, triggerBtn, explicitOrderCode) {
    const row = triggerBtn?.closest("tr");
    const input =
      (row && row.querySelector(".match-order-input")) ||
      document.getElementById(`assign_order_${transId}`);
    if (explicitOrderCode && input) {
      input.value = explicitOrderCode;
    }
    const orderId = String(explicitOrderCode || input?.value || "")
      .trim()
      .replace(/^#+/, "")
      .toUpperCase();
    if (!orderId) {
      C.showToast("Vui lòng nhập mã đơn hàng cần gán (CS..., HL..., LK..., TT..., PR...)", "warning");
      input?.focus();
      return;
    }
    if (!confirm(`Xác nhận gán giao dịch ${transId} vào đơn #${orderId} và kích hoạt xử lý tự động?`)) return;

    const btn =
      triggerBtn ||
      row?.querySelector(`[data-action="match-transaction"][data-trans-id="${transId}"]`);
    const origHtml = btn ? btn.innerHTML : "";
    if (btn) {
      btn.disabled = true;
      btn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Đang gán...';
    }

    try {
      const data = await C.adminFetch("/api/admin/match-transaction", {
        method: "POST",
        body: JSON.stringify({ trans_id: transId, order_id: orderId }),
      });
      C.showToast(data.msg || `Đã gán giao dịch ${transId} vào đơn #${orderId}!`, "success");
      await Promise.all([loadUnmatchedTransactions(), loadStats()]);
    } catch (err) {
      if (!err.isAuthRedirect) C.showToast(err.message || "Gán giao dịch thất bại.", "error");
    } finally {
      if (btn && btn.isConnected) {
        btn.disabled = false;
        btn.innerHTML = origHtml;
      }
    }
  }

  async function refreshUnmatchedWithButton(triggerBtn) {
    const btn =
      triggerBtn ||
      document.getElementById("btnRefreshUnmatchedTrans") ||
      document.getElementById("btnRefreshUnmatched");
    const origHtml = btn ? btn.innerHTML : "";
    if (btn) {
      btn.disabled = true;
      btn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Đang tải...';
    }
    try {
      await loadUnmatchedTransactions();
    } finally {
      if (btn && btn.isConnected) {
        btn.disabled = false;
        btn.innerHTML = origHtml;
      }
    }
  }

  function refreshAll(options = {}) {
    return Promise.all([loadStats(options), loadUnmatchedTransactions()]);
  }

  function init() {
    document.getElementById("btnRefreshMotherBalance")?.addEventListener("click", refreshMotherBalance);

    const balTtEl = document.getElementById("balTangTim");
    if (balTtEl) {
      balTtEl.style.cursor = "pointer";
      balTtEl.title = "Bấm để kiểm tra số dư TangTim trực tiếp";
      balTtEl.addEventListener("click", checkTangTimQuick);
    }
    document.getElementById("btnQuickCheckTangTim")?.addEventListener("click", checkTangTimQuick);

    const reloadAllBtn = document.getElementById("btnDashReloadAll");
    if (reloadAllBtn) {
      reloadAllBtn.addEventListener("click", async () => {
        const orig = reloadAllBtn.innerHTML;
        reloadAllBtn.disabled = true;
        reloadAllBtn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Đang tải...';
        try {
          await refreshAll({ force: true });
          C.showToast("Đã cập nhật số liệu tổng quan mới nhất!", "success");
        } finally {
          if (reloadAllBtn.isConnected) {
            reloadAllBtn.disabled = false;
            reloadAllBtn.innerHTML = orig;
          }
        }
      });
    }

    ["btnRefreshUnmatchedTrans", "btnRefreshUnmatched"].forEach((id) => {
      const btn = document.getElementById(id);
      if (btn) btn.addEventListener("click", () => refreshUnmatchedWithButton(btn));
    });

    const periodTabs = document.getElementById("dashProfitPeriodTabs");
    if (periodTabs) {
      periodTabs.addEventListener("click", (e) => {
        const pill = e.target.closest("[data-profit-period]");
        if (!pill) return;
        const pKey = pill.getAttribute("data-profit-period") || "today";
        if (gLastStatsPayload) {
          renderProfitPeriodView(gLastStatsPayload, pKey);
        }
      });
    }

    document.getElementById("btnBannerRecheckBalances")?.addEventListener("click", async () => {
      await Promise.all([refreshMotherBalance(), checkTangTimQuick()]);
    });

    // Traffic Range Switcher (30d / month / 7d)
    const trafficRangeTabs = document.getElementById("dashTrafficRangeTabs");
    if (trafficRangeTabs) {
      trafficRangeTabs.addEventListener("click", (e) => {
        const pill = e.target.closest("[data-traffic-range]");
        if (!pill) return;
        gActiveTrafficRange = pill.getAttribute("data-traffic-range") || "30d";
        if (gLastStatsPayload) renderTrafficAnalytics(gLastStatsPayload);
      });
    }

    // Traffic Source Scope Toggle (1 Month vs Today)
    const trafficSourceTabs = document.getElementById("dashTrafficSourceTabs");
    if (trafficSourceTabs) {
      trafficSourceTabs.addEventListener("click", (e) => {
        const btn = e.target.closest("[data-source-scope]");
        if (!btn) return;
        gActiveSourceScope = btn.getAttribute("data-source-scope") || "month";
        if (gLastStatsPayload) renderTrafficAnalytics(gLastStatsPayload);
      });
    }

    // Historical Traffic Month Dropdown (?traffic_month=YYYY-MM)
    const trafficMonthSelect = document.getElementById("trafficMonthSelect");
    if (trafficMonthSelect) {
      trafficMonthSelect.addEventListener("change", async () => {
        gSelectedTrafficMonth = String(trafficMonthSelect.value || "").trim();
        gActiveTrafficRange = "month";
        await loadStats({ force: true, trafficMonth: gSelectedTrafficMonth });
      });
    }

    // Interactive Hover / Focus / Tap Tooltip for 30-Day Bar Chart
    const trafficChart = document.getElementById("traffic30dChart");
    if (trafficChart) {
      const updateTipFromEvent = (e) => {
        const bar = e.target.closest(".traffic-bar-col");
        if (!bar) return;
        const tip = bar.getAttribute("data-tip");
        const tipEl = document.getElementById("trafficChartTooltip");
        if (tipEl && tip) tipEl.textContent = tip;
        trafficChart.querySelectorAll(".traffic-bar-col.is-active").forEach((el) => {
          if (el !== bar) el.classList.remove("is-active");
        });
        bar.classList.add("is-active");
      };
      trafficChart.addEventListener("mouseover", updateTipFromEvent);
      trafficChart.addEventListener("focusin", updateTipFromEvent);
      trafficChart.addEventListener("click", updateTipFromEvent);
    }

    const pillRow = document.getElementById("unmatchedStatusPills");
    if (pillRow) {
      pillRow.addEventListener("click", (e) => {
        const pill = e.target.closest("[data-unmatched-filter]");
        if (!pill) return;
        gUnmatchedFilter = (pill.getAttribute("data-unmatched-filter") || "ALL").toUpperCase();
        pillRow.querySelectorAll(".status-pill").forEach((el) => {
          el.classList.toggle("active", el === pill);
        });
        renderUnmatchedRows();
      });
    }

    const searchUnmatched = document.getElementById("unmatchedSearchInput");
    if (searchUnmatched) {
      searchUnmatched.addEventListener("input", () => {
        clearTimeout(gUnmatchedSearchTimer);
        gUnmatchedSearchTimer = setTimeout(renderUnmatchedRows, 150);
      });
    }

    const tbody = getUnmatchedTbody();
    if (tbody) {
      tbody.addEventListener("click", (e) => {
        const fillBtn = e.target.closest('[data-action="fill-suggested-order"]');
        if (fillBtn) {
          const tid = fillBtn.getAttribute("data-trans-id");
          const code = fillBtn.getAttribute("data-suggested") || "";
          const inp = document.getElementById(`assign_order_${tid}`);
          if (inp) {
            inp.value = code;
            inp.focus();
          }
          return;
        }

        const quickMatchBtn = e.target.closest('[data-action="quick-match-order"]');
        if (quickMatchBtn && !quickMatchBtn.disabled) {
          const tid = quickMatchBtn.getAttribute("data-trans-id");
          const code = quickMatchBtn.getAttribute("data-suggested") || "";
          if (tid && code) matchTransaction(tid, quickMatchBtn, code);
          return;
        }

        const btn = e.target.closest('[data-action="match-transaction"]');
        if (!btn || btn.disabled) return;
        const tid = btn.getAttribute("data-trans-id");
        if (tid) matchTransaction(tid, btn);
      });

      tbody.addEventListener("keydown", (e) => {
        if (e.key !== "Enter") return;
        const inp = e.target.closest(".match-order-input");
        if (!inp) return;
        e.preventDefault();
        const tid = inp.getAttribute("data-trans-id");
        if (tid) matchTransaction(tid, null);
      });
    }

    window.addEventListener("admin:data-refresh", () => refreshAll({ force: true }));
    C.registerReloadHandler(() => refreshAll({ force: true }));
    refreshAll();
  }

  C.registerPage("dashboard", init);
})();
