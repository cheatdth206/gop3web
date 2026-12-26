/* The drawers: food, bath, shop and storage, skins, chat, points, profile. ``app`` is the object from app.js. */
(function (root) {
  "use strict";

  const LUMI = (root.LUMI = root.LUMI || {});
  const { h, icon, number, duration } = LUMI;

  const STAT = { fullness: ["No", "food"], energy: ["Năng lượng", "bolt"], happiness: ["Vui vẻ", "heart"], cleanliness: ["Sạch", "bath"], exp: ["EXP", "star"] };
  const KIND = { food: "Món ăn", care: "Chăm sóc", tool: "Dụng cụ", aura: "Hào quang", accessory: "Phụ kiện", skin: "Skin", material: "Nguyên liệu", gem: "Ngọc", egg: "Trứng", ticket: "Vé" };
  const RARITY = { common: "Thường", rare: "Hiếm", epic: "Sử thi", legendary: "Huyền thoại", mythic: "Thần thoại" };
  const THEMES = [["", "Tất cả"], ["classic", "Cổ điển"], ["cyber", "Cyberpunk"], ["myth", "Thần thoại"], ["royal", "Hoàng gia"],
    ["cosmos", "Vũ trụ"], ["element", "Nguyên tố"], ["festival", "Lễ hội"]];
  const SOURCES = { order_base: "receipt", order_adjust: "receipt", welcome_bonus: "gift", purchase: "shop", chat_fee: "chat", staff_adjust: "star", merge: "star",
    quest: "check", quiz: "quiz", referral: "users", expedition: "rocket", training: "bolt", upgrade: "up" };
  /** The picture of anything the server can name: forms and skins, gems of any level, weapons, mounts, food. */
  const art = (code) => (/^(item|skin)-/.test(code) ? code : /^gem_[a-z]+_\d$/.test(code) ? `item-${code.replace(/_\d$/, "")}`
    : code.startsWith("lumi_") || (code.startsWith("skin_") && code !== "skin_shard") ? `skin-${code}` : `item-${code}`);
  const LOOT = { exp: "EXP", points: "Điểm", star_coin: "Xu Sao", forge_stone: "Đá Rèn", essence_4d: "Tinh Hoa 4D", gacha_egg: "Trứng Sao", sweep_ticket: "Vé Càn Quét", skin_shard: "Mảnh Skin" };
  function lootName(code, app) {
    const R = LUMI.REGISTRY, gem = /^(gem_[a-z]+)_(\d)$/.exec(code);
    if (gem) return `${R.gems[gem[1]].name} cấp ${gem[2]}`;
    const known = LOOT[code] || (R.skins[code] || R.weapons[code] || R.mounts[code] || {}).name || (app.shop.find((item) => item.code === code) || {}).name;
    return known || "Quà bí ẩn";
  }
  const badge = (rarity) => LUMI.h("span", { class: "rarity", "data-rarity": rarity }, RARITY[rarity] || rarity);

  function createDrawers(app) {
    const { sheets, audio, haptic } = app;
    const picture = (code, name) => h("img", { class: "item-picture", src: app.images(art(code)), alt: name || "", width: 96, height: 96, decoding: "sync" });
    const owned = (item) => app.state.inventory[item.code] || 0;
    const find = (code) => app.shop.find((item) => item.code === code);
    const points = (value) => h("span", { class: "points" }, icon("star"), `${number(value)} điểm`);

    const gains = (item) => h("ul", { class: "gains", "aria-label": "Tác dụng" }, Object.keys(STAT).filter((name) => item.gains[name]).map((name) =>
      h("li", {}, icon(STAT[name][1]), `+${item.gains[name]} ${STAT[name][0]}`)));

    const note = (kind, ...content) => h("p", { class: "note", "data-kind": kind }, icon({ info: "info", moon: "moon", warn: "alert" }[kind]), h("span", {}, ...content));

    /** A button that shows it is working and cannot be pressed twice. */
    function action(label, run, extra = {}) {
      const { disabled, ...props } = extra;
      const button = h("button", { type: "button", class: "button", ...props }, label);
      button.disabled = Boolean(disabled);
      button.addEventListener("click", async () => {
        if (button.disabled) return;
        button.disabled = true;
        button.dataset.busy = "true";
        try { await run(); } finally { button.disabled = Boolean(disabled); delete button.dataset.busy; }
      });
      return button;
    }

    /** What the customer pays and keeps, always written out before the button. */
    function bill(cost) {
      const left = app.state.points - cost;
      return h("dl", { class: "bill" }, h("div", {}, h("dt", {}, "Đang có"), h("dd", {}, points(app.state.points))),
        h("div", {}, h("dt", {}, "Giá"), h("dd", {}, points(cost))),
        h("div", { "data-short": String(left < 0) }, h("dt", {}, left < 0 ? "Còn thiếu" : "Còn lại"), h("dd", {}, points(Math.abs(left)))));
    }
    const shortNote = () => note("info", "Điểm đến từ đơn hàng DTHub đã hoàn tất. Xoa đầu, ly sữa mỗi ngày và trò chơi thì luôn miễn phí.");

    // --- Food and bath --------------------------------------------------------------------------------------------
    function status(item) {
      if (item.daily) return app.state.daily_ready ? "Miễn phí" : "Mai có tiếp";
      const count = owned(item);
      if (item.permanent) return count ? "Đã sở hữu" : `${number(item.price)} điểm`;
      return count ? `Đang có ${count}` : `${number(item.price)} điểm`;
    }

    function card(item, onPick) {
      const have = item.daily ? app.state.daily_ready : owned(item) > 0;
      const worn = item.permanent && app.state[item.kind] === item.code;
      return h("button", { type: "button", class: "card", "data-key": item.code, "data-have": String(have), "data-rarity": item.rarity, onclick: () => onPick(item) },
        picture(item.code), item.rarity ? badge(item.rarity) : null, h("span", { class: "card-name" }, item.name),
        h("span", { class: "card-status" }, worn ? icon("check") : have ? icon(item.daily ? "gift" : "bag") : item.daily ? icon("clock") : icon("star"), worn ? "Đang mặc" : status(item)));
    }

    /** Use one item now: from storage, today's free one, or bought with one clear confirmation. */
    function useButtons(item, sheet) {
      const verb = item.kind === "care" ? (item.code === "galaxy_foam" ? "Tắm bọt" : "Tắm cho LUMI") : "Cho LUMI ăn";
      const ready = item.daily ? app.state.daily_ready : owned(item) > 0;
      const use = async (price) => { if (await app.use(item, price)) sheet.close(); };
      if (app.state.sleeping) return [note("moon", "LUMI đang ngủ. Đánh thức bé trước nhé."), action([icon("sun"), "Đánh thức LUMI"], async () => { await app.wake(); sheet.refresh(); }, { class: "button button-main" })];
      if (item.daily && !ready) return [note("info", `Hôm nay LUMI đã uống rồi. Ly mới có sau ${duration(app.until(app.state.daily_reset_at))}.`)];
      if (ready) return [action([icon(item.kind === "care" ? "bath" : "food"), verb], () => use(), { class: "button button-main", "data-key": "use" })];
      const short = app.state.points < item.price;
      return [bill(item.price), short ? shortNote() : null,
        action(short ? `Thiếu ${number(item.price - app.state.points)} điểm` : [icon("star"), `Mua và dùng ngay · ${number(item.price)} điểm`], () => use(item.price),
          { class: "button button-main", disabled: short, "data-key": "use" })];
    }

    function extras(item) {
      const lines = [];
      if (item.buff) lines.push(`+${item.buff[0]}% EXP trong ${duration(item.buff[1])}`);
      if (item.mood) lines.push(`LUMI phấn khích trong ${duration(item.mood[1])}`);
      if (item.perk) lines.push(`Nội tại: ${item.perk}`);
      return lines.length ? h("ul", { class: "perks" }, lines.map((line) => h("li", {}, icon("star"), line))) : null;
    }

    function itemPage(item, sheet, buttons) {
      return () => h("div", { class: "detail" }, h("div", { class: "detail-top" }, picture(item.code, item.name),
        h("div", {}, h("p", { class: "detail-kind" }, item.rarity ? badge(item.rarity) : null, KIND[item.kind], h("span", {}, status(item))), h("p", { class: "detail-text" }, item.text),
          Object.keys(item.gains).length ? gains(item) : null, extras(item))), buttons(item, sheet));
    }

    /** The soft brush: bought once, used again after a short rest. */
    function brushButtons(item, sheet) {
      if (!owned(item)) {
        const short = app.state.points < item.price;
        return [bill(item.price), short ? shortNote() : null,
          action(short ? `Thiếu ${number(item.price - app.state.points)} điểm` : [icon("star"), `Mua dùng mãi · ${number(item.price)} điểm`],
            async () => { if (await app.buy(item, 1)) sheet.refresh(); }, { class: "button button-main", disabled: short, "data-key": "buy" })];
      }
      if (app.state.sleeping) return [note("moon", "LUMI đang ngủ. Đánh thức bé trước nhé.")];
      const left = app.cooldown("groom");
      if (left > 0) return [note("info", `LUMI vẫn mượt. Chải tiếp được sau ${duration(left)}.`)];
      return [action([icon("brush"), "Chải lông cho LUMI"], async () => { if (await app.groom()) sheet.close(); }, { class: "button button-main", "data-key": "groom" })];
    }

    /** Eggs and tickets are used where they belong. */
    const PLACES = { egg: ["egg", "Đến nơi ấp trứng", "gacha"], ticket: ["map", "Đến Chiến dịch", "campaign"] };
    function placeButtons(item) {
      const [name, label, place] = PLACES[item.kind];
      return [action([icon(name), label], () => app.adventure[place](), { class: "button button-main", "data-key": "place" })];
    }

    const buttonsFor = (item) => (PLACES[item.kind] ? placeButtons : item.kind === "tool" ? brushButtons : item.permanent ? wearButtons : useButtons);

    function food() {
      sheets.show({ id: "food", title: "Cho LUMI ăn", build: (sheet) => {
        const open = (item) => sheet.page(item.name, itemPage(item, sheet, useButtons), () => app.setPreview(null));
        return h("div", { class: "shelf" }, app.shop.filter((item) => item.kind === "food").map((item) => card(item, open)));
      } });
    }

    function bath() {
      sheets.show({ id: "bath", title: "Tắm và chải lông", build: (sheet) => {
        const open = (item) => sheet.page(item.name, itemPage(item, sheet, buttonsFor(item)));
        const left = app.cooldown("bathe");
        return [
          h("p", { class: "lead" }, icon(left > 0 ? "clock" : "bath"), left > 0 ? `Lượt tắm miễn phí tiếp theo có sau ${duration(left)}.` : "Lượt tắm miễn phí đang chờ bạn."),
          left > 0 ? null : action([icon("bath"), "Tắm miễn phí"], async () => { sheet.close(); app.bathe(); }, { class: "button button-main", "data-key": "free-bath" }),
          h("div", { class: "shelf" }, app.shop.filter((item) => item.kind === "care" || item.kind === "tool").map((item) => card(item, open))),
        ].filter(Boolean);
      } });
    }

    // --- Shop and storage -----------------------------------------------------------------------------------------
    function wearButtons(item, sheet) {
      const worn = app.state[item.kind] === item.code;
      const preview = app.preview && app.preview[item.kind] === item.code;
      const look = h("button", { type: "button", class: "button", "aria-pressed": String(Boolean(preview)), "data-key": "preview", onclick: () => {
        app.setPreview(preview ? null : { [item.kind]: item.code });
        haptic.select();
        sheet.refresh();
      } }, icon("eye"), preview ? "Dừng xem thử" : "Xem thử trên LUMI");
      if (owned(item)) {
        return [action(worn ? "Tháo ra" : [icon("check"), "Mặc cho LUMI"], async () => { await app.equip(item.kind, worn ? "" : item.code); sheet.refresh(); }, { class: `button ${worn ? "" : "button-main"}`, "data-key": "wear" })];
      }
      const short = app.state.points < item.price;
      return [look, bill(item.price), short ? shortNote() : null,
        action(short ? `Thiếu ${number(item.price - app.state.points)} điểm` : [icon("star"), `Mua dùng mãi · ${number(item.price)} điểm`], async () => {
          if (await app.buy(item, 1)) { await app.equip(item.kind, item.code); sheet.refresh(); }
        }, { class: "button button-main", disabled: short, "data-key": "buy" })];
    }

    let quantity = 1;
    function stockButtons(item, sheet) {
      if (item.daily) return useButtons(item, sheet);
      const cost = item.price * quantity, short = app.state.points < cost;
      const change = (by) => { quantity = Math.min(20, Math.max(1, quantity + by)); haptic.select(); sheet.refresh(); };
      const step = (by, name, label) => {
        const button = h("button", { type: "button", class: "icon-button", "aria-label": label, "data-key": name, onclick: () => change(by) }, icon(name));
        button.disabled = by < 0 ? quantity <= 1 : quantity >= 20;
        return button;
      };
      return [h("div", { class: "stepper", role: "group", "aria-label": "Số lượng" }, h("span", {}, "Số lượng"), step(-1, "minus", "Bớt một"), h("output", { "aria-live": "polite" }, String(quantity)), step(1, "plus", "Thêm một")),
        bill(cost), short ? shortNote() : null,
        action(short ? `Thiếu ${number(cost - app.state.points)} điểm` : [icon("bag"), `Mua cất kho · ${number(cost)} điểm`], async () => {
          if (await app.buy(item, quantity)) { quantity = 1; sheet.refresh(); }
        }, { class: "button button-main", disabled: short, "data-key": "buy" }),
        owned(item) ? action([icon("food"), `Dùng ngay (đang có ${owned(item)})`], async () => { if (await app.use(item)) sheet.close(); }, { "data-key": "use" }) : null];
    }

    let tab = "food";
    const TABS = [["food", "Món ăn"], ["aura", "Hào quang"], ["accessory", "Phụ kiện"], ["skin", "Skin"]];
    const inTab = (item) => item.kind === tab || (tab === "food" && item.kind === "care") || (tab === "accessory" && item.kind === "tool");
    const openItem = (item, sheet) => {
      quantity = 1;
      sheet.page(item.name, itemPage(item, sheet, item.permanent ? buttonsFor(item) : stockButtons), () => app.setPreview(null));
    };

    function shop(start) {
      if (start) tab = start;
      return sheets.show({ id: "shop", title: "Cửa hàng", build: (sheet) => [
        h("div", { class: "tabs", role: "tablist", "aria-label": "Loại món" }, TABS.map(([code, name]) => h("button", { type: "button", role: "tab", class: "tab", "aria-selected": String(tab === code), "data-key": `tab-${code}`,
          onclick: () => { tab = code; haptic.select(); sheet.refresh(); sheet.body.scrollTop = 0; } }, name))),
        h("div", { class: "shelf", role: "tabpanel" }, app.shop.filter(inTab).map((item) => card(item, () => openItem(item, sheet))))] });
    }

    function storage() {
      sheets.show({ id: "storage", title: "Kho của LUMI", build: (sheet) => {
        const mine = app.shop.filter((item) => owned(item) > 0 || (item.daily && app.state.daily_ready));
        const groups = [["Dùng được ngay", mine.filter((item) => !item.permanent)], ["Tủ đồ của LUMI", mine.filter((item) => item.permanent)]].filter(([, list]) => list.length);
        const open = (item) => sheet.page(item.name, itemPage(item, sheet, buttonsFor(item)), () => app.setPreview(null));
        const shards = app.state.shards || 0;
        return [
          shards ? h("p", { class: "lead" }, icon("shirt"), `Bạn đang có ${number(shards)} mảnh trang phục. Ghép skin trong tủ đồ.`) : null,
          ...groups.flatMap(([name, list]) => [h("h3", { class: "group" }, name), h("div", { class: "shelf" }, list.map((item) => card(item, open)))]),
          groups.length ? null : h("div", { class: "empty" }, icon("bag"), h("p", {}, "Kho đang trống. Món bạn mua cất sẽ nằm ở đây.")),
          h("button", { type: "button", class: "button", onclick: () => shop("food") }, icon("shop"), "Sang Cửa hàng"),
        ].filter(Boolean);
      } });
    }

    // --- Skins ----------------------------------------------------------------------------------------------------
    let theme = "";

    /** Every skin there is: owned ones can be worn, the others tried on, bought or pieced together from shards. */
    function skins() {
      let list = null, failed = "";
      const load = async () => {
        try {
          const data = await app.api.get("/api/lumi/wardrobe");
          list = data.skins;
          failed = "";
          app.accept(data.state);
        } catch (error) { failed = error.message; }
        sheet.refresh();
      };
      const have = (skin) => skin.free || skin.owned || (app.state.inventory[skin.code] || 0) > 0;
      const tag = (skin) => (app.state.skin === skin.code ? "Đang mặc" : have(skin) ? "Đã có" : skin.price ? `${number(skin.price)} điểm` : `${number(skin.craft)} mảnh`);

      const detail = (code) => () => {
        const skin = list.find((entry) => entry.code === code);
        const worn = app.state.skin === code, mine = have(skin), shards = app.state.shards || 0;
        const trying = app.preview && app.preview.skin === code;
        const item = find(code);
        const short = Boolean(item) && app.state.points < item.price;
        return h("div", { class: "detail" },
          h("div", { class: "detail-top" }, picture(skin.free ? `skin-${code}` : code, skin.name),
            h("div", {}, h("p", { class: "detail-kind" }, badge(skin.rarity), skin.theme_name, h("span", {}, tag(skin))),
              h("p", { class: "detail-text" }, skin.text),
              skin.perk ? h("ul", { class: "perks" }, h("li", {}, icon("star"), `Nội tại: ${skin.perk}`)) : null)),
          worn ? null : h("button", { type: "button", class: "button", "aria-pressed": String(Boolean(trying)), "data-key": "preview", onclick: () => {
            app.setPreview(trying ? null : { skin: code });
            haptic.select();
            sheet.refresh();
          } }, icon("eye"), trying ? "Dừng xem thử" : "Xem thử trên LUMI"),
          worn ? note("info", "LUMI đang mặc bộ này.") : null,
          !worn && mine ? action([icon("check"), "Mặc cho LUMI"], async () => { if (await app.equip("skin", code)) sheet.refresh(); }, { class: "button button-main", "data-key": "wear" }) : null,
          !mine && item ? bill(item.price) : null,
          !mine && item ? action(short ? `Thiếu ${number(item.price - app.state.points)} điểm` : [icon("star"), `Mua dùng mãi · ${number(item.price)} điểm`], async () => {
            if (await app.buy(item, 1)) { await app.equip("skin", code); await load(); }
          }, { class: `button ${short ? "" : "button-main"}`, disabled: short, "data-key": "buy" }) : null,
          !mine && skin.craft ? action([icon("shirt"), `Ghép bằng mảnh · ${number(shards)}/${number(skin.craft)}`], async () => {
            if (await app.craft(code)) await load();
          }, { disabled: shards < skin.craft, "data-key": "craft" }) : null,
          !mine && !item ? note("info", "Skin này không bán. Kiếm mảnh trang phục từ thám hiểm, nhiệm vụ tuần và thành tựu rồi ghép.") : null);
      };

      const tile = (skin) => h("button", { type: "button", class: "card", "data-key": skin.code, "data-have": String(have(skin)), "data-rarity": skin.rarity,
        "aria-pressed": String(app.state.skin === skin.code), onclick: () => sheet.page(skin.name, detail(skin.code), () => app.setPreview(null)) },
        picture(`skin-${skin.code}`), badge(skin.rarity), h("span", { class: "card-name" }, skin.name),
        h("span", { class: "card-status" }, icon(app.state.skin === skin.code ? "check" : have(skin) ? "gift" : skin.price ? "star" : "shirt"), tag(skin)));

      const sheet = sheets.show({ id: "skins", title: "Tủ skin", build: () => {
        if (failed) return h("div", { class: "empty" }, icon("wifi"), h("p", {}, failed), action("Thử lại", load));
        if (!list) return h("p", { class: "lead", role: "status" }, "Đang mở tủ đồ…");
        // The hundred forms have their own book. The ones in hand can be worn from here as well.
        const isForm = (skin) => /^lumi_/.test(skin.code), sold = list.filter((skin) => !isForm(skin)), forms = list.filter((skin) => isForm(skin) && have(skin));
        const shown = theme ? sold.filter((skin) => skin.theme === theme) : [...forms, ...sold];
        return [
          h("p", { class: "lead" }, icon("shirt"), `Đã sưu tầm ${sold.filter(have).length}/${sold.length} skin · ${number(app.state.shards || 0)} mảnh`),
          action([icon("book"), `Sổ tay 100 hóa hình · đang có ${forms.length}`], () => app.adventure.forms(), { "data-key": "forms" }),
          h("div", { class: "chips", role: "group", "aria-label": "Chủ đề" }, THEMES.map(([code, name]) => h("button", { type: "button", class: "chip", "data-key": `theme-${code || "all"}`,
            "aria-pressed": String(theme === code), onclick: () => { theme = code; haptic.select(); sheet.refresh(); } }, name))),
          h("div", { class: "shelf" }, shown.map(tile)),
        ];
      } });
      load();
    }

    // --- Chat -----------------------------------------------------------------------------------------------------
    const talk = { turns: null, sending: null, failed: null, draft: "", error: "" };

    // Why the line came from LUMI itself. The first two are normal; anything else is an AI problem, and never costs.
    const NORMAL = ["ai_off", "chosen_free"];
    const noteOf = (turn) => (turn.by !== "fallback" ? (turn.fee ? `${turn.fee} điểm` : "") : NORMAL.includes(turn.reason) ? ""
      : turn.reason === "unsure" ? "LUMI trả lời theo thông tin trên web. Lượt này không trừ điểm." : "AI đang bận nên LUMI tự trả lời. Lượt này không trừ điểm.");

    /** The words, and the page the server put on the last line as a button to tap. The server lets no other link through. */
    function replyView(text) {
      const found = /^([\s\S]*?)\s*(https?:\/\/\S+)$/.exec(text);
      let page = null;
      try { page = found && new URL(found[2]); } catch { page = null; }
      if (!page || (page.protocol !== "https:" && page.origin !== root.location.origin)) return [h("p", {}, text)];
      return [found[1] ? h("p", {}, found[1]) : null, h("a", { class: "say-page", href: page.href, target: "_blank", rel: "noopener",
        onclick: (event) => { event.preventDefault(); app.telegram.openPage(page.href); } }, "Xem trên DTHub")];
    }

    function turnView(turn) {
      const note = noteOf(turn);
      return [h("li", { class: "say say-me" }, h("p", {}, turn.message)),
        h("li", { class: "say say-lumi" }, ...replyView(turn.reply), note ? h("small", {}, note) : null)];
    }

    function terms() {
      const t = app.chat;
      if (!t.messages_left) return "Hôm nay hết lượt nhắn rồi. Mai mình nói tiếp nhé.";
      if (!t.ai_on) return "Trò chuyện miễn phí";
      return t.free_left ? `Còn ${t.free_left} lượt AI miễn phí hôm nay` : `Lượt AI tiếp theo: ${t.next_fee} điểm`;
    }

    async function send(text, options = {}) {
      const message = text.trim();
      if (!message || talk.sending) return;
      talk.error = "";
      talk.failed = null;
      talk.sending = message;
      talk.draft = "";
      drawChat(true);
      app.thinking(true);
      try {
        const answer = await app.say(message, options);
        talk.turns = [...(talk.turns || []).filter((turn) => turn.id !== answer.turn.id), answer.turn].slice(-20);
      } catch (error) {
        talk.error = error.message;
        talk.failed = { message, op: error.offline ? error.op : "", code: error.code, fee: error.data.fee };
        if (["too_fast", "daily_limit"].includes(error.code)) { talk.draft = message; talk.failed = null; }
        haptic.error();
      }
      talk.sending = null;
      app.thinking(false);
      drawChat(true);
    }

    let chatSheet = null, input = null;
    function drawChat(bottom) {
      if (!chatSheet || !chatSheet.isOpen) return;
      const list = chatSheet.node.querySelector(".says");
      list.replaceChildren(...(talk.turns || []).flatMap(turnView),
        ...(talk.turns && !talk.turns.length && !talk.sending ? [h("li", { class: "says-empty" }, "Nhắn LUMI một câu thử xem. Ví dụ: “Hôm nay cậu thế nào?” hoặc “Shop bán những gì?”")] : []),
        ...(talk.sending ? [h("li", { class: "say say-me" }, h("p", {}, talk.sending)), h("li", { class: "say say-lumi", role: "status" }, h("p", { class: "dots", "aria-label": "LUMI đang trả lời" }, h("i"), h("i"), h("i")))] : []),
        ...(talk.failed ? [h("li", { class: "say say-me", "data-failed": "true" }, h("p", {}, talk.failed.message))] : []),
        ...(talk.error ? [h("li", { class: "says-error", role: "alert" }, icon("alert"), h("span", {}, talk.error), ...recovery())] : []));
      chatSheet.node.querySelector(".chat-terms span").textContent = terms();
      const button = chatSheet.node.querySelector(".chat-send");
      button.disabled = Boolean(talk.sending) || !app.chat.messages_left;
      if (input.value !== talk.draft && !input.matches(":focus")) input.value = talk.draft;
      if (bottom) chatSheet.body.scrollTop = chatSheet.body.scrollHeight;
    }

    /** What the customer can do after a refusal or a lost connection. */
    function recovery() {
      const failed = talk.failed;
      if (!failed) return [];
      const again = (label, options) => h("button", { type: "button", class: "chip", onclick: () => send(failed.message, options) }, label);
      if (failed.code === "fee_confirm") return [again(`Gửi, dùng ${failed.fee} điểm`, { fee: failed.fee }), again("Nói chuyện miễn phí", { mode: "free" })];
      if (failed.code === "not_enough_points") return [again("Nói chuyện miễn phí", { mode: "free" })];
      return [again("Gửi lại", { op: failed.op })];
    }

    function chat() {
      input = h("textarea", { class: "chat-input", rows: 1, maxlength: app.chat.max_length, placeholder: "Nhắn cho LUMI…", "aria-label": "Tin nhắn cho LUMI", enterkeyhint: "send",
        oninput: () => { talk.draft = input.value; input.style.height = "auto"; input.style.height = `${Math.min(96, input.scrollHeight)}px`; },
        onkeydown: (event) => { if (event.key === "Enter" && !event.shiftKey && !event.isComposing) { event.preventDefault(); submit(); } } });
      input.value = talk.draft;
      const submit = () => {
        const text = input.value;
        if (!text.trim() || talk.sending) return;
        input.value = "";
        input.style.height = "auto";
        send(text, { fee: app.chat.next_fee || undefined });
      };
      const form = h("form", { class: "chat-form", onsubmit: (event) => { event.preventDefault(); submit(); } }, input,
        h("button", { type: "submit", class: "icon-button chat-send", "aria-label": "Gửi" }, icon("send")));
      const list = h("ul", { class: "says" });
      chatSheet = sheets.show({ id: "chat", title: "Trò chuyện", build: () => list, tools: h("p", { class: "chat-terms" }, icon("chat"), h("span", {}, terms())), onClose: () => { chatSheet = null; } });
      chatSheet.node.appendChild(form);
      drawChat(true);
      if (!talk.turns) {
        app.api.get("/api/lumi/chat").then((data) => { talk.turns = data.turns; app.chat = data.chat; talk.error = ""; drawChat(true); })
          .catch((error) => { talk.error = error.message; drawChat(true); });
      }
    }

    // --- Points ---------------------------------------------------------------------------------------------------
    function history() {
      let entries = null, more = false, failed = "";
      const day = new Intl.DateTimeFormat("vi-VN", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit", timeZone: "Asia/Ho_Chi_Minh" });
      const load = async () => {
        try {
          const last = entries && entries.length ? `?before=${entries[entries.length - 1].id}` : "";
          const page = (await app.api.get(`/api/lumi/history${last}`)).entries;
          entries = [...(entries || []), ...page];
          more = page.length >= 30;
          failed = "";
        } catch (error) { failed = error.message; }
        sheet.refresh();
      };
      const sheet = sheets.show({ id: "points", title: "Điểm của bạn", build: () => [
        h("div", { class: "balance" }, h("span", {}, "Dùng được ngay"), points(app.state.points),
          app.pointsOn ? action([icon("refresh"), "Cập nhật từ đơn hàng"], async () => { await app.sync(true); entries = null; await load(); }) : null),
        failed ? h("div", { class: "empty" }, icon("wifi"), h("p", {}, failed), action("Thử lại", load)) : null,
        entries === null && !failed ? h("p", { class: "lead", role: "status" }, "Đang tải lịch sử…") : null,
        entries && !entries.length ? h("div", { class: "empty" }, icon("star"), h("p", {}, "Chưa có điểm nào. Đơn hàng DTHub hoàn tất sẽ hóa thành sao ở đây.")) : null,
        entries && entries.length ? h("ul", { class: "ledger" }, entries.map((entry) => h("li", {}, icon(SOURCES[entry.kind] || "star"),
          h("div", {}, h("strong", {}, entry.label), h("small", {}, [entry.order_id || entry.note, day.format(new Date(entry.at * 1000))].filter(Boolean).join(" · "))),
          h("b", { "data-sign": entry.points < 0 ? "minus" : "plus" }, `${entry.points > 0 ? "+" : "−"}${number(Math.abs(entry.points))}`)))) : null,
        more ? action("Xem thêm", load) : null,
      ].filter(Boolean) });
      load();
    }

    // --- Profile --------------------------------------------------------------------------------------------------
    function profile() {
      const toggle = (name, text, on, run) => h("button", { type: "button", class: "switch", role: "switch", "aria-checked": String(on), "data-key": name, onclick: () => { run(!on); sheet.refresh(); } }, h("span", {}, text), h("i", { "aria-hidden": "true" }));
      const sheet = sheets.show({ id: "profile", title: "LUMI và bạn", build: () => {
        const s = app.state;
        const nameForm = (key, label, now) => {
          const field = h("input", { class: "field", id: key, maxlength: 24, value: now, autocomplete: "off", "data-key": key, enterkeyhint: "done" });
          return h("form", { class: "rename", onsubmit: async (event) => { event.preventDefault(); if (field.value.trim() !== now && await app.rename({ [key]: field.value })) sheet.refresh(); } },
            h("label", { for: key }, label), h("div", {}, field, h("button", { type: "submit", class: "button" }, "Lưu")));
        };
        return [
          h("div", { class: "level" }, h("strong", {}, `Cấp ${s.level} · ${s.title}`),
            h("span", {}, s.max_level ? "Đã đạt cấp cao nhất" : `Còn ${number(s.exp_to_next - s.exp_in_level)} EXP để lên cấp ${s.level + 1}`)),
          nameForm("pet_name", "Tên thú cưng", s.pet_name),
          nameForm("nickname", `${s.pet_name} gọi bạn là`, s.nickname),
          h("div", { class: "switches" },
            toggle("sound", "Âm thanh", !audio.muted, (on) => { audio.setMuted(!on); app.drawSound(); }),
            toggle("haptic", "Rung nhẹ khi chạm", !haptic.off, (on) => { haptic.setOff(!on); haptic.tap(); }),
            toggle("light", "Chế độ nhẹ (ảnh tĩnh, tiết kiệm pin)", app.show.kind === "lite", (on) => app.useLight(on))),
        ];
      } });
    }

    return { food, bath, shop, storage, skins, chat, history, profile, action, note, bill, shortNote, picture, points, forgetChat() { talk.turns = null; } };
  }

  Object.assign(LUMI, { createDrawers, artOf: art, lootName });
})(typeof window === "undefined" ? globalThis : window);
