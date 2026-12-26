"""/admin/lumi, the pet part: who may use it, what it counts, and what a correction does."""
import pytest

from admin_helpers import login_admin
from browser_helpers import admin_storage_state, run_in_browser
from lumi_helpers import *  # noqa: F401,F403
from lumi_helpers import Api, add_user, op
from models_growth_security import AdminAuditLog
from models_lumi import LumiHero, LumiInventory, LumiLedger, LumiPet, LumiPetExtra, LumiReferral
from services.lumi import ai_client, points, rules, settings as lumi_settings

PASSWORD = "Test-Only-Admin-Pass-2026"
REASON = "Đền bù lỗi thử nghiệm"
READS = ("/pets/analytics", "/pets/choices", "/pets", "/pets/usr_x", "/quests", "/quiz-logs", "/referrals",
         "/ai/keys", "/live", "/clans")
WRITES = ("/pets/usr_x/edit", "/pets/usr_x/grant", "/pets/usr_x/revoke", "/pets/bulk/preview", "/pets/bulk/run",
          "/referrals/1/reject", "/ai/keys", "/ai/keys/1", "/ai/keys/1/delete", "/ai/keys/1/test", "/ai/keys/order",
          "/gifts", "/gifts/1/cancel", "/clans/1/disband")


@pytest.fixture
def staff_client(api, monkeypatch):
    import app as app_mod

    monkeypatch.setenv("ADMIN_PASSWORD", PASSWORD)
    return login_admin(app_mod.app.test_client(), PASSWORD)


@pytest.fixture
def owner(lumi_db, api):
    """One customer who has opened LUMI."""
    user = add_user(lumi_db())
    api.do("/open")
    return user


def post(client, path, **body):
    response = client.post("/api/admin/lumi" + path, json=body)
    return response.status_code, response.get_json()


def get(client, path):
    response = client.get("/api/admin/lumi" + path)
    return response.status_code, response.get_json()


def fetch(model, *key):
    with lumi_settings.new_session() as db:
        return db.get(model, key if len(key) > 1 else key[0])


def balance(user) -> int:
    return fetch(LumiPet, user.id).points_balance


def quantity(user, code) -> int:
    row = fetch(LumiInventory, user.id, code)
    return row.quantity if row else 0


def audits(action) -> int:
    with lumi_settings.new_session() as db:
        return db.query(AdminAuditLog).filter(AdminAuditLog.action == action).count()


# --- Who may ------------------------------------------------------------------------------------------------

def test_every_pet_route_needs_the_admin_session(api):
    for path in READS:
        assert api.client.get("/api/admin/lumi" + path).status_code in (401, 403), path
    for path in WRITES:
        assert api.client.post("/api/admin/lumi" + path, json={}).status_code in (401, 403), path


def test_a_customer_session_is_not_an_admin(api, owner):
    for path in READS:
        assert api.get("/../admin/lumi" + path).status_code != 200, path


def test_pet_writes_need_the_csrf_token(staff_client, owner):
    for path in WRITES:
        response = staff_client.post("/api/admin/lumi" + path.replace("usr_x", owner.id), json={"reason": REASON},
                                     headers={"X-Admin-CSRF": "wrong"})
        assert response.status_code == 403, path
    assert audits("pet_grant") == 0


# --- What it shows ------------------------------------------------------------------------------------------

