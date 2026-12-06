/* ==========================================================================
   DTHub — Share Card Studio Theme Registry (14 Curated Collector Themes)
   4 Groups: Exclusive (4) • Minimalist (3) • Luxury (3) • Modern (4)
   Standardized 16-Token Palette per Theme for HTML5 2D Canvas Studio Engine
   Exports: window.DthShareCardThemes
   ========================================================================== */
(function (global) {
  "use strict";

  const GROUPS = [
    { key: "all", label: "Tất cả", shortLabel: "Tất cả" },
    { key: "exclusive", label: "Độc quyền", shortLabel: "Độc quyền" },
    { key: "minimalist", label: "Tối giản", shortLabel: "Tối giản" },
    { key: "luxury", label: "Luxury", shortLabel: "Luxury" },
    { key: "modern", label: "Trẻ trung", shortLabel: "Trẻ trung" },
  ];

  /**
   * Every theme exposes a uniform 16-token design contract:
   *  1. key / name / group           (identity & taxonomy)
   *  2. isLight                      (light vs dark contrast mode)
   *  3. swatch                       (representative swatch CSS background)
   *  4. textureType                  (procedural surface material pattern)
   *  5. bgStops                      (canvas backdrop gradient stops)
   *  6. orbs                         (ambient radial studio light clouds)
   *  7. cardSurface                  ({ top, bottom } main squircle fill)
   *  8. metallicBorder               ({ stops, width, innerSpecular, cornerFlare, flareColor })
   *  9. textPrimary                  (high-contrast headline & value ink)
   * 10. textSecondary                (UID / sub-meta crisp ink)
   * 11. textMuted                    (uppercase labels >= 4.5:1 WCAG AA)
   * 12. scoreGradient                ({ stops, glow } giant hero metric fill)
   * 13. badge                        ({ bgTop, bgBottom, border, text, icon, shadow } + brandPill)
   * 14. vaultBox                     ({ fillTop, fillBottom, border, insetShadow })
   * 15. statBox                      ({ fill, border, labelColor, valueColor })
   * 16. qrFrame                      ({ tileBg, tileBorder, fg, footerFill, footerBorder, headlineColor, domainColor, subColor })
   */
  const THEMES = [
    // ======================================================================
    // GROUP A — 4 EXCLUSIVE STUDIO ORIGINALS (Độc quyền)
    // ======================================================================
    {
      key: "titanium_gold",
      name: "Titanium Gold",
      group: "exclusive",
      isLight: false,
      swatch: "linear-gradient(135deg, #111114 0%, #27231C 45%, #E5C158 80%, #FFF2B2 100%)",
      textureType: "brushed_metal",
      bgStops: ["#0B0B0D", "#0E0E10", "#181613", "#0D0C0B"],
      orbs: [
        { x: 0.18, y: 0.12, r: 0.54, color: "rgba(229, 193, 88, 0.18)" },
        { x: 0.86, y: 0.28, r: 0.48, color: "rgba(184, 138, 40, 0.16)" },
        { x: 0.50, y: 0.88, r: 0.56, color: "rgba(255, 242, 178, 0.10)" },
      ],
      cardSurface: {
        top: "rgba(21, 20, 22, 0.94)",
        bottom: "rgba(16, 15, 13, 0.98)",
      },
      metallicBorder: {
        stops: ["#B88A28", "#E5C158", "#FFF2B2", "#D4AF37", "#9C7320", "#E5C158"],
        width: 2.2,
        innerSpecular: "rgba(255, 242, 178, 0.24)",
        topCatchlight: "rgba(255, 246, 204, 0.72)",
        cornerFlare: true,
        flareColor: "#FFF6CC",
      },
      textPrimary: "#F8F6F1",
      textSecondary: "#DCD5C7",
      textMuted: "#A89F8D",
      scoreGradient: {
        stops: ["#FFF5C2", "#E5C158", "#B88A28"],
        glow: "rgba(229, 193, 88, 0.28)",
      },
      badge: {
        bgTop: "#423112",
        bgBottom: "#231907",
        border: "#E5C158",
        text: "#FFF2B2",
        icon: "#F3D372",
        shadow: "rgba(229, 193, 88, 0.26)",
      },
      brandPill: {
        bg: "rgba(229, 193, 88, 0.13)",
        border: "rgba(229, 193, 88, 0.42)",
        text: "#F3D57C",
      },
      statusPill: {
        bg: "rgba(255, 255, 255, 0.05)",
        border: "rgba(255, 242, 178, 0.18)",
        text: "#F8F6F1",
      },
      vaultBox: {
        fillTop: "rgba(11, 10, 12, 0.80)",
        fillBottom: "rgba(24, 21, 16, 0.84)",
        border: "rgba(229, 193, 88, 0.24)",
        insetShadow: "rgba(0, 0, 0, 0.44)",
      },
      statBox: {
        fill: "rgba(27, 25, 22, 0.76)",
        border: "rgba(229, 193, 88, 0.18)",
        labelColor: "#A89F8D",
        valueColor: "#F8F6F1",
      },
      qrFrame: {
        tileBg: "#FFFFFF",
        tileBorder: "rgba(255, 242, 178, 0.25)",
        fg: "#12110E",
        footerFill: "rgba(24, 22, 18, 0.82)",
        footerBorder: "rgba(229, 193, 88, 0.28)",
        headlineColor: "#E5C158",
        domainColor: "#FAF8F3",
        subColor: "#B8B0A0",
      },
      avatarHalo: {
        bloom: ["rgba(229, 193, 88, 0.34)", "rgba(184, 138, 40, 0.12)"],
        outerRing: ["#FFF2B2", "#E5C158", "#B88A28"],
        innerRing: "rgba(255, 242, 178, 0.55)",
        crestGrad: ["#2D2518", "#18140E", "#0E0D0C"],
        flameStops: ["#FFF7CC", "#F5C451", "#C47D18"],
        heartStops: ["#FFF4C4", "#E5C158", "#B88A28"],
      },
    },

    {
      key: "holographic_pearl",
      name: "Holographic Pearl",
      group: "exclusive",
      isLight: true,
      swatch: "linear-gradient(135deg, #F6F7FB 0%, #C7E8FF 38%, #E4D4FF 70%, #FBCFE8 100%)",
      textureType: "pearl_iridescent",
      bgStops: ["#F6F7FB", "#EDF3FF", "#F8EFFA", "#EEF8FF"],
      orbs: [
        { x: 0.16, y: 0.14, r: 0.56, color: "rgba(125, 211, 252, 0.34)" },
        { x: 0.86, y: 0.22, r: 0.54, color: "rgba(196, 181, 253, 0.34)" },
        { x: 0.52, y: 0.86, r: 0.58, color: "rgba(249, 168, 212, 0.28)" },
      ],
      cardSurface: {
        top: "rgba(255, 255, 255, 0.92)",
        bottom: "rgba(248, 249, 255, 0.96)",
      },
      metallicBorder: {
        stops: ["#60A5FA", "#A78BFA", "#F472B6", "#38BDF8", "#818CF8"],
        width: 2.0,
        innerSpecular: "rgba(255, 255, 255, 0.96)",
        topCatchlight: "rgba(255, 255, 255, 0.98)",
        cornerFlare: true,
        flareColor: "#FFFFFF",
      },
      textPrimary: "#161822",
      textSecondary: "#32374C",
      textMuted: "#535A73",
      scoreGradient: {
        stops: ["#4F46E5", "#9333EA", "#DB2777"],
        glow: "rgba(99, 102, 241, 0.16)",
      },
      badge: {
        bgTop: "#1F2235",
        bgBottom: "#141624",
        border: "#A78BFA",
        text: "#F8FAFC",
        icon: "#FDE047",
        shadow: "rgba(79, 70, 229, 0.20)",
      },
      brandPill: {
        bg: "rgba(79, 70, 229, 0.09)",
        border: "rgba(79, 70, 229, 0.26)",
        text: "#4338CA",
      },
      statusPill: {
        bg: "rgba(241, 245, 255, 0.92)",
        border: "rgba(22, 24, 34, 0.10)",
        text: "#161822",
      },
      vaultBox: {
        fillTop: "rgba(243, 245, 255, 0.92)",
        fillBottom: "rgba(252, 245, 255, 0.92)",
        border: "rgba(79, 70, 229, 0.16)",
        insetShadow: "rgba(79, 70, 229, 0.05)",
      },
      statBox: {
        fill: "rgba(246, 247, 253, 0.94)",
        border: "rgba(22, 24, 34, 0.09)",
        labelColor: "#535A73",
        valueColor: "#161822",
      },
      qrFrame: {
        tileBg: "#FFFFFF",
        tileBorder: "rgba(17, 17, 17, 0.12)",
        fg: "#161822",
        footerFill: "rgba(246, 247, 253, 0.95)",
        footerBorder: "rgba(79, 70, 229, 0.16)",
        headlineColor: "#4F46E5",
        domainColor: "#161822",
        subColor: "#535A73",
      },
      avatarHalo: {
        bloom: ["rgba(125, 211, 252, 0.34)", "rgba(196, 181, 253, 0.22)"],
        outerRing: ["#38BDF8", "#818CF8", "#E879F9"],
        innerRing: "rgba(255, 255, 255, 0.95)",
        crestGrad: ["#4F46E5", "#7C3AED", "#DB2777"],
        flameStops: ["#FEF08A", "#FB923C", "#E11D48"],
        heartStops: ["#FFF1F2", "#F472B6", "#9333EA"],
      },
    },

    {
      key: "sakura_locket",
      name: "Sakura Locket",
      group: "exclusive",
      isLight: true,
      swatch: "linear-gradient(135deg, #FFF0F5 0%, #F8BBD0 46%, #D81B60 100%)",
      textureType: "sakura_bokeh",
      bgStops: ["#FFF0F5", "#FCE4EC", "#F3E5F5", "#FFF5F8"],
      orbs: [
        { x: 0.16, y: 0.16, r: 0.56, color: "rgba(244, 143, 177, 0.34)" },
        { x: 0.86, y: 0.24, r: 0.52, color: "rgba(206, 147, 216, 0.30)" },
        { x: 0.50, y: 0.88, r: 0.56, color: "rgba(255, 205, 210, 0.36)" },
      ],
      cardSurface: {
        top: "rgba(255, 252, 253, 0.90)",
        bottom: "rgba(255, 245, 249, 0.95)",
      },
      metallicBorder: {
        stops: ["#F48FB1", "#F06292", "#CE93D8", "#F8BBD0", "#EC407A"],
        width: 2.0,
        innerSpecular: "rgba(255, 255, 255, 0.92)",
        topCatchlight: "rgba(255, 255, 255, 0.96)",
        cornerFlare: true,
        flareColor: "#FFF5F8",
      },
      textPrimary: "#3B1D2A",
      textSecondary: "#5E2E43",
      textMuted: "#7D445E",
      scoreGradient: {
        stops: ["#D81B60", "#B51B75", "#8E24AA"],
        glow: "rgba(216, 27, 96, 0.15)",
      },
      badge: {
        bgTop: "#AD1457",
        bgBottom: "#6A1B4D",
        border: "#F8BBD0",
        text: "#FFF5F8",
        icon: "#FFE082",
        shadow: "rgba(216, 27, 96, 0.24)",
      },
      brandPill: {
        bg: "rgba(216, 27, 96, 0.09)",
        border: "rgba(216, 27, 96, 0.26)",
        text: "#AD1457",
      },
      statusPill: {
        bg: "rgba(255, 240, 245, 0.92)",
        border: "rgba(216, 27, 96, 0.16)",
        text: "#3B1D2A",
      },
      vaultBox: {
        fillTop: "rgba(255, 241, 246, 0.90)",
        fillBottom: "rgba(249, 238, 252, 0.92)",
        border: "rgba(216, 27, 96, 0.16)",
        insetShadow: "rgba(173, 20, 87, 0.05)",
      },
      statBox: {
        fill: "rgba(255, 247, 250, 0.94)",
        border: "rgba(216, 27, 96, 0.13)",
        labelColor: "#7D445E",
        valueColor: "#3B1D2A",
      },
      qrFrame: {
        tileBg: "#FFFFFF",
        tileBorder: "rgba(17, 17, 17, 0.12)",
        fg: "#3B1D2A",
        footerFill: "rgba(255, 246, 250, 0.96)",
        footerBorder: "rgba(216, 27, 96, 0.18)",
        headlineColor: "#C2185B",
        domainColor: "#3B1D2A",
        subColor: "#7D445E",
      },
      avatarHalo: {
        bloom: ["rgba(244, 114, 182, 0.34)", "rgba(192, 132, 252, 0.22)"],
        outerRing: ["#F472B6", "#E879F9", "#FB7185"],
        innerRing: "rgba(255, 255, 255, 0.94)",
        crestGrad: ["#EC407A", "#D81B60", "#8E24AA"],
        flameStops: ["#FFF3C4", "#FF8A65", "#D81B60"],
        heartStops: ["#FFE4EC", "#F472B6", "#D81B60"],
      },
    },

    {
      key: "arena_cyber",
      name: "Arena Cyber",
      group: "exclusive",
      isLight: false,
      swatch: "linear-gradient(135deg, #070B19 0%, #00F0FF 52%, #7C3AED 100%)",
      textureType: "cyber_hud",
      bgStops: ["#050814", "#070B19", "#0E1630", "#0F172A"],
      orbs: [
        { x: 0.14, y: 0.12, r: 0.56, color: "rgba(0, 240, 255, 0.22)" },
        { x: 0.88, y: 0.26, r: 0.52, color: "rgba(124, 58, 237, 0.26)" },
        { x: 0.48, y: 0.88, r: 0.56, color: "rgba(56, 189, 248, 0.16)" },
      ],
      cardSurface: {
        top: "rgba(10, 16, 36, 0.90)",
        bottom: "rgba(14, 19, 42, 0.95)",
      },
      metallicBorder: {
        stops: ["#00F0FF", "#38BDF8", "#7C3AED", "#C084FC", "#00F0FF"],
        width: 2.2,
        innerSpecular: "rgba(0, 240, 255, 0.24)",
        topCatchlight: "rgba(165, 243, 252, 0.78)",
        cornerFlare: true,
        flareColor: "#CCFBF1",
      },
      textPrimary: "#F8FAFC",
      textSecondary: "#CBD5E1",
      textMuted: "#94A3B8",
      scoreGradient: {
        stops: ["#67E8F9", "#00F0FF", "#A78BFA"],
        glow: "rgba(0, 240, 255, 0.34)",
      },
      badge: {
        bgTop: "#13294B",
        bgBottom: "#1E1445",
        border: "#00F0FF",
        text: "#E0F2FE",
        icon: "#38BDF8",
        shadow: "rgba(0, 240, 255, 0.28)",
      },
      brandPill: {
        bg: "rgba(0, 240, 255, 0.12)",
        border: "rgba(0, 240, 255, 0.42)",
        text: "#67E8F9",
      },
      statusPill: {
        bg: "rgba(15, 23, 42, 0.82)",
        border: "rgba(148, 163, 184, 0.24)",
        text: "#F8FAFC",
      },
      vaultBox: {
        fillTop: "rgba(6, 11, 26, 0.80)",
        fillBottom: "rgba(15, 20, 46, 0.84)",
        border: "rgba(0, 240, 255, 0.26)",
        insetShadow: "rgba(0, 0, 0, 0.46)",
      },
      statBox: {
        fill: "rgba(16, 24, 52, 0.76)",
        border: "rgba(124, 58, 237, 0.28)",
        labelColor: "#94A3B8",
        valueColor: "#F8FAFC",
      },
      qrFrame: {
        tileBg: "#FFFFFF",
        tileBorder: "rgba(0, 240, 255, 0.30)",
        fg: "#070B19",
        footerFill: "rgba(13, 21, 46, 0.84)",
        footerBorder: "rgba(0, 240, 255, 0.30)",
        headlineColor: "#38BDF8",
        domainColor: "#F8FAFC",
        subColor: "#94A3B8",
      },
      avatarHalo: {
        bloom: ["rgba(0, 240, 255, 0.36)", "rgba(124, 58, 237, 0.24)"],
        outerRing: ["#00F0FF", "#3B82F6", "#7C3AED"],
        innerRing: "rgba(165, 243, 252, 0.65)",
        crestGrad: ["#0284C7", "#4F46E5", "#7C3AED"],
        flameStops: ["#A5F3FC", "#38BDF8", "#7C3AED"],
        heartStops: ["#E0F2FE", "#38BDF8", "#A855F7"],
      },
    },

    // ======================================================================
    // GROUP B — MINIMALIST (Tối giản — Chuẩn Apple Wallet & Tạp Chí Thụy Sĩ)
    // ======================================================================
    {
      key: "pure_matte_white",
      name: "Pure Matte White",
      group: "minimalist",
      isLight: true,
      swatch: "linear-gradient(135deg, #FFFFFF 0%, #F2F3F7 68%, #D1D5DB 100%)",
      textureType: "matte_apple",
      bgStops: ["#F2F3F7", "#EFEFF4", "#F2F3F7"],
      orbs: [
        { x: 0.50, y: 0.08, r: 0.65, color: "rgba(255, 255, 255, 0.72)" },
      ],
      cardSurface: {
        top: "#FFFFFF",
        bottom: "#FFFFFF",
      },
      metallicBorder: {
        stops: ["rgba(17, 17, 17, 0.08)", "rgba(17, 17, 17, 0.08)"],
        width: 1.5,
        innerSpecular: "rgba(255, 255, 255, 0.90)",
        topCatchlight: "rgba(255, 255, 255, 0.95)",
        cornerFlare: false,
        flareColor: "transparent",
      },
      textPrimary: "#111111",
      textSecondary: "#3A3A3C",
      textMuted: "#636366",
      scoreGradient: {
        stops: ["#111111", "#1C1C1E", "#2C2C2E"],
        glow: null,
      },
      badge: {
        bgTop: "#111111",
        bgBottom: "#1C1C1E",
        border: "#111111",
        text: "#FFFFFF",
        icon: "#F5C451",
        shadow: "rgba(17, 17, 17, 0.14)",
      },
      brandPill: {
        bg: "#F5F5F7",
        border: "rgba(17, 17, 17, 0.10)",
        text: "#111111",
      },
      statusPill: {
        bg: "#F5F5F7",
        border: "rgba(17, 17, 17, 0.09)",
        text: "#111111",
      },
      vaultBox: {
        fillTop: "#F7F7F9",
        fillBottom: "#F4F5F8",
        border: "rgba(17, 17, 17, 0.08)",
        insetShadow: "rgba(17, 17, 17, 0.03)",
      },
      statBox: {
        fill: "#F7F7F9",
        border: "rgba(17, 17, 17, 0.08)",
        labelColor: "#636366",
        valueColor: "#111111",
      },
      qrFrame: {
        tileBg: "#FFFFFF",
        tileBorder: "rgba(17, 17, 17, 0.12)",
        fg: "#111111",
        footerFill: "#F7F7F9",
        footerBorder: "rgba(17, 17, 17, 0.09)",
        headlineColor: "#3A3A3C",
        domainColor: "#111111",
        subColor: "#636366",
      },
      avatarHalo: {
        bloom: ["rgba(17, 17, 17, 0.05)", "rgba(17, 17, 17, 0.01)"],
        outerRing: ["rgba(17, 17, 17, 0.14)", "rgba(17, 17, 17, 0.08)", "rgba(17, 17, 17, 0.14)"],
        innerRing: "rgba(17, 17, 17, 0.08)",
        crestGrad: ["#1C1C1E", "#111111", "#2C2C2E"],
        flameStops: ["#FFF2B2", "#F59E0B", "#EA580C"],
        heartStops: ["#FFF2B2", "#F59E0B", "#D97706"],
      },
    },

    {
      key: "obsidian_minimal",
      name: "Obsidian Minimal",
      group: "minimalist",
      isLight: false,
      swatch: "linear-gradient(135deg, #0A0A0B 0%, #1C1C1F 60%, #8E8E93 100%)",
      textureType: "obsidian_minimal",
      bgStops: ["#0A0A0B", "#0C0C0E", "#0A0A0B"],
      orbs: [
        { x: 0.50, y: 0.16, r: 0.58, color: "rgba(255, 255, 255, 0.04)" },
      ],
      cardSurface: {
        top: "#121214",
        bottom: "#111113",
      },
      metallicBorder: {
        stops: ["rgba(255, 255, 255, 0.14)", "rgba(255, 255, 255, 0.07)", "rgba(255, 255, 255, 0.12)"],
        width: 1.5,
        innerSpecular: "rgba(255, 255, 255, 0.07)",
        topCatchlight: "rgba(255, 255, 255, 0.24)",
        cornerFlare: false,
        flareColor: "transparent",
      },
      textPrimary: "#F4F4F6",
      textSecondary: "#C7C7CC",
      textMuted: "#8E8E93",
      scoreGradient: {
        stops: ["#FFFFFF", "#F4F4F6", "#B8B8BE"],
        glow: null,
      },
      badge: {
        bgTop: "#242428",
        bgBottom: "#18181B",
        border: "rgba(255, 255, 255, 0.20)",
        text: "#F4F4F6",
        icon: "#E4E4E7",
        shadow: "rgba(0, 0, 0, 0.45)",
      },
      brandPill: {
        bg: "rgba(255, 255, 255, 0.06)",
        border: "rgba(255, 255, 255, 0.12)",
        text: "#E4E4E7",
      },
      statusPill: {
        bg: "rgba(255, 255, 255, 0.04)",
        border: "rgba(255, 255, 255, 0.10)",
        text: "#F4F4F6",
      },
      vaultBox: {
        fillTop: "#18181B",
        fillBottom: "#151518",
        border: "rgba(255, 255, 255, 0.09)",
        insetShadow: "rgba(0, 0, 0, 0.36)",
      },
      statBox: {
        fill: "#18181B",
        border: "rgba(255, 255, 255, 0.08)",
        labelColor: "#8E8E93",
        valueColor: "#F4F4F6",
      },
      qrFrame: {
        tileBg: "#FFFFFF",
        tileBorder: "rgba(255, 255, 255, 0.14)",
        fg: "#0A0A0B",
        footerFill: "#18181B",
        footerBorder: "rgba(255, 255, 255, 0.10)",
        headlineColor: "#C7C7CC",
        domainColor: "#F4F4F6",
        subColor: "#8E8E93",
      },
      avatarHalo: {
        bloom: ["rgba(255, 255, 255, 0.10)", "rgba(255, 255, 255, 0.02)"],
        outerRing: ["rgba(255, 255, 255, 0.24)", "rgba(255, 255, 255, 0.08)", "rgba(255, 255, 255, 0.22)"],
        innerRing: "rgba(255, 255, 255, 0.16)",
        crestGrad: ["#26262A", "#18181B", "#121214"],
        flameStops: ["#FFFFFF", "#D4D4D8", "#71717A"],
        heartStops: ["#FFFFFF", "#E4E4E7", "#A1A1AA"],
      },
    },

    {
      key: "warm_sand_paper",
      name: "Warm Sand Paper",
      group: "minimalist",
      isLight: true,
      swatch: "linear-gradient(135deg, #FAF8F5 0%, #EFECE6 55%, #8C6239 100%)",
      textureType: "sand_paper",
      bgStops: ["#EFECE6", "#E9E4DB", "#EFECE6"],
      orbs: [
        { x: 0.20, y: 0.14, r: 0.56, color: "rgba(255, 250, 240, 0.65)" },
        { x: 0.84, y: 0.86, r: 0.52, color: "rgba(181, 146, 108, 0.14)" },
      ],
      cardSurface: {
        top: "#FAF8F5",
        bottom: "#F6F3ED",
      },
      metallicBorder: {
        stops: ["rgba(140, 98, 57, 0.26)", "rgba(38, 28, 20, 0.12)", "rgba(140, 98, 57, 0.24)"],
        width: 1.5,
        innerSpecular: "rgba(255, 253, 249, 0.85)",
        topCatchlight: "rgba(255, 253, 249, 0.90)",
        cornerFlare: false,
        flareColor: "transparent",
      },
      textPrimary: "#261C14",
      textSecondary: "#4E3C2D",
      textMuted: "#6F5744",
      scoreGradient: {
        stops: ["#5E3C1E", "#8C6239", "#4A2E17"],
        glow: null,
      },
      badge: {
        bgTop: "#3A281B",
        bgBottom: "#261C14",
        border: "#B08558",
        text: "#FAF6EF",
        icon: "#E0B989",
        shadow: "rgba(38, 28, 20, 0.16)",
      },
      brandPill: {
        bg: "rgba(140, 98, 57, 0.10)",
        border: "rgba(140, 98, 57, 0.26)",
        text: "#724E2C",
      },
      statusPill: {
        bg: "#F2EEE7",
        border: "rgba(38, 28, 20, 0.10)",
        text: "#261C14",
      },
      vaultBox: {
        fillTop: "#F3EFE8",
        fillBottom: "#EFEAE1",
        border: "rgba(140, 98, 57, 0.18)",
        insetShadow: "rgba(38, 28, 20, 0.04)",
      },
      statBox: {
        fill: "#F4F0E9",
        border: "rgba(38, 28, 20, 0.10)",
        labelColor: "#6F5744",
        valueColor: "#261C14",
      },
      qrFrame: {
        tileBg: "#FFFFFF",
        tileBorder: "rgba(17, 17, 17, 0.12)",
        fg: "#261C14",
        footerFill: "#F3EFE8",
        footerBorder: "rgba(140, 98, 57, 0.18)",
        headlineColor: "#8C6239",
        domainColor: "#261C14",
        subColor: "#6F5744",
      },
      avatarHalo: {
        bloom: ["rgba(140, 98, 57, 0.16)", "rgba(140, 98, 57, 0.03)"],
        outerRing: ["#B3885B", "#8C6239", "#C59F74"],
        innerRing: "rgba(255, 252, 247, 0.90)",
        crestGrad: ["#4A3525", "#2F2218", "#261C14"],
        flameStops: ["#FDE7C3", "#D49B54", "#8C5828"],
        heartStops: ["#FBE5C8", "#C8955E", "#8C6239"],
      },
    },

    // ======================================================================
    // GROUP C — LUXURY (Sang trọng — Đẳng cấp Thẻ Đen VIP)
    // ======================================================================
    {
      key: "royal_emerald_gold",
      name: "Royal Emerald Gold",
      group: "luxury",
      isLight: false,
      swatch: "linear-gradient(135deg, #06231B 0%, #0B3B2E 52%, #D8B979 100%)",
      textureType: "emerald_classic",
      bgStops: ["#041913", "#06231B", "#0B3B2E", "#06211A"],
      orbs: [
        { x: 0.18, y: 0.14, r: 0.56, color: "rgba(216, 185, 121, 0.18)" },
        { x: 0.86, y: 0.28, r: 0.52, color: "rgba(16, 185, 129, 0.16)" },
        { x: 0.48, y: 0.88, r: 0.58, color: "rgba(197, 160, 89, 0.14)" },
      ],
      cardSurface: {
        top: "rgba(7, 40, 31, 0.94)",
        bottom: "rgba(10, 52, 41, 0.96)",
      },
      metallicBorder: {
        stops: ["#B58E47", "#D8B979", "#F5E2B3", "#C5A059", "#9B7837", "#D8B979"],
        width: 2.2,
        innerSpecular: "rgba(216, 185, 121, 0.28)",
        topCatchlight: "rgba(245, 226, 179, 0.70)",
        cornerFlare: true,
        flareColor: "#F8E9C4",
      },
      textPrimary: "#F4F2EC",
      textSecondary: "#D5DFD8",
      textMuted: "#9AB5A8",
      scoreGradient: {
        stops: ["#F8E7B9", "#D8B979", "#C5A059"],
        glow: "rgba(216, 185, 121, 0.28)",
      },
      badge: {
        bgTop: "#134738",
        bgBottom: "#082920",
        border: "#D8B979",
        text: "#F7E7BD",
        icon: "#E5CA8E",
        shadow: "rgba(0, 0, 0, 0.36)",
      },
      brandPill: {
        bg: "rgba(216, 185, 121, 0.12)",
        border: "rgba(216, 185, 121, 0.40)",
        text: "#E5CA8E",
      },
      statusPill: {
        bg: "rgba(4, 24, 18, 0.65)",
        border: "rgba(216, 185, 121, 0.24)",
        text: "#F4F2EC",
      },
      vaultBox: {
        fillTop: "rgba(4, 25, 19, 0.78)",
        fillBottom: "rgba(8, 42, 33, 0.82)",
        border: "rgba(216, 185, 121, 0.26)",
        insetShadow: "rgba(0, 0, 0, 0.40)",
      },
      statBox: {
        fill: "rgba(6, 33, 26, 0.78)",
        border: "rgba(216, 185, 121, 0.22)",
        labelColor: "#9AB5A8",
        valueColor: "#F4F2EC",
      },
      qrFrame: {
        tileBg: "#FFFFFF",
        tileBorder: "rgba(216, 185, 121, 0.34)",
        fg: "#06231B",
        footerFill: "rgba(5, 30, 23, 0.84)",
        footerBorder: "rgba(216, 185, 121, 0.30)",
        headlineColor: "#D8B979",
        domainColor: "#F4F2EC",
        subColor: "#A6BFB3",
      },
      avatarHalo: {
        bloom: ["rgba(216, 185, 121, 0.32)", "rgba(16, 185, 129, 0.14)"],
        outerRing: ["#F5E2B3", "#D8B979", "#C5A059"],
        innerRing: "rgba(245, 226, 179, 0.56)",
        crestGrad: ["#114A3A", "#082E24", "#051F18"],
        flameStops: ["#FBF0CE", "#D8B979", "#A67E38"],
        heartStops: ["#FBF0CE", "#D8B979", "#B68F48"],
      },
    },

    {
      key: "midnight_rose_gold",
      name: "Midnight Rose Gold",
      group: "luxury",
      isLight: false,
      swatch: "linear-gradient(135deg, #120D16 0%, #2A1B2E 48%, #E0917B 82%, #F4C4B4 100%)",
      textureType: "rose_velvet",
      bgStops: ["#0E0912", "#120D16", "#1E1624", "#140E19"],
      orbs: [
        { x: 0.18, y: 0.14, r: 0.56, color: "rgba(224, 145, 123, 0.20)" },
        { x: 0.86, y: 0.26, r: 0.50, color: "rgba(183, 110, 121, 0.22)" },
        { x: 0.48, y: 0.88, r: 0.56, color: "rgba(244, 196, 180, 0.12)" },
      ],
      cardSurface: {
        top: "rgba(24, 17, 30, 0.94)",
        bottom: "rgba(31, 22, 38, 0.97)",
      },
      metallicBorder: {
        stops: ["#B76E79", "#E0917B", "#F4C4B4", "#D8897A", "#9E5965", "#F4C4B4"],
        width: 2.2,
        innerSpecular: "rgba(244, 196, 180, 0.26)",
        topCatchlight: "rgba(252, 224, 214, 0.72)",
        cornerFlare: true,
        flareColor: "#FDE7DF",
      },
      textPrimary: "#FAF4F6",
      textSecondary: "#DFCED5",
      textMuted: "#B39CA7",
      scoreGradient: {
        stops: ["#FBE0D6", "#F4C4B4", "#E0917B"],
        glow: "rgba(224, 145, 123, 0.30)",
      },
      badge: {
        bgTop: "#3E2230",
        bgBottom: "#25141E",
        border: "#E0917B",
        text: "#FCE4DB",
        icon: "#F4C4B4",
        shadow: "rgba(183, 110, 121, 0.28)",
      },
      brandPill: {
        bg: "rgba(224, 145, 123, 0.13)",
        border: "rgba(224, 145, 123, 0.40)",
        text: "#F4C4B4",
      },
      statusPill: {
        bg: "rgba(255, 255, 255, 0.05)",
        border: "rgba(244, 196, 180, 0.20)",
        text: "#FAF4F6",
      },
      vaultBox: {
        fillTop: "rgba(16, 11, 20, 0.80)",
        fillBottom: "rgba(33, 23, 40, 0.84)",
        border: "rgba(224, 145, 123, 0.26)",
        insetShadow: "rgba(0, 0, 0, 0.42)",
      },
      statBox: {
        fill: "rgba(31, 22, 38, 0.78)",
        border: "rgba(224, 145, 123, 0.20)",
        labelColor: "#B39CA7",
        valueColor: "#FAF4F6",
      },
      qrFrame: {
        tileBg: "#FFFFFF",
        tileBorder: "rgba(244, 196, 180, 0.30)",
        fg: "#18101E",
        footerFill: "rgba(28, 19, 35, 0.84)",
        footerBorder: "rgba(224, 145, 123, 0.28)",
        headlineColor: "#F4C4B4",
        domainColor: "#FAF4F6",
        subColor: "#BEA8B3",
      },
      avatarHalo: {
        bloom: ["rgba(224, 145, 123, 0.34)", "rgba(183, 110, 121, 0.18)"],
        outerRing: ["#F4C4B4", "#E0917B", "#B76E79"],
        innerRing: "rgba(252, 224, 214, 0.56)",
        crestGrad: ["#3D2434", "#241522", "#160E18"],
        flameStops: ["#FFE7DF", "#F4B4A0", "#C66E79"],
        heartStops: ["#FFE7DF", "#F4C4B4", "#B76E79"],
      },
    },

    {
      key: "black_diamond_carbon",
      name: "Black Diamond Carbon",
      group: "luxury",
      isLight: false,
      swatch: "linear-gradient(135deg, #08090B 0%, #262A34 48%, #CBD5E1 85%, #FFFFFF 100%)",
      textureType: "carbon_weave",
      bgStops: ["#060709", "#08090B", "#111318", "#07080A"],
      orbs: [
        { x: 0.18, y: 0.14, r: 0.52, color: "rgba(226, 232, 240, 0.12)" },
        { x: 0.85, y: 0.30, r: 0.48, color: "rgba(148, 163, 184, 0.12)" },
        { x: 0.50, y: 0.88, r: 0.54, color: "rgba(203, 213, 225, 0.08)" },
      ],
      cardSurface: {
        top: "rgba(14, 16, 20, 0.94)",
        bottom: "rgba(19, 22, 28, 0.98)",
      },
      metallicBorder: {
        stops: ["#64748B", "#CBD5E1", "#FFFFFF", "#94A3B8", "#475569", "#E2E8F0"],
        width: 2.2,
        innerSpecular: "rgba(241, 245, 249, 0.24)",
        topCatchlight: "rgba(255, 255, 255, 0.80)",
        cornerFlare: true,
        flareColor: "#F8FAFC",
      },
      textPrimary: "#F8FAFC",
      textSecondary: "#CBD5E1",
      textMuted: "#94A3B8",
      scoreGradient: {
        stops: ["#FFFFFF", "#E2E8F0", "#94A3B8"],
        glow: "rgba(226, 232, 240, 0.26)",
      },
      badge: {
        bgTop: "#272C36",
        bgBottom: "#14171E",
        border: "#CBD5E1",
        text: "#F8FAFC",
        icon: "#E2E8F0",
        shadow: "rgba(0, 0, 0, 0.48)",
      },
      brandPill: {
        bg: "rgba(226, 232, 240, 0.10)",
        border: "rgba(203, 213, 225, 0.34)",
        text: "#E2E8F0",
      },
      statusPill: {
        bg: "rgba(255, 255, 255, 0.05)",
        border: "rgba(203, 213, 225, 0.18)",
        text: "#F8FAFC",
      },
      vaultBox: {
        fillTop: "rgba(9, 10, 14, 0.82)",
        fillBottom: "rgba(18, 21, 27, 0.86)",
        border: "rgba(203, 213, 225, 0.22)",
        insetShadow: "rgba(0, 0, 0, 0.50)",
      },
      statBox: {
        fill: "rgba(20, 23, 30, 0.80)",
        border: "rgba(203, 213, 225, 0.16)",
        labelColor: "#94A3B8",
        valueColor: "#F8FAFC",
      },
      qrFrame: {
        tileBg: "#FFFFFF",
        tileBorder: "rgba(226, 232, 240, 0.26)",
        fg: "#08090B",
        footerFill: "rgba(17, 20, 26, 0.86)",
        footerBorder: "rgba(203, 213, 225, 0.24)",
        headlineColor: "#CBD5E1",
        domainColor: "#FFFFFF",
        subColor: "#94A3B8",
      },
      avatarHalo: {
        bloom: ["rgba(226, 232, 240, 0.28)", "rgba(148, 163, 184, 0.12)"],
        outerRing: ["#FFFFFF", "#CBD5E1", "#64748B"],
        innerRing: "rgba(248, 250, 252, 0.58)",
        crestGrad: ["#2D3340", "#181C24", "#0D0F14"],
        flameStops: ["#FFFFFF", "#CBD5E1", "#64748B"],
        heartStops: ["#FFFFFF", "#E2E8F0", "#94A3B8"],
      },
    },

    // ======================================================================
    // GROUP D — MODERN / GEN Z (Trẻ trung — Nổi bần bật trên Story IG/Locket)
    // ======================================================================
    {
      key: "sunset_aura",
      name: "Sunset Aura",
      group: "modern",
      isLight: false,
      swatch: "linear-gradient(135deg, #FF9A8B 0%, #FF6A88 52%, #845EC2 100%)",
      textureType: "sunset_aura",
      bgStops: ["#FF9A8B", "#FF6A88", "#B95FA8", "#845EC2"],
      orbs: [
        { x: 0.18, y: 0.12, r: 0.62, color: "rgba(255, 214, 165, 0.42)" },
        { x: 0.86, y: 0.34, r: 0.58, color: "rgba(255, 92, 138, 0.36)" },
        { x: 0.42, y: 0.88, r: 0.62, color: "rgba(108, 74, 182, 0.46)" },
      ],
      cardSurface: {
        top: "rgba(20, 12, 31, 0.80)",
        bottom: "rgba(26, 14, 40, 0.88)",
      },
      metallicBorder: {
        stops: ["#FFD6A5", "#FF9A8B", "#FF6A88", "#C084FC", "#FFD6A5"],
        width: 2.2,
        innerSpecular: "rgba(255, 232, 214, 0.28)",
        topCatchlight: "rgba(255, 240, 224, 0.72)",
        cornerFlare: true,
        flareColor: "#FFF1E6",
      },
      textPrimary: "#FFFFFF",
      textSecondary: "#F7E6EE",
      textMuted: "#D9BDD0",
      scoreGradient: {
        stops: ["#FFF3B0", "#FFC45E", "#FF7F6B"],
        glow: "rgba(255, 160, 110, 0.34)",
      },
      badge: {
        bgTop: "#6D2856",
        bgBottom: "#3D1840",
        border: "#FFB085",
        text: "#FFF5EB",
        icon: "#FFD166",
        shadow: "rgba(255, 106, 136, 0.28)",
      },
      brandPill: {
        bg: "rgba(255, 180, 140, 0.16)",
        border: "rgba(255, 196, 154, 0.44)",
        text: "#FFD9BA",
      },
      statusPill: {
        bg: "rgba(255, 255, 255, 0.10)",
        border: "rgba(255, 255, 255, 0.22)",
        text: "#FFFFFF",
      },
      vaultBox: {
        fillTop: "rgba(14, 8, 24, 0.64)",
        fillBottom: "rgba(32, 16, 46, 0.70)",
        border: "rgba(255, 180, 148, 0.28)",
        insetShadow: "rgba(0, 0, 0, 0.34)",
      },
      statBox: {
        fill: "rgba(255, 255, 255, 0.08)",
        border: "rgba(255, 210, 190, 0.22)",
        labelColor: "#D9BDD0",
        valueColor: "#FFFFFF",
      },
      qrFrame: {
        tileBg: "#FFFFFF",
        tileBorder: "rgba(255, 220, 200, 0.32)",
        fg: "#1E102E",
        footerFill: "rgba(18, 10, 30, 0.72)",
        footerBorder: "rgba(255, 180, 148, 0.28)",
        headlineColor: "#FFC48C",
        domainColor: "#FFFFFF",
        subColor: "#DFC8D8",
      },
      avatarHalo: {
        bloom: ["rgba(255, 154, 139, 0.42)", "rgba(132, 94, 194, 0.28)"],
        outerRing: ["#FFD6A5", "#FF6A88", "#A855F7"],
        innerRing: "rgba(255, 240, 225, 0.72)",
        crestGrad: ["#FF7E6B", "#D9468F", "#7C3AED"],
        flameStops: ["#FFF7C2", "#FFAE52", "#FF4E7A"],
        heartStops: ["#FFF3D1", "#FF8FA3", "#C084FC"],
      },
    },

    {
      key: "matcha_cream",
      name: "Matcha Cream",
      group: "modern",
      isLight: true,
      swatch: "linear-gradient(135deg, #FCFDF9 0%, #DCE8D0 56%, #3F6E47 100%)",
      textureType: "matcha_soft",
      bgStops: ["#F4F7EE", "#EBF2E2", "#DCE8D0", "#F2F6EA"],
      orbs: [
        { x: 0.16, y: 0.14, r: 0.56, color: "rgba(183, 212, 159, 0.38)" },
        { x: 0.86, y: 0.26, r: 0.52, color: "rgba(220, 232, 208, 0.56)" },
        { x: 0.48, y: 0.88, r: 0.58, color: "rgba(164, 198, 143, 0.30)" },
      ],
      cardSurface: {
        top: "#FCFDF9",
        bottom: "#F6FAF0",
      },
      metallicBorder: {
        stops: ["rgba(63, 110, 71, 0.26)", "rgba(138, 179, 126, 0.36)", "rgba(63, 110, 71, 0.24)"],
        width: 1.8,
        innerSpecular: "rgba(255, 255, 255, 0.94)",
        topCatchlight: "rgba(255, 255, 255, 0.96)",
        cornerFlare: false,
        flareColor: "transparent",
      },
      textPrimary: "#1E3522",
      textSecondary: "#315337",
      textMuted: "#4B6D51",
      scoreGradient: {
        stops: ["#1E4625", "#3F6E47", "#2B5633"],
        glow: null,
      },
      badge: {
        bgTop: "#284B2E",
        bgBottom: "#1E3522",
        border: "#8CB481",
        text: "#F4F9EE",
        icon: "#D4E8A9",
        shadow: "rgba(30, 53, 34, 0.18)",
      },
      brandPill: {
        bg: "rgba(63, 110, 71, 0.10)",
        border: "rgba(63, 110, 71, 0.26)",
        text: "#2A5432",
      },
      statusPill: {
        bg: "#EFF5E7",
        border: "rgba(30, 53, 34, 0.12)",
        text: "#1E3522",
      },
      vaultBox: {
        fillTop: "#EFF5E8",
        fillBottom: "#E7F0DD",
        border: "rgba(63, 110, 71, 0.18)",
        insetShadow: "rgba(30, 53, 34, 0.04)",
      },
      statBox: {
        fill: "#F2F7EB",
        border: "rgba(63, 110, 71, 0.15)",
        labelColor: "#4B6D51",
        valueColor: "#1E3522",
      },
      qrFrame: {
        tileBg: "#FFFFFF",
        tileBorder: "rgba(17, 17, 17, 0.12)",
        fg: "#1E3522",
        footerFill: "#EFF5E7",
        footerBorder: "rgba(63, 110, 71, 0.18)",
        headlineColor: "#35613D",
        domainColor: "#1E3522",
        subColor: "#4B6D51",
      },
      avatarHalo: {
        bloom: ["rgba(140, 180, 129, 0.34)", "rgba(220, 232, 208, 0.20)"],
        outerRing: ["#7CA872", "#3F6E47", "#A3C794"],
        innerRing: "rgba(255, 255, 255, 0.94)",
        crestGrad: ["#3F6E47", "#2B5333", "#1E3522"],
        flameStops: ["#EFF8D6", "#9FD07C", "#3F6E47"],
        heartStops: ["#F3FAE0", "#A7D38C", "#3F6E47"],
      },
    },

    {
      key: "sky_glassmorphism",
      name: "Sky Glassmorphism",
      group: "modern",
      isLight: true,
      swatch: "linear-gradient(135deg, #E8F4FF 0%, #93C5FD 50%, #2563EB 100%)",
      textureType: "sky_clouds",
      bgStops: ["#CFE9FF", "#E8F4FF", "#D8E2FF", "#D5EEFF"],
      orbs: [
        { x: 0.22, y: 0.16, r: 0.60, color: "rgba(255, 255, 255, 0.78)" },
        { x: 0.84, y: 0.24, r: 0.56, color: "rgba(147, 197, 253, 0.48)" },
        { x: 0.50, y: 0.86, r: 0.62, color: "rgba(191, 219, 254, 0.52)" },
      ],
      cardSurface: {
        top: "rgba(255, 255, 255, 0.86)",
        bottom: "rgba(244, 250, 255, 0.92)",
      },
      metallicBorder: {
        stops: ["rgba(255, 255, 255, 0.96)", "rgba(56, 189, 248, 0.48)", "rgba(255, 255, 255, 0.94)"],
        width: 2.0,
        innerSpecular: "rgba(255, 255, 255, 0.92)",
        topCatchlight: "rgba(255, 255, 255, 0.98)",
        cornerFlare: true,
        flareColor: "#FFFFFF",
      },
      textPrimary: "#0F2942",
      textSecondary: "#21476B",
      textMuted: "#3E6284",
      scoreGradient: {
        stops: ["#0369A1", "#0284C7", "#2563EB"],
        glow: "rgba(2, 132, 199, 0.16)",
      },
      badge: {
        bgTop: "#0F3860",
        bgBottom: "#0F2942",
        border: "#7DD3FC",
        text: "#F0F9FF",
        icon: "#BAE6FD",
        shadow: "rgba(2, 132, 199, 0.20)",
      },
      brandPill: {
        bg: "rgba(2, 132, 199, 0.10)",
        border: "rgba(2, 132, 199, 0.28)",
        text: "#0369A1",
      },
      statusPill: {
        bg: "rgba(240, 249, 255, 0.90)",
        border: "rgba(15, 41, 66, 0.11)",
        text: "#0F2942",
      },
      vaultBox: {
        fillTop: "rgba(235, 246, 255, 0.88)",
        fillBottom: "rgba(244, 249, 255, 0.92)",
        border: "rgba(2, 132, 199, 0.18)",
        insetShadow: "rgba(15, 41, 66, 0.04)",
      },
      statBox: {
        fill: "rgba(242, 249, 255, 0.92)",
        border: "rgba(2, 132, 199, 0.15)",
        labelColor: "#3E6284",
        valueColor: "#0F2942",
      },
      qrFrame: {
        tileBg: "#FFFFFF",
        tileBorder: "rgba(17, 17, 17, 0.12)",
        fg: "#0F2942",
        footerFill: "rgba(240, 248, 255, 0.94)",
        footerBorder: "rgba(2, 132, 199, 0.18)",
        headlineColor: "#0284C7",
        domainColor: "#0F2942",
        subColor: "#3E6284",
      },
      avatarHalo: {
        bloom: ["rgba(56, 189, 248, 0.34)", "rgba(147, 197, 253, 0.24)"],
        outerRing: ["#38BDF8", "#60A5FA", "#2563EB"],
        innerRing: "rgba(255, 255, 255, 0.95)",
        crestGrad: ["#0284C7", "#2563EB", "#1D4ED8"],
        flameStops: ["#E0F2FE", "#38BDF8", "#2563EB"],
        heartStops: ["#E0F2FE", "#60A5FA", "#2563EB"],
      },
    },

    {
      key: "electric_y2k",
      name: "Electric Y2K",
      group: "modern",
      isLight: false,
      swatch: "linear-gradient(135deg, #090A0F 0%, #3F4756 44%, #A3E635 80%, #22C55E 100%)",
      textureType: "y2k_grid",
      bgStops: ["#07080D", "#090A0F", "#10141C", "#080A0F"],
      orbs: [
        { x: 0.16, y: 0.14, r: 0.56, color: "rgba(163, 230, 53, 0.18)" },
        { x: 0.86, y: 0.24, r: 0.52, color: "rgba(34, 197, 94, 0.16)" },
        { x: 0.50, y: 0.88, r: 0.58, color: "rgba(226, 232, 240, 0.10)" },
      ],
      cardSurface: {
        top: "rgba(14, 16, 23, 0.92)",
        bottom: "rgba(18, 21, 30, 0.96)",
      },
      metallicBorder: {
        stops: ["#E2E8F0", "#A3E635", "#22C55E", "#CBD5E1", "#94A3B8", "#A3E635"],
        width: 2.2,
        innerSpecular: "rgba(226, 232, 240, 0.22)",
        topCatchlight: "rgba(217, 249, 157, 0.72)",
        cornerFlare: true,
        flareColor: "#ECFCCB",
      },
      textPrimary: "#F1F5F9",
      textSecondary: "#CBD5E1",
      textMuted: "#94A3B8",
      scoreGradient: {
        stops: ["#ECFCCB", "#A3E635", "#22C55E"],
        glow: "rgba(163, 230, 53, 0.32)",
      },
      badge: {
        bgTop: "#1F2E14",
        bgBottom: "#101A0C",
        border: "#A3E635",
        text: "#ECFCCB",
        icon: "#A3E635",
        shadow: "rgba(163, 230, 53, 0.26)",
      },
      brandPill: {
        bg: "rgba(163, 230, 53, 0.13)",
        border: "rgba(163, 230, 53, 0.42)",
        text: "#BEF264",
      },
      statusPill: {
        bg: "rgba(255, 255, 255, 0.05)",
        border: "rgba(226, 232, 240, 0.20)",
        text: "#F1F5F9",
      },
      vaultBox: {
        fillTop: "rgba(9, 11, 16, 0.82)",
        fillBottom: "rgba(17, 22, 28, 0.86)",
        border: "rgba(163, 230, 53, 0.26)",
        insetShadow: "rgba(0, 0, 0, 0.46)",
      },
      statBox: {
        fill: "rgba(20, 24, 34, 0.80)",
        border: "rgba(226, 232, 240, 0.16)",
        labelColor: "#94A3B8",
        valueColor: "#F1F5F9",
      },
      qrFrame: {
        tileBg: "#FFFFFF",
        tileBorder: "rgba(163, 230, 53, 0.34)",
        fg: "#090A0F",
        footerFill: "rgba(16, 20, 29, 0.86)",
        footerBorder: "rgba(163, 230, 53, 0.28)",
        headlineColor: "#A3E635",
        domainColor: "#F1F5F9",
        subColor: "#94A3B8",
      },
      avatarHalo: {
        bloom: ["rgba(163, 230, 53, 0.34)", "rgba(34, 197, 94, 0.16)"],
        outerRing: ["#E2E8F0", "#A3E635", "#22C55E"],
        innerRing: "rgba(236, 252, 203, 0.62)",
        crestGrad: ["#1E293B", "#142016", "#090A0F"],
        flameStops: ["#ECFCCB", "#A3E635", "#16A34A"],
        heartStops: ["#ECFCCB", "#A3E635", "#22C55E"],
      },
    },
  ];

  const THEMES_BY_KEY = Object.create(null);
  THEMES.forEach((t) => {
    THEMES_BY_KEY[t.key] = t;
  });

  const ALIASES = {
    titanium: "titanium_gold",
    titanium_gold: "titanium_gold",
    gold: "titanium_gold",
    pearl: "holographic_pearl",
    holo_pearl: "holographic_pearl",
    holographic_pearl: "holographic_pearl",
    sakura: "sakura_locket",
    sakura_locket: "sakura_locket",
    cyber: "arena_cyber",
    arena_cyber: "arena_cyber",
    aurora: "arena_cyber",
    crimson: "midnight_rose_gold",
    white: "pure_matte_white",
    matte_white: "pure_matte_white",
    pure_matte_white: "pure_matte_white",
    obsidian: "obsidian_minimal",
    obsidian_minimal: "obsidian_minimal",
    sand: "warm_sand_paper",
    warm_sand_paper: "warm_sand_paper",
    emerald: "royal_emerald_gold",
    royal_emerald_gold: "royal_emerald_gold",
    rose: "midnight_rose_gold",
    rose_gold: "midnight_rose_gold",
    midnight_rose_gold: "midnight_rose_gold",
    carbon: "black_diamond_carbon",
    black_diamond_carbon: "black_diamond_carbon",
    sunset: "sunset_aura",
    sunset_aura: "sunset_aura",
    matcha: "matcha_cream",
    matcha_cream: "matcha_cream",
    sky: "sky_glassmorphism",
    sky_glassmorphism: "sky_glassmorphism",
    y2k: "electric_y2k",
    electric_y2k: "electric_y2k",
  };

  const DEFAULT_THEME_KEY = "titanium_gold";

  function resolveThemeKey(rawKey) {
    const clean = String(rawKey || DEFAULT_THEME_KEY).trim().toLowerCase();
    if (THEMES_BY_KEY[clean]) return clean;
    if (ALIASES[clean] && THEMES_BY_KEY[ALIASES[clean]]) return ALIASES[clean];
    return DEFAULT_THEME_KEY;
  }

  function getTheme(rawKey) {
    return THEMES_BY_KEY[resolveThemeKey(rawKey)] || THEMES[0];
  }

  function getThemesByGroup(groupKey) {
    const g = String(groupKey || "all").trim().toLowerCase();
    if (!g || g === "all") return THEMES.slice();
    return THEMES.filter((t) => t.group === g);
  }

  function getGroupCounts() {
    const counts = { all: THEMES.length };
    GROUPS.forEach((g) => {
      if (g.key !== "all") counts[g.key] = 0;
    });
    THEMES.forEach((t) => {
      counts[t.group] = (counts[t.group] || 0) + 1;
    });
    return counts;
  }

  global.DthShareCardThemes = {
    GROUPS,
    THEMES,
    THEMES_BY_KEY,
    ALIASES,
    DEFAULT_THEME_KEY,
    resolveThemeKey,
    getTheme,
    getThemesByGroup,
    getGroupCounts,
  };
})(typeof window !== "undefined" ? window : globalThis);
