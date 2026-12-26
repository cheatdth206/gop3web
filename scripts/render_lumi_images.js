/* Renders the pictures in static/img/lumi from the real 3D model: shop items, skins, light mode, splash.
   Run again after changing a model or a skin:  node scripts/render_lumi_images.js
   One part only, so that several can run at the same time:  node scripts/render_lumi_images.js base | items | forms 1-50
   Needs Playwright with Chromium. */
"use strict";
const fs = require("fs");
const http = require("http");
const path = require("path");
const { chromium } = require("playwright");

const ROOT = path.resolve(__dirname, "..");
const OUT = path.join(ROOT, "static/img/lumi");
const SCRIPTS = ["vendor/three/three.r128.min.js", ...["registry", "moods", "body", "face", "mascot", "cosmos", "stage", "effects", "items", "kit", "parts", "weapons", "wardrobe", "lite"].map((name) => `js/lumi/${name}.js`)];
const PAGE = `<!doctype html><body style="margin:0"><canvas id="c" style="width:480px;height:480px;display:block"></canvas>${SCRIPTS.map((s) => `<script src="/static/${s}"></script>`).join("")}`;

const [part = "all", range = "1-100"] = process.argv.slice(2);
const [first, last] = range.split("-").map(Number);

function render({ part, first, last }) {
  const { LUMI, document } = window;
  const canvas = document.getElementById("c"), out = {};
  let seed = 7;
  Math.random = () => { seed = (seed * 16807) % 2147483647; return seed / 2147483647; };  // same pictures every run
  const stage = LUMI.createStage(canvas, { still: true }), wardrobe = LUMI.createWardrobe(stage);
  const { mascot, cosmos, moods, view } = stage;
  const settle = (seconds) => { for (let i = 0; i < seconds * 60; i++) stage.step(1 / 60); };
  const sheet = (columns, rows, size) => {
    const board = document.createElement("canvas");
    board.width = columns * size;
    board.height = rows * size;
    const c = board.getContext("2d");
    c.imageSmoothingQuality = "high";
    let index = 0;
    return {
      add(crop = 1, lift = 0) {
        stage.render();
        const side = canvas.width * crop, x = (canvas.width - side) / 2, y = (canvas.height - side) / 2 + lift * canvas.height;
        c.drawImage(canvas, x, y, side, side, (index % columns) * size, Math.floor(index / columns) * size, size, size);
        index += 1;
      },
      save: (name, quality) => { out[name] = board.toDataURL("image/webp", quality); },
    };
  };
  const one = (name, size, crop, lift) => { const s = sheet(1, 1, size); s.add(crop, lift); s.save(name, 0.86); };

  // Satellites, rings and the hypercube move on their own in light mode, so the pictures leave them out.
  cosmos.group.traverse((node) => node.layers.set(1));
  view.azimuth = view.to.azimuth = 0;
  view.zoom = view.to.zoom = 1.12;  // room for the crown and the shadow in every pose
  const still = () => stage.step(1e-6);
  /** Draw only one worn thing. The body stays as an invisible shape that hides the far side of it. */
  const only = (thing, masked, draw) => {
    const was = [];
    stage.scene.traverse((node) => {
      let mine = false;
      for (let up = node; up; up = up.parent) if (up === thing) mine = true;
      if (!mine && (node.isMesh || node.isPoints || node.isLine || node.isSprite)) { was.push([node, node.visible]); node.visible = false; }
    });
    mascot.body.star.visible = masked;
    mascot.body.star.material.colorWrite = false;
    draw();
    mascot.body.star.material.colorWrite = true;
    for (const [node, visible] of was) node.visible = visible;
  };

  // The hundred forms have one picture each, for the codex, the lists and light mode.
  if (part === "forms" || part === "all") {
    view.azimuth = view.to.azimuth = -0.26;
    view.zoom = view.to.zoom = 1.18;
    for (const [code, form] of Object.entries(LUMI.REGISTRY.skins)) {
      if (form.no < first || form.no > last) continue;
      stage.setSkin(code);
      wardrobe.dress(code);
      settle(1.2);
      one(`skin-${code}`, 340, 0.94, 0);
    }
    wardrobe.dress("light");
    stage.setSkin("light");
    view.azimuth = view.to.azimuth = 0;
    view.zoom = view.to.zoom = 1.12;
  }
  if (part === "forms") return out;

  stage.setSkin("light");
  settle(2);
  if (part !== "items") {
  one("splash", 440, 1);

  // Every skin and every accessory is drawn at the same instant of a pose, so light mode can lay them over each other.
  const skins = Object.keys(LUMI.SKIN_LOOKS), sheets = {};
  for (const name of [...skins, ...LUMI.ACCESSORIES]) sheets[name] = sheet(4, 3, 320);
  for (const pose of LUMI.LITE_POSES) {
    const mood = ["calm", "energetic", "hungry", "sleepy", "lonely", "asleep"].includes(pose) ? pose : "calm";
    moods.setMood(mood);
    moods.setEmotion(mood === pose || pose === "chewing" ? "" : pose);
    if (pose === "chewing") moods.act("chewing", 9);
    settle(2.4);
    for (const skin of skins) {
      stage.setSkin(skin);
      still();
      sheets[skin].add();
      if (pose === "calm") one(`skin-${skin}`, 192, 0.76, 0.02);
    }
    for (const code of LUMI.ACCESSORIES) {
      wardrobe.wear("accessory", code);
      still();
      only(mascot.rig.children.slice(-1)[0], true, () => sheets[code].add());
    }
    wardrobe.wear("accessory", "");
  }
  for (const [name, board] of Object.entries(sheets)) board.save(`lite-${name}`, 0.8);
  moods.end("chewing");
  settle(1.5);

  stage.setSkin("light");
  for (const code of LUMI.AURAS) {
    wardrobe.wear("aura", code);
    settle(0.6);
    one(`item-${code}`, 192, 0.94, 0);
    only(cosmos.group.children.slice(-1)[0], false, () => one(`lite-${code}`, 400, 1));
  }
  wardrobe.wear("aura", "");
  for (const code of LUMI.ACCESSORIES) {
    wardrobe.wear("accessory", code);
    if (code !== "bow_sakura") view.azimuth = view.to.azimuth = -0.35;
    settle(0.6);
    one(`item-${code}`, 192, 0.72, code === "bow_sakura" ? -0.05 : 0.02);
    view.azimuth = view.to.azimuth = 0;
  }

  }

  mascot.world.visible = false;
  cosmos.ground.visible = false;
  view.polar = view.to.polar = 1.36;
  // Each model is fitted to the same box, so a big cake and a small bar of soap sit alike in the shop.
  const fit = (item) => new THREE.Box3().setFromObject(item);
  const largest = (box) => Math.max(...box.getSize(new THREE.Vector3()).toArray());
  const reference = LUMI.createItem("star_milk", mascot.materials);
  const target = largest(fit(reference)) * 3.6;
  for (const code of LUMI.ITEM_CODES) {
    const item = LUMI.createItem(code, mascot.materials);
    item.rotation.set(0.1, -0.35, 0);
    item.scale.setScalar(target / largest(fit(item)));
    stage.scene.add(item);
    const box = fit(item), middle = box.getCenter(new THREE.Vector3());
    item.position.x -= middle.x;
    item.position.y -= middle.y;
    stage.step(0.001);
    one(`item-${code}`, 192, 0.76, 0);
    stage.scene.remove(item);
  }
  // Weapons lie across the picture, mounts stand a little turned.
  const BIG = { blade: 1.3, cannon: 0.86, reaper: 1.2, staff: 1.2, bow: 1.15, aegis: 0.94 };
  const arms = [...LUMI.WEAPON_CODES.map((code) => [code, LUMI.createWeapon(code, 7), -0.5]), ...LUMI.MOUNT_CODES.map((code) => [code, LUMI.createMount(code), 0])];
  for (const [code, thing, lean] of arms) {
    const holder = new THREE.Group(), solid = new THREE.Box3();
    holder.add(thing.group);
    stage.scene.add(holder);
    if (thing.system === "cannon") thing.group.children[1].visible = false;  // one of the pair is enough
    for (let i = 0; i < 40; i++) thing.update(1 / 60, new THREE.Vector3(), 0);
    holder.rotation.set(0.1, thing.system === "cannon" ? -1.25 : lean ? -0.5 : -0.4, thing.system === "cannon" ? -0.12 : lean);
    holder.updateMatrixWorld(true);
    const measure = () => holder.traverseVisible((node) => { if (node.isMesh && node.material.blending !== THREE.AdditiveBlending) solid.expandByObject(node); });
    measure();
    holder.scale.setScalar(target / largest(solid) * (BIG[thing.system] || 1.08));
    holder.updateMatrixWorld(true);
    solid.makeEmpty();
    measure();
    const middle = solid.getCenter(new THREE.Vector3());
    holder.position.x -= middle.x;
    holder.position.y -= middle.y;
    stage.step(0.001);
    one(`item-${code}`, 192, 0.76, 0);
    stage.scene.remove(holder);
  }
  stage.dispose();
  return out;
}

