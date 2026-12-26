/* The arsenal: eighteen weapons of six systems that float beside LUMI, and the five mounts under it.
   Blades, scythes and staffs point along +y, cannons and bows shoot along +x, shields look along +z. */
(function (root) {
  "use strict";

  const LUMI = (root.LUMI = root.LUMI || {});
  const { taper, shapeOf, solid, flat, starShape, leaf, ringOf, gemOf, ball, rod, box, spike, TAU } = LUMI.SHAPES;
  const PI = Math.PI;
  const range = (n) => Array.from({ length: n }, (_, i) => i);
  const rise = (from, to, x) => { const k = Math.min(1, Math.max(0, (x - from) / (to - from))); return k * k * (3 - 2 * k); };
  const X = new THREE.Vector3(1, 0, 0), Y = new THREE.Vector3(0, 1, 0), Z = new THREE.Vector3(0, 0, 1);

  // --- The eighteen weapons. ``c`` = body, trim, light ----------------------------------------------------------------

  const grip = (work, kit, c, y = -0.2, length = 0.4) => {
    work.put(kit.mat("matte", c[1]), rod(0.05, 0.05, length, 12), [0, y, 0]);
    range(4).forEach((i) => work.put(kit.mat("metal", c[0]), ringOf(0.052, 0.012), [0, y - length * 0.36 + i * length * 0.24, 0], [PI / 2, 0, 0]));
    return work;
  };
  const BUILD = {
    blade_locket(kit, c) {
      const work = grip(kit.build(), kit, c).put(kit.mat("metal", 0xfff7e0), solid(shapeOf([[-0.12, 0.08], [-0.135, 1.05], [0, 1.5], [0.135, 1.05], [0.12, 0.08]]), 0.03, 0.025)).put(kit.mat("glow", c[0]), solid(shapeOf([[-0.03, 0.16], [0, 1.32], [0.03, 0.16]]), 0.1, 0));
      const heart = solid(LUMI.heartShape(), 0.09, 0.03);
      heart.scale(1.5, 1.5, 1);
      return { group: work.put(kit.mat("gloss", c[1]), heart, [0, 0.06, 0]).both(kit.mat("metal", c[0]), () => solid(leaf(0.4, 0.09), 0.05, 0.015), [0.1, 0.05, 0], [0, 0, -1.25]).put(kit.mat("crystal", c[1]), gemOf(0.075), [0, -0.46, 0]).done(), spine: [0.1, 1.45], wide: 0.2 };
    },
    blade_azure(kit, c) {
      const work = grip(kit.build(), kit, c, -0.22, 0.46).put(kit.mat("crystal", c[0]), solid(shapeOf([[-0.075, 0.06], [-0.085, 1.3], [0, 1.68], [0.085, 1.3], [0.075, 0.06]]), 0.03, 0.02)).put(kit.mat("glow", c[2]), solid(shapeOf([[-0.018, 0.1], [0, 1.56], [0.018, 0.1]]), 0.09, 0))
        .put(kit.mat("metal", c[1]), solid(shapeOf([[-0.28, 0.1], [-0.2, 0, 0, -0.03], [0.2, 0, 0.28, 0.1], [0.14, 0.04, 0, 0.08], [-0.14, 0.04, -0.28, 0.1]]), 0.07, 0.02)).put(kit.mat("crystal", c[1]), ball(0.06), [0, 0.03, 0.06]);
      range(3).forEach((i) => work.put(kit.mat("veil", c[1], "tail"), solid(leaf(0.5 - i * 0.08, 0.035), 0.01, 0), [0, -0.46, 0], [0, 0, PI + (i - 1) * 0.28]));
      return { group: work.done(), spine: [0.1, 1.6], wide: 0.16 };
    },
    blade_blood(kit, c) {
      const edge = [[-0.1, 0.05], [-0.2, 0.3], [-0.12, 0.36], [-0.22, 0.66], [-0.13, 0.72], [-0.2, 1.04], [-0.1, 1.1], [0.02, 1.62], [0.16, 1.02], [0.1, 0.94], [0.2, 0.7], [0.12, 0.6], [0.2, 0.34], [0.1, 0.05]];
      const work = grip(kit.build(), kit, c).put(kit.mat("gloss", c[1]), solid(shapeOf(edge), 0.05, 0.02)).put(kit.mat("glow", c[0]), solid(shapeOf([[-0.045, 0.1], [-0.07, 0.6], [0.02, 1.42], [0.06, 0.6], [0.045, 0.1]]), 0.1, 0));
      return { group: work.both(kit.mat("gloss", c[1]), () => taper([[0.05, 0.02, 0], [0.26, 0.02, 0], [0.38, 0.16, 0], [0.34, 0.34, 0]], (u) => 0.055 * (1 - u) + 0.008, 14, 8), [0, 0, 0]).put(kit.mat("glow", c[2]), ball(0.075), [0, 0.03, 0.05]).put(kit.mat("gloss", c[1]), spike(0.07, 0.2, 6), [0, -0.5, 0], [PI, 0, 0]).done(), spine: [0.1, 1.55], wide: 0.24 };
    },
    cannon_vietqr(kit, c) {
      const work = tube(kit, c, 0.19, 0.95).put(kit.mat("glow", c[2]), ringOf(0.2, 0.03), [0.62, 0, 0], [0, PI / 2, 0]).put(kit.mat("glow", c[2]), ringOf(0.2, 0.022), [0.36, 0, 0], [0, PI / 2, 0]).put(kit.mat("matte", 0xffffff), box(0.3, 0.3, 0.03), [0, 0.02, 0.2]);
      [[-0.1, 0.12], [0.1, 0.12], [-0.1, -0.08]].forEach(([x, y]) => work.put(kit.mat("matte", c[1]), box(0.08, 0.08, 0.04), [x, y, 0.2]));
      [[0, 0.03], [0.05, -0.03], [0.1, -0.1], [0, -0.1], [0.1, 0.01], [0, 0.13]].forEach(([x, y]) => work.put(kit.mat("matte", c[1]), box(0.04, 0.04, 0.04), [x, y, 0.2]));
      return { group: work.done(), tip: 0.72 };
    },
    cannon_railgun(kit, c) {
      const work = kit.build().put(kit.mat("gloss", c[1]), box(0.52, 0.32, 0.32), [-0.24, 0, 0]).put(kit.mat("gloss", c[0]), box(0.24, 0.38, 0.38), [-0.36, 0, 0]);
      for (const y of [-0.12, 0.12]) work.put(kit.mat("metal", c[0]), box(1.1, 0.08, 0.16), [0.42, y, 0]);
      range(5).forEach((i) => work.put(kit.mat("glow", c[2]), box(0.035, 0.3, 0.2), [0.08 + i * 0.2, 0, 0]));
      return { group: work.put(kit.mat("light", c[2]), rod(0.035, 0.035, 1.05, 8), [0.42, 0, 0], [0, 0, PI / 2]).done(), tip: 1.0 };
    },
    cannon_omega(kit, c) {
      const work = tube(kit, [c[1], c[1], c[2]], 0.24, 0.9).put(kit.mat("metal", c[0]), rod(0.34, 0.23, 0.26, 20), [0.6, 0, 0], [0, 0, -PI / 2]).put(kit.mat("glow", c[2]), rod(0.2, 0.2, 0.02, 20), [0.74, 0, 0], [0, 0, PI / 2]);
      range(3).forEach((i) => work.put(kit.mat("glow", c[0]), ringOf(0.25, 0.024), [0.28 - i * 0.2, 0, 0], [0, PI / 2, 0]));
      range(6).forEach((i) => { const a = i / 6 * TAU; work.put(kit.mat("metal", c[0]), spike(0.055, 0.26, 6), [0.8, Math.cos(a) * 0.28, Math.sin(a) * 0.28], [0, 0, -PI / 2]); });
      return { group: work.put(kit.mat("metal", c[0]), solid(shapeOf([[-0.4, 0.2], [-0.1, 0.5], [0.1, 0.2]]), 0.05, 0.015)).done(), tip: 0.84 };
    },
    reaper_spear(kit, c) {
      const work = pole(kit, c, 1.9).put(kit.mat("metal", 0xffffff), solid(shapeOf([[0, 0.9], [0.15, 1.16, 0.12, 1.24], [0.06, 1.5, 0, 1.72], [-0.06, 1.5, -0.12, 1.24], [-0.15, 1.16, 0, 0.9]]), 0.04, 0.025)).put(kit.mat("glow", c[1]), solid(shapeOf([[0, 1.0], [0.035, 1.22], [0, 1.56], [-0.035, 1.22]]), 0.11, 0)).put(kit.mat("metal", c[1]), ringOf(0.075, 0.035), [0, 0.9, 0], [PI / 2, 0, 0]);
      range(6).forEach((i) => work.put(kit.mat("veil", c[1], "tail"), solid(leaf(0.4, 0.04), 0.01, 0), [0, 0.86, 0], [0, i / 6 * TAU, PI - 0.42]));
      return { group: work.done(), spine: [0.9, 1.65], wide: 0.2 };
    },
    reaper_death(kit, c) {
      const crescent = shapeOf([[0.02, 1.02], [-0.5, 1.22, -1.06, 0.98, -1.24, 0.42], [-0.9, 0.78, -0.46, 0.86, 0.02, 0.76]]);
      return { group: pole(kit, c, 2.1).put(kit.mat("gloss", c[1]), solid(crescent, 0.05, 0.02)).put(kit.mat("glow", c[0]), taper([[0.0, 0.82, 0.05], [-0.42, 0.9, 0.05], [-0.88, 0.8, 0.05], [-1.2, 0.46, 0.05]], () => 0.022, 24, 6)).put(kit.mat("gloss", c[1]), ball(0.14), [0.02, 0.92, 0]).both(kit.mat("glow", c[2]), () => ball(0.032, 10), [0.055, 0.95, 0.12])
        .put(kit.mat("gloss", c[1]), spike(0.08, 0.32, 6), [0.02, 1.2, 0]).put(kit.mat("light", c[0], "flame"), flat(leaf(0.5, 0.16, 0.3)), [0.06, 0.95, -0.04], [0, 0, -0.7]).done(), spine: [0.3, 1.1], wide: 0.7 };
    },
    reaper_dragon(kit, c) {
      const work = pole(kit, [c[1], c[0], c[2]], 2.0).put(kit.mat("metal", c[1]), solid(shapeOf([[0, 0.86], [0.11, 1.2], [0, 1.74], [-0.11, 1.2]]), 0.05, 0.02)).put(kit.mat("glow", c[2]), solid(shapeOf([[0, 0.96], [0.03, 1.2], [0, 1.58], [-0.03, 1.2]]), 0.1, 0));
      for (const side of [-1, 1]) work.put(kit.mat("gloss", c[0]), solid(shapeOf([[side * 0.12, 1.16], [side * 0.6, 1.42, side * 0.62, 0.6, side * 0.12, 0.82], [side * 0.36, 0.86, side * 0.34, 1.12, side * 0.12, 1.16]]), 0.05, 0.018)).put(kit.mat("light", c[2], "flame"), flat(leaf(0.44, 0.15, 0.3)), [side * 0.3, 1.0, -0.03], [0, 0, side * -0.95]);
      const coil = range(30).map((i) => [Math.cos(i * 0.62) * 0.085, -0.8 + i * 0.054, Math.sin(i * 0.62) * 0.085]);
      return { group: work.put(kit.mat("gloss", c[0]), taper(coil, (u) => 0.022 + 0.022 * u, 110, 6)).done(), spine: [0.6, 1.65], wide: 0.45 };
    },
    staff_tesseract(kit, c) {
      const group = pole(kit, c, 1.7).both(kit.mat("metal", c[1]), () => taper([[0.02, 0.78, 0], [0.26, 0.9, 0], [0.34, 1.16, 0], [0.2, 1.4, 0]], (u) => 0.04 * (1 - u) + 0.012, 16, 7), [0, 0, 0]).done();
      const cube = LUMI.hyperCube(kit.mat("glow", c[0]), kit.mat("glow", c[1]));
      cube.group.scale.setScalar(0.2);
      cube.group.position.y = 1.14;
      group.add(cube.group);
      const core = kit.build().put(kit.mat("crystal", c[2]), gemOf(0.1)).done();
      core.position.y = 1.14;
      group.add(core);
      return { group, spine: [0.85, 1.4], wide: 0.32, update(t) { cube.update(t * 1.2); core.rotation.y = t * 2; } };
    },
    staff_nebula(kit, c) {
      const group = pole(kit, c, 1.7).both(kit.mat("gloss", c[1]), () => taper([[0.02, 0.76, 0], [0.3, 0.86, 0], [0.36, 1.2, 0], [0.12, 1.5, 0]], (u) => 0.05 * (1 - u) + 0.012, 18, 7), [0, 0, 0]).put(kit.mat("glow", c[0]), ball(0.17, 22), [0, 1.12, 0]).put(kit.mat("light", c[2]), ball(0.225, 22), [0, 1.12, 0]).done();
      const rings = [c[2], c[0]].map((color, i) => { const ring = kit.build().put(kit.mat("glow", color), ringOf(0.34 + i * 0.08, 0.013)).done(); ring.position.y = 1.12; group.add(ring); return ring; });
      return { group, spine: [0.85, 1.4], wide: 0.32, update(t) { rings[0].rotation.set(1.1, t * 1.6, 0); rings[1].rotation.set(-0.8, -t * 1.2, 0.5); } };
    },
    staff_yinyang(kit, c) {
      const half = (side) => { const s = new THREE.Shape(); s.absarc(0, 0, 0.3, side > 0 ? -PI / 2 : PI / 2, side > 0 ? PI / 2 : PI * 1.5, false); s.absarc(0, side > 0 ? 0.15 : -0.15, 0.15, side > 0 ? PI / 2 : PI * 1.5, side > 0 ? PI * 1.5 : PI / 2, side < 0); s.absarc(0, side > 0 ? -0.15 : 0.15, 0.15, side > 0 ? PI / 2 : PI * 1.5, side > 0 ? -PI / 2 : PI / 2, side > 0); return s; };
      const group = pole(kit, [c[2], c[1], c[2]], 1.7).done(), wheel = kit.build().put(kit.mat("matte", c[0]), solid(half(1), 0.07, 0.008)).put(kit.mat("matte", c[1]), solid(half(-1), 0.07, 0.008)).put(kit.mat("metal", c[2]), ringOf(0.34, 0.04));
      for (const z of [-0.045, 0.045]) wheel.put(kit.mat("matte", c[1]), rod(0.045, 0.045, 0.02, 14), [0, -0.15, z], [PI / 2, 0, 0]).put(kit.mat("matte", c[0]), rod(0.045, 0.045, 0.02, 14), [0, 0.15, z], [PI / 2, 0, 0]);
      range(8).forEach((i) => { const a = i / 8 * TAU; wheel.put(kit.mat("glow", c[2]), i % 2 ? box(0.05, 0.11, 0.04) : gemOf(0.06), [Math.cos(a) * 0.45, Math.sin(a) * 0.45, 0], [0, 0, a - PI / 2]); });
      const disc = wheel.done();
      disc.position.y = 1.16;
      group.add(disc);
      return { group, spine: [0.8, 1.55], wide: 0.44, update(t) { disc.rotation.z = t * 1.5; } };
    },
    bow_frost(kit, c) {
      const work = limbs(kit, c, 0.85, 0.42, "crystal").put(kit.mat("metal", c[1]), box(0.86, 0.1, 0.12), [-0.06, 0, 0]).put(kit.mat("gloss", c[0]), box(0.2, 0.24, 0.1), [-0.32, -0.12, 0]);
      for (const side of [-1, 1]) range(3).forEach((i) => work.put(kit.mat("crystal", i % 2 ? c[1] : c[0]), gemOf(0.075), [0.32 - i * 0.12, side * (0.3 + i * 0.2), 0], [0, 0, side * (0.7 + i * 0.2)], [0.7, 2.4 - i * 0.3, 0.7]));
      return strung(kit, c, work.done(), 0.85);
    },
    bow_thunder(kit, c) {
      const work = limbs(kit, c, 0.95, 0.4, "metal");
      for (const side of [-1, 1]) work.put(kit.mat("glow", c[2]), solid(shapeOf([[0.3, 0.1], [0.56, 0.34], [0.4, 0.38], [0.5, 0.72], [0.18, 0.44], [0.32, 0.4]]), 0.03, 0), [0, 0, 0], [side < 0 ? PI : 0, 0, 0]);
      return strung(kit, c, work.done(), 0.95);
    },
    bow_phoenix(kit, c) {
      const work = limbs(kit, c, 0.98, 0.42, "metal");
      for (const side of [-1, 1]) range(5).forEach((i) => work.put(kit.mat("light", i % 2 ? c[1] : c[0], "flame"), flat(leaf(0.62 - i * 0.07, 0.11, 0.4)), [0.36 - i * 0.05, side * (0.12 + i * 0.19), -0.01 * i], [0, 0, side < 0 ? -1.9 + i * -0.18 : -1.24 + i * 0.18]));
      return strung(kit, c, work.put(kit.mat("crystal", c[1]), gemOf(0.11), [0.4, 0, 0.03]).done(), 0.98);
    },
    aegis_bento(kit, c) {
      const shield = shapeOf([[-0.46, 0.44], [-0.46, 0.52, -0.38, 0.52], [0.38, 0.52], [0.46, 0.52, 0.46, 0.44], [0.46, -0.06], [0.42, -0.42, 0, -0.66], [-0.42, -0.42, -0.46, -0.06], [-0.46, 0.44]]);
      const work = kit.build().put(kit.mat("gloss", c[0]), solid(shield, 0.1, 0.04));
      [[-0.2, 0.28, 0.36, 0.3, c[1]], [0.22, 0.34, 0.3, 0.18, c[2]], [0.22, 0.1, 0.3, 0.2, 0xf0315f], [-0.2, -0.1, 0.36, 0.34, 0x34d399], [0.18, -0.2, 0.24, 0.26, c[1]]].forEach(([x, y, w, h, color]) => work.put(kit.mat("gloss", color), box(w, h, 0.05), [x, y, 0.1]));
      return { group: work.put(kit.mat("glow", 0xffffff), solid(starShape(0.1, 0.044), 0.02, 0), [-0.2, 0.28, 0.14]).done(), face: true, wide: 0.6 };
    },
    aegis_seal(kit, c) {
      const work = kit.build().put(kit.mat("metal", c[0]), box(0.72, 0.3, 0.72), [0, -0.24, 0]).put(kit.mat("matte", c[1]), box(0.66, 0.06, 0.66), [0, -0.42, 0]).put(kit.mat("metal", c[0]), box(0.56, 0.1, 0.56), [0, -0.05, 0]);
      const coil = range(20).map((i) => { const a = i * 0.68, r = 0.23 - i * 0.004; return [Math.cos(a) * r, 0.03 + i * 0.018, Math.sin(a) * r]; });
      work.put(kit.mat("gloss", c[1]), taper(coil, (u) => 0.035 + 0.045 * u, 70, 9)).put(kit.mat("gloss", c[1]), ball(0.13), [0.12, 0.46, 0.14], [0, 0, 0], [1, 0.85, 1.25]);
      return { group: work.both(kit.mat("metal", c[0]), () => spike(0.03, 0.2, 7), [0.05, 0.6, 0.06], [-0.7, 0, 0]).both(kit.mat("glow", c[2]), () => ball(0.026, 8), [0.06, 0.5, 0.28]).put(kit.mat("glow", c[2]), box(0.36, 0.04, 0.02), [0, -0.18, 0.37]).put(kit.mat("glow", c[2]), box(0.04, 0.2, 0.02), [0, -0.24, 0.37]).put(kit.mat("glow", c[2]), box(0.24, 0.035, 0.02), [0, -0.31, 0.37]).done(), face: true, wide: 0.55 };
    },
    aegis_bagua(kit, c) {
      const work = kit.build().put(kit.mat("metal", c[0]), rod(0.62, 0.62, 0.09, 8), [0, 0, 0], [PI / 2, PI / 8, 0]).put(kit.mat("matte", c[1]), rod(0.54, 0.54, 0.11, 8), [0, 0, 0], [PI / 2, PI / 8, 0]).put(kit.mat("glow", c[2]), rod(0.23, 0.23, 0.13, 28), [0, 0, 0], [PI / 2, 0, 0]).put(kit.mat("metal", c[2]), ringOf(0.25, 0.026), [0, 0, 0.06]);
      const signs = [[1, 1, 1], [0, 1, 1], [1, 0, 1], [0, 0, 1], [0, 0, 0], [1, 0, 0], [0, 1, 0], [1, 1, 0]];
      signs.forEach((lines, i) => { const a = i / 8 * TAU; lines.forEach((full, k) => { const r = 0.33 + k * 0.065; for (const part of full ? [0] : [-0.055, 0.055]) work.put(kit.mat("glow", c[2]), box(full ? 0.18 : 0.07, 0.026, 0.02), [Math.cos(a) * r - Math.sin(a) * part, Math.sin(a) * r + Math.cos(a) * part, 0.065], [0, 0, a + PI / 2]); }); });
      return { group: work.done(), face: true, wide: 0.62 };
    },
  };
  function tube(kit, c, radius, length) {
    return kit.build().put(kit.mat("gloss", c[0]), rod(radius, radius, length, 22), [0.1, 0, 0], [0, 0, PI / 2]).put(kit.mat("gloss", c[1]), ball(radius * 1.12, 20), [-0.4, 0, 0]).put(kit.mat("matte", 0x0b1020), rod(radius * 0.7, radius * 0.7, 0.04, 20), [length / 2 + 0.1, 0, 0], [0, 0, PI / 2])
      .put(kit.mat("gloss", c[1]), box(0.3, 0.12, radius * 1.5), [-0.12, -radius * 1.05, 0]);
  }
  function pole(kit, c, length) {
    const work = kit.build().put(kit.mat("gloss", c[1]), rod(0.038, 0.038, length, 10)).put(kit.mat("metal", c[0]), spike(0.055, 0.18, 8), [0, -length / 2 - 0.07, 0], [PI, 0, 0]);
    range(3).forEach((i) => work.put(kit.mat("metal", c[0]), ringOf(0.043, 0.016), [0, -0.5 + i * 0.5, 0], [PI / 2, 0, 0]));
    return work;
  }
  const limbs = (kit, c, tall, deep, material) => {
    const work = kit.build().put(kit.mat("matte", c[1]), rod(0.055, 0.055, 0.3, 12), [deep, 0, 0]);
    for (const side of [-1, 1]) work.put(kit.mat(material, c[0]), taper([[deep, side * 0.08, 0], [deep + 0.05, side * tall * 0.45, 0], [deep * 0.35, side * tall * 0.86, 0], [deep * 0.02, side * tall, 0], [deep * 0.14, side * tall * 1.12, 0]], (u) => 0.052 * (1 - u) + 0.014, 24, 8));
    return work;
  };
  /** The string and the arrow of light. ``pull`` goes from 0 to 1. */
  function strung(kit, c, group, tall) {
    const line = new THREE.BufferGeometry();
    line.setAttribute("position", new THREE.Float32BufferAttribute([0, tall, 0, 0, 0, 0, 0, -tall, 0], 3));
    group.add(new THREE.Line(line, kit.keep("string", new THREE.LineBasicMaterial({ color: LUMI.vivid(c[2]) }))));
    const arrow = kit.build().put(kit.mat("glow", c[2]), rod(0.014, 0.014, 0.9, 6), [0.42, 0, 0], [0, 0, PI / 2]).put(kit.mat("glow", c[0]), spike(0.055, 0.18, 6), [0.94, 0, 0], [0, 0, -PI / 2]).done();
    group.add(arrow);
    return { group, tip: 0.6, limbs: tall, wide: 0.5, pull(k, loaded) {
      line.attributes.position.setX(1, -0.42 * k);
      line.attributes.position.needsUpdate = true;
      arrow.visible = loaded;
      arrow.position.x = -0.42 * k;
    } };
  }

  // --- The forge shows: +7 glows, +10 crackles, +12 burns, +15 does everything ---------------------------------------

  function tempered(kit, group, made, level, color) {
    const [from, to] = made.spine || (made.limbs ? [-made.limbs, made.limbs] : [-0.45, 0.45]), wide = made.wide || 0.3, long = !made.tip || Boolean(made.limbs);
    const middle = (from + to) / 2, updates = [];
    if (level >= 7) {
      const glow = new THREE.Sprite(kit.keep("halo", new THREE.SpriteMaterial({ map: LUMI.glowTexture(), color: LUMI.vivid(color), transparent: true, opacity: 0.55, depthWrite: false })));
      glow.position.set(0, long ? middle : 0, -0.12);
      glow.scale.set(level >= 15 ? 2.1 : 1.6, (to - from) * (level >= 15 ? 2 : 1.7), 1);
      glow.renderOrder = -1;
      group.add(glow);
      updates.push((t) => { glow.material.opacity = 0.42 + 0.16 * Math.sin(t * 3); });
    }
    if (level >= 10) {
      const POINTS = 9, STRANDS = 3, place = new Float32Array(POINTS * STRANDS * 6), geometry = new THREE.BufferGeometry();
      geometry.setAttribute("position", new THREE.BufferAttribute(place, 3));
      const bolts = new THREE.LineSegments(geometry, kit.keep("bolts", new THREE.LineBasicMaterial({ color: LUMI.vivid(level >= 15 ? 0xffffff : color), transparent: true, opacity: 0.95, depthWrite: false })));
      bolts.frustumCulled = false;
      group.add(bolts);
      let due = 0;
      updates.push((t) => {
        if (t < due) return;
        due = t + 0.07;
        for (let s = 0, k = 0; s < STRANDS; s++) {
          const spin = Math.random() * TAU;
          let last = null;
          for (let i = 0; i <= POINTS; i++) {
            const a = spin + i * 0.9 + Math.random() * 1.2, r = wide * (0.55 + Math.random() * 0.7), along = from + (to - from) * i / POINTS;
            const at = long ? [Math.cos(a) * r, along, Math.sin(a) * r * 0.6] : [along + 0.2, Math.cos(a) * r, Math.sin(a) * r];
            if (last) { place.set(last, k); place.set(at, k + 3); k += 6; }
            last = at;
          }
        }
        geometry.attributes.position.needsUpdate = true;
      });
    }
    if (level >= 12) {
      const work = kit.build(false), flames = 10;
      range(flames).forEach((i) => {
        const side = i % 2 ? 1 : -1, along = from + (to - from) * (i + 0.5) / flames;
        work.put(kit.mat("light", i % 3 ? 0xfb923c : 0xfde047, "flame"), flat(leaf(0.34 + (i % 3) * 0.08, 0.1, 0.32)), long ? [side * wide * 0.4, along, -0.05] : [along, side * wide * 0.5, -0.05], [0, 0, long ? side * -0.55 : side > 0 ? 0.5 : PI - 0.5]);
      });
      group.add(work.done());
    }
    if (level >= 15) {
      const ring = kit.build(false).put(kit.mat("glow", color), ringOf(wide + 0.28, 0.02)).put(kit.mat("glow", 0xffffff), gemOf(0.06), [wide + 0.28, 0, 0]).put(kit.mat("glow", 0xffffff), gemOf(0.06), [-wide - 0.28, 0, 0]).done();
      ring.position.y = long ? middle : 0;
      ring.rotation.x = PI / 2 - 0.3;
      const holder = new THREE.Group();
      holder.add(ring);
      group.add(holder);
      updates.push((t) => { holder.rotation.y = t * 2.4; });
    }
    return (t) => { for (const run of updates) run(t); };
  }

  // --- Where a weapon floats and how it strikes ----------------------------------------------------------------------

  const turnTo = (axis, x, y, z) => new THREE.Quaternion().setFromUnitVectors(axis, new THREE.Vector3(x, y, z).normalize());
  const REST = {
    blade: { at: [1.24, 0.42, -0.5], turn: turnTo(Y, 0.42, 1, -0.1), size: 0.92, time: 0.62 },
    cannon: { at: [1.28, -0.6, 0.28], turn: turnTo(X, 0.5, 0.42, 0.62), size: 0.8, time: 0.6 },
    reaper: { at: [1.32, 0.12, -0.55], turn: turnTo(Y, 0.24, 1, 0), size: 0.95, time: 0.7 },
    staff: { at: [1.5, -0.12, 0.2], turn: turnTo(Y, 0.08, 1, 0.05), size: 0.95, time: 0.66 },
    bow: { at: [1.3, 0.36, -0.45], turn: turnTo(X, 0.75, 0.6, 0.25), size: 0.95, time: 0.62 },
    aegis: { at: [1.36, -0.34, 0.6], turn: turnTo(Z, 0.25, 0.1, 1), size: 0.8, time: 0.62 },
  };

  function createWeapon(code, level = 0) {
    const row = LUMI.REGISTRY.weapons[code];
    if (!row) return null;
    const kit = LUMI.createKit(), colors = row.colors.map((c) => LUMI.hexOf(c)), group = new THREE.Group(), rest = REST[row.system];
    kit.ink.setHex(0x1b1224);
    const twin = row.system === "cannon", light = LUMI.hexOf(LUMI.REGISTRY.elements[row.element].color);
    const pieces = (twin ? [1, -1] : [1]).map((side) => {
      const made = BUILD[code](kit, colors), holder = new THREE.Group();
      const burn = tempered(kit, made.group, made, level, light);
      holder.add(made.group);
      group.add(holder);
      return { side, made, holder, burn, home: new THREE.Vector3(rest.at[0] * side, rest.at[1], rest.at[2]), turn: twin ? turnTo(X, 0.5 * side, 0.42, 0.62) : rest.turn.clone() };
    });
    const aim = new THREE.Vector3(), way = new THREE.Vector3(), spot = new THREE.Vector3(), aimed = new THREE.Quaternion(), extra = new THREE.Quaternion(), idle = new THREE.Quaternion();
    let clock = 0, action = null;

    /** ``w``: how far the weapon has left its place, 0..1. Changes ``spot`` and ``aimed``. */
    const STRIKE = {
      blade(k) {
        const w = rise(0, 0.28, k) - rise(0.8, 1, k), first = rise(0.26, 0.46, k), second = rise(0.52, 0.72, k);
        spot.lerp(way.copy(aim).multiplyScalar(0.86), w);
        spot.y += 0.35 * w;
        aimed.setFromAxisAngle(Z, 1.1 - first * 2.6 + second * 2.9);
        return w;
      },
      cannon(k, piece) {
        const w = rise(0, 0.25, k) - rise(0.8, 1, k), kick = rise(0.4, 0.46, k) - rise(0.5, 0.8, k);
        aimed.setFromUnitVectors(X, way.copy(aim).sub(piece.home).normalize());
        spot.addScaledVector(way, -0.34 * kick);
        return w;
      },
      reaper(k) {
        const w = rise(0, 0.25, k) - rise(0.8, 1, k);
        spot.lerp(way.copy(aim).multiplyScalar(0.74), w);
        aimed.setFromAxisAngle(Y, -k * TAU * 2).multiply(extra.setFromAxisAngle(Z, -PI / 2 + 0.25));
        return w;
      },
      staff(k) {
        const w = rise(0, 0.25, k) - rise(0.8, 1, k);
        spot.lerp(way.copy(aim).normalize().multiplyScalar(1.1), w * 0.8);
        spot.y += 0.55 * w;
        aimed.setFromUnitVectors(Y, way.copy(aim).setY(aim.y + 2.2).normalize()).multiply(extra.setFromAxisAngle(Y, k * TAU * 2));
        return w;
      },
      bow(k, piece) {
        const w = rise(0, 0.22, k) - rise(0.8, 1, k);
        spot.lerp(way.copy(aim).normalize().multiplyScalar(1.35), w);
        aimed.setFromUnitVectors(X, way.copy(aim).sub(spot).normalize());
        piece.made.pull(k < 0.42 ? rise(0.12, 0.4, k) : 0, k < 0.42 || k > 0.8);
        return w;
      },
      aegis(k) {
        const w = rise(0, 0.42, k) - rise(0.55, 1, k);
        spot.lerp(way.copy(aim).multiplyScalar(0.78), w);
        aimed.setFromUnitVectors(Z, way.copy(aim).normalize());
        return w;
      },
    };

    return {
      group, code, level, system: row.system, element: row.element, colors, light,
      /** Hit something at ``point`` (in the space of the mascot's world). ``speed`` 2 = twice as fast. */
      strike(point, speed = 1) { aim.copy(point); action = { k: 0, step: speed / rest.time }; },
      get busy() { return Boolean(action); },
      /** Where light, orbs and arrows come out, in world space. */
      muzzle(out, index = 0) {
        const { made } = pieces[index % pieces.length];
        out.set(made.tip || 0, made.tip ? 0 : made.spine ? made.spine[1] : 0, made.face ? 0.15 : 0);
        return made.group.localToWorld(out);
      },
      update(dt, follow) {
        clock += dt;
        kit.now.value = clock;
        if (action) { action.k += dt * action.step; if (action.k >= 1) action = null; }
        for (const piece of pieces) {
          const { holder, home, made } = piece;
          spot.copy(home).addScaledVector(follow, 0.6);
          spot.y += Math.sin(clock * 1.8 + piece.side) * 0.06;
          idle.copy(piece.turn).multiply(extra.setFromAxisAngle(made.face ? Y : twin ? X : Y, made.face ? Math.sin(clock * 0.8) * 0.7 : Math.sin(clock * 1.1 + piece.side) * 0.3));
          if (action) { const w = STRIKE[row.system](action.k, piece); holder.quaternion.copy(idle).slerp(aimed, Math.max(0, Math.min(1, w * 1.6))); } else holder.quaternion.copy(idle);
          if (!action && made.pull) made.pull(0, true);
          holder.position.copy(spot);
          holder.scale.setScalar(rest.size * (action && made.face ? 1.25 : 1));
          if (made.update) made.update(clock);
          piece.burn(clock);
        }
      },
      dispose() { LUMI.dropGroup(group); kit.dispose(); },
    };
  }

  // --- Mounts ---------------------------------------------------------------------------------------------------------

  const MOUNTS = {
    mount_cloud(kit, [a, b]) {
      const made = LUMI.RIDES.cloud({ a, b }, kit), work = kit.build(false);
      range(8).forEach((i) => { const t = i / 8 * TAU; work.put(kit.mat("glow", b), solid(starShape(0.05, 0.02, 4), 0.01, 0), [Math.cos(t) * 1.3, 0.2 + (i % 2) * 0.12, Math.sin(t) * 0.7]); });
      const sparks = work.done();
      made.group.add(sparks);
      return { group: made.group, lift: 0.1, update(t) { sparks.rotation.y = t * 0.5; } };
    },
    mount_board(kit, [a, b]) {
      const board = kit.build().put(kit.mat("gloss", a), solid(shapeOf([[-1.05, -0.3], [-1.45, -0.3, -1.45, 0.3, -1.05, 0.3], [1.05, 0.3], [1.45, 0.3, 1.45, -0.3, 1.05, -0.3], [-1.05, -0.3]]), 0.1, 0.03), [0, 0, 0], [PI / 2, 0, 0]).put(kit.mat("glow", b), box(1.9, 0.016, 0.05), [0, 0.09, 0.16]).put(kit.mat("glow", b), box(1.9, 0.016, 0.05), [0, 0.09, -0.16]);
      for (const x of [-0.85, 0.85]) board.put(kit.mat("metal", 0x64748b), rod(0.17, 0.2, 0.12, 18), [x, -0.12, 0]).put(kit.mat("light", b, "flame"), spike(0.16, 0.34, 14), [x, -0.32, 0], [PI, 0, 0]).put(kit.mat("glow", b), ringOf(0.19, 0.02), [x, -0.17, 0], [PI / 2, 0, 0]);
      const inner = board.done(), group = new THREE.Group();
      group.add(inner);
      return { group, lift: 0.12, update(t) { inner.rotation.set(0.12, 0.25, Math.sin(t * 1.7) * 0.07); } };
    },
    mount_saucer(kit, [a, b]) {
      const group = kit.build().put(kit.mat("metal", a), ball(1.05, 34), [0, 0, 0], [0, 0, 0], [1.2, 0.2, 0.9]).put(kit.mat("metal", b), ringOf(1.02, 0.05), [0, 0, 0], [PI / 2, 0, 0], [1.22, 0.92, 1]).put(kit.mat("glow", b), rod(0.5, 0.34, 0.1, 26), [0, -0.2, 0]).done();
      const lamps = kit.build(false);
      range(10).forEach((i) => { const t = i / 10 * TAU; lamps.put(kit.mat("glow", i % 2 ? b : 0x67e8f9), ball(0.06, 10), [Math.cos(t) * 1.02, 0.1, Math.sin(t) * 0.76]); });
      const lights = lamps.done(), beam = kit.build(false).put(kit.mat("light", b), new THREE.CylinderGeometry(0.34, 0.7, 0.4, 26, 1, true), [0, -0.42, 0]).done();
      group.add(lights, beam);
      return { group, lift: 0.05, update(t) { lights.rotation.y = t * 1.5; beam.scale.set(1 + Math.sin(t * 6) * 0.06, 1, 1); } };
    },
    mount_dragon(kit, [a, b]) {
      const path = [[-1.62, 0.34, -0.5], [-1.2, -0.12, -0.7], [-0.4, 0.04, -0.4], [0.2, -0.06, 0.2], [0.8, 0.02, 0.34], [1.3, 0.2, 0.3], [1.42, 0.62, 0.36], [1.24, 0.86, 0.6]];
      const curve = new THREE.CatmullRomCurve3(path.map((p) => new THREE.Vector3(...p)));
      const work = kit.build().put(kit.mat("gloss", a), taper(path, (u) => 0.05 + 0.2 * Math.sin(Math.min(1, u * 1.15) * PI * 0.62), 44, 12)).put(kit.mat("gloss", b), taper(path.map(([x, y, z]) => [x, y - 0.07, z + 0.03]), (u) => 0.03 + 0.165 * Math.sin(Math.min(1, u * 1.15) * PI * 0.62), 44, 10));
      range(13).forEach((i) => { const p = curve.getPointAt(0.06 + i * 0.066); work.put(kit.mat("glow", b), spike(0.06, 0.2, 6), [p.x, p.y + 0.16 + Math.sin(i / 13 * PI) * 0.08, p.z]); });
      work.put(kit.mat("gloss", a), ball(0.23), [1.2, 0.92, 0.66], [0, 0, 0], [1, 0.9, 1.1]).put(kit.mat("gloss", a), ball(0.15), [1.16, 0.85, 0.9], [0, 0, 0], [1, 0.72, 1.2]).put(kit.mat("light", b, "flame"), flat(leaf(0.4, 0.16, 0.3)), [-1.62, 0.34, -0.5], [0, 0, 0.7]);
      for (const side of [-1, 1]) work.put(kit.mat("metal", b), taper([[1.2 + side * 0.1, 1.08, 0.6], [1.2 + side * 0.2, 1.28, 0.48], [1.2 + side * 0.3, 1.42, 0.4]], (u) => 0.04 * (1 - u) + 0.008, 12, 7)).put(kit.mat("matte", 0xffffff), ball(0.055, 12), [1.18 + side * 0.11, 1.0, 0.83]).put(kit.mat("matte", 0x111827), ball(0.03, 10), [1.18 + side * 0.11, 1.0, 0.875])
        .put(kit.mat("glow", b), taper([[1.16 + side * 0.08, 0.84, 1.0], [1.16 + side * 0.3, 0.8, 1.06], [1.16 + side * 0.44, 0.94, 1.0]], () => 0.013, 12, 5)).put(kit.mat("gloss", a), solid(leaf(0.24, 0.07), 0.03, 0.01), [1.2 + side * 0.2, 0.95, 0.56], [0, side * 0.5, side * -1.2]);
      const inner = work.done(), group = new THREE.Group();
      group.add(inner);
      return { group, lift: 0.05, update(t) { inner.position.y = Math.sin(t * 1.6) * 0.04; inner.rotation.z = Math.sin(t * 1.1) * 0.04; } };
    },
    mount_throne(kit, [a, b]) { return { ...LUMI.RIDES.throne({ a, b }, kit), lift: 0 }; },
  };

  function createMount(code) {
    const row = LUMI.REGISTRY.mounts[code];
    if (!row) return null;
    const kit = LUMI.createKit(), made = MOUNTS[code](kit, row.colors.map((c) => LUMI.hexOf(c))), group = new THREE.Group();
    kit.ink.setHex(0x1b1224);
    group.add(made.group);
    let clock = 0;
    return { group, code, update(dt, follow, roll) {
      clock += dt;
      kit.now.value = clock;
      group.position.set(follow.x, -1.4 + made.lift + follow.y * 0.9, 0);
      group.rotation.z = roll * 0.5;
      if (made.update) made.update(clock);
    }, dispose() { LUMI.dropGroup(group); kit.dispose(); } };
  }

  Object.assign(LUMI, { createWeapon, createMount, WEAPON_CODES: Object.keys(BUILD), MOUNT_CODES: Object.keys(MOUNTS) });
})(typeof window === "undefined" ? globalThis : window);
