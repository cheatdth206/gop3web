/* Every food and care item as a small 3D model. The same models are rendered once into the shop pictures. */
(function (root) {
  "use strict";

  const LUMI = (root.LUMI = root.LUMI || {});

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

  Object.assign(LUMI, { createItem });
})(typeof window === "undefined" ? globalThis : window);
