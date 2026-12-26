/* The workbench of the 100 forms, the weapons and the mounts: a few materials, a few shapes, and an assembly that
   melts everything of one material into a single mesh, so a form with sixty pieces costs three or four draw calls. */
(function (root) {
  "use strict";

  const LUMI = (root.LUMI = root.LUMI || {});
  const TAU = Math.PI * 2;
  const hexOf = (text, fallback) => (text === undefined ? fallback : typeof text === "number" ? text : parseInt(text, 16));

  // --- Shapes ----------------------------------------------------------------------------------------------------

  /** A tube that follows ``points`` while its radius follows ``radius(0..1)``: horns, tails, dragon bodies. */
  function taper(points, radius, along = 22, around = 9) {
    const curve = new THREE.CatmullRomCurve3(points.map((p) => new THREE.Vector3(...p)));
    const frames = curve.computeFrenetFrames(along, false);
    const position = [], index = [], at = new THREE.Vector3(), out = new THREE.Vector3();
    for (let i = 0; i <= along; i++) {
      curve.getPointAt(i / along, at);
      const r = Math.max(0.0015, radius(i / along));
      for (let j = 0; j <= around; j++) {
        const a = j / around * TAU;
        out.copy(frames.normals[i]).multiplyScalar(Math.cos(a)).addScaledVector(frames.binormals[i], Math.sin(a));
        position.push(at.x + out.x * r, at.y + out.y * r, at.z + out.z * r);
        if (i < along && j < around) {
          const k = i * (around + 1) + j, n = k + around + 1;
          index.push(k, k + 1, n, k + 1, n + 1, n);
        }
      }
    }
    const geometry = new THREE.BufferGeometry();
    geometry.setAttribute("position", new THREE.Float32BufferAttribute(position, 3));
    geometry.setIndex(index);
    geometry.computeVertexNormals();
    return geometry;
  }

  const shapeOf = (points) => {
    const shape = new THREE.Shape();
    points.forEach((p, i) => (i === 0 ? shape.moveTo(...p) : p.length === 2 ? shape.lineTo(...p) : p.length === 4 ? shape.quadraticCurveTo(...p) : shape.bezierCurveTo(...p)));
    return shape;
  };
  const solid = (shape, depth = 0.04, bevel = 0.012) => {
    const geometry = new THREE.ExtrudeGeometry(shape, { depth, curveSegments: 8, bevelEnabled: bevel > 0, bevelSize: bevel, bevelThickness: bevel, bevelSegments: 2 });
    geometry.translate(0, 0, -depth / 2);
    return geometry;
  };
  const flat = (shape) => new THREE.ShapeGeometry(shape, 8);
  function starShape(outer, inner, tips = 5) {
    const shape = new THREE.Shape();
    for (let i = 0; i < tips * 2; i++) {
      const a = Math.PI / 2 + i * Math.PI / tips, r = i % 2 ? inner : outer;
      shape[i ? "lineTo" : "moveTo"](Math.cos(a) * r, Math.sin(a) * r);
    }
    return shape;
  }
  /** A leaf that starts at the origin and points up: feathers, leaves, petals, flames. */
  const leaf = (length, width, belly = 0.45) => shapeOf([[0, 0], [width, length * belly * 0.6, width * 0.75, length * (belly + 0.2)], [width * 0.4, length * 0.9, 0, length],
    [-width * 0.4, length * 0.9, -width * 0.75, length * (belly + 0.2)], [-width, length * belly * 0.6, 0, 0]]);
  const ringOf = (radius, tube = 0.02, arc = TAU) => new THREE.TorusGeometry(radius, tube, 8, Math.max(24, Math.round(radius * 46)), arc);
  const gemOf = (size) => new THREE.OctahedronGeometry(size, 0);
  const ball = (size, detail = 16) => new THREE.SphereGeometry(size, detail, Math.round(detail * 0.75));
  const rod = (top, bottom, length, sides = 12) => new THREE.CylinderGeometry(top, bottom, length, sides);
  const box = (x, y, z) => new THREE.BoxGeometry(x, y, z);
  const spike = (size, length, sides = 10) => new THREE.ConeGeometry(size, length, sides);

  /** A closed line around the star at height ``y``, found on its surface: belts, necklaces, scarves. */
  function waist(y, out = 1.02) {
    const ring = [], p = new THREE.Vector3(), dir = new THREE.Vector3();
    for (let i = 0; i < 40; i++) {
      const a = i / 40 * TAU;
      let up = y * 0.8;
      for (let n = 0; n < 20; n++) {
        dir.set(Math.sin(a), up, Math.cos(a)).normalize();
        LUMI.restPoint(dir.x, dir.y, dir.z, p);
        up += (y - p.y) * 0.7;
      }
      ring.push(new THREE.Vector3(p.x * out, p.y, p.z * out));
    }
    return new THREE.CatmullRomCurve3(ring, true);
  }

  /** A patch that lies on the star like cloth. ``edge(v)`` gives half its width from the top (0) to the bottom (1). */
  function drape(top, bottom, edge, lift = 0.05) {
    const geometry = new THREE.PlaneGeometry(1, 1, 18, 8), q = geometry.attributes.position;
    for (let i = 0; i < q.count; i++) {
      const v = 0.5 - q.getY(i), x = q.getX(i) * 2 * edge(v), y = top + (bottom - top) * v;
      q.setXYZ(i, x, y, LUMI.restAt(x, y).z + lift);
    }
    geometry.computeVertexNormals();
    return geometry;
  }

  // --- Materials --------------------------------------------------------------------------------------------------

  const MAKE = {
    gloss: (color) => new THREE.MeshPhysicalMaterial({ color, roughness: 0.28, clearcoat: 0.8, side: THREE.DoubleSide }),
    matte: (color) => new THREE.MeshStandardMaterial({ color, roughness: 0.78, side: THREE.DoubleSide }),
    metal: (color) => new THREE.MeshStandardMaterial({ color, roughness: 0.25, metalness: 0.6, emissive: color.clone().multiplyScalar(0.22), side: THREE.DoubleSide }),
    crystal: (color) => new THREE.MeshPhysicalMaterial({ color, roughness: 0.08, clearcoat: 1, emissive: color.clone().multiplyScalar(0.4), transparent: true, opacity: 0.86, flatShading: true }),
    glass: (color) => new THREE.MeshPhysicalMaterial({ color, roughness: 0.05, clearcoat: 1, transparent: true, opacity: 0.26, side: THREE.DoubleSide, depthWrite: false }),
    tint: (color) => new THREE.MeshPhysicalMaterial({ color, roughness: 0.08, clearcoat: 1, emissive: color.clone().multiplyScalar(0.25), transparent: true, opacity: 0.58, side: THREE.DoubleSide, depthWrite: false }),
    glow: (color) => new THREE.MeshBasicMaterial({ color, side: THREE.DoubleSide }),
    light: (color) => new THREE.MeshBasicMaterial({ color, transparent: true, opacity: 0.72, side: THREE.DoubleSide, depthWrite: false }),
    veil: (color) => new THREE.MeshStandardMaterial({ color, roughness: 0.6, transparent: true, opacity: 0.82, side: THREE.DoubleSide, emissive: color.clone().multiplyScalar(0.18) }),
  };

  const SOLID = new Set(["gloss", "matte", "metal", "crystal"]);

  // Cloth and flames move in the vertex shader; ``d`` is the distance from the origin of the mesh.
  const SWAY = {
    cloth: "float d = length(position); transformed.z -= d * d * .05 + sin(uNow * 2.3 - d * 2.4 + position.x * 1.7) * d * .075; transformed.x += sin(uNow * 1.6 - d * 1.5) * d * .035;",
    tail: "float d = length(position); transformed.x += sin(uNow * 2.1 - d * 2.3 + position.x * .8) * d * d * .06; transformed.y += cos(uNow * 1.7 - d * 1.8) * d * d * .03;",
    flame: "float d = length(position); transformed.xy *= 1. + sin(uNow * 9. + position.x * 7. + position.y * 5.) * .045 * d; transformed.x += sin(uNow * 7. + position.y * 6.) * .035 * d;",
  };

  function createKit() {
    const made = new Map(), now = { value: 0 }, ink = { value: new THREE.Color(0x2b1912) };
    let faceUniforms = null;

    function mat(kind, hex, sway = "") {
      const key = `${kind}|${hex}|${sway}`;
      if (made.has(key)) return made.get(key);
      const material = MAKE[kind](LUMI.vivid(hex));
      if (sway === "clear") {
        material.transparent = true;
        LUMI.clearFace(material, faceUniforms || { uFace: { value: new THREE.Vector3() }, uClear: { value: 0 } });
      } else if (sway) {
        material.onBeforeCompile = (shader) => {
          shader.uniforms.uNow = now;
          shader.vertexShader = shader.vertexShader.replace("#include <common>", "#include <common>\nuniform float uNow;")
            .replace("#include <begin_vertex>", `#include <begin_vertex>\n${SWAY[sway]}`);
        };
        material.customProgramCacheKey = () => `lumi-${sway}`;
      }
      material.userData = { sway, solid: SOLID.has(kind) && sway !== "clear" };
      made.set(key, material);
      return material;
    }

    /** The dark line around every solid piece, the same as around the star itself. */
    function lineOf(sway) {
      const key = `ink|${sway}`;
      if (!made.has(key)) made.set(key, new THREE.ShaderMaterial({
        side: THREE.BackSide, uniforms: { uInk: ink, uNow: now },
        vertexShader: `uniform float uNow; void main() { vec3 transformed = position + normal * .02; ${SWAY[sway] || ""} gl_Position = projectionMatrix * modelViewMatrix * vec4(transformed, 1.); }`,
        fragmentShader: "uniform vec3 uInk; void main() { gl_FragColor = vec4(uInk, 1.); }",
      }));
      return made.get(key);
    }

    /** Collects pieces and bakes them into one mesh for each material. ``lined`` is off for the small things in orbit. */
    function build(lined = true) {
      const batches = new Map(), spot = new THREE.Object3D();
      const self = {
        put(material, geometry, at = [0, 0, 0], turn = [0, 0, 0], size = 1) {
          spot.position.set(...at);
          spot.rotation.set(...turn);
          if (typeof size === "number") spot.scale.setScalar(size); else spot.scale.set(...size);
          spot.updateMatrix();
          geometry.applyMatrix4(spot.matrix);
          if (!batches.has(material)) batches.set(material, []);
          batches.get(material).push(geometry);
          return self;
        },
        /** The same piece on both sides of LUMI. */
        both(material, make, at, turn = [0, 0, 0], size = 1) {
          const other = make();
          self.put(material, make(), at, turn, size).put(material, other, at, turn, size);
          mirror(other);
          return self;
        },
        done() {
          const group = new THREE.Group(), lines = new Map();
          for (const [material, pieces] of batches) {
            const geometry = melt(pieces), { solid: hard, sway } = material.userData;
            group.add(new THREE.Mesh(geometry, material));
            if (lined && hard) lines.set(sway, [...(lines.get(sway) || []), geometry]);
          }
          for (const [sway, pieces] of lines) group.add(new THREE.Mesh(hull(pieces), lineOf(sway)));
          batches.clear();
          return group;
        },
      };
      return self;
    }

    return {
      mat, build, now, ink: ink.value,
      face(uniforms) { faceUniforms = uniforms; },
      dispose() { for (const material of made.values()) { if (material.map) material.map.dispose(); material.dispose(); } made.clear(); },
      keep(name, material) { made.set(`own|${name}`, material); return material; },
    };
  }

  /** Left becomes right, and every triangle keeps facing outwards. */
  function mirror(geometry) {
    const { position: p, normal: n } = geometry.attributes, index = geometry.index;
    for (let i = 0; i < p.count; i++) { p.setX(i, -p.getX(i)); n.setX(i, -n.getX(i)); }
    if (index) {
      for (let i = 0; i < index.count; i += 3) { const a = index.getX(i); index.setX(i, index.getX(i + 1)); index.setX(i + 1, a); }
    } else {
      for (const values of [p, n]) for (let i = 0; i < values.count; i += 3) {
        const [x, y, z] = [values.getX(i), values.getY(i), values.getZ(i)];
        values.setXYZ(i, values.getX(i + 1), values.getY(i + 1), values.getZ(i + 1));
        values.setXYZ(i + 1, x, y, z);
      }
    }
  }

  /** Geometries of one material become one. Only positions and normals survive: textured pieces stay their own mesh. */
  function melt(pieces) {
    if (pieces.length === 1) return pieces[0];
    let vertices = 0, corners = 0;
    for (const g of pieces) { vertices += g.attributes.position.count; corners += g.index ? g.index.count : g.attributes.position.count; }
    const position = new Float32Array(vertices * 3), normal = new Float32Array(vertices * 3), index = new Uint32Array(corners);
    let v = 0, c = 0;
    for (const g of pieces) {
      position.set(g.attributes.position.array, v * 3);
      normal.set(g.attributes.normal.array, v * 3);
      const count = g.index ? g.index.count : g.attributes.position.count;
      for (let i = 0; i < count; i++) index[c++] = v + (g.index ? g.index.getX(i) : i);
      v += g.attributes.position.count;
      g.dispose();
    }
    const out = new THREE.BufferGeometry();
    out.setAttribute("position", new THREE.BufferAttribute(position, 3));
    out.setAttribute("normal", new THREE.BufferAttribute(normal, 3));
    out.setIndex(new THREE.BufferAttribute(index, 1));
    return out;
  }

  /** The same pieces with one shared normal at every corner, so the line around them has no gaps. */
  function hull(pieces) {
    const out = melt(pieces.map((g) => g.clone())), { position: p, normal: n } = out.attributes, sums = new Map(), keys = [];
    for (let i = 0; i < p.count; i++) {
      const key = ((Math.round(p.getX(i) * 800) + 4096) * 8192 + Math.round(p.getY(i) * 800) + 4096) * 8192 + Math.round(p.getZ(i) * 800) + 4096;
      const sum = sums.get(key) || [0, 0, 0];
      sum[0] += n.getX(i); sum[1] += n.getY(i); sum[2] += n.getZ(i);
      sums.set(key, sum);
      keys.push(key);
    }
    keys.forEach((key, i) => { const [x, y, z] = sums.get(key), long = Math.hypot(x, y, z) || 1; n.setXYZ(i, x / long, y / long, z / long); });
    return out;
  }

  /** Take a group off the stage. Its materials belong to the kit that made them. */
  function drop(group) {
    group.traverse((node) => { if (node.geometry) node.geometry.dispose(); if (node.isInstancedMesh) node.dispose(); });
    if (group.parent) group.parent.remove(group);
  }

  Object.assign(LUMI, { createKit, dropGroup: drop, hexOf, SHAPES: { taper, shapeOf, solid, flat, starShape, leaf, ringOf, gemOf, ball, rod, box, spike, waist, drape, TAU } });
})(typeof window === "undefined" ? globalThis : window);
