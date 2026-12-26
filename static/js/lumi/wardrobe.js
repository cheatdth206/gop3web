/* Auras and accessories from the shop. Each one is built when it is worn or previewed, and freed when it is taken off. */
(function (root) {
  "use strict";

  const LUMI = (root.LUMI = root.LUMI || {});

  function free(group) {
    group.traverse((node) => {
      if (node.geometry) node.geometry.dispose();
      if (node.material && !node.material.userData.shared) {
        if (node.material.map) node.material.map.dispose();
        node.material.dispose();
      }
    });
    if (group.parent) group.parent.remove(group);
  }

  const softGlow = (color, size, opacity) => {
    const sprite = new THREE.Sprite(new THREE.SpriteMaterial({ map: LUMI.glowTexture(), color: LUMI.vivid(color), transparent: true, opacity, depthWrite: false }));
    sprite.scale.setScalar(size);
    sprite.renderOrder = -1;
    return sprite;
  };

  // --- Auras: things that move around LUMI ----------------------------------------------------------------------

  /** Petals on a Clifford torus, a surface that only exists in 4D, turned and projected like the hypercube. */
  function sakura(uniforms) {
    const group = new THREE.Group();
    const COUNT = 34;
    const shape = new THREE.Shape();
    shape.moveTo(0, -0.1);
    shape.bezierCurveTo(-0.12, -0.02, -0.08, 0.1, -0.012, 0.085);
    shape.lineTo(0, 0.055);
    shape.lineTo(0.012, 0.085);
    shape.bezierCurveTo(0.08, 0.1, 0.12, -0.02, 0, -0.1);
    const material = LUMI.clearFace(new THREE.MeshBasicMaterial({ color: 0xffffff, side: THREE.DoubleSide, transparent: true, opacity: 0.95 }), uniforms);
    const petals = new THREE.InstancedMesh(new THREE.ShapeGeometry(shape, 6), material, COUNT);
    petals.frustumCulled = false;
    const corners = [], place = new THREE.Vector4(), matrix = new THREE.Matrix4(), turn = new THREE.Quaternion();
    const euler = new THREE.Euler(), at = new THREE.Vector3(), size = new THREE.Vector3(), color = new THREE.Color();
    for (let i = 0; i < COUNT; i++) {
      const a = i / COUNT * Math.PI * 2, b = a * 5;
      corners.push([Math.cos(a), Math.sin(a), Math.cos(b), Math.sin(b)]);
      petals.setColorAt(i, color.copy(LUMI.vivid([0xff6f9c, 0xffa3bd, 0xf0487f][i % 3])));
    }
    group.add(petals, softGlow(0xff9fbd, 4.6, 0.32));
    return { group, update(t) {
      for (let i = 0; i < COUNT; i++) {
        const p = LUMI.project4D(corners[i], t * 0.45, place);
        euler.set(t * 1.1 + i, t * 0.8 + i * 2, i);
        matrix.compose(at.set(p.x * 1.12, p.y * 0.92, p.z * 1.12), turn.setFromEuler(euler), size.setScalar(0.95 + p.w * 0.35));
        petals.setMatrixAt(i, matrix);
      }
      petals.instanceMatrix.needsUpdate = true;
    } };
  }

  function galaxy(uniforms) {
    const group = new THREE.Group();
    const COUNT = 260;
    const data = new Float32Array(COUNT * 3), tint = new Float32Array(COUNT * 3), color = new THREE.Color();
    for (let i = 0; i < COUNT; i++) {
      const along = i / COUNT;
      data.set([along * Math.PI * 3.1 + (i % 2) * Math.PI + (Math.random() - 0.5) * 0.45, 1.35 + along * 1.05, Math.random() - 0.5], i * 3);
      color.copy(LUMI.vivid([0x6d4dff, 0x3d86ff, 0xc060ff, 0x22c5e6][i % 4])).toArray(tint, i * 3);
    }
    const geometry = new THREE.BufferGeometry();
    geometry.setAttribute("position", new THREE.BufferAttribute(data, 3));
    geometry.setAttribute("color", new THREE.BufferAttribute(tint, 3));
    const now = { value: 0 };
    const material = new THREE.PointsMaterial({ size: 0.17, map: LUMI.glowTexture(), vertexColors: true, transparent: true, depthWrite: false });
    material.onBeforeCompile = (shader) => {
      shader.uniforms.uNow = now;
      shader.uniforms.uFace = uniforms.uFace;
      shader.vertexShader = shader.vertexShader.replace("#include <common>", "#include <common>\nuniform float uNow; uniform vec3 uFace; varying float vGone;")
        .replace("#include <begin_vertex>", `
          float a = position.x + uNow * (1.5 / position.y);
          vec3 transformed = vec3(cos(a) * position.y, position.z * .35 + sin(a * 2. + uNow) * .12, sin(a) * position.y);`)
        .replace("#include <project_vertex>", `#include <project_vertex>
          vec3 d = mvPosition.xyz - uFace; vGone = step(0., d.z) * smoothstep(1.2, .7, length(d.xy));`);
      shader.fragmentShader = shader.fragmentShader.replace("#include <common>", "#include <common>\nvarying float vGone;")
        .replace("#include <premultiplied_alpha_fragment>", "gl_FragColor.a *= 1. - vGone;\n#include <premultiplied_alpha_fragment>");
    };
    const arms = new THREE.Points(geometry, material);
    arms.frustumCulled = false;
    arms.rotation.set(0.42, 0, -0.32);
    const glow = softGlow(0x7a5cff, 5, 0.34);
    group.add(arms, glow);
    return { group, update(t) { now.value = t; glow.material.opacity = 0.3 + 0.07 * Math.sin(t * 1.4); } };
  }

  function pulse(uniforms) {
    const group = new THREE.Group();
    const material = LUMI.clearFace(new THREE.LineBasicMaterial({ color: LUMI.vivid(0x0fb5aa), transparent: true, opacity: 0.95, depthWrite: false }), uniforms);
    const edges = [];
    for (let i = 0; i < 16; i++) for (const bit of [1, 2, 4, 8]) if (!(i & bit)) edges.push([i, i | bit]);
    const corner = (i) => [i & 1 ? 1 : -1, i & 2 ? 1 : -1, i & 4 ? 1 : -1, i & 8 ? 1 : -1];
    const corners = Array.from({ length: 16 }, (_, i) => corner(i)), seen = corners.map(() => new THREE.Vector4());
    const cores = [0.98, 1.16].map((size, k) => {
      const position = new Float32Array(edges.length * 6);
      const geometry = new THREE.BufferGeometry();
      geometry.setAttribute("position", new THREE.BufferAttribute(position, 3));
      const lines = new THREE.LineSegments(geometry, material);
      lines.frustumCulled = false;
      group.add(lines);
      return { position, geometry, lines, size, way: k ? -1 : 1 };
    });
    const glow = softGlow(0x20d6c7, 4.4, 0.4);
    group.add(glow);
    return { group, update(t, pose, breath) {
      const beat = 0.5 + 0.5 * Math.sin(breath);
      for (const core of cores) {
        corners.forEach((c, i) => LUMI.project4D(c, core.way * t * 0.9, seen[i]));
        edges.forEach(([a, b], e) => {
          core.position.set([seen[a].x, seen[a].y, seen[a].z, seen[b].x, seen[b].y, seen[b].z], e * 6);
        });
        core.geometry.attributes.position.needsUpdate = true;
        core.lines.scale.setScalar(core.size * (0.86 + beat * 0.2));
      }
      material.opacity = 0.5 + beat * 0.45;
      glow.scale.setScalar(3.8 + beat * 1.1);
    } };
  }

  // --- Accessories: things LUMI wears ---------------------------------------------------------------------------

  const satin = (color, more) => new THREE.MeshPhysicalMaterial({ color: LUMI.vivid(color), roughness: 0.42, clearcoat: 0.4, side: THREE.DoubleSide, ...more });

  function bow() {
    const group = new THREE.Group();
    const pink = satin(0xe8447a, { emissive: LUMI.vivid(0x9c1244), emissiveIntensity: 0.25 }), deep = satin(0xb01a52);
    for (const side of [-1, 1]) {
      const loop = new THREE.Mesh(new THREE.SphereGeometry(0.2, 24, 18), pink);
      loop.scale.set(1.12, 0.8, 0.42);
      loop.position.set(side * 0.2, 0.03, 0);
      loop.rotation.z = side * 0.38;
      const hollow = new THREE.Mesh(new THREE.SphereGeometry(0.11, 18, 14), deep);
      hollow.scale.set(1.1, 0.62, 0.3);
      hollow.position.set(side * 0.21, 0.035, 0.066);
      hollow.rotation.z = side * 0.38;
      const tail = new THREE.Mesh(new THREE.ConeGeometry(0.09, 0.27, 4), pink);
      tail.scale.z = 0.3;
      tail.position.set(side * 0.1, -0.16, 0);
      tail.rotation.z = side * 0.42;
      group.add(loop, hollow, tail);
    }
    const knot = new THREE.Mesh(new THREE.SphereGeometry(0.085, 18, 14), deep);
    knot.scale.set(0.9, 1.1, 0.8);
    knot.position.z = 0.04;
    group.add(knot);
    return { group, rest: LUMI.restAt(0.12, 0.86), home: [0.15, 0.9, 0.5], tilt: [-0.28, 0.1, -0.24],
      update(t) { group.rotation.z = -0.24 + Math.sin(t * 2.6) * 0.045; } };
  }

  function visor() {
    const group = new THREE.Group();
    const RADIUS = 0.66, WIDE = 1.16;
    const glass = new THREE.Mesh(new THREE.CylinderGeometry(RADIUS, RADIUS, 0.37, 40, 1, true, -WIDE, WIDE * 2),
      new THREE.MeshPhysicalMaterial({ color: LUMI.vivid(0x12c9bd), roughness: 0.05, clearcoat: 1, transparent: true, opacity: 0.24, side: THREE.DoubleSide, depthWrite: false }));
    glass.renderOrder = 3;
    const neon = new THREE.MeshBasicMaterial({ color: LUMI.vivid(0x00e0cf) });
    for (const y of [-0.185, 0.185]) {
      const rim = new THREE.Mesh(new THREE.TorusGeometry(RADIUS, 0.017, 10, 60, WIDE * 2), neon);
      rim.rotation.set(-Math.PI / 2, 0, -Math.PI / 2 - WIDE);
      rim.position.y = y;
      group.add(rim);
    }
    const dark = satin(0x14203a);
    for (const side of [-1, 1]) {
      const hinge = new THREE.Mesh(new THREE.BoxGeometry(0.075, 0.42, 0.13), dark);
      hinge.position.set(side * RADIUS * Math.sin(WIDE), 0, RADIUS * Math.cos(WIDE));
      hinge.rotation.y = side * WIDE;
      group.add(hinge);
    }
    const beam = new THREE.Mesh(new THREE.PlaneGeometry(0.03, 0.34), new THREE.MeshBasicMaterial({ color: 0xffffff, transparent: true, opacity: 0.5, depthWrite: false }));
    group.add(glass, beam);
    return { group, rest: LUMI.restAt(0, 0.15), home: [0, 0.155, 0.2], tilt: [0, 0, 0],
      update(t) {
        const a = Math.sin(t * 0.8) * WIDE * 0.85;
        beam.position.set(Math.sin(a) * RADIUS * 1.005, 0, Math.cos(a) * RADIUS * 1.005);
        beam.rotation.y = a;
        neon.color.setHSL(0.48 + Math.sin(t * 1.3) * 0.03, 1, 0.34 + Math.sin(t * 3) * 0.05);
      } };
  }

  function scarf() {
    const group = new THREE.Group();
    const gold = satin(0xd99a06, { emissive: LUMI.vivid(0x7a4d00), emissiveIntensity: 0.35, metalness: 0.25 }), red = satin(0xa81238);
    // A ring on the waist of the star, found on the surface itself, so the badge hangs from it like a medal.
    const ring = [], p = new THREE.Vector3(), dir = new THREE.Vector3();
    for (let i = 0; i < 40; i++) {
      const a = i / 40 * Math.PI * 2;
      let up = -0.2;
      for (let n = 0; n < 20; n++) {
        dir.set(Math.sin(a), up, Math.cos(a)).normalize();
        LUMI.restPoint(dir.x, dir.y, dir.z, p);
        up += (-0.265 - p.y) * 0.7;
      }
      ring.push(new THREE.Vector3(p.x * 1.02, p.y, p.z * 1.02));
    }
    const path = new THREE.CatmullRomCurve3(ring, true);
    group.add(new THREE.Mesh(new THREE.TubeGeometry(path, 90, 0.066, 12, true), gold));
    const line = new THREE.Mesh(new THREE.TubeGeometry(path, 90, 0.022, 8, true), red);
    line.scale.set(1.06, 1, 1.09);
    group.add(line);
    const knot = new THREE.Mesh(new THREE.SphereGeometry(0.105, 18, 14), gold);
    knot.position.set(-0.47, -0.28, 0.55);
    group.add(knot);
    const tails = [0, 1].map((k) => {
      const tail = new THREE.Group();
      const cloth = new THREE.Mesh(new THREE.BoxGeometry(0.15, 0.36, 0.03), gold);
      cloth.position.y = -0.18;
      const hem = new THREE.Mesh(new THREE.BoxGeometry(0.155, 0.05, 0.034), red);
      hem.position.y = -0.32;
      tail.add(cloth, hem);
      tail.position.set(-0.5 + k * 0.09, -0.32, 0.59 - k * 0.02);
      group.add(tail);
      return tail;
    });
    return { group, rest: LUMI.restAt(0, -0.265), home: [0, 0, 0], tilt: [0, 0, 0],
      update(t) {
        tails.forEach((tail, k) => {
          tail.rotation.z = -0.3 + k * 0.42 + Math.sin(t * 2.3 + k) * 0.09;
          tail.rotation.x = -0.12 + Math.sin(t * 1.9 + k * 1.7) * 0.12;
        });
      } };
  }

  // --- Evolution: what a grown LUMI carries, whatever it wears ----------------------------------------------------

  const GROWN = [0.94, 0.94, 0.97, 1, 1.03, 1.07];  // how big LUMI is at each of the five tiers

  /** Tier 2: three star crystals circle. Tier 3 adds a halo behind the head, tier 4 two wings of light,
      tier 5 a second and third layer: a slow wheel of light and a crown of rays. */
  function form(level, winged) {
    const group = new THREE.Group();
    const crystal = (color) => new THREE.MeshStandardMaterial({ color: LUMI.vivid(color), emissive: LUMI.vivid(color), emissiveIntensity: 0.7, roughness: 0.2 });
    const stones = [0x8b5cf6, 0x22d3ee, 0xfac10a].map((color) => {
      const stone = new THREE.Mesh(new THREE.OctahedronGeometry(0.085, 0), crystal(color));
      stone.scale.y = 1.5;
      group.add(stone);
      return stone;
    });
    let halo = null;
    const wings = [];
    if (level >= 3) {
      halo = new THREE.Mesh(new THREE.TorusGeometry(0.98, 0.028, 10, 72), new THREE.MeshBasicMaterial({ color: LUMI.vivid(0xffd23f), transparent: true, opacity: 0.9 }));
      halo.position.set(0, 0.48, -0.62);
      group.add(halo);
    }
    let wheel = null, rays = null;
    if (level >= 5) {
      const light = (color, opacity) => new THREE.MeshBasicMaterial({ color: LUMI.vivid(color), transparent: true, opacity, side: THREE.DoubleSide, depthWrite: false });
      wheel = new THREE.Group();
      wheel.add(new THREE.Mesh(new THREE.RingGeometry(1.62, 1.66, 72), light(0xffd23f, 0.85)), new THREE.Mesh(new THREE.RingGeometry(1.5, 1.515, 72), light(0xa78bfa, 0.8)));
      for (let i = 0; i < 10; i++) {
        const a = i / 10 * Math.PI * 2, gem = new THREE.Mesh(new THREE.CircleGeometry(i % 2 ? 0.05 : 0.085, 4), light(i % 2 ? 0x67e8f9 : 0xffd23f, 0.95));
        gem.position.set(Math.cos(a) * 1.64, Math.sin(a) * 1.64, 0.01);
        gem.rotation.z = a;
        wheel.add(gem);
      }
      wheel.position.z = -0.95;
      const fan = new THREE.Shape();
      fan.moveTo(-0.05, 0.9); fan.lineTo(0, 1.85); fan.lineTo(0.05, 0.9);
      rays = new THREE.InstancedMesh(new THREE.ShapeGeometry(fan), light(0xfde68a, 0.34), 18);
      const matrix = new THREE.Matrix4();
      for (let i = 0; i < 18; i++) rays.setMatrixAt(i, matrix.makeRotationZ(i / 18 * Math.PI * 2));
      rays.position.z = -1.05;
      group.add(wheel, rays);
    }
    if (level >= 4 && !winged) {
      for (const side of [-1, 1]) {
        const wing = new THREE.Group();
        [[0.95, 0.42, 0x8b8cf8], [0.82, 0.05, 0x5eead4], [0.62, -0.3, 0xf9a8d4]].forEach(([length, angle, color]) => {
          const feather = new THREE.Mesh(new THREE.ConeGeometry(0.13, length, 4), new THREE.MeshBasicMaterial({ color: LUMI.vivid(color), transparent: true, opacity: 0.78, depthWrite: false }));
          feather.scale.z = 0.18;
          feather.rotation.z = -side * (Math.PI / 2 - angle);
          feather.position.set(side * Math.cos(angle) * length * 0.5, Math.sin(angle) * length * 0.5, 0);
          wing.add(feather);
        });
        wing.position.set(side * 0.78, -0.02, -0.55);
        group.add(wing);
        wings.push([wing, side]);
      }
    }
    return { group, on: "rig", update(t) {
      stones.forEach((stone, i) => {
        const a = t * 0.9 + i * Math.PI * 2 / 3;
        stone.position.set(Math.cos(a) * 1.42, -0.52 + Math.sin(t * 2 + i) * 0.09, Math.sin(a) * 0.85);
        stone.rotation.y = t * 1.6 + i;
      });
      if (halo) halo.rotation.z = t * 0.25;
      if (wheel) { wheel.rotation.z = -t * 0.18; rays.rotation.z = t * 0.07; rays.material.opacity = 0.28 + 0.1 * Math.sin(t * 2.1); }
      for (const [wing, side] of wings) wing.rotation.y = side * (0.12 + Math.sin(t * 2.4) * 0.2);
    } };
  }

  /** The legendary and mythic skins light up the space around them. */
  function glow(code) {
    const look = LUMI.SKIN_LOOKS[code];
    const group = new THREE.Group();
    const light = softGlow(look.dust, look.rarity === "mythic" ? 5.4 : 4.6, 0.3);
    group.add(light);
    return { group, update(t) { light.material.opacity = 0.26 + 0.1 * Math.sin(t * 1.7); } };
  }

  /** Two stars on one ring: the sign of a pair of linked friends. The ring leans, so they pass behind LUMI and in front. */
  function twins(uniforms) {
    const group = new THREE.Group(), lean = new THREE.Group(), stars = [], tones = [0xffc400, 0xff3d7f];
    lean.rotation.set(0.5, 0, 0.3);
    const face = (color, opacity) => LUMI.clearFace(new THREE.MeshBasicMaterial({ color: LUMI.vivid(color), transparent: true, opacity, side: THREE.DoubleSide, depthWrite: false }), uniforms);
    for (const [k, color] of tones.entries()) {
      const ring = new THREE.Mesh(new THREE.TorusGeometry(1.6 + k * 0.12, 0.03, 8, 96), face(color, 0.95));
      ring.rotation.x = Math.PI / 2;
      const star = new THREE.Mesh(new THREE.ExtrudeGeometry(LUMI.SHAPES.starShape(0.24, 0.12, 5), { depth: 0.045, bevelEnabled: true, bevelSize: 0.018, bevelThickness: 0.018, bevelSegments: 2 }), face(color, 1));
      star.add(softGlow(color, 1.1, 0.75));
      lean.add(ring, star);
      stars.push(star);
    }
    group.add(lean, softGlow(0xffd7a8, 4.4, 0.24));
    return { group, update(t) {
      stars.forEach((star, k) => { const at = t * 0.9 + k * Math.PI, far = 1.66 + 0.05 * Math.sin(t * 2.2); star.position.set(Math.cos(at) * far, 0.05 * Math.sin(t * 3 + k * 2), Math.sin(at) * far); star.rotation.set(-0.5, t * 1.6 + k, 0); });
    } };
  }

  const AURAS = { aura_sakura: sakura, aura_galaxy: galaxy, aura_pulse: pulse };
  const ACCESSORIES = { bow_sakura: bow, visor_neon: visor, scarf_gold: scarf };

  function createWardrobe(stage) {
    const { mascot, cosmos } = stage;
    const worn = { aura: null, accessory: null, form: null, glow: null, soul: null };
    let outfit = null, weapon = null, mount = null;
    const shift = new THREE.Vector3();
    let clock = 0, size = GROWN[1];

    function maker(slot, code) {
      if (!code) return null;
      if (slot === "form") return () => form(Number(code.split("_")[1]), Boolean(outfit && outfit.winged));
      if (slot === "glow") return () => glow(code);
      if (slot === "soul") return twins;
      return (slot === "aura" ? AURAS : ACCESSORIES)[code] || null;
    }

    function wear(slot, code) {
      const make = maker(slot, code);
      if (worn[slot] && worn[slot].code === code) return;
      if (worn[slot]) free(worn[slot].group);
      worn[slot] = null;
      if (slot === "form") { size = GROWN[Number(String(code).split("_")[1]) || 1]; mascot.world.scale.setScalar(size); }
      if (!make) return;
      const thing = make(cosmos.uniforms);
      thing.code = code;
      if (slot === "accessory") {
        thing.group.position.set(...thing.home);
        thing.group.rotation.set(...thing.tilt);
        mascot.rig.add(thing.group);
      } else if (thing.on === "rig") mascot.rig.add(thing.group);
      else cosmos.group.add(thing.group);
      worn[slot] = thing;
    }

    /** The parts of one of the 100 forms. The skins of the shop have none. */
    function dress(code) {
      if ((outfit && outfit.code) === code) return;
      const winged = Boolean(outfit && outfit.winged);
      if (outfit) outfit.dispose();
      const parts = (LUMI.SKIN_LOOKS[code] || {}).parts;
      outfit = parts ? LUMI.createOutfit(parts, mascot, cosmos) : null;
      if (outfit) { outfit.code = code; outfit.showRide(!mount); }
      if (worn.form && Boolean(outfit && outfit.winged) !== winged) { const tier = worn.form.code; wear("form", ""); wear("form", tier); }
    }

    /** The weapon that floats beside LUMI, with the look of its forge level. */
    function arm(code, level = 0) {
      if (weapon && weapon.code === code && weapon.level === level) return;
      if (weapon) weapon.dispose();
      weapon = code ? LUMI.createWeapon(code, level) : null;
      if (weapon) mascot.world.add(weapon.group);
    }

    function ride(code) {
      if ((mount ? mount.code : "") === (code || "")) return;
      if (mount) mount.dispose();
      mount = code ? LUMI.createMount(code) : null;
      if (mount) mascot.world.add(mount.group);
      if (outfit) outfit.showRide(!mount);
    }

    stage.onFrame((dt, pose) => {
      if (outfit) outfit.update(dt, pose, mascot.time.breath);
      if (weapon) weapon.update(dt, mascot.rig.position);
      if (mount) mount.update(dt, mascot.rig.position, mascot.rig.rotation.z);
      clock += dt * (0.35 + 0.65 * Math.min(1.6, pose.orbit));
      for (const slot of ["aura", "form", "glow", "soul"]) if (worn[slot]) worn[slot].update(clock, pose, mascot.time.breath);
      if (worn.accessory) {
        const { group, home, rest } = worn.accessory;
        mascot.body.shift(rest, shift);
        group.position.set(home[0] + shift.x, home[1] + shift.y, home[2] + shift.z);
        worn.accessory.update(clock, pose);
      }
    });
    return { wear, dress, arm, ride, get weapon() { return weapon; }, get mount() { return mount; }, get size() { return size; }, wearing: (slot) => (worn[slot] ? worn[slot].code : "") };
  }

  Object.assign(LUMI, { createWardrobe, AURAS: Object.keys(AURAS), ACCESSORIES: Object.keys(ACCESSORIES) });
})(typeof window === "undefined" ? globalThis : window);
