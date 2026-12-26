/* LUMI's face: the original eyes, cheeks and smile, plus the shapes needed for seven emotions. */
(function (root) {
  "use strict";

  const LUMI = (root.LUMI = root.LUMI || {});
  const lerp = (a, b, t) => a + (b - a) * t;

  /** A thin tube along a row of points that can move every frame without new allocations. */
  function createLine(points, radius, material, closed) {
    const SIDES = 8;
    const position = new Float32Array(points * SIDES * 3);
    const normal = new Float32Array(points * SIDES * 3);
    const index = [];
    for (let i = 0; i < (closed ? points : points - 1); i++) {
      for (let s = 0; s < SIDES; s++) {
        const a = i * SIDES + s, b = i * SIDES + (s + 1) % SIDES;
        const c = ((i + 1) % points) * SIDES + s, d = ((i + 1) % points) * SIDES + (s + 1) % SIDES;
        index.push(a, b, c, b, d, c);
      }
    }
    const geometry = new THREE.BufferGeometry();
    geometry.setAttribute("position", new THREE.BufferAttribute(position, 3));
    geometry.setAttribute("normal", new THREE.BufferAttribute(normal, 3));
    geometry.setIndex(index);
    const mesh = new THREE.Mesh(geometry, material);
    mesh.frustumCulled = false;
    const row = new Float32Array(points * 3);
    /** ``at(i, write)`` calls ``write(x, y, z)``. The tube is flat in XY, which is all a face needs. */
    mesh.shape = (at) => {
      for (let i = 0; i < points; i++) at(i, (x, y, z) => { row[i * 3] = x; row[i * 3 + 1] = y; row[i * 3 + 2] = z; });
      for (let i = 0; i < points; i++) {
        const p = (closed ? (i + points - 1) % points : Math.max(0, i - 1)) * 3;
        const n = (closed ? (i + 1) % points : Math.min(points - 1, i + 1)) * 3;
        let tx = row[n] - row[p], ty = row[n + 1] - row[p + 1];
        const len = Math.hypot(tx, ty) || 1;
        tx /= len; ty /= len;
        const along = i / (points - 1) * 2 - 1;
        const r = closed ? radius : radius * Math.sqrt(Math.max(0.02, 1 - Math.pow(Math.abs(along), 14)));
        for (let s = 0; s < SIDES; s++) {
          const angle = s / SIDES * Math.PI * 2, k = (i * SIDES + s) * 3;
          const nx = -ty * Math.cos(angle), ny = tx * Math.cos(angle), nz = Math.sin(angle);
          normal[k] = nx; normal[k + 1] = ny; normal[k + 2] = nz;
          position[k] = row[i * 3] + nx * r;
          position[k + 1] = row[i * 3 + 1] + ny * r;
          position[k + 2] = row[i * 3 + 2] + nz * r;
        }
      }
      geometry.attributes.position.needsUpdate = geometry.attributes.normal.needsUpdate = true;
    };
    return mesh;
  }

  function heartShape() {
    const s = new THREE.Shape();
    s.moveTo(0, 0.06);
    s.bezierCurveTo(0, 0.14, -0.14, 0.14, -0.14, 0.03);
    s.bezierCurveTo(-0.14, -0.06, 0, -0.13, 0, -0.18);
    s.bezierCurveTo(0, -0.13, 0.14, -0.06, 0.14, 0.03);
    s.bezierCurveTo(0.14, 0.14, 0, 0.14, 0, 0.06);
    return s;
  }

  function createFace(body, materials) {
    const group = new THREE.Group();
    const { eye: eyeMat, spark: sparkMat } = materials;
    const pink = new THREE.MeshStandardMaterial({ color: LUMI.vivid(0xf0315f), emissive: LUMI.vivid(0xe11d48), emissiveIntensity: 0.35, roughness: 0.2 });
    const lidMat = new THREE.MeshStandardMaterial({ color: 0xffc11e, emissive: 0xd97706, emissiveIntensity: 0.18, roughness: 0.4 });
    const shift = new THREE.Vector3();
    const follow = (node) => {  // Keep a feature on the surface that breathes under it.
      body.shift(node.userData.rest, shift);
      node.position.copy(node.userData.home).add(shift);
    };
    const pin = (node, x, y, z) => {
      node.position.set(x, y, z);
      node.userData.home = node.position.clone();
      node.userData.near = z;
      node.userData.rest = LUMI.restAt(x, y);
      group.add(node);
      return node;
    };

    function createEye(side) {
      const holder = new THREE.Group();
      holder.rotation.y = side * 0.18;
      const open = new THREE.Group();
      const pupil = new THREE.Mesh(new THREE.SphereGeometry(0.132, 24, 24), eyeMat);
      pupil.scale.set(0.88, 1.25, 0.54);
      const big = new THREE.Mesh(new THREE.SphereGeometry(0.044, 16, 16), sparkMat);
      big.position.set(-0.032, 0.055, 0.062);
      const small = new THREE.Mesh(new THREE.SphereGeometry(0.018, 12, 12), sparkMat);
      small.position.set(0.032, -0.042, 0.05);
      open.add(pupil, big, small);

      const closed = createLine(15, 0.026, eyeMat);
      closed.position.z = 0.055;
      let bow = 9;
      const setBow = (value) => {  // +1 happy arc, -1 sleeping arc
        if (Math.abs(value - bow) < 0.01) return;
        bow = value;
        closed.shape((i, write) => {
          const u = i / 14 * 2 - 1;
          write(u * 0.128, bow * (0.06 - 0.115 * u * u) - (bow < 0 ? 0.03 : 0), -0.035 * u * u);
        });
      };
      setBow(1);

      const heart = new THREE.Mesh(new THREE.ExtrudeGeometry(heartShape(), {
        depth: 0.05, bevelEnabled: true, bevelThickness: 0.02, bevelSize: 0.018, bevelSegments: 3,
      }), pink);
      heart.position.set(0, 0.03, 0.03);

      // The upper lid: a cap of the eye that grows downward, with a lash line on its edge.
      const COLS = 20, ROWS = 7;
      const lid = new THREE.Group();
      const cap = new THREE.Mesh(new THREE.PlaneGeometry(1, 1, COLS, ROWS), lidMat);
      cap.frustumCulled = false;
      const lash = createLine(COLS + 1, 0.013, eyeMat);
      lid.add(cap, lash);
      let shut = -1;
      const setLid = (value) => {
        if (Math.abs(value - shut) < 0.004) return;
        shut = value;
        const p = cap.geometry.attributes.position, n = cap.geometry.attributes.normal;
        const end = Math.max(0.05, value) * Math.PI * 0.96;
        const point = (theta, phi, write) => write(
          0.135 * Math.sin(theta) * Math.sin(phi), 0.186 * Math.cos(theta), 0.09 * Math.sin(theta) * Math.cos(phi));
        for (let r = 0; r <= ROWS; r++) for (let c = 0; c <= COLS; c++) {
          const theta = r / ROWS * end, phi = (c / COLS - 0.5) * Math.PI * 1.06, k = r * (COLS + 1) + c;
          point(theta, phi, (x, y, z) => {
            p.setXYZ(k, x, y, z);
            n.setXYZ(k, x / 0.018, y / 0.035, z / 0.0081 + 0.001);
          });
        }
        p.needsUpdate = n.needsUpdate = true;
        lash.shape((i, write) => point(end, (i / COLS - 0.5) * Math.PI * 1.02, (x, y, z) => write(x * 1.02, y, z + 0.004)));
      };
      setLid(0.05);

      const brow = createLine(9, 0.021, eyeMat);
      brow.shape((i, write) => { const u = i / 8 * 2 - 1; write(u * 0.1, 0.018 * (1 - u * u), 0); });
      brow.position.set(0, 0.262, 0.03);

      holder.add(open, closed, heart, lid, brow);
      pin(holder, side * 0.34, 0.14, 0.675);
      let blink = 1;
      return {
        holder,
        update(dt, pose, blinking, look, wink) {
          const arc = Math.max(pose.arc, wink), shutNow = Math.max(arc, pose.doze);
          blink += ((blinking ? 0.12 : 1) - blink) * (1 - Math.exp(-26 * dt));
          const visible = (1 - shutNow) * (1 - pose.heart);
          open.visible = visible > 0.12;
          open.scale.set(pose.eyeSize * (0.7 + 0.3 * visible), pose.eyeSize * blink * visible, 1);
          open.position.set(look.x * 0.026, look.y * 0.022, 0);
          closed.visible = shutNow > 0.3;
          closed.scale.setScalar(Math.min(1, (shutNow - 0.3) / 0.5 + 0.001));
          setBow(arc >= pose.doze ? 1 : -1);
          heart.visible = pose.heart > 0.1;
          heart.scale.setScalar(pose.heart * 1.12);
          const cover = pose.lid * visible;
          lid.visible = cover > 0.03 && open.visible;
          setLid(cover);
          big.scale.setScalar(Math.max(0.001, 1 - cover * 1.9));
          big.position.y = 0.055 - cover * 0.09;
          lid.scale.setScalar(pose.eyeSize);
          lid.position.copy(open.position);
          lid.rotation.z = -side * pose.lidTilt;
          const lifted = Math.max(pose.brow, pose.frown);
          brow.visible = lifted > 0.06;
          brow.scale.setScalar(lifted);
          brow.position.y = 0.25 + pose.brow * 0.02 - pose.frown * 0.035;
          brow.rotation.z = side * (pose.frown * 0.42 - pose.brow * 0.38);
          follow(holder);
        },
      };
    }
    const eyes = [createEye(-1), createEye(1)];

    const cheekMat = new THREE.MeshStandardMaterial({
      color: 0xfb7185, emissive: 0xf43f5e, emissiveIntensity: 0.28, roughness: 0.45, transparent: true, opacity: 0.88,
    });
    const cheeks = [-1, 1].map((side) => {
      const cheek = pin(new THREE.Mesh(new THREE.SphereGeometry(0.13, 20, 20), cheekMat), side * 0.52, -0.04, 0.61);
      cheek.rotation.y = side * 0.32;
      return cheek;
    });

    // One closed line: its upper and lower halves meet in the original smile, and part when the mouth opens.
    const RIM = 36;
    const mouth = pin(new THREE.Group(), 0, 0, 0.692);
    mouth.userData.rest = LUMI.restAt(0, -0.12);
    const rim = createLine(RIM, 0.023, eyeMat, true);
    const inside = new THREE.Mesh(new THREE.BufferGeometry(), new THREE.MeshBasicMaterial({ color: 0x5b1220, side: THREE.DoubleSide }));
    const tongue = new THREE.Mesh(new THREE.CircleGeometry(1, 20), new THREE.MeshBasicMaterial({ color: 0xfb7185 }));
    const fan = new Float32Array((RIM + 1) * 3), fanIndex = [];
    for (let i = 0; i < RIM; i++) fanIndex.push(0, i + 1, (i + 1) % RIM + 1);
    inside.geometry.setAttribute("position", new THREE.BufferAttribute(fan, 3));
    inside.geometry.setIndex(fanIndex);
    inside.frustumCulled = false;
    mouth.add(rim, inside, tongue);
    const drop = new THREE.Mesh(new THREE.SphereGeometry(0.05, 14, 14), new THREE.MeshPhysicalMaterial({
      color: LUMI.vivid(0x55c4f5), roughness: 0.1, transparent: true, opacity: 0.85, clearcoat: 1 }));
    const bubble = new THREE.Mesh(new THREE.SphereGeometry(0.15, 24, 20), new THREE.MeshPhysicalMaterial({
      color: 0xbae6fd, roughness: 0.05, transparent: true, opacity: 0.42, clearcoat: 1, depthWrite: false }));
    mouth.add(drop, bubble);
    let key = "";

    function shapeMouth(pose) {
      const { smile, smirk, mouthOpen: gap, mouthRound: round, mouthWidth } = pose;
      const now = [smile, smirk, gap, round, mouthWidth].map((v) => v.toFixed(3)).join();
      if (now === key) return;
      key = now;
      const open = Math.min(1.1, gap);
      const width = 0.14 * mouthWidth * (1 + open * (0.28 - round * 0.58));
      let low = 0, high = -1;
      rim.shape((i, write) => {
        const angle = i / RIM * Math.PI * 2, u = Math.cos(angle), s = Math.sin(angle), dome = Math.sqrt(Math.max(0, 1 - u * u));
        const curve = -0.0975 + smile * (-0.0475 + 0.095 * Math.pow(Math.abs(u), 2.2)) + smirk * u * 0.035;
        const up = open * lerp(0.03 + 0.04 * Math.max(0, smile), 0.1, round), down = open * lerp(0.12, 0.085, round);
        const y = curve + dome * (s >= 0 ? up : -down) + open * 0.035;
        // The face curves away to the sides, exactly like the five points of the original smile.
        const z = 0.016 - 0.023 * u * u + open * 0.034 + (s >= 0 ? 0.0006 : -0.0006);
        write(u * width, y, z);
        fan[(i + 1) * 3] = u * width; fan[(i + 1) * 3 + 1] = y; fan[(i + 1) * 3 + 2] = z - 0.002;
        low = Math.min(low, y); high = Math.max(high, y);
      });
      fan[0] = 0; fan[1] = (low + high) / 2; fan[2] = 0.014 + open * 0.034;
      inside.geometry.attributes.position.needsUpdate = true;
      inside.visible = gap > 0.05;
      const height = high - low;
      tongue.visible = gap > 0.22 && height > 0.11;
      tongue.scale.set(width * 0.56, height * 0.24, 1);
      tongue.position.set(0, low + height * 0.24 + 0.012, 0.02 + open * 0.034);
      drop.userData.x = width * 0.72;
      drop.userData.y = low + 0.02;
      bubble.userData.x = width + 0.03;
    }

    let blinkIn = 2.2;
    let blinking = false;
    return {
      group, pink, lidMat, cheekMat,
      mouth,
      update(t, dt, pose, look, breath) {
        blinkIn -= dt;
        if (blinkIn <= 0) {
          blinking = true;
          if (blinkIn < -0.13) { blinking = false; blinkIn = Math.random() < 0.16 ? 0.12 : 2.4 + Math.random() * 2.6; }
        }
        eyes[0].update(dt, pose, blinking, look, 0);
        eyes[1].update(dt, pose, blinking, look, pose.wink);
        for (const cheek of cheeks) {
          const puffed = 1 + pose.puff * 0.35;
          cheek.scale.set(1.35 * puffed, 0.78 * puffed, 0.38).multiplyScalar(0.7 + 0.3 * pose.cheek);
          follow(cheek);
        }
        cheekMat.opacity = Math.min(1, 0.88 * Math.min(1.13, 0.4 + 0.6 * pose.cheek));
        cheekMat.emissiveIntensity = 0.28 * pose.cheek;
        shapeMouth(pose);
        follow(mouth);
        drop.visible = pose.drool > 0.1;
        const fall = (t * 0.55) % 1;
        drop.scale.set(0.8, 1.15, 0.7).multiplyScalar(pose.drool * Math.min(1, fall * 3) * (fall > 0.9 ? (1 - fall) * 10 : 1));
        drop.position.set(drop.userData.x || 0, (drop.userData.y || 0) - fall * fall * 0.13, 0.07);
        bubble.visible = pose.bubble > 0.1;
        const size = pose.bubble * (0.55 + 0.45 * breath);
        bubble.scale.setScalar(size);
        bubble.position.set((bubble.userData.x || 0) + size * 0.09, -0.07, 0.07 + size * 0.05);
      },
      /** A face behind glass: the mouth and the cheeks come forward, onto the screen. */
      onScreen(on) { for (const node of [mouth, ...cheeks]) node.userData.home.z = node.userData.near + (on ? 0.055 : 0); },
      blink() { blinkIn = Math.min(blinkIn, 0); },
      holdBlink() { blinkIn = 99; blinking = false; },
    };
  }

  Object.assign(LUMI, { createFace, createLine, heartShape });
})(typeof window === "undefined" ? globalThis : window);
