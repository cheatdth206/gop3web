/* The parts of the 100 forms. Every ``type:style`` of the registry is one small builder here; there is no model file.
   A builder gets ``p`` ({a, b, n}: two colours and a count) and the kit, and returns what it made:
   ``group``; ``at``: the resting point of the star it sticks to; ``update(t, breath)``; ``space``: "orbit" for things
   that circle LUMI, "under" for things it stands on; ``hides``: pieces of the original mascot it takes the place of. */
(function (root) {
  "use strict";

  const LUMI = (root.LUMI = root.LUMI || {});
  const { taper, shapeOf, solid, flat, starShape, leaf, ringOf, gemOf, ball, rod, box, spike, waist, drape, TAU } = LUMI.SHAPES;
  const PI = Math.PI;
  const wrap = (group, more) => ({ group, ...more });
  const place = (group, x, y, z) => { group.position.set(x, y, z); return group; };
  const range = (n) => Array.from({ length: n }, (_, i) => i);
  /** The right side as built, the left side as its mirror image. */
  const pair = (make) => {
    const group = new THREE.Group(), sides = [1, -1].map((side) => {
      const half = new THREE.Group();
      half.add(make());
      half.scale.x = side;
      group.add(half);
      return half;
    });
    return { group, sides };
  };
  const TOP = LUMI.restAt(0, 1.05), CHEST = LUMI.restAt(0, -0.43), FACE = LUMI.restAt(0, 0.14), BACK = LUMI.restAt(0, 0, true);

  // --- Horns and ears ---------------------------------------------------------------------------------------------

  const horn = (points, thick, bend = 1) => taper(points, (u) => thick * Math.pow(1 - u, 0.75 * bend) + 0.006, 18, 9);
  const HORNS = {
    dragon: (p, kit) => pair(() => kit.build()
      .put(kit.mat("gloss", p.a), horn([[0, 0, 0], [0.12, 0.2, -0.06], [0.14, 0.42, -0.2], [0.3, 0.62, -0.3]], 0.085))
      .put(kit.mat("gloss", p.b), horn([[0.11, 0.24, -0.08], [0.25, 0.33, -0.04], [0.36, 0.34, 0.02]], 0.05)).done()),
    demon: (p, kit) => pair(() => {
      const work = kit.build().put(kit.mat("gloss", p.a), horn([[0, 0, 0], [0.18, 0.14, 0], [0.27, 0.34, 0.02], [0.16, 0.56, 0.08]], 0.12));
      range(3).forEach((i) => work.put(kit.mat("glow", p.b), ringOf(0.115 - i * 0.02, 0.012), [0.1 + i * 0.075, 0.08 + i * 0.105, 0], [PI / 2, 0.75 - i * 0.28, 0]));
      return work.done();
    }),
    deer: (p, kit) => pair(() => kit.build()
      .put(kit.mat("metal", p.a), horn([[0, 0, 0], [0.12, 0.26, -0.05], [0.34, 0.44, -0.06], [0.36, 0.72, -0.02]], 0.05, 0.6))
      .put(kit.mat("metal", p.a), horn([[0.1, 0.22, -0.05], [0.02, 0.42, 0.02], [0.05, 0.56, 0.06]], 0.036))
      .put(kit.mat("metal", p.a), horn([[0.3, 0.41, -0.06], [0.5, 0.48, 0], [0.56, 0.6, 0.04]], 0.034))
      .put(kit.mat("glow", p.b), ball(0.035, 10), [0.36, 0.73, -0.02]).put(kit.mat("glow", p.b), ball(0.028, 10), [0.05, 0.57, 0.06]).done()),
    bull: (p, kit) => pair(() => kit.build()
      .put(kit.mat("metal", p.a), horn([[-0.06, 0, 0], [0.28, 0.02, 0.05], [0.42, 0.24, 0.08], [0.34, 0.54, 0.1]], 0.13))
      .put(kit.mat("gloss", p.b), ringOf(0.125, 0.028), [0.12, 0.0, 0.02], [0, PI / 2, 0]).done()),
    branch: (p, kit) => pair(() => {
      const work = kit.build().put(kit.mat("matte", p.a), horn([[0, 0, 0], [0.1, 0.24, 0], [0.26, 0.4, -0.05], [0.3, 0.66, 0]], 0.06, 0.6))
        .put(kit.mat("matte", p.a), horn([[0.1, 0.24, 0], [0, 0.42, 0.05], [0.02, 0.56, 0.08]], 0.035));
      [[0.3, 0.66, 0, 0.2], [0.02, 0.56, 0.08, 0.5], [0.24, 0.42, 0, -1.1], [0.32, 0.58, 0, -0.9]].forEach(([x, y, z, turn]) =>
        work.put(kit.mat("gloss", p.b), solid(leaf(0.17, 0.06), 0.015, 0.006), [x, y, z], [0, 0, turn]));
      return work.done();
    }),
    unicorn(p, kit) {
      const work = kit.build().put(kit.mat("crystal", p.a), spike(0.105, 0.72, 9), [0, 0.36, 0]);
      range(5).forEach((i) => work.put(kit.mat("glow", p.b), ringOf(0.093 - i * 0.017, 0.011), [0, 0.09 + i * 0.12, 0], [PI / 2 + 0.3, 0, 0]));
      const group = place(work.done(), 0, 0.92, 0.3);
      group.rotation.x = 0.42;
      return wrap(group, { at: TOP });
    },
  };
  const horns = (p, kit) => {
    const made = HORNS[p.s](p, kit);
    if (made.at) return made;
    made.sides.forEach((half, i) => { half.position.set(i ? -0.36 : 0.36, 0.84, 0.05); half.rotation.z = (i ? 1 : -1) * 0.12; });
    return wrap(made.group, { at: TOP });
  };

  const EARS = {
    cat: (p, kit) => kit.build().put(kit.mat("gloss", p.a), spike(0.21, 0.4, 4), [0, 0.18, 0], [0, PI / 4, 0], [1, 1, 0.45])
      .put(kit.mat("glow", p.b), spike(0.12, 0.25, 4), [0, 0.13, 0.055], [0, PI / 4, 0], [1, 1, 0.3]).done(),
    fox: (p, kit) => kit.build().put(kit.mat("gloss", p.a), solid(leaf(0.62, 0.19, 0.35), 0.1, 0.03), [0, -0.05, 0])
      .put(kit.mat("gloss", p.b), solid(leaf(0.42, 0.1, 0.35), 0.03, 0.01), [0, 0.02, 0.075]).done(),
    tiger: (p, kit) => kit.build().put(kit.mat("gloss", p.a), ball(0.2), [0, 0.1, 0], [0, 0, 0], [1, 1, 0.5]).put(kit.mat("matte", p.b), ball(0.12), [0, 0.1, 0.055], [0, 0, 0], [1, 1, 0.5])
      .put(kit.mat("matte", p.b), box(0.05, 0.12, 0.1), [0.13, 0.22, 0], [0, 0, -0.7]).done(),
    deer: (p, kit) => kit.build().put(kit.mat("gloss", p.a), solid(leaf(0.5, 0.12, 0.4), 0.07, 0.025), [0, 0, 0], [0, 0, -0.6])
      .put(kit.mat("gloss", p.b), solid(leaf(0.34, 0.065, 0.4), 0.02, 0.008), [0.035, 0.05, 0.055], [0, 0, -0.6]).done(),
  };
  function ears(p, kit) {
    const { group, sides } = pair(() => EARS[p.s](p, kit));
    sides.forEach((half, i) => { half.position.set(i ? -0.36 : 0.36, 0.92, 0.04); half.rotation.z = (i ? 1 : -1) * 0.42; });
    return wrap(group, { at: TOP, update(t) {
      const flick = Math.max(0, Math.sin(t * 1.3) - 0.93) * 4;
      sides.forEach((half, i) => { half.rotation.z = (i ? 1 : -1) * (0.42 + flick * (i ? 1 : -0.6) + Math.sin(t * 2.2) * 0.02); });
    } });
  }

  // --- Wings and tails --------------------------------------------------------------------------------------------

  const fan = (count, from, to, make) => range(count).forEach((i) => make(i / Math.max(1, count - 1), from + (to - from) * i / Math.max(1, count - 1), i));
  const WINGS = {  // the right wing, root at the origin, reaching out along +x
    feather(p, kit) {
      const work = kit.build();
      fan(7, 0.95, -0.75, (u, a) => work.put(kit.mat("gloss", p.a), solid(leaf(1.16 - u * 0.5, 0.13, 0.5), 0.02, 0.006), [0.06, 0, -u * 0.05], [0, 0, a - PI / 2]));
      fan(5, 0.8, -0.55, (u, a) => work.put(kit.mat("gloss", p.b), solid(leaf(0.66 - u * 0.22, 0.11, 0.5), 0.02, 0.006), [0.03, 0, 0.03], [0, 0, a - PI / 2]));
      return work.done();
    },
    mech(p, kit) {
      const work = kit.build(), plate = () => shapeOf([[0, -0.07], [0.3, -0.12], [1, 0.02], [1.08, 0.1], [0.3, 0.1], [0, 0.07]]);
      fan(4, 0.85, -0.55, (u, a) => work.put(kit.mat("metal", p.a), solid(plate(), 0.05, 0.012), [0.05, 0, -u * 0.04], [0, 0, a], 1 - u * 0.3)
        .put(kit.mat("glow", p.b), box(0.72, 0.022, 0.075), [0.05 + Math.cos(a) * 0.5 * (1 - u * 0.3), Math.sin(a) * 0.5 * (1 - u * 0.3), -u * 0.04], [0, 0, a + 0.05], 1 - u * 0.3));
      return work.put(kit.mat("metal", p.a), rod(0.11, 0.11, 0.16), [0, 0, 0], [PI / 2, 0, 0]).put(kit.mat("glow", p.b), rod(0.05, 0.05, 0.18), [0, 0, 0], [PI / 2, 0, 0]).done();
    },
    dragon: (p, kit) => membrane(p, kit, [[0.24, 0.42], [1.2, 0.98], [1.24, 0.28], [0.98, -0.24], [0.5, -0.5]], "gloss"),
    bat: (p, kit) => membrane(p, kit, [[0.2, 0.34], [0.94, 0.72], [1.02, 0.14], [0.76, -0.22], [0.36, -0.36]], "gloss"),
    butterfly(p, kit) {
      const lobe = (w, h) => shapeOf([[0, 0], [w * 0.2, h, w * 0.95, h * 1.15, w, h * 0.55], [w * 0.98, h * 0.1, w * 0.4, -h * 0.05, 0, 0]]);
      const work = kit.build().put(kit.mat("light", p.a), flat(lobe(1.1, 0.95)), [0, 0.02, 0]).put(kit.mat("light", p.b), flat(lobe(0.72, 0.6)), [0.05, -0.02, 0.01], [PI, 0, 0]);
      [[0.78, 0.62, 0.11], [0.52, 0.44, 0.08], [0.48, -0.32, 0.07], [0.92, 0.36, 0.05]].forEach(([x, y, r], i) => work.put(kit.mat("light", i % 2 ? p.a : p.b), new THREE.CircleGeometry(r, 16), [x, y, 0.02]));
      return work.done();
    },
    flame(p, kit) {
      const work = kit.build();
      fan(6, 1.05, -0.6, (u, a, i) => work.put(kit.mat("light", p.a, "flame"), flat(leaf(1.18 - u * 0.5, 0.17, 0.35)), [0, 0, -0.02 * i], [0, 0, a - PI / 2]));
      fan(5, 0.95, -0.45, (u, a, i) => work.put(kit.mat("glow", p.b, "flame"), flat(leaf(0.74 - u * 0.3, 0.09, 0.35)), [0, 0, 0.03 + 0.01 * i], [0, 0, a - PI / 2]));
      return work.done();
    },
    energy(p, kit) {
      const work = kit.build();
      fan(4, 0.9, -0.5, (u, a, i) => work.put(kit.mat("light", i % 2 ? p.b : p.a), solid(shapeOf([[0.18, -0.03], [1.16, 0], [0.18, 0.03]]), 0.02, 0), [0, 0, 0], [0, 0, a], 1 - u * 0.25)
        .put(kit.mat("glow", 0xffffff), box(0.6, 0.012, 0.03), [Math.cos(a) * 0.5, Math.sin(a) * 0.5, 0], [0, 0, a], 1 - u * 0.25));
      return work.done();
    },
    crystal(p, kit) {
      const work = kit.build();
      fan(5, 0.95, -0.6, (u, a, i) => work.put(kit.mat("crystal", i % 2 ? p.b : p.a), gemOf(0.14), [Math.cos(a) * (0.72 - u * 0.12), Math.sin(a) * (0.72 - u * 0.12), 0], [0, 0, a - PI / 2], [0.8, 3.6 - u * 1.3, 0.5]));
      return work.done();
    },
  };
  /** Skin stretched between fingers of bone. ``tips`` run from the elbow to the lowest point. */
  function membrane(p, kit, tips, bone) {
    const points = [[0, 0.05], [...tips[0]], [...tips[1]]];
    for (let i = 2; i < tips.length; i++) {  // Scallops: the edge sinks towards the root between two fingers.
      const [x, y] = tips[i], [px, py] = tips[i - 1];
      points.push([(x + px) / 2 * 0.78, (y + py) / 2 * 0.8, x, y]);
    }
    points.push([0.12, -0.12, 0, 0.05]);
    const work = kit.build().put(kit.mat("veil", p.b), flat(shapeOf(points)));
    work.put(kit.mat(bone, p.a), taper([[0, 0, 0], [tips[0][0], tips[0][1], 0.02], [tips[1][0], tips[1][1], 0]], (u) => 0.05 - u * 0.034, 16, 7));
    tips.slice(2).forEach(([x, y]) => work.put(kit.mat(bone, p.a), taper([[tips[0][0], tips[0][1], 0.01], [(tips[0][0] + x) / 2 + 0.05, (tips[0][1] + y) / 2 + 0.05, 0.03], [x, y, 0]], (u) => 0.03 - u * 0.02, 10, 6)));
    return work.put(kit.mat(bone, p.a), spike(0.04, 0.16, 8), [tips[0][0] - 0.02, tips[0][1] + 0.08, 0.02]).done();
  }
  function wings(p, kit) {
    const group = new THREE.Group(), pairs = Math.max(1, p.n || 1), layers = [];
    // Many pairs share the half circle: each one starts lower and is a little shorter.
    range(Math.min(pairs, 4)).forEach((i) => {
      const { group: layer, sides } = pair(() => WINGS[p.s](p, kit));
      const size = (pairs > 1 ? 1.3 : 1.4) - i * 0.14;
      sides.forEach((half, k) => { half.position.set(k ? -0.42 : 0.42, 0.3 - i * 0.26, -0.45 - i * 0.05); half.scale.set((k ? -1 : 1) * size, size, size); });
      group.add(layer);
      layers.push([sides, i]);
    });
    const quick = { bat: 1.6, butterfly: 1.4, energy: 0.6, mech: 0.6, crystal: 0.6 }[p.s] || 1;
    return wrap(group, { at: BACK, flap: 1, update(t) {
      for (const [sides, i] of layers) sides.forEach((half, k) => {
        const beat = Math.sin(t * 2.4 * quick - i * 0.5) * 0.2 * this.flap + 0.12;
        half.rotation.set(0, (k ? -1 : 1) * beat, (k ? -1 : 1) * (0.16 - i * 0.4));
      });
    } });
  }

  const TAILS = {
    fox(p, kit, n) {
      const work = kit.build();
      fan(n, -1.75, 1.75, (u, a, i) => {
        const x = Math.sin(a), y = Math.cos(a), long = 2.0 + Math.abs(a) * 0.13, z = -0.1 - (i % 2) * 0.14;
        const path = [[0, 0, 0], [x * 0.35 * long, y * 0.42 * long - 0.1, z - 0.16], [x * 0.78 * long, y * 0.8 * long, z - 0.1], [x * 1.02 * long, y * 1.12 * long + 0.06, z + 0.04]];
        const curve = new THREE.CatmullRomCurve3(path.map((q) => new THREE.Vector3(...q)));
        const swell = (v) => (0.06 + 0.17 * Math.sin(Math.pow(v, 0.8) * PI)) * Math.sqrt(1 - Math.pow(v, 9)) + 0.004;
        work.put(kit.mat("gloss", p.a, "tail"), taper(path, (v) => swell(v), 20, 9));
        work.put(kit.mat("gloss", p.b, "tail"), taper([0.72, 0.82, 0.92, 1].map((v) => curve.getPointAt(v).toArray()), (v) => swell(0.72 + v * 0.28) + 0.008, 8, 9));
      });
      return work.done();
    },
    dragon(p, kit, n) {
      const work = kit.build();
      range(n).forEach((i) => {
        const side = n === 1 ? 1 : i - (n - 1) / 2, far = 1 + Math.abs(side) * 0.05;
        const path = [[0, 0, 0], [0.62 * side, -0.62, -0.1], [1.42 * side * far, -0.66, 0.06], [1.82 * side * far, -0.08, 0.12], [1.58 * side * far, 0.42, 0.06]];
        if (side === 0) path.splice(1, 4, [0.1, -0.2, -0.4], [-0.1, 0.5, -0.65], [0.08, 1.2, -0.5], [0, 1.72, -0.3]);
        const curve = new THREE.CatmullRomCurve3(path.map((q) => new THREE.Vector3(...q)));
        work.put(kit.mat("gloss", p.a, "tail"), taper(path, (v) => 0.2 * Math.pow(1 - v, 0.55) + 0.025, 26, 10));
        range(6).forEach((k) => { const q = curve.getPointAt(0.18 + k * 0.13); work.put(kit.mat("gloss", p.b, "tail"), spike(0.07 - k * 0.005, 0.22, 6), [q.x + 0.06 * side, q.y + 0.17 - k * 0.014, q.z]); });
        const end = curve.getPointAt(1);
        work.put(kit.mat("light", p.b, "tail"), flat(leaf(0.5, 0.18, 0.35)), [end.x, end.y - 0.03, end.z], [0, 0, -0.3 * side]);
      });
      return work.done();
    },
    phoenix(p, kit, n) {
      const work = kit.build();
      fan(n, -0.95, 0.95, (u, a) => {
        const x = Math.sin(a), y = -Math.cos(a) * 0.35, path = [[0, 0, 0], [x * 0.8, y - 0.35, -0.2], [x * 1.55, y - 0.5, -0.1], [x * 2.1, y - 0.1, 0]];
        const curve = new THREE.CatmullRomCurve3(path.map((q) => new THREE.Vector3(...q)));
        work.put(kit.mat("gloss", p.a, "tail"), taper(path, (v) => 0.055 * Math.pow(1 - v, 0.5) + 0.012, 18, 7));
        range(5).forEach((k) => { const q = curve.getPointAt(0.35 + k * 0.13); for (const side of [-1, 1]) work.put(kit.mat("light", k % 2 ? p.b : p.a, "tail"), flat(leaf(0.24 + k * 0.03, 0.07)), [q.x, q.y, q.z], [0, 0, -a * 0.5 + side * 1.1 + PI]); });
        const end = curve.getPointAt(1);
        work.put(kit.mat("glow", p.b, "tail"), new THREE.CircleGeometry(0.17, 20), [end.x, end.y, end.z]).put(kit.mat("gloss", p.a, "tail"), new THREE.CircleGeometry(0.095, 16), [end.x, end.y, end.z + 0.015]);
      });
      return work.done();
    },
    comet(p, kit, n) {
      const work = kit.build();
      range(n).forEach((i) => {
        const lift = 0.1 + i * 0.34, turn = (i - (n - 1) / 2) * 0.3, path = [[0.1, 0.1, 0], [0.75 + turn * 0.6, 0.55 + lift * 0.3, -0.18], [1.36 + turn, 1.12 + lift * 0.3, -0.3], [1.86 + turn * 1.2, 1.86 + lift * 0.2 - turn, -0.36]];
        work.put(kit.mat("light", p.a, "tail"), taper(path, (v) => 0.3 * Math.pow(1 - v, 0.7) + 0.005, 20, 8))
          .put(kit.mat("light", p.b, "tail"), taper(path, (v) => 0.13 * Math.pow(1 - v, 0.7) + 0.004, 20, 7));
      });
      return work.done();
    },
  };
  function tails(p, kit) {
    const group = place(TAILS[p.s](p, kit, p.n || 1), 0, p.s === "comet" ? -0.4 : -0.42, -0.52);
    return wrap(group, { at: BACK, update(t) { group.rotation.y = Math.sin(t * 1.3) * 0.08; group.rotation.z = Math.sin(t * 1.9) * 0.035; } });
  }

  // --- Cloth ------------------------------------------------------------------------------------------------------

  const cloth = (top, bottom, height, waves = 0) => {
    const geometry = new THREE.PlaneGeometry(1, height, 14, 14), q = geometry.attributes.position;
    for (let i = 0; i < q.count; i++) {
      const v = 0.5 - q.getY(i) / height, u = q.getX(i) * 2;
      q.setXYZ(i, u * (top + (bottom - top) * v) / 2, -v * height + (waves ? Math.sin(u * waves) * 0.09 * v * v : 0) - (1 - u * u) * 0.05 * v, -(1 - u * u) * 0.24 * (0.4 + v));
    }
    geometry.computeVertexNormals();
    return geometry;
  };
  const CAPE = {
    royal(p, kit) {
      const work = kit.build().put(kit.mat("veil", p.a, "cloth"), cloth(1.7, 3.1, 1.8, 9)).put(kit.mat("gloss", p.b, "cloth"), taper(range(12).map((i) => {
        const u = i / 11 * 2 - 1; return [u * 1.55, -1.8 + Math.sin(u * 9) * 0.09 - (1 - u * u) * 0.05, -(1 - u * u) * 0.336]; }), () => 0.045, 40, 7));
      range(9).forEach((i) => { const u = i / 8 * 2 - 1; work.put(kit.mat("gloss", p.b), ball(0.105, 12), [u * 0.78, 0.02 - u * u * 0.04, -(1 - u * u) * 0.1]); });
      return wrap(place(work.done(), 0, 0.52, -0.5), { at: BACK });
    },
    cloud(p, kit) {
      const work = kit.build().put(kit.mat("light", p.a, "cloth"), cloth(1.8, 3.2, 1.72, 6)).put(kit.mat("light", p.b, "cloth"), cloth(1.3, 2.2, 1.92, 8), [0, 0, -0.06]);
      range(7).forEach((i) => { const u = i / 6 * 2 - 1; work.put(kit.mat("veil", p.b), ball(0.13 + (i % 2) * 0.05, 12), [u * 0.95, 0.04, -(1 - u * u) * 0.12]); });
      return wrap(place(work.done(), 0, 0.5, -0.52), { at: BACK });
    },
    vampire(p, kit) {
      const work = kit.build().put(kit.mat("matte", p.a, "cloth"), cloth(1.8, 3.2, 1.86, 7), [0, 0, -0.02]).put(kit.mat("veil", p.b, "cloth"), cloth(1.72, 3.08, 1.82, 7), [0, 0, 0.02]);
      for (const side of [-1, 1]) work.put(kit.mat("matte", p.a), solid(shapeOf([[0, 0], [side * 0.72, 0.1], [side * 0.86, 0.72], [side * 0.36, 0.42], [0, 0.34]]), 0.03, 0.01), [0, 0, -0.06], [0.1, side * -0.35, 0])
        .put(kit.mat("gloss", p.b), solid(shapeOf([[0, 0.02], [side * 0.68, 0.1], [side * 0.79, 0.62], [side * 0.34, 0.37], [0, 0.29]]), 0.02, 0.004), [0, 0, -0.03], [0.1, side * -0.35, 0]);
      return wrap(place(work.done(), 0, 0.46, -0.48), { at: BACK });
    },
    silk(p, kit) {
      const work = kit.build();
      for (const side of [-1, 1]) {  // Two long ribbons rise behind the head and flow past the arms.
        const path = [[side * 0.2, 1.1, -0.62], [side * 0.95, 1.12, -0.5], [side * 1.42, 0.55, -0.12], [side * 1.32, -0.2, 0.26], [side * 1.6, -0.86, 0.06], [side * 1.36, -1.42, -0.12]];
        const curve = new THREE.CatmullRomCurve3(path.map((q) => new THREE.Vector3(...q)));
        const strip = new THREE.PlaneGeometry(1, 1, 1, 44), q = strip.attributes.position;
        for (let i = 0; i < q.count; i++) {
          const v = Math.min(1, Math.max(0, 0.5 - q.getY(i))), at = curve.getPointAt(v), width = 0.2 * (1 - v * 0.45), sideways = q.getX(i);
          q.setXYZ(i, at.x + sideways * width * 0.25, at.y + sideways * width, at.z + sideways * width * 0.8);
        }
        strip.computeVertexNormals();
        work.put(kit.mat("veil", side > 0 ? p.a : p.b, "tail"), strip);
      }
      return wrap(work.done(), { at: BACK });
    },
    scarf(p, kit) {
      const line = waist(-0.265, 1.02), group = new THREE.Group();
      group.add(kit.build().put(kit.mat("gloss", p.a), new THREE.TubeGeometry(line, 80, 0.07, 10, true)).put(kit.mat("gloss", p.b), new THREE.TubeGeometry(line, 80, 0.022, 6, true), [0, 0, 0], [0, 0, 0], [1.06, 1, 1.09])
        .put(kit.mat("gloss", p.b), ball(0.1, 14), [0.52, -0.26, 0.52]).done());
      const strip = new THREE.PlaneGeometry(1.35, 0.24, 18, 2);
      strip.translate(0.675, 0, 0);
      const tail = kit.build().put(kit.mat("veil", p.a, "tail"), strip.clone(), [0, 0, 0], [0, 0, -0.5]).put(kit.mat("veil", p.b, "tail"), strip, [0, -0.06, -0.08], [0, 0, -0.85], [0.8, 0.8, 1]).done();
      place(tail, 0.6, -0.28, 0.3);
      group.add(tail);
      return wrap(group, { at: LUMI.restAt(0, -0.265) });
    },
  };

  // --- On the head ------------------------------------------------------------------------------------------------

  /** A band around the top lobe of the star. */
  const band = (kit, material, y, radius, tube, tilt = 0) => [material, new THREE.TorusGeometry(radius, tube, 10, 48), [0, y, 0], [PI / 2 + tilt, 0, 0], [1, 0.86, 1]];
  const HEAD = {
    crown(p, kit) {
      const work = kit.build().put(kit.mat("metal", p.a), rod(0.44, 0.39, 0.2, 32), [0, 0, 0], [0, 0, 0], [1, 1, 0.88]);
      range(7).forEach((i) => {
        const a = i / 7 * TAU + PI / 2, x = Math.cos(a) * 0.42, z = Math.sin(a) * 0.37, tall = i === 0 ? 1.35 : 1;
        work.put(kit.mat("metal", p.a), spike(0.105, 0.3 * tall, 4), [x, 0.2 + 0.05 * tall, z], [z * 0.3, -a, -x * 0.3]).put(kit.mat("crystal", p.b), ball(0.05, 10), [x * 1.1, 0.36 * tall + 0.03, z * 1.1]);
      });
      return work.put(kit.mat("crystal", p.b), gemOf(0.085), [0, 0.01, 0.41], [0, 0, 0], [0.9, 1.2, 0.6]).done();
    },
    helmet(p, kit) {
      const work = kit.build().put(kit.mat("metal", p.a), new THREE.SphereGeometry(0.56, 28, 16, 0, TAU, 0, PI * 0.5), [0, -0.28, -0.03], [-0.18, 0, 0], [1.02, 1.15, 0.92])
        .put(...band(kit, kit.mat("metal", p.a), -0.29, 0.56, 0.045, -0.18)).put(kit.mat("gloss", p.b), solid(shapeOf([[-0.3, 0], [-0.42, 0.42, 0.1, 0.62], [0.52, 0.5, 0.5, 0.05], [0.2, 0.3, -0.3, 0]]), 0.15, 0.03), [0, 0.2, -0.05], [0, PI / 2, 0]);
      return work.both(kit.mat("metal", p.a), () => box(0.1, 0.42, 0.3), [0.56, -0.46, 0.08], [0, 0, 0.16]).put(kit.mat("metal", p.b), box(0.09, 0.3, 0.06), [0, -0.3, 0.5], [-0.2, 0, 0]).done();
    },
    winged(p, kit) {
      const work = kit.build().put(...band(kit, kit.mat("metal", p.a), -0.1, 0.44, 0.055, -0.14)).put(kit.mat("crystal", p.b), gemOf(0.1), [0, -0.05, 0.42], [0, 0, 0], [0.8, 1.4, 0.6]);
      for (const side of [-1, 1]) range(4).forEach((i) => work.put(kit.mat("gloss", i % 2 ? p.a : p.b), solid(leaf(0.62 - i * 0.1, 0.09), 0.02, 0.006), [side * 0.42, -0.08 - i * 0.05, -0.02], [0, side * 0.25, side * (-0.5 - i * 0.28)]));
      return work.done();
    },
    astro(p, kit) {
      const group = kit.build().put(kit.mat("glass", p.a), new THREE.SphereGeometry(0.98, 36, 24, PI * 0.12, PI * 0.76, PI * 0.2, PI * 0.5), [0, -0.92, -0.02], [0, 0, 0], [0.98, 0.8, 0.98])
        .put(kit.mat("gloss", p.b), ringOf(0.72, 0.06), [0, -0.88, 0.56], [0.06, 0, 0], [1, 0.76, 1]).both(kit.mat("gloss", p.b), () => rod(0.17, 0.17, 0.14, 20), [0.8, -0.86, 0.5], [0, 0, PI / 2])
        .put(kit.mat("metal", p.a), rod(0.018, 0.018, 0.42, 8), [0.5, 0.02, 0], [0, 0, -0.3]).put(kit.mat("glow", p.a), ball(0.06, 12), [0.56, 0.24, 0]).done();
      return group;
    },
    wizard(p, kit) {
      const cone = taper([[0, -0.05, 0], [0, 0.25, -0.02], [0.05, 0.52, -0.06], [0.22, 0.74, -0.08], [0.4, 0.72, -0.04]], (u) => 0.44 * Math.pow(1 - u, 0.9) + 0.02, 24, 20);
      return kit.build().put(kit.mat("matte", p.a), cone).put(kit.mat("matte", p.a), rod(0.8, 0.84, 0.045, 40), [0, -0.08, 0], [0.05, 0, 0.04], [1, 1, 0.86])
        .put(kit.mat("metal", p.b), rod(0.43, 0.46, 0.1, 32), [0, 0, 0], [0.05, 0, 0]).put(kit.mat("metal", p.b), solid(starShape(0.12, 0.055), 0.04), [0, 0.03, 0.45]).put(kit.mat("glow", p.b), solid(starShape(0.09, 0.04), 0.03), [0.44, 0.7, 0.02]).done();
    },
    hood: (p, kit) => kit.build().put(kit.mat("matte", p.a), new THREE.SphereGeometry(0.72, 32, 20, PI * 0.94, PI * 1.12, 0, PI * 0.72), [0, -0.42, -0.1], [0, 0, 0], [1.05, 1.22, 0.9])
      .put(kit.mat("matte", p.a), spike(0.2, 0.42, 14), [0, 0.42, -0.28], [-0.7, 0, 0])
      .put(kit.mat("gloss", p.b), new THREE.TorusGeometry(0.73, 0.035, 8, 40, PI * 1.12), [0, -0.42, -0.06], [0, 0, -PI * 0.06], [1.05, 1.22, 1]).done(),
    chef(p, kit) {
      const work = kit.build().put(kit.mat("matte", p.a), rod(0.4, 0.4, 0.3, 28), [0, 0.02, 0], [0, 0, 0], [1, 1, 0.9]).put(kit.mat("matte", p.b), rod(0.415, 0.415, 0.09, 28), [0, -0.1, 0], [0, 0, 0], [1, 1, 0.9]);
      range(6).forEach((i) => { const a = i / 6 * TAU; work.put(kit.mat("matte", p.a), ball(0.24, 18), [Math.cos(a) * 0.27, 0.32, Math.sin(a) * 0.24]); });
      return work.put(kit.mat("matte", p.a), ball(0.3, 18), [0, 0.44, 0]).done();
    },
    pirate: (p, kit) => kit.build().put(kit.mat("matte", p.a), solid(shapeOf([[-0.86, 0.02], [-0.5, 0.05, -0.32, 0.52], [0, 0.7, 0.32, 0.52], [0.5, 0.05, 0.86, 0.02], [0.4, -0.2, 0, -0.14], [-0.4, -0.2, -0.86, 0.02]]), 0.16, 0.05), [0, 0.02, 0.24], [-0.12, 0, 0])
      .put(kit.mat("matte", p.a), ball(0.46, 20), [0, -0.02, -0.02], [0, 0, 0], [1, 0.8, 0.9]).put(kit.mat("metal", p.b), solid(starShape(0.15, 0.07), 0.03), [0, 0.22, 0.39], [-0.12, 0, 0])
      .put(kit.mat("metal", p.b), taper([[-0.84, 0.05, 0.36], [-0.42, 0.1, 0.36], [-0.26, 0.56, 0.27], [0, 0.72, 0.24], [0.26, 0.56, 0.27], [0.42, 0.1, 0.36], [0.84, 0.05, 0.36]], () => 0.022, 50, 6)).done(),
    detective: (p, kit) => kit.build().put(kit.mat("matte", p.a), rod(0.36, 0.42, 0.36, 28), [0, 0.12, 0], [0, 0, 0], [1, 1, 0.9]).put(kit.mat("matte", p.a), ball(0.36, 20), [0, 0.28, 0], [0, 0, 0], [1, 0.36, 0.9])
      .put(kit.mat("matte", p.a), rod(0.68, 0.72, 0.045, 36), [0, -0.07, 0.03], [0.1, 0, 0], [1, 1, 0.92]).put(kit.mat("gloss", p.b), rod(0.415, 0.43, 0.1, 28), [0, 0, 0], [0, 0, 0], [1, 1, 0.9]).done(),
    pharaoh(p, kit) {
      const work = kit.build().put(kit.mat("metal", p.a), new THREE.SphereGeometry(0.5, 26, 14, 0, TAU, 0, PI * 0.5), [0, -0.2, -0.02], [-0.12, 0, 0], [1, 1.05, 0.92]);
      for (const side of [-1, 1]) range(5).forEach((i) => work.put(kit.mat(i % 2 ? "gloss" : "metal", i % 2 ? p.b : p.a), box(0.3 + i * 0.035, 0.13, 0.1), [side * (0.56 + i * 0.03), -0.32 - i * 0.125, 0.36 + i * 0.02], [0, side * 0.5, side * 0.12]));
      return work.put(...band(kit, kit.mat("gloss", p.b), -0.2, 0.5, 0.05, -0.12)).put(kit.mat("metal", p.a), taper([[0, -0.2, 0.44], [0, 0, 0.56], [0, 0.18, 0.5], [0, 0.28, 0.6]], (u) => 0.055 - u * 0.02, 14, 8))
        .put(kit.mat("glow", p.b), ball(0.035, 10), [0, 0.29, 0.62]).done();
    },
    mandarin: (p, kit) => kit.build().put(kit.mat("matte", p.a), rod(0.4, 0.44, 0.24, 30), [0, 0, 0], [0, 0, 0], [1, 1, 0.9]).put(kit.mat("matte", p.a), rod(0.3, 0.34, 0.26, 26), [0, 0.22, -0.06], [0, 0, 0], [1, 1, 0.9])
      .both(kit.mat("matte", p.a), () => solid(leaf(0.72, 0.13, 0.7), 0.03, 0.01), [0.36, 0.06, -0.16], [0, -0.12, -PI / 2 + 0.12]).both(kit.mat("metal", p.b), () => ringOf(0.075, 0.014), [0.82, 0.12, -0.12])
      .put(...band(kit, kit.mat("metal", p.b), -0.09, 0.44, 0.022)).put(kit.mat("metal", p.b), solid(leaf(0.24, 0.1), 0.03), [0, -0.04, 0.42]).put(kit.mat("glow", 0xef4444), ball(0.045, 12), [0, 0.04, 0.46]).done(),
    onmyoji: (p, kit) => kit.build().put(kit.mat("gloss", p.a), taper([[0, -0.1, 0], [0, 0.2, -0.01], [0, 0.48, -0.05], [0, 0.74, -0.16]], (u) => (u > 0.86 ? 0.3 * Math.sqrt(Math.max(0, 1 - Math.pow((u - 0.86) / 0.14, 2))) : 0.4 - u * 0.12), 26, 22), [0, 0, 0], [0, 0, 0], [1, 1, 0.86])
      .put(...band(kit, kit.mat("metal", p.b), -0.04, 0.41, 0.028)).put(kit.mat("metal", p.b), ringOf(0.1, 0.016), [0, 0.2, 0.31]).both(kit.mat("gloss", p.b), () => rod(0.012, 0.012, 0.66, 6), [0.44, -0.36, 0.14]).both(kit.mat("glow", p.b), () => ball(0.045, 10), [0.44, -0.7, 0.14]).done(),
    taoist: (p, kit) => kit.build().put(kit.mat("matte", p.a), box(0.62, 0.26, 0.56), [0, 0.02, 0]).put(kit.mat("matte", p.a), box(0.74, 0.05, 0.68), [0, 0.17, 0]).put(kit.mat("matte", p.a), ball(0.2, 18), [0, 0.3, 0])
      .put(kit.mat("metal", p.b), rod(0.022, 0.022, 0.86, 8), [0, 0.28, 0], [0, 0, PI / 2]).both(kit.mat("glow", p.b), () => ball(0.05, 12), [0.44, 0.28, 0]).put(kit.mat("metal", p.b), rod(0.1, 0.1, 0.04, 24), [0, 0.03, 0.3], [PI / 2, 0, 0]).done(),
    circlet(p, kit) {
      const work = kit.build().put(...band(kit, kit.mat("metal", p.a), -0.12, 0.46, 0.05, -0.12)).both(kit.mat("metal", p.a), () => ringOf(0.075, 0.032), [0.085, -0.02, 0.43]);
      for (const side of [-1, 1]) {  // two pheasant feathers
        const path = [[side * 0.2, 0, -0.1], [side * 0.36, 0.52, -0.2], [side * 0.82, 0.9, -0.36], [side * 1.36, 0.78, -0.5]];
        const curve = new THREE.CatmullRomCurve3(path.map((q) => new THREE.Vector3(...q)));
        work.put(kit.mat("gloss", p.b, "tail"), taper(path, (u) => 0.042 * (1 - u) + 0.012, 24, 7));
        range(7).forEach((i) => { const q = curve.getPointAt(0.25 + i * 0.12); work.put(kit.mat("gloss", i % 2 ? p.a : p.b, "tail"), ball(0.06 - i * 0.003, 10), [q.x, q.y, q.z], [0, 0, 0], [1, 0.45, 1]); });
      }
      return work.done();
    },
    laurel(p, kit) {
      const work = kit.build();
      range(18).forEach((i) => { const a = i / 18 * TAU; work.put(kit.mat("gloss", p.a), solid(leaf(0.24, 0.07), 0.02, 0.006), [Math.cos(a) * 0.44, -0.08 + (i % 2) * 0.05, Math.sin(a) * 0.39], [0.35, -a + PI / 2, (i % 2 ? 1 : -1) * 0.75]); });
      range(6).forEach((i) => { const a = i / 6 * TAU + 0.26; work.put(kit.mat("gloss", p.b), ball(0.07, 12), [Math.cos(a) * 0.48, -0.02, Math.sin(a) * 0.43], [0, 0, 0], [1, 0.8, 1]).put(kit.mat("glow", 0xfff3bf), ball(0.028, 8), [Math.cos(a) * 0.54, -0.01, Math.sin(a) * 0.49]); });
      return work.done();
    },
    crest(p, kit) {
      const blade = () => solid(shapeOf([[0, 0], [0.12, 0.12], [0.76, 0.66], [0.28, 0.12], [0.16, -0.06]]), 0.045, 0.012);
      return kit.build().both(kit.mat("metal", p.a), blade, [0, 0, 0.44]).put(kit.mat("metal", p.a), solid(shapeOf([[0, 0], [-0.12, 0.12], [-0.76, 0.66], [-0.28, 0.12], [-0.16, -0.06]]), 0.045, 0.012), [0, 0, 0.44])
        .put(kit.mat("gloss", p.b), solid(shapeOf([[-0.12, -0.12], [0, -0.22], [0.12, -0.12], [0.1, 0.14], [0, 0.2], [-0.1, 0.14]]), 0.1, 0.02), [0, 0, 0.44]).put(...band(kit, kit.mat("metal", p.a), -0.14, 0.46, 0.05, -0.1)).done();
    },
    headband(p, kit) {
      const group = kit.build().put(kit.mat("metal", p.a), box(0.34, 0.16, 0.05), [0, -0.16, 0.45], [-0.12, 0, 0]).put(...band(kit, kit.mat("matte", p.b), -0.2, 0.47, 0.06, -0.14)).done();
      const strip = () => { const g = new THREE.PlaneGeometry(0.62, 0.1, 10, 1); g.translate(0.31, 0, 0); return g; };
      const ends = kit.build().put(kit.mat("matte", p.b, "tail"), strip(), [0, 0, 0], [0, 0.5, 0.35]).put(kit.mat("matte", p.b, "tail"), strip(), [0, 0, 0], [0, 0.5, -0.1], 0.86).done();
      group.add(place(ends, 0.3, -0.16, -0.32));
      return group;
    },
    hairpin: (p, kit) => kit.build().put(kit.mat("matte", 0x111827), ball(0.24, 20), [0, 0.2, -0.04]).put(kit.mat("matte", 0x111827), rod(0.16, 0.24, 0.16, 18), [0, 0.02, -0.03])
      .put(kit.mat("metal", p.a), rod(0.026, 0.014, 0.98, 10), [0, 0.2, 0.02], [0, 0, PI / 2 - 0.2]).put(kit.mat("crystal", p.a), ball(0.085, 14), [0.48, 0.3, 0.02]).put(...band(kit, kit.mat("metal", p.a), 0.06, 0.2, 0.024))
      .put(kit.mat("glow", p.b), rod(0.008, 0.008, 0.24, 6), [0.48, 0.12, 0.02]).put(kit.mat("glow", p.b), gemOf(0.045), [0.48, -0.02, 0.02], [0, 0, 0], [0.8, 1.6, 0.8]).done(),
    icecrown(p, kit) {
      const work = kit.build().put(...band(kit, kit.mat("gloss", p.a), -0.08, 0.43, 0.055));
      range(9).forEach((i) => { const a = i / 9 * TAU + PI / 2, tall = 1 + (i % 2 ? 0 : 0.6) + (i === 0 ? 0.5 : 0), x = Math.cos(a) * 0.42, z = Math.sin(a) * 0.37;
        work.put(kit.mat("crystal", i % 2 ? p.a : p.b), gemOf(0.085), [x, 0.1 + tall * 0.05, z], [z * 0.5, 0, -x * 0.5], [0.75, 2.3 * tall * 0.75, 0.75]); });
      return work.done();
    },
    trident(p, kit) {
      const work = kit.build().put(...band(kit, kit.mat("metal", p.a), -0.06, 0.44, 0.06)).put(kit.mat("crystal", p.b), gemOf(0.1), [0, 0, 0.42], [0, 0, 0], [0.9, 1.3, 0.6]);
      [[0, 0.72, 1.15], [0.27, 0.52, 0.9], [-0.27, 0.52, 0.9]].forEach(([x, y, size]) => work.put(kit.mat("metal", p.a), rod(0.03, 0.035, y - 0.1, 8), [x, y / 2 - 0.05, 0.34], [0, 0, 0]).put(kit.mat("metal", p.a), spike(0.075, 0.26, 4), [x, y * 0.98, 0.34], [0, PI / 4, 0], [size, size, 0.5 * size]));
      return work.done();
    },
    plume(p, kit) {
      const work = kit.build().put(kit.mat("metal", p.a), rod(0.16, 0.2, 0.12, 20), [0, 0, 0.12]);
      fan(5, -0.72, 0.72, (u, a, i) => work.put(kit.mat("gloss", i % 2 ? p.b : p.a), solid(leaf(0.74 - Math.abs(a) * 0.22, 0.11, 0.7), 0.025, 0.008), [Math.sin(a) * 0.06, 0.02, 0.1 - i * 0.012], [-0.16, 0, -a])
        .put(kit.mat("glow", i % 2 ? p.a : p.b), new THREE.CircleGeometry(0.05, 14), [Math.sin(a) * 0.6, 0.02 + Math.cos(a) * 0.55, 0.1], [-0.16, 0, 0]));
      return work.done();
    },
    thunder(p, kit) {
      const bolt = () => solid(shapeOf([[0.05, 0.62], [-0.12, 0.24], [0, 0.26], [-0.07, 0], [0.13, 0.34], [0.02, 0.32]]), 0.05, 0.012);
      const work = kit.build().put(...band(kit, kit.mat("metal", p.a), -0.08, 0.44, 0.055)).put(kit.mat("crystal", p.b), gemOf(0.09), [0, -0.04, 0.43]);
      fan(5, -0.8, 0.8, (u, a, i) => work.put(kit.mat(i % 2 ? "glow" : "metal", i % 2 ? p.b : p.a), bolt(), [Math.sin(a) * 0.4, -0.03, Math.cos(a) * 0.32], [0, a * 0.5, -a * 0.55], i === 2 ? 1.25 : 0.95));
      return work.done();
    },
    cosmic(p, kit) {
      const work = kit.build().put(kit.mat("light", p.a), ringOf(0.56, 0.035), [0, 0.12, 0], [PI / 2 - 0.25, 0, 0]).put(kit.mat("light", p.b), ringOf(0.44, 0.02), [0, 0.12, 0], [PI / 2 + 0.3, 0.2, 0]).put(kit.mat("crystal", p.b), gemOf(0.13), [0, 0.44, 0], [0, 0, 0], [0.8, 1.7, 0.8]);
      range(6).forEach((i) => { const a = i / 6 * TAU + PI / 2; work.put(kit.mat("crystal", i % 2 ? p.a : p.b), gemOf(0.07), [Math.cos(a) * 0.46, 0.22 + (i % 2) * 0.06, Math.sin(a) * 0.4], [0, 0, 0], [0.7, 2.2, 0.7]); });
      return work.done();
    },
  };
  const LIFT = { astro: 1.24, helmet: 1.16, hood: 1.0, headband: 1.18, circlet: 1.2, pharaoh: 1.14, crest: 1.18 };
  function head(p, kit) {
    const group = HEAD[p.s](p, kit);
    const hat = new THREE.Group();
    hat.add(place(group, 0, LIFT[p.s] || 1.2, 0));
    return wrap(hat, { at: TOP, hides: p.s === "hood" || p.s === "helmet" ? ["crown", "headset"] : ["crown"] });
  }

  // --- Armour, face, chest ------------------------------------------------------------------------------------------

  const shell = (size, arc = 0.56) => new THREE.SphereGeometry(size, 20, 12, 0, TAU, 0, PI * arc);
  const PADS = {  // the right shoulder, the arm of the star points along +x and a little up
    plate: (p, kit) => kit.build().put(kit.mat("metal", p.a), shell(0.4), [0, 0, 0], [0, 0, -0.95], [1, 0.9, 1.05]).put(kit.mat("metal", p.b), ringOf(0.4, 0.038), [-0.02, -0.02, 0], [PI / 2, 0.62, 0], [1, 1.05, 1])
      .put(kit.mat("metal", p.a), shell(0.33), [0.17, -0.1, 0], [0, 0, -1.1], [1, 0.8, 1.05]).put(kit.mat("glow", p.b), ball(0.05, 12), [0.18, 0.3, 0.17]).done(),
    leather: (p, kit) => kit.build().put(kit.mat("matte", p.a), shell(0.4), [0, 0, 0], [0, 0, -0.95], [1, 0.9, 1.05]).put(kit.mat("matte", p.b), ringOf(0.4, 0.03), [-0.02, -0.02, 0], [PI / 2, 0.62, 0], [1, 1.05, 1])
      .put(kit.mat("matte", p.b), box(0.09, 0.03, 0.62), [0.12, 0.33, 0], [0, 0, -0.62]).put(kit.mat("metal", p.b), ball(0.045, 10), [0.2, 0.28, 0.22]).done(),
    crystal(p, kit) {
      const work = kit.build().put(kit.mat("metal", p.b), ringOf(0.37, 0.036), [0, 0, 0], [PI / 2, 0.6, 0]);
      [[0.05, 0.36, 0, 1.25, -0.25], [0.24, 0.26, 0.1, 0.95, -0.7], [-0.12, 0.34, 0.08, 0.85, 0.2], [0.16, 0.28, -0.16, 0.8, -0.5]].forEach(([x, y, z, size, turn]) => work.put(kit.mat("crystal", p.a), gemOf(0.13), [x, y, z], [0, 0, turn], [0.8 * size, 1.8 * size, 0.8 * size]));
      return work.done();
    },
    gundam: (p, kit) => kit.build().put(kit.mat("gloss", p.a), box(0.52, 0.52, 0.7), [0.14, 0, 0], [0, 0, -0.2]).put(kit.mat("gloss", p.b), box(0.57, 0.12, 0.75), [0.17, 0.16, 0], [0, 0, -0.2])
      .put(kit.mat("gloss", p.a), box(0.3, 0.16, 0.5), [0.2, 0.32, 0], [0, 0, -0.2]).put(kit.mat("glow", 0xfacc15), box(0.26, 0.08, 0.72), [0.1, -0.1, 0], [0, 0, -0.2]).done(),
    spike(p, kit) {
      const work = kit.build().put(kit.mat("metal", p.a), shell(0.4), [0, 0, 0], [0, 0, -0.95], [1, 0.9, 1.05]).put(kit.mat("metal", p.b), ringOf(0.4, 0.036), [-0.02, -0.02, 0], [PI / 2, 0.62, 0], [1, 1.05, 1]);
      [[0.1, 0.42, 0, -0.3, 1.1], [0.32, 0.3, 0, -0.95, 1], [-0.1, 0.36, 0.14, 0.15, 0.75]].forEach(([x, y, z, turn, size]) => work.put(kit.mat("metal", p.b), spike(0.085, 0.36, 8), [x, y, z], [0, 0, turn], size));
      return work.done();
    },
  };
  function pads(p, kit) {
    const { group, sides } = pair(() => PADS[p.s](p, kit));
    sides.forEach((half, i) => { half.position.set(i ? -1.0 : 1.0, 0.4, 0.02); half.scale.set(i ? -1.14 : 1.14, 1.14, 1.14); });
    const rest = LUMI.restAt(0.9, 0.36), move = new THREE.Vector3();
    return wrap(group, { arms(body) {  // Each shoulder follows its own arm.
      sides.forEach((half, i) => { rest.x = (i ? -1 : 1) * Math.abs(rest.x); body.shift(rest, move); half.position.set((i ? -1.0 : 1.0) + move.x, 0.4 + move.y, 0.02 + move.z); });
    } });
  }

  const visorEdge = (radius) => { const arc = new THREE.TorusGeometry(radius, 0.016, 8, 48, 2.0); arc.rotateX(PI / 2); arc.rotateY(-(PI - 2.0) / 2); return arc; };
  const eyeRing = (kit, p, make, z = 0.77) => kit.build().both(kit.mat("metal", p.a), make, [0.34, 0.15, z], [0, 0.16, 0]);
  const FACES = {
    glasses: (p, kit) => eyeRing(kit, p, () => new THREE.TorusGeometry(0.225, 0.026, 8, 4), 0.79).both(kit.mat("glass", p.b), () => new THREE.CircleGeometry(0.21, 4), [0.34, 0.15, 0.785], [0, 0.16, 0]).put(kit.mat("metal", p.a), rod(0.018, 0.018, 0.24, 8), [0, 0.17, 0.8], [0, 0, PI / 2])
      .both(kit.mat("metal", p.a), () => rod(0.014, 0.014, 0.42, 6), [0.66, 0.18, 0.62], [PI / 2 - 0.1, 0, -0.62]),
    round: (p, kit) => eyeRing(kit, p, () => ringOf(0.21, 0.022), 0.79).put(kit.mat("metal", p.a), rod(0.014, 0.014, 0.28, 8), [0, 0.18, 0.8], [0, 0, PI / 2]).both(kit.mat("glass", p.b), () => new THREE.CircleGeometry(0.2, 24), [0.34, 0.15, 0.785], [0, 0.16, 0]),
    stars: (p, kit) => eyeRing(kit, p, () => { const hole = starShape(0.2, 0.13), shape = starShape(0.28, 0.17); shape.holes.push(hole); return solid(shape, 0.035, 0.008); }, 0.79).put(kit.mat("metal", p.b), rod(0.018, 0.018, 0.2, 8), [0, 0.17, 0.8], [0, 0, PI / 2]).both(kit.mat("glass", p.b), () => flat(starShape(0.21, 0.135)), [0.34, 0.15, 0.785], [0, 0.16, 0]),
    visor: (p, kit) => kit.build().put(kit.mat("tint", p.a), new THREE.CylinderGeometry(0.76, 0.76, 0.36, 36, 1, true, -1.0, 2.0), [0, 0.15, 0.2]).put(kit.mat("glow", p.a), visorEdge(0.76), [0, 0.33, 0.2]).put(kit.mat("glow", p.a), visorEdge(0.76), [0, -0.03, 0.2])
      .both(kit.mat("metal", 0x334155), () => box(0.1, 0.44, 0.2), [0.66, 0.15, 0.56], [0, 1.0, 0]),
    mask: (p, kit) => kit.build().put(kit.mat("matte", p.a), drape(0.02, -0.34, (v) => 0.62 * Math.sqrt(1 - v * v * 0.62), 0.09)).put(kit.mat("glow", p.b), taper(range(9).map((i) => { const x = (i / 4 - 1) * 0.6; return [x, 0.02, LUMI.restAt(x, 0.02).z + 0.095]; }), () => 0.013, 30, 6))
      .both(kit.mat("glow", p.b), () => rod(0.05, 0.05, 0.02, 16), [0.24, -0.2, LUMI.restAt(0.24, -0.2).z + 0.1], [PI / 2, 0, 0]),
    eyepatch: (p, kit) => kit.build().put(kit.mat("matte", p.b), rod(0.2, 0.2, 0.05, 24), [0.34, 0.15, 0.775], [PI / 2, 0, -0.16]).put(kit.mat("glow", p.a), ringOf(0.2, 0.02), [0.34, 0.15, 0.8], [0, 0.16, 0]).put(kit.mat("glow", p.a), ball(0.055, 12), [0.35, 0.15, 0.81], [0, 0, 0], [1, 1, 0.5])
      .put(kit.mat("matte", p.b), taper([[0.5, 0.26, 0.7], [0.2, 0.42, 0.68], [-0.3, 0.55, 0.56], [-0.66, 0.6, 0.2]], () => 0.022, 18, 6)),
    led: (p, kit) => kit.build().put(kit.mat("gloss", p.a), drape(0.5, -0.26, (v) => 0.64 - 0.16 * Math.pow(Math.abs(v * 2 - 1), 5), 0.03)).put(kit.mat("glow", p.b), taper(range(41).map((i) => { const a = i / 40 * TAU, c = Math.cos(a), d = Math.sin(a), x = Math.sign(c) * Math.pow(Math.abs(c), 0.35) * 0.62, y = 0.12 + Math.sign(d) * Math.pow(Math.abs(d), 0.35) * 0.37; return [x, y, LUMI.restAt(x, y).z + 0.055]; }), () => 0.017, 120, 6)),
    seal: (p, kit) => kit.build().put(kit.mat("glow", p.a), solid(starShape(0.14, 0.05, 4), 0.03, 0.004), [0, 0.52, LUMI.restAt(0, 0.52).z + 0.03], [-0.35, 0, 0]).both(kit.mat("glow", p.a), () => solid(leaf(0.15, 0.035), 0.03, 0.003), [0.11, 0.5, LUMI.restAt(0.11, 0.5).z + 0.03], [-0.35, 0, -1.2]),
  };
  const face = (p, kit) => wrap(FACES[p.s](p, kit).done(), { at: FACE, screen: p.s === "led" });

  /** Letters on a plate. The only textures of the forms, drawn when they are needed. */
  function label(kit, text, ink, paper, width, height, size) {
    const css = (hex) => `#${hex.toString(16).padStart(6, "0")}`;
    const map = LUMI.canvasTexture(256, 128, (c) => {
      if (paper !== null) { c.fillStyle = css(paper); c.fillRect(0, 0, 256, 128); }
      c.fillStyle = css(ink);
      c.font = `900 ${size}px 'Be Vietnam Pro', Arial, sans-serif`;
      c.textAlign = "center";
      c.textBaseline = "middle";
      c.fillText(text, 128, 70, 240);
    });
    return new THREE.Mesh(new THREE.PlaneGeometry(width, height), kit.keep(`label-${text}-${ink}`, new THREE.MeshBasicMaterial({ map, transparent: true })));
  }
  const CHESTS = {
    text(p, kit) {
      const group = kit.build().put(kit.mat("gloss", p.a), solid(shapeOf([[-0.34, -0.1], [-0.34, -0.16, -0.28, -0.16], [0.28, -0.16], [0.34, -0.16, 0.34, -0.1], [0.34, 0.1], [0.34, 0.16, 0.28, 0.16], [-0.28, 0.16], [-0.34, 0.16, -0.34, 0.1], [-0.34, -0.1]]), 0.07, 0.025))
        .both(kit.mat("glow", p.b), () => ball(0.02, 8), [0.3, 0, 0.06]).done();
      const words = label(kit, "DTH", p.b, null, 0.5, 0.25, 104);
      words.position.z = 0.068;
      group.add(words);
      return wrap(group, { hides: ["badge"] });
    },
    vip(p, kit) {
      const group = kit.build().put(kit.mat("metal", p.a), rod(0.24, 0.24, 0.06, 32), [0, 0, 0], [PI / 2, 0, 0]).put(kit.mat("matte", p.b), rod(0.19, 0.19, 0.07, 32), [0, 0, 0.003], [PI / 2, 0, 0]).put(kit.mat("metal", p.a), solid(starShape(0.05, 0.022), 0.02), [0, 0.12, 0.045]).done();
      const words = label(kit, "VIP", p.a, null, 0.36, 0.18, 96);
      words.position.set(0, -0.025, 0.045);
      group.add(words);
      return wrap(group, { hides: ["badge"] });
    },
    reactor(p, kit) {
      const core = kit.mat("glow", p.a), work = kit.build().put(kit.mat("metal", p.b), ringOf(0.21, 0.045)).put(core, rod(0.1, 0.1, 0.05, 24), [0, 0, 0.02], [PI / 2, 0, 0]).put(kit.mat("light", p.a), ringOf(0.145, 0.022), [0, 0, 0.03]);
      range(8).forEach((i) => work.put(kit.mat("metal", p.b), box(0.03, 0.08, 0.04), [Math.cos(i / 8 * TAU) * 0.155, Math.sin(i / 8 * TAU) * 0.155, 0.02], [0, 0, i / 8 * TAU + PI / 2]));
      return wrap(work.done(), { hides: ["badge"], update(t) { this.group.scale.setScalar(1 + Math.sin(t * 3.2) * 0.035); } });
    },
    core: (p, kit) => wrap(kit.build().put(kit.mat("metal", 0x1f2937), rod(0.2, 0.22, 0.07, 6), [0, 0, 0], [PI / 2, 0, 0]).put(kit.mat("glow", p.a), rod(0.12, 0.12, 0.08, 6), [0, 0, 0.012], [PI / 2, 0, 0]).put(kit.mat("light", p.a), ringOf(0.25, 0.014), [0, 0, 0.02]).done(),
      { hides: ["badge"], update(t) { this.group.scale.setScalar(1 + Math.sin(t * 2.6) * 0.04); } }),
    beads(p, kit) {
      const line = waist(-0.3, 1.04), work = kit.build();
      range(26).forEach((i) => { const q = line.getPointAt(i / 26); work.put(kit.mat("gloss", i % 5 === 0 ? p.b : p.a), ball(0.062, 12), [q.x, q.y, q.z]); });
      work.put(kit.mat("gloss", p.b), ball(0.09, 14), [0, -0.38, 0.72]).put(kit.mat("matte", p.a), spike(0.05, 0.2, 10), [0, -0.52, 0.72]);
      return wrap(work.done(), { home: [0, 0, 0], at: LUMI.restAt(0, -0.3), hides: ["badge"] });
    },
    tie: (p, kit) => wrap(kit.build().put(kit.mat("gloss", p.a), solid(shapeOf([[-0.05, 0], [0.05, 0], [0.105, -0.36], [0, -0.48], [-0.105, -0.36]]), 0.03, 0.012), [0, 0.12, 0.02]).put(kit.mat("gloss", p.a), solid(shapeOf([[-0.085, 0.06], [0.085, 0.06], [0.05, -0.06], [-0.05, -0.06]]), 0.06, 0.014), [0, 0.17, 0.025])
      .put(kit.mat("gloss", p.b), solid(shapeOf([[0, 0], [0.24, 0.1], [0.2, -0.06]]), 0.03, 0.01), [0.04, 0.18, 0]).put(kit.mat("gloss", p.b), solid(shapeOf([[0, 0], [-0.24, 0.1], [-0.2, -0.06]]), 0.03, 0.01), [-0.04, 0.18, 0]).put(kit.mat("metal", p.b), box(0.2, 0.025, 0.02), [0, -0.08, 0.06]).done(), { hides: ["badge"] }),
    scan(p, kit) {
      const line = waist(0, 1.05), group = kit.build().put(kit.mat("light", p.a), new THREE.TubeGeometry(line, 80, 0.02, 6, true)).done();
      return wrap(group, { home: [0, 0, 0], update(t) { const y = Math.sin(t * 1.5) * 0.46; group.position.y = y; group.scale.set(1 - Math.abs(y) * 0.12, 1, 1 - Math.abs(y) * 0.3); } });
    },
  };
  function chest(p, kit) {
    const made = CHESTS[p.s](p, kit);
    if (made.home) return made;
    const group = new THREE.Group();
    group.position.set(0, -0.43, 0.68);
    group.rotation.x = 0.16;
    group.add(made.group);
    return { ...made, update: made.update && ((t) => made.update(t)), group, at: CHEST, hold: [0, -0.43, 0.68] };
  }

  // --- Behind LUMI --------------------------------------------------------------------------------------------------

  const gear = (radius, teeth) => {
    const shape = new THREE.Shape();
    range(teeth * 4).forEach((i) => { const a = i / (teeth * 4) * TAU, r = radius * (i % 4 < 2 ? 1 : 0.84); shape[i ? "lineTo" : "moveTo"](Math.cos(a) * r, Math.sin(a) * r); });
    const hole = new THREE.Path();
    hole.absarc(0, 0, radius * 0.52, 0, TAU, true);
    shape.holes.push(hole);
    return solid(shape, 0.06, 0.012);
  };
  const sword = (work, kit, a, b, at, turn, size = 1) => work.put(kit.mat("metal", a), solid(shapeOf([[-0.055, 0.12], [-0.055, 0.72], [0, 0.9], [0.055, 0.72], [0.055, 0.12]]), 0.02, 0.01), at, turn, size)
    .put(kit.mat("glow", b), solid(shapeOf([[-0.014, 0.16], [0, 0.82], [0.014, 0.16]]), 0.05, 0), at, turn, size).put(kit.mat("metal", b), box(0.24, 0.04, 0.05), at.map((v, i) => v + [Math.sin(-turn[2]) * 0.1, Math.cos(turn[2]) * 0.1, 0][i] * size), turn, size);
  const spin = (group, speed) => (t) => { group.rotation.z = t * speed; };
  const BACKS = {
    ring(p, kit) {
      const work = kit.build().put(kit.mat("glow", p.a), ringOf(1.42, 0.026)).put(kit.mat("light", p.b), ringOf(1.3, 0.014));
      range(12).forEach((i) => { const a = i / 12 * TAU; work.put(kit.mat(i % 3 ? "light" : "glow", i % 3 ? p.b : p.a), i % 3 ? box(0.09, 0.02, 0.03) : gemOf(0.06), [Math.cos(a) * 1.42, Math.sin(a) * 1.42, 0], [0, 0, a]); });
      const group = work.done();
      return wrap(group, { update: spin(group, 0.24) });
    },
    clock(p, kit) {
      const group = new THREE.Group(), work = kit.build().put(kit.mat("metal", p.a), ringOf(1.34, 0.05)).put(kit.mat("light", p.b), ringOf(1.16, 0.016));
      range(12).forEach((i) => { const a = i / 12 * TAU; work.put(kit.mat("metal", p.a), box(i % 3 ? 0.1 : 0.2, 0.035, 0.04), [Math.cos(a) * 1.22, Math.sin(a) * 1.22, 0], [0, 0, a]); });
      group.add(work.done());
      const hand = (long, thick, color) => { const g = kit.build().put(kit.mat("glow", color), solid(shapeOf([[-thick, 0], [0, long], [thick, 0]]), 0.03, 0)).done(); group.add(g); return g; };
      const big = hand(1.16, 0.05, p.a), small = hand(1.0, 0.07, p.b);
      return wrap(group, { update(t) { big.rotation.z = -t * 1.1; small.rotation.z = -t * 0.32 - 1; } });
    },
    gears(p, kit) {
      const group = new THREE.Group(), wheels = [[0.95, 14, 0.62, 0.72], [0.7, 11, -0.92, 0.6], [0.5, 9, 1.06, -0.52]].slice(0, p.n || 2).map(([radius, teeth, x, y], i) => {
        const wheel = place(kit.build().put(kit.mat("metal", i % 2 ? p.b : p.a), gear(radius, teeth)).put(kit.mat("glow", i % 2 ? p.a : p.b), ringOf(radius * 0.6, 0.016), [0, 0, 0.05]).done(), x, y, -i * 0.07);
        group.add(wheel);
        return [wheel, (i % 2 ? 1 : -1) * 0.5 / radius];
      });
      return wrap(group, { update(t) { for (const [wheel, speed] of wheels) wheel.rotation.z = t * speed; } });
    },
    drums(p, kit) {
      const n = p.n || 7, work = kit.build().put(kit.mat("light", p.a), ringOf(1.34, 0.02, PI * 1.3), [0, 0, 0], [0, 0, -PI * 0.15]);
      range(n).forEach((i) => { const a = -PI * 0.12 + i / (n - 1) * PI * 1.24, x = Math.cos(a) * 1.34, y = Math.sin(a) * 1.34;
        work.put(kit.mat("gloss", p.b), rod(0.19, 0.19, 0.17, 20), [x, y, 0], [PI / 2, 0, 0]).put(kit.mat("matte", 0xfff7ed), rod(0.165, 0.165, 0.185, 20), [x, y, 0], [PI / 2, 0, 0]).put(kit.mat("metal", p.a), ringOf(0.19, 0.022), [x, y, 0.085]).put(kit.mat("glow", p.a), solid(starShape(0.075, 0.03, 3), 0.01, 0), [x, y, 0.1]); });
      const group = work.done();
      return wrap(group, { update(t) { group.scale.setScalar(1 + Math.max(0, Math.sin(t * 5)) * 0.018); } });
    },
    sun(p, kit) {
      const work = kit.build().put(kit.mat("light", p.a), new THREE.RingGeometry(0.9, 1.2, 48)).put(kit.mat("glow", p.a), ringOf(1.2, 0.03));
      range(16).forEach((i) => { const a = i / 16 * TAU, long = i % 2 ? 0.34 : 0.6; work.put(kit.mat(i % 2 ? "glow" : "light", i % 2 ? p.b : p.a), flat(shapeOf([[-0.09, 0], [0, long], [0.09, 0]])), [Math.cos(a) * 1.22, Math.sin(a) * 1.22, 0], [0, 0, a - PI / 2]); });
      const group = work.done();
      return wrap(group, { update: spin(group, 0.16) });
    },
    moon(p, kit) {
      const shape = new THREE.Shape(), group = new THREE.Group();
      shape.absarc(0, 0, 1.3, PI * 0.05, PI * 1.32, false);
      shape.absarc(0.34, -0.2, 1.06, PI * 1.22, PI * 0.16, true);
      group.add(kit.build().put(kit.mat("metal", p.a), solid(shape, 0.08, 0.03)).put(kit.mat("light", p.b), ringOf(1.42, 0.012)).done());
      return wrap(place(group, 0, 0, 0), { update(t) { group.rotation.z = Math.sin(t * 0.6) * 0.06 - 0.25; } });
    },
    swords(p, kit) {
      const n = p.n || 3, group = new THREE.Group(), work = kit.build();
      if (n > 7) {  // A full wheel of swords.
        range(n).forEach((i) => { const a = i / n * TAU; sword(work, kit, i % 2 ? p.a : p.b, i % 2 ? p.b : p.a, [Math.cos(a) * 0.86, Math.sin(a) * 0.86, 0], [0, 0, a - PI / 2], 0.94); });
        work.put(kit.mat("light", p.a), ringOf(1.0, 0.018));
        const wheel = work.done();
        group.add(wheel);
        return wrap(group, { update: spin(wheel, 0.4) });
      }
      const blades = range(n).map((i) => {
        const a = (n === 1 ? 0 : i / (n - 1) * 2 - 1) * (n > 3 ? 1.15 : 0.7), one = kit.build();
        sword(one, kit, p.a, p.b, [0, 0, 0], [0, 0, 0], 1);
        const blade = place(one.done(), Math.sin(a) * 0.86, Math.cos(a) * 0.78 - 0.12, 0);
        blade.rotation.z = -a;
        group.add(blade);
        return [blade, a, blade.position.y];
      });
      return wrap(group, { update(t) { blades.forEach(([blade, a, y], i) => { blade.position.y = y + Math.sin(t * 2 + i * 0.9) * 0.05; }); } });
    },
    armillary(p, kit) {
      const group = new THREE.Group(), rings = [[1.62, 0.03, p.a], [1.48, 0.022, p.b], [1.34, 0.022, p.a]].map(([radius, tube, color], i) => {
        const ring = kit.build().put(kit.mat("metal", color, "clear"), ringOf(radius, tube)).done();
        ring.rotation.set(i * 0.9, i * 0.7, 0);
        group.add(ring);
        return ring;
      });
      return wrap(group, { middle: true, update(t) { rings[0].rotation.set(t * 0.4, 0.5, 0); rings[1].rotation.set(0.9, t * 0.55, 0.3); rings[2].rotation.set(PI / 2, 0.2, t * 0.7); } });
    },
    zodiac(p, kit) {
      const work = kit.build().put(kit.mat("glow", p.a), ringOf(1.5, 0.014)).put(kit.mat("light", p.b), ringOf(1.24, 0.01));
      let last = null;
      range(13).forEach((i) => { const a = i % 12 / 12 * TAU, r = i % 2 ? 1.5 : 1.24, q = [Math.cos(a) * r, Math.sin(a) * r];
        if (i < 12) work.put(kit.mat("glow", i % 2 ? p.a : p.b), solid(starShape(i % 3 ? 0.075 : 0.12, i % 3 ? 0.03 : 0.045, 4), 0.02, 0), [q[0], q[1], 0]);
        if (last) work.put(kit.mat("light", p.b), rod(0.007, 0.007, Math.hypot(q[0] - last[0], q[1] - last[1]), 5), [(q[0] + last[0]) / 2, (q[1] + last[1]) / 2, 0], [0, 0, Math.atan2(q[1] - last[1], q[0] - last[0]) - PI / 2]);
        last = q; });
      const group = work.done();
      return wrap(group, { update: spin(group, 0.1) });
    },
    tesseract(p, kit) {
      const group = new THREE.Group(), cubes = range(p.n || 1).map((i) => { const cube = LUMI.hyperCube(kit.mat("light", i ? p.b : p.a, "clear"), kit.mat("glow", i ? p.a : p.b)); cube.group.scale.setScalar(i ? 0.38 : 0.56); group.add(cube.group); return cube; });
      return wrap(group, { middle: true, update(t) { cubes.forEach((cube, i) => cube.update(t * (i ? -0.8 : 0.6))); } });
    },
    eclipse(p, kit) {
      const work = kit.build().put(kit.mat("matte", 0x050308), rod(1.16, 1.16, 0.04, 56), [0, 0, 0], [PI / 2, 0, 0]).put(kit.mat("glow", p.b), ringOf(1.18, 0.025)).put(kit.mat("light", p.a), new THREE.RingGeometry(1.17, 1.4, 56));
      range(20).forEach((i) => { const a = i / 20 * TAU; work.put(kit.mat("light", p.a, "flame"), flat(leaf(0.3 + (i % 3) * 0.1, 0.1, 0.3)), [Math.cos(a) * 1.18, Math.sin(a) * 1.18, -0.02], [0, 0, a - PI / 2]); });
      const group = work.done();
      return wrap(group, { update: spin(group, 0.07) });
    },
    banner(p, kit) {
      const { group } = pair(() => {
        const g = kit.build().put(kit.mat("metal", p.b), rod(0.025, 0.025, 2.1, 8)).put(kit.mat("metal", p.b), spike(0.06, 0.2, 8), [0, 1.14, 0]).done();
        const flag = new THREE.PlaneGeometry(0.5, 0.82, 8, 6);
        flag.translate(0.25, -0.41, 0);
        const field = place(kit.build().put(kit.mat("veil", p.a, "tail"), flag).put(kit.mat("glow", p.b, "tail"), flat(starShape(0.13, 0.055)), [0.25, -0.36, 0.012]).done(), 0.02, 0.98, 0);
        g.add(field);
        g.position.set(0.72, 0.28, 0);
        g.rotation.z = -0.24;
        return g;
      });
      return wrap(group, {});
    },
    shell(p, kit) {
      const work = kit.build().put(kit.mat("gloss", p.a), new THREE.SphereGeometry(1.02, 30, 14, 0, TAU, 0, PI * 0.5), [0, -0.12, 0.2], [-PI / 2, 0, 0], [1, 0.62, 0.95]).put(kit.mat("gloss", p.b), ringOf(1.03, 0.09), [0, -0.12, 0.2], [0, 0, 0], [1, 0.95, 1]);
      [[0, 0], ...range(6).map((i) => [Math.cos(i / 6 * TAU) * 0.55, Math.sin(i / 6 * TAU) * 0.5])].forEach(([x, y]) => work.put(kit.mat("crystal", p.b), rod(0.2, 0.25, 0.08, 6), [x, y - 0.12, -0.43 + Math.hypot(x, y) * 0.24], [PI / 2, 0, 0]));
      return wrap(work.done(), { hides: ["engine"], close: true });
    },
    quiver(p, kit) {
      const work = kit.build().put(kit.mat("matte", p.a), rod(0.2, 0.15, 0.86, 18)).put(kit.mat("metal", p.b), ringOf(0.2, 0.026), [0, 0.42, 0], [PI / 2, 0, 0]).put(kit.mat("metal", p.b), ringOf(0.165, 0.02), [0, -0.3, 0], [PI / 2, 0, 0]);
      [[-0.07, 0.03], [0.07, 0.05], [0, -0.06], [0.03, 0.1]].forEach(([x, z], i) => { work.put(kit.mat("matte", 0xd6a36b), rod(0.012, 0.012, 0.6, 6), [x, 0.62, z]); for (const turn of [0, PI / 2]) work.put(kit.mat("gloss", i % 2 ? p.b : 0xf8fafc), flat(leaf(0.24, 0.055)), [x, 0.76, z], [0, turn, 0]); });
      const group = new THREE.Group(), tube = place(work.done(), 0.66, 0.62, 0.14);
      tube.rotation.z = -0.55;
      group.add(tube);
      return wrap(group, {});
    },
    backpack(p, kit) {
      const work = kit.build().put(kit.mat("gloss", p.a), box(1.1, 0.92, 0.36), [0, 0.04, -0.02]).put(kit.mat("gloss", p.b), box(0.6, 0.12, 0.38), [0, 0.3, -0.02]);
      for (const side of [-1, 1]) work.put(kit.mat("gloss", p.a), rod(0.19, 0.19, 1.02, 20), [side * 0.72, 0.04, 0]).put(kit.mat("gloss", p.a), ball(0.19), [side * 0.72, 0.55, 0]).put(kit.mat("metal", 0x334155), rod(0.12, 0.17, 0.16, 18), [side * 0.72, -0.54, 0]).put(kit.mat("light", p.b, "flame"), spike(0.12, 0.5, 14), [side * 0.72, -0.86, 0], [PI, 0, 0]);
      return wrap(work.done(), { hides: ["engine"], close: true });
    },
    nimbus(p, kit) {
      const work = kit.build().put(kit.mat("glow", p.a), ringOf(0.95, 0.034)).put(kit.mat("light", p.a), new THREE.RingGeometry(0.62, 0.93, 56));
      range(24).forEach((i) => { const a = i / 24 * TAU, long = i % 2 ? 0.2 : 0.4; work.put(kit.mat("light", p.a), flat(shapeOf([[-0.03, 0], [0, long], [0.03, 0]])), [Math.cos(a) * 1.02, Math.sin(a) * 1.02, 0], [0, 0, a - PI / 2]); });
      const group = place(work.done(), 0, 0.5, 0), holder = new THREE.Group();
      holder.add(group);
      return wrap(holder, { update: spin(group, 0.2) });
    },
    aurora(p, kit) {  // Curtains of light: a soft texture on two waving sheets.
      const group = new THREE.Group(), css = (hex, alpha) => `rgba(${hex >> 16 & 255},${hex >> 8 & 255},${hex & 255},${alpha})`;
      const sheets = [p.a, p.b].map((color, i) => {
        const map = LUMI.canvasTexture(256, 128, (c) => {
          for (let x = 0; x < 256; x += 4) {
            const strong = (0.45 + 0.4 * Math.sin(x * 0.11 + i * 2) * Math.sin(x * 0.037 + 1)) * Math.min(1, Math.min(x, 252 - x) / 36), top = 12 + 14 * Math.sin(x * 0.05 + i);
            const fade = c.createLinearGradient(0, top, 0, 126);
            fade.addColorStop(0, css(color, 0));
            fade.addColorStop(0.55, css(color, Math.max(0, strong)));
            fade.addColorStop(0.86, css(i ? p.a : p.b, Math.max(0, strong * 1.2)));
            fade.addColorStop(1, css(color, 0));
            c.fillStyle = fade;
            c.fillRect(x, 0, 4, 128);
          }
        });
        const geometry = new THREE.PlaneGeometry(3.7 - i * 0.5, 2.1 - i * 0.3, 28, 1), q = geometry.attributes.position;
        for (let k = 0; k < q.count; k++) q.setZ(k, Math.sin(q.getX(k) * 2.6 + i) * 0.24);
        const sheet = new THREE.Mesh(geometry, kit.keep(`aurora-${i}`, new THREE.MeshBasicMaterial({ map, transparent: true, side: THREE.DoubleSide, depthWrite: false })));
        sheet.position.set(0, 0.72 - i * 0.2, -0.1 + i * 0.2);
        group.add(sheet);
        return sheet;
      });
      return wrap(group, { update(t) { sheets.forEach((sheet, i) => { sheet.rotation.z = Math.sin(t * 0.7 + i * 2) * 0.07; sheet.scale.set(1 + Math.sin(t * 0.9 + i) * 0.05, 1 + Math.sin(t * 1.3 + i) * 0.07, 1 + Math.sin(t + i) * 0.5); }); } });
    },
  };
  function back(p, kit) {
    const made = BACKS[p.s](p, kit), group = new THREE.Group();
    group.add(made.group);
    group.position.set(0, made.middle ? 0 : 0.1, made.middle ? 0 : made.close ? -0.6 : -0.86);
    return { ...made, update: made.update && ((t) => made.update(t)), group, at: made.middle ? null : BACK, hold: group.position.toArray() };
  }

  // --- Under LUMI --------------------------------------------------------------------------------------------------

  const puff = (work, material, list) => list.forEach(([x, y, z, r]) => work.put(material, ball(r, 18), [x, y, z], [0, 0, 0], [1.15, 0.8, 1]));
  const RIDES = {
    cloud(p, kit) {
      const work = kit.build();
      puff(work, kit.mat("matte", p.a), [[0, 0, 0, 0.5], [-0.62, -0.04, 0.08, 0.38], [0.62, -0.04, 0.08, 0.38], [-1.06, 0, -0.04, 0.25], [1.06, 0, -0.04, 0.25], [0.3, -0.06, 0.34, 0.32], [-0.32, -0.06, 0.34, 0.32]]);
      for (const side of [-1, 1]) work.put(kit.mat("gloss", p.b), taper([[side * 0.86, 0.02, 0.4], [side * 1.24, 0.12, 0.3], [side * 1.22, 0.36, 0.26], [side * 1.02, 0.28, 0.32], [side * 1.08, 0.16, 0.36]], (u) => 0.055 * (1 - u) + 0.02, 18, 8));
      return wrap(work.done(), { lift: 0.1 });
    },
    sword(p, kit) {
      const work = kit.build().put(kit.mat("metal", p.a), solid(shapeOf([[-0.17, -0.9], [-0.17, 1.2], [0, 1.6], [0.17, 1.2], [0.17, -0.9]]), 0.05, 0.02)).put(kit.mat("glow", p.b), solid(shapeOf([[-0.035, -0.8], [0, 1.4], [0.035, -0.8]]), 0.1, 0))
        .put(kit.mat("metal", p.b), box(0.66, 0.1, 0.12), [0, -0.95, 0]).put(kit.mat("gloss", p.a), rod(0.05, 0.05, 0.42, 12), [0, -1.2, 0]).put(kit.mat("crystal", p.b), gemOf(0.09), [0, -1.45, 0]);
      const inner = work.done(), group = new THREE.Group();
      inner.rotation.set(PI / 2, 0, -PI / 2 + 0.35, "YXZ");
      group.add(inner);
      return wrap(group, { lift: 0.02 });
    },
    wheels(p, kit) {
      const group = new THREE.Group(), wheels = [-1, 1].map((side) => {
        const work = kit.build().put(kit.mat("metal", p.a), ringOf(0.3, 0.05)).put(kit.mat("glow", p.b), ringOf(0.2, 0.018));
        range(6).forEach((i) => { const a = i / 6 * TAU; work.put(kit.mat("metal", p.b), rod(0.014, 0.014, 0.56, 6), [0, 0, 0], [0, 0, a]); });
        range(9).forEach((i) => { const a = i / 9 * TAU; work.put(kit.mat("light", i % 2 ? p.b : p.a, "flame"), flat(leaf(0.26, 0.09, 0.3)), [Math.cos(a) * 0.32, Math.sin(a) * 0.32, 0], [0, 0, a - PI / 2 - 0.6]); });
        const wheel = place(work.done(), side * 0.72, 0.02, 0.06);
        wheel.rotation.y = side * 0.5;
        group.add(wheel);
        return wheel;
      });
      return wrap(group, { lift: 0.16, update(t) { wheels.forEach((wheel) => { wheel.children.forEach((part) => { part.rotation.z = -t * 4; }); }); } });
    },
    throne(p, kit) {
      const work = kit.build().put(kit.mat("metal", p.a), box(2.0, 0.16, 1.1), [0, -0.02, -0.1]).put(kit.mat("matte", p.b), box(1.7, 0.1, 0.9), [0, 0.1, -0.05])
        .put(kit.mat("matte", p.b), solid(shapeOf([[-0.95, 0], [-0.95, 1.9], [-0.5, 2.5, 0, 2.62], [0.5, 2.5, 0.95, 1.9], [0.95, 0]]), 0.1, 0.03), [0, 0.1, -0.92]).put(kit.mat("metal", p.a), taper([[-1, 0, 0], [-1, 1.0, 0], [-1, 1.9, 0], [-0.55, 2.5, 0], [0, 2.7, 0], [0.55, 2.5, 0], [1, 1.9, 0], [1, 1.0, 0], [1, 0, 0]], () => 0.075, 70, 10), [0, 0.1, -0.88])
        .both(kit.mat("metal", p.a), () => rod(0.07, 0.07, 0.8, 12), [1.14, 0.42, 0.24]).both(kit.mat("metal", p.a), () => box(0.18, 0.1, 1.05), [1.14, 0.84, -0.22]).both(kit.mat("crystal", p.b), () => ball(0.11, 14), [1.14, 0.95, 0.24]).put(kit.mat("crystal", p.b), gemOf(0.18), [0, 2.88, -0.86], [0, 0, 0], [0.8, 1.2, 0.8]);
      return wrap(work.done(), { lift: 0 });
    },
    vortex(p, kit) {
      const group = new THREE.Group(), rings = range(4).map((i) => { const ring = kit.build().put(kit.mat("light", i % 2 ? p.b : p.a), new THREE.TorusGeometry(1.12 - i * 0.24, 0.05 - i * 0.006, 8, 44, PI * 1.6)).done(); ring.position.y = 0.06 - i * 0.13; ring.rotation.x = PI / 2; const holder = new THREE.Group(); holder.add(ring); group.add(holder); return holder; });
      return wrap(group, { lift: 0.12, update(t) { rings.forEach((ring, i) => { ring.rotation.y = -t * (1.6 + i * 0.7) + i; }); } });
    },
    runes(p, kit) {
      const work = kit.build().put(kit.mat("light", p.a), new THREE.RingGeometry(1.2, 1.26, 64)).put(kit.mat("light", p.a), new THREE.RingGeometry(0.82, 0.86, 56));
      for (const turn of [0, PI]) { const tri = new THREE.Shape(), hole = new THREE.Path(); range(3).forEach((i) => { const a = i / 3 * TAU + PI / 2; tri[i ? "lineTo" : "moveTo"](Math.cos(a) * 1.2, Math.sin(a) * 1.2); hole[i ? "lineTo" : "moveTo"](Math.cos(-a - PI) * 1.12, Math.sin(-a - PI) * 1.12); }); tri.holes.push(hole); work.put(kit.mat("light", p.b), flat(tri), [0, 0, 0.002], [0, 0, turn]); }
      range(12).forEach((i) => { const a = i / 12 * TAU; work.put(kit.mat("glow", i % 2 ? p.a : p.b), i % 2 ? box(0.05, 0.11, 0.006) : solid(starShape(0.075, 0.03, 4), 0.004, 0), [Math.cos(a) * 1.03, Math.sin(a) * 1.03, 0.004], [0, 0, a]); });
      const disc = work.done(), group = new THREE.Group();
      disc.rotation.x = -PI / 2;
      group.add(disc);
      return wrap(group, { lift: -0.12, update(t) { group.rotation.y = t * 0.45; } });
    },
  };
  function ride(p, kit) {
    const made = RIDES[p.s](p, kit);
    made.group.position.y = made.lift;
    return { ...made, update: made.update && ((t) => made.update(t)), space: "under" };
  }

  // --- Around LUMI --------------------------------------------------------------------------------------------------

  const petalShape = () => { const s = new THREE.Shape(); s.moveTo(0, -0.12); s.bezierCurveTo(-0.13, -0.03, -0.09, 0.11, -0.014, 0.1); s.lineTo(0, 0.065); s.lineTo(0.014, 0.1); s.bezierCurveTo(0.09, 0.11, 0.13, -0.03, 0, -0.12); return s; };
  const digit = (one) => { if (one) return flat(shapeOf([[-0.03, -0.11], [0.03, -0.11], [0.03, 0.11], [-0.02, 0.11], [-0.07, 0.05], [-0.03, 0.06]])); const s = shapeOf([[-0.08, -0.11], [0.08, -0.11], [0.08, 0.11], [-0.08, 0.11]]); s.holes.push(new THREE.Path([[-0.03, -0.06], [-0.03, 0.06], [0.03, 0.06], [0.03, -0.06]].map((q) => new THREE.Vector2(...q)))); return flat(s); };
  const boltShape = () => shapeOf([[0.05, 0.17], [-0.09, -0.01], [-0.01, -0.01], [-0.05, -0.17], [0.1, 0.05], [0.015, 0.05]]);
  const ORBITS = {  // material, piece, how it moves
    orbs: ["glow", () => ball(0.12, 16), "ring"], petals: ["gloss", () => flat(petalShape()), "swarm"], planets: ["gloss", null, "ring"], papers: ["matte", null, "stand"],
    rocks: ["matte", () => new THREE.IcosahedronGeometry(0.16, 0), "ring"], pearls: ["gloss", () => ball(0.1, 14), "ring"], bolts: ["glow", () => solid(boltShape(), 0.03, 0), "jump"],
    hearts: ["glow", () => { const g = solid(LUMI.heartShape(), 0.06, 0.015); g.scale(1.15, 1.15, 1.15); return g; }, "swarm"], ingots: ["metal", () => solid(shapeOf([[-0.17, 0.05], [-0.12, -0.08], [0.12, -0.08], [0.17, 0.05], [0.08, 0], [0, 0.07, -0.08, 0], [-0.17, 0.05]]), 0.1, 0.02), "ring"],
    ice: ["crystal", () => { const g = gemOf(0.11); g.scale(0.75, 1.8, 0.75); return g; }, "ring"], bubbles: ["glass", () => ball(0.13, 16), "swarm"], fireflies: ["glow", () => ball(0.045, 8), "swarm"], stars: ["glow", () => solid(starShape(0.085, 0.036), 0.02, 0), "swarm"],
    locks: ["metal", null, "ring"], rotors: ["metal", null, "corner"], binary: ["glow", null, "rain"], koi: ["gloss", null, "koi"], snow: ["glow", () => solid(starShape(0.085, 0.02, 6), 0.01, 0), "rain"],
    gems: ["crystal", () => gemOf(0.1), "ring"], sparks: ["glow", () => solid(starShape(0.08, 0.014, 4), 0.008, 0), "swarm"], smoke: ["light", null, "smoke"], sand: ["glow", () => box(0.05, 0.05, 0.05), "ring"],
  };
  function piece(p, kit, kind, i) {  // the ones that need more than one colour or material
    const c = i % 2 ? p.b : p.a, d = i % 2 ? p.a : p.b;
    if (kind === "planets") return kit.build(false).put(kit.mat("gloss", c), ball(0.17 - i * 0.025, 20)).put(kit.mat("light", d), new THREE.RingGeometry(0.21, 0.3, 32), [0, 0, 0], [1.2, 0.3, 0]).done();
    if (kind === "papers") return kit.build(false).put(kit.mat("matte", p.a), box(0.2, 0.44, 0.008)).put(kit.mat("glow", p.b), box(0.03, 0.26, 0.014), [0, 0.03, 0]).put(kit.mat("glow", p.b), box(0.12, 0.028, 0.014), [0, 0.09, 0]).put(kit.mat("glow", p.b), ringOf(0.045, 0.01), [0, -0.12, 0.004]).done();
    if (kind === "locks") return kit.build(false).put(kit.mat("metal", p.a), box(0.23, 0.19, 0.09)).put(kit.mat("metal", p.b), new THREE.TorusGeometry(0.075, 0.022, 8, 20, PI), [0, 0.095, 0]).put(kit.mat("glow", p.b), rod(0.028, 0.028, 0.1, 12), [0, 0, 0], [PI / 2, 0, 0]).done();
    if (kind === "rotors") return kit.build(false).put(kit.mat("metal", p.b), rod(0.07, 0.09, 0.12, 14)).put(kit.mat("glow", p.a), ringOf(0.27, 0.016), [0, 0.06, 0], [PI / 2, 0, 0]).put(kit.mat("light", p.a), box(0.5, 0.01, 0.06), [0, 0.07, 0]).put(kit.mat("light", p.a), box(0.06, 0.01, 0.5), [0, 0.07, 0]).done();
    if (kind === "binary") return kit.build(false).put(kit.mat("glow", c), digit(i % 2)).done();
    if (kind === "koi") return kit.build(false).put(kit.mat("gloss", c, "tail"), taper([[0, 0, 0.38], [0.02, 0, 0.12], [-0.02, 0, -0.18], [0.03, 0, -0.42]], (u) => 0.125 * Math.sin(Math.min(1, u * 0.86 + 0.14) * PI) + 0.012, 18, 10))
      .put(kit.mat("veil", d, "tail"), flat(leaf(0.34, 0.16, 0.5)), [0.03, 0, -0.4], [-PI / 2, 0, 0]).both(kit.mat("veil", d, "tail"), () => flat(leaf(0.24, 0.09)), [0.08, 0, 0.12], [-PI / 2, 0, -1.9]).both(kit.mat("glow", d), () => ball(0.02, 8), [0.06, 0.05, 0.3]).done();
    if (kind === "smoke") { const glow = new THREE.Sprite(kit.keep(`smoke-${c}`, new THREE.SpriteMaterial({ map: LUMI.glowTexture(), color: LUMI.vivid(c), transparent: true, opacity: 0.5, depthWrite: false }))); const g = new THREE.Group(); [[0, 0, 1.0], [0.3, 0.18, 0.7], [-0.26, 0.26, 0.6]].forEach(([x, y, size]) => { const s = glow.clone(); s.position.set(x, y, 0); s.scale.setScalar(size); g.add(s); }); return g; }
    return null;
  }
  function orbit(p, kit) {
    const [material, make, way] = ORBITS[p.s], n = p.n || 6, group = new THREE.Group();
    const nodes = range(n).map((i) => { const node = make ? kit.build(false).put(kit.mat(material, i % 2 ? p.b : p.a), make()).done() : piece(p, kit, p.s, i); group.add(node); return node; });
    const seed = range(n).map((i) => (i * 0.618 + 0.13) % 1);
    const MOVES = {
      ring(node, i, t) { const a = t * 0.55 + i / n * TAU; node.position.set(Math.cos(a) * 1.74, Math.sin(a * 2 + i) * 0.12 - Math.sin(a) * 0.92, Math.sin(a) * 1.4); node.rotation.set(t * 0.7 + i, t * 1.1 + i, 0); },
      stand(node, i, t) { const a = t * 0.5 + i / n * TAU; node.position.set(Math.cos(a) * 1.7, Math.sin(t * 1.7 + i) * 0.1 - Math.sin(a) * 0.95, Math.sin(a) * 1.3); node.rotation.set(0, PI / 2 - a, Math.sin(t * 1.3 + i) * 0.12); },
      swarm(node, i, t) { const a = t * (0.3 + seed[i] * 0.3) + seed[i] * TAU * 3, r = 1.42 + seed[(i + 3) % n] * 0.42; node.position.set(Math.cos(a) * r, Math.sin(t * 0.6 + seed[i] * 9) * 0.42 - Math.sin(a) * 0.98, Math.sin(a) * r * 0.8); node.rotation.set(Math.sin(t + i) * 0.7, t * 1.2 + i, t * 0.6 + i); node.scale.setScalar(0.8 + 0.3 * Math.sin(t * 2.4 + i * 2)); },
      jump(node, i, t) { const beat = Math.floor(t * 1.4 + i * 0.37), a = (beat * 2.4 + i * 1.7) % TAU, k = (t * 1.4 + i * 0.37) % 1; node.position.set(Math.cos(a) * 1.6, ((beat * 0.73 + i * 0.41) % 1) * 1.8 - 0.8, -Math.abs(Math.sin(a)) * 0.8); node.rotation.z = Math.sin(beat * 3 + i) * 0.6; node.scale.setScalar(k < 0.55 ? 1.25 - k : 0.001); },
      corner(node, i, t) { const x = i % 2 ? 1 : -1, y = i < 2 ? 1 : -1; node.position.set(x * (y > 0 ? 1.4 : 1.3), y > 0 ? 1.08 : -0.72, -0.18); node.rotation.y = t * 16 * x; },
      rain(node, i, t) { const k = (t * (0.26 + seed[i] * 0.2) + seed[i]) % 1, a = seed[i] * TAU * 2 + i; node.position.set(Math.cos(a) * 1.62, 1.5 - k * 2.9, 0.2 - Math.abs(Math.sin(a)) * 1.0); node.rotation.set(0, Math.sin(t + i) * 0.5, p.s === "snow" ? t + i : 0); node.scale.setScalar(Math.min(1, Math.min(k, 1 - k) * 6) + 0.001); },
      koi(node, i, t) { const a = -t * 0.7 + i * PI; node.position.set(Math.cos(a) * 1.68, Math.sin(a) * 1.12 + 0.1, Math.sin(a * 2) * 0.25 + 0.05); node.rotation.set(0, 0, 0); node.lookAt(node.parent.localToWorld(node.up.clone().set(Math.cos(a - 0.25) * 1.68, Math.sin(a - 0.25) * 1.12 + 0.1, Math.sin(a * 2 - 0.5) * 0.25 + 0.05))); },
      smoke(node, i, t) { const a = t * 0.4 + i / n * TAU; node.position.set(Math.cos(a) * 1.4, -0.72 + Math.sin(t * 0.9 + i * 2) * 0.2, Math.sin(a) * 1.0 - 0.3); },
    };
    const move = MOVES[way];
    return wrap(group, { space: "orbit", update(t) { for (let i = 0; i < n; i++) move(nodes[i], i, t); } });
  }

  // --- In or near a hand ----------------------------------------------------------------------------------------------

  const HANDS = {
    gourd: (p, kit) => kit.build().put(kit.mat("gloss", p.a), ball(0.25), [0, -0.18, 0]).put(kit.mat("gloss", p.a), ball(0.16), [0, 0.13, 0]).put(kit.mat("metal", p.b), ringOf(0.1, 0.03), [0, 0.01, 0], [PI / 2, 0, 0]).put(kit.mat("metal", p.b), rod(0.05, 0.06, 0.12, 12), [0, 0.32, 0]).put(kit.mat("glow", p.b), taper([[0.1, 0, 0.05], [0.28, -0.1, 0.1], [0.3, -0.36, 0.08]], () => 0.016, 10, 5)).done(),
    ladle: (p, kit) => kit.build().put(kit.mat("metal", p.a), new THREE.SphereGeometry(0.21, 20, 12, 0, TAU, PI * 0.5, PI * 0.5), [0, -0.3, 0]).put(kit.mat("metal", p.a), taper([[0.18, -0.3, 0], [0.24, 0, 0], [0.12, 0.42, 0], [0.24, 0.56, 0]], () => 0.034, 18, 8)).put(kit.mat("glow", p.b), rod(0.19, 0.19, 0.01, 20), [0, -0.31, 0]).done(),
    mic: (p, kit) => kit.build().put(kit.mat("metal", p.a), ball(0.17), [0, 0.3, 0]).put(kit.mat("gloss", p.b), rod(0.095, 0.06, 0.62, 16), [0, -0.08, 0]).put(kit.mat("metal", p.a), ringOf(0.1, 0.026), [0, 0.2, 0], [PI / 2, 0, 0]).put(kit.mat("glow", 0xfe2c55), box(0.035, 0.09, 0.02), [0, 0.02, 0.09]).done(),
    magnifier: (p, kit) => kit.build().put(kit.mat("metal", p.a), ringOf(0.25, 0.035), [0, 0.2, 0]).put(kit.mat("glass", p.b), new THREE.CircleGeometry(0.24, 28), [0, 0.2, 0]).put(kit.mat("matte", 0x78350f), rod(0.045, 0.055, 0.44, 12), [0.17, -0.2, 0], [0, 0, 0.62]).done(),
    wand: (p, kit) => kit.build().put(kit.mat("matte", p.a), rod(0.018, 0.045, 0.86, 10), [0, 0, 0]).put(kit.mat("metal", p.b), ringOf(0.048, 0.016), [0, -0.22, 0], [PI / 2, 0, 0]).put(kit.mat("glow", p.b), solid(starShape(0.13, 0.03, 4), 0.02, 0), [0, 0.5, 0]).done(),
    trophy: (p, kit) => kit.build().put(kit.mat("metal", p.a), new THREE.SphereGeometry(0.24, 24, 12, 0, TAU, PI * 0.45, PI * 0.55), [0, 0.22, 0], [0, 0, 0], [1, 1.25, 1]).put(kit.mat("metal", p.a), rod(0.045, 0.07, 0.18, 12), [0, -0.14, 0]).put(kit.mat("matte", 0x3f2a14), box(0.32, 0.1, 0.32), [0, -0.27, 0])
      .both(kit.mat("metal", p.a), () => new THREE.TorusGeometry(0.11, 0.026, 8, 20, PI * 1.2), [0.24, 0.13, 0], [0, 0, -PI * 0.6]).put(kit.mat("glow", p.b), solid(starShape(0.09, 0.04), 0.02, 0), [0, 0.1, 0.25]).done(),
    compass: (p, kit) => kit.build().put(kit.mat("metal", p.a), rod(0.27, 0.27, 0.08, 30), [0, 0, 0], [PI / 2, 0, 0]).put(kit.mat("matte", 0xfffbeb), rod(0.22, 0.22, 0.09, 30), [0, 0, 0.003], [PI / 2, 0, 0]).put(kit.mat("gloss", p.b), solid(shapeOf([[-0.045, 0], [0, 0.19], [0.045, 0]]), 0.02, 0), [0, 0, 0.06], [0, 0, -0.5])
      .put(kit.mat("gloss", 0x334155), solid(shapeOf([[-0.045, 0], [0, -0.19], [0.045, 0]]), 0.02, 0), [0, 0, 0.06], [0, 0, -0.5]).put(kit.mat("metal", p.a), ringOf(0.07, 0.02), [0, 0.34, 0]).done(),
    katana: (p, kit) => kit.build().put(kit.mat("metal", p.b), taper([[0, -0.1, 0], [0.03, 0.4, 0], [0.12, 0.9, 0], [0.26, 1.25, 0]], (u) => 0.036 * (1 - Math.pow(u, 6)) + 0.004, 24, 4)).put(kit.mat("glow", p.a), taper([[-0.035, -0.08, 0], [-0.005, 0.4, 0], [0.085, 0.9, 0], [0.24, 1.24, 0]], () => 0.013, 24, 5))
      .put(kit.mat("metal", p.a), rod(0.1, 0.1, 0.03, 20), [0, -0.12, 0]).put(kit.mat("matte", 0x111827), rod(0.036, 0.036, 0.4, 10), [0, -0.33, 0]).done(),
    shield: (p, kit) => kit.build().put(kit.mat("crystal", p.a), rod(0.46, 0.46, 0.06, 6), [0, 0, 0], [PI / 2, 0, 0]).put(kit.mat("metal", p.a), new THREE.TorusGeometry(0.46, 0.035, 8, 6)).put(kit.mat("glow", p.b), box(0.17, 0.14, 0.05), [0, -0.05, 0.04]).put(kit.mat("glow", p.b), new THREE.TorusGeometry(0.06, 0.018, 8, 18, PI), [0, 0.02, 0.04]).done(),
    cauldron: (p, kit) => kit.build().put(kit.mat("metal", p.a), new THREE.SphereGeometry(0.31, 24, 16, 0, TAU, PI * 0.25, PI * 0.75)).put(kit.mat("metal", p.a), ringOf(0.225, 0.04), [0, 0.22, 0], [PI / 2, 0, 0]).put(kit.mat("glow", p.b), rod(0.2, 0.2, 0.01, 22), [0, 0.2, 0])
      .both(kit.mat("metal", p.a), () => new THREE.TorusGeometry(0.075, 0.024, 8, 16), [0.33, 0.06, 0]).both(kit.mat("metal", p.a), () => spike(0.05, 0.2, 8), [0.18, -0.32, 0.1], [PI, 0, 0]).put(kit.mat("light", p.b, "flame"), flat(leaf(0.4, 0.15, 0.35)), [0, 0.2, 0]).done(),
    heartframe(p, kit) { const frame = new THREE.Shape(), hole = new THREE.Path(); frame.absarc(0, 0, 0.34, 0, TAU); hole.absarc(0, 0, 0.27, 0, TAU, true); frame.holes.push(hole);
      const work = kit.build().put(kit.mat("metal", p.b), solid(frame, 0.06, 0.02)).put(kit.mat("matte", 0xfff7ed), new THREE.CircleGeometry(0.27, 30), [0, 0, -0.01]); const heart = solid(LUMI.heartShape(), 0.06, 0.02); heart.scale(1.5, 1.5, 1.2); return work.put(kit.mat("gloss", p.a), heart, [0, 0, 0.03]).done(); },
    shuriken: (p, kit) => kit.build().put(kit.mat("metal", p.b), solid(starShape(0.34, 0.1, 4), 0.03, 0.01)).put(kit.mat("glow", p.a), ringOf(0.075, 0.02), [0, 0, 0.02]).put(kit.mat("glow", p.a), solid(starShape(0.2, 0.05, 4), 0.045, 0)).done(),
    teacup: (p, kit) => kit.build().put(kit.mat("glass", p.a), rod(0.22, 0.16, 0.5, 26)).put(kit.mat("gloss", p.b), rod(0.195, 0.15, 0.36, 26), [0, -0.05, 0]).put(kit.mat("gloss", p.a), ringOf(0.22, 0.026), [0, 0.25, 0], [PI / 2, 0, 0]).put(kit.mat("gloss", 0x111827), rod(0.03, 0.03, 0.62, 10), [0.06, 0.24, 0], [0, 0, -0.2])
      .put(kit.mat("gloss", 0x1c0f08), ball(0.045, 10), [-0.08, -0.17, 0.12]).put(kit.mat("gloss", 0x1c0f08), ball(0.045, 10), [0.03, -0.19, 0.14]).put(kit.mat("gloss", 0x1c0f08), ball(0.045, 10), [0.1, -0.13, 0.12]).done(),
    fists: (p, kit) => { const work = kit.build().put(kit.mat("gloss", p.a), ball(0.22), [0, 0, 0], [0, 0, 0], [1, 0.95, 1.1]).put(kit.mat("metal", p.b), ringOf(0.19, 0.045), [0, -0.05, -0.17]); range(3).forEach((i) => work.put(kit.mat("metal", p.b), ball(0.062, 10), [-0.12 + i * 0.12, 0.07, 0.2])); range(4).forEach((i) => work.put(kit.mat("light", i % 2 ? p.a : p.b, "flame"), flat(leaf(0.42, 0.12, 0.3)), [-0.1 + i * 0.07, 0.08, -0.04 * i], [0, 0, 0.3 - i * 0.2])); return work.done(); },
  };
  function hand(p, kit) {
    const group = new THREE.Group();
    if (p.s === "equalizer") {  // bars that dance in a half circle in front of the feet
      const bars = range(9).map((i) => { const bar = kit.build().put(kit.mat("glow", i % 2 ? p.b : p.a), box(0.11, 1, 0.05)).done(), a = (i / 8 * 2 - 1) * 1.05; bar.position.set(Math.sin(a) * 1.42, -1.12, Math.cos(a) * 1.0); bar.rotation.y = a; group.add(bar); return bar; });
      return wrap(group, { space: "orbit", update(t) { bars.forEach((bar, i) => { const h = 0.12 + 0.34 * Math.abs(Math.sin(t * 5.2 + i * 1.3) * Math.sin(t * 2.7 + i * 0.7)); bar.scale.y = h; bar.position.y = -1.34 + h / 2; }); } });
    }
    const n = p.n || 1, things = range(n).map((i) => { const thing = HANDS[p.s](p, kit); group.add(thing); return thing; });
    const long = p.s === "katana";
    return wrap(group, { space: "orbit", side: true, update(t) {
      things.forEach((thing, i) => {
        const side = i % 2 ? 1 : -1;
        thing.position.set(side * (long ? 1.18 : 1.46), (long ? -0.62 : -0.3) + Math.sin(t * 1.9 + i * 2) * 0.07, long ? -0.35 : 0.52);
        if (long) thing.scale.setScalar(1.35);
        thing.rotation.set(0, p.s === "shuriken" ? 0.4 * side : side * -0.3 + Math.sin(t * 0.9 + i) * 0.25, p.s === "shuriken" ? t * 6 : long ? 0.34 : side * 0.16 + Math.sin(t * 1.4 + i) * 0.06);
      });
    } });
  }

  const TYPES = { horns, ears, wings, tails, cape: (p, kit) => CAPE[p.s](p, kit), head, pads, back, face, orbit, hand, chest, ride };
  const STYLES = { horns: HORNS, ears: EARS, wings: WINGS, tails: TAILS, cape: CAPE, head: HEAD, pads: PADS, back: BACKS, face: FACES, orbit: ORBITS, hand: { ...HANDS, equalizer: 1 }, chest: CHESTS, ride: RIDES };

  /** Everything one form carries. ``uniforms`` say where the face is, so nothing in front of it stays visible. */
  function createOutfit(parts, mascot, cosmos) {
    const kit = LUMI.createKit(), worn = [], hidden = new Set(), under = new THREE.Group(), around = new THREE.Group(), on = new THREE.Group();
    let screen = false;
    kit.face(cosmos ? cosmos.uniforms : null);
    kit.ink.copy(mascot.body.outline.material.uniforms.uColor.value);
    under.position.y = -1.42;
    for (const part of parts) {
      const p = { s: part.s, a: LUMI.hexOf(part.a, 0xfac10a), b: LUMI.hexOf(part.b, LUMI.hexOf(part.a, 0xffffff)), n: part.n };
      const thing = TYPES[part.t](p, kit);
      (thing.space === "under" ? under : thing.space === "orbit" ? around : on).add(thing.group);
      if (!thing.hold) thing.hold = thing.group.position.toArray();
      for (const name of thing.hides || []) hidden.add(name);
      if (thing.screen) screen = true;
      worn.push(thing);
    }
    mascot.rig.add(on);
    mascot.world.add(under, around);
    for (const name of ["crown", "headset", "badge", "engine"]) mascot[name].visible = !hidden.has(name);
    mascot.face.onScreen(screen);
    const shift = new THREE.Vector3();
    let clock = 0;
    return {
      group: on, under, around, winged: parts.some((part) => part.t === "wings"),
      /** A mount of its own replaces the ride that belongs to the form. */
      showRide(on2) { under.visible = on2; },
      update(dt, pose, breath) {
        clock += dt * (0.4 + 0.6 * Math.min(1.8, pose.orbit));
        kit.now.value += dt;
        for (const thing of worn) {
          if (thing.at) { mascot.body.shift(thing.at, shift); thing.group.position.set(thing.hold[0] + shift.x, thing.hold[1] + shift.y, thing.hold[2] + shift.z); }
          if (thing.arms) thing.arms(mascot.body);
          if (thing.flap !== undefined) thing.flap = 0.6 + pose.arms * 3;
          if (thing.update) thing.update(clock, breath);
        }
        const at = mascot.rig.position;
        around.position.set(at.x * 0.6, at.y * 0.55, 0);
        under.position.set(at.x, -1.4 + at.y * 0.9, 0);
        under.rotation.z = mascot.rig.rotation.z * 0.5;
      },
      dispose() {
        for (const group of [on, under, around]) LUMI.dropGroup(group);
        for (const name of ["crown", "headset", "badge", "engine"]) mascot[name].visible = true;
        mascot.face.onScreen(false);
        kit.dispose();
      },
    };
  }

  Object.assign(LUMI, { createOutfit, RIDES, PART_STYLES: Object.fromEntries(Object.entries(STYLES).map(([name, table]) => [name, Object.keys(table)])) });
})(typeof window === "undefined" ? globalThis : window);
