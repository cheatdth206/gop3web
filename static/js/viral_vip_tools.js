/* ==========================================================================
   DTHub Cluster 3 Viral VIP Tools JS (Vanilla ES6, Zero External Deps)
   - /hashtag-xu-huong: 1-tap copy bundle/single tags + filter
   - /tao-gop-quy & /gop-quy/<token>: create PoolPot, friend QR, live polling
   - /tao-khung-avatar: 1080x1080 Canvas Avatar Frame Studio (6 glow frames)
   ========================================================================== */
(function (global) {
  "use strict";

  function escHtml(val) {
    return String(val == null ? "" : val)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function safeImgUrl(raw) {
    const s = String(raw || "").trim();
    if (!s) return "";
    if (/^https?:\/\//i.test(s) || /^data:image\//i.test(s) || (s.startsWith("/") && !s.startsWith("//"))) {
      return s;
    }
    return "";
  }

  function safeNavUrl(raw) {
    const s = String(raw || "").trim();
    if (!s) return "";
    if (s.startsWith("/") && !s.startsWith("//")) return s;
    try {
      const u = new URL(s, window.location.origin);
      if ((u.protocol === "http:" || u.protocol === "https:") && u.origin === window.location.origin) {
        return u.href;
      }
    } catch (_) {}
    return "";
  }

  async function copyText(txt, btnEl) {
    const val = String(txt || "").trim();
    if (!val) return false;
    let copied = false;
    try {
      if (navigator.clipboard && navigator.clipboard.writeText) {
        await navigator.clipboard.writeText(val);
        copied = true;
      }
    } catch (_) {}
    if (!copied) {
      const ta = document.createElement("textarea");
      ta.value = val;
      ta.style.position = "fixed";
      ta.style.opacity = "0";
      const focused = document.activeElement;
      document.body.appendChild(ta);
      ta.select();
      try { copied = document.execCommand("copy") === true; } catch (_) {}
      ta.remove();
      if (focused && typeof focused.focus === "function") focused.focus({ preventScroll: true });
    }
    if (btnEl) {
      if (!btnEl._dthCopyOriginal) btnEl._dthCopyOriginal = btnEl.innerHTML;
      clearTimeout(btnEl._dthCopyTimer);
      btnEl.innerHTML = copied
        ? '<i class="fa-solid fa-check" aria-hidden="true"></i> Đã sao chép!'
        : "Không thể sao chép";
      btnEl._dthCopyTimer = setTimeout(function () {
        btnEl.innerHTML = btnEl._dthCopyOriginal;
        delete btnEl._dthCopyOriginal;
      }, 1800);
    }
    const feedback = document.getElementById("htCopyFeedback");
    if (feedback) feedback.textContent = copied ? "Đã sao chép hashtag." : "Không thể sao chép tự động. Vui lòng chọn và sao chép hashtag thủ công.";
    return copied;
  }

  // --------------------------------------------------------------------------
  // 7. HASHTAG XU HUONG (/hashtag-xu-huong)
  // --------------------------------------------------------------------------
  function initHashtagPage() {
    const root = document.getElementById("vipHashtagRoot");
    if (!root) return;

    root.addEventListener("click", function (ev) {
      const copyBtn = ev.target && ev.target.closest ? ev.target.closest("[data-copy-tags]") : null;
      if (copyBtn) {
        copyText(copyBtn.getAttribute("data-copy-tags"), copyBtn);
        return;
      }
      const filterBtn = ev.target && ev.target.closest ? ev.target.closest("[data-hashtag-filter]") : null;
      if (filterBtn) {
        const cat = filterBtn.getAttribute("data-hashtag-filter");
        root.querySelectorAll("[data-hashtag-filter]").forEach(function (b) {
          b.classList.toggle("active", b === filterBtn);
          b.setAttribute("aria-pressed", b === filterBtn ? "true" : "false");
        });
        root.querySelectorAll("[data-hashtag-card]").forEach(function (card) {
          const cid = card.getAttribute("data-hashtag-card");
          card.hidden = (cat !== "all" && cid !== cat);
        });
      }
    });
  }

  // --------------------------------------------------------------------------
  // 8. GROUP POOLPOT (/tao-gop-quy & /gop-quy/<token>)
  // --------------------------------------------------------------------------
  function firstPoolFormProblem(form) {
    const amount = form.querySelector("#poolGoalAmount");
    const phone = form.querySelector("#poolCreatorPhone");
    const goal = Number(amount.value);
    const checks = [
      [form.querySelector("#poolTitle"), (el) => el.value.trim(), "Hãy nhập tiêu đề quỹ góp."],
      [amount, () => Number.isInteger(goal) && goal >= 10000 && goal <= 50000000, "Tổng tiền mục tiêu phải từ 10.000đ đến 50.000.000đ."],
      [form.querySelector("#poolPackageName"), (el) => el.value.trim(), "Hãy nhập tên gói muốn mua khi đủ quỹ."],
      [form.querySelector("#poolTargetValue"), (el) => el.value.trim(), "Hãy nhập UID, link hoặc username nhận đơn."],
      [phone, (el) => /^(?:\+?84|0)\d{9}$/.test(el.value.replace(/[\s.-]/g, "")), "Hãy nhập đúng số Zalo trưởng nhóm, ví dụ 0912345678."],
    ];
    const failed = checks.find(([el, ok]) => el && !ok(el));
    return failed ? { el: failed[0], message: failed[2] } : null;
  }

  function initPoolPotPage() {
    const createForm = document.getElementById("poolCreateForm");
    if (createForm) {
      createForm.addEventListener("submit", async function (ev) {
        ev.preventDefault();
        const fb = document.getElementById("poolCreateFeedback");
        const submitBtn = document.getElementById("btnPoolCreateSubmit");
        const problem = firstPoolFormProblem(createForm);
        createForm.querySelectorAll("[aria-invalid]").forEach(function (el) {
          el.removeAttribute("aria-invalid");
          el.removeAttribute("aria-describedby");
        });
        if (problem) {
          problem.el.setAttribute("aria-invalid", "true");
          problem.el.setAttribute("aria-describedby", "poolCreateFeedback");
          if (fb) { fb.textContent = problem.message; fb.style.color = "var(--pp-danger, #C62F3D)"; }
          problem.el.focus();
          return;
        }
        if (submitBtn) submitBtn.disabled = true;
        if (fb) { fb.textContent = "Đang khởi tạo quỹ góp VietQR..."; fb.style.color = ""; }
        try {
          const payload = {
            title: (document.getElementById("poolTitle")?.value || "").trim(),
            service_type: (document.getElementById("poolServiceType")?.value || "hotlike").trim(),
            package_name: (document.getElementById("poolPackageName")?.value || "").trim(),
            target_value: (document.getElementById("poolTargetValue")?.value || "").trim(),
            creator_phone: (document.getElementById("poolCreatorPhone")?.value || "").trim(),
            goal_amount: (document.getElementById("poolGoalAmount")?.value || "").trim()
          };
          const res = await fetch("/api/pool/create", {
            method: "POST",
            headers: { "Content-Type": "application/json", "X-Requested-With": "XMLHttpRequest" },
            body: JSON.stringify(payload)
          });
          const data = await res.json().catch(function () { return {}; });
          if (!res.ok || !data.ok) {
            if (fb) { fb.textContent = data.error || data.msg || "Không thể tạo quỹ góp."; fb.style.color = "var(--pp-danger, #C62F3D)"; }
            return;
          }
          const nextUrl = safeNavUrl(data.share_url);
          if (nextUrl) {
            window.location.href = nextUrl;
          } else if (fb) {
            fb.textContent = "Đã tạo quỹ góp thành công!";
            fb.style.color = "var(--pp-green, #0D645D)";
          }
        } catch (_) {
          if (fb) { fb.textContent = "Lỗi kết nối máy chủ."; fb.style.color = "var(--pp-danger, #C62F3D)"; }
        } finally {
          if (submitBtn) submitBtn.disabled = false;
        }
      });
    }

    const detailRoot = document.getElementById("poolDetailRoot");
    if (detailRoot) {
      const token = detailRoot.getAttribute("data-pool-token") || "";
      const copyShareBtn = document.getElementById("btnCopyPoolShareUrl");
      if (copyShareBtn) {
        copyShareBtn.addEventListener("click", function () {
          copyText(window.location.href, copyShareBtn);
        });
      }

      const qrForm = document.getElementById("poolContributeQrForm");
      if (qrForm && token) {
        qrForm.addEventListener("submit", async function (ev) {
          ev.preventDefault();
          const amtEl = document.getElementById("poolContribAmount");
          const outEl = document.getElementById("poolQrResultBox");
          const amount = (amtEl?.value || "").trim();
          if (outEl) outEl.innerHTML = "<p>Đang tạo mã VietQR góp quỹ...</p>";
          try {
            const res = await fetch("/api/pool/" + encodeURIComponent(token) + "/contribute-qr", {
              method: "POST",
              headers: { "Content-Type": "application/json", "X-Requested-With": "XMLHttpRequest" },
              body: JSON.stringify({ amount: amount })
            });
            const data = await res.json().catch(function () { return {}; });
            if (!res.ok || !data.ok) {
              if (outEl) outEl.innerHTML = '<p style="color:var(--pp-danger, #C62F3D);">' + escHtml(data.error || data.msg || "Không thể tạo mã QR.") + "</p>";
              return;
            }
            const qr = data.qr || {};
            const qrImgUrl = safeImgUrl(qr.qr_url);
            if (outEl) {
              outEl.innerHTML =
                '<div style="text-align:center;padding:16px;border-radius:14px;background:var(--pp-surface-2);border:1px solid var(--pp-gold-border);">' +
                  (qrImgUrl
                    ? '<img src="' + escHtml(qrImgUrl) + '" alt="Mã VietQR góp quỹ" width="220" height="220" style="border-radius:12px;background:#fff;padding:6px;max-width:100%;height:auto;">'
                    : "") +
                  '<p style="margin:10px 0 4px;font-weight:700;font-variant-numeric:tabular-nums;font-feature-settings:\'tnum\' 1,\'zero\' 0;">Số tiền góp: ' + escHtml(data.amount_formatted || "") + "</p>" +
                  '<p style="margin:0 0 4px;font-size:0.86rem;">Nội dung CK (bắt buộc): <strong><code>' + escHtml(data.pay_code || "") + "</code></strong></p>" +
                  '<p style="margin:0;font-size:0.8rem;color:var(--pp-muted);">' + escHtml(qr.bank_name || "") + " • STK: " + escHtml(qr.account_number || "") + "</p>" +
                "</div>";
            }
          } catch (_) {
            if (outEl) outEl.innerHTML = '<p style="color:var(--pp-danger, #C62F3D);">Lỗi kết nối khi tạo VietQR.</p>';
          }
        });
      }

      // Auto-refresh progress every 45s while COLLECTING (pauses when hidden or idle > 5 min)
      if (token && detailRoot.getAttribute("data-pool-status") === "COLLECTING") {
        const POOL_POLL_MS = 45000;
        const POOL_IDLE_PAUSE_MS = 5 * 60 * 1000;
        let lastPoolActivityAt = Date.now();
        let poolPollInFlight = false;
        let pollTimer = null;

        const pollPoolStatus = function () {
          if (document.hidden || poolPollInFlight) return;
          if (Date.now() - lastPoolActivityAt > POOL_IDLE_PAUSE_MS) return;
          poolPollInFlight = true;
          fetch("/api/pool/" + encodeURIComponent(token) + "/status")
            .then(function (r) { return r.json().catch(function () { return {}; }); })
            .then(function (d) {
              if (!d || !d.ok || !d.pot) return;
              const pctEl = document.getElementById("poolProgressPct");
              const barEl = document.getElementById("poolProgressFill");
              const curEl = document.getElementById("poolCurrentFormatted");
              const pctNum = Math.max(0, Math.min(100, Number(d.pot.progress_pct) || 0));
              if (pctEl) pctEl.textContent = pctNum + "%";
              if (barEl) barEl.style.width = pctNum + "%";
              if (curEl) curEl.textContent = d.pot.current_amount_formatted || "";
              if (d.pot.status !== "COLLECTING") {
                if (pollTimer) { clearInterval(pollTimer); pollTimer = null; }
                window.location.reload();
              }
            })
            .catch(function () {})
            .finally(function () {
              poolPollInFlight = false;
            });
        };

        const markPoolActive = function () {
          const wasIdle = (Date.now() - lastPoolActivityAt) > POOL_IDLE_PAUSE_MS;
          lastPoolActivityAt = Date.now();
          if (wasIdle && !document.hidden) pollPoolStatus();
        };
        ["pointerdown", "keydown", "scroll", "touchstart"].forEach(function (evt) {
          window.addEventListener(evt, markPoolActive, { passive: true });
        });

        pollTimer = setInterval(function () {
          if (document.hidden) return;
          pollPoolStatus();
        }, POOL_POLL_MS);

        document.addEventListener("visibilitychange", function () {
          if (!document.hidden) {
            lastPoolActivityAt = Date.now();
            pollPoolStatus();
          }
        });
        window.addEventListener("pagehide", function () {
          if (pollTimer) { clearInterval(pollTimer); pollTimer = null; }
        }, { passive: true });
      }
    }
  }

  // --------------------------------------------------------------------------
  // 9. AVATAR FRAME STUDIO 1080x1080 (/tao-khung-avatar)
  // --------------------------------------------------------------------------
  const AVATAR_FRAMES = [
    {
      id: "challenger",
      name: "Khung Thách Đấu",
      sub: "Hào quang vàng kim & ngọn lửa chiến tướng",
      ringA: "#f59e0b",
      ringB: "#fef08a",
      ringC: "#b45309",
      glow: "rgba(245, 158, 11, 0.55)",
      badge: "THÁCH ĐẤU",
      badgeBg: "#181209",
      badgeFg: "#fde68a"
    },
    {
      id: "locket_gold",
      name: "Vương Miện Locket Gold",
      sub: "Ánh vàng hoàng gia sang trọng",
      ringA: "#eab308",
      ringB: "#fef9c3",
      ringC: "#a16207",
      glow: "rgba(234, 179, 8, 0.52)",
      badge: "LOCKET GOLD",
      badgeBg: "#1a1406",
      badgeFg: "#fef08a"
    },
    {
      id: "champagne_vip",
      name: "Vòng Champagne VIP",
      sub: "Quiet Luxury ánh đồng tinh tế",
      ringA: "#c5a059",
      ringB: "#f5e6c8",
      ringC: "#7c5e2a",
      glow: "rgba(197, 160, 89, 0.48)",
      badge: "VIP MEMBER",
      badgeBg: "#0b0b0b",
      badgeFg: "#e6cb92"
    },
    {
      id: "neon_cyber",
      name: "Neon Cyber",
      sub: "Đôi vòng quang phổ Cyan & Violet",
      ringA: "#06b6d4",
      ringB: "#a855f7",
      ringC: "#2563eb",
      glow: "rgba(6, 182, 212, 0.55)",
      badge: "CYBER ELITE",
      badgeBg: "#090d1a",
      badgeFg: "#67e8f9"
    },
    {
      id: "sakura_glow",
      name: "Sakura Glow",
      sub: "Cánh hoa anh đào ánh ngọc trai",
      ringA: "#f472b6",
      ringB: "#fbcfe8",
      ringC: "#be185d",
      glow: "rgba(244, 114, 182, 0.5)",
      badge: "SAKURA VIP",
      badgeBg: "#210b15",
      badgeFg: "#fbcfe8"
    },
    {
      id: "obsidian_black",
      name: "Obsidian Black",
      sub: "Đen nhám Titanium viền bạc hairline",
      ringA: "#e4e4e7",
      ringB: "#71717a",
      ringC: "#18181b",
      glow: "rgba(228, 228, 231, 0.32)",
      badge: "OBSIDIAN",
      badgeBg: "#09090b",
      badgeFg: "#faf9f6"
    }
  ];

  function initAvatarFrameStudio() {
    const canvas = document.getElementById("avatarFrameCanvas");
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    const uploadInput = document.getElementById("avatarUploadInput");
    const zoomInput = document.getElementById("avatarZoomRange");
    const resetBtn = document.getElementById("btnAvatarResetPos");
    const downloadBtn = document.getElementById("btnAvatarDownloadPng");
    const frameGrid = document.getElementById("avatarFramePicker");
    const badgeToggle = document.getElementById("avatarShowBadge");
    const uploadError = document.getElementById("avatarUploadError");
    const MAX_IMAGE_BYTES = 10 * 1024 * 1024;
    const MAX_IMAGE_PIXELS = 40_000_000;
    let uploadSerial = 0;
    let loadingImage = false;
    if (downloadBtn) downloadBtn.disabled = true;
    function reportImageStatus(message) {
      if (uploadError) {
        uploadError.textContent = message || "";
        uploadError.hidden = !message;
      }
      if (uploadInput) uploadInput.setAttribute("aria-invalid", message ? "true" : "false");
    }

    let activeFrame = AVATAR_FRAMES[0];
    let loadedImg = null;
    let zoom = 1.0;
    let offsetX = 0;
    let offsetY = 0;
    let dragging = false;
    let dragStartX = 0;
    let dragStartY = 0;

    if (frameGrid) {
      frameGrid.innerHTML = AVATAR_FRAMES.map(function (f, i) {
        return (
          '<button type="button" class="af-frame-btn' + (i === 0 ? " active" : "") + '" data-frame-id="' + f.id + '" aria-pressed="' + (i === 0 ? "true" : "false") + '">' +
            '<span class="af-swatch" style="background:linear-gradient(135deg,' + f.ringA + "," + f.ringB + "," + f.ringC + ');"></span>' +
            '<span class="af-meta"><strong>' + f.name + "</strong><small>" + f.sub + "</small></span>" +
          "</button>"
        );
      }).join("");

      frameGrid.addEventListener("click", function (ev) {
        const btn = ev.target && ev.target.closest ? ev.target.closest("[data-frame-id]") : null;
        if (!btn) return;
        const fid = btn.getAttribute("data-frame-id");
        activeFrame = AVATAR_FRAMES.find(function (f) { return f.id === fid; }) || AVATAR_FRAMES[0];
        frameGrid.querySelectorAll("[data-frame-id]").forEach(function (b) {
          b.classList.toggle("active", b === btn);
          b.setAttribute("aria-pressed", b === btn ? "true" : "false");
        });
        render();
      });
    }

    function drawCrown(cx, cy, colorA, colorB) {
      ctx.save();
      ctx.translate(cx, cy);
      const grad = ctx.createLinearGradient(-70, -45, 70, 30);
      grad.addColorStop(0, colorB);
      grad.addColorStop(0.5, colorA);
      grad.addColorStop(1, colorB);
      ctx.fillStyle = grad;
      ctx.beginPath();
      ctx.moveTo(-64, 24);
      ctx.lineTo(-76, -24);
      ctx.lineTo(-32, 0);
      ctx.lineTo(0, -42);
      ctx.lineTo(32, 0);
      ctx.lineTo(76, -24);
      ctx.lineTo(64, 24);
      ctx.closePath();
      ctx.fill();
      ctx.lineWidth = 3;
      ctx.strokeStyle = "rgba(255,255,255,0.65)";
      ctx.stroke();
      ctx.restore();
    }

    function drawStarSparkle(x, y, r, color) {
      ctx.save();
      ctx.translate(x, y);
      ctx.fillStyle = color;
      ctx.beginPath();
      for (let i = 0; i < 4; i++) {
        const a = (i * Math.PI) / 2;
        ctx.lineTo(Math.cos(a) * r, Math.sin(a) * r);
        ctx.lineTo(Math.cos(a + Math.PI / 4) * (r * 0.28), Math.sin(a + Math.PI / 4) * (r * 0.28));
      }
      ctx.closePath();
      ctx.fill();
      ctx.restore();
    }

    function render() {
      const W = 1080;
      const H = 1080;
      const cx = W / 2;
      const cy = H / 2;
      const avatarR = 418;

      ctx.imageSmoothingEnabled = true;
      ctx.imageSmoothingQuality = "high";
      ctx.clearRect(0, 0, W, H);

      // Deep luxury studio backdrop
      const bgGrad = ctx.createRadialGradient(cx, cy, 120, cx, cy, 620);
      bgGrad.addColorStop(0, "#1c1b19");
      bgGrad.addColorStop(1, "#080809");
      ctx.fillStyle = bgGrad;
      ctx.fillRect(0, 0, W, H);

      // Outer ambient aura
      ctx.save();
      ctx.beginPath();
      ctx.arc(cx, cy, avatarR + 46, 0, Math.PI * 2);
      ctx.shadowColor = activeFrame.glow;
      ctx.shadowBlur = 64;
      ctx.lineWidth = 14;
      ctx.strokeStyle = activeFrame.ringA;
      ctx.stroke();
      ctx.restore();

      // Clipped circular avatar photo (or sleek monogram placeholder)
      ctx.save();
      ctx.beginPath();
      ctx.arc(cx, cy, avatarR, 0, Math.PI * 2);
      ctx.closePath();
      ctx.clip();

      if (loadedImg) {
        const baseScale = Math.max((avatarR * 2) / loadedImg.width, (avatarR * 2) / loadedImg.height);
        const finalW = loadedImg.width * baseScale * zoom;
        const finalH = loadedImg.height * baseScale * zoom;
        ctx.drawImage(loadedImg, cx - finalW / 2 + offsetX, cy - finalH / 2 + offsetY, finalW, finalH);
      } else {
        const phGrad = ctx.createLinearGradient(cx - 320, cy - 320, cx + 320, cy + 320);
        phGrad.addColorStop(0, "#232220");
        phGrad.addColorStop(1, "#111113");
        ctx.fillStyle = phGrad;
        ctx.fillRect(cx - avatarR, cy - avatarR, avatarR * 2, avatarR * 2);
        ctx.fillStyle = "rgba(250, 249, 246, 0.78)";
        ctx.font = '700 44px "Plus Jakarta Sans", Inter, sans-serif';
        ctx.textAlign = "center";
        ctx.fillText("TẢI ẢNH AVATAR CỦA BẠN", cx, cy - 12);
        ctx.fillStyle = "rgba(250, 249, 246, 0.45)";
        ctx.font = '500 28px Inter, sans-serif';
        ctx.fillText("Kéo trực tiếp để căn giữa • Zoom 1080×1080 HD", cx, cy + 40);
      }
      ctx.restore();

      // Primary multi-stop metallic ring
      const ringGrad = ctx.createLinearGradient(cx - 460, cy - 460, cx + 460, cy + 460);
      ringGrad.addColorStop(0, activeFrame.ringB);
      ringGrad.addColorStop(0.35, activeFrame.ringA);
      ringGrad.addColorStop(0.68, activeFrame.ringC);
      ringGrad.addColorStop(1, activeFrame.ringB);

      ctx.save();
      ctx.beginPath();
      ctx.arc(cx, cy, avatarR + 18, 0, Math.PI * 2);
      ctx.lineWidth = 34;
      ctx.strokeStyle = ringGrad;
      ctx.stroke();

      // Inner specular hairline
      ctx.beginPath();
      ctx.arc(cx, cy, avatarR + 2, 0, Math.PI * 2);
      ctx.lineWidth = 3;
      ctx.strokeStyle = "rgba(255,255,255,0.68)";
      ctx.stroke();

      // Outer geometric filigree arcs
      ctx.beginPath();
      ctx.arc(cx, cy, avatarR + 46, -Math.PI * 0.78, -Math.PI * 0.22);
      ctx.lineWidth = 6;
      ctx.strokeStyle = activeFrame.ringB;
      ctx.stroke();

      ctx.beginPath();
      ctx.arc(cx, cy, avatarR + 46, Math.PI * 0.22, Math.PI * 0.78);
      ctx.lineWidth = 6;
      ctx.strokeStyle = activeFrame.ringB;
      ctx.stroke();
      ctx.restore();

      // Frame-specific accents
      if (activeFrame.id === "locket_gold" || activeFrame.id === "challenger") {
        drawCrown(cx, cy - avatarR - 22, activeFrame.ringA, activeFrame.ringB);
      }
      drawStarSparkle(cx - 340, cy - 300, 24, activeFrame.ringB);
      drawStarSparkle(cx + 355, cy - 260, 18, "#ffffff");
      drawStarSparkle(cx + 325, cy + 310, 22, activeFrame.ringB);

      // Bottom VIP badge pill
      if (!badgeToggle || badgeToggle.checked) {
        const bw = 340;
        const bh = 68;
        const bx = cx - bw / 2;
        const by = cy + avatarR - 14;
        ctx.save();
        ctx.beginPath();
        ctx.roundRect(bx, by, bw, bh, 34);
        ctx.fillStyle = activeFrame.badgeBg;
        ctx.fill();
        ctx.lineWidth = 3;
        ctx.strokeStyle = activeFrame.ringA;
        ctx.stroke();
        ctx.fillStyle = activeFrame.badgeFg;
        ctx.font = '800 30px "Plus Jakarta Sans", Inter, sans-serif';
        ctx.textAlign = "center";
        ctx.textBaseline = "middle";
        ctx.fillText(activeFrame.badge, cx, by + bh / 2 + 1);
        ctx.restore();
      }

      // Subtle DTHub watermark
      ctx.save();
      ctx.fillStyle = "rgba(250, 249, 246, 0.36)";
      ctx.font = '600 20px "JetBrains Mono", monospace';
      ctx.textAlign = "right";
      ctx.fillText("DTHub Studio", W - 36, H - 28);
      ctx.restore();
    }

    if (uploadInput) {
      uploadInput.addEventListener("change", function () {
        const serial = ++uploadSerial;
        const file = uploadInput.files && uploadInput.files[0];
        loadedImg = null;
        loadingImage = Boolean(file);
        if (downloadBtn) downloadBtn.disabled = true;
        reportImageStatus("");
        render();
        if (!file) { loadingImage = false; return; }
        if (!["image/jpeg", "image/png", "image/webp"].includes(file.type) || file.size <= 0 || file.size > MAX_IMAGE_BYTES) {
          loadingImage = false;
          reportImageStatus("Vui lòng chọn ảnh JPG, PNG hoặc WebP hợp lệ, dung lượng tối đa 10 MB.");
          uploadInput.value = "";
          return;
        }
        const source = URL.createObjectURL(file);
        const img = new Image();
        const fail = (message) => {
          URL.revokeObjectURL(source);
          if (serial !== uploadSerial) return;
          loadingImage = false;
          loadedImg = null;
          uploadInput.value = "";
          reportImageStatus(message);
          render();
        };
        img.onload = function () {
          URL.revokeObjectURL(source);
          if (serial !== uploadSerial) return;
          if (!img.naturalWidth || !img.naturalHeight || img.naturalWidth * img.naturalHeight > MAX_IMAGE_PIXELS) {
            fail("Ảnh quá lớn hoặc kích thước không hợp lệ (tối đa 40 megapixel).");
            return;
          }
          loadedImg = img;
          loadingImage = false;
          zoom = 1.0; offsetX = 0; offsetY = 0;
          if (zoomInput) zoomInput.value = "1";
          if (downloadBtn) downloadBtn.disabled = false;
          render();
        };
        img.onerror = function () { fail("Không đọc được ảnh. Hãy chọn một tệp JPG, PNG hoặc WebP khác."); };
        img.src = source;
      });
    }

    if (zoomInput) {
      zoomInput.addEventListener("input", function () {
        zoom = parseFloat(zoomInput.value) || 1.0;
        render();
      });
    }

    if (badgeToggle) {
      badgeToggle.addEventListener("change", render);
    }

    if (resetBtn) {
      resetBtn.addEventListener("click", function () {
        zoom = 1.0;
        offsetX = 0;
        offsetY = 0;
        if (zoomInput) zoomInput.value = "1";
        render();
      });
    }

    canvas.addEventListener("pointerdown", function (ev) {
      if (!loadedImg || loadingImage) return;
      dragging = true;
      dragStartX = ev.clientX;
      dragStartY = ev.clientY;
      canvas.setPointerCapture(ev.pointerId);
    });
    canvas.addEventListener("pointermove", function (ev) {
      if (!dragging) return;
      const rect = canvas.getBoundingClientRect();
      const scale = 1080 / Math.max(1, rect.width);
      offsetX += (ev.clientX - dragStartX) * scale;
      offsetY += (ev.clientY - dragStartY) * scale;
      dragStartX = ev.clientX;
      dragStartY = ev.clientY;
      render();
    });
    canvas.addEventListener("pointerup", function () { dragging = false; });
    canvas.addEventListener("pointercancel", function () { dragging = false; });
    canvas.addEventListener("lostpointercapture", function () { dragging = false; });

    if (downloadBtn) {
      downloadBtn.addEventListener("click", function () {
        if (!loadedImg || loadingImage) {
          reportImageStatus("Hãy tải ảnh hợp lệ trước khi xuất PNG.");
          return;
        }
        render();
        const frameId = activeFrame.id;
        canvas.toBlob(function (blob) {
          if (!blob) { reportImageStatus("Không thể tạo PNG. Hãy thử lại."); return; }
          const link = document.createElement("a");
          const source = URL.createObjectURL(blob);
          link.download = "dthub-avatar-" + frameId + "-1080.png";
          link.href = source;
          document.body.appendChild(link);
          link.click();
          link.remove();
          setTimeout(function () { URL.revokeObjectURL(source); }, 1000);
        }, "image/png");
      });
    }

    if (document.fonts && document.fonts.ready) {
      document.fonts.ready.then(render).catch(render);
    }
    render();
  }

  function boot() {
    initHashtagPage();
    initPoolPotPage();
    initAvatarFrameStudio();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", boot);
  } else {
    boot();
  }
})(window);
