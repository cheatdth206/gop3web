/* Small things that fly: hearts, stars, crumbs, bubbles... One pooled point cloud, no allocation while playing. */
(function (root) {
  "use strict";

  const LUMI = (root.LUMI = root.LUMI || {});
  const KINDS = ["star", "heart", "spark", "bubble", "zzz", "flame", "petal", "bolt", "crumb", "note"];
  const CELL = 64;

  function atlas() {
    return LUMI.canvasTexture(CELL * KINDS.length, CELL, (c) => {
      const draw = {
        star() {
          c.beginPath();
          for (let i = 0; i < 10; i++) {
            const a = -Math.PI / 2 + i * Math.PI / 5, r = i % 2 ? 12 : 27;
            c.lineTo(Math.cos(a) * r, Math.sin(a) * r);
          }
          c.closePath();
          c.lineJoin = "round";
          c.lineWidth = 6;
          c.stroke();
          c.fill();
        },
        heart() {
          c.beginPath();
          c.moveTo(0, 24);
          c.bezierCurveTo(-40, -4, -22, -34, 0, -13);
          c.bezierCurveTo(22, -34, 40, -4, 0, 24);
          c.fill();
        },
        spark() {
          c.beginPath();
          for (let i = 0; i < 8; i++) {
            const a = i * Math.PI / 4, r = i % 2 ? 5 : 29;
            c.lineTo(Math.cos(a) * r, Math.sin(a) * r);
          }
          c.fill();
        },
        bubble() {
          c.lineWidth = 4;
          c.beginPath();
          c.arc(0, 0, 25, 0, Math.PI * 2);
          c.stroke();
          c.globalAlpha = 0.3;
          c.fill();
          c.globalAlpha = 1;
          c.beginPath();
          c.arc(-9, -10, 5, 0, Math.PI * 2);
          c.fill();
        },
        zzz() {
          c.font = "900 52px 'Be Vietnam Pro', Arial, sans-serif";
          c.textAlign = "center";
          c.textBaseline = "middle";
          c.fillText("z", 0, 0);
        },
        flame() {
          c.beginPath();
          c.moveTo(0, -29);
          c.bezierCurveTo(6, -10, 24, -2, 19, 14);
          c.bezierCurveTo(15, 30, -15, 30, -19, 14);
          c.bezierCurveTo(-22, 0, -8, -6, 0, -29);
          c.fill();
        },
        petal() {
          c.beginPath();
          c.moveTo(0, 26);
          c.bezierCurveTo(-30, 2, -18, -28, -3, -22);
          c.lineTo(0, -14);
          c.lineTo(3, -22);
          c.bezierCurveTo(18, -28, 30, 2, 0, 26);
          c.fill();
        },
        bolt() {
          c.beginPath();
          for (const [x, y] of [[6, -29], [-17, 4], [-2, 4], [-7, 29], [17, -6], [2, -6]]) c.lineTo(x, y);
          c.fill();
        },
        crumb() {
          c.beginPath();
          c.arc(0, 0, 14, 0, Math.PI * 2);
          c.fill();
        },
        note() {
          c.beginPath();
          c.ellipse(-8, 17, 10, 7, -0.4, 0, Math.PI * 2);
          c.fill();
          c.fillRect(0, -24, 4, 42);
          c.fillRect(0, -24, 18, 8);
        },
      };
      KINDS.forEach((kind, i) => {
        c.save();
        c.translate(CELL * (i + 0.5), CELL / 2);
        c.fillStyle = c.strokeStyle = "#FFFFFF";
        draw[kind]();
        c.restore();
      });
    });
  }

  function createEffects(scale) {
    const MAX = 320;
    const position = new Float32Array(MAX * 3), look = new Float32Array(MAX * 4), tint = new Float32Array(MAX * 3);
    const items = Array.from({ length: MAX }, () => ({ life: 0, age: 0, vx: 0, vy: 0, vz: 0, drag: 1, gravity: 0, size: 0, spin: 0, turn: 0,
      sway: 0, kind: 0, to: null, x0: 0, y0: 0, z0: 0, lift: 0 }));
    const geometry = new THREE.BufferGeometry();
    geometry.setAttribute("position", new THREE.BufferAttribute(position, 3));
    geometry.setAttribute("aLook", new THREE.BufferAttribute(look, 4));  // size, turn, alpha, kind
    geometry.setAttribute("aTint", new THREE.BufferAttribute(tint, 3));
    const material = new THREE.ShaderMaterial({
      uniforms: { uMap: { value: atlas() }, uScale: { value: 400 } },
      vertexShader: `
        attribute vec4 aLook; attribute vec3 aTint; varying vec4 vLook; varying vec3 vTint; uniform float uScale;
        void main() {
          vec4 view = modelViewMatrix * vec4(position, 1.);
          vLook = aLook; vTint = aTint;
          gl_PointSize = aLook.x * uScale / -view.z;
          gl_Position = projectionMatrix * view;
        }`,
      fragmentShader: `
        uniform sampler2D uMap; varying vec4 vLook; varying vec3 vTint;
        void main() {
          vec2 p = gl_PointCoord - .5;
          float c = cos(vLook.y), s = sin(vLook.y);
          p = vec2(p.x * c - p.y * s, p.x * s + p.y * c) + .5;
          if (p.x < 0. || p.x > 1. || p.y < 0. || p.y > 1.) discard;
          vec4 shape = texture2D(uMap, vec2((vLook.w + p.x) / ${KINDS.length}., 1. - p.y));
          gl_FragColor = vec4(vTint, shape.a * vLook.z);
          if (gl_FragColor.a < .01) discard;
        }`,
      transparent: true, depthWrite: false,
    });
    const points = new THREE.Points(geometry, material);
    points.frustumCulled = false;
    points.renderOrder = 5;
    let next = 0;
    const color = new THREE.Color();

    function emit(kind, x, y, z, o) {
      const i = next;
      next = (next + 1) % MAX;
      const p = items[i];
      p.kind = KINDS.indexOf(kind);
      p.life = o.life * (0.8 + Math.random() * 0.4);
      p.age = -(o.delay || 0);
      p.vx = o.vx; p.vy = o.vy; p.vz = o.vz;
      p.drag = o.drag === undefined ? 1.6 : o.drag;
      p.gravity = o.gravity || 0;
      p.size = o.size * (0.75 + Math.random() * 0.5);
      p.spin = (Math.random() - 0.5) * (o.spin || 0);
      p.turn = o.spin ? Math.random() * 6 : 0;
      p.sway = o.sway || 0;
      p.to = o.to || null;
      p.lift = o.lift || 0;
      p.x0 = x; p.y0 = y; p.z0 = z;
      position[i * 3] = x; position[i * 3 + 1] = y; position[i * 3 + 2] = z;
      const hex = Array.isArray(o.color) ? o.color[Math.floor(Math.random() * o.color.length)] : o.color;
      color.setHex(hex).toArray(tint, i * 3);
    }

    return {
      points,
      resize(height) { material.uniforms.uScale.value = height / (2 * Math.tan(19 * Math.PI / 180)); },
      /** Throw ``count`` pieces out of a point in world space. */
      burst(kind, at, count, o) {
        const n = Math.max(1, Math.round(count * scale()));
        for (let i = 0; i < n; i++) {
          const a = Math.random() * Math.PI * 2, up = Math.random(), speed = (o.speed || 1.4) * (0.5 + Math.random() * 0.7);
          const spread = o.spread || 0.12;
          emit(kind, at.x + (Math.random() - 0.5) * spread, at.y + (Math.random() - 0.5) * spread, at.z + (Math.random() - 0.5) * spread, {
            life: 1, size: 0.2, color: 0xfac10a, ...o,
            vx: Math.cos(a) * speed * (o.flat ? 0.35 : 1), vy: (o.rise || 0) + (o.flat ? 0 : Math.sin(a) * speed), vz: 0.4 + up * speed * 0.5,
          });
        }
      },
      /** Send pieces from one point into another, for the order that becomes a star. ``to`` is read while flying. */
      stream(kind, from, to, count, o) {
        for (let i = 0; i < count; i++) emit(kind, from.x, from.y, from.z, { life: 0.9, size: 0.2, spin: 3, color: 0xfac10a, ...o,
          vx: 0, vy: 0, vz: 0, delay: i * (o && o.gap || 0.07), to, lift: 0.5 + Math.random() * 0.5 });
      },
      update(dt) {
        for (let i = 0; i < MAX; i++) {
          const p = items[i], k = i * 3;
          if (p.life <= 0) { look[i * 4 + 2] = 0; continue; }
          p.age += dt;
          if (p.age < 0) { look[i * 4 + 2] = 0; continue; }
          const t = p.age / p.life;
          if (t >= 1) { p.life = 0; look[i * 4 + 2] = 0; continue; }
          if (p.to) {
            const e = t * t * (3 - 2 * t);
            position[k] = p.x0 + (p.to.x - p.x0) * e;
            position[k + 1] = p.y0 + (p.to.y - p.y0) * e + Math.sin(e * Math.PI) * p.lift;
            position[k + 2] = p.z0 + (p.to.z - p.z0) * e + Math.sin(e * Math.PI) * 0.7;
          } else {
            const slow = Math.exp(-p.drag * dt);
            p.vx *= slow; p.vz *= slow;
            p.vy = p.vy * slow - p.gravity * dt;
            position[k] += p.vx * dt + Math.sin(p.age * 4 + i) * p.sway * dt;
            position[k + 1] += p.vy * dt;
            position[k + 2] += p.vz * dt;
          }
          p.turn += p.spin * dt;
          const q = i * 4;
          look[q] = p.size * Math.min(1, t * 7);
          look[q + 1] = p.turn;
          look[q + 2] = Math.min(1, (1 - t) * 2.6);
          look[q + 3] = p.kind;
        }
        geometry.attributes.position.needsUpdate = geometry.attributes.aLook.needsUpdate = geometry.attributes.aTint.needsUpdate = true;
      },
    };
  }

  Object.assign(LUMI, { createEffects, EFFECT_KINDS: KINDS });
})(typeof window === "undefined" ? globalThis : window);
