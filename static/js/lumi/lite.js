/* LUMI without WebGL: pictures rendered from the same 3D model, moved with CSS. Same functions as show.js, so
   the app does not care which one it talks to. */
(function (root) {
  "use strict";

  const LUMI = (root.LUMI = root.LUMI || {});
  const COLUMNS = 4, ROWS = 3;
  const POSES = ["calm", "energetic", "hungry", "sleepy", "lonely", "asleep", "joy", "love", "fire", "proud", "wink", "chewing"];

  /** ``images`` is the versioned address of static/img/lumi: ``images("lite-light")``. */
  function createLite(host, { audio, haptic, on, images }) {
    const make = (name, parent) => {
      const node = document.createElement("div");
      node.className = name;
      parent.appendChild(node);
      return node;
    };
    const scene = make("lite", host);
    const aura = make("lite-aura", scene), body = make("lite-body", scene), extra = make("lite-extra", body);  // worn things move with the body
    const lights = [0, 1, 2].map((i) => {
      const button = make("lite-satellite", scene);
      button.dataset.index = i;
      button.appendChild(LUMI.icon(["heart", "swords", "users"][i]));
      return button;
    });
    let state = { skin: "light", aura: "", accessory: "", sleeping: false, mood: "calm" }, preview = null;
    let emotion = "", chewing = false, playing = false, reduced = false, until = 0, dead = false;

    const cell = (index) => `${(index % COLUMNS) / (COLUMNS - 1) * 100}% ${Math.floor(index / COLUMNS) / (ROWS - 1) * 100}%`;
    const wait = (seconds) => new Promise((resolve) => root.setTimeout(resolve, seconds * 1000));

    function draw() {
      const look = { ...state, ...preview };
      const wished = chewing ? "chewing" : state.sleeping ? "asleep" : emotion || state.mood;
      const pose = POSES.includes(wished) ? wished : "lonely";  // no picture of its own for "dirty"
      const skin = LUMI.SKIN_LOOKS && LUMI.SKIN_LOOKS[look.skin];
      scene.dataset.rarity = (skin && skin.rarity) || "";
      scene.dataset.dirty = String(!state.sleeping && state.mood === "dirty");
      body.style.backgroundImage = `url("${images(`lite-${look.skin}`)}")`;
      body.style.backgroundPosition = extra.style.backgroundPosition = cell(POSES.indexOf(pose));
      for (const [node, code] of [[aura, look.aura], [extra, look.accessory]]) {
        node.hidden = !code;
        if (code) node.style.backgroundImage = `url("${images(`lite-${code}`)}")`;
      }
      scene.dataset.pose = pose;
    }

    function feel(name, seconds) {
      emotion = name;
      const mine = (until = Date.now() + seconds * 1000);
      draw();
      root.setTimeout(() => { if (until === mine && !dead) { emotion = ""; draw(); } }, seconds * 1000);
    }

    function move(node, frames, seconds) {
      return node.animate(frames, { duration: (reduced ? Math.min(0.2, seconds) : seconds) * 1000, easing: "cubic-bezier(.3,1.4,.5,1)" }).finished.catch(() => null);
    }
    const bounce = (amount) => move(body, [{ transform: "none" }, { transform: `scale(${1 + amount},${1 - amount})` },
      { transform: `scale(${1 - amount * 0.6},${1 + amount * 0.6}) translateY(-3%)` }, { transform: "none" }], 0.5);

    function sparks(icon, count) {
      if (reduced) count = Math.min(2, count);
      for (let i = 0; i < count; i++) {
        const node = LUMI.icon(icon, "lite-spark");
        node.style.left = `${30 + Math.random() * 40}%`;
        node.style.top = `${30 + Math.random() * 35}%`;
        scene.appendChild(node);
        node.animate([{ transform: "scale(.3)", opacity: 1 }, { transform: `translate(${(Math.random() - 0.5) * 90}px,${-50 - Math.random() * 70}px) scale(1)`, opacity: 0 }],
          { duration: 900 + Math.random() * 600, easing: "ease-out" }).finished.catch(() => null).then(() => node.remove());
      }
    }

    function zoneAt(y) {
      const box = body.getBoundingClientRect(), at = (y - box.top) / box.height;
      return at < 0.42 ? "head" : at < 0.6 ? "body" : "belly";
    }

    let stroked = 0;
    const gestures = LUMI.createGestures(scene, (x, y) => {
      const index = lights.findIndex((node) => {
        const box = node.getBoundingClientRect();
        return x >= box.left - 6 && x <= box.right + 6 && y >= box.top - 6 && y <= box.bottom + 6;
      });
      if (index >= 0) return { satellite: index };
      const box = body.getBoundingClientRect();
      const inside = Math.hypot((x - box.left) / box.width - 0.5, (y - box.top) / box.height - 0.52) < 0.36;
      return inside ? { zone: zoneAt(y) } : null;
    }, {
      start() { audio.unlock(); },
      tap(hit) {
        if (!hit) return;
        if (hit.satellite !== undefined) {
          if (playing) on.satellite(hit.satellite);
          else { audio.play("arrive", hit.satellite); haptic.tap(); move(lights[hit.satellite], [{ scale: 1 }, { scale: 1.3 }, { scale: 1 }], 0.4); }
          return;
        }
        if (playing) return;
        bounce(state.sleeping ? 0.03 : 0.09);
        audio.play("poke", hit.zone);
        haptic.tap();
        if (!state.sleeping) { sparks("star", 3); feel("joy", 1.4); }
        on.touch("poke", hit.zone);
      },
      stroke({ hit, dx, dy }) {
        if (playing) return;
        if (!stroked) {
          audio.purr(true);
          if (!state.sleeping) feel("love", 3);
          on.touch("pet", hit.zone === "head" ? "head" : "body");
        }
        const before = Math.floor(stroked / 40);
        stroked += Math.hypot(dx, dy) + 0.01;
        if (Math.floor(stroked / 40) > before) { sparks("heart", 1); haptic.stroke(); }
      },
      strokeEnd() { stroked = 0; audio.purr(false); },
    });

    draw();

    return {
      kind: "lite", gone: new Promise(() => null),  // its scenes run on timers and always end
      setState(next) {
        const woke = state.sleeping && !next.sleeping, slept = !state.sleeping && next.sleeping;
        state = { skin: next.skin, aura: next.aura, accessory: next.accessory, sleeping: next.sleeping, mood: next.mood };
        if (slept) audio.play("lullaby");
        if (woke) { audio.play("wake"); bounce(0.08); feel("joy", 2); }
        draw();
      },
      speak(name, seconds) { feel(name, seconds + 1.4); scene.dataset.talking = "true"; root.setTimeout(() => { scene.dataset.talking = "false"; }, seconds * 1000); },
      hush() { scene.dataset.talking = "false"; },
      react: feel,
      shake() { move(body, [{ translate: "0" }, { translate: "-3%" }, { translate: "3%" }, { translate: "0" }], 0.4); },
      async feed(code) {
        if (LUMI.CARE_COLORS && LUMI.CARE_COLORS[code]) { await this.bathe(); return; }
        const item = document.createElement("img");
        item.src = images(`item-${code}`);
        item.alt = "";
        item.className = "lite-item";
        scene.appendChild(item);
        audio.play("whoosh");
        await item.animate([{ transform: "translate(-50%,150%) scale(1)" }, { transform: "translate(-50%,-20%) scale(1.15)", offset: 0.6 },
          { transform: "translate(-50%,-50%) scale(.1)" }], { duration: reduced ? 400 : 900, easing: "ease-in-out", fill: "forwards" }).finished.catch(() => null);
        item.remove();
        chewing = true;
        draw();
        for (let bite = 0; bite < 4; bite++) { audio.play("chew"); haptic.soft(); bounce(0.03); await wait(0.3); }
        chewing = false;
        audio.play("gulp");
        feel(code === "arena_fire" ? "fire" : code === "locket_candy" ? "love" : "joy", 2.2);
        sparks(code === "arena_fire" ? "flame" : code === "qr_battery" ? "bolt" : "heart", 6);
        audio.play(code === "arena_fire" ? "fire" : code === "qr_battery" ? "charge" : "yum");
      },
      async bathe() {
        const beam = make("lite-beam", scene);
        audio.play("scan");
        for (let pass = 0; pass < 2; pass++) {
          audio.play("bubbles");
          haptic.soft();
          sparks("bath", 4);
          await beam.animate([{ top: "12%", opacity: 0 }, { opacity: 1, offset: 0.3 }, { top: "88%", opacity: 0 }], { duration: 1000 }).finished.catch(() => null);
        }
        beam.remove();
        feel("joy", 2);
        sparks("star", 5);
      },
      async groom() {
        const brush = document.createElement("img");
        brush.src = images("item-soft_brush");
        brush.alt = "";
        brush.className = "lite-item";
        scene.appendChild(brush);
        audio.purr(true);
        await brush.animate([{ transform: "translate(-150%,-160%)" }, { transform: "translate(50%,-90%)" }, { transform: "translate(-150%,-30%)" },
          { transform: "translate(50%,30%)" }], { duration: reduced ? 500 : 1800, easing: "ease-in-out" }).finished.catch(() => null);
        brush.remove();
        audio.purr(false);
        haptic.success();
        sparks("heart", 6);
        feel("love", 2.2);
      },
      async arrive() {
        lights.forEach((node) => { node.style.visibility = "hidden"; });
        for (let i = 0; i < 3; i++) {
          await wait(0.4);
          lights[i].style.visibility = "";
          audio.play("arrive", i);
          await move(lights[i], [{ scale: 0 }, { scale: 1.2 }, { scale: 1 }], 0.4);
        }
      },
      async orders() { sparks("star", 8); await wait(0.6); audio.play("coin"); haptic.success(); feel("joy", 2.2); await wait(0.5); },
      levelUp() {
        audio.play("level");
        haptic.success();
        sparks("star", 10);
        feel("proud", 3);
        let skip;
        const promise = new Promise((resolve) => { skip = resolve; root.setTimeout(resolve, reduced ? 1200 : 3000); });
        return { promise, skip };
      },
      awaitFirstTouch() { bounce(0.05); },
      preview(look) { preview = look; draw(); },
      game: {
        start() { playing = true; },
        light(index) { lights.forEach((node, i) => { node.dataset.lit = String(i === index); }); },
        hit(index, streak) { bounce(0.05); audio.play("hit", streak); haptic.tap(); },
        miss() { audio.play("miss"); haptic.soft(); },
        end() { playing = false; lights.forEach((node) => { node.dataset.lit = "false"; }); },
      },
      setFree(top, bottom) { scene.style.inset = `${top}px 0 ${bottom}px 0`; },
      faceFront() {},
      get turned() { return false; },
      setReducedMotion(value) { reduced = value; scene.dataset.still = String(value); },
      stats: () => null,
      dispose() { dead = true; gestures.dispose(); scene.remove(); audio.purr(false); },
    };
  }

  Object.assign(LUMI, { createLite, LITE_POSES: POSES });
})(typeof window === "undefined" ? globalThis : window);
