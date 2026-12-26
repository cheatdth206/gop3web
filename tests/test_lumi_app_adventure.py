"""The adventure in a real browser: fights, the timing ring, forge, eggs, clan, friends, the photo card and small phones."""
import json

import pytest

from lumi_helpers import *  # noqa: F401,F403
from lumi_helpers import init_data
from models_lumi import LumiBattle, LumiGear, LumiHero, LumiPetExtra
from services.lumi import rules
from test_lumi_adventure import amounts, change, friend, in_db, stock
from test_lumi_app import NO_WEBGL, browse, customer, open_pet, rows  # noqa: F401

FULL = {name: 99 * rules.TICKS for name in ("fullness", "energy", "happiness", "cleanliness")}
TOOLS = r"""
const go = async (page, what, ...rest) => { await page.evaluate(([what, rest]) => { LUMI.app.adventure[what](...rest); }, [what, rest]); await page.waitForFunction(() => !/Đang tải/.test(document.querySelector('.sheet[data-open="true"]').textContent)); };
const key = (page, name) => page.locator(`.sheet[data-open="true"] [data-key="${name}"]`).first();
/** Tap each ring at the right moment. ``window.grades`` lists what the page showed. */
const perfect = (page) => page.evaluate(() => {
  window.grades = [];
  // The tap falls on the very frame that shows the rings meeting. Software drawing of the 3D scene behind the rings can
  // take longer than they need to meet, so it rests meanwhile.
  const { stage } = LUMI.app.show;
  new MutationObserver((changes) => { for (const { target, addedNodes } of changes) {
    if (stage && [...addedNodes].some((node) => node.matches && node.matches('.qte'))) stage.stop();
    if (target.dataset.near !== 'true' || target.dataset.grade) continue;
    const tap = new PointerEvent('pointerdown', { bubbles: true });
    Object.defineProperty(tap, 'timeStamp', { value: document.timeline.currentTime });
    target.dispatchEvent(tap);
    grades.push(target.dataset.grade);
    if (stage) stage.start();
  } }).observe(document.getElementById('battle'), { subtree: true, childList: true, attributes: true, attributeFilter: ['data-near'] });
});
"""


def play(body, args=(), **sessions):
    return browse(TOOLS + body, args, **sessions)


@pytest.fixture
def ready(customer):  # noqa: F811
    """A customer with a grown LUMI, a strong weapon and a full bag."""
    api = open_pet(customer, exp=9000, skin="lumi_024", **FULL)
    api.get("/hero")
    stock(customer, star_coin=50_000, forge_stone=500, essence_4d=500, gacha_egg=11, gem_atk_1=4, lumi_024=1, cannon_omega=1, mount_dragon=1)
    in_db(lambda db: setattr(db.get(LumiPetExtra, customer.id), "stage", 4))
    api.do("/hero/wear", slot="weapon", item="cannon_omega")
    api.do("/hero/wear", slot="mount", item="mount_dragon")
    # A strong foe, so that the fight is always long enough to fill the rage bar and always won.
    change(LumiHero, customer.id, stage_best=77)
    return customer


def test_a_whole_fight_with_the_timing_ring(ready):
    out = play(r"""
      const page = await phone(S.me);
      await perfect(page);
      await page.click('[data-action="adventure"]');
      await key(page, 'map').click();
      await key(page, 'stage-78').click();
      await key(page, 'fight').click();
      await page.waitForSelector('#battle:not([hidden]) .fighter');
      const during = await page.evaluate(() => ({ dock: getComputedStyle(document.querySelector('.low')).display, sheet: Boolean(document.querySelector('.sheet[data-open="true"]')), names: [...document.querySelectorAll('.fighter strong')].map((n) => n.textContent) }));
      await page.click('.battle-speed');
      await page.waitForSelector('.battle-result', { timeout: 40000 });
      const card = await page.locator('.battle-result').innerText();
      const grades = await page.evaluate(() => window.grades);
      await page.locator('.battle-result .button').first().click();
      await page.waitForFunction(() => document.getElementById('battle').hidden);
      await sleep(900);
      return { during, card, grades, after: await page.evaluate(() => ({ battle: document.querySelector('[data-battle="true"]') !== null, dock: getComputedStyle(document.querySelector('.low')).display })) };
    """, me=ready)
    assert out["during"]["dock"] == "none" and not out["during"]["sheet"] and len(out["during"]["names"]) == 2
    assert out["grades"] and set(out["grades"]) == {"perfect"}
    assert "Chiến thắng" in out["card"] and "EXP" in out["card"]
    assert out["after"] == {"battle": False, "dock": out["after"]["dock"]} and out["after"]["dock"] != "none"
    fight, = rows(LumiBattle, ready)
    assert fight.status == "done" and rows(LumiHero, ready)[0].stage_best == 78
    assert set(json.loads(fight.result)["grades"]) == {"perfect"}  # The server judged the same taps.


