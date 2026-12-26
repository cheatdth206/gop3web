/* The Mini App: opens the session, keeps the state the server sent, and connects buttons, LUMI and drawers. */
(function (root) {
  "use strict";

  const LUMI = root.LUMI;
  const { h, icon, number, duration, countTo } = LUMI;
  const $ = (id) => document.getElementById(id);
  const config = JSON.parse($("lumi-config").textContent);
  const page = document.documentElement;
  const calm = root.matchMedia("(prefers-reduced-motion: reduce)");
  const lying = root.matchMedia("(orientation: landscape) and (max-height: 520px)");  // LUMI left, controls right

  const GATES = {
    session_missing: ["lock", "Mở LUMI từ Telegram nhé", "Trang này chỉ chạy trong Telegram, để điểm và đồ của bạn không lọt vào tay người khác.", "Mở Bot Khách"],
    session_invalid: ["lock", "Phiên chưa hợp lệ", "Telegram chưa xác nhận được phiên này. Mở lại LUMI từ bot là xong.", "Mở lại từ bot"],
    session_expired: ["clock", "Phiên đã hết hạn", "Bạn mở LUMI đã lâu nên phiên hết hạn. Điểm và đồ vẫn còn nguyên.", "Mở lại từ bot"],
    not_verified: ["lock", "Liên kết tài khoản trước nhé", "LUMI cần biết đúng tài khoản DTHub của bạn để giữ điểm và đồ đạc. Bot Khách sẽ hướng dẫn từng bước.", "Xác minh trong bot"],
    locked: ["lock", "Tài khoản đang bị khóa", "LUMI đang nghỉ cùng tài khoản này. Nhắn Hỗ trợ trong bot để được xem lại.", "Nhắn Hỗ trợ trong bot"],
    not_open: ["clock", "LUMI đang mở thử", "Hiện LUMI mới mở cho một nhóm khách. Bạn chờ thêm chút nhé.", "Quay lại Bot Khách"],
    feature_off: ["moon", "LUMI đang nghỉ bảo trì", "Đơn hàng và tài khoản của bạn vẫn hoạt động bình thường.", "Quay lại Bot Khách"],
    offline: ["wifi", "Mất kết nối", "Tài khoản của bạn không bị khóa, chỉ là mạng đang chập chờn. Điểm và đồ vẫn còn nguyên.", "Thử lại"],
    unavailable: ["wifi", "Máy chủ đang bận", "Tài khoản của bạn không bị khóa. Chờ một chút rồi thử lại nhé.", "Thử lại"],
  };
  const LOCKS = ["session_missing", "session_invalid", "session_expired", "not_verified", "locked", "not_open", "feature_off"];
  const MOOD_TEXT = { calm: "bình yên", energetic: "sung sức", hungry: "đói bụng", sleepy: "buồn ngủ", lonely: "muốn được quan tâm", dirty: "lấm lem", asleep: "đang ngủ" };

  const telegram = LUMI.createTelegram();
  const audio = LUMI.createAudio();
  const { haptic } = telegram;
  const api = LUMI.createApi(() => telegram.initData);
  const toast = LUMI.createToasts($("toasts"));

  const app = {
    api, audio, haptic, telegram, toast, state: null, shop: [], chat: null, hub: null, preview: null, show: null, pointsOn: config.points_on,
    images: (name) => `${config.images}${name}.webp?v=${config.version}`,
  };
  let offset = 0;          // server clock minus this device's clock, in seconds
  let acting = false;      // one care action at a time
  let game = null, bubble = null, sheets = null, drawers = null, features = null, battle = null, adventure = null;
  let closed = true, hidden = 0, idle = 0, idleLines = 0, lastLine = 0, firstTouch = false, lostTimer = 0, wakeTimer = 0;
  const resting = {};      // touches that must not ask the server again yet

  const now = () => Date.now() / 1000 + offset;
  app.until = (time) => Math.max(0, time - now());
  app.cooldown = (name) => (app.state ? Math.max(0, app.state.cooldowns[name] - (now() - app.state.server_time)) : 0);

  // --- Gate -----------------------------------------------------------------------------------------------------
  /** Everything private leaves the screen before the reason appears. */
  function gate(code) {
    const [picture, title, text, label] = GATES[code] || GATES.unavailable;
    const lock = LOCKS.includes(code);
    shutDown();
    $("splash").hidden = true;
    $("gate").hidden = false;
    $("gate-card").replaceChildren(h("img", { src: app.images("splash"), alt: "", width: 132, height: 132 }), h("span", { class: "gate-icon", "data-kind": lock ? "lock" : "retry" }, icon(picture)),
      h("h1", { tabindex: "-1", id: "gate-title" }, title), h("p", {}, text),
      h("button", { type: "button", class: "button button-main", onclick: () => {
        if (lock) telegram.openBot(config.bot);
        else { $("gate").hidden = true; $("splash").hidden = false; boot(); }
      } }, icon(lock ? "chat" : "refresh"), label));
    $("gate-title").focus();
    dress();
  }

  function shutDown() {
    closed = true;
    root.clearTimeout(wakeTimer);
    if (game) game.leave();
    if (battle) battle.drop();
    if (sheets) sheets.close(true);
    if (bubble) bubble.hide();
    if (app.show) app.show.dispose();
    app.show = app.state = app.chat = app.hub = app.preview = null;
    app.shop = [];
    $("app").hidden = true;
    for (const node of document.querySelectorAll("[data-private]")) { node.textContent = ""; delete node.dataset.value; }
    if (drawers) drawers.forgetChat();
  }

  /** True when the session is no longer good: the screen is locked and the caller stops. */
  app.locked = (error) => { if (!LOCKS.includes(error.code)) return false; gate(error.code); return true; };

  /** A refusal: LUMI says why, or the screen locks when the session is no longer good. */
  function refuse(error, again) {
    if (LOCKS.includes(error.code)) { gate(error.code); return; }
    haptic.error();
    audio.play("error");
    if (error.offline || error.code === "unavailable" || error.code === "busy") {
      connection(false);
      toast(error.message, { kind: "error", action: again && { label: "Thử lại", run: again }, seconds: 7 });
      return;
    }
    if (error.code === "price_changed") refresh();
    if (app.show) app.show.shake();
    speak({ text: error.message, emotion: app.state && app.state.sleeping ? "sleepy" : "wink" });
  }

  // --- State ----------------------------------------------------------------------------------------------------
  /** Take over a state from the server, unless a newer one is already on screen. */
  function accept(state) {
    if (closed || !state) return false;
    const old = app.state;
    if (old && (state.version < old.version || (state.version === old.version && state.server_time < old.server_time))) return false;
    offset = state.server_time - Date.now() / 1000;
    app.state = state;
    connection(true);
    draw(old);
    app.show.setState(state);
    root.clearTimeout(wakeTimer);
    if (state.energy_full_at) wakeTimer = root.setTimeout(refresh, Math.min(2 ** 31 - 1, (app.until(state.energy_full_at) + 1) * 1000));
    const open = sheets.current;
    if (open && !["sheet-chat", "sheet-profile", "sheet-points", "sheet-train"].some((name) => open.node.classList.contains(name)) && app.sheet) app.sheet.refresh();
    return true;
  }

  function take(answer) {
    app.shop = answer.shop || app.shop;
    app.chat = answer.chat || app.chat;
    if (answer.hub) { app.hub = answer.hub; drawHub(); }
    return accept(answer.state);
  }
  app.accept = accept;

  /** The numbers on the activity buttons. */
  function drawHub() {
    const at = app.hub;
    if (!at) return;
    const badge = (id, text) => { $(id).hidden = !text; $(id).textContent = text || ""; };
    badge("quest-badge", at.quests ? String(at.quests) : "");
    badge("quiz-badge", at.quiz.enabled && at.quiz.used < at.quiz.limit ? `${at.quiz.limit - at.quiz.used}` : "");
    badge("explore-badge", at.expeditions.ready ? String(at.expeditions.ready) : "");
    const wild = at.adventure;
    badge("adventure-badge", wild ? (wild.boss.open || wild.battle ? "!" : String(wild.gifts + wild.chests + wild.boss.rewards + (wild.afk.full ? 1 : 0) || "")) : "");
    if (wild && app.show) app.show.setGear(wild);
  }

  /** One write whose answer is shown by the caller. Refusals are spoken here. Returns the answer or null. */
  app.ask = async (path, body, again) => {
    if (acting || closed) return null;
    acting = true;
    try {
      const answer = await api.act(path, body);
      return closed ? null : answer;
    } catch (error) {
      if (!closed) refuse(error, again);
      return null;
    } finally { acting = false; }
  };

  /** Ask again after something that changes those numbers. */
  app.refreshHub = async () => {
    if (closed) return;
    try {
      const answer = await api.get("/api/lumi/state");
      if (!closed) take(answer);
    } catch (error) { app.locked(error); }
  };

  async function refresh() {
    if (closed || battle.open) return;
    try {
      const done = await api.settle();
      const answer = hidden > 60 ? await api.open() : await api.get("/api/lumi/state");
      hidden = 0;
      if (closed) return;
      take(answer);
      if (done.some((entry) => entry.action === "buy" || entry.action === "feed")) toast("Lần mua lúc mất mạng đã ghi nhận, không trừ điểm hai lần.", { kind: "good" });
      if (answer.syncing) app.sync();
      celebrate(answer.moments);
    } catch (error) {
      if (LOCKS.includes(error.code)) gate(error.code); else connection(false);
    }
  }

  function connection(on) {
    $("connection").hidden = on;
  }

  /** Count finished orders into points, a few at a time, until nothing is left. */
  app.sync = async (tell) => {
    if (app.syncing) return;
    app.syncing = true;
    $("sync").hidden = false;
    let added = 0;
    try {
      for (let round = 0; round < 25 && !closed; round++) {
        const answer = await api.sync();
        added += answer.added;
        if (closed) return;
        take(answer);
        if (!answer.syncing) { await celebrate(answer.moments); break; }
      }
      if (tell && !added) toast("Chưa có đơn mới hoàn tất. Điểm đang đúng rồi nhé.", { kind: "good" });
    } catch (error) {
      if (LOCKS.includes(error.code)) gate(error.code); else if (tell) refuse(error);
    } finally {
      app.syncing = false;
      $("sync").hidden = true;
    }
  };

  // --- Screen ---------------------------------------------------------------------------------------------------
  const meters = {};
  function buildMeters() {
    for (const [name, label, picture] of [["fullness", "No", "food"], ["energy", "Năng lượng", "bolt"], ["happiness", "Vui vẻ", "heart"], ["cleanliness", "Sạch", "bath"], ["exp", "EXP", "star"]]) {
      const value = h("b", { "data-private": "" }), fill = h("i"), warn = h("span", { class: "meter-low" }, "Thấp");
      const node = h("div", { class: `meter meter-${name}`, role: "meter", "aria-label": label, "aria-valuemin": 0 },
        h("span", { class: "meter-name" }, icon(picture), label), h("span", { class: "meter-value" }, warn, value), h("span", { class: "meter-bar" }, fill));
      meters[name] = { node, value, fill };
      $("meters").appendChild(node);
    }
  }

  function drawMeter(name, value, max, text) {
    const { node, value: label, fill } = meters[name];
    fill.style.transform = `scaleX(${max ? Math.min(1, value / max) : 1})`;
    countTo(label, value, calm.matches || label.textContent === "" ? 0 : 0.7);
    node.dataset.low = String(name !== "exp" && value < 25);
    node.setAttribute("aria-valuenow", value);
    node.setAttribute("aria-valuemax", max || value);
    node.setAttribute("aria-valuetext", text);
  }

  /** The one thing worth doing now. Only this button stands out. */
  function mainAction(state) {
    if (state.sleeping || state.mood === "sleepy") return "sleep";
    if (state.mood === "hungry" || (state.daily_ready && state.stats.fullness < 95)) return "food";
    if (state.mood === "dirty") return "bath";
    if (app.cooldown("play") === 0 && state.stats.energy >= 15) return "play";
    if (app.cooldown("bathe") === 0) return "bath";
    return "chat";
  }

  function draw(old) {
    const s = app.state;
    $("level").textContent = `Cấp ${s.level}`;
    $("title").textContent = s.title;
    $("name").textContent = s.pet_name;
    if (!app.holdPoints) countTo($("points"), s.points, calm.matches || !old ? 0 : 0.8);
    $("points-button").setAttribute("aria-label", `${number(s.points)} điểm, xem lịch sử`);
    for (const [name, value] of Object.entries(s.stats)) drawMeter(name, value, 100, `${value} trên 100${value < 25 ? ", đang thấp" : ""}`);
    drawMeter("exp", s.exp_in_level, s.max_level ? 0 : s.exp_to_next, s.max_level ? "Cấp cao nhất" : `${s.exp_in_level} trên ${s.exp_to_next}, cấp ${s.level}`);
    page.dataset.night = String(s.sleeping);
    dress();
    const label = `LUMI ${MOOD_TEXT[s.mood]}`;
    $("stage").setAttribute("aria-label", label);
    if (!old || old.mood !== s.mood) $("mood").textContent = label;
    drawDock();
  }

  function dress() {
    const skin = (app.preview && app.preview.skin) || (app.state && app.state.skin) || "light";
    page.dataset.skin = skin;
    const form = LUMI.REGISTRY.skins[skin];  // the hundred forms: colours by element, light by form
    page.dataset.element = form ? form.element : "";
    page.dataset.rarity = form ? form.rarity : "";
    if (form) { page.style.setProperty("--form", `#${form.glow}`); page.style.setProperty("--form-tip", `#${form.tip}`); }
    const colors = pageColors();
    if (colors.join() === dress.last) return;
    dress.last = colors.join();
    telegram.setColors(...colors);
  }
  const pageColors = () => { const style = root.getComputedStyle(page); return [style.getPropertyValue("--bar").trim(), style.getPropertyValue("--paper").trim()]; };

  function drawDock() {
    const s = app.state;
    if (!s) return;
    const main = mainAction(s);
    for (const button of document.querySelectorAll("[data-action]")) button.dataset.main = String(button.dataset.action === main);
    $("sleep-label").textContent = s.sleeping ? "Thức" : "Ngủ";
    $("sleep-icon").setAttribute("href", s.sleeping ? "#i-sun" : "#i-moon");
    for (const [id, name] of [["play-wait", "play"], ["bath-wait", "bathe"]]) {
      const left = app.cooldown(name);
      $(id).hidden = left <= 0 || s.sleeping;
      if (left > 0) $(id).textContent = duration(left, true);
    }
  }

  /** Tell the stage which part of the screen is free, so nothing ever covers LUMI's face. */
  function layout() {
    if (!app.show) return;
    const stage = $("stage-box").getBoundingClientRect(), view = $("app").getBoundingClientRect();
    const open = sheets.current;
    page.dataset.tight = String(Boolean(open) && view.height < 430);  // a keyboard is open: LUMI and the text come first
    if (battle.open) { const [top, low] = battle.room(); app.show.setFree(top, stage.height - view.height + low, layout.first); layout.first = false; return; }
    const cover = lying.matches ? 0 : open ? open.node.offsetHeight : game.playing ? $("game").offsetHeight : $("low").offsetHeight;
    // A small phone has no room for the words between the bar and an open drawer: LUMI stays in view, the bubble comes back after.
    page.dataset.crowded = "false";
    const hud = $("hud").offsetHeight, words = bubble.open && $("bubble").offsetHeight ? $("bubble").offsetHeight + 4 : 0;
    const crowded = Boolean(open && words) && view.height - cover - hud - words < 90;
    page.dataset.crowded = String(crowded);
    const top = hud + (crowded ? 0 : words);
    const hint = $("hint").hidden ? 0 : $("hint").offsetHeight + 12;
    app.show.setFree(top, stage.height - view.height + cover + hint, layout.first);
    $("app").style.setProperty("--cover", `${cover}px`);  // messages sit just above whatever is open
    layout.first = false;
  }
  layout.first = true;

  function gain(delta) {
    for (const [name, amount] of Object.entries(delta || {})) {
      if (!meters[name] || amount <= 0) continue;
      const node = h("span", { class: "gain", "aria-hidden": "true" }, `+${amount}`);
      meters[name].node.appendChild(node);
      root.setTimeout(() => node.remove(), 1500);
    }
  }

  // --- Voice ----------------------------------------------------------------------------------------------------
  function speak(line) {
    lastLine = Date.now();
    bubble.say(line);
  }
  function chatter(kind) { speak(LUMI.pickLine(kind, app.state.nickname)); }

  app.thinking = (on) => {
    if (closed) return;
    if (on) { bubble.hide(); app.show.react(app.state.sleeping ? "sleepy" : "wink", 20); } else if (!bubble.talking) app.show.react("", 0);
  };

  app.say = async (message, { fee, mode, op } = {}) => {
    let answer, key = op || api.newKey();
    try {
      for (let round = 0; round < 12; round++) {
        answer = await api.act("/api/lumi/chat", { message, fee, mode }, key);
        if (!answer.pending) break;
        await new Promise((resolve) => root.setTimeout(resolve, 1300));
      }
      if (answer.pending) throw new LUMI.ApiError("offline", "LUMI vẫn đang nghĩ. Bấm gửi lại để xem câu trả lời nhé.");
    } catch (error) {
      error.op = key;
      if (LOCKS.includes(error.code)) gate(error.code);
      throw error;
    }
    if (closed) return answer;
    app.chat = answer.chat;
    accept(answer.state);
    speak({ text: spoken(answer.turn.reply), emotion: answer.turn.emotion });
    return answer;
  };

  /** What LUMI says aloud: no link read letter by letter, and of a long list only the start. The chat keeps all of it. */
  function spoken(reply) {
    const words = reply.replace(/\s*https?:\/\/\S+/g, "").trim();
    if (words.length <= 300) return words || reply;
    const cut = words.slice(0, 200);
    return `${cut.slice(0, Math.max(cut.lastIndexOf("; "), cut.lastIndexOf(". "), cut.lastIndexOf(", "), 80))}… Mình ghi đủ trong khung chat nha!`;
  }

  // --- Care -----------------------------------------------------------------------------------------------------
  /** One write to the server, then ``scene`` plays, then the new numbers land. Returns the answer or null. */
  async function care(path, body, scene, again) {
    if (acting || closed) return null;
    acting = true;
    let answer;
    try {
      answer = await api.act(path, body);
    } catch (error) {
      acting = false;
      if (!closed) refuse(error, again);
      return null;
    }
    const finish = async () => {
      try {
        if (closed) return;
        countTo($("points"), answer.state.points, calm.matches ? 0 : 0.8);
        if (scene) await watched(scene(answer));
        if (closed) return;
        accept(answer.state);
        gain(answer.delta);
      } finally { acting = false; }
      if (!closed && answer.level_up) await levelUp(answer.level_up);
    };
    answer.done = finish();
    return answer;
  }

  app.care = care;
  app.speak = (line) => speak(line);
  app.gain = gain;
  app.levelUp = (level) => levelUp(level);
  app.bot = config.bot;
  app.reload = refresh;
  app.chatter = (kind) => chatter(kind);

  app.use = (item, price) => care("/api/lumi/use", { item: item.code, price }, async () => {
    haptic.success();
    bubble.hide();
    await app.show.feed(item.code);
    if (!closed) chatter(LUMI.CARE_COLORS[item.code] ? "bathe" : { arena_fire: "fire", phoenix_feast: "fire", qr_battery: "battery" }[item.code] || "feed");
  }, () => app.use(item, price));

  app.groom = () => care("/api/lumi/groom", {}, async () => {
    haptic.success();
    bubble.hide();
    if (sheets.current) sheets.close(true);
    await app.show.groom();
    if (!closed) chatter("groom");
  }, () => app.groom());

  app.craft = async (code) => {
    const answer = await care("/api/lumi/growth/craft", { item: code });
    if (!answer) return null;
    await answer.done;
    haptic.success();
    audio.play("sparkle");
    toast("Đã ghép xong skin mới. Mặc thử ngay nhé!", { kind: "good" });
    return answer;
  };

  /** The free bath, from the dock or from the bath drawer. */
  app.bathe = () => care("/api/lumi/bathe", {}, async () => { bubble.hide(); await app.show.bathe(); if (!closed) chatter("bathe"); }, () => app.bathe());
  app.share = (url, text) => telegram.share(url, text);

  app.buy = async (item, quantity) => {
    const answer = await care("/api/lumi/buy", { item: item.code, quantity, price: item.price }, null, () => app.buy(item, quantity));
    if (!answer) return null;
    await answer.done;
    haptic.success();
    audio.play("coin");
    toast(quantity > 1 ? `Đã cất ${quantity} ${item.name} vào kho.` : `${item.name} đã vào kho.`, { kind: "good", seconds: 2.6 });
    return answer;
  };

  app.equip = async (slot, item) => {
    const answer = await care("/api/lumi/equip", { slot, item }, null, () => app.equip(slot, item));
    if (!answer) return null;
    app.preview = null;
    app.show.preview(null);
    await answer.done;
    haptic.select();
    audio.play("sparkle");
    if (item && !app.state.sleeping) { app.show.react("proud", 1.8); if (!bubble.talking) chatter("dress"); }
    return answer;
  };

  app.setPreview = (look) => {
    if (!app.show) return;
    app.preview = look;
    app.show.preview(look);
    dress();
  };

  app.rename = async (names) => {
    const answer = await care("/api/lumi/rename", names);
    if (!answer) return null;
    await answer.done;
    toast(names.pet_name ? `Từ giờ thú cưng của bạn tên là ${names.pet_name.trim()}.` : "Đã lưu. LUMI sẽ gọi bạn như vậy.", { kind: "good", seconds: 2.6 });
    chatter("rename");
    return answer;
  };

  app.wake = async () => {
    const answer = await care("/api/lumi/wake", {});
    if (answer) { await answer.done; chatter("wake"); }
    return answer;
  };

  async function sleepOrWake() {
    if (app.state.sleeping) { await app.wake(); return; }
    const answer = await care("/api/lumi/sleep", {});
    if (answer) { await answer.done; chatter("sleep"); }
  }

  function needAwake() {
    if (!app.state.sleeping) return true;
    app.show.shake();
    haptic.error();
    speak({ text: "Zzz… Bấm Thức để gọi mình dậy trước nha…", emotion: "sleepy" });
    return false;
  }

  /** Wait for a scene, but no longer than its stage lives: the graphics may be lost halfway through a bite. */
  const watched = (scene) => Promise.race([scene, app.show.gone]);

  const actions = {
    food: () => drawers.food(),
    bath() {
      if (!needAwake()) return;
      if (app.cooldown("bathe") > 0) { drawers.bath(); return; }
      app.bathe();
    },
    async play() {
      if (!needAwake()) return;
      const answer = await care("/api/lumi/play/start", {}, null, actions.play);
      if (!answer) return;
      if (sheets.current) sheets.close(true);
      bubble.hide();
      $("low").hidden = $("rail").hidden = true;
      telegram.push(gameLayer);
      game.start(answer.game);
      layout();
    },
    sleep: sleepOrWake,
    chat: () => drawers.chat(),
    shop: () => drawers.shop(),
    storage: () => drawers.storage(),
    skins: () => drawers.skins(),
    points: () => drawers.history(),
    profile: () => drawers.profile(),
    quests: () => features.quests(),
    quiz: () => features.quiz(),
    explore: () => features.hub(),
    adventure: () => adventure.open(),
    sound() {
      audio.setMuted(!audio.muted);
      if (!audio.muted) audio.play("sparkle");
      app.drawSound();
    },
    front: () => app.show.faceFront(),
    pet() {
      app.show.react("love", 2);
      touch("pet", "head", true);
    },
  };

  app.drawSound = () => {
    $("sound").setAttribute("aria-pressed", String(!audio.muted));
    $("sound-icon").setAttribute("href", audio.muted ? "#i-mute" : "#i-sound");
  };

  // --- Game -----------------------------------------------------------------------------------------------------
  const gameLayer = { close: () => game.leave() };
  function gameClosed() {
    telegram.pop(gameLayer);
    $("low").hidden = $("rail").hidden = false;
    layout();
  }

  async function gameDone(id, taps) {
    gameClosed();
    const send = async () => {
      const answer = await care("/api/lumi/play/finish", { game: id, taps }, null, send);
      if (!answer) return;
      await answer.done;
      const { hits, total, delta } = answer;
      haptic.success();
      audio.play(hits ? "yum" : "miss");
      chatter(hits >= total - 2 ? "game_great" : "game_fine");
      result(hits, total, delta);
      app.refreshHub();
    };
    await send();
  }

  function result(hits, total, delta) {
    const layer = { close: () => { telegram.pop(layer); node.remove(); } };
    const again = h("button", { type: "button", class: "button", onclick: () => { layer.close(); actions.play(); } }, icon("refresh"), h("span", {}, "Chơi lại"));
    const wait = () => {
      const left = app.cooldown("play");
      again.disabled = left > 0;
      again.lastChild.textContent = left > 0 ? `Chơi lại sau ${duration(left, true)}` : "Chơi lại";
    };
    const node = h("div", { class: "result", role: "dialog", "aria-label": "Kết quả bắt vệ tinh" },
      h("p", { class: "result-score" }, h("strong", {}, `${hits}/${total}`), " vệ tinh"),
      h("ul", { class: "gains" }, [["happiness", "Vui vẻ", "heart"], ["exp", "EXP", "star"], ["energy", "Năng lượng", "bolt"]].filter(([name]) => delta[name]).map(([name, label, picture]) =>
        h("li", {}, icon(picture), `${delta[name] > 0 ? "+" : "−"}${Math.abs(delta[name])} ${label}`))),
      h("div", { class: "result-buttons" }, again, h("button", { type: "button", class: "button button-main", onclick: () => layer.close() }, "Xong")));
    wait();
    const timer = root.setInterval(() => (node.isConnected ? wait() : root.clearInterval(timer)), 1000);
    $("overlay").replaceChildren(node);
    telegram.push(layer);
    node.querySelector(".button-main").focus({ preventScroll: true });
  }

  // --- Moments --------------------------------------------------------------------------------------------------
  let celebrating = Promise.resolve();
  /** Orders that became stars and a level that was reached while away. Each is shown once, then marked as seen. */
  function celebrate(moments) {
    celebrating = celebrating.then(async () => {
      if (closed || !moments) return;
      if (moments.orders && moments.orders.until > (celebrate.ledger || 0)) {
        const { count, points, until } = moments.orders;
        celebrate.ledger = until;
        api.seen({ ledger: until }).catch(() => { celebrate.ledger = 0; });
        app.holdPoints = true;
        countTo($("points"), Math.max(0, app.state.points - points), 0);
        speak({ text: count > 1 ? `${count} đơn của ${app.state.nickname} vừa hóa thành ${number(points)} điểm sao!` : `Đơn mới của ${app.state.nickname} hóa thành ${number(points)} điểm sao rồi!`, emotion: "joy" });
        const flying = app.show.orders(count);
        root.setTimeout(() => { app.holdPoints = false; if (!closed) countTo($("points"), app.state.points, calm.matches ? 0 : 1.6); }, calm.matches ? 0 : 1300);
        await watched(flying);
      }
      if (!closed && moments.level_up) await levelUp(moments.level_up);
    });
    return celebrating;
  }

  async function levelUp(level) {
    if (level <= (levelUp.shown || 0)) return;
    levelUp.shown = level;
    api.seen({ level }).catch(() => null);
    const { promise, skip } = app.show.levelUp();
    const layer = { close: skip };
    const node = h("div", { class: "banner", role: "status" }, h("span", {}, `Lên cấp ${level}`), h("strong", {}, app.state.title), h("button", { type: "button", onclick: skip }, "Bỏ qua"));
    $("overlay").replaceChildren(node);
    telegram.push(layer);
    chatter("level");
    await watched(promise);
    telegram.pop(layer);
    node.dataset.leaving = "true";
    root.setTimeout(() => node.remove(), 260);
  }

  // --- Touch ----------------------------------------------------------------------------------------------------
  function hideHint() {
    if ($("hint").hidden) return;
    $("hint").hidden = true;
    layout();
  }

  /** LUMI has already reacted on screen. Here the server decides whether it counts. */
  async function touch(kind, zone, talk) {
    if (closed) return;
    idle = 0;
    hideHint();
    const quiet = Date.now() - lastLine > 5000 && !bubble.talking;
    if (app.state.sleeping) { if (quiet) chatter("asleep"); }
    else if (talk || (quiet && Math.random() < 0.6)) chatter(kind === "pet" ? "pet" : `poke_${zone}`);
    const due = firstTouch || (app.cooldown(kind) === 0 && !app.state.sleeping && app.state.stats.happiness < 100);
    if (!due || resting[kind] > Date.now()) return;
    resting[kind] = Date.now() + 8000;
    firstTouch = false;
    try {
      const answer = await api.act("/api/lumi/touch", { kind, zone });
      if (closed) return;
      accept(answer.state);
      if (answer.rewarded) gain(answer.delta);
      if (answer.level_up) levelUp(answer.level_up);
    } catch (error) {
      if (LOCKS.includes(error.code)) gate(error.code); else if (error.offline) connection(false);
    }
  }

  const showEvents = {
    touch, satellite: (index) => game.tap(index),
    turned(away) { $("front").hidden = !away; },
    lost() { lostTimer = root.setTimeout(() => { if (!closed) { swapShow("lite"); toast("Máy đang thiếu bộ nhớ đồ họa nên LUMI chuyển sang chế độ nhẹ."); } }, 4000); },
    restored() { root.clearTimeout(lostTimer); },
  };

  function makeShow(kind) {
    const options = { audio, haptic, on: showEvents, images: app.images };
    if (kind !== "lite" && root.THREE && LUMI.createStage && LUMI.hasWebGL()) {
      const canvas = h("canvas", { class: "stage-canvas" });
      $("stage-box").prepend(canvas);
      try { return LUMI.createShow(canvas, options); } catch (error) { console.error(error); canvas.remove(); }
    }
    return LUMI.createLite($("stage-box"), options);
  }

  function swapShow(kind) {
    if (game.playing) game.leave();
    battle.drop();
    if (app.show) { app.show.dispose(); $("stage-box").querySelectorAll(".stage-canvas").forEach((node) => node.remove()); }
    $("front").hidden = true;
    app.show = makeShow(kind);
    app.show.setReducedMotion(calm.matches);
    if (app.hub && app.hub.adventure) app.show.setGear(app.hub.adventure);
    app.show.setState(app.state);
    layout.first = true;
    layout();
  }
  app.useLight = (on) => { LUMI.remember("lumi.light", on ? "on" : "off"); swapShow(on ? "lite" : "3d"); };

  // --- Start ----------------------------------------------------------------------------------------------------
  function measure() {
    const view = root.visualViewport;
    page.style.setProperty("--shift", `${view ? view.offsetTop : 0}px`);
    page.style.setProperty("--visible", `${view ? Math.min(view.height, root.innerHeight) : root.innerHeight}px`);
    if (!closed) layout();
  }

  function build() {
    buildMeters();
    bubble = LUMI.createBubble($("bubble"), $("spoken"), {
      onStart: ({ emotion }, seconds) => { if (app.show) app.show.speak(emotion, seconds); },
      onTick: (count) => { if (count % 3 === 1) audio.play("talk", "", app.state && app.state.sleeping); },
      onEnd: () => { if (app.show) app.show.hush(); },
      onLayout: () => layout(),
      still: () => calm.matches,
    });
    sheets = LUMI.createSheets({ host: $("sheets"), under: $("low"), layers: telegram, onChange: () => { if (!closed) layout(); }, audio, haptic });
    const show = sheets.show;
    sheets.show = (options) => (app.sheet = show(options));
    app.sheets = sheets;
    drawers = LUMI.createDrawers(app);
    features = LUMI.createFeatures(app, drawers);
    battle = LUMI.createBattle(app, {
      host: $("battle"), layers: telegram, still: () => calm.matches, layout: () => layout(),
      enter(colors) {
        bubble.hide();
        hideHint();
        $("stage-box").style.setProperty("--mine", colors[0]);
        $("stage-box").style.setProperty("--foe", colors[1]);
        page.dataset.battle = "true";
        telegram.setColors("#0B1022", "#0B1022");
      },
      leave() { page.dataset.battle = "false"; dress.last = ""; if (!closed) { dress(); layout(); } },
    });
    app.battle = battle;
    adventure = LUMI.createAdventure(app, drawers, features);
    app.adventure = adventure;
    game = LUMI.createGame({ panel: $("game"), show: () => app.show, audio, onDone: gameDone, onLeave: () => { gameClosed(); toast("Đã dừng ván này. LUMI không mất năng lượng.", { seconds: 2.6 }); } });
    document.addEventListener("click", (event) => {
      const button = event.target.closest("[data-action]");
      if (!button || closed) return;
      idle = 0;
      hideHint();
      audio.unlock();
      haptic.select();
      actions[button.dataset.action]();
    });
    document.addEventListener("keydown", (event) => { if (event.key === "Escape" && telegram.top) telegram.top.close(); });
    document.addEventListener("pointerdown", () => audio.unlock(), { capture: true, passive: true });
    document.addEventListener("visibilitychange", () => {
      if (document.hidden) { hidden = 0; build.left = Date.now(); return; }
      hidden = build.left ? (Date.now() - build.left) / 1000 : 0;
      if (hidden > 5) refresh();
    });
    root.addEventListener("online", refresh);
    root.addEventListener("resize", measure);
    if (root.visualViewport) { root.visualViewport.addEventListener("resize", measure); root.visualViewport.addEventListener("scroll", measure); }
    calm.addEventListener("change", () => { if (app.show) app.show.setReducedMotion(calm.matches); });
    root.addEventListener("pagehide", (event) => { if (!event.persisted) { if (app.show) app.show.dispose(); audio.dispose(); telegram.dispose(); } });
    root.setInterval(() => {
      if (closed || document.hidden) return;
      drawDock();
      idle += 1;
      if (idle % 60 === 59) refresh();
      if (idle % 45 === 44 && idleLines < 2 && !sheets.current && !game.playing && !battle.open && !bubble.open) { idleLines += 1; chatter(LUMI.greetingKind(app.state)); }
    }, 1000);
    app.drawSound();
  }

  async function boot() {
    connection(true);
    if (!config.enabled) { gate("feature_off"); return; }
    if (!telegram.initData) await telegram.loaded;
    if (!telegram.initData) { gate("session_missing"); return; }
    let answer;
    try { answer = await api.open(); } catch (error) { gate(LOCKS.includes(error.code) || error.offline ? error.code : "unavailable"); return; }
    closed = false;
    $("app").hidden = false;
    app.shop = answer.shop;
    app.chat = answer.chat;
    app.hub = answer.hub;
    app.state = null;
    app.show = makeShow(LUMI.recall("lumi.light") === "on" ? "lite" : "3d");
    app.show.setReducedMotion(calm.matches);
    drawHub();
    layout.first = true;
    measure();
    app.holdPoints = Boolean(answer.moments.orders);
    accept(answer.state);
    if (app.holdPoints) countTo($("points"), Math.max(0, answer.state.points - answer.moments.orders.points), 0);
    $("splash").dataset.leaving = "true";
    root.setTimeout(() => { $("splash").hidden = true; delete $("splash").dataset.leaving; }, 350);
    if (answer.syncing) app.sync();
    greet(answer.visit);
    await welcome(answer.moments);
    if (!closed) adventure.arrive(telegram.startParam);
  }

  /** The first visit of a day: say how long the streak is and what it brought. */
  function greet(visit) {
    if (!visit || !visit.new_day) return;
    const parts = [];
    if (visit.streak >= 2) parts.push(`Chuỗi ${visit.streak} ngày ghé thăm!`);
    if (visit.daily_exp) parts.push(`Skin đang mặc tặng ${visit.daily_exp} EXP hôm nay.`);
    if (parts.length) root.setTimeout(() => { if (!closed) toast(parts.join(" "), { kind: "good", seconds: 5 }); }, 1800);
  }

  async function welcome(moments) {
    firstTouch = moments.first_touch;
    if (firstTouch) {
      if (app.show.stage && !calm.matches) { app.show.stage.view.azimuth = -2.6; app.show.faceFront(); }
      app.show.awaitFirstTouch();
      root.setTimeout(() => { if (!closed && firstTouch && !sheets.current && !game.playing) { $("hint").hidden = false; layout(); } }, 4200);
    }
    const arriving = app.state.sleeping ? null : app.show.arrive();
    root.setTimeout(() => {
      if (closed || moments.orders) return;
      chatter(firstTouch ? "hello" : LUMI.greetingKind(app.state));
    }, 1100);
    if (moments.orders || moments.level_up) { if (arriving) await watched(arriving); await celebrate(moments); }
  }

  build();
  telegram.loaded.then(() => telegram.start());
  LUMI.app = app;
  if (document.readyState === "complete") boot(); else document.addEventListener("DOMContentLoaded", boot, { once: true });
})(window);
