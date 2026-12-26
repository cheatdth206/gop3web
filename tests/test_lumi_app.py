"""The Mini App at /lumi in a real browser: gestures, care, shop, chat, locks, lost connections, no WebGL.

The server is the real one on a temporary database. Telegram's script is replaced by a small stand-in, and the
fingers are real touch events sent through the browser's debugging protocol.
"""
import json
import re
import subprocess
from pathlib import Path

import pytest

from browser_helpers import run_in_browser
from lumi_helpers import *  # noqa: F401,F403
from lumi_helpers import add_order, add_user, init_data
from models_lumi import LumiChat, LumiInventory, LumiLedger, LumiPet
from services.lumi import catalog, clock, settings as lumi_settings

ROOT = Path(__file__).resolve().parents[1]
JS = ROOT / "static/js/lumi"
IMAGES = ROOT / "static/img/lumi"
NO_WEBGL = ("--disable-gpu", "--disable-3d-apis")

PRELUDE = r"""
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
/** Open the Mini App on a phone. ``sdk``: with the stand-in for Telegram's script. */
async function phone(data, { width = 375, height = 700, sdk = false, wait = true, before, ...options } = {}) {
  const page = await open(null, { viewport: { width, height }, hasTouch: true, isMobile: true, ...options });
  page.setDefaultTimeout(30000);  // Without a graphics card a slow machine draws a few pictures a second.
  page.calls = [];
  page.on('request', (r) => { const url = new URL(r.url()); if (url.pathname.startsWith('/api/lumi/')) page.calls.push(url.pathname.slice(9)); });
  if (sdk) await page.route('https://telegram.org/**', (r) => r.fulfill({ contentType: 'text/javascript', body: `
    window.tg = { log: [], back: null, handlers: {} };
    const note = (name) => (...a) => { tg.log.push([name, ...a]); };
    window.Telegram = { WebApp: { initData: new URLSearchParams(location.hash.slice(1)).get('tgWebAppData') || '',
      isVersionAtLeast: () => true, ready: note('ready'), expand: note('expand'), setHeaderColor: note('header'), setBackgroundColor: note('page'),
      setBottomBarColor: note('bar'), disableVerticalSwipes: note('swipes'), openTelegramLink: note('link'), openLink: note('page-link'), close: note('close'),
      safeAreaInset: { top: 30, bottom: 20 }, contentSafeAreaInset: { top: 14, bottom: 0 }, viewportHeight: innerHeight, viewportStableHeight: innerHeight,
      onEvent(name, run) { tg.handlers[name] = run; }, offEvent(name) { delete tg.handlers[name]; tg.log.push(['off', name]); },
      BackButton: { show: note('back-show'), hide: note('back-hide'), onClick(run) { tg.back = run; }, offClick() { tg.back = null; } },
      HapticFeedback: { selectionChanged: note('select'), impactOccurred: note('impact'), notificationOccurred: note('notify') } } };` }));
  if (before) await before(page);
  await page.goto(base + '/lumi' + (data ? '#tgWebAppData=' + encodeURIComponent(data) + '&tgWebAppVersion=9.0' : ''));
  if (wait) {
    await page.waitForSelector('#app:not([hidden])', { timeout: 60000 });
    // Software drawing is slow: use the smallest picture and count what LUMI is told to do.
    await page.evaluate(() => {
      const { show, audio } = LUMI.app;
      window.seen = { pokes: 0, purrs: 0 };
      if (show.stage) {
        show.stage.quality.locked = true;
        show.stage.setQuality(4);
        const poke = show.stage.mascot.poke;
        show.stage.mascot.poke = (...a) => { seen.pokes += 1; return poke(...a); };
      }
      const purr = audio.purr;
      audio.purr = (on) => { if (on) seen.purrs += 1; return purr(on); };
    });
  }
  return page;
}
async function fingers(page) {
  const cdp = await page.context().newCDPSession(page);
  const send = (type, points) => cdp.send('Input.dispatchTouchEvent', { type, touchPoints: points.map(([x, y], id) => ({ x, y, id })) });
  return {
    send,
    async drag(from, to, steps = 8, lift = true) {
      await send('touchStart', [from]);
      for (let i = 1; i <= steps; i++) { await send('touchMove', [[from[0] + (to[0] - from[0]) * i / steps, from[1] + (to[1] - from[1]) * i / steps]]); await sleep(16); }
      if (lift) { await sleep(110); await send('touchEnd', []); }
    },
  };
}
const view = (page) => page.evaluate(() => { const { azimuth, zoom } = LUMI.app.show.stage.view.to; return { azimuth, zoom, ...window.seen }; });
/** Screen position of a point of LUMI's resting body. */
const spot = (page, x, y, z) => page.evaluate(([x, y, z]) => { const { stage } = LUMI.app.show; const p = stage.toScreen(stage.mascot.rig.localToWorld(new THREE.Vector3(x, y, z))); return [p.x, p.y]; }, [x, y, z]);
const points = (page) => page.evaluate(() => LUMI.app.state.points);
"""