def test_a_fight_opens_when_the_answer_was_lost_on_the_way(ready):
    out = play(r"""
      const page = await phone(S.me);
      let sent = 0;
      await page.route('**/api/lumi/battle', async (route) => { sent += 1; if (sent > 1) return route.continue(); await route.fetch(); return route.abort(); });
      await page.evaluate(() => { LUMI.app.battle.begin('stage', 78); });
      await page.waitForSelector('#battle:not([hidden]) .fighter', { timeout: 15000 });
      return { sent, asked: page.calls.filter((c) => c.startsWith('/operation/')).length };
    """, me=ready)
    assert out == {"sent": 1, "asked": 1} and len(rows(LumiBattle, ready)) == 1


def test_leaving_a_fight_and_coming_back_after_a_lost_connection(ready):
    out = play(r"""
      const page = await phone(S.me);
      await page.evaluate(() => { LUMI.app.battle.begin('stage', 78); });
      await page.waitForSelector('#battle:not([hidden]) .fighter');
      await page.locator('.battle-bar .icon-button').first().click();
      const ask = await page.locator('.battle-card').innerText();
      await page.locator('.battle-card .button').first().click();
      await page.waitForFunction(() => document.getElementById('battle').hidden);
      await go(page, 'open');
      const offered = await key(page, 'resume').innerText();
      let lost = 0;  // The app tries three times by itself, then it asks.
      await page.route('**/api/lumi/battle/strike', (route) => { lost += 1; return lost <= 3 ? route.abort() : route.continue(); });
      await perfect(page);
      await key(page, 'resume').click();
      await page.waitForSelector('.battle-card:not(.battle-result)', { timeout: 30000 });
      const waiting = await page.locator('.battle-card').innerText();
      await page.locator('.battle-card .button-main').click();
      await page.waitForSelector('.battle-result', { timeout: 40000 });
      return { ask, offered, waiting, lost, card: await page.locator('.battle-result').innerText() };
    """, me=ready)
    assert "đánh tiếp" in out["ask"] and "dở" in out["offered"]
    assert "Mất kết nối" in out["waiting"] and "Chiến thắng" in out["card"], out
    assert [(row.mode, row.status) for row in rows(LumiBattle, ready)] == [("stage", "done")]  # The same fight, not a second one.


