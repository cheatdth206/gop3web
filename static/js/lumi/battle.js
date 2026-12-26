/* A fight on screen. The server has already decided every blow; this file plays its list of events against the clock,
   shows bars and numbers, and measures one thing: how close the tap on the ring was to the right moment. */
(function (root) {
  "use strict";

  const LUMI = (root.LUMI = root.LUMI || {});
  const { h, icon, number } = LUMI;
  const GRADES = { perfect: "Tuyệt đỉnh!", good: "Đẹp lắm!", miss: "Hụt nhịp" };
  const ELEMENT_ICONS = { light: "sun", fire: "flame", thunder: "bolt", ice: "snow", dark: "moon" };
  const MODES = { stage: "Ải", tower: "Tháp Tesseract", arena: "Đấu trường", duel: "Giao hữu", world: "Boss Thế Giới", clan: "Boss Bang" };
  const hexColor = (value) => `#${value}`;

  /** The same rule as the server's, only to show the word at once. */
  const gradeOf = (ring, tap) => {
    if (tap === null || tap < 0 || tap > ring.ms) return "miss";
    const off = Math.abs(tap - ring.best);
    return off <= ring.perfect ? "perfect" : off <= ring.good ? "good" : "miss";
  };

  /** ``app`` is the object of app.js; ``hooks``: enter(), leave(), layout(). */
  function createBattle(app, { host, layers, still, enter, leave, layout }) {
    const { api, audio, haptic } = app;
    let at = null;   // the fight on screen
    let fast = LUMI.recall("lumi.fast") === "on";

    // --- The screen ------------------------------------------------------------------------------------------------
    function side(fighter, index) {
      const element = LUMI.REGISTRY.elements[fighter.element];
      const hp = h("i", { class: "hp" }), late = h("i", { class: "late" }), shield = h("i", { class: "shield" }), rage = h("i"), value = h("b");
      const node = h("div", { class: "fighter", "data-side": index, style: `--element:${hexColor(element.color)}` },
        h("p", {}, h("span", { class: "fighter-element", title: `Hệ ${element.name}` }, icon(ELEMENT_ICONS[fighter.element])), h("strong", {}, fighter.name), value),
        h("div", { class: "fighter-hp", role: "meter", "aria-label": `Máu của ${fighter.name}`, "aria-valuemin": 0, "aria-valuemax": fighter.hp }, late, hp, shield),
        h("div", { class: "fighter-rage", role: "meter", "aria-label": `Nộ của ${fighter.name}`, "aria-valuemin": 0, "aria-valuemax": 100 }, rage));
      return { node, draw(life, extra, anger) {
        const part = Math.max(0, life) / fighter.hp;
        hp.style.transform = late.style.transform = `scaleX(${part})`;
        shield.style.transform = `scaleX(${(life > 0 ? Math.min(1, extra / fighter.hp) : 0)})`;
        rage.style.transform = `scaleX(${Math.min(1, anger / 100)})`;
        node.dataset.low = String(part < 0.3);
        node.dataset.full = String(anger >= 100);
        value.textContent = number(Math.max(0, life));
        hp.parentNode.setAttribute("aria-valuenow", Math.max(0, life));
        rage.parentNode.setAttribute("aria-valuenow", Math.min(100, anger));
      } };
    }

    function build(view) {
      const [mine, foe] = view.fighters.map(side);
      const clock = h("span", { class: "battle-clock", role: "timer" });
      const speed = h("button", { type: "button", class: "icon-button battle-speed", "aria-label": "Tốc độ trận", onclick: () => setFast(!fast) });
      const layer = h("div", { class: "battle-air", "aria-hidden": "true" });
      const title = view.mode === "stage" ? `Ải ${view.ref}` : MODES[view.mode];
      host.replaceChildren(
        h("div", { class: "battle-top" }, h("div", { class: "battle-bar" }, h("button", { type: "button", class: "icon-button", "aria-label": "Rời trận", onclick: () => askLeave() }, icon("back")),
          h("p", { class: "battle-title" }, h("strong", {}, title), clock), speed), foe.node),
        layer, h("div", { class: "battle-low" }, mine.node), h("p", { class: "sr-only", role: "status", "aria-live": "polite" }));
      host.hidden = false;
      return { sides: [mine, foe], clock, speed, layer, voice: host.lastChild };
    }

    function setFast(on) {
      fast = on;
      LUMI.remember("lumi.fast", on ? "on" : "off");
      if (!at) return;
      at.screen.speed.textContent = on ? "2×" : "1×";
      at.screen.speed.setAttribute("aria-pressed", String(on));
      at.arena.setRate(on ? 2 : 1);
      haptic.select();
    }

    const drawBars = (hp, sh, rg) => at.screen.sides.forEach((one, i) => one.draw(hp[i], sh[i], rg[i]));

    /** A number that jumps off a fighter. */
    function float(index, text, kind) {
      const { layer } = at.screen;
      if (layer.childElementCount > 26) layer.firstChild.remove();
      const box = layer.getBoundingClientRect(), point = at.arena.anchor(index);
      const node = h("span", { class: "hit", "data-kind": kind }, text);
      node.style.left = `${Math.max(34, Math.min(box.width - 34, point.x - box.left + (Math.random() - 0.5) * 74))}px`;
      node.style.top = `${Math.max(26, point.y - box.top + 26 + (Math.random() - 0.5) * 44)}px`;
      layer.append(node);
      root.setTimeout(() => node.remove(), 950);
    }

    function cast(index, text, kind = "skill") {
      const node = h("p", { class: "cast", "data-side": index, "data-kind": kind }, text);
      host.append(node);
      at.screen.voice.textContent = text;
      root.setTimeout(() => node.remove(), kind === "ultimate" ? 1500 : 1100);
    }

    // --- The player ------------------------------------------------------------------------------------------------
    /** Turn a part of the fight into a list of moments: [time, what happens]. */
    function schedule(view) {
      const list = [], { arena } = at;
      let busy = view.from, hp = view.start.map((one) => one.hp);
      const put = (time, run) => list.push([time, list.length, run]);
      for (const event of view.events) {
        const time = Math.max(event.t, busy), bars = () => drawBars(event.hp, event.sh, event.rg);
        if (event.k === "hit" || event.k === "skill") {
          put(Math.max(busy, time - arena.lead(event)), () => {
            if (event.k === "skill") cast(event.s, LUMI.REGISTRY.skills[event.code].name);
            arena.windup(event);
          });
          put(time, () => { arena.land(event); bars(); });
          (event.n || []).forEach((amount, i) => put(time + i * 75, () => float(1 - event.s, number(amount), event.c && event.c[i] ? "critical" : "normal")));
          if (event.heal) put(time + 60, () => float(event.s, `+${number(event.heal)}`, "heal"));
          if (event.back) put(time + 90, () => float(event.s, number(event.back), "back"));
        } else if (event.k === "ult") {
          const before = hp.slice(), hits = event.n || [];
          put(time, () => {
            cast(event.s, LUMI.REGISTRY.systems[event.sys].ultimate, "ultimate");
            haptic.success();
            arena.ultimate(event);
            drawBars(before, event.sh, event.rg);
          });
          hits.forEach((amount, i) => put(time + event.ms * (event.sys === "reaper" ? 0.66 : 0.3 + 0.62 * i / Math.max(1, hits.length)), () => {
            const share = (i + 1) / hits.length, now = before.slice();
            now[1 - event.s] = Math.round(before[1 - event.s] + (event.hp[1 - event.s] - before[1 - event.s]) * share);
            drawBars(now, event.sh, event.rg);
            float(1 - event.s, number(amount), event.c && event.c[i] ? "critical" : "normal");
          }));
          if (event.heal) put(time + event.ms * 0.5, () => float(event.s, `+${number(event.heal)}`, "heal"));
          put(time + event.ms, () => { bars(); if (hits.length > 1) float(1 - event.s, number(hits.reduce((a, b) => a + b, 0)), "total"); });
          busy = time + event.ms;
        } else if (event.k === "immortal") {
          put(time, () => { cast(event.s, "Ý chí bất tử"); arena.immortal(event.s); bars(); });
        } else if (event.k === "ring") {
          put(time, () => { bars(); arena.charge(0); });
          busy = time + 260;
          put(busy, () => null);
        } else if (event.k === "end") {
          put(time, () => { drawBars(event.hp, event.sh, event.rg); arena.over(event.over === "a" ? 1 : event.over === "b" ? 0 : -1); });
          busy = time + 1150;
          put(busy, () => null);
        }
        hp = event.hp;
      }
      return list.sort((a, b) => a[0] - b[0] || a[1] - b[1]);
    }

    /** Play one part. Resolves when its last moment has passed, never when the fight was left. */
    function play(view) {
      return new Promise((resolve) => {
        const fight = at, moments = schedule(view), limit = view.limit;
        let clock = view.from, last = 0;
        const step = (stamp) => {
          if (at !== fight) return;
          fight.frame = root.requestAnimationFrame(step);
          const passed = last ? Math.min(100, stamp - last) : 0;
          last = stamp;
          if (fight.paused) return;
          clock += passed * (fast ? 2 : 1);
          fight.screen.clock.textContent = `${Math.max(0, Math.ceil((limit - clock) / 1000))} giây`;
          while (moments.length && moments[0][0] <= clock) {
            moments.shift()[2]();
            if (at !== fight) return;
          }
          if (!moments.length) { root.cancelAnimationFrame(fight.frame); resolve(); }
        };
        fight.frame = root.requestAnimationFrame(step);
      });
    }

    // --- The ring ----------------------------------------------------------------------------------------------------
    /** Two rings meet at ``ring.best``. Resolves with the milliseconds of the tap, or null. */
    function askTap(ring) {
      return new Promise((resolve) => {
        const fight = at, sweep = h("i", { class: "qte-sweep" }), word = h("strong", {}, "Chạm khi hai vòng gặp nhau!");
        const pad = h("button", { type: "button", class: "qte", "aria-label": "Tung tuyệt chiêu khi hai vòng gặp nhau" }, h("span", { class: "qte-target" }, sweep, icon("bolt")), word);
        let from = 0, done = false, frame = 0;
        const finish = (tap) => {
          if (done) return;
          done = true;
          root.cancelAnimationFrame(frame);
          const grade = gradeOf(ring, tap);
          pad.dataset.grade = grade;
          word.textContent = GRADES[grade];
          audio.play(grade === "miss" ? "miss" : "perfect");
          haptic[grade === "miss" ? "error" : "success"]();
          pad.disabled = true;
          root.setTimeout(() => pad.remove(), 420);
          resolve(tap);
        };
        const step = (stamp) => {
          if (at !== fight) { pad.remove(); return; }
          from = from || stamp;
          const gone = stamp - from;
          sweep.style.transform = `scale(${Math.max(0.55, 1 + 1.9 * (ring.best - gone) / ring.best)})`;
          pad.dataset.near = String(Math.abs(gone - ring.best) <= ring.perfect);
          if (gone > ring.ms) { finish(null); return; }
          frame = root.requestAnimationFrame(step);
        };
        const press = (event) => { event.preventDefault(); if (from) finish(Math.round(Math.max(0, event.timeStamp - from))); };
        pad.addEventListener("pointerdown", press);
        pad.addEventListener("keydown", (event) => { if (event.key === " " || event.key === "Enter") press(event); });
        pad.addEventListener("click", (event) => { if (event.detail === 0) press(event); });  // screen readers press without a pointer
        host.append(pad);
        pad.focus({ preventScroll: true });
        audio.play("ring");
        haptic.soft();
        frame = root.requestAnimationFrame(step);
      });
    }

    /** The tap has to arrive. While the network is away the fight waits here. */
    async function strike(view, tap) {
      const fight = at;
      for (;;) {
        try {
          return await api.act("/api/lumi/battle/strike", { battle: view.id, step: view.step, tap });
        } catch (error) {
          if (at !== fight || app.locked(error)) return null;
          if (error.code === "too_early") { await new Promise((resolve) => root.setTimeout(resolve, 700)); continue; }
          if (!error.offline && !["unavailable", "busy"].includes(error.code)) { app.toast(error.message, { kind: "error" }); await close(); return null; }
          await new Promise((resolve) => {
            const card = h("div", { class: "battle-card", role: "alertdialog", "aria-label": "Mất kết nối" }, icon("wifi"), h("p", {}, "Mất kết nối. Cú chạm của bạn vẫn được giữ."),
              h("button", { type: "button", class: "button button-main", onclick: () => { card.remove(); resolve(); } }, "Gửi lại"));
            host.append(card);
            card.querySelector("button").focus();
          });
          if (at !== fight) return null;
        }
      }
    }

    // --- A whole fight -------------------------------------------------------------------------------------------------
    const armed = (view) => {
      const gear = (app.hub && app.hub.adventure) || {}, [mine, foe] = view.fighters;
      return [{ ...mine, weapon_level: gear.weapon_level || 0 }, { ...foe, weapon_level: foe.boss ? 12 : foe.stage >= 4 ? 10 : foe.stage >= 3 ? 7 : 0 }];
    };

    async function run(view) {
      const elements = view.fighters.map((one) => LUMI.REGISTRY.elements[one.element].color);
      const back = { close: () => askLeave() }, arena = app.show.fight;
      host.style.setProperty("--mine", hexColor(elements[0]));
      host.style.setProperty("--foe", hexColor(elements[1]));
      const fight = at = { arena, back, paused: false, view };
      at.screen = build(view);
      layers.push(back);
      enter(elements.map(hexColor));
      arena.begin(armed(view), elements.map((color) => parseInt(color, 16)));
      setFast(fast);
      drawBars(...["hp", "sh", "rg"].map((name) => view.start.map((one) => one[name])));
      layout();
      const [mine, foe] = view.fighters, strong = LUMI.REGISTRY.counters[mine.element] === foe.element, weak = LUMI.REGISTRY.counters[foe.element] === mine.element;
      cast(1, strong ? "Khắc hệ: +25% sát thương" : weak ? "Bị khắc hệ, cẩn thận!" : foe.boss ? "Trùm xuất hiện!" : "Vào trận!", "intro");
      audio.play("arrive", 1);
      await new Promise((resolve) => root.setTimeout(resolve, still() ? 500 : 1150));
      let level = null, state = null;
      while (at === fight) {
        await play(view);
        if (at !== fight) return;
        if (!view.ring) break;
        const tap = await askTap(view.ring), answer = await strike(view, tap);
        if (at !== fight || !answer) return;
        view = fight.view = answer.view;
        state = answer.state;
        level = answer.level_up || level;
      }
      fight.over = true;
      if (state) app.accept(state);
      if (view.result) finish(view, level);
      else await close();
    }

    /** Leave the arena. LUMI walks home and the buttons come back. */
    async function close() {
      const fight = at;
      if (!fight) return;
      at = null;
      root.cancelAnimationFrame(fight.frame);
      layers.pop(fight.back);
      host.hidden = true;
      host.replaceChildren();
      const home = fight.arena.end();
      leave();
      await home;
    }

    function askLeave() {
      const fight = at;
      if (!fight || fight.paused) return;
      if (fight.over) { close(); return; }
      fight.paused = true;
      const stay = () => { card.remove(); layers.pop(layer); fight.paused = false; };
      const layer = { close: stay };
      const text = fight.view.result ? "Trận này đã ngã ngũ. Kết quả và phần thưởng đã được ghi lại." : fight.view.mode === "arena" ? "Rời trận đấu trường tính là thua." : ["world", "clan"].includes(fight.view.mode) ? "Lượt đánh Boss này sẽ mất." : "Bạn có thể đánh tiếp trận này từ mục Phiêu lưu.";
      const card = h("div", { class: "battle-card", role: "alertdialog", "aria-label": "Rời trận" }, h("strong", {}, "Rời trận đấu?"), h("p", {}, text),
        h("div", { class: "result-buttons" }, h("button", { type: "button", class: "button", onclick: () => { layers.pop(layer); close(); app.refreshHub(); } }, "Rời trận"),
          h("button", { type: "button", class: "button button-main", onclick: stay }, "Đánh tiếp")));
      layers.push(layer);
      host.append(card);
      card.querySelector(".button-main").focus({ preventScroll: true });
    }

    // --- The end --------------------------------------------------------------------------------------------------------
    /** What was won, as pictures with a number. Used by every screen that gives something. */
    function rewards({ given = {}, shards = [] }) {
      const tiles = [...Object.entries(given).filter(([, amount]) => amount > 0).map(([code, amount]) => [code, LUMI.lootName(code, app), amount]),
        ...shards.map((one) => [one.code, `Mảnh ${one.name}`, one.quantity, true])];
      return tiles.length ? h("ul", { class: "loot" }, tiles.map(([code, name, amount, piece]) => h("li", { title: name, "data-piece": String(Boolean(piece)) },
        code === "exp" || code === "points" ? h("span", { class: "loot-exp" }, icon(code === "exp" ? "up" : "star")) : h("img", { src: app.images(LUMI.artOf(code)), alt: "", width: 48, height: 48 }),
        h("b", {}, `×${number(amount)}`), h("span", {}, name)))) : null;
    }

    const stars = (count) => h("span", { class: "stars-row", role: "img", "aria-label": `${count} trên 3 sao` }, [1, 2, 3].map((i) => icon("star", i <= count ? "solid" : "")));

    function finish(view, level) {
      const { result, mode, ref } = view, won = result.won, raid = mode === "world" || mode === "clan";
      const again = (label, next) => h("button", { type: "button", class: "button button-main", onclick: async () => { await close(); if (next) begin(...next); } }, label);
      audio.play(won || raid ? "victory" : "defeat");
      haptic[won || raid ? "success" : "error"]();
      app.refreshHub();
      const title = raid ? "Rút quân an toàn" : won ? "Chiến thắng!" : view.over === "time" ? "Hết giờ" : "Thất bại";
      const lines = [];
      if (raid) lines.push(`Gây ${number(result.damage)} sát thương lên Boss${result.total ? `, tổng cộng ${number(result.total)}` : ""}.`, result.late ? "Boss đã rời đi trước khi trận này kết thúc." : "");
      if (mode === "arena") lines.push(`${result.change > 0 ? "+" : ""}${result.change} điểm hạng · ${number(result.elo)} · ${result.tier.name}`);
      if (mode === "tower" && won) lines.push(`Đã chinh phục tầng ${result.floor}.`);
      if (mode === "stage" && won && result.first) lines.push(result.chest ? "Rương cột mốc chương này đã mở khóa!" : "Phần thưởng vượt ải lần đầu.");
      if (!won && !raid) lines.push(mode === "arena" ? "" : "Rèn vũ khí, lên cấp hoặc canh vòng Nộ chuẩn hơn rồi thử lại nhé.");
      const perfect = result.grades ? result.grades.filter((grade) => grade === "perfect").length : 0;
      const next = mode === "stage" ? (won && Number(ref) < 200 ? ["Ải tiếp theo", ["stage", String(Number(ref) + 1)]] : ["Đánh lại", ["stage", ref]])
        : mode === "tower" ? [won ? `Lên tầng ${result.floor + 1}` : "Đánh lại", ["tower", ""]] : null;
      const card = h("div", { class: "battle-card battle-result", role: "dialog", "aria-label": title, "data-won": String(won || raid) },
        h("strong", { class: "battle-word" }, title), mode === "stage" && won ? stars(result.stars) : null, lines.filter(Boolean).map((line) => h("p", {}, line)),
        h("dl", { class: "facts" }, h("div", {}, h("dt", {}, "Sát thương"), h("dd", {}, number(result.damage))), h("div", {}, h("dt", {}, "Thời gian"), h("dd", {}, `${Math.round(result.ms / 1000)} giây`)),
          (result.grades || []).length ? h("div", {}, h("dt", {}, "Nhịp hoàn hảo"), h("dd", {}, `${perfect}/${result.grades.length}`)) : null),
        rewards(result),
        h("div", { class: "result-buttons" }, h("button", { type: "button", class: next ? "button" : "button button-main", onclick: async () => { await close(); if (level) app.levelUp(level); else app.chatter(won || raid ? "victory" : "defeat"); if (after) after(); } }, "Xong"),
          next ? again(...next) : null));
      host.append(card);
      layout();
      card.querySelector(".button-main").focus({ preventScroll: true });
    }

    let after = null;
    /** ``then`` runs when the player presses Xong: it opens the screen the fight was started from. */
    async function begin(mode, ref = "", then) {
      if (at) return false;
      if (then !== undefined) after = then;
      const answer = await app.ask("/api/lumi/battle", { mode, ref: String(ref) }, () => begin(mode, ref, then));
      if (!answer) return false;
      app.accept(answer.state);
      if (app.sheets.current) app.sheets.close(true);
      run(answer.view);
      return true;
    }

    /** Go on with a fight that was left open, by accident or on purpose. */
    async function resume(then) {
      if (at) return;
      after = then || null;
      let answer;
      try { answer = await api.get("/api/lumi/battle"); } catch (error) { if (!app.locked(error)) app.toast(error.message, { kind: "error" }); return; }
      if (!answer.view) { app.toast("Trận này đã kết thúc rồi."); app.refreshHub(); return; }
      if (app.sheets.current) app.sheets.close(true);
      run(answer.view);
    }

    return {
      begin, resume, close, rewards, stars,
      get open() { return Boolean(at); },
      /** The height that bars take away from the stage. */
      room() { const [top, low] = [".battle-top", ".battle-low"].map((name) => host.querySelector(name)); return [top ? top.offsetHeight : 0, low ? low.offsetHeight : 0]; },
      /** The picture changed from 3D to the light mode or back: the fight cannot follow, but it is still open. */
      drop() { if (!at) return; const fight = at; at = null; root.cancelAnimationFrame(fight.frame); layers.pop(fight.back); host.hidden = true; host.replaceChildren(); leave(); },
    };
  }

  Object.assign(LUMI, { createBattle, ELEMENT_ICONS });
})(typeof window === "undefined" ? globalThis : window);