def test_numbers_and_list(staff_client, lumi_db, owner, now):
    other = add_user(lumi_db(), telegram_id="555000222", name="Trần Bình")
    Api(staff_client.application.test_client(), "555000222").do("/open")
    with lumi_settings.new_session() as db:
        pet = db.get(LumiPet, other.id)
        pet.fullness, pet.exp = 5 * rules.TICKS, rules.exp_for_level(7)
        db.commit()
    start = balance(owner)
    points.run(lambda db: points.post(db, owner.id, 30, kind="quiz", source="quiz", biz_key="qa:quiz:1"))

    _, data = get(staff_client, "/pets/analytics")
    numbers = data["analytics"]
    assert numbers["pets"] == 2 and numbers["status"] == {"hungry": 1, "dirty": 0, "healthy": 1}
    assert {row["label"]: row["value"] for row in numbers["levels"]}["Cấp 5–9"] == 1
    assert {row["kind"]: row["value"] for row in numbers["issued"]}["quiz"] == 30

    def names(query):
        status, found = get(staff_client, "/pets?" + query)
        assert status == 200, found
        return [row["name"] for row in found["pets"]]

    assert sorted(names("")) == sorted(["Nguyễn An", "Trần Bình"])
    assert names("status=hungry") == ["Trần Bình"] and names("status=healthy") == ["Nguyễn An"]
    assert names("q=555000222") == ["Trần Bình"] and names("rarity=mythic") == []
    assert len(names("rarity=common&stage=1")) == 2 and names("page=2") == []
    assert get(staff_client, "/pets?rarity=ngoai")[0] == 400
    assert get(staff_client, "/pets?status=ngoai")[0] == 400

    status, detail = get(staff_client, f"/pets/{owner.id}")
    assert status == 200, detail
    pet = detail["pet"]
    assert pet["card"]["points"] == start + 30 and pet["ledger"][0]["kind"] == "quiz"
    assert pet["quests"]["daily"] and pet["state"]["stats"]["cleanliness"] > 0
    assert get(staff_client, "/pets/usr_missing")[0] == 400


# --- Corrections --------------------------------------------------------------------------------------------

def test_edit_is_applied_once_and_recorded(staff_client, owner):
    with lumi_settings.new_session() as db:
        entries = db.query(LumiLedger).filter(LumiLedger.user_id == owner.id).count()
    key = op()
    body = {"changes": {"level": 9, "fullness": 100, "cleanliness": 10, "points": 120, "mood": "joy", "mood_hours": 2},
            "reason": REASON, "op": key}
    status, data = post(staff_client, f"/pets/{owner.id}/edit", **body)
    assert status == 200 and data["after"]["level"] == 9 and data["after"]["points"] == 120, data
    pet = fetch(LumiPet, owner.id)
    assert rules.level_of(pet.exp) == 9 and pet.points_balance == 120 and pet.fullness == rules.FULL
    assert fetch(LumiPetExtra, owner.id).cleanliness == 10 * rules.TICKS

    status, again_ = post(staff_client, f"/pets/{owner.id}/edit", **body)
    assert status == 200 and again_["replayed"] is True
    with lumi_settings.new_session() as db:
        assert db.query(LumiLedger).filter(LumiLedger.user_id == owner.id).count() == entries + 1
    assert audits("pet_edit") == 1

    status, data = post(staff_client, f"/pets/{owner.id}/edit", changes={"level": 1}, reason=REASON, op=key)
    assert status == 400 and rules.level_of(fetch(LumiPet, owner.id).exp) == 9, data


@pytest.mark.parametrize("changes, reason", [
    ({"level": 0}, REASON), ({"level": 61}, REASON), ({"fullness": 101}, REASON), ({"points": -1}, REASON),
    ({"points": "5"}, REASON), ({"level": True}, REASON), ({"level": 2, "exp": 3}, REASON), ({}, REASON),
    ({"version": 9}, REASON), ({"mood": "evil"}, REASON), ({"nickname": "0900000000"}, REASON),
    ({"level": 2}, "vì"),
])
def test_bad_edits_change_nothing(staff_client, owner, changes, reason):
    before = fetch(LumiPet, owner.id)
    status, data = post(staff_client, f"/pets/{owner.id}/edit", changes=changes, reason=reason, op=op())
    assert status == 400 and data["ok"] is False, data
    after = fetch(LumiPet, owner.id)
    assert (after.exp, after.version, after.points_balance) == (before.exp, before.version, before.points_balance)