def test_forge_gems_and_eggs_count_once_under_a_double_tap(ready, api):
    before = amounts(ready)
    rules_of_forge = next(one for one in api.get("/armory").get_json()["armory"]["weapons"] if one["code"] == "cannon_omega")["forge"]
    out = play(r"""
      const page = await phone(S.me);
      const twice = (name) => page.evaluate((name) => { const b = [...document.querySelectorAll('.sheet[data-open="true"] button')].find((b) => b.dataset.key === name || b.textContent.includes(name)); b.click(); b.click(); }, name);
      await go(page, 'gear', 'weapons');
      await key(page, 'cannon_omega').click();
      await twice('forge');
      await page.waitForFunction(() => /\+1 lên \+2/.test(document.querySelector('.sheet[data-open="true"]').textContent), null, { timeout: 15000 });
      await key(page, 'socket-0').click();
      await key(page, 'put-gem_atk_1').click();
      await page.waitForFunction(() => { const s = document.querySelector('[data-key="socket-0"]'); return s && s.dataset.found === 'true'; });
      await go(page, 'gear', 'gems');
      await key(page, 'gem_atk_1').click();
      await page.waitForFunction(() => /×1/.test(document.querySelector('[data-key="gem_atk_2"]').textContent));
      await go(page, 'gacha');
      await twice('Ấp 10 trứng');
      await page.waitForSelector('.skip-scene');
      await page.click('.skip-scene');
      await page.waitForSelector('.hatch li');
      return { eggs: await page.locator('.hatch li').count(), calls: page.calls.filter((c) => /forge$|gacha$/.test(c)) };
    """, me=ready)
    assert out["eggs"] == 10
    have = amounts(ready)
    gear = {row.code: row for row in rows(LumiGear, ready)}
    assert gear["cannon_omega"].level == 1  # one forge, and the coins and stones of one
    assert before["forge_stone"] - have["forge_stone"] == rules_of_forge["stones"] and before["gacha_egg"] - have.get("gacha_egg", 0) == 10
    assert have.get("gem_atk_2") == 1 and have.get("gem_atk_1", 0) == 0


def test_a_friends_link_opens_their_home(ready, api, lumi_db):
    mate, other = friend(api, lumi_db)
    code = other.get("/hero").get_json()["hero"]["code"]
    api.do("/seen", level=api.do("/open")["moments"]["level_up"])  # The home opens after the show of a new level.
    out = play(r"""
      const page = await phone(S.me);
      await page.waitForSelector('.sheet-home', { timeout: 15000 });
      await page.waitForFunction(() => /LUMI của/.test(document.querySelector('.sheet[data-open="true"]').textContent));
      const home = await page.locator('.sheet[data-open="true"]').innerText(), skin = await page.evaluate(() => document.querySelector('.app').dataset.skin || document.body.dataset.skin || '');
      await key(page, 'bless').click();
      await page.waitForFunction(() => /đã chúc phúc/.test(document.querySelector('.sheet[data-open="true"]').textContent));
      await key(page, 'soul').click();
      await sleep(900);
      await go(page, 'friends');
      return { home, skin, friends: await page.locator('.sheet[data-open="true"]').innerText() };
    """, me=init_data(ready.telegram_id, extra=(("start_param", f"visit_{code}"),)))
    assert "LUMI của Bình" in out["home"] and "Đang chờ trả lời" in out["friends"]
    assert other.get("/friends").get_json()["ok"]


def test_a_clan_is_founded_and_checked_in(ready):
    out = play(r"""
      const page = await phone(S.me);
      await go(page, 'clan');
      await key(page, 'create').click();
      await page.locator('.sheet input').first().fill('Bang Sao Mai');
      await page.locator('.sheet .button-main').last().click();
      await page.waitForSelector('.clan-head');
      const head = await page.locator('.clan-head').innerText();
      await page.getByRole('button', { name: 'Điểm danh', exact: true }).click();
      await page.waitForFunction(() => /Đã điểm danh|Hôm nay đã/.test(document.querySelector('.sheet[data-open="true"]').textContent));
      return head;
    """, me=ready)
    assert "Bang Sao Mai" in out


def test_the_photo_card_shows_lumi_with_weapon_and_mount(ready):
    out = play(r"""
      const page = await phone(S.me);
      const photo = () => page.evaluate(async () => { const image = document.querySelector('.booth img'); await image.decode(); return [image.dataset.kind, image.naturalWidth, image.naturalHeight, image.src]; });
      await go(page, 'booth');
      await page.waitForSelector('.booth img', { timeout: 20000 });
      const tall = await photo();
      await page.getByText('Vuông 1:1').click();
      await page.waitForFunction((old) => { const image = document.querySelector('.booth img'); return image && image.src !== old && document.querySelector('.booth').dataset.working === 'false'; }, tall[3], { timeout: 20000 });
      const [download] = await Promise.all([page.waitForEvent('download'), key(page, 'save').click()]);
      return { tall: tall.slice(0, 3), square: (await photo()).slice(0, 3), name: download.suggestedFilename(), left: await page.locator('.booth-stage').count() };
    """, me=ready)
    assert out == {"tall": ["3d", 1080, 1920], "square": ["3d", 1080, 1080], "name": "lumi-dth-square.png", "left": 0}


