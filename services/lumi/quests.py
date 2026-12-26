"""Daily, weekly and lifetime goals. Progress is read from the server's own counters; a reward is paid once.

The list is code (every quest needs something that counts it); staff can switch one off or change its target
and reward in /admin. Lifetime goals include the codex milestones.
"""
from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import func

from models_lumi import LumiGear, LumiHero, LumiInventory, LumiQuestClaim
from services.lumi import care, catalog, clock, counters, perks, pets, points, rules, settings as lumi_settings
from services.lumi.skin_registry import BY_CODE

GROUPS = {"daily": "Hằng ngày", "weekly": "Hằng tuần", "achievement": "Thành tựu"}
STATE_METRICS = ("streak", "codex", "level", "stage", "forms", "campaign", "tower_best", "forge_best")  # read from the pet, not from a counter


@dataclass(frozen=True)
class Quest:
    code: str
    group: str
    title: str
    metric: str
    target: int
    points: int
    exp: int = 0
    shards: int = 0


QUESTS = {quest.code: quest for quest in (
    Quest("d_visit", "daily", "Ghé thăm LUMI hôm nay", "visit", 1, 2, exp=3),
    Quest("d_feed", "daily", "Cho LUMI ăn 2 lần", "feed", 2, 3, exp=4),
    Quest("d_bath", "daily", "Tắm hoặc chải lông 1 lần", "bath", 1, 3, exp=4),
    Quest("d_play", "daily", "Chơi bắt vệ tinh 1 lần", "play", 1, 3, exp=4),
    Quest("d_train", "daily", "Huấn luyện 1 buổi", "train", 1, 3, exp=4),
    Quest("d_quiz", "daily", "Trả lời đủ 5 câu quiz", "quiz", 5, 5, exp=6),
    Quest("d_chat", "daily", "Trò chuyện với LUMI", "chat", 1, 2, exp=2),
    Quest("d_stage", "daily", "Vượt 3 ải chiến dịch", "stage_win", 3, 3, exp=6),
    Quest("d_forge", "daily", "Rèn vũ khí 1 lần", "forge", 1, 2, exp=4),
    Quest("d_afk", "daily", "Thu rương treo máy 1 lần", "afk", 1, 2, exp=3),
    Quest("w_visit", "weekly", "Ghé thăm 5 ngày trong tuần", "visit", 5, 15, exp=20, shards=3),
    Quest("w_feed", "weekly", "Cho LUMI ăn 10 lần", "feed", 10, 12, exp=15),
    Quest("w_quiz", "weekly", "Trả lời đúng 15 câu quiz", "quiz_correct", 15, 20, exp=20, shards=3),
    Quest("w_expedition", "weekly", "Hoàn thành 3 chuyến thám hiểm", "expedition", 3, 15, exp=15, shards=5),
    Quest("w_play", "weekly", "Chơi bắt vệ tinh 5 lần", "play", 5, 10, exp=15),
    Quest("w_stage", "weekly", "Hạ 5 Boss ải", "stage_boss", 5, 15, exp=25, shards=3),
    Quest("w_arena", "weekly", "Đấu trường 10 trận", "arena", 10, 15, exp=20),
    Quest("w_boss", "weekly", "Săn Boss chung 4 lần", "boss", 4, 15, exp=20, shards=3),
    Quest("w_hatch", "weekly", "Ấp 3 Trứng Sao", "hatch", 3, 10, exp=15),
    Quest("a_feed_1", "achievement", "Bữa ăn đầu tiên", "feed", 1, 5),
    Quest("a_feed_100", "achievement", "Đầu bếp của sao (100 bữa)", "feed", 100, 50, shards=20),
    Quest("a_quiz_50", "achievement", "Trả lời đúng 50 câu quiz", "quiz_correct", 50, 40, shards=10),
    Quest("a_expedition_10", "achievement", "Nhà thám hiểm (10 chuyến)", "expedition", 10, 30, shards=15),
    Quest("a_streak_7", "achievement", "Chuỗi 7 ngày liên tiếp", "streak", 7, 20, shards=10),
    Quest("a_streak_30", "achievement", "Chuỗi 30 ngày liên tiếp", "streak", 30, 100, shards=30),
    Quest("a_level_10", "achievement", "LUMI đạt cấp 10", "level", 10, 30),
    Quest("a_level_25", "achievement", "LUMI đạt cấp 25", "level", 25, 100, shards=20),
    Quest("a_stage_2", "achievement", "Tiến hóa lần đầu", "stage", 2, 30, shards=10),
    Quest("a_codex_1", "achievement", "Sổ tay: skin đầu tiên", "codex", 1, 10),
    Quest("a_codex_5", "achievement", "Sổ tay: sưu tầm 5 skin", "codex", 5, 30, shards=10),
    Quest("a_codex_10", "achievement", "Sổ tay: sưu tầm 10 skin", "codex", 10, 80, shards=25),
    Quest("a_codex_20", "achievement", "Sổ tay: sưu tầm 20 skin", "codex", 20, 200, shards=60),
    Quest("a_stage_10", "achievement", "Chinh phục Chương 1", "campaign", 10, 20, shards=5),
    Quest("a_stage_50", "achievement", "Vượt ải 50", "campaign", 50, 80, shards=20),
    Quest("a_stage_100", "achievement", "Phá đảo 10 chương", "campaign", 100, 200, shards=50),
    Quest("a_stage_200", "achievement", "Phá đảo Ác Mộng", "campaign", 200, 500, shards=100),
    Quest("a_tower_20", "achievement", "Leo tới tầng 20 Tháp Tesseract", "tower_best", 20, 60, shards=15),
    Quest("a_forge_10", "achievement", "Rèn vũ khí đạt +10", "forge_best", 10, 60, shards=15),
    Quest("a_forge_15", "achievement", "Vũ khí tối thượng +15", "forge_best", 15, 200, shards=50),
    Quest("a_form_25", "achievement", "Sưu tầm 25 hóa hình", "forms", 25, 80, shards=20),
    Quest("a_form_100", "achievement", "Đủ 100 hóa hình", "forms", 100, 1000, shards=200),
    Quest("a_referral_1", "achievement", "Mời được 1 người bạn", "referral", 1, 20),
    Quest("a_referral_5", "achievement", "Mời được 5 người bạn", "referral", 5, 100, shards=30),
)}


