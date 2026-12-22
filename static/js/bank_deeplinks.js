(() => {
  "use strict";

  const DEFAULT_IOS_TIMEOUT_MS = 800;

  function isIos() {
    const ua = (window.navigator && window.navigator.userAgent) || "";
    if (/iPad|iPhone|iPod/i.test(ua)) return true;
    return navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1;
  }

  function isAndroid() {
    const ua = (window.navigator && window.navigator.userAgent) || "";
    return /Android/i.test(ua);
  }

  function getBanks() {
    return Array.isArray(window.__DTH_BANK_DEEPLINKS) ? window.__DTH_BANK_DEEPLINKS : [];
  }

  function getIosFallbackMs() {
    const ms = Number(window.__DTH_IOS_FALLBACK_MS);
    return Number.isFinite(ms) && ms >= 200 ? ms : DEFAULT_IOS_TIMEOUT_MS;
  }

  function copyTextQuiet(text) {
    if (!text || !navigator.clipboard || typeof navigator.clipboard.writeText !== "function") return;
    navigator.clipboard.writeText(String(text)).catch(() => {});
  }

  function openBankApp(bankId, opts) {
    const options = opts && typeof opts === "object" ? opts : {};
    const bank = getBanks().find((b) => b && b.id === bankId);
    if (!bank) return false;

    if (options.transferMemo) {
      copyTextQuiet(options.transferMemo);
    }

    const fallbackMs = getIosFallbackMs();

    if (isIos()) {
      let fallbackTimer = null;
      const cancelFallback = () => {
        if (fallbackTimer !== null) {
          clearTimeout(fallbackTimer);
          fallbackTimer = null;
        }
        document.removeEventListener("visibilitychange", onVisibility);
        window.removeEventListener("pagehide", cancelFallback);
      };
      const onVisibility = () => {
        if (document.hidden) cancelFallback();
      };
      document.addEventListener("visibilitychange", onVisibility);
      window.addEventListener("pagehide", cancelFallback, { once: true });

      window.location.href = bank.ios_scheme;

      fallbackTimer = setTimeout(() => {
        cancelFallback();
        if (!document.hidden && bank.ios_store_url) {
          window.location.href = bank.ios_store_url;
        }
      }, fallbackMs);
      return true;
    }

    if (isAndroid()) {
      const intentUrl =
        bank.android_intent_url ||
        `intent://#Intent;scheme=${bank.android_scheme};package=${bank.android_package};S.browser_fallback_url=${encodeURIComponent(bank.android_store_url)};end`;
      window.location.href = intentUrl;
      return true;
    }

    // Desktop fallback: open official store link in new tab
    if (bank.ios_store_url) {
      window.open(bank.ios_store_url, "_blank", "noopener,noreferrer");
    }
    return true;
  }

  function openBankPicker(orderId) {
    const modal = document.getElementById("dthBankPickerModal");
    if (!modal) return;
    modal.dataset.orderId = String(orderId || "").trim();
    const memoEl = document.getElementById("dthBankPickerMemo");
    if (memoEl) {
      memoEl.textContent = orderId
        ? `Nội dung chuyển khoản (${orderId}) sẽ tự động sao chép khi chọn ngân hàng.`
        : "Chọn ngân hàng bạn đang dùng để mở nhanh ứng dụng.";
    }
    modal.hidden = false;
  }

  function closeModal(modal) {
    if (modal) modal.hidden = true;
  }

  async function downloadQrImage(qrUrl, filename) {
    if (!qrUrl) return;
    const safeName = String(filename || "VietQR-DTHub.png").replace(/[^A-Za-z0-9._-]/g, "_");
    try {
      const resp = await fetch(qrUrl, { mode: "cors" });
      if (!resp.ok) throw new Error("fetch_failed");
      const blob = await resp.blob();
      const objUrl = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = objUrl;
      a.download = safeName;
      document.body.appendChild(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(objUrl), 2500);
    } catch (_) {
      window.open(qrUrl, "_blank", "noopener,noreferrer");
    }
  }

  function openVietQrFullscreen(qrUrl, orderId, amountLabel) {
    const modal = document.getElementById("dthVietQrModal");
    const img = document.getElementById("dthVietQrFullscreenImg");
    const titleEl = document.getElementById("dthVietQrModalTitle");
    const metaEl = document.getElementById("dthVietQrModalMeta");
    const dlBtn = document.getElementById("dthVietQrDownloadBtn");
    if (!modal || !img || !qrUrl) return;

    img.src = qrUrl;
    img.alt = orderId ? `Mã VietQR thanh toán đơn #${orderId}` : "Mã VietQR thanh toán DTHub";
    if (titleEl) {
      titleEl.textContent = orderId ? `VietQR đơn #${orderId}` : "Mã VietQR thanh toán";
    }
    if (metaEl) {
      metaEl.textContent = amountLabel ? `Số tiền: ${amountLabel} • Quét bằng app ngân hàng bất kỳ` : "Quét bằng ứng dụng ngân hàng bất kỳ";
    }
    if (dlBtn) {
      dlBtn.dataset.qrUrl = qrUrl;
      dlBtn.dataset.qrFilename = orderId ? `VietQR-DTHub-${orderId}.png` : "VietQR-DTHub.png";
    }
    modal.hidden = false;
  }

  function bindDeepLinkUI() {
    if (document.documentElement.dataset.dthBankDeeplinksBound === "1") return;
    document.documentElement.dataset.dthBankDeeplinksBound = "1";

    document.addEventListener("click", (ev) => {
      const target = ev.target && ev.target.closest ? ev.target.closest("[data-open-bank-picker], [data-bank-deeplink-id], [data-open-vietqr], [data-copy-order-share], [data-close-deeplink-modal]") : null;
      if (!target) return;

      if (target.hasAttribute("data-open-bank-picker")) {
        ev.preventDefault();
        openBankPicker(target.getAttribute("data-order-id") || "");
        return;
      }

      if (target.hasAttribute("data-bank-deeplink-id")) {
        ev.preventDefault();
        const modal = document.getElementById("dthBankPickerModal");
        const orderId = modal ? modal.dataset.orderId || "" : "";
        openBankApp(target.getAttribute("data-bank-deeplink-id"), { transferMemo: orderId });
        return;
      }

      if (target.hasAttribute("data-open-vietqr")) {
        ev.preventDefault();
        openVietQrFullscreen(
          target.getAttribute("data-qr-url") || "",
          target.getAttribute("data-order-id") || "",
          target.getAttribute("data-order-amount") || ""
        );
        return;
      }

      if (target.hasAttribute("data-copy-order-share")) {
        ev.preventDefault();
        const shareUrl = target.getAttribute("data-share-url") || "";
        if (!shareUrl) return;
        copyTextQuiet(shareUrl);
        const oldText = target.textContent;
        target.textContent = "Đã sao chép link đơn!";
        setTimeout(() => {
          target.textContent = oldText;
        }, 1800);
        return;
      }

      if (target.hasAttribute("data-close-deeplink-modal")) {
        ev.preventDefault();
        closeModal(target.closest(".dth-dl-modal"));
      }
    });

    const dlBtn = document.getElementById("dthVietQrDownloadBtn");
    if (dlBtn) {
      dlBtn.addEventListener("click", () => {
        downloadQrImage(dlBtn.dataset.qrUrl || "", dlBtn.dataset.qrFilename || "VietQR-DTHub.png");
      });
    }

    document.querySelectorAll(".dth-dl-modal").forEach((m) => {
      m.addEventListener("click", (ev) => {
        if (ev.target === m) closeModal(m);
      });
    });

    document.addEventListener("keydown", (ev) => {
      if (ev.key === "Escape") {
        document.querySelectorAll(".dth-dl-modal").forEach((m) => closeModal(m));
      }
    });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", bindDeepLinkUI, { once: true });
  } else {
    bindDeepLinkUI();
  }

  window.DTHBankDeepLinks = {
    isIos,
    isAndroid,
    getBanks,
    openBankApp,
    openBankPicker,
    openVietQrFullscreen,
    downloadQrImage,
  };
})();