def browse(body, args=(), **sessions):
    data = {name: value if isinstance(value, str) else init_data(value.telegram_id) for name, value in sessions.items()}
    return run_in_browser(f"const S = {json.dumps(data)};\n{PRELUDE}\n{body}", args)


@pytest.fixture
def customer(lumi_db, telegram, staff_messages):
    from routes import lumi

    lumi._recent.clear()
    return add_user(lumi_db())


def rows(model, user):
    with lumi_settings.new_session() as db:
        return db.query(model).filter(model.user_id == user.id).all()


def edit_pet(user, **values):
    with lumi_settings.new_session() as db:
        pet = db.get(LumiPet, user.id)
        for name, value in values.items():
            setattr(pet, name, value)
        db.commit()


def open_pet(user, **values):
    """The customer has been here before."""
    import app as app_mod
    from lumi_helpers import Api

    api = Api(app_mod.app.test_client(), user.telegram_id)
    api.do("/open")
    api.do("/touch", kind="poke", zone="belly")
    if values:
        edit_pet(user, **values)
    return api


@pytest.fixture
def web(lumi_db):
    import app as app_mod

    return app_mod.app.test_client()


# --- The page and its files ------------------------------------------------------------------------------------------

def test_page_is_private_and_carries_no_secret(web):
    response = web.get("/lumi")
    html = response.get_data(as_text=True)
    assert response.status_code == 200
    assert "no-store" in response.headers["Cache-Control"] and "noindex" in html
    config = json.loads(re.search(r'id="lumi-config">(.*?)</script>', html, re.S).group(1))
    assert set(config) == {"enabled", "points_on", "bot", "images", "version"} and config["enabled"] is True
    assert "not-a-real-customer-bot-token" not in html


def test_page_can_be_shown_inside_telegram_only(web):
    policies = [value for name, value in web.get("/lumi").headers if name.startswith("Content-Security-Policy")]
    assert any("frame-ancestors" in value and "web.telegram.org" in value for value in policies)
    assert "X-Frame-Options" not in web.get("/lumi").headers
    assert web.get("/").headers.get("X-Frame-Options")  # The shop itself is as closed as before.


def test_every_script_and_picture_exists():
    html = (ROOT / "templates/lumi.html").read_text()
    used = json.loads(re.search(r"for name in (\[.*?\])", html).group(1))
    assert sorted(used) == sorted(path.stem for path in JS.glob("*.js"))
    sheets = (JS / "sheets.js").read_text() + (JS / "lite.js").read_text()
    assert "item-" in sheets
    for item in catalog.ITEMS.values():
        name = f"skin-{item.code}" if item.kind == "skin" else f"item-{item.code}"
        if item.kind == "gem":  # The five levels of a gem share one picture.
            name = name.rsplit("_", 1)[0]
        assert (IMAGES / f"{name}.webp").is_file(), name
        if item.kind in ("aura", "accessory"):
            assert (IMAGES / f"lite-{item.code}.webp").is_file()
    for skin in [*catalog.FREE_SKINS, "skin_midnight", "skin_mint"]:
        assert (IMAGES / f"skin-{skin}.webp").is_file()
        assert skin == catalog.FIRST_FORM.code or (IMAGES / f"lite-{skin}.webp").is_file()  # A form is one picture there.


def test_every_item_mood_and_emotion_has_its_own_look():
    from services.lumi import ai_client

    result = subprocess.run(["node", "-e", """
      const [three, dir] = process.argv.slice(1);
      globalThis.window = globalThis;
      window.THREE = require(three);
      for (const name of ['moods', 'speech']) require(`${dir}/${name}.js`);
      const looks = {};
      for (const name of LUMI.EMOTIONS) { const moods = LUMI.createMoods(); moods.setEmotion(name); moods.settle(); looks[name] = { ...moods.update(0) }; }
      console.log(JSON.stringify({ moods: LUMI.MOODS, emotions: looks }));
    """, str(ROOT / "static/vendor/three/three.r128.min.js"), str(JS)], capture_output=True, text=True, check=True)
    looks = json.loads(result.stdout)
    assert set(looks["moods"]) == {"calm", "energetic", "hungry", "sleepy", "lonely", "dirty", "asleep"}
    emotions = looks["emotions"]
    assert set(emotions) == {"joy", "love", "hungry", "sleepy", "battle", "proud", "wink"} == set(ai_client.EMOTIONS)
    colours = ("red", "green", "blue", "light")
    faces = {json.dumps({k: v for k, v in look.items() if k not in colours}, sort_keys=True) for look in emotions.values()}
    assert len(faces) == 7  # Different without looking at the colour.
    items, wardrobe = (JS / "items.js").read_text(), (JS / "wardrobe.js").read_text()
    for item in catalog.ITEMS.values():
        if item.form or item.kind in ("weapon", "mount", "gem"):  # Built from data: tests/test_lumi_registry.py
            continue
        source = wardrobe if item.kind in ("aura", "accessory") else (JS / "mascot.js").read_text() if item.kind == "skin" else items
        assert re.search(rf"\b{item.code}\b", source), item.code