def test_gifts_and_taking_back(staff_client, owner):
    items = [{"code": "carrot_star", "quantity": 1}, {"code": "carrot_star", "quantity": 2}]
    with lumi_settings.new_session() as db:
        from services.lumi import catalog
        skin = next(code for code, item in catalog.ITEMS.items() if item.kind == "skin")
        items[0]["code"] = items[1]["code"] = next(code for code, item in catalog.ITEMS.items() if item.kind == "food" and item.sold)
    food = items[0]["code"]
    base, start = quantity(owner, food), balance(owner)
    body = {"items": items + [{"code": skin, "quantity": 1}], "points": 50, "reason": REASON, "op": op()}
    assert post(staff_client, f"/pets/{owner.id}/grant", **body)[0] == 200
    assert post(staff_client, f"/pets/{owner.id}/grant", **body)[1]["replayed"] is True
    assert quantity(owner, food) == base + 3 and quantity(owner, skin) == 1
    assert balance(owner) == start + 50 and audits("pet_grant") == 1

    with lumi_settings.new_session() as db:
        db.get(LumiPet, owner.id).skin = skin
        db.commit()
    status, data = post(staff_client, f"/pets/{owner.id}/revoke", code=skin, quantity=1, reason=REASON, op=op())
    assert status == 200, data
    assert quantity(owner, skin) == 0 and fetch(LumiPet, owner.id).skin == "light"
    status, data = post(staff_client, f"/pets/{owner.id}/revoke", code=food, quantity=999, reason=REASON, op=op())
    assert status == 200 and data["taken"] == base + 3 and data["left"] == 0, data
    assert post(staff_client, f"/pets/{owner.id}/revoke", code=food, quantity=1, reason=REASON, op=op())[0] == 400
    assert post(staff_client, f"/pets/{owner.id}/grant", items=[{"code": "nope", "quantity": 1}], reason=REASON, op=op())[0] == 400
    assert post(staff_client, f"/pets/{owner.id}/grant", items=[], points=0, reason=REASON, op=op())[0] == 400


def test_staff_give_any_form_weapon_and_mount_and_take_them_back(staff_client, api, owner):
    from services.lumi import arsenal, skin_registry

    codes = [skin.code for skin in skin_registry.SKIN_REGISTRY[1:]] + ["reaper_death", "mount_dragon", "gem_atk_3"]
    status, data = post(staff_client, f"/pets/{owner.id}/grant", items=[{"code": "star_coin", "quantity": 50_000}], reason=REASON, op=op())
    assert status == 200, data
    for start in range(0, len(codes), 10):
        body = [{"code": code, "quantity": 1} for code in codes[start:start + 10]]
        status, data = post(staff_client, f"/pets/{owner.id}/grant", items=body, reason=REASON, op=op())
        assert status == 200, data
    adventure = get(staff_client, f"/pets/{owner.id}")[1]["pet"]["adventure"]
    assert adventure["forms_count"] == 100  # #001 belongs to everybody
    assert adventure["wallet"]["star_coin"] >= 50_000
    assert [form["no"] for form in adventure["forms"]] == list(range(1, 101))
    assert "reaper_death" in [weapon["code"] for weapon in adventure["weapons"]]

    post(staff_client, f"/pets/{owner.id}/edit", changes={"level": 12, "stage": 3}, reason=REASON, op=op())
    for slot, item in (("weapon", "reaper_death"), ("mount", "mount_dragon")):
        api.do("/hero/wear", slot=slot, item=item)
    strong = fetch(LumiHero, owner.id).power
    for item in ("reaper_death", "mount_dragon"):
        status, data = post(staff_client, f"/pets/{owner.id}/revoke", code=item, quantity=1, reason=REASON, op=op())
        assert status == 200, data
    row = fetch(LumiHero, owner.id)
    assert (row.weapon, row.mount) == (arsenal.STARTER, "") and row.power < strong
    status, data = post(staff_client, f"/pets/{owner.id}/revoke", code=arsenal.STARTER, quantity=1, reason=REASON, op=op())
    assert status == 400 and "ít nhất một vũ khí" in data["msg"]


# --- Backup tokens ------------------------------------------------------------------------------------------

BACKUP = {"label": "Dự phòng 1", "provider": "openai", "model": "qa-model", "token": "sk-qa-backup-000000001"}


