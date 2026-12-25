(function () {
  "use strict";

  function readElText(id, fallback) {
    const el = document.getElementById(id);
    const val = el ? String(el.textContent || "").trim() : "";
    return val || fallback;
  }

  function parseFirstNumber(text) {
    const cleaned = String(text || "").replace(/[^\d.,-]/g, "").replace(/\./g, "").replace(",", ".");
    const num = parseFloat(cleaned);
    return Number.isFinite(num) ? num : 0;
  }

  function parsePercentage(text) {
    const match = String(text || "").match(/-?\d+(?:[.,]\d+)?/);
    return match ? Number(match[0].replace(",", ".")) : 0;
  }

  function clampPct(val) {
    const n = Number(val);
    if (!Number.isFinite(n)) return 0;
    return Math.max(0, Math.min(100, n));
  }

  function readAdminDashboardSnapshot() {
    const cashRev = readElText("statCashRev", "0đ");
    const grossRev = readElText("statGrossRev", "0đ");
    const monthRev = readElText("statMonthRev", "0đ");
    const voucherRev = readElText("statVoucherRev", "0đ");
    const todayProfit = readElText("statTodayProfit", "0đ");
    const todayCost = readElText("statTodayCost", "0đ");
    const unknownCostOrders = Math.max(0, parseInt(readElText("statUnknownCostOrders", "0"), 10) || 0);
    const marginText = readElText("statTodayMarginPct", "Biên lãi: 0%");
    const marginKnown = /%/.test(marginText);
    const marginPct = marginKnown ? parsePercentage(marginText) : 0;
    const refundedCostNote = readElText("statRefundedPartnerCost", "");

    const monthVisitors = readElText("statMonthUniqueVisitors", "…");
    const onlineNow = readElText("statOnlineNow", "…");
    const totalOrders = readElText("statTotalOrders", "…");
    const pendingOrders = readElText("statPendingOrders", "…");
    const giftOrders = Math.max(0, Math.round(parseFirstNumber(readElText("badgeCountGifts", "0"))));
    const isOrdersLoading = totalOrders === "…" || /đang tải/i.test(totalOrders);
    const totalOrdersNum = Math.max(0, Math.round(parseFirstNumber(totalOrders)));
    const totalOrdersNote = isOrdersLoading
      ? "Đang tải số đơn…"
      : (giftOrders > 0
          // Gift orders are already part of the total (see the title of #statTotalOrders).
          ? `Tổng ${totalOrdersNum} đơn = ${Math.max(0, totalOrdersNum - giftOrders)} mua + ${giftOrders} quà`
          : `Tổng ${totalOrdersNum} đơn`);
    const returningPctText = readElText("trMetricReturningPct", "0%");
    const conversionPctText = readElText("trMetricConversionRate", "0%");

    const balAn = readElText("balAutoNhanh", "—");
    const balTt = readElText("balTangTim", "—");
    const anStatus = readElText("anWalletStatusPill", "Chưa kiểm tra");
    const ttStatus = readElText("ttWalletStatusPill", "Chưa kiểm tra");
    const isWalletValUnchecked = (v) => !v || v === "—" || v === "-" || /chưa kiểm tra|đang tải/i.test(String(v));

    const unmatchedCount = readElText("unmatchedCountBadge", "Đang tải…");
    const rawScanText = readElText("unmatchedLastScanText", "Quét lần cuối: —");
    const scanBanner = document.getElementById("unmatchedScanStatusBanner");
    let hasBankErr = Boolean(
      scanBanner && !scanBanner.hidden && scanBanner.classList.contains("is-error")
    );
    let bankScanMissing = false;
    let bankScanStale = false;
    let bankScanState = hasBankErr ? "error" : "ok";
    // Phân biệt rõ: chưa có nhịp quét (cảnh báo vàng) vs lỗi/ngừng quét >10p (cảnh báo đỏ).
    let lastScanText = rawScanText;
    const scanMinMatch = rawScanText.match(/(\d+)\s*p\b/);
    if (!hasBankErr && /—\s*$/.test(rawScanText)) {
      bankScanMissing = true;
      bankScanState = "empty";
      lastScanText = "CHƯA CÓ NHỊP QUÉT";
    } else if (scanMinMatch && Number(scanMinMatch[1]) >= 10) {
      hasBankErr = true;
      bankScanStale = true;
      bankScanState = "stale";
      lastScanText = "NGỪNG QUÉT (>10P) — " + rawScanText.replace(/^Quét lần cuối:\s*/, "");
    }
    const lowBalBanner = document.getElementById("dashLowBalanceBanner");
    const hasLowBalAlert = Boolean(lowBalBanner && !lowBalBanner.hidden);
    const walletsUnchecked = Boolean(
      !hasLowBalAlert && (
        isWalletValUnchecked(balAn) ||
        isWalletValUnchecked(balTt) ||
        /chưa kiểm tra/i.test(anStatus) ||
        /chưa kiểm tra/i.test(ttStatus)
      )
    );

    const activePeriodBtn = document.querySelector("#dashProfitPeriodTabs .status-pill.active");
    const activePeriod = activePeriodBtn
      ? String(activePeriodBtn.getAttribute("data-profit-period") || "today")
      : "today";
    const periodLabelMap = { today: "Hôm nay", month: "Tháng này", all_time: "Toàn thời gian" };
    const activePeriodLabel = periodLabelMap[activePeriod] || "Hôm nay";

    const onlineNum = parseFirstNumber(onlineNow);
    const returningPct = parsePercentage(returningPctText);
    const conversionPct = parsePercentage(conversionPctText);
    const onlineGaugePct = clampPct(onlineNum > 0 ? Math.min(100, Math.max(12, onlineNum * 4)) : 0);

    return {
      activePeriod,
      activePeriodLabel,
      cashRev,
      grossRev,
      monthRev,
      voucherRev,
      todayProfit,
      todayCost,
      unknownCostOrders,
      marginPct,
      marginBarPct: clampPct(marginPct),
      marginKnown,
      refundedCostNote,
      monthVisitors,
      onlineNow,
      totalOrders,
      totalOrdersNote,
      pendingOrders,
      giftOrders,
      balAn,
      balTt,
      anStatus,
      ttStatus,
      walletsUnchecked,
      unmatchedCount,
      lastScanText,
      hasBankErr,
      bankScanMissing,
      bankScanStale,
      bankScanState,
      hasLowBalAlert,
      dials: [
        {
          id: "online",
          label: "Đang Online",
          read: onlineNow,
          unit: "khách",
          pct: onlineGaugePct,
          color: "#6459DB",
        },
        {
          id: "margin",
          label: "Biên Lãi",
          read: marginKnown ? `${marginPct}` : "—",
          unit: "%",
          pct: clampPct(marginPct),
          color: "#FF3D9A",
        },
        {
          id: "returning",
          label: "Quay Lại",
          read: `${returningPct}`,
          unit: "%",
          pct: clampPct(returningPct),
          color: "#1674E6",
        },
        {
          id: "conversion",
          label: "Chốt Đơn",
          read: `${conversionPct}`,
          unit: "%",
          pct: clampPct(conversionPct),
          color: "#2ED3B7",
        },
      ],
    };
  }

  function triggerElementClick(id) {
    const el = document.getElementById(id);
    if (el) el.click();
  }

  function switchProfitPeriod(period) {
    const btn = document.querySelector(`#dashProfitPeriodTabs [data-profit-period="${period}"]`);
    if (btn) btn.click();
  }

  function openUnknownCostOrders() {
    const chip = document.querySelector('#dashPendingQueue [data-pending-status="COST_UNKNOWN"]');
    if (!chip) return;
    chip.click();
    document.getElementById("dashPendingQueue").scrollIntoView({ block: "start" });
    chip.focus({ preventScroll: true });
  }

  window.MapleDashboardData = {
    openUnknownCostOrders,
    readSnapshot: readAdminDashboardSnapshot,
    triggerElementClick,
    switchProfitPeriod,
    modes: [
      { id: "today", label: "Hôm Nay", icon: "fa-sun" },
      { id: "month", label: "Tháng Này", icon: "fa-calendar-days" },
      { id: "all_time", label: "Toàn Thời Gian", icon: "fa-infinity" },
    ],
    quickActions: [
      { id: "scan", label: "Quét Bank", icon: "fa-building-columns", color: "#6459DB", targetId: "btnDashQuickScanBank" },
      { id: "sync", label: "Đồng Bộ MXH", icon: "fa-arrows-rotate", color: "#1674E6", targetId: "btnDashSyncAllMxh" },
      { id: "reload", label: "Làm Mới", icon: "fa-rotate", color: "#2ED3B7", targetId: "btnDashReloadAll" },
    ],
  };
})();