def test_vietnamese_is_typed_in_whole_letters_and_long_answers_in_pages():
    result = subprocess.run(["node", "-e", """
      require(process.argv[1]);
      const { clusters, pagesOf } = globalThis.LUMI;
      const long = 'Mình đang rất vui nè. '.repeat(14);
      console.log(JSON.stringify([clusters('Ế 👨‍👩‍👧 ệ!'), pagesOf(long), long]));
    """, str(JS / "speech.js")], capture_output=True, text=True, check=True)
    letters, pages, long = json.loads(result.stdout)
    assert letters == ["Ế", " ", "👨‍👩‍👧", " ", "ệ", "!"]
    assert len(pages) > 1 and all(len(page) <= 110 for page in pages) and " ".join(pages) == long.strip()


# --- Gestures --------------------------------------------------------------------------------------------------------

def test_gestures_do_not_mix(customer):
    open_pet(customer)
    result = browse(r"""
      const page = await phone(S.me);
      const f = await fingers(page);
      await sleep(2600);
      const out = {};
      const chest = await spot(page, 0, 0.25, 0.7), head = await spot(page, 0, 0.8, 0.5), side = [22, chest[1] + 60];
      const start = await view(page);

      // Both at once: on a slow machine a pause here would grow into a stroke.
      await Promise.all([f.send('touchStart', [chest]), f.send('touchEnd', [])]);
      await sleep(100); out.tap = await view(page);

      await f.drag(head, chest, 10); await sleep(100); out.stroke = await view(page);

      await f.drag(side, [side[0] + 130, side[1]], 10); await sleep(100); out.turn = await view(page);

      await Promise.all([f.send('touchStart', [chest]), f.send('touchCancel', [])]); await sleep(60);
      out.cancel = await view(page);

      // The second finger lands while the first is still deciding: a pinch, never a tap.
      await Promise.all([f.send('touchStart', [chest]), f.send('touchStart', [chest, [chest[0] + 60, chest[1]]])]);
      for (let i = 1; i < 12; i++) await f.send('touchMove', [[chest[0] - i * 5, chest[1]], [chest[0] + 60 + i * 5, chest[1]]]);
      await f.send('touchEnd', []); await sleep(60); out.pinch = await view(page);
      for (let round = 0; round < 6; round++) {
        await f.send('touchStart', [[100, chest[1]], [130, chest[1]]]);
        await f.send('touchMove', [[10, chest[1]], [360, chest[1]]]);
        await f.send('touchEnd', []);
      }
      out.closest = (await view(page)).zoom;
      for (let round = 0; round < 6; round++) {
        await f.send('touchStart', [[10, chest[1]], [360, chest[1]]]);
        await f.send('touchMove', [[100, chest[1]], [130, chest[1]]]);
        await f.send('touchEnd', []);
      }
      out.farthest = (await view(page)).zoom;

      // Losing the page in the middle of a stroke ends it.
      const at = await spot(page, 0, 0.25, 0.7);
      await page.evaluate(() => document.addEventListener('pointerdown', () => window.dispatchEvent(new Event('blur')), { once: true }));
      await f.send('touchStart', [at]); await sleep(20);
      await f.send('touchEnd', []); await sleep(40); out.blur = await view(page);

      // A button above the stage never reaches LUMI.
      const box = await page.locator('#points-button').boundingBox();
      await page.touchscreen.tap(box.x + box.width / 2, box.y + box.height / 2); await sleep(200); out.hud = await view(page);
      return { start, ...out };
    """, me=customer)
    start = result["start"]
    assert (start["pokes"], start["purrs"]) == (0, 0)
    assert (result["tap"]["pokes"], result["tap"]["purrs"]) == (1, 0)
    assert (result["stroke"]["pokes"], result["stroke"]["purrs"]) == (1, 1)
    assert result["stroke"]["azimuth"] == pytest.approx(start["azimuth"], abs=1e-6)  # Petting does not turn LUMI.
    assert abs(result["turn"]["azimuth"] - start["azimuth"]) > 0.7
    for name in ("turn", "cancel", "pinch", "blur", "hud"):
        assert (result[name]["pokes"], result[name]["purrs"]) == (1, 1), name
    assert result["pinch"]["zoom"] < 0.9
    assert (result["closest"], result["farthest"]) == (pytest.approx(0.62), pytest.approx(1.65))