def test_backup_tokens_need_the_password_and_never_come_back(staff_client):
    assert post(staff_client, "/ai/keys", **BACKUP)[0] == 400
    assert post(staff_client, "/ai/keys", **BACKUP, password="wrong-password")[0] == 403
    assert get(staff_client, "/ai/keys")[1]["keys"] == []
    status, data = post(staff_client, "/ai/keys", **BACKUP, password=PASSWORD)
    assert status == 200, data
    second = {**BACKUP, "label": "Dự phòng 2", "provider": "deepseek", "token": "sk-qa-backup-000000002"}
    assert post(staff_client, "/ai/keys", **second, password=PASSWORD)[0] == 200
    keys = get(staff_client, "/ai/keys")[1]["keys"]
    assert [key["label"] for key in keys] == ["Dự phòng 1", "Dự phòng 2"] and all("••••" in key["mask"] for key in keys)
    assert BACKUP["token"] not in str(get(staff_client, "/ai/keys")[1]) + str(data)

    first, last = (key["id"] for key in keys)
    assert [key["id"] for key in post(staff_client, "/ai/keys/order", order=[last, first])[1]["keys"]] == [last, first]
    assert post(staff_client, "/ai/keys/order", order=[last])[0] == 400
    # Off needs no password, on does; another address needs the token typed again.
    assert post(staff_client, f"/ai/keys/{first}", enabled=False)[1]["keys"][1]["state"] == "off"
    assert post(staff_client, f"/ai/keys/{first}", enabled=True)[0] == 400
    status, data = post(staff_client, f"/ai/keys/{first}", provider="custom", base_url="https://example.com/v1", password=PASSWORD)
    assert status == 400 and "nhập lại token" in data["msg"]
    assert post(staff_client, f"/ai/keys/{first}/delete")[0] == 400
    assert len(post(staff_client, f"/ai/keys/{first}/delete", password=PASSWORD)[1]["keys"]) == 1
    with lumi_settings.new_session() as db:
        trail = " ".join(f"{row.before_json} {row.after_json}" for row in db.query(AdminAuditLog))
    assert audits("ai_key") == 3 and "sk-qa" not in trail


def test_backup_token_test_shows_latency_or_a_clear_reason(staff_client, monkeypatch):
    def fake(ai, token, system, messages, timeout=8):
        if token.endswith("2"):
            raise ai_client.AIError("quota", 429)
        return ai_client.Reply("Chào shop!", "joy", 187, tokens=(40, 9))

    monkeypatch.setattr(ai_client, "ask", fake)
    for number in (1, 2):
        post(staff_client, "/ai/keys", **{**BACKUP, "token": f"sk-qa-backup-00000000{number}"}, password=PASSWORD)
    good, bad = (key["id"] for key in get(staff_client, "/ai/keys")[1]["keys"])
    data = post(staff_client, f"/ai/keys/{good}/test")[1]
    assert (data["result"]["success"], data["result"]["latency_ms"]) == (True, 187)
    assert data["keys"][0]["state"] == "ok" and data["usage"]["total_today"]["tokens"] == 49
    data = post(staff_client, f"/ai/keys/{bad}/test")[1]
    assert (data["result"]["success"], data["result"]["status"]) == (False, 429) and data["result"]["message"]
    assert post(staff_client, "/ai/keys/999/test")[0] == 400


# --- Balance, presents and clans --------------------------------------------------------------------------------

@pytest.mark.parametrize("section, values, words", [
    ("game", {"rate_common": 700}, "1000"), ("game", {"decay_pct": 5000}, ""), ("boss", {"windows": "12h đến 13h"}, "12:00-12:30"),
    ("boss", {"windows": "12:00-13:00, 12:30-14:00"}, "chồng"), ("voucher", {"min_amount": 50_000, "max_amount": 20_000}, "lớn hơn"),
    ("voucher", {"enabled": True, "daily_amount": 1000, "min_amount": 5000, "max_amount": 5000}, "ít nhất một voucher"),
])
def test_unsafe_balance_is_refused(staff_client, section, values, words):
    version = get(staff_client, "/config")[1]["config"]["version"]
    status, data = post(staff_client, f"/config/{section}", values=values, version=version)
    assert status == 400 and words in data["msg"], data
    assert get(staff_client, "/config")[1]["config"]["version"] == version