def test_everything_works_without_webgl(ready):
    out = play(r"""
      const page = await phone(S.me);
      await perfect(page);
      const kind = await page.evaluate(() => LUMI.app.show.kind);
      await page.evaluate(() => { LUMI.app.battle.begin('stage', 78); });
      await page.waitForSelector('.duel .duel-side');
      await page.click('.battle-speed');
      await page.waitForSelector('.battle-result', { timeout: 40000 });
      await page.locator('.battle-result .button').first().click();
      await go(page, 'gacha');
      await page.getByRole('button', { name: /Ấp 1 trứng/ }).click();
      await page.waitForSelector('.hatch li', { timeout: 15000 });
      await page.locator('.overlay .button').first().click();
      await go(page, 'booth');
      await page.waitForSelector('.booth img', { timeout: 20000 });
      return { kind, photo: await page.evaluate(() => document.querySelector('.booth img').dataset.kind), duel: await page.locator('.duel').count() };
    """, NO_WEBGL, me=ready)
    assert out["kind"] != "3d" and out["photo"] == "picture" and out["duel"] == 0


@pytest.mark.parametrize("width,height", [(320, 568), (412, 915)])
def test_every_adventure_screen_fits_small_phones(ready, width, height):
    """Nothing runs over the edge, no label is cut and every button can be hit with a thumb."""
    faults = play(r"""
      const page = await phone(S.me, SIZE);
      const faults = [];
      const look = async (name) => { await page.evaluate(() => Promise.all(document.querySelector('.sheet[data-open="true"]').getAnimations().map((a) => a.finished.catch(() => 0)))); faults.push(...await page.evaluate((name) => {
        const sheet = document.querySelector('.sheet[data-open="true"]'), body = sheet.querySelector('.sheet-body'), out = [], box = sheet.getBoundingClientRect();
        if (box.left < 0 || box.right > innerWidth || box.bottom > innerHeight + 1) out.push(`${name}: the sheet leaves the screen`);
        if (body.scrollWidth > body.clientWidth + 1) out.push(`${name}: ${body.scrollWidth} wide in ${body.clientWidth}`);
        for (const node of sheet.querySelectorAll('button, .chip-flat, .rarity, .element, .tier, .facts dd, .facts dt')) {
          const r = node.getBoundingClientRect();
          if (!r.width || node.closest('.strip')) continue;
          if (node.scrollWidth > node.clientWidth + 2 && getComputedStyle(node).overflow !== 'visible') out.push(`${name}: cut "${node.textContent}"`);
          if (r.right > innerWidth + 1) out.push(`${name}: outside "${node.textContent}"`);
          if (node.tagName === 'BUTTON' && r.height < 43.5) out.push(`${name}: ${Math.round(r.height)} high "${node.textContent}"`);
        }
        return out;
      }, name)); };
      for (const [name, ...rest] of [['open'], ['campaign'], ['tower'], ['arena'], ['boss'], ['chests'], ['gifts'], ['gear', 'weapons'], ['gear', 'mounts'], ['gear', 'gems'], ['skills'], ['forms'], ['gacha'], ['exchange'], ['clan'], ['friends'], ['booth']]) { await go(page, name, ...rest); await look([name, ...rest].join(' ')); }
      await go(page, 'gear', 'weapons'); await key(page, 'cannon_omega').click(); await look('weapon');
      await go(page, 'forms'); await key(page, 'lumi_021').click(); await look('form');
      await go(page, 'campaign'); await key(page, 'stage-78').click(); await look('stage');
      return faults;
    """.replace("SIZE", json.dumps({"width": width, "height": height})), me=ready)
    assert not faults, "\n".join(faults)