def test_full_turn_back_to_front_and_no_reward_for_turning(customer):
    open_pet(customer)
    before = rows(LumiPet, customer)[0].exp
    result = browse(r"""
      const page = await phone(S.me);
      const f = await fingers(page);
      await sleep(2600);
      page.calls.length = 0;
      const y = (await spot(page, 0, -0.2, 0.7))[1] + 40;
      const angles = [];
      for (let i = 0; i < 6; i++) { await f.drag([18, y], [340, y], 6); await sleep(60); angles.push((await view(page)).azimuth); if (i === 0) await sleep(900);
        if (i === 0) angles.push(await page.locator('#front').isVisible()); }
      const calls = page.calls.filter((name) => name === '/touch').length;
      await page.evaluate(() => { LUMI.app.show.stage.view.to.azimuth = LUMI.app.show.stage.view.azimuth = 2.8; });
      await page.waitForSelector('#front:not([hidden])');
      await page.click('#front');
      await page.waitForSelector('#front', { state: 'hidden' });
      return { angles, calls, facing: await page.evaluate(() => LUMI.app.show.stage.facing) };
    """, me=customer)
    first, shown, *rest = result["angles"]
    assert shown is True and abs(rest[-1]) > 2 * 3.1416  # All the way round and further.
    assert result["calls"] == 0 and result["facing"] > 0.8
    assert rows(LumiPet, customer)[0].exp == before


# --- Shop, care, lost connections ------------------------------------------------------------------------------------

def test_buying_once_and_eating_once_when_answers_get_lost(lumi_db, customer):
    add_order(lumi_db(), "MXH9001", 40_000, user=customer)
    result = browse(r"""
      const page = await phone(S.me);
      await sleep(4200);
      const start = await points(page);
      let lost = 0;
      // The write reaches the server, the answer does not reach the phone.
      for (const name of ['buy', 'use']) await page.route('**/api/lumi/' + name, async (r) => { await r.fetch(); lost += 1; await r.abort(); }, { times: 1 });
      await page.click('[data-action=shop]');
      await page.click('[data-key=locket_candy]');
      const shown = await page.locator('.sheet').last().innerText();
      await page.locator('[data-key=buy]').dblclick();
      await page.waitForFunction((n) => LUMI.app.state.points < n, start);
      await sleep(400);
      const bought = await page.evaluate(() => [LUMI.app.state.points, LUMI.app.shop.length]);
      await page.locator('[data-key=use]').last().click();
      await page.waitForFunction(() => LUMI.app.state.exp_in_level > 0);
      return { start, shown, bought: bought[0], end: await points(page), lost, fullness: await page.evaluate(() => LUMI.app.state.stats.fullness),
        connection: await page.locator('#connection').isVisible() };
    """, me=customer)
    assert result["lost"] == 2 and result["connection"] is False
    assert result["bought"] == result["end"] == result["start"] - 8
    assert "8 điểm" in result["shown"]
    purchases = [row.points for row in rows(LumiLedger, customer) if row.kind == "purchase"]
    assert purchases == [-8]
    assert [(row.item_code, row.quantity) for row in rows(LumiInventory, customer) if row.item_code == "locket_candy"] == [("locket_candy", 0)]
    assert result["fullness"] >= 90 and rows(LumiPet, customer)[0].exp == 8


def test_try_before_buying_then_own_it_for_good(lumi_db, customer):
    add_order(lumi_db(), "MXH9002", 60_000, user=customer)
    result = browse(r"""
      const page = await phone(S.me);
      await sleep(4200);
      const look = () => page.evaluate(() => { const names = []; LUMI.app.show.stage.scene.traverse((n) => { if (n.name && n.visible) names.push(n.name); }); return [document.documentElement.dataset.skin, LUMI.app.state.skin, LUMI.app.state.accessory]; });
      await page.click('[data-action=shop]');
      await page.click('[data-key=tab-skin]');
      await page.click('[data-key=skin_mint]');
      await page.click('[data-key=preview]');
      const trying = await look();
      await page.keyboard.press('Escape');
      await page.keyboard.press('Escape');
      await sleep(300);
      const left = await look();
      await page.click('[data-action=shop]');
      await page.click('[data-key=tab-accessory]');
      await page.click('[data-key=bow_sakura]');
      await page.click('[data-key=buy]');
      await page.waitForFunction(() => LUMI.app.state.accessory === 'bow_sakura' || LUMI.app.state.inventory.bow_sakura);
      await sleep(500);
      return { trying, left, buttons: await page.locator('.sheet [data-key=buy]').count(), points: await points(page) };
    """, me=customer)
    assert result["trying"][:2] == ["skin_mint", "light"]  # Seen on LUMI, not worn and not paid.
    assert result["left"][:2] == ["light", "light"]
    assert result["buttons"] == 0
    assert [row.points for row in rows(LumiLedger, customer) if row.kind == "purchase"] == [-35]


def test_graphics_lost_during_a_bite_do_not_hold_the_buttons(customer):
    open_pet(customer)
    result = browse(r"""
      const page = await phone(S.me);
      await sleep(2600);
      await page.click('[data-action=food]');
      await page.click('[data-key=star_milk]');
      await page.click('[data-key=use]');
      await page.waitForFunction(() => LUMI.app.state && document.querySelector('.stage-canvas'));
      await sleep(500);
      await page.evaluate(() => { window.gl = document.querySelector('.stage-canvas').getContext('webgl2') || document.querySelector('.stage-canvas').getContext('webgl'); gl.getExtension('WEBGL_lose_context').loseContext(); });
      await page.waitForSelector('.lite', { timeout: 9000 });
      await page.waitForFunction(() => LUMI.app.state.stats.fullness > 80, null, { timeout: 5000 });
      await page.click('[data-action=bath]');
      await page.waitForFunction(() => LUMI.app.cooldown('bathe') > 0, null, { timeout: 8000 });
      return await page.evaluate(() => LUMI.app.show.kind);
    """, me=customer)
    assert result == "lite"


