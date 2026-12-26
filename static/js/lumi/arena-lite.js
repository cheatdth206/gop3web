/* The arena without WebGL: two pictures, and every weapon system as a drawing in CSS. Same functions as arena.js. */
(function (root) {
  "use strict";

  const LUMI = (root.LUMI = root.LUMI || {});
  const range = (n) => Array.from({ length: n }, (_, i) => i);

  function createLiteArena(scene, { images, audio, haptic, still }) {
    let node = null, sides = [], rate = 1, cards = [];
    const timers = new Set();
    const later = (ms, run) => { const id = root.setTimeout(() => { timers.delete(id); if (node) run(); }, ms / rate); timers.add(id); };
    const piece = (name, style = "") => { const item = document.createElement("i"); item.className = `fx fx-${name}`; item.style.cssText = style; node.append(item); return item; };
    const run = (item, frames, ms, options = {}) => item.animate(frames, { duration: (still() ? Math.min(ms, 300) : ms) / rate, easing: "ease-out", fill: "both", ...options }).finished.catch(() => null);
    const spend = (item, frames, ms, options) => run(item, frames, ms, options).then(() => item.remove());

    /** Middle of a fighter, in percent of the arena. */
    const middle = (side) => (side ? [68, 34] : [30, 66]);
    const color = (side) => `#${LUMI.REGISTRY.weapons[cards[side].weapon].colors[0]}`;

    function flash(side, tint, size = 46) {
      const [x, y] = middle(side);
      spend(piece("flash", `left:${x}%;top:${y}%;width:${size}%;--tint:${tint}`), [{ transform: "translate(-50%,-50%) scale(.3)", opacity: 1 }, { transform: "translate(-50%,-50%) scale(1.2)", opacity: 0 }], 380);
    }
    function ring(side, tint, ms = 520) {
      const [x, y] = middle(side);
      spend(piece("ring", `left:${x}%;top:${y}%;--tint:${tint}`), [{ transform: "translate(-50%,-50%) scale(.2)", opacity: 1 }, { transform: "translate(-50%,-50%) scale(1.5)", opacity: 0 }], ms);
    }
    function slash(side, tint, angle) {
      const [x, y] = middle(side);
      spend(piece("slash", `left:${x}%;top:${y}%;--tint:${tint}`), [{ transform: `translate(-50%,-50%) rotate(${angle}deg) scaleX(0)`, opacity: 1 }, { transform: `translate(-50%,-50%) rotate(${angle}deg) scaleX(1)`, opacity: 1, offset: 0.45 },
        { transform: `translate(-50%,-50%) rotate(${angle}deg) scaleX(1.1)`, opacity: 0 }], 330);
    }
    /** A line of light from one point to another; ``thick`` in percent of the arena's width. */
    function beam([x1, y1], [x2, y2], tint, thick, ms) {
      const box = node.getBoundingClientRect(), dx = (x2 - x1) / 100 * box.width, dy = (y2 - y1) / 100 * box.height;
      const turn = `translateY(-50%) rotate(${Math.atan2(dy, dx)}rad)`;
      spend(piece("beam", `left:${x1}%;top:${y1}%;width:${Math.hypot(dx, dy)}px;height:${thick}px;--tint:${tint}`), [{ transform: `${turn} scaleY(0)`, opacity: 1 }, { transform: `${turn} scaleY(1)`, opacity: 1, offset: 0.25 }, { transform: `${turn} scaleY(0)`, opacity: 0.6 }], ms);
    }
    function shot(from, to, tint, name, ms, wait = 0, lift = 0) {
      const box = node.getBoundingClientRect(), angle = Math.atan2((to[1] - from[1]) * box.height, (to[0] - from[0]) * box.width);
      const item = piece(name, `--tint:${tint}`);
      return spend(item, [{ left: `${from[0]}%`, top: `${from[1]}%`, transform: `translate(-50%,-50%) rotate(${angle}rad)`, opacity: 1 },
        { left: `${(from[0] + to[0]) / 2}%`, top: `${(from[1] + to[1]) / 2 - lift}%`, transform: `translate(-50%,-50%) rotate(${angle}rad)`, opacity: 1 },
        { left: `${to[0]}%`, top: `${to[1]}%`, transform: `translate(-50%,-50%) rotate(${angle}rad)`, opacity: 0.9 }], ms, { delay: wait / rate, easing: "ease-in" });
    }
    const dome = (side, tint, ms) => { const [x, y] = middle(side); spend(piece("dome", `left:${x}%;top:${y}%;--tint:${tint}`), [{ transform: "translate(-50%,-50%) scale(0)", opacity: 0 }, { transform: "translate(-50%,-50%) scale(1)", opacity: 1, offset: 0.12 }, { transform: "translate(-50%,-50%) scale(1)", opacity: 1, offset: 0.88 }, { transform: "translate(-50%,-50%) scale(1.1)", opacity: 0 }], ms); };
    const gloom = (ms) => spend(piece("gloom"), [{ opacity: 0 }, { opacity: 1, offset: 0.15 }, { opacity: 1, offset: 0.85 }, { opacity: 0 }], ms);

    function hurt(side, strong) {
      const way = side ? 1 : -1, amount = strong ? 9 : 5;
      run(sides[side].body, [{ transform: "none", filter: "brightness(2)" }, { transform: `translate(${way * amount}%,${-way * amount * 0.4}%) rotate(${way * 4}deg)`, filter: "brightness(1.5)", offset: 0.3 }, { transform: "none", filter: "none" }], 340);
    }
    const lunge = (side) => { const way = side ? -1 : 1; run(sides[side].body, [{ transform: "none" }, { transform: `translate(${way * 16}%,${-way * 9}%) scale(1.05)`, offset: 0.55 }, { transform: "none" }], 460); };

    const ATTACK = {
      blade: (me, foe, tint) => { later(180, () => { slash(foe, tint, 38); audio.play("slash"); }); later(280, () => { slash(foe, tint, -38); audio.play("slash", true); }); },
      cannon: (me, foe, tint) => range(2).forEach((i) => later(180 + i * 90, () => { const [x, y] = middle(me); beam([x + (i ? 8 : -8), y + 5], middle(foe), tint, 9, 300); audio.play("laser"); })),
      reaper: (me, foe, tint) => later(220, () => { slash(foe, tint, -8); ring(foe, tint); audio.play("sweep"); }),
      staff: (me, foe, tint) => { audio.play("orb"); range(3).forEach((i) => shot(middle(me), middle(foe), tint, "orb", 360, 100 + i * 50, 6 + i * 6)); },
      bow: (me, foe, tint) => later(200, () => { audio.play("arrow"); range(3).forEach((i) => { const [x, y] = middle(foe); shot(middle(me), [x + (i - 1) * 7, y + (i - 1) * 5], tint, "arrow", 220, 0, i * 4); }); }),
      aegis: (me, foe, tint) => { later(270, () => { ring(foe, tint); ring(foe, "#fff", 340); audio.play("bash"); }); later(400, () => dome(me, tint, 700)); },
    };
    const SKILL = {
      comet: (me, foe) => { audio.play("magic"); shot([96, -6], middle(foe), "#fac10a", "comet", 600); later(600, () => { flash(foe, "#fde047", 70); ring(foe, "#fb923c"); audio.play("blast"); }); },
      milk: (me) => { flash(me, "#6ee7b7", 60); ring(me, "#6ee7b7"); audio.play("heal"); },
      barrier: (me) => { dome(me, "#60a5fa", 2200); audio.play("magic"); },
      shock: (me, foe) => { ring(me, "#facc15"); later(260, () => { ring(foe, "#facc15"); flash(foe, "#fde047"); audio.play("bash"); }); },
      fury: (me) => { flash(me, "#ef4444", 64); ring(me, "#f97316"); audio.play("fire"); },
      freeze: (me, foe) => { audio.play("magic"); later(280, () => { dome(foe, "#7dd3fc", 1300); audio.play("crack", 2); }); },
      drain: (me, foe) => { later(160, () => slash(foe, "#e11d48", 20)); range(5).forEach((i) => shot(middle(foe), middle(me), "#fb7185", "orb", 420, 300 + i * 70, 8)); audio.play("orb"); },
      breaker: (me, foe) => { later(200, () => { slash(foe, "#f8fafc", 90); audio.play("slash", true); }); later(340, () => { ring(foe, "#f97316"); audio.play("bash"); }); },
    };
    const ULTIMATE = {
      blade(me, foe, tint, ms) { const [x, y] = middle(foe), [a, b] = middle(me); range(24).forEach((i) => { const turn = i / 24 * Math.PI * 2; shot([a + Math.cos(turn) * 24, b - 6 + Math.sin(turn) * 18], [x + (i % 5 - 2) * 4, y + (i % 4 - 1.5) * 4], tint, "sword", 260, ms * (0.26 + i / 24 * 0.6)); if (i % 3 === 0) later(ms * (0.3 + i / 24 * 0.6), () => { audio.play("slash"); hurt(foe); }); }); },
      cannon(me, foe, tint, ms) { const [x, y] = middle(foe); audio.play("scan"); spend(piece("lock", `left:${x}%;top:${y + 12}%;--tint:${tint}`), [{ transform: "translate(-50%,-50%) scale(2.4) rotate(0)", opacity: 0 }, { transform: "translate(-50%,-50%) scale(1) rotate(200deg)", opacity: 1, offset: 0.5 }, { transform: "translate(-50%,-50%) scale(1) rotate(320deg)", opacity: 0 }], ms); later(ms * 0.44, () => { beam([x, -4], [x, y + 14], tint, 64, ms * 0.46); audio.play("blast"); range(3).forEach((i) => later(ms * 0.13 * i, () => { hurt(foe, true); haptic.soft(); })); }); },
      reaper(me, foe, tint, ms) { later(ms * 0.32, () => { beam([-5, 74], [105, 8], tint, 26, ms * 0.5); audio.play("slash", true); }); later(ms * 0.64, () => { hurt(foe, true); flash(foe, tint, 80); audio.play("blast"); }); },
      staff(me, foe, tint, ms) { const [x, y] = middle(foe); audio.play("ring"); spend(piece("hole", `left:${x}%;top:${y}%;--tint:${tint}`), [{ transform: "translate(-50%,-50%) scale(0) rotate(0)" }, { transform: "translate(-50%,-50%) scale(1) rotate(260deg)", offset: 0.25 }, { transform: "translate(-50%,-50%) scale(1.1) rotate(1100deg)", offset: 0.82 }, { transform: "translate(-50%,-50%) scale(0) rotate(1300deg)" }], ms, { easing: "linear" }); range(6).forEach((i) => later(ms * (0.24 + i * 0.09), () => hurt(foe))); later(ms * 0.86, () => { flash(foe, "#fff", 90); hurt(foe, true); audio.play("blast"); }); },
      bow(me, foe, tint, ms) { const [x, y] = middle(foe); audio.play("fire"); range(26).forEach((i) => { const to = [x + Math.sin(i * 12.9) * 17, y + 6 + Math.cos(i * 7.7) * 9]; shot([to[0] - 7, -6], to, i % 2 ? tint : "#fde047", "arrow", 330, ms * (0.12 + i / 26 * 0.74)); if (i % 4 === 0) later(ms * (0.2 + i / 26 * 0.74), () => { hurt(foe); audio.play("arrow"); }); }); later(ms * 0.93, () => { flash(foe, tint, 80); hurt(foe, true); audio.play("blast"); }); },
      aegis(me, foe, tint, ms) { dome(me, tint, 5000); later(ms * 0.16, () => { flash(me, tint, 70); audio.play("heal"); }); range(2).forEach((i) => later(ms * (0.5 + i * 0.26), () => { ring(me, tint); ring(foe, tint); hurt(foe, true); audio.play("bash"); haptic.soft(); })); },
    };

    function stop() { for (const id of timers) root.clearTimeout(id); timers.clear(); }

    return {
      kind: "lite",
      get open() { return Boolean(node); },
      begin(two) {
        cards = two;
        node = document.createElement("div");
        node.className = "duel";
        sides = two.map((card, side) => {
          const box = document.createElement("div"), body = document.createElement("img"), arm = document.createElement("img");
          box.className = "duel-side";
          box.dataset.side = side;
          box.style.setProperty("--tint", `#${LUMI.REGISTRY.elements[card.element].color}`);
          body.src = images(`skin-${card.skin}`);
          arm.src = images(LUMI.artOf(card.weapon));
          body.alt = arm.alt = "";
          arm.className = "duel-weapon";
          const move = document.createElement("div");
          move.className = "duel-body";
          move.append(body, arm);
          box.append(move);
          node.append(box);
          return { box, body: move };
        });
        scene.append(node);
        scene.dataset.duel = "true";
        audio.play("whoosh");
      },
      lead: (event) => (event.k === "skill" ? LUMI.MOVE_LEAD[event.code] : LUMI.MOVE_LEAD[cards[event.s].system]) || 0,
      windup(event) {
        const me = event.s, foe = 1 - me;
        if (event.k === "skill") { SKILL[event.code](me, foe); return; }
        if (["blade", "reaper", "aegis"].includes(cards[me].system)) lunge(me);
        ATTACK[cards[me].system](me, foe, color(me));
      },
      land(event) {
        const strong = (event.c || []).some(Boolean);
        if (event.n && event.n.length) { flash(1 - event.s, color(event.s), strong ? 56 : 38); hurt(1 - event.s, strong); audio.play("impact", strong); haptic[strong ? "soft" : "tap"](); }
      },
      ultimate(event) {
        gloom(event.ms);
        audio.play("ultimate");
        ring(event.s, color(event.s));
        ULTIMATE[event.sys](event.s, 1 - event.s, color(event.s), event.ms);
      },
      charge(side) { ring(side, color(side), 700); later(250, () => ring(side, color(side), 700)); },
      immortal(side) { audio.play("perfect"); dome(side, "#fac10a", 3000); },
      over(loser) {
        sides.forEach(({ body }, side) => {
          if (side === loser) run(body, [{ transform: "none", filter: "none" }, { transform: `translateY(14%) rotate(${side ? 70 : -70}deg)`, filter: "grayscale(1) brightness(.7)" }], 700);
          else if (loser >= 0) run(body, [{ transform: "none" }, { transform: "translateY(-14%)" }, { transform: "none" }], 420, { iterations: still() ? 1 : 4 });
        });
      },
      anchor(side) { const box = node.getBoundingClientRect(), [x, y] = middle(side); return { x: box.left + x / 100 * box.width, y: box.top + (y - 13) / 100 * box.height }; },
      setRate(value) { rate = value; },
      setReducedMotion() {},
      async end() { stop(); if (node) node.remove(); node = null; scene.dataset.duel = "false"; },
      dispose() { stop(); if (node) node.remove(); node = null; },
    };
  }

  Object.assign(LUMI, { createLiteArena });
})(typeof window === "undefined" ? globalThis : window);
