(() => {
  "use strict";

  // Capture early beforeinstallprompt on all public subpages before lazy/deferred PWA widgets init
  if (!window.__dthBipBound) {
    window.__dthBipBound = true;
    window.addEventListener("beforeinstallprompt", (event) => {
      event.preventDefault();
      window.__dthDeferredInstallPrompt = event;
    });
  }

  const TOPUP_MIN = 10000;
  const TOPUP_MAX = 50000000;

  function escapeHtml(val) {
    return String(val == null ? "" : val)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function formatVnd(amount) {
    const n = Number(amount) || 0;
    return n.toLocaleString("vi-VN") + "đ";
  }

  // B3. Shared Order Status Badge + Timeline (5 canonical states)
  const STATUS_META = {
    pending: { key: "pending", label: "Chờ thanh toán", stepIndex: 0 },
    paid: { key: "paid", label: "Đã thanh toán", stepIndex: 1 },
    processing: { key: "processing", label: "Đang xử lý", stepIndex: 2 },
    completed: { key: "completed", label: "Hoàn tất", stepIndex: 3 },
    cancelled: { key: "cancelled", label: "Đã hủy", stepIndex: -1 },
  };

  function normalizeStatus(raw) {
    const up = String(raw || "").trim().toUpperCase();
    if (["COMPLETED", "DONE", "SUCCESS"].includes(up)) return "completed";
    if (["CANCELLED", "CANCELED", "FAILED", "EXPIRED", "REFUNDED"].includes(up)) return "cancelled";
    if (["PROCESSING", "DISPATCHING", "IN_PROGRESS", "MANUAL_REVIEW", "WAITING_GIFT_CLAIM"].includes(up)) return "processing";
    if (["PAID"].includes(up)) return "paid";
    return "pending";
  }

  function renderBadge(rawStatus) {
    const key = normalizeStatus(rawStatus);
    const meta = STATUS_META[key];
    return `<span class="dth-status-badge dth-status-badge--${meta.key}" data-status="${meta.key}">${escapeHtml(meta.label)}</span>`;
  }

  function renderTimeline(rawStatus) {
    const key = normalizeStatus(rawStatus);
    const steps = [
      { key: "pending", label: "Chờ thanh toán" },
      { key: "paid", label: "Đã thanh toán" },
      { key: "processing", label: "Đang xử lý" },
      key === "cancelled"
        ? { key: "cancelled", label: "Đã hủy" }
        : { key: "completed", label: "Hoàn tất" },
    ];
    const activeIdx = key === "cancelled" ? 3 : STATUS_META[key].stepIndex;

    const items = steps
      .map((st, idx) => {
        let cls = "dth-timeline-step";
        let currentAttr = "";
        if (key === "cancelled" && idx === 3) {
          cls += " is-cancelled is-current";
          currentAttr = ' aria-current="step"';
        } else if (key !== "cancelled" && idx < activeIdx) {
          cls += " is-done";
        } else if (idx === activeIdx) {
          cls += " is-current";
          currentAttr = ' aria-current="step"';
        }
        return `<li class="${cls}" data-step="${st.key}"${currentAttr}><span class="dth-timeline-dot" aria-hidden="true"></span><span>${escapeHtml(st.label)}</span></li>`;
      })
      .join("");

    return `<ol class="dth-timeline" aria-label="Tiến trình trạng thái đơn hàng">${items}</ol>`;
  }

  // B7. Skeleton Builders
  function renderSkeletonList(count) {
    const n = Math.max(1, Math.min(6, Number(count) || 3));
    const cards = [];
    for (let i = 0; i < n; i += 1) {
      cards.push(
        '<div class="dth-skeleton-card" aria-hidden="true">' +
          '<div class="dth-skeleton-line dth-skeleton-line--title"></div>' +
          '<div class="dth-skeleton-line dth-skeleton-line--full"></div>' +
          '<div class="dth-skeleton-line dth-skeleton-line--short"></div>' +
        "</div>"
      );
    }
    return `<div class="dth-skeleton-group" role="status" aria-label="Đang tải dữ liệu">${cards.join("")}</div>`;
  }

  // B9. Structured Empty / Not-Found / Error / Expired State Builder
  function renderStateBox(opts) {
    const kind = opts && opts.kind ? String(opts.kind) : "empty";
    const title = opts && opts.title ? String(opts.title) : "Chưa có dữ liệu hiển thị";
    const hint = opts && opts.hint ? String(opts.hint) : "Vui lòng kiểm tra lại thông tin đã nhập hoặc thử thao tác lại.";
    const ctaLabel = opts && opts.ctaLabel ? String(opts.ctaLabel) : "Thử lại";
    const ctaHref = opts && opts.ctaHref ? String(opts.ctaHref) : "";
    const ctaAction = opts && opts.ctaAction ? String(opts.ctaAction) : "";
    const rawTag = opts && opts.headingTag ? String(opts.headingTag).toLowerCase() : "h3";
    const hTag = rawTag === "h2" || rawTag === "h4" ? rawTag : "h3";

    let ctaHtml = "";
    if (ctaHref) {
      const zaloAttr = ctaHref.startsWith("/dang-nhap") ? " data-zalo-only" : "";
      ctaHtml = `<a class="dth-btn-primary" href="${escapeHtml(ctaHref)}"${zaloAttr}>${escapeHtml(ctaLabel)}</a>`;
    } else {
      ctaHtml = `<button type="button" class="dth-btn-primary" data-state-action="${escapeHtml(ctaAction || "retry")}">${escapeHtml(ctaLabel)}</button>`;
    }

    const secHref = opts && opts.secondaryHref ? String(opts.secondaryHref) : "";
    const secZaloAttr = secHref.startsWith("/dang-nhap") ? " data-zalo-only" : "";
    const secondaryHtml =
      opts && opts.secondaryLabel && secHref
        ? `<a class="dth-btn-ghost" href="${escapeHtml(secHref)}"${secZaloAttr}>${escapeHtml(opts.secondaryLabel)}</a>`
        : "";

    return (
      `<div class="dth-state-box dth-state-box--${escapeHtml(kind)}" role="status" aria-live="polite">` +
        `<${hTag} class="dth-state-title">${escapeHtml(title)}</${hTag}>` +
        `<p class="dth-state-hint">${escapeHtml(hint)}</p>` +
        `<div class="dth-state-actions">${ctaHtml}${secondaryHtml}</div>` +
      "</div>"
    );
  }

  // B4 + B8. 3-Step Top-Up Wizard with Amount Presets (10k/20k/50k/100k/200k)
  function initTopupWizard() {
    const root = document.getElementById("dthTopupWizard");
    if (!root || root.dataset.bound === "1") return;
    root.dataset.bound = "1";

    const walletAccess = document.getElementById("topupWalletAccess");
    const walletStatus = document.getElementById("topupWalletStatus");
    const walletActions = document.getElementById("topupWalletLinkActions");
    const walletCodePane = document.getElementById("topupWalletCodePane");
    const walletCode = document.getElementById("topupWalletCode");
    const walletLinkBtn = document.getElementById("btnTopupWalletLink");
    const walletLogoutBtn = document.getElementById("btnTopupWalletLogout");
    const walletVerifyBtn = document.getElementById("btnTopupWalletVerify");
    const walletBotUrl = document.getElementById("topupWalletBotUrl");
    let walletReady = false;
    let walletBinding = '';
    let walletChecking = false;

    function walletMessage(message) {
      if (walletStatus) walletStatus.textContent = message;
    }

    function showElement(element, visible) {
      if (!element) return;
      element.hidden = !visible;
      if (visible) element.style.removeProperty("display");
      else element.style.display = "none";
    }

    async function walletRequest(url, data) {
      const opts = { credentials: "same-origin", cache: "no-store" };
      if (data !== undefined) Object.assign(opts, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(data) });
      const response = await fetch(url, opts);
      return await response.json().catch(() => ({}));
    }

    async function refreshWallet() {
      if (walletChecking) return;
      walletChecking = true;
      try {
        const result = await walletRequest("/api/topup/wallet");
        walletReady = Boolean(result.ok && result.ready && result.wallet_binding);
        walletBinding = walletReady ? String(result.wallet_binding) : "";
        showElement(root, walletReady);
        showElement(walletActions, !walletReady);
        showElement(walletLogoutBtn, walletReady);
        if (walletReady) {
          showElement(walletCodePane, false);
          walletMessage("✓ Ví đã xác thực: " + String(result.wallet_label || "Ví Telegram") + " (…" + String(result.wallet_suffix || "") + "). Chọn số tiền để nạp VietQR.");
          if (walletCode) walletCode.value = "";
          try { sessionStorage.removeItem("dth_wallet_pending_link"); } catch {}
        } else {
          walletMessage(result.message || result.error || "Xác thực chủ ví Telegram để nạp tiền trực tiếp trên web.");
          try {
            const saved = JSON.parse(sessionStorage.getItem("dth_wallet_pending_link") || "null");
            if (saved && saved.expires > Date.now() && /^https:\/\/t\.me\/[A-Za-z0-9_]+\?start=webnap_[a-f0-9]{32}$/.test(saved.url)) {
              if (walletBotUrl) walletBotUrl.href = saved.url;
              showElement(walletCodePane, true);
            }
          } catch {}
        }
      } catch {
        walletMessage("Chưa kết nối được dịch vụ xác thực ví. Vui lòng thử lại.");
      } finally { walletChecking = false; }
    }

    walletLogoutBtn?.addEventListener("click", async () => {
      walletLogoutBtn.disabled = true;
      try {
        const result = await walletRequest("/api/topup/wallet/logout", {});
        if (!result.ok) { walletMessage(result.error || "Chưa thể ngắt ví."); return; }
        try { sessionStorage.removeItem("dth_wallet_pending_link"); } catch {}
        window.location.reload();
      } catch { walletMessage("Chưa thể ngắt ví. Vui lòng thử lại."); }
      finally { walletLogoutBtn.disabled = false; }
    });

    walletLinkBtn?.addEventListener("click", async () => {
      walletLinkBtn.disabled = true;
      try {
        const result = await walletRequest("/api/topup/wallet-link", {});
        if (!result.ok || !/^https:\/\/t\.me\/[A-Za-z0-9_]+\?start=webnap_[a-f0-9]{32}$/.test(result.bot_url || "")) {
          walletMessage(result.error || "Chưa thể tạo mã xác thực.");
          return;
        }
        if (walletBotUrl) walletBotUrl.href = result.bot_url;
        try { sessionStorage.setItem("dth_wallet_pending_link", JSON.stringify({url: result.bot_url, expires: Date.now() + 600000})); } catch {}
        showElement(walletCodePane, true);
        walletMessage("Đã tạo yêu cầu xác thực 10 phút. Mở bot bên dưới để nhận mã.");
      } catch { walletMessage("Không thể kết nối. Vui lòng thử lại."); }
      finally { walletLinkBtn.disabled = false; }
    });

    walletVerifyBtn?.addEventListener("click", async () => {
      const code = String(walletCode?.value || "").trim();
      if (!code) { walletMessage("Vui lòng dán mã xác thực từ bot."); walletCode?.focus(); return; }
      walletVerifyBtn.disabled = true;
      try {
        const result = await walletRequest("/api/topup/wallet-link/verify", { code });
        if (!result.ok) { walletMessage(result.error || "Không thể xác thực ví."); return; }
        await refreshWallet();
      } catch { walletMessage("Kết nối gián đoạn. Vui lòng thử lại."); }
      finally { walletVerifyBtn.disabled = false; }
    });

    // Don't add an auth query to storefront LCP; check only when the top-up section is visible.
    if (walletAccess && typeof IntersectionObserver === "function") {
      const observer = new IntersectionObserver((entries) => {
        if (entries.some(entry => entry.isIntersecting)) { observer.disconnect(); refreshWallet(); }
      }, { rootMargin: "100px" });
      observer.observe(walletAccess);
    } else if (walletAccess) refreshWallet();
    if (new URLSearchParams(location.search).get("tab") === "nap") refreshWallet();

    const state = {
      step: 1,
      amount: 0,
      method: "vietqr",
      contact: "",
      note: "",
    };

    const amountInput = root.querySelector("#topupAmountInput");
    const chips = Array.from(root.querySelectorAll(".dth-amount-chip"));
    const stepPanes = Array.from(root.querySelectorAll("[data-wizard-pane]"));
    const stepPills = Array.from(root.querySelectorAll("[data-wizard-pill]"));
    const errBox = root.querySelector("#topupWizardError");
    const methodRadios = Array.from(root.querySelectorAll('input[name="topupMethod"]'));
    const methodCards = Array.from(root.querySelectorAll(".dth-method-card"));
    const contactInput = root.querySelector("#topupContactInput");
    const noteInput = root.querySelector("#topupNoteInput");
    const summaryAmount = root.querySelector("#topupSummaryAmount");
    const summaryMethod = root.querySelector("#topupSummaryMethod");
    const summaryContact = root.querySelector("#topupSummaryContact");
    const summaryNote = root.querySelector("#topupSummaryNote");
    const resultBox = root.querySelector("#topupResultBox");

    const METHOD_LABELS = {
      vietqr: "Chuyển khoản VietQR tự động 24/7",
      zalopay: "Ví ZaloPay",
      bank: "Chuyển khoản ngân hàng nội địa",
    };

    function showError(msg) {
      if (!errBox) return;
      errBox.textContent = msg || "";
      errBox.hidden = !msg;
    }

    function parseAmount() {
      const raw = String(amountInput?.value || "").trim();
      const value = /^\d+$/.test(raw) ? Number(raw) : NaN;
      return Number.isSafeInteger(value) && value > 0 ? value : null;
    }

    function syncPresetChips(currentAmount) {
      chips.forEach((chip) => {
        const val = parseInt(chip.dataset.amount || "0", 10);
        const active = currentAmount > 0 && val === currentAmount;
        chip.classList.toggle("is-active", active);
        chip.setAttribute("aria-pressed", String(active));
      });
    }

    function syncMethodCards() {
      methodCards.forEach((card) => {
        const inp = card.querySelector('input[name="topupMethod"]');
        card.classList.toggle("is-selected", Boolean(inp && inp.checked));
      });
    }

    function renderStep() {
      showError("");
      stepPanes.forEach((pane) => {
        const idx = parseInt(pane.dataset.wizardPane || "1", 10);
        pane.hidden = idx !== state.step;
      });
      stepPills.forEach((pill) => {
        const idx = parseInt(pill.dataset.wizardPill || "1", 10);
        pill.classList.toggle("is-active", idx === state.step);
        pill.classList.toggle("is-done", idx < state.step);
        if (idx === state.step) {
          pill.setAttribute("aria-current", "step");
        } else {
          pill.removeAttribute("aria-current");
        }
      });

      if (state.step === 3) {
        if (summaryAmount) summaryAmount.textContent = formatVnd(state.amount);
        if (summaryMethod) summaryMethod.textContent = METHOD_LABELS[state.method] || state.method;
        if (summaryContact) summaryContact.textContent = state.contact || "Không nhập";
        if (summaryNote) summaryNote.textContent = state.note || "Không có ghi chú";
      }
    }

    // Chip click fills exact amount and marks active
    chips.forEach((chip) => {
      chip.addEventListener("click", () => {
        const val = parseInt(chip.dataset.amount || "0", 10);
        if (!val) return;
        state.amount = val;
        if (amountInput) amountInput.value = String(val);
        syncPresetChips(val);
        showError("");
      });
    });

    // Manual input never overwritten unless user explicitly taps a chip
    if (amountInput) {
      amountInput.addEventListener("input", () => {
        const val = parseAmount();
        state.amount = val;
        syncPresetChips(val);
        showError("");
      });
    }

    methodRadios.forEach((radio) => {
      radio.addEventListener("change", () => {
        if (radio.checked) {
          state.method = radio.value;
          syncMethodCards();
          showError("");
        }
      });
    });

    const btnNext1 = root.querySelector("#btnTopupNext1");
    if (btnNext1) {
      btnNext1.addEventListener("click", () => {
        const val = parseAmount();
        if (val === null) {
          showError("Vui lòng nhập số tiền là số nguyên dương (không có dấu âm hoặc thập phân).");
          amountInput?.focus();
          return;
        }
        if (val < TOPUP_MIN) {
          showError(`Số tiền nạp tối thiểu là ${formatVnd(TOPUP_MIN)}.`);
          if (amountInput) amountInput.focus();
          return;
        }
        if (val > TOPUP_MAX) {
          showError(`Số tiền nạp tối đa mỗi lần là ${formatVnd(TOPUP_MAX)}.`);
          if (amountInput) amountInput.focus();
          return;
        }
        state.amount = val;
        state.step = 2;
        renderStep();
      });
    }

    const btnBack2 = root.querySelector("#btnTopupBack2");
    if (btnBack2) {
      btnBack2.addEventListener("click", () => {
        if (contactInput) state.contact = contactInput.value.trim();
        if (noteInput) state.note = noteInput.value.trim();
        state.step = 1;
        renderStep();
        if (amountInput && state.amount > 0) {
          amountInput.value = String(state.amount);
          syncPresetChips(state.amount);
        }
      });
    }

    const btnNext2 = root.querySelector("#btnTopupNext2");
    if (btnNext2) {
      btnNext2.addEventListener("click", () => {
        const checked = root.querySelector('input[name="topupMethod"]:checked');
        if (!checked || !METHOD_LABELS[checked.value]) {
          showError("Vui lòng chọn phương thức thanh toán trước khi tiếp tục.");
          return;
        }
        const rawContact = contactInput ? contactInput.value.trim() : "";
        const normContact = rawContact.replace(/[\s.\-()]+/g, "").replace(/^\+84/, "0");
        if (normContact && !/^0\d{8,10}$/.test(normContact)) {
          showError("Số điện thoại liên hệ chưa hợp lệ (VD: 09xxxxxxxx).");
          if (contactInput) contactInput.focus();
          return;
        }
        state.method = checked.value;
        state.contact = normContact;
        state.note = noteInput ? noteInput.value.trim().slice(0, 120) : "";
        state.step = 3;
        renderStep();
      });
    }

    const btnBack3 = root.querySelector("#btnTopupBack3");
    if (btnBack3) {
      btnBack3.addEventListener("click", () => {
        state.step = 2;
        renderStep();
      });
    }

    const btnSubmit = root.querySelector("#btnTopupConfirmSubmit");
    if (btnSubmit) {
      btnSubmit.addEventListener("click", async () => {
        if (btnSubmit.disabled || root.dataset.quoteReady === "true" || !walletReady) return;
        showError("");
        btnSubmit.disabled = true;
        const oldLabel = btnSubmit.textContent;
        btnSubmit.textContent = "Đang tạo mã thanh toán...";
        try {
          const resp = await fetch("/api/topup/quote", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              wallet_binding: walletBinding,
              amount: state.amount,
              method: state.method,
              contact: state.contact,
              note: state.note,
            }),
          });
          const payload = await resp.json().catch(() => ({}));
          if (!resp.ok || !payload.ok || !payload.quote) {
            showError(payload.error || "Không thể khởi tạo mã nạp lúc này. Vui lòng kiểm tra lại và thử lại.");
            if (payload.code === "TOPUP_WALLET_LINK_REQUIRED" || payload.code === "TOPUP_WALLET_UNAVAILABLE" || payload.code === "TOPUP_WALLET_CHANGED") await refreshWallet();
            return;
          }
          const q = payload.quote;
          if (resultBox) {
            const code = escapeHtml(q.ref_code);
            const qrHtml = q.qr_url
              ? `<img class="dth-topup-qr" src="${escapeHtml(q.qr_url)}" alt="Mã VietQR nạp tiền ${escapeHtml(q.amount_formatted)}" decoding="async">`
              : "";
            resultBox.innerHTML =
              `<div class="dth-topup-result-head"><h3 tabindex="-1">Thanh toán yêu cầu nạp</h3>${renderBadge("pending")}</div>` +
              `<p class="dth-topup-result-amount">${escapeHtml(q.amount_formatted)}</p>` +
              `<p class="dth-topup-result-method">${escapeHtml(q.method_label)}</p>` +
              (qrHtml ? `<div class="dth-topup-qr-wrap">${qrHtml}</div>` : "") +
              `<div class="dth-topup-transfer"><span>Nội dung chuyển khoản</span><div><strong>${code}</strong><button type="button" class="dth-btn-outline dth-topup-copy" data-copy-text="${code}" data-copy-msg="Đã sao chép nội dung chuyển khoản">Sao chép</button></div></div>` +
              `<p class="dth-topup-result-hint">Chuyển khoản đúng số tiền và nội dung để hệ thống tự động đối soát vào ví đã xác thực. Không sử dụng mã nạp cũ.</p>` +
              `<div class="dth-topup-result-actions"><button type="button" class="dth-btn-primary" id="btnTopupStatus">Kiểm tra trạng thái nạp</button><button type="button" class="dth-btn-ghost" id="btnTopupNewQuote">Tạo yêu cầu nạp khác</button></div><p id="topupLedgerStatus" role="status" aria-live="polite"></p>`;
            root.dataset.quoteReady = "true";
            resultBox.hidden = false;
            const statusBtn = resultBox.querySelector("#btnTopupStatus");
            const ledgerStatus = resultBox.querySelector("#topupLedgerStatus");
            statusBtn?.addEventListener("click", async () => {
              statusBtn.disabled = true;
              try {
                const result = await walletRequest("/api/topup/status?ref_code=" + encodeURIComponent(q.ref_code));
                if (ledgerStatus) ledgerStatus.textContent = !result.ok
                  ? result.error || "Chưa kiểm tra được trạng thái."
                  : result.status === "completed" ? "✓ Đã đối soát và cộng tiền vào ví: " + result.amount_formatted
                    : result.status === "pending" ? "Đang chờ ngân hàng đối soát. Bạn có thể kiểm tra lại sau."
                    : "Trạng thái giao dịch: " + result.status;
              } catch { if (ledgerStatus) ledgerStatus.textContent = "Không thể kết nối. Vui lòng thử lại."; }
              finally { statusBtn.disabled = false; }
            });
            // The existing request stays valid; a new request requires an explicit action.
            resultBox.querySelector("#btnTopupNewQuote")?.addEventListener("click", () => {
              delete root.dataset.quoteReady;
              btnSubmit.disabled = false;
              resultBox.hidden = true;
              resultBox.replaceChildren();
              state.step = 1;
              renderStep();
              amountInput?.focus({ preventScroll: true });
              root.scrollIntoView({ block: "start", behavior: "auto" });
            });
            resultBox.scrollIntoView({ block: "start", behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
          }
          if (window.DTHTelegram && typeof window.DTHTelegram.haptic === "function") {
            window.DTHTelegram.haptic("success");
          }
        } catch {
          showError("Kết nối gián đoạn khi tạo mã thanh toán. Vui lòng kiểm tra mạng và thử lại.");
          if (window.DTHTelegram && typeof window.DTHTelegram.haptic === "function") {
            window.DTHTelegram.haptic("error");
          }
        } finally {
          btnSubmit.disabled = root.dataset.quoteReady === "true";
          btnSubmit.textContent = oldLabel;
        }
      });
    }

    syncMethodCards();
    renderStep();
  }

  // B6 + Feature 82. Keyboard-Aware App-Style Mobile Bottom Bar + Route Prefetching
  function initMobileStickyBar() {
    const bar = document.getElementById("dthMobileStickyBar");
    if (!bar) return;
    if (window.location.pathname.startsWith("/admin") || document.documentElement.classList.contains("is-embedded") || window.parent !== window) {
      bar.hidden = true;
      document.body.classList.remove("has-dth-sticky-bar", "has-dth-app-bottom-nav");
      return;
    }

    if (!document.body.classList.contains("has-dth-sticky-bar")) {
      document.body.classList.add("has-dth-sticky-bar");
    }
    const isAppStyle = bar.dataset.appBottomNav === "1";
    if (isAppStyle && !document.body.classList.contains("has-dth-app-bottom-nav")) {
      document.body.classList.add("has-dth-app-bottom-nav");
    }

    // Hide mobile bottom nav when visualViewport height drops > 150px (virtual keyboard open)
    const KEYBOARD_HEIGHT_DROP_PX = 150;
    let baselineHeight = 0;
    const captureBaseline = () => {
      const vv = window.visualViewport;
      baselineHeight = Math.max(window.innerHeight || 0, vv && vv.height ? vv.height : 0);
    };
    if (typeof window.requestAnimationFrame === "function") {
      window.requestAnimationFrame(captureBaseline);
    } else {
      captureBaseline();
    }

    function updateKeyboardState() {
      const vv = window.visualViewport;
      const activeEl = document.activeElement;
      const inputFocused = Boolean(
        activeEl &&
          (activeEl.tagName === "INPUT" ||
            activeEl.tagName === "TEXTAREA" ||
            activeEl.tagName === "SELECT" ||
            activeEl.isContentEditable)
      );
      let keyboardOpen = false;
      if (vv && typeof vv.height === "number" && baselineHeight > 0) {
        if (vv.height > baselineHeight) baselineHeight = vv.height;
        const heightDrop = baselineHeight - vv.height;
        keyboardOpen = heightDrop > KEYBOARD_HEIGHT_DROP_PX;
      } else if (inputFocused && window.innerWidth < 768) {
        keyboardOpen = true;
      }
      bar.classList.toggle("is-keyboard-open", keyboardOpen);
      bar.setAttribute("aria-hidden", keyboardOpen ? "true" : "false");
    }

    if (window.visualViewport) {
      window.visualViewport.addEventListener("resize", updateKeyboardState);
    }
    window.addEventListener("orientationchange", () => setTimeout(captureBaseline, 250));
    window.addEventListener("focusin", updateKeyboardState);
    window.addEventListener("focusout", () => setTimeout(updateKeyboardState, 120));

    // Lightweight route prefetch for app bottom nav links (respects Save-Data & slow 2G)
    const prefetched = new Set();
    const canPrefetch = () => {
      const conn = navigator.connection || navigator.mozConnection || navigator.webkitConnection;
      return !(conn && (conn.saveData || conn.effectiveType === "slow-2g" || conn.effectiveType === "2g"));
    };
    const prefetchHref = (rawHref) => {
      if (!canPrefetch() || !rawHref) return;
      const cleanPath = String(rawHref).split("#")[0] || "/";
      if (
        !cleanPath.startsWith("/") ||
        cleanPath.startsWith("//") ||
        cleanPath.startsWith("/admin") ||
        cleanPath.startsWith("/api/") ||
        cleanPath.startsWith("/tai-khoan") ||
        cleanPath.startsWith("/dang-nhap")
      ) {
        return;
      }
      if (cleanPath === window.location.pathname || prefetched.has(cleanPath)) return;
      prefetched.add(cleanPath);
      if (window.DTHLazy && typeof window.DTHLazy.prefetchRoute === "function") {
        window.DTHLazy.prefetchRoute(cleanPath);
        return;
      }
      const link = document.createElement("link");
      link.rel = "prefetch";
      link.as = "document";
      link.href = cleanPath;
      document.head.appendChild(link);
    };

    const navLinks = Array.from(bar.querySelectorAll('a[data-prefetch="1"]'));
    navLinks.forEach((a) => {
      const trigger = () => prefetchHref(a.getAttribute("href"));
      a.addEventListener("touchstart", trigger, { once: true, passive: true });
      a.addEventListener("pointerenter", trigger, { once: true, passive: true });
      a.addEventListener("focusin", trigger, { once: true, passive: true });
    });
  }

  // B9. Handle data-state-action buttons inside structured state boxes (focus / retry)
  function initStateBoxActions() {
    if (document.documentElement.dataset.dthStateActionsBound === "1") return;
    document.documentElement.dataset.dthStateActionsBound = "1";
    document.addEventListener("click", (ev) => {
      const btn = ev.target && ev.target.closest ? ev.target.closest("[data-state-action]") : null;
      if (!btn) return;
      const action = (btn.getAttribute("data-state-action") || "").trim();
      if (action === "focus") {
        const target =
          document.getElementById("lookupOrderCode") ||
          document.getElementById("topupAmountInput") ||
          document.querySelector('main input:not([type="hidden"]):not([disabled])');
        if (target && typeof target.focus === "function") {
          target.focus();
          try {
            target.scrollIntoView({ behavior: "smooth", block: "center" });
          } catch {}
        }
      } else if (action === "retry") {
        window.location.reload();
      }
    });
  }

  // G2. Idempotent Service Worker registration on all non-/admin public pages
  function initServiceWorkerRegistration() {
    if (window.location.pathname.startsWith("/admin")) return;
    if (!("serviceWorker" in navigator)) return;
    if (window.__dthSwRegistering) return;
    window.__dthSwRegistering = true;
    const registerSw = () => {
      try {
        // Clean up temporary ?fresh=... recovery param from URL bar without reloading
        if (window.location.search && window.location.search.indexOf("fresh=") !== -1) {
          try {
            const cleanUrl = new URL(window.location.href);
            cleanUrl.searchParams.delete("fresh");
            window.history.replaceState({}, "", cleanUrl.pathname + cleanUrl.search + cleanUrl.hash);
          } catch {}
        }
        navigator.serviceWorker.register("/static/sw.js", { scope: "/", updateViaCache: "none" })
          .then((reg) => {
            if (reg) reg.update().catch(() => {});
          })
          .catch(() => {});
      } catch {}
    };
    if (document.readyState === "complete") {
      registerSw();
    } else {
      window.addEventListener("load", registerSw, { once: true });
    }
  }

  // Hydrate header/drawer login button + auto-fill linked account phone across all forms & VIP panels
  function normalizeLinkedVnPhone(raw) {
    let digits = String(raw || "").replace(/\D+/g, "");
    if (digits.startsWith("84") && digits.length === 11) {
      digits = "0" + digits.slice(2);
    }
    return /^0[35789]\d{8}$/.test(digits) ? digits : "";
  }

  function autofillLinkedAccountPhone(phone) {
    if (!phone) return;
    try {
      localStorage.setItem("dth_last_zalo", phone);
      localStorage.setItem("dth_customer_zalo", phone);
    } catch (_) {}

    if (typeof window.syncCustomerZaloInputs === "function") {
      try {
        window.syncCustomerZaloInputs(phone, null);
      } catch (_) {}
    }

    const selectors = [
      "#homeVipPhoneInput",
      "#vipPhoneInput",
      "#hotLikeZalo",
      "#csZaloInput",
      "#locketZaloInput",
      "#mxhZaloInput",
      "#premZaloInput",
      "#affiliateZaloInput",
      "#gcZaloInput",
      "#cartZaloInput",
      "#lookupPhone",
      '[data-zalo-sync="1"]',
    ];
    const seen = new Set();
    document.querySelectorAll(selectors.join(",")).forEach((el) => {
      if (!el || seen.has(el)) return;
      seen.add(el);
      if (typeof el.value === "string" && !el.value.trim()) {
        el.value = phone;
        try {
          el.dispatchEvent(new Event("input", { bubbles: true }));
          el.dispatchEvent(new Event("change", { bubbles: true }));
        } catch (_) {}
      }
    });

    if (typeof window.handleHomeVipLookupSubmit === "function") {
      try {
        window.handleHomeVipLookupSubmit(phone, { silent: true, forceFresh: false });
      } catch (_) {}
    }
  }

  const AUTH_ME_CACHE_KEY = "dth_auth_me_cache_v1";
  const AUTH_ME_CACHE_TTL_MS = 45000;

  function readCachedAuthMe() {
    try {
      const raw = sessionStorage.getItem(AUTH_ME_CACHE_KEY);
      if (!raw) return null;
      const parsed = JSON.parse(raw);
      if (!parsed || typeof parsed.ts !== "number" || Date.now() - parsed.ts > AUTH_ME_CACHE_TTL_MS) {
        sessionStorage.removeItem(AUTH_ME_CACHE_KEY);
        return null;
      }
      return parsed.data || null;
    } catch (_) {
      return null;
    }
  }

  function writeCachedAuthMe(data) {
    try {
      if (data && typeof data === "object") {
        sessionStorage.setItem(AUTH_ME_CACHE_KEY, JSON.stringify({ ts: Date.now(), data }));
      }
    } catch (_) {}
  }

  function clearCachedAuthMe() {
    try {
      sessionStorage.removeItem(AUTH_ME_CACHE_KEY);
    } catch (_) {}
  }

  function initHeaderAuthState() {
    const pathname = window.location.pathname || "/";
    if (pathname.startsWith("/admin")) return;

    if (document.documentElement.dataset.dthAuthLogoutWatch !== "1") {
      document.documentElement.dataset.dthAuthLogoutWatch = "1";
      document.addEventListener("click", (ev) => {
        const logoutTrigger = ev.target && ev.target.closest ? ev.target.closest("#btnLogout, [data-auth-logout]") : null;
        if (logoutTrigger) clearCachedAuthMe();
      });
    }

    if (pathname.startsWith("/tai-khoan") || (window.location.search && /logged_out=|token=/i.test(window.location.search))) {
      clearCachedAuthMe();
    }

    // On /dang-nhap (SSR only renders login view when user is unauthenticated), cache guest snapshot & skip redundant XHR
    if (pathname === "/dang-nhap" && document.body && document.body.dataset.authView === "login") {
      writeCachedAuthMe({ ok: true, authenticated: false, user: null });
      return;
    }

    const btns = Array.from(document.querySelectorAll("#btnHeaderLogin, [data-auth-header-btn]"));
    const orderNavLinks = Array.from(document.querySelectorAll("[data-orders-nav-link]"));

    const applyAuthData = (data) => {
      if (!data || !data.authenticated || !data.user) return;
      window.__dthAuthUser = data.user;
      const linkedPhone = normalizeLinkedVnPhone(data.user.phone);
      if (linkedPhone) {
        window.__dthAuthPhone = linkedPhone;
      }

      const rawName = String(data.user.display_name || "Tài khoản").trim() || "Tài khoản";
      const shortName = rawName.length > 14 ? rawName.slice(0, 13) + "…" : rawName;
      btns.forEach((el) => {
        el.setAttribute("href", "/tai-khoan");
        el.removeAttribute("data-zalo-only");
        el.hidden = false;
        el.style.display = "";
        el.classList.add("is-authenticated");
        el.setAttribute("aria-label", "Tài khoản: " + rawName);
        el.setAttribute("title", "Tài khoản: " + rawName);
        const lbl = el.querySelector(".lookup-label-pc, .dth-auth-btn-label");
        if (lbl) {
          lbl.textContent = shortName;
        }
        if (!el.querySelector(".dth-auth-user-dot")) {
          const dot = document.createElement("span");
          dot.className = "dth-auth-user-dot";
          dot.setAttribute("aria-hidden", "true");
          el.insertBefore(dot, el.firstChild);
        }
      });
      orderNavLinks.forEach((el) => {
        el.setAttribute("href", "/tai-khoan");
      });

      if (linkedPhone) {
        autofillLinkedAccountPhone(linkedPhone);
      }
      try {
        window.dispatchEvent(
          new CustomEvent("dth:auth-ready", {
            detail: { user: data.user, phone: linkedPhone },
          })
        );
      } catch (_) {}
    };

    const cached = readCachedAuthMe();
    if (cached) {
      applyAuthData(cached);
      return;
    }

    fetch("/api/auth/me", {
      method: "GET",
      credentials: "same-origin",
      cache: "no-store",
      headers: { Accept: "application/json" },
    })
      .then((res) => (res.ok ? res.json() : null))
      .then((data) => {
        if (data) writeCachedAuthMe(data);
        applyAuthData(data);
      })
      .catch(() => {});
  }

  // Shared Universal Header Controls (Drawer, Currency Switch, Cart Badge, Notif Bell on subpages)
  function initSharedShellControls() {
    if (window.location.pathname.startsWith("/admin")) return;

    // 1. Side Drawer fallback when app.js is not loaded on standalone subpages
    const drawer = document.getElementById("dthSideDrawer");
    const backdrop = document.getElementById("dthSideDrawerBackdrop");
    const toggleBtn = document.getElementById("dthMenuToggleBtn");
    const closeBtn = document.getElementById("dthDrawerCloseBtn");
    if (drawer && drawer.dataset.drawerBound !== "1" && drawer.dataset.shellDrawerBound !== "1") {
      drawer.dataset.shellDrawerBound = "1";
      const setOpen = (open) => {
        if (drawer.dataset.drawerBound === "1") return;
        drawer.classList.toggle("is-open", open);
        drawer.setAttribute("aria-hidden", open ? "false" : "true");
        if (backdrop) backdrop.classList.toggle("is-open", open);
        if (toggleBtn) toggleBtn.setAttribute("aria-expanded", open ? "true" : "false");
        document.body.classList.toggle("dth-drawer-open", open);
      };
      if (toggleBtn) {
        toggleBtn.addEventListener("click", (ev) => {
          if (drawer.dataset.drawerBound === "1") return;
          ev.preventDefault();
          setOpen(!drawer.classList.contains("is-open"));
        });
      }
      if (closeBtn) {
        closeBtn.addEventListener("click", (ev) => {
          if (drawer.dataset.drawerBound === "1") return;
          ev.preventDefault();
          setOpen(false);
          try { toggleBtn?.focus(); } catch (_) {}
        });
      }
      if (backdrop) {
        backdrop.addEventListener("click", () => {
          if (drawer.dataset.drawerBound === "1") return;
          setOpen(false);
        });
      }
      drawer.addEventListener("click", (ev) => {
        if (drawer.dataset.drawerBound === "1") return;
        const link = ev.target && ev.target.closest ? ev.target.closest("a.dth-drawer-link") : null;
        if (link) setOpen(false);
      });
      document.addEventListener("keydown", (ev) => {
        if (ev.key === "Escape" && drawer.dataset.drawerBound !== "1" && drawer.classList.contains("is-open")) {
          setOpen(false);
        }
      });
    }

    // 2. Universal Currency Switcher sync across PC Header & Mobile Drawer
    const syncCurrencyPills = (code) => {
      const clean = String(code || "").toUpperCase() === "USD" ? "USD" : "VND";
      document.querySelectorAll(".dth-currency-pill [data-currency]").forEach((btn) => {
        const bCode = String(btn.getAttribute("data-currency") || "").toUpperCase() === "USD" ? "USD" : "VND";
        const active = bCode === clean;
        btn.classList.toggle("is-active", active);
        btn.setAttribute("aria-pressed", active ? "true" : "false");
      });
    };
    try {
      const savedCur = localStorage.getItem("dth_currency_v1") || localStorage.getItem("dth_currency") || "VND";
      syncCurrencyPills(savedCur);
    } catch (_) {}

    if (document.documentElement.dataset.dthShellCurrencyBound !== "1") {
      document.documentElement.dataset.dthShellCurrencyBound = "1";
      document.addEventListener("click", (ev) => {
        const btn = ev.target && ev.target.closest ? ev.target.closest(".dth-currency-pill [data-currency]") : null;
        if (!btn) return;
        const nextCur = String(btn.getAttribute("data-currency") || "").toUpperCase() === "USD" ? "USD" : "VND";
        if (window.DTHCurrency && typeof window.DTHCurrency.setCurrency === "function") {
          window.DTHCurrency.setCurrency(nextCur);
        } else {
          try {
            localStorage.setItem("dth_currency_v1", nextCur);
            localStorage.setItem("dth_currency", nextCur);
          } catch (_) {}
          try {
            window.dispatchEvent(new CustomEvent("dth:currency-changed", { detail: { currency: nextCur } }));
          } catch (_) {}
        }
        syncCurrencyPills(nextCur);
      });
      window.addEventListener("dth:currency-changed", (ev) => {
        syncCurrencyPills(ev && ev.detail && ev.detail.currency ? ev.detail.currency : "VND");
      });
    }

    // Keep the same canonical storage keys and unread rules as the storefront.
    const cartBadge = document.getElementById("headerCartBadge");
    const isSubpage = window.location.pathname !== "/";
    const readArray = (key) => {
      try {
        const value = JSON.parse(localStorage.getItem(key) || "[]");
        return Array.isArray(value) ? value : [];
      } catch (_) { return []; }
    };
    const syncCart = () => {
      if (!cartBadge) return;
      const count = Math.min(10, readArray("dth_cart_items").length);
      if (cartBadge.textContent !== String(count)) cartBadge.textContent = String(count);
      const cartCount = cartBadge.parentElement.querySelector(".bento-cart-count");
      if (cartCount) cartCount.textContent = `${count}/10`;
      cartBadge.hidden = count === 0;
      cartBadge.style.display = count === 0 ? "none" : "";
      const cartBtn = document.getElementById("headerCartBtn");
      if (cartBtn) cartBtn.setAttribute("aria-label", `Giỏ hàng (${count} trên 10 sản phẩm)`);
    };
    if (isSubpage) {
      syncCart();
      window.addEventListener("pageshow", syncCart);
      // Tools that add to the cart on this page only write the hidden badge.
      if (cartBadge) new MutationObserver(syncCart).observe(cartBadge, { childList: true });
      window.addEventListener("storage", (ev) => {
        if (!ev.key || ev.key === "dth_cart_items") syncCart();
      });
    }

    // Shared shell notification dropdown and badge on standalone subpages.
    const notifBtn = document.getElementById("headerNotifBtn");
    const notifDrop = document.getElementById("headerNotifDropdown");
    const notifClose = document.getElementById("btnNotifCloseSheet");
    const notifList = document.getElementById("headerNotifList");
    const notifBadge = document.getElementById("headerNotifBadge");
    if (notifBtn && notifDrop && isSubpage && notifBtn.dataset.shellNotifBound !== "1") {
      notifBtn.dataset.shellNotifBound = "1";
      let items = [];
      let loadedAt = 0;
      let request = null;
      const renderNotifs = () => {
        const seen = new Set(readArray("dth_notif_read_ids_v1").map(String));
        const itemId = (it) => String(it.id || it.notif_id || it.title || "").trim();
        const unread = items.filter((it) => itemId(it) && !seen.has(itemId(it)) && it.unread !== false);
        if (notifBadge) {
          notifBadge.textContent = unread.length > 9 ? "9+" : String(unread.length);
          notifBadge.hidden = unread.length === 0;
          notifBadge.style.display = unread.length === 0 ? "none" : "";
          notifBadge.setAttribute("aria-label", `${unread.length} thông báo chưa đọc`);
        }
        if (!notifList) return;
        notifList.innerHTML = items.length
          ? items.map((it) => {
              const isUnread = itemId(it) && !seen.has(itemId(it)) && it.unread !== false;
              return `<div class="dth-notif-item${isUnread ? " is-unread" : ""}"><div style="min-width:0;flex:1"><strong class="dth-notif-item-title">${escapeHtml(it.title || "Thông báo DTHub")}</strong><span class="dth-notif-item-desc">${escapeHtml(it.desc || it.message || it.body || "")}</span></div></div>`;
            }).join("")
          : '<div class="dth-notif-empty">Chưa có thông báo mới.</div>';
      };
      const loadNotifs = () => {
        if (request) return request;
        if (Date.now() - loadedAt < 30000) return Promise.resolve();
        const orders = window.dthRecentOrders ? window.dthRecentOrders.read() : [];
        const codes = orders.slice(0, 12).map((o) => String((o && o.order_id) || "").trim()).filter(Boolean);
        const url = codes.length ? "/api/public/notifications?orders=" + encodeURIComponent(codes.join(",")) : "/api/public/notifications";
        request = fetch(url, { headers: { Accept: "application/json" }, cache: "no-store" })
          .then((r) => { if (!r.ok) throw new Error("Notification unavailable"); return r.json(); })
          .then((d) => {
            items = (Array.isArray(d.items) ? d.items : Array.isArray(d.notifications) ? d.notifications : []).filter((it) => it && typeof it === "object");
            loadedAt = Date.now();
            renderNotifs();
          })
          .catch(() => {
            if (!items.length && notifList) notifList.innerHTML = '<div class="dth-notif-empty">Không thể tải thông báo lúc này. Vui lòng thử lại.</div>';
          })
          .finally(() => { request = null; });
        return request;
      };
      const toggleNotif = (open) => {
        notifDrop.hidden = !open;
        notifBtn.setAttribute("aria-expanded", open ? "true" : "false");
        if (open) loadNotifs();
      };
      notifBtn.addEventListener("click", (ev) => {
        ev.preventDefault();
        ev.stopPropagation();
        toggleNotif(notifDrop.hidden);
      });
      if (notifClose) notifClose.addEventListener("click", () => toggleNotif(false));
      document.addEventListener("click", (ev) => {
        if (!notifDrop.hidden && !notifDrop.contains(ev.target) && !notifBtn.contains(ev.target)) toggleNotif(false);
      });
      window.addEventListener("storage", (ev) => {
        if (!ev.key || ev.key === "dth_notif_read_ids_v1") renderNotifs();
      });
      window.addEventListener("pageshow", loadNotifs);
      loadNotifs();
    }
  }

  function init() {
    initTopupWizard();
    initMobileStickyBar();
    initStateBoxActions();
    initServiceWorkerRegistration();
    initHeaderAuthState();
    initSharedShellControls();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init, { once: true });
  } else {
    init();
  }

  window.DTHStatusUI = {
    STATUS_META,
    normalizeStatus,
    renderBadge,
    renderTimeline,
  };
  window.DTHSkeleton = {
    renderList: renderSkeletonList,
  };
  window.DTHStateUI = {
    render: renderStateBox,
  };
})();
