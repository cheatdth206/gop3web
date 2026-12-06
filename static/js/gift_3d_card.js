/* ==========================================================================
   DTH SERVICES — 3D Interactive Gift Card + Web Audio Music Box + Riddle/Time Lock
   Exports: window.DthGift3DCard = { THEMES, mount, createMusicBox, destroy }
   ========================================================================== */
(function (global) {
  "use strict";

  const THEMES = {
    birthday: {
      key: "birthday",
      label: "Chúc Mừng Sinh Nhật",
      badge: "Thiệp Sinh Nhật Hoàng Kim",
      icon: "fa-solid fa-cake-candles",
      sealIcon: "fa-solid fa-champagne-glasses",
      openLabel: "Mở Thiệp Sinh Nhật 3D",
      melodyName: "Giai điệu Sinh Nhật",
      // Happy Birthday gentle music box phrase (Hz, beat duration in seconds)
      melody: [
        [392.0, 0.34], [392.0, 0.18], [440.0, 0.48], [392.0, 0.48], [523.25, 0.48], [493.88, 0.9],
        [392.0, 0.34], [392.0, 0.18], [440.0, 0.48], [392.0, 0.48], [587.33, 0.48], [523.25, 0.9],
        [392.0, 0.34], [392.0, 0.18], [783.99, 0.48], [659.25, 0.48], [523.25, 0.48], [493.88, 0.48], [440.0, 0.85],
        [698.46, 0.34], [698.46, 0.18], [659.25, 0.48], [523.25, 0.48], [587.33, 0.48], [523.25, 1.05],
      ],
    },
    confess: {
      key: "confess",
      label: "Lời Tỏ Tình Ngọt Ngào",
      badge: "Thiệp Tỏ Tình Hồng Đào",
      icon: "fa-solid fa-heart",
      sealIcon: "fa-solid fa-envelope-open-text",
      openLabel: "Mở Thiệp Tỏ Tình 3D",
      melodyName: "Giai điệu Ngọt Ngào",
      // Romantic warm music-box ballad in C major / A minor
      melody: [
        [523.25, 0.44], [659.25, 0.44], [783.99, 0.44], [659.25, 0.44],
        [587.33, 0.44], [659.25, 0.44], [523.25, 0.88],
        [440.0, 0.44], [523.25, 0.44], [659.25, 0.44], [587.33, 0.44],
        [523.25, 0.44], [493.88, 0.44], [523.25, 1.0],
        [659.25, 0.42], [783.99, 0.42], [880.0, 0.65], [783.99, 0.42],
        [659.25, 0.42], [587.33, 0.42], [523.25, 1.0],
      ],
    },
    apology: {
      key: "apology",
      label: "Dỗ Dành & Làm Hòa",
      badge: "Thiệp Cầu Vồng Dịu Dàng",
      icon: "fa-solid fa-hand-holding-heart",
      sealIcon: "fa-solid fa-cloud-sun",
      openLabel: "Mở Thiệp Làm Hòa 3D",
      melodyName: "Giai điệu Dịu Dàng",
      // Calm pastel lullaby in F major
      melody: [
        [523.25, 0.5], [440.0, 0.5], [349.23, 0.5], [440.0, 0.5],
        [466.16, 0.5], [440.0, 0.5], [392.0, 0.95],
        [587.33, 0.5], [523.25, 0.5], [440.0, 0.5], [392.0, 0.5],
        [349.23, 0.5], [392.0, 0.5], [440.0, 0.95],
        [523.25, 0.48], [698.46, 0.55], [659.25, 0.48], [587.33, 0.48],
        [523.25, 0.52], [440.0, 0.52], [349.23, 1.1],
      ],
    },
    bestie: {
      key: "bestie",
      label: "Quà Tặng Tri Kỷ",
      badge: "Thiệp Tri Kỷ Năng Động",
      icon: "fa-solid fa-star",
      sealIcon: "fa-solid fa-bolt",
      openLabel: "Mở Thiệp Tri Kỷ 3D",
      melodyName: "Giai điệu Tri Kỷ",
      // Bright upbeat chime in G major
      melody: [
        [392.0, 0.28], [493.88, 0.28], [587.33, 0.28], [783.99, 0.44],
        [659.25, 0.28], [587.33, 0.28], [493.88, 0.56],
        [523.25, 0.28], [659.25, 0.28], [783.99, 0.28], [880.0, 0.44],
        [783.99, 0.28], [659.25, 0.28], [587.33, 0.58],
        [493.88, 0.28], [587.33, 0.28], [739.99, 0.28], [783.99, 0.84],
      ],
    },
  };

  function normalizeThemeKey(raw) {
    const k = String(raw || "birthday").trim().toLowerCase();
    return Object.prototype.hasOwnProperty.call(THEMES, k) ? k : "birthday";
  }

  function esc(val) {
    return String(val ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function createMusicBox(themeKey) {
    const theme = THEMES[normalizeThemeKey(themeKey)];
    let ctx = null;
    let masterGain = null;
    let isPlaying = false;
    let stepIdx = 0;
    let timerId = null;

    function ensureAudioContext() {
      if (ctx) return ctx;
      const AudioCtx = global.AudioContext || global.webkitAudioContext;
      if (!AudioCtx) return null;
      try {
        ctx = new AudioCtx();
        masterGain = ctx.createGain();
        masterGain.gain.setValueAtTime(0.14, ctx.currentTime);
        masterGain.connect(ctx.destination);
      } catch (_) {
        ctx = null;
      }
      return ctx;
    }

    function playBellNote(freq, durSec) {
      if (!ctx || !masterGain || !freq) return;
      const now = ctx.currentTime;

      const osc1 = ctx.createOscillator();
      const osc2 = ctx.createOscillator();
      const env = ctx.createGain();

      osc1.type = "sine";
      osc1.frequency.setValueAtTime(freq, now);
      osc2.type = "triangle";
      osc2.frequency.setValueAtTime(freq * 2, now);

      const overtoneGain = ctx.createGain();
      overtoneGain.gain.setValueAtTime(0.16, now);

      env.gain.setValueAtTime(0.0008, now);
      env.gain.linearRampToValueAtTime(0.95, now + 0.014);
      env.gain.exponentialRampToValueAtTime(0.0008, now + Math.max(0.28, durSec * 1.45));

      osc1.connect(env);
      osc2.connect(overtoneGain);
      overtoneGain.connect(env);
      env.connect(masterGain);

      osc1.start(now);
      osc2.start(now);
      const stopAt = now + Math.max(0.32, durSec * 1.5);
      osc1.stop(stopAt);
      osc2.stop(stopAt);
    }

    function scheduleNext() {
      if (!isPlaying) return;
      const notes = theme.melody;
      const [freq, dur] = notes[stepIdx % notes.length];
      stepIdx = (stepIdx + 1) % notes.length;
      try {
        playBellNote(freq, dur);
      } catch (_) {}
      const pauseExtra = stepIdx === 0 ? 600 : 0;
      timerId = setTimeout(scheduleNext, Math.round(dur * 1000) + pauseExtra);
    }

    function start() {
      const audio = ensureAudioContext();
      if (!audio) return false;
      if (audio.state === "suspended" && typeof audio.resume === "function") {
        audio.resume().catch(() => {});
      }
      if (isPlaying) return true;
      isPlaying = true;
      scheduleNext();
      return true;
    }

    function stop() {
      isPlaying = false;
      if (timerId) {
        clearTimeout(timerId);
        timerId = null;
      }
    }

    function toggle() {
      if (isPlaying) {
        stop();
        return false;
      }
      return start();
    }

    function destroy() {
      stop();
      if (ctx && typeof ctx.close === "function") {
        try {
          ctx.close().catch(() => {});
        } catch (_) {}
      }
      ctx = null;
      masterGain = null;
    }

    return {
      theme: theme.key,
      start,
      stop,
      toggle,
      destroy,
      isPlaying: () => isPlaying,
    };
  }

  function formatCountdownParts(totalSeconds) {
    const sec = Math.max(0, Math.floor(Number(totalSeconds) || 0));
    const days = Math.floor(sec / 86400);
    const hours = Math.floor((sec % 86400) / 3600);
    const mins = Math.floor((sec % 3600) / 60);
    const rem = sec % 60;
    return {
      days: String(days).padStart(2, "0"),
      hours: String(hours).padStart(2, "0"),
      mins: String(mins).padStart(2, "0"),
      secs: String(rem).padStart(2, "0"),
    };
  }

  function mount(containerEl, options) {
    const root = typeof containerEl === "string" ? document.querySelector(containerEl) : containerEl;
    if (!root) return null;

    const opts = options && typeof options === "object" ? options : {};
    const gift = opts.gift && typeof opts.gift === "object" ? opts.gift : {};
    const giftToken = String(opts.giftToken || gift.gift_token || "").trim();
    const themeKey = normalizeThemeKey(gift.card_theme || opts.theme);
    const theme = THEMES[themeKey];
    const musicAllowed = gift.music_box_enabled !== false;

    const senderName = String(gift.sender_name || "Người bạn ẩn danh").trim();
    const wishMessage = String(gift.wish_message || "").trim();
    const pkgName = String(gift.package_name || gift.gift_name || "Món quà đặc biệt từ DTHub").trim();
    const hasRiddle = Boolean(gift.has_riddle);
    const riddleQuestion = String(gift.riddle_question || "Nhập câu trả lời bí mật từ người gửi").trim();

    let unlockAtMs = gift.unlock_at_iso ? Date.parse(String(gift.unlock_at_iso)) : NaN;
    if (Number.isNaN(unlockAtMs)) unlockAtMs = 0;

    let isTimeLocked = Boolean(gift.is_locked_by_time) || (unlockAtMs > 0 && unlockAtMs > Date.now());
    let isRiddleUnlocked = !hasRiddle;
    let isCardOpened = false;
    let unlockProof = "";
    let countdownTimer = null;

    const musicBox = musicAllowed ? createMusicBox(themeKey) : null;

    function isGateLocked() {
      return isTimeLocked || !isRiddleUnlocked;
    }

    root.innerHTML = `
      <div class="g3d-wrapper g3d-theme-${esc(themeKey)}" data-gift-theme="${esc(themeKey)}">
        <div class="g3d-top-bar">
          <span class="g3d-theme-badge">
            <i class="${esc(theme.icon)}" aria-hidden="true"></i>
            <span>${esc(theme.badge)}</span>
          </span>
          ${
            musicAllowed
              ? `<button type="button" class="g3d-music-btn" data-g3d-music-toggle aria-pressed="false" title="Bật/tắt nhạc hộp ${esc(theme.melodyName)}">
                   <i class="fa-solid fa-volume-xmark" aria-hidden="true"></i>
                   <span>Nhạc hộp</span>
                 </button>`
              : ""
          }
        </div>

        <div class="g3d-stage" data-g3d-stage>
          <div class="g3d-card" data-g3d-card>
            <!-- Front Cover -->
            <div class="g3d-face g3d-face-front">
              <div class="g3d-decor-layer" aria-hidden="true">
                <span class="g3d-spark g3d-spark-1"></span>
                <span class="g3d-spark g3d-spark-2"></span>
                <span class="g3d-spark g3d-spark-3"></span>
                <span class="g3d-spark g3d-spark-4"></span>
              </div>
              <div class="g3d-seal" aria-hidden="true">
                <i class="${esc(theme.sealIcon)}"></i>
              </div>
              <div class="g3d-front-eyebrow">Thiệp Quà Tặng Ẩn Danh</div>
              <h2 class="g3d-front-title">Từ ${esc(senderName)}</h2>
              <p class="g3d-front-pkg">${esc(pkgName)}</p>
              <button type="button" class="g3d-open-btn" data-g3d-open>
                <i class="fa-solid fa-envelope-open" aria-hidden="true"></i>
                <span>${esc(theme.openLabel)}</span>
              </button>
            </div>

            <!-- Inside Face (Revealed on 3D flip) -->
            <div class="g3d-face g3d-face-back">
              <div class="g3d-back-header">
                <span class="g3d-back-chip">
                  <i class="${esc(theme.icon)}" aria-hidden="true"></i>
                  ${esc(theme.label)}
                </span>
                <button type="button" class="g3d-flip-back-btn" data-g3d-close title="Úp lại mặt trước thiệp">
                  <i class="fa-solid fa-rotate-left" aria-hidden="true"></i>
                  <span>Lật lại</span>
                </button>
              </div>
              <div class="g3d-back-sender">Gửi từ: <strong>${esc(senderName)}</strong></div>
              <div class="g3d-back-wish">
                ${
                  wishMessage
                    ? `<i class="fa-solid fa-quote-left g3d-wish-quote" aria-hidden="true"></i><span>${esc(wishMessage)}</span>`
                    : `<span>Chúc bạn thật nhiều niềm vui khi nhận món quà <strong>${esc(pkgName)}</strong> này!</span>`
                }
              </div>
              <div class="g3d-back-pkg-pill">
                <i class="fa-solid fa-gift" aria-hidden="true"></i>
                <span>${esc(pkgName)}</span>
              </div>
            </div>
          </div>
        </div>

        <!-- Time-Lock Countdown Gate -->
        <div class="g3d-gate-box is-timelock" data-g3d-timelock-box${isTimeLocked ? "" : " hidden"}>
          <div class="g3d-gate-head">
            <i class="fa-solid fa-clock" aria-hidden="true"></i>
            <div>
              <strong>Món quà được hẹn giờ mở khóa</strong>
              <p>Hộp quà sẽ tự động mở vào lúc <span class="pfm-mono" data-g3d-unlock-label>${esc(gift.unlock_at || "")}</span></p>
            </div>
          </div>
          <div class="g3d-countdown-grid" aria-live="polite">
            <div class="g3d-cd-cell"><strong class="pfm-mono" data-cd="days">00</strong><span>Ngày</span></div>
            <div class="g3d-cd-cell"><strong class="pfm-mono" data-cd="hours">00</strong><span>Giờ</span></div>
            <div class="g3d-cd-cell"><strong class="pfm-mono" data-cd="mins">00</strong><span>Phút</span></div>
            <div class="g3d-cd-cell"><strong class="pfm-mono" data-cd="secs">00</strong><span>Giây</span></div>
          </div>
        </div>

        <!-- Riddle Security Gate -->
        <form class="g3d-gate-box is-riddle" data-g3d-riddle-form${!isTimeLocked && !isRiddleUnlocked ? "" : " hidden"} novalidate>
          <div class="g3d-gate-head">
            <i class="fa-solid fa-key" aria-hidden="true"></i>
            <div>
              <strong>Giải câu đố bí mật để mở khóa quà</strong>
              <p data-g3d-riddle-question>${esc(riddleQuestion)}</p>
            </div>
          </div>
          <div class="g3d-riddle-input-row">
            <label for="giftRiddleAnswerInput" class="g3d-sr-only">Đáp án câu đố mở quà</label>
            <input type="text" id="giftRiddleAnswerInput" class="g3d-riddle-input" data-g3d-riddle-input placeholder="Nhập câu trả lời của bạn..." autocomplete="off" maxlength="160">
            <button type="submit" class="g3d-riddle-submit" data-g3d-riddle-submit>
              <i class="fa-solid fa-unlock-keyhole" aria-hidden="true"></i>
              <span>Mở Khóa</span>
            </button>
          </div>
          <div class="g3d-riddle-feedback" data-g3d-riddle-feedback role="alert" hidden></div>
        </form>
      </div>
    `;

    const cardEl = root.querySelector("[data-g3d-card]");
    const openBtn = root.querySelector("[data-g3d-open]");
    const closeBtn = root.querySelector("[data-g3d-close]");
    const musicBtn = root.querySelector("[data-g3d-music-toggle]");
    const timeLockBox = root.querySelector("[data-g3d-timelock-box]");
    const riddleForm = root.querySelector("[data-g3d-riddle-form]");
    const riddleInput = root.querySelector("[data-g3d-riddle-input]");
    const riddleSubmit = root.querySelector("[data-g3d-riddle-submit]");
    const riddleFeedback = root.querySelector("[data-g3d-riddle-feedback]");

    function syncMusicBtnUI() {
      if (!musicBtn || !musicBox) return;
      const playing = musicBox.isPlaying();
      musicBtn.setAttribute("aria-pressed", playing ? "true" : "false");
      musicBtn.classList.toggle("is-playing", playing);
      const ic = musicBtn.querySelector("i");
      if (ic) ic.className = playing ? "fa-solid fa-volume-high" : "fa-solid fa-volume-xmark";
    }

    function syncGateUI() {
      if (timeLockBox) timeLockBox.hidden = !isTimeLocked;
      if (riddleForm) riddleForm.hidden = isTimeLocked || isRiddleUnlocked;
      if (openBtn) {
        const locked = isGateLocked();
        openBtn.classList.toggle("is-locked", locked);
        if (isTimeLocked) {
          openBtn.innerHTML = '<i class="fa-solid fa-clock" aria-hidden="true"></i> <span>Đang chờ tới giờ mở khóa</span>';
        } else if (!isRiddleUnlocked) {
          openBtn.innerHTML = '<i class="fa-solid fa-lock" aria-hidden="true"></i> <span>Giải câu đố bên dưới để mở thiệp</span>';
        } else {
          openBtn.innerHTML = `<i class="fa-solid fa-envelope-open" aria-hidden="true"></i> <span>${esc(theme.openLabel)}</span>`;
        }
      }
    }

    function openCard(triggerMusic) {
      if (isGateLocked()) {
        if (!isTimeLocked && !isRiddleUnlocked && riddleInput) {
          riddleInput.focus();
        }
        return false;
      }
      isCardOpened = true;
      if (cardEl) cardEl.classList.add("is-opened");
      if (triggerMusic && musicBox && !musicBox.isPlaying()) {
        musicBox.start();
        syncMusicBtnUI();
      }
      if (typeof opts.onOpen === "function") {
        try {
          opts.onOpen({ gift, theme: themeKey, unlock_proof: unlockProof });
        } catch (_) {}
      }
      return true;
    }

    function closeCard() {
      isCardOpened = false;
      if (cardEl) cardEl.classList.remove("is-opened");
    }

    function tickTimeLock() {
      if (document.hidden) return;
      if (!isTimeLocked || !unlockAtMs) return;
      const remSec = Math.max(0, Math.ceil((unlockAtMs - Date.now()) / 1000));
      const parts = formatCountdownParts(remSec);
      ["days", "hours", "mins", "secs"].forEach((k) => {
        const el = root.querySelector(`[data-cd="${k}"]`);
        if (el) el.textContent = parts[k];
      });
      if (remSec <= 0) {
        isTimeLocked = false;
        if (countdownTimer) {
          clearInterval(countdownTimer);
          countdownTimer = null;
        }
        syncGateUI();
        if (isRiddleUnlocked && typeof opts.onUnlocked === "function") {
          try {
            opts.onUnlocked({ gift, unlock_proof: unlockProof, unlocked: true });
          } catch (_) {}
        }
      }
    }

    function showRiddleFeedback(msg, isError) {
      if (!riddleFeedback) return;
      if (!msg) {
        riddleFeedback.hidden = true;
        riddleFeedback.textContent = "";
        return;
      }
      riddleFeedback.hidden = false;
      riddleFeedback.className = `g3d-riddle-feedback ${isError ? "is-error" : "is-success"}`;
      riddleFeedback.textContent = msg;
    }

    openBtn?.addEventListener("click", () => openCard(true));
    closeBtn?.addEventListener("click", closeCard);
    musicBtn?.addEventListener("click", () => {
      if (!musicBox) return;
      musicBox.toggle();
      syncMusicBtnUI();
    });

    riddleForm?.addEventListener("submit", async (e) => {
      e.preventDefault();
      if (!riddleInput || !riddleSubmit || riddleSubmit.disabled) return;
      const answer = String(riddleInput.value || "").trim();
      if (!answer) {
        showRiddleFeedback("Vui lòng nhập đáp án câu đố trước khi mở khóa.", true);
        riddleInput.focus();
        return;
      }
      if (!giftToken) {
        showRiddleFeedback("Thiếu mã quà tặng để xác thực câu đố.", true);
        return;
      }

      const origHtml = riddleSubmit.innerHTML;
      riddleSubmit.disabled = true;
      riddleSubmit.innerHTML = '<i class="fa-solid fa-spinner fa-spin" aria-hidden="true"></i> <span>Đang kiểm tra...</span>';
      showRiddleFeedback("", false);

      try {
        const res = await fetch(`/api/gift/${encodeURIComponent(giftToken)}/verify-riddle`, {
          method: "POST",
          headers: { "Content-Type": "application/json", Accept: "application/json" },
          body: JSON.stringify({ answer }),
        });
        const data = await res.json().catch(() => ({}));
        if (res.status === 423 || data.code === "LOCKED_BY_TIME") {
          isTimeLocked = true;
          if (data.unlock_at_iso) {
            const parsed = Date.parse(String(data.unlock_at_iso));
            if (!Number.isNaN(parsed)) unlockAtMs = parsed;
          } else if (Number(data.seconds_remaining) > 0) {
            unlockAtMs = Date.now() + Number(data.seconds_remaining) * 1000;
          }
          syncGateUI();
          tickTimeLock();
          if (!countdownTimer) countdownTimer = setInterval(tickTimeLock, 1000);
          showRiddleFeedback(data.msg || data.error || "Món quà đang được khóa hẹn giờ mở.", true);
          return;
        }
        if (!res.ok || !data.unlocked) {
          showRiddleFeedback(data.msg || data.error || "Đáp án chưa chính xác! Vui lòng thử lại.", true);
          riddleInput.focus();
          riddleInput.select();
          return;
        }

        isRiddleUnlocked = true;
        unlockProof = String(data.unlock_proof || "");
        showRiddleFeedback(data.msg || "Đã mở khóa hộp quà thành công!", false);
        syncGateUI();
        openCard(true);
        if (typeof opts.onUnlocked === "function") {
          try {
            opts.onUnlocked({ gift, unlock_proof: unlockProof, unlocked: true });
          } catch (_) {}
        }
      } catch (_) {
        showRiddleFeedback("Lỗi kết nối máy chủ khi kiểm tra câu đố. Vui lòng thử lại!", true);
      } finally {
        if (riddleSubmit && riddleSubmit.isConnected) {
          riddleSubmit.disabled = false;
          riddleSubmit.innerHTML = origHtml;
        }
      }
    });

    syncGateUI();
    if (isTimeLocked && unlockAtMs > 0) {
      tickTimeLock();
      countdownTimer = setInterval(tickTimeLock, 1000);
    }

    const onPageHide = () => {
      if (musicBox) musicBox.stop();
    };
    global.addEventListener("pagehide", onPageHide);

    const instance = {
      theme: themeKey,
      open: () => openCard(true),
      close: closeCard,
      isLocked: isGateLocked,
      isOpened: () => isCardOpened,
      getUnlockProof: () => unlockProof,
      musicBox,
      destroy() {
        if (countdownTimer) {
          clearInterval(countdownTimer);
          countdownTimer = null;
        }
        global.removeEventListener("pagehide", onPageHide);
        if (musicBox) musicBox.destroy();
      },
    };
    return instance;
  }

  function destroy(instance) {
    if (instance && typeof instance.destroy === "function") {
      instance.destroy();
    }
  }

  global.DthGift3DCard = {
    THEMES,
    mount,
    createMusicBox,
    destroy,
  };
})(window);