def test_graphics_that_come_back_keep_the_3d_stage(customer):
    open_pet(customer)
    kind, running = browse(r"""
      const page = await phone(S.me);
      await sleep(1500);
      await page.evaluate(async () => { const c = document.querySelector('.stage-canvas'); const x = (c.getContext('webgl2') || c.getContext('webgl')).getExtension('WEBGL_lose_context');
        x.loseContext(); await new Promise((r) => setTimeout(r, 700)); x.restoreContext(); });
      await sleep(4600);
      return await page.evaluate(() => [LUMI.app.show.kind, LUMI.app.show.stage.running]);
    """, me=customer)
    assert (kind, running) == ("3d", True)


def test_without_webgl_the_pet_can_still_be_cared_for(customer):
    open_pet(customer)
    result = browse(r"""
      const page = await phone(S.me);
      await sleep(2200);
      const kind = await page.evaluate(() => LUMI.app.show.kind);
      const box = await page.locator('.lite-body').boundingBox();
      await page.touchscreen.tap(box.x + box.width / 2, box.y + box.height * 0.6);
      await page.click('[data-action=food]'); await page.click('[data-key=star_milk]'); await page.click('[data-key=use]');
      await page.waitForFunction(() => LUMI.app.state.daily_ready === false);
      await page.click('[data-action=sleep]');
      await page.waitForFunction(() => LUMI.app.state.sleeping);
      return { kind, pose: await page.locator('.lite').getAttribute('data-pose'), text: await page.locator('#meters').innerText() };
    """, NO_WEBGL, me=customer)
    assert result["kind"] == "lite" and result["pose"] == "asleep"
    assert "No" in result["text"] and "EXP" in result["text"]


# --- Chat ------------------------------------------------------------------------------------------------------------

def test_chat_on_the_stage_keeps_the_face_in_view(customer):
    open_pet(customer).do("/sleep")
    result = browse(r"""
      const page = await phone(S.me);
      await sleep(2600);
      await page.click('[data-action=chat]');
      await page.fill('.chat-input', 'Hôm nay cậu thế nào?');
      await page.click('.chat-send');
      await page.waitForFunction(() => document.getElementById('bubble').dataset.open === 'true');
      await sleep(900);
      const talk = await page.evaluate(() => ({ open: document.getElementById('bubble').dataset.open, sleeping: LUMI.app.state.sleeping }));
      await page.click('#bubble');  // Show everything at once.
      const words = await page.locator('#bubble').innerText();
      const face = await spot(page, 0, 0.1, 0.75), sheet = await page.locator('.sheet-chat').boundingBox();
      await page.setViewportSize({ width: 375, height: 360 });  // The keyboard opens.
      await sleep(500);
      const input = await page.locator('.chat-input').boundingBox(), send = await page.locator('.chat-send').boundingBox();
      return { talk, words, face: face[1], sheet: sheet.y, log: await page.locator('.sheet-chat').innerText(), bottoms: [input.y + input.height, send.y + send.height] };
    """, me=customer)
    assert result["talk"] == {"open": "true", "sleeping": True}  # Talking in a dream does not wake LUMI.
    assert result["words"].strip() and "Hôm nay cậu thế nào?" in result["log"]
    assert result["face"] < result["sheet"]
    assert max(result["bottoms"]) <= 360
    assert len(rows(LumiChat, customer)) >= 1


def test_asking_what_the_shop_sells_gives_the_list_and_a_page_to_tap(customer):
    open_pet(customer)
    result = browse(r"""
      const page = await phone(S.me, { sdk: true });
      await page.click('[data-action=chat]');
      await page.fill('.chat-input', 'dthub bán những gì');
      await page.click('.chat-send');
      await page.waitForSelector('.say-page');
      const link = page.locator('.say-page'), box = await link.boundingBox();
      const spoken = await page.locator('#bubble').textContent();
      await link.click();
      const opened = await page.evaluate(() => tg.log.filter(([name]) => name === 'page-link'));
      return { log: await page.locator('.says').innerText(), height: box.height, right: box.x + box.width, spoken, opened, still: await page.locator('.sheet-chat').isVisible() };
    """, me=customer)
    assert "Locket Gold" in result["log"] and "VietQR" in result["log"] and "http" not in result["log"] + result["spoken"]
    assert result["height"] >= 44 and result["right"] <= 375
    assert len(result["opened"]) == 1 and result["opened"][0][1].startswith("https://") and result["still"]


# --- Locks -----------------------------------------------------------------------------------------------------------