def test_balance_reaches_the_game(staff_client, api, owner):
    version = get(staff_client, "/config")[1]["config"]["version"]
    values = {"rate_common": 0, "rate_rare": 0, "rate_epic": 0, "rate_mythic": 1000}
    assert post(staff_client, "/config/game", values=values, version=version)[0] == 200
    assert post(staff_client, "/config/prices", values={"gacha_egg": 21}, version=version + 1)[0] == 200
    egg = api.get("/gacha")
    assert egg.get_json()["gacha"]["price"] == 21
    data = api.do("/gacha", count=1, price=21)
    assert data["results"][0]["rarity"] == "mythic", data


def test_a_server_wide_present_needs_the_password(staff_client, api, owner):
    body = {"title": "Quà bảo trì", "text": "Cảm ơn bạn đã chờ", "items": [{"code": "gacha_egg", "quantity": 1}], "points": 30, "days": 7}
    assert post(staff_client, "/gifts", **body, op=op())[0] == 400
    assert post(staff_client, "/gifts", **body, op=op(), password="wrong-password")[0] == 403
    key = op()
    status, data = post(staff_client, "/gifts", **body, op=key, password=PASSWORD)
    assert status == 200 and post(staff_client, "/gifts", **body, op=key, password=PASSWORD)[0] == 200
    assert len(get(staff_client, "/live")[1]["gifts"]) == 1 and data["gifts"][0]["for"] == "Toàn server"
    before = balance(owner)
    api.do("/gifts", gift=data["gift"]["id"])
    assert balance(owner) == before + 30
    status, data = post(staff_client, f"/gifts/{data['gift']['id']}/cancel")
    assert status == 200 and data["gifts"][0]["cancelled"] and data["gifts"][0]["opened"] == 1
    status, data = post(staff_client, "/gifts", **{**body, "points": 0, "items": []}, op=op(), user=owner.id)
    assert status == 400 and "đang trống" in data["msg"]


def test_staff_disband_a_clan_with_a_reason(staff_client, api, owner):
    post(staff_client, f"/pets/{owner.id}/grant", items=[{"code": "star_coin", "quantity": 100_000}], reason=REASON, op=op())
    post(staff_client, f"/pets/{owner.id}/edit", changes={"level": 20}, reason=REASON, op=op())
    api.do("/clan/create", name="Hội Tinh Vân", emblem="star", color="FAC10A")
    clan = get(staff_client, "/clans?q=tinh")[1]["clans"][0]
    assert post(staff_client, f"/clans/{clan['id']}/disband", reason="")[0] == 400
    assert post(staff_client, f"/clans/{clan['id']}/disband", reason=REASON)[0] == 200
    assert get(staff_client, "/clans")[1]["clans"] == [] and audits("clan_disband") == 1
    assert post(staff_client, f"/clans/{clan['id']}/disband", reason=REASON)[0] == 404


def test_bulk_gift_needs_the_password_and_runs_once(staff_client, lumi_db, owner):
    add_user(lumi_db(), telegram_id="555000222", name="Trần Bình")
    Api(staff_client.application.test_client(), "555000222").do("/open")
    start = balance(owner)
    gift = {"filters": {}, "items": [], "points": 7}
    status, data = post(staff_client, "/pets/bulk/preview", **gift)
    assert status == 200 and data["preview"]["accounts"] == 2 and data["preview"]["points_total"] == 14

    run = {**gift, "reason": "Quà sự kiện thử nghiệm", "op": op()}
    assert post(staff_client, "/pets/bulk/run", **run)[0] == 400
    assert post(staff_client, "/pets/bulk/run", **run, password="sai-mat-khau")[0] == 403
    assert balance(owner) == start

    for _ in range(2):
        status, data = post(staff_client, "/pets/bulk/run", **run, password=PASSWORD)
        assert status == 200 and data["result"]["finished"] is True, data
    with lumi_settings.new_session() as db:
        assert [row.points_balance for row in db.query(LumiPet)] == [start + 7, start + 7]


