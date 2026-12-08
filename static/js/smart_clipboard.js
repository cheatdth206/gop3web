/**
 * Phase 17A — Track 1D: Smart Clipboard Auto-Detector Bar
 * Exports window.DthSmartClipboard ({ detectTarget, applyDetection, mount })
 * Detects TikTok, Facebook, Instagram, YouTube, Threads, Locket username, and Lien Quan UID (9-20 digits).
 */
(function (global) {
  "use strict";

  const URL_EXTRACT_RE = /https?:\/\/[^\s<>"'`]+/i;
  const UID_EXPLICIT_RE = /\b(?:uid|id(?:\s*game)?)\s*[:#=-]?\s*(\d{9,20})\b/i;
  const PURE_UID_RE = /^\d{9,20}$/;
  const LOCKET_URL_RE = /(?:https?:\/\/)?(?:www\.)?locket\.(?:cam|com|camera)\/(?:(?:links|u|user)\/)?([a-zA-Z0-9._-]{2,32})/i;
  const LOCKET_HINT_RE = /\blocket(?:\s*gold)?\s*[:#=@-]?\s*@?([a-zA-Z0-9._]{3,30})\b/i;
  const HANDLE_ONLY_RE = /^@([a-zA-Z][a-zA-Z0-9._]{2,29})$/;
  const USERNAME_ONLY_RE = /^(?=[a-zA-Z0-9._]{3,30}$)(?=.*[a-zA-Z])[a-zA-Z0-9][a-zA-Z0-9._]*[a-zA-Z0-9]$/;
  const COMMON_NON_LOCKET_WORDS = new Set([
    "gold", "vip", "tiktok", "facebook", "instagram", "youtube", "threads", "shopee",
    "twitter", "telegram", "locket", "admin", "dthub", "login", "logout", "home",
    "order", "orders", "status", "gift", "giftcode", "voucher", "support", "ticket",
    "premium", "hotlike", "chungsuc", "vietqr", "shadowrocket", "dns", "free",
    "pro", "plus", "max", "basic", "hello", "world", "test", "user", "username",
    "copy", "paste", "clear", "check", "error", "true", "false", "null", "undefined"
  ]);

  function isLocketTabActive() {
    if (typeof document === "undefined") return false;
    const locketPanel = document.getElementById("panel-locket");
    return Boolean(locketPanel && locketPanel.classList.contains("active"));
  }

  function cleanTrailingPunct(url) {
    return String(url || "").trim().replace(/[),.;!?]+$/, "");
  }

  function detectTarget(rawInput) {
    const raw = String(rawInput || "").trim();
    if (!raw) return null;

    // 1. Locket link (locket.cam / locket.com / locket.camera)
    const locketUrlMatch = raw.match(LOCKET_URL_RE);
    if (locketUrlMatch && locketUrlMatch[1]) {
      const uname = cleanTrailingPunct(locketUrlMatch[1]).replace(/^@+/, "").trim();
      if (uname) {
        return {
          tab: "locket",
          platform: "locket",
          action: "gold",
          target: uname,
          label: "Locket Gold (@" + uname + ")",
          icon: "fa-solid fa-camera-retro"
        };
      }
    }

    // 2. HTTP(S) Social URLs
    const urlMatch = raw.match(URL_EXTRACT_RE);
    if (urlMatch) {
      const cleanUrl = cleanTrailingPunct(urlMatch[0]);
      let host = "";
      let pathname = "";
      try {
        const parsed = new URL(cleanUrl);
        host = (parsed.hostname || "").toLowerCase().replace(/^www\./, "");
        pathname = (parsed.pathname || "").toLowerCase();
      } catch (_) {
        host = "";
      }

      if (host === "tiktok.com" || host.endsWith(".tiktok.com")) {
        const isVideo = /\/(video|photo|t)\//.test(pathname) || host === "vt.tiktok.com" || host === "vm.tiktok.com";
        const isProfile = !isVideo && /^\/@[^/]+\/?$/.test(pathname);
        return {
          tab: "mxh",
          platform: "tiktok",
          action: isProfile ? "follow" : "like",
          target: cleanUrl,
          label: isProfile ? "TikTok (Tăng Follow)" : "TikTok (Tăng Tim / View)",
          icon: "fa-brands fa-tiktok"
        };
      }

      if (host === "facebook.com" || host.endsWith(".facebook.com") || host === "fb.com" || host === "fb.watch") {
        const isPost = /\/(posts|videos|reel|reels|watch|photo|story|permalink)/.test(pathname) || host === "fb.watch" || cleanUrl.includes("story_fbid=");
        return {
          tab: "mxh",
          platform: "facebook",
          action: isPost ? "like" : "follow",
          target: cleanUrl,
          label: isPost ? "Facebook (Tăng Like Bài Viết)" : "Facebook (Tăng Follow)",
          icon: "fa-brands fa-facebook"
        };
      }

      if (host === "instagram.com" || host.endsWith(".instagram.com") || host === "instagr.am") {
        const isPost = /\/(p|reel|reels|tv)\//.test(pathname);
        return {
          tab: "mxh",
          platform: "instagram",
          action: isPost ? "like" : "follow",
          target: cleanUrl,
          label: isPost ? "Instagram (Tăng Tim)" : "Instagram (Tăng Follow)",
          icon: "fa-brands fa-instagram"
        };
      }

      if (host === "youtube.com" || host.endsWith(".youtube.com") || host === "youtu.be") {
        const isChannel = /^\/(@|channel\/|c\/|user\/)/.test(pathname);
        return {
          tab: "mxh",
          platform: "youtube",
          action: isChannel ? "follow" : "view",
          target: cleanUrl,
          label: isChannel ? "YouTube (Tăng Sub Kênh)" : "YouTube (Tăng View / Like)",
          icon: "fa-brands fa-youtube"
        };
      }

      if (host === "threads.net" || host.endsWith(".threads.net") || host === "threads.com" || host.endsWith(".threads.com")) {
        const isPost = /\/post\//.test(pathname);
        return {
          tab: "mxh",
          platform: "threads",
          action: isPost ? "like" : "follow",
          target: cleanUrl,
          label: isPost ? "Threads (Tăng Tim Bài Viết)" : "Threads (Tăng Follow)",
          icon: "fa-brands fa-threads"
        };
      }
    }

    // 3. Explicit Locket mention (e.g. "locket: minhan.04")
    const locketHint = raw.match(LOCKET_HINT_RE);
    if (locketHint && locketHint[1]) {
      const uname = locketHint[1].trim();
      return {
        tab: "locket",
        platform: "locket",
        action: "gold",
        target: uname,
        label: "Locket Gold (@" + uname + ")",
        icon: "fa-solid fa-camera-retro"
      };
    }

    // 4. Lien Quan UID (9-20 digits, standalone or prefixed with UID)
    const compactDigits = raw.replace(/\s+/g, "");
    if (PURE_UID_RE.test(compactDigits)) {
      return {
        tab: "hotlike",
        platform: "lienquan",
        action: "hotlike",
        target: compactDigits,
        label: "UID Liên Quân (" + compactDigits + ")",
        icon: "fa-solid fa-fire-flame-curved"
      };
    }
    const uidExplicit = raw.match(UID_EXPLICIT_RE);
    if (uidExplicit && uidExplicit[1]) {
      return {
        tab: "hotlike",
        platform: "lienquan",
        action: "hotlike",
        target: uidExplicit[1],
        label: "UID Liên Quân (" + uidExplicit[1] + ")",
        icon: "fa-solid fa-fire-flame-curved"
      };
    }

    // 5. Explicit @handle -> Locket username (bare words without @ only allowed when Locket tab is active and not a common word)
    const handleMatch = raw.match(HANDLE_ONLY_RE);
    if (handleMatch && handleMatch[1]) {
      return {
        tab: "locket",
        platform: "locket",
        action: "gold",
        target: handleMatch[1],
        label: "Locket Username (@" + handleMatch[1] + ")",
        icon: "fa-solid fa-camera-retro"
      };
    }
    if (
      isLocketTabActive() &&
      !/\s/.test(raw) &&
      !raw.includes("/") &&
      !raw.includes("@") &&
      USERNAME_ONLY_RE.test(raw) &&
      !COMMON_NON_LOCKET_WORDS.has(raw.toLowerCase())
    ) {
      return {
        tab: "locket",
        platform: "locket",
        action: "gold",
        target: raw,
        label: "Locket Username (" + raw + ")",
        icon: "fa-solid fa-camera-retro"
      };
    }

    return null;
  }

  function activateTab(tabKey) {
    if (typeof global.switchTab === "function") {
      try {
        global.switchTab(tabKey);
        return true;
      } catch (_) {}
    }
    const btn =
      document.getElementById("tab-" + tabKey) ||
      document.querySelector('.service-tab-btn[data-tab="' + tabKey + '"]') ||
      document.querySelector('[role="tab"][data-tab="' + tabKey + '"]');
    if (btn && typeof btn.click === "function") {
      btn.click();
      return true;
    }
    return false;
  }

  function clickFilterPill(containerSel, attrName, value) {
    if (!value) return false;
    const container = document.querySelector(containerSel);
    if (!container) return false;
    const btn = container.querySelector("[" + attrName + '="' + value + '"]');
    if (btn && typeof btn.click === "function") {
      btn.click();
      return true;
    }
    return false;
  }

  function fillAndNotify(inputEl, val) {
    if (!inputEl) return false;
    inputEl.value = val;
    inputEl.dispatchEvent(new Event("input", { bubbles: true }));
    inputEl.dispatchEvent(new Event("change", { bubbles: true }));
    return true;
  }

  function scrollToElement(el) {
    if (!el || typeof el.scrollIntoView !== "function") return;
    const prefersReduced =
      typeof global.matchMedia === "function" &&
      global.matchMedia("(prefers-reduced-motion: reduce)").matches;
    el.scrollIntoView({
      behavior: prefersReduced ? "auto" : "smooth",
      block: "center"
    });
  }

  function applyDetection(det, options) {
    if (!det || !det.tab) return false;
    const opts = options || {};
    activateTab(det.tab);

    let focusTarget = null;

    if (det.tab === "mxh") {
      clickFilterPill("#mxhPlatformFilter", "data-platform", det.platform);
      if (det.action) {
        clickFilterPill("#mxhActionFilter", "data-action", det.action);
      }

      // Select first recommended package if MXH server list is rendered
      const firstPkg =
        document.querySelector("#mxhServerList .mxh-service-item:not(.is-selected)") ||
        document.querySelector("#mxhQuickPicksGrid button");
      if (firstPkg && !document.querySelector("#mxhServerList .mxh-service-item.is-selected")) {
        try { firstPkg.click(); } catch (_) {}
      }

      const mxhInput = document.getElementById("mxhLinkInput");
      if (mxhInput) {
        fillAndNotify(mxhInput, det.target);
        // Trigger Link Doctor via blur / synthetic paste hook if bound
        try {
          mxhInput.dispatchEvent(new Event("blur", { bubbles: true }));
        } catch (_) {}
        if (typeof global.runMxhLinkDoctorCheck === "function") {
          try { global.runMxhLinkDoctorCheck(det.target); } catch (_) {}
        }
        focusTarget = mxhInput;
      }
    } else if (det.tab === "locket") {
      const locketInput = document.getElementById("locketUserInput");
      if (locketInput) {
        fillAndNotify(locketInput, det.target);
        const checkBtn = document.getElementById("btnCheckLocketUser");
        if (checkBtn && !opts.skipAutoLookup) {
          setTimeout(function () {
            try { checkBtn.click(); } catch (_) {}
          }, 120);
        }
        focusTarget = locketInput;
      }
    } else if (det.tab === "hotlike") {
      const uidInput = document.getElementById("hotLikeUid");
      if (uidInput) {
        fillAndNotify(uidInput, det.target);
        const checkBtn = document.getElementById("btnCheckHotUid");
        if (checkBtn && !opts.skipAutoLookup) {
          setTimeout(function () {
            try { checkBtn.click(); } catch (_) {}
          }, 120);
        }
        focusTarget = uidInput;
      }
    }

    if (focusTarget && !opts.noScroll) {
      scrollToElement(focusTarget);
    }

    global.dispatchEvent(
      new CustomEvent("dth:smart-clipboard-applied", { detail: det })
    );

    if (typeof opts.onApplied === "function") {
      opts.onApplied(det);
    }
    return true;
  }

  function resolveElement(elOrSelector) {
    if (!elOrSelector) return null;
    if (typeof elOrSelector === "string") {
      return document.querySelector(elOrSelector);
    }
    return elOrSelector instanceof Element ? elOrSelector : null;
  }

  function isEditableElement(el) {
    if (!el) return false;
    const tag = String(el.tagName || "").toUpperCase();
    return tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || Boolean(el.isContentEditable);
  }

  function mount(containerElOrSel, options) {
    const containerEl = resolveElement(containerElOrSel);
    if (!containerEl) return null;
    const opts = options || {};

    containerEl.innerHTML = "";

    const bar = document.createElement("div");
    bar.className = "dth-clipboard-bar";
    bar.setAttribute("role", "region");
    bar.setAttribute("aria-label", "Nhận diện link vừa sao chép");

    bar.innerHTML =
      '<div class="dth-clipboard-main">' +
        '<div class="dth-clipboard-info">' +
          '<span class="dth-clipboard-icon" aria-hidden="true"><i class="fa-solid fa-wand-magic-sparkles"></i></span>' +
          '<div class="dth-clipboard-copy">' +
            '<span class="dth-clipboard-title">Nhận diện Link / UID vừa copy</span>' +
            '<span class="dth-clipboard-hint">Tự nhận link MXH, Locket hoặc UID Liên Quân và chuyển đúng gói 1 chạm.</span>' +
          "</div>" +
        "</div>" +
        '<div class="dth-clipboard-actions">' +
          '<button type="button" class="dth-clipboard-btn" data-role="read-clipboard">' +
            '<i class="fa-solid fa-clipboard-check" aria-hidden="true"></i> <span>Dán &amp; Nhận Diện</span>' +
          "</button>" +
          '<button type="button" class="dth-clipboard-btn-ghost" data-role="toggle-fallback">' +
            '<i class="fa-solid fa-keyboard" aria-hidden="true"></i> <span>Nhập / Dán tay</span>' +
          "</button>" +
        "</div>" +
      "</div>" +
      '<div class="dth-clipboard-fallback" data-role="fallback-wrap" hidden>' +
        '<input type="text" class="dth-clipboard-fallback-input" data-role="fallback-input" placeholder="Dán link TikTok / FB / IG / YT / Threads / Locket hoặc UID 9-20 số tại đây..." aria-label="Ô dán link hoặc UID">' +
        '<button type="button" class="dth-clipboard-btn" data-role="fallback-apply">' +
          '<i class="fa-solid fa-arrow-right" aria-hidden="true"></i> <span>Điền ngay</span>' +
        "</button>" +
      "</div>" +
      '<div class="dth-clipboard-status" data-role="status-box" hidden aria-live="polite">' +
        '<span class="dth-clipboard-status-text" data-role="status-text"></span>' +
      "</div>";

    containerEl.appendChild(bar);

    const btnRead = bar.querySelector('[data-role="read-clipboard"]');
    const btnToggleFallback = bar.querySelector('[data-role="toggle-fallback"]');
    const fallbackWrap = bar.querySelector('[data-role="fallback-wrap"]');
    const fallbackInput = bar.querySelector('[data-role="fallback-input"]');
    const fallbackApply = bar.querySelector('[data-role="fallback-apply"]');
    const statusBox = bar.querySelector('[data-role="status-box"]');
    const statusText = bar.querySelector('[data-role="status-text"]');

    function setStatus(kind, iconClass, msg) {
      statusBox.hidden = false;
      statusBox.classList.toggle("is-success", kind === "success");
      statusBox.classList.toggle("is-warn", kind === "warn");
      bar.classList.toggle("is-detected", kind === "success");
      statusText.innerHTML = "";
      const ic = document.createElement("i");
      ic.className = iconClass;
      ic.setAttribute("aria-hidden", "true");
      const sp = document.createElement("span");
      sp.textContent = msg;
      statusText.appendChild(ic);
      statusText.appendChild(sp);
    }

    function openFallback(reasonMsg) {
      fallbackWrap.hidden = false;
      if (reasonMsg) {
        setStatus("warn", "fa-solid fa-circle-info", reasonMsg);
      }
      setTimeout(function () {
        try { fallbackInput.focus(); } catch (_) {}
      }, 40);
    }

    function processRawText(text) {
      const det = detectTarget(text);
      if (!det) {
        openFallback("Chưa nhận diện được link MXH, Locket hoặc UID Liên Quân (9–20 chữ số). Bạn có thể dán trực tiếp vào ô bên trên.");
        return false;
      }
      applyDetection(det, opts);
      setStatus("success", det.icon, "Đã nhận diện " + det.label + " và tự điền sẵn mục tiêu.");
      return true;
    }

    btnRead.addEventListener("click", function () {
      if (navigator.clipboard && typeof navigator.clipboard.readText === "function") {
        navigator.clipboard
          .readText()
          .then(function (clipText) {
            if (!String(clipText || "").trim()) {
              openFallback("Bộ nhớ tạm đang trống. Hãy dán link hoặc UID vào ô bên dưới.");
              return;
            }
            processRawText(clipText);
          })
          .catch(function () {
            openFallback("Trình duyệt đang khóa quyền đọc clipboard tự động — hãy nhấn Ctrl+V (hoặc Dán) vào ô ngay bên dưới.");
          });
      } else {
        openFallback("Trình duyệt chưa hỗ trợ đọc clipboard trực tiếp — hãy dán link hoặc UID vào ô bên dưới.");
      }
    });

    btnToggleFallback.addEventListener("click", function () {
      fallbackWrap.hidden = !fallbackWrap.hidden;
      if (!fallbackWrap.hidden) {
        try { fallbackInput.focus(); } catch (_) {}
      }
    });

    fallbackApply.addEventListener("click", function () {
      processRawText(fallbackInput.value);
    });

    fallbackInput.addEventListener("paste", function (ev) {
      const pasted = ev.clipboardData ? ev.clipboardData.getData("text") : "";
      if (pasted && detectTarget(pasted)) {
        setTimeout(function () {
          processRawText(pasted);
        }, 20);
      }
    });

    fallbackInput.addEventListener("keydown", function (ev) {
      if (ev.key === "Enter") {
        ev.preventDefault();
        processRawText(fallbackInput.value);
      }
    });

    // Global smart paste listener (only fires when user is NOT typing in an input/textarea)
    function onGlobalPaste(ev) {
      if (isEditableElement(ev.target) || isEditableElement(document.activeElement)) {
        return;
      }
      const pasted = ev.clipboardData ? ev.clipboardData.getData("text") : "";
      if (!pasted) return;
      const det = detectTarget(pasted);
      if (det) {
        processRawText(pasted);
      }
    }

    if (opts.listenGlobalPaste !== false) {
      document.addEventListener("paste", onGlobalPaste);
    }

    return {
      root: bar,
      detectAndApply: processRawText,
      destroy: function () {
        document.removeEventListener("paste", onGlobalPaste);
      }
    };
  }

  global.DthSmartClipboard = {
    detectTarget: detectTarget,
    applyDetection: applyDetection,
    mount: mount
  };
})(window);
