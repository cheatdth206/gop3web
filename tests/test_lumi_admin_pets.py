"""/admin/lumi, the pet part: who may use it, what it counts, and what a correction does."""
import pytest

import models
from admin_helpers import login_admin
from browser_helpers import admin_storage_state, run_in_browser
from lumi_helpers import *  # noqa: F401,F403
from lumi_helpers import Api, add_user, op
from models_growth_security import AdminAuditLog
from models_lumi import LumiInventory, LumiLedger, LumiPet, LumiPetExtra, LumiReferral
from services.lumi import points, rules, settings as lumi_settings

PASSWORD = "Test-Only-Admin-Pass-2026"
REASON = "Đền bù lỗi thử nghiệm"
READS = ("/pets/analytics", "/pets/choices", "/pets", "/pets/usr_x", "/quests", "/quiz-logs", "/referrals")
WRITES = ("/pets/usr_x/edit", "/pets/usr_x/grant", "/pets/usr_x/revoke", "/pets/bulk/preview", "/pets/bulk/run",
          "/referrals/1/reject")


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
  const page = await open('/admin/lumi', { storageState, viewport: { width, height: 900 } });
  page.on('dialog', (dialog) => dialog.accept());
  const said = (selector, text) => page.waitForFunction(([s, t]) => document.querySelector(s)?.textContent.includes(t), [selector, text]);
  const fits = async (where) => assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1), `${where} overflows at ${width}`);
  await page.click('[data-adm-tab="pets"]');
  await page.waitForSelector('#lpRows button');
  await said('#lpStats', 'Tổng thú cưng');
  await page.waitForSelector('#lpCharts .lumi-bars');
  await fits('list');
  await page.click('#lpRows button');
  await page.waitForSelector('#lpDetail:not([hidden]) #lpEdit_level');
  await fits('profile');
  if (width === 1280) {
    await page.fill('#lpEdit_level', '9');
    await page.fill('#lpEditReason', 'Đền bù thử nghiệm');
    await page.click('#lpEdit button[type="submit"]');
    await said('#lpEdit [data-form-status]', 'Đã lưu thay đổi.');
    assert.equal(await page.inputValue('#lpEdit_level'), '9');
    assert.equal(await page.inputValue('#lpGrantGiftQty'), '1');  // still filled after the form was reset
    await page.selectOption('#lpGrantGiftItem', 'star_milk');
    await page.fill('#lpGrantGiftQty', '2');
    await page.click('#lpGrant button:has-text("Thêm vào quà")');
    await page.fill('#lpGrantReason', 'Quà sinh nhật thử');
    await page.click('#lpGrant button[type="submit"]');
    await said('#lpGrant [data-form-status]', 'Đã tặng quà.');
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
