/* Photo Booth: a picture of LUMI with weapon, power, rank and the customer's own invitation code, drawn on this device.
   Nothing is uploaded; the customer decides where the picture goes. */
(function (root) {
  "use strict";

  const LUMI = (root.LUMI = root.LUMI || {});
  const { h, icon, number } = LUMI;
  const SIZES = { story: ["Dọc 9:16", 1080, 1920], square: ["Vuông 1:1", 1080, 1080] };
  const THEMES = {
    holo: ["Holo", ["#C7F5FF", "#F6C9EE", "#CFC4FF"], "#1E1B4B", "#FFFFFF"],
    neon: ["Đêm neon", ["#0B1022", "#2A1458", "#0E3A5E"], "#F8FAFC", "#1B2340"],
    gold: ["Hoàng kim", ["#FFF6D6", "#FACC15", "#F59E0B"], "#3A2503", "#FFFDF4"],
    sakura: ["Anh đào", ["#FFF1F5", "#FBCFE8", "#FDA4AF"], "#4C0519", "#FFFFFF"],
  };
  const FONT = '"Be Vietnam Pro", system-ui, sans-serif';

  function createBooth(app, kit) {
    const { panel, tabs, button, note, good } = kit;
    let size = "story", theme = "holo", turn = 0;

    const load = (src) => new Promise((resolve) => { const image = new Image(); image.onload = () => resolve(image); image.onerror = () => resolve(null); image.src = src; });

    /** A still of LUMI on a clear ground. Falls back to the ready-made picture where WebGL is missing. */
    async function portrait(card) {
      if (app.show.kind === "3d") {
        const canvas = h("canvas", { class: "booth-stage", "aria-hidden": "true" });
        document.body.append(canvas);
        let stage = null;
        try {
          stage = LUMI.createStage(canvas, { still: true });
          const wardrobe = LUMI.createWardrobe(stage);
          stage.setSkin(card.skin);
          wardrobe.dress(card.skin);
          if (card.aura) wardrobe.wear("aura", card.aura);
          if (card.soul) wardrobe.wear("soul", "twins");
          if (card.accessory) wardrobe.wear("accessory", card.accessory);
          wardrobe.wear("form", card.stage > 1 ? `stage_${card.stage}` : "");
          wardrobe.arm(card.weapon, card.weapon_level);
          wardrobe.ride(card.mount);
          stage.moods.setMood("energetic");
          stage.moods.setEmotion("proud");
          stage.view.azimuth = stage.view.to.azimuth = turn;
          stage.view.zoom = stage.view.to.zoom = 1.35;  // room for a long weapon, a wide mount and wings
          for (let i = 0; i < 130; i++) stage.step(1 / 60);
          stage.render();
          const still = document.createElement("canvas");
          still.width = canvas.width;
          still.height = canvas.height;
          still.getContext("2d").drawImage(canvas, 0, 0);
          return still;
        } catch (error) { /* a phone that refuses a second drawing surface still gets a picture */ } finally {
          if (stage) stage.dispose();
          canvas.remove();
        }
      }
      return load(app.images(`skin-${card.skin}`));
    }

    function draw(card, body) {
      const [, width, height] = SIZES[size], [, colors, ink, panelColor] = THEMES[theme], canvas = document.createElement("canvas"), c = canvas.getContext("2d");
      canvas.width = width;
      canvas.height = height;
      const tall = size === "story", glow = LUMI.REGISTRY.skins[card.skin];
      const sky = c.createLinearGradient(0, 0, width, height);
      colors.forEach((color, i) => sky.addColorStop(i / (colors.length - 1), color));
      c.fillStyle = sky;
      c.fillRect(0, 0, width, height);
      const middle = tall ? 800 : 470, light = c.createRadialGradient(width / 2, middle, 40, width / 2, middle, 560);
      light.addColorStop(0, glow ? `#${glow.tip}CC` : "rgba(255,255,255,.85)");
      light.addColorStop(1, "rgba(255,255,255,0)");
      c.fillStyle = light;
      c.fillRect(0, 0, width, height);
      // Bento tiles in the back, each a thin frame, so the picture has the look of the shop.
      c.strokeStyle = ink;
      c.globalAlpha = 0.1;
      c.lineWidth = 5;
      for (const [x, y, w, tallness] of [[54, 210, 300, 300], [390, 210, 636, 190], [54, 540, 190, 470], [836, 430, 190, 380], [270, 560, 540, 520]]) { c.beginPath(); round(c, x, tall ? y + 60 : y * 0.72, w, tallness * (tall ? 1.1 : 0.72), 44); c.stroke(); }
      c.globalAlpha = 1;
      if (body) {
        const box = (body.tagName === "CANVAS" ? 1.22 : 1) * (tall ? 1120 : 700), scale = box / Math.max(body.width, body.height), w = body.width * scale, tallness = body.height * scale;
        c.imageSmoothingQuality = "high";
        c.drawImage(body, (width - w) / 2, middle - tallness / 2, w, tallness);
      }
      const write = (text, x, y, px, weight = 800, color = ink, align = "left", room = width) => { c.fillStyle = color; c.textAlign = align; let at = px; do { c.font = `${weight} ${at}px ${FONT}`; at -= 2; } while (c.measureText(text).width > room && at > 18); c.fillText(text, x, y); };
      const tile = (x, y, w, tallness, fill = panelColor) => { c.fillStyle = ink; c.beginPath(); round(c, x, y + 9, w, tallness, 34); c.fill(); c.fillStyle = fill; c.strokeStyle = ink; c.lineWidth = 6; c.beginPath(); round(c, x, y, w, tallness, 34); c.fill(); c.stroke(); };
      const on = theme === "neon" ? "#F8FAFC" : ink;
      write("LUMI-DTH 4D", 58, tall ? 122 : 96, tall ? 62 : 50, 800);
      write(card.stage_name, 58, tall ? 176 : 140, tall ? 38 : 30, 700, ink, "left", 640);
      tile(width - 330, tall ? 62 : 44, 272, tall ? 96 : 84, "#FAC10A");
      write(card.tier.name, width - 194, tall ? 126 : 100, 42, 800, "#1B1503", "center", 240);
      const low = tall ? 1360 : 760, qr = tall ? 330 : 228;
      tile(54, low, width - 108 - qr - 62, tall ? 440 : 270);
      write(card.name ? `LUMI của ${card.name}` : "LUMI của mình", 94, low + (tall ? 76 : 54), tall ? 46 : 34, 800, on, "left", width - 108 - qr - 150);
      write(number(card.power), 94, low + (tall ? 190 : 130), tall ? 104 : 72, 800, on, "left", width - 108 - qr - 150);
      const beside = 94 + c.measureText(number(card.power)).width + 16;
      write("Tổng lực chiến", tall ? 94 : beside, low + (tall ? 236 : 130), tall ? 34 : 25, 700, on);
      const weapon = LUMI.REGISTRY.weapons[card.weapon];
      [[`${card.skin_name} · Cấp ${card.level}`], [weapon ? `${weapon.name} +${card.weapon_level}` : ""], [`Hạng ${number(card.elo)} điểm · Tháp tầng ${number(card.tower)}`]].filter(([text]) => text).forEach(([text], i) => write(text, 94, low + (tall ? 300 : 172) + i * (tall ? 50 : 36), tall ? 34 : 24, 700, on, "left", width - 108 - qr - 150));
      // The invitation of this customer. Always black on white: that is what cameras read best.
      const side = qr, x = width - 54 - side, rows = card.qr;
      tile(x, low, side, tall ? 440 : 270, "#FFFFFF");
      const room = side - 60, dot = Math.floor(room / rows.length), from = x + (side - dot * rows.length) / 2, top = low + (tall ? 36 : 22);
      c.fillStyle = "#000000";
      rows.forEach((row, r) => { for (let i = 0; i < row.length; i++) if (row[i] === "1") c.fillRect(from + i * dot, top + r * dot, dot, dot); });
      write("Quét để chơi cùng", x + side / 2, low + (tall ? 372 : 232), tall ? 30 : 21, 800, "#0F172A", "center", side - 30);
      if (tall) write(`Mã mời ${card.invite}`, x + side / 2, low + 412, 27, 700, "#475569", "center", side - 30);
      if (tall) write("DTHub · nuôi thú cưng sao, chinh phục vũ trụ 4D", width / 2, height - 48, 30, 700, ink, "center");
      return canvas;
    }

    function round(c, x, y, w, tallness, r) { c.moveTo(x + r, y); c.arcTo(x + w, y, x + w, y + tallness, r); c.arcTo(x + w, y + tallness, x, y + tallness, r); c.arcTo(x, y + tallness, x, y, r); c.arcTo(x, y, x + w, y, r); c.closePath(); }

    function open() {
      let picture = "", file = null, bodies = {}, working = false, ticket = 0;
      const forget = () => { if (picture) root.URL.revokeObjectURL(picture); picture = ""; file = null; };
      const make = async (card, sheet) => {
        const mine = ++ticket;
        working = true;
        sheet.refresh();
        await new Promise((resolve) => root.setTimeout(resolve, 60));  // let the words "Đang chụp" appear first
        await document.fonts.ready.catch(() => null);
        bodies[turn] = bodies[turn] || await portrait(card);
        if (mine !== ticket || !sheet.isOpen) return;
        const canvas = draw(card, bodies[turn]);
        const blob = await new Promise((resolve) => canvas.toBlob(resolve, "image/png"));
        if (mine !== ticket || !sheet.isOpen) return;
        forget();
        picture = root.URL.createObjectURL(blob);
        file = new root.File([blob], `lumi-dth-${size}.png`, { type: "image/png" });
        working = false;
        app.audio.play("shutter");
        sheet.refresh();
      };
      const save = () => { const link = h("a", { href: picture, download: `lumi-dth-${size}.png` }); document.body.append(link); link.click(); link.remove(); good("Nếu ảnh chưa được lưu, hãy nhấn giữ vào ảnh để lưu."); };
      panel("booth", "Photo Booth", "/api/lumi/card", ({ card }, sheet) => {
        if (!picture && !working) make(card, sheet);
        const change = (run) => { run(); app.haptic.select(); make(card, sheet); };
        return [
          h("div", { class: "booth", "data-size": size, "data-working": String(working) }, picture ? h("img", { src: picture, "data-kind": app.show.kind === "3d" && bodies[turn] && bodies[turn].tagName === "CANVAS" ? "3d" : "picture", alt: `Ảnh LUMI ${card.skin_name}, ${number(card.power)} lực chiến, hạng ${card.tier.name}, kèm mã mời của bạn` }) : null, working ? h("p", { role: "status" }, icon("camera"), "Đang chụp…") : null),
          tabs(Object.entries(SIZES).map(([code, [name]]) => [code, name]), size, (code) => change(() => { size = code; })),
          kit.strip("Phông nền", Object.entries(THEMES).map(([code, [name, colors]]) => h("button", { type: "button", class: "chip", "aria-pressed": String(code === theme), "data-key": `theme-${code}`, onclick: () => change(() => { theme = code; }) }, h("i", { class: "dot", style: `background:linear-gradient(135deg,${colors.join(",")})` }), name))),
          app.show.kind === "3d" ? kit.strip("Góc chụp", [["Chính diện", 0], ["Nghiêng trái", -0.6], ["Nghiêng phải", 0.6], ["Phía sau", 2.6]].map(([name, angle]) => h("button", { type: "button", class: "chip", "aria-pressed": String(turn === angle), "data-key": `turn-${angle}`, onclick: () => change(() => { turn = angle; }) }, name))) : null,
          h("div", { class: "two" }, button([icon("bag"), "Lưu ảnh"], save, "save", false, working),
            button([icon("send"), "Chia sẻ"], async () => {
              if (root.navigator.canShare && root.navigator.canShare({ files: [file] })) { try { await root.navigator.share({ files: [file], text: `Chơi LUMI-DTH 4D cùng mình nhé: ${card.link}` }); } catch (error) { if (error.name !== "AbortError") save(); } } else { save(); app.telegram.share(card.link, "Chơi LUMI-DTH 4D cùng mình nhé!"); }
            }, "share", true, working)),
          note("info", "Ảnh được tạo ngay trên máy của bạn. Mã QR là mã mời riêng của bạn, không chứa số điện thoại hay email."),
        ].filter(Boolean);
      }, () => { ticket += 1; forget(); });
    }

    return { open };
  }

  Object.assign(LUMI, { createBooth });
})(typeof window === "undefined" ? globalThis : window);
