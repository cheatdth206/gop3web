(() => {
  "use strict";

  let deferredPrompt = null;

  function isStandalone() {
    return Boolean(
      (window.matchMedia && window.matchMedia("(display-mode: standalone)").matches) ||
        window.navigator.standalone === true
    );
  }

  function isIosSafari() {
    const ua = window.navigator.userAgent || "";
    const isIos = /iPad|iPhone|iPod/i.test(ua) || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
    const isSafari = /Safari/i.test(ua) && !/CriOS|FxiOS|EdgiOS/i.test(ua);
    return isIos && isSafari;
  }

  function urlBase64ToUint8Array(base64String) {
    const padding = "=".repeat((4 - (base64String.length % 4)) % 4);
    const base64 = (base64String + padding).replace(/-/g, "+").replace(/_/g, "/");
    const raw = atob(base64);
    const out = new Uint8Array(raw.length);
    for (let i = 0; i < raw.length; i += 1) {
      out[i] = raw.charCodeAt(i);
    }
    return out;
  }

  function initInstallPrompt() {
    const btnInstall = document.getElementById("btnPwaInstall");
    const iosHint = document.getElementById("pwaIosInstallHint");
    if (!btnInstall) return;

    // Hide install button if already installed as standalone PWA
    if (isStandalone()) {
      btnInstall.hidden = true;
      if (iosHint) iosHint.hidden = true;
      return;
    }

    // iOS Safari does not fire beforeinstallprompt -> show explicit share guide on click
    if (isIosSafari()) {
      btnInstall.hidden = false;
      btnInstall.addEventListener("click", () => {
        if (iosHint) {
          iosHint.hidden = false;
          iosHint.textContent = "Trên iPhone/iPad: bấm biểu tượng Chia sẻ → chọn Thêm vào MH chính.";
        }
      });
      return;
    }

    // Standard Chromium/Android beforeinstallprompt flow (also pick up event captured before lazy load)
    if (window.__dthDeferredInstallPrompt) {
      deferredPrompt = window.__dthDeferredInstallPrompt;
      window.__dthDeferredInstallPrompt = null;
      btnInstall.hidden = false;
    } else {
      btnInstall.hidden = true;
    }
    window.addEventListener("beforeinstallprompt", (event) => {
      event.preventDefault();
      deferredPrompt = event;
      btnInstall.hidden = false;
    });

    btnInstall.addEventListener("click", async () => {
      if (!deferredPrompt) return;
      deferredPrompt.prompt();
      try {
        await deferredPrompt.userChoice;
      } catch {}
      deferredPrompt = null;
      btnInstall.hidden = true;
    });

    window.addEventListener("appinstalled", () => {
      deferredPrompt = null;
      btnInstall.hidden = true;
    });
  }

  // G5: Strictly user-initiated Web Push opt-in (NEVER auto-popup on page load)
  async function subscribeUserToPush(feedbackEl) {
    const setMsg = (msg) => {
      if (feedbackEl) {
        feedbackEl.hidden = false;
        feedbackEl.textContent = msg;
      }
    };

    if (!("Notification" in window) || !("serviceWorker" in navigator) || !("PushManager" in window)) {
      if (isIosSafari() && !isStandalone()) {
        setMsg("Trên iOS (≥ 16.4), hãy bấm Chia sẻ → Thêm vào MH chính trước rồi bật thông báo.");
      } else {
        setMsg("Trình duyệt hiện tại không hỗ trợ Web Push.");
      }
      return false;
    }

    const permission = await Notification.requestPermission();
    if (permission !== "granted") {
      setMsg("Bạn chưa cấp quyền thông báo. Có thể bật lại trong cài đặt trình duyệt.");
      return false;
    }

    try {
      const keyRes = await fetch("/api/push/vapid-key");
      const keyData = await keyRes.json().catch(() => ({}));
      if (!keyRes.ok || !keyData.configured || !keyData.public_key) {
        setMsg("Máy chủ chưa cấu hình khóa VAPID cho thông báo đẩy.");
        return false;
      }

      const reg = await navigator.serviceWorker.ready;
      let sub = await reg.pushManager.getSubscription();
      if (!sub) {
        sub = await reg.pushManager.subscribe({
          userVisibleOnly: true,
          applicationServerKey: urlBase64ToUint8Array(keyData.public_key),
        });
      }
      const subJson = sub.toJSON();
      const saveRes = await fetch("/api/push/subscribe", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ endpoint: subJson.endpoint, keys: subJson.keys }),
      });
      if (!saveRes.ok) {
        setMsg("Không thể lưu đăng ký thông báo. Vui lòng thử lại.");
        return false;
      }
      setMsg("Đã bật thông báo cập nhật trạng thái đơn hàng!");
      return true;
    } catch {
      setMsg("Không thể đăng ký thông báo lúc này. Vui lòng thử lại sau.");
      return false;
    }
  }

  function initPushButtons() {
    const feedback = document.getElementById("pwaActionFeedback");
    document.querySelectorAll("#btnPwaEnablePush, #btnNotifEnablePush").forEach((btn) => {
      if (btn.dataset.pushBound === "1") return;
      btn.dataset.pushBound = "1";
      btn.addEventListener("click", (e) => {
        if (btn.id === "btnNotifEnablePush") {
          e.preventDefault();
          e.stopPropagation();
        }
        subscribeUserToPush(feedback);
      });
    });
  }

  function init() {
    initInstallPrompt();
    initPushButtons();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init, { once: true });
  } else {
    init();
  }

  window.DTHPwa = {
    isStandalone,
    isIosSafari,
    subscribeUserToPush,
  };
})();