def test_quest_settings_reach_the_customer(staff_client, api, owner):
    _, data = get(staff_client, "/quests")
    quest = next(row for row in data["quests"] if row["group"] == "daily")
    status, saved = post(staff_client, "/config/quests", values={quest["code"]: {"points": 77, "target": 1}},
                         version=data["version"])
    assert status == 200, saved
    board = api.get("/quests").get_json()
    found = next(row for row in board["board"]["daily"] if row["code"] == quest["code"])
    assert found["points"] == 77 and found["target"] == 1


def test_a_pet_has_a_name_of_its_own(staff_client, api, owner):
    def listed():
        return [row["pet_name"] for row in get(staff_client, "/pets")[1]["pets"]]

    assert listed() == ["LUMI"] and api.do("/open")["state"]["pet_name"] == "LUMI"
    api.do("/rename", pet_name="  Bông   Gòn ")
    state = api.do("/open")["state"]
    assert state["pet_name"] == "Bông Gòn" and state["nickname"] == "An"  # what LUMI calls the owner is another thing
    assert listed() == ["Bông Gòn"] and get(staff_client, "/pets?q=bông")[1]["total"] == 1
    for bad in ("", "x" * 25, "0912345678", "Admin DTHub", "Hỗ trợ", 7):
        response = api.post("/rename", op=op(), pet_name=bad)
        assert response.status_code == 400 and response.get_json()["code"] == "bad_nickname", (bad, response.get_json())
    # Staff may correct a name, or take it away again. Both leave a line in the log.
    path = f"/pets/{owner.id}/edit"
    status, data = post(staff_client, path, changes={"pet_name": "Mây"}, reason=REASON, op=op())
    assert status == 200, data
    assert api.do("/open")["state"]["pet_name"] == "Mây"
    status, data = post(staff_client, path, changes={"pet_name": ""}, reason=REASON, op=op())
    assert status == 200 and data["before"] == {"pet_name": "Mây"} and listed() == ["LUMI"]
    assert audits("pet_edit") == 2


def test_two_accounts_of_one_person_keep_one_name(lumi_db, api, owner):
    from services.lumi import pets, profile

    other = add_user(lumi_db(), telegram_id="555000222", name="Trần Bình")
    Api(api.client.application.test_client(), "555000222").do("/rename", pet_name="Bông Gòn")
    points.run(lambda db: pets.merge_accounts(db, other.id, owner.id))
    with lumi_settings.new_session() as db:
        assert profile.name_of(profile.of(db, owner.id)) == "Bông Gòn" and profile.of(db, other.id) is None


def test_a_waiting_invitation_can_be_refused(staff_client, lumi_db, owner):
    with lumi_settings.new_session() as db:
        db.add(LumiReferral(code="ABCD2345", referrer_user_id=owner.id, invitee_telegram_id="999000111"))
        db.commit()
    _, data = get(staff_client, "/referrals")
    row = data["rows"][0]
    assert row["status"] == "pending" and row["referrer"] == "Nguyễn An"
    assert post(staff_client, f"/referrals/{row['id']}/reject", reason="x")[0] == 400
    assert post(staff_client, f"/referrals/{row['id']}/reject", reason=REASON)[0] == 200
    assert post(staff_client, f"/referrals/{row['id']}/reject", reason=REASON)[0] == 400
    assert get(staff_client, "/referrals?status=rejected")[1]["total"] == 1 and audits("referral_reject") == 1


# --- The page in a real browser -----------------------------------------------------------------------------

