/* ==========================================================================
   DTHub — Mobile Bottom Sheet, Scroll Lock, Focus Trap & WebView Helpers
   ========================================================================== */
(function () {
  "use strict";

  function syncBottomNavClass() {
    if (document.querySelector(".mobile-bottom-nav")) {
      document.body.classList.add("has-bottom-nav");
    }
  }

  function getOpenModal() {
    var selectors = [
      ".modal-backdrop.active",
      ".modal-backdrop:not([hidden])[style*='flex']",
      "#receiptModal:not([hidden])",
      "#giftVideoModal.active"
    ];
    for (var i = 0; i < selectors.length; i++) {
      var el = document.querySelector(selectors[i]);
      if (el && getComputedStyle(el).display !== "none") return el;
    }
    return null;
  }

  function syncBodyScrollLock() {
    var locked = !!getOpenModal();
    document.documentElement.style.overflow = locked ? "hidden" : "";
    document.body.style.overflow = locked ? "hidden" : "";
  }

  function closeOpenModal(modal) {
    if (!modal) return;
    var closeBtn = modal.querySelector(
      ".modal-close-btn, .receipt-modal-close, .gift-video-close, [data-close-modal]"
    );
    if (closeBtn) {
      closeBtn.click();
    } else {
      modal.classList.remove("active");
      modal.setAttribute("hidden", "");
    }
    syncBodyScrollLock();
  }

  // Escape & Focus Trap inside active modal
  document.addEventListener("keydown", function (e) {
    var modal = getOpenModal();
    if (!modal) return;
    if (e.key === "Escape") {
      e.preventDefault();
      closeOpenModal(modal);
      return;
    }
    if (e.key === "Tab") {
      var focusables = modal.querySelectorAll(
        'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])'
      );
      if (!focusables.length) return;
      var first = focusables[0];
      var last = focusables[focusables.length - 1];
      if (e.shiftKey && document.activeElement === first) {
        e.preventDefault();
        last.focus();
      } else if (!e.shiftKey && document.activeElement === last) {
        e.preventDefault();
        first.focus();
      }
    }
  });

  // Swipe-down-to-close on mobile bottom sheet
  var touchStartY = 0;
  var activeSheet = null;
  document.addEventListener("touchstart", function (e) {
    if (window.innerWidth >= 768 || !e.touches || !e.touches.length) return;
    var modal = getOpenModal();
    if (!modal) return;
    var sheet = modal.querySelector(".modal-card, .receipt-modal-card, .gift-video-modal");
    if (sheet && sheet.contains(e.target) && sheet.scrollTop <= 0) {
      touchStartY = e.touches[0].clientY;
      activeSheet = modal;
    }
  }, { passive: true });

  document.addEventListener("touchend", function (e) {
    if (!activeSheet || !e.changedTouches || !e.changedTouches.length) return;
    var dy = e.changedTouches[0].clientY - touchStartY;
    if (dy > 80) closeOpenModal(activeSheet);
    activeSheet = null;
  }, { passive: true });

  // WebView-safe clipboard helper (Zalo / TikTok WebView fallback)
  window.dthSafeCopy = function (text) {
    var val = String(text || "");
    if (navigator.clipboard && typeof navigator.clipboard.writeText === "function") {
      return navigator.clipboard.writeText(val).catch(function () {
        return legacyCopy(val);
      });
    }
    return Promise.resolve(legacyCopy(val));
  };

  function legacyCopy(val) {
    try {
      var ta = document.createElement("textarea");
      ta.value = val;
      ta.setAttribute("readonly", "");
      ta.style.position = "fixed";
      ta.style.opacity = "0";
      document.body.appendChild(ta);
      ta.select();
      var ok = document.execCommand("copy");
      document.body.removeChild(ta);
      return ok;
    } catch (e) {
      return false;
    }
  }

  // Keep focused input visible when virtual keyboard opens
  if (window.visualViewport) {
    window.visualViewport.addEventListener("resize", function () {
      var el = document.activeElement;
      if (el && /^(INPUT|TEXTAREA|SELECT)$/.test(el.tagName)) {
        setTimeout(function () {
          try { el.scrollIntoView({ block: "nearest", behavior: "smooth" }); } catch (e) {}
        }, 60);
      }
    });
  }

  // Observe modal state changes for scroll lock
  if (typeof MutationObserver !== "undefined") {
    // Reads computed styles, so run at most once per frame however many mutations arrive.
    var lockQueued = false;
    var obs = new MutationObserver(function () {
      if (lockQueued) return;
      lockQueued = true;
      requestAnimationFrame(function () {
        lockQueued = false;
        syncBodyScrollLock();
      });
    });
    obs.observe(document.documentElement, { attributes: true, subtree: true, attributeFilter: ["class", "hidden", "style"] });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", syncBottomNavClass);
  } else {
    syncBottomNavClass();
  }
})();