def test_lock_screens_say_why_and_show_nothing_private(lumi_db, customer):
    open_pet(customer)
    result = browse(r"""
      const out = {};
      const read = async (page) => { await page.waitForSelector('#gate:not([hidden])');
        return { text: await page.locator('#gate').innerText(), app: await page.locator('#app').isVisible(), all: await page.evaluate(() => document.querySelector('#app').textContent) }; };
      for (const name of ['none', 'wrong', 'old', 'stranger']) {
        const page = await phone(name === 'none' ? '' : S[name], { wait: false });
        out[name] = await read(page);
        if (name === 'stranger') { await page.click('#gate button'); await page.waitForURL(/t\.me|chrome-error/, { timeout: 4000 }).catch(() => null); }
        await page.context().close();
      }
      const page = await phone(S.me, { wait: false, before: (p) => p.route('**/api/lumi/open', (r) => r.abort(), { times: 1 }) });
      out.offline = await read(page);
      await page.click('#gate button');
      await page.waitForSelector('#app:not([hidden])');
      out.back = await page.locator('#gate').isVisible();
      return out;
    """, me=customer, wrong=init_data("555000111", token="1:other"), old=init_data("555000111", at=clock.now() - 90_000), stranger="" + init_data("999"))
    assert "Mở LUMI từ Telegram" in result["none"]["text"]
    assert "Phiên chưa hợp lệ" in result["wrong"]["text"]
    assert "hết hạn" in result["old"]["text"]
    assert "Liên kết tài khoản" in result["stranger"]["text"]
    assert "không bị khóa" in result["offline"]["text"] and "Thử lại" in result["offline"]["text"]
    assert result["back"] is False
    for name in ("none", "wrong", "old", "stranger", "offline"):
        assert result[name]["app"] is False
        assert "Mầm Sao" not in result[name]["all"] and "Nguyễn" not in result[name]["all"]


def test_a_session_that_dies_clears_the_screen(customer):
    open_pet(customer)
    text, left = browse(r"""
      const page = await phone(S.me);
      await sleep(1500);
      await page.route('**/api/lumi/bathe', (r) => r.fulfill({ status: 401, contentType: 'application/json', body: JSON.stringify({ ok: false, code: 'session_expired', message: '' }) }));
      await page.click('[data-action=bath]');
      await page.waitForSelector('#gate:not([hidden])');
      return [await page.locator('#gate').innerText(), await page.evaluate(() => [...document.querySelectorAll('[data-private]')].map((n) => n.textContent).join(''))];
    """, me=customer)
    assert "hết hạn" in text and left == ""


# --- Layout, Telegram, settings --------------------------------------------------------------------------------------

@pytest.mark.parametrize("size", [(320, 568), (375, 812), (390, 844), (412, 915)])
def test_everything_fits_without_scrolling(customer, size):
    open_pet(customer)
    result = browse(r"""
      const page = await phone(S.me, { width: %d, height: %d });
      await sleep(2800);
      // The drawer has slid in and the camera has come to rest, however slowly this machine draws.
      const still = () => page.evaluate(async () => {
        await Promise.all([...document.querySelectorAll('.sheet')].flatMap((node) => node.getAnimations()).map((slide) => slide.finished.catch(() => 0)));
        for (let i = 0; i < 40; i++) LUMI.app.show.stage.step(0.05);
      });
      const covered = () => page.evaluate(() => { const { stage } = LUMI.app.show; const hit = (x, y, z) => { const p = stage.toScreen(stage.mascot.rig.localToWorld(new THREE.Vector3(x, y, z)));
          const node = document.elementFromPoint(p.x, p.y); return node && node.closest('.stage') ? '' : `${x},${y}: ${node && (node.id || node.className)}`; };
        return [hit(-0.33, 0.12, 0.75), hit(0.33, 0.12, 0.75), hit(0, -0.45, 0.8)].filter(Boolean); });
      const small = () => page.evaluate(() => [...document.querySelectorAll('button, input, [role=tab], [role=switch]')].filter((n) => n.checkVisibility() && !n.closest('[inert]') && n.id !== 'bubble')
        .map((n) => { const r = n.getBoundingClientRect(); return { name: n.textContent.trim() || n.getAttribute('aria-label'), w: r.width, h: r.height, out: r.left < -1 || r.right > innerWidth + 1 }; })
        .filter((r) => r.w < 43.5 || r.h < 43.5 || r.out));
      const scrolls = () => page.evaluate(() => [document.scrollingElement.scrollHeight > innerHeight + 1, document.scrollingElement.scrollWidth > innerWidth + 1]);
      const out = { home: [await covered(), await small(), await scrolls()] };
      for (const name of ['food', 'shop', 'storage', 'chat', 'points', 'profile', 'skins']) {
        await page.click(`[data-action=${name}]`); await sleep(850); await still();
        out[name] = [name === 'profile' ? [] : await covered(), await small(), await scrolls()];
        await page.keyboard.press('Escape'); await sleep(330);
      }
      return out;
    """ % size, me=customer)
    for name, (covered, small, scrolls) in result.items():
        assert (covered, small, scrolls) == ([], [], [False, False]), name