PAGE = r"""
const storageState = __STATE__;
for (const width of [1280, 390]) {
  const page = await open('/admin/lumi', { storageState, reducedMotion: 'reduce', viewport: { width, height: 900 } });
  page.on('dialog', (dialog) => dialog.accept());
  const said = (selector, text) => page.waitForFunction(([s, t]) => document.querySelector(s)?.textContent.includes(t), [selector, text]);
  const fits = async (where) => assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1), `${where} overflows at ${width}`);
  await page.click('[data-adm-tab="pets"]');
  await page.waitForSelector('#lpRows button');
  await said('#lpStats', 'Tổng thú cưng');
  await page.waitForSelector('#lpCharts .lumi-bars');
  await fits('list');
  assert.deepEqual(await page.$$eval('.lumi-pets th', (cells) => cells.map((cell) => cell.textContent)), ['Tên pet', 'Tên Tele', 'LV', 'Chỉnh sửa']);
  await page.click('#lpRows button:has-text("Chỉnh sửa")');
  await page.waitForSelector('#lpDetail:not([hidden]) #lpEdit_level');
  await fits('profile');
  if (width === 1280) {
    await page.fill('#lpEdit_pet_name', 'Bông Gòn');
    await page.fill('#lpEdit_level', '9');
    await page.fill('#lpEditReason', 'Đền bù thử nghiệm');
    await page.click('#lpEdit button[type="submit"]');
    await said('#lpEdit [data-form-status]', 'Đã lưu thay đổi.');
    assert.equal(await page.inputValue('#lpEdit_level'), '9');
    await said('#lpRows', 'Bông Gòn');
    await said('#lpName', 'Bông Gòn của ');
    assert.equal(await page.inputValue('#lpGrantGiftQty'), '1');  // still filled after the form was reset
    // The rest of the profile is folded: the short form is what somebody comes for.
    assert.equal(await page.isVisible('#lpGrantGiftItem'), false);
    await page.click('#lpDetail summary:has-text("Tặng quà")');
    await page.selectOption('#lpGrantGiftItem', 'star_milk');
    await page.fill('#lpGrantGiftQty', '2');
    await page.click('#lpGrant button:has-text("Thêm vào quà")');
    await page.fill('#lpGrantReason', 'Quà sinh nhật thử');
    await page.click('#lpGrant button[type="submit"]');
    await said('#lpGrant [data-form-status]', 'Đã tặng quà.');
    await page.click('#lpDetail summary:has-text("Kho đồ")');
    await page.fill('#lpRevokeReason', 'Thu hồi thử nghiệm');
    await page.click('#lpInventory button[data-item="star_milk"]');
    await said('#lpRevokeStatus', 'Đã thu hồi');

    await page.fill('#lpBulkPoints', '5');
    await page.fill('#lpBulkReason', 'Sự kiện thử nghiệm');
    await page.click('#lpBulkPreview');
    await said('#lpBulkResult', '2 thú cưng');
    await page.fill('#lpBulkPassword', '__PASSWORD__');
    await page.click('#lpBulkRun');
    await said('#lpBulk [data-form-status]', 'Hoàn tất: 2 người');
  }

  await page.click('[data-adm-tab="rewards"]');
  await page.waitForSelector('#lpQuestRows tr');
  await said('#lpRefRows', 'Chưa có lời mời nào.');
  await said('#lpLogRows', 'Chưa có câu trả lời nào.');
  await fits('rewards');
  if (width === 1280) {
    await page.fill('#lpQuestRows tr:first-child td:nth-child(5) input', '9');
    await page.click('#lpQuests button[type="submit"]');
    await said('#lpQuests [data-form-status]', 'Đã lưu.');
    await page.fill('#lpRefReferrer', '33');
    await page.click('#lpReferralConf button[type="submit"]');
    await said('#lpReferralConf [data-form-status]', 'Đã lưu.');
    // The other tabs keep the new version: saving there afterwards is not a false conflict.
    await page.click('[data-adm-tab="economy"]');
    await page.click('[data-adm-tab="rewards"]');
    await page.fill('#lpQuizPoints', '4');
    await page.click('#lpQuizConf button[type="submit"]');
    await said('#lpQuizConf [data-form-status]', 'Đã lưu.');
  }
  await page.context().close();
}
"""


def test_the_pet_tabs_work_in_a_browser(staff_client, lumi_db, owner):
    add_user(lumi_db(), telegram_id="555000222", name="Trần Bình")
    Api(staff_client.application.test_client(), "555000222").do("/open")
    body = PAGE.replace("__STATE__", admin_storage_state(staff_client)).replace("__PASSWORD__", PASSWORD)
    run_in_browser(body)
    with lumi_settings.new_session() as db:
        conf = lumi_settings.load(db)
    assert conf["referral"]["referrer_points"] == 33 and conf["quiz"]["points"] == 4


