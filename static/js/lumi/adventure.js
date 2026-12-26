/* The adventure: campaign, tower, arena, world boss, idle chest, milestone chests and presents. The other screens live in
   armory.js, social.js and booth.js and share the small building blocks made here. Every number comes from the server. */
(function (root) {
  "use strict";

  const LUMI = (root.LUMI = root.LUMI || {});
  const { h, icon, number, duration } = LUMI;
  const clockTime = new Intl.DateTimeFormat("vi-VN", { hour: "2-digit", minute: "2-digit", timeZone: "Asia/Ho_Chi_Minh" });
  const TIERS = ["bronze", "silver", "gold", "elite", "master", "champion"];
  const WALLET = ["star_coin", "forge_stone", "essence_4d", "gacha_egg", "sweep_ticket"];

  function createAdventure(app, drawers, features) {
    const { sheets, audio, haptic, battle } = app, { action, note, picture } = drawers, { send, meter, tabs, rarity, copy } = features.ui, R = LUMI.REGISTRY;

    // --- Building blocks for every screen --------------------------------------------------------------------------------
    const skinPicture = (code, name = "") => picture(`skin-${code}`, name);
    const power = (value) => h("span", { class: "power" }, icon("bolt", "solid"), number(value));
    const element = (code) => h("span", { class: "element", style: `--element:#${R.elements[code].color}` }, icon(LUMI.ELEMENT_ICONS[code], "solid"), `Hệ ${R.elements[code].name}`);
    const tier = (at) => h("span", { class: "tier", "data-tier": TIERS[at.rank] || "bronze" }, icon("crown", "solid"), at.name);
    const pips = (have, all, name = "star") => h("span", { class: "stars-row", role: "img", "aria-label": `${have} trên ${all} sao` }, Array.from({ length: all }, (_, i) => icon(name, i < have ? "solid" : "")));
    const button = (label, run, key, main, disabled) => action(label, run, { class: `button${main ? " button-main" : ""}`, "data-key": key, disabled: Boolean(disabled) });
    /** Price list: every line says what is needed and what is there. */
    const cost = (rows) => h("ul", { class: "cost" }, rows.filter(([, need]) => need).map(([code, need, have]) => h("li", { "data-met": String(have >= need) },
      h("img", { src: app.images(LUMI.artOf(code)), alt: LUMI.lootName(code, app), width: 26, height: 26 }), h("span", {}, `${number(have)}/${number(need)}`))));
    /** A row that scrolls sideways and always shows the chosen one. */
    function strip(label, children) {
      const node = h("div", { class: "strip", role: "group", "aria-label": label }, children);
      root.requestAnimationFrame(() => { const chosen = node.querySelector('[aria-pressed="true"]'); if (chosen) node.scrollLeft = chosen.offsetLeft - (node.clientWidth - chosen.offsetWidth) / 2; });
      return node;
    }
    const loot = (given) => battle.rewards({ given });
    const wallet = (hero) => h("ul", { class: "purse", "data-private": "" }, WALLET.map((code) => h("li", { title: LUMI.lootName(code, app) },
      h("img", { src: app.images(`item-${code}`), alt: LUMI.lootName(code, app), width: 22, height: 22 }), h("b", {}, number(hero.wallet[code])))));
    /** One player in a list. */
    const player = (card, { rank, text, end } = {}) => h("li", { "data-me": String(Boolean(card.me)) }, rank ? h("b", {}, String(rank)) : null, skinPicture(card.skin),
      h("div", {}, h("strong", {}, card.me ? "Bạn" : card.name), h("small", {}, text || `Cấp ${card.level} · ${number(card.power)} lực chiến`)), end || null);
    /** A second tap is the yes, for anything that cannot be taken back. */
    function twice(label, run, key) {
      let armed = 0;
      const node = button(label, async () => {
        if (!armed) { armed = root.setTimeout(() => { armed = 0; node.replaceChildren(...[].concat(label)); }, 3500); node.replaceChildren(icon("alert"), "Chạm lần nữa để chắc chắn"); haptic.soft(); return; }
        root.clearTimeout(armed);
        await run();
      }, key);
      return node;
    }
    const panel = (id, title, path, render, onClose, up) => features.ui.panel(id, title, path, render, onClose, up || open);
    const good = (text) => app.toast(text, { kind: "good", seconds: 2.8 });

    /** A card over everything that shows what was won. */
    function dialog(title, content, buttons, onClose) {
      const back = document.activeElement;
      const close = () => { app.telegram.pop(layer); node.remove(); if (onClose) onClose(); if (back && back.isConnected) back.focus({ preventScroll: true }); };
      const layer = { close };
      const node = h("div", { class: "result result-wide", role: "dialog", "aria-label": title }, h("strong", { class: "result-title" }, title), h("div", { class: "result-body" }, content),
        h("div", { class: "result-buttons", "data-count": buttons.length || 1 }, (buttons.length ? buttons : [["Tuyệt vời", null]]).map(([label, run], i, all) => h("button", { type: "button", class: `button${i === all.length - 1 ? " button-main" : ""}`,
          onclick: () => { close(); if (run) run(); } }, label))));
      document.getElementById("overlay").replaceChildren(node);
      app.telegram.push(layer);
      node.querySelector(".button-main").focus({ preventScroll: true });
      return close;
    }
    function won(title, given, extra) {
      audio.play("victory");
      haptic.success();
      dialog(title, [loot(given), extra], []);
    }

    const kit = { ...drawers, ...features.ui, panel, button, twice, strip, cost, loot, wallet, player, power, element, tier, pips, skinPicture, dialog, won, good, home: () => open() };
    const armory = LUMI.createArmory(app, kit), social = LUMI.createSocial(app, kit), booth = LUMI.createBooth(app, kit);

    // --- The door --------------------------------------------------------------------------------------------------------------
    function open() {
      features.ui.panel("adventure", "Phiêu lưu", "/api/lumi/hero", ({ hero }, sheet, reload) => {
        const at = (app.hub && app.hub.adventure) || { gifts: 0, chests: 0, boss: { open: false, rewards: 0 } };
        const tile = (name, label, sub, run, mark) => h("button", { type: "button", class: "card hub-tile", "data-key": name, onclick: run },
          h("span", { class: "hub-icon" }, icon(name)), h("span", { class: "card-name" }, label), h("span", { class: "card-status" }, sub), mark ? h("b", { class: "badge" }, mark) : null);
        const afk = hero.afk;
        return [
          h("button", { type: "button", class: "hero-card", "data-key": "facts", onclick: () => facts(sheet, hero) }, skinPicture(hero.skin),
            h("span", { class: "hero-facts" }, h("span", { class: "hero-line" }, h("strong", {}, `Cấp ${hero.level}`), tier(hero.tier)), power(hero.power), h("span", { class: "hero-line" }, element(hero.element), h("small", {}, `Phong độ ${hero.condition}%`))), icon("info")),
          wallet(hero),
          hero.battle ? button([icon("swords"), "Đánh tiếp trận đang dở"], () => battle.resume(open), "resume", true) : null,
          h("section", { class: "afk", "data-full": String(afk.full) }, h("img", { src: app.images(afk.full ? "item-chest_full" : "item-chest"), alt: "", width: 58, height: 58 }),
            h("div", {}, h("strong", {}, afk.full ? "Rương nhàn rỗi đã đầy!" : "Rương nhàn rỗi"), meter(afk.minutes, afk.cap, "Thời gian tích quà"),
              h("small", {}, `${duration(afk.minutes * 60, true)} / ${afk.cap / 60} giờ · ${number(afk.loot.star_coin)} xu · ${number(afk.loot.exp)} EXP · ${number(afk.loot.forge_stone)} đá`)),
            button("Nhận", async () => { const answer = await send("/api/lumi/afk/claim", {}, reload); if (answer) won("Quà nhàn rỗi", answer.given); }, "afk", afk.minutes >= afk.min, afk.minutes < afk.min)),
          h("div", { class: "shelf hub hub-3" },
            tile("map", "Chiến dịch", `Ải ${Math.min(200, hero.stage_best + 1)}/200`, campaign),
            tile("tower", "Tháp vô tận", `Tầng ${hero.tower_best + 1}`, tower),
            tile("trophy", "Đấu trường", `${number(hero.elo)} điểm`, arena),
            tile("skull", "Boss Thế Giới", at.boss.open ? "Đang mở!" : at.boss.starts_at ? `Mở ${clockTime.format(at.boss.starts_at * 1000)}` : "Tạm nghỉ", boss, at.boss.open ? "!" : at.boss.rewards || ""),
            tile("egg", "Trứng Sao", `Còn ${number(hero.wallet.gacha_egg)} trứng`, armory.gacha),
            tile("anvil", "Lò rèn", `Vũ khí +${hero.weapon_gear.level}`, armory.gear),
            tile("shirt", "Hóa hình", "Sổ 100 skin", armory.forms),
            tile("bolt", "Kỹ năng", hero.talent_points ? `${hero.talent_points} điểm chưa dùng` : `${hero.skills.length}/${hero.slots} kỹ năng`, armory.skills, hero.talent_points ? "!" : ""),
            tile("shop", "Tiệm mảnh", `${number(hero.wallet.essence_4d)} Tinh Hoa`, armory.exchange),
            tile("shield", "Bang hội", "Cùng săn Boss bang", social.clan),
            tile("users", "Bạn bè", hero.soul ? "Đang có Song Tinh" : "Thăm nhà, kết đôi", social.friends),
            tile("chest", "Rương mốc", "Có cơ hội trúng voucher", chests, at.chests || ""),
            tile("gift", "Hộp quà", at.gifts ? `${at.gifts} quà đang chờ` : "Quà từ DTHub", gifts, at.gifts || ""),
            tile("camera", "Photo Booth", "Ảnh khoe chiến tích", booth.open)),
          h("button", { type: "button", role: "switch", class: "switch", "aria-checked": String(hero.reminder), "data-key": "reminder", onclick: async () => {
            try { const answer = await app.api.act("/api/lumi/hero/reminder", { on: !hero.reminder }); hero.reminder = answer.reminder; haptic.select(); sheet.refresh(); } catch (error) { if (!app.locked(error)) app.toast(error.message, { kind: "error" }); }
          } }, "Nhắc chăm LUMI qua Telegram, tối đa 1 lần mỗi ngày", h("i", { "aria-hidden": "true" })),
        ].filter(Boolean);
      });
    }

    function facts(sheet, hero) {
      const s = hero.stats, most = Math.max(...hero.sources.map((one) => one.value), 1);
      sheet.page("Lực chiến", () => [
        h("div", { class: "power-big" }, power(hero.power), h("small", {}, `Phong độ ${hero.condition}%: chăm LUMI no, sạch và vui để giữ đủ sức.`)),
        h("dl", { class: "facts" }, [["Công", s.atk], ["Máu", s.hp], ["Thủ", s.def], ["Tốc độ", s.speed], ["Chí mạng", `${s.crit}%`], ["Sát thương chí mạng", `${s.crit_damage}%`]].map(([name, value]) =>
          h("div", {}, h("dt", {}, name), h("dd", {}, typeof value === "number" ? number(value) : value)))),
        h("p", { class: "group" }, "Sức mạnh cộng thêm từ"),
        h("ul", { class: "sources" }, hero.sources.map((one) => h("li", {}, h("span", {}, one.name), meter(one.value, most, one.name), h("b", {}, `+${one.value}%`)))),
      ]);
    }

    // --- Campaign -----------------------------------------------------------------------------------------------------------------
    let chapter = 0, hard = false;
    function campaign() {
      chapter = 0;
      panel("campaign", "Chiến dịch", "/api/lumi/campaign", (data, sheet, reload) => {
        const map = data.campaign, frontier = Math.min(map.total, map.best + 1);
        if (!chapter) { hard = frontier > 100; chapter = Math.ceil((hard ? frontier - 100 : frontier) / 10); }
        const shown = map.stages.filter((stage) => stage.chapter === chapter), total = Object.values(map.stars).reduce((a, b) => a + b, 0), at = map.chapters[chapter - 1];
        return [
          h("div", { class: "row-between" }, h("span", { class: "chip-flat" }, icon("star", "solid"), `${total}/${map.total * 3} sao`), h("span", { class: "chip-flat" }, icon("bolt", "solid"), `${map.energy} năng lượng mỗi trận`)),
          tabs([["normal", "Thường"], ["hard", map.best >= 100 ? "Ác mộng" : "Ác mộng · qua ải 100"]], hard ? "hard" : "normal", (code) => { hard = code === "hard"; sheet.refresh(); }),
          strip("Chương", map.chapters.map((one) => h("button", { type: "button", class: "chip", "aria-pressed": String(one.chapter === chapter), "data-key": `chapter-${one.chapter}`,
            onclick: () => { chapter = one.chapter; haptic.select(); sheet.refresh(); } }, h("b", {}, String(one.chapter)), one.short))),
          h("p", { class: "group" }, `Chương ${chapter}: ${at.name}`),
          h("ol", { class: "stage-map" }, shown.map((stage) => {
            const n = stage.stage + (hard ? 100 : 0), open_ = n <= frontier, stars = map.stars[n] || 0;
            return h("li", {}, h("button", { type: "button", class: "node", "data-key": `stage-${n}`, "data-boss": String(stage.boss), "data-now": String(n === frontier), "data-open": String(open_), style: `--element:#${R.elements[stage.element].color}`,
              "aria-label": `Ải ${n}${stage.boss ? ", trùm" : ""}: ${stage.name}${open_ ? "" : ", chưa mở"}`, onclick: () => { haptic.select(); stagePage(sheet, n, data.hero, map, reload); } },
              skinPicture(stage.skin), h("b", {}, String(n)), stage.boss ? h("em", {}, icon("skull")) : null, open_ ? battle.stars(stars) : icon("lock")));
          })),
        ];
      });
    }

    function stagePage(sheet, n, hero, map, reload) {
      let stage = null, failed = "", times = 1;
      const load = async () => {
        try { stage = (await app.api.get(`/api/lumi/campaign/${n}`)).stage; failed = ""; } catch (error) { if (app.locked(error)) return; failed = error.message; }
        if (sheet.inPage) sheet.refresh();
      };
      sheet.page(`Ải ${n}`, () => {
        if (failed) return [h("div", { class: "empty" }, icon("wifi"), h("p", {}, failed), action("Thử lại", load))];
        if (!stage) return [h("p", { class: "lead", role: "status" }, "Đang dò địa hình…")];
        const most = Math.min(10, map.tickets);
        times = Math.max(1, Math.min(times, most));
        return [
          foeCard(stage, hero, stage.boss ? (stage.place === 10 ? "Đại Boss" : "Trùm nhỏ") : `Chương ${stage.chapter}`),
          h("div", { class: "row-between" }, battle.stars(stage.stars), h("small", { class: "muted" }, stage.stars === 3 ? "Đã đạt 3 sao" : "3 sao: thắng khi còn từ 80% máu hoặc trong 25 giây")),
          h("p", { class: "group" }, stage.clears ? "Phần thưởng mỗi lần thắng" : "Phần thưởng vượt ải lần đầu"), loot(stage.loot),
          stage.open ? button([icon("swords"), `Vào trận · ${map.energy} năng lượng`], () => battle.begin("stage", n, campaign), "fight", true) : note("info", `Vượt ải ${map.best + 1} trước để mở đường tới đây.`),
          stage.stars === 3 ? h("div", { class: "sweep" }, most ? h("div", { class: "stepper" }, h("span", {}, "Càn quét, không cần đánh"),
            h("button", { type: "button", class: "icon-button", "aria-label": "Bớt một lượt", "data-key": "less", onclick: () => { times = Math.max(1, times - 1); sheet.refresh(); } }, icon("minus")), h("output", {}, String(times)),
            h("button", { type: "button", class: "icon-button", "aria-label": "Thêm một lượt", "data-key": "more", onclick: () => { times = Math.min(most, times + 1); sheet.refresh(); } }, icon("plus"))) : null,
            button([icon("bolt"), most ? `Càn quét ${times} lượt · ${times} vé` : "Hết Vé Càn Quét"], async () => {
              const answer = await send("/api/lumi/campaign/sweep", { stage: n, times }, reload);
              if (!answer) return;
              map.tickets -= times;
              audio.play("victory");
              haptic.success();
              dialog(`Càn quét ${times} lượt`, battle.rewards(answer), []);
              load();
            }, "sweep", false, !most)) : null,
        ].filter(Boolean);
      });
      load();
    }

    /** Who stands on the other side, and whether the elements help. */
    function foeCard(foe, hero, kind) {
      const mine = hero && hero.element, strong = mine && R.counters[mine] === foe.element, weak = mine && R.counters[foe.element] === mine;
      return h("div", { class: "foe", style: `--element:#${R.elements[foe.element].color}` }, skinPicture(foe.skin, foe.name),
        h("div", {}, h("small", {}, kind), h("strong", {}, foe.name), h("span", { class: "hero-line" }, element(foe.element), h("small", {}, R.systems[foe.system].name)), h("span", { class: "hero-line" }, power(foe.power), hero ? h("small", {}, `Bạn: ${number(hero.power)}`) : null),
          strong ? h("p", { class: "edge", "data-good": "true" }, icon("up"), "Bạn khắc hệ: +25% sát thương") : weak ? h("p", { class: "edge", "data-good": "false" }, icon("alert"), "Bạn bị khắc hệ, đổi hóa hình hoặc vũ khí nhé") : null));
    }

    // --- Tower ----------------------------------------------------------------------------------------------------------------------
    function tower() {
      panel("tower", "Tháp Tesseract vô tận", "/api/lumi/tower", ({ tower: at }) => [
        h("div", { class: "floor" }, h("span", {}, "Tầng"), h("strong", {}, number(at.floor)), h("small", {}, at.best ? `Kỷ lục ${number(at.best)}${at.rank ? ` · hạng ${number(at.rank)}` : ""}` : "Chưa có kỷ lục")),
        foeCard(at.foe, app.hub.adventure && { ...app.hub.adventure, element: "" }, at.foe.boss ? "Trùm tầng tháp" : "Quái tầng tháp"),
        h("p", { class: "group" }, "Thưởng khi vượt tầng"), loot(at.loot),
        button([icon("swords"), `Leo tầng ${at.floor}${at.energy ? ` · ${at.energy} năng lượng` : ""}`], () => battle.begin("tower", "", tower), "fight", true),
        h("p", { class: "group" }, "Bảng vàng leo tháp"),
        at.top.length ? h("ol", { class: "ranks" }, at.top.map((card, i) => player(card, { rank: i + 1, end: h("span", { class: "points" }, `Tầng ${number(card.tower)}`) }))) : h("p", { class: "lead" }, icon("trophy"), "Chưa ai lên tháp. Bạn mở hàng nhé!"),
      ]);
    }

    // --- Arena -----------------------------------------------------------------------------------------------------------------------
    function arena() {
      panel("arena", "Đấu trường PvP", "/api/lumi/arena", ({ arena: at }, sheet, reload) => [
        h("div", { class: "arena-head" }, tier(at.tier), h("strong", {}, number(at.elo)), h("small", {}, at.tier.next ? `Còn ${at.tier.next - at.elo} điểm lên hạng sau` : "Hạng cao nhất"), h("small", {}, `${at.wins} thắng · ${at.losses} thua`)),
        h("p", { class: "lead" }, icon("clock"), at.left ? `Còn ${at.left}/${at.per_day} lượt hôm nay. Đối thủ do máy chủ điều khiển, trận nào cũng công bằng.` : "Hết lượt hôm nay. Sáng mai đấu tiếp nhé."),
        h("ul", { class: "ranks" }, at.foes.map((foe) => player(foe, { text: `${foe.tier.name} · ${number(foe.elo)} · ${number(foe.power)} lực chiến`, end: button(h("span", { class: "duel-button" }, h("b", {}, "Đấu"), h("small", {}, `+${foe.win} / −${foe.lose}`)), () => battle.begin("arena", foe.code, arena), `foe-${foe.code}`, true, !at.left) }))),
        h("section", { class: "afk", "data-full": String(at.chest.fought >= at.chest.need && !at.chest.claimed) }, h("img", { src: app.images("item-chest"), alt: "", width: 58, height: 58 }),
          h("div", {}, h("strong", {}, "Rương chiến đấu trong ngày"), meter(at.chest.fought, at.chest.need, "Số trận đã đấu"), h("small", {}, `${Math.min(at.chest.fought, at.chest.need)}/${at.chest.need} trận · ${number(at.chest.loot.star_coin)} xu, ${at.chest.loot.gacha_egg} trứng`)),
          button(at.chest.claimed ? "Đã mở" : "Mở", async () => { const answer = await send("/api/lumi/arena/chest", {}, reload); if (answer) won("Rương đấu trường", answer.given); }, "chest", true, at.chest.claimed || at.chest.fought < at.chest.need)),
        h("p", { class: "group" }, "Các hạng đấu"), h("ul", { class: "tiers" }, at.tiers.map((one, i) => h("li", { "data-now": String(i === at.tier.rank) }, tier({ name: one.name, rank: i }), h("small", {}, `từ ${number(one.from)}`)))),
        h("p", { class: "group" }, "Cao thủ đang dẫn đầu"),
        at.top.length ? h("ol", { class: "ranks" }, at.top.map((card, i) => player(card, { rank: i + 1, text: `${card.tier.name} · ${number(card.power)} lực chiến`, end: h("span", { class: "points" }, number(card.elo)) }))) : h("p", { class: "lead" }, icon("trophy"), "Chưa ai ghi điểm. Vị trí số một đang trống."),
      ]);
    }

    // --- World boss -------------------------------------------------------------------------------------------------------------------
    function boss() {
      panel("boss", "Săn Boss Thế Giới", "/api/lumi/boss", ({ boss: at }, sheet, reload) => {
        if (!at.enabled) return note("moon", "Boss Thế Giới đang tạm nghỉ. Bạn quay lại sau nhé.");
        const wait = app.until(at.starts_at);
        return [
          h("div", { class: "foe foe-boss", style: `--element:#${R.elements[at.element].color}` }, skinPicture(at.skin, at.name), h("div", {}, h("small", {}, at.open ? `Rời đi sau ${duration(app.until(at.ends_at), true)}` : at.killed ? "Đã bị hạ gục" : `Mở sau ${duration(wait, true)}`), h("strong", {}, at.name), element(at.element),
            h("span", { class: "boss-hp" }, meter(at.hp, at.max, "Máu Boss"), h("small", {}, `${number(at.hp)} / ${number(at.max)}`)))),
          at.rewards.map((one) => h("section", { class: "afk", "data-full": "true" }, h("img", { src: app.images("item-chest_full"), alt: "", width: 58, height: 58 }), h("div", {}, h("strong", {}, `Thưởng hạng ${one.rank}`), h("small", {}, `${number(one.damage)} sát thương${one.points ? ` · ${one.points} điểm` : ""}`)),
            button("Nhận", async () => { const answer = await send("/api/lumi/boss/claim", { key: one.key }, reload); if (answer) won(`Hạng ${answer.rank} săn Boss`, { ...answer.given, points: answer.points }); }, `claim-${one.key}`, true))),
          h("p", { class: "lead" }, icon("clock"), `Giờ săn mỗi ngày: ${at.windows.replace(/-/g, " đến ")}. Mỗi khung giờ có ${at.attempts} lượt.`),
          at.damage ? h("p", { class: "lead" }, icon("swords"), `Bạn đã gây ${number(at.damage)} sát thương${at.rank ? `, tạm xếp hạng ${at.rank}` : ""}.`) : null,
          button([icon("swords"), at.open ? (at.left ? `Tấn công · còn ${at.left} lượt` : "Hết lượt khung giờ này") : "Boss chưa xuất hiện"], () => battle.begin("world", "", boss), "fight", true, !at.open || !at.left),
          h("p", { class: "group" }, "Thưởng theo hạng sát thương"),
          h("ul", { class: "table" }, at.table.map((row) => h("li", {}, h("strong", {}, row.to === 1 ? "Hạng 1" : row.to ? `Tới hạng ${row.to}` : "Mọi người còn lại"), loot({ ...(row.points ? { points: row.points } : {}), ...row.loot })))),
          at.top.length ? [h("p", { class: "group" }, "Bảng sát thương"), h("ol", { class: "ranks" }, at.top.map((card, i) => player(card, { rank: i + 1, end: h("span", { class: "points" }, number(card.damage)) })))] : null,
        ].flat().filter(Boolean);
      });
    }

    // --- Milestone chests and presents ----------------------------------------------------------------------------------------------------
    const money = (value) => `${number(value)}đ`;
    function chests() {
      panel("chests", "Rương cột mốc", "/api/lumi/chests", (data, sheet, reload) => {
        const claim = async (chest) => {
          const answer = await send("/api/lumi/chests", { kind: chest.kind, at: chest.at }, reload);
          if (!answer) return;
          const voucher = answer.voucher;
          won(chest.title, { ...answer.given, ...(answer.points ? { points: answer.points } : {}) }, voucher ? h("div", { class: "voucher" }, h("span", {}, "Trúng voucher DTHub!"), h("strong", {}, money(voucher.amount)), h("code", {}, voucher.code),
            h("button", { type: "button", class: "button", onclick: async () => { if (await copy(voucher.code)) good("Đã sao chép mã voucher."); } }, icon("copy"), "Sao chép mã")) : null);
        };
        const group = (kind, title) => [h("p", { class: "group" }, title), h("ul", { class: "slots chest-list" }, data.chests.filter((one) => one.kind === kind).map((one) => h("li", {}, h("button", { type: "button", class: "slot", "data-state": one.state, "data-key": `chest-${kind}-${one.at}`,
          "aria-label": `${one.title}: ${one.state === "done" ? "đã mở" : one.state === "ready" ? "mở ngay" : `${one.have} trên ${one.at}`}`, disabled: one.state === "done", onclick: () => (one.state === "ready" ? claim(one) : app.toast(`Cần ${one.title.toLowerCase()}. Bạn đang ở ${one.have}/${one.at}.`)) },
          h("img", { src: app.images(one.state === "ready" ? "item-chest_full" : "item-chest"), alt: "", width: 54, height: 54 }), h("b", {}, one.title), h("small", {}, one.state === "done" ? "Đã mở" : one.state === "ready" ? "Mở ngay" : `${one.have}/${one.at}`)))))];
        return [
          data.voucher_on ? note("info", `Mỗi rương có ${data.chance}% cơ hội ra voucher DTHub thật, tới khi hết ngân sách trong ngày.`) : null,
          ...group("streak", "Chuỗi ngày chăm LUMI"), ...group("stage", "Vượt ải chiến dịch"),
          data.vouchers.length ? h("p", { class: "group" }, "Voucher đã trúng") : null,
          data.vouchers.length ? h("ul", { class: "ledger", "data-private": "" }, data.vouchers.map((one) => h("li", {}, h("div", {}, h("strong", {}, money(one.amount)), h("small", {}, one.left ? `Còn dùng được ${money(one.left)}` : "Đã dùng hết hoặc hết hạn")),
            h("button", { type: "button", class: "button", "data-key": one.code, onclick: async () => { if (await copy(one.code)) good("Đã sao chép mã voucher."); } }, icon("copy"), one.code)))) : null,
        ].filter(Boolean);
      });
    }

    function gifts() {
      panel("gifts", "Hộp quà", "/api/lumi/gifts", (data, sheet, reload) => data.gifts.length ? h("ul", { class: "trips" }, data.gifts.map((gift) => h("li", { class: "trip", "data-ready": "true" },
        h("strong", {}, icon("gift"), gift.title), gift.text ? h("p", {}, gift.text) : null, loot({ ...(gift.points ? { points: gift.points } : {}), ...Object.fromEntries(gift.items.map((item) => [item.code, item.quantity])) }),
        h("small", {}, `${gift.everybody ? "Quà cho mọi người" : "Quà riêng cho bạn"} · hết hạn sau ${duration(app.until(gift.expires_at), true)}`),
        button("Mở quà", async () => { const answer = await send("/api/lumi/gifts", { gift: gift.id }, reload); if (answer) won(answer.title, { ...answer.given, ...(answer.points ? { points: answer.points } : {}) }); }, `gift-${gift.id}`, true))))
        : h("div", { class: "empty" }, icon("gift"), h("p", {}, "Chưa có quà mới. DTHub gửi quà bất ngờ vào đây đó.")));
    }

    // --- The way in from a link ---------------------------------------------------------------------------------------------------------------
    function arrive(parameter) {
      const visit = /^visit_([A-Za-z0-9]{6,12})$/.exec(parameter || "");
      if (visit) social.visit(visit[1].toUpperCase());
    }

    return { open, campaign, tower, arena, boss, chests, gifts, arrive, ...armory, ...social, booth: booth.open };
  }

  Object.assign(LUMI, { createAdventure });
})(typeof window === "undefined" ? globalThis : window);
