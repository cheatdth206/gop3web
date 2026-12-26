/* Every food and care item as a small 3D model. The same models are rendered once into the shop pictures. */
(function (root) {
  "use strict";

  const LUMI = (root.LUMI = root.LUMI || {});

  // Care items do not fly into the mouth: they are used in the bath scene, each with its own foam.
  const CARE_COLORS = {
    scent_soap: [0xffffff, 0xffc2d9, 0xffe3ee],
    galaxy_foam: [0xffffff, 0xa9c8ff, 0xc9b6ff, 0x9fe8dc],
    herbal_gel: [0xffffff, 0xb9f6c4, 0xd9f99d],
    star_spa: [0xffffff, 0xfde68a, 0xfbcfe8, 0xc4b5fd],
  };
  const ITEM_CODES = ["star_milk", "star_onigiri", "star_mochi", "locket_candy", "qr_battery", "arena_fire", "moon_ramen", "cosmic_sushi",
    "royal_cake", "phoenix_feast", "holo_tea", "scent_soap", "galaxy_foam", "herbal_gel", "star_spa", "soft_brush", "skin_shard",
    "star_coin", "forge_stone", "essence_4d", "gacha_egg", "sweep_ticket", "gem_atk", "gem_hp", "gem_def", "gem_crit", "gem_speed",
    "chest", "chest_full"];

  // The five gems differ in cut as well as in colour.
  const GEMS = { gem_atk: [0xef4444, 6, 1], gem_hp: [0x22c55e, 8, 1], gem_def: [0xfacc15, 4, 0.9], gem_crit: [0xa855f7, 5, 1.2], gem_speed: [0x38bdf8, 3, 1.1] };

  /** A flat five-pointed star, used on several items. */
  function starShape(outer, inner) {
    const shape = new THREE.Shape();
    for (let i = 0; i < 10; i++) {
      const a = Math.PI / 2 + i * Math.PI / 5, r = i % 2 ? inner : outer;
      shape[i ? "lineTo" : "moveTo"](Math.cos(a) * r, Math.sin(a) * r);
    }
    return shape;
  }

  /** The star egg: two halves that can come apart, with stars on the shell. One unit wide. */
  function createEgg(color) {
    const group = new THREE.Group(), SEGMENTS = 28, TEETH = 9;
    const radius = (t) => Math.sin(t * Math.PI) * (1 - 0.2 * Math.cos(t * Math.PI) * (t < 0.5 ? 0.85 : -0.35));
    const shell = new THREE.MeshPhysicalMaterial({ color: LUMI.vivid(0xfff6df), roughness: 0.22, clearcoat: 1, side: THREE.DoubleSide, emissive: LUMI.vivid(color), emissiveIntensity: 0.12 });
    const paint = new THREE.MeshPhysicalMaterial({ color: LUMI.vivid(color), roughness: 0.2, clearcoat: 1, emissive: LUMI.vivid(color), emissiveIntensity: 0.35 });
    /** ``from`` and ``to`` run from the top (0) to the bottom (1); the edge at the middle is a zigzag, like broken shell. */
    const half = (from, to) => {
      const place = [], index = [], ROWS = 14, COLUMNS = SEGMENTS * 2;
      for (let row = 0; row <= ROWS; row++) for (let column = 0; column <= COLUMNS; column++) {
        const a = column / COLUMNS * Math.PI * 2, saw = Math.abs((column / COLUMNS * TEETH) % 1 - 0.5) * 2 - 0.5;
        const t = LUMI.clamp(from + (to - from) * row / ROWS + saw * 0.07 * (from ? 1 - row / ROWS : row / ROWS), 0.0001, 0.9999), r = radius(t);
        place.push(Math.cos(a) * r, Math.cos(t * Math.PI) * 1.28, Math.sin(a) * r);
      }
      for (let row = 0; row < ROWS; row++) for (let column = 0; column < COLUMNS; column++) {
        const a = row * (COLUMNS + 1) + column, b = a + COLUMNS + 1;
        index.push(a, a + 1, b, b, a + 1, b + 1);
      }
      const geometry = new THREE.BufferGeometry();
      geometry.setAttribute("position", new THREE.Float32BufferAttribute(place, 3));
      geometry.setIndex(index);
      geometry.computeVertexNormals();
      return new THREE.Mesh(geometry, shell);
    };
    const top = new THREE.Group(), bottom = new THREE.Group();
    top.add(half(0, 0.47));
    bottom.add(half(0.47, 1));
    for (let i = 0; i < 9; i++) {
      const t = [0.3, 0.68, 0.18][i % 3], a = i / 9 * Math.PI * 2 + 1.05, r = radius(t), sticker = new THREE.Mesh(new THREE.ExtrudeGeometry(starShape(0.3 - (i % 3) * 0.06, 0.135 - (i % 3) * 0.027), { depth: 0.03, bevelEnabled: true, bevelSize: 0.012, bevelThickness: 0.012 }), paint);
      sticker.position.set(Math.cos(a) * r, Math.cos(t * Math.PI) * 1.28, Math.sin(a) * r);
      sticker.lookAt(sticker.position.x * 2, sticker.position.y * 1.7, sticker.position.z * 2);
      (t < 0.47 ? top : bottom).add(sticker);
    }
    group.add(top, bottom);
    return { group, top, bottom, shell, paint };
  }

  function createItem(code, materials) {
    const group = new THREE.Group();
    const standard = (color, more) => new THREE.MeshStandardMaterial({ color: LUMI.vivid(color), roughness: 0.35, ...more });
    const gloss = (color, more) => new THREE.MeshPhysicalMaterial({ color: LUMI.vivid(color), roughness: 0.18, clearcoat: 1, ...more });
    const add = (geometry, material, x = 0, y = 0, z = 0) => {
      const mesh = new THREE.Mesh(geometry, material);
      mesh.position.set(x, y, z);
      group.add(mesh);
      return mesh;
    };

    if (code === "locket_candy") {  // The gold frame and heart of the Locket satellite, wrapped as a candy
      const frame = add(new THREE.TorusGeometry(0.25, 0.06, 16, 4), materials.gold);
      frame.rotation.z = Math.PI / 4;
      const heart = add(new THREE.ExtrudeGeometry(LUMI.heartShape(), { depth: 0.09, bevelEnabled: true, bevelThickness: 0.025,
        bevelSize: 0.03, bevelSegments: 4 }), gloss(0xd11645, { emissive: LUMI.vivid(0xb00d2e), emissiveIntensity: 0.3 }), 0, 0.015, -0.045);
      heart.scale.setScalar(1.05);
      for (const side of [-1, 1]) {
        const twist = add(new THREE.ConeGeometry(0.13, 0.17, 6, 1, true), standard(0xfac10a, { side: THREE.DoubleSide, metalness: 0.3 }), side * 0.32, 0, 0);
        twist.rotation.z = side * Math.PI / 2;
      }
    } else if (code === "star_mochi") {
      const mochi = add(new THREE.SphereGeometry(0.27, 28, 20), standard(0xffb3c9, { roughness: 0.7 }));
      mochi.scale.set(1.12, 0.74, 1);
      const shape = new THREE.Shape();
      for (let i = 0; i < 10; i++) {
        const a = Math.PI / 2 + i * Math.PI / 5, r = i % 2 ? 0.055 : 0.12;
        shape[i ? "lineTo" : "moveTo"](Math.cos(a) * r, Math.sin(a) * r);
      }
      const star = add(new THREE.ExtrudeGeometry(shape, { depth: 0.03, bevelEnabled: true, bevelSize: 0.012, bevelThickness: 0.012 }),
        gloss(0xffb515), 0, 0.03, 0.245);
      star.rotation.x = -0.12;
      const leaf = add(new THREE.SphereGeometry(0.25, 20, 12, 0, Math.PI * 2, Math.PI * 0.62, Math.PI * 0.38), standard(0x3aa86b, { side: THREE.DoubleSide }), 0, 0.02, 0);
      leaf.scale.set(1.2, 0.86, 1.08);
    } else if (code === "arena_fire") {
      const outer = add(new THREE.OctahedronGeometry(0.24, 0), gloss(0xff5a3c, { emissive: LUMI.vivid(0xc01818), emissiveIntensity: 0.55, transparent: true, opacity: 0.86 }));
      outer.scale.set(0.85, 1.35, 0.85);
      const core = add(new THREE.OctahedronGeometry(0.14, 0), new THREE.MeshBasicMaterial({ color: LUMI.vivid(0xffd166) }));
      core.scale.set(0.85, 1.5, 0.85);
      for (const [x, y, size] of [[-0.24, -0.12, 0.45], [0.25, -0.06, 0.55]]) {
        const small = add(new THREE.OctahedronGeometry(0.2, 0), outer.material, x, y, 0.02);
        small.scale.set(0.7 * size, 1.25 * size, 0.7 * size);
      }
      const halo = add(new THREE.TorusGeometry(0.34, 0.022, 12, 36), materials.gold);
      halo.rotation.x = Math.PI * 0.4;
    } else if (code === "qr_battery") {
      add(new THREE.CylinderGeometry(0.18, 0.18, 0.44, 28), gloss(0x4338ca));
      add(new THREE.CylinderGeometry(0.185, 0.185, 0.17, 28), standard(0x08a56c, { emissive: LUMI.vivid(0x12c98a), emissiveIntensity: 0.6 }), 0, -0.09, 0);
      add(new THREE.CylinderGeometry(0.188, 0.188, 0.045, 28), materials.gold, 0, 0.2, 0);
      add(new THREE.CylinderGeometry(0.075, 0.085, 0.07, 20), materials.gold, 0, 0.255, 0);
      const bolt = new THREE.Shape();
      [[0.03, 0.15], [-0.085, -0.02], [-0.01, -0.02], [-0.035, -0.15], [0.085, 0.03], [0.01, 0.03]].forEach(([x, y], i) => bolt[i ? "lineTo" : "moveTo"](x, y));
      add(new THREE.ExtrudeGeometry(bolt, { depth: 0.03, bevelEnabled: false }), new THREE.MeshBasicMaterial({ color: LUMI.vivid(0xffd84a) }), 0, 0.02, 0.175);
    } else if (code === "galaxy_foam") {
      const foam = gloss(0xc9d6ff, { roughness: 0.08, transparent: true, opacity: 0.8 });
      const violet = gloss(0x9a83ff, { roughness: 0.08, transparent: true, opacity: 0.75 });
      [[0, 0, 0, 0.2], [-0.19, -0.05, 0.04, 0.14], [0.19, -0.03, 0.03, 0.15], [0.05, 0.19, 0.02, 0.13], [-0.13, 0.14, 0, 0.1],
        [0.02, -0.17, 0.08, 0.13], [0.23, 0.15, 0, 0.07], [-0.27, 0.1, 0, 0.05]].forEach(([x, y, z, r], i) =>
        add(new THREE.SphereGeometry(r, 22, 18), i % 2 ? violet : foam, x, y, z));
    } else if (code === "star_onigiri") {
      const shape = new THREE.Shape();
      shape.moveTo(0, 0.26);
      shape.quadraticCurveTo(0.09, 0.27, 0.27, -0.1);
      shape.quadraticCurveTo(0.33, -0.22, 0.18, -0.22);
      shape.lineTo(-0.18, -0.22);
      shape.quadraticCurveTo(-0.33, -0.22, -0.27, -0.1);
      shape.quadraticCurveTo(-0.09, 0.27, 0, 0.26);
      add(new THREE.ExtrudeGeometry(shape, { depth: 0.14, bevelEnabled: true, bevelSize: 0.04, bevelThickness: 0.05, bevelSegments: 4 }),
        standard(0xfffaf2, { roughness: 0.75 }), 0, 0, -0.07);
      add(new THREE.BoxGeometry(0.22, 0.17, 0.26), standard(0x173b2c, { roughness: 0.6 }), 0, -0.14, 0);
      add(new THREE.ExtrudeGeometry(starShape(0.07, 0.033), { depth: 0.03, bevelEnabled: false }), materials.gold, 0, 0.07, 0.11);
    } else if (code === "moon_ramen") {
      const bowl = add(new THREE.SphereGeometry(0.29, 30, 18, 0, Math.PI * 2, Math.PI * 0.52, Math.PI * 0.48), gloss(0xc02635, { side: THREE.DoubleSide }), 0, 0.02, 0);
      bowl.scale.set(1.1, 0.95, 1.1);
      add(new THREE.TorusGeometry(0.315, 0.022, 10, 40), materials.gold, 0, 0.005, 0).rotation.x = Math.PI / 2;
      add(new THREE.CircleGeometry(0.3, 32), standard(0xf0b458), 0, -0.005, 0).rotation.x = -Math.PI / 2;
      for (let i = 0; i < 4; i++) {
        const noodle = add(new THREE.TorusGeometry(0.1 + i * 0.035, 0.016, 8, 28, Math.PI * 1.5), standard(0xffe6a3), 0, 0.02 + i * 0.006, 0);
        noodle.rotation.set(-Math.PI / 2, 0, i * 1.7);
      }
      add(new THREE.SphereGeometry(0.095, 18, 14), gloss(0xfffdf6), -0.1, 0.05, 0.08).scale.set(1, 0.55, 1.25);
      add(new THREE.SphereGeometry(0.045, 14, 10), gloss(0xffb515), -0.1, 0.09, 0.08).scale.set(1, 0.7, 1.1);
      for (const off of [0, 0.075]) {
        const stick = add(new THREE.CylinderGeometry(0.012, 0.018, 0.56, 8), standard(0x8a4b22), 0.13 + off, 0.16, -0.02);
        stick.rotation.z = -0.85;
      }
    } else if (code === "cosmic_sushi") {
      for (const [x, color, tilt] of [[-0.16, 0x8b5cf6, 0.16], [0.17, 0xff5fa2, -0.14]]) {
        const piece = new THREE.Group();
        const rice = new THREE.Mesh(new THREE.SphereGeometry(0.15, 22, 16), standard(0xfffaf2, { roughness: 0.75 }));
        rice.scale.set(0.95, 0.72, 1.35);
        const fish = new THREE.Mesh(new THREE.SphereGeometry(0.16, 22, 16), gloss(color, { emissive: LUMI.vivid(color), emissiveIntensity: 0.22 }));
        fish.scale.set(0.95, 0.42, 1.45);
        fish.position.y = 0.11;
        const band = new THREE.Mesh(new THREE.BoxGeometry(0.3, 0.2, 0.09), standard(0x14203a));
        band.position.y = 0.035;
        piece.add(rice, fish, band);
        piece.position.x = x;
        piece.rotation.set(0.25, tilt, 0);
        group.add(piece);
      }
      add(new THREE.ExtrudeGeometry(starShape(0.075, 0.034), { depth: 0.025, bevelEnabled: false }), materials.gold, 0, 0.25, 0);
    } else if (code === "royal_cake") {
      add(new THREE.CylinderGeometry(0.3, 0.3, 0.17, 36), standard(0xfff1dc, { roughness: 0.55 }), 0, -0.14, 0);
      add(new THREE.CylinderGeometry(0.21, 0.21, 0.15, 36), standard(0xffc2d4, { roughness: 0.55 }), 0, 0.02, 0);
      for (const [r, y] of [[0.302, -0.06], [0.212, 0.095]]) add(new THREE.TorusGeometry(r, 0.02, 10, 44), materials.gold, 0, y, 0).rotation.x = Math.PI / 2;
      for (let i = 0; i < 7; i++) {
        const a = i / 7 * Math.PI * 2;
        add(new THREE.SphereGeometry(0.033, 12, 10), gloss(0xd11645), Math.cos(a) * 0.25, -0.035, Math.sin(a) * 0.25);
      }
      add(new THREE.CylinderGeometry(0.09, 0.075, 0.06, 20), materials.gold, 0, 0.13, 0);
      for (let i = 0; i < 5; i++) {
        const a = i / 5 * Math.PI * 2;
        add(new THREE.ConeGeometry(0.028, 0.09, 8), materials.gold, Math.cos(a) * 0.075, 0.2, Math.sin(a) * 0.075);
      }
    } else if (code === "phoenix_feast") {
      add(new THREE.CylinderGeometry(0.33, 0.26, 0.07, 36), materials.gold, 0, -0.2, 0);
      add(new THREE.SphereGeometry(0.17, 24, 18), gloss(0xd9771e, { roughness: 0.3 }), 0, -0.07, 0).scale.set(1.35, 0.8, 1);
      for (const [x, y, size, color] of [[0, 0.14, 1, 0xff5a1a], [-0.15, 0.07, 0.72, 0xff9a1f], [0.15, 0.07, 0.72, 0xff9a1f], [-0.26, -0.03, 0.5, 0xfde047], [0.26, -0.03, 0.5, 0xfde047]]) {
        const flame = add(new THREE.ConeGeometry(0.085, 0.27, 14), gloss(color, { emissive: LUMI.vivid(color), emissiveIntensity: 0.6 }), x, y, -0.06);
        flame.scale.setScalar(size);
        flame.rotation.z = -x * 1.4;
      }
    } else if (code === "scent_soap") {
      const shape = new THREE.Shape();
      const w = 0.22, h = 0.12, r = 0.09;
      shape.moveTo(-w + r, -h);
      shape.lineTo(w - r, -h);
      shape.quadraticCurveTo(w, -h, w, -h + r);
      shape.lineTo(w, h - r);
      shape.quadraticCurveTo(w, h, w - r, h);
      shape.lineTo(-w + r, h);
      shape.quadraticCurveTo(-w, h, -w, h - r);
      shape.lineTo(-w, -h + r);
      shape.quadraticCurveTo(-w, -h, -w + r, -h);
      add(new THREE.ExtrudeGeometry(shape, { depth: 0.12, bevelEnabled: true, bevelSize: 0.04, bevelThickness: 0.05, bevelSegments: 5 }),
        gloss(0xff8fb8, { roughness: 0.3 }), 0, -0.05, -0.06);
      add(new THREE.ExtrudeGeometry(starShape(0.075, 0.036), { depth: 0.02, bevelEnabled: false }), gloss(0xffffff), 0, -0.05, 0.115);
      const bubble = gloss(0xdff3ff, { roughness: 0.05, transparent: true, opacity: 0.55 });
      [[0.18, 0.17, 0.09], [0.29, 0.06, 0.05], [0.04, 0.22, 0.055]].forEach(([x, y, size]) => add(new THREE.SphereGeometry(size, 18, 14), bubble, x, y, 0));
    } else if (code === "herbal_gel") {
      add(new THREE.CylinderGeometry(0.17, 0.19, 0.4, 28), gloss(0x2f9e58, { transparent: true, opacity: 0.93 }), 0, -0.07, 0);
      add(new THREE.CylinderGeometry(0.07, 0.14, 0.09, 24), gloss(0x2f9e58), 0, 0.175, 0);
      add(new THREE.CylinderGeometry(0.055, 0.055, 0.09, 20), materials.gold, 0, 0.26, 0);
      add(new THREE.BoxGeometry(0.15, 0.035, 0.05), materials.gold, 0.06, 0.32, 0);
      add(new THREE.CylinderGeometry(0.185, 0.19, 0.17, 28), standard(0xfffaf0), 0, -0.09, 0);
      const leaf = add(new THREE.SphereGeometry(0.075, 16, 12), gloss(0x3fae4f), 0, -0.09, 0.19);
      leaf.scale.set(0.6, 1.15, 0.25);
      leaf.rotation.z = -0.6;
    } else if (code === "star_spa") {
      add(new THREE.CylinderGeometry(0.31, 0.26, 0.24, 30, 1, true), standard(0xb7793f, { side: THREE.DoubleSide, roughness: 0.65 }), 0, -0.08, 0);
      add(new THREE.CircleGeometry(0.26, 30), standard(0x8a5528), 0, -0.2, 0).rotation.x = -Math.PI / 2;
      for (const [r, y] of [[0.31, 0.035], [0.285, -0.12]]) add(new THREE.TorusGeometry(r, 0.018, 8, 40), materials.gold, 0, y, 0).rotation.x = Math.PI / 2;
      add(new THREE.CircleGeometry(0.295, 30), gloss(0x7fd8e8, { transparent: true, opacity: 0.92 }), 0, 0.015, 0).rotation.x = -Math.PI / 2;
      const foam = gloss(0xffffff, { roughness: 0.3 });
      [[-0.14, 0.05, 0.05, 0.085], [0.02, 0.07, -0.08, 0.1], [0.15, 0.04, 0.07, 0.07], [-0.02, 0.04, 0.12, 0.055]].forEach(([x, y, z, size]) => add(new THREE.SphereGeometry(size, 16, 12), foam, x, y, z));
      const star = add(new THREE.ExtrudeGeometry(starShape(0.095, 0.045), { depth: 0.03, bevelEnabled: false }), materials.gold, 0.09, 0.24, 0);
      star.rotation.z = -0.3;
    } else if (code === "soft_brush") {
      const handle = gloss(0x8b5cf6);
      const back = add(new THREE.SphereGeometry(0.17, 24, 18), handle, 0, 0.05, 0);
      back.scale.set(1.45, 0.55, 0.9);
      const grip = add(new THREE.CylinderGeometry(0.045, 0.06, 0.28, 16), handle, 0.3, 0.1, 0);
      grip.rotation.z = -1.3;
      add(new THREE.ExtrudeGeometry(starShape(0.065, 0.03), { depth: 0.02, bevelEnabled: false }), materials.gold, 0, 0.15, 0).rotation.x = -Math.PI / 2;
      const bristle = standard(0xffe4f0, { roughness: 0.6 });
      for (let x = -3; x <= 3; x++) for (let z = -2; z <= 2; z++) {
        if (x * x / 11 + z * z / 6 > 1) continue;
        add(new THREE.CylinderGeometry(0.014, 0.01, 0.13, 6), bristle, x * 0.058, -0.075, z * 0.048);
      }
    } else if (code === "skin_shard") {
      const crystal = gloss(0x8b5cf6, { emissive: LUMI.vivid(0x4c1d95), emissiveIntensity: 0.6, transparent: true, opacity: 0.9 });
      for (const [x, y, size, tilt] of [[0, 0.03, 1, 0.08], [-0.19, -0.09, 0.62, 0.55], [0.19, -0.07, 0.7, -0.5]]) {
        const shard = add(new THREE.OctahedronGeometry(0.17, 0), crystal, x, y, 0);
        shard.scale.set(0.75 * size, 1.65 * size, 0.75 * size);
        shard.rotation.z = tilt;
      }
      add(new THREE.OctahedronGeometry(0.07, 0), new THREE.MeshBasicMaterial({ color: LUMI.vivid(0xf5d0fe) }), 0, 0.03, 0.1).scale.set(0.8, 1.6, 0.8);
      add(new THREE.TorusGeometry(0.33, 0.015, 8, 40), materials.gold, 0, -0.03, 0).rotation.x = Math.PI * 0.42;
    } else if (code === "holo_tea") {
      add(new THREE.CylinderGeometry(0.21, 0.155, 0.4, 32), gloss(0x9fe8f5, { transparent: true, opacity: 0.55, depthWrite: false }), 0, -0.05, 0);
      add(new THREE.CylinderGeometry(0.19, 0.17, 0.17, 32), standard(0xf5b6e8, { emissive: LUMI.vivid(0x8b5cf6), emissiveIntensity: 0.12 }), 0, 0.03, 0);
      add(new THREE.CylinderGeometry(0.17, 0.148, 0.14, 32), standard(0x86e0f0), 0, -0.13, 0);
      const pearl = gloss(0x3b1e5e);
      for (let i = 0; i < 9; i++) add(new THREE.SphereGeometry(0.034, 12, 10), pearl, Math.cos(i * 2.4) * 0.11, -0.205 + (i % 3) * 0.035, Math.sin(i * 2.4) * 0.11);
      const lid = add(new THREE.SphereGeometry(0.215, 28, 12, 0, Math.PI * 2, 0, Math.PI / 2), gloss(0xffffff, { transparent: true, opacity: 0.4, depthWrite: false }), 0, 0.15, 0);
      lid.scale.y = 0.62;
      add(new THREE.TorusGeometry(0.212, 0.017, 10, 40), materials.gold, 0, 0.15, 0).rotation.x = Math.PI / 2;
      const straw = add(new THREE.CylinderGeometry(0.026, 0.026, 0.5, 12), gloss(0xf0315f), 0.05, 0.25, 0);
      straw.rotation.z = -0.22;
      add(new THREE.ExtrudeGeometry(starShape(0.075, 0.034), { depth: 0.02, bevelEnabled: false }), materials.gold, 0, -0.02, 0.19);
    } else if (code === "star_coin") {
      const coin = add(new THREE.CylinderGeometry(0.27, 0.27, 0.07, 40), materials.gold);
      coin.rotation.x = Math.PI / 2;
      add(new THREE.TorusGeometry(0.262, 0.028, 12, 48), gloss(0xffd54a, { metalness: 0.4 }));
      for (const z of [0.03, -0.06]) add(new THREE.ExtrudeGeometry(starShape(0.16, 0.075), { depth: 0.03, bevelEnabled: true, bevelSize: 0.01, bevelThickness: 0.01 }), gloss(0xfff3b8, { emissive: LUMI.vivid(0xf59e0b), emissiveIntensity: 0.3 }), 0, 0, z);
    } else if (code === "forge_stone") {
      const rock = add(new THREE.DodecahedronGeometry(0.26, 0), standard(0x64748b, { flatShading: true, roughness: 0.6 }));
      rock.scale.set(1.08, 0.86, 0.95);
      const ember = new THREE.MeshBasicMaterial({ color: LUMI.vivid(0xff9d2e) });
      for (const [x, y, z, size, turn] of [[0.08, 0.13, 0.14, 0.1, 0.4], [-0.15, 0.02, 0.19, 0.085, -0.5], [0.17, -0.06, 0.15, 0.08, 0.9], [-0.03, -0.12, 0.2, 0.07, 0.1]]) {
        const shard = add(new THREE.OctahedronGeometry(size, 0), ember, x, y, z);
        shard.scale.set(0.6, 1.45, 0.6);
        shard.rotation.z = turn;
      }
    } else if (code === "essence_4d") {
      const cube = LUMI.hyperCube(new THREE.MeshBasicMaterial({ color: LUMI.vivid(0x8b5cf6) }), new THREE.MeshBasicMaterial({ color: LUMI.vivid(0x22d3ee) }));
      cube.group.children[0].geometry.scale(2.4, 1, 2.4);  // lines that can still be seen in a small picture
      cube.group.children[1].geometry.scale(1.9, 1.9, 1.9);
      cube.update(0.62);
      cube.group.scale.setScalar(0.16);
      group.add(cube.group);
      add(new THREE.BoxGeometry(0.72, 0.72, 0.72), new THREE.MeshBasicMaterial()).visible = false;  // tells the renderer how big the cube is
      add(new THREE.IcosahedronGeometry(0.085, 0), gloss(0xf0abfc, { emissive: LUMI.vivid(0xc026d3), emissiveIntensity: 0.6 }));
    } else if (code === "gacha_egg") {
      const egg = LUMI.createEgg(0xfac10a);
      egg.group.scale.setScalar(0.27);
      group.add(egg.group);
    } else if (code === "sweep_ticket") {
      const shape = new THREE.Shape();
      shape.moveTo(-0.3, -0.17); shape.lineTo(0.3, -0.17); shape.lineTo(0.3, -0.05); shape.absarc(0.3, 0, 0.05, -Math.PI / 2, Math.PI / 2, true);
      shape.lineTo(0.3, 0.17); shape.lineTo(-0.3, 0.17); shape.lineTo(-0.3, 0.05); shape.absarc(-0.3, 0, 0.05, Math.PI / 2, -Math.PI / 2, true); shape.lineTo(-0.3, -0.17);
      const ticket = add(new THREE.ExtrudeGeometry(shape, { depth: 0.03, bevelEnabled: true, bevelSize: 0.012, bevelThickness: 0.012 }), gloss(0x4f46e5));
      const star = add(new THREE.ExtrudeGeometry(starShape(0.095, 0.045), { depth: 0.02, bevelEnabled: false }), materials.gold, -0.11, 0, 0.042);
      for (const [x, w] of [[0.1, 0.17], [0.07, 0.11]]) add(new THREE.BoxGeometry(w, 0.03, 0.012), standard(0xffffff), x, w > 0.12 ? 0.045 : -0.035, 0.046);
      ticket.rotation.z = star.rotation.z = 0;
      group.rotation.z = 0.2;
    } else if (GEMS[code]) {
      const [color, sides, tall] = GEMS[code], facet = gloss(color, { emissive: LUMI.vivid(color), emissiveIntensity: 0.32, flatShading: true, roughness: 0.08 });
      const top = add(new THREE.CylinderGeometry(0.14, 0.26, 0.11, sides), facet, 0, 0.1 * tall, 0), low = add(new THREE.CylinderGeometry(0.26, 0.004, 0.3 * tall, sides), facet, 0, 0.1 * tall - 0.055 - 0.15 * tall, 0);
      top.rotation.y = low.rotation.y = Math.PI / sides;
      add(new THREE.CylinderGeometry(0.132, 0.132, 0.006, sides), new THREE.MeshBasicMaterial({ color: 0xffffff, transparent: true, opacity: 0.6 }), 0, 0.1 * tall + 0.058, 0);
    } else if (code === "chest" || code === "chest_full") {  // full: the lid is up and the gold shines
      const full = code === "chest_full", wood = standard(0x7c3f16, { roughness: 0.6 }), brass = materials.gold, D = 0.3;
      add(new THREE.BoxGeometry(0.52, 0.22, D), wood, 0, -0.1, 0);
      for (const x of [-0.2, 0.2]) add(new THREE.BoxGeometry(0.05, 0.235, D + 0.02), brass, x, -0.1, 0);
      add(new THREE.BoxGeometry(0.54, 0.035, D + 0.025), brass, 0, 0, 0);
      const lid = new THREE.Group();
      const vault = (length, radius, material, x) => { const mesh = new THREE.Mesh(new THREE.CylinderGeometry(radius, radius, length, 24, 1, false, 0, Math.PI), material); mesh.rotation.z = Math.PI / 2; mesh.position.x = x; mesh.scale.x = 0.95; return mesh; };
      lid.add(vault(0.52, D / 2, wood, 0), vault(0.05, D / 2 + 0.012, brass, -0.2), vault(0.05, D / 2 + 0.012, brass, 0.2));
      lid.children.forEach((mesh) => { mesh.position.z = D / 2; });
      lid.position.set(0, 0.018, -D / 2);
      lid.rotation.x = full ? -1.05 : 0;
      group.add(lid);
      const lock = add(new THREE.ExtrudeGeometry(starShape(0.085, 0.042), { depth: 0.03, bevelEnabled: true, bevelThickness: 0.01, bevelSize: 0.01, bevelSegments: 2 }), gloss(0xfac10a, { emissive: LUMI.vivid(0xf59e0b), emissiveIntensity: 0.35 }), 0, -0.02, D / 2 + 0.005);
      lock.name = "lock";
      if (full) {
        const shine = gloss(0xfde047, { emissive: LUMI.vivid(0xfacc15), emissiveIntensity: 0.75 });
        for (let i = 0; i < 16; i++) { const coin = add(new THREE.CylinderGeometry(0.062, 0.062, 0.02, 18), shine, Math.sin(i * 2.4) * 0.19, 0.03 + (i % 4) * 0.022, Math.cos(i * 1.7) * 0.09); coin.rotation.set(Math.sin(i) * 0.7, 0, Math.cos(i * 2) * 0.7); }
        add(new THREE.OctahedronGeometry(0.075), gloss(0xa855f7, { emissive: LUMI.vivid(0xa855f7), emissiveIntensity: 0.4, flatShading: true }), 0.1, 0.13, 0.02);
        add(new THREE.OctahedronGeometry(0.06), gloss(0x22d3ee, { emissive: LUMI.vivid(0x22d3ee), emissiveIntensity: 0.4, flatShading: true }), -0.12, 0.12, 0.03);
      }
    } else {  // star_milk
      const glass = gloss(0xdff3ff, { roughness: 0.05, transparent: true, opacity: 0.36, depthWrite: false });
      add(new THREE.CylinderGeometry(0.185, 0.15, 0.36, 28, 1, true), standard(0xfffaf0, { roughness: 0.5, side: THREE.DoubleSide }), 0, -0.05, 0).scale.set(0.93, 0.82, 0.93);
      add(new THREE.CircleGeometry(0.168, 28), standard(0xfffaf0, { roughness: 0.5 }), 0, 0.098, 0).rotation.x = -Math.PI / 2;
      add(new THREE.CylinderGeometry(0.19, 0.155, 0.4, 28, 1, true), glass, 0, -0.02, 0);
      add(new THREE.TorusGeometry(0.19, 0.014, 10, 32), glass, 0, 0.18, 0).rotation.x = Math.PI / 2;
      const straw = add(new THREE.CylinderGeometry(0.02, 0.02, 0.5, 10), standard(0xd11645), 0.07, 0.17, 0);
      straw.rotation.z = -0.32;
      const label = add(new THREE.SphereGeometry(0.075, 18, 14), materials.gold, 0, -0.03, 0.15);
      label.scale.set(1, 1, 0.35);
    }
    return group;
  }

  Object.assign(LUMI, { createItem, createEgg, ITEM_CODES, CARE_COLORS });
})(typeof window === "undefined" ? globalThis : window);