@pytest.mark.parametrize("size", [(320, 568), (375, 667), (412, 915)])
def test_a_drawer_opened_while_lumi_speaks_leaves_lumi_in_view(customer, size):
    open_pet(customer)
    result = browse(r"""
      const page = await phone(S.me, { width: %d, height: %d });
      await sleep(1600);
      const look = () => page.evaluate(async () => {
        await Promise.all([...document.querySelectorAll('.sheet')].flatMap((node) => node.getAnimations()).map((slide) => slide.finished.catch(() => 0)));
        const { stage } = LUMI.app.show, bubble = document.getElementById('bubble');
        for (let i = 0; i < 40; i++) stage.step(0.05);
        const hit = (x, y) => { const p = stage.toScreen(stage.mascot.rig.localToWorld(new THREE.Vector3(x, y, 0.8))); const node = document.elementFromPoint(p.x, p.y);
          return node && node.closest('.stage') ? '' : `${x},${y}: ${node && (node.id || node.className)}`; };
        return { hidden: [hit(-0.33, 0.12), hit(0.33, 0.12), hit(0, -0.45)].filter(Boolean), speaking: bubble.dataset.open === 'true', shown: bubble.checkVisibility() };
      });
      await page.evaluate(() => LUMI.app.speak({ emotion: 'joy', text: 'Mình nhớ An quá trời luôn, hôm nay An có khỏe không, kể mình nghe với nha, mình ở đây suốt ngày đó!' }));
      await page.click('[data-action=food]'); const during = await look();
      await page.keyboard.press('Escape'); const closed = await look();
      return { open: during, closed };
    """ % size, me=customer)
    assert result["open"]["hidden"] == [] and result["open"]["speaking"], result
    assert result["open"]["shown"] is (size[1] > 700)  # A small phone has no room for both; the words come back.
    assert result["closed"] == {"hidden": [], "speaking": True, "shown": True}


def test_telegram_bridge(customer):
    open_pet(customer)
    result = browse(r"""
      const page = await phone(S.me, { sdk: true });
      await sleep(1500);
      const names = () => page.evaluate(() => tg.log.map((entry) => entry[0]));
      const start = await names();
      const top = await page.evaluate(() => getComputedStyle(document.documentElement).getPropertyValue('--app-top'));
      await page.click('[data-action=shop]'); await page.click('[data-key=star_mochi]'); await sleep(300);
      const depth = [];
      for (let i = 0; i < 2; i++) { await page.evaluate(() => tg.back()); await sleep(350); depth.push([await page.locator('.sheet[data-open=true]').count(), (await names()).filter((n) => n.startsWith('back')).pop()]); }
      await page.waitForSelector('.sheet', { state: 'detached' });  // However long the slide takes on a slow machine.
      // Vibration while stroking: never one per frame.
      const f = await fingers(page), from = await spot(page, -0.3, 0.4, 0.6), to = await spot(page, 0.3, 0, 0.7);
      const before = (await names()).filter((n) => n === 'impact').length;
      for (let i = 0; i < 3; i++) await f.drag(i % 2 ? to : from, i % 2 ? from : to, 20);
      const strokes = (await names()).filter((n) => n === 'impact').length - before;
      await page.click('[data-action=profile]'); await page.click('[data-key=haptic]'); await page.keyboard.press('Escape'); await sleep(300);
      const quiet = await page.evaluate(() => { tg.log.length = 0; document.querySelector('[data-action=points]').click(); return tg.log.filter((e) => ['select', 'impact', 'notify'].includes(e[0])).length; });
      const swipe = await page.evaluate(() => { window.dispatchEvent(new PageTransitionEvent('pagehide', { persisted: false })); return [Object.keys(tg.handlers), tg.back]; });
      return { start, top, depth, strokes, quiet, swipe };
    """, me=customer)
    for name in ("ready", "expand", "header", "page", "swipes"):
        assert name in result["start"]
    assert result["top"] == "44px"
    assert result["depth"] == [[1, "back-show"], [0, "back-hide"]]  # The detail page, then the shop.
    assert 0 < result["strokes"] <= 12
    assert result["quiet"] == 0 and result["swipe"] == [[], None]


def test_mute_and_light_mode_are_remembered(customer):
    open_pet(customer)
    result = browse(r"""
      const page = await phone(S.me);
      await sleep(900);
      await page.click('[data-action=sound]');
      await page.click('[data-action=profile]'); await page.click('[data-key=light]'); await sleep(200);
      const now = await page.evaluate(() => [LUMI.app.audio.muted, LUMI.app.show.kind]);
      await page.reload();
      await page.waitForSelector('#app:not([hidden])');
      return [now, await page.evaluate(() => [LUMI.app.audio.muted, LUMI.app.show.kind])];
    """, me=customer)
    assert result == [[True, "lite"], [True, "lite"]]


# --- Moments and game ------------------------------------------------------------------------------------------------

