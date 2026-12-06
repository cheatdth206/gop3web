/* ==========================================================================
   DTHub — Studio Share Card Renderer V2 (Pure HTML5 Canvas 2D Engine)
   Aesthetic: "Kính Tối Cực Quang Esports" + 4 Exclusive Skins x 2 Ratios x 2 Modes
   Exports: window.DthShareCardRenderer = { render, SKINS, BRAND_LABEL, autoFitText, resolveSkinKey }
   Zero Network Calls | Zero Tainted Canvas | 1080x1920 (9:16) & 1080x1080 (1:1)
   ========================================================================== */
(function (global) {
  "use strict";

  const BRAND_LABEL = {
    hotlike: "DTHub VIP • LIÊN QUÂN ARENA",
    locket: "DTHub VIP • LOCKET GOLD",
    siteHost: "dth206.vercel.app",
    siteUrl: "https://dth206.vercel.app",
    qrHeadline: "QUÉT QR TẠO THẺ MIỄN PHÍ",
    footerSub: "Tăng Hot Liên Quân • Locket Gold VIP • MXH 24/7",
  };

  const FONT_SANS = '"Inter", "Plus Jakarta Sans", "Be Vietnam Pro", -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif';
  const FONT_MONO = '"JetBrains Mono", ui-monospace, SFMono-Regular, Menlo, monospace';

  const SKINS = {
    arena_cyber: {
      key: "arena_cyber",
      name: "Arena Cyber",
      isDark: true,
      bgStops: ["#040611", "#090F24", "#150E36", "#050916"],
      orbs: [
        { x: 0.14, y: 0.12, r: 0.60, color: "rgba(34, 211, 238, 0.28)" },
        { x: 0.88, y: 0.22, r: 0.54, color: "rgba(168, 85, 247, 0.30)" },
        { x: 0.50, y: 0.88, r: 0.62, color: "rgba(236, 72, 153, 0.20)" },
        { x: 0.24, y: 0.64, r: 0.44, color: "rgba(59, 130, 246, 0.20)" },
      ],
      prismRibbon: ["rgba(34, 211, 238, 0)", "rgba(34, 211, 238, 0.20)", "rgba(139, 92, 246, 0.26)", "rgba(236, 72, 153, 0.20)", "rgba(251, 191, 36, 0.16)", "rgba(251, 191, 36, 0)"],
      embers: [
        { x: 0.11, y: 0.19, r: 5, color: "#FDE047" },
        { x: 0.89, y: 0.14, r: 7, color: "#38BDF8" },
        { x: 0.18, y: 0.44, r: 4, color: "#F59E0B" },
        { x: 0.84, y: 0.48, r: 6, color: "#E879F9" },
        { x: 0.14, y: 0.72, r: 6, color: "#FBBF24" },
        { x: 0.90, y: 0.79, r: 5, color: "#22D3EE" },
        { x: 0.72, y: 0.10, r: 4, color: "#FDE68A" },
        { x: 0.31, y: 0.86, r: 5, color: "#F472B6" },
        { x: 0.64, y: 0.32, r: 3.5, color: "#FACC15" },
        { x: 0.38, y: 0.24, r: 4, color: "#67E8F9" },
      ],
      foilRim: ["#22D3EE", "#60A5FA", "#A855F7", "#F472B6", "#FACC15", "#22D3EE"],
      cardFillTop: "rgba(11, 18, 40, 0.90)",
      cardFillBottom: "rgba(15, 16, 42, 0.94)",
      cardSubFill: "rgba(6, 11, 26, 0.72)",
      cardSubFillAlt: "rgba(18, 28, 58, 0.74)",
      cardInnerBorder: "rgba(148, 163, 184, 0.22)",
      gridLine: "rgba(56, 189, 248, 0.055)",
      specularTop: "rgba(186, 230, 253, 0.78)",
      flareColor: "#E0F2FE",
      textPrimary: "#F8FAFC",
      textSecondary: "#CBD5E1",
      textMuted: "#94A3B8",
      accent: "#38BDF8",
      accentSoft: "rgba(14, 165, 233, 0.18)",
      accentBorder: "rgba(56, 189, 248, 0.48)",
      scoreGrad: ["#67E8F9", "#FDE047", "#F472B6"],
      scoreGlow: "rgba(56, 189, 248, 0.36)",
      goldGrad: ["#FEF08A", "#F59E0B", "#B45309"],
      goldBadgeBg: ["#78350F", "#451A03"],
      goldText: "#FEF3C7",
      goldBorder: "#FBBF24",
      haloColors: ["rgba(34, 211, 238, 0.36)", "rgba(168, 85, 247, 0.28)"],
      crestGrad: ["#0284C7", "#7C3AED", "#DB2777"],
      qrDark: "#0B1120",
    },

    holo_pearl: {
      key: "holo_pearl",
      name: "Holographic Pearl",
      isDark: false,
      bgStops: ["#EEF4FF", "#E9EDFF", "#FCE7F3", "#E6FAFF"],
      orbs: [
        { x: 0.15, y: 0.12, r: 0.58, color: "rgba(56, 189, 248, 0.32)" },
        { x: 0.86, y: 0.22, r: 0.54, color: "rgba(167, 139, 250, 0.30)" },
        { x: 0.52, y: 0.88, r: 0.60, color: "rgba(244, 114, 182, 0.24)" },
      ],
      prismRibbon: ["rgba(56, 189, 248, 0)", "rgba(56, 189, 248, 0.18)", "rgba(167, 139, 250, 0.20)", "rgba(244, 114, 182, 0.16)", "rgba(251, 191, 36, 0.14)", "rgba(251, 191, 36, 0)"],
      embers: [
        { x: 0.12, y: 0.16, r: 6, color: "#FFFFFF" },
        { x: 0.88, y: 0.20, r: 8, color: "#BAE6FD" },
        { x: 0.16, y: 0.78, r: 7, color: "#DDD6FE" },
        { x: 0.86, y: 0.74, r: 6, color: "#FBCFE8" },
      ],
      foilRim: ["#38BDF8", "#818CF8", "#E879F9", "#F59E0B", "#34D399", "#38BDF8"],
      cardFillTop: "rgba(255, 255, 255, 0.94)",
      cardFillBottom: "rgba(248, 250, 255, 0.96)",
      cardSubFill: "rgba(239, 244, 255, 0.92)",
      cardSubFillAlt: "rgba(245, 247, 255, 0.95)",
      cardInnerBorder: "rgba(30, 41, 59, 0.11)",
      gridLine: "rgba(37, 99, 235, 0.04)",
      specularTop: "rgba(255, 255, 255, 0.98)",
      flareColor: "#FFFFFF",
      textPrimary: "#0B1224",
      textSecondary: "#334155",
      textMuted: "#475569",
      accent: "#1D4ED8",
      accentSoft: "rgba(37, 99, 235, 0.11)",
      accentBorder: "rgba(37, 99, 235, 0.34)",
      scoreGrad: ["#1D4ED8", "#6D28D9", "#BE185D"],
      scoreGlow: "rgba(99, 102, 241, 0.22)",
      goldGrad: ["#FDE68A", "#F59E0B", "#B45309"],
      goldBadgeBg: ["#FEF3C7", "#FDE68A"],
      goldText: "#92400E",
      goldBorder: "#D97706",
      haloColors: ["rgba(56, 189, 248, 0.34)", "rgba(167, 139, 250, 0.26)"],
      crestGrad: ["#1D4ED8", "#7C3AED", "#DB2777"],
      qrDark: "#0B1224",
    },

    titanium_gold: {
      key: "titanium_gold",
      name: "Titanium Gold",
      isDark: true,
      bgStops: ["#05060A", "#10131C", "#1E160A", "#080A0F"],
      orbs: [
        { x: 0.18, y: 0.14, r: 0.56, color: "rgba(251, 191, 36, 0.26)" },
        { x: 0.84, y: 0.28, r: 0.50, color: "rgba(217, 119, 6, 0.22)" },
        { x: 0.48, y: 0.86, r: 0.58, color: "rgba(245, 158, 11, 0.18)" },
      ],
      prismRibbon: ["rgba(251, 191, 36, 0)", "rgba(253, 224, 71, 0.16)", "rgba(245, 158, 11, 0.22)", "rgba(180, 83, 9, 0.16)", "rgba(251, 191, 36, 0)"],
      embers: [
        { x: 0.13, y: 0.18, r: 5, color: "#FEF08A" },
        { x: 0.87, y: 0.16, r: 6, color: "#F59E0B" },
        { x: 0.20, y: 0.54, r: 4, color: "#FDE047" },
        { x: 0.82, y: 0.62, r: 5, color: "#FBBF24" },
        { x: 0.16, y: 0.84, r: 6, color: "#D97706" },
        { x: 0.88, y: 0.82, r: 4, color: "#FEF3C7" },
      ],
      foilRim: ["#FEF08A", "#F59E0B", "#B45309", "#FDE047", "#D97706", "#FEF08A"],
      cardFillTop: "rgba(16, 18, 26, 0.93)",
      cardFillBottom: "rgba(22, 19, 14, 0.96)",
      cardSubFill: "rgba(10, 11, 16, 0.78)",
      cardSubFillAlt: "rgba(30, 26, 18, 0.78)",
      cardInnerBorder: "rgba(251, 191, 36, 0.24)",
      gridLine: "rgba(251, 191, 36, 0.045)",
      specularTop: "rgba(254, 240, 138, 0.78)",
      flareColor: "#FEF9C3",
      textPrimary: "#FAFAF9",
      textSecondary: "#E7E5E4",
      textMuted: "#A8A29E",
      accent: "#FBBF24",
      accentSoft: "rgba(245, 158, 11, 0.18)",
      accentBorder: "rgba(251, 191, 36, 0.48)",
      scoreGrad: ["#FEF9C3", "#FBBF24", "#EA580C"],
      scoreGlow: "rgba(245, 158, 11, 0.36)",
      goldGrad: ["#FEF9C3", "#FBBF24", "#B45309"],
      goldBadgeBg: ["#78350F", "#3B1806"],
      goldText: "#FEF3C7",
      goldBorder: "#FACC15",
      haloColors: ["rgba(251, 191, 36, 0.38)", "rgba(234, 88, 12, 0.22)"],
      crestGrad: ["#F59E0B", "#D97706", "#92400E"],
      qrDark: "#111318",
    },

    sakura_locket: {
      key: "sakura_locket",
      name: "Sakura Locket",
      isDark: false,
      bgStops: ["#FFF1F6", "#FCE7F3", "#F3E8FF", "#FFE4E6"],
      orbs: [
        { x: 0.16, y: 0.14, r: 0.58, color: "rgba(244, 114, 182, 0.34)" },
        { x: 0.86, y: 0.24, r: 0.54, color: "rgba(192, 132, 252, 0.30)" },
        { x: 0.50, y: 0.88, r: 0.58, color: "rgba(251, 146, 60, 0.22)" },
      ],
      prismRibbon: ["rgba(244, 114, 182, 0)", "rgba(244, 114, 182, 0.20)", "rgba(192, 132, 252, 0.22)", "rgba(251, 146, 60, 0.16)", "rgba(244, 114, 182, 0)"],
      embers: [
        { x: 0.12, y: 0.18, r: 9, color: "rgba(255, 255, 255, 0.85)" },
        { x: 0.88, y: 0.16, r: 11, color: "rgba(251, 207, 232, 0.85)" },
        { x: 0.16, y: 0.62, r: 8, color: "rgba(233, 213, 255, 0.85)" },
        { x: 0.85, y: 0.72, r: 10, color: "rgba(254, 215, 170, 0.75)" },
        { x: 0.28, y: 0.86, r: 7, color: "rgba(255, 255, 255, 0.85)" },
      ],
      foilRim: ["#FB7185", "#F472B6", "#C084FC", "#FBBF24", "#FB7185"],
      cardFillTop: "rgba(255, 255, 255, 0.93)",
      cardFillBottom: "rgba(255, 245, 250, 0.96)",
      cardSubFill: "rgba(253, 242, 248, 0.92)",
      cardSubFillAlt: "rgba(250, 245, 255, 0.94)",
      cardInnerBorder: "rgba(190, 24, 93, 0.15)",
      gridLine: "rgba(219, 39, 119, 0.04)",
      specularTop: "rgba(255, 255, 255, 0.98)",
      flareColor: "#FFF1F2",
      textPrimary: "#2D0F24",
      textSecondary: "#6B214A",
      textMuted: "#833963",
      accent: "#BE185D",
      accentSoft: "rgba(219, 39, 119, 0.12)",
      accentBorder: "rgba(219, 39, 119, 0.34)",
      scoreGrad: ["#BE185D", "#9333EA", "#EA580C"],
      scoreGlow: "rgba(219, 39, 119, 0.22)",
      goldGrad: ["#FDE68A", "#F59E0B", "#B45309"],
      goldBadgeBg: ["#FEF3C7", "#FDE68A"],
      goldText: "#92400E",
      goldBorder: "#D97706",
      haloColors: ["rgba(244, 114, 182, 0.36)", "rgba(192, 132, 252, 0.28)"],
      crestGrad: ["#EC4899", "#A855F7", "#F97316"],
      qrDark: "#2D0F24",
    },
  };

  const SKIN_ALIASES = {
    cyber: "arena_cyber",
    arena_cyber: "arena_cyber",
    pearl: "holo_pearl",
    holo_pearl: "holo_pearl",
    titanium: "titanium_gold",
    titanium_gold: "titanium_gold",
    sakura: "sakura_locket",
    sakura_locket: "sakura_locket",
  };

  let gCachedQrUrl = "";
  let gCachedQrMatrix = null;
  let gFontsReadyBound = false;
  let gLastRenderArgs = null;

  function resolveSkinKey(rawSkin) {
    const k = String(rawSkin || "holo_pearl").trim().toLowerCase();
    return SKIN_ALIASES[k] || "holo_pearl";
  }

  function getHotlikeRankTier(hotScore) {
    const n = Math.max(0, Number(hotScore) || 0);
    if (n >= 1000000) return { title: "Huyền Thoại Triệu Tim", tag: "LEGEND TIER" };
    if (n >= 200000) return { title: "Chiến Thần Sảnh Chờ", tag: "MYTHIC TIER" };
    if (n >= 50000) return { title: "Ngôi Sao Sảnh Chờ", tag: "STAR TIER" };
    return { title: "Tân Binh Nổi Bật", tag: "RISING TIER" };
  }

  function formatNumberVi(n) {
    const val = Math.max(0, Math.floor(Number(n) || 0));
    try {
      return val.toLocaleString("vi-VN");
    } catch (_) {
      return String(val);
    }
  }

  // ==========================================================================
  // TYPOGRAPHY AUTO-FIT HELPER (ZERO CLIPPING / ZERO OVERFLOW)
  // ==========================================================================
  function autoFitText(ctx, text, maxWidth, maxPx, minPx, weight, family) {
    const raw = String(text ?? "");
    const w = weight || "800";
    const fam = family || FONT_SANS;
    const upper = Math.max(12, Math.round(Number(maxPx) || 48));
    const lower = Math.max(10, Math.min(upper, Math.round(Number(minPx) || 18)));
    const limitW = Math.max(40, Number(maxWidth) || 600);

    let size = upper;
    ctx.font = `${w} ${size}px ${fam}`;
    while (size > lower && ctx.measureText(raw).width > limitW) {
      size -= 2;
      ctx.font = `${w} ${size}px ${fam}`;
    }

    let finalStr = raw;
    if (ctx.measureText(finalStr).width > limitW) {
      while (finalStr.length > 2 && ctx.measureText(finalStr + "…").width > limitW) {
        finalStr = finalStr.slice(0, -1);
      }
      finalStr += "…";
    }
    return {
      text: finalStr,
      fontSize: size,
      width: ctx.measureText(finalStr).width,
      font: `${w} ${size}px ${fam}`,
    };
  }

  function drawAutoFitText(ctx, text, x, y, maxWidth, maxPx, minPx, weight, family) {
    const fit = autoFitText(ctx, text, maxWidth, maxPx, minPx, weight, family);
    ctx.font = fit.font;
    ctx.fillText(fit.text, x, y);
    return fit;
  }

  // ==========================================================================
  // PURE VECTOR QR MATRIX V2-L (ZERO NETWORK, ZERO TAINTED CANVAS)
  // ==========================================================================
  function buildQrV2LMatrix(text) {
    const SIZE = 25;
    const DATA_CW = 34;
    const EC_CW = 10;
    const bytes = [];
    const str = String(text || BRAND_LABEL.siteUrl);
    for (let i = 0; i < str.length; i++) {
      const c = str.charCodeAt(i);
      if (c < 128) bytes.push(c);
      else if (c < 2048) bytes.push(0xc0 | (c >> 6), 0x80 | (c & 63));
      else bytes.push(0xe0 | (c >> 12), 0x80 | ((c >> 6) & 63), 0x80 | (c & 63));
    }
    const bits = [];
    const pushBits = (val, len) => {
      for (let i = len - 1; i >= 0; i--) bits.push((val >> i) & 1);
    };
    pushBits(0b0100, 4);
    pushBits(Math.min(bytes.length, 32), 8);
    for (let i = 0; i < Math.min(bytes.length, 32); i++) pushBits(bytes[i], 8);
    for (let i = 0; i < 4 && bits.length < DATA_CW * 8; i++) bits.push(0);
    while (bits.length % 8 !== 0) bits.push(0);
    const data = [];
    for (let i = 0; i < bits.length; i += 8) {
      let v = 0;
      for (let j = 0; j < 8; j++) v = (v << 1) | bits[i + j];
      data.push(v);
    }
    const pad = [0xec, 0x11];
    let pi = 0;
    while (data.length < DATA_CW) data.push(pad[pi++ & 1]);

    const exp = new Uint8Array(512);
    const log = new Uint8Array(256);
    let x = 1;
    for (let i = 0; i < 255; i++) {
      exp[i] = x;
      log[x] = i;
      x <<= 1;
      if (x & 0x100) x ^= 0x11d;
    }
    for (let i = 255; i < 512; i++) exp[i] = exp[i - 255];
    const gfMul = (a, b) => (a && b ? exp[log[a] + log[b]] : 0);

    let gen = [1];
    for (let i = 0; i < EC_CW; i++) {
      const next = new Array(gen.length + 1).fill(0);
      for (let j = 0; j < gen.length; j++) {
        next[j] ^= gen[j];
        next[j + 1] ^= gfMul(gen[j], exp[i]);
      }
      gen = next;
    }
    const msg = data.concat(new Array(EC_CW).fill(0));
    for (let i = 0; i < DATA_CW; i++) {
      const coef = msg[i];
      if (coef !== 0) {
        for (let j = 0; j < gen.length; j++) msg[i + j] ^= gfMul(gen[j], coef);
      }
    }
    const codewords = data.concat(msg.slice(DATA_CW));

    const grid = Array.from({ length: SIZE }, () => new Array(SIZE).fill(-1));
    const isFunc = Array.from({ length: SIZE }, () => new Array(SIZE).fill(0));
    const setFunc = (r, c, v) => {
      if (r >= 0 && r < SIZE && c >= 0 && c < SIZE) {
        grid[r][c] = v ? 1 : 0;
        isFunc[r][c] = 1;
      }
    };
    const drawFinder = (tr, tc) => {
      for (let dr = -1; dr <= 7; dr++) {
        for (let dc = -1; dc <= 7; dc++) {
          const inOuter = dr >= 0 && dr <= 6 && dc >= 0 && dc <= 6;
          const dark = inOuter && (
            dr === 0 || dr === 6 || dc === 0 || dc === 6 ||
            (dr >= 2 && dr <= 4 && dc >= 2 && dc <= 4)
          );
          setFunc(tr + dr, tc + dc, dark ? 1 : 0);
        }
      }
    };
    drawFinder(0, 0);
    drawFinder(0, SIZE - 7);
    drawFinder(SIZE - 7, 0);
    for (let dr = -2; dr <= 2; dr++) {
      for (let dc = -2; dc <= 2; dc++) {
        setFunc(18 + dr, 18 + dc, Math.max(Math.abs(dr), Math.abs(dc)) !== 1 ? 1 : 0);
      }
    }
    for (let i = 8; i < SIZE - 8; i++) {
      setFunc(6, i, i % 2 === 0 ? 1 : 0);
      setFunc(i, 6, i % 2 === 0 ? 1 : 0);
    }
    setFunc(SIZE - 8, 8, 1);

    const fmtCoords1 = [[8, 0], [8, 1], [8, 2], [8, 3], [8, 4], [8, 5], [8, 7], [8, 8], [7, 8], [5, 8], [4, 8], [3, 8], [2, 8], [1, 8], [0, 8]];
    const fmtCoords2 = [[SIZE - 1, 8], [SIZE - 2, 8], [SIZE - 3, 8], [SIZE - 4, 8], [SIZE - 5, 8], [SIZE - 6, 8], [SIZE - 7, 8], [8, SIZE - 8], [8, SIZE - 7], [8, SIZE - 6], [8, SIZE - 5], [8, SIZE - 4], [8, SIZE - 3], [8, SIZE - 2], [8, SIZE - 1]];
    for (const [r, c] of fmtCoords1.concat(fmtCoords2)) {
      isFunc[r][c] = 1;
      grid[r][c] = 0;
    }

    const allBits = [];
    for (const cw of codewords) {
      for (let b = 7; b >= 0; b--) allBits.push((cw >> b) & 1);
    }
    let bitIdx = 0;
    let upward = true;
    for (let col = SIZE - 1; col >= 1; col -= 2) {
      if (col === 6) col--;
      for (let step = 0; step < SIZE; step++) {
        const r = upward ? (SIZE - 1 - step) : step;
        for (let dc = 0; dc < 2; dc++) {
          const c = col - dc;
          if (!isFunc[r][c]) {
            const bit = bitIdx < allBits.length ? allBits[bitIdx++] : 0;
            grid[r][c] = bit ^ (((r + c) % 2 === 0) ? 1 : 0);
          }
        }
      }
      upward = !upward;
    }

    const FMT = 0x77c4;
    for (let i = 0; i < 15; i++) {
      const bit = (FMT >> (14 - i)) & 1;
      const [r1, c1] = fmtCoords1[i];
      const [r2, c2] = fmtCoords2[i];
      grid[r1][c1] = bit;
      grid[r2][c2] = bit;
    }
    return grid;
  }

  // ==========================================================================
  // GEOMETRY & VECTOR GRAPHICS PRIMITIVES
  // ==========================================================================
  function roundedRectPath(ctx, x, y, w, h, r) {
    const rad = Math.max(0, Math.min(r, w / 2, h / 2));
    ctx.beginPath();
    ctx.moveTo(x + rad, y);
    ctx.lineTo(x + w - rad, y);
    ctx.quadraticCurveTo(x + w, y, x + w, y + rad);
    ctx.lineTo(x + w, y + h - rad);
    ctx.quadraticCurveTo(x + w, y + h, x + w - rad, y + h);
    ctx.lineTo(x + rad, y + h);
    ctx.quadraticCurveTo(x, y + h, x, y + h - rad);
    ctx.lineTo(x, y + rad);
    ctx.quadraticCurveTo(x, y, x + rad, y);
    ctx.closePath();
  }

  function drawSpecularStarFlare(ctx, x, y, armLen, color) {
    ctx.save();
    // Soft luminous bloom
    const glow = ctx.createRadialGradient(x, y, 0, x, y, armLen * 1.15);
    glow.addColorStop(0, "rgba(255, 255, 255, 0.92)");
    glow.addColorStop(0.35, "rgba(186, 230, 253, 0.35)");
    glow.addColorStop(1, "rgba(255, 255, 255, 0)");
    ctx.fillStyle = glow;
    ctx.beginPath();
    ctx.arc(x, y, armLen * 1.15, 0, Math.PI * 2);
    ctx.fill();

    // 4-point crisp diamond star
    const w = armLen * 0.16;
    ctx.fillStyle = color || "#FFFFFF";
    ctx.beginPath();
    ctx.moveTo(x, y - armLen);
    ctx.quadraticCurveTo(x + w * 0.6, y - w * 0.6, x + armLen, y);
    ctx.quadraticCurveTo(x + w * 0.6, y + w * 0.6, x, y + armLen);
    ctx.quadraticCurveTo(x - w * 0.6, y + w * 0.6, x - armLen, y);
    ctx.quadraticCurveTo(x - w * 0.6, y - w * 0.6, x, y - armLen);
    ctx.closePath();
    ctx.fill();
    ctx.restore();
  }

  function drawVectorCrown(ctx, cx, cy, size, fill) {
    ctx.save();
    ctx.translate(cx, cy);
    const w = size * 0.92;
    const h = size * 0.62;
    ctx.fillStyle = fill || "#FACC15";
    ctx.beginPath();
    ctx.moveTo(-w / 2, h / 2);
    ctx.lineTo(-w / 2 - size * 0.06, -h * 0.24);
    ctx.lineTo(-w * 0.20, h * 0.08);
    ctx.lineTo(0, -h / 2);
    ctx.lineTo(w * 0.20, h * 0.08);
    ctx.lineTo(w / 2 + size * 0.06, -h * 0.24);
    ctx.lineTo(w / 2, h / 2);
    ctx.closePath();
    ctx.fill();
    ctx.restore();
  }

  function drawLayeredEnergyFlame(ctx, cx, cy, radius) {
    ctx.save();
    ctx.translate(cx, cy);
    const s = radius / 62;

    // Outer blazing crimson-amber flame
    const gOuter = ctx.createLinearGradient(0, -56 * s, 0, 48 * s);
    gOuter.addColorStop(0, "#FEF08A");
    gOuter.addColorStop(0.45, "#F97316");
    gOuter.addColorStop(1, "#DC2626");
    ctx.fillStyle = gOuter;
    ctx.shadowColor = "rgba(249, 115, 22, 0.55)";
    ctx.shadowBlur = 24;
    ctx.beginPath();
    ctx.moveTo(0, -54 * s);
    ctx.bezierCurveTo(26 * s, -26 * s, 44 * s, -4 * s, 40 * s, 20 * s);
    ctx.bezierCurveTo(36 * s, 40 * s, 20 * s, 50 * s, 0, 50 * s);
    ctx.bezierCurveTo(-22 * s, 50 * s, -38 * s, 38 * s, -40 * s, 18 * s);
    ctx.bezierCurveTo(-42 * s, 0, -28 * s, -16 * s, -16 * s, -28 * s);
    ctx.bezierCurveTo(-18 * s, -12 * s, -10 * s, -6 * s, -8 * s, -22 * s);
    ctx.bezierCurveTo(-4 * s, -38 * s, 0, -48 * s, 0, -54 * s);
    ctx.closePath();
    ctx.fill();

    // Inner white-gold core flame
    ctx.shadowBlur = 0;
    const gInner = ctx.createLinearGradient(0, -18 * s, 0, 40 * s);
    gInner.addColorStop(0, "#FFFFFF");
    gInner.addColorStop(0.55, "#FEF08A");
    gInner.addColorStop(1, "#F59E0B");
    ctx.fillStyle = gInner;
    ctx.beginPath();
    ctx.moveTo(2 * s, -16 * s);
    ctx.bezierCurveTo(18 * s, 2 * s, 22 * s, 18 * s, 16 * s, 32 * s);
    ctx.bezierCurveTo(10 * s, 42 * s, -10 * s, 42 * s, -16 * s, 30 * s);
    ctx.bezierCurveTo(-20 * s, 18 * s, -10 * s, 4 * s, 2 * s, -16 * s);
    ctx.closePath();
    ctx.fill();
    ctx.restore();
  }

  function drawLayeredLocketHeart(ctx, cx, cy, radius) {
    ctx.save();
    ctx.translate(cx, cy + radius * 0.05);
    const s = radius / 58;

    const gHeart = ctx.createLinearGradient(-40 * s, -42 * s, 40 * s, 44 * s);
    gHeart.addColorStop(0, "#FEF08A");
    gHeart.addColorStop(0.45, "#F472B6");
    gHeart.addColorStop(1, "#A855F7");
    ctx.fillStyle = gHeart;
    ctx.shadowColor = "rgba(244, 114, 182, 0.55)";
    ctx.shadowBlur = 24;
    ctx.beginPath();
    ctx.moveTo(0, 40 * s);
    ctx.bezierCurveTo(-48 * s, 12 * s, -52 * s, -34 * s, -22 * s, -40 * s);
    ctx.bezierCurveTo(-6 * s, -42 * s, 0, -28 * s, 0, -22 * s);
    ctx.bezierCurveTo(0, -28 * s, 6 * s, -42 * s, 22 * s, -40 * s);
    ctx.bezierCurveTo(52 * s, -34 * s, 48 * s, 12 * s, 0, 40 * s);
    ctx.closePath();
    ctx.fill();

    // Inner specular highlight
    ctx.shadowBlur = 0;
    ctx.fillStyle = "rgba(255, 255, 255, 0.45)";
    ctx.beginPath();
    ctx.ellipse(-18 * s, -18 * s, 11 * s, 6 * s, -0.6, 0, Math.PI * 2);
    ctx.fill();
    ctx.restore();
  }

  function drawQrTile(ctx, qrMatrix, qrImg, x, y, size, darkColor) {
    ctx.save();
    ctx.shadowColor = "rgba(0, 0, 0, 0.22)";
    ctx.shadowBlur = 18;
    ctx.shadowOffsetY = 6;
    roundedRectPath(ctx, x, y, size, size, 22);
    ctx.fillStyle = "#FFFFFF";
    ctx.fill();
    ctx.restore();

    roundedRectPath(ctx, x, y, size, size, 22);
    ctx.lineWidth = 2;
    ctx.strokeStyle = "rgba(15, 23, 42, 0.10)";
    ctx.stroke();

    const quietPad = Math.round(size * 0.11); // Clean quiet-zone around QR matrix
    const inner = size - quietPad * 2;

    if (qrImg && qrImg.naturalWidth > 0 && qrImg.naturalHeight > 0) {
      ctx.save();
      ctx.imageSmoothingEnabled = false;
      ctx.drawImage(qrImg, x + quietPad, y + quietPad, inner, inner);
      ctx.restore();
      return;
    }

    if (!Array.isArray(qrMatrix) || !qrMatrix.length) return;
    const n = qrMatrix.length;
    const cell = inner / n;
    ctx.fillStyle = darkColor || "#0B1120";
    for (let r = 0; r < n; r++) {
      for (let c = 0; c < n; c++) {
        if (qrMatrix[r][c]) {
          const rx = x + quietPad + c * cell;
          const ry = y + quietPad + r * cell;
          ctx.fillRect(rx, ry, Math.ceil(cell), Math.ceil(cell));
        }
      }
    }
  }

  // ==========================================================================
  // CORE STUDIO V2 RENDERER
  // ==========================================================================
  function render(canvasEl, stateInput, options) {
    const canvas = typeof canvasEl === "string" ? document.querySelector(canvasEl) : canvasEl;
    if (!canvas || typeof canvas.getContext !== "function") return false;
    const ctx = canvas.getContext("2d");
    if (!ctx) return false;

    const state = stateInput && typeof stateInput === "object" ? stateInput : {};
    const opts = options && typeof options === "object" ? options : {};

    gLastRenderArgs = { canvas, state, opts };
    if (!gFontsReadyBound && typeof document !== "undefined" && document.fonts && document.fonts.ready) {
      gFontsReadyBound = true;
      document.fonts.ready.then(function () {
        if (gLastRenderArgs && gLastRenderArgs.canvas && gLastRenderArgs.canvas.isConnected) {
          render(gLastRenderArgs.canvas, gLastRenderArgs.state, gLastRenderArgs.opts);
        }
      }).catch(function () {});
    }

    const isSquare = state.ratio === "square";
    const W = 1080;
    const H = isSquare ? 1080 : 1920;
    const aspectAttr = isSquare ? "1:1" : "9:16";

    if (canvas.width !== W) canvas.width = W;
    if (canvas.height !== H) canvas.height = H;
    canvas.setAttribute("data-aspect-ratio", aspectAttr);
    const stageEl = canvas.closest ? canvas.closest(".share-card-preview-stage") : null;
    if (stageEl) stageEl.setAttribute("data-aspect-ratio", aspectAttr);

    const skinKey = resolveSkinKey(state.skin);
    const theme = SKINS[skinKey] || SKINS.arena_cyber;
    const modeIsHotlike = state.mode !== "locket";
    const siteUrl = String(opts.siteUrl || BRAND_LABEL.siteUrl);
    const siteHost = String(opts.siteHost || BRAND_LABEL.siteHost);

    ctx.save();
    ctx.imageSmoothingEnabled = true;
    try {
      ctx.imageSmoothingQuality = "high";
    } catch (_) {}

    // ------------------------------------------------------------------
    // 1. FULL-BLEED CANVAS BACKDROP + AURORA ORBS + DIAGONAL PRISM RIBBON
    // ------------------------------------------------------------------
    const bgGrad = ctx.createLinearGradient(0, 0, W, H);
    theme.bgStops.forEach((col, i) => {
      bgGrad.addColorStop(i / Math.max(1, theme.bgStops.length - 1), col);
    });
    ctx.fillStyle = bgGrad;
    ctx.fillRect(0, 0, W, H);

    // Ambient luminous radial aurora clouds
    theme.orbs.forEach((orb) => {
      const ox = orb.x * W;
      const oy = orb.y * H;
      const orad = orb.r * W;
      const rg = ctx.createRadialGradient(ox, oy, 0, ox, oy, orad);
      rg.addColorStop(0, orb.color);
      rg.addColorStop(1, "rgba(0, 0, 0, 0)");
      ctx.fillStyle = rg;
      ctx.fillRect(0, 0, W, H);
    });

    // Diagonal iridescent prism aurora ribbon
    ctx.save();
    ctx.translate(W * 0.5, H * 0.44);
    ctx.rotate(-0.42);
    const ribbonGrad = ctx.createLinearGradient(-W, -280, W, 280);
    theme.prismRibbon.forEach((col, i) => {
      ribbonGrad.addColorStop(i / Math.max(1, theme.prismRibbon.length - 1), col);
    });
    ctx.fillStyle = ribbonGrad;
    ctx.fillRect(-W * 1.1, -240, W * 2.2, 480);
    ctx.restore();

    // Glowing ember sparks / soft bokeh particles around margins
    (theme.embers || []).forEach((em) => {
      const ex = em.x * W;
      const ey = em.y * H;
      const er = em.r * (isSquare ? 1.0 : 1.25);
      const eg = ctx.createRadialGradient(ex, ey, 0, ex, ey, er * 3.2);
      eg.addColorStop(0, em.color);
      eg.addColorStop(0.45, em.color);
      eg.addColorStop(1, "rgba(0, 0, 0, 0)");
      ctx.fillStyle = eg;
      ctx.beginPath();
      ctx.arc(ex, ey, er * 3.2, 0, Math.PI * 2);
      ctx.fill();
    });

    // ------------------------------------------------------------------
    // 2. FULL-WIDTH 928px MAIN GLASS CARD (x = 76, r = 56) + 3-TIER SHADOW
    // ------------------------------------------------------------------
    const cardW = 928;
    const cardX = 76; // (1080 - 928) / 2
    const cardY = isSquare ? 46 : 82;
    const cardH = H - cardY * 2;
    const cardR = 56;

    // 3-tier deep elevation shadows
    const shadows = theme.isDark
      ? [
          { blur: 78, y: 36, col: "rgba(0, 0, 0, 0.62)" },
          { blur: 34, y: 16, col: "rgba(0, 0, 0, 0.46)" },
          { blur: 12, y: 4, col: "rgba(0, 0, 0, 0.34)" },
        ]
      : [
          { blur: 64, y: 28, col: "rgba(15, 23, 42, 0.14)" },
          { blur: 24, y: 12, col: "rgba(37, 99, 235, 0.10)" },
          { blur: 8, y: 3, col: "rgba(15, 23, 42, 0.08)" },
        ];

    const cardFillGrad = ctx.createLinearGradient(cardX, cardY, cardX + cardW, cardY + cardH);
    cardFillGrad.addColorStop(0, theme.cardFillTop);
    cardFillGrad.addColorStop(1, theme.cardFillBottom);

    shadows.forEach((sh) => {
      ctx.save();
      ctx.shadowColor = sh.col;
      ctx.shadowBlur = sh.blur;
      ctx.shadowOffsetY = sh.y;
      roundedRectPath(ctx, cardX, cardY, cardW, cardH, cardR);
      ctx.fillStyle = cardFillGrad;
      ctx.fill();
      ctx.restore();
    });

    // Clip interior for ultra-fine micro-grid & diagonal silk sheen
    ctx.save();
    roundedRectPath(ctx, cardX, cardY, cardW, cardH, cardR);
    ctx.clip();

    // Micro-grid texture (28px crisp spacing)
    ctx.strokeStyle = theme.gridLine;
    ctx.lineWidth = 1;
    const gridStep = 28;
    ctx.beginPath();
    for (let gx = cardX; gx <= cardX + cardW; gx += gridStep) {
      ctx.moveTo(gx, cardY);
      ctx.lineTo(gx, cardY + cardH);
    }
    for (let gy = cardY; gy <= cardY + cardH; gy += gridStep) {
      ctx.moveTo(cardX, gy);
      ctx.lineTo(cardX + cardW, gy);
    }
    ctx.stroke();

    // Specular silk diagonal highlight inside glass
    const silkGrad = ctx.createLinearGradient(cardX, cardY, cardX + cardW * 0.85, cardY + cardH * 0.55);
    silkGrad.addColorStop(0, theme.isDark ? "rgba(255, 255, 255, 0.08)" : "rgba(255, 255, 255, 0.52)");
    silkGrad.addColorStop(0.42, "rgba(255, 255, 255, 0)");
    silkGrad.addColorStop(1, "rgba(255, 255, 255, 0)");
    ctx.fillStyle = silkGrad;
    ctx.fillRect(cardX, cardY, cardW, cardH);
    ctx.restore();

    // Double holographic metallic rim
    const rimGrad = ctx.createLinearGradient(cardX, cardY, cardX + cardW, cardY + cardH);
    theme.foilRim.forEach((col, i) => {
      rimGrad.addColorStop(i / Math.max(1, theme.foilRim.length - 1), col);
    });
    roundedRectPath(ctx, cardX, cardY, cardW, cardH, cardR);
    ctx.lineWidth = 5;
    ctx.strokeStyle = rimGrad;
    ctx.stroke();

    // Inner hairline bevel
    roundedRectPath(ctx, cardX + 10, cardY + 10, cardW - 20, cardH - 20, cardR - 10);
    ctx.lineWidth = 1.5;
    ctx.strokeStyle = theme.cardInnerBorder;
    ctx.stroke();

    // Top specular catchlight bar
    ctx.save();
    const topLight = ctx.createLinearGradient(cardX + 120, cardY, cardX + cardW - 120, cardY);
    topLight.addColorStop(0, "rgba(255,255,255,0)");
    topLight.addColorStop(0.5, theme.specularTop);
    topLight.addColorStop(1, "rgba(255,255,255,0)");
    ctx.strokeStyle = topLight;
    ctx.lineWidth = 3;
    ctx.beginPath();
    ctx.moveTo(cardX + 120, cardY + 3);
    ctx.lineTo(cardX + cardW - 120, cardY + 3);
    ctx.stroke();
    ctx.restore();

    // 4-point star specular flares on rim corners
    drawSpecularStarFlare(ctx, cardX + 34, cardY + 34, 34, theme.flareColor);
    drawSpecularStarFlare(ctx, cardX + cardW - 34, cardY + cardH - 34, 28, theme.flareColor);

    // ------------------------------------------------------------------
    // 3. TOP BAR — 2 GLASS PILLS (LEFT BRAND, RIGHT ONLINE STATUS)
    // ------------------------------------------------------------------
    const innerPad = 48;
    const innerX = cardX + innerPad;
    const innerW = cardW - innerPad * 2; // 832px
    const topBarY = cardY + (isSquare ? 34 : 52);
    const pillH = isSquare ? 48 : 54;

    const leftBrandText = modeIsHotlike
      ? String(opts.brandLabelHotlike || BRAND_LABEL.hotlike)
      : String(opts.brandLabelLocket || BRAND_LABEL.locket);

    ctx.font = `800 ${isSquare ? 20 : 22}px ${FONT_SANS}`;
    const leftPillW = Math.min(innerW * 0.62, ctx.measureText(leftBrandText).width + 52);
    roundedRectPath(ctx, innerX, topBarY, leftPillW, pillH, pillH / 2);
    ctx.fillStyle = theme.accentSoft;
    ctx.fill();
    ctx.lineWidth = 2;
    ctx.strokeStyle = theme.accentBorder;
    ctx.stroke();

    ctx.fillStyle = theme.accent;
    ctx.textAlign = "left";
    ctx.textBaseline = "middle";
    drawAutoFitText(ctx, leftBrandText, innerX + 24, topBarY + pillH / 2 + 1, leftPillW - 44, isSquare ? 20 : 22, 15, "800", FONT_SANS);

    // Right glowing status pill
    const hlState = state.hotlike || {};
    const lkState = state.locket || {};
    let statusLabel = "ĐANG ONLINE";
    let statusDot = "#10B981";
    if (modeIsHotlike) {
      const isOn = hlState.isOnline !== false;
      statusLabel = isOn ? "ĐANG ONLINE" : "NGOẠI TUYẾN";
      statusDot = isOn ? "#10B981" : "#94A3B8";
    } else {
      statusLabel = lkState.hasGold !== false ? "ĐANG ONLINE" : "PROFILE VERIFIED";
      statusDot = lkState.hasGold !== false ? "#10B981" : "#38BDF8";
    }

    ctx.font = `800 ${isSquare ? 19 : 21}px ${FONT_SANS}`;
    const rightPillW = Math.min(innerW * 0.36, ctx.measureText(statusLabel).width + 66);
    const rightPillX = innerX + innerW - rightPillW;
    roundedRectPath(ctx, rightPillX, topBarY, rightPillW, pillH, pillH / 2);
    ctx.fillStyle = theme.cardSubFill;
    ctx.fill();
    ctx.lineWidth = 2;
    ctx.strokeStyle = theme.cardInnerBorder;
    ctx.stroke();

    // Glowing green dot (halo + bright core)
    const dotCx = rightPillX + 26;
    const dotCy = topBarY + pillH / 2;
    const dotHalo = ctx.createRadialGradient(dotCx, dotCy, 2, dotCx, dotCy, 15);
    dotHalo.addColorStop(0, statusDot);
    dotHalo.addColorStop(1, "rgba(16, 185, 129, 0)");
    ctx.fillStyle = dotHalo;
    ctx.beginPath();
    ctx.arc(dotCx, dotCy, 15, 0, Math.PI * 2);
    ctx.fill();

    ctx.fillStyle = statusDot;
    ctx.beginPath();
    ctx.arc(dotCx, dotCy, 7.5, 0, Math.PI * 2);
    ctx.fill();

    ctx.fillStyle = theme.textPrimary;
    ctx.textAlign = "left";
    drawAutoFitText(ctx, statusLabel, rightPillX + 44, dotCy + 1, rightPillW - 58, isSquare ? 19 : 21, 14, "800", FONT_SANS);

    // ------------------------------------------------------------------
    // 4. CENTERPIECE: 3-LAYER ENERGY HALO + AVATAR / VECTOR EMBLEM + GOLD TITLE
    // ------------------------------------------------------------------
    const cx = W / 2;
    const avatarR = isSquare ? 72 : 146;
    const avatarY = isSquare ? (topBarY + pillH + 102) : (topBarY + pillH + 228);

    // Layer 1: Wide outer radial energy bloom
    const haloBloom = ctx.createRadialGradient(cx, avatarY, avatarR * 0.65, cx, avatarY, avatarR + 58);
    haloBloom.addColorStop(0, theme.haloColors[0]);
    haloBloom.addColorStop(0.55, theme.haloColors[1]);
    haloBloom.addColorStop(1, "rgba(0, 0, 0, 0)");
    ctx.fillStyle = haloBloom;
    ctx.beginPath();
    ctx.arc(cx, avatarY, avatarR + 58, 0, Math.PI * 2);
    ctx.fill();

    // Layer 2: Prism outer energy ring + subtle dashed orbital accent
    ctx.save();
    ctx.beginPath();
    ctx.arc(cx, avatarY, avatarR + 22, 0, Math.PI * 2);
    ctx.lineWidth = 6;
    ctx.strokeStyle = rimGrad;
    ctx.stroke();

    ctx.setLineDash([28, 16]);
    ctx.beginPath();
    ctx.arc(cx, avatarY, avatarR + 34, -0.8, Math.PI * 1.4);
    ctx.lineWidth = 2.5;
    ctx.strokeStyle = theme.accentBorder;
    ctx.stroke();
    ctx.setLineDash([]);

    // Layer 3: Sharp inner specular ring
    ctx.beginPath();
    ctx.arc(cx, avatarY, avatarR + 10, 0, Math.PI * 2);
    ctx.lineWidth = 2.5;
    ctx.strokeStyle = theme.specularTop;
    ctx.stroke();
    ctx.restore();

    // Avatar circle (real proxied avatar or layered 3D vector emblem)
    const activeAvatarImg = modeIsHotlike ? (hlState.avatarImg || null) : (lkState.avatarImg || null);
    ctx.save();
    ctx.beginPath();
    ctx.arc(cx, avatarY, avatarR, 0, Math.PI * 2);
    ctx.closePath();
    ctx.clip();

    if (activeAvatarImg && activeAvatarImg.naturalWidth > 0 && activeAvatarImg.naturalHeight > 0) {
      const iw = activeAvatarImg.naturalWidth;
      const ih = activeAvatarImg.naturalHeight;
      const sc = Math.max((avatarR * 2) / iw, (avatarR * 2) / ih);
      const dw = iw * sc;
      const dh = ih * sc;
      ctx.drawImage(activeAvatarImg, cx - dw / 2, avatarY - dh / 2, dw, dh);
    } else {
      const medGrad = ctx.createLinearGradient(cx - avatarR, avatarY - avatarR, cx + avatarR, avatarY + avatarR);
      theme.crestGrad.forEach((c, i) => medGrad.addColorStop(i / Math.max(1, theme.crestGrad.length - 1), c));
      ctx.fillStyle = medGrad;
      ctx.fillRect(cx - avatarR, avatarY - avatarR, avatarR * 2, avatarR * 2);

      // Gloss dome inside medallion
      const dome = ctx.createRadialGradient(cx - avatarR * 0.28, avatarY - avatarR * 0.35, 4, cx, avatarY, avatarR);
      dome.addColorStop(0, "rgba(255, 255, 255, 0.35)");
      dome.addColorStop(0.5, "rgba(255, 255, 255, 0.05)");
      dome.addColorStop(1, "rgba(0, 0, 0, 0.22)");
      ctx.fillStyle = dome;
      ctx.fillRect(cx - avatarR, avatarY - avatarR, avatarR * 2, avatarR * 2);

      if (modeIsHotlike) {
        drawLayeredEnergyFlame(ctx, cx, avatarY, avatarR * 0.72);
      } else {
        drawLayeredLocketHeart(ctx, cx, avatarY, avatarR * 0.68);
      }
    }
    ctx.restore();

    // Floating Gold Crown emblem on Locket avatar
    if (!modeIsHotlike) {
      const embX = cx + avatarR * 0.72;
      const embY = avatarY + avatarR * 0.70;
      const embR = isSquare ? 24 : 38;
      ctx.save();
      ctx.beginPath();
      ctx.arc(embX, embY, embR, 0, Math.PI * 2);
      const crownBg = ctx.createLinearGradient(embX - embR, embY - embR, embX + embR, embY + embR);
      crownBg.addColorStop(0, "#FEF08A");
      crownBg.addColorStop(0.5, "#F59E0B");
      crownBg.addColorStop(1, "#B45309");
      ctx.fillStyle = crownBg;
      ctx.fill();
      ctx.lineWidth = 5;
      ctx.strokeStyle = theme.isDark ? "#0B1228" : "#FFFFFF";
      ctx.stroke();
      drawVectorCrown(ctx, embX, embY + 1, embR * 0.95, "#FFFFFF");
      ctx.restore();
    }

    // 3D Embossed Metallic Gold Title Badge directly below centerpiece
    const rank = getHotlikeRankTier(hlState.currentHot);
    const titleBadgeText = modeIsHotlike
      ? rank.title.toUpperCase()
      : (lkState.hasGold !== false ? "LOCKET GOLD VIP" : "LOCKET MEMBER VIP");
    const badgeH = isSquare ? 46 : 66;
    const badgeY = avatarY + avatarR + (isSquare ? 26 : 54);

    ctx.font = `800 ${isSquare ? 22 : 28}px ${FONT_SANS}`;
    const badgeW = Math.min(innerW - 24, ctx.measureText(titleBadgeText).width + 104);
    const badgeX = cx - badgeW / 2;

    ctx.save();
    ctx.shadowColor = "rgba(245, 158, 11, 0.34)";
    ctx.shadowBlur = 22;
    ctx.shadowOffsetY = 8;
    roundedRectPath(ctx, badgeX, badgeY, badgeW, badgeH, badgeH / 2);
    const goldBgGrad = ctx.createLinearGradient(badgeX, badgeY, badgeX, badgeY + badgeH);
    goldBgGrad.addColorStop(0, theme.goldBadgeBg[0]);
    goldBgGrad.addColorStop(1, theme.goldBadgeBg[1]);
    ctx.fillStyle = goldBgGrad;
    ctx.fill();
    ctx.restore();

    const goldStroke = ctx.createLinearGradient(badgeX, badgeY, badgeX + badgeW, badgeY + badgeH);
    theme.goldGrad.forEach((c, i) => goldStroke.addColorStop(i / Math.max(1, theme.goldGrad.length - 1), c));
    roundedRectPath(ctx, badgeX, badgeY, badgeW, badgeH, badgeH / 2);
    ctx.lineWidth = 3;
    ctx.strokeStyle = goldStroke;
    ctx.stroke();

    drawVectorCrown(ctx, badgeX + 34, badgeY + badgeH / 2, isSquare ? 22 : 28, theme.goldBorder);
    ctx.fillStyle = theme.goldText;
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    drawAutoFitText(ctx, titleBadgeText, cx + 14, badgeY + badgeH / 2 + 1, badgeW - 84, isSquare ? 22 : 28, 16, "800", FONT_SANS);

    // ------------------------------------------------------------------
    // 5. CHARACTER / PROFILE NAME (58px-64px Bold)
    // ------------------------------------------------------------------
    const displayName = modeIsHotlike
      ? String(hlState.playerName || "Chiến Binh Liên Quân").trim()
      : String(lkState.displayName || lkState.username || "Locket Member").trim();
    const nameY = badgeY + badgeH + (isSquare ? 42 : 86);

    ctx.fillStyle = theme.textPrimary;
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    drawAutoFitText(ctx, displayName, cx, nameY, innerW - 12, isSquare ? 58 : 64, 30, "800", FONT_SANS);

    // ------------------------------------------------------------------
    // 6. RECESSED GLASS METRIC DECK (GIANT 112px-124px METALLIC SCORE)
    // ------------------------------------------------------------------
    const footerH = isSquare ? 174 : 224;
    const footerY = cardY + cardH - footerH - (isSquare ? 26 : 46);

    const statsH = isSquare ? 92 : 164;
    const statsGap = isSquare ? 18 : 24;
    const statsY = footerY - statsH - (isSquare ? 18 : 44);

    const deckY = nameY + (isSquare ? 36 : 78);
    const deckH = Math.max(isSquare ? 180 : 320, statsY - deckY - (isSquare ? 18 : 44));

    // Recessed deck fill + subtle inner rim
    roundedRectPath(ctx, innerX, deckY, innerW, deckH, 36);
    ctx.fillStyle = theme.cardSubFill;
    ctx.fill();
    ctx.lineWidth = 2;
    ctx.strokeStyle = theme.cardInnerBorder;
    ctx.stroke();

    // Inner recessed top edge shadow line
    ctx.save();
    roundedRectPath(ctx, innerX + 2, deckY + 2, innerW - 4, deckH - 4, 34);
    ctx.clip();
    const insetGrad = ctx.createLinearGradient(0, deckY, 0, deckY + 34);
    insetGrad.addColorStop(0, theme.isDark ? "rgba(0, 0, 0, 0.34)" : "rgba(15, 23, 42, 0.06)");
    insetGrad.addColorStop(1, "rgba(0, 0, 0, 0)");
    ctx.fillStyle = insetGrad;
    ctx.fillRect(innerX, deckY, innerW, 34);
    ctx.restore();

    const deckLabel = modeIsHotlike ? "TỔNG ĐỘ HOT HIỆN TẠI" : "HỒ SƠ LOCKET GOLD CHÍNH CHỦ";
    ctx.fillStyle = theme.textMuted;
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.font = `800 ${isSquare ? 20 : 25}px ${FONT_SANS}`;
    ctx.fillText(deckLabel, cx, deckY + (isSquare ? 34 : 58));

    // Giant Metallic Gradient Hero Value (112px-124px tabular-nums for Hot score!)
    const scoreText = modeIsHotlike
      ? formatNumberVi(hlState.currentHot)
      : `@${String(lkState.username || "dth206").replace(/^@+/, "")}`;

    const scoreGrad = ctx.createLinearGradient(innerX + 90, deckY + 40, innerX + innerW - 90, deckY + deckH - 30);
    theme.scoreGrad.forEach((c, i) => {
      scoreGrad.addColorStop(i / Math.max(1, theme.scoreGrad.length - 1), c);
    });

    ctx.save();
    ctx.shadowColor = theme.scoreGlow;
    ctx.shadowBlur = 28;
    ctx.fillStyle = scoreGrad;
    const heroMaxPx = modeIsHotlike ? (isSquare ? 112 : 124) : (isSquare ? 64 : 84);
    const heroMinPx = modeIsHotlike ? 48 : 34;
    const heroY = deckY + deckH * (isSquare ? 0.54 : 0.52);
    drawAutoFitText(ctx, scoreText, cx, heroY, innerW - 60, heroMaxPx, heroMinPx, "900", FONT_MONO);
    ctx.restore();

    // Spacious sub-line inside metric deck
    const subLineText = modeIsHotlike
      ? `UID: ${hlState.uid || "---"}${hlState.postCount != null && hlState.postCount !== "" ? `  •  ${hlState.postCount} bài viết` : ""}`
      : `locket.cam/${String(lkState.username || "dth206").replace(/^@+/, "")}  •  Quay Video 60s • Không QC`;
    ctx.fillStyle = theme.textSecondary;
    drawAutoFitText(ctx, subLineText, cx, deckY + deckH - (isSquare ? 26 : 48), innerW - 64, isSquare ? 21 : 26, 16, "700", FONT_MONO);

    // ------------------------------------------------------------------
    // 7. 2 SYMMETRICAL SECONDARY GLASS STAT CARDS (2 COLUMNS, 28px-34px)
    // ------------------------------------------------------------------
    const colW = (innerW - statsGap) / 2;
    const statCards = modeIsHotlike
      ? [
          { label: "XẾP HẠNG SẢNH", value: rank.tag },
          { label: "XÁC THỰC HỆ THỐNG", value: hlState.isSample ? "MẪU XEM TRƯỚC" : "DỮ LIỆU THẬT" },
        ]
      : [
          { label: "XẾP HẠNG SẢNH", value: lkState.hasGold !== false ? "GOLD VĨNH VIỄN" : "MEMBER VIP" },
          { label: "XÁC THỰC HỆ THỐNG", value: lkState.isSample ? "MẪU XEM TRƯỚC" : "ĐÃ XÁC THỰC" },
        ];

    statCards.forEach((sc, idx) => {
      const sx = innerX + idx * (colW + statsGap);
      roundedRectPath(ctx, sx, statsY, colW, statsH, 28);
      ctx.fillStyle = theme.cardSubFillAlt;
      ctx.fill();
      ctx.lineWidth = 2;
      ctx.strokeStyle = theme.cardInnerBorder;
      ctx.stroke();

      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      ctx.fillStyle = theme.textMuted;
      ctx.font = `700 ${isSquare ? 17 : 21}px ${FONT_SANS}`;
      ctx.fillText(sc.label, sx + colW / 2, statsY + (isSquare ? 28 : 44));

      ctx.fillStyle = theme.textPrimary;
      drawAutoFitText(ctx, sc.value, sx + colW / 2, statsY + (isSquare ? 62 : 94), colW - 32, isSquare ? 28 : 34, 18, "800", FONT_SANS);
    });

    // ------------------------------------------------------------------
    // 8. FLOATING GLASS QR FOOTER BAR (LEFT CTA + RIGHT 152x152 WHITE QR)
    // ------------------------------------------------------------------
    roundedRectPath(ctx, innerX, footerY, innerW, footerH, 34);
    ctx.fillStyle = theme.cardSubFillAlt;
    ctx.fill();
    ctx.lineWidth = 2;
    ctx.strokeStyle = theme.accentBorder;
    ctx.stroke();

    const qrSize = isSquare ? 142 : 152;
    const qrX = innerX + innerW - qrSize - 24;
    const qrY = footerY + Math.round((footerH - qrSize) / 2);

    let qrMatrix = opts.qrMatrix || null;
    if (!qrMatrix) {
      if (!gCachedQrMatrix || gCachedQrUrl !== siteUrl) {
        gCachedQrUrl = siteUrl;
        gCachedQrMatrix = buildQrV2LMatrix(siteUrl);
      }
      qrMatrix = gCachedQrMatrix;
    }
    drawQrTile(ctx, qrMatrix, opts.qrImage || null, qrX, qrY, qrSize, theme.qrDark);

    const fTextX = innerX + 32;
    const fTextMaxW = qrX - fTextX - 24;
    ctx.textAlign = "left";
    ctx.textBaseline = "middle";

    ctx.fillStyle = theme.accent;
    drawAutoFitText(
      ctx,
      String(opts.qrHeadline || BRAND_LABEL.qrHeadline),
      fTextX,
      footerY + footerH * 0.28,
      fTextMaxW,
      isSquare ? 21 : 24,
      16,
      "800",
      FONT_SANS
    );

    ctx.fillStyle = theme.textPrimary;
    drawAutoFitText(
      ctx,
      siteHost,
      fTextX,
      footerY + footerH * 0.55,
      fTextMaxW,
      isSquare ? 36 : 42,
      24,
      "900",
      FONT_SANS
    );

    ctx.fillStyle = theme.textMuted;
    drawAutoFitText(
      ctx,
      String(opts.footerSub || BRAND_LABEL.footerSub),
      fTextX,
      footerY + footerH * 0.80,
      fTextMaxW,
      isSquare ? 19 : 22,
      15,
      "600",
      FONT_SANS
    );

    ctx.restore();
    return true;
  }

  global.DthShareCardRenderer = {
    render,
    SKINS,
    BRAND_LABEL,
    autoFitText,
    resolveSkinKey,
    buildQrV2LMatrix,
  };
})(typeof window !== "undefined" ? window : globalThis);