def settings_of(conf: dict, quest: Quest) -> tuple[bool, int, int]:
    """(enabled, target, points) as staff set them."""
    changed = conf["quests"].get(quest.code) or {}
    target = int(changed.get("target", quest.target))
    if quest.code == "d_quiz":  # Nobody can answer more than the quiz allows.
        target = min(target, int(conf["quiz"]["per_day"]))
    return bool(changed.get("enabled", True)), max(1, target), max(0, int(changed.get("points", quest.points)))


def period_of(quest: Quest, now: int) -> str:
    if quest.group == "daily":
        return counters.day_key(now)
    return counters.week_key(now) if quest.group == "weekly" else counters.ALL


def collected_skins(db, user_id: str) -> int:
    """Skins obtained beyond the four everyone has."""
    codes = [code for code, item in catalog.ITEMS.items() if item.kind == "skin"]
    return db.query(LumiInventory.item_code).filter(LumiInventory.user_id == user_id,
                                                    LumiInventory.item_code.in_(codes)).count()


def _values(db, pet, now: int) -> dict[tuple[str, str], int]:
    periods = [counters.day_key(now), counters.week_key(now), counters.ALL]
    found = counters.read(db, pet.user_id, periods)
    extra = care.extra_of(db, pet.user_id)
    found[(counters.ALL, "streak")] = extra.best_streak if extra else 0
    found[(counters.ALL, "stage")] = extra.stage if extra else 1
    found[(counters.ALL, "level")] = rules.level_of(pet.exp)
    found[(counters.ALL, "codex")] = collected_skins(db, pet.user_id)
    row = db.get(LumiHero, pet.user_id)
    found[(counters.ALL, "campaign")] = row.stage_best if row else 0
    found[(counters.ALL, "tower_best")] = row.tower_best if row else 0
    found[(counters.ALL, "forge_best")] = db.query(func.max(LumiGear.level)).filter(
        LumiGear.user_id == pet.user_id).scalar() or 0
    found[(counters.ALL, "forms")] = db.query(LumiInventory.item_code).filter(
        LumiInventory.user_id == pet.user_id, LumiInventory.quantity > 0,
        LumiInventory.item_code.in_(list(BY_CODE))).count() + 1  # #001 belongs to everybody
    return found


