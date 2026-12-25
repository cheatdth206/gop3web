/* The drawers: food, bath, shop and storage, skins, chat, points, profile. ``app`` is the object from app.js. */
(function (root) {
  "use strict";

  const LUMI = (root.LUMI = root.LUMI || {});
  const { h, icon, number, duration } = LUMI;

  const STAT = { fullness: ["No", "food"], energy: ["Năng lượng", "bolt"], happiness: ["Vui vẻ", "heart"], exp: ["EXP", "star"] };
  const KIND = { food: "Món ăn", care: "Chăm sóc", aura: "Hào quang", accessory: "Phụ kiện", skin: "Skin" };
  const FREE_SKINS = [["light", "Bento Gốc"], ["anime-paper", "Sakura Locket"], ["dark", "Arena Cyber"], ["holo", "Liquid Holo"]];
  const SOURCES = { order_base: "receipt", order_adjust: "receipt", welcome_bonus: "gift", purchase: "shop", chat_fee: "chat", staff_adjust: "star", merge: "star" };

  function createDrawers(app) {
    const { sheets, audio, haptic } = app;
    const picture = (code, name) => h("img", { class: "item-picture", src: app.images(/^(item|skin)-/.test(code) ? code : code.startsWith("skin_") ? `skin-${code}` : `item-${code}`), alt: name || "", width: 96, height: 96, decoding: "sync" });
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
      return h("button", { type: "button", class: "card", "data-key": item.code, "data-have": String(have), onclick: () => onPick(item) },
        picture(item.code), h("span", { class: "card-name" }, item.name),
        h("span", { class: "card-status" }, worn ? icon("check") : have ? icon(item.daily ? "gift" : "bag") : item.daily ? icon("clock") : icon("star"), worn ? "Đang mặc" : status(item)));
    }

    /** Use one item now: from storage, today's free one, or bought with one clear confirmation. */
    function useButtons(item, sheet) {
      const verb = item.kind === "care" ? "Tắm bọt" : "Cho LUMI ăn";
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

    function itemPage(item, sheet, buttons) {
      return () => h("div", { class: "detail" }, h("div", { class: "detail-top" }, picture(item.code, item.name),
        h("div", {}, h("p", { class: "detail-kind" }, KIND[item.kind], h("span", {}, status(item))), h("p", { class: "detail-text" }, item.text),
          Object.keys(item.gains).length ? gains(item) : null)), buttons(item, sheet));
    }

    function food() {
      sheets.show({ id: "food", title: "Cho LUMI ăn", build: (sheet) => {
        const open = (item) => sheet.page(item.name, itemPage(item, sheet, useButtons));
        return h("div", { class: "shelf" }, app.shop.filter((item) => item.kind === "food").map((item) => card(item, open)));
      } });
    }

    function bath() {
      const foam = find("galaxy_foam");
      sheets.show({ id: "bath", title: "Tắm cho LUMI", build: (sheet) => [
        h("p", { class: "lead" }, icon("clock"), `LUMI vẫn thơm. Lượt tắm miễn phí tiếp theo có sau ${duration(app.cooldown("bathe"))}.`),
        itemPage(foam, sheet, useButtons)()] });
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
    const inTab = (item) => item.kind === tab || (tab === "food" && item.kind === "care");
    const openItem = (item, sheet) => {
      quantity = 1;
      sheet.page(item.name, itemPage(item, sheet, item.permanent ? wearButtons : stockButtons), () => app.setPreview(null));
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
        const open = (item) => sheet.page(item.name, itemPage(item, sheet, item.permanent ? wearButtons : useButtons));
        return [
          ...groups.flatMap(([name, list]) => [h("h3", { class: "group" }, name), h("div", { class: "shelf" }, list.map((item) => card(item, open)))]),
          groups.length ? null : h("div", { class: "empty" }, icon("bag"), h("p", {}, "Kho đang trống. Món bạn mua cất sẽ nằm ở đây.")),
          h("button", { type: "button", class: "button", onclick: () => shop("food") }, icon("shop"), "Sang Cửa hàng"),
        ].filter(Boolean);
      } });
    }

    // --- Skins ----------------------------------------------------------------------------------------------------
    function skins() {
      sheets.show({ id: "skins", title: "Đổi áo cho LUMI", build: (sheet) => {
        const now = app.state.skin;
        const tile = (code, name, state, run) => h("button", { type: "button", class: "card", "data-key": code, "data-have": "true", "aria-pressed": String(now === code), onclick: run },
          picture(`skin-${code}`), h("span", { class: "card-name" }, name), h("span", { class: "card-status" }, icon(now === code ? "check" : state === "Miễn phí" ? "gift" : "star"), now === code ? "Đang mặc" : state));
        return h("div", { class: "shelf" },
          FREE_SKINS.map(([code, name]) => tile(code, name, "Miễn phí", async () => { if (now !== code && await app.equip("skin", code)) sheet.refresh(); })),
          app.shop.filter((item) => item.kind === "skin").map((item) => tile(item.code, item.name, status(item), async () => {
            if (!owned(item)) { sheet.page(item.name, itemPage(item, sheet, wearButtons), () => app.setPreview(null)); return; }
            if (now !== item.code && await app.equip("skin", item.code)) sheet.refresh();
          })));
      } });
    }

    // --- Chat -----------------------------------------------------------------------------------------------------
    const talk = { turns: null, sending: null, failed: null, draft: "", error: "" };

    // Why the line came from LUMI itself. The first two are normal; anything else is an AI problem, and never costs.
    const NORMAL = ["ai_off", "chosen_free"];

    function turnView(turn) {
      return [h("li", { class: "say say-me" }, h("p", {}, turn.message)),
        h("li", { class: "say say-lumi" }, h("p", {}, turn.reply), turn.by === "fallback" && !NORMAL.includes(turn.reason) ? h("small", {}, "AI đang bận nên LUMI tự trả lời. Lượt này không trừ điểm.") : turn.fee ? h("small", {}, `${turn.fee} điểm`) : null)];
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
        ...(talk.turns && !talk.turns.length && !talk.sending ? [h("li", { class: "says-empty" }, "Nhắn LUMI một câu thử xem. Ví dụ: “Hôm nay cậu thế nào?”")] : []),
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
        const field = h("input", { class: "field", id: "nickname", maxlength: 24, value: s.nickname, autocomplete: "off", "data-key": "nickname", enterkeyhint: "done" });
        return [
          h("div", { class: "level" }, h("strong", {}, `Cấp ${s.level} · ${s.title}`),
            h("span", {}, s.max_level ? "Đã đạt cấp cao nhất" : `Còn ${number(s.exp_to_next - s.exp_in_level)} EXP để lên cấp ${s.level + 1}`)),
          h("form", { class: "rename", onsubmit: async (event) => { event.preventDefault(); if (field.value.trim() !== s.nickname && await app.rename(field.value)) sheet.refresh(); } },
            h("label", { for: "nickname" }, "LUMI gọi bạn là"), h("div", {}, field, h("button", { type: "submit", class: "button" }, "Lưu"))),
          h("div", { class: "switches" },
            toggle("sound", "Âm thanh", !audio.muted, (on) => { audio.setMuted(!on); app.drawSound(); }),
            toggle("haptic", "Rung nhẹ khi chạm", !haptic.off, (on) => { haptic.setOff(!on); haptic.tap(); }),
            toggle("light", "Chế độ nhẹ (ảnh tĩnh, tiết kiệm pin)", app.show.kind === "lite", (on) => app.useLight(on))),
        ];
      } });
    }

    return { food, bath, shop, storage, skins, chat, history, profile, forgetChat() { talk.turns = null; } };
  }

  Object.assign(LUMI, { createDrawers });
})(typeof window === "undefined" ? globalThis : window);
