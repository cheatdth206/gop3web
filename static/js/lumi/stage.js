/* The stage: renderer, studio light, camera, frame loop and quality control. It knows nothing about points or the server. */
(function (root) {
  "use strict";

  const LUMI = (root.LUMI = root.LUMI || {});
  const { clamp, ease } = LUMI;

  const HOME = { azimuth: 0, polar: 1.42 };
  const HALF_FOV = 19 * Math.PI / 180;
  // Side effects go first; the resolution and the varnish of the star go last.
  const LEVELS = [
    { ratio: 2, dust: 90, rings: 2, sparks: 1, varnish: true },
    { ratio: 1.75, dust: 40, rings: 1, sparks: 0.6, varnish: true },
    { ratio: 1.35, dust: 20, rings: 1, sparks: 0.45, varnish: true },
    { ratio: 1, dust: 0, rings: 1, sparks: 0.35, varnish: false },
    { ratio: 0.75, dust: 0, rings: 0, sparks: 0.25, varnish: false },
  ];

  function hasWebGL() {
    try {
      const canvas = document.createElement("canvas");
      const gl = canvas.getContext("webgl2") || canvas.getContext("webgl");
      if (!gl) return false;
      const lose = gl.getExtension("WEBGL_lose_context");
      if (lose) lose.loseContext();
      return true;
    } catch (error) {
      return false;
    }
  }

  function studioTexture() {
    const texture = LUMI.canvasTexture(256, 128, (c) => {
      const g = c.createLinearGradient(0, 0, 0, 128);
      g.addColorStop(0, "#FFFDF5");
      g.addColorStop(0.35, "#EDE9FE");
      g.addColorStop(0.7, "#FEF08A");
      g.addColorStop(1, "#312E81");
      c.fillStyle = g;
      c.fillRect(0, 0, 256, 128);
      c.fillStyle = "rgba(255,255,255,.85)";
      c.beginPath();
      c.arc(70, 34, 24, 0, Math.PI * 2);
      c.arc(190, 42, 18, 0, Math.PI * 2);
      c.fill();
    });
    texture.mapping = THREE.EquirectangularReflectionMapping;
    return texture;
  }

  function createStage(canvas, options = {}) {
    const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true, powerPreference: "high-performance",
      preserveDrawingBuffer: Boolean(options.still) });
    renderer.outputEncoding = THREE.sRGBEncoding;
    renderer.toneMapping = THREE.ACESFilmicToneMapping;
    renderer.toneMappingExposure = 0.96;

    const scene = new THREE.Scene();
    const envMap = studioTexture();
    scene.environment = envMap;
    const camera = new THREE.PerspectiveCamera(38, 1, 0.1, 100);

    const day = {
      sky: new THREE.HemisphereLight(0xfffbeb, 0x4f46e5, 0.85),
      key: new THREE.DirectionalLight(0xfff7ed, 1.15),
      fill: new THREE.DirectionalLight(0x818cf8, 0.65),
      rim: new THREE.DirectionalLight(0xf472b6, 0.75),
      accent: new THREE.PointLight(0xfac10a, 0.9, 12),
    };
    day.key.position.set(4.5, 6.5, 6);
    day.fill.position.set(-5.5, 2, 4);
    day.rim.position.set(0, 4.5, -6.5);
    day.accent.position.set(0, 1.8, 3.2);
    scene.add(...Object.values(day));

    const mascot = LUMI.createMascot(envMap);
    const cosmos = LUMI.createCosmos(mascot.materials);
    mascot.world.add(cosmos.group);
    scene.add(mascot.world, cosmos.ground);

    // --- Camera -------------------------------------------------------------------------------------------------
    const view = { azimuth: HOME.azimuth, polar: HOME.polar, zoom: 1, distance: 6.1, shift: 0, to: { ...HOME, zoom: 1 },
      spin: 0, held: false, sway: 0 };
    const free = { top: 0, bottom: 0 };  // CSS pixels covered by the HUD and by the dock or a drawer
    const size = { width: 1, height: 1 };
    // The arena: the camera draws back and up so two fighters fit. ``k`` runs from 0 (home) to 1 (fight).
    const duel = { k: 0, to: 0, polar: 1.12, shake: 0, punch: 0, focus: new THREE.Vector3(), aim: new THREE.Vector3() };

    /** Distance and vertical shift that keep LUMI, crown and shadow inside the free part of the screen. */
    function framing() {
      const height = Math.max(120, size.height - free.top - free.bottom);
      const home = Math.min(height / 3.95, size.width / 3.75), fight = Math.min(height / 6.1, size.width / 6.5);
      const perUnit = home + (fight - home) * duel.k;  // pixels for one unit of the scene
      return { distance: clamp(size.height / (2 * Math.tan(HALF_FOV) * perUnit), 5.2, 30),
        shift: (size.height - free.bottom + free.top) / 2 - size.height / 2 };
    }

    function moveCamera(dt) {
      if (!view.held && Math.abs(view.spin) > 0.002) {
        view.to.azimuth += view.spin * dt;
        view.spin *= Math.pow(0.08, dt);
      }
      duel.k += (duel.to - duel.k) * ease(3.4, dt);
      if (Math.abs(duel.to - duel.k) < 0.001) duel.k = duel.to;
      duel.shake *= Math.pow(0.012, dt);
      duel.punch *= Math.pow(0.05, dt);
      duel.focus.lerp(duel.aim, ease(4, dt));
      const { distance, shift } = framing();
      view.distance += (distance - view.distance) * ease(6.3, dt);
      view.shift += (shift - view.shift) * ease(7, dt);
      view.azimuth += (view.to.azimuth - view.azimuth) * ease(options.follow || 9, dt);
      view.polar += (view.to.polar - view.polar) * ease(options.follow || 9, dt);
      view.zoom += (view.to.zoom - view.zoom) * ease(8, dt);
      placeCamera();
    }

    function placeCamera() {
      const radius = view.distance * view.zoom * (1 - duel.punch), polar = view.polar + (duel.polar - view.polar) * duel.k, sin = Math.sin(polar);
      const { x, y, z } = duel.focus, jolt = () => (Math.random() - 0.5) * duel.shake;
      camera.position.set(radius * sin * Math.sin(view.azimuth) + x + jolt(), radius * Math.cos(polar) + 0.08 + y + jolt(), radius * sin * Math.cos(view.azimuth) + z);
      camera.lookAt(x, 0.05 + y, z);
      camera.setViewOffset(size.width, size.height, 0, -view.shift, size.width, size.height);
      camera.updateMatrixWorld();
    }

    function resize() {
      size.width = Math.max(1, canvas.clientWidth);
      size.height = Math.max(1, canvas.clientHeight);
      camera.aspect = size.width / size.height;
      renderer.setPixelRatio(Math.min(root.devicePixelRatio || 1, LEVELS[quality.level].ratio));
      renderer.setSize(size.width, size.height, false);
      cosmos.state.spread = clamp(size.width / Math.max(1, size.height) * 1.15, 0.8, 1);
      placeCamera();
    }

    // --- Quality ------------------------------------------------------------------------------------------------
    const quality = { level: 0, average: 16, slow: 0, fast: 0, drops: 0, locked: false, sparks: 1 };

    /** How much varnish the worn skin has when the phone can afford it. */
    const varnish = () => (mascot.skinLook.surface ? mascot.body.setSurface(mascot.skinLook.surface).clearcoat : mascot.skinLook.clear || 0.55);

    function setQuality(level) {
      quality.level = clamp(level, 0, LEVELS.length - 1);
      const q = LEVELS[quality.level];
      quality.sparks = q.sparks;
      cosmos.dust.geometry.setDrawRange(0, q.dust);
      cosmos.dust.visible = q.dust > 0;
      cosmos.orbits.children.forEach((ring, i) => { ring.visible = i < q.rings; });
      mascot.body.material.clearcoat = q.varnish ? varnish() : 0;
      quality.slow = quality.fast = 0;
      resize();
    }

    function watchQuality(ms) {
      if (quality.locked || ms > 250) return;  // A single long pause is the browser, not the drawing.
      quality.average += (ms - quality.average) * 0.06;
      if (quality.average > 21) quality.slow += ms; else quality.slow = Math.max(0, quality.slow - ms * 2);
      if (quality.average < 17.2) quality.fast += ms; else quality.fast = 0;
      if (quality.slow > 900 && quality.level < LEVELS.length - 1) {
        quality.drops += 1;
        quality.average = 17;
        setQuality(quality.level + 1);
      } else if (quality.fast > 12000 && quality.level > 0 && quality.drops < 4) {
        setQuality(quality.level - 1);
      }
    }

    // --- Frame loop ---------------------------------------------------------------------------------------------
    const moods = LUMI.createMoods();
    const look = { x: 0, y: 0, leanX: 0, leanY: 0 };
    const tasks = [];
    const faceWorld = new THREE.Vector3();
    const accent = new THREE.Color();
    let handle = 0, last = 0, running = false, lost = false, night = 0;
    const frames = [];  // the last frame times, for measurements

    function step(dt) {
      const pose = moods.update(dt);
      mascot.update(dt, pose, look);
      cosmos.state.center.copy(mascot.rig.position);
      moveCamera(dt);
      mascot.rig.updateMatrixWorld();
      faceWorld.set(0, 0, 0.2).applyMatrix4(mascot.rig.matrixWorld);
      cosmos.update(dt, pose, camera, faceWorld);
      for (let i = 0; i < tasks.length; i++) tasks[i](dt, pose);

      night = pose.night;
      accent.setRGB(pose.red / 255, pose.green / 255, pose.blue / 255);
      if (mascot.skin === "holo" && pose.light < 1) accent.setHSL((cosmos.time.now * 0.12) % 1, 0.85, 0.62);
      day.accent.color.copy(accent);
      day.accent.intensity = pose.light * (1 - night * 0.35);
      day.sky.intensity = 0.85 - night * 0.42;
      day.key.intensity = 1.15 - night * 0.8;
      day.fill.intensity = 0.65 + night * 0.15;
      day.rim.intensity = 0.75 - night * 0.2;
      renderer.toneMappingExposure = 0.96 - night * 0.16;
    }

    function frame(now) {
      handle = root.requestAnimationFrame(frame);
      const ms = last ? now - last : 16;
      last = now;
      frames.push(ms);
      if (frames.length > 600) frames.shift();
      watchQuality(ms);
      // A slow phone draws fewer pictures, but LUMI keeps time: several small steps, which cost nothing next to the drawing.
      for (let left = clamp(ms, 1, 250); left > 0 && running; left -= 50) step(Math.min(left, 50) / 1000);
      renderer.render(scene, camera);
    }

    function start() {
      if (running || lost) return;
      running = true;
      last = 0;
      handle = root.requestAnimationFrame(frame);
    }

    function stop() {
      running = false;
      root.cancelAnimationFrame(handle);
    }

    const events = new AbortController();
    const on = (target, name, run) => target.addEventListener(name, run, { signal: events.signal });
    on(document, "visibilitychange", () => (document.hidden ? stop() : start()));
    on(canvas, "webglcontextlost", (event) => {
      event.preventDefault();
      lost = true;
      stop();
      if (options.onLost) options.onLost();
    });
    on(canvas, "webglcontextrestored", () => {
      lost = false;
      setQuality(Math.min(quality.level + 1, LEVELS.length - 1));
      start();
      if (options.onRestored) options.onRestored();
    });
    const watcher = new ResizeObserver(resize);
    watcher.observe(canvas);

    // --- Touch --------------------------------------------------------------------------------------------------
    const ray = new THREE.Raycaster();
    const ndc = new THREE.Vector2();
    const inside = new THREE.Vector3();

    /** What is under a screen point: ``{zone, point}``, ``{satellite}`` or null. Zones are those of the server. */
    function pick(x, y) {
      const box = canvas.getBoundingClientRect();
      ndc.set((x - box.left) / box.width * 2 - 1, -((y - box.top) / box.height * 2 - 1));
      ray.setFromCamera(ndc, camera);
      let best = null;
      const test = (mesh, make) => {
        const was = mesh.visible;
        mesh.visible = true;
        const hit = ray.intersectObject(mesh)[0];
        mesh.visible = was;
        if (hit && (!best || hit.distance < best.distance)) best = { distance: hit.distance, ...make(hit) };
      };
      for (const [mesh, zone] of mascot.touchables) {
        test(mesh, (hit) => {
          mascot.rig.worldToLocal(inside.copy(hit.point));
          const own = zone || (inside.y > 0.34 ? "head" : inside.z > 0 && inside.y < -0.12 && Math.abs(inside.x) < 0.6 ? "belly" : "body");
          return { zone: own, point: hit.point.clone() };
        });
      }
      cosmos.touchables.forEach((mesh, index) => {
        const { holder, pull } = cosmos.satellites[index];
        // One that has come to the finger hangs in front of LUMI: the next tap there is still for LUMI.
        if (holder.visible && pull < 0.05) test(mesh, (hit) => ({ satellite: index, point: hit.point.clone() }));
      });
      return best;
    }

    /** The 3D point under a screen position at the distance of ``depth`` in front of LUMI. */
    function pointAt(x, y, depth = 1.2) {
      const box = canvas.getBoundingClientRect();
      ndc.set((x - box.left) / box.width * 2 - 1, -((y - box.top) / box.height * 2 - 1));
      ray.setFromCamera(ndc, camera);
      const far = camera.position.length() - depth;
      return ray.ray.at(far, new THREE.Vector3());
    }

    function toScreen(point) {
      const box = canvas.getBoundingClientRect();
      const p = point.clone().project(camera);
      return { x: box.left + (p.x + 1) / 2 * box.width, y: box.top + (1 - p.y) / 2 * box.height };
    }

    setQuality(options.quality || 0);
    view.distance = framing().distance;

    return {
      renderer, scene, camera, mascot, cosmos, moods, look, view, quality, frames, envMap, duel,
      start, stop, step, resize, pick, pointAt, toScreen, setQuality,
      get lost() { return lost; },
      get running() { return running; },
      get facing() { return Math.cos(view.azimuth); },
      render: () => renderer.render(scene, camera),
      onFrame(task) { tasks.push(task); return () => tasks.splice(tasks.indexOf(task), 1); },
      setSkin(name) {
        const looks = mascot.setSkin(name);
        cosmos.setSkin(looks);
        if (!LEVELS[quality.level].varnish) mascot.body.material.clearcoat = 0;
      },
      setFree(top, bottom, jump) {
        free.top = top;
        free.bottom = bottom;
        if (jump) { const f = framing(); view.distance = f.distance; view.shift = f.shift; placeCamera(); }
      },
      turn(dx, dy) {
        view.to.azimuth -= dx * 0.0085;
        view.to.polar = clamp(view.to.polar - dy * 0.0075, 0.35, Math.PI - 0.5);
        view.spin = 0;
      },
      hold(on) { view.held = on; if (on) view.spin = 0; },
      fling(speed) { view.spin = clamp(-speed * 0.0085, -9, 9); },
      zoom(ratio) { view.to.zoom = clamp(view.to.zoom * ratio, 0.62, 1.65); },
      /** Back to the front by the shortest way round. */
      faceFront() {
        const turn = Math.PI * 2;
        view.spin = 0;
        view.to.azimuth = Math.round(view.to.azimuth / turn) * turn + HOME.azimuth;
        view.to.polar = HOME.polar;
        view.to.zoom = 1;
      },
      dispose() {
        stop();
        events.abort();
        watcher.disconnect();
        tasks.length = 0;
        scene.traverse((node) => {
          if (node.geometry) node.geometry.dispose();
          for (const material of [].concat(node.material || [])) {
            for (const value of Object.values(material)) if (value && value.isTexture) value.dispose();
            material.dispose();
          }
        });
        envMap.dispose();
        renderer.dispose();
        renderer.forceContextLoss();
      },
    };
  }

  Object.assign(LUMI, { createStage, hasWebGL, QUALITY_LEVELS: LEVELS });
})(typeof window === "undefined" ? globalThis : window);
