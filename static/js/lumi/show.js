/* What LUMI does on the 3D stage. The app asks for a scene (feed, bathe, level up...) and gets a promise;
   nothing here decides about points, stock or rewards. ``lite.js`` offers the same functions without WebGL. */
(function (root) {
  "use strict";

  const LUMI = (root.LUMI = root.LUMI || {});

  const FOOD = {  // crumbs, the feeling afterwards and which satellite answers
    star_milk: { crumbs: [0xffffff, 0xfff3d6], feel: "joy", taste: "yum" },
    star_mochi: { crumbs: [0xffa3bd, 0xffffff], feel: "joy", taste: "yum" },
    locket_candy: { crumbs: [0xfac10a, 0xf0315f], feel: "love", taste: "yum", satellite: 0 },
    arena_fire: { crumbs: [0xff7a3c, 0xffd166], feel: "fire", taste: "fire", satellite: 1 },
    qr_battery: { crumbs: [0x34d399, 0xffd84a], feel: "wink", taste: "charge", satellite: 2 },
  };

  /** ``on``: touch(kind, zone), satellite(index), turned(isTurned), lost(), restored(). */
  function createShow(canvas, { audio, haptic, on }) {
    const stage = LUMI.createStage(canvas, { onLost: on.lost, onRestored: on.restored });
    const { mascot, cosmos, moods, look } = stage;
    const effects = LUMI.createEffects(() => stage.quality.sparks);
    const wardrobe = LUMI.createWardrobe(stage);
    stage.scene.add(effects.points);
    const V = () => new THREE.Vector3();
    const mouthAt = V(), badgeAt = V(), headAt = V(), crownAt = V(), spot = V(), eyeTarget = V();

    let reduced = false, night = false, disposed = false;
    let state = null, preview = null;
    let turned = false, gazeAt = null, gazeUntil = 0, clock = 0, wander = 3, wanderTo = { x: 0, y: 0 };
    let petUntil = 0, petSpark = 0, zzz = 0, feeling = 0, playing = false, curious = 0;
    const timers = new Set();
    let leave;
    const gone = new Promise((resolve) => { leave = resolve; });  // a scene that never ends must not hold the buttons

    const wait = (seconds) => new Promise((resolve) => {
      const entry = { at: clock + seconds, resolve };
      timers.add(entry);
    });
    /** Run ``step(0..1)`` every frame for some seconds. */
    const animate = (seconds, step) => new Promise((resolve) => {
      let t = 0;
      const stop = stage.onFrame((dt) => {
        t = Math.min(1, t + dt / seconds);
        step(t);
        if (t >= 1) { stop(); resolve(); }
      });
    });

    function feel(emotion, seconds) {
      moods.setEmotion(emotion);
      feeling = clock + seconds;
    }

    function lookToward(point, seconds) {
      gazeAt = point;
      gazeUntil = clock + seconds;
    }

    stage.onFrame((dt, pose) => {
      clock += dt;
      for (const timer of timers) if (timer.at <= clock) { timers.delete(timer); timer.resolve(); }
      mascot.face.mouth.getWorldPosition(mouthAt);
      mouthAt.y -= 0.11;
      mascot.badge.getWorldPosition(badgeAt);
      mascot.rig.localToWorld(headAt.set(0, 0.95, 0.2));
      mascot.crown.getWorldPosition(crownAt);
      if (feeling && clock > feeling && !moods.talking) { feeling = 0; moods.setEmotion(""); }

      // Where LUMI looks: a finger or a flying thing, else at the customer with small glances around.
      if (gazeAt && clock < gazeUntil) {
        const p = eyeTarget.copy(gazeAt).project(stage.camera);
        look.x = LUMI.clamp(p.x * 1.15, -1.3, 1.3);
        look.y = LUMI.clamp(p.y * 1.15, -1.3, 1.3);
      } else {
        gazeAt = null;
        wander -= dt;
        if (wander < 0) {
          wander = 2.2 + Math.random() * 3.4;
          const away = Math.random() < 0.45 && !moods.asleep;
          wanderTo = away ? { x: (Math.random() - 0.5) * 1.3, y: (Math.random() - 0.4) * 0.9 } : { x: 0, y: 0 };
        }
        look.x = wanderTo.x;
        look.y = wanderTo.y;
      }
      if (petUntil && clock > petUntil) {
        petUntil = 0;
        look.leanX = look.leanY = 0;
        moods.end("petted");
        audio.purr(false);
      }
      if (moods.asleep) {
        zzz -= dt;
        if (zzz < 0) {
          zzz = reduced ? 2.6 : 1.25;
          effects.burst("zzz", spot.copy(headAt).add(eyeTarget.set(0.5, -0.1, 0.4)), 1, { size: 0.3, life: 2.6, speed: 0.05, rise: 0.42, sway: 0.45,
            drag: 0.2, color: 0x8b8cf8, flat: true });
        }
      }
      const away = stage.facing < 0.82;
      if (away !== turned) { turned = away; on.turned(turned); }
      effects.update(dt);
    });

    const watch = new ResizeObserver(() => effects.resize(stage.renderer.domElement.height));
    watch.observe(canvas);

    // --- Touch --------------------------------------------------------------------------------------------------
    const gestures = LUMI.createGestures(canvas, stage.pick, {
      start(hit, x, y) {
        audio.unlock();
        stage.hold(true);
        lookToward(stage.pointAt(x, y, 1.7), 1.2);
        if (curious) {  // First touch: a curious satellite comes to the finger, LUMI follows it and blinks.
          curious = 0;
          const near = stage.pointAt(x, y, 2.1);
          near.x += near.x > 0 ? -0.35 : 0.35;
          near.y += 0.45;
          cosmos.attract(0, near, 1);
          lookToward(near, 2.4);
          audio.play("arrive", 0);
          wait(0.75).then(() => mascot.face.blink());
          wait(1.25).then(() => { mascot.face.blink(); effects.burst("spark", near, 8, { size: 0.24, color: 0xfac10a }); });
          wait(2.2).then(() => cosmos.release());
        }
      },
      end() { stage.hold(false); },
      look(x, y) { lookToward(stage.pointAt(x, y, 1.7), 1); },
      tap(hit) {
        if (!hit) return;
        if (hit.satellite !== undefined) {
          if (playing) { on.satellite(hit.satellite); return; }
          audio.play("arrive", hit.satellite);
          haptic.tap();
          effects.burst("spark", hit.point, 7, { size: 0.22, color: [0xfac10a, 0xfb7185, 0x34d399][hit.satellite] });
          cosmos.satellites[hit.satellite].size *= 1.35;
          lookToward(cosmos.satellites[hit.satellite].holder.position, 1.4);
          return;
        }
        if (playing) return;
        poke(hit.zone, hit.point);
        on.touch("poke", hit.zone);
      },
      stroke({ hit, x, dx, dy }) {
        if (playing) return;
        if (!petUntil) {
          moods.act("petted");
          audio.purr(true);
          on.touch("pet", hit.zone === "head" ? "head" : "body");
        }
        petUntil = clock + 0.45;
        const box = canvas.getBoundingClientRect();
        look.leanX = LUMI.clamp(((x - box.left) / box.width - 0.5) * 2.2, -1, 1) * (reduced ? 0.4 : 1);
        look.leanY = LUMI.clamp(-dy * 0.05, -0.6, 0.6);
        petSpark += Math.hypot(dx, dy);
        if (petSpark > 34) {
          petSpark = 0;
          effects.burst(Math.random() < 0.55 ? "heart" : "star", hit.point, 2, { size: 0.26, life: 1.1, speed: 0.7, rise: 0.9, spin: 2,
            color: [0xf0315f, 0xfac10a, 0xff8fae] });
          audio.play("sparkle");
          haptic.stroke();
        }
      },
      strokeEnd() { petUntil = clock + 0.2; },
      turn: (dx, dy) => { if (!playing) stage.turn(dx, dy); },
      turnEnd: (speed) => { if (!playing) stage.fling(reduced ? 0 : speed); },
      pinch: (ratio) => { if (!playing) stage.zoom(ratio); },
    });

    function poke(zone, point) {
      mascot.poke(point, moods.asleep ? 0.35 : 1);
      moods.act("poked", moods.asleep ? 0.25 : 0.42);
      mascot.face.blink();
      audio.play("poke", zone);
      haptic.tap();
      if (moods.asleep) return;
      effects.burst("star", point, 5, { size: 0.2, life: 0.7, speed: 1.6, spin: 5, color: [0xfac10a, 0xffffff] });
      if (zone === "belly") feel("joy", 1.5);
      if (zone === "badge") { mascot.shine(0.9); effects.burst("spark", point, 6, { size: 0.3, color: 0xfac10a }); }
      if (zone === "engine") effects.burst("flame", point, 8, { size: 0.26, life: 0.8, speed: 0.7, rise: -1.2, color: [0x38bdf8, 0x6ee7ff] });
    }

    // --- Scenes -------------------------------------------------------------------------------------------------
    async function feed(code) {
      if (code === "galaxy_foam") return bathe(true);
      const food = FOOD[code];
      stage.faceFront();
      if (stage.facing < 0.3) await wait(0.45);
      const box = canvas.getBoundingClientRect();
      const item = LUMI.createItem(code, mascot.materials);
      const from = stage.pointAt(box.left + box.width * 0.5, box.top + box.height * 0.93, 1.5);
      const at = item.position;
      stage.scene.add(item);
      moods.act("waiting");
      audio.play("whoosh");
      await animate(reduced ? 0.55 : 0.95, (t) => {
        const e = t * t * (3 - 2 * t), near = Math.max(0, (t - 0.8) / 0.2);
        at.lerpVectors(from, mouthAt, e);
        at.y += Math.sin(e * Math.PI) * 0.55;
        at.z += Math.sin(e * Math.PI) * 0.65 + 0.12 * (1 - near);
        item.rotation.set(0.15, reduced ? 0 : t * 5.2, reduced ? 0 : Math.sin(t * 7) * 0.25);
        item.scale.setScalar(Math.min(1, t * 5) * (1.15 - near * 0.95));
        lookToward(at, 0.2);
      });
      stage.scene.remove(item);
      item.traverse((node) => {
        if (node.geometry) node.geometry.dispose();
        if (node.material && !Object.values(mascot.materials).includes(node.material)) node.material.dispose();
      });
      moods.end("waiting");
      moods.act("chewing", 1.35);
      for (let bite = 0; bite < 4; bite++) {
        audio.play("chew");
        haptic.soft();
        effects.burst("crumb", mouthAt, 4, { size: 0.085, life: 0.6, speed: 0.9, gravity: 2.6, color: food.crumbs });
        await wait(0.32);
      }
      audio.play("gulp");
      mascot.nudge(0.75);
      if (food.satellite !== undefined) {
        cosmos.light(food.satellite);
        wait(2.2).then(() => { if (!playing) cosmos.light(-1); });
      }
      after(code);
      feel(food.feel, 2.4);
      audio.play(food.taste);
      await wait(0.35);
    }

    /** Each food leaves its own trace on LUMI. */
    function after(code) {
      const around = (kind, count, o) => effects.burst(kind, spot.copy(mascot.rig.position), count, { spread: 1.7, flat: true, ...o });
      if (code === "locket_candy") {
        effects.burst("heart", headAt, 16, { size: 0.34, life: 1.6, speed: 1.3, rise: 0.9, color: [0xf0315f, 0xfac10a, 0xff8fae] });
      } else if (code === "arena_fire") {
        mascot.nudge(1);
        for (let i = 0; i < 4; i++) wait(i * 0.3).then(() => around("flame", 9, { size: 0.42, life: 1, rise: 1.7, spread: 2, color: [0xff5a3c, 0xffa13c, 0xffd166] }));
      } else if (code === "qr_battery") {
        scan(1, 0x34d399);
        for (let i = 0; i < 3; i++) wait(i * 0.3).then(() => around("bolt", 7, { size: 0.34, life: 0.8, rise: 1, color: [0xffd84a, 0x34d399] }));
      } else if (code === "star_mochi") {
        effects.burst("petal", mouthAt, 12, { size: 0.24, life: 1.5, speed: 1.2, rise: 0.6, gravity: 0.7, spin: 4, color: [0xffa3bd, 0xff6f9c] });
      } else {
        effects.burst("star", headAt, 12, { size: 0.24, life: 1.4, speed: 1.3, rise: 0.6, spin: 4, color: [0xffffff, 0xfac10a] });
      }
    }

    /** A band of light runs over the mesh from the crown to the feet. */
    function scan(seconds, color) {
      mascot.body.uniforms.uScanColor.value.copy(LUMI.vivid(color));
      cosmos.scan.material.color.setHex(color);
      cosmos.scan.ring.visible = true;
      return animate(seconds, (t) => {
        const y = 1.45 - t * 2.75;
        mascot.body.uniforms.uScan.value = y;
        cosmos.scan.ring.position.y = mascot.rig.position.y + y;
        cosmos.scan.material.opacity = Math.sin(Math.min(1, t * 1.02) * Math.PI) * 0.55;
      }).then(() => {
        mascot.body.uniforms.uScan.value = -9;
        cosmos.scan.ring.visible = false;
      });
    }

    async function bathe(foam) {
      stage.faceFront();
      moods.act("bathing");
      audio.play("scan");
      let drip = 0;
      const stop = stage.onFrame((dt) => {
        drip -= dt;
        if (drip > 0) return;
        drip = foam ? 0.06 : 0.11;
        const y = mascot.body.uniforms.uScan.value;
        if (y > -2) effects.burst("bubble", spot.set((Math.random() - 0.5) * 2, mascot.rig.position.y + y, 0.7), foam ? 3 : 2, {
          size: foam ? 0.34 : 0.24, life: 1.7, speed: 0.4, rise: 0.75, sway: 0.4, color: [0xffffff, 0xa9c8ff, 0xc9b6ff, 0x9fe8dc] });
      });
      for (let pass = 0; pass < (foam ? 3 : 2); pass++) {
        audio.play("bubbles");
        haptic.soft();
        await scan(1.15, pass % 2 ? 0x8b8cf8 : 0x34d399);
      }
      stop();
      moods.end("bathing");
      effects.burst("spark", spot.copy(mascot.rig.position), 22, { size: 0.34, life: 1.6, speed: 1.6, spread: 1.8, spin: 2, color: [0xffffff, 0xfac10a, 0x34d399] });
      mascot.nudge(0.6);
      feel("joy", 2);
      audio.play("yum");
      await wait(0.3);
    }

    async function arrive() {
      cosmos.hideSatellites();
      for (let i = 0; i < 3; i++) {
        await wait(i ? 0.62 : 0.35);
        cosmos.arrive(i);
        lookToward(cosmos.satellites[i].holder.position, 1.1);
        wait(0.9).then(() => {
          audio.play("arrive", i);
          effects.burst("spark", cosmos.satellites[i].holder.position, 7, { size: 0.22, color: [0xfac10a, 0xfb7185, 0x34d399][i] });
        });
      }
      await wait(1.3);
    }

    /** Orders become stars: one satellite pours light into the badge. ``count`` old orders make one stream. */
    async function orders(count) {
      stage.faceFront();
      const near = V();
      near.set(1.15 * cosmos.state.spread, 0.75, 1.3).applyQuaternion(stage.camera.quaternion);
      cosmos.attract(2, near, 1);
      cosmos.light(2);
      lookToward(cosmos.satellites[2].holder.position, 1.6);
      await wait(0.75);
      const pieces = Math.min(22, 8 + count * 2);
      effects.stream("star", cosmos.satellites[2].holder.position, badgeAt, pieces, { gap: 0.06, life: 0.8, size: 0.23, color: [0xfac10a, 0xffe08a] });
      for (let i = 0; i < pieces; i++) wait(0.75 + i * 0.06).then(() => { mascot.shine(0.16); if (i % 2 === 0) audio.play("star", i / 2); });
      await wait(0.8 + pieces * 0.06);
      haptic.success();
      audio.play("coin");
      effects.burst("spark", badgeAt, 12, { size: 0.36, life: 1.1, speed: 1.5, color: 0xfac10a });
      mascot.nudge(0.7);
      feel("joy", 2.2);
      cosmos.release();
      cosmos.light(-1);
    }

    /** Evolution. Touch and buttons keep working; ``skip`` ends it at once. */
    function levelUp() {
      let done = false;
      const seconds = reduced ? 1.2 : 3.4;
      stage.faceFront();
      moods.act("rising");
      audio.play("level");
      haptic.success();
      cosmos.formation(true);
      cosmos.openTesseract(true);
      const party = () => {
        if (done) return;
        effects.burst("star", crownAt, 14, { size: 0.32, life: 1.6, speed: 2.2, gravity: 1.3, spin: 6, color: [0xfac10a, 0xffffff, 0x8b8cf8, 0xfb7185] });
        mascot.shine(0.5);
      };
      party();
      if (!reduced) { wait(0.8).then(party); wait(1.6).then(party); }
      let release;
      const promise = new Promise((resolve) => { release = resolve; });
      const finish = () => {
        if (done) return;
        done = true;
        moods.end("rising");
        cosmos.formation(playing);
        cosmos.openTesseract(false);
        feel("proud", 2.6);
        release();
      };
      wait(seconds).then(finish);
      return { promise, skip: finish };
    }

    function dress() {
      const wear = { ...(state || { skin: "light", aura: "", accessory: "" }), ...preview };
      stage.setSkin(wear.skin);
      wardrobe.wear("aura", wear.aura);
      wardrobe.wear("accessory", wear.accessory);
    }

    dress();
    stage.start();

    return {
      kind: "3d", stage, effects, gone,
      setState(next) {
        const fellAsleep = next.sleeping && state && !state.sleeping, woke = !next.sleeping && state && state.sleeping;
        state = { skin: next.skin, aura: next.aura, accessory: next.accessory, sleeping: next.sleeping };
        night = next.sleeping;
        moods.setMood(next.mood);
        dress();
        if (fellAsleep) { audio.play("lullaby"); feel("", 0); }
        if (woke) {
          audio.play("wake");
          mascot.nudge(1);
          effects.burst("star", headAt, 10, { size: 0.24, life: 1.2, speed: 1.4, spin: 4, color: 0xfac10a });
          feel("joy", 2);
        }
      },
      speak(emotion, seconds) {
        moods.setEmotion(emotion);
        moods.talk(seconds);
        feeling = clock + seconds + 1.6;
      },
      hush() { moods.talk(0); },
      react(emotion, seconds) { feel(emotion, seconds); },
      shake() { mascot.nudge(0.35); wanderTo = { x: -0.7, y: 0 }; wander = 0.25; wait(0.25).then(() => { wanderTo = { x: 0.7, y: 0 }; wander = 0.3; }); },
      feed, bathe, arrive, orders, levelUp,
      awaitFirstTouch() { curious = 1; },
      preview(look3d) { preview = look3d; dress(); },
      game: {
        start() {
          playing = true;
          stage.faceFront();
          cosmos.release();
          cosmos.formation(true);
          moods.act("playing");
        },
        light(index) {
          cosmos.light(index);
          if (index >= 0) lookToward(cosmos.satellites[index].holder.position, 30);
        },
        hit(index, streak) {
          effects.burst("star", cosmos.satellites[index].holder.position, 9, { size: 0.26, life: 0.7, speed: 1.9, spin: 6, color: [0xfac10a, 0xfb7185, 0x34d399][index] });
          cosmos.satellites[index].size *= 1.4;
          mascot.nudge(0.3 + Math.min(0.4, streak * 0.04));
          audio.play("hit", streak);
          haptic.tap();
        },
        miss(index) {
          if (index >= 0) cosmos.satellites[index].size *= 0.6;
          audio.play("miss");
          haptic.soft();
        },
        end() {
          playing = false;
          cosmos.light(-1);
          cosmos.formation(false);
          moods.end("playing");
          gazeAt = null;
        },
      },
      setFree: (top, bottom, jump) => stage.setFree(top, bottom, jump),
      faceFront: () => stage.faceFront(),
      get turned() { return turned; },
      get night() { return night; },
      setReducedMotion(on2) { reduced = on2; moods.setReducedMotion(on2); },
      stats() {
        const list = stage.frames.slice(-300).sort((a, b) => a - b);
        const sum = list.reduce((a, b) => a + b, 0);
        return { fps: list.length ? 1000 / (sum / list.length) : 0, p95: list[Math.floor(list.length * 0.95)] || 0, level: stage.quality.level };
      },
      dispose() {
        if (disposed) return;
        disposed = true;
        gestures.dispose();
        watch.disconnect();
        timers.clear();
        audio.purr(false);
        stage.dispose();
        leave();
      },
    };
  }

  Object.assign(LUMI, { createShow });
})(typeof window === "undefined" ? globalThis : window);
