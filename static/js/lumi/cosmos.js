/* What surrounds LUMI: the 4D hypercube, the three service satellites, star dust and the soft contact shadow.
   The rotation planes, speeds and the 4D -> 3D projection are those of the original file. */
(function (root) {
  "use strict";

  const LUMI = (root.LUMI = root.LUMI || {});

  LUMI.smooth = (from, to, v) => {
    const t = Math.min(1, Math.max(0, (v - from) / (to - from)));
    return t * t * (3 - 2 * t);
  };

  const CORNERS = Array.from({ length: 16 }, (_, i) => [i & 1 ? 1 : -1, i & 2 ? 1 : -1, i & 4 ? 1 : -1, i & 8 ? 1 : -1]);
  const EDGES = [];
  for (let i = 0; i < 16; i++) for (let j = i + 1; j < 16; j++) if ([1, 2, 4, 8].includes(i ^ j)) EDGES.push([i, j]);

  /** Turn a 4D point in XW, YW, ZW and XY, then project it to 3D. ``out`` gets x, y, z, w. */
  function project(corner, time, out) {
    let x = corner[0], y = corner[1], z = corner[2], w = corner[3], old;
    let c = Math.cos(time * 0.72), s = Math.sin(time * 0.72);
    old = x; x = old * c - w * s; w = old * s + w * c;
    c = Math.cos(time * 0.53); s = Math.sin(time * 0.53);
    old = y; y = old * c - w * s; w = old * s + w * c;
    c = Math.cos(time * 0.41); s = Math.sin(time * 0.41);
    old = z; z = old * c - w * s; w = old * s + w * c;
    c = Math.cos(time * 0.25); s = Math.sin(time * 0.25);
    old = x; x = old * c - y * s; y = old * s + y * c;
    const near = 1.62 / (3.15 - w) * 2.55;
    return out.set(x * near, y * near, z * near, w);
  }

  // Lines, dots and dust that pass in front of the face fade away there: eyes and badge always stay readable.
  const CLEAR = `
    uniform vec3 uFace; uniform float uClear;
    float lumiClear(vec3 view) {
      vec3 d = view - uFace;
      return 1. - uClear * step(0., d.z) * smoothstep(1.25, .72, length(d.xy));
    }`;

  function clearFace(material, uniforms) {
    material.onBeforeCompile = (shader) => {
      Object.assign(shader.uniforms, uniforms);
      shader.vertexShader = shader.vertexShader
        .replace("#include <common>", "#include <common>\nvarying vec3 vSeen;")
        .replace("#include <project_vertex>", "#include <project_vertex>\nvSeen = mvPosition.xyz;");
      shader.fragmentShader = shader.fragmentShader
        .replace("#include <common>", "#include <common>\nvarying vec3 vSeen;" + CLEAR)
        .replace("#include <dithering_fragment>", "#include <dithering_fragment>\ngl_FragColor.a *= lumiClear(vSeen);");
    };
    return material;
  }

  function createTesseract(uniforms) {
    const group = new THREE.Group();
    const position = new Float32Array(EDGES.length * 6), color = new Float32Array(EDGES.length * 6);
    const geometry = new THREE.BufferGeometry();
    geometry.setAttribute("position", new THREE.BufferAttribute(position, 3));
    geometry.setAttribute("color", new THREE.BufferAttribute(color, 3));
    const lineMat = clearFace(new THREE.LineBasicMaterial({ vertexColors: true, transparent: true, opacity: 0.85, depthWrite: false }), uniforms);
    const lines = new THREE.LineSegments(geometry, lineMat);
    lines.frustumCulled = false;
    const nodeMat = clearFace(new THREE.MeshBasicMaterial({ color: 0xfac10a, transparent: true, opacity: 0.85, depthWrite: false }), uniforms);
    const nodes = new THREE.InstancedMesh(new THREE.SphereGeometry(0.042, 12, 12), nodeMat, 16);
    nodes.frustumCulled = false;
    group.add(lines, nodes);
    const corners = CORNERS.map(() => new THREE.Vector4());
    const low = new THREE.Color(), high = new THREE.Color(), mixed = new THREE.Color();
    const matrix = new THREE.Matrix4();
    return {
      group, lineMat, nodeMat, nodes,
      setColors([from, to]) { low.setHex(from); high.setHex(to); },
      update(time) {
        for (let i = 0; i < 16; i++) {
          const p = project(CORNERS[i], time, corners[i]);
          const size = Math.max(0.4, 0.65 + (p.w + 1.5) * 0.28);
          nodes.setMatrixAt(i, matrix.makeScale(size, size, size).setPosition(p.x, p.y, p.z));
        }
        nodes.instanceMatrix.needsUpdate = true;
        for (let e = 0; e < EDGES.length; e++) for (let end = 0; end < 2; end++) {
          const p = corners[EDGES[e][end]], k = e * 6 + end * 3;
          position[k] = p.x; position[k + 1] = p.y; position[k + 2] = p.z;
          mixed.copy(low).lerp(high, Math.min(1, Math.max(0, (p.w + 1.6) / 3.2)));
          color[k] = mixed.r; color[k + 1] = mixed.g; color[k + 2] = mixed.b;
        }
        geometry.attributes.position.needsUpdate = geometry.attributes.color.needsUpdate = true;
        group.rotation.y = time * 0.15;
      },
    };
  }

  /** A hypercube made of thin rods, for forms and weapons: thick enough to be seen on a phone. */
  function hyperCube(edgeMaterial, cornerMaterial) {
    const group = new THREE.Group(), corners = CORNERS.map(() => new THREE.Vector4());
    const edges = new THREE.InstancedMesh(new THREE.CylinderGeometry(0.02, 0.02, 1, 5, 1, true), edgeMaterial, EDGES.length);
    const dots = new THREE.InstancedMesh(new THREE.SphereGeometry(0.036, 8, 6), cornerMaterial, CORNERS.length);
    edges.frustumCulled = dots.frustumCulled = false;
    group.add(edges, dots);
    const from = new THREE.Vector3(), way = new THREE.Vector3(), up = new THREE.Vector3(0, 1, 0), turn = new THREE.Quaternion(), size = new THREE.Vector3(), matrix = new THREE.Matrix4();
    return { group, update(time) {
      CORNERS.forEach((corner, i) => {
        const p = project(corner, time, corners[i]);
        dots.setMatrixAt(i, matrix.makeTranslation(p.x, p.y, p.z));
      });
      EDGES.forEach(([a, b], i) => {
        const [p, q] = [corners[a], corners[b]];
        from.set(p.x, p.y, p.z);
        way.set(q.x, q.y, q.z).sub(from);
        const long = way.length();
        from.addScaledVector(way, 0.5);
        edges.setMatrixAt(i, matrix.compose(from, turn.setFromUnitVectors(up, way.multiplyScalar(1 / Math.max(long, 1e-4))), size.set(1, long, 1)));
      });
      edges.instanceMatrix.needsUpdate = dots.instanceMatrix.needsUpdate = true;
    } };
  }

  /** Models shared by the satellites and by the food that carries the same sign. */
  function satelliteModels(materials) {
    const locket = new THREE.Group();
    const frame = new THREE.Mesh(new THREE.TorusGeometry(0.24, 0.055, 16, 4), materials.gold);
    frame.rotation.z = Math.PI / 4;
    const heart = new THREE.Mesh(new THREE.ExtrudeGeometry(LUMI.heartShape(), {
      depth: 0.06, bevelEnabled: true, bevelThickness: 0.02, bevelSize: 0.02, bevelSegments: 4,
    }), new THREE.MeshStandardMaterial({ color: 0xf43f5e, emissive: 0xe11d48, emissiveIntensity: 0.35, roughness: 0.2 }));
    heart.position.z = -0.03;
    locket.add(frame, heart);

    const fire = new THREE.Group();
    const core = new THREE.Mesh(new THREE.OctahedronGeometry(0.23, 0), new THREE.MeshPhysicalMaterial({
      color: 0xfb7185, emissive: 0xe11d48, emissiveIntensity: 0.5, roughness: 0.15, clearcoat: 1 }));
    core.scale.set(0.85, 1.35, 0.85);
    const halo = new THREE.Mesh(new THREE.TorusGeometry(0.3, 0.022, 12, 32), materials.gold);
    halo.rotation.x = Math.PI * 0.35;
    fire.add(core, halo);

    const pay = new THREE.Group();
    const prism = new THREE.Mesh(new THREE.CylinderGeometry(0.22, 0.22, 0.12, 6), materials.armor);
    prism.rotation.x = Math.PI / 2;
    const chip = new THREE.Mesh(new THREE.BoxGeometry(0.16, 0.16, 0.15), materials.mint);
    chip.rotation.z = Math.PI / 4;
    pay.add(prism, chip);
    return [locket, fire, pay];
  }

  function createCosmos(materials) {
    const group = new THREE.Group();
    const uniforms = { uFace: { value: new THREE.Vector3() }, uClear: { value: 1 } };
    const tesseract = createTesseract(uniforms);
    group.add(tesseract.group);

    const ringMat = clearFace(new THREE.MeshBasicMaterial({ color: 0x6366f1, transparent: true, opacity: 0.42, depthWrite: false }), uniforms);
    const orbits = new THREE.Group();
    const rings = [[2.15, 0.02, 0.44, 0.22], [2.42, 0.018, 0.56, -0.34]].map(([radius, tube, x, y]) => {
      const ring = new THREE.Mesh(new THREE.TorusGeometry(radius, tube, 10, 96), ringMat);
      ring.rotation.set(Math.PI * x, y, 0);
      orbits.add(ring);
      return ring;
    });
    group.add(orbits);

    const halo = LUMI.glowTexture();
    const models = satelliteModels(materials);
    const satellites = models.map((model, index) => {
      const holder = new THREE.Group();
      const glow = new THREE.Sprite(new THREE.SpriteMaterial({ map: halo, color: [0xfac10a, 0xfb7185, 0x34d399][index],
        transparent: true, opacity: 0, blending: THREE.AdditiveBlending, depthWrite: false }));
      const target = new THREE.Mesh(new THREE.RingGeometry(0.4, 0.46, 40), new THREE.MeshBasicMaterial({
        color: [0xfac10a, 0xfb7185, 0x34d399][index], transparent: true, opacity: 0, side: THREE.DoubleSide, depthWrite: false }));
      const touch = new THREE.Mesh(new THREE.SphereGeometry(0.48, 10, 8), new THREE.MeshBasicMaterial());
      touch.visible = false;
      holder.add(model, glow, target, touch);
      group.add(holder);
      return { index, holder, model, glow, target, touch, lit: 0, light: 0, size: 1, sizeTo: 1, arrived: 1, arriving: false,
        pull: 0, pullTo: 0, goal: new THREE.Vector3() };
    });

    // Star dust, moved in the vertex shader.
    const COUNT = 90;
    const dustGeometry = new THREE.BufferGeometry();
    const seed = new Float32Array(COUNT * 3);
    for (let i = 0; i < COUNT; i++) {
      seed[i * 3] = Math.random() * Math.PI * 2;
      seed[i * 3 + 1] = 1.85 + Math.random() * 2.4;
      seed[i * 3 + 2] = i;
    }
    dustGeometry.setAttribute("position", new THREE.BufferAttribute(seed, 3));
    const dustUniforms = { uOrbit: { value: 0 }, uNow: { value: 0 }, ...uniforms };
    const dustMat = new THREE.PointsMaterial({ size: 0.16, transparent: true, opacity: 0.85, depthWrite: false,
      map: LUMI.canvasTexture(64, 64, (c) => {
        const g = c.createRadialGradient(32, 32, 2, 32, 32, 30);
        g.addColorStop(0, "rgba(255,255,255,1)");
        g.addColorStop(0.35, "rgba(250,193,10,.85)");
        g.addColorStop(1, "rgba(250,193,10,0)");
        c.fillStyle = g;
        c.fillRect(0, 0, 64, 64);
      }) });
    dustMat.map.encoding = THREE.LinearEncoding;  // as in the original
    dustMat.onBeforeCompile = (shader) => {
      Object.assign(shader.uniforms, dustUniforms);
      shader.vertexShader = shader.vertexShader
        .replace("#include <common>", "#include <common>\nuniform float uOrbit; uniform float uNow; varying float vClear;" + CLEAR)
        .replace("#include <begin_vertex>", `
          float turn = position.x + uOrbit * .35;
          float far = position.y + sin(uNow * 1.5 + position.z) * .15;
          vec3 transformed = vec3(cos(turn) * far, sin(uNow * .9 + position.x * 2.) * 1.65, sin(turn) * far);`)
        .replace("#include <project_vertex>", "#include <project_vertex>\nvClear = lumiClear(mvPosition.xyz);");
      shader.fragmentShader = shader.fragmentShader
        .replace("#include <common>", "#include <common>\nvarying float vClear;")
        .replace("#include <premultiplied_alpha_fragment>", "gl_FragColor.a *= vClear;\n#include <premultiplied_alpha_fragment>");
    };
    const dust = new THREE.Points(dustGeometry, dustMat);
    dust.frustumCulled = false;
    group.add(dust);

    // Shadow: a soft contact blot, with the holographic disc of the original around it.
    const ground = new THREE.Group();
    ground.position.y = -1.78;
    const disc = new THREE.Mesh(new THREE.RingGeometry(0.35, 1.18, 64),
      new THREE.MeshBasicMaterial({ color: 0x4f46e5, transparent: true, opacity: 0.18, side: THREE.DoubleSide, depthWrite: false }));
    disc.rotation.x = -Math.PI / 2;
    const blot = new THREE.Mesh(new THREE.PlaneGeometry(2.6, 2.6), new THREE.MeshBasicMaterial({
      color: 0x0f172a, map: halo, transparent: true, opacity: 0.34, depthWrite: false }));
    blot.rotation.x = -Math.PI / 2;
    blot.position.y = -0.01;
    ground.add(disc, blot);

    const scanMat = new THREE.MeshBasicMaterial({ color: 0x10b981, transparent: true, opacity: 0, side: THREE.DoubleSide, depthWrite: false });
    const scanRing = new THREE.Mesh(new THREE.RingGeometry(1.15, 1.55, 64), scanMat);
    scanRing.rotation.x = Math.PI / 2;
    scanRing.visible = false;
    group.add(scanRing);

    const time = { orbit: 0, tess: 0, now: 0 };
    const at = new THREE.Vector3(), far = new THREE.Vector3(), back = new THREE.Quaternion();
    const s = { spread: 1, open: 0, openTo: 0, level: 0, formation: 0, formationTo: 0, center: new THREE.Vector3() };
    const ease = LUMI.ease;

    function orbitPoint(index, out) {
      const a = time.orbit * 0.95 + index * Math.PI * 2 / 3;
      if (index === 0) return out.set(Math.cos(a) * 2.15, Math.sin(a * 1.3) * 0.55 + 0.15, Math.sin(a) * 2.15);
      if (index === 1) return out.set(Math.cos(a) * 2.28, Math.cos(a * 1.2) * 0.62 - 0.1, Math.sin(a) * 2.28);
      return out.set(Math.cos(a) * 2.2, Math.sin(a * 1.1 + 1) * 0.58, Math.sin(a) * 2.2);
    }

    function update(dt, pose, camera, faceWorld) {
      time.now += dt;
      time.orbit += dt * pose.orbit;
      time.tess += dt * pose.spin * (1 + s.open * 1.2);
      const t = time.now;

      uniforms.uFace.value.copy(faceWorld).applyMatrix4(camera.matrixWorldInverse);
      s.open += (s.openTo - s.open) * ease(2.6, dt);
      tesseract.group.scale.setScalar(1 + s.open * 0.55);
      tesseract.lineMat.opacity = (0.85 - pose.night * 0.45) * (1 + s.open * 0.2);
      if (tesseract.group.visible) tesseract.update(time.tess);

      rings[0].rotation.z = time.orbit * 0.3;
      rings[1].rotation.z = -time.orbit * 0.25;
      orbits.scale.set(s.spread, 1, 1);
      ringMat.opacity = 0.42 - pose.night * 0.2;

      s.formation += (s.formationTo - s.formation) * ease(4, dt);
      for (const sat of satellites) {
        const { index, holder, model } = sat;
        orbitPoint(index, at);
        at.x *= s.spread;
        // In front of LUMI a satellite dips below the badge instead of crossing the eyes.
        far.copy(at).applyQuaternion(back.copy(camera.quaternion).invert());
        if (far.z > 0) at.y += (-1.2 - at.y) * uniforms.uClear.value * LUMI.smooth(1.75, 0.5, Math.abs(far.x)) * LUMI.smooth(0.2, 1.2, far.z);
        if (s.formation > 0.002) {  // Seen from the camera: a triangle around LUMI that turns slowly.
          const a = Math.PI / 2 + index * Math.PI * 2 / 3 + Math.sin(t * 0.5) * 0.5;
          far.set(Math.cos(a) * 1.32 * s.spread, Math.sin(a) * 1.3 + 0.12, 1.35).applyQuaternion(camera.quaternion);
          at.lerp(far, s.formation);
        }
        sat.pull += (sat.pullTo - sat.pull) * ease(4.2, dt);
        if (sat.pull > 0.002) at.lerp(sat.goal, sat.pull);
        if (sat.arriving) sat.arrived = Math.min(1, sat.arrived + dt / 1.5);
        if (sat.arrived < 1) {
          const k = 1 - Math.pow(1 - sat.arrived, 3);
          far.set(at.x * 2.4 + (1 - k) * 2, at.y + 4.5, at.z * 2.4 - 2);
          at.lerpVectors(far, at, k);
        }
        holder.visible = sat.arrived > 0.02;
        holder.position.copy(at);
        sat.light += (sat.lit - sat.light) * ease(11, dt);
        sat.size += (sat.sizeTo * (1 + sat.light * 0.3) - sat.size) * ease(9, dt);
        model.scale.setScalar(sat.size);
        sat.glow.material.opacity = sat.light * 0.85;
        sat.glow.scale.setScalar(1.5 + Math.sin(t * 9) * 0.12);
        sat.target.visible = sat.light > 0.03;
        sat.target.quaternion.copy(camera.quaternion);
        sat.target.material.opacity = sat.light;
        sat.target.scale.setScalar(1.05 + Math.sin(t * 7) * 0.07);
      }
      models[0].rotation.y = t * 1.8;
      models[1].rotation.set(Math.sin(t * 2) * 0.3, -t * 2.2, 0);
      models[2].rotation.set(0, t * 1.6, t * 0.8);

      dustUniforms.uOrbit.value = time.orbit;
      dustUniforms.uNow.value = t;
      const lift = LUMI.clamp(1 - s.center.y * 0.35, 0.72, 1.22);
      ground.scale.set(lift, 1, lift);
      blot.material.opacity = LUMI.clamp(0.34 - s.center.y * 0.25, 0.16, 0.5);
      disc.rotation.z = t * 0.4;
    }

    return {
      group, ground, satellites, tesseract, dust, orbits, uniforms, time, state: s, update, orbitPoint,
      scan: { ring: scanRing, material: scanMat },
      touchables: satellites.map((sat) => sat.touch),
      setSkin(look) {
        ringMat.color.setHex(look.ring);
        dustMat.color.setHex(look.dust);
        disc.material.color.setHex(look.ring);
        tesseract.setColors(look.line);
        tesseract.nodeMat.color.setHex(look.line[1]);
      },
      light(index) { for (const sat of satellites) sat.lit = sat.index === index ? 1 : 0; },
      formation(on) { s.formationTo = on ? 1 : 0; },
      openTesseract(on) { s.openTo = on ? 1 : 0; },
      attract(index, point, strength) { satellites[index].goal.copy(point); satellites[index].pullTo = strength; },
      release() { for (const sat of satellites) sat.pullTo = 0; },
      hideSatellites() { for (const sat of satellites) { sat.arrived = 0; sat.arriving = false; } },
      arrive(index) { satellites[index].arriving = true; },
    };
  }

  Object.assign(LUMI, { createCosmos, satelliteModels, project4D: project, clearFace, hyperCube });
})(typeof window === "undefined" ? globalThis : window);
