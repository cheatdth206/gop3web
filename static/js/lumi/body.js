/* The mochi star: the surface of the original mascot, deformed on the GPU.
   The formulas are those of the original file; hunger, cheeks and dents are added on top. ``bend`` is the same
   function in JavaScript, so the face, the badge and the engine stay glued to the moving surface. */
(function (root) {
  "use strict";

  const LUMI = (root.LUMI = root.LUMI || {});

  const clamp = (v, a, b) => Math.min(b, Math.max(a, v));
  const smooth = (a, b, v) => { const t = clamp((v - a) / (b - a), 0, 1); return t * t * (3 - 2 * t); };

  const DEFORM = `
    attribute vec3 aT1;
    attribute vec3 aT2;
    uniform vec4 uPhase;  // arm, foot, breath, ripple
    uniform vec4 uSize;   // breath, arm, foot, ripple
    uniform vec4 uForm;   // sag, puff, chew side, arm lag
    uniform vec4 uDent;   // point, depth
    varying vec3 vStar;
    vec3 lumiBend(vec3 b) {
      float breath = sin(uPhase.z) * uSize.x;
      float wave = sin((b.x + b.y) * 2.6 + uPhase.w) * uSize.w;
      float ax = abs(b.x);
      float arm = clamp((ax - .55) / .85, 0., 1.) * smoothstep(-.32, -.14, b.y) * (1. - smoothstep(.66, .86, b.y));
      float ph = uPhase.x + (b.x > 0. ? 0. : uForm.w);
      float foot = clamp((-b.y - .55) / .85, 0., 1.);
      float side = clamp(b.x / .16, -1., 1.);
      vec3 p = vec3(
        b.x * (1. + breath + wave),
        b.y * (1. - breath * .6 + wave) + cos(ph) * uSize.y * arm * .85,
        b.z * (1. + breath * .8) + sin(ph) * uSize.y * arm * 1.35 + sin(uPhase.y + side * 1.5) * uSize.z * foot);
      float sag = uForm.x;
      float tip = smoothstep(.55, 1.45, b.y);
      p.x *= 1. + .03 * sag;
      p.y -= sag * (.045 * dot(b.xy, b.xy) + .10 * tip);
      p.z = p.z * (1. - .13 * sag) + max(sag, 0.) * .16 * tip;
      vec2 c = vec2(ax - .50, b.y + .03);
      float cheek = exp(-dot(c, c) * 15.) * smoothstep(0., .35, b.z) * uForm.y * (1. + uForm.z * side);
      p += vec3(side * .05, 0., .12) * cheek;
      vec3 d = b - uDent.xyz;
      p -= uDent.xyz / max(length(uDent.xyz), .001) * exp(-dot(d, d) * 7.) * uDent.w;
      return p;
    }
    vec3 lumiNormal(vec3 b) {
      vec3 p = lumiBend(b);
      return normalize(cross(lumiBend(b + aT1 * .012) - p, lumiBend(b + aT2 * .012) - p));
    }`;

  function bend(u, x, y, z, out) {
    const [phase, size, form, dent] = [u.uPhase.value, u.uSize.value, u.uForm.value, u.uDent.value];
    const breath = Math.sin(phase.z) * size.x;
    const wave = Math.sin((x + y) * 2.6 + phase.w) * size.w;
    const ax = Math.abs(x);
    const arm = clamp((ax - 0.55) / 0.85, 0, 1) * smooth(-0.32, -0.14, y) * (1 - smooth(0.66, 0.86, y));
    const ph = phase.x + (x > 0 ? 0 : form.w);
    const foot = clamp((-y - 0.55) / 0.85, 0, 1);
    const side = clamp(x / 0.16, -1, 1);
    let px = x * (1 + breath + wave);
    let py = y * (1 - breath * 0.6 + wave) + Math.cos(ph) * size.y * arm * 0.85;
    let pz = z * (1 + breath * 0.8) + Math.sin(ph) * size.y * arm * 1.35 + Math.sin(phase.y + side * 1.5) * size.z * foot;
    const sag = form.x;
    const tip = smooth(0.55, 1.45, y);
    px *= 1 + 0.03 * sag;
    py -= sag * (0.045 * (x * x + y * y) + 0.10 * tip);
    pz = pz * (1 - 0.13 * sag) + Math.max(sag, 0) * 0.16 * tip;
    const cx = ax - 0.5, cy = y + 0.03;
    const cheek = Math.exp(-(cx * cx + cy * cy) * 15) * smooth(0, 0.35, z) * form.y * (1 + form.z * side);
    px += side * 0.05 * cheek;
    pz += 0.12 * cheek;
    const dx = x - dent.x, dy = y - dent.y, dz = z - dent.z;
    const k = Math.exp(-(dx * dx + dy * dy + dz * dz) * 7) * dent.w / Math.max(Math.hypot(dent.x, dent.y, dent.z), 0.001);
    return out.set(px - dent.x * k, py - dent.y * k, pz - dent.z * k);
  }

  /** The original outline of the star: a unit direction becomes a point of the resting surface. */
  function rest(ux, uy, uz, out) {
    const angle = Math.atan2(uy, ux);
    const sin5 = Math.sin(5 * angle);
    const weight = Math.pow(Math.hypot(ux, uy), 1.42);
    const flat = 1.16 * (1 + (0.255 * sin5 + 0.036 * Math.cos(10 * angle)) * weight);
    return out.set(ux * flat, uy * flat, uz * 0.72 * (1 - 0.17 * weight * Math.max(0, sin5)));
  }

  /** Point of the resting front (or back) surface at x, y. */
  function restAt(x, y, back) {
    const p = new THREE.Vector3();
    let ux = x / 1.16, uy = y / 1.16;
    for (let i = 0; i < 24; i++) {
      const r = Math.min(0.98, Math.hypot(ux, uy));
      rest(ux, uy, Math.sqrt(1 - r * r), p);
      ux += (x - p.x) * 0.6;
      uy += (y - p.y) * 0.6;
    }
    if (back) p.z = -p.z;
    return p;
  }

  function starGeometry(columns, rows) {
    const geometry = new THREE.SphereGeometry(1, columns, rows);
    geometry.rotateX(Math.PI / 2);  // Poles on the Z axis, so the five tips share one even mesh.
    const position = geometry.attributes.position;
    const count = position.count;
    const t1 = new Float32Array(count * 3), t2 = new Float32Array(count * 3);
    const u = new THREE.Vector3(), a = new THREE.Vector3(), b = new THREE.Vector3();
    const p = new THREE.Vector3(), q = new THREE.Vector3(), step = 0.004;
    const tangent = (dir, into, i) => {
      q.copy(u).addScaledVector(dir, step).normalize();
      rest(q.x, q.y, q.z, q).sub(p).multiplyScalar(1 / step);
      q.toArray(into, i * 3);
    };
    for (let i = 0; i < count; i++) {
      u.fromBufferAttribute(position, i).normalize();
      a.set(Math.abs(u.x) < 0.8 ? 1 : 0, Math.abs(u.x) < 0.8 ? 0 : 1, 0).cross(u).normalize();
      b.crossVectors(u, a);
      rest(u.x, u.y, u.z, p);
      tangent(a, t1, i);  // a, b, u are right handed, so a x b points outward
      tangent(b, t2, i);
      position.setXYZ(i, p.x, p.y, p.z);
    }
    geometry.setAttribute("aT1", new THREE.BufferAttribute(t1, 3));
    geometry.setAttribute("aT2", new THREE.BufferAttribute(t2, 3));
    geometry.computeVertexNormals();
    return geometry;
  }

  function createBody(envMap) {
    const uniforms = {
      uPhase: { value: new THREE.Vector4() }, uSize: { value: new THREE.Vector4() },
      uForm: { value: new THREE.Vector4() }, uDent: { value: new THREE.Vector4(0, 0, 1, 0) },
      uTip: { value: new THREE.Color(0xffffff) }, uTipAmount: { value: 0 }, uSpeck: { value: 0 },
      uScan: { value: -9 }, uScanColor: { value: new THREE.Color(0x34d399) }, uTime: { value: 0 },
    };
    const geometry = starGeometry(96, 72);
    const material = new THREE.MeshPhysicalMaterial({
      color: 0xffc11e, emissive: 0xd97706, emissiveIntensity: 0.18, roughness: 0.28, metalness: 0.06,
      clearcoat: 0.55, clearcoatRoughness: 0.2, envMap, envMapIntensity: 0.38,
    });
    material.onBeforeCompile = (shader) => {
      Object.assign(shader.uniforms, uniforms);
      shader.vertexShader = shader.vertexShader
        .replace("#include <common>", "#include <common>\n" + DEFORM)
        .replace("#include <beginnormal_vertex>", "vec3 objectNormal = lumiNormal(position);")
        .replace("#include <begin_vertex>", "vec3 transformed = lumiBend(position); vStar = transformed;");
      shader.fragmentShader = shader.fragmentShader
        .replace("#include <common>", `#include <common>
          varying vec3 vStar;
          uniform vec3 uTip; uniform float uTipAmount; uniform float uSpeck; uniform float uTime;
          uniform float uScan; uniform vec3 uScanColor;
          float lumiSpeck(vec2 p) {
            vec2 cell = floor(p), f = fract(p) - .5;
            float n = fract(sin(dot(cell, vec2(41.3, 289.1))) * 43758.5);
            vec2 at = (vec2(n, fract(n * 57.)) - .5) * .6;
            return step(.72, n) * smoothstep(.09 * n, 0., length(f - at)) * (.55 + .45 * sin(uTime * 2. + n * 40.));
          }`)
        .replace("#include <color_fragment>", `#include <color_fragment>
          if (uTipAmount > 0.) diffuseColor.rgb = mix(diffuseColor.rgb, uTip, smoothstep(.62, 1.42, length(vStar.xy)) * uTipAmount);`)
        .replace("#include <emissivemap_fragment>", `#include <emissivemap_fragment>
          if (uSpeck > 0.) totalEmissiveRadiance += uTip * lumiSpeck(vStar.xy * 7.) * uSpeck;
          if (uScan > -8.) {
            float band = vStar.y - uScan;
            totalEmissiveRadiance += uScanColor * (smoothstep(.05, 0., abs(band)) * 1.5
              + smoothstep(.75, 0., band) * step(0., band) * (.16 + .1 * sin(vStar.y * 70.)));
          }`);
    };
    const star = new THREE.Mesh(geometry, material);
    const outline = new THREE.Mesh(geometry, new THREE.ShaderMaterial({
      uniforms: { ...uniforms, uColor: { value: new THREE.Color(0x2b1912) }, uThickness: { value: 0.038 } },
      vertexShader: DEFORM + `
        uniform float uThickness;
        void main() {
          vec3 p = lumiBend(position) + lumiNormal(position) * uThickness;
          vStar = p;
          gl_Position = projectionMatrix * modelViewMatrix * vec4(p, 1.);
        }`,
      fragmentShader: "uniform vec3 uColor; varying vec3 vStar; void main() { gl_FragColor = vec4(uColor, 1.); }",
      side: THREE.BackSide,
    }));
    star.frustumCulled = outline.frustumCulled = false;
    // Touches are tested on a light copy of the resting surface.
    const touch = new THREE.Mesh(starGeometry(36, 24), new THREE.MeshBasicMaterial());
    touch.visible = false;

    const at = new THREE.Vector3();
    return {
      star, outline, touch, material, uniforms,
      bend: (x, y, z, out) => bend(uniforms, x, y, z, out),
      /** How far the surface has moved at a resting point. */
      shift: (point, out) => out.copy(bend(uniforms, point.x, point.y, point.z, at)).sub(point),
    };
  }

  Object.assign(LUMI, { createBody, restAt, restPoint: rest });
})(typeof window === "undefined" ? globalThis : window);
