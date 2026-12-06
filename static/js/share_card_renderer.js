/* ==========================================================================
   DTHub — Studio Collector Card Graphics Engine (Pure HTML5 2D Canvas)
   Aesthetic: Apple Wallet Titanium Pass & Esports Collector Foil Card
   Native Resolutions: Story 9:16 (1080x1920) & Square 1:1 (1080x1080)
   Depends on: window.DthShareCardThemes (static/js/share_card_themes.js)
   Exports: window.DthShareCardRenderer
   ========================================================================== */
(function (global) {
  "use strict";

  const BRAND_LABEL = {
    hotlike: "DTHub VIP • LIÊN QUÂN ARENA",
    locket: "DTHub VIP • LOCKET GOLD",
    siteHost: "dth206.vercel.app",
    siteUrl: "https://dth206.vercel.app",
    qrHeadline: "QUÉT QR TẠO THẺ MIỄN PHÍ",
    footerSub: "Tăng Hot Liên Quân • Locket Gold VIP",
  };

  // Geometric sans-serif pair with round, un-slashed zero ("0") and crisp Vietnamese glyphs
  const FONT_SANS = '"Inter", "Plus Jakarta Sans", -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif';
  const FONT_DISPLAY = '"Plus Jakarta Sans", "Inter", -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif';

  let gCachedQrUrl = "";
  let gCachedQrMatrix = null;
  let gFontsReadyBound = false;
  let gLastRenderArgs = null;
  const gPatternCache = Object.create(null);

  // ==========================================================================
  // THEME & DOMAIN HELPERS
  // ==========================================================================
  function getThemesApi() {
    return global.DthShareCardThemes || null;
  }

  function resolveSkinKey(rawKey) {
    const api = getThemesApi();
    if (api && typeof api.resolveThemeKey === "function") {
      return api.resolveThemeKey(rawKey);
    }
    return String(rawKey || "titanium_gold").trim().toLowerCase();
  }

  function resolveTheme(rawKey) {
    const api = getThemesApi();
    if (api && typeof api.getTheme === "function") {
      return api.getTheme(rawKey);
    }
    // Safe minimal fallback if themes registry hasn't loaded yet
    return {
      key: "titanium_gold",
      name: "Titanium Gold",
      group: "exclusive",
      isLight: false,
      textureType: "brushed_metal",
      bgStops: ["#0E0E10", "#181613"],
      orbs: [{ x: 0.2, y: 0.14, r: 0.55, color: "rgba(229,193,88,0.18)" }],
      cardSurface: { top: "#151416", bottom: "#100F0D" },
      metallicBorder: {
        stops: ["#B88A28", "#E5C158", "#FFF2B2", "#B88A28"],
        width: 2,
        innerSpecular: "rgba(255,242,178,0.22)",
        topCatchlight: "rgba(255,246,204,0.7)",
        cornerFlare: true,
        flareColor: "#FFF6CC",
      },
      textPrimary: "#F8F6F1",
      textSecondary: "#DCD5C7",
      textMuted: "#A89F8D",
      scoreGradient: { stops: ["#FFF5C2", "#E5C158", "#B88A28"], glow: "rgba(229,193,88,0.28)" },
      badge: { bgTop: "#423112", bgBottom: "#231907", border: "#E5C158", text: "#FFF2B2", icon: "#F3D372", shadow: "rgba(229,193,88,0.26)" },
      brandPill: { bg: "rgba(229,193,88,0.13)", border: "rgba(229,193,88,0.42)", text: "#F3D57C" },
      statusPill: { bg: "rgba(255,255,255,0.05)", border: "rgba(255,242,178,0.18)", text: "#F8F6F1" },
      vaultBox: { fillTop: "rgba(11,10,12,0.8)", fillBottom: "rgba(24,21,16,0.84)", border: "rgba(229,193,88,0.24)", insetShadow: "rgba(0,0,0,0.42)" },
      statBox: { fill: "rgba(27,25,22,0.76)", border: "rgba(229,193,88,0.18)", labelColor: "#A89F8D", valueColor: "#F8F6F1" },
      qrFrame: { tileBg: "#FFFFFF", tileBorder: "rgba(255,242,178,0.25)", fg: "#12110E", footerFill: "rgba(24,22,18,0.82)", footerBorder: "rgba(229,193,88,0.28)", headlineColor: "#E5C158", domainColor: "#FAF8F3", subColor: "#B8B0A0" },
      avatarHalo: { bloom: ["rgba(229,193,88,0.34)", "rgba(184,138,40,0.12)"], outerRing: ["#FFF2B2", "#E5C158", "#B88A28"], innerRing: "rgba(255,242,178,0.55)", crestGrad: ["#2D2518", "#18140E", "#0E0D0C"], flameStops: ["#FFF7CC", "#F5C451", "#C47D18"], heartStops: ["#FFF4C4", "#E5C158", "#B88A28"] },
    };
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
    return String(val).replace(/\B(?=(\d{3})+(?!\d))/g, ".");
  }

  // ==========================================================================
  // TYPOGRAPHY & AUTO-FIT ENGINE (ZERO OVERFLOW / CRISP TRACKING)
  // ==========================================================================
  function setLetterSpacingSafe(ctx, px) {
    if ("letterSpacing" in ctx) {
      try {
        ctx.letterSpacing = px ? `${px}px` : "0px";
      } catch (_) {}
    }
  }

  function autoFitText(ctx, text, maxWidth, maxFont, minFont, weight, family, letterSpacingPx) {
    const raw = String(text ?? "").trim();
    const w = weight || "700";
    const fam = family || FONT_SANS;
    const upper = Math.max(12, Math.round(Number(maxFont) || 48));
    const lower = Math.max(10, Math.min(upper, Math.round(Number(minFont) || 20)));
    const limitW = Math.max(40, Number(maxWidth) || 800);
    const tracking = Number(letterSpacingPx) || 0;

    setLetterSpacingSafe(ctx, tracking);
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

  function drawAutoFitText(ctx, text, x, y, maxWidth, maxFont, minFont, weight, family, letterSpacingPx) {
    const fit = autoFitText(ctx, text, maxWidth, maxFont, minFont, weight, family, letterSpacingPx);
    ctx.font = fit.font;
    ctx.fillText(fit.text, x, y);
    setLetterSpacingSafe(ctx, 0);
    return fit;
  }

  // ==========================================================================
  // GENUINE ISO/IEC 18004 QR VERSION 2-L VECTOR MATRIX (25x25)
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

    const FMT = 0x77c4; // Level L (01) + Mask 0 (000)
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
  // GEOMETRY PRIMITIVES (CONTINUOUS SQUIRCLE + VECTOR ART)
  // ==========================================================================
  function squircleRectPath(ctx, x, y, w, h, r) {
    const rad = Math.max(0, Math.min(r, w / 2, h / 2));
    // Smooth Apple-style corner shoulders using cubic Beziers
    const k = rad * 0.55228475;
    const s = Math.min(rad * 1.12, w / 2, h / 2);
    const c = s - k;

    ctx.beginPath();
    ctx.moveTo(x + s, y);
    ctx.lineTo(x + w - s, y);
    ctx.bezierCurveTo(x + w - c, y, x + w, y + c, x + w, y + s);
    ctx.lineTo(x + w, y + h - s);
    ctx.bezierCurveTo(x + w, y + h - c, x + w - c, y + h, x + w - s, y + h);
    ctx.lineTo(x + s, y + h);
    ctx.bezierCurveTo(x + c, y + h, x, y + h - c, x, y + h - s);
    ctx.lineTo(x, y + s);
    ctx.bezierCurveTo(x, y + c, x + c, y, x + s, y);
    ctx.closePath();
  }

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

  function buildLinearGrad(ctx, x0, y0, x1, y1, stops) {
    const grad = ctx.createLinearGradient(x0, y0, x1, y1);
    const arr = Array.isArray(stops) && stops.length ? stops : ["#FFFFFF", "#E2E8F0"];
    if (arr.length === 1) {
      grad.addColorStop(0, arr[0]);
      grad.addColorStop(1, arr[0]);
      return grad;
    }
    arr.forEach((col, i) => {
      grad.addColorStop(i / (arr.length - 1), col);
    });
    return grad;
  }

  // ==========================================================================
  // PROCEDURAL MATERIAL PATTERNS (CACHED OFFSCREEN TILES FOR 60FPS RENDER)
  // ==========================================================================
  function getOffscreenPattern(ctx, key, width, height, painter) {
    if (typeof document === "undefined") return null;
    if (!gPatternCache[key]) {
      const tile = document.createElement("canvas");
      tile.width = width;
      tile.height = height;
      const tctx = tile.getContext("2d");
      if (tctx) painter(tctx, width, height);
      gPatternCache[key] = tile;
    }
    try {
      return ctx.createPattern(gPatternCache[key], "repeat");
    } catch (_) {
      return null;
    }
  }

  function drawBackdropTexture(ctx, W, H, theme, isSquare) {
    const type = theme.textureType || "matte_apple";

    if (type === "pearl_iridescent") {
      ctx.save();
      ctx.translate(W * 0.5, H * 0.42);
      ctx.rotate(-0.46);
      const ribbon = ctx.createLinearGradient(-W, -280, W, 280);
      ribbon.addColorStop(0, "rgba(56, 189, 248, 0)");
      ribbon.addColorStop(0.24, "rgba(125, 211, 252, 0.22)");
      ribbon.addColorStop(0.48, "rgba(196, 181, 253, 0.24)");
      ribbon.addColorStop(0.72, "rgba(249, 168, 212, 0.20)");
      ribbon.addColorStop(1, "rgba(253, 224, 71, 0)");
      ctx.fillStyle = ribbon;
      ctx.fillRect(-W * 1.15, -250, W * 2.3, 500);
      ctx.restore();
      return;
    }

    if (type === "sakura_bokeh") {
      const bokeh = [
        { x: 0.12, y: 0.12, r: 52, a: 0.52, c: "#FFFFFF" },
        { x: 0.88, y: 0.16, r: 66, a: 0.42, c: "#F8BBD0" },
        { x: 0.10, y: 0.62, r: 44, a: 0.36, c: "#E1BEE7" },
        { x: 0.91, y: 0.72, r: 58, a: 0.44, c: "#FCE4EC" },
        { x: 0.22, y: 0.90, r: 48, a: 0.46, c: "#FFFFFF" },
        { x: 0.78, y: 0.92, r: 40, a: 0.36, c: "#F48FB1" },
      ];
      ctx.save();
      bokeh.forEach((b) => {
        const bx = b.x * W;
        const by = b.y * H;
        const br = b.r * (isSquare ? 0.8 : 1.0);
        ctx.globalAlpha = b.a;
        const g = ctx.createRadialGradient(bx, by, br * 0.15, bx, by, br);
        g.addColorStop(0, b.c);
        g.addColorStop(0.75, b.c);
        g.addColorStop(1, "rgba(255,255,255,0)");
        ctx.fillStyle = g;
        ctx.beginPath();
        ctx.arc(bx, by, br, 0, Math.PI * 2);
        ctx.fill();
      });
      // Delicate sakura petal silhouettes in outer corners
      const petals = [
        { x: 0.08, y: 0.24, s: 18, rot: 0.6 },
        { x: 0.93, y: 0.36, s: 22, rot: -0.9 },
        { x: 0.07, y: 0.82, s: 20, rot: 1.3 },
        { x: 0.92, y: 0.84, s: 16, rot: -0.4 },
      ];
      ctx.globalAlpha = 0.55;
      petals.forEach((p) => {
        ctx.save();
        ctx.translate(p.x * W, p.y * H);
        ctx.rotate(p.rot);
        ctx.fillStyle = "#F48FB1";
        ctx.beginPath();
        ctx.moveTo(0, -p.s);
        ctx.bezierCurveTo(p.s * 0.9, -p.s * 0.4, p.s * 0.7, p.s * 0.8, 0, p.s);
        ctx.bezierCurveTo(-p.s * 0.7, p.s * 0.8, -p.s * 0.9, -p.s * 0.4, 0, -p.s);
        ctx.fill();
        ctx.restore();
      });
      ctx.restore();
      return;
    }

    if (type === "cyber_hud") {
      ctx.save();
      // Subtle cyber tactical backdrop grid
      ctx.strokeStyle = "rgba(0, 240, 255, 0.05)";
      ctx.lineWidth = 1;
      const step = 48;
      ctx.beginPath();
      for (let gx = 0; gx <= W; gx += step) {
        ctx.moveTo(gx, 0);
        ctx.lineTo(gx, H);
      }
      for (let gy = 0; gy <= H; gy += step) {
        ctx.moveTo(0, gy);
        ctx.lineTo(W, gy);
      }
      ctx.stroke();

      // Luminous energy dust sparks
      const sparks = [
        { x: 0.09, y: 0.16, r: 5, c: "#00F0FF" },
        { x: 0.92, y: 0.14, r: 6, c: "#A855F7" },
        { x: 0.06, y: 0.52, r: 4, c: "#38BDF8" },
        { x: 0.94, y: 0.58, r: 5, c: "#C084FC" },
        { x: 0.12, y: 0.92, r: 6, c: "#00F0FF" },
        { x: 0.88, y: 0.90, r: 5, c: "#7C3AED" },
      ];
      sparks.forEach((sp) => {
        const sx = sp.x * W;
        const sy = sp.y * H;
        const sg = ctx.createRadialGradient(sx, sy, 0, sx, sy, sp.r * 3.8);
        sg.addColorStop(0, sp.c);
        sg.addColorStop(1, "rgba(0, 0, 0, 0)");
        ctx.fillStyle = sg;
        ctx.beginPath();
        ctx.arc(sx, sy, sp.r * 3.8, 0, Math.PI * 2);
        ctx.fill();
      });
      ctx.restore();
      return;
    }

    if (type === "y2k_grid") {
      ctx.save();
      const horizonY = Math.round(H * 0.62);
      ctx.strokeStyle = "rgba(163, 230, 53, 0.10)";
      ctx.lineWidth = 1.25;
      // Horizontal perspective lines
      for (let i = 0; i <= 14; i++) {
        const t = Math.pow(i / 14, 1.85);
        const ly = horizonY + t * (H - horizonY);
        ctx.beginPath();
        ctx.moveTo(0, ly);
        ctx.lineTo(W, ly);
        ctx.stroke();
      }
      // Radial vanishing rays
      const vpX = W / 2;
      for (let k = -9; k <= 9; k++) {
        ctx.beginPath();
        ctx.moveTo(vpX + k * 42, horizonY);
        ctx.lineTo(vpX + k * 210, H);
        ctx.stroke();
      }
      ctx.restore();
      return;
    }

    if (type === "sky_clouds") {
      ctx.save();
      const clouds = [
        { x: 0.18, y: 0.10, rx: 240, ry: 110, a: 0.62 },
        { x: 0.84, y: 0.16, rx: 260, ry: 120, a: 0.56 },
        { x: 0.12, y: 0.86, rx: 280, ry: 130, a: 0.60 },
        { x: 0.86, y: 0.90, rx: 250, ry: 120, a: 0.54 },
      ];
      clouds.forEach((cl) => {
        ctx.save();
        ctx.translate(cl.x * W, cl.y * H);
        ctx.scale(1, cl.ry / cl.rx);
        const cg = ctx.createRadialGradient(0, 0, 10, 0, 0, cl.rx);
        cg.addColorStop(0, `rgba(255, 255, 255, ${cl.a})`);
        cg.addColorStop(1, "rgba(255, 255, 255, 0)");
        ctx.fillStyle = cg;
        ctx.beginPath();
        ctx.arc(0, 0, cl.rx, 0, Math.PI * 2);
        ctx.fill();
        ctx.restore();
      });
      ctx.restore();
      return;
    }

    if (type === "sand_paper") {
      const grain = getOffscreenPattern(ctx, "sand_paper_bg_v1", 128, 128, (pctx, pw, ph) => {
        let seed = 4219;
        const rand = () => {
          seed = (seed * 16807) % 2147483647;
          return (seed - 1) / 2147483646;
        };
        for (let i = 0; i < 650; i++) {
          const px = Math.floor(rand() * pw);
          const py = Math.floor(rand() * ph);
          pctx.fillStyle = rand() > 0.5 ? "rgba(92, 68, 46, 0.045)" : "rgba(255, 253, 248, 0.09)";
          pctx.fillRect(px, py, 1.5, 1.5);
        }
      });
      if (grain) {
        ctx.save();
        ctx.fillStyle = grain;
        ctx.fillRect(0, 0, W, H);
        ctx.restore();
      }
    }
  }

  function drawCardInteriorTexture(ctx, cardX, cardY, cardW, cardH, theme) {
    const type = theme.textureType || "matte_apple";

    if (type === "brushed_metal") {
      const pat = getOffscreenPattern(ctx, "brushed_titanium_v1", 240, 120, (pctx, pw, ph) => {
        let seed = 1337;
        const rand = () => {
          seed = (seed * 48271) % 2147483647;
          return (seed - 1) / 2147483646;
        };
        for (let y = 0; y < ph; y += 2) {
          const alpha = 0.012 + rand() * 0.026;
          pctx.fillStyle = rand() > 0.45 ? `rgba(255, 242, 198, ${alpha})` : `rgba(0, 0, 0, ${alpha * 1.4})`;
          pctx.fillRect(0, y, pw, 1);
        }
      });
      if (pat) {
        ctx.fillStyle = pat;
        ctx.fillRect(cardX, cardY, cardW, cardH);
      }
      // Anodized diagonal metallic sweep
      const sweep = ctx.createLinearGradient(cardX, cardY, cardX + cardW, cardY + cardH * 0.65);
      sweep.addColorStop(0, "rgba(255, 244, 200, 0.06)");
      sweep.addColorStop(0.38, "rgba(255, 244, 200, 0)");
      sweep.addColorStop(0.70, "rgba(229, 193, 88, 0.035)");
      sweep.addColorStop(1, "rgba(0, 0, 0, 0)");
      ctx.fillStyle = sweep;
      ctx.fillRect(cardX, cardY, cardW, cardH);
      return;
    }

    if (type === "carbon_weave") {
      // Authentic 2x2 diagonal twill carbon fiber micro-tile
      const pat = getOffscreenPattern(ctx, "carbon_twill_v1", 24, 24, (pctx) => {
        pctx.fillStyle = "#0D0F13";
        pctx.fillRect(0, 0, 24, 24);
        const cells = [
          [0, 0], [12, 0], [6, 6], [18, 6],
          [0, 12], [12, 12], [6, 18], [18, 18],
        ];
        cells.forEach(([cx, cy], idx) => {
          const g = pctx.createLinearGradient(cx, cy, cx + 10, cy + 5);
          if (idx % 2 === 0) {
            g.addColorStop(0, "rgba(255, 255, 255, 0.065)");
            g.addColorStop(1, "rgba(255, 255, 255, 0.01)");
          } else {
            g.addColorStop(0, "rgba(203, 213, 225, 0.045)");
            g.addColorStop(1, "rgba(0, 0, 0, 0.14)");
          }
          pctx.fillStyle = g;
          pctx.fillRect(cx, cy, 11, 5);
        });
      });
      if (pat) {
        ctx.fillStyle = pat;
        ctx.fillRect(cardX, cardY, cardW, cardH);
      }
      // Subtle platinum light band across carbon weave
      const sheen = ctx.createLinearGradient(cardX, cardY, cardX + cardW * 0.9, cardY + cardH * 0.6);
      sheen.addColorStop(0, "rgba(255, 255, 255, 0.06)");
      sheen.addColorStop(0.45, "rgba(255, 255, 255, 0)");
      sheen.addColorStop(1, "rgba(148, 163, 184, 0.03)");
      ctx.fillStyle = sheen;
      ctx.fillRect(cardX, cardY, cardW, cardH);
      return;
    }

    if (type === "sand_paper") {
      const grain = getOffscreenPattern(ctx, "sand_paper_card_v1", 128, 128, (pctx, pw, ph) => {
        let seed = 9001;
        const rand = () => {
          seed = (seed * 16807) % 2147483647;
          return (seed - 1) / 2147483646;
        };
        for (let i = 0; i < 520; i++) {
          const px = Math.floor(rand() * pw);
          const py = Math.floor(rand() * ph);
          pctx.fillStyle = rand() > 0.55 ? "rgba(110, 82, 54, 0.036)" : "rgba(255, 255, 255, 0.075)";
          pctx.fillRect(px, py, 1.5, 1.5);
        }
      });
      if (grain) {
        ctx.fillStyle = grain;
        ctx.fillRect(cardX, cardY, cardW, cardH);
      }
      return;
    }

    if (type === "emerald_classic") {
      // Classic understated diamond guilloché micro-pattern
      const pat = getOffscreenPattern(ctx, "emerald_guilloche_v1", 40, 40, (pctx) => {
        pctx.strokeStyle = "rgba(216, 185, 121, 0.045)";
        pctx.lineWidth = 1;
        pctx.beginPath();
        pctx.moveTo(20, 0);
        pctx.lineTo(40, 20);
        pctx.lineTo(20, 40);
        pctx.lineTo(0, 20);
        pctx.closePath();
        pctx.stroke();
      });
      if (pat) {
        ctx.fillStyle = pat;
        ctx.fillRect(cardX, cardY, cardW, cardH);
      }
      return;
    }

    if (type === "cyber_hud") {
      // Crisp 28px HUD micro-grid + glowing tactical corner notches
      ctx.strokeStyle = "rgba(0, 240, 255, 0.045)";
      ctx.lineWidth = 1;
      ctx.beginPath();
      for (let gx = cardX; gx <= cardX + cardW; gx += 32) {
        ctx.moveTo(gx, cardY);
        ctx.lineTo(gx, cardY + cardH);
      }
      for (let gy = cardY; gy <= cardY + cardH; gy += 32) {
        ctx.moveTo(cardX, gy);
        ctx.lineTo(cardX + cardW, gy);
      }
      ctx.stroke();

      // Glowing corner HUD brackets inside card
      ctx.save();
      ctx.strokeStyle = "rgba(0, 240, 255, 0.65)";
      ctx.lineWidth = 3;
      const m = 24;
      const len = 34;
      const corners = [
        [[cardX + m, cardY + m + len], [cardX + m, cardY + m], [cardX + m + len, cardY + m]],
        [[cardX + cardW - m - len, cardY + m], [cardX + cardW - m, cardY + m], [cardX + cardW - m, cardY + m + len]],
        [[cardX + m, cardY + cardH - m - len], [cardX + m, cardY + cardH - m], [cardX + m + len, cardY + cardH - m]],
        [[cardX + cardW - m - len, cardY + cardH - m], [cardX + cardW - m, cardY + cardH - m], [cardX + cardW - m, cardY + cardH - m - len]],
      ];
      corners.forEach((pts) => {
        ctx.beginPath();
        ctx.moveTo(pts[0][0], pts[0][1]);
        ctx.lineTo(pts[1][0], pts[1][1]);
        ctx.lineTo(pts[2][0], pts[2][1]);
        ctx.stroke();
      });
      ctx.restore();
      return;
    }

    if (type === "y2k_grid") {
      const sheen = ctx.createLinearGradient(cardX, cardY, cardX + cardW, cardY + cardH * 0.55);
      sheen.addColorStop(0, "rgba(226, 232, 240, 0.06)");
      sheen.addColorStop(0.35, "rgba(163, 230, 53, 0.035)");
      sheen.addColorStop(0.65, "rgba(255, 255, 255, 0)");
      sheen.addColorStop(1, "rgba(226, 232, 240, 0.03)");
      ctx.fillStyle = sheen;
      ctx.fillRect(cardX, cardY, cardW, cardH);
      return;
    }

    if (type === "pearl_iridescent" || type === "sky_clouds" || type === "rose_velvet" || type === "sunset_aura") {
      const silk = ctx.createLinearGradient(cardX, cardY, cardX + cardW * 0.85, cardY + cardH * 0.55);
      silk.addColorStop(0, theme.isLight ? "rgba(255, 255, 255, 0.52)" : "rgba(255, 255, 255, 0.06)");
      silk.addColorStop(0.45, "rgba(255, 255, 255, 0)");
      silk.addColorStop(1, "rgba(255, 255, 255, 0)");
      ctx.fillStyle = silk;
      ctx.fillRect(cardX, cardY, cardW, cardH);
    }
  }

  // ==========================================================================
  // STUDIO VECTOR ICONS & SPECULAR FLARES
  // ==========================================================================
  function drawCornerSpecularFlare(ctx, x, y, armLen, color) {
    if (!color || color === "transparent") return;
    ctx.save();
    const glow = ctx.createRadialGradient(x, y, 0, x, y, armLen * 1.15);
    glow.addColorStop(0, "rgba(255, 255, 255, 0.85)");
    glow.addColorStop(0.38, "rgba(255, 255, 255, 0.24)");
    glow.addColorStop(1, "rgba(255, 255, 255, 0)");
    ctx.fillStyle = glow;
    ctx.beginPath();
    ctx.arc(x, y, armLen * 1.15, 0, Math.PI * 2);
    ctx.fill();

    const w = armLen * 0.14;
    ctx.fillStyle = color;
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
    const w = size * 0.94;
    const h = size * 0.64;
    ctx.fillStyle = fill || "#F5C451";
    ctx.beginPath();
    ctx.moveTo(-w * 0.48, h * 0.48);
    ctx.lineTo(-w * 0.56, -h * 0.22);
    ctx.lineTo(-w * 0.20, h * 0.08);
    ctx.lineTo(0, -h * 0.50);
    ctx.lineTo(w * 0.20, h * 0.08);
    ctx.lineTo(w * 0.56, -h * 0.22);
    ctx.lineTo(w * 0.48, h * 0.48);
    ctx.closePath();
    ctx.fill();
    // Crisp crown base bar
    roundedRectPath(ctx, -w * 0.46, h * 0.54, w * 0.92, Math.max(2.5, size * 0.11), 2);
    ctx.fill();
    ctx.restore();
  }

  function drawLayeredEnergyFlame(ctx, cx, cy, radius, palette) {
    const stops = Array.isArray(palette) && palette.length >= 3 ? palette : ["#FFF7CC", "#F59E0B", "#DC2626"];
    ctx.save();
    ctx.translate(cx, cy + radius * 0.04);
    const s = radius / 62;

    // Layer 1: Outer luminous aura flame
    const gOuter = ctx.createLinearGradient(0, -58 * s, 0, 50 * s);
    gOuter.addColorStop(0, stops[0]);
    gOuter.addColorStop(0.48, stops[1]);
    gOuter.addColorStop(1, stops[2]);
    ctx.fillStyle = gOuter;
    ctx.shadowColor = stops[1];
    ctx.shadowBlur = 22;
    ctx.beginPath();
    ctx.moveTo(0, -56 * s);
    ctx.bezierCurveTo(26 * s, -28 * s, 45 * s, -4 * s, 40 * s, 20 * s);
    ctx.bezierCurveTo(36 * s, 41 * s, 20 * s, 51 * s, 0, 51 * s);
    ctx.bezierCurveTo(-22 * s, 51 * s, -38 * s, 38 * s, -41 * s, 18 * s);
    ctx.bezierCurveTo(-43 * s, -1 * s, -28 * s, -17 * s, -15 * s, -30 * s);
    ctx.bezierCurveTo(-18 * s, -13 * s, -10 * s, -6 * s, -8 * s, -22 * s);
    ctx.bezierCurveTo(-4 * s, -39 * s, 0, -49 * s, 0, -56 * s);
    ctx.closePath();
    ctx.fill();

    // Layer 2: Mid-depth sculpted body
    ctx.shadowBlur = 0;
    const gMid = ctx.createLinearGradient(0, -30 * s, 0, 44 * s);
    gMid.addColorStop(0, "#FFFFFF");
    gMid.addColorStop(0.45, stops[0]);
    gMid.addColorStop(1, stops[1]);
    ctx.fillStyle = gMid;
    ctx.beginPath();
    ctx.moveTo(2 * s, -24 * s);
    ctx.bezierCurveTo(22 * s, -2 * s, 27 * s, 18 * s, 19 * s, 34 * s);
    ctx.bezierCurveTo(12 * s, 45 * s, -12 * s, 45 * s, -20 * s, 32 * s);
    ctx.bezierCurveTo(-24 * s, 17 * s, -12 * s, 1 * s, 2 * s, -24 * s);
    ctx.closePath();
    ctx.fill();

    // Layer 3: White-hot inner core
    ctx.fillStyle = "rgba(255, 255, 255, 0.88)";
    ctx.beginPath();
    ctx.moveTo(1 * s, -2 * s);
    ctx.bezierCurveTo(10 * s, 11 * s, 11 * s, 25 * s, 6 * s, 33 * s);
    ctx.bezierCurveTo(2 * s, 38 * s, -4 * s, 38 * s, -7 * s, 32 * s);
    ctx.bezierCurveTo(-10 * s, 24 * s, -6 * s, 11 * s, 1 * s, -2 * s);
    ctx.closePath();
    ctx.fill();
    ctx.restore();
  }

  function drawLayeredLocketEmblem(ctx, cx, cy, radius, palette) {
    const stops = Array.isArray(palette) && palette.length >= 3 ? palette : ["#FFF4C4", "#F5C451", "#B88A28"];
    ctx.save();
    ctx.translate(cx, cy + radius * 0.08);
    const s = radius / 58;

    // Layer 1: Sculpted 3D Heart Medallion
    const gHeart = ctx.createLinearGradient(-42 * s, -44 * s, 42 * s, 46 * s);
    gHeart.addColorStop(0, stops[0]);
    gHeart.addColorStop(0.50, stops[1]);
    gHeart.addColorStop(1, stops[2]);
    ctx.fillStyle = gHeart;
    ctx.shadowColor = stops[1];
    ctx.shadowBlur = 22;
    ctx.beginPath();
    ctx.moveTo(0, 42 * s);
    ctx.bezierCurveTo(-48 * s, 14 * s, -54 * s, -32 * s, -22 * s, -39 * s);
    ctx.bezierCurveTo(-6 * s, -42 * s, 0, -28 * s, 0, -21 * s);
    ctx.bezierCurveTo(0, -28 * s, 6 * s, -42 * s, 22 * s, -39 * s);
    ctx.bezierCurveTo(54 * s, -32 * s, 48 * s, 14 * s, 0, 42 * s);
    ctx.closePath();
    ctx.fill();

    // Layer 2: Soft upper specular glass highlight
    ctx.shadowBlur = 0;
    ctx.fillStyle = "rgba(255, 255, 255, 0.42)";
    ctx.beginPath();
    ctx.ellipse(-18 * s, -16 * s, 12 * s, 6.5 * s, -0.58, 0, Math.PI * 2);
    ctx.fill();

    // Layer 3: Crisp metallic crown resting cleanly inside heart center
    drawVectorCrown(ctx, 0, 2 * s, 30 * s, "rgba(255, 255, 255, 0.92)");
    ctx.restore();
  }

  // ==========================================================================
  // CRISP INTEGER-SNAPPED VECTOR QR FRAME (152x152 MATRIX + 14px QUIET-ZONE)
  // ==========================================================================
  function drawQrPassTile(ctx, qrMatrix, x, y, tileSize, theme) {
    const qf = theme.qrFrame;
    const radius = 20;

    // Soft elevation shadow behind white QR pass tile
    ctx.save();
    ctx.shadowColor = theme.isLight ? "rgba(17, 17, 17, 0.08)" : "rgba(0, 0, 0, 0.34)";
    ctx.shadowBlur = theme.isLight ? 14 : 20;
    ctx.shadowOffsetY = 5;
    roundedRectPath(ctx, x, y, tileSize, tileSize, radius);
    ctx.fillStyle = qf.tileBg || "#FFFFFF";
    ctx.fill();
    ctx.restore();

    // Mandatory crisp hairline border on light themes: 1px solid rgba(17,17,17,0.12)
    roundedRectPath(ctx, x, y, tileSize, tileSize, radius);
    ctx.lineWidth = theme.isLight ? 1.5 : 1.5;
    ctx.strokeStyle = theme.isLight ? "rgba(17, 17, 17, 0.12)" : (qf.tileBorder || "rgba(255, 255, 255, 0.24)");
    ctx.stroke();

    if (!Array.isArray(qrMatrix) || !qrMatrix.length) return;
    const n = qrMatrix.length; // 25 modules
    // Enforce >= 14px quiet-zone & crisp integer pixel cell size (6px * 25 = 150px inside 180px tile -> 15px quiet-zone!)
    const targetInner = tileSize - 28; // 14px quiet-zone each side
    const cell = Math.max(4, Math.floor(targetInner / n));
    const matrixPx = cell * n;
    const offsetX = Math.round(x + (tileSize - matrixPx) / 2);
    const offsetY = Math.round(y + (tileSize - matrixPx) / 2);

    ctx.save();
    ctx.fillStyle = qf.fg || "#111111";
    for (let r = 0; r < n; r++) {
      for (let c = 0; c < n; c++) {
        if (qrMatrix[r][c]) {
          ctx.fillRect(offsetX + c * cell, offsetY + r * cell, cell, cell);
        }
      }
    }
    ctx.restore();
  }

  // ==========================================================================
  // CORE COLLECTOR CARD RENDERER (9:16 1080x1920 & 1:1 1080x1080)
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
      document.fonts.ready
        .then(function () {
          if (gLastRenderArgs && gLastRenderArgs.canvas && gLastRenderArgs.canvas.isConnected) {
            render(gLastRenderArgs.canvas, gLastRenderArgs.state, gLastRenderArgs.opts);
          }
        })
        .catch(function () {});
    }

    const isSquare = state.ratio === "square" || state.ratio === "1:1";
    const W = 1080;
    const H = isSquare ? 1080 : 1920;
    const aspectAttr = isSquare ? "1:1" : "9:16";

    if (canvas.width !== W) canvas.width = W;
    if (canvas.height !== H) canvas.height = H;
    canvas.setAttribute("data-aspect-ratio", aspectAttr);
    const stageEl = canvas.closest ? canvas.closest(".share-card-preview-stage") : null;
    if (stageEl) stageEl.setAttribute("data-aspect-ratio", aspectAttr);

    const skinKey = resolveSkinKey(state.skin || state.theme);
    const theme = resolveTheme(skinKey);
    const modeIsHotlike = state.mode !== "locket";
    const siteUrl = String(opts.siteUrl || BRAND_LABEL.siteUrl);
    const siteHost = String(opts.siteHost || BRAND_LABEL.siteHost);

    ctx.save();
    ctx.imageSmoothingEnabled = true;
    try {
      ctx.imageSmoothingQuality = "high";
    } catch (_) {}

    // ------------------------------------------------------------------
    // 1. STUDIO BACKDROP + AMBIENT ORBS + MATERIAL TEXTURE
    // ------------------------------------------------------------------
    ctx.fillStyle = buildLinearGrad(ctx, 0, 0, W, H, theme.bgStops);
    ctx.fillRect(0, 0, W, H);

    (theme.orbs || []).forEach((orb) => {
      const ox = orb.x * W;
      const oy = orb.y * H;
      const orad = orb.r * W;
      const rg = ctx.createRadialGradient(ox, oy, 0, ox, oy, orad);
      rg.addColorStop(0, orb.color);
      rg.addColorStop(1, "rgba(0, 0, 0, 0)");
      ctx.fillStyle = rg;
      ctx.fillRect(0, 0, W, H);
    });

    drawBackdropTexture(ctx, W, H, theme, isSquare);

    // ------------------------------------------------------------------
    // 2. MAIN CARD BODY — 928px WIDE (x = 76, 86% WIDTH), SQUIRCLE r = 56
    //    3-TIER DEEP SHADOW + DOUBLE METALLIC STROKE + INNER SPECULAR
    // ------------------------------------------------------------------
    const cardW = 928;
    const cardX = 76;
    const cardY = isSquare ? 40 : 76;
    const cardH = H - cardY * 2; // 1768 (9:16) | 1000 (1:1)
    const cardR = 56;

    const cardFillGrad = buildLinearGrad(
      ctx,
      cardX,
      cardY,
      cardX + cardW,
      cardY + cardH,
      [theme.cardSurface.top, theme.cardSurface.bottom]
    );

    const shadows = theme.isLight
      ? [
          { blur: 68, y: 28, col: "rgba(15, 23, 42, 0.11)" },
          { blur: 24, y: 10, col: "rgba(15, 23, 42, 0.07)" },
          { blur: 6, y: 2, col: "rgba(15, 23, 42, 0.05)" },
        ]
      : [
          { blur: 84, y: 38, col: "rgba(0, 0, 0, 0.64)" },
          { blur: 32, y: 14, col: "rgba(0, 0, 0, 0.44)" },
          { blur: 10, y: 4, col: "rgba(0, 0, 0, 0.30)" },
        ];

    shadows.forEach((sh) => {
      ctx.save();
      ctx.shadowColor = sh.col;
      ctx.shadowBlur = sh.blur;
      ctx.shadowOffsetY = sh.y;
      squircleRectPath(ctx, cardX, cardY, cardW, cardH, cardR);
      ctx.fillStyle = cardFillGrad;
      ctx.fill();
      ctx.restore();
    });

    // Clip interior & paint material texture
    ctx.save();
    squircleRectPath(ctx, cardX, cardY, cardW, cardH, cardR);
    ctx.clip();
    drawCardInteriorTexture(ctx, cardX, cardY, cardW, cardH, theme);
    ctx.restore();

    // Outer metallic stroke (1.5px minimalist / 2.0-2.2px luxury-foil)
    const mb = theme.metallicBorder;
    const rimGrad = buildLinearGrad(ctx, cardX, cardY, cardX + cardW, cardY + cardH, mb.stops);
    squircleRectPath(ctx, cardX, cardY, cardW, cardH, cardR);
    ctx.lineWidth = mb.width || 1.5;
    ctx.strokeStyle = rimGrad;
    ctx.stroke();

    // 1px Inner specular highlight rim
    squircleRectPath(ctx, cardX + 2.5, cardY + 2.5, cardW - 5, cardH - 5, cardR - 2.5);
    ctx.lineWidth = 1;
    ctx.strokeStyle = mb.innerSpecular || "rgba(255, 255, 255, 0.14)";
    ctx.stroke();

    // Refined top-edge catchlight bar
    if (mb.topCatchlight) {
      ctx.save();
      const topBarLight = ctx.createLinearGradient(cardX + 140, cardY, cardX + cardW - 140, cardY);
      topBarLight.addColorStop(0, "rgba(255, 255, 255, 0)");
      topBarLight.addColorStop(0.5, mb.topCatchlight);
      topBarLight.addColorStop(1, "rgba(255, 255, 255, 0)");
      ctx.strokeStyle = topBarLight;
      ctx.lineWidth = 1.5;
      ctx.beginPath();
      ctx.moveTo(cardX + 140, cardY + 2);
      ctx.lineTo(cardX + cardW - 140, cardY + 2);
      ctx.stroke();
      ctx.restore();
    }

    // Subtle specular corner flares ONLY on Luxury / Exclusive / Cyber / Y2K
    if (mb.cornerFlare) {
      drawCornerSpecularFlare(ctx, cardX + 28, cardY + 28, isSquare ? 22 : 28, mb.flareColor);
      drawCornerSpecularFlare(ctx, cardX + cardW - 28, cardY + cardH - 28, isSquare ? 18 : 22, mb.flareColor);
    }

    // ------------------------------------------------------------------
    // 3. HEADER BAR — BRAND PILL (LEFT) & GLOWING ONLINE PILL (RIGHT)
    // ------------------------------------------------------------------
    const innerPad = isSquare ? 44 : 48;
    const innerX = cardX + innerPad;
    const innerW = cardW - innerPad * 2; // 832 (9:16) | 840 (1:1)
    const topBarY = cardY + (isSquare ? 34 : 56);
    const pillH = isSquare ? 46 : 56;
    const headerFontPx = isSquare ? 19 : 23;

    const leftBrandText = modeIsHotlike
      ? String(opts.brandLabelHotlike || BRAND_LABEL.hotlike)
      : String(opts.brandLabelLocket || BRAND_LABEL.locket);

    setLetterSpacingSafe(ctx, 0.9);
    ctx.font = `600 ${headerFontPx}px ${FONT_SANS}`;
    const leftPillW = Math.min(innerW * 0.62, Math.ceil(ctx.measureText(leftBrandText).width + (isSquare ? 44 : 54)));
    setLetterSpacingSafe(ctx, 0);

    roundedRectPath(ctx, innerX, topBarY, leftPillW, pillH, pillH / 2);
    ctx.fillStyle = theme.brandPill.bg;
    ctx.fill();
    ctx.lineWidth = 1.5;
    ctx.strokeStyle = theme.brandPill.border;
    ctx.stroke();

    ctx.fillStyle = theme.brandPill.text;
    ctx.textAlign = "left";
    ctx.textBaseline = "middle";
    drawAutoFitText(
      ctx,
      leftBrandText,
      innerX + (isSquare ? 22 : 26),
      topBarY + pillH / 2 + 1,
      leftPillW - (isSquare ? 40 : 48),
      headerFontPx,
      15,
      "600",
      FONT_SANS,
      0.9
    );

    const hlState = state.hotlike || {};
    const lkState = state.locket || {};
    let statusLabel = "ĐANG ONLINE";
    let statusDot = "#10B981";
    let statusDotGlow = "rgba(16, 185, 129, 0.55)";
    if (modeIsHotlike) {
      const isOn = hlState.isOnline !== false;
      statusLabel = isOn ? "ĐANG ONLINE" : "NGOẠI TUYẾN";
      statusDot = isOn ? "#10B981" : "#94A3B8";
      statusDotGlow = isOn ? "rgba(16, 185, 129, 0.55)" : "rgba(148, 163, 184, 0.30)";
    } else {
      const hasGold = lkState.hasGold !== false;
      statusLabel = hasGold ? "ĐANG ONLINE" : "PROFILE VIP";
      statusDot = hasGold ? "#10B981" : "#38BDF8";
      statusDotGlow = hasGold ? "rgba(16, 185, 129, 0.55)" : "rgba(56, 189, 248, 0.45)";
    }

    setLetterSpacingSafe(ctx, 0.8);
    ctx.font = `600 ${headerFontPx}px ${FONT_SANS}`;
    const rightPillW = Math.min(innerW * 0.36, Math.ceil(ctx.measureText(statusLabel).width + (isSquare ? 58 : 70)));
    setLetterSpacingSafe(ctx, 0);
    const rightPillX = innerX + innerW - rightPillW;

    roundedRectPath(ctx, rightPillX, topBarY, rightPillW, pillH, pillH / 2);
    ctx.fillStyle = theme.statusPill.bg;
    ctx.fill();
    ctx.lineWidth = 1.5;
    ctx.strokeStyle = theme.statusPill.border;
    ctx.stroke();

    // Glowing emerald status dot
    const dotCx = rightPillX + (isSquare ? 24 : 28);
    const dotCy = topBarY + pillH / 2;
    const dotHalo = ctx.createRadialGradient(dotCx, dotCy, 2, dotCx, dotCy, 15);
    dotHalo.addColorStop(0, statusDotGlow);
    dotHalo.addColorStop(1, "rgba(16, 185, 129, 0)");
    ctx.fillStyle = dotHalo;
    ctx.beginPath();
    ctx.arc(dotCx, dotCy, 15, 0, Math.PI * 2);
    ctx.fill();

    ctx.fillStyle = statusDot;
    ctx.beginPath();
    ctx.arc(dotCx, dotCy, isSquare ? 6 : 7, 0, Math.PI * 2);
    ctx.fill();

    ctx.fillStyle = theme.statusPill.text;
    ctx.textAlign = "left";
    drawAutoFitText(
      ctx,
      statusLabel,
      rightPillX + (isSquare ? 40 : 46),
      dotCy + 1,
      rightPillW - (isSquare ? 52 : 62),
      headerFontPx,
      14,
      "600",
      FONT_SANS,
      0.8
    );

    // ------------------------------------------------------------------
    // 4. CENTERPIECE AVATAR / 3D EMBLEM (232px 9:16 | 156px 1:1) + BADGE
    // ------------------------------------------------------------------
    const cx = W / 2;
    const avatarR = isSquare ? 78 : 116; // Exact 156px / 232px diameter
    const avatarY = isSquare ? (cardY + 176) : (cardY + 354);
    const halo = theme.avatarHalo;

    // Halo Ring 1: Outer atmospheric radial bloom
    const bloomR = avatarR + (isSquare ? 34 : 52);
    const bloomGrad = ctx.createRadialGradient(cx, avatarY, avatarR * 0.65, cx, avatarY, bloomR);
    bloomGrad.addColorStop(0, halo.bloom[0]);
    bloomGrad.addColorStop(0.55, halo.bloom[1]);
    bloomGrad.addColorStop(1, "rgba(0, 0, 0, 0)");
    ctx.fillStyle = bloomGrad;
    ctx.beginPath();
    ctx.arc(cx, avatarY, bloomR, 0, Math.PI * 2);
    ctx.fill();

    // Halo Ring 2: Metallic concentric outer ring
    ctx.save();
    ctx.beginPath();
    ctx.arc(cx, avatarY, avatarR + (isSquare ? 14 : 20), 0, Math.PI * 2);
    ctx.lineWidth = isSquare ? 2.5 : 3.5;
    ctx.strokeStyle = buildLinearGrad(ctx, cx - avatarR, avatarY - avatarR, cx + avatarR, avatarY + avatarR, halo.outerRing);
    ctx.stroke();

    // Halo Ring 3: Precision inner hairline ring
    ctx.beginPath();
    ctx.arc(cx, avatarY, avatarR + (isSquare ? 6 : 9), 0, Math.PI * 2);
    ctx.lineWidth = 1.5;
    ctx.strokeStyle = halo.innerRing;
    ctx.stroke();
    ctx.restore();

    // Circular Avatar Clip or Sculpted 3D Vector Emblem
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
      ctx.fillStyle = buildLinearGrad(ctx, cx - avatarR, avatarY - avatarR, cx + avatarR, avatarY + avatarR, halo.crestGrad);
      ctx.fillRect(cx - avatarR, avatarY - avatarR, avatarR * 2, avatarR * 2);

      // Sculpted studio dome lighting (prevents flat circle look)
      const dome = ctx.createRadialGradient(
        cx - avatarR * 0.30,
        avatarY - avatarR * 0.34,
        avatarR * 0.06,
        cx,
        avatarY,
        avatarR
      );
      dome.addColorStop(0, "rgba(255, 255, 255, 0.32)");
      dome.addColorStop(0.52, "rgba(255, 255, 255, 0.04)");
      dome.addColorStop(1, "rgba(0, 0, 0, 0.28)");
      ctx.fillStyle = dome;
      ctx.fillRect(cx - avatarR, avatarY - avatarR, avatarR * 2, avatarR * 2);

      if (modeIsHotlike) {
        drawLayeredEnergyFlame(ctx, cx, avatarY, avatarR * 0.68, halo.flameStops);
      } else {
        drawLayeredLocketEmblem(ctx, cx, avatarY, avatarR * 0.68, halo.heartStops);
      }
    }
    ctx.restore();

    // Crisp metallic border around avatar circumference
    ctx.save();
    ctx.beginPath();
    ctx.arc(cx, avatarY, avatarR, 0, Math.PI * 2);
    ctx.lineWidth = isSquare ? 2.5 : 3;
    ctx.strokeStyle = buildLinearGrad(ctx, cx - avatarR, avatarY - avatarR, cx + avatarR, avatarY + avatarR, halo.outerRing);
    ctx.stroke();
    ctx.restore();

    // Embossed Collector Title Badge anchored directly at foot of avatar ring
    const rank = getHotlikeRankTier(hlState.currentHot);
    const titleBadgeText = modeIsHotlike
      ? rank.title.toUpperCase()
      : (lkState.hasGold !== false ? "LOCKET GOLD VIP" : "LOCKET MEMBER VIP");
    const badgeH = isSquare ? 44 : 58;
    const badgeFontPx = isSquare ? 19 : 24;
    const badgeY = avatarY + avatarR - (isSquare ? 14 : 18);

    setLetterSpacingSafe(ctx, 1.0);
    ctx.font = `700 ${badgeFontPx}px ${FONT_SANS}`;
    const badgeW = Math.min(innerW - 32, Math.ceil(ctx.measureText(titleBadgeText).width + (isSquare ? 82 : 104)));
    setLetterSpacingSafe(ctx, 0);
    const badgeX = cx - badgeW / 2;

    ctx.save();
    ctx.shadowColor = theme.badge.shadow;
    ctx.shadowBlur = 20;
    ctx.shadowOffsetY = 8;
    roundedRectPath(ctx, badgeX, badgeY, badgeW, badgeH, badgeH / 2);
    ctx.fillStyle = buildLinearGrad(ctx, badgeX, badgeY, badgeX, badgeY + badgeH, [theme.badge.bgTop, theme.badge.bgBottom]);
    ctx.fill();
    ctx.restore();

    roundedRectPath(ctx, badgeX, badgeY, badgeW, badgeH, badgeH / 2);
    ctx.lineWidth = 2;
    ctx.strokeStyle = theme.badge.border;
    ctx.stroke();

    // Subtle top bevel inside embossed badge
    roundedRectPath(ctx, badgeX + 2, badgeY + 2, badgeW - 4, badgeH - 4, (badgeH - 4) / 2);
    ctx.lineWidth = 1;
    ctx.strokeStyle = "rgba(255, 255, 255, 0.16)";
    ctx.stroke();

    drawVectorCrown(ctx, badgeX + (isSquare ? 28 : 34), badgeY + badgeH / 2, isSquare ? 19 : 24, theme.badge.icon);
    ctx.fillStyle = theme.badge.text;
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    drawAutoFitText(
      ctx,
      titleBadgeText,
      cx + (isSquare ? 12 : 14),
      badgeY + badgeH / 2 + 1,
      badgeW - (isSquare ? 72 : 88),
      badgeFontPx,
      14,
      "700",
      FONT_SANS,
      1.0
    );

    // ------------------------------------------------------------------
    // 5. DISPLAY NAME (58px Bold 9:16 | 44px Bold 1:1 — autoFitText 800px)
    // ------------------------------------------------------------------
    const displayName = modeIsHotlike
      ? String(hlState.playerName || "DTHub • Liên Quân VIP").trim()
      : String(lkState.displayName || lkState.username || "DTHub VIP").trim();
    const nameY = isSquare ? (badgeY + badgeH + 44) : (badgeY + badgeH + 74);

    ctx.fillStyle = theme.textPrimary;
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    drawAutoFitText(
      ctx,
      displayName,
      cx,
      nameY,
      800,
      isSquare ? 44 : 58,
      34,
      "700",
      FONT_DISPLAY
    );

    // ------------------------------------------------------------------
    // 6. HERO VAULT BOX (116px ExtraBold 9:16 | 84px ExtraBold 1:1)
    // ------------------------------------------------------------------
    const vaultR = isSquare ? 30 : 36;
    const vaultY = isSquare ? (cardY + 374) : (cardY + 694);
    const vaultH = isSquare ? 228 : 426;

    roundedRectPath(ctx, innerX, vaultY, innerW, vaultH, vaultR);
    ctx.fillStyle = buildLinearGrad(ctx, innerX, vaultY, innerX, vaultY + vaultH, [theme.vaultBox.fillTop, theme.vaultBox.fillBottom]);
    ctx.fill();
    ctx.lineWidth = 1.5;
    ctx.strokeStyle = theme.vaultBox.border;
    ctx.stroke();

    // Subtle recessed top edge depth
    ctx.save();
    roundedRectPath(ctx, innerX + 1.5, vaultY + 1.5, innerW - 3, vaultH - 3, vaultR - 1.5);
    ctx.clip();
    const inset = ctx.createLinearGradient(0, vaultY, 0, vaultY + 28);
    inset.addColorStop(0, theme.vaultBox.insetShadow);
    inset.addColorStop(1, "rgba(0, 0, 0, 0)");
    ctx.fillStyle = inset;
    ctx.fillRect(innerX, vaultY, innerW, 28);
    ctx.restore();

    // Vault Top Label (24px SemiBold 9:16 | 20px SemiBold 1:1)
    const vaultLabel = modeIsHotlike ? "TỔNG ĐỘ HOT HIỆN TẠI" : "TRẠNG THÁI TÀI KHOẢN";
    ctx.fillStyle = theme.textMuted;
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    drawAutoFitText(
      ctx,
      vaultLabel,
      cx,
      vaultY + (isSquare ? 38 : 68),
      innerW - 60,
      isSquare ? 20 : 24,
      16,
      "600",
      FONT_SANS,
      2.2
    );

    // Giant Center Hero Metric (Round 0 via FONT_DISPLAY, ExtraBold 800)
    const heroValueText = modeIsHotlike
      ? formatNumberVi(hlState.currentHot)
      : (lkState.hasGold !== false ? "LOCKET GOLD" : "THÀNH VIÊN");
    const heroY = vaultY + (isSquare ? 116 : 206);
    const heroMaxPx = modeIsHotlike ? (isSquare ? 84 : 116) : (isSquare ? 62 : 84);
    const heroMinPx = modeIsHotlike ? 48 : 38;

    const scoreGrad = buildLinearGrad(
      ctx,
      innerX + 90,
      vaultY + 32,
      innerX + innerW - 90,
      vaultY + vaultH - 28,
      theme.scoreGradient.stops
    );
    ctx.save();
    if (theme.scoreGradient.glow) {
      ctx.shadowColor = theme.scoreGradient.glow;
      ctx.shadowBlur = 24;
    }
    ctx.fillStyle = scoreGrad;
    drawAutoFitText(
      ctx,
      heroValueText,
      cx,
      heroY,
      innerW - 64,
      heroMaxPx,
      heroMinPx,
      "800",
      FONT_DISPLAY
    );
    ctx.restore();

    // Sub-line spaced clearly >= 24px below hero metric (28px Medium 9:16 | 23px Medium 1:1)
    const cleanLkUser = String(lkState.username || "dth206").replace(/^@+/, "");
    const subLineText = modeIsHotlike
      ? `UID: ${hlState.uid || "---"}${hlState.postCount != null && hlState.postCount !== "" ? `  •  ${hlState.postCount} bài viết` : "  •  Liên Quân Mobile"}`
      : `@${cleanLkUser}  •  locket.cam/${cleanLkUser}`;
    const subLineY = vaultY + (isSquare ? 194 : 344);

    ctx.fillStyle = theme.textSecondary;
    drawAutoFitText(
      ctx,
      subLineText,
      cx,
      subLineY,
      innerW - 64,
      isSquare ? 23 : 28,
      17,
      "500",
      FONT_SANS
    );

    // ------------------------------------------------------------------
    // 7. TWO SYMMETRICAL INFO TILES (gap = 24px)
    // ------------------------------------------------------------------
    const statsGap = 24;
    const statsY = isSquare ? (cardY + 624) : (cardY + 1168);
    const statsH = isSquare ? 114 : 184;
    const colW = (innerW - statsGap) / 2;

    const statCards = modeIsHotlike
      ? [
          { label: "XẾP HẠNG SẢNH", value: rank.tag },
          { label: "XÁC THỰC HỆ THỐNG", value: hlState.isSample ? "MẪU XEM TRƯỚC" : "CHÍNH CHỦ VIP" },
        ]
      : [
          { label: "XẾP HẠNG SẢNH", value: lkState.hasGold !== false ? "GOLD VĨNH VIỄN" : "MEMBER VIP" },
          { label: "XÁC THỰC HỆ THỐNG", value: lkState.isSample ? "MẪU XEM TRƯỚC" : "CHÍNH CHỦ VIP" },
        ];

    statCards.forEach((sc, idx) => {
      const sx = innerX + idx * (colW + statsGap);
      roundedRectPath(ctx, sx, statsY, colW, statsH, isSquare ? 24 : 28);
      ctx.fillStyle = theme.statBox.fill;
      ctx.fill();
      ctx.lineWidth = 1.5;
      ctx.strokeStyle = theme.statBox.border;
      ctx.stroke();

      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      ctx.fillStyle = theme.statBox.labelColor;
      drawAutoFitText(
        ctx,
        sc.label,
        sx + colW / 2,
        statsY + (isSquare ? 36 : 56),
        colW - 28,
        isSquare ? 18 : 21,
        14,
        "500",
        FONT_SANS,
        1.1
      );

      ctx.fillStyle = theme.statBox.valueColor;
      drawAutoFitText(
        ctx,
        sc.value,
        sx + colW / 2,
        statsY + (isSquare ? 80 : 122),
        colW - 28,
        isSquare ? 25 : 30,
        18,
        "700",
        FONT_DISPLAY
      );
    });

    // ------------------------------------------------------------------
    // 8. FOOTER QR PASS (LEFT INFO + RIGHT 152x152 QR IN 180x180 WHITE TILE)
    // ------------------------------------------------------------------
    const footerH = isSquare ? 204 : 244;
    const footerY = cardY + cardH - footerH - (isSquare ? 34 : 52);

    roundedRectPath(ctx, innerX, footerY, innerW, footerH, isSquare ? 28 : 34);
    ctx.fillStyle = theme.qrFrame.footerFill;
    ctx.fill();
    ctx.lineWidth = 1.5;
    ctx.strokeStyle = theme.qrFrame.footerBorder;
    ctx.stroke();

    // 180x180 white rounded tile = 150-152px crisp vector QR + 14-15px quiet-zone on all sides
    const qrTileSize = 180;
    const qrX = innerX + innerW - qrTileSize - (isSquare ? 18 : 32);
    const qrY = footerY + Math.round((footerH - qrTileSize) / 2);

    let qrMatrix = opts.qrMatrix || null;
    if (!qrMatrix) {
      if (!gCachedQrMatrix || gCachedQrUrl !== siteUrl) {
        gCachedQrUrl = siteUrl;
        gCachedQrMatrix = buildQrV2LMatrix(siteUrl);
      }
      qrMatrix = gCachedQrMatrix;
    }
    drawQrPassTile(ctx, qrMatrix, qrX, qrY, qrTileSize, theme);

    const fTextX = innerX + (isSquare ? 28 : 34);
    const fTextMaxW = qrX - fTextX - 24;
    ctx.textAlign = "left";
    ctx.textBaseline = "middle";

    // Line 1: QUÉT QR TẠO THẺ MIỄN PHÍ (21px SemiBold)
    ctx.fillStyle = theme.qrFrame.headlineColor;
    drawAutoFitText(
      ctx,
      String(opts.qrHeadline || BRAND_LABEL.qrHeadline),
      fTextX,
      footerY + footerH * 0.27,
      fTextMaxW,
      isSquare ? 19 : 21,
      15,
      "600",
      FONT_SANS,
      1.1
    );

    // Line 2: dth206.vercel.app (32px Bold)
    ctx.fillStyle = theme.qrFrame.domainColor;
    drawAutoFitText(
      ctx,
      siteHost,
      fTextX,
      footerY + footerH * 0.54,
      fTextMaxW,
      isSquare ? 30 : 34,
      22,
      "700",
      FONT_DISPLAY
    );

    // Line 3: Service descriptor (22px Medium)
    ctx.fillStyle = theme.qrFrame.subColor;
    drawAutoFitText(
      ctx,
      String(opts.footerSub || BRAND_LABEL.footerSub),
      fTextX,
      footerY + footerH * 0.79,
      fTextMaxW,
      isSquare ? 20 : 22,
      15,
      "500",
      FONT_SANS
    );

    ctx.restore();
    return true;
  }

  async function renderAsync(canvasEl, stateInput, options) {
    try {
      if (typeof document !== "undefined" && document.fonts) {
        await Promise.race([
          Promise.all([
            document.fonts.ready,
            document.fonts.load(`700 58px ${FONT_DISPLAY}`).catch(() => {}),
            document.fonts.load(`800 116px ${FONT_DISPLAY}`).catch(() => {}),
            document.fonts.load(`600 24px ${FONT_SANS}`).catch(() => {}),
          ]),
          new Promise((resolve) => setTimeout(resolve, 900)),
        ]);
      }
    } catch (_) {}
    return render(canvasEl, stateInput, options);
  }

  global.DthShareCardRenderer = {
    render,
    renderAsync,
    BRAND_LABEL,
    autoFitText,
    resolveSkinKey,
    getHotlikeRankTier,
    formatNumberVi,
    buildQrV2LMatrix,
    get SKINS() {
      const api = getThemesApi();
      return api ? api.THEMES_BY_KEY : {};
    },
  };
})(typeof window !== "undefined" ? window : globalThis);
