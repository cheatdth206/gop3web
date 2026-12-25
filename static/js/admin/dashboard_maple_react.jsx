(function () {
  "use strict";

  const { useState, useEffect, useCallback } = React;
  const DataApi = window.MapleDashboardData;

  function formatVnHeaderClock() {
    try {
      const now = new Date();
      const t = now.toLocaleTimeString("vi-VN", { hour: "2-digit", minute: "2-digit", hour12: false });
      const d = now.toLocaleDateString("vi-VN", { weekday: "short", day: "2-digit", month: "2-digit" });
      return `${t} · ${d}`;
    } catch (_) {
      return "Đang đồng bộ";
    }
  }

  function MapleArcDial({ dial }) {
    const radius = 44;
    const circumference = 2 * Math.PI * radius;
    const maxSweep = circumference * 0.78;
    const clamped = Math.max(0, Math.min(100, Number(dial.pct) || 0));
    const dashOffset = circumference - (maxSweep * clamped) / 100;

    return (
      <div className="flex flex-col items-center">
        <div className="maple-recessed rounded-full w-[120px] h-[120px] flex items-center justify-center relative">
          <svg width="104" height="104" viewBox="0 0 104 104" className="-rotate-90" aria-hidden="true">
            <circle
              cx="52"
              cy="52"
              r={radius}
              fill="none"
              stroke="#DCD5CC"
              strokeWidth="9"
              strokeLinecap="round"
              strokeDasharray={`${maxSweep} ${circumference}`}
              strokeDashoffset="0"
              transform="rotate(126 52 52)"
            />
            <circle
              className="maple-dial-arc"
              cx="52"
              cy="52"
              r={radius}
              fill="none"
              stroke={dial.color}
              strokeWidth="9"
              strokeLinecap="round"
              strokeDasharray={`${circumference}`}
              strokeDashoffset={dashOffset}
              transform="rotate(126 52 52)"
              style={{ transition: "stroke-dashoffset 700ms cubic-bezier(0.22, 1, 0.36, 1)" }}
            />
          </svg>
          <div className="absolute inset-0 flex flex-col items-center justify-center text-center">
            <span className="maple-font-mono text-xl font-semibold text-[#4a4239]">{dial.read}</span>
            <span className="maple-font-body text-[10px] text-[#756a60]">{dial.unit}</span>
          </div>
        </div>
        <p className="maple-font-display font-semibold text-sm text-[#6b6258] mt-3">{dial.label}</p>
      </div>
    );
  }

  function MapleDashboardApp() {
    const [snap, setSnap] = useState(() => (DataApi ? DataApi.readSnapshot() : null));
    const [clock, setClock] = useState(() => formatVnHeaderClock());
    const [cardStates, setCardStates] = useState({
      cash: true,
      voucher: true,
      profit: true,
      visitors: true,
      pending: false,
      wallets: true,
    });
    const [activeAction, setActiveAction] = useState("");

    const syncFromDom = useCallback(() => {
      if (!DataApi) return;
      setSnap(DataApi.readSnapshot());
    }, []);

    useEffect(() => {
      syncFromDom();
      const rootPanel = document.getElementById("panel-dashboard");
      if (!rootPanel || typeof MutationObserver === "undefined") return undefined;
      let raf = 0;
      const observer = new MutationObserver(() => {
        if (raf) return;
        raf = window.requestAnimationFrame(() => {
          raf = 0;
          syncFromDom();
        });
      });
      observer.observe(rootPanel, {
        childList: true,
        subtree: true,
        characterData: true,
        attributes: true,
        attributeFilter: ["class", "hidden"],
      });
      return () => {
        if (raf) window.cancelAnimationFrame(raf);
        observer.disconnect();
      };
    }, [syncFromDom]);

    useEffect(() => {
      const id = window.setInterval(() => setClock(formatVnHeaderClock()), 15000);
      return () => window.clearInterval(id);
    }, []);

    if (!snap || !DataApi) return null;

    const toggleCard = (key) => {
      setCardStates((prev) => ({ ...prev, [key]: !prev[key] }));
    };

    const runQuickAction = (act) => {
      setActiveAction(act.id);
      DataApi.triggerElementClick(act.targetId);
      window.setTimeout(() => setActiveAction(""), 900);
    };

    return (
      <div className="mx-auto max-w-[1380px] mb-8">
        {/* Header Bar */}
        <header className="flex flex-col xl:flex-row xl:items-center xl:justify-between gap-6 mb-8">
          <div className="flex items-center gap-5">
            <div className="maple-raised w-16 h-16 rounded-[20px] flex items-center justify-center shrink-0">
              <i className="fa-solid fa-sliders text-2xl text-[#9a5a0e]" aria-hidden="true"></i>
            </div>
            <div>
              <p className="maple-font-body text-sm tracking-wide text-[#756a60]">Trung tâm điều hành quản trị</p>
              <h2 className="maple-font-display font-bold text-2xl text-[#4a4239] leading-tight m-0">
                Tổng Quan Hệ Thống
              </h2>
              <p className="maple-font-mono text-xs text-[#756a60] mt-0.5">
                {clock} · {snap.lastScanText}
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-3" role="tablist" aria-label="Khung thời gian báo cáo">
            {DataApi.modes.map((m) => {
              const isAct = snap.activePeriod === m.id;
              return (
                <button
                  key={m.id}
                  type="button"
                  role="tab"
                  aria-selected={isAct ? "true" : "false"}
                  onClick={() => DataApi.switchProfitPeriod(m.id)}
                  className={`maple-press maple-font-display font-semibold text-[15px] px-5 sm:px-7 py-3.5 rounded-[20px] flex items-center gap-2.5 ${
                    isAct ? "maple-recessed text-[#9a5a0e]" : "maple-raised text-[#6b6258]"
                  }`}
                >
                  <i className={`fa-solid ${m.icon} text-base`} aria-hidden="true"></i>
                  <span>{m.label}</span>
                </button>
              );
            })}
          </div>
        </header>

        {/* Main 2-Column Split: Bento Left + Energy/Security Aside Right */}
        <div className="grid grid-cols-1 xl:grid-cols-[1fr_360px] gap-7">
          {/* Left Bento Grid */}
          <section aria-label="Chỉ số tài chính và vận hành">
            <div className="flex items-center justify-between mb-5 px-1">
              <h3 className="maple-font-display font-semibold text-lg text-[#4a4239] m-0">
                Bảng Điều Khiển Chính
              </h3>
              <span className="maple-font-body text-sm text-[#756a60]" title="Số đơn toàn hệ thống (không cộng trùng Đơn Quà Tặng)">
                {snap.totalOrders} đơn{snap.giftOrders > 0 ? ` (gồm ${snap.giftOrders} quà)` : ""} · {snap.onlineNow} đang online
              </span>
            </div>

            <div className="grid grid-cols-2 lg:grid-cols-4 gap-6 auto-rows-[176px]">
              {/* Hero 2x2 Card: Cash Revenue & Margins */}
              <article
                className={`${
                  cardStates.cash ? "maple-raised" : "maple-dim"
                } maple-hero-card rounded-[20px] p-6 col-span-2 row-span-2 flex flex-col transition-shadow`}
              >
                <div className="flex items-start justify-between gap-3">
                  <div className="min-w-0">
                    <div className="flex flex-wrap items-center gap-2">
                      <h4 className="maple-font-display font-semibold text-xl text-[#4a4239] m-0">
                        Thực Thu VietQR
                      </h4>
                      <span className="maple-font-body text-[11px] font-semibold px-2.5 py-0.5 rounded-full maple-recessed-sm text-[#9a5a0e]">
                        Kỳ: {snap.activePeriodLabel || "Hôm nay"}
                      </span>
                    </div>
                    <p className="maple-font-body text-xs sm:text-sm text-[#756a60] mt-1">
                      Tổng giá trị đơn gồm voucher: {snap.grossRev} · Cả tháng này: {snap.monthRev}
                    </p>
                  </div>
                  <button
                    type="button"
                    onClick={() => toggleCard("cash")}
                    aria-label="Bật hoặc thu gọn nổi khối thẻ Thực Thu VietQR"
                    className={`maple-press w-14 h-14 rounded-[20px] flex items-center justify-center shrink-0 ${
                      cardStates.cash ? "maple-glow-amber" : "maple-raised-sm"
                    }`}
                  >
                    <i
                      className={`fa-${cardStates.cash ? "solid" : "regular"} fa-money-bill-trend-up text-xl ${
                        cardStates.cash ? "text-[#9a5a0e]" : "maple-ink-mute"
                      }`}
                      aria-hidden="true"
                    ></i>
                  </button>
                </div>

                <div className="maple-hero-mid-strip">
                  <div className="maple-hero-mini">
                    <p className="maple-font-body text-[11px] text-[#756a60] m-0">Lãi ròng ({snap.activePeriodLabel || "Hôm nay"})</p>
                    <p className="maple-font-mono text-base font-semibold text-[#4a4239] m-0 maple-kpi-money">{snap.todayProfit}</p>
                  </div>
                  <div className="maple-hero-mini">
                    <p className="maple-font-body text-[11px] text-[#756a60] m-0">Đơn chờ TT / Tổng (Toàn thời gian)</p>
                    <p className="maple-font-mono text-base font-semibold text-[#4a4239] m-0 truncate">{snap.pendingOrders} / {snap.totalOrders}</p>
                  </div>
                </div>

                <div className="flex flex-col justify-between gap-4">
                  <div>
                    <p className="maple-font-body text-xs text-[#756a60] mb-1">Tiền mặt thực nhận</p>
                    <p className="maple-font-mono text-2xl sm:text-3xl font-semibold text-[#4a4239] m-0 maple-kpi-money">
                      {snap.cashRev}
                    </p>
                  </div>
                  <div className="w-full maple-progress-block">
                    <div className="flex justify-between maple-font-body text-xs text-[#756a60] mb-1.5">
                      <span>Biên lãi ròng / tiền mặt</span>
                      <span className="maple-font-mono text-[#9a5a0e]">{snap.marginKnown ? snap.marginPct + "%" : "Chưa rõ"}</span>
                    </div>
                    <div className="maple-recessed-sm h-4 rounded-full p-1">
                      <div
                        className="h-full rounded-full maple-bar-warn transition-all duration-500"
                        style={{ width: `${snap.marginBarPct}%` }}
                      ></div>
                    </div>
                    <div className="flex justify-between maple-font-body text-xs text-[#756a60] mt-3 mb-1.5">
                      <span>Tỷ lệ chốt đơn (Tháng này)</span>
                      <span className="maple-font-mono text-[#4f7c3c]">{snap.dials[3].read}%</span>
                    </div>
                    <div className="maple-recessed-sm h-4 rounded-full p-1">
                      <div
                        className="h-full rounded-full maple-bar-ok transition-all duration-500"
                        style={{ width: `${snap.dials[3].pct}%` }}
                      ></div>
                    </div>
                  </div>
                </div>
              </article>

              {/* 1x1 Card: Net Profit */}
              <article
                className={`${
                  cardStates.profit ? "maple-raised" : "maple-dim"
                } rounded-[20px] p-5 flex flex-col`}
              >
                <div className="flex items-start justify-between gap-2">
                  <h4 className="maple-card-title maple-font-display font-semibold text-base text-[#4a4239] m-0 whitespace-nowrap">Lãi Ròng</h4>
                  <button
                    type="button"
                    onClick={() => toggleCard("profit")}
                    aria-label="Đổi trạng thái thẻ Lãi Ròng"
                    className={`maple-press w-10 h-10 rounded-[14px] flex items-center justify-center shrink-0 ${
                      cardStates.profit ? "maple-glow-sage" : "maple-raised-sm"
                    }`}
                  >
                    <i
                      className={`fa-solid fa-gem text-base ${
                        cardStates.profit ? "text-[#4f7c3c]" : "maple-ink-mute"
                      }`}
                      aria-hidden="true"
                    ></i>
                  </button>
                </div>
                <div className="mt-auto">
                  <p className="maple-font-mono text-xl font-semibold text-[#4a4239] m-0 maple-kpi-money" title={snap.todayProfit}>
                    {snap.todayProfit}
                  </p>
                  {snap.unknownCostOrders > 0 && (
                    <a
                      href="#dashPendingQueue"
                      className="maple-cost-badge"
                      onClick={(e) => {
                        e.preventDefault();
                        DataApi.openUnknownCostOrders();
                      }}
                    >
                      {snap.unknownCostOrders} đơn chưa có giá vốn
                    </a>
                  )}
                  <p className="maple-font-body text-xs text-[#756a60] mt-0.5" title={snap.refundedCostNote || undefined}>
                    Vốn: {snap.todayCost}
                    {snap.refundedCostNote && <span className="block maple-tone-warn">{snap.refundedCostNote}</span>}
                  </p>
                </div>
              </article>

              {/* 1x1 Card: Voucher Spend */}
              <article
                className={`${
                  cardStates.voucher ? "maple-raised" : "maple-dim"
                } rounded-[20px] p-5 flex flex-col`}
              >
                <div className="flex items-start justify-between gap-2">
                  <h4 className="maple-font-display font-semibold text-base text-[#4a4239] m-0">Voucher</h4>
                  <button
                    type="button"
                    onClick={() => toggleCard("voucher")}
                    aria-label="Đổi trạng thái thẻ Voucher"
                    className={`maple-press w-11 h-11 rounded-[16px] flex items-center justify-center shrink-0 ${
                      cardStates.voucher ? "maple-glow-amber" : "maple-raised-sm"
                    }`}
                  >
                    <i
                      className={`fa-solid fa-ticket text-base ${
                        cardStates.voucher ? "text-[#9a5a0e]" : "maple-ink-mute"
                      }`}
                      aria-hidden="true"
                    ></i>
                  </button>
                </div>
                <div className="mt-auto">
                  <p className="maple-font-mono text-xl font-semibold text-[#4a4239] m-0 truncate">
                    {snap.voucherRev}
                  </p>
                  <p className="maple-font-body text-xs text-[#756a60] mt-0.5">Hoàn tiền đã tiêu</p>
                </div>
              </article>

              {/* Wide 2x1 Card: Partner Wallets */}
              <article
                className={`${
                  cardStates.wallets ? "maple-raised" : "maple-dim"
                } rounded-[20px] p-5 col-span-2 flex flex-col`}
              >
                <div className="flex items-start justify-between">
                  <div>
                    <h4 className="maple-font-display font-semibold text-base text-[#4a4239] m-0">
                      Số Dư Ví Web Mẹ
                    </h4>
                    <p className="maple-wallet-status-line maple-font-body text-xs text-[#756a60] mt-0.5 flex flex-wrap items-center gap-x-1.5 gap-y-0.5">
                      <span className="maple-wallet-status-chip whitespace-nowrap">AutoNhanh: {snap.anStatus}</span>
                      <span aria-hidden="true">·</span>
                      <span className="maple-wallet-status-chip whitespace-nowrap">TangTim: {snap.ttStatus}</span>
                    </p>
                  </div>
                  <button
                    type="button"
                    onClick={() => DataApi.triggerElementClick("btnRefreshMotherBalance")}
                    aria-label="Kiểm tra lại số dư AutoNhanh"
                    className="maple-press w-11 h-11 rounded-[16px] maple-glow-amber flex items-center justify-center shrink-0"
                  >
                    <i className="fa-solid fa-wallet text-base text-[#9a5a0e]" aria-hidden="true"></i>
                  </button>
                </div>
                <div className="mt-auto grid grid-cols-2 gap-4">
                  <div>
                    <p className="maple-font-body text-[11px] text-[#756a60] m-0">AutoNhanh (Xu)</p>
                    <p className="maple-font-mono text-lg font-semibold text-[#4a4239] m-0 truncate">{snap.balAn}</p>
                  </div>
                  <div>
                    <p className="maple-font-body text-[11px] text-[#756a60] m-0">TangTim MXH</p>
                    <p className="maple-font-mono text-lg font-semibold text-[#4a4239] m-0 truncate">{snap.balTt}</p>
                  </div>
                </div>
              </article>

              {/* 1x1 Card: Monthly Visitors */}
              <article
                className={`${
                  cardStates.visitors ? "maple-raised" : "maple-dim"
                } rounded-[20px] p-5 flex flex-col`}
              >
                <div className="flex items-start justify-between gap-2">
                  <h4 className="maple-font-display font-semibold text-base text-[#4a4239] m-0">Khách Tháng</h4>
                  <button
                    type="button"
                    onClick={() => toggleCard("visitors")}
                    aria-label="Đổi trạng thái thẻ Khách Tháng"
                    className={`maple-press w-11 h-11 rounded-[16px] flex items-center justify-center shrink-0 ${
                      cardStates.visitors ? "maple-glow-sage" : "maple-raised-sm"
                    }`}
                  >
                    <i
                      className={`fa-solid fa-users text-base ${
                        cardStates.visitors ? "text-[#4f7c3c]" : "maple-ink-mute"
                      }`}
                      aria-hidden="true"
                    ></i>
                  </button>
                </div>
                <div className="mt-auto">
                  <p className="maple-font-mono text-2xl font-semibold text-[#4a4239] m-0">{snap.monthVisitors}</p>
                  <p className="maple-font-body text-xs text-[#756a60] mt-0.5">
                    {snap.onlineNow} đang online
                  </p>
                </div>
              </article>

              {/* 1x1 Card: Pending Orders */}
              <article
                className={`${
                  cardStates.pending ? "maple-raised" : "maple-dim"
                } rounded-[20px] p-4 xl:p-5 flex flex-col min-w-0`}
              >
                <div className="flex items-center justify-between gap-1.5">
                  <h4 className="maple-card-title maple-font-display font-semibold text-sm xl:text-[15px] text-[#6b6258] m-0 whitespace-nowrap leading-tight">Đơn Chờ TT</h4>
                  <button
                    type="button"
                    onClick={() => toggleCard("pending")}
                    aria-label="Đổi trạng thái thẻ Đơn Chờ Thanh Toán"
                    className={`maple-press w-9 h-9 rounded-[12px] flex items-center justify-center shrink-0 ${
                      cardStates.pending ? "maple-glow-amber" : "maple-raised-sm"
                    }`}
                  >
                    <i
                      className={`fa-regular fa-clock text-sm ${
                        cardStates.pending ? "text-[#9a5a0e]" : "maple-ink-mute"
                      }`}
                      aria-hidden="true"
                    ></i>
                  </button>
                </div>
                <div className="mt-auto min-w-0">
                  <p className="maple-font-mono text-2xl font-semibold text-[#4a4239] m-0">{snap.pendingOrders}</p>
                  <p className="maple-font-body text-[11px] leading-snug text-[#756a60] mt-1 break-words" title={snap.totalOrdersNote || `Tổng ${snap.totalOrders} đơn`}>{snap.totalOrdersNote || `Tổng ${snap.totalOrders} đơn`}</p>
                </div>
              </article>

              {/* Wide 4x1 Card: Quick Actions */}
              <article className="maple-raised maple-quick-actions-card rounded-[20px] p-5 col-span-2 flex flex-col">
                <div className="flex items-center justify-between mb-3">
                  <h4 className="maple-font-display font-semibold text-base text-[#4a4239] m-0">Thao Tác Nhanh</h4>
                  <span className="maple-font-body text-xs text-[#756a60]">chạm để thực thi</span>
                </div>
                <div className="mt-auto grid grid-cols-3 gap-3 maple-quick-actions-grid">
                  {DataApi.quickActions.map((act) => {
                    const isPressed = activeAction === act.id;
                    return (
                      <button
                        key={act.id}
                        type="button"
                        onClick={() => runQuickAction(act)}
                        className={`maple-press ${
                          isPressed ? "maple-recessed-sm" : "maple-raised-sm"
                        } rounded-[16px] py-3 px-2 flex flex-col items-center gap-1.5`}
                      >
                        <i className={`fa-solid ${act.icon} text-lg`} style={{ color: act.color }} aria-hidden="true"></i>
                        <span className="maple-font-body text-xs font-semibold text-[#5A5048]">{act.label}</span>
                      </button>
                    );
                  })}
                </div>
              </article>
            </div>
          </section>

          {/* Right Aside: 4 SVG Dials + System Health */}
          <aside className="flex flex-col gap-7" aria-label="Hiệu suất và an toàn hệ thống">
            <div className="maple-raised rounded-[20px] p-6">
              <h3 className="maple-font-display font-semibold text-lg text-[#4a4239] mb-5 mt-0">
                Hiệu Suất Hệ Thống
              </h3>
              <div className="grid grid-cols-2 gap-5">
                {snap.dials.map((dial) => (
                  <MapleArcDial key={dial.id} dial={dial} />
                ))}
              </div>
            </div>

            <div className="maple-raised rounded-[20px] p-6">
              <div className="flex items-center justify-between mb-5">
                <h3 className="maple-font-display font-semibold text-lg text-[#4a4239] m-0">Giám Sát</h3>
                <span
                  className={`maple-font-body text-xs px-3 py-1 rounded-full maple-recessed-sm font-semibold ${
                    snap.hasBankErr
                      ? "maple-tone-err"
                      : snap.bankScanMissing || snap.hasLowBalAlert || snap.walletsUnchecked
                        ? "maple-tone-warn"
                        : "maple-tone-ok"
                  }`}
                >
                  {snap.bankScanStale
                    ? "NGỪNG QUÉT (>10P)"
                    : snap.hasBankErr
                      ? "CẦN XỬ LÝ"
                      : snap.bankScanMissing
                        ? "CHƯA CÓ NHỊP QUÉT"
                        : snap.hasLowBalAlert
                          ? "CẦN XỬ LÝ"
                          : snap.walletsUnchecked
                            ? "CHƯA KIỂM TRA VÍ"
                            : "ỔN ĐỊNH"}
                </span>
              </div>

              <div className="flex flex-col gap-4">
                <a href="#unmatchedScanStatusBanner" className="flex items-center gap-4 group">
                  <div className="maple-recessed-sm w-12 h-12 rounded-[16px] flex items-center justify-center shrink-0">
                    <i
                      className={`fa-solid fa-building-columns ${
                        snap.hasBankErr
                          ? "maple-tone-err"
                          : snap.bankScanMissing
                            ? "maple-tone-warn"
                            : "maple-tone-ok"
                      }`}
                      aria-hidden="true"
                    ></i>
                  </div>
                  <div className="flex-1 min-w-0">
                    <p className="maple-font-display font-semibold text-sm text-[#4a4239] m-0">Cổng Quét Bank</p>
                    <p
                      className={`maple-font-body text-xs m-0 truncate ${
                        snap.bankScanMissing ? "maple-tone-warn font-semibold" : "text-[#756a60]"
                      }`}
                    >
                      {snap.lastScanText}
                    </p>
                  </div>
                  <i
                    className={`fa-solid ${
                      snap.hasBankErr
                        ? "fa-triangle-exclamation maple-tone-err"
                        : snap.bankScanMissing
                          ? "fa-circle-exclamation maple-tone-warn"
                          : "fa-check maple-tone-ok"
                    }`}
                    aria-hidden="true"
                  ></i>
                </a>

                <a href="/admin/cashflow" className="flex items-center gap-4 group">
                  <div className="maple-recessed-sm w-12 h-12 rounded-[16px] flex items-center justify-center shrink-0">
                    <i className="fa-solid fa-inbox maple-ink-info" aria-hidden="true"></i>
                  </div>
                  <div className="flex-1 min-w-0">
                    <p className="maple-font-display font-semibold text-sm text-[#4a4239] m-0">Dòng Tiền Chờ</p>
                    <p className="maple-font-body text-xs text-[#756a60] m-0">{snap.unmatchedCount}</p>
                  </div>
                  <i className="fa-solid fa-arrow-right text-xs text-[#756a60]" aria-hidden="true"></i>
                </a>

                <a href="/admin/settings#sec-balance" className="flex items-center gap-4 group">
                  <div className="maple-recessed-sm w-12 h-12 rounded-[16px] flex items-center justify-center shrink-0">
                    <i
                      className={`fa-solid fa-shield-halved ${
                        snap.hasLowBalAlert
                          ? "maple-tone-err"
                          : snap.walletsUnchecked
                            ? "maple-tone-warn"
                            : "text-[#4f7c3c]"
                      }`}
                      aria-hidden="true"
                    ></i>
                  </div>
                  <div className="flex-1 min-w-0">
                    <p className="maple-font-display font-semibold text-sm text-[#4a4239] m-0">Số Dư Web Mẹ</p>
                    <p
                      className={`maple-font-body text-xs m-0 ${
                        snap.hasLowBalAlert
                          ? "maple-tone-err font-semibold"
                          : snap.walletsUnchecked
                            ? "maple-tone-warn font-semibold"
                            : "text-[#756a60]"
                      }`}
                    >
                      {snap.hasLowBalAlert
                        ? "Dưới ngưỡng cảnh báo"
                        : snap.walletsUnchecked
                          ? "Chưa kiểm tra số dư"
                          : "Đang đủ vốn"}
                    </p>
                  </div>
                  <i
                    className={`fa-solid ${
                      snap.hasLowBalAlert
                        ? "fa-triangle-exclamation maple-tone-err"
                        : snap.walletsUnchecked
                          ? "fa-circle-exclamation maple-tone-warn"
                          : "fa-check text-[#4f7c3c]"
                    }`}
                    aria-hidden="true"
                  ></i>
                </a>
              </div>
            </div>
          </aside>
        </div>
      </div>
    );
  }

  function mountMapleDashboard() {
    const mountEl = document.getElementById("mapleDashboardReactRoot");
    if (!mountEl || !window.React || !window.ReactDOM) return;
    if (typeof window.ReactDOM.createRoot === "function") {
      window.ReactDOM.createRoot(mountEl).render(<MapleDashboardApp />);
    } else if (typeof window.ReactDOM.render === "function") {
      window.ReactDOM.render(<MapleDashboardApp />, mountEl);
    }
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", mountMapleDashboard);
  } else {
    mountMapleDashboard();
  }
})();
