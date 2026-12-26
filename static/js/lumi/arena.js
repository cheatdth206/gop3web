/* The arena: two LUMI face each other and hit, cast and burn. ``battle.js`` says what happens and when; this file only
   shows it. Everything that flies is thrown away when it is done. ``arena-lite.js`` offers the same functions as pictures. */
(function (root) {
  "use strict";

  const LUMI = (root.LUMI = root.LUMI || {});
  const TAU = Math.PI * 2;
  const V = (x = 0, y = 0, z = 0) => new THREE.Vector3(x, y, z);
  const range = (n) => Array.from({ length: n }, (_, i) => i);
  const part = (from, to, k) => LUMI.clamp((k - from) / (to - from), 0, 1);
  const soft = (from, to, k) => { const x = part(from, to, k); return x * x * (3 - 2 * x); };

  // Where the two stand. The player is near and low, the enemy far and high, so neither hides the other.
  const PLACES = [{ at: [-1.36, 0, 1.5], turn: 0.5 }, { at: [1.24, 0, -1.7], turn: -0.42 }];
  const FLOOR = -1.86;
  /** How long before the damage a move has to begin, in ms at normal speed. */
  const LEAD = { blade: 300, cannon: 280, reaper: 340, staff: 520, bow: 430, aegis: 310,
    comet: 620, milk: 160, barrier: 160, shock: 340, fury: 160, freeze: 420, drain: 380, breaker: 380 };

  const FRESNEL = {
    vertexShader: `varying vec3 vN; varying vec3 vV; varying vec3 vP;
      void main() { vP = position; vN = normalize(normalMatrix * normal); vec4 mv = modelViewMatrix * vec4(position, 1.); vV = normalize(-mv.xyz); gl_Position = projectionMatrix * mv; }`,
    fragmentShader: `uniform vec3 uColor; uniform float uAlpha; uniform float uTime; varying vec3 vN; varying vec3 vV; varying vec3 vP;
      void main() {
        float rim = pow(1. - abs(dot(vN, vV)), 2.);
        vec2 q = vec2(atan(vP.z, vP.x) * 3.2, vP.y * 2.4); q.x += mod(floor(q.y), 2.) * .5;
        vec2 cell = abs(fract(q) - .5); float web = smoothstep(.4, .49, max(cell.x, cell.y));
        float wave = .5 + .5 * sin(vP.y * 5. - uTime * 5.);
        gl_FragColor = vec4(uColor * (.8 + rim * .7) + rim * .25, (rim * .85 + web * (.18 + wave * .22) + .07) * uAlpha);
      }`,
  };
  const SWIRL = {
    vertexShader: "varying vec2 vP; void main() { vP = position.xy; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.); }",
    fragmentShader: `uniform vec3 uColor; uniform float uAlpha; uniform float uTime; varying vec2 vP;
      void main() {
        float r = length(vP), a = atan(vP.y, vP.x);
        float arms = .5 + .5 * sin(a * 3. + log(r) * 8. + uTime * 9.), fine = .5 + .5 * sin(a * 11. + log(r) * 21. + uTime * 14.);
        float body = smoothstep(1., .55, r) * smoothstep(.3, .42, r);
        gl_FragColor = vec4(mix(uColor, vec3(1.), arms * arms * .55), body * (.25 + arms * .6 + fine * .25) * uAlpha);
      }`,
  };
  const BEAM = {
    vertexShader: "varying vec2 vUv; varying vec3 vN; varying vec3 vV; void main() { vUv = uv; vN = normalize(normalMatrix * normal); vec4 mv = modelViewMatrix * vec4(position, 1.); vV = normalize(-mv.xyz); gl_Position = projectionMatrix * mv; }",
    fragmentShader: `uniform vec3 uColor; uniform float uAlpha; uniform float uTime; varying vec2 vUv; varying vec3 vN; varying vec3 vV;
      void main() {
        float core = pow(abs(dot(vN, vV)), 1.6), run = .75 + .25 * sin(vUv.y * 46. - uTime * 34.);
        gl_FragColor = vec4(mix(uColor, vec3(1.), core * .8), core * run * uAlpha);
      }`,
  };
  const FLOOR_SHADER = {
    vertexShader: "varying vec2 vP; void main() { vP = position.xy; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.); }",
    fragmentShader: `uniform vec3 uColor; uniform vec3 uOther; uniform float uAlpha; uniform float uTime; varying vec2 vP;
      float line(float x, float w) { return smoothstep(w, 0., abs(x)); }
      void main() {
        float r = length(vP), a = atan(vP.y, vP.x);
        float rings = line(r - 1.55, .035) + line(r - 3.1, .03) + line(r - 4.55, .05);
        float turn = a + uTime * .12, spokes = line(fract(turn / 6.2832 * 24.) - .5, .05) * step(3.1, r) * step(r, 4.55);
        vec2 s = vec2(1., 1.7320508), g = vP * 1.35;
        vec2 one = mod(g, s) - s * .5, two = mod(g + s * .5, s) - s * .5, near = abs(dot(one, one) < dot(two, two) ? one : two);
        float web = smoothstep(.43, .5, max(near.x, dot(near, s * .5))) * .42;
        float star = line(cos(a * 2.5 + uTime * .1) * r - .32 * r - .55, .05) * step(r, 1.55);
        float pulse = line(fract(r * .22 - uTime * .22) - .5, .06) * .35;
        float shape = rings + spokes * .8 + web + star + pulse;
        vec3 color = mix(uColor, uOther, smoothstep(-2.6, 2.6, vP.x + sin(uTime * .4)));
        gl_FragColor = vec4(color, (shape * .75 + .2) * smoothstep(5.2, 2.4, r) * uAlpha);
      }`,
  };

  function createArena(stage, { effects, audio, haptic, wardrobe }) {
    const { scene, camera, duel } = stage;
    const live = [], group = new THREE.Group(), shared = {}, glow = LUMI.glowTexture();
    let fighters = [], floor = null, dark = null, clock = 0, rate = 1, reduced = false, closing = 0, done = null;
    const UP = V(0, 1, 0), way = V(), far = V(), spin = new THREE.Quaternion(), roll = new THREE.Quaternion();

    // --- Pieces of light ----------------------------------------------------------------------------------------------
    const once = (name, make) => (shared[name] = shared[name] || make());
    const basic = (hex, opacity = 1, more) => new THREE.MeshBasicMaterial({ color: LUMI.vivid(hex), transparent: true, opacity, side: THREE.DoubleSide, depthWrite: false,
      blending: THREE.AdditiveBlending, toneMapped: false, ...more });
    const shader = (source, hex, more) => new THREE.ShaderMaterial({ ...source, uniforms: { uColor: { value: LUMI.vivid(hex) }, uAlpha: { value: 1 }, uTime: { value: 0 }, ...more },
      transparent: true, side: THREE.DoubleSide, depthWrite: false, blending: THREE.AdditiveBlending });
    const mesh = (geometry, material) => { const node = new THREE.Mesh(geometry, material); node.frustumCulled = false; node.renderOrder = 4; return node; };

    /** Show ``node`` for some seconds of fight time. ``step(0..1, node)`` every frame, ``after`` at the end. */
    function show(node, seconds, step, after) {
      if (node) group.add(node);
      const entry = { node, t: 0, seconds, step, after };
      live.push(entry);
      if (step) step(0, node);
      return entry;
    }
    const later = (seconds, run) => show(null, seconds, null, run);
    function clear(entry) {
      if (!entry.node) return;
      group.remove(entry.node);
      entry.node.traverse((node) => {
        for (const material of [].concat(node.material || [])) material.dispose();
        if (node.geometry && !Object.values(shared).includes(node.geometry)) node.geometry.dispose();
        if (node.isInstancedMesh) node.dispose();
      });
    }

    function flash(at, hex, size, seconds = 0.3) {
      const sprite = new THREE.Sprite(new THREE.SpriteMaterial({ map: glow, color: LUMI.vivid(hex), transparent: true, blending: THREE.AdditiveBlending, depthWrite: false, depthTest: false }));
      sprite.position.copy(at);
      sprite.renderOrder = 5;
      show(sprite, seconds, (k) => { sprite.scale.setScalar(size * (0.55 + 0.6 * Math.sqrt(k))); sprite.material.opacity = 1 - k * k; });
    }

    function ring(at, hex, size, seconds = 0.45, flat) {
      const node = mesh(once("ring", () => new THREE.RingGeometry(0.84, 1, 56)), basic(hex, 0.9));
      node.position.copy(at);
      if (flat) node.rotation.x = -Math.PI / 2;
      show(node, seconds, (k) => { if (!flat) node.quaternion.copy(camera.quaternion); node.scale.setScalar(0.15 + size * (1 - Math.pow(1 - k, 3))); node.material.opacity = 0.9 * (1 - k); });
    }

    /** A crescent of light that is drawn from one end to the other. */
    function slash(at, hex, angle, size, seconds = 0.3) {
      const crescent = (deep) => { const s = new THREE.Shape(); s.moveTo(-1, 0); s.quadraticCurveTo(0, 0.62, 1, 0); s.quadraticCurveTo(0, 0.62 - deep, -1, 0); return new THREE.ShapeGeometry(s, 18); };
      const node = new THREE.Group(), edge = mesh(once("crescent", () => crescent(0.34)), basic(hex, 0.95)), core = mesh(once("crescentCore", () => crescent(0.15)), basic(0xffffff, 1));
      core.position.set(0, -0.03, 0.01);
      node.add(edge, core);
      node.position.copy(at);
      show(node, seconds, (k) => {
        node.quaternion.copy(camera.quaternion).multiply(roll.setFromAxisAngle(far.set(0, 0, 1), angle));
        node.scale.set(size * soft(0, 0.35, k), size * (1 - 0.5 * k), 1);
        edge.material.opacity = 0.95 * (1 - part(0.45, 1, k));
        core.material.opacity = 1 - part(0.35, 0.85, k);
      });
    }

    function beam(from, to, hex, width, seconds = 0.3, start = 0.12) {
      const node = new THREE.Group(), tube = once("tube", () => new THREE.CylinderGeometry(1, 1, 1, 20, 1, true));
      const outer = mesh(tube, shader(BEAM, hex)), inner = mesh(tube, basic(0xffffff, 0.95));
      way.copy(to).sub(from);
      const long = way.length();
      node.position.copy(from).addScaledVector(way, 0.5);
      node.quaternion.setFromUnitVectors(UP, way.normalize());
      node.add(outer, inner);
      show(node, seconds, (k) => {
        const w = width * soft(0, start, k) * (1 - soft(0.6, 1, k)) * (0.9 + 0.1 * Math.sin(k * 60));
        outer.scale.set(w, long, w);
        inner.scale.set(w * 0.34, long * 1.001, w * 0.34);
        outer.material.uniforms.uTime.value = clock;
      });
    }

    /** Something that flies along a bow and bursts. */
    function fly(node, from, to, seconds, { lift = 0.5, side = 0, face = true, trail, end } = {}) {
      const a = from.clone(), b = to.clone(), middle = a.clone().lerp(b, 0.5).add(V(side, lift, 0)), last = V();
      const point = (k, out) => out.set(0, 0, 0).addScaledVector(a, (1 - k) * (1 - k)).addScaledVector(middle, 2 * k * (1 - k)).addScaledVector(b, k * k);
      let shed = 0;
      show(node, seconds, (k, thing) => {
        point(k, thing.position);
        if (face) { point(Math.min(1, k + 0.02), last).sub(thing.position); if (last.lengthSq() > 1e-8) thing.quaternion.setFromUnitVectors(UP, last.normalize()); }
        if (trail && (shed += 1) % 2) effects.burst(trail[0], thing.position, 1, { size: 0.2, life: 0.35, speed: 0.2, drag: 3, color: trail[1] });
      }, () => end && end(b));
    }

    const orbOf = (hex, size) => {
      const node = new THREE.Group(), halo = new THREE.Sprite(new THREE.SpriteMaterial({ map: glow, color: LUMI.vivid(hex), transparent: true, blending: THREE.AdditiveBlending, depthWrite: false }));
      halo.scale.setScalar(size * 5);
      node.add(mesh(once("ball", () => new THREE.SphereGeometry(1, 16, 12)), basic(0xffffff, 1, { blending: THREE.NormalBlending })), halo);
      node.children[0].scale.setScalar(size);
      return node;
    };
    const arrowOf = (hex, size = 1) => {
      const node = new THREE.Group(), head = mesh(once("tipOf", () => new THREE.ConeGeometry(0.075, 0.26, 6)), basic(0xffffff, 1, { blending: THREE.NormalBlending }));
      const tail = mesh(once("tail", () => { const g = new THREE.ConeGeometry(0.07, 1, 8, 1, true); g.rotateX(Math.PI); g.translate(0, -0.6, 0); return g; }), basic(hex, 0.85));
      node.add(head, tail);
      node.scale.setScalar(size);
      return node;
    };

    /** A bubble of force around a fighter. */
    function dome(side, hex, seconds, size = 1.62) {
      const who = fighters[side], node = mesh(once("dome", () => new THREE.SphereGeometry(1, 36, 24)), shader(FRESNEL, hex));
      show(node, seconds, (k) => {
        node.position.copy(who.center);
        node.scale.setScalar(size * who.size * (soft(0, 0.12, k) + 0.08 * Math.sin(part(0, 0.2, k) * Math.PI)));
        node.material.uniforms.uTime.value = clock;
        node.material.uniforms.uAlpha.value = 1 - soft(0.88, 1, k);
      });
    }

    const hues = (who) => who.colors;
    function impact(side, hex, strong) {
      const who = fighters[side];
      flash(who.center, hex, strong ? 3.6 : 2.3, strong ? 0.34 : 0.24);
      if (strong) ring(who.center, hex, 1.7, 0.4);
      effects.burst("spark", who.center, strong ? 12 : 6, { size: strong ? 0.34 : 0.24, life: 0.6, speed: strong ? 3.2 : 2.3, spread: 0.7, color: [hex, 0xffffff] });
      who.mascot.nudge(strong ? 0.6 : 0.35);
      who.kick.addScaledVector(way.copy(who.home).sub(fighters[1 - side].home).normalize(), strong ? 0.4 : 0.22);
      who.hurt = 1;
      shake(strong ? 0.13 : 0.05);
    }
    function shake(amount) { if (!reduced) duel.shake = Math.min(0.4, duel.shake + amount); }
    function gloom(amount, seconds, hex = 0x05030f) {
      if (!dark) return;
      dark.material.color.setHex(hex);
      show(null, seconds, (k) => { dark.material.opacity = amount * soft(0, 0.12, k) * (1 - soft(0.82, 1, k)); });
    }

    // --- The two fighters ----------------------------------------------------------------------------------------------
    function dress(who, card) {
      who.wardrobe.dress(card.skin);
      who.wardrobe.arm(card.weapon, card.weapon_level || 0);
      who.wardrobe.ride(card.mount || "");
    }

    function rival(card) {
      const mascot = LUMI.createMascot(stage.envMap), moods = LUMI.createMoods(), tasks = [], loose = new THREE.Group();
      mascot.world.add(loose);
      const wear = LUMI.createWardrobe({ mascot, cosmos: { group: loose, uniforms: stage.cosmos.uniforms }, onFrame: (task) => tasks.push(task) });
      mascot.setSkin(card.skin);
      wear.wear("form", card.stage > 1 ? `stage_${card.stage}` : "");
      const look = { x: -0.5, y: -0.25, leanX: 0, leanY: 0 };
      scene.add(mascot.world);
      if (!LUMI.QUALITY_LEVELS[stage.quality.level].varnish) mascot.body.material.clearcoat = 0;
      return { mascot, moods, wardrobe: wear, own: false, update(dt) {
        const pose = moods.update(dt);
        mascot.update(dt, pose, look);
        for (const task of tasks) task(dt, pose);
      }, dispose() {
        wear.dress(""); wear.arm(""); wear.ride("");
        scene.remove(mascot.world);
        mascot.world.traverse((node) => {
          if (node.geometry) node.geometry.dispose();
          for (const material of [].concat(node.material || [])) { for (const value of Object.values(material)) if (value && value.isTexture && value !== stage.envMap) value.dispose(); material.dispose(); }
        });
      } };
    }

    function begin(cards, theme) {
      done = null;
      closing = 0;
      const own = { mascot: stage.mascot, moods: stage.moods, wardrobe, own: true, update() {}, dispose() {} };
      fighters = [own, rival(cards[1])].map((who, side) => {
        dress(who, cards[side]);
        who.moods.setMood("energetic");
        who.moods.setEmotion("battle");
        const home = V(...PLACES[side].at), size = who.wardrobe.size * (cards[side].boss ? 1.14 : 0.94) * (side ? 1.06 : 0.94);
        const light = LUMI.hexOf(LUMI.REGISTRY.elements[cards[side].element].color);
        const base = mesh(once("base", () => new THREE.RingGeometry(0.96, 1.14, 56)), basic(light, 0.85)), blot = mesh(once("blot", () => new THREE.PlaneGeometry(3, 3)), new THREE.MeshBasicMaterial({ map: glow, color: 0x02010a, transparent: true, opacity: 0.6, depthWrite: false }));
        const aura = new THREE.Sprite(new THREE.SpriteMaterial({ map: glow, color: LUMI.vivid(light), transparent: true, opacity: 0.5, blending: THREE.AdditiveBlending, depthWrite: false }));
        base.rotation.x = blot.rotation.x = -Math.PI / 2;
        base.position.set(home.x, FLOOR + 0.03, home.z);
        blot.position.set(home.x, FLOOR + 0.02, home.z);
        base.renderOrder = blot.renderOrder = 1;
        aura.scale.setScalar(4.6 * size);
        aura.renderOrder = -1;
        group.add(base, blot, aura);
        return { ...who, update: who.update, side, card: cards[side], home, size, light, base, blot, aura, turn: PLACES[side].turn, center: home.clone(), kick: V(), pull: V(), grow: side ? 0 : 1, hurt: 0, charge: 0, down: 0, cheer: 0, twist: 0, whirl: 0,
          colors: who.wardrobe.weapon ? { main: who.wardrobe.weapon.colors[0], glow: who.wardrobe.weapon.colors[2], light: who.wardrobe.weapon.light } : { main: light, glow: 0xffffff, light } };
      });
      floor = mesh(new THREE.CircleGeometry(5.2, 72), shader(FLOOR_SHADER, theme[0], { uOther: { value: LUMI.vivid(theme[1]) } }));
      floor.rotation.x = -Math.PI / 2;
      floor.position.set(0, FLOOR, -0.05);
      floor.renderOrder = 0;
      floor.material.uniforms.uAlpha.value = 0;
      dark = mesh(new THREE.PlaneGeometry(60, 60), new THREE.MeshBasicMaterial({ color: 0x05030f, transparent: true, opacity: 0, depthWrite: false }));
      dark.renderOrder = -2;
      group.add(floor, dark);
      scene.add(group);
      stage.cosmos.group.visible = stage.cosmos.ground.visible = false;
      stage.faceFront();
      duel.to = 1;
      // One speck of every kind of light stays in the scene, so no blow has to wait for its shader.
      const speck = once("speck", () => new THREE.PlaneGeometry(0.001, 0.001));
      for (const material of [basic(0xffffff), shader(FRESNEL, 0xffffff), shader(SWIRL, 0xffffff), shader(BEAM, 0xffffff), basic(0xffffff, 1, { blending: THREE.NormalBlending })]) {
        const node = mesh(speck, material);
        node.position.set(0, FLOOR, 0);
        group.add(node);
      }
    }

    // --- Moves -----------------------------------------------------------------------------------------------------------
    const seconds = (ms) => ms / 1000;
    const inside = (who, point) => who.mascot.world.worldToLocal(point.clone());
    const aimed = (side) => fighters[side].center.clone().add(V(0, 0.05, 0.35));

    /** The weapon starts moving ``LEAD`` ms before the damage. */
    const ATTACK = {
      blade(me, foe, at) {
        later(0.2, () => { audio.play("slash"); slash(at, me.colors.light, 0.75, 1.75, 0.3); });
        later(0.3, () => { audio.play("slash", true); slash(at, me.colors.light, -0.75, 1.9, 0.34); });
      },
      cannon(me, foe, at) {
        range(2).forEach((i) => later(0.2 + i * 0.09, () => {
          const from = me.wardrobe.weapon.muzzle(V(), i);
          audio.play("laser");
          flash(from, me.colors.light, 1.1, 0.2);
          beam(from, at.clone().add(V((i - 0.5) * 0.3, (i - 0.5) * 0.24, 0)), me.colors.light, 0.13, 0.3);
        }));
      },
      reaper(me, foe, at) {
        later(0.17, () => audio.play("sweep"));
        later(0.25, () => { slash(at, me.colors.light, -0.2, 2.3, 0.36); ring(at, me.colors.light, 1.9, 0.4); slash(at, 0xffffff, Math.PI - 0.2, 1.7, 0.3); });
      },
      staff(me, foe, at) {
        range(3).forEach((i) => later(0.1 + i * 0.05, () => {
          const from = me.wardrobe.weapon.muzzle(V());
          if (!i) audio.play("orb");
          fly(orbOf(me.colors.light, 0.12), from, at.clone().add(V((i - 1) * 0.45, (i % 2) * 0.3, 0.1)), 0.36, { lift: 0.8 + i * 0.25, side: (i - 1) * 0.9, face: false, trail: ["spark", [me.colors.light, 0xffffff]],
            end: (p) => { ring(p, me.colors.light, 0.85, 0.32); effects.burst("spark", p, 6, { size: 0.2, life: 0.5, speed: 1.6, color: [me.colors.light, 0xbae6fd] }); } });
        }));
      },
      bow(me, foe, at) {
        later(0.24, () => {
          audio.play("arrow");
          const from = me.wardrobe.weapon.muzzle(V());
          flash(from, me.colors.light, 0.9, 0.18);
          range(3).forEach((i) => fly(arrowOf(me.colors.light, 1.1), from, at.clone().add(V((i - 1) * 0.4, (i - 1) * 0.32, 0)), 0.2, { lift: 0.25 * i, side: (i - 1) * 0.55 }));
        });
      },
      aegis(me, foe, at) {
        later(0.29, () => { audio.play("bash"); ring(at, me.colors.light, 2, 0.42); ring(at, 0xffffff, 1.2, 0.28); shake(0.08); });
        later(0.42, () => dome(me.side, me.colors.light, 0.7, 1.5));
      },
    };

    const groundOf = (who) => V(who.home.x, FLOOR + 0.06, who.home.z);
    const SKILL = {
      comet(me, foe, at) {
        audio.play("magic");
        fly(orbOf(0xfde047, 0.24), V(at.x + 3.2, at.y + 5.2, at.z - 1.5), at, 0.6, { lift: 0, trail: ["star", [0xfac10a, 0xfb923c, 0xffffff]], end: (p) => {
          audio.play("blast"); ring(groundOf(foe), 0xfac10a, 2.4, 0.6, true); flash(p, 0xfde047, 5, 0.45); effects.burst("star", p, 18, { size: 0.32, life: 0.9, speed: 3.2, spin: 6, gravity: 1.5, color: [0xfac10a, 0xffffff, 0xfb923c] }); shake(0.2); } });
      },
      milk(me) {
        later(0.12, () => { audio.play("heal"); ring(groundOf(me), 0x6ee7b7, 1.7, 0.7, true); flash(me.center, 0x6ee7b7, 3.6, 0.5); effects.burst("heart", me.center, 12, { size: 0.3, life: 1.3, speed: 0.8, rise: 1.4, spread: 1.6, flat: true, color: [0x6ee7b7, 0xffffff, 0xfbcfe8] }); });
      },
      barrier(me) { later(0.12, () => { audio.play("magic"); dome(me.side, 0x60a5fa, 2.2); ring(groundOf(me), 0x60a5fa, 1.8, 0.6, true); }); },
      shock(me, foe) {
        audio.play("ring");
        const wave = groundOf(me), goal = groundOf(foe);
        range(4).forEach((i) => later(0.06 + i * 0.08, () => ring(wave.clone().lerp(goal, i / 3), 0xfacc15, 1 + i * 0.35, 0.45, true)));
        later(0.32, () => { audio.play("bash"); effects.burst("bolt", foe.center, 12, { size: 0.42, life: 0.7, speed: 2.4, spread: 1.4, spin: 3, color: [0xfde047, 0xffffff] }); foe.twist = 1; });
      },
      fury(me) {
        later(0.12, () => { audio.play("fire"); ring(groundOf(me), 0xf97316, 1.9, 0.6, true); range(3).forEach((i) => later(i * 0.14, () => effects.burst("flame", me.center, 12, { size: 0.5, life: 0.9, rise: 2, spread: 2, flat: true, color: [0xef4444, 0xf97316, 0xfde047] }))); me.moods.act("rising", 0.8); });
      },
      freeze(me, foe) {
        audio.play("magic");
        later(0.3, () => {
          audio.play("crack", 2);
          const spikes = new THREE.Group(), ice = new THREE.MeshPhysicalMaterial({ color: LUMI.vivid(0xbae6fd), emissive: LUMI.vivid(0x38bdf8), emissiveIntensity: 0.4, roughness: 0.05, transparent: true, opacity: 0.86, flatShading: true });
          range(9).forEach((i) => { const a = i / 9 * TAU, node = new THREE.Mesh(once("ice", () => { const g = new THREE.ConeGeometry(0.24, 1.5, 5); g.translate(0, 0.75, 0); return g; }), ice); node.position.set(Math.cos(a) * 1.2, 0, Math.sin(a) * 1.2); node.rotation.set(Math.sin(a) * 0.45, a, -Math.cos(a) * 0.45); node.scale.setScalar(0.7 + (i % 3) * 0.24); spikes.add(node); });
          spikes.position.copy(groundOf(foe));
          show(spikes, 1.5, (k) => { spikes.scale.set(1, soft(0, 0.1, k) * (1 - soft(0.75, 1, k)) + 0.001, 1); });
          ring(groundOf(foe), 0x7dd3fc, 2, 0.6, true);
          effects.burst("spark", foe.center, 14, { size: 0.24, life: 1.2, speed: 1.5, spread: 1.6, color: [0xe0f2fe, 0x7dd3fc] });
        });
      },
      drain(me, foe) {
        audio.play("orb");
        later(0.16, () => { slash(foe.center, 0xe11d48, 0.4, 1.8, 0.4); effects.stream("heart", foe.center.clone(), me.center, 14, { gap: 0.045, life: 0.7, size: 0.26, color: [0xe11d48, 0xfb7185] }); });
        later(0.8, () => audio.play("heal"));
      },
      breaker(me, foe, at) {
        later(0.22, () => { audio.play("slash", true); slash(at, 0xf8fafc, Math.PI / 2, 2.6, 0.36); });
        later(0.36, () => { audio.play("bash"); ring(groundOf(foe), 0xf97316, 2.1, 0.5, true); effects.burst("crumb", at, 16, { size: 0.2, life: 1, speed: 2.8, gravity: 5, color: [0x94a3b8, 0xe2e8f0, 0xf97316] }); shake(0.12); });
      },
    };

    // --- Six ultimates. ``k`` marks inside them are shares of their length -------------------------------------------------
    const ULTIMATE = {
      /** Twenty-four swords rise behind the caster as a wheel and fall one after another. */
      blade(me, foe, long) {
        const COUNT = 24, hex = me.colors.light, geometry = new THREE.BufferGeometry(), node = new THREE.Group();
        const outline = [[0, 1.0], [0.11, 0.55], [0.09, -0.32], [0.26, -0.36], [0.26, -0.45], [0.07, -0.46], [0.05, -0.8], [-0.05, -0.8], [-0.07, -0.46], [-0.26, -0.45], [-0.26, -0.36], [-0.09, -0.32], [-0.11, 0.55]];
        geometry.copy(LUMI.SHAPES.solid(LUMI.SHAPES.shapeOf(outline), 0.05, 0.012));
        const swords = new THREE.InstancedMesh(geometry, basic(hex, 0.95), COUNT), cores = new THREE.InstancedMesh(once("needle", () => { const g = new THREE.ConeGeometry(0.045, 1.5, 4); g.translate(0, 0.12, 0.05); return g; }), basic(0xffffff, 1), COUNT);
        swords.frustumCulled = cores.frustumCulled = false;
        swords.renderOrder = cores.renderOrder = 4;
        node.add(swords, cores);
        const matrix = new THREE.Matrix4(), size = V(), at = V(), from = V(), hit = new Set(), heart = foe.center;
        audio.play("magic");
        gloom(0.55, long);
        show(node, long, (k) => {
          for (let i = 0; i < COUNT; i++) {
            const go = 0.3 + i / COUNT * 0.52, open = soft(i / COUNT * 0.2, i / COUNT * 0.2 + 0.1, k), a = i / COUNT * TAU + k * 2.2, radius = 2.15 * open;
            from.set(me.center.x + Math.cos(a) * radius, me.center.y + 0.7 + Math.sin(a) * radius, me.center.z - 0.9);
            const flight = part(go, go + 0.085, k), goal = far.set(heart.x + Math.sin(i * 7.3) * 0.55, heart.y + Math.cos(i * 4.1) * 0.55, heart.z + 0.3);
            at.copy(from).lerp(goal, flight * flight);
            way.copy(goal).sub(from).normalize();
            spin.setFromAxisAngle(far.set(0, 0, 1), a - Math.PI / 2);
            roll.setFromUnitVectors(UP, way);
            spin.slerp(roll, soft(go - 0.09, go, k));
            const grown = flight >= 1 ? 0 : 0.78 * open;
            matrix.compose(at, spin, size.setScalar(grown));
            swords.setMatrixAt(i, matrix);
            cores.setMatrixAt(i, matrix);
            if (flight >= 1 && !hit.has(i)) { hit.add(i); if (i % 2 === 0) audio.play("slash"); slash(at.clone(), hex, i * 2.4, 0.85, 0.22); foe.hurt = 1; foe.mascot.nudge(0.22); shake(0.03); if (i % 3 === 0) haptic.tap(); }
          }
          swords.instanceMatrix.needsUpdate = cores.instanceMatrix.needsUpdate = true;
        });
        later(long * 0.93, () => { slash(foe.center, hex, 0.75, 3, 0.5); slash(foe.center, hex, -0.75, 3, 0.5); impact(foe.side, hex, true); audio.play("blast"); shake(0.25); });
      },
      /** A DTHub satellite unfolds in orbit, locks on and burns a column through the arena. */
      cannon(me, foe, long) {
        const hex = me.colors.light, sat = new THREE.Group(), steel = new THREE.MeshStandardMaterial({ color: 0xe2e8f0, roughness: 0.3, metalness: 0.4, emissive: 0x334155 }), panel = new THREE.MeshStandardMaterial({ color: 0x4f46e5, emissive: 0x312e81, roughness: 0.3 });
        const add = (geometry, material, x, y, z = 0) => { const node = new THREE.Mesh(geometry, material); node.position.set(x, y, z); sat.add(node); return node; };
        add(new THREE.BoxGeometry(0.62, 0.5, 0.5), steel, 0, 0);
        add(new THREE.CylinderGeometry(0.14, 0.3, 0.34, 20), new THREE.MeshStandardMaterial({ color: 0xfac10a, emissive: 0xb45309 }), 0, -0.4);
        const wings = [-1, 1].map((side) => add(new THREE.BoxGeometry(1.15, 0.44, 0.05), panel, side * 0.95, 0));
        const lamp = add(new THREE.SphereGeometry(0.13, 16, 12), basic(hex), 0, -0.6), top = V(foe.home.x, 3.05, foe.home.z), low = groundOf(foe);
        const mark = new THREE.Group();
        [0.9, 1.25].forEach((r, i) => { const node = mesh(new THREE.RingGeometry(r, r + 0.06, 4 + i * 44), basic(i ? hex : 0xef4444, 0.95)); mark.add(node); });
        mark.rotation.x = -Math.PI / 2;
        mark.position.copy(low);
        audio.play("scan");
        gloom(0.6, long);
        show(sat, long, (k) => {
          sat.position.copy(top).add(V(0, 3.4 * (1 - soft(0, 0.22, k)) + 4 * soft(0.88, 1, k), 0));
          wings.forEach((wing) => { wing.scale.x = 0.2 + 0.8 * soft(0.12, 0.3, k); });
          lamp.scale.setScalar(1 + 2.4 * soft(0.25, 0.44, k) * (1 - soft(0.85, 0.92, k)));
          sat.rotation.y = 0.35 + Math.sin(k * 5) * 0.15;
        });
        show(mark, long * 0.9, (k) => { mark.scale.setScalar(2.4 - 1.4 * soft(0.05, 0.45, k)); mark.rotation.z = k * 5; mark.children.forEach((node) => { node.material.opacity = (k < 0.48 ? 0.5 + 0.5 * Math.sin(k * 80) : 1 - soft(0.7, 1, k)); }); });
        range(5).forEach((i) => later(long * (0.14 + i * 0.055), () => { audio.play("tick"); haptic.tap(); }));
        later(long * 0.44, () => {
          audio.play("ultimate"); audio.play("blast");
          beam(top.clone().add(V(0, -0.6, 0)), low, hex, 1.05, long * 0.46, 0.08);
          range(3).forEach((i) => later(long * 0.13 * i, () => { ring(low, hex, 2.6 + i * 0.5, 0.6, true); impact(foe.side, hex, true); effects.burst("spark", foe.center, 14, { size: 0.36, life: 0.8, speed: 3.6, rise: 1.4, color: [hex, 0xffffff] }); shake(0.16); haptic.soft(); }));
        });
      },
      /** Time stops, one line crosses the whole screen, and space falls apart along it. */
      reaper(me, foe, long) {
        const hex = me.colors.light, at = foe.center.clone();
        audio.play("ring");
        gloom(0.86, long * 0.95, 0x02010a);
        me.wardrobe.weapon.strike(inside(me, at), 0.6 / long);
        const line = new THREE.Group(), wide = mesh(new THREE.PlaneGeometry(1, 0.2), basic(hex, 0.9)), thin = mesh(new THREE.PlaneGeometry(1, 0.055), basic(0xffffff, 1));
        line.add(wide, thin);
        line.position.copy(at);
        later(long * 0.34, () => { audio.play("slash", true); haptic.success(); });
        show(line, long, (k) => {
          line.quaternion.copy(camera.quaternion).multiply(roll.setFromAxisAngle(far.set(0, 0, 1), 0.62));
          const reach = soft(0.33, 0.39, k), gone = soft(0.72, 0.86, k);
          line.scale.set(Math.max(0.001, 17 * reach), 1 + 5 * soft(0.62, 0.7, k) * (1 - gone), 1);
          wide.material.opacity = 0.9 * (1 - gone);
          thin.material.opacity = 1 - gone;
          foe.pull.set(Math.sin(k * 190) * 0.05 * soft(0.4, 0.62, k) * (1 - gone), 0, 0);
        });
        later(long * 0.64, () => {
          audio.play("blast"); shake(0.36);
          slash(at, hex, 0.62, 3.6, 0.5); slash(at, 0xffffff, 0.62 + Math.PI, 3.2, 0.45);
          impact(foe.side, hex, true);
          range(12).forEach((i) => {  // pieces of a broken hypercube
            const shard = mesh(once("shard", () => new THREE.TetrahedronGeometry(0.16, 0)), basic(i % 2 ? hex : 0xffffff, 0.95, { wireframe: i % 3 === 0 })), a = i / 12 * TAU, from = at.clone();
            show(shard, 0.7, (k) => { shard.position.copy(from).add(V(Math.cos(a) * k * 2.6, Math.sin(a) * k * 2.2 - k * k, k)); shard.rotation.set(k * 7 + i, k * 5, 0); shard.material.opacity = 1 - k; });
          });
          effects.stream("heart", at, me.center, 12, { gap: 0.03, life: 0.7, size: 0.26, color: [0xe11d48, 0xfda4af] });
        });
      },
      /** A black hole opens behind the enemy, drags it in and collapses. */
      staff(me, foe, long) {
        const hex = me.colors.light, hole = new THREE.Group(), at = foe.center.clone().add(V(0, 0.75, -0.5));
        const ball = mesh(new THREE.SphereGeometry(0.62, 32, 22), new THREE.MeshBasicMaterial({ color: 0x030008 })), disc = mesh(new THREE.PlaneGeometry(4.6, 4.6), shader(SWIRL, hex)), edge = mesh(new THREE.TorusGeometry(0.68, 0.045, 10, 60), basic(0xffffff, 1));
        disc.geometry.scale(1 / 2.3, 1 / 2.3, 1);
        disc.scale.setScalar(2.3);
        const flat = new THREE.Group();
        flat.add(disc);
        flat.rotation.x = -1.05;
        hole.add(flat, ball, edge);
        hole.position.copy(at);
        audio.play("ring");
        gloom(0.7, long);
        let due = 0;
        show(hole, long, (k) => {
          const open = soft(0.04, 0.26, k) * (1 - soft(0.8, 0.88, k));
          hole.scale.setScalar(Math.max(0.001, open * (1.06 + 0.05 * Math.sin(k * 40))));
          disc.material.uniforms.uTime.value = clock;
          edge.quaternion.copy(camera.quaternion);
          const drag = soft(0.2, 0.74, k) * (1 - soft(0.8, 0.86, k));
          foe.pull.set(0, 0.55, -0.4).multiplyScalar(drag);
          foe.twist = drag * 0.9;
          foe.grow = 1 - 0.34 * drag;
          if (k > due && k < 0.76) {
            due = k + 0.045;
            range(4).forEach(() => { const a = Math.random() * TAU; effects.stream("spark", at.clone().add(V(Math.cos(a) * 2.8, Math.sin(a) * 2.2, 0.4)), at, 1, { life: 0.5, size: 0.26, color: [hex, 0xffffff] }); });
            foe.hurt = 1; shake(0.035);
          }
        }, () => { foe.pull.set(0, 0, 0); foe.grow = 1; foe.twist = 0; });
        range(5).forEach((i) => later(long * (0.24 + i * 0.1), () => { audio.play("orb"); haptic.tap(); }));
        later(long * 0.86, () => { audio.play("blast"); flash(at, 0xffffff, 8, 0.5); ring(at, hex, 3.6, 0.7); ring(groundOf(foe), hex, 3, 0.7, true); impact(foe.side, hex, true); shake(0.32); effects.burst("spark", at, 26, { size: 0.36, life: 1, speed: 4.2, color: [hex, 0xffffff] }); });
      },
      /** A phoenix rises from the bow and rains arrows for four seconds. */
      bow(me, foe, long) {
        const hex = me.colors.light, bird = new THREE.Group(), { flat, leaf } = LUMI.SHAPES, tones = [0xfde047, hex, me.colors.main];
        const wings = [-1, 1].map((side) => {
          const wing = new THREE.Group();
          range(6).forEach((i) => { const feather = mesh(flat(leaf(1.5 - i * 0.13, 0.2, 0.4)), basic(tones[i % 3], 0.9)); feather.rotation.z = -side * (0.95 + i * 0.24); feather.position.set(side * i * 0.05, -i * 0.05, i * 0.01); wing.add(feather); });
          wing.position.x = side * 0.16;
          bird.add(wing);
          return [wing, side];
        });
        const body = mesh(flat(leaf(1.15, 0.24, 0.5)), basic(0xfff3bf, 1)), tails = range(3).map((i) => { const node = mesh(flat(leaf(1.5, 0.12, 0.3)), basic(tones[i], 0.9)); node.rotation.z = Math.PI + (i - 1) * 0.3; bird.add(node); return node; });
        body.position.y = -0.25;
        bird.add(body);
        audio.play("magic"); audio.play("fire");
        gloom(0.5, long, 0x1a0503);
        const COUNT = 96, arrows = new THREE.InstancedMesh(once("bolt", () => { const g = new THREE.ConeGeometry(0.07, 1.1, 6); g.rotateX(Math.PI); return g; }), basic(hex, 0.95), COUNT), matrix = new THREE.Matrix4(), size = V(), at = V(), landed = new Set();
        arrows.frustumCulled = false;
        arrows.renderOrder = 4;
        show(bird, long, (k) => {
          const up = soft(0, 0.2, k), dive = soft(0.84, 0.93, k);
          bird.position.copy(me.center).lerp(far.set(foe.center.x - 0.5, 3.2 + Math.sin(k * 14) * 0.12, foe.center.z + 0.2), up).lerp(foe.center, dive);
          bird.quaternion.copy(camera.quaternion).multiply(roll.setFromAxisAngle(far.set(0, 0, 1), dive * Math.PI));
          bird.scale.setScalar((0.3 + 0.95 * up) * (1 - soft(0.93, 0.95, k)) + 0.001);
          for (const [wing, side] of wings) wing.rotation.set(0, side * (0.5 + 0.55 * Math.sin(k * long * 9)), side * 0.12 * Math.sin(k * long * 9));
          tails.forEach((tail, i) => { tail.rotation.z = Math.PI + (i - 1) * 0.3 + Math.sin(k * long * 5 + i) * 0.12; });
        });
        show(arrows, long * 0.96, (k) => {
          for (let i = 0; i < COUNT; i++) {
            const go = 0.18 + i / COUNT * 0.68, fall = part(go, go + 0.075, k), x = Math.sin(i * 12.9) * 1.25, z = Math.cos(i * 7.7) * 0.9;
            at.set(foe.home.x + x - 0.9 * (1 - fall), 4.6 + (FLOOR + 0.7 - 4.6) * fall, foe.home.z + z);
            spin.setFromAxisAngle(far.set(0, 0, 1), 0.14);
            arrows.setMatrixAt(i, matrix.compose(at, spin, size.setScalar(fall > 0 && fall < 1 ? 1 : 0)));
            if (fall >= 1 && !landed.has(i)) { landed.add(i); if (i % 2) effects.burst("flame", at, 2, { size: 0.36, life: 0.5, speed: 0.5, rise: 1.4, color: [hex, 0xfde047] }); if (i % 6 === 0) { audio.play("arrow"); foe.hurt = 1; foe.mascot.nudge(0.25); shake(0.035); haptic.tap(); } }
          }
          arrows.instanceMatrix.needsUpdate = true;
        });
        later(long * 0.93, () => { audio.play("blast"); impact(foe.side, hex, true); ring(groundOf(foe), hex, 3, 0.7, true); shake(0.28); effects.burst("flame", foe.center, 24, { size: 0.55, life: 1, speed: 2.6, rise: 1.6, spread: 1.2, color: [hex, 0xfde047, 0xef4444] }); });
      },
      /** A dome that nothing passes, with runes under it, and a wave that throws the blow back. */
      aegis(me, foe, long) {
        const hex = me.colors.light, runes = new THREE.Group();
        [1.1, 1.62, 1.72].forEach((r) => runes.add(mesh(new THREE.RingGeometry(r, r + 0.045, 64), basic(hex, 0.95))));
        range(8).forEach((i) => { const a = i / 8 * TAU, node = mesh(once("rune", () => LUMI.SHAPES.flat(LUMI.SHAPES.starShape(0.15, 0.06, 4))), basic(i % 2 ? 0xffffff : 0xfac10a, 1)); node.position.set(Math.cos(a) * 1.36, Math.sin(a) * 1.36, 0.01); runes.add(node); });
        runes.rotation.x = -Math.PI / 2;
        runes.position.copy(groundOf(me));
        audio.play("magic");
        gloom(0.45, long);
        show(runes, 5, (k) => { runes.scale.setScalar(soft(0, 0.06, k) * 1.25 + 0.001); runes.rotation.z = k * 5; runes.children.forEach((node) => { node.material.opacity = 1 - soft(0.9, 1, k); }); });
        later(long * 0.16, () => { audio.play("ultimate"); dome(me.side, hex, 5, 1.8); flash(me.center, hex, 6, 0.5); audio.play("heal"); effects.burst("heart", me.center, 14, { size: 0.32, life: 1.5, speed: 0.8, rise: 1.3, spread: 2, flat: true, color: [0x6ee7b7, 0xffffff, 0xfac10a] }); });
        range(2).forEach((i) => later(long * (0.46 + i * 0.26), () => {
          audio.play("bash");
          const from = groundOf(me), to = groundOf(foe);
          range(5).forEach((n) => later(n * 0.035, () => ring(from.clone().lerp(to, n / 4), hex, 1 + n * 0.4, 0.45, true)));
          later(0.17, () => { impact(foe.side, hex, true); shake(0.18); haptic.soft(); });
        }));
      },
    };

    // --- Frame -----------------------------------------------------------------------------------------------------------
    const stop = stage.onFrame((dt) => {
      if (!fighters.length) return;
      Object.assign(stage.look, { x: 0.5, y: 0.2, leanX: 0, leanY: 0 });  // eyes on the enemy
      const step = dt * rate;
      clock += step;
      if (floor) {
        floor.material.uniforms.uTime.value = clock;
        floor.material.uniforms.uAlpha.value = duel.k * (1 - closing);
        dark.quaternion.copy(camera.quaternion);
        dark.position.copy(camera.position).addScaledVector(way.set(0, 0, -1).applyQuaternion(camera.quaternion), 16);
      }
      for (const who of fighters) {
        const { mascot, home, kick, pull, base, blot, aura } = who, open = duel.k;
        who.kick.multiplyScalar(Math.pow(0.004, dt));
        who.hurt = Math.max(0, who.hurt - dt * 5);
        if (!who.own) who.grow += ((closing ? 0 : 1) - who.grow) * LUMI.ease(closing ? 9 : 5, dt) * (who.twist > 0.05 ? 0 : 1);
        if (who.down > 0) who.down = Math.min(1, who.down + dt * 1.6);
        who.charge = Math.max(0, who.charge - dt * 0.4);
        if (who.cheer) who.cheer += dt;
        const drop = soft(0, 1, who.down), jump = who.cheer ? Math.abs(Math.sin(who.cheer * 5)) * 0.32 : 0, world = mascot.world;
        world.position.set(home.x * open, 0, home.z * open).add(kick).add(pull);
        world.position.y += jump - drop * 0.62;
        who.whirl += who.twist * step * 5;
        if (who.twist < 0.05) who.whirl += (Math.round(who.whirl / TAU) * TAU - who.whirl) * LUMI.ease(9, dt);
        who.twist = Math.max(0, who.twist - step * 1.5);
        world.rotation.set(0, who.turn * open + who.whirl, drop * (who.side ? -1.15 : 1.15));
        world.scale.setScalar(Math.max(0.001, who.wardrobe.size + (who.size - who.wardrobe.size) * open) * who.grow * (1 - drop * 0.12));
        who.update(dt);
        if (who.hurt > 0) mascot.body.material.emissiveIntensity += who.hurt * 1.1;
        who.center.copy(mascot.rig.position).multiplyScalar(world.scale.x).add(world.position);
        const beat = 0.5 + 0.5 * Math.sin(clock * 5);
        base.scale.setScalar(who.size * (1.02 + 0.06 * beat + who.charge * 0.25));
        base.material.opacity = open * (0.55 + 0.35 * beat) * (1 - drop) * (1 - closing);
        blot.material.opacity = 0.6 * open * (1 - closing);
        aura.position.copy(who.center).addScaledVector(way.copy(who.center).sub(camera.position).normalize(), 1.6);
        aura.material.opacity = open * (0.34 + who.charge * 0.5) * (1 - drop) * (1 - closing);
        if (who.charge > 0.2 && Math.random() < dt * 22) { const a = Math.random() * TAU; effects.stream("spark", V(who.center.x + Math.cos(a) * 1.9, who.center.y + Math.sin(a) * 1.7, who.center.z + 0.5), who.center, 1, { life: 0.45, size: 0.26, color: [who.light, 0xffffff] }); }
      }
      for (let i = 0; i < live.length; i++) {
        const entry = live[i];
        entry.t = Math.min(1, entry.t + step / entry.seconds);
        if (entry.step) entry.step(entry.t, entry.node);
        if (entry.t >= 1) { live.splice(i, 1); i -= 1; clear(entry); if (entry.after) entry.after(); }
      }
      if (closing) {
        closing = Math.min(1, closing + dt * 2.6);
        if (closing >= 1) finish();
      }
    });

    function finish() {
      for (const entry of live.splice(0)) clear(entry);
      for (const who of fighters) who.dispose();
      const { world } = stage.mascot;
      world.position.set(0, 0, 0);
      world.rotation.set(0, 0, 0);
      world.scale.setScalar(wardrobe.size);
      group.traverse((node) => { for (const material of [].concat(node.material || [])) material.dispose(); });
      if (floor) { floor.geometry.dispose(); dark.geometry.dispose(); }
      group.clear();
      scene.remove(group);
      fighters = [];
      floor = dark = null;
      closing = 0;
      duel.k = duel.to = duel.shake = duel.punch = 0;
      duel.aim.set(0, 0, 0);
      duel.focus.set(0, 0, 0);
      stage.cosmos.group.visible = stage.cosmos.ground.visible = true;
      if (done) done();
      done = null;
    }

    const head = V();
    return {
      kind: "3d", begin,
      get open() { return fighters.length > 0; },
      lead: (event) => (event.k === "skill" ? LEAD[event.code] : LEAD[fighters[event.s].card.system]) || 0,
      /** Begin the move that lands ``lead`` ms later. */
      windup(event) {
        const me = fighters[event.s], foe = fighters[1 - event.s], at = aimed(foe.side);
        if (event.k === "skill") { SKILL[event.code](me, foe, at); return; }
        me.wardrobe.weapon.strike(inside(me, at), rate);
        ATTACK[me.card.system](me, foe, at);
        if (["blade", "reaper", "aegis"].includes(me.card.system)) me.kick.addScaledVector(way.copy(foe.home).sub(me.home).normalize(), 0.26);
      },
      /** The damage of a normal move arrives. */
      land(event) {
        const me = fighters[event.s], strong = (event.c || []).some(Boolean);
        if (event.n && event.n.length) { impact(1 - event.s, me.colors.light, strong); audio.play("impact", strong); haptic[strong ? "soft" : "tap"](); }
        if (event.k === "hit" && me.card.system === "staff") effects.burst("spark", fighters[1 - event.s].center, 6, { size: 0.2, life: 0.9, speed: 0.6, color: 0xbae6fd });
        if (event.heal) effects.burst("heart", me.center, 4, { size: 0.24, life: 0.9, speed: 0.5, rise: 1.1, spread: 1.2, flat: true, color: [0x6ee7b7, 0xffffff] });
        if (event.back) ring(me.center, 0xfac10a, 1.2, 0.3);
      },
      ultimate(event) {
        const me = fighters[event.s], foe = fighters[1 - event.s];
        me.charge = 0;
        me.moods.act("rising", seconds(event.ms) * 0.8);
        if (!reduced) duel.punch = 0.12;
        audio.play("ultimate");
        ring(groundOf(me), me.light, 2.6, 0.7, true);
        flash(me.center, me.light, 5, 0.4);
        ULTIMATE[event.sys](me, foe, seconds(event.ms));
      },
      /** Rage is full: light gathers around the fighter. */
      charge(side) { fighters[side].charge = 1.4; if (!reduced) duel.punch = Math.max(duel.punch, 0.08); },
      immortal(side) { audio.play("perfect"); dome(side, 0xfac10a, 3, 1.7); flash(fighters[side].center, 0xfde047, 6, 0.5); },
      /** ``loser``: 0, 1 or -1 when time ran out. */
      over(loser) {
        fighters.forEach((who) => {
          who.moods.end("rising");
          if (who.side === loser) { who.down = 0.001; who.moods.setEmotion("sleepy"); effects.burst("star", who.center, 14, { size: 0.3, life: 1.2, speed: 2, spin: 6, gravity: 2, color: [0xfac10a, 0xffffff] }); }
          else if (loser >= 0) { who.cheer = 0.001; who.moods.setEmotion("joy"); effects.burst("star", who.center, 22, { size: 0.34, life: 1.7, speed: 2.6, spin: 6, gravity: 1.2, color: [0xfac10a, 0xffffff, who.light] }); }
        });
      },
      /** Above the head of a fighter, in page pixels. */
      anchor(side) {
        const who = fighters[side];
        return stage.toScreen(head.copy(who.center).add(way.set(0, 0.95 * who.size, 0)));
      },
      setRate(value) { rate = value; },
      setReducedMotion(on) { reduced = on; },
      /** The enemy fades, the camera comes home. Resolves when LUMI stands in the middle again. */
      end() {
        if (!fighters.length) return Promise.resolve();
        duel.to = 0;
        closing = Math.max(closing, 0.001);
        return new Promise((resolve) => { const before = done; done = () => { if (before) before(); resolve(); }; });
      },
      dispose() {
        stop();
        if (fighters.length) finish();
        for (const geometry of Object.values(shared)) geometry.dispose();
        glow.dispose();
      },
    };
  }

  Object.assign(LUMI, { createArena, MOVE_LEAD: LEAD });
})(typeof window === "undefined" ? globalThis : window);