def test_orders_become_stars_once_and_level_up_can_be_skipped(lumi_db, customer):
    open_pet(customer, exp=49)
    add_order(lumi_db(), "MXH9003", 10_000, user=customer)
    result = browse(r"""
      const page = await phone(S.me);
      await page.waitForSelector('#bubble[data-open=true]');
      await sleep(1500);
      const first = await page.locator('#spoken').innerText();
      await sleep(3500);
      const shown = await page.locator('#points').innerText();
      await page.click('[data-action=food]'); await page.click('[data-key=star_milk]'); await page.click('[data-key=use]');
      await page.waitForSelector('.banner');
      const banner = await page.locator('.banner').innerText();
      await page.click('[data-action=profile]');  // The buttons are not held.
      const drawers = await page.locator('.sheet').count();
      await page.keyboard.press('Escape');
      if (await page.locator('.banner button').count()) await page.locator('.banner button').click({ timeout: 1500 }).catch(() => null);
      await page.waitForSelector('.banner', { state: 'detached', timeout: 2500 });
      await page.reload();
      await page.waitForSelector('#app:not([hidden])');
      await sleep(3200);
      return { first, shown, banner, open: drawers, again: await page.locator('#spoken').innerText(), banners: await page.locator('.banner').count() };
    """, me=customer)
    assert "điểm sao" in result["first"] and result["shown"] == "30"  # 10 for the welcome, 20 for the order
    assert "Lên cấp 2" in result["banner"] and result["open"] == 1
    assert "điểm sao" not in result["again"] and result["banners"] == 0


def test_game_from_start_to_reward(customer):
    open_pet(customer)
    before = rows(LumiPet, customer)[0].exp
    result = browse(r"""
      const page = await phone(S.me);
      await sleep(2600);
      await page.click('[data-action=play]');
      await page.waitForSelector('.game-target[data-lit=true]');
      const hidden = await page.locator('#low').isVisible();
      await page.locator('.game-target[data-lit=false]').first().click();  // One miss.
      for (let i = 0; i < 11; i++) { await sleep(330); await page.locator('.game-target[data-lit=true]').click(); }
      await page.waitForSelector('.result');
      const text = await page.locator('.result').innerText();
      const again = await page.locator('.result button').first().isDisabled();
      await page.locator('.result .button-main').click();
      return { hidden, text, again, back: await page.locator('#low').isVisible(), finishes: page.calls.filter((n) => n === '/play/finish').length };
    """, me=customer)
    assert "11/12" in result["text"] and "Vui vẻ" in result["text"]
    assert (result["hidden"], result["again"], result["back"], result["finishes"]) == (False, True, True, 1)
    assert rows(LumiPet, customer)[0].exp > before


def test_reduced_motion_is_calm_but_complete(customer):
    open_pet(customer)
    result = browse(r"""
      const page = await phone(S.me, { reducedMotion: 'reduce' });
      await sleep(1700);
      const words = await page.evaluate(() => [document.getElementById('bubble').innerText.trim(), document.getElementById('spoken').textContent.trim()]);
      await page.click('[data-action=bath]');
      await page.waitForFunction(() => LUMI.app.cooldown('bathe') > 0);
      return words;
    """, me=customer)
    assert result[0] and result[1].startswith(result[0])  # The whole line at once, no typing.


def test_a_slow_phone_sees_fewer_pictures_but_no_slow_motion(customer):
    open_pet(customer)
    lived = browse(r"""
      const page = await phone(S.me);
      return page.evaluate(() => {
        const { stage } = LUMI.app.show, real = window.requestAnimationFrame;
        let next = null, at = performance.now(), lived = 0;
        stage.stop();
        stage.onFrame((dt) => { lived += dt; });
        window.requestAnimationFrame = (run) => { next = run; return 0; };
        const after = (ms) => { const run = next, from = lived; next = null; at += ms; run(at); return Math.round((lived - from) * 1000); };
        stage.start();
        after(0);
        const out = [16, 100, 200, 5000].map(after);  // The last one is a phone that was put away, not a slow picture.
        stage.stop();
        window.requestAnimationFrame = real;
        return out;
      });
    """, me=customer)
    assert lived == [16, 100, 200, 250]


def test_a_busy_phone_is_not_a_lost_connection(customer):
    """The first drawing of the 3D scene can block a slow phone for longer than the app waits for the server."""
    open_pet(customer)
    result = browse(r"""
      const page = await phone(S.me);
      await page.route('**/api/lumi/friends/NEVER1', () => {});
      return page.evaluate(async (session) => {
        const { setTimeout: once, setInterval: every } = window;  // ten seconds pass in one
        window.setTimeout = (run, ms) => once(run, ms / 10);
        window.setInterval = (run, ms) => every(run, ms / 10);
        const api = LUMI.createApi(() => session);
        const asked = api.get('/api/lumi/hero').then((answer) => answer.ok, (error) => error.code);
        const end = performance.now() + 2500;
        while (performance.now() < end);
        const busy = await asked, from = performance.now();
        const silent = await api.get('/api/lumi/friends/NEVER1').then((answer) => answer.ok, (error) => error.code);
        return { busy, silent, waited: performance.now() - from > 900 };
      }, S.me);
    """, args=NO_WEBGL, me=customer)
    assert result == {"busy": True, "silent": "offline", "waited": True}
