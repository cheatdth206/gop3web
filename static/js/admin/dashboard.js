/* ==========================================================================
   DTH ADMIN - Dashboard Module
   ========================================================================== */
(function () {
  "use strict";

  const C = window.AdminCore;
  if (!C) return;

  const UNMATCHED_LIVE_INTERVAL_MS = 45000;
  const UNMATCHED_IDLE_PAUSE_MS = 300000; // 5 phút không tương tác tự tạm nghỉ

  let gUnmatchedItems = [];
  let gUnmatchedSearchTimer = null;
  let gUnmatchedFilter = "UNMATCHED";
  let gUnmatchedLoadedOnce = false;
  let gUnmatchedInFlight = false;
  let gUnmatchedLiveEnabled = true;
  let gUnmatchedIdlePaused = false;
  let gUnmatchedLastActivityTs = Date.now();
  let gUnmatchedPollTimer = null;
  let gUnmatchedTickerTimer = null;
  let gUnmatchedLastScanTs = 0;
  let gUnmatchedLastFetchTs = 0;
  let gBankLogPage = 1;
  let gBankLogPerPage = 100;
  let gBankLogTotalCount = null;
  let gBankLogTotalPages = 1;
  let gBankLogError = "";
  let gUnmatchedScanError = "";
  let gUnmatchedLastScanResult = null;
  let gUnmatchedLastScanState = null;
  let gUnmatchedPromise = null;
  let gUnmatchedCounts = null;
  // Server totals ({UNMATCHED: {count, amount}, …}) and the filters they were computed for.
  let gUnmatchedFiltered = null;
  let gUnmatchedFilterKey = "";
  let gBankLogTotalAmount = 0;
  let gBankLogFilterKey = "";
  let gUnmatchedKnownPendingIds = new Set();
  let gUnmatchedNewlyArrivedIds = new Set();
  let gUnmatchedDrafts = new Map();
  let gUnmatchedExpandedDescs = new Set();
  let gUnmatchedModalReturnFocus = null;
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

  // Number(null) === 0, which turned an unknown margin (null from the API) into a real "0.0%".
  function finiteOrNull(v) {
    if (v === null || v === undefined || v === "") return null;
    const n = Number(v);
    return Number.isFinite(n) ? n : null;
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
    const apiMargin = finiteOrNull(bucket.profit_margin_pct);
    const marginPct = apiMargin !== null
      ? apiMargin
      : (cashRev > 0 ? Number(((netProfit * 100) / cashRev).toFixed(1)) : 0);
    const paidOrders = Number(bucket.paid_orders || 0);
    const vouchOrders = Number(bucket.voucher_orders_count || 0);

    setText(["statCashRev", "statTodayRev", "dashTodayRevenue"], bucket.cash_revenue_formatted || C.formatVND(cashRev));
    setText("statGrossRev", bucket.gross_revenue_formatted || C.formatVND(grossRev));
    setText("statVoucherRev", bucket.voucher_revenue_formatted || C.formatVND(vouchRev));
    setText("statVoucherOrdersBadge", `${vouchOrders.toLocaleString("vi-VN")} đơn áp mã`);

    const profitSign = netProfit > 0 ? "+" : "";
    const unknownCost = Number(bucket.unknown_cost_orders || 0);
    const profitText = unknownCost ? "—" : `${profitSign}${C.formatVND(netProfit)}`;
    const profitEl = document.getElementById("statTodayProfit");
    if (profitEl) {
      profitEl.textContent = profitText;
      profitEl.classList.toggle("text-danger", !unknownCost && netProfit < 0);
      profitEl.classList.toggle("text-green", !unknownCost && netProfit >= 0);
    }
    setText("dashTodayProfit", profitText);
    // Number first: the Maple data bridge reads it with parseInt().
    setText("statUnknownCostOrders", `${unknownCost} đơn chưa có giá vốn`);
    const costNote = unknownCost ? ` (thiếu ${unknownCost.toLocaleString("vi-VN")} đơn)` : "";
    // Cost of refunded orders the partner did not cancel: shown beside the profit, not subtracted from it.
    const lostOrders = Number(bucket.refunded_partner_orders || 0);
    setText("statRefundedPartnerCost", lostOrders > 0 ? `Chưa trừ ${bucket.refunded_partner_cost_formatted} vốn của ${lostOrders} đơn đã hoàn` : "");
    setText(["statTodayCost", "dashTodayCost"], `${bucket.cost_formatted || C.formatVND(costVal)}${costNote}`);
    setText(["statMonthCost", "dashMonthCost"], monthP.cost_formatted || C.formatVND(monthP.cost || 0));
    // Shown right after "Gộp (kỳ)", so it has to be the same measure: cash + voucher.
    const monthGross = Number(monthP.gross_revenue ?? (Number(monthP.cash_revenue ?? monthP.revenue ?? 0) + Number(monthP.voucher_revenue || 0)));
    setText(["statMonthRev", "dashMonthRevenue"], monthP.gross_revenue_formatted || C.formatVND(monthGross));

    const monthProfitVal = Number(monthP.real_net_profit ?? monthP.profit ?? 0);
    const monthUnknownCost = Number(monthP.unknown_cost_orders || 0);
    const monthEl = document.getElementById("statMonthProfit");
    if (monthEl) {
      monthEl.textContent = monthUnknownCost
        ? "Tháng này: — (thiếu giá vốn)"
        : `Tháng này: ${monthProfitVal > 0 ? "+" : ""}${C.formatVND(monthProfitVal)}`;
    }

    const avgOrderVal = paidOrders > 0 ? Math.round(grossRev / paidOrders) : 0;
    setText("statAvgOrderBadge", `TB: ${C.formatVND(avgOrderVal)}/đơn`);
    const avgBadge = document.getElementById("statAvgOrderBadge");
    if (avgBadge) {
      const periodLabel = { today: "Hôm nay", month: "Tháng này", all_time: "Toàn thời gian" }[period] || "Hôm nay";
      avgBadge.title = `Giá trị đơn trung bình (gộp cả voucher) của kỳ đang chọn: ${periodLabel}`;
    }

    const marginBadge = document.getElementById("statTodayMarginPct");
    if (marginBadge) {
      marginBadge.textContent = unknownCost ? "Biên lãi: chưa đủ giá vốn" : `Biên lãi: ${marginPct > 0 ? "+" : ""}${marginPct.toFixed(1)}%`;
      marginBadge.classList.toggle("is-negative", !unknownCost && marginPct < 0);
    }
    formatMarginBadge("statMonthMarginPct", monthProfitVal, monthP.cash_revenue ?? monthP.revenue ?? 0, "Lãi tháng");
    if (monthUnknownCost) {
      const monthMarginEl = document.getElementById("statMonthMarginPct");
      if (monthMarginEl) {
        monthMarginEl.textContent = "Lãi tháng: chưa đủ giá vốn";
        monthMarginEl.classList.remove("is-negative");
      }
    }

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
      const sUnknownCost = Number(s.unknown_cost_orders || 0);
      const sApiMargin = finiteOrNull(s.profit_margin_pct);
      const sMargin = sApiMargin !== null
        ? sApiMargin
        : (sCash > 0 ? Number(((sProfit * 100) / sCash).toFixed(1)) : 0);
      const sAvg = sOrders > 0 ? Math.round(sGross / sOrders) : 0;

      setText(`bd${prefix}Orders`, `${sOrders.toLocaleString("vi-VN")} đơn`);
      setText(`bd${prefix}Rev`, C.formatVND(sCash));
      setText(`bd${prefix}Cost`, `${C.formatVND(sCost)}${sUnknownCost ? ` (thiếu ${sUnknownCost} đơn)` : ""}`);

      const pEl = document.getElementById(`bd${prefix}Profit`);
      if (pEl) {
        pEl.textContent = sUnknownCost ? "— (thiếu vốn)" : `${sProfit > 0 ? "+" : ""}${C.formatVND(sProfit)}`;
        pEl.classList.toggle("text-danger", !sUnknownCost && sProfit < 0);
        pEl.classList.toggle("text-emerald", !sUnknownCost && sProfit >= 0);
      }

      const barEl = document.getElementById(`bd${prefix}Bar`);
      if (barEl) {
        barEl.style.width = `${sUnknownCost ? "0.0" : Math.min(100, Math.max(0, sMargin)).toFixed(1)}%`;
      }
      setText(
        `bd${prefix}Share`,
        sUnknownCost ? "Biên lãi: chưa đủ giá vốn" : `Biên lãi: ${sMargin > 0 ? "+" : ""}${sMargin.toFixed(1)}%`
      );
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

      // Same measure as "Tổng gộp" / "Gộp tháng" beside it (cash + voucher); the cash-only
      // `total_revenue` stays available in the title for whoever needs the bank figure.
      const allTimeP = (data.profit_summary && data.profit_summary.all_time) || {};
      const statTotalRevEl = document.getElementById("statTotalRev");
      if (statTotalRevEl) {
        const allTimeGross = allTimeP.gross_revenue_formatted || (allTimeP.gross_revenue !== undefined ? C.formatVND(allTimeP.gross_revenue) : totalRevFormatted);
        statTotalRevEl.textContent = `Tổng gộp toàn thời gian: ${allTimeGross}`;
        statTotalRevEl.title = `Tiền mặt qua ngân hàng toàn thời gian: ${totalRevFormatted}`;
      }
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

  function getUnmatchedStatusGroup(item) {
    const raw = String((item && (item.status_group || item.status)) || "").trim().toUpperCase();
    if (raw === "MATCHED") return "MATCHED";
    if (raw === "IGNORED") return "IGNORED";
    return "UNMATCHED";
  }

  function parseTimestampMs(raw) {
    if (!raw) return 0;
    if (typeof raw === "number" && Number.isFinite(raw)) {
      return raw < 1e12 ? raw * 1000 : raw;
    }
    const parsed = Date.parse(String(raw));
    return Number.isNaN(parsed) ? 0 : parsed;
  }

  function formatCandidateZaloShort(zalo) {
    const clean = String(zalo || "").trim();
    if (!clean) return "";
    if (clean.length >= 9) return `${clean.slice(0, 4)}...${clean.slice(-3)}`;
    return clean;
  }

  function updateUnmatchedLastScanLabel() {
    const el = document.getElementById("unmatchedLastScanText");
    if (!el) return;
    if (gUnmatchedScanError) {
      el.classList.add("is-error");
      el.textContent = "Quét lỗi — chưa đồng bộ";
      return;
    }
    el.classList.remove("is-error");
    if (!gUnmatchedLastScanTs) {
      el.textContent = "Quét lần cuối: —";
      return;
    }
    const diffSec = Math.max(0, Math.floor((Date.now() - gUnmatchedLastScanTs) / 1000));
    if (diffSec < 60) {
      el.textContent = `Quét lần cuối: ${diffSec}s trước`;
    } else {
      const mins = Math.floor(diffSec / 60);
      const secs = diffSec % 60;
      el.textContent = `Quét lần cuối: ${mins}p ${secs}s trước`;
    }
  }

  function updateBankLogPaginationUi() {
    const bar = document.getElementById("unmatchedBankPaginationBar");
    const summaryEl = document.getElementById("unmatchedBankPageSummary");
    const pageLabelEl = document.getElementById("unmatchedBankPageLabel");
    const prevBtn = document.getElementById("btnBankLogPrevPage");
    const nextBtn = document.getElementById("btnBankLogNextPage");
    if (!bar) return;
    if (gUnmatchedFilter !== "BANK_LOG") {
      bar.hidden = true;
      return;
    }
    const items = Array.isArray(window.__dthBankLogItems) ? window.__dthBankLogItems : [];
    const totalCount = Number.isFinite(Number(gBankLogTotalCount)) ? Number(gBankLogTotalCount) : items.length;
    const totalPages = Math.max(1, Number(gBankLogTotalPages) || 1);
    const curPage = Math.max(1, Math.min(totalPages, Number(gBankLogPage) || 1));
    bar.hidden = false;
    if (summaryEl) {
      if (gBankLogError) {
        summaryEl.textContent = `Lỗi tải lịch sử tiền vào: ${gBankLogError}`;
      } else {
        const startIdx = totalCount > 0 && items.length > 0 ? (curPage - 1) * gBankLogPerPage + 1 : 0;
        const endIdx = totalCount > 0 && items.length > 0 ? startIdx + items.length - 1 : 0;
        summaryEl.textContent = `Hiển thị ${startIdx}–${endIdx} / ${totalCount} giao dịch tiền vào`;
      }
    }
    if (pageLabelEl) {
      pageLabelEl.textContent = `Trang ${curPage} / ${totalPages}`;
    }
    if (prevBtn) prevBtn.disabled = curPage <= 1;
    if (nextBtn) nextBtn.disabled = curPage >= totalPages;
  }

  function renderUnmatchedScanBanner(scanResult, scanState) {
    const banner = document.getElementById("unmatchedScanStatusBanner");
    if (!banner) return;
    const C = window.AdminCore;
    const esc = (val) => (C && typeof C.escapeHtml === "function" ? C.escapeHtml(val) : String(val ?? ""));
    const fmtTime = (val) => (C && typeof C.formatTimeVN === "function" ? C.formatTimeVN(val) : String(val ?? "—"));
    const res = scanResult && typeof scanResult === "object" ? scanResult : null;
    const stObj = scanState && typeof scanState === "object" ? scanState : null;

    const resStatus = String((res && res.status) || "").trim().toLowerCase();
    const stateStatus = String((stObj && stObj.status) || "").trim().toLowerCase();
    const resHasErr = res && (res.ok === false || res.success === false || resStatus === "error" || resStatus === "unconfigured" || resStatus === "disabled");
    const resErr = resHasErr ? String(res.error || res.msg || "Quét Bank API thất bại") : "";
    const stateErr = !resErr && stObj && (stateStatus === "rate_limited" || stateStatus === "error" || stateStatus === "unconfigured" || stateStatus === "disabled")
      ? String(stObj.error || "Quét Bank API gần nhất gặp lỗi")
      : "";
    const errText = resErr || stateErr;

    if (errText) {
      gUnmatchedScanError = errText;
      const httpCode = (res && res.http_code) || (stObj && stObj.http_code);
      const codeBadge = httpCode ? ` [HTTP ${esc(String(httpCode))}]` : "";
      const lastSuccessRaw = (res && res.last_success_scan_at) || (stObj && stObj.last_success_at) || "";
      const lastSuccessMs = parseTimestampMs(lastSuccessRaw);
      const lastSuccessHint = lastSuccessMs
        ? `Quét thành công gần nhất: ${esc(fmtTime(lastSuccessMs))}`
        : "Chưa có lần quét Bank thành công nào";
      banner.className = "status-banner status-banner-compact unmatched-scan-banner is-error";
      banner.innerHTML = `
        <div class="unmatched-scan-banner-main">
          <i class="fa-solid fa-triangle-exclamation" aria-hidden="true"></i>
          <div>
            <strong>Cảnh báo quét Bank API thất bại${codeBadge}:</strong>
            ${esc(errText)}
          </div>
        </div>
        <span class="unmatched-scan-banner-meta">${lastSuccessHint}</span>
      `;
      banner.hidden = false;
      updateUnmatchedLastScanLabel();
      return;
    }

    gUnmatchedScanError = "";
    if (res && resStatus === "success") {
      const fetched = Number(res.fetched_count ?? res.count ?? 0);
      const saved = Number(res.new_saved_count ?? 0);
      const matched = Number(res.matched_count ?? (Array.isArray(res.matched) ? res.matched.length : 0));
      const latestFmt = res.latest_tx_time_formatted || (res.latest_tx_time ? fmtTime(res.latest_tx_time) : "—");
      banner.className = "status-banner status-banner-compact unmatched-scan-banner is-success";
      banner.innerHTML = `
        <div class="unmatched-scan-banner-main">
          <i class="fa-solid fa-circle-check" aria-hidden="true"></i>
          <div>
            <strong>Quét Bank thành công:</strong>
            API trả <strong>${fetched}</strong> GD • lưu mới <strong>${saved}</strong> GD • khớp <strong>${matched}</strong> đơn
          </div>
        </div>
        <span class="unmatched-scan-banner-meta">GD mới nhất: ${esc(String(latestFmt))}</span>
      `;
      banner.hidden = false;
      updateUnmatchedLastScanLabel();
      return;
    }

    if (res && resStatus === "rate_limited") {
      const waitMsg = String(res.msg || res.error || "Bank API đang giới hạn tần suất quét.");
      banner.className = "status-banner status-banner-compact unmatched-scan-banner is-warning";
      banner.innerHTML = `
        <div class="unmatched-scan-banner-main">
          <i class="fa-solid fa-clock" aria-hidden="true"></i>
          <div><strong>Tạm chờ Bank API:</strong> ${esc(waitMsg)}</div>
        </div>
      `;
      banner.hidden = false;
      updateUnmatchedLastScanLabel();
      return;
    }

    banner.hidden = !stObj;
    banner.textContent = stObj
      ? `${stObj.running ? "Đang quét" : "Không quét trên tiến trình này"} · Lần quét cuối: ${stObj.last_success_at ? fmtTime(stObj.last_success_at) : "Chưa có"} · Lỗi cuối: ${stObj.error || "Không có"}`
      : "";
    updateUnmatchedLastScanLabel();
  }

  // Filters of the cashflow page, sent to the server so its totals cover every matching row.
  function readCashflowFilters() {
    const val = (id) => String(document.getElementById(id)?.value || "").trim();
    const params = new URLSearchParams();
    const pairs = { date_from: val("cashflowDateFrom"), date_to: val("cashflowDateTo"), q: val("unmatchedSearchInput") };
    Object.entries(pairs).forEach(([k, v]) => { if (v) params.set(k, v); });
    return params;
  }

  async function fetchBankLogPage(page = gBankLogPage, options = {}) {
    const C = window.AdminCore;
    if (!C) return null;
    const reqPage = Math.max(1, Number(page) || 1);
    gBankLogPage = reqPage;
    const params = readCashflowFilters();
    const filterKey = params.toString();
    params.set("page", String(reqPage));
    params.set("per_page", String(gBankLogPerPage));
    try {
      const logData = await C.adminFetch(
        `/api/admin/bank-transactions?${params.toString()}`,
        { timeoutMs: 12000 }
      );
      if (logData && Array.isArray(logData.transactions)) {
        gBankLogError = "";
        window.__dthBankLogItems = logData.transactions;
        gBankLogTotalCount = Number(logData.total_count ?? logData.transactions.length);
        gBankLogTotalAmount = Number(logData.total_amount ?? 0);
        gBankLogFilterKey = filterKey;
        gBankLogTotalPages = Math.max(1, Number(logData.total_pages ?? 1));
        gBankLogPage = Math.max(1, Number(logData.page ?? reqPage));
        setText("unmatchedCountBankLog", String(gBankLogTotalCount));
        if (!options.skipBanner && (logData.last_bank_scan_state || logData.last_bank_scan_at)) {
          const scanMs = parseTimestampMs(logData.last_bank_scan_at);
          if (scanMs) gUnmatchedLastScanTs = scanMs;
          if (logData.last_bank_scan_state && !gUnmatchedLastScanResult) {
            gUnmatchedLastScanState = logData.last_bank_scan_state;
            renderUnmatchedScanBanner(null, gUnmatchedLastScanState);
          }
        }
        updateBankLogPaginationUi();
        return logData;
      }
      return null;
    } catch (err) {
      if (err && err.isAuthRedirect) throw err;
      gBankLogError = (err && err.message) || "Không tải được lịch sử tiền vào.";
      updateBankLogPaginationUi();
      if (!options.silent) {
        C.showToast(`Lỗi tải lịch sử tiền vào: ${gBankLogError}`, "error");
      }
      return null;
    }
  }

  function syncUnmatchedLiveUI() {
    const btn = document.getElementById("btnToggleUnmatchedLive");
    const label = document.getElementById("unmatchedLiveLabel");
    const isRunning = gUnmatchedLiveEnabled && !gUnmatchedIdlePaused;
    if (btn) {
      btn.classList.toggle("is-active", isRunning);
      btn.classList.toggle("is-paused", !isRunning);
      btn.setAttribute("aria-pressed", gUnmatchedLiveEnabled ? "true" : "false");
    }
    if (label) {
      if (!gUnmatchedLiveEnabled) {
        label.textContent = "Tự động cập nhật: TẮT";
      } else if (gUnmatchedIdlePaused) {
        label.textContent = "Tạm nghỉ (không tương tác)";
      } else {
        label.textContent = "Tự động cập nhật (45s)";
      }
    }
  }

  function updateUnmatchedCounters() {
    let localPending = 0;
    let localMatched = 0;
    let localIgnored = 0;
    gUnmatchedItems.forEach((item) => {
      const grp = getUnmatchedStatusGroup(item);
      if (grp === "MATCHED") localMatched += 1;
      else if (grp === "IGNORED") localIgnored += 1;
      else localPending += 1;
    });

    const total = gUnmatchedCounts && typeof gUnmatchedCounts.total === "number"
      ? gUnmatchedCounts.total
      : gUnmatchedItems.length;
    const pending = gUnmatchedCounts && typeof gUnmatchedCounts.unmatched === "number"
      ? gUnmatchedCounts.unmatched
      : localPending;
    const matched = gUnmatchedCounts && typeof gUnmatchedCounts.matched === "number"
      ? gUnmatchedCounts.matched
      : localMatched;
    const ignored = gUnmatchedCounts && typeof gUnmatchedCounts.ignored === "number"
      ? gUnmatchedCounts.ignored
      : localIgnored;

    setText("unmatchedCountAll", String(total));
    setText("unmatchedCountPending", String(pending));
    setText("unmatchedCountMatched", String(matched));
    setText("unmatchedCountIgnored", String(ignored));
    setText("cashflowStatPending", String(pending));
    setText("cashflowStatMatched", String(matched));
    setText("cashflowStatIgnored", String(ignored));

    const badgeEl = document.getElementById("unmatchedCountBadge");
    if (badgeEl) {
      badgeEl.textContent = pending > 0 ? `${pending} chờ gán` : "Tất cả đã khớp";
      badgeEl.classList.toggle("is-clean", pending === 0);
    }
  }

  function buildCandidateChipsHtml(item, transId) {
    const candidates = Array.isArray(item.candidate_orders) ? item.candidate_orders.slice(0, 3) : [];
    const seenCodes = new Set(candidates.map((c) => String(c.order_id || "").trim().toUpperCase()));
    const regexCode = extractSuggestedOrderCode(item);
    const list = [...candidates];
    if (regexCode && !seenCodes.has(regexCode)) {
      list.unshift({
        order_id: regexCode,
        amount: item.amount || 0,
        exact_amount_match: false,
        from_desc: true,
        is_cart: regexCode.startsWith("CART"),
      });
    }
    if (!list.length) return "";

    const chipsHtml = list
      .slice(0, 3)
      .map((cand) => {
        const oid = String(cand.order_id || "").trim().toUpperCase();
        if (!oid) return "";
        const isExact = Boolean(cand.exact_amount_match);
        const amtLabel = cand.amount ? C.formatVND(cand.amount) : "";
        const zaloShort = formatCandidateZaloShort(cand.zalo);
        const cartSuffix = cand.is_cart && Number(cand.child_count || 0) > 1 ? ` · ${cand.child_count} món` : "";
        const prefix = isExact
          ? `Khớp ${amtLabel}:`
          : (cand.from_desc ? "Từ nội dung:" : `${amtLabel}:`);
        const metaParts = [prefix, `#${oid}`];
        if (zaloShort) metaParts.push(`(${zaloShort})`);
        if (cartSuffix) metaParts.push(cartSuffix.trim());
        const chipLabel = metaParts.join(" ");
        const iconCls = isExact ? "fa-solid fa-bolt" : "fa-solid fa-wand-magic-sparkles";

        return `
          <div class="candidate-chip${isExact ? " is-exact" : ""}">
            <button type="button" class="candidate-chip-fill" data-action="fill-suggested-order" data-trans-id="${C.escapeHtml(transId)}" data-suggested="${C.escapeHtml(oid)}" title="Điền mã #${C.escapeHtml(oid)} vào ô gán">
              <i class="${iconCls}" aria-hidden="true"></i>
              <span>${C.escapeHtml(chipLabel)}</span>
            </button>
            <button type="button" class="candidate-chip-instant" data-action="quick-match-order" data-trans-id="${C.escapeHtml(transId)}" data-suggested="${C.escapeHtml(oid)}" title="Gán ngay 1 chạm vào #${C.escapeHtml(oid)}">
              <i class="fa-solid fa-check" aria-hidden="true"></i> Gán
            </button>
          </div>
        `;
      })
      .filter(Boolean)
      .join("");

    return chipsHtml ? `<div class="candidate-chips-wrap">${chipsHtml}</div>` : "";
  }

  function buildMatchedBadgeHtml(matchedOrderId) {
    const raw = String(matchedOrderId || "").trim();
    if (!raw) {
      return '<span class="unmatched-matched-badge"><i class="fa-solid fa-circle-check" aria-hidden="true"></i> Đã xử lý</span>';
    }
    if (raw.toUpperCase().startsWith("VOUCHER:")) {
      const vCode = raw.slice(8).trim();
      return `
        <span class="unmatched-matched-badge is-voucher">
          <i class="fa-solid fa-ticket" aria-hidden="true"></i>
          <span>Voucher: <strong>${C.escapeHtml(vCode)}</strong></span>
          <button type="button" class="copy-mini-btn" data-copy-text="${C.escapeHtml(vCode)}" data-copy-msg="Đã sao chép mã Voucher ${C.escapeHtml(vCode)}!" title="Sao chép mã Voucher" aria-label="Sao chép mã Voucher ${C.escapeHtml(vCode)}">
            <i class="fa-regular fa-copy" aria-hidden="true"></i>
          </button>
        </span>
      `;
    }
    return `
      <span class="unmatched-matched-badge">
        <i class="fa-solid fa-circle-check" aria-hidden="true"></i>
        <span>Đã gán <strong>#${C.escapeHtml(raw)}</strong></span>
        <button type="button" class="copy-mini-btn" data-copy-text="${C.escapeHtml(raw)}" data-copy-msg="Đã sao chép mã đơn #${C.escapeHtml(raw)}!" title="Sao chép mã đơn" aria-label="Sao chép mã đơn ${C.escapeHtml(raw)}">
          <i class="fa-regular fa-copy" aria-hidden="true"></i>
        </button>
      </span>
    `;
  }

  function computeUnmatchedRowSig(item, statusGroup, isExpanded, isNewlyArrived) {
    const cands = Array.isArray(item.candidate_orders)
      ? item.candidate_orders.map((c) => `${c.order_id}:${c.amount}:${c.exact_amount_match ? 1 : 0}`).join(",")
      : "";
    return [
      statusGroup,
      item.amount ?? "",
      item.description ?? "",
      item.mismatch_reason ?? "",
      item.reason_code ?? "",
      item.matched_order_id ?? "",
      item.trans_time_iso || item.trans_time || "",
      cands,
      isExpanded ? "1" : "0",
      isNewlyArrived ? "1" : "0",
    ].join("|");
  }

  function buildUnmatchedRowHtml(item, rowSig) {
    const statusGroup = getUnmatchedStatusGroup(item);
    const transId = String(item.trans_id || "");
    const amountText = item.amount_formatted || C.formatVND(item.amount || 0);
    const rawDesc = String(item.description || "-").trim() || "-";
    const isExpanded = gUnmatchedExpandedDescs.has(transId);
    const isNewlyArrived = statusGroup === "UNMATCHED" && gUnmatchedNewlyArrivedIds.has(transId);
    const needsToggle = rawDesc.length > 78 || rawDesc.includes("\n");
    const draftValue = gUnmatchedDrafts.has(transId)
      ? String(gUnmatchedDrafts.get(transId) || "")
      : String(item.matched_order_id || "");
    const timeVal = item.trans_time_iso || item.trans_time;

    let assignCellHtml = "";
    let actionsCellHtml = "";

    if (statusGroup === "UNMATCHED") {
      const chipsHtml = buildCandidateChipsHtml(item, transId);
      assignCellHtml = `
        <input type="text" class="match-order-input" id="assign_order_${C.escapeHtml(transId)}" data-trans-id="${C.escapeHtml(transId)}" value="${C.escapeHtml(draftValue)}" placeholder="Nhập mã đơn hoặc #CART..." autocomplete="off">
        ${chipsHtml}
      `;
      actionsCellHtml = `
        <div class="unmatched-action-cluster">
          <button type="button" class="btn-unmatched-match" data-action="match-transaction" data-trans-id="${C.escapeHtml(transId)}" title="Gán giao dịch này vào mã đơn đã nhập">
            <i class="fa-solid fa-link" aria-hidden="true"></i> Gán Đơn
          </button>
          <button type="button" class="btn-unmatched-voucher" data-action="open-voucher-modal" data-trans-id="${C.escapeHtml(transId)}" title="Quy đổi số tiền giao dịch thành Voucher hoàn tiền">
            <i class="fa-solid fa-ticket" aria-hidden="true"></i> Đổi Voucher
          </button>
          <button type="button" class="btn-unmatched-ignore" data-action="ignore-transaction" data-trans-id="${C.escapeHtml(transId)}" title="Chuyển sang danh sách Đã bỏ qua">
            <i class="fa-solid fa-eye-slash" aria-hidden="true"></i> Bỏ qua
          </button>
        </div>
      `;
    } else if (statusGroup === "IGNORED") {
      assignCellHtml = `<span class="unmatched-matched-badge is-ignored"><i class="fa-solid fa-eye-slash" aria-hidden="true"></i> Đã bỏ qua</span>`;
      actionsCellHtml = `
        <div class="unmatched-action-cluster">
          <button type="button" class="btn-unmatched-restore" data-action="unignore-transaction" data-trans-id="${C.escapeHtml(transId)}" title="Khôi phục về danh sách Chưa gán">
            <i class="fa-solid fa-rotate-left" aria-hidden="true"></i> Khôi phục
          </button>
          <button type="button" class="btn-unmatched-delete" data-action="delete-transaction" data-trans-id="${C.escapeHtml(transId)}" title="Xóa vĩnh viễn giao dịch này khỏi danh sách">
            <i class="fa-solid fa-trash-can" aria-hidden="true"></i> Xóa
          </button>
        </div>
      `;
    } else {
      const matchedId = String(item.matched_order_id || "").trim();
      const targetCode = matchedId.toUpperCase().startsWith("VOUCHER:")
        ? matchedId.slice(8).trim()
        : (matchedId ? `#${matchedId}` : "—");
      assignCellHtml = `<span class="font-mono text-muted">${C.escapeHtml(targetCode)}</span>`;
      actionsCellHtml = `<div class="unmatched-action-cluster">${buildMatchedBadgeHtml(matchedId)}</div>`;
    }

    return `
      <tr data-trans-id="${C.escapeHtml(transId)}" data-status-group="${C.escapeHtml(statusGroup)}" data-row-sig="${C.escapeHtml(rowSig)}"${isNewlyArrived ? ' class="row-newly-arrived"' : ""}>
        <td class="col-nowrap" data-label="Mã GD Bank">
          <button type="button" class="chip-copy-trigger" data-copy-text="${C.escapeHtml(transId)}" data-copy-msg="Đã sao chép mã GD ${C.escapeHtml(transId)}!" title="Sao chép mã giao dịch">
            <span>${C.escapeHtml(transId)}</span>
            <i class="fa-regular fa-copy" aria-hidden="true"></i>
          </button>
        </td>
        <td class="col-nowrap" data-label="Số Tiền"><strong class="text-gold font-mono">${C.escapeHtml(amountText)}</strong></td>
        <td data-label="Nội Dung Chuyển Khoản">
          <div class="unmatched-desc-preview${isExpanded ? " is-expanded" : ""}" data-action="toggle-unmatched-desc" data-trans-id="${C.escapeHtml(transId)}" title="Nhấp để xem hoặc thu gọn toàn bộ nội dung chuyển khoản">${C.escapeHtml(rawDesc)}</div>
          ${
            needsToggle
              ? `<button type="button" class="unmatched-desc-toggle" data-action="toggle-unmatched-desc" data-trans-id="${C.escapeHtml(transId)}">${isExpanded ? "Thu gọn" : "Xem đầy đủ"}</button>`
              : ""
          }
          ${
            item.mismatch_reason
              ? `<div style="margin-top:4px;font-size:0.74rem;color:var(--text-amber, #d97706);font-weight:600;"><i class="fa-solid fa-triangle-exclamation" aria-hidden="true"></i> ${item.needs_refund ? "<strong>Cần hoàn tiền</strong> • " : ""}${C.escapeHtml(item.mismatch_reason)}</div>`
              : ""
          }
        </td>
        <td class="col-nowrap" data-label="Thời Gian"><small>${C.escapeHtml(C.formatTimeVN(timeVal))}</small></td>
        <td data-label="Gán Vào Mã Đơn">${assignCellHtml}</td>
        <td class="col-nowrap" data-label="Hành Động">${actionsCellHtml}</td>
      </tr>
    `;
  }

  function createElementFromRowHtml(html) {
    const tpl = document.createElement("template");
    tpl.innerHTML = html.trim();
    return tpl.content.firstElementChild;
  }

  function renderUnmatchedRows() {
    const tbody = getUnmatchedTbody();
    if (!tbody) return;

    updateUnmatchedCounters();

    // Bảo toàn toàn bộ bản nháp Admin đang gõ trong các ô input trước khi đối chiếu DOM
    const activeEl = document.activeElement;
    let focusedTransId = "";
    let focusedSelStart = null;
    let focusedSelEnd = null;
    if (activeEl && activeEl.classList && activeEl.classList.contains("match-order-input") && tbody.contains(activeEl)) {
      focusedTransId = String(activeEl.getAttribute("data-trans-id") || "");
      if (focusedTransId) gUnmatchedDrafts.set(focusedTransId, activeEl.value);
      try {
        focusedSelStart = activeEl.selectionStart;
        focusedSelEnd = activeEl.selectionEnd;
      } catch (_) {}
    }
    tbody.querySelectorAll(".match-order-input").forEach((inp) => {
      const tid = String(inp.getAttribute("data-trans-id") || "");
      if (tid && (inp.value || gUnmatchedDrafts.has(tid))) {
        gUnmatchedDrafts.set(tid, inp.value);
      }
    });

    updateBankLogPaginationUi();
    const q = (document.getElementById("unmatchedSearchInput")?.value || "").trim().toLowerCase();
    const dateFrom = String(document.getElementById("cashflowDateFrom")?.value || "").trim();
    const dateTo = String(document.getElementById("cashflowDateTo")?.value || "").trim();
    const clearCfBtn = document.getElementById("btnClearCashflowFilter");
    if (clearCfBtn) {
      clearCfBtn.hidden = !(q || dateFrom || dateTo || gUnmatchedFilter !== "UNMATCHED");
    }
    const sourceList = gUnmatchedFilter === "BANK_LOG" && Array.isArray(window.__dthBankLogItems)
      ? window.__dthBankLogItems
      : gUnmatchedItems;
    const filtered = sourceList.filter((item) => {
      const grp = getUnmatchedStatusGroup(item);
      if (gUnmatchedFilter === "UNMATCHED" && grp !== "UNMATCHED") return false;
      if (gUnmatchedFilter === "MATCHED" && grp !== "MATCHED") return false;
      if (gUnmatchedFilter === "IGNORED" && grp !== "IGNORED") return false;

      if (dateFrom || dateTo) {
        const rawIso = String(item.trans_time_iso || item.occurred_at || "");
        let txDate = /^\d{4}-\d{2}-\d{2}/.test(rawIso) ? rawIso.slice(0, 10) : "";
        if (!txDate) {
          const vnMatch = String(item.trans_time || "").match(/(\d{2})\/(\d{2})\/(\d{4})/);
          if (vnMatch) txDate = `${vnMatch[3]}-${vnMatch[2]}-${vnMatch[1]}`;
        }
        if (!txDate) return false;
        if (dateFrom && txDate < dateFrom) return false;
        if (dateTo && txDate > dateTo) return false;
      }

      if (!q) return true;
      const candText = Array.isArray(item.candidate_orders)
        ? item.candidate_orders.map((c) => `${c.order_id || ""} ${c.zalo || ""}`).join(" ")
        : "";
      const hay = [
        item.trans_id,
        item.amount,
        item.amount_formatted,
        item.description,
        item.mismatch_reason,
        item.reason_code,
        item.needs_refund ? "cần hoàn tiền" : "",
        item.matched_order_id,
        candText,
      ]
        .map((v) => String(v ?? "").toLowerCase())
        .join(" ");
      return hay.includes(q);
    });

    // The list holds the newest rows only; count and sum come from the server for the whole filter.
    let filteredCount = filtered.length;
    let filteredSum = filtered.reduce((acc, it) => acc + Math.max(0, Number(it.amount || 0)), 0);
    const filterKeyNow = readCashflowFilters().toString();
    if (gUnmatchedFilter === "BANK_LOG") {
      if (Array.isArray(window.__dthBankLogItems) && gBankLogFilterKey === filterKeyNow) {
        filteredCount = Number(gBankLogTotalCount || 0);
        filteredSum = gBankLogTotalAmount;
      }
    } else if (gUnmatchedFiltered && gUnmatchedFilterKey === filterKeyNow) {
      const groups = ["UNMATCHED", "MATCHED", "IGNORED"].includes(gUnmatchedFilter) ? [gUnmatchedFilter] : ["UNMATCHED", "MATCHED", "IGNORED"];
      filteredCount = groups.reduce((acc, g) => acc + Number(gUnmatchedFiltered[g]?.count || 0), 0);
      filteredSum = groups.reduce((acc, g) => acc + Number(gUnmatchedFiltered[g]?.amount || 0), 0);
    }
    setText("cashflowFilteredCount", filteredCount > filtered.length
      ? `${filtered.length.toLocaleString("vi-VN")} / ${filteredCount.toLocaleString("vi-VN")}`
      : filteredCount.toLocaleString("vi-VN"));
    setText("cashflowFilteredAmount", C.formatVND(filteredSum));
    setText("cashflowStatFilteredSum", C.formatVND(filteredSum));

    if (filtered.length === 0) {
      const emptyMsg =
        gUnmatchedItems.length === 0
          ? "Không có giao dịch nào chưa khớp lệnh."
          : gUnmatchedFilter === "UNMATCHED" && !q
            ? "Tuyệt vời! Hiện không còn giao dịch nào đang chờ gán."
            : "Không có giao dịch nào khớp bộ lọc hiện tại.";
      const curOnly = tbody.children.length === 1 ? tbody.firstElementChild : null;
      if (curOnly && curOnly.dataset && curOnly.dataset.emptyMsg === emptyMsg) {
        return;
      }
      C.renderEmptyRow(tbody, 6, emptyMsg);
      if (tbody.firstElementChild) {
        tbody.firstElementChild.dataset.emptyMsg = emptyMsg;
      }
      return;
    }

    // Xóa các dòng placeholder (skeleton/empty) không mang data-trans-id
    Array.from(tbody.children).forEach((child) => {
      if (!child.getAttribute("data-trans-id")) {
        child.remove();
      }
    });

    const existingMap = new Map();
    Array.from(tbody.children).forEach((tr) => {
      const tid = tr.getAttribute("data-trans-id");
      if (tid) existingMap.set(tid, tr);
    });

    const wantedIds = new Set(filtered.map((it) => String(it.trans_id || "")));
    existingMap.forEach((tr, tid) => {
      if (!wantedIds.has(tid)) {
        tr.remove();
        existingMap.delete(tid);
      }
    });

    // Zero-Flicker Smart Patch: chỉ cập nhật đúng dòng thay đổi, tuyệt đối giữ nguyên input đang focus!
    filtered.forEach((item, idx) => {
      const transId = String(item.trans_id || "");
      const statusGroup = getUnmatchedStatusGroup(item);
      const isExpanded = gUnmatchedExpandedDescs.has(transId);
      const isNewlyArrived = statusGroup === "UNMATCHED" && gUnmatchedNewlyArrivedIds.has(transId);
      const rowSig = computeUnmatchedRowSig(item, statusGroup, isExpanded, isNewlyArrived);
      const existingTr = existingMap.get(transId);

      // Bảo vệ tuyệt đối node input đang focus + vị trí con trỏ của Admin
      if (existingTr && focusedTransId === transId && statusGroup === "UNMATCHED") {
        existingTr.classList.toggle("row-newly-arrived", isNewlyArrived);
        const descEl = existingTr.querySelector(".unmatched-desc-preview");
        if (descEl) descEl.classList.toggle("is-expanded", isExpanded);
        const toggleBtn = existingTr.querySelector(".unmatched-desc-toggle");
        if (toggleBtn) toggleBtn.textContent = isExpanded ? "Thu gọn" : "Xem đầy đủ";
        const refNode = tbody.children[idx] || null;
        if (existingTr !== refNode) {
          tbody.insertBefore(existingTr, refNode);
          if (focusedTransId && activeEl && document.activeElement !== activeEl && activeEl.isConnected) {
            try {
              activeEl.focus({ preventScroll: true });
              if (focusedSelStart !== null && focusedSelEnd !== null) {
                activeEl.setSelectionRange(focusedSelStart, focusedSelEnd);
              }
            } catch (_) {}
          }
        }
        return;
      }

      if (existingTr && existingTr.getAttribute("data-row-sig") === rowSig) {
        const refNode = tbody.children[idx] || null;
        if (existingTr !== refNode) {
          tbody.insertBefore(existingTr, refNode);
          if (focusedTransId && activeEl && document.activeElement !== activeEl && activeEl.isConnected) {
            try {
              activeEl.focus({ preventScroll: true });
              if (focusedSelStart !== null && focusedSelEnd !== null) {
                activeEl.setSelectionRange(focusedSelStart, focusedSelEnd);
              }
            } catch (_) {}
          }
        }
        return;
      }

      const freshTr = createElementFromRowHtml(buildUnmatchedRowHtml(item, rowSig));
      if (!freshTr) return;
      if (existingTr) {
        existingTr.replaceWith(freshTr);
        existingMap.set(transId, freshTr);
      } else {
        const refNode = tbody.children[idx] || null;
        tbody.insertBefore(freshTr, refNode);
        existingMap.set(transId, freshTr);
      }
    });
  }

  let gUnmatchedServerSearchTimer = 0;
  // A filter changed while a silent refresh is still running must not be dropped by it.
  async function reloadCashflowForFilter() {
    try { if (gUnmatchedPromise) await gUnmatchedPromise; } catch (_) {}
    await loadUnmatchedTransactions({ silent: true });
    if (gUnmatchedFilter === "BANK_LOG" || gBankLogFilterKey !== readCashflowFilters().toString()) {
      await fetchBankLogPage(1, { silent: true, skipBanner: true });
      renderUnmatchedRows();
    }
  }

  async function loadUnmatchedTransactions(options = {}) {
    const tbody = getUnmatchedTbody();
    if (!tbody) return null;
    if (gUnmatchedPromise && options.silent) return gUnmatchedPromise;
    if (gUnmatchedInFlight && options.silent) return null;

    const liveScan = Boolean(options.liveScan);
    const silent = Boolean(options.silent);
    if (!gUnmatchedLoadedOnce && !silent) {
      C.renderSkeletonRows(tbody, 6, 3);
    }

    gUnmatchedInFlight = true;
    gUnmatchedLastFetchTs = Date.now();
    gUnmatchedPromise = (async () => {
    try {
      const forceScan = Boolean(options && options.forceScan);
      const qsParams = new URLSearchParams();
      if (liveScan) qsParams.set("live_scan", "1");
      if (forceScan) qsParams.set("force", "1");
      const filterParams = readCashflowFilters();
      const filterKey = filterParams.toString();
      filterParams.forEach((v, k) => qsParams.set(k, v));
      const qsStr = qsParams.toString();
      const data = await C.adminFetch(`/api/admin/unmatched-transactions${qsStr ? `?${qsStr}` : ""}`, {
        timeoutMs: liveScan ? 18000 : 12000,
      });
      if (gUnmatchedFilter === "BANK_LOG" || liveScan || !Array.isArray(window.__dthBankLogItems)) {
        await fetchBankLogPage(forceScan ? 1 : gBankLogPage, {
          silent: Boolean(options && options.silent),
          skipBanner: true,
        });
      }
      const nextItems = Array.isArray(data.transactions) ? data.transactions : [];

      if (
        typeof data.unmatched_count === "number" ||
        typeof data.matched_count === "number" ||
        typeof data.ignored_count === "number"
      ) {
        const inFilter = (group, fallback) => Number(data.filtered?.[group]?.count ?? fallback ?? 0);
        gUnmatchedCounts = {
          unmatched: inFilter("UNMATCHED", data.unmatched_count),
          matched: inFilter("MATCHED", data.matched_count),
          ignored: inFilter("IGNORED", data.ignored_count),
        };
        gUnmatchedCounts.total = gUnmatchedCounts.unmatched + gUnmatchedCounts.matched + gUnmatchedCounts.ignored;
      } else {
        gUnmatchedCounts = null;
      }
      const sameFilter = gUnmatchedFilterKey === filterKey;
      gUnmatchedFiltered = data.filtered || null;
      gUnmatchedFilterKey = filterKey;

      const scanTs = parseTimestampMs(data.last_bank_scan_at);
      if (scanTs) {
        gUnmatchedLastScanTs = scanTs;
      }
      gUnmatchedLastScanResult = data.scan_result || null;
      gUnmatchedLastScanState = data.last_bank_scan_state || null;
      updateUnmatchedLastScanLabel();
      renderUnmatchedScanBanner(gUnmatchedLastScanResult, gUnmatchedLastScanState);

      if (
        !liveScan &&
        !window.__dthAutoBootBankScanTriggered &&
        (!gUnmatchedLastScanTs || Date.now() - gUnmatchedLastScanTs > 90000)
      ) {
        window.__dthAutoBootBankScanTriggered = true;
        setTimeout(() => {
          if (!document.hidden) {
            loadUnmatchedTransactions({ liveScan: true, silent: true }).catch(() => {});
          }
        }, 1200);
      }

      // Phát hiện giao dịch PENDING mới sau lần tải đầu tiên -> highlight + toast
      const newlyArrived = [];
      nextItems.forEach((item) => {
        const tid = String(item.trans_id || "");
        if (!tid) return;
        const grp = getUnmatchedStatusGroup(item);
        if (grp === "UNMATCHED") {
          // Rows that only show up because the filter changed are not new transactions.
          if (gUnmatchedLoadedOnce && sameFilter && !gUnmatchedKnownPendingIds.has(tid)) {
            newlyArrived.push(item);
            gUnmatchedNewlyArrivedIds.add(tid);
            setTimeout(() => {
              if (gUnmatchedNewlyArrivedIds.delete(tid)) {
                const tr = tbody.querySelector(`tr[data-trans-id="${CSS.escape ? CSS.escape(tid) : tid}"]`);
                if (tr) tr.classList.remove("row-newly-arrived");
              }
            }, 12000);
          }
          gUnmatchedKnownPendingIds.add(tid);
        } else {
          gUnmatchedNewlyArrivedIds.delete(tid);
          gUnmatchedDrafts.delete(tid);
        }
      });

      gUnmatchedItems = nextItems;
      gUnmatchedLoadedOnce = true;
      renderUnmatchedRows();

      if (newlyArrived.length === 1) {
        const amt = newlyArrived[0].amount_formatted || C.formatVND(newlyArrived[0].amount || 0);
        C.showToast(`Có 1 giao dịch ngân hàng mới chưa khớp lệnh (+${amt})!`, "info");
      } else if (newlyArrived.length > 1) {
        C.showToast(`Có ${newlyArrived.length} giao dịch ngân hàng mới chưa khớp lệnh!`, "info");
      }

      return data;
    } catch (err) {
      if (!err.isAuthRedirect && !silent) {
        if (!gUnmatchedLoadedOnce) {
          C.renderEmptyRow(tbody, 6, err.message || "Không thể tải danh sách giao dịch chưa khớp.");
        } else {
          C.showToast(err.message || "Không thể làm mới danh sách giao dịch chưa khớp.", "error");
        }
      }
      return null;
    } finally {
      gUnmatchedInFlight = false;
      gUnmatchedPromise = null;
    }
    })();
    return gUnmatchedPromise;
  }

  // ---------- Reusable Confirmation Modal (#unmatchedActionModal) ----------
  function closeUnmatchedModal() {
    const modal = document.getElementById("unmatchedActionModal");
    if (!modal) return;
    modal.hidden = true;
    modal.classList.remove("is-open", "active");
    if (gUnmatchedModalReturnFocus && typeof gUnmatchedModalReturnFocus.focus === "function" && gUnmatchedModalReturnFocus.isConnected) {
      try { gUnmatchedModalReturnFocus.focus(); } catch (_) {}
    }
    gUnmatchedModalReturnFocus = null;
  }

  function openUnmatchedModal({ titleHtml, bodyHtml, actionsHtml, onBind, returnFocusEl }) {
    const modal = document.getElementById("unmatchedActionModal");
    const titleEl = document.getElementById("unmatchedModalTitle");
    const bodyEl = document.getElementById("unmatchedModalBody");
    const actionsEl = document.getElementById("unmatchedModalActions");
    if (!modal || !titleEl || !bodyEl || !actionsEl) return;

    gUnmatchedModalReturnFocus = returnFocusEl || document.activeElement;
    titleEl.innerHTML = titleHtml;
    bodyEl.innerHTML = bodyHtml;
    actionsEl.innerHTML = actionsHtml;
    modal.hidden = false;
    modal.classList.add("is-open", "active");

    if (typeof onBind === "function") {
      onBind({ modal, bodyEl, actionsEl });
    }
    const firstFocus = modal.querySelector("input, button:not(.modal-close-btn)");
    if (firstFocus && typeof firstFocus.focus === "function") {
      setTimeout(() => firstFocus.focus(), 20);
    }
  }

  function openShortfallModal(transId, orderId, shortfallData, returnFocusEl) {
    const txAmt = Number(shortfallData.tx_amount || 0);
    const reqAmt = Number(shortfallData.required_amount || 0);
    const shortAmt = Number(shortfallData.shortfall_amount ?? Math.max(0, reqAmt - txAmt));
    const isCart = Boolean(shortfallData.is_cart_batch || String(orderId).startsWith("CART"));
    const serverMsg = shortfallData.msg || `Số tiền khách chuyển (${C.formatVND(txAmt)}) thấp hơn số tiền đơn cần (${C.formatVND(reqAmt)}).`;

    openUnmatchedModal({
      returnFocusEl,
      titleHtml: '<i class="fa-solid fa-triangle-exclamation text-warning" aria-hidden="true"></i> Cảnh Báo Lệch Số Tiền Thanh Toán',
      bodyHtml: `
        <p class="unmatched-modal-desc">${C.escapeHtml(serverMsg)}</p>
        <div class="unmatched-shortfall-grid">
          <div>
            <span class="label">Mã đơn mục tiêu</span>
            <strong class="font-mono">#${C.escapeHtml(orderId)}${isCart ? " (Lô Giỏ)" : ""}</strong>
          </div>
          <div>
            <span class="label">Khách đã chuyển</span>
            <strong class="text-gold font-mono">${C.escapeHtml(C.formatVND(txAmt))}</strong>
          </div>
          <div>
            <span class="label">Số tiền đơn cần</span>
            <strong class="font-mono">${C.escapeHtml(C.formatVND(reqAmt))}</strong>
          </div>
          <div>
            <span class="label">Còn thiếu</span>
            <strong class="text-danger font-mono">-${C.escapeHtml(C.formatVND(shortAmt))}</strong>
          </div>
        </div>
        <p class="text-muted" style="font-size:0.82rem;margin:10px 0 0;">
          Chọn <strong>Cộng dồn 1 phần</strong> để ghi nhận thanh toán thiếu (PARTIAL_PAID) chờ khách chuyển bổ sung, hoặc <strong>Duyệt đủ đặc cách</strong> nếu bạn đồng ý kích hoạt trả hàng ngay.
        </p>
      `,
      actionsHtml: `
        <button type="button" class="btn-admin-secondary" id="btnUnmatchedModalCancel">Hủy</button>
        <button type="button" class="btn-admin-action" id="btnUnmatchedForcePartial">
          <i class="fa-solid fa-layer-group" aria-hidden="true"></i> Cộng dồn 1 phần (PARTIAL_PAID)
        </button>
        <button type="button" class="btn-admin-primary" id="btnUnmatchedForceOverride">
          <i class="fa-solid fa-circle-check" aria-hidden="true"></i> Duyệt đủ đặc cách
        </button>
      `,
      onBind: ({ actionsEl }) => {
        actionsEl.querySelector("#btnUnmatchedModalCancel")?.addEventListener("click", closeUnmatchedModal);
        actionsEl.querySelector("#btnUnmatchedForcePartial")?.addEventListener("click", async (e) => {
          const btn = e.currentTarget;
          await matchTransaction(transId, btn, orderId, { forcePartial: true, skipConfirm: true });
        });
        actionsEl.querySelector("#btnUnmatchedForceOverride")?.addEventListener("click", async (e) => {
          const btn = e.currentTarget;
          await matchTransaction(transId, btn, orderId, { forceOverride: true, skipConfirm: true });
        });
      },
    });
  }

  function openVoucherModal(transId, returnFocusEl) {
    const item = gUnmatchedItems.find((it) => String(it.trans_id || "") === String(transId));
    if (!item) return;
    const amountText = item.amount_formatted || C.formatVND(item.amount || 0);
    const defaultZalo = Array.isArray(item.candidate_orders) && item.candidate_orders[0] && item.candidate_orders[0].zalo
      ? String(item.candidate_orders[0].zalo).trim()
      : "";

    openUnmatchedModal({
      returnFocusEl,
      titleHtml: '<i class="fa-solid fa-ticket text-emerald" aria-hidden="true"></i> Quy Đổi Giao Dịch Sang Voucher Hoàn Tiền',
      bodyHtml: `
        <div class="unmatched-shortfall-grid">
          <div>
            <span class="label">Mã giao dịch Bank</span>
            <strong class="font-mono">${C.escapeHtml(transId)}</strong>
          </div>
          <div>
            <span class="label">Mệnh giá Voucher</span>
            <strong class="text-emerald font-mono">${C.escapeHtml(amountText)}</strong>
          </div>
        </div>
        <div class="unmatched-modal-form" style="margin-top:12px;display:flex;flex-direction:column;gap:10px;">
          <div>
            <label for="unmatchedVoucherZaloInput" style="display:block;font-size:0.82rem;font-weight:600;margin-bottom:4px;">SĐT Zalo khách hàng (tùy chọn — để khóa mã theo SĐT)</label>
            <input type="tel" id="unmatchedVoucherZaloInput" class="admin-input" value="${C.escapeHtml(defaultZalo)}" placeholder="VD: 0912345678 (để trống nếu dùng tự do)" autocomplete="off">
          </div>
          <div>
            <label for="unmatchedVoucherNoteInput" style="display:block;font-size:0.82rem;font-weight:600;margin-bottom:4px;">Ghi chú nội bộ (tùy chọn)</label>
            <input type="text" id="unmatchedVoucherNoteInput" class="admin-input" placeholder="VD: Khách chuyển nhầm nội dung, cấp voucher đặt lại" maxlength="200" autocomplete="off">
          </div>
        </div>
      `,
      actionsHtml: `
        <button type="button" class="btn-admin-secondary" id="btnUnmatchedModalCancel">Hủy</button>
        <button type="button" class="btn-admin-primary" id="btnUnmatchedConfirmVoucher">
          <i class="fa-solid fa-ticket" aria-hidden="true"></i> Tạo Voucher &amp; Sao Chép
        </button>
      `,
      onBind: ({ bodyEl, actionsEl }) => {
        actionsEl.querySelector("#btnUnmatchedModalCancel")?.addEventListener("click", closeUnmatchedModal);
        const submitVoucher = async () => {
          const btn = actionsEl.querySelector("#btnUnmatchedConfirmVoucher");
          if (!btn || btn.disabled) return;
          const zalo = String(bodyEl.querySelector("#unmatchedVoucherZaloInput")?.value || "").trim();
          const note = String(bodyEl.querySelector("#unmatchedVoucherNoteInput")?.value || "").trim();
          const origHtml = btn.innerHTML;
          btn.disabled = true;
          btn.innerHTML = '<i class="fa-solid fa-spinner fa-spin" aria-hidden="true"></i> Đang tạo Voucher...';
          try {
            const res = await C.adminFetch(`/api/admin/unmatched-transactions/${encodeURIComponent(transId)}/to-voucher`, {
              method: "POST",
              body: JSON.stringify({
                ...(zalo ? { zalo, bound_target: zalo } : {}),
                ...(note ? { note } : {}),
              }),
            });
            const vCode = String(res.voucher_code || (res.voucher && res.voucher.code) || "").trim();
            gUnmatchedDrafts.delete(transId);
            closeUnmatchedModal();
            if (vCode) {
              await C.copyText(vCode, `Đã tạo & sao chép mã Voucher ${vCode} (${amountText})!`);
            } else {
              C.showToast(res.msg || `Đã quy đổi giao dịch ${transId} sang Voucher thành công!`, "success");
            }
            await Promise.all([loadUnmatchedTransactions({ liveScan: false, silent: true }), loadStats({ force: true })]);
          } catch (err) {
            if (!err.isAuthRedirect) C.showToast(err.message || "Không thể quy đổi giao dịch sang Voucher.", "error");
          } finally {
            if (btn && btn.isConnected) {
              btn.disabled = false;
              btn.innerHTML = origHtml;
            }
          }
        };
        actionsEl.querySelector("#btnUnmatchedConfirmVoucher")?.addEventListener("click", submitVoucher);
        bodyEl.querySelector("#unmatchedVoucherZaloInput")?.addEventListener("keydown", (e) => {
          if (e.key === "Enter") {
            e.preventDefault();
            submitVoucher();
          }
        });
      },
    });
  }

  async function matchTransaction(transId, triggerBtn, explicitOrderCode, opts = {}) {
    const row = triggerBtn?.closest?.("tr");
    const input =
      (row && row.querySelector(".match-order-input")) ||
      document.getElementById(`assign_order_${transId}`);
    if (explicitOrderCode && input) {
      input.value = explicitOrderCode;
      gUnmatchedDrafts.set(transId, explicitOrderCode);
    }
    const orderId = String(explicitOrderCode || input?.value || gUnmatchedDrafts.get(transId) || "")
      .trim()
      .replace(/^#+/, "")
      .toUpperCase();
    if (!orderId) {
      C.showToast("Vui lòng nhập mã đơn hàng cần gán (CS..., HL..., LK..., TT..., PR..., CART...)", "warning");
      input?.focus();
      return;
    }
    if (!opts.skipConfirm && !confirm(`Xác nhận gán giao dịch ${transId} vào đơn #${orderId} và kích hoạt xử lý tự động?`)) {
      return;
    }

    const btn =
      triggerBtn ||
      row?.querySelector(`[data-action="match-transaction"][data-trans-id="${transId}"]`);
    const origHtml = btn ? btn.innerHTML : "";
    if (btn) {
      btn.disabled = true;
      btn.innerHTML = '<i class="fa-solid fa-spinner fa-spin" aria-hidden="true"></i> Đang gán...';
    }

    try {
      const data = await C.adminFetch("/api/admin/match-transaction", {
        method: "POST",
        body: JSON.stringify({
          trans_id: transId,
          order_id: orderId,
          force_partial: Boolean(opts.forcePartial),
          force_override: Boolean(opts.forceOverride),
        }),
      });
      gUnmatchedDrafts.delete(transId);
      closeUnmatchedModal();
      C.showToast(data.msg || `Đã gán giao dịch ${transId} vào đơn #${orderId}!`, "success");
      await Promise.all([loadUnmatchedTransactions({ liveScan: false, silent: true }), loadStats({ force: true })]);
    } catch (err) {
      if (err && err.isAuthRedirect) return;
      if (
        err &&
        err.status === 409 &&
        err.data &&
        (err.data.code === "AMOUNT_SHORTFALL" || err.data.needs_confirmation)
      ) {
        openShortfallModal(transId, orderId, err.data, btn);
        return;
      }
      C.showToast(err?.message || "Gán giao dịch thất bại.", "error");
    } finally {
      if (btn && btn.isConnected) {
        btn.disabled = false;
        btn.innerHTML = origHtml;
      }
    }
  }

  async function ignoreTransaction(transId, btn) {
    if (!transId) return;
    const origHtml = btn ? btn.innerHTML : "";
    if (btn) {
      btn.disabled = true;
      btn.innerHTML = '<i class="fa-solid fa-spinner fa-spin" aria-hidden="true"></i>';
    }
    try {
      const res = await C.adminFetch(`/api/admin/unmatched-transactions/${encodeURIComponent(transId)}/ignore`, {
        method: "POST",
        body: JSON.stringify({}),
      });
      gUnmatchedDrafts.delete(transId);
      C.showToast(res.msg || `Đã chuyển giao dịch ${transId} vào mục Đã bỏ qua.`, "info");
      await loadUnmatchedTransactions({ liveScan: false, silent: true });
    } catch (err) {
      if (!err.isAuthRedirect) C.showToast(err.message || "Không thể bỏ qua giao dịch.", "error");
    } finally {
      if (btn && btn.isConnected) {
        btn.disabled = false;
        btn.innerHTML = origHtml;
      }
    }
  }

  async function unignoreTransaction(transId, btn) {
    if (!transId) return;
    const origHtml = btn ? btn.innerHTML : "";
    if (btn) {
      btn.disabled = true;
      btn.innerHTML = '<i class="fa-solid fa-spinner fa-spin" aria-hidden="true"></i>';
    }
    try {
      const res = await C.adminFetch(`/api/admin/unmatched-transactions/${encodeURIComponent(transId)}/unignore`, {
        method: "POST",
        body: JSON.stringify({}),
      });
      C.showToast(res.msg || `Đã khôi phục giao dịch ${transId} về Chưa gán.`, "success");
      await loadUnmatchedTransactions({ liveScan: false, silent: true });
    } catch (err) {
      if (!err.isAuthRedirect) C.showToast(err.message || "Không thể khôi phục giao dịch.", "error");
    } finally {
      if (btn && btn.isConnected) {
        btn.disabled = false;
        btn.innerHTML = origHtml;
      }
    }
  }

  async function deleteTransaction(transId, btn) {
    if (!transId) return;
    if (!confirm(`Xác nhận xóa vĩnh viễn giao dịch ${transId} khỏi hàng chờ chưa khớp?`)) return;
    const origHtml = btn ? btn.innerHTML : "";
    if (btn) {
      btn.disabled = true;
      btn.innerHTML = '<i class="fa-solid fa-spinner fa-spin" aria-hidden="true"></i>';
    }
    try {
      const res = await C.adminFetch(`/api/admin/unmatched-transactions/${encodeURIComponent(transId)}`, {
        method: "DELETE",
      });
      gUnmatchedDrafts.delete(transId);
      gUnmatchedKnownPendingIds.delete(transId);
      C.showToast(res.msg || `Đã xóa giao dịch ${transId}.`, "success");
      await loadUnmatchedTransactions({ liveScan: false, silent: true });
    } catch (err) {
      if (!err.isAuthRedirect) C.showToast(err.message || "Không thể xóa giao dịch.", "error");
    } finally {
      if (btn && btn.isConnected) {
        btn.disabled = false;
        btn.innerHTML = origHtml;
      }
    }
  }

  async function cleanupUnmatchedNoise(btn) {
    const origHtml = btn ? btn.innerHTML : "";
    if (btn) {
      btn.disabled = true;
      btn.innerHTML = '<i class="fa-solid fa-spinner fa-spin" aria-hidden="true"></i> Đang dọn...';
    }
    try {
      const res = await C.adminFetch("/api/admin/unmatched-transactions/cleanup-noise", {
        method: "POST",
        body: JSON.stringify({ include_ignored: false }),
      });
      const deleted = Number(res.deleted ?? res.purged ?? 0);
      C.showToast(
        res.msg || (deleted > 0 ? `Đã dọn sạch ${deleted} giao dịch nội bộ ZaloPay!` : "Danh sách đã sạch, không có giao dịch nội bộ thừa."),
        deleted > 0 ? "success" : "info"
      );
      await loadUnmatchedTransactions({ liveScan: false, silent: true });
    } catch (err) {
      if (!err.isAuthRedirect) C.showToast(err.message || "Không thể dọn giao dịch nội bộ.", "error");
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
      btn.innerHTML = '<i class="fa-solid fa-spinner fa-spin" aria-hidden="true"></i> Đang quét...';
    }
    try {
      const res = await loadUnmatchedTransactions({ liveScan: true, forceScan: true, silent: true });
      if (res) {
        const sr = res.scan_result || {};
        const st = String(sr.status || "").trim().toLowerCase();
        if (sr.ok === false || sr.success === false || st === "error" || st === "unconfigured" || st === "disabled") {
          C.showToast(sr.error || sr.msg || "Quét Bank API thất bại — xem cảnh báo đỏ.", "error");
        } else if (st === "rate_limited") {
          C.showToast(sr.msg || "Bank API đang tạm chờ giới hạn tần suất.", "warning");
        } else {
          const fetched = Number(sr.fetched_count ?? sr.count ?? 0);
          const saved = Number(sr.new_saved_count ?? 0);
          const matched = Number(sr.matched_count ?? (Array.isArray(sr.matched) ? sr.matched.length : 0));
          C.showToast(
            `Đã quét Bank: API trả ${fetched} GD • lưu mới ${saved} GD • khớp ${matched} đơn.`,
            "success"
          );
        }
      }
    } finally {
      if (btn && btn.isConnected) {
        btn.disabled = false;
        btn.innerHTML = origHtml;
      }
    }
  }

  let gUnmatchedEngineStarted = false;

  function startUnmatchedTicker() {
    if (gUnmatchedTickerTimer) clearInterval(gUnmatchedTickerTimer);
    if (document.hidden) return;
    gUnmatchedTickerTimer = setInterval(() => {
      if (document.hidden) {
        clearInterval(gUnmatchedTickerTimer);
        gUnmatchedTickerTimer = null;
        return;
      }
      if (gUnmatchedIdlePaused || (Date.now() - gUnmatchedLastActivityTs >= UNMATCHED_IDLE_PAUSE_MS)) {
        return;
      }
      updateUnmatchedLastScanLabel();
    }, 1000);
  }

  function stopUnmatchedTimers() {
    if (gUnmatchedTickerTimer) {
      clearInterval(gUnmatchedTickerTimer);
      gUnmatchedTickerTimer = null;
    }
    if (gUnmatchedPollTimer) {
      clearInterval(gUnmatchedPollTimer);
      gUnmatchedPollTimer = null;
    }
  }

  function startUnmatchedLiveEngine() {
    syncUnmatchedLiveUI();
    updateUnmatchedLastScanLabel();
    if (gUnmatchedEngineStarted) return;
    gUnmatchedEngineStarted = true;

    // Ticker 1s cập nhật "Quét lần cuối: Xs trước" (tự tạm dừng khi document.hidden)
    startUnmatchedTicker();

    // Poll 15s (live_scan=1 ở chế độ silent, tự nghỉ sau 10 phút không tương tác)
    if (gUnmatchedPollTimer) clearInterval(gUnmatchedPollTimer);
    gUnmatchedPollTimer = setInterval(() => {
      if (!gUnmatchedLiveEnabled || document.hidden || gUnmatchedInFlight) return;
      if (Date.now() - gUnmatchedLastActivityTs >= UNMATCHED_IDLE_PAUSE_MS) {
        if (!gUnmatchedIdlePaused) {
          gUnmatchedIdlePaused = true;
          syncUnmatchedLiveUI();
        }
        return;
      }
      loadUnmatchedTransactions({ liveScan: true, silent: true });
    }, UNMATCHED_LIVE_INTERVAL_MS);

    // Watchdog phát hiện tương tác trở lại -> tự đánh thức ngay lập tức
    const onUserActivity = () => {
      const now = Date.now();
      const wasPaused = gUnmatchedIdlePaused;
      if (!wasPaused && now - gUnmatchedLastActivityTs < 1000) return;
      gUnmatchedLastActivityTs = now;
      if (wasPaused && gUnmatchedLiveEnabled) {
        gUnmatchedIdlePaused = false;
        syncUnmatchedLiveUI();
        if (!document.hidden) {
          loadUnmatchedTransactions({ liveScan: true, silent: true });
        }
      }
    };
    ["mousemove", "mousedown", "keydown", "touchstart", "click"].forEach((evt) => {
      window.addEventListener(evt, onUserActivity, { passive: true });
    });

    // Tạm dừng khi ẩn tab và quét live_scan=1 ngay khi quay lại tab
    document.addEventListener("visibilitychange", () => {
      if (document.hidden) {
        if (gUnmatchedTickerTimer) {
          clearInterval(gUnmatchedTickerTimer);
          gUnmatchedTickerTimer = null;
        }
        return;
      }
      gUnmatchedLastActivityTs = Date.now();
      updateUnmatchedLastScanLabel();
      startUnmatchedTicker();
      if (gUnmatchedIdlePaused) {
        gUnmatchedIdlePaused = false;
        syncUnmatchedLiveUI();
      }
      if (gUnmatchedLiveEnabled && (Date.now() - gUnmatchedLastFetchTs >= UNMATCHED_LIVE_INTERVAL_MS)) {
        loadUnmatchedTransactions({ liveScan: true, silent: true });
      }
    });

    window.addEventListener("pagehide", stopUnmatchedTimers, { passive: true });
  }

  function refreshAll(options = {}) {
    const tasks = [
      loadUnmatchedTransactions({
        liveScan: Boolean(options.liveScan),
        silent: gUnmatchedLoadedOnce,
      }),
    ];
    if (document.getElementById("mapleDashboardReactRoot") || document.getElementById("statTotalOrders")) {
      tasks.unshift(loadStats(options));
    }
    return Promise.all(tasks);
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

    const btnToggleLive = document.getElementById("btnToggleUnmatchedLive");
    if (btnToggleLive) {
      btnToggleLive.addEventListener("click", () => {
        gUnmatchedLiveEnabled = !gUnmatchedLiveEnabled;
        gUnmatchedIdlePaused = false;
        gUnmatchedLastActivityTs = Date.now();
        syncUnmatchedLiveUI();
        if (gUnmatchedLiveEnabled) {
          C.showToast("Đã bật tự động quét dòng tiền mỗi 45 giây!", "success");
          loadUnmatchedTransactions({ liveScan: true, silent: true });
        } else {
          C.showToast("Đã tạm tắt tự động quét dòng tiền 45 giây.", "info");
        }
      });
    }

    const btnCleanupNoise = document.getElementById("btnCleanupUnmatchedNoise");
    if (btnCleanupNoise) {
      btnCleanupNoise.addEventListener("click", () => cleanupUnmatchedNoise(btnCleanupNoise));
    }

    const unmatchedModal = document.getElementById("unmatchedActionModal");
    if (unmatchedModal) {
      document.getElementById("btnCloseUnmatchedModal")?.addEventListener("click", closeUnmatchedModal);
      unmatchedModal.addEventListener("click", (e) => {
        if (e.target === unmatchedModal) closeUnmatchedModal();
      });
      document.addEventListener("keydown", (e) => {
        if (e.key === "Escape" && !unmatchedModal.hidden) {
          e.preventDefault();
          closeUnmatchedModal();
        }
      });
    }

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
        gUnmatchedFilter = (pill.getAttribute("data-unmatched-filter") || "UNMATCHED").toUpperCase();
        pillRow.querySelectorAll(".status-pill").forEach((el) => {
          const isAct = el === pill;
          el.classList.toggle("active", isAct);
          el.setAttribute("aria-selected", isAct ? "true" : "false");
        });
        if (gUnmatchedFilter === "BANK_LOG") {
          fetchBankLogPage(gBankLogPage, { silent: false }).then(() => {
            renderUnmatchedRows();
          });
        }
        renderUnmatchedRows();
      });
    }
    const prevBankBtn = document.getElementById("btnBankLogPrevPage");
    const nextBankBtn = document.getElementById("btnBankLogNextPage");
    if (prevBankBtn) {
      prevBankBtn.addEventListener("click", () => {
        if (gBankLogPage <= 1) return;
        fetchBankLogPage(gBankLogPage - 1).then(() => renderUnmatchedRows());
      });
    }
    if (nextBankBtn) {
      nextBankBtn.addEventListener("click", () => {
        if (gBankLogPage >= gBankLogTotalPages) return;
        fetchBankLogPage(gBankLogPage + 1).then(() => renderUnmatchedRows());
      });
    }

    const searchUnmatched = document.getElementById("unmatchedSearchInput");
    if (searchUnmatched) {
      searchUnmatched.addEventListener("input", () => {
        clearTimeout(gUnmatchedSearchTimer);
        gUnmatchedSearchTimer = setTimeout(() => {
          renderUnmatchedRows();
          clearTimeout(gUnmatchedServerSearchTimer);
          gUnmatchedServerSearchTimer = setTimeout(reloadCashflowForFilter, 350);
        }, 150);
      });
    }
    const dateFromEl = document.getElementById("cashflowDateFrom");
    const dateToEl = document.getElementById("cashflowDateTo");
    const formatIsoToVnDmy = (isoStr) => {
      const m = String(isoStr || "").trim().match(/^(\d{4})-(\d{2})-(\d{2})$/);
      return m ? `${m[3]}/${m[2]}/${m[1]}` : "";
    };
    const syncVnDateDisplays = () => {
      [
        { el: dateFromEl, prefix: "Từ" },
        { el: dateToEl, prefix: "Đến" },
      ].forEach(({ el, prefix }) => {
        if (!el || !el.id) return;
        const disp = document.querySelector(`[data-vn-date-for="${el.id}"]`);
        if (!disp) return;
        const txtSpan = disp.querySelector("span") || disp;
        const fmt = formatIsoToVnDmy(el.value);
        disp.classList.toggle("is-empty", !fmt);
        txtSpan.textContent = fmt ? `${prefix}: ${fmt}` : `${prefix}: dd/mm/yyyy`;
      });
    };
    [dateFromEl, dateToEl].forEach((el) => {
      if (!el) return;
      el.addEventListener("click", () => {
        if (typeof el.showPicker === "function") {
          try { el.showPicker(); } catch (_) {}
        }
      });
    });
    syncVnDateDisplays();
    const onDateFilterChange = () => {
      syncVnDateDisplays();
      renderUnmatchedRows();
      reloadCashflowForFilter();
    };
    dateFromEl?.addEventListener("change", onDateFilterChange);
    dateToEl?.addEventListener("change", onDateFilterChange);
    document.getElementById("btnClearCashflowFilter")?.addEventListener("click", () => {
      if (searchUnmatched) searchUnmatched.value = "";
      if (dateFromEl) dateFromEl.value = "";
      if (dateToEl) dateToEl.value = "";
      syncVnDateDisplays();
      gUnmatchedFilter = "UNMATCHED";
      document.querySelectorAll("#unmatchedStatusPills .status-pill").forEach((el) => {
        const isAct = (el.getAttribute("data-unmatched-filter") || "").toUpperCase() === "UNMATCHED";
        el.classList.toggle("active", isAct);
        el.setAttribute("aria-selected", isAct ? "true" : "false");
      });
      renderUnmatchedRows();
      reloadCashflowForFilter();
    });

    const tbody = getUnmatchedTbody();
    if (tbody) {
      tbody.addEventListener("input", (e) => {
        const inp = e.target.closest(".match-order-input");
        if (!inp) return;
        const tid = String(inp.getAttribute("data-trans-id") || "");
        if (tid) gUnmatchedDrafts.set(tid, inp.value);
      });

      tbody.addEventListener("click", (e) => {
        const descToggle = e.target.closest('[data-action="toggle-unmatched-desc"]');
        if (descToggle) {
          const tid = String(descToggle.getAttribute("data-trans-id") || "");
          if (tid) {
            if (gUnmatchedExpandedDescs.has(tid)) gUnmatchedExpandedDescs.delete(tid);
            else gUnmatchedExpandedDescs.add(tid);
            renderUnmatchedRows();
          }
          return;
        }

        const fillBtn = e.target.closest('[data-action="fill-suggested-order"]');
        if (fillBtn) {
          const tid = fillBtn.getAttribute("data-trans-id");
          const code = fillBtn.getAttribute("data-suggested") || "";
          if (tid) gUnmatchedDrafts.set(tid, code);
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

        const voucherBtn = e.target.closest('[data-action="open-voucher-modal"]');
        if (voucherBtn && !voucherBtn.disabled) {
          const tid = voucherBtn.getAttribute("data-trans-id");
          if (tid) openVoucherModal(tid, voucherBtn);
          return;
        }

        const ignoreBtn = e.target.closest('[data-action="ignore-transaction"]');
        if (ignoreBtn && !ignoreBtn.disabled) {
          const tid = ignoreBtn.getAttribute("data-trans-id");
          if (tid) ignoreTransaction(tid, ignoreBtn);
          return;
        }

        const restoreBtn = e.target.closest('[data-action="unignore-transaction"]');
        if (restoreBtn && !restoreBtn.disabled) {
          const tid = restoreBtn.getAttribute("data-trans-id");
          if (tid) unignoreTransaction(tid, restoreBtn);
          return;
        }

        const deleteBtn = e.target.closest('[data-action="delete-transaction"]');
        if (deleteBtn && !deleteBtn.disabled) {
          const tid = deleteBtn.getAttribute("data-trans-id");
          if (tid) deleteTransaction(tid, deleteBtn);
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
    startUnmatchedLiveEngine();
    refreshAll();
    try {
      const paMount = document.getElementById("dashPricingAdvisorMount");
      if (paMount && window.DthPricingAdvisor && typeof window.DthPricingAdvisor.loadInto === "function") {
        window.DthPricingAdvisor.loadInto(paMount, { days: 7 });
      }
    } catch (_) {}
  }

  function initCashflow() {
    init();
  }

  C.registerPage("dashboard", init);
  C.registerPage("cashflow", initCashflow);
})();
