/* ==========================================================================
   DTH SERVICES — Pay-For-Me (/pay/<token>) Live Payment Polling & Copy UX
   ========================================================================== */
(function () {
  "use strict";

  const POLL_INTERVAL_MS = 5000;

  let gState = null;
  let gClockOffsetMs = 0;
  let gPollTimer = null;
  let gCountdownTimer = null;
  let gInFlight = false;
  let gToastTimer = null;

  function $(id) {
    return document.getElementById(id);
  }

  function showToast(msg) {
    const el = $("pfmToast");
    if (!el || !msg) return;
    el.textContent = String(msg);
    el.hidden = false;
    el.classList.add("is-visible");
    if (gToastTimer) clearTimeout(gToastTimer);
    gToastTimer = setTimeout(() => {
      el.classList.remove("is-visible");
      setTimeout(() => {
        if (!el.classList.contains("is-visible")) el.hidden = true;
      }, 220);
    }, 2600);
  }

  async function copyTextSafe(text, label) {
    const val = String(text ?? "").trim();
    if (!val) return false;
    try {
      if (navigator.clipboard && typeof navigator.clipboard.writeText === "function") {
        await navigator.clipboard.writeText(val);
      } else {
        throw new Error("no-clipboard");
      }
      showToast(`Đã sao chép ${label || "thông tin"}!`);
      return true;
    } catch (_) {
      try {
        const ta = document.createElement("textarea");
        ta.value = val;
        ta.setAttribute("readonly", "readonly");
        ta.style.cssText = "position:fixed;left:-9999px;top:-9999px;opacity:0;";
        document.body.appendChild(ta);
        ta.select();
        document.execCommand("copy");
        ta.remove();
        showToast(`Đã sao chép ${label || "thông tin"}!`);
        return true;
      } catch (_err) {
        showToast("Không thể sao chép tự động, vui lòng giữ để chọn.");
        return false;
      }
    }
  }

  function syncClockOffset(serverTimeIso) {
    if (!serverTimeIso) return;
    const srvMs = Date.parse(String(serverTimeIso));
    if (!Number.isNaN(srvMs)) {
      gClockOffsetMs = srvMs - Date.now();
    }
  }

  function stopPollingAndTimer() {
    if (gPollTimer) {
      clearInterval(gPollTimer);
      gPollTimer = null;
    }
    if (gCountdownTimer) {
      clearInterval(gCountdownTimer);
      gCountdownTimer = null;
    }
  }

  function renderView(state) {
    if (!state || typeof state !== "object") return;
    gState = state;
    syncClockOffset(state.server_time_iso);

    const pill = $("pfmStatusPill");
    const qrSec = $("pfmQrSection");
    const paidSec = $("pfmPaidSection");
    const expSec = $("pfmExpiredSection");
    const countdownWrap = $("pfmCountdownWrap");

    const isPaid = Boolean(state.is_paid);
    const isExpired = !isPaid && Boolean(state.is_expired);

    if (pill) {
      pill.classList.remove("is-paid", "is-expired", "is-pending");
      if (isPaid) {
        pill.classList.add("is-paid");
        pill.innerHTML = '<i class="fa-solid fa-circle-check" aria-hidden="true"></i> Đã thanh toán thành công';
      } else if (isExpired) {
        pill.classList.add("is-expired");
        pill.innerHTML = '<i class="fa-solid fa-clock" aria-hidden="true"></i> Đơn đã hết hạn';
      } else {
        pill.classList.add("is-pending");
        pill.innerHTML = '<i class="fa-solid fa-hourglass-half" aria-hidden="true"></i> Đang chờ thanh toán';
      }
    }

    if (qrSec) qrSec.hidden = isPaid || isExpired;
    if (paidSec) paidSec.hidden = !isPaid;
    if (expSec) expSec.hidden = isPaid || !isExpired;
    if (countdownWrap) countdownWrap.hidden = isPaid || isExpired || !state.expires_at_iso;

    if (isPaid || isExpired) {
      stopPollingAndTimer();
    }
  }

  function tickCountdown() {
    if (!gState || gState.is_paid || gState.is_expired || !gState.expires_at_iso) return;
    const expMs = Date.parse(String(gState.expires_at_iso));
    if (Number.isNaN(expMs)) return;

    const nowMs = Date.now() + gClockOffsetMs;
    const remSec = Math.max(0, Math.floor((expMs - nowMs) / 1000));
    const el = $("pfmCountdown");
    if (el) {
      const mm = String(Math.floor(remSec / 60)).padStart(2, "0");
      const ss = String(remSec % 60).padStart(2, "0");
      el.textContent = `${mm}:${ss}`;
    }

    if (remSec <= 0) {
      pollStatus({ manual: false });
    }
  }

  async function pollStatus(options = {}) {
    if (!gState || !gState.token) return;
    if (gState.is_paid || gState.is_expired) return;
    if (gInFlight && !options.manual) return;
    if (!options.manual && document.hidden) return;

    const btn = options.manual ? $("btnPfmCheckNow") : null;
    const origHtml = btn ? btn.innerHTML : "";
    if (btn) {
      btn.disabled = true;
      btn.innerHTML = '<i class="fa-solid fa-spinner fa-spin" aria-hidden="true"></i> <span>Đang kiểm tra giao dịch...</span>';
    }

    gInFlight = true;
    try {
      const res = await fetch(`/api/pay-for-me/${encodeURIComponent(gState.token)}/status`, {
        method: "GET",
        cache: "no-store",
        headers: { Accept: "application/json" },
      });
      if (!res.ok) return;
      const data = await res.json();
      if (data && data.ok) {
        const wasPaid = Boolean(gState.is_paid);
        renderView(data);
        if (!wasPaid && data.is_paid) {
          showToast("Đã xác nhận thanh toán hộ thành công!");
        } else if (options.manual && !data.is_paid && !data.is_expired) {
          showToast("Chưa thấy giao dịch vào. Hệ thống vẫn đang tiếp tục tự động kiểm tra!");
        }
      }
    } catch (_) {
      if (options.manual) {
        showToast("Không thể kết nối máy chủ lúc này, vui lòng thử lại sau vài giây.");
      }
    } finally {
      gInFlight = false;
      if (btn && btn.isConnected) {
        btn.disabled = false;
        btn.innerHTML = origHtml;
      }
    }
  }

  function init() {
    const dataEl = $("pfmInitialData");
    if (!dataEl) return;
    try {
      gState = JSON.parse(dataEl.textContent || "{}");
    } catch (_) {
      return;
    }

    renderView(gState);
    tickCountdown();

    document.addEventListener("click", (e) => {
      const copyBtn = e.target.closest("[data-pfm-copy]");
      if (copyBtn) {
        const val = copyBtn.getAttribute("data-pfm-copy") || "";
        const lbl = copyBtn.getAttribute("data-pfm-copy-label") || "nội dung";
        copyTextSafe(val, lbl).then((ok) => {
          if (!ok) return;
          const span = copyBtn.querySelector("span");
          if (span) {
            const prev = span.textContent;
            span.textContent = "Đã chép";
            setTimeout(() => {
              if (span.isConnected) span.textContent = prev;
            }, 1500);
          }
        });
      }
    });

    const btnCheck = $("btnPfmCheckNow");
    if (btnCheck) {
      btnCheck.addEventListener("click", () => pollStatus({ manual: true }));
    }

    if (!gState.is_paid && !gState.is_expired) {
      gCountdownTimer = setInterval(() => {
        if (document.hidden) return;
        tickCountdown();
      }, 1000);
      gPollTimer = setInterval(() => {
        if (document.hidden) return;
        pollStatus({ manual: false });
      }, POLL_INTERVAL_MS);

      document.addEventListener("visibilitychange", () => {
        if (!document.hidden && gState && !gState.is_paid && !gState.is_expired) {
          tickCountdown();
          pollStatus({ manual: false });
        }
      });
    }

    window.addEventListener("pagehide", stopPollingAndTimer);
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