(async () => {
  const types = { ".js": "text/javascript" };
  const server = http.createServer((request, response) => {
    if (request.url === "/") { response.setHeader("Content-Type", "text/html; charset=utf-8"); response.end(PAGE); return; }
    const file = path.join(ROOT, path.normalize(request.url));
    if (!file.startsWith(path.join(ROOT, "static")) || !fs.existsSync(file)) { response.statusCode = 404; response.end(); return; }
    response.setHeader("Content-Type", types[path.extname(file)] || "application/octet-stream");
    response.end(fs.readFileSync(file));
  }).listen(0, "127.0.0.1");
  await new Promise((resolve) => server.once("listening", resolve));
  const browser = await chromium.launch({ args: ["--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"] });
  try {
    const page = await browser.newPage({ viewport: { width: 480, height: 480 }, deviceScaleFactor: 2 });
    page.on("pageerror", (error) => { console.error(error); process.exitCode = 1; });
    await page.goto(`http://127.0.0.1:${server.address().port}/`);
    const pictures = await page.evaluate(render, { part, first, last });
    fs.mkdirSync(OUT, { recursive: true });
    for (const [name, url] of Object.entries(pictures)) {
      const data = Buffer.from(url.split(",")[1], "base64");
      fs.writeFileSync(path.join(OUT, `${name}.webp`), data);
      console.log(`${name}.webp ${(data.length / 1024).toFixed(1)} KB`);
    }
  } finally {
    await browser.close();
    server.close();
  }
})();
