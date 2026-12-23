/* ==========================================================================
   DTH SERVICES — Tool 2: Liên Quân 1v1 Hot PK Comparator & HD Canvas Exporter
   Supports Feed 4:5 (1080x1350) & Story 9:16 (1080x1920) via /api/tools/avatar-proxy
   ========================================================================== */
(function () {
  "use strict";

  const UID_RE = /^[0-9]{9,20}$/;
  const RATIOS = {
    feed: { width: 1080, height: 1350, label: "1080x1350" },
    story: { width: 1080, height: 1920, label: "1080x1920" },
  };

  let activeMode = "fire";
  let activeRatio = "feed";
  let lastPkData = null;
  let renderSerial = 0;
  let canvasReady = false;
  let lookupSerial = 0;
  let toastTimer = null;

  function showToast(msg) {
    const el = document.getElementById("vtToast");
    if (!el) return;
    el.textContent = String(msg || "");
    el.hidden = false;
    if (toastTimer) clearTimeout(toastTimer);
    toastTimer = setTimeout(function () {
      el.hidden = true;
    }, 2400);
  }

  function formatNumber(n) {
    const num = Math.max(0, Math.floor(Number(n) || 0));
    try {
      return num.toLocaleString("vi-VN");
    } catch (_) {
      return String(num);
    }
  }

  function isPlayerHotKnown(player) {
    if (!player || typeof player !== "object") return false;
    if (player.lookup_available === false || player.hot_known === false) return false;
    return player.current_hot !== null && player.current_hot !== undefined && Number.isFinite(Number(player.current_hot));
  }

  function formatPlayerHot(player) {
    return isPlayerHotKnown(player) ? formatNumber(player.current_hot) : "Không rõ";
  }

  function isVerdictUnavailable(data) {
    if (!data || typeof data !== "object") return true;
    const v = data.verdict || {};
    if (data.hot_known === false || data.lookup_available === false) return true;
    if (v.hot_known === false || v.lookup_available === false) return true;
    if (v.result_status === "LOOKUP_UNAVAILABLE" || data.result_status === "LOOKUP_UNAVAILABLE") return true;
    if (v.winner_side === null || v.winner_side === undefined || v.winner_side === "") return true;
    return !isPlayerHotKnown(data.player_a) || !isPlayerHotKnown(data.player_b);
  }

  function getInitials(name, fallback) {
    const clean = String(name || "").trim();
    if (!clean) return fallback || "A";
    const chars = Array.from(clean);
    return chars.slice(0, 2).join("").toUpperCase();
  }

  function invalidatePkResult() {
    ++lookupSerial;
    ++renderSerial;
    lastPkData = null;
    canvasReady = false;
    const result = document.getElementById("pkResultSection");
    if (result) result.hidden = true;
    const button = document.getElementById("btnDownloadPkCard");
    if (button) button.disabled = true;
    const start = document.getElementById("btnStartPk");
    if (start) start.disabled = false;
  }

  function setError(msg) {
    const el = document.getElementById("pkErrorAlert");
    if (!el) return;
    if (!msg) {
      el.hidden = true;
      el.textContent = "";
      return;
    }
    el.hidden = false;
    el.innerHTML = "";
    const ic = document.createElement("i");
    ic.className = "fa-solid fa-circle-exclamation";
    ic.setAttribute("aria-hidden", "true");
    const sp = document.createElement("span");
    sp.textContent = msg;
    el.appendChild(ic);
    el.appendChild(sp);
  }

  function setAvatarElement(containerEl, player, fallbackLetter) {
    if (!containerEl) return;
    containerEl.innerHTML = "";
    const initials = getInitials(player.player_name, fallbackLetter);
    const proxyUrl = String(player.avatar_proxy_url || "").trim();
    if (proxyUrl && proxyUrl.startsWith("/api/tools/avatar-proxy?url=")) {
      const img = document.createElement("img");
      img.src = proxyUrl;
      img.alt = "Avatar " + String(player.player_name || "");
      img.onerror = function () {
        containerEl.textContent = initials;
      };
      containerEl.appendChild(img);
    } else {
      containerEl.textContent = initials;
    }
  }

  function renderFighterMeta(containerEl, player) {
    if (!containerEl) return;
    containerEl.innerHTML = "";
    const chips = [];
    if (player.rank) {
      chips.push({ icon: "fa-solid fa-trophy", text: "Rank: " + player.rank });
    }
    if (player.level !== null && player.level !== undefined) {
      chips.push({ icon: "fa-solid fa-star", text: "Cấp " + player.level });
    }
    if (player.post_count !== null && player.post_count !== undefined) {
      chips.push({ icon: "fa-solid fa-image", text: player.post_count + " khoảnh khắc" });
    }
    chips.push({
      icon: player.lookup_available === false
        ? "fa-solid fa-circle-info"
        : (player.is_online ? "fa-solid fa-circle-check" : "fa-solid fa-shield-halved"),
      text: player.lookup_available === false
        ? "Chưa lấy được chỉ số Hot"
        : (player.is_online ? "Đang Online" : (player.verified ? "Đã xác thực UID" : "UID hợp lệ")),
    });

    chips.forEach(function (c) {
      const span = document.createElement("span");
      span.className = "vt-pk-meta-chip";
      const ic = document.createElement("i");
      ic.className = c.icon;
      ic.setAttribute("aria-hidden", "true");
      const tx = document.createElement("span");
      tx.textContent = c.text;
      span.appendChild(ic);
      span.appendChild(tx);
      containerEl.appendChild(span);
    });
  }

  function renderPkResults(data) {
    lastPkData = data;
    const pA = data.player_a || {};
    const pB = data.player_b || {};
    const v = data.verdict || {};
    const unavailable = isVerdictUnavailable(data);
    const effectiveWinner = unavailable ? null : v.winner_side;

    const resultSection = document.getElementById("pkResultSection");
    if (resultSection) resultSection.hidden = false;

    const pillText = document.getElementById("pkVerdictPillText");
    const diffBadge = document.getElementById("pkDiffBadge");
    const headline = document.getElementById("pkVerdictHeadline");
    const subtext = document.getElementById("pkVerdictSubtext");

    if (pillText) {
      pillText.textContent = v.result_label || (unavailable ? "CHƯA THỂ ĐỌC ĐỘ HOT" : "KẾT QUẢ PK");
    }
    if (diffBadge) {
      if (unavailable) {
        diffBadge.textContent = "Chưa thể phân định thắng – bại";
      } else {
        diffBadge.textContent = effectiveWinner === "DRAW"
          ? "Chênh lệch: 0 Độ Hot"
          : "Cách biệt: +" + formatNumber(v.hot_diff) + " Độ Hot";
      }
    }
    if (headline) {
      headline.textContent = v.headline || (unavailable ? "Hiện chưa thể tra cứu Độ Hot từ máy chủ Liên Quân" : "");
    }
    if (subtext) {
      subtext.textContent = v.subtext || data.message || (unavailable ? "Hệ thống tạm thời chưa lấy được chỉ số Độ Hot nên chưa phân định bên thắng. Vui lòng thử lại sau ít phút." : "");
    }

    // Fighter A
    const cardA = document.getElementById("pkFighterCardA");
    const crownA = document.getElementById("pkCrownA");
    if (cardA) cardA.classList.toggle("is-winner", effectiveWinner === "A");
    if (crownA) crownA.hidden = effectiveWinner !== "A";
    setAvatarElement(document.getElementById("pkAvatarA"), pA, "A");
    const nameA = document.getElementById("pkNameA");
    const uidA = document.getElementById("pkUidTextA");
    const hotA = document.getElementById("pkHotA");
    if (nameA) nameA.textContent = pA.player_name || "Người chơi A";
    if (uidA) uidA.textContent = "UID: " + (pA.uid || "");
    if (hotA) hotA.textContent = formatPlayerHot(pA);
    renderFighterMeta(document.getElementById("pkMetaA"), pA);

    // Fighter B
    const cardB = document.getElementById("pkFighterCardB");
    const crownB = document.getElementById("pkCrownB");
    if (cardB) cardB.classList.toggle("is-winner", effectiveWinner === "B");
    if (crownB) crownB.hidden = effectiveWinner !== "B";
    setAvatarElement(document.getElementById("pkAvatarB"), pB, "B");
    const nameB = document.getElementById("pkNameB");
    const uidB = document.getElementById("pkUidTextB");
    const hotB = document.getElementById("pkHotB");
    if (nameB) nameB.textContent = pB.player_name || "Người chơi B";
    if (uidB) uidB.textContent = "UID: " + (pB.uid || "");
    if (hotB) hotB.textContent = formatPlayerHot(pB);
    renderFighterMeta(document.getElementById("pkMetaB"), pB);

    // Tug-of-war Power Bar
    const shareA = unavailable ? 50 : Number(v.share_a_pct != null ? v.share_a_pct : 50);
    const shareB = unavailable ? 50 : Number(v.share_b_pct != null ? v.share_b_pct : 50);
    const lblA = document.getElementById("pkShareLabelA");
    const lblB = document.getElementById("pkShareLabelB");
    const barA = document.getElementById("pkShareBarA");
    const barB = document.getElementById("pkShareBarB");
    if (lblA) lblA.textContent = unavailable ? (pA.player_name || "A") + ": " + formatPlayerHot(pA) : (pA.player_name || "A") + ": " + shareA + "%";
    if (lblB) lblB.textContent = unavailable ? (pB.player_name || "B") + ": " + formatPlayerHot(pB) : (pB.player_name || "B") + ": " + shareB + "%";
    if (barA) barA.style.width = shareA + "%";
    if (barB) barB.style.width = shareB + "%";

    // Overpower CTA Banner
    const rec = v.recommended_package || {};
    const recTitle = document.getElementById("pkRecTitle");
    const recDesc = document.getElementById("pkRecDesc");
    const ctaBtn = document.getElementById("pkOvertakeCta");
    if (recTitle) {
      recTitle.textContent = unavailable
        ? "Bơm Độ Hot Liên Quân trực tiếp theo UID (không cần chờ tra cứu)!"
        : (rec.label
          ? rec.label + " (ước tính " + (rec.estimated_price_formatted || "") + ") để vượt mặt ngay!"
          : "Bơm Lửa lật kèo vượt mặt đối thủ ngay lập tức!");
    }
    if (recDesc) {
      const targetUid = v.loser_uid || rec.target_uid || pA.uid || "";
      recDesc.textContent = "UID mục tiêu " + targetUid + " sẽ được điền tự động khi bạn bấm nút bên cạnh.";
    }
    if (ctaBtn) {
      const targetHref = String(v.cta_url || data.cta_url || "/?tab=lq");
      ctaBtn.setAttribute("href", targetHref.startsWith("/") && !targetHref.startsWith("//") && !targetHref.includes("\\") ? targetHref : "/?tab=lq");
    }

    renderPkCanvasCard(data, activeRatio);
  }

  // ==========================================================================
  // HD HTML5 CANVAS PK CARD RENDERER (1080x1350 & 1080x1920, ZERO TAINTED CANVAS)
  // ==========================================================================
  function loadProxiedAvatarImage(proxyUrl) {
    return new Promise(function (resolve) {
      const url = String(proxyUrl || "").trim();
      if (!url || !url.startsWith("/api/tools/avatar-proxy?url=")) {
        resolve(null);
        return;
      }
      const img = new Image();
      img.crossOrigin = "anonymous";
      let done = false;
      const timer = setTimeout(function () {
        if (!done) {
          done = true;
          resolve(null);
        }
      }, 3500);
      img.onload = function () {
        if (!done) {
          done = true;
          clearTimeout(timer);
          resolve(img);
        }
      };
      img.onerror = function () {
        if (!done) {
          done = true;
          clearTimeout(timer);
          resolve(null);
        }
      };
      img.src = url;
    });
  }

  function drawRoundedRect(ctx, x, y, w, h, r) {
    const radius = Math.min(r, w / 2, h / 2);
    ctx.beginPath();
    ctx.moveTo(x + radius, y);
    ctx.arcTo(x + w, y, x + w, y + h, radius);
    ctx.arcTo(x + w, y + h, x, y + h, radius);
    ctx.arcTo(x, y + h, x, y, radius);
    ctx.arcTo(x, y, x + w, y, radius);
    ctx.closePath();
  }

  function drawTruncatedText(ctx, text, x, y, maxWidth) {
    let str = String(text || "");
    if (ctx.measureText(str).width <= maxWidth) {
      ctx.fillText(str, x, y);
      return;
    }
    while (str.length > 1 && ctx.measureText(str + "...").width > maxWidth) {
      str = str.slice(0, -1);
    }
    ctx.fillText(str + "...", x, y);
  }

  function drawAvatarCircle(ctx, cx, cy, radius, img, initials, accentHex, isWinner) {
    ctx.save();
    // Outer ring
    ctx.beginPath();
    ctx.arc(cx, cy, radius + 10, 0, Math.PI * 2);
    ctx.fillStyle = isWinner ? "#facc15" : accentHex;
    ctx.fill();

    ctx.beginPath();
    ctx.arc(cx, cy, radius + 4, 0, Math.PI * 2);
    ctx.fillStyle = "#0b1120";
    ctx.fill();

    // Inner clipped avatar or monogram
    ctx.beginPath();
    ctx.arc(cx, cy, radius, 0, Math.PI * 2);
    ctx.clip();

    if (img) {
      const side = Math.min(img.width, img.height);
      const sx = (img.width - side) / 2;
      const sy = (img.height - side) / 2;
      ctx.drawImage(img, sx, sy, side, side, cx - radius, cy - radius, radius * 2, radius * 2);
    } else {
      const grad = ctx.createLinearGradient(cx - radius, cy - radius, cx + radius, cy + radius);
      grad.addColorStop(0, accentHex);
      grad.addColorStop(1, "#1e1b4b");
      ctx.fillStyle = grad;
      ctx.fillRect(cx - radius, cy - radius, radius * 2, radius * 2);

      ctx.fillStyle = "#ffffff";
      ctx.font = "800 " + Math.round(radius * 0.72) + "px 'Plus Jakarta Sans', sans-serif";
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      ctx.fillText(initials, cx, cy + 4);
    }
    ctx.restore();

    if (isWinner) {
      // Crisp vector Gold Crown above avatar
      ctx.save();
      const cw = 76;
      const ch = 42;
      const topY = cy - radius - 52;
      ctx.fillStyle = "#facc15";
      ctx.strokeStyle = "#854d0e";
      ctx.lineWidth = 3;
      ctx.beginPath();
      ctx.moveTo(cx - cw / 2, topY + ch);
      ctx.lineTo(cx - cw / 2 - 6, topY + 6);
      ctx.lineTo(cx - cw / 5, topY + 24);
      ctx.lineTo(cx, topY);
      ctx.lineTo(cx + cw / 5, topY + 24);
      ctx.lineTo(cx + cw / 2 + 6, topY + 6);
      ctx.lineTo(cx + cw / 2, topY + ch);
      ctx.closePath();
      ctx.fill();
      ctx.stroke();
      ctx.restore();
    }
  }

  async function renderPkCanvasCard(data, ratioKey) {
    const canvas = document.getElementById("pkShareCanvas");
    if (!canvas || !data) return;
    const version = ++renderSerial;
    canvasReady = false;
    const downloadBtn = document.getElementById("btnDownloadPkCard");
    if (downloadBtn) downloadBtn.disabled = true;
    const spec = RATIOS[ratioKey] || RATIOS.feed;
    const W = spec.width;
    const H = spec.height;
    const isStory = ratioKey === "story";

    canvas.width = W;
    canvas.height = H;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    const pA = data.player_a || {};
    const pB = data.player_b || {};
    const v = data.verdict || {};
    const unavailable = isVerdictUnavailable(data);
    const effectiveWinner = unavailable ? null : v.winner_side;

    const [imgA, imgB] = await Promise.all([
      loadProxiedAvatarImage(pA.avatar_proxy_url),
      loadProxiedAvatarImage(pB.avatar_proxy_url),
    ]);
    if (version !== renderSerial) return;

    // 1. Deep Esports Arena Background
    const bg = ctx.createLinearGradient(0, 0, W, H);
    bg.addColorStop(0, "#050816");
    bg.addColorStop(0.5, "#0f172a");
    bg.addColorStop(1, "#1e1b4b");
    ctx.fillStyle = bg;
    ctx.fillRect(0, 0, W, H);

    // Dual radial team auras
    const glowA = ctx.createRadialGradient(W * 0.22, H * 0.42, 20, W * 0.22, H * 0.42, 460);
    glowA.addColorStop(0, "rgba(37, 99, 235, 0.34)");
    glowA.addColorStop(1, "rgba(37, 99, 235, 0)");
    ctx.fillStyle = glowA;
    ctx.fillRect(0, 0, W, H);

    const glowB = ctx.createRadialGradient(W * 0.78, H * 0.48, 20, W * 0.78, H * 0.48, 460);
    glowB.addColorStop(0, "rgba(147, 51, 234, 0.34)");
    glowB.addColorStop(1, "rgba(147, 51, 234, 0)");
    ctx.fillStyle = glowB;
    ctx.fillRect(0, 0, W, H);

    // Subtle geometric grid lines
    ctx.strokeStyle = "rgba(148, 163, 184, 0.08)";
    ctx.lineWidth = 1;
    for (let gx = 60; gx < W; gx += 90) {
      ctx.beginPath();
      ctx.moveTo(gx, 0);
      ctx.lineTo(gx, H);
      ctx.stroke();
    }
    for (let gy = 60; gy < H; gy += 90) {
      ctx.beginPath();
      ctx.moveTo(0, gy);
      ctx.lineTo(W, gy);
      ctx.stroke();
    }

    // 2. Top Brand Pill
    const topY = isStory ? 110 : 66;
    drawRoundedRect(ctx, W / 2 - 270, topY, 540, 58, 29);
    ctx.fillStyle = "rgba(30, 41, 59, 0.92)";
    ctx.fill();
    ctx.strokeStyle = "rgba(147, 197, 253, 0.45)";
    ctx.lineWidth = 2;
    ctx.stroke();

    ctx.fillStyle = "#93c5fd";
    ctx.font = "800 24px 'Plus Jakarta Sans', sans-serif";
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.fillText("DTHUB • PK ĐỘ HOT LIÊN QUÂN", W / 2, topY + 29);

    // 3. Main Title & Verdict Ribbon
    const titleY = isStory ? 235 : 178;
    ctx.fillStyle = "#ffffff";
    ctx.font = "800 54px 'Plus Jakarta Sans', sans-serif";
    ctx.fillText("ĐẤU TRƯỜNG 1v1", W / 2, titleY);

    const pillY = titleY + 52;
    drawRoundedRect(ctx, W / 2 - 290, pillY, 580, 64, 32);
    ctx.fillStyle = (unavailable || effectiveWinner === "DRAW") ? "#38bdf8" : "#facc15";
    ctx.fill();
    ctx.fillStyle = "#0f172a";
    ctx.font = "900 28px 'Plus Jakarta Sans', sans-serif";
    drawTruncatedText(ctx, v.result_label || (unavailable ? "CHƯA THỂ ĐỌC ĐỘ HOT" : "KẾT QUẢ PK"), W / 2, pillY + 33, 530);

    // 4. Two Fighter Cards
    const cardTop = isStory ? 440 : 340;
    const cardW = 446;
    const cardH = isStory ? 700 : 560;
    const cardAX = 68;
    const cardBX = W - 68 - cardW;

    function drawFighterPanel(x, y, player, img, fallbackInit, accent, sideTitle, isWin) {
      drawRoundedRect(ctx, x, y, cardW, cardH, 34);
      ctx.fillStyle = "rgba(15, 23, 42, 0.88)";
      ctx.fill();
      ctx.strokeStyle = isWin ? "#facc15" : accent;
      ctx.lineWidth = isWin ? 5 : 3;
      ctx.stroke();

      // Side badge
      ctx.fillStyle = isWin ? "#fde047" : "#cbd5e1";
      ctx.font = "800 22px 'Be Vietnam Pro', sans-serif";
      ctx.textAlign = "center";
      ctx.fillText(isWin ? "★ CHIẾN THẮNG ★" : sideTitle, x + cardW / 2, y + 48);

      // Avatar
      const avRadius = isStory ? 104 : 88;
      const avY = y + (isStory ? 205 : 175);
      drawAvatarCircle(ctx, x + cardW / 2, avY, avRadius, img, getInitials(player.player_name, fallbackInit), accent, isWin);

      // Player Name
      ctx.fillStyle = "#ffffff";
      ctx.font = "800 34px 'Plus Jakarta Sans', sans-serif";
      drawTruncatedText(ctx, player.player_name || sideTitle, x + cardW / 2, avY + avRadius + 64, cardW - 44);

      // UID
      ctx.fillStyle = "#94a3b8";
      ctx.font = "600 24px 'JetBrains Mono', monospace";
      ctx.fillText("UID: " + (player.uid || ""), x + cardW / 2, avY + avRadius + 108);

      // Hot Box
      const boxY = y + cardH - (isStory ? 185 : 150);
      drawRoundedRect(ctx, x + 28, boxY, cardW - 56, 118, 22);
      ctx.fillStyle = "rgba(30, 41, 59, 0.95)";
      ctx.fill();
      ctx.strokeStyle = "rgba(148, 163, 184, 0.28)";
      ctx.lineWidth = 2;
      ctx.stroke();

      ctx.fillStyle = "#94a3b8";
      ctx.font = "700 21px 'Be Vietnam Pro', sans-serif";
      ctx.fillText("ĐỘ HOT HIỆN TẠI", x + cardW / 2, boxY + 34);

      ctx.fillStyle = isWin ? "#fde047" : "#ffffff";
      ctx.font = "900 44px 'JetBrains Mono', monospace";
      ctx.fillText(formatPlayerHot(player), x + cardW / 2, boxY + 82);
    }

    drawFighterPanel(cardAX, cardTop, pA, imgA, "A", "#3b82f6", "NGƯỜI CHƠI A", effectiveWinner === "A");
    drawFighterPanel(cardBX, cardTop, pB, imgB, "B", "#a855f7", "NGƯỜI CHƠI B", effectiveWinner === "B");

    // Central VS Emblem
    const vsY = cardTop + cardH / 2 - 20;
    ctx.save();
    ctx.beginPath();
    ctx.arc(W / 2, vsY, 56, 0, Math.PI * 2);
    const vsGrad = ctx.createLinearGradient(W / 2 - 56, vsY - 56, W / 2 + 56, vsY + 56);
    vsGrad.addColorStop(0, "#2563eb");
    vsGrad.addColorStop(1, "#9333ea");
    ctx.fillStyle = vsGrad;
    ctx.fill();
    ctx.strokeStyle = "#ffffff";
    ctx.lineWidth = 5;
    ctx.stroke();
    ctx.fillStyle = "#ffffff";
    ctx.font = "900 40px 'Plus Jakarta Sans', sans-serif";
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.fillText("VS", W / 2, vsY + 2);
    ctx.restore();

    // 5. Tug-of-War Power Bar
    const barY = cardTop + cardH + (isStory ? 95 : 58);
    const barX = 68;
    const barW = W - 136;
    const shareA = unavailable ? 50 : Math.max(4, Math.min(96, Number(v.share_a_pct != null ? v.share_a_pct : 50)));

    ctx.fillStyle = "#e2e8f0";
    ctx.font = "800 26px 'Be Vietnam Pro', sans-serif";
    ctx.textAlign = "left";
    ctx.fillText(
      unavailable ? (pA.player_name || "A") + " (" + formatPlayerHot(pA) + ")" : (pA.player_name || "A") + " (" + v.share_a_pct + "%)",
      barX,
      barY - 22
    );
    ctx.textAlign = "right";
    ctx.fillText(
      unavailable ? (pB.player_name || "B") + " (" + formatPlayerHot(pB) + ")" : (pB.player_name || "B") + " (" + v.share_b_pct + "%)",
      barX + barW,
      barY - 22
    );

    drawRoundedRect(ctx, barX, barY, barW, 34, 17);
    ctx.save();
    ctx.clip();
    const splitW = Math.round((barW * shareA) / 100);
    ctx.fillStyle = "#2563eb";
    ctx.fillRect(barX, barY, splitW, 34);
    ctx.fillStyle = "#9333ea";
    ctx.fillRect(barX + splitW, barY, barW - splitW, 34);
    ctx.restore();

    // 6. Hot Difference & CTA Summary Box
    const diffY = barY + (isStory ? 115 : 74);
    drawRoundedRect(ctx, 68, diffY, W - 136, isStory ? 230 : 178, 28);
    const ctaGrad = ctx.createLinearGradient(68, diffY, W - 68, diffY + 180);
    ctaGrad.addColorStop(0, "rgba(30, 58, 138, 0.92)");
    ctaGrad.addColorStop(1, "rgba(154, 52, 18, 0.92)");
    ctx.fillStyle = ctaGrad;
    ctx.fill();
    ctx.strokeStyle = "rgba(251, 146, 60, 0.55)";
    ctx.lineWidth = 3;
    ctx.stroke();

    ctx.textAlign = "center";
    ctx.fillStyle = "#fde047";
    ctx.font = "900 36px 'Plus Jakarta Sans', sans-serif";
    const diffTitle = unavailable
      ? "CHƯA THỂ TRA CỨU ĐẦY ĐỦ ĐỘ HOT"
      : (effectiveWinner === "DRAW"
        ? "HÒA NHAU • CHÊNH LỆCH 0 ĐỘ HOT"
        : "CHÊNH LỆCH: " + formatNumber(v.hot_diff) + " ĐỘ HOT");
    ctx.fillText(diffTitle, W / 2, diffY + (isStory ? 74 : 58));

    ctx.fillStyle = "#ffffff";
    ctx.font = "700 28px 'Be Vietnam Pro', sans-serif";
    const rec = v.recommended_package || {};
    const recLine = unavailable
      ? "Không gán 0 điểm hay tuyên bố thắng — vui lòng thử lại sau!"
      : (rec.quantity
        ? "Bơm ngay +" + formatNumber(rec.quantity) + " Hot Lửa tại DTHub để lật kèo!"
        : "Bơm Lửa Vượt Mặt Đối Thủ Ngay tại DTHub!");
    drawTruncatedText(ctx, recLine, W / 2, diffY + (isStory ? 148 : 118), W - 200);

    // 7. Footer Watermark
    ctx.fillStyle = "#94a3b8";
    ctx.font = "700 24px 'Be Vietnam Pro', sans-serif";
    ctx.fillText("dth206.vercel.app/pk-do-hot-lien-quan • Hệ thống Dịch Vụ Liên Quân Uy Tín", W / 2, H - (isStory ? 90 : 54));
    canvasReady = true;
    if (downloadBtn) downloadBtn.disabled = false;
  }

  function downloadCanvasPng() {
    const canvas = document.getElementById("pkShareCanvas");
    if (!canvas || !lastPkData || !canvasReady) {
      showToast("Hãy thực hiện PK 2 UID trước khi tải ảnh!");
      return;
    }
    try {
      const dataUrl = canvas.toDataURL("image/png");
      const link = document.createElement("a");
      const uidA = (lastPkData.player_a && lastPkData.player_a.uid) || "A";
      const uidB = (lastPkData.player_b && lastPkData.player_b.uid) || "B";
      const ratioLabel = (RATIOS[activeRatio] || RATIOS.feed).label;
      link.download = "dth-pk-lien-quan-" + uidA + "-vs-" + uidB + "-" + ratioLabel + ".png";
      link.href = dataUrl;
      document.body.appendChild(link);
      link.click();
      document.body.removeChild(link);
      showToast("Đã tải ảnh Thẻ PK " + ratioLabel + " thành công!");
    } catch (_) {
      showToast("Không thể xuất ảnh trên trình duyệt này, vui lòng thử lại!");
    }
  }

  // ==========================================================================
  // FORM SUBMISSION & EVENT WIRING
  // ==========================================================================
  async function runPkCompare(e) {
    if (e) e.preventDefault();
    const inputA = document.getElementById("pkUidA");
    const inputB = document.getElementById("pkUidB");
    const submitBtn = document.getElementById("btnStartPk");
    if (!inputA || !inputB || submitBtn?.disabled) return;
    invalidatePkResult();
    const requestVersion = lookupSerial;

    const uidA = inputA.value.replace(/\s+/g, "");
    const uidB = inputB.value.replace(/\s+/g, "");
    inputA.value = uidA;
    inputB.value = uidB;

    if (!UID_RE.test(uidA)) {
      setError("UID Người chơi A phải gồm từ 9 đến 20 chữ số.");
      inputA.focus();
      return;
    }
    if (!UID_RE.test(uidB)) {
      setError("UID Người chơi B phải gồm từ 9 đến 20 chữ số.");
      inputB.focus();
      return;
    }
    if (uidA === uidB) {
      setError("Hai UID đang trùng nhau — hãy nhập 2 UID khác nhau để so kè!");
      inputB.focus();
      return;
    }

    setError("");
    if (submitBtn) submitBtn.disabled = true;

    try {
      const res = await fetch("/api/tools/lq-pk-compare", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ uid_a: uidA, uid_b: uidB, mode: activeMode }),
      });
      const data = await res.json().catch(function () { return {}; });
      if (requestVersion !== lookupSerial) return;
      if (!res.ok || !data.ok) {
        setError(data.error || data.msg || "Không thể so kè 2 UID lúc này, vui lòng thử lại.");
        return;
      }
      renderPkResults(data);
      const resultEl = document.getElementById("pkResultSection");
      if (resultEl && typeof resultEl.scrollIntoView === "function") {
        resultEl.scrollIntoView({ behavior: "smooth", block: "start" });
      }
      if (isVerdictUnavailable(data)) {
        showToast("Chưa thể lấy đủ chỉ số Độ Hot lúc này — vui lòng thử lại sau ít phút.");
      } else {
        showToast("Đã hoàn tất phân tích PK Độ Hot!");
      }
    } catch (_) {
      if (requestVersion === lookupSerial) setError("Lỗi kết nối máy chủ, vui lòng thử lại sau.");
    } finally {
      if (submitBtn && requestVersion === lookupSerial) submitBtn.disabled = false;
    }
  }

  function init() {
    const form = document.getElementById("pkCompareForm");
    if (form) form.addEventListener("submit", runPkCompare);
    ["pkUidA", "pkUidB"].forEach(id => document.getElementById(id)?.addEventListener("input", invalidatePkResult));

    document.querySelectorAll("[data-pk-mode]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        const nextMode = btn.getAttribute("data-pk-mode") || "fire";
        if (nextMode !== activeMode) invalidatePkResult();
        activeMode = nextMode;
        document.querySelectorAll("[data-pk-mode]").forEach(function (b) {
          b.classList.toggle("is-active", b === btn);
        });
      });
    });

    const btnSwap = document.getElementById("btnSwapUids");
    if (btnSwap) {
      btnSwap.addEventListener("click", function () {
        const a = document.getElementById("pkUidA");
        const b = document.getElementById("pkUidB");
        if (!a || !b) return;
        const tmp = a.value;
        a.value = b.value;
        b.value = tmp;
        invalidatePkResult();
      });
    }

    document.querySelectorAll("[data-pk-ratio]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        const r = btn.getAttribute("data-pk-ratio");
        if (!RATIOS[r]) return;
        activeRatio = r;
        document.querySelectorAll("[data-pk-ratio]").forEach(function (b) {
          b.classList.toggle("is-active", b === btn);
        });
        if (lastPkData) {
          renderPkCanvasCard(lastPkData, activeRatio);
        }
      });
    });

    const btnDl = document.getElementById("btnDownloadPkCard");
    if (btnDl) btnDl.addEventListener("click", downloadCanvasPng);

    const btnShare = document.getElementById("btnCopyPkShareLink");
    if (btnShare) {
      btnShare.addEventListener("click", function () {
        if (!lastPkData) return;
        const uA = encodeURIComponent((lastPkData.player_a && lastPkData.player_a.uid) || "");
        const uB = encodeURIComponent((lastPkData.player_b && lastPkData.player_b.uid) || "");
        const shareUrl = window.location.origin + "/pk-do-hot-lien-quan?uid_a=" + uA + "&uid_b=" + uB;
        if (navigator.clipboard && navigator.clipboard.writeText) {
          navigator.clipboard.writeText(shareUrl).then(
            function () { showToast("Đã sao chép link kèo PK để gửi cho đối thủ!"); },
            function () { showToast(shareUrl); }
          );
        } else {
          showToast(shareUrl);
        }
      });
    }

    // Auto-run if valid uid_a and uid_b were prefilled via share URL
    const aEl = document.getElementById("pkUidA");
    const bEl = document.getElementById("pkUidB");
    if (aEl && bEl && UID_RE.test(aEl.value.trim()) && UID_RE.test(bEl.value.trim()) && aEl.value.trim() !== bEl.value.trim()) {
      runPkCompare(null);
    }
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
