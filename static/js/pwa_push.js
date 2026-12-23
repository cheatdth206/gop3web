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

    if (isStandalone()) {
      btnInstall.hidden = true;
      if (iosHint) iosHint.hidden = true;
      return;
    }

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

  async function ensureServiceWorkerReady() {
    if (!("serviceWorker" in navigator)) return null;
    try {
      const existing = await navigator.serviceWorker.getRegistration("/");
      if (!existing) {
        await navigator.serviceWorker.register("/static/sw.js", { scope: "/", updateViaCache: "none" });
      }
      return await navigator.serviceWorker.ready;
    } catch {
      return null;
    }
  }

  // Strictly user-initiated Web Push opt-in (NEVER auto-popup on page load)
  async function subscribeUserToPush(feedbackEl, opts) {
    const options = opts && typeof opts === "object" ? opts : {};
    const setMsg = (msg, isError) => {
      if (feedbackEl) {
        feedbackEl.hidden = false;
        feedbackEl.textContent = msg;
        if (isError) {
          feedbackEl.dataset.state = "error";
        } else {
          feedbackEl.dataset.state = "ok";
        }
      }
    };

    if (!("Notification" in window) || !("serviceWorker" in navigator) || !("PushManager" in window)) {
      if (isIosSafari() && !isStandalone()) {
        setMsg("Trên iOS (≥ 16.4), hãy bấm Chia sẻ → Thêm vào MH chính trước rồi bật thông báo.", true);
      } else {
        setMsg("Trình duyệt hiện tại không hỗ trợ Web Push.", true);
      }
      return false;
    }

    let permission = Notification.permission;
    if (permission !== "granted") {
      try {
        permission = await Notification.requestPermission();
      } catch {
        permission = "denied";
      }
    }
    if (permission !== "granted") {
      setMsg("Bạn chưa cấp quyền thông báo. Có thể bật lại trong cài đặt trình duyệt bất cứ lúc nào.", true);
      return false;
    }

    try {
      const keyRes = await fetch("/api/push/vapid-key");
      const keyData = await keyRes.json().catch(() => ({}));
      if (!keyRes.ok || !keyData.configured || !keyData.public_key) {
        setMsg("Máy chủ chưa cấu hình khóa VAPID cho thông báo đẩy.", true);
        return false;
      }

      const reg = await ensureServiceWorkerReady();
      if (!reg || !reg.pushManager) {
        setMsg("Service Worker chưa sẵn sàng. Vui lòng tải lại trang rồi thử lại.", true);
        return false;
      }

      let sub = await reg.pushManager.getSubscription();
      if (!sub) {
        sub = await reg.pushManager.subscribe({
          userVisibleOnly: true,
          applicationServerKey: urlBase64ToUint8Array(keyData.public_key),
        });
      }
      const subJson = sub.toJSON();
      const payload = {
        endpoint: subJson.endpoint,
        keys: subJson.keys,
      };
      if (options.orderId) payload.order_id = String(options.orderId).trim();
      if (options.orderContact) payload.order_contact = String(options.orderContact).trim();

      const saveRes = await fetch("/api/push/subscribe", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      if (!saveRes.ok) {
        setMsg("Không thể lưu đăng ký thông báo. Vui lòng thử lại.", true);
        return false;
      }
      setMsg(
        options.orderId
          ? `Đã bật thông báo! Bạn sẽ nhận tin ngay khi đơn #${options.orderId} hoàn tất.`
          : "Đã bật thông báo khi đơn hàng hoàn tất!",
        false
      );
      return true;
    } catch {
      setMsg("Không thể đăng ký thông báo lúc này. Vui lòng thử lại sau.", true);
      return false;
    }
  }

  async function unsubscribeUserFromPush(feedbackEl) {
    const setMsg = (msg, isError) => {
      if (feedbackEl) {
        feedbackEl.hidden = false;
        feedbackEl.textContent = msg;
        feedbackEl.dataset.state = isError ? "error" : "ok";
      }
    };
    try {
      const reg = await ensureServiceWorkerReady();
      const sub = reg && reg.pushManager ? await reg.pushManager.getSubscription() : null;
      if (sub) {
        await fetch("/api/push/subscribe", {
          method: "DELETE",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ endpoint: sub.endpoint }),
        }).catch(() => {});
        await sub.unsubscribe().catch(() => {});
      }
      setMsg("Đã tắt thông báo đơn hàng trên thiết bị này.", false);
      return true;
    } catch {
      setMsg("Không thể tắt thông báo lúc này. Vui lòng thử lại.", true);
      return false;
    }
  }

  function findButtonFeedback(btn) {
    if (!btn) return null;
    const targetId = btn.getAttribute("data-feedback-target");
    if (targetId) {
      const el = document.getElementById(targetId);
      if (el) return el;
    }
    const scope = btn.closest("article, section, .track-card") || document;
    return scope.querySelector("[data-order-push-feedback]") || document.getElementById("pwaActionFeedback");
  }

  function setOrderPushBtnState(btn, subscribed) {
    if (!btn) return;
    btn.dataset.pushSubscribed = subscribed ? "1" : "0";
    btn.setAttribute("aria-pressed", subscribed ? "true" : "false");
    btn.classList.toggle("is-subscribed", subscribed);
    btn.textContent = subscribed ? "Đã bật thông báo (Tắt)" : "Bật thông báo khi đơn xong";
  }

  async function syncOrderPushButtons() {
    const btns = Array.from(document.querySelectorAll("[data-order-push-btn]"));
    if (!btns.length) return;
    // Passively inspect existing subscription ONLY if permission was already granted (never prompt!)
    if (!("Notification" in window) || Notification.permission !== "granted" || !("serviceWorker" in navigator)) {
      btns.forEach((b) => setOrderPushBtnState(b, false));
      return;
    }
    try {
      const reg = await navigator.serviceWorker.getRegistration("/");
      const sub = reg && reg.pushManager ? await reg.pushManager.getSubscription() : null;
      const hasSub = Boolean(sub && sub.endpoint);
      btns.forEach((b) => setOrderPushBtnState(b, hasSub));
    } catch {
      btns.forEach((b) => setOrderPushBtnState(b, false));
    }
  }

  async function toggleOrderPushSubscription(btn) {
    if (!btn || btn.disabled) return false;
    const feedback = findButtonFeedback(btn);
    btn.disabled = true;
    try {
      if (btn.dataset.pushSubscribed === "1") {
        const ok = await unsubscribeUserFromPush(feedback);
        if (ok) {
          document.querySelectorAll("[data-order-push-btn]").forEach((b) => setOrderPushBtnState(b, false));
        }
        return ok;
      }
      const orderId = (btn.getAttribute("data-order-id") || "").trim();
      let orderContact = (btn.getAttribute("data-order-contact") || "").trim();
      if (!orderContact) {
        const phoneInp = document.getElementById("lookupFullPhone") || document.getElementById("accountPhoneInput");
        if (phoneInp && typeof phoneInp.value === "string") {
          orderContact = phoneInp.value.trim();
        }
      }
      const ok = await subscribeUserToPush(feedback, { orderId, orderContact });
      if (ok) {
        document.querySelectorAll("[data-order-push-btn]").forEach((b) => setOrderPushBtnState(b, true));
      }
      return ok;
    } finally {
      btn.disabled = false;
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

    if (!document.documentElement.dataset.orderPushDelegated) {
      document.documentElement.dataset.orderPushDelegated = "1";
      document.addEventListener("click", (ev) => {
        const btn = ev.target && ev.target.closest ? ev.target.closest("[data-order-push-btn]") : null;
        if (!btn) return;
        ev.preventDefault();
        toggleOrderPushSubscription(btn);
      });
    }
    syncOrderPushButtons();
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
    unsubscribeUserFromPush,
    toggleOrderPushSubscription,
    syncOrderPushButtons,
  };
})();
