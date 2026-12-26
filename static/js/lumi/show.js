/* What LUMI does on the 3D stage. The app asks for a scene (feed, bathe, level up...) and gets a promise;
   nothing here decides about points, stock or rewards. ``lite.js`` offers the same functions without WebGL. */
(function (root) {
  "use strict";

  const LUMI = (root.LUMI = root.LUMI || {});

  const FOOD = {  // crumbs, the feeling afterwards and which satellite answers
    star_milk: { crumbs: [0xffffff, 0xfff3d6], feel: "joy", taste: "yum" },
    star_mochi: { crumbs: [0xffa3bd, 0xffffff], feel: "joy", taste: "yum" },
    locket_candy: { crumbs: [0xfac10a, 0xf0315f], feel: "love", taste: "yum", satellite: 0 },
    arena_fire: { crumbs: [0xff7a3c, 0xffd166], feel: "battle", taste: "fire", satellite: 1 },
    qr_battery: { crumbs: [0x34d399, 0xffd84a], feel: "wink", taste: "charge", satellite: 2 },
    holo_tea: { crumbs: [0x67e8f9, 0xf0abfc], feel: "joy", taste: "yum", burst: ["bubble", [0x67e8f9, 0xf0abfc, 0xfde68a]] },
    star_onigiri: { crumbs: [0xffffff, 0x2f5d46], feel: "joy", taste: "yum" },
    moon_ramen: { crumbs: [0xffe6a3, 0xffffff], feel: "joy", taste: "yum", burst: ["spark", [0xffe6a3, 0xffffff]] },
    cosmic_sushi: { crumbs: [0x8b5cf6, 0xff5fa2], feel: "love", taste: "yum", burst: ["star", [0x8b5cf6, 0xff5fa2, 0x22d3ee]] },
    royal_cake: { crumbs: [0xffc2d4, 0xfac10a], feel: "proud", taste: "yum", burst: ["star", [0xfac10a, 0xffffff]] },
    phoenix_feast: { crumbs: [0xff5a1a, 0xfde047], feel: "battle", taste: "fire", burst: ["flame", [0xff5a3c, 0xffa13c, 0xffd166]] },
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
    let state = null, preview = null, gear = { weapon: "", weapon_level: 0, mount: "" }, arena = null, scene = null;
    let turned = false, gazeAt = null, gazeUntil = 0, clock = 0, wander = 3, wanderTo = { x: 0, y: 0 };
    let petUntil = 0, petSpark = 0, zzz = 0, feeling = 0, playing = false, curious = 0, shed = 1, grime = 1;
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
      shimmer(dt);
      if (moods.mood === "dirty") {  // Little grey specks: something to wash off.
        grime -= dt;
        if (grime < 0) {
          grime = reduced ? 3 : 1.1;
          spot.set((Math.random() - 0.5) * 1.5, mascot.rig.position.y - 0.5 + Math.random() * 1.2, 0.75);
          effects.burst("crumb", spot, 3, { size: 0.09, life: 1.4, speed: 0.15, gravity: 0.5, color: [0x8a7a66, 0xa89c8c] });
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
      if (LUMI.CARE_COLORS[code]) return bathe(code);
      const food = FOOD[code] || FOOD.star_milk;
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
        const [kind, color] = (FOOD[code] && FOOD[code].burst) || ["star", [0xffffff, 0xfac10a]];
        effects.burst(kind, headAt, kind === "flame" ? 18 : 12, { size: 0.24, life: 1.4, speed: 1.3, rise: 0.6, spin: 4, color });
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

    async function bathe(code) {
      const foam = LUMI.CARE_COLORS[code] || null;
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
          size: foam ? 0.34 : 0.24, life: 1.7, speed: 0.4, rise: 0.75, sway: 0.4, color: foam || [0xffffff, 0xa9c8ff, 0xc9b6ff, 0x9fe8dc] });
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

    /** The soft brush travels over LUMI, which closes its eyes and purrs. */
    async function groom() {
      stage.faceFront();
      const brush = LUMI.createItem("soft_brush", mascot.materials);
      brush.scale.setScalar(1.25);
      stage.scene.add(brush);
      moods.act("petted");
      audio.purr(true);
      let spark = 0;
      await animate(reduced ? 0.9 : 2.2, (t) => {
        const swing = Math.sin(t * Math.PI * 5);
        brush.position.set(swing * 0.72, mascot.rig.position.y + 0.72 - t * 1.05 + Math.abs(swing) * 0.08, 0.98);
        brush.rotation.set(0.35, 0, -swing * 0.45);
        lookToward(brush.position, 0.2);
        spark += 1;
        if (spark % 6 === 0) effects.burst("spark", brush.position, 2, { size: 0.2, life: 0.8, speed: 0.5, rise: 0.5, color: [0xffffff, 0xfac10a, 0xffc2d9] });
      });
      stage.scene.remove(brush);
      brush.traverse((node) => {
        if (node.geometry) node.geometry.dispose();
        if (node.material && !Object.values(mascot.materials).includes(node.material)) node.material.dispose();
      });
      moods.end("petted");
      audio.purr(false);
      haptic.success();
      effects.burst("heart", headAt, 10, { size: 0.3, life: 1.4, speed: 1, rise: 0.8, color: [0xf0315f, 0xfac10a, 0xff8fae] });
      feel("love", 2.2);
      await wait(0.3);
    }

    /** Rare skins shed something of their own now and then. */
    function shimmer(dt) {
      const look = mascot.skinLook;
      if (!look || !look.fx || reduced || moods.asleep) return;
      shed -= dt;
      if (shed > 0) return;
      shed = look.fx.every * (0.7 + Math.random() * 0.6);
      spot.set((Math.random() - 0.5) * 2.3, mascot.rig.position.y - 0.7 + Math.random() * 1.7, 0.25 + Math.random() * 0.45);
      effects.burst(look.fx.kind, spot, 1, { size: 0.2, life: 1.7, speed: 0.18, rise: 0.4, sway: 0.3, spin: 1.5, color: look.fx.colors });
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
      if (arena && arena.open) return;  // dressed for the fight; asked again when it is over
      const wear = { ...(state || { skin: "light", aura: "", accessory: "", stage: 1 }), ...gear, ...preview };
      stage.setSkin(wear.skin);
      wardrobe.dress(wear.skin);
      wardrobe.arm(wear.weapon, wear.weapon_level);
      wardrobe.ride(wear.mount);
      wardrobe.wear("aura", wear.aura);
      wardrobe.wear("soul", wear.soul ? "twins" : "");
      wardrobe.wear("accessory", wear.accessory);
      wardrobe.wear("form", wear.stage > 1 ? `stage_${wear.stage}` : "");
      wardrobe.wear("glow", LUMI.SKIN_LOOKS[wear.skin] && LUMI.SKIN_LOOKS[wear.skin].halo ? wear.skin : "");
    }

    // --- The star egg and the forge ---------------------------------------------------------------------------------
    const RAYS = { common: 0xcbd5e1, rare: 0x38bdf8, epic: 0xa855f7, mythic: 0xfac10a };
    const RANKS = ["common", "rare", "epic", "mythic"];

    /** The egg shakes, cracks and opens in the colour of the best thing inside. ``skip`` opens it at once. */
    function hatch(rarity) {
      if (scene) scene.skip();
      const rank = Math.max(0, RANKS.indexOf(rarity)), color = RAYS[RANKS[rank]], egg = LUMI.createEgg(0xfac10a), holder = new THREE.Group(), rays = new THREE.Group();
      const glow = LUMI.glowTexture(), { world } = mascot;
      const halo = new THREE.Sprite(new THREE.SpriteMaterial({ map: glow, color: LUMI.vivid(color), transparent: true, opacity: 0, blending: THREE.AdditiveBlending, depthWrite: false }));
      const beam = new THREE.ShapeGeometry(LUMI.SHAPES.shapeOf([[-0.02, 0], [-0.3, 3], [0.3, 3], [0.02, 0]]));
      const beams = Array.from({ length: 9 }, (_, i) => {
        const ray = new THREE.Mesh(beam, new THREE.MeshBasicMaterial({ color: LUMI.vivid(i % 3 ? color : 0xffffff), transparent: true, opacity: 0, blending: THREE.AdditiveBlending, depthWrite: false, side: THREE.DoubleSide }));
        ray.rotation.z = i / 9 * Math.PI * 2;
        rays.add(ray);
        return ray;
      });
      halo.scale.setScalar(5);
      holder.add(rays, halo, egg.group);
      holder.position.set(0, -0.55, 1.35);
      stage.scene.add(holder);
      stage.faceFront();
      cosmos.group.visible = false;
      moods.act("waiting");
      const LONG = reduced ? 1.5 : 3.1, OPEN = 0.72;
      let k = 0, cracks = 0, opened = false, over = false, release;
      const promise = new Promise((resolve) => { release = resolve; });
      const stop = stage.onFrame((dt) => {
        k = Math.min(1, k + dt / LONG);
        const calm = LUMI.smooth(0, 0.1, k), away = LUMI.smooth(0, 0.14, k) * (1 - LUMI.smooth(0.93, 1, k));
        world.position.set(0, 0.62 * away, -0.7 * away);
        lookToward(holder.position, 0.2);
        const anger = LUMI.smooth(0.12, OPEN, k), split = LUMI.smooth(OPEN, OPEN + 0.13, k), gone = LUMI.smooth(0.9, 1, k);
        egg.group.scale.setScalar(0.62 * calm * (1 - gone));
        egg.group.rotation.set(0, clock * 0.8, reduced ? 0 : Math.sin(k * 95) * 0.24 * anger * (1 - split));
        egg.group.position.y = Math.abs(Math.sin(k * 30)) * 0.12 * anger * (1 - split);
        egg.top.position.y = split * 1.5 + anger * 0.03 * cracks;
        egg.top.rotation.z = -split * 1.2;
        egg.top.position.x = split * 0.9;
        egg.shell.emissive.copy(LUMI.vivid(color));
        egg.shell.emissiveIntensity = 0.1 + anger * 0.35;
        halo.material.opacity = (0.25 * anger + 0.75 * split) * (1 - gone);
        halo.scale.setScalar(3 + 4 * split);
        rays.quaternion.copy(stage.camera.quaternion);
        rays.rotateZ(clock * 0.5);
        beams.forEach((ray, i) => { ray.material.opacity = (split * 0.62 + (i < cracks * 2 ? 0.3 : 0)) * (1 - gone); ray.scale.set(0.5 + split, 0.35 + split * 0.75, 1); });
        if (cracks < 3 && k > 0.26 + cracks * 0.16) { audio.play("crack", cracks); haptic.tap(); cracks += 1; effects.burst("crumb", holder.position, 7, { size: 0.1, life: 0.8, speed: 1.6, gravity: 3, spread: 0.8, color: [0xfff6df, color] }); }
        if (!opened && k >= OPEN) {
          opened = true;
          audio.play("reveal", rank);
          haptic.success();
          stage.duel.shake = reduced ? 0 : 0.06 + rank * 0.05;
          effects.burst("star", holder.position, 16 + rank * 10, { size: 0.32, life: 1.5, speed: 3, gravity: 1.2, spin: 6, color: [color, 0xffffff, 0xfac10a] });
          moods.end("waiting");
          feel(rank > 1 ? "love" : "joy", 2.6);
        }
        if (k >= 1) finish();
      });
      function finish() {
        if (over) return;
        over = true;
        scene = null;
        stop();
        stage.scene.remove(holder);
        for (const material of [egg.shell, egg.paint, halo.material, ...beams.map((ray) => ray.material)]) material.dispose();
        egg.group.traverse((node) => { if (node.geometry) node.geometry.dispose(); });
        beam.dispose();
        glow.dispose();
        world.position.set(0, 0, 0);
        cosmos.group.visible = true;
        moods.end("waiting");
        release();
      }
      scene = { skip: finish };
      return { promise, skip: () => { if (!opened) k = Math.max(k, OPEN - 0.001); else finish(); } };
    }

    /** Three blows on the weapon, then light when it worked or smoke when it did not. */
    async function forge(good) {
      const at2 = V();
      stage.faceFront();
      for (let blow = 0; blow < (reduced ? 1 : 3); blow++) {
        if (wardrobe.weapon) wardrobe.weapon.group.getWorldPosition(at2); else at2.copy(badgeAt);
        lookToward(at2, 0.6);
        audio.play("hammer");
        haptic.soft();
        effects.burst("spark", at2, 14, { size: 0.24, life: 0.7, speed: 2.8, gravity: 3, color: [0xffd166, 0xff7a3c, 0xffffff] });
        await wait(0.3);
      }
      audio.play(good ? "tempered" : "fizzle");
      haptic[good ? "success" : "error"]();
      effects.burst(good ? "star" : "bubble", at2, good ? 24 : 9, { size: 0.3, life: 1.4, speed: good ? 2.4 : 0.6, rise: good ? 0.4 : 0.9, spin: 5, color: good ? [0xfac10a, 0xffffff, 0x8b8cf8] : [0x94a3b8, 0xcbd5e1] });
      feel(good ? "proud" : "hungry", 2);
    }

    dress();
    stage.start();

    return {
      kind: "3d", stage, effects, gone, hatch, forge,
      /** The arena is built for the first fight and kept for the next one. */
      get fight() {
        if (!arena) {
          arena = LUMI.createArena(stage, { effects, audio, haptic, wardrobe });
          const { end } = arena;
          arena.end = () => end().then(() => { if (!disposed) { if (state) moods.setMood(state.mood); feel("", 0); dress(); } });
        }
        arena.setReducedMotion(reduced);
        return arena;
      },
      /** What LUMI carries and rides, from the adventure. */
      setGear(next) { gear = { weapon: next.weapon || "", weapon_level: next.weapon_level || 0, mount: next.mount || "", soul: Boolean(next.soul) }; dress(); },
      setState(next) {
        const fellAsleep = next.sleeping && state && !state.sleeping, woke = !next.sleeping && state && state.sleeping;
        const evolved = state && next.stage > state.stage;
        state = { skin: next.skin, aura: next.aura, accessory: next.accessory, sleeping: next.sleeping, stage: next.stage, mood: next.mood };
        night = next.sleeping;
        if (!arena || !arena.open) moods.setMood(next.mood);
        dress();
        if (evolved) {
          audio.play("level");
          mascot.nudge(1);
          effects.burst("star", headAt, 26, { size: 0.34, life: 1.8, speed: 2.4, gravity: 0.8, spin: 6, color: [0xfac10a, 0xffffff, 0x8b8cf8, 0xfb7185] });
          feel("proud", 3);
        }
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
      feed, bathe, groom, arrive, orders, levelUp,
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
        if (scene) scene.skip();
        if (arena) arena.dispose();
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