def _claimed(db, user_id: str, now: int) -> set[tuple[str, str]]:
    periods = [counters.day_key(now), counters.week_key(now), counters.ALL]
    return set(db.query(LumiQuestClaim.quest, LumiQuestClaim.period).filter(
        LumiQuestClaim.user_id == user_id, LumiQuestClaim.period.in_(periods)).all())


def board(db, pet, conf: dict, now: int | None = None) -> dict:
    now = clock.now() if now is None else now
    values, claimed = _values(db, pet, now), _claimed(db, pet.user_id, now)
    bonus = perks.of_pet(pet, care.extra_of(db, pet.user_id))["quest"]
    groups = {name: [] for name in GROUPS}
    claimable = 0
    for quest in QUESTS.values():
        enabled, target, reward = settings_of(conf, quest)
        if not enabled:
            continue
        period = period_of(quest, now)
        progress = min(target, values.get((period, quest.metric), 0))
        done = (quest.code, period) in claimed
        ready = progress >= target and not done
        claimable += ready
        groups[quest.group].append({
            "code": quest.code, "title": quest.title, "progress": progress, "target": target, "claimed": done,
            "claimable": ready, "points": _boosted(reward, bonus) if lumi_settings.points_enabled() else 0,
            "exp": quest.exp, "shards": quest.shards,
        })
    return {**groups, "labels": GROUPS, "claimable": claimable,
            "daily_reset_at": clock.vn_midnight_after(now)}


def _boosted(reward: int, percent: int) -> int:
    return (reward * (100 + percent) + 50) // 100


def claim(user_id: str, op_key: str, code) -> dict:
    quest = QUESTS.get(code) if isinstance(code, str) else None
    if quest is None:
        raise pets.ActionError("unknown_quest", "Không tìm thấy nhiệm vụ này.", 404)

    def change(db, pet, conf, now):
        enabled, target, reward = settings_of(conf, quest)
        if not enabled:
            raise pets.ActionError("quest_off", "Nhiệm vụ này đã tạm dừng.")
        period = period_of(quest, now)
        if db.get(LumiQuestClaim, (user_id, quest.code, period)) is not None:
            raise pets.ActionError("already_claimed", "Bạn đã nhận thưởng này rồi.")
        if _values(db, pet, now).get((period, quest.metric), 0) < target:
            raise pets.ActionError("not_done", "Nhiệm vụ chưa hoàn thành.")
        extra = care.ensure_extra(db, user_id, now)
        earned = _boosted(reward, perks.of_pet(pet, extra)["quest"]) if lumi_settings.points_enabled() else 0
        db.add(LumiQuestClaim(user_id=user_id, quest=quest.code, period=period, points=earned, claimed_at=now))
        db.flush()
        if earned:
            points.post(db, user_id, earned, kind="quest", source="quest",
                        biz_key=f"quest:{user_id}:{quest.code}:{period}", ref=quest.code, note=quest.title)
        if quest.exp:
            pets._reward(db, pet, {"exp": quest.exp}, now)
        if quest.shards:
            pets.give(db, user_id, catalog.ITEMS[catalog.SHARD], quest.shards)
        return {"quest": quest.code, "earned": earned, "shards": quest.shards, "exp": quest.exp}

    return pets.act(user_id, "claim", op_key, {"quest": quest.code}, change)
