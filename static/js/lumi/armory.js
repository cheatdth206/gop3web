/* What LUMI fights with: weapons, forge, gems, mounts, skills, talents, the codex of a hundred forms, the star egg and
   the shard shop. Prices, chances and results come from the server; here they are only shown. */
(function (root) {
  "use strict";

  const LUMI = (root.LUMI = root.LUMI || {});
  const { h, icon, number, duration } = LUMI;
  const STAT = { atk: "Công", hp: "Máu", def: "Thủ", crit: "Chí mạng", speed: "Tốc độ" };
  const RARITY = { common: "Thường", rare: "Hiếm", epic: "Sử thi", mythic: "Thần thoại" };
  const RANKS = ["common", "rare", "epic", "mythic"];

  function createArmory(app, kit) {
    const { audio, haptic } = app, { panel, send, note, meter, tabs, rarity, picture, button, twice, cost, pips, element, power, skinPicture, dialog, good, home } = kit, R = LUMI.REGISTRY;
    const badge = (code) => rarity(code, RARITY[code]);
    const undress = () => app.setPreview(null);

    /** Star, unlock and melt are the same for a weapon, a mount and a form. */
    function growth(item, hero, reload, { keep, inUse }) {
      const wallet = hero.wallet, again = async (path, body, words, sound) => { const answer = await send(path, body, reload); if (answer) { audio.play(sound); haptic.success(); good(words(answer)); } };
      if (!item.owned) return [
        h("p", { class: "group" }, "Mở khóa bằng mảnh"), meter(item.shards, item.unlock, "Mảnh đã có"), h("p", { class: "lead" }, icon("egg"), `${item.shards}/${item.unlock} mảnh. Mảnh đến từ Trứng Sao, vượt ải và Tiệm mảnh.`),
        button([icon("lock"), "Mở khóa"], () => again("/api/lumi/forge/unlock", { item: item.code }, () => `Đã mở khóa ${item.name}!`, "victory"), "unlock", true, item.shards < item.unlock)];
      return [
        h("div", { class: "row-between" }, h("p", { class: "group" }, "Cấp sao"), pips(item.star, 5)),
        item.star_cost ? [cost([["star_coin", item.star_cost.coins, wallet.star_coin]]), meter(item.shards, item.star_cost.shards, "Mảnh đã có"), h("small", { class: "muted" }, `${item.shards}/${item.star_cost.shards} mảnh ${item.name}`),
          button([icon("star"), `Nâng lên ${item.star + 1} sao`], () => again("/api/lumi/forge/star", { item: item.code, star: item.star }, (answer) => `${item.name} đạt ${answer.star} sao!`, "tempered"), "star", false, item.shards < item.star_cost.shards || wallet.star_coin < item.star_cost.coins)] : h("p", { class: "lead" }, icon("check"), "Đã đạt 5 sao tối đa."),
        keep || inUse ? null : twice([icon("flame"), `Phân rã lấy ${number(item.melt * item.star)} Tinh Hoa`], () => again("/api/lumi/melt", { kind: "item", item: item.code, quantity: 1 }, (answer) => `Nhận ${number(answer.essence)} Tinh Hoa 4D.`, "fire"), "melt"),
      ].flat().filter(Boolean);
    }

    // --- Weapons, mounts, gems -------------------------------------------------------------------------------------------------
    let gearTab = "weapons";
    function gear(start) {
      if (typeof start === "string") gearTab = start;
      let shown = null;  // code of the open page
      panel("gear", "Lò rèn & trang bị", "/api/lumi/armory", (data, sheet, reload) => {
        const { armory, hero } = data;
        const open = (item, kind) => { shown = item.code; haptic.select(); page(sheet, kind, reload, () => shown); };
        const gearCard = (item, kind) => h("button", { type: "button", class: "card", "data-key": item.code, "data-rarity": item.rarity, "data-owned": String(item.owned), "aria-pressed": String(item.code === hero[kind]), onclick: () => open(item, kind) },
          picture(item.code), h("span", { class: "card-name" }, item.name), h("span", { class: "card-status" }, item.owned ? [kind === "weapon" ? `+${item.level}` : `Tốc +${item.speed}%`, icon("star", "solid"), String(item.star)] : [icon("lock"), `${item.shards}/${item.unlock}`]));
        return [
          tabs([["weapons", "Vũ khí"], ["mounts", "Thú cưỡi"], ["gems", "Ngọc"]], gearTab, (code) => { gearTab = code; sheet.refresh(); sheet.body.scrollTop = 0; }),
          kit.wallet(hero),
          ...(gearTab === "weapons" ? armory.systems.flatMap((system) => [h("p", { class: "group" }, system.name, h("small", {}, system.text)), h("div", { class: "shelf shelf-3" }, armory.weapons.filter((one) => one.system === system.code).map((one) => gearCard(one, "weapon")))])
            : gearTab === "mounts" ? [hero.stage < 2 ? note("info", "LUMI cưỡi được thú khi tiến hóa thành Chiến Binh Bento.") : null, h("div", { class: "shelf" }, armory.mounts.map((one) => gearCard(one, "mount")))]
              : gemShelf(armory, hero, sheet, reload)),
        ].filter(Boolean);
      }, undress);
    }

    /** Detail of one weapon or mount. The stage shows it in LUMI's hand at once. */
    function page(sheet, kind, reload, current) {
      const find = () => sheet.data.armory[`${kind}s`].find((one) => one.code === current());
      const look = () => { const item = find(); app.setPreview(kind === "weapon" ? { weapon: item.code, weapon_level: item.level } : { mount: item.code }); };
      look();
      sheet.page(find().name, () => {
        const item = find(), { hero, armory } = sheet.data, worn = hero[kind] === item.code, system = armory.systems.find((one) => one.code === item.system);
        const wear = async () => { const answer = await send("/api/lumi/hero/wear", { slot: kind, item: worn ? "" : item.code }, reload); if (!answer) return; haptic.success(); audio.play("sparkle"); app.show.react("battle", 1.8); };
        return [
          h("div", { class: "detail-top" }, picture(item.code, item.name), h("div", {}, h("p", { class: "detail-kind" }, badge(item.rarity), kind === "weapon" ? element(item.element) : null), h("p", { class: "detail-text" }, item.text),
            kind === "mount" ? h("ul", { class: "gains" }, h("li", {}, `+${item.speed}% tốc độ`), h("li", {}, `+${item.power}% công, máu, thủ`)) : h("small", {}, `Tuyệt chiêu ${system.ultimate}: ${system.ult_text}`))),
          item.owned && !(worn && kind === "weapon") ? button(worn ? "Xuống thú cưỡi" : [icon("check"), kind === "weapon" ? "Cầm vũ khí này" : "Cưỡi"], wear, "wear", true) : worn ? h("p", { class: "lead" }, icon("check"), "LUMI đang cầm vũ khí này.") : null,
          ...(item.owned && kind === "weapon" ? [...forge(item, hero, reload, look), ...sockets(item, sheet, reload, find)] : []),
          ...growth(item, hero, reload, { keep: item.code === "blade_locket", inUse: worn }),
        ].filter(Boolean);
      }, () => { undress(); });
    }

    function forge(item, hero, reload, look) {
      const next = item.level + 1;
      const steps = h("ul", { class: "forge-track", "aria-label": `Cấp rèn ${item.level} trên 15` }, Array.from({ length: 15 }, (_, i) => h("li", { "data-on": String(i < item.level), "data-milestone": String(R.milestones.includes(i + 1)) }, R.milestones.includes(i + 1) ? `+${i + 1}` : "")));
      if (!item.forge) return [h("p", { class: "group" }, "Cường hóa +15"), steps, h("p", { class: "lead" }, icon("check"), "Vũ khí đã đạt mức rèn cao nhất.")];
      return [
        h("div", { class: "row-between" }, h("p", { class: "group" }, `Cường hóa +${item.level} lên +${next}`), h("span", { class: "chip-flat" }, `${item.forge.chance}% thành công`)), steps,
        cost([["star_coin", item.forge.coins, hero.wallet.star_coin], ["forge_stone", item.forge.stones, hero.wallet.forge_stone]]),
        item.luck ? note("info", `Đã tích ${item.luck}% may mắn từ những lần trượt. Rèn trượt không bao giờ tụt cấp.`) : null,
        button([icon("anvil"), "Rèn ngay"], async () => {
          const answer = await app.ask("/api/lumi/forge", { item: item.code, level: item.level });
          if (!answer) return;
          await app.show.forge(answer.success);
          app.accept(answer.state);
          await reload();
          look();
          app.refreshHub();
          if (answer.milestone) app.toast(`+${answer.level}! Vũ khí tỏa hào quang mới.`, { kind: "good", seconds: 3.4 });
          else app.toast(answer.success ? `Rèn thành công +${answer.level}.` : `Trượt rồi. May mắn tăng lên ${answer.luck}%.`, { kind: answer.success ? "good" : "info", seconds: 2.6 });
        }, "forge", true, hero.wallet.star_coin < item.forge.coins || hero.wallet.forge_stone < item.forge.stones),
      ].filter(Boolean);
    }

    let picking = -1;  // the socket that waits for a gem
    function sockets(item, sheet, reload, find) {
      const gems = sheet.data.armory.gems, held = (slot) => gems.find((gem) => gem.code === item.gems[slot]);
      const set = async (slot, gem) => { const answer = await send("/api/lumi/forge/socket", { item: item.code, slot, gem }, async () => { picking = -1; await reload(); }); if (answer) { audio.play(gem ? "tempered" : "tick"); haptic.success(); } };
      const slots = h("ul", { class: "sockets" }, [0, 1, 2].map((slot) => {
        const gem = held(slot), open = slot < item.sockets;
        return h("li", {}, h("button", { type: "button", class: "slot", "data-found": String(Boolean(gem)), "aria-pressed": String(picking === slot), "data-key": `socket-${slot}`, disabled: !open, onclick: () => { picking = picking === slot ? -1 : slot; haptic.select(); sheet.refresh(); } },
          gem ? [picture(gem.code, gem.name), h("span", {}, gem.name), h("small", {}, `+${gem.value}% ${STAT[gem.stat]}`)] : [icon(open ? "plus" : "lock"), h("span", {}, open ? "Khảm ngọc" : `Mở ở +${slot === 1 ? 7 : 12}`)]));
      }));
      const mine = gems.filter((gem) => gem.quantity > 0 && gem.code !== item.gems[picking]);
      return [h("p", { class: "group" }, "Khảm ngọc"), slots, picking < 0 || picking >= item.sockets ? null : h("div", { class: "slots" }, held(picking) ? h("button", { type: "button", class: "slot", "data-key": "take-out", onclick: () => set(picking, "") }, icon("minus"), h("span", {}, "Tháo ra")) : null,
        mine.length ? mine.map((gem) => h("button", { type: "button", class: "slot", "data-key": `put-${gem.code}`, onclick: () => set(picking, gem.code) }, picture(gem.code), h("span", {}, gem.name), h("small", {}, `+${gem.value}% ${STAT[gem.stat]} · có ${gem.quantity}`))) : held(picking) ? null : h("p", { class: "lead" }, icon("gem"), "Chưa có ngọc rời. Ải trùm và Tiệm mảnh có ngọc."))];
    }

    function gemShelf(armory, hero, sheet, reload) {
      const merge = async (gem) => { const answer = await send("/api/lumi/forge/merge", { gem: gem.code }, reload); if (answer) { audio.play("tempered"); haptic.success(); good(`Ghép thành ${answer.name}.`); } };
      return [h("p", { class: "lead" }, icon("gem"), `Ghép ${armory.merge} viên cùng cấp thành 1 viên cấp cao hơn.`),
        h("div", { class: "gem-grid" }, armory.gems.map((gem) => h("button", { type: "button", class: "slot", "data-found": String(gem.quantity > 0), "data-ready": String(gem.quantity >= armory.merge && gem.level < 5), "data-key": gem.code,
          "aria-label": `${gem.name}, có ${gem.quantity} viên, cộng ${gem.value}% ${STAT[gem.stat]}${gem.quantity >= armory.merge && gem.level < 5 ? ", chạm để ghép" : ""}`,
          onclick: () => (gem.level >= 5 ? app.toast(`${gem.name} đã ở cấp cao nhất.`) : gem.quantity >= armory.merge ? merge(gem) : app.toast(`Cần ${armory.merge} viên ${gem.name} để ghép, bạn có ${gem.quantity}.`)) },
          picture(gem.code), h("b", {}, `Cấp ${gem.level}`), h("small", {}, gem.quantity ? `×${gem.quantity}` : `+${gem.value}%`))))];
    }

    // --- Skills and talents -------------------------------------------------------------------------------------------------------------
    let skillTab = "skills";
    function skills() {
      panel("abilities", "Kỹ năng & thiên phú", "/api/lumi/hero", ({ hero }, sheet, reload) => {
        const toggle = (skill) => {
          const on = hero.skills.includes(skill.code);
          if (!on && hero.skills.length >= hero.slots) { app.toast(hero.slots < 3 ? `Bạn có ${hero.slots} ô kỹ năng. Tiến hóa LUMI để mở thêm.` : "Đủ 3 kỹ năng rồi. Bỏ bớt một kỹ năng trước nhé."); return null; }
          return send("/api/lumi/hero/skills", { skills: on ? hero.skills.filter((code) => code !== skill.code) : [...hero.skills, skill.code] }, reload).then((answer) => { if (answer) haptic.select(); });
        };
        const list = skillTab === "skills" ? [
          h("p", { class: "lead" }, icon("swords"), `Đang trang bị ${hero.skills.length}/${hero.slots}. Kỹ năng tự tung khi hồi xong.`),
          h("ul", { class: "quests" }, hero.skill_book.map((skill) => h("li", { class: "quest", "data-ready": String(hero.skills.includes(skill.code)) }, h("div", { class: "quest-main" }, h("strong", {}, skill.name), h("small", {}, `${skill.text} Hồi chiêu ${skill.cooldown} giây.`)),
            skill.open ? button(hero.skills.includes(skill.code) ? "Bỏ ra" : "Trang bị", () => toggle(skill), `skill-${skill.code}`, !hero.skills.includes(skill.code)) : h("span", { class: "quest-state" }, icon("lock"), `Cấp ${skill.level}`))))]
          : [h("p", { class: "lead" }, icon("up"), hero.talent_points ? `Bạn có ${hero.talent_points} điểm thiên phú.` : "Mỗi lần lên cấp nhận 1 điểm thiên phú."),
            h("ul", { class: "quests" }, hero.talents.map((talent) => h("li", { class: "quest", "data-ready": String(talent.level > 0) }, h("div", { class: "quest-main" }, h("strong", {}, `${talent.name} ${talent.level}/${talent.max}`), meter(talent.level, talent.max, talent.name), h("small", {}, talent.open ? talent.text : `${talent.text}. Mở khi đã dùng ${talent.need} điểm.`)),
              talent.level >= talent.max ? h("span", { class: "quest-state" }, icon("check"), "Tối đa") : button("Học", async () => { if (await send("/api/lumi/hero/talent", { talent: talent.code }, reload)) { haptic.success(); audio.play("tempered"); } }, `talent-${talent.code}`, true, !talent.open || !hero.talent_points)))),
            hero.reset_cost ? twice([icon("refresh"), `Tẩy lại từ đầu · ${number(hero.reset_cost)} Xu Sao`], async () => { if (await send("/api/lumi/hero/talent/reset", {}, reload)) good("Đã hoàn lại mọi điểm thiên phú."); }, "reset") : null];
        return [tabs([["skills", "Kỹ năng"], ["talents", "Thiên phú"]], skillTab, (code) => { skillTab = code; sheet.refresh(); }), ...list].filter(Boolean);
      });
    }

    // --- The codex of a hundred forms --------------------------------------------------------------------------------------------------------
    let set = 0;
    function forms() {
      let shown = "";
      panel("forms", "Sổ tay 100 hóa hình", "/api/lumi/forms", (data, sheet, reload) => {
        const { forms: book, hero } = data;
        const mine = /^lumi_/.test(hero.skin) ? R.skins[hero.skin].set : 1, at = book.pages.find((one) => one.set === (set || mine)), { bonus } = at, need = [Math.ceil(at.skins.length / 2), at.skins.length];
        return [
          h("div", { class: "row-between" }, h("span", { class: "chip-flat" }, icon("shirt"), `${book.count}/${book.total} hóa hình`), h("span", { class: "chip-flat" }, icon("up"), ["atk", "def", "hp"].map((stat) => `${STAT[stat]} +${book.bonus[stat]}%`).join(" · "))),
          kit.strip("Hệ hóa hình", book.pages.map((one) => h("button", { type: "button", class: "chip", "aria-pressed": String(one === at), "data-key": `set-${one.set}`, onclick: () => { set = one.set; haptic.select(); sheet.refresh(); } }, h("b", {}, `${one.count}/${one.skins.length}`), one.short))),
          h("p", { class: "group" }, at.name),
          h("div", { class: "quest", "data-ready": String(bonus.active > 0) }, h("div", { class: "quest-main" }, h("strong", {}, `Buff vĩnh viễn ${bonus.stats}: ${bonus.active ? `+${bonus.active}%` : "chưa có"}`), meter(at.count, need[1], at.name), h("small", {}, `Đủ ${need[0]}: +${bonus.half}% · đủ ${need[1]}: +${bonus.full}%`))),
          h("div", { class: "shelf shelf-3" }, at.skins.map((skin) => h("button", { type: "button", class: "card", "data-key": skin.code, "data-rarity": skin.rarity, "data-owned": String(skin.owned), "aria-pressed": String(hero.skin === skin.code), onclick: () => { shown = skin.code; haptic.select(); formPage(sheet, reload, () => shown); } },
            skinPicture(skin.code), h("span", { class: "card-name" }, skin.name), h("span", { class: "card-status" }, skin.owned ? [icon("star", "solid"), String(skin.star)] : [icon("lock"), `${skin.shards}/${skin.unlock}`])))),
        ];
      }, undress);
    }

    function formPage(sheet, reload, current) {
      const find = () => sheet.data.forms.pages.flatMap((one) => one.skins).find((one) => one.code === current());
      app.setPreview({ skin: current() });
      sheet.page(find().name, () => {
        const skin = find(), { hero } = sheet.data, worn = hero.skin === skin.code;
        return [
          h("div", { class: "detail-top" }, skinPicture(skin.code, skin.name), h("div", {}, h("p", { class: "detail-kind" }, `#${String(skin.no).padStart(3, "0")}`, badge(skin.rarity), element(skin.element)), h("p", { class: "detail-text" }, skin.text))),
          skin.owned ? worn ? h("p", { class: "lead" }, icon("check"), "LUMI đang mặc hóa hình này.") : button([icon("check"), "Hóa hình"], async () => { if (await app.equip("skin", skin.code)) { await reload(); app.refreshHub(); } }, "wear", true) : note("info", "Đang mặc thử trên sân khấu. Xoay LUMI để ngắm đủ 360°."),
          ...growth(skin, hero, reload, { keep: skin.no === 1, inUse: worn }),
        ].filter(Boolean);
      }, undress);
    }

    // --- The star egg -------------------------------------------------------------------------------------------------------------------------------
    function gacha() {
      panel("gacha", "Ấp Trứng Sao", "/api/lumi/gacha", ({ gacha: at }) => {
        const pay = (count) => { const missing = Math.max(0, count - at.eggs), price = missing * at.price; return button(h("span", { class: "duel-button" }, h("b", {}, `Ấp ${count} trứng`), h("small", {}, price ? `${count > missing ? `${count - missing} trứng + ` : ""}${number(price)} điểm` : `Dùng ${count} trứng sẵn`)), () => hatch(count, at.price), `hatch-${count}`, count === 10, price > app.state.points); };
        return [
          h("div", { class: "egg-top" }, picture("gacha_egg", "Trứng Sao"), h("div", {}, h("strong", {}, `Bạn có ${number(at.eggs)} trứng`), h("p", {}, "Hóa hình, vũ khí và thú cưỡi. Món đã có sẽ đổi thành mảnh để lên sao."), kit.points(app.state.points))),
          h("div", { class: "two" }, pay(1), pay(10)),
          h("div", { class: "pity" }, h("div", {}, h("span", {}, `Chắc chắn Sử thi trở lên trong ${at.epic_in} trứng`), meter(at.pity_epic - at.epic_in, at.pity_epic, "Bảo hiểm Sử thi")), h("div", {}, h("span", {}, `Chắc chắn Thần thoại trong ${at.mythic_in} trứng`), meter(at.pity_mythic - at.mythic_in, at.pity_mythic, "Bảo hiểm Thần thoại"))),
          h("p", { class: "group" }, "Tỉ lệ mỗi trứng"), h("ul", { class: "odds" }, RANKS.map((code) => h("li", {}, badge(code), h("b", {}, `${at.rates[code]}%`)))),
          app.state.points < at.price && !at.eggs ? kit.shortNote() : null,
        ].filter(Boolean);
      });
    }

    async function hatch(count, price) {
      const answer = await app.ask("/api/lumi/gacha", { count, price }, () => hatch(count, price));
      if (!answer) return;
      app.sheets.close(true);
      const best = answer.results.reduce((top, one) => (RANKS.indexOf(one.rarity) > RANKS.indexOf(top) ? one.rarity : top), "common");
      const { promise, skip } = app.show.hatch(best), layer = { close: skip };
      const tap = h("button", { type: "button", class: "skip-scene", onclick: skip }, "Chạm để mở nhanh");
      document.getElementById("overlay").replaceChildren(tap);
      app.telegram.push(layer);
      await promise;
      app.telegram.pop(layer);
      tap.remove();
      app.accept(answer.state);
      app.refreshHub();
      dialog(count > 1 ? "Mười quả Trứng Sao" : answer.results[0].name, h("ul", { class: "hatch", "data-count": count }, answer.results.map((one, i) => h("li", { "data-rarity": one.rarity, style: `animation-delay:${i * 70}ms` },
        picture(one.code, one.name), h("strong", {}, one.name), badge(one.rarity), h("small", {}, one.new ? "Mới!" : `+${one.shards} mảnh`)))), [["Xong", null], [`Ấp tiếp ${count}`, gacha]]);
    }

    // --- Shard shop and furnace ----------------------------------------------------------------------------------------------------------------------
    let shopTab = "shop";
    function exchange() {
      let heap = null;
      const gather = async (sheet) => {
        try {
          const [gear_, book] = await Promise.all([app.api.get("/api/lumi/armory"), app.api.get("/api/lumi/forms")]);
          const things = [...gear_.armory.weapons, ...gear_.armory.mounts, ...book.forms.pages.flatMap((one) => one.skins)].filter((one) => one.shards > 0).map((one) => ({ ...one, kind: "shards", have: one.shards, title: `Mảnh ${one.name}` }));
          heap = [...(app.state.shards ? [{ code: "skin_shard", kind: "gem", have: app.state.shards, title: "Mảnh Skin" }] : []), ...gear_.armory.gems.filter((gem) => gem.quantity).map((gem) => ({ code: gem.code, kind: "gem", have: gem.quantity, title: gem.name })), ...things];
        } catch (error) { if (app.locked(error)) return; heap = []; app.toast(error.message, { kind: "error" }); }
        sheet.refresh();
      };
      panel("exchange", "Tiệm mảnh & lò phân rã", "/api/lumi/exchange", ({ shop }, sheet, reload) => {
        const head = tabs([["shop", "Tiệm hôm nay"], ["melt", "Lò phân rã"]], shopTab, (code) => { shopTab = code; sheet.refresh(); });
        const purse = h("p", { class: "lead" }, icon("gem"), `Bạn có ${number(shop.essence)} Tinh Hoa 4D. ${shopTab === "shop" ? `Hàng mới sau ${duration(app.until(shop.resets_at), true)}.` : "Bỏ mảnh và ngọc thừa vào lò để lấy thêm."}`);
        if (shopTab === "shop") return [head, purse, h("div", { class: "shelf" }, shop.offers.map((offer) => h("div", { class: "card offer", "data-rarity": offer.rarity }, picture(offer.code), h("span", { class: "card-name" }, offer.what === "shards" ? `Mảnh ${offer.name}` : offer.name), h("small", {}, `×${offer.quantity} · còn ${offer.left} lượt`),
          button([h("img", { src: app.images("item-essence_4d"), alt: "", width: 20, height: 20 }), number(offer.cost)], async () => { const answer = await send("/api/lumi/exchange", { slot: offer.slot, item: offer.code }, reload); if (answer) { audio.play("coin"); haptic.success(); good(`Đã đổi ${answer.quantity} ${answer.what === "shards" ? "mảnh " : ""}${answer.name}.`); } }, `offer-${offer.slot}`, true, !offer.left || shop.essence < offer.cost))))];
        if (!heap) { gather(sheet); return [head, purse, h("p", { class: "lead", role: "status" }, "Đang gom đồ thừa…")]; }
        return [head, purse, heap.length ? h("ul", { class: "ranks" }, heap.map((one) => h("li", {}, picture(one.code), h("div", {}, h("strong", {}, one.title), h("small", {}, `Đang có ${number(one.have)}${one.kind === "shards" && !one.owned ? ` · cần ${one.unlock} để mở khóa` : ""}`)),
          twice("Phân rã", async () => { const answer = await send("/api/lumi/melt", { kind: one.kind, item: one.code, quantity: one.have }, async () => { heap = null; await reload(); }); if (answer) { audio.play("fire"); haptic.success(); good(`Nhận ${number(answer.essence)} Tinh Hoa 4D.`); } }, `melt-${one.code}`)))) : h("div", { class: "empty" }, icon("flame"), h("p", {}, "Không có gì thừa để phân rã."))];
      });
    }

    return { gear, skills, forms, gacha, exchange };
  }

  Object.assign(LUMI, { createArmory });
})(typeof window === "undefined" ? globalThis : window);