GAME = r"""
const storageState = __STATE__;
for (const width of [1280, 390]) {
  const page = await open('/admin/lumi', { storageState, reducedMotion: 'reduce', viewport: { width, height: 900 } });
  page.on('dialog', (dialog) => dialog.accept());
  const said = (selector, text) => page.waitForFunction(([s, t]) => document.querySelector(s)?.textContent.includes(t), [selector, text]);
  const fits = async (where) => assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1), `${where} overflows at ${width}`);
  await page.click('[data-adm-tab="ai"]');
  await page.waitForSelector('#lgUsage .lumi-bars');
  await fits('ai');
  if (width === 1280) {
    await said('#lgKeys', 'Chưa có token dự phòng');
    for (const name of ['Một', 'Hai']) {
      await page.fill('#lgKeyLabel', name);
      await page.selectOption('#lgKeyProvider', 'openai');
      await page.fill('#lgKeyModel', 'qa-model');
      await page.fill('#lgKeyToken', `sk-qa-browser-00000000${name.length}`);
      await page.fill('#lgKeyPassword', '__PASSWORD__');
      await page.click('#lgKeyForm button[type="submit"]');
      await said('#lgKeys', name);
      assert.equal(await page.inputValue('#lgKeyToken'), '');
    }
    await page.click('#lgKeys tr:nth-child(2) button:has-text("Lên")');
    await said('#lgKeys tr:first-child', 'Hai');
    await page.click('#lgKeys tr:first-child button:has-text("Tắt")');
    await said('#lgKeys tr:first-child', 'Đang tắt');
    assert.ok(!(await page.content()).includes('sk-qa-browser'));
  }
  await page.click('[data-adm-tab="adventure"]');
  await said('#lgStats', 'Khách đang nuôi');
  await said('#lgRates', '%');
  await page.waitForSelector('#lgGiftGiftItem');
  await fits('adventure');
  if (width === 1280) {
    await page.fill('#gmCommon', '1');
    await said('#lgRates', 'cần đúng 1.000');
    await page.click('#lumiGameForm button[type="submit"]');
    await said('#lumiGameForm [data-form-status]', '1000');
    await page.fill('#bsWindows', '9:00-9:30');
    await page.click('#lumiBossForm button[type="submit"]');
    await said('#lumiBossForm [data-form-status]', 'Đã lưu.');
    assert.equal(await page.inputValue('#bsWindows'), '09:00-09:30');
    await page.check('#lumiVoucherForm [name="enabled"]');
    await page.fill('#vcAmount', '150000');
    await page.click('#lumiVoucherForm button[type="submit"]');
    await said('#lgBudget', '150.000');
    await page.fill('#lgGiftTitle', 'Quà mừng năm mới');
    await page.fill('#lgGiftPoints', '20');
    await page.click('#lgGift button:has-text("Gửi quà")');
    await said('#lgGift [data-form-status]', 'cần mật khẩu');
    await page.fill('#lgGiftPassword', '__PASSWORD__');
    await page.click('#lgGift button:has-text("Gửi quà")');
    await said('#lgGifts', 'Quà mừng năm mới');
    await page.click('#lgGifts button:has-text("Thu lại")');
    await said('#lgGifts', 'Đã thu lại');
    await page.click('[data-adm-tab="pets"]');
    await page.click('#lpRows button');
    await said('#lpHero', 'Lực chiến');
    await said('#lpGear', 'đang cầm');
  }
  await page.context().close();
}
"""


def test_the_adventure_tab_works_in_a_browser(staff_client, lumi_db, owner):
    run_in_browser(GAME.replace("__STATE__", admin_storage_state(staff_client)).replace("__PASSWORD__", PASSWORD))
    with lumi_settings.new_session() as db:
        conf = lumi_settings.load(db)
    assert conf["boss"]["windows"] == "09:00-09:30" and conf["voucher"]["daily_amount"] == 150_000
