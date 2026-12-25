/* LUMI-DTH: the original mascot (star, badge D., Bento headset, crown, 24/7 AUTO engine) as one rig.
   ``update`` takes a pose from moods.js and moves everything in real time, whatever the frame rate. */
(function (root) {
  "use strict";

  const LUMI = (root.LUMI = root.LUMI || {});
  const clamp = (v, a, b) => Math.min(b, Math.max(a, v));
  /** The share of the way to the target that a damped value covers in ``dt``. */
  const ease = (rate, dt) => 1 - Math.exp(-rate * dt);

  // The first four are the free skins of the original file, unchanged. The other two are sold in the shop.
  const SKINS = {
    light: { star: 0xffc11e, glow: 0xd97706, armor: 0x4338ca, ring: 0x4f46e5, dust: 0xf59e0b, line: [0x6366f1, 0xfac10a] },
    "anime-paper": { star: 0xffe07d, glow: 0xf43f5e, armor: 0xe11d48, ring: 0xfb7185, dust: 0xfda4af, line: [0xf43f5e, 0xfac10a] },
    dark: { star: 0xfac10a, glow: 0xd97706, armor: 0x6366f1, ring: 0x818cf8, dust: 0x38bdf8, line: [0x6366f1, 0xfac10a] },
    holo: { star: 0xfde68a, glow: 0x8b5cf6, armor: 0x7c3aed, ring: 0x06b6d4, dust: 0xe879f9, line: [0x6366f1, 0x22d3ee] },
    skin_midnight: { vivid: true, star: 0x2a2a63, glow: 0x24205c, armor: 0xd99a06, ring: 0xfac10a, dust: 0xfac10a, line: [0xfac10a, 0xfff3c4],
      tip: 0xf2b21a, tipAmount: 0.95, speck: 2.2, eye: 0xfff0c2, eyeGlow: 0x8a5a00, armorGlow: 0x5c3a00, outline: 0x0b0a1c },
    skin_mint: { vivid: true, star: 0x5fe0bd, glow: 0x12a37f, armor: 0x128a80, ring: 0x14b8a6, dust: 0x5eead4, line: [0x14b8a6, 0xc4fff0],
      tip: 0xeafff9, tipAmount: 0.85, speck: 0.6, clear: 1, armorGlow: 0x0b4f49, outline: 0x0c3b34 },
  };

  /** The original file feeds its colours in without conversion, which is what makes LUMI so pale and soft.
      New things use this instead, so they come out as the colour that was chosen. */
  const vivid = (hex) => new THREE.Color(hex).convertSRGBToLinear();

  function canvasTexture(width, height, draw) {
    const canvas = document.createElement("canvas");
    canvas.width = width;
    canvas.height = height;
    draw(canvas.getContext("2d"));
    const texture = new THREE.CanvasTexture(canvas);
    texture.encoding = THREE.sRGBEncoding;
    return texture;
  }

  const badgeTexture = () => canvasTexture(256, 256, (c) => {
    c.fillStyle = "#151410";
    c.beginPath();
    if (c.roundRect) c.roundRect(10, 10, 236, 236, 56); else c.rect(10, 10, 236, 236);
    c.fill();
    c.lineWidth = 14;
    c.strokeStyle = "#FAC10A";
    c.stroke();
    c.fillStyle = "#FFFFFF";
    c.font = "900 148px Inter, Arial, sans-serif";
    c.textBaseline = "middle";
    c.fillText("D", 46, 134);
    c.fillStyle = "#FAC10A";
    c.beginPath();
    c.arc(194, 174, 22, 0, Math.PI * 2);
    c.fill();
  });

  const engineTexture = () => canvasTexture(256, 160, (c) => {
    c.fillStyle = "#0F172A";
    c.fillRect(0, 0, 256, 160);
    c.strokeStyle = "#6366F1";
    c.lineWidth = 10;
    c.strokeRect(8, 8, 240, 144);
    c.textAlign = "center";
    c.fillStyle = "#FAC10A";
    c.font = "900 44px Inter, Arial, sans-serif";
    c.fillText("DTH • 206", 128, 72);
    c.fillStyle = "#34D399";
    c.font = "800 28px Inter, Arial, sans-serif";
    c.fillText("● 24/7 AUTO", 128, 120);
  });

  const glowTexture = () => canvasTexture(64, 64, (c) => {
    const g = c.createRadialGradient(32, 32, 0, 32, 32, 32);
    g.addColorStop(0, "rgba(255,255,255,1)");
    g.addColorStop(0.4, "rgba(255,255,255,.45)");
    g.addColorStop(1, "rgba(255,255,255,0)");
    c.fillStyle = g;
    c.fillRect(0, 0, 64, 64);
  });

  /** Damped spring: things that hang on LUMI arrive a little late and swing past. */
  function spring(stiffness, damping) {
    let speed = 0;
    const s = { value: 0, step(target, dt) {
      for (let left = dt; left > 0; left -= 0.008) {
        const h = Math.min(left, 0.008);
        speed += (stiffness * (target - s.value) - damping * speed) * h;
        s.value += speed * h;
      }
      return s.value;
    }, kick(v) { speed += v; } };
    return s;
  }

  function createMascot(envMap) {
    const world = new THREE.Group();   // LUMI and the things that float with it
    const rig = new THREE.Group();     // everything that tilts and squashes with the star
    world.add(rig);

    const materials = {
      eye: new THREE.MeshStandardMaterial({ color: 0x261512, roughness: 0.12, metalness: 0.1, envMap }),
      spark: new THREE.MeshBasicMaterial({ color: 0xffffff }),
      armor: new THREE.MeshPhysicalMaterial({ color: 0x4338ca, emissive: 0x312e81, emissiveIntensity: 0.22, roughness: 0.26,
        metalness: 0.25, clearcoat: 0.7, envMap, envMapIntensity: 0.4 }),
      trim: new THREE.MeshStandardMaterial({ color: 0x0f172a, roughness: 0.35, metalness: 0.5 }),
      gold: new THREE.MeshStandardMaterial({ color: 0xfac10a, emissive: 0xf59e0b, emissiveIntensity: 0.45, roughness: 0.18, metalness: 0.65 }),
      mint: new THREE.MeshStandardMaterial({ color: 0x10b981, emissive: 0x34d399, emissiveIntensity: 0.85, roughness: 0.2 }),
    };
    const { armor, trim, gold, mint } = materials;
    const add = (parent, geometry, material, x = 0, y = 0, z = 0) => {
      const mesh = new THREE.Mesh(geometry, material);
      mesh.position.set(x, y, z);
      parent.add(mesh);
      return mesh;
    };

    const body = LUMI.createBody(envMap);
    rig.add(body.star, body.outline, body.touch);
    const face = LUMI.createFace(body, materials);
    rig.add(face.group);

    // Badge D.
    const badge = new THREE.Group();
    badge.position.set(0, -0.43, 0.65);
    badge.rotation.x = 0.16;
    const plate = add(badge, new THREE.CylinderGeometry(0.22, 0.22, 0.06, 32),
      new THREE.MeshStandardMaterial({ color: 0x4f46e5, roughness: 0.25, metalness: 0.4 }));
    plate.rotation.x = Math.PI / 2;
    add(badge, new THREE.PlaneGeometry(0.32, 0.32), new THREE.MeshBasicMaterial({ map: badgeTexture(), transparent: true }), 0, 0, 0.035);
    const badgeGlow = new THREE.Sprite(new THREE.SpriteMaterial({ map: glowTexture(), color: 0xfac10a, transparent: true, opacity: 0,
      blending: THREE.AdditiveBlending, depthWrite: false }));
    badgeGlow.position.z = 0.1;
    badge.add(badgeGlow);
    rig.add(badge);

    // Headset with the 24/7 antenna
    const headset = new THREE.Group();
    rig.add(headset);
    const curve = (...points) => new THREE.CatmullRomCurve3(points.map((p) => new THREE.Vector3(...p)));
    add(headset, new THREE.TubeGeometry(curve([-0.92, 0.5, 0.04], [-0.74, 0.92, -0.24], [0, 1.08, -0.36], [0.74, 0.92, -0.24],
      [0.92, 0.5, 0.04]), 36, 0.075, 16, false), armor);
    for (const side of [-1, 1]) {
      const cup = new THREE.Group();
      cup.position.set(side * 0.92, 0.48, 0.05);
      cup.rotation.z = side * -0.38;
      add(cup, new THREE.CylinderGeometry(0.22, 0.22, 0.12, 28), trim).rotation.z = Math.PI / 2;
      add(cup, new THREE.CylinderGeometry(0.2, 0.24, 0.14, 28), armor, side * 0.08).rotation.z = Math.PI / 2;
      add(cup, new THREE.TorusGeometry(0.16, 0.026, 14, 32), gold, side * 0.155).rotation.y = Math.PI / 2;
      headset.add(cup);
    }
    add(headset, new THREE.TubeGeometry(curve([0.86, 0.62, 0.08], [1.04, 0.92, 0.16], [0.98, 1.18, 0.22]), 16, 0.024, 10, false), trim);
    const beaconMat = mint.clone();
    add(headset, new THREE.SphereGeometry(0.075, 20, 20), beaconMat, 0.98, 1.2, 0.22);

    // Floating crown
    const crown = new THREE.Group();
    crown.position.set(0, 1.62, 0);
    world.add(crown);
    const crownBase = add(crown, new THREE.CylinderGeometry(0.24, 0.2, 0.12, 24), gold);
    for (let k = 0; k < 5; k++) {
      const a = k / 5 * Math.PI * 2, x = Math.cos(a) * 0.2, z = Math.sin(a) * 0.2;
      add(crown, new THREE.ConeGeometry(0.065, 0.16, 12), gold, x, 0.13, z);
      add(crown, new THREE.SphereGeometry(0.032, 12, 12), k % 2 ? armor : mint, x, 0.22, z);
    }

    // Engine on the back
    const engine = new THREE.Group();
    engine.position.set(0, -0.04, -0.66);
    rig.add(engine);
    const shell = add(engine, new THREE.BoxGeometry(0.68, 0.46, 0.22), armor);
    const screen = add(engine, new THREE.PlaneGeometry(0.56, 0.34), new THREE.MeshBasicMaterial({ map: engineTexture() }), 0, 0, -0.115);
    screen.rotation.y = Math.PI;
    const flameMat = new THREE.MeshBasicMaterial({ color: 0x38bdf8, transparent: true, opacity: 0.85 });
    const flames = [-0.2, 0.2].map((x) => {
      add(engine, new THREE.CylinderGeometry(0.07, 0.095, 0.14, 18), trim, x, -0.28, -0.02);
      const flame = add(engine, new THREE.ConeGeometry(0.068, 0.22, 16), flameMat, x, -0.42, -0.02);
      flame.rotation.x = Math.PI;
      return flame;
    });

    const badgeRest = LUMI.restAt(0, -0.43), badgeHome = badge.position.clone();
    const engineRest = LUMI.restAt(0, -0.04, true), engineHome = engine.position.clone();
    const shift = new THREE.Vector3();

    const time = { float: 0, arm: 0, foot: 0, breath: 0, ripple: 0, flame: 0, crown: 0 };
    const gaze = { x: 0, y: 0 };
    const lean = { x: 0, y: 0 };
    let bounce = 0;      // the original poke bounce, 1 -> 0
    let badgeLight = 0;
    let skin = "";
    const dent = spring(260, 11);
    const swing = [spring(150, 8), spring(150, 8), spring(190, 9)];  // roll, nod, height of the headset
    const before = { roll: 0, nod: 0, y: 0 };

    function setSkin(name) {
      const s = SKINS[name] || SKINS.light;
      const tint = (color, hex) => (s.vivid ? color.copy(vivid(hex)) : color.setHex(hex));
      skin = SKINS[name] ? name : "light";
      tint(body.material.color, s.star);
      tint(body.material.emissive, s.glow);
      body.material.clearcoat = s.clear || 0.55;
      tint(face.lidMat.color, s.star);
      tint(face.lidMat.emissive, s.glow);
      tint(body.uniforms.uTip.value, s.tip || 0xffffff);
      body.uniforms.uTipAmount.value = s.tipAmount || 0;
      body.uniforms.uSpeck.value = s.speck || 0;
      body.outline.material.uniforms.uColor.value.setHex(s.outline || 0x2b1912);
      tint(armor.color, s.armor);
      armor.emissive.setHex(s.armorGlow || 0x312e81);
      materials.eye.color.setHex(s.eye || 0x261512);
      materials.eye.emissive.setHex(s.eyeGlow || 0);
      materials.spark.color.setHex(s.eye ? 0x1b1b3a : 0xffffff);
      return s;
    }
    setSkin("light");

    function update(dt, pose, look) {
      time.float += dt * pose.bobSpeed;
      time.arm += dt * pose.armSpeed;
      time.foot += dt * 2.4 * pose.bobSpeed;
      time.breath += dt * 2.6 * pose.breathSpeed;
      time.ripple += dt * 2.4 * pose.spin;
      time.flame += dt * 18;
      time.crown += dt;
      const t = time.float;

      bounce = bounce > 0.001 ? bounce * Math.pow(0.06, dt) : 0;
      gaze.x += (look.x - gaze.x) * ease(5, dt);
      gaze.y += (look.y - gaze.y) * ease(5, dt);
      lean.x += (look.leanX - lean.x) * ease(7, dt);
      lean.y += (look.leanY - lean.y) * ease(7, dt);

      const bob = Math.sin(t * 2.2) * 0.14 + Math.sin(t * 1.1) * 0.04;
      const squish = Math.sin(bounce * Math.PI * 3) * bounce * 0.18;
      const y = bob * pose.bob + Math.abs(Math.sin(t * 5.2)) * pose.hop + bounce * 0.22 + pose.lift;
      const roll = Math.sin(t * 1.45) * 0.065 * pose.tilt - gaze.x * 0.08 + pose.roll - lean.x * 0.26;
      const nod = Math.cos(t * 1.7) * 0.045 * pose.tilt - gaze.y * 0.08 + pose.nod - lean.y * 0.12;
      rig.position.set(Math.sin(t * 0.9) * 0.05 * pose.tilt + lean.x * 0.05, y, 0);
      rig.rotation.set(nod, Math.sin(t * 0.85) * 0.12 * pose.tilt + gaze.x * 0.2 + lean.x * 0.1, roll);
      rig.scale.set(1 + squish, 1 - squish * 0.85, 1 + squish * 0.6);

      const u = body.uniforms;
      u.uPhase.value.set(time.arm, time.foot, time.breath, time.ripple);
      u.uSize.value.set(0.036 * pose.breath, pose.arms, 0.08 * Math.min(1.2, pose.bob), 0.022);
      u.uForm.value.set(pose.sag, pose.puff, Math.sin(time.crown * 11) * 0.6 * pose.puff, Math.PI * 0.75);
      u.uDent.value.w = dent.step(0, dt);
      u.uTime.value = time.crown;
      body.material.emissiveIntensity = 0.18 + pose.night * (0.16 + 0.07 * Math.sin(time.breath));

      face.update(time.crown, dt, pose, gaze, 0.5 + 0.5 * Math.sin(time.breath));
      badge.position.copy(badgeHome).add(body.shift(badgeRest, shift));
      engine.position.copy(engineHome).add(body.shift(engineRest, shift));

      // The headset follows the turn of the head late, sinks when LUMI is tired and jumps on a poke.
      const push = (now, last) => clamp((last - now) / Math.max(dt, 0.004) * 0.05, -0.12, 0.12);
      headset.rotation.z = swing[0].step(push(roll, before.roll), dt);
      headset.rotation.x = swing[1].step(push(nod, before.nod) + pose.droop * 0.09, dt);
      headset.position.y = clamp(swing[2].step(push(y, before.y) * 0.5 - pose.droop * 0.045, dt), -0.07, 0.2);
      before.roll = roll; before.nod = nod; before.y = y;
      const beat = 0.5 + 0.5 * Math.sin(time.crown * (pose.night > 0.5 ? 1.4 : 4));
      beaconMat.emissiveIntensity = 0.85 * (pose.night > 0.5 ? 0.35 + beat * 0.5 : 0.75 + beat * 0.4);

      const crownY = 1.64 + Math.sin(t * 2.2 - 0.45) * 0.16 * pose.bob + pose.lift - pose.sag * (pose.sag < 0 ? 0.2 : 0.08) + pose.hop + bounce * 0.3 - pose.night * 0.04;
      crown.position.y += (crownY - crown.position.y) * ease(9.75, dt);
      crown.position.x = rig.position.x * 0.85 - Math.sin(roll) * 0.5 * pose.night;
      crown.rotation.y = time.crown * 0.95 + pose.crown * time.crown * 1.2;
      crown.rotation.z = Math.sin(t * 1.8) * 0.1;
      crown.scale.setScalar(1 + pose.crown * 0.32);
      gold.emissiveIntensity = 0.45 + pose.crown * 0.35;

      const pulse = 0.85 + Math.sin(time.flame) * 0.22;
      flames[0].scale.set(1, pulse * pose.flame, 1);
      flames[1].scale.set(1, (1.7 - pulse) * pose.flame, 1);
      flames[0].position.y = -0.31 - 0.11 * flames[0].scale.y;
      flames[1].position.y = -0.31 - 0.11 * flames[1].scale.y;

      badgeLight *= Math.pow(0.05, dt);
      badgeGlow.material.opacity = Math.min(1, badgeLight);
      badgeGlow.scale.setScalar(0.5 + badgeLight * 0.55);
      badge.scale.setScalar(1 + badgeLight * 0.12);
    }

    const local = new THREE.Vector3();
    return {
      world, rig, body, face, badge, headset, crown, engine, materials, setSkin, update, time,
      get skin() { return skin; },
      get skinLook() { return SKINS[skin]; },
      /** Things a finger can hit, with the zone the server knows. */
      touchables: [[body.touch, ""], [plate, "badge"], [shell, "engine"], [crownBase, "head"]],
      /** Press the surface at a point given in world space. */
      poke(point, strength) {
        bounce = Math.max(bounce, strength);
        rig.worldToLocal(local.copy(point));
        body.uniforms.uDent.value.set(local.x, local.y, local.z, body.uniforms.uDent.value.w);
        dent.kick(3.4 * strength);
        swing[2].kick(0.9 * strength);
        swing[0].kick((local.x >= 0 ? 1 : -1) * 0.8 * strength);
      },
      nudge(strength) { bounce = Math.max(bounce, strength); swing[2].kick(strength); },
      shine(amount) { badgeLight = Math.min(1.4, badgeLight + amount); },
      gaze,
    };
  }

  Object.assign(LUMI, { createMascot, SKIN_LOOKS: SKINS, vivid, canvasTexture, glowTexture, spring, ease, clamp });
})(typeof window === "undefined" ? globalThis : window);
