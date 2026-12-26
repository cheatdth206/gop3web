"""The hundred forms, eighteen weapons and five mounts: the browser holds the same table as the server and can build it all."""
import json
import re
import subprocess
from pathlib import Path

from browser_helpers import run_in_browser
from lumi_helpers import *  # noqa: F401,F403
from scripts.build_lumi_registry import TARGET, build
from services.lumi import arsenal, catalog, skin_registry

ROOT = Path(__file__).resolve().parents[1]
JS = ROOT / "static/js/lumi"
IMAGES = ROOT / "static/img/lumi"


def test_the_browser_table_is_up_to_date():
    assert TARGET.read_text(encoding="utf-8") == build(), "run: python scripts/build_lumi_registry.py"


def test_the_engine_knows_every_part_surface_weapon_and_mount():
    found = json.loads(subprocess.run(["node", "-e", """
      const [three, dir] = process.argv.slice(1);
      globalThis.window = globalThis;
      window.THREE = require(three);
      for (const name of ['registry', 'body', 'kit', 'parts', 'weapons']) require(`${dir}/${name}.js`);
      console.log(JSON.stringify({ parts: LUMI.PART_STYLES, weapons: LUMI.WEAPON_CODES, mounts: LUMI.MOUNT_CODES }));
    """, str(ROOT / "static/vendor/three/three.r128.min.js"), str(JS)], capture_output=True, text=True, check=True).stdout)
    assert {kind: set(styles) for kind, styles in found["parts"].items()} == {kind: set(styles) for kind, styles in skin_registry.PARTS.items()}
    assert set(found["weapons"]) == set(arsenal.WEAPONS) and len(found["weapons"]) == 18
    assert set(found["mounts"]) == set(arsenal.MOUNTS) and len(found["mounts"]) == 5
    surfaces = re.search(r"const SURFACES = \{(.*?)\n  \};", (JS / "body.js").read_text(), re.S).group(1)
    assert set(re.findall(r"^    (\w+):", surfaces, re.M)) >= set(skin_registry.SHADERS)


def test_every_form_has_its_picture():
    for skin in skin_registry.SKIN_REGISTRY:
        assert (IMAGES / f"skin-{skin.code}.webp").stat().st_size > 2000, skin.code
    assert {item.code for item in catalog.ITEMS.values() if item.form} | {catalog.FIRST_FORM.code} == {skin.code for skin in skin_registry.SKIN_REGISTRY}


def test_the_browser_builds_and_puts_away_every_form_weapon_and_mount(lumi_db):
    """All of them are worn once on a real stage. Nothing may stay behind in the scene or in the graphics memory."""
    made = run_in_browser(r"""
      const page = await open(null, { viewport: { width: 300, height: 400 } });
      await page.goto(base + '/lumi');
      return page.evaluate(async () => {
        const canvas = document.createElement('canvas');
        canvas.style.cssText = 'position:fixed;left:0;top:0;width:160px;height:200px';
        document.body.append(canvas);
        const stage = LUMI.createStage(canvas, { still: true }), wardrobe = LUMI.createWardrobe(stage), meshes = () => { let n = 0; stage.scene.traverse((o) => { n += o.isMesh || o.isPoints || o.isLine ? 1 : 0; }); return n; };
        stage.render();
        const memory = stage.renderer.info.memory, bare = meshes(), held = [memory.geometries, memory.textures], forms = {}, arms = {};
        for (const code of Object.keys(LUMI.REGISTRY.skins)) { stage.setSkin(code); wardrobe.dress(code); stage.step(1 / 60); stage.render(); forms[code] = meshes() - bare; }
        wardrobe.dress('');
        for (const code of LUMI.WEAPON_CODES) { wardrobe.arm(code, 15); stage.step(1 / 60); stage.render(); arms[code] = meshes() - bare; }
        wardrobe.arm('');
        for (const code of LUMI.MOUNT_CODES) { wardrobe.ride(code); stage.step(1 / 60); stage.render(); arms[code] = meshes() - bare; }
        wardrobe.ride('');
        stage.render();
        const left = meshes() - bare, kept = [memory.geometries - held[0], memory.textures - held[1]];
        stage.dispose();
        return { forms, arms, left, kept };
      });
    """)
    assert len(made["forms"]) == 100 and min(made["forms"].values()) >= 1, made["forms"]
    assert len(made["arms"]) == 23 and min(made["arms"].values()) >= 1, made["arms"]
    assert made["left"] == 0 and max(made["kept"]) <= 8, made  # a few shared pictures may stay for the next form
