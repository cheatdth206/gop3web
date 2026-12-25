/* "Bắt vệ tinh": tap the satellite that lights up. The server gives the sequence and pays the reward once. */
(function (root) {
  "use strict";

  const LUMI = (root.LUMI = root.LUMI || {});
  const NAMES = ["Locket", "Liên Quân", "MXH"];
  const PER_TARGET = 2.6;  // seconds before a target counts as missed

  /** Runs one round. ``panel`` gets the timer and three buttons that do the same as tapping in 3D. */
  function createGame({ panel, show, audio, onDone, onLeave }) {
    const { h } = LUMI;
    let run = null, frame = 0;

    const count = h("strong", { class: "game-count" }, "0/12");
    const bar = h("span", { class: "game-time-fill" });
    const hint = h("p", { class: "game-hint", role: "status" });
    const buttons = NAMES.map((name, i) => h("button", { type: "button", class: "game-target", "data-index": i, onclick: () => tap(i) },
      LUMI.icon(["heart", "swords", "users"][i]), h("span", {}, name)));
    panel.replaceChildren(
      h("div", { class: "game-head" }, count, h("span", { class: "game-time", "aria-hidden": "true" }, bar),
        h("button", { type: "button", class: "game-stop", onclick: () => leave() }, "Dừng")),
      hint, h("div", { class: "game-targets" }, buttons));

    function light(index) {
      buttons.forEach((button, i) => {
        button.dataset.lit = String(i === index);
        button.setAttribute("aria-pressed", String(i === index));
      });
      show().game.light(index);
    }

    function next() {
      if (run.taps.length >= run.targets.length) { finish(); return; }
      run.since = performance.now();
      light(run.targets[run.taps.length]);
    }

    function answer(index) {
      const target = run.targets[run.taps.length];
      run.taps.push(index);
      const good = index === target;
      if (good) { run.hits += 1; run.streak += 1; show().game.hit(index, run.streak); } else { run.streak = 0; show().game.miss(index === null ? -1 : index); }
      const node = buttons[index === null ? target : index];
      node.dataset.result = good ? "hit" : "miss";
      root.setTimeout(() => { delete node.dataset.result; }, 260);
      hint.textContent = good ? (run.streak >= 4 ? `Trúng ${run.streak} lần liền!` : "Trúng!") : index === null ? "Chậm mất rồi!" : "Trượt, thử cái đang sáng!";
      count.textContent = `${run.hits}/${run.targets.length}`;
      next();
    }

    function tap(index) { if (run && run.live) answer(index); }

    function tick(now) {
      if (!run) return;
      frame = root.requestAnimationFrame(tick);
      if (!run.live) return;
      const left = run.ends - now;
      bar.style.transform = `scaleX(${Math.max(0, left / (run.seconds * 1000))})`;
      if (left <= 0) {
        finish();
      } else if (now - run.since > PER_TARGET * 1000) answer(null);
    }

    function finish() {
      const { id, targets, taps } = run;
      stop();
      onDone(id, targets.map((_, i) => (i < taps.length ? taps[i] : null)));
    }

    function stop() {
      root.cancelAnimationFrame(frame);
      run = null;
      show().game.end();
      panel.hidden = true;
    }

    function leave() {
      if (!run) return;
      stop();
      onLeave();
    }

    return {
      tap, leave,
      get playing() { return Boolean(run); },
      async start(game) {
        run = { id: game.id, targets: game.targets, seconds: game.seconds, taps: [], hits: 0, streak: 0, live: false, since: 0, ends: 0 };
        const mine = run;
        panel.hidden = false;
        count.textContent = `0/${game.targets.length}`;
        bar.style.transform = "scaleX(1)";
        show().game.start();
        light(-1);
        for (const word of ["Chạm vệ tinh đang sáng", "3", "2", "1"]) {
          hint.textContent = word;
          if (word.length === 1) audio.play("tick");
          await new Promise((resolve) => root.setTimeout(resolve, word.length === 1 ? 480 : 900));
          if (run !== mine) return;
        }
        hint.textContent = "Bắt đầu!";
        run.live = true;
        run.ends = performance.now() + run.seconds * 1000;
        frame = root.requestAnimationFrame(tick);
        next();
      },
    };
  }

  Object.assign(LUMI, { createGame, SATELLITE_NAMES: NAMES });
})(typeof window === "undefined" ? globalThis : window);
